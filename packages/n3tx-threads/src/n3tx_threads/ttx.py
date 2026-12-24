"""TTX — execution history and decisions, registered at ttx.

_Envelope shares wire and archive rules without registering another model.
TTX owns execution links and decision transitions, not operation payloads.
    Model.from_tx(tx, *, user_owner=None, archived=False, status="READ")
        → detached draft; record.tx() → detached transport with meta.kind
    await record.send(tx) → route from the saved table/id
    Model.get(id, *, archived=False) → active record or None
    Model.list(..., archived=False) → rows or {data, meta}
    root.ATTACH(entry) → saved copy; root.history(), root.threads() → rows
    await root.AUTHORIZE(edits=None, user=None) → decision receipt
    await root.DISMISS(user) → dismissal receipt
    current_review.get() → active binding (first element is TX) or None
    SET_REVIEW(data, tx) → conditionally replace the bound decision

Register TTX with storage and Matrix. Python CRUD is trusted; grant only
explicit review operations. Put operation details inside meta.review; only
TX transport metadata may accompany it. Claims and effects commit separately.
Kind never selects a model or authorizes an action.
    from n3tx_threads import TTX
    root = TTX.create(TTX.from_tx(request, user_owner=1))
    reply = root.ATTACH(TTX.from_tx(response))"""

from __future__ import annotations

from contextvars import ContextVar
from copy import deepcopy
from dataclasses import asdict
import json
import re
import sqlite3
from time import time
from typing import ClassVar, Literal, Optional
from uuid import uuid4

from pydantic import (
    BaseModel, ConfigDict, Field, JsonValue, TypeAdapter,
    field_validator, model_validator,
)

from n3tx_actors.actor import Actor
from n3tx_actors.models.actor_model import ActorModel
from n3tx_actors.tx import TX
from n3tx_core.authorize import NEVER
from n3tx_core.models.ref import public_id_url
from n3tx_core.utils.descriptors import fullmethod
from n3tx_core.utils.decorators import expose_route
from n3tx_core.utils.erroring import MethodError
from n3tx_core.utils.registrar import registered_models


current_review = ContextVar("current_review", default=None)


def _caller(user: dict | None) -> tuple[type[ActorModel], int, str]:
    """Resolve a positive injected caller against the registered local User."""
    # 0. Body identities are not authority; ingress supplies the named user.
    user_id = user.get("user_id") if isinstance(user, dict) else None
    if type(user_id) is not int or not 0 < user_id <= 2**63 - 1:
        raise MethodError("An authenticated caller is required", 401)
    users = registered_models.get("users")
    if users is None or not issubclass(users, ActorModel):
        raise MethodError("Local User storage is unavailable", 503)
    if users.get(user_id) is None:
        raise MethodError("Caller is unavailable", 403)
    return users, user_id, f"users/{user_id}"


