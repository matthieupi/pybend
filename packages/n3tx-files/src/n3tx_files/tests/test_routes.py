"""Exercise parent-scoped File access through both HTTP dispatch modes."""

import pytest

from n3tx_core.authorize import ANYONE, AUTHENTICATED, OWNER
from n3tx_core.models.ref import public_id_url
from n3tx_files import File

from .scopes import Parent, auth, file_client


class SignedParent(Parent, auto_register=False):
    """Member reads require authentication regardless of list SQL."""

    __tablename__ = "signed_parents"
    __access__ = {"read": AUTHENTICATED, "update": OWNER}


@pytest.fixture(params=["direct", "actor"])
def client(tmp_path, request):
    """Exercise the same File API in each routing mode."""
    return file_client(tmp_path, SignedParent, routing=request.param)


@pytest.fixture
def parent(client):
    """Save a private parent in this client's database."""
    return Parent(user_owner=1).save()


def _upload(client, scope, headers, content=b"hello files"):
    """Submit the multipart upload, optionally omitting its scope."""
    return client.post(
        "/files/upload",
        data={"scope": scope} if scope is not None else {},
        files={"upload": ("hello.txt", content, "text/plain")},
        headers=headers,
    )


@pytest.fixture
def uploaded(client, parent):
    """Save real bytes under the private parent as its editor."""
    response = _upload(client, public_id_url(parent), auth(1))
    assert response.status_code == 201, response.text
    return response.json()


def test_upload_requires_authentication(client, parent, monkeypatch):
    """Even a parent open for updates cannot grant anonymous uploads."""
    # 0. Isolate the upload login requirement from parent authorization.
    monkeypatch.setitem(Parent.__access__, "update", ANYONE)
    # 1. A valid parent alone cannot establish the uploader's identity.
    response = _upload(client, public_id_url(parent), {})
    assert response.status_code in (401, 403)


def test_upload_requires_saved_local_scope(client, parent):
    """Reject absent, relative, foreign, unregistered and missing targets."""
    # 0. A matching numeric ID cannot substitute for the canonical URL.
    local = public_id_url(parent)
    for scope in (
        None,
        f"/Parent/{parent.id}",
        f"https://remote.invalid/Parent/{parent.id}",
        local.replace("/Parent/", "/Unknown/"),
        public_id_url(999, target_cls=Parent),
    ):
        response = _upload(client, scope, auth(1))
        assert 400 <= response.status_code < 500, scope
    # 1. No rejected request may leave a metadata record.
    assert File.list() == []


def test_upload_creates_file_metadata_and_stores_bytes(uploaded, parent):
    """Upload derives provenance from the JWT and binds the saved scope."""
    assert uploaded["scope"] == public_id_url(parent)
    assert uploaded["filename"] == "hello.txt"
    assert uploaded["content_type"] == "text/plain"
    assert uploaded["size"] == len(b"hello files")
    assert uploaded["user_owner"] == 1
    assert uploaded["$schema"].endswith("/File")
    assert "public" not in uploaded


def test_download_streams_file_bytes(client, uploaded):
    """A parent reader can download the complete stored object."""
    response = client.get(f"/files/{uploaded['id']}/download", headers=auth(1))
    assert response.status_code == 200
    assert response.content == b"hello files"
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["content-length"] == str(len(b"hello files"))


def test_download_supports_inclusive_byte_ranges(client, parent):
    """Range reads keep their inclusive bounds for authorized callers."""
    # 0. Upload a known sequence under the private parent.
    upload = _upload(client, public_id_url(parent), auth(1), b"0123456789")
    assert upload.status_code == 201
    file_id = upload.json()["id"]
    # 1. Request a bounded range via the class-name alias.
    response = client.get(
        f"/File/{file_id}/download",
        headers={**auth(1), "range": "bytes=2-5"},
    )
    assert response.status_code == 206
    assert response.content == b"2345"
    assert response.headers["content-range"] == "bytes 2-5/10"


