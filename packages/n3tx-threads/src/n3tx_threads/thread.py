"""Thread — owner-local conversations registered at threads.

Thread owns pair selection, delivery, read state and the latest snapshot.
    Thread.OPEN_THREAD(peer, user=None) → owner root dictionary
    await root.MESSAGE(desc, user=None) → local root after Matrix dispatch
    root.MARK_READ(user=None) → updated root dictionary
    root.ATTACH(entry) → saved Message; root.history() → active Messages
Register Thread and Message with storage and User with ThreadedMixin on
Matrix. Authorize actions explicitly. Preview updates and delivery are
separate writes; never replay automatically after a lost response.
    opened = Thread.OPEN_THREAD("users/2", user=trusted_caller)
    sent = await Thread.get(opened["id"]).MESSAGE("Hi", user=trusted_caller)"""

from __future__ import annotations

from copy import deepcopy
import re
from typing import Optional

from pydantic import Field, JsonValue

from n3tx_actors.actor import Actor
from n3tx_actors.tx import TX
from n3tx_core.authorize import NEVER
from n3tx_core.utils.decorators import expose_route
from n3tx_core.utils.erroring import MethodError
from n3tx_core.utils.registrar import registered_models

from .message import Message
from .ttx import _Envelope, _caller


class Thread(_Envelope, auto_register=False):
    """Private conversation view directed from peer to local owner."""

    __tablename__ = "threads"
    __access__ = {"*": NEVER}
    name: str = "THREAD"
    kind: str = Field(default="Thread", strict=True)
    latest: Optional[dict[str, JsonValue]] = None

    @staticmethod
    def _peer(address: str, users: type, owner_id: int) -> int:
        """Require a distinct saved local peer without remote resolution."""
        if not isinstance(address, str) or not re.fullmatch(
            r"users/[1-9][0-9]{0,18}", address,
        ):
            raise MethodError("Peer must be a local users/id address", 400)
        peer_id = int(address.removeprefix("users/"))
        if peer_id > 2**63 - 1:
            raise MethodError("Peer ID is out of range", 400)
        if users.get(peer_id) is None:
            raise MethodError("Peer is unavailable", 404)
        if peer_id == owner_id:
            raise MethodError("A conversation requires a different peer", 400)
        return peer_id

    @classmethod
    def _pair(cls, owner_id: int, peer: str) -> Thread:
        """Prefer an active pair; lookup and creation are not atomic."""
        # 0. A pair belongs to one participant, not both endpoints.
        pair = {
            "source": peer, "target": f"users/{owner_id}",
            "user_owner": owner_id,
        }
        for archived in (False, True):
            page = cls.list(where=pair, archived=archived, limit=1)
            if page["data"]:
                return page["data"][0]
        return cls.create(cls(**pair))

    @classmethod
    @expose_route("/open_thread", methods=["POST"])
    def OPEN_THREAD(
        cls, peer: str, user: dict | None = None,
    ) -> dict[str, object]:
        """Open the caller's pair without clearing its read state."""
        users, owner_id, _ = _caller(user)
        cls._peer(peer, users, owner_id)
        root = cls._pair(owner_id, peer)
        if root.archived:
            root = root.update({"archived": False})
        return root.model_response()

    def _owned(self, user: dict | None) -> tuple[Thread, int]:
        """Recheck the saved owner and peer even without HTTP policy."""
        users, owner_id, owner = _caller(user)
        root = self._stored(self.id) if self.id > 0 else None
        if root is None:
            raise MethodError("A saved Thread root is required", 404)
        if root.user_owner != owner_id or root.target != owner:
            raise MethodError("Thread ownership is required", 403)
        return root, self._peer(root.source, users, owner_id)

    @expose_route("/mark_read", methods=["POST"])
    def MARK_READ(self, user: dict | None = None) -> dict[str, object]:
        """Mark only the caller's root read, leaving its children unchanged."""
        root, _ = self._owned(user)
        return root.update({"status": "READ"}).model_response()

    @expose_route("/message", methods=["POST"])
    async def MESSAGE(
        self, desc: str, user: dict | None = None,
    ) -> dict[str, object]:
        """Save the sender copy, dispatch once and confirm local state."""
        # 0. Reject missing routing or invalid content before saving.
        root, peer_id = self._owned(user)
        router = Actor.root()
        users = registered_models["users"]
        if router is None or router.children.get("users") is not users:
            raise MethodError("Local User actor is unavailable", 503)
        message = Message(source=root.target, target=root.source, desc=desc)
        root.ATTACH(message)
        # 1. Direct Matrix routing preserves the logical User source.
        await router.send(TX(
            "MESSAGE", source=message.source, target="users",
            data={
                "id": peer_id, "desc": message.desc,
                "uuid": message.uuid, "timestamp": message.timestamp,
            },
            uuid=message.uuid, timestamp=message.timestamp,
            meta={"user": deepcopy(user)},
        ))
        return self._stored(root.id).model_response()

    def ATTACH(self, entry: Message) -> Message:
        """Store a detached child and reopen its owner's conversation."""
        # 0. Clone only declared fields, never the actor's live routing state.
        root = self._stored(self.id) if self.id > 0 else None
        if root is None or type(entry) is not Message:
            raise MethodError("A saved Thread and Message are required", 400)
        inbound = entry.source != root.target
        fields = entry._storage_dict()
        fields["meta"].pop("user", None)
        fields.update(
            id=0, target=f"{root.__tablename__}/{root.id}",
            user_owner=root.user_owner,
            archived=False, status="UNREAD" if inbound else "READ",
        )
        saved = Message.create(Message(**fields))
        # 1. Sending never acknowledges unread inbound messages.
        changes = {"archived": False, "latest": saved.model_dump(mode="json")}
        if inbound:
            changes["status"] = "UNREAD"
        root.update(changes)
        return saved

    def history(self) -> list[Message]:
        """Read this saved participant's active messages, not execution TXs."""
        root = self.get(self.id) if self.id > 0 else None
        if root is None:
            raise ValueError("A saved active Thread is required")
        return Message.list(where={
            "target": f"{root.__tablename__}/{root.id}",
            "user_owner": root.user_owner,
        })

    @classmethod
    def _refresh_latest(cls, target: str, owner: int | None) -> None:
        """Rebuild only the immediate root's preview, even in the archive."""
        # 0. Only canonical local root links can invalidate a preview.
        table, _, key = target.partition("/")
        if table != cls.__tablename__ or not re.fullmatch(
            r"[1-9][0-9]{0,18}", key,
        ):
            return
        root_id = int(key)
        if root_id > 2**63 - 1:
            return
        root = cls._stored(root_id)
        if root is None or root.user_owner != owner:
            return
        # 1. After edits or removal, select the newest active direct child.
        rows = Message.list(
            where={"target": target, "user_owner": root.user_owner},
            order_desc="timestamp", limit=1,
        )["data"]
        latest = rows[0].model_dump(mode="json") if rows else None
        root.update({"latest": latest})


# Changelog (Python has no block-comment syntax).
# - 2026-11-10: Document inherited messaging behavior and peer/owner direction.
# - 2026-11-10: Add embedded latest snapshot and inherit messaging contracts.
# - 2026-11-10: Move Thread from ttx without behavior changes.
# - 2026-12-23: Select the canonical owner-peer pair before DM attachment.
# - 2026-12-23: Own local DM delivery, read state and materialized previews.
# - 2026-12-23: Expose DM actions on Thread and embed native Message snapshots.
# - 2026-12-23: Own DM policies independently of execution actions.