class _Envelope(ActorModel, auto_register=False):
    """Share storage and wire behavior without sharing action policies."""

    __storable__: ClassVar[bool] = True
    __access__: ClassVar[dict]
    model_config = ConfigDict(
        extra="allow", validate_assignment=True, allow_inf_nan=False,
        populate_by_name=True, validate_by_name=True,
    )

    uuid: str
    name: str
    source: str
    target: str
    kind: str = Field(default="", strict=True, validate_default=True)
    data: dict[str, JsonValue] = Field(default_factory=dict)
    meta: dict[str, JsonValue] = Field(
        default_factory=dict, validate_default=True,
    )
    timestamp: float = Field(allow_inf_nan=False)
    user_owner: Optional[int] = Field(default=None, ge=1, strict=True)
    archived: bool = False
    status: Literal["READ", "UNREAD", "ASK"] = "READ"

    @field_validator("desc", check_fields=False)
    @classmethod
    def _nonblank(cls, value: str) -> str:
        """Validate declared descriptions without trimming literal text."""
        if not value.strip():
            raise ValueError(f"{cls.__name__} description must not be blank")
        return value

    def _storage_dict(self, exclude_unset: bool = True) -> dict:
        """Materialize defaults without persisting response identity extras."""
        # 0. SQLite inserts all columns, even when native create omits defaults.
        values = {
            name: value
            for name, value in super()._storage_dict(
                exclude_unset=False,
            ).items()
            if name in type(self).model_fields
        }
        self._check_kind()
        values["meta"].pop("kind", None)
        return values

    @classmethod
    def from_tx(
        cls, tx: TX, *,
        user_owner: Optional[int] = None,
        archived: bool = False,
        status: Literal["READ", "UNREAD", "ASK"] = "READ",
    ) -> _Envelope:
        """Copy a JSON-object TX, preserving its self-describing metadata."""
        # 0. Detach the envelope; do not infer authority or parse text as JSON.
        if not isinstance(tx, TX):
            raise TypeError("Expected a TX envelope")
        if not isinstance(tx.data, dict):
            raise TypeError("TX data must be a JSON object")
        fields = asdict(tx)
        for name in cls.model_fields.keys() - _Envelope.model_fields.keys():
            if name in fields["data"]:
                fields[name] = fields["data"].pop(name)
        return cls(
            user_owner=user_owner, archived=archived, status=status,
            **fields,
        )

    def tx(self) -> TX:
        """Copy seven native TX fields, including the metadata discriminator."""
        # 0. Exclude storage identity and caller attribution from transport.
        fields = type(self).model_fields.keys() - _Envelope.model_fields.keys()
        self._check_kind()
        return TX(
            name=self.name, source=self.source, target=self.target,
            uuid=self.uuid, timestamp=self.timestamp,
            data={**deepcopy(self.data), **self.model_dump(
                mode="json", include=fields,
            )},
            meta={**deepcopy(self.meta), "kind": self.kind},
        )

    @fullmethod
    async def send(target, tx: TX) -> None:
        """Route a detached TX from a saved row through native Actor sending.

        Class-bound calls retain native routing and reply behavior. Instance
        calls require model-class-to-Matrix routing; native bubbling qualifies
        the row ID into table/id. Archived rows remain valid contexts.
        JSON-compatible envelopes are deep-copied; noncopyable values can fail.
        Trusted interceptors may transform the copy, including its source.
        No storage writes, authorization or delivery receipt are added."""
        from n3tx_actors.matrix import Matrix

        # 0. Native class replies must not require a persisted instance.
        if isinstance(target, type):
            await super().send(tx)
            return
        # 1. Validate the persisted identity before routing or interception.
        if not isinstance(tx, TX):
            raise TypeError("Expected a TX envelope")
        saved = target._stored(target.id) if target.id > 0 else None
        if saved is None:
            raise ValueError(f"send requires a saved {type(target).__name__}")
        # 2. Require the native path that qualifies once and reaches Matrix.
        cls = type(target)
        root = cls.parent
        if (
            target.parent is not cls
            or cls.addr != cls.__tablename__
            or cls.children
            or not isinstance(root, Matrix)
            or root.children.get(cls.addr) is not cls
        ):
            raise RuntimeError("send requires canonical model actor routing")
        # 3. Native class bubbling adds the table prefix exactly once.
        outgoing = deepcopy(tx)
        outgoing.source = str(saved.id)
        await super().send(outgoing)

    def _check_kind(self) -> None:
        """Reject conflicting in-place edits before projecting metadata."""
        reserved = self.meta.get("kind", self.kind)
        if not isinstance(reserved, str) or reserved != self.kind:
            raise ValueError("meta.kind must match the stored kind field")

    @classmethod
    def _stored(cls, id: int) -> _Envelope | None:
        """Load one local row for mutation regardless of archive."""
        return super().get(id)

    @model_validator(mode="before")
    @classmethod
    def _typed_defaults(cls, value):
        """Check top-level input and normalize typed envelope defaults."""
        if not isinstance(value, dict):
            return value
        # 0. Native response validation needs only two reserved string extras.
        extra = value.keys() - cls.model_fields.keys()
        if extra - {"$id", "$schema"}:
            raise ValueError(
                f"Undeclared {cls.__name__} top-level fields are not allowed",
            )
        for name in extra:
            if not isinstance(value[name], str):
                raise ValueError(f"{name} response metadata must be text")
        # 1. Keep canonical UUID/time required; never mutate caller input.
        values = dict(value)
        meta = values.get("meta", {})
        if isinstance(meta, dict):
            meta = deepcopy(meta)
            if "kind" in meta:
                reserved = meta.pop("kind")
                if not isinstance(reserved, str):
                    raise ValueError("meta.kind must be text")
                if "kind" in values and values["kind"] != reserved:
                    raise ValueError("kind and meta.kind must agree")
                values["kind"] = reserved
            values["meta"] = meta
        # 2. Inject before validation to retain required fields in sparse dumps.
        if not issubclass(cls, TTX):
            if "uuid" not in values:
                values["uuid"] = uuid4().hex[:12]
            if "timestamp" not in values:
                values["timestamp"] = time()
        return values

    @classmethod
    def get(
        cls, id: int, as_dict: bool = False, populate=None,
        *, archived: bool = False,
    ) -> _Envelope | dict | None:
        """Load a row in exactly the requested archive state.

        as_dict preserves storage dictionaries with a decoded archive flag."""
        if type(archived) is not bool:
            raise TypeError("archived must be a boolean")
        # 0. Raw SQLite booleans can be text, including "0".
        row = super().get(id, as_dict=as_dict, populate=populate)
        if row is None:
            return None
        if isinstance(row, dict):
            row["archived"] = TypeAdapter(bool).validate_python(
                row.get("archived", False),
            )
            hidden = row["archived"]
        else:
            hidden = row.archived
        return row if hidden is archived else None

    @classmethod
    def list(
        cls, sql_filter: tuple = None, limit: int = None,
        offset: int = None, populate=None, ids: list = None,
        *, order_asc: str | None = None, order_desc: str | None = None,
        where: dict | None = None,
        archived: bool = False,
    ):
        """Page native fields for one archive state.

        Only a top-level boolean where.archived overrides the active default.
        With archived=True, where can only narrow the archive."""
        if type(archived) is not bool:
            raise TypeError("archived must be a boolean")
        # 0. Combine trusted restrictions before native counts and paging.
        clauses, params = [], []
        if sql_filter and sql_filter[0]:
            clauses.append(f"({sql_filter[0]})")
            params.extend(sql_filter[1] or [])
        if archived or not (
            isinstance(where, dict) and type(where.get("archived")) is bool
        ):
            clauses.append("archived = ?")
            params.append(archived)
        return super().list(
            sql_filter=(" AND ".join(clauses), params) if clauses else None,
            limit=limit, offset=offset, populate=populate, ids=ids,
            order_asc=order_asc, order_desc=order_desc, where=where,
        )

    @fullmethod
    def update(
        target, id_or_data: int | BaseModel | dict,
        data: BaseModel | dict | None = None,
    ):
        """Apply native patches to fresh rows, including archived ones."""
        cls = target if isinstance(target, type) else type(target)
        # 0. Resolve native call shapes without trusting a stale instance view.
        if data is None and isinstance(target, type):
            raise ValueError(f"[UPDATING {cls.__name__}] Missing update data")
        id, supplied = (
            (target.id, id_or_data) if data is None else (id_or_data, data)
        )
        if not isinstance(target, type) and not id:
            raise ValueError("Cannot update unsaved instance without an id")
        current = cls._stored(id)
        if current is None:
            return None
        return current._write(patch=supplied)

    def _write(self, *, patch: BaseModel | dict) -> _Envelope | None:
        """Publish archived results missed by native active-only reload."""
        # 0. Native update publishes only rows visible to its final GET.
        saved = super().update(patch)
        if saved is None:
            saved = self.get(self.id, archived=True)
            if saved is not None:
                self._publish_lifecycle("after_update", saved.model_response())
        return saved

    def model_response(self, **kwargs) -> dict:
        """Enrich with native identity without leaking wire-only metadata."""
        # 0. Response extras must not shadow the concrete model's schema URL.
        if self.model_extra:
            exclude = kwargs.get("exclude") or set()
            kwargs["exclude"] = (
                {**exclude, "$schema": True, "$id": True}
                if isinstance(exclude, dict) else exclude | {"$schema", "$id"}
            )
        # 1. Reject conflicting in-place edits before projecting the metadata.
        self._check_kind()
        response = super().model_response(**kwargs)
        selected = response.get("meta")
        if isinstance(selected, dict):
            selected.pop("kind", None)
        return response