def test_private_reads_require_parent_access(client, uploaded):
    """Both aliases deny private metadata, full bytes and range reads."""
    # 0. Confirm the same saved member is routable by its parent reader.
    for prefix in ("files", "File"):
        url = f"/{prefix}/{uploaded['id']}"
        assert client.get(url, headers=auth(1)).json()["id"] == uploaded["id"]
        # 1. Neither a login nor an unrelated admin role grants access.
        for caller in ({}, auth(2), auth(3, "admin")):
            for path in (url, f"{url}?populate=scope"):
                denied = client.get(path, headers=caller)
                assert denied.status_code in (401, 403)
            for extra in ({}, {"range": "bytes=0-1"}):
                response = client.get(
                    f"{url}/download", headers={**caller, **extra},
                )
                assert response.status_code in (401, 403)


def test_global_lists_are_empty(client, uploaded):
    """Global discovery never reveals rows or totals, even to editors."""
    # 0. Neither public route exposes an unfiltered collection.
    for path in ("/files", "/File/_"):
        for caller in ({}, auth(1), auth(3, "admin")):
            assert client.get(path, headers=caller).json() == []
            # 1. The paginated shape must not reveal a count either.
            page = client.get(path, params={"limit": 1}, headers=caller)
            assert page.json()["data"] == []
            assert page.json()["meta"]["total"] == 0


def test_for_scope_checks_parent_before_paging(client, parent, uploaded):
    """Count and page exactly one readable scope, including default bounds."""
    # 0. Put two records here and another under a second readable parent.
    scope = public_id_url(parent)
    second = _upload(client, scope, auth(1)).json()
    other = Parent(user_owner=1).save()
    assert _upload(client, public_id_url(other), auth(1)).status_code == 201
    url = "/files/for_scope"
    # 1. Body identity cannot authorize this parent or expose its count.
    for caller in ({}, auth(2), auth(3, "admin")):
        denied = client.post(
            url, json={"scope": scope, "user": {"user_id": 1}}, headers=caller,
        )
        assert denied.status_code in (401, 403)
    # 2. Verify the complete result and the two disjoint one-row pages.
    response = client.post(url, json={"scope": scope}, headers=auth(1))
    assert response.status_code == 200, response.text
    page = response.json()
    expected = {uploaded["id"], second["id"]}
    assert {item["id"] for item in page["data"]} == expected
    assert page["meta"]["total"] == 2
    assert page["meta"]["limit"] == 50
    assert page["meta"]["offset"] == 0
    seen = set()
    for offset in (0, 1):
        body = {"scope": scope, "limit": 1, "offset": offset}
        page = client.post(url, json=body, headers=auth(1)).json()
        assert page["meta"]["total"] == 2
        assert len(page["data"]) == 1
        seen.add(page["data"][0]["id"])
    assert seen == expected


def test_authenticated_parent_requires_login(client):
    """A permissive list SQL filter cannot grant an anonymous member read."""
    # 0. Save under a parent with AUTHENTICATED read policy.
    scope = public_id_url(SignedParent(user_owner=1).save())
    record = _upload(client, scope, auth(1)).json()
    url = f"/files/{record['id']}"
    # 1. Only a signed-in reader can access the record or its scope.
    for path in (url, f"{url}/download"):
        assert client.get(path).status_code in (401, 403)
        assert client.get(path, headers=auth(2)).status_code == 200
    body = {"scope": scope}
    denied = client.post("/files/for_scope", json=body)
    assert denied.status_code in (401, 403)
    page = client.post("/files/for_scope", json=body, headers=auth(2))
    assert page.json()["meta"]["total"] == 1


def test_parent_visibility_and_deletion_are_live(client, parent, uploaded):
    """A public parent grants anonymous reads only while it remains public."""
    # 0. Publish the parent without touching file metadata.
    url = f"/File/{uploaded['id']}"
    body = {"scope": public_id_url(parent)}
    parent.update({"visibility": "public"})
    assert client.get(url).json()["id"] == uploaded["id"]
    assert client.get(f"{url}/download").content == b"hello files"
    page = client.post("/files/for_scope", json=body)
    assert [item["id"] for item in page.json()["data"]] == [uploaded["id"]]
    # 1. Revocation closes anonymous access without deleting the file.
    parent.update({"visibility": "private"})
    assert client.get(url).status_code in (401, 403)
    assert client.get(f"{url}/download").status_code in (401, 403)
    page = client.post("/files/for_scope", json=body)
    assert page.status_code in (401, 403)
    # 2. Deletion also closes access to the original uploader.
    Parent.delete(parent.id)
    for path in (url, f"{url}/download"):
        assert client.get(path, headers=auth(1)).status_code in (403, 404)
    page = client.post("/files/for_scope", json=body, headers=auth(1))
    assert page.status_code in (403, 404)


