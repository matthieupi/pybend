"""Check canonical File resolution and Python-only local byte access."""

from pathlib import Path

import pytest

from n3tx_core.models.ref import public_id_url
from n3tx_core.utils.erroring import MethodError
from n3tx_files import File, get_file_store

from .scopes import Parent, file_client


@pytest.fixture
def parent(tmp_path):
    """Register a local scope and persist its private parent."""
    file_client(tmp_path)
    return Parent(user_owner=1).save()


def _create_file(parent, **overrides):
    """Save a scoped record with optional real byte metadata."""
    data = {
        "scope": public_id_url(parent),
        "filename": "sample.txt",
        "content_type": "text/plain",
        "size": 5,
        "sha256": "abc",
        "storage_key": "ab/abc",
        "user_owner": 1,
    }
    data.update(overrides)
    return File.create(File(**data))


@pytest.mark.asyncio
async def test_resolve_returns_file_for_canonical_url(parent):
    """An authorized File URL resolves to the saved record."""
    # 0. Obtain the canonical upload identity.
    created = _create_file(parent)
    ref = created.model_response()["$id"]
    # 1. Authorize the caller against the saved parent.
    resolved = await File.resolve(ref, user={"user_id": 1, "role": "user"})
    assert resolved.id == created.id
    assert resolved.filename == "sample.txt"


@pytest.mark.asyncio
async def test_resolve_rejects_invalid_address(parent):
    """Relative File URLs cannot identify a local record."""
    with pytest.raises(MethodError) as exc:
        await File.resolve("/File/1", user={"user_id": 1})

    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_resolve_rejects_missing_file(parent):
    """A syntactically valid identity must still name an existing file."""
    ref = public_id_url(999, target_cls=File)
    with pytest.raises(MethodError) as exc:
        await File.resolve(ref, user={"user_id": 1})

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_resolve_enforces_read_access(parent):
    """Resolve canonical identities against the current parent every time."""
    # 0. Start with a private record and a fabricated public scope.
    created = _create_file(parent)
    other = Parent(user_owner=2, visibility="public").save()
    forged = created.model_copy(update={
        "filename": "forged.txt",
        "scope": public_id_url(other),
    })
    # 1. Only the stored parent can grant access to the stored filename.
    for ref in (public_id_url(created), forged.model_response(), forged):
        result = await File.resolve(ref, user={"user_id": 1})
        assert result.filename == created.filename
        for user in (None, {"user_id": 2, "role": "admin"}):
            with pytest.raises(MethodError) as exc:
                await File.resolve(ref, user=user)
            assert exc.value.status_code == 403
    # 2. A public parent enables anonymous resolution until it disappears.
    parent.update({"visibility": "public"})
    assert (await File.resolve(public_id_url(created))).id == created.id
    Parent.delete(parent.id)
    with pytest.raises(MethodError) as exc:
        await File.resolve(public_id_url(created), user={"user_id": 1})
    assert exc.value.status_code in (403, 404)


@pytest.mark.asyncio
async def test_ensure_local_rechecks_parent_and_key(parent):
    """Local path lookup reloads both the byte key and read permission."""
    # 0. Keep a stale instance with an untrusted key for real stored bytes.
    stat = await get_file_store().put_stream(b"hello")
    created = _create_file(parent, storage_key=stat.key, sha256=stat.sha256)
    stale = created.model_copy(update={"storage_key": "forged"})
    # 1. The authorized reader gets the persisted file, not the supplied key.
    local = await stale.ensure_local(user={"user_id": 1})
    assert Path(local["path"]).read_bytes() == b"hello"
    # 2. Revoking parent access invalidates the same Python object.
    parent.update({"user_owner": 2})
    with pytest.raises(MethodError) as exc:
        await stale.ensure_local(user={"user_id": 1})
    assert exc.value.status_code == 403


# Changelog
# - 2026-12-13: Recheck parent permissions on canonical and local resolution.
