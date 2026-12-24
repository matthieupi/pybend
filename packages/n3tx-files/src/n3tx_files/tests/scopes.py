"""Shared local parent, caller and storage fixtures for File tests."""

from fastapi.testclient import TestClient

from n3tx_actors.models.actor_model import ActorModel
from n3tx_core.app import create_app
from n3tx_core.authorize import NEVER, OWNER, Where, create_token
from n3tx_core.storage.sqlite_storage import SQLiteStorage
from n3tx_files import File, LocalFileStore, configure_file_store


class Parent(ActorModel, auto_register=False):
    """Only the owner edits; visibility controls additional readers."""

    __tablename__ = "parents"
    __storable__ = True
    __access__ = {
        "*": NEVER,
        "read": OWNER | Where(visibility="public"),
        "update": OWNER,
    }
    user_owner: int
    visibility: str = "private"


def file_client(tmp_path, *models, routing="direct"):
    """Build a fresh app with isolated metadata and byte storage."""
    # 0. Install the local provider before mounting upload routes.
    configure_file_store(LocalFileStore(tmp_path / "blobs"))
    # 1. Register the parent so canonical local scopes can resolve.
    app = create_app(
        models=[Parent, File, *models],
        storage=SQLiteStorage(str(tmp_path / "files.db")),
        routing=routing,
        static_dir=None,
        jwt_secret="test-secret-for-n3tx-files-routes-32-bytes",
    )
    return TestClient(app)


def auth(user_id, role="user"):
    """Sign a synthetic identity with the active app's JWT secret."""
    token = create_token(user_id, f"user{user_id}@example.com", role)
    return {"x-access-token": token}


# Changelog
# - 2026-12-13: Share scoped File setup across direct and actor tests.
