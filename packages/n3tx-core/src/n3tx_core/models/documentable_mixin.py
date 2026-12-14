"""Opt-in links between saved local records. No file or agent dependency."""

from threading import RLock

from pydantic import Field

from n3tx_core.authorize import AccessContext, DefaultResolver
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

    def DOCUMENT(self, doc: Ref | ProtoModel, user: dict = None) -> Ref:
        """Persist a canonical link once; never trust an in-memory payload."""
        # 0. Require a caller and a registered host.
        if (
            not isinstance(user, dict) or type(user.get("user_id")) is not int
            or user["user_id"] <= 0
        ):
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