class TTX(_Envelope, auto_register=False):
    """Own only the canonical execution graph and its review decisions."""

    __tablename__ = "ttx"
    __access__ = {"*": NEVER}

    def ATTACH(self, entry: TTX) -> TTX:
        """Clone a base execution entry without copying caller credentials."""
        # 0. Require a live canonical parent, including archived rows.
        if type(entry) is not TTX or type(self) is not TTX:
            raise MethodError("Attach a TTX entry", 400)
        root = self._stored(self.id) if self.id > 0 else None
        if root is None:
            raise MethodError("ATTACH requires a saved TTX parent", 400)
        # 1. Clone identity locally, retaining UUID/time and detached content.
        fields = entry._storage_dict()
        fields["meta"].pop("user", None)
        fields.update(
            id=0, target=f"ttx/{root.id}", user_owner=root.user_owner,
            archived=False,
        )
        return TTX.create(TTX(**fields))

    @expose_route("/authorize", methods=["POST"])
    async def AUTHORIZE(
        self, edits: dict[str, object] | None = None, user: dict | None = None,
    ) -> dict[str, object]:
        """Submit corrections to the originating operation for approval."""
        if edits is None:
            edits = {}
        if not isinstance(edits, dict):
            raise MethodError("Expected proposal edits", 400)
        return await self._decide(edits, user)

    @expose_route("/dismiss", methods=["POST"])
    async def DISMISS(self, user: dict) -> dict[str, object]:
        """Decline a pending batch without approving any business effects."""
        return await self._decide(None, user)

    async def _decide(self, edits: dict | None, user: dict) -> dict:
        """Dispatch once; only the origin knows how to execute its batch."""
        # 0. Only the registered local operation owner can handle this batch.
        table, _, key = self.target.partition("/")
        model = registered_models.get(table)
        matrix = Actor.root()
        if (
            self.name not in getattr(model, "__review_operations__", ())
            or not matrix or matrix.children.get(table) is not model
            or matrix.children.get("ttx") is not TTX
            or not re.fullmatch(r"[1-9][0-9]{0,18}", key)
            or int(key) >= 2**63
        ):
            raise MethodError("Unsupported review target", 403)
        user, edits = deepcopy(user), deepcopy(edits)
        _, uid, source = _caller(user)
        root = self._pending_review(uid, source)
        tx = TX("REVIEW", f"ttx/{root.id}", root.target, data={
            "operation": root.name, "review": deepcopy(root.meta["review"]),
            "edits": edits,
        }, meta={"user": user})
        binding = [tx, deepcopy(tx), root]
        token = current_review.set(binding)
        try:
            reply = await matrix.request(tx)
        except Exception:
            reply = tx.error("Unknown review outcome")
        finally:
            binding.clear()
            current_review.reset(token)
        # 1. Only this dispatch's successful conditional writes advance the
        # snapshot. A lost outer reply cannot undo a confirmed outcome.
        review = root.meta["review"]
        if reply.is_error and review["state"] in {"ready", "applying"}:
            raise MethodError("Review rejected", reply.data["code"])
        if (
            review["state"] == "applying"
            and reply.data.get("state") == "partial"
        ):
            review = reply.data
        expected = {"dismissed"} if edits is None else {"applied", "partial"}
        if review["state"] not in expected:
            raise MethodError("Missing review outcome", 409)
        return {**review, "ttx_ref": public_id_url(root.id, target_cls=TTX)}

    @classmethod
    def SET_REVIEW(cls, data, tx):
        """Compare and replace opaque decision state for the bound origin."""
        binding = current_review.get()
        if cls is not TTX or not binding:
            return tx.error("Unbound decision", 403)
        origin, pinned, root = binding
        if (
            origin != pinned
            or tx.source != origin.target or tx.target != origin.source
            or tx.meta.get("review") != origin.uuid
            or tx.meta.get("user") != origin.meta["user"]
        ):
            return tx.error("Unbound decision", 403)
        # 0. Each request starts with its own ready snapshot. A failed CAS
        # cannot acquire a competing decision's in-flight authority.
        previous = root.meta["review"]
        allowed = (
            {"dismissed"} if origin.data["edits"] is None
            else {"applying"} if previous["state"] == "ready"
            else {"applying", "applied", "partial"}
        )
        if (
            previous["state"] not in {"ready", "applying"}
            or data.get("state") not in allowed
        ):
            return tx.error("Review changed", 409)
        root._store_review(data)
        return {}

    def _store_review(self, review):
        """Compare and replace only this root's decision in one SQLite write."""
        if type(self) is not TTX:
            raise MethodError("Review unavailable", 403)
        try:
            with TTX.storage._connection(write=True) as conn:
                changed = conn.execute(
                    "UPDATE ttx SET meta=json_set(meta,'$.review',json(?)) "
                    "WHERE id=? AND source=? AND target=? AND name=? "
                    "AND user_owner=? AND kind='' AND archived=0 "
                    "AND json(meta)=json(?)",
                    (
                        json.dumps(review), self.id, self.source, self.target,
                        self.name, self.user_owner,
                        json.dumps(self.meta),
                    ),
                ).rowcount
                if changed != 1:
                    raise MethodError("Review changed", 409)
        except (sqlite3.Error, RuntimeError) as error:
            raise MethodError("Review could not be saved", 409) from error
        self.meta["review"] = deepcopy(review)
        TTX._publish_lifecycle("after_update", self.model_response())

    def _pending_review(self, uid, source):
        """Require a saved, active execution owned by the initiating user."""
        # 0. An inherited action cannot resolve a same-ID execution root.
        if type(self) is not TTX:
            raise MethodError("Review unavailable", 403)
        root = self.get(self.id)
        if (
            not root or root.user_owner != uid or root.source != source
            or root.target != self.target or root.name != self.name
        ):
            raise MethodError("Review unavailable", 403)
        # 1. A decision is the sole payload beside native TX transport
        # metadata. Every transition compares this entire admitted envelope.
        review = root.meta.get("review")
        if (
            root.kind or root.meta.keys() - {
                "review", "req", "seq", "stream", "stream_end", "error",
            }
            or not isinstance(review, dict) or review.get("state") != "ready"
        ):
            raise MethodError("No pending review", 409)
        return root

    def _saved_addr(self) -> str:
        """Require an existing row and use its canonical local identity."""
        # 0. Actor addresses can be overridden; stored graph links cannot.
        if type(self) is not TTX or self.id <= 0:
            raise ValueError("Queries require a saved TTX identity")
        if self.get(self.id) is None:
            raise ValueError("Canonical TTX no longer exists")
        return f"{self.__tablename__}/{self.id}"

    def threads(self) -> list[TTX]:
        """Return all direct outgoing rows; caller owns authorization."""
        # 0. Native storage binds the canonical local address as a value.
        return self.list(where={"source": self._saved_addr()})

    def history(self) -> list[TTX]:
        """Return all direct incoming rows; no ordering or recursion implied."""
        return self.list(where={"target": self._saved_addr()})


