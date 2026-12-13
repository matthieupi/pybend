"""Opt-in links between saved local records. No file or agent dependency."""

from threading import RLock

from pydantic import Field

from n3tx_core.authorize import AccessContext, DefaultResolver
from n3tx_core.utils.registrar import registered_models
from .proto_model import ProtoModel, register_mixin
from .ref import Ref, local_ref_id, public_id_url


_lock = RLock()


def readable_document(doc, user):
    """Resolve a canonical local identity and recheck the stored record."""
    if isinstance(doc, ProtoModel):
        table = getattr(doc, "__tablename__", None)
        if registered_models.get(table) is not type(doc):
            raise ValueError("Unregistered document")
        doc = public_id_url(doc.id, target_cls=type(doc))
    if not isinstance(doc, str):
        raise ValueError("Expected a saved record or canonical reference")
    ref = Ref(doc)
    ident = local_ref_id(ref)
    if type(ident) is not int or not 0 < ident < 2**63:
        raise ValueError("Expected a local record reference")
    name = Ref.schema(ref)
    models = [m for m in registered_models.values()
              if m.__name__ == name and getattr(m, "__storable__", False)]
    if len(models) != 1 or public_id_url(ident, target_cls=models[0]) != doc:
        raise ValueError("Expected a registered canonical reference")
    source = models[0].get(ident)
    if source is None:
        raise ValueError("Missing document")
    DefaultResolver().authorize(AccessContext(user, "read", models[0], source))
    return ref


class DocumentableMixin:
    """DOCUMENT links one readable record to an editable saved host."""

    # Private storage: ordinary responses cannot authorize individual links.
    documents: list[Ref] = Field(
        default_factory=list, exclude=True, json_schema_extra={"readOnly": True},
    )

    def DOCUMENT(self, doc: Ref | ProtoModel, user: dict = None) -> Ref:
        """Persist a canonical link once; never trust an in-memory payload."""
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
        # Serialize cooperating appends, including calls on stale instances.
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
