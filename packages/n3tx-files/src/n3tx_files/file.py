"""File — scoped attachment metadata, backed by a registered FileStore.

Upload accepts a saved parent. Its current read and update rules govern
members, scoped pages, references and bytes. Local paths stay in Python.
configure_file_store(store) sets the process store; get_file_store() reads it.
Register File with the app to mount the byte routes. Resolve metadata with
await File.resolve(ref, user=caller) before requesting local access."""

from __future__ import annotations

from typing import ClassVar

from pydantic import ConfigDict, Field

from n3tx_actors.models.actor_model import ActorModel
from n3tx_actors.tx import TX
from n3tx_core import Ref, ScopedMixin
from n3tx_core.authorize import (
    ANYONE, AUTHENTICATED, AccessContext, AccessDenied, DefaultResolver,
)
from n3tx_core.utils.decorators import expose_route
from n3tx_core.utils.erroring import MethodError

from .address import file_id_from_ref
from .config import FILE_STORE_DIR
from .store import FileStore, LocalFileStore


_file_store: FileStore | None = None
_resolver = DefaultResolver()


def configure_file_store(store: FileStore) -> None:
    """Set the process-wide file byte store used by File methods."""

    global _file_store
    _file_store = store


def get_file_store() -> FileStore:
    """Return the configured byte store or create the local default."""

    global _file_store
    if _file_store is None:
        _file_store = LocalFileStore(FILE_STORE_DIR)
    return _file_store


class File(ScopedMixin, ActorModel):
    """A saved attachment whose uploader is attribution, not an access grant."""

    __tablename__ = "files"
    __storable__ = True
    model_config = ConfigDict(json_encoders={Ref: str})
    __protected_fields__ = ScopedMixin.__protected_fields__ | {
        "user_owner", "storage_key", "sha256", "size", "public",
    }
    __access__ = {
        **ScopedMixin.__access__,
        "upload": AUTHENTICATED & ScopedMixin.__access__["update"],
    }
    __ui__: ClassVar[dict] = {
        "field_order": [
            "filename",
            "content_type",
            "size",
            "sha256",
            "origin",
            "scope",
            "meta",
        ],
        "renderer": {"item": "ntx-item", "list": "ntx-list"},
    }

    filename: str = Field(
        min_length=1, description="Original or display filename",
    )
    content_type: str = Field(default="application/octet-stream")
    size: int = Field(default=0, ge=0)
    sha256: str = Field(default="")
    storage_key: str = Field(default="")
    origin: str | None = Field(default=None)
    user_owner: int | None = Field(default=None)
    meta: dict = Field(default_factory=dict)

    @classmethod
    def handler_crud(cls, tx: TX):
        """Keep direct Matrix calls within the same bounds as HTTP."""
        # 0. Files treat even internal calls without a caller as anonymous.
        if tx.meta.get("user") is None:
            tx.meta["user"] = {}
        # 1. Actor updates bypass the generated HTTP protected-field strip.
        if (
            tx.name.lower() == "update"
            and cls.__protected_fields__.intersection(tx.data or {})
        ):
            return tx.error("Protected file metadata", code=403)
        return super().handler_crud(tx)

    @classmethod
    def register_extra_routes(cls, router, *, tag: str) -> None:
        """Mount package-owned byte routes for this File model."""

        from .routes import register_file_routes

        register_file_routes(router, cls, tag=tag)

    @classmethod
    @expose_route("/resolve", methods=["POST"], access=ANYONE)
    async def resolve(cls, ref: str, user=None):
        """Resolve a canonical local File URL into an authorized record."""
        # 0. Use only the submitted identity, never submitted metadata.
        try:
            file_id = file_id_from_ref(ref)
        except ValueError as exc:
            raise MethodError(str(exc), 400) from exc

        file = cls.get(file_id)
        if not file:
            raise MethodError("File not found", 404)
        # 1. Resolve authorization on the current parent of the stored row.
        try:
            _resolver.authorize(
                AccessContext(
                    user=user or {},
                    action="read",
                    model_class=cls,
                    resource=file,
                )
            )
        except AccessDenied as exc:
            raise MethodError(str(exc), 403) from exc

        return file

    async def ensure_local(self, user=None) -> dict:
        """Return the authorized stored path to trusted Python code only."""
        # 0. A stale or fabricated instance must not choose the storage key.
        file = await self.resolve(Ref.url(self), user=user)
        store = get_file_store()
        if not isinstance(store, LocalFileStore):
            raise RuntimeError("ensure_local requires a local file store")
        # 1. Resolve the verified record in the configured provider.
        path = store.path_for(file.storage_key)
        if not path.is_file():
            raise FileNotFoundError(file.storage_key)
        return {
            "path": str(path),
            "sha256": file.sha256,
            "size": file.size,
        }


# Changelog
# - 2026-12-13: Bind file permissions to a saved scope and keep paths local.
#   Apply list, caller and protected-field constraints to raw actor CRUD.
# - 2026-12-23: Use ActorModel's caller-bound LIST authorization.
