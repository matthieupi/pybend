"""Verify scoped uploads and downloads through a two-node test gateway."""

from __future__ import annotations

from typing import ClassVar

from fastapi import APIRouter, File as FastAPIFile, HTTPException, UploadFile
from fastapi.responses import Response
from fastapi.testclient import TestClient

from n3tx_core.app import create_app
from n3tx_core.authorize import ANYONE
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.models.ref import public_id_url
from n3tx_core.storage.sqlite_storage import SQLiteStorage

from .scopes import Parent, auth, file_client


NODE_SECRET = "test-secret-for-two-node-files-flow-32-bytes"


class StorageNodeClient:
    """Test seam representing an app node's client for a storage node."""

    def __init__(self, client: TestClient, headers: dict[str, str], scope: str):
        """Bind the gateway to its storage identity and saved scope."""
        self.client = client
        self.headers = headers
        self.scope = scope

    def upload(self, upload: UploadFile) -> dict:
        """Upload into the storage node's own parent scope."""
        # 0. Forward the multipart content with the storage credentials.
        content = upload.file.read()
        response = self.client.post(
            "/files/upload",
            data={"scope": self.scope},
            files={
                "upload": (
                    upload.filename,
                    content,
                    upload.content_type or "application/octet-stream",
                )
            },
            headers=self.headers,
        )
        # 1. Return metadata only after a successful upload.
        if response.status_code != 201:
            raise HTTPException(response.status_code, detail=response.text)
        return response.json()

    def download(self, file_id: int) -> Response:
        """Read bytes under the same storage identity as the upload."""
        # 0. Authenticate the storage request independently of the gateway.
        response = self.client.get(
            f"/files/{file_id}/download", headers=self.headers,
        )
        if response.status_code != 200:
            raise HTTPException(response.status_code, detail=response.text)
        # 1. Forward the returned bytes and content headers.
        return Response(
            content=response.content,
            media_type=response.headers.get(
                "content-type", "application/octet-stream",
            ),
            headers={
                "Content-Length": response.headers.get(
                    "content-length", str(len(response.content)),
                ),
                "ETag": response.headers.get("etag", ""),
            },
        )


class AppFileGateway(ProtoModel):
    """Test-only app-node gateway that delegates file bytes to storage node."""

    __tablename__: ClassVar[str] = "app_file_gateway"
    __storable__: ClassVar[bool] = False
    __access__: ClassVar[dict] = {"*": ANYONE}
    storage_node: ClassVar[StorageNodeClient | None] = None

    @classmethod
    def register_extra_routes(cls, router: APIRouter, *, tag: str) -> None:
        """Expose the two forwarding routes on the application node."""
        # 0. Send uploads to the configured storage node.
        @router.post("/app/files/upload", tags=[tag], status_code=201)
        async def upload_to_storage_node(upload: UploadFile = FastAPIFile(...)):
            """Forward the multipart upload."""
            if cls.storage_node is None:
                raise HTTPException(503, detail="Storage node unavailable")
            return cls.storage_node.upload(upload)

        # 1. Download using the storage node's saved identifier.
        @router.get("/app/files/{id:int}/download", tags=[tag])
        async def download_from_storage_node(id: int):
            """Forward the storage response."""
            if cls.storage_node is None:
                raise HTTPException(503, detail="Storage node unavailable")
            return cls.storage_node.download(id)


def _nodes(tmp_path):
    """Build storage last so its parent stays in the process-wide registry."""
    # 0. Mount gateway routes before registering storage models.
    app = create_app(
        models=[AppFileGateway],
        storage=SQLiteStorage(str(tmp_path / "app.db")),
        static_dir=None,
        jwt_secret=NODE_SECRET,
    )
    # 1. Bind the gateway to a real parent saved on the storage node.
    storage = file_client(tmp_path)
    scope = public_id_url(Parent(user_owner=1).save())
    node = StorageNodeClient(storage, auth(1), scope)
    AppFileGateway.storage_node = node
    return TestClient(app), node


def test_app_node_upload_saves_file_on_storage_node(tmp_path):
    """The gateway returns metadata for the storage node's parent."""
    # 0. Upload through the application node.
    app_client, node = _nodes(tmp_path)
    response = app_client.post(
        "/app/files/upload",
        files={"upload": ("remote.txt", b"stored remotely", "text/plain")},
    )

    assert response.status_code == 201
    uploaded = response.json()
    assert uploaded["scope"] == node.scope
    assert uploaded["filename"] == "remote.txt"
    assert uploaded["size"] == len(b"stored remotely")

    # 1. Verify the bytes directly as the storage caller.
    storage_download = node.client.get(
        f"/files/{uploaded['id']}/download", headers=node.headers,
    )
    assert storage_download.status_code == 200
    assert storage_download.content == b"stored remotely"


def test_app_node_download_loads_file_from_storage_node(tmp_path):
    """The gateway can fetch the private bytes it uploaded."""
    # 0. Save an object through the gateway.
    app_client, _ = _nodes(tmp_path)
    upload = app_client.post(
        "/app/files/upload",
        files={"upload": ("remote.txt", b"loaded from storage", "text/plain")},
    )
    assert upload.status_code == 201
    file_id = upload.json()["id"]
    # 1. Check the second hop also uses the storage identity.
    response = app_client.get(f"/app/files/{file_id}/download")

    assert response.status_code == 200
    assert response.content == b"loaded from storage"
    assert response.headers["content-type"].startswith("text/plain")


# Changelog
# - 2026-12-13: Keep the storage registry, scope and JWT on both hops.
