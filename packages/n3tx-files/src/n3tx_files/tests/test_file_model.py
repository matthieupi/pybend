"""Verify the scoped File schema and safe SQLite registration."""

import sqlite3
from contextlib import closing

import pytest

from n3tx_actors import TX
from n3tx_core.models.ref import public_id_url
from n3tx_core.storage.sqlite_storage import SQLiteStorage
from n3tx_core.utils.registrar import register_model
from n3tx_files import File

from .scopes import Parent, file_client


def test_file_schema_exposes_metadata_contract():
    """Publish a required scope and scoped listing, never a local path."""
    schema = File.schema()

    assert schema["__name__"] == "File"
    assert schema["__tablename__"] == "files"
    assert "filename" in schema["properties"]
    assert "storage_key" in schema["properties"]
    assert "scope" in schema["required"]
    assert "public" not in schema["properties"]
    assert "resolve" in schema["methods"]
    assert "for_scope" in schema["methods"]
    assert "ensure_local" not in schema["methods"]


def test_file_model_stores_metadata_not_bytes(tmp_path):
    """File metadata references its saved parent and separately stored bytes."""
    # 0. Give the metadata a resolvable local parent.
    file_client(tmp_path)
    scope = public_id_url(Parent(user_owner=1).save())
    file = File(
        scope=scope,
        filename="sample.txt",
        content_type="text/plain",
        size=12,
        sha256="abc",
        storage_key="ab/abc",
    )

    # 1. Check the wire value without embedding the referenced object.
    data = file.model_dump()
    assert data["scope"] == scope
    assert data["filename"] == "sample.txt"
    assert data["storage_key"] == "ab/abc"
    assert "bytes" not in data
    assert "content" not in data


def test_raw_file_crud_enforces_scope(tmp_path):
    """Raw actor calls cannot widen lists or skip member and write guards."""
    # 0. Persist a private record without relying on HTTP interception.
    file_client(tmp_path)
    scope = public_id_url(Parent(user_owner=1).save())
    file = File(scope=scope, filename="private", storage_key="ab/abc").save()
    editor = {"user": {"user_id": 1}}
    # 1. Raw LIST cannot assume the caller supplied a restrictive SQL filter.
    for meta in ({}, {**editor, "sql_filter": ("1=1", [])}):
        result = File.handler_crud(TX("LIST", "test", "files", meta=meta))
        if isinstance(result, TX):
            assert result.is_error and 400 <= result.data["code"] < 500
        else:
            assert result == []
    # 2. No caller and an unrelated caller both lack parent read access.
    for meta in ({}, {"user": {"user_id": 2}}):
        result = File.handler_crud(
            TX("GET", "test", "files", {"id": file.id}, meta),
        )
        assert isinstance(result, TX) and result.is_error
        assert result.data["code"] in (401, 403)
    # 3. A parent editor still cannot select the byte key or another scope.
    other = public_id_url(Parent(user_owner=1).save())
    for patch in ({"storage_key": "forged"}, {"scope": other}):
        data = {"id": file.id, **patch}
        result = File.handler_crud(TX("UPDATE", "test", "files", data, editor))
        assert isinstance(result, TX) and result.is_error
        assert 400 <= result.data["code"] < 500
        stored = File.get(file.id)
        assert (stored.scope, stored.storage_key) == (scope, "ab/abc")


def test_registration_indexes_scope(tmp_path):
    """Scope lookup has an index with scope as its leading column."""
    # 0. Register with the standard file-backed SQLite backend.
    path = tmp_path / "indexed.db"
    register_model(File, storage=SQLiteStorage(str(path)))
    # 1. Inspect index columns without assuming an implementation name.
    with closing(sqlite3.connect(path)) as db:
        index = db.execute(
            "SELECT 1 FROM pragma_index_list('files') AS idx "
            "JOIN pragma_index_info(idx.name) AS col "
            "ON col.seqno = 0 AND col.name = 'scope'"
        ).fetchone()
        assert index is not None


def test_registration_preserves_legacy_files(tmp_path):
    """Refuse legacy public records before automatic schema reconciliation."""
    # 0. Reproduce the previous stock layout, including a saved byte key.
    path = tmp_path / "legacy.db"
    with closing(sqlite3.connect(path)) as db:
        db.executescript(
            "CREATE TABLE files (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "image TEXT, filename TEXT, content_type TEXT, size INTEGER, "
            "sha256 TEXT, storage_key TEXT, origin TEXT, public TEXT, "
            "user_owner TEXT, meta TEXT);"
            "INSERT INTO files (filename, storage_key, public, user_owner) "
            "VALUES ('old.txt', 'ab/abc', '1', '1');"
        )
        columns = db.execute("PRAGMA table_info(files)").fetchall()
        records = db.execute("SELECT * FROM files").fetchall()
    # 1. Even default auto-migration must stop before adding or dropping fields.
    with pytest.raises((ValueError, RuntimeError)):
        register_model(File, storage=SQLiteStorage(str(path)))
    # 2. Reopen the database to verify both schema and data survived.
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA table_info(files)").fetchall() == columns
        assert db.execute("SELECT * FROM files").fetchall() == records


# Changelog
# - 2026-12-13: Pin required scope, lookup index and legacy data refusal.
# - 2026-12-13: Check raw File CRUD without the HTTP actor interceptor.
