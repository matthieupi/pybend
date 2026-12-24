"""DocumentableMixin — own saved local links via __documentable__.

DOCUMENT(doc: Ref | ProtoModel, user: dict = None) -> Ref
readable_document(doc, user) -> Ref checks the current source without writing.
handler_crud(tx) adapts internal actor requests {id, doc} to {ref} or TX
errors; other requests continue through the model's native dispatch.

Set __documentable__ = True on a registered storable host. A trusted caller
must be able to document the host and read the source. The host stores each
link once under a process-local lock; no HTTP action is exposed.

    ref = host.DOCUMENT(paper, user=caller)
    print(str(ref))"""

import logging
from threading import RLock

from pydantic import Field

from n3tx_core.authorize import AccessContext, AccessDenied, DefaultResolver
from n3tx_core.utils.descriptors import fullmethod
from n3tx_core.utils.erroring import MethodError
from n3tx_core.utils.registrar import local_record, registered_models
from .proto_model import ProtoModel, register_mixin
from .ref import Ref, public_id_url


_lock = RLock()


def readable_document(doc, user):
    """Resolve a canonical local identity and recheck the stored record."""
    # 0. A supplied instance identifies a record, not its current state.
    if isinstance(doc, ProtoModel):
        table = getattr(doc, "__tablename__", None)
        if registered_models.get(table) is not type(doc):
            raise ValueError("Unregistered document")
        doc = public_id_url(doc.id, target_cls=type(doc))
    # 1. Check the live source before disclosing its reference.
    source = local_record(doc)
    DefaultResolver().authorize(
        AccessContext(user, "read", type(source), source)
    )
    return Ref(doc)


class DocumentableMixin:
    """DOCUMENT links one readable record to an editable saved host."""

    # Private storage: ordinary responses cannot authorize individual links.
    documents: list[Ref] = Field(
        default_factory=list, exclude=True,
        json_schema_extra={"readOnly": True},
    )

    @staticmethod
    def _valid_document_caller(user) -> bool:
        """Require a positive integer identity before resolving a host."""
        return (
            isinstance(user, dict) and type(user.get("user_id")) is int
            and user["user_id"] > 0
        )

    @fullmethod
    def handler_crud(target, tx):
        """Bind exact internal DOCUMENT requests to a saved class member."""
        # 0. Other operations retain their native class or instance binding.
        if tx.name != "DOCUMENT":
            return super().handler_crud(tx)
        if (
            not isinstance(target, type)
            or not getattr(target, "__documentable__", False)
            or not getattr(target, "__storable__", False)
            or tx.target != target.__tablename__
            or registered_models.get(tx.target) is not target
        ):
            return tx.error("Unsupported DOCUMENT target", 403)
        # 1. Reject untrusted metadata or body identity before any lookup.
        user = tx.meta.get("user")
        if not DocumentableMixin._valid_document_caller(user):
            return tx.error("DOCUMENT requires a caller", 403)
        data = tx.data
        if (
            not isinstance(data, dict) or data.keys() != {"id", "doc"}
            or type(data["id"]) is not int or not 0 < data["id"] < 2**63
            or not isinstance(data["doc"], str)
        ):
            return tx.error("Invalid DOCUMENT request", 422)
        # 2. Preserve application overrides and native source checks.
        try:
            host = target.get(data["id"])
            if type(host) is not target or host.id != data["id"]:
                return tx.error("Missing document host", 404)
            ref = host.DOCUMENT(data["doc"], user=user)
            return {"ref": str(ref)}
        except (AccessDenied, PermissionError):
            return tx.error("DOCUMENT denied", 403)
        except MethodError as error:
            return tx.exception(error)
        except ValueError:
            return tx.error("Invalid document reference", 422)
        except Exception:
            logging.getLogger(__name__).exception(
                "DOCUMENT failed on %s", tx.target,
            )
            return tx.error("DOCUMENT failed")

    def DOCUMENT(self, doc: Ref | ProtoModel, user: dict = None) -> Ref:
        """Persist a canonical link once; never trust an in-memory payload."""
        # 0. Require a caller and a registered host.
        if not DocumentableMixin._valid_document_caller(user):
            raise PermissionError("DOCUMENT requires a caller")
        cls = type(self)
        if (
            not getattr(cls, "__storable__", False) or self.id <= 0
            or registered_models.get(cls.__tablename__) is not cls
        ):
            raise ValueError("DOCUMENT requires a saved host")
        # 1. Serialize cooperating appends, including stale instances.
        with _lock:
            host = cls.get(self.id)
            if host is None:
                raise ValueError("Missing document host")
            resolver = DefaultResolver()
            access = getattr(cls, "__access__", {}) or {}
            action = "DOCUMENT" if "DOCUMENT" in access else "update"
            resolver.authorize(AccessContext(user, action, cls, host))
            ref = readable_document(doc, user)
            host._store_document(ref, user=user)
            if "documents" in cls.model_fields:
                self.documents = host.documents
        return ref

    def _store_document(self, ref: Ref, *, user: dict) -> None:
        """Store the link once; a host with a private relation can override."""
        if ref not in self.documents:
            self.documents = [*self.documents, ref]
            cls = type(self)
            cls.storage.update(cls, self.id, {"documents": self.documents})


register_mixin("__documentable__", DocumentableMixin)


# Changelog
# - 2026-12-13: Resolve document sources through the shared local registry.
# - 2026-12-24: Bind internal actor requests at the opted-in capability.