# Changelog
# - 2026-12-17: Resolve ordered references and settle via native scoped CRUD.
# - 2026-12-17: Add opt-in owner decisions for pinned operation proposals.
# - 2026-12-04: Select one archive state per read; keep exact-ID mutation
#   lookups and DM reopen available through separate archived lookups.
# - 2026-11-11: Accept any TTX parent/entry in ATTACH without input mutation;
#   retain Thread-only inbox state and non-Thread latest-preview membership.
#   Add same-signature native send with detached canonical instance sources;
#   retain class replies and reject routing paths that cannot qualify sources.
# - 2026-11-10:
#   - Accept only string response identity extras for native CRUD validation;
#     omit them from storage and rederive canonical response identity.
#   - Implement local OPEN_THREAD, attach/latest, owned send and read actions.
#   - Refresh direct root caches on child mutations without graph propagation.
#   - Keep caller metadata transient and use native Matrix send unchanged.
#   - Parameterize public dict returns for native object schema discovery.
#   - Decode raw stored archive booleans before dictionary-read visibility.
#   - Add archive/read state, detached raw extras and declared-field precedence.
#   - Filter archived reads before list counts; include archived mutation rows.
#   - Declare internal attach and lowercase messaging/read action stubs.
#   - Move Note/NoteMixin to note.py and Thread to thread.py;
#     retain canonical TTX operations and the shared kind registry here.
#   - Forward native LIST envelope predicates and ordering through canonical
#     storage while retaining typed kind-before-count restrictions.
# - 2026-11-09: Scaffold one canonical TTX table and non-storable Note/Thread
#   representations with explicit TX conversion and versioned content kinds.
#   Materialize storage defaults for native create/get/list consistency.
#   Share TTX inheritance, pack declared fields, guard typed storage misuse,
#   and query direct outgoing/incoming canonical local links.
#   Replace versioned kinds with self-describing class-name metadata; discover
#   local typed schemas and project create/get/save through canonical storage.
#   Reject undeclared payload keys and preserve canonical response identities.
#   Consolidate typed policies into TTX; Note and Thread inherit it directly.
#   Preserve required raw UUID/time and canonical native descriptor binding.
#   Persist strict kind on TTX; normalize wire metadata and reject conflicts.
#   Keep canonical metadata kind-free and pack kind only into TX transport.
#   Project typed list/update/delete through canonical storage; bind kind before
#   pagination and preserve native call shapes, counts and missing-row results.
#   Add explicit NoteMixin NOTE/NOTES with fresh host and action authorization;
#   use generic named-caller injection without Notes-specific actor handling.
#   Recheck public metadata; validate embedded models without FK hydration;
#   accept canonical content names alongside aliases during reconstruction.
#   Invalidate cached canonical schemas when newly declared kinds are added.
#   Document deferred excluded-content loss; retain Pydantic dump semantics.
#   Validate canonical embedded names recursively before typed construction;
#   preserve serializer include/exclude selections when sanitizing metadata.
#   Replace annotation prevalidation with structural alias-key translation;
#   preserve strict checks, field before validators and original scalar values.
#   Reject ambiguous union mappings, key collisions and alias-path synthesis.
#   Prefer active input aliases to preserve overlapping field-name snapshots;
#   retain canonical names when alias validation is explicitly disabled.
#   Remove alias translation and its reconstruction wrapper; field aliases
#   remain an unsupported content gap. Use ordinary model validation directly.
# - 2026-11-09: Remove _note_owner; rely on native action authorization and
#   trusted Python calls. Target self.addr without extra CRUD or host reloads.
# - 2026-12-23: Claim reviews and checkpoint independent domain TX replies.
# - 2026-12-23: Share canonical reads, writes and deletes across typed views.
# - 2026-12-23: Project canonical fields without intermediate transport TXs.
# - 2026-12-23: Bind canonical DM actions and preview updates to Thread.
# - 2026-12-23: Separate native tables and retain base-only execution actions.
# - 2026-12-23: Dispatch one review and acknowledge durable progress.
# - 2026-12-23: Separate execution actions from shared storage and transport.
# - 2026-12-23: Share text validation and reuse detached metadata dumps.
# - 2026-12-24: Store opaque decisions without interpreting domain receipts.
# - 2026-12-24: Pin complete review metadata and reject mixed-purpose roots.
# - 2026-12-24: Respect SQLite lease ownership during review writes.