def test_resolve_uses_trusted_reader(client, parent, uploaded):
    """The resolve action authorizes the JWT against the live parent."""
    # 0. The submitted user does not make the caller a reader.
    url = "/files/resolve"
    body = {"ref": uploaded["$id"], "user": {"user_id": 1}}
    for caller in ({}, auth(2)):
        denied = client.post(url, json=body, headers=caller)
        assert denied.status_code in (401, 403)
    # 1. The actual reader and then the public can resolve this identity.
    reader = client.post(url, json=body, headers=auth(1))
    assert reader.json()["id"] == uploaded["id"]
    parent.update({"visibility": "public"})
    assert client.post(url, json=body).json()["id"] == uploaded["id"]


def test_parent_update_controls_writes(client, parent, uploaded):
    """A reader, including the previous editor, cannot mutate files."""
    # 0. A change of parent owner revokes the original uploader's access.
    changed = parent.update({"user_owner": 2})
    url = f"/files/{uploaded['id']}"
    assert client.get(url, headers=auth(1)).status_code == 403
    download = client.get(f"{url}/download", headers=auth(2))
    assert download.content == b"hello files"
    # 1. Publishing the parent grants read access, not edit rights.
    changed.update({"visibility": "public"})
    patch = {"filename": "renamed.txt"}
    for caller in (auth(1), auth(3, "admin")):
        denied = _upload(client, public_id_url(parent), caller)
        assert denied.status_code == 403
        assert client.put(url, json=patch, headers=caller).status_code == 403
        assert client.delete(url, headers=caller).status_code == 403
    # 2. The new parent editor can rename and remove the existing record.
    assert client.put(url, json=patch, headers=auth(2)).status_code == 200
    assert File.get(uploaded["id"]).filename == "renamed.txt"
    assert client.delete(url, headers=auth(2)).is_success
    assert File.get(uploaded["id"]) is None


def test_generic_create_and_protected_updates(client, parent, uploaded):
    """An editor cannot manufacture metadata, reparent or retarget bytes."""
    # 0. A valid draft and real storage key still need multipart upload.
    draft = {
        "filename": "copy.txt",
        "scope": public_id_url(parent),
        "storage_key": uploaded["storage_key"],
    }
    for path in ("/files", "/File"):
        response = client.post(path, json=draft, headers=auth(1))
        assert response.status_code == 403
    assert len(File.list()) == 1
    # 1. Check stored values whether protected edits are stripped or refused.
    patch = {
        "scope": public_id_url(Parent(user_owner=1).save()),
        "storage_key": "forged",
        "user_owner": 2,
        "size": 1,
        "sha256": "forged",
    }
    url = f"/files/{uploaded['id']}"
    for field, value in patch.items():
        response = client.put(url, json={field: value}, headers=auth(1))
        assert response.status_code in (200, 400, 403, 422)
    saved = File.get(uploaded["id"]).model_dump()
    for field in patch:
        assert saved[field] == uploaded[field]
    # 2. The former public switch cannot publish a private attachment.
    response = client.put(url, json={"public": True}, headers=auth(1))
    assert response.status_code in (200, 400, 403, 422)
    assert client.get(url).status_code in (401, 403)


def test_ensure_local_is_not_an_http_action(client, uploaded):
    """Even an authorized reader cannot request a server path."""
    for prefix in ("files", "File"):
        path = f"/{prefix}/{uploaded['id']}/ensure_local"
        assert client.post(path, headers=auth(1)).status_code in (404, 405)


# Changelog
# - 2026-12-13: Cover live parent policy, scoped pages and protected bytes.
