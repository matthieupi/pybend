"""test_notes_mixin — protect host actions and denied generic Note HTTP.

From the N3TX root with a prepared interpreter:
    python -m pytest --pyargs n3tx_threads.tests.test_notes_mixin -q
Reuse send_context for disposable SQLite and synthetic Matrix callers.
notes_runtime isolates generated routes and auth; no providers are used."""

from copy import deepcopy
from queue import Empty

import pytest
from fastapi.testclient import TestClient

from n3tx_actors import TX
from n3tx_actors.models.actor_model import ActorModel
from n3tx_core import config
from n3tx_core.app import create_app, N3TXApp
from n3tx_core.api.backend import FastAPIBackend
from n3tx_core.api.routes_fastapi import router
from n3tx_core.authorize import (
    NEVER, ROLE, auth, configure, create_token,
)
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.storage.sqlite_storage import SQLiteStorage
from n3tx_core.utils.registrar import register_model, registered_models
from n3tx_threads import Message, Note, NoteMixin, Thread, TTX

from .test_send import send_context


WRITER = {"user_id": 1, "role": "staff"}
READER = {"user_id": 2, "role": "reader"}
ADMIN = {"user_id": 3, "role": "admin"}
pytestmark = pytest.mark.unit


class Notebook(NoteMixin, ActorModel, auto_register=False):
    """Declare host-specific action grants without implicit Notes injection."""

    __tablename__ = "notes_examples"
    __storable__ = True
    __access__ = {
        "*": NEVER,
        "NOTE": ROLE("staff", "admin"),
        "NOTES": ROLE("reader", "admin"),
    }
    title: str = "Synthetic notebook"


def _headers(user):
    """Issue a native session token for a synthetic caller."""
    return {"x-access-token": create_token(
        user["user_id"], "notes@example.test", user["role"],
    )}


@pytest.fixture
def notes_runtime(send_context, monkeypatch):
    """Reuse disposable native storage while isolating HTTP routes and auth."""
    # 0. Preserve routes, cached schemas and token settings around registration.
    root, _ = send_context
    saved_routes = list(router.routes)
    saved_cache = dict(ProtoModel._schema_cache)
    saved_auth = (auth._jwt_secret, auth._jwt_expiry_hours)
    monkeypatch.setattr(config, "DEBUG", False)
    monkeypatch.setattr(Notebook, "storage", Notebook.storage)
    router.routes[:] = []
    ProtoModel._schema_cache.clear()
    try:
        configure(jwt_secret="synthetic-notes-secret-not-for-production")
        register_model(Notebook, storage=Note.storage)
        root.register(Notebook)
        backend = FastAPIBackend(
            name="Notes", version="1", description="Synthetic Notes tests",
        )
        backend.register_routes({})
        # 1. Exercise generated HTTP and native Matrix without app bootstrap.
        with TestClient(backend.app) as client:
            yield root, client
    finally:
        # 2. Restore process-global routes, caches and auth before fixture exit.
        router.routes[:] = saved_routes
        ProtoModel._schema_cache.clear()
        ProtoModel._schema_cache.update(saved_cache)
        auth._jwt_secret, auth._jwt_expiry_hours = saved_auth


def test_explicit_note_schema_and_host_storage(notes_runtime):
    """Explicit composition adds actions, not flags, pointers or host fields."""
    # 0. Inspect the same schema used to generate native HTTP actions.
    schema = Notebook.schema()
    assert Notebook.__mro__.count(NoteMixin) == 1
    assert "notes" not in Notebook.model_fields
    for action, parameters in (("NOTE", {"message"}), ("NOTES", set())):
        method = schema["methods"][action]
        assert set(method["parameters"]) == parameters
        assert method["requires_instance"]
    # 1. Trusted Python persists Notes only and does not change the host.
    host = Notebook.create(Notebook())
    before = host.model_dump()
    record = host.NOTE(" 123 ", user=WRITER)
    assert type(record) is Note
    assert record.desc == " 123 " and record.data == {}
    assert record.target == host.addr
    assert record.source == "users/1" and record.user_owner == 1
    assert [row.id for row in host.NOTES(user=READER)] == [record.id]
    assert Notebook.get(host.id).model_dump() == before
    assert TTX.list() == Message.list() == Thread.list() == []


def test_registered_models_have_independent_native_http_routes(notes_runtime):
    """Each registered model owns its schema, collection and member routes."""
    # 0. Discover native routes without granting otherwise denied CRUD.
    _, client = notes_runtime
    paths = client.get("/openapi.json").json()["paths"]
    # 1. Registration preserves distinct native paths and content schemas.
    for model in (TTX, Thread, Message, Note):
        name = model.__name__
        table = model.__tablename__
        assert f"/{table}" in paths
        assert f"/{table}/{{id}}" in paths
        assert f"/{name}/{{id}}" in paths
        response = client.get(f"/{name}")
        assert response.status_code == 200, response.text
        schema = response.json()
        assert "ttx" not in schema
        assert ("desc" in schema["properties"]) is (
            model in (Message, Note)
        )
        for prefix in (table, name):
            for action in ("authorize", "dismiss"):
                path = f"/{prefix}/{{id}}/{action}"
                assert (path in paths) is (model is TTX)
            for suffix in (
                "/open_thread", "/{id}/message", "/{id}/mark_read",
            ):
                assert (f"/{prefix}{suffix}" in paths) is (model is Thread)


@pytest.mark.parametrize("message", [
    "123", "null", "plain text", "x" * 16000,
    "'); DROP TABLE notes; --",
    '{"desc":"opaque JSON text","id":999,"target":"other/9"}',
    "https://notes.example.test/Notebook/987654",
])
def test_http_note_text_is_literal_and_never_hydrated(notes_runtime, message):
    """Native actions store literal text without JSON parsing or SQL effects."""
    # 0. Keep another host's note to prove target selection stays local.
    _, client = notes_runtime
    host = Notebook.create(Notebook())
    other = Notebook.create(Notebook(title="Other host"))
    sentinel = other.NOTE("Other note", user=WRITER)
    before = [row.model_dump() for row in Notebook.list()]
    # 1. Generated host actions retain top-level text and ordinary Note IDs.
    response = client.post(
        f"/Notebook/{host.id}/NOTE", headers=_headers(WRITER),
        json={"message": message},
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["desc"] == message
    assert saved["data"] == {}
    assert saved["target"] == host.addr
    page = client.post(
        f"/Notebook/{host.id}/NOTES", headers=_headers(READER), json={},
    )
    assert page.status_code == 200, page.text
    assert [row["id"] for row in page.json()] == [saved["id"]]
    assert page.json()[0]["desc"] == message
    # 2. SQL-shaped and reference-shaped text never mutate unrelated records.
    assert Note.get(saved["id"]).desc == message
    assert Note.get(sentinel.id).desc == "Other note"
    assert [row.model_dump() for row in Notebook.list()] == before
    assert [row.id for row in other.NOTES(user=READER)] == [sentinel.id]
    assert TTX.list() == []


@pytest.mark.parametrize("path", ["/notes", "/Note"])
@pytest.mark.parametrize("operation", [
    "create", "list", "read", "update", "delete",
])
def test_generic_note_http_denied_even_to_admin(
    notes_runtime, path, operation,
):
    """Explicit host actions do not grant independent Note CRUD access."""
    # 0. Trusted setup creates a row without granting generic transport access.
    _, client = notes_runtime
    host = Notebook.create(Notebook())
    note = host.NOTE("Private", user=WRITER)
    before = deepcopy(note.model_dump())
    member = f"{path}/{note.id}"
    # 1. Table and class routes independently enforce the Note deny policy.
    options = {"headers": _headers(ADMIN)}
    if operation == "create":
        response = client.post(path, json={
            "source": "users/3", "target": host.addr, "desc": "Forbidden",
        }, **options)
    elif operation == "list":
        response = client.get(path + ("/_" if path == "/Note" else ""),
                              **options)
    elif operation == "read":
        response = client.get(member, **options)
    elif operation == "update":
        response = client.put(member, json={"desc": "Forbidden"}, **options)
    else:
        response = client.delete(member, **options)
    if operation == "list":
        assert response.status_code == 200, response.text
        assert response.json() == []
    else:
        assert response.status_code == 403, response.text
    # 2. Denials leave both the existing Note and its host unchanged.
    assert [row.model_dump() for row in Note.list()] == [before]
    assert Notebook.get(host.id).title == host.title


@pytest.mark.parametrize("action,user", [
    ("NOTE", READER), ("NOTES", WRITER),
])
def test_http_host_action_denial_is_independent(
    notes_runtime, action, user,
):
    """Host write permission and host note-list permission remain separate."""
    # 0. Prepare a real saved host for policy evaluation.
    _, client = notes_runtime
    host = Notebook.create(Notebook())
    # 1. A denied host action creates no independent Note or execution row.
    response = client.post(
        f"/Notebook/{host.id}/{action}", headers=_headers(user),
        json={"message": "Denied"} if action == "NOTE" else {},
    )
    assert response.status_code == 403, response.text
    assert Note.list() == TTX.list() == []


@pytest.mark.asyncio
async def test_matrix_note_uses_injected_not_body_caller(notes_runtime):
    """Raw native host actions retain trusted metadata attribution."""
    # 0. Deliberately contradict trusted caller metadata in action data.
    root, _ = notes_runtime
    host = Notebook.create(Notebook())
    reply = await root.request(TX(
        "NOTE", "users/3", "notes_examples",
        data={"id": host.id, "message": "Literal", "user": ADMIN},
        meta={"user": WRITER},
    ), timeout=1)
    # 1. One independent Note belongs to the injected writer, not the source.
    assert not reply.is_error, reply.data
    note, = Note.list()
    assert note.user_owner == 1 and note.source == "users/1"
    assert note.target == host.addr and note.desc == "Literal"
    assert TTX.list() == []


def test_notes_reads_are_not_a_default_page(notes_runtime):
    """Host NOTES returns all matching active notes without execution rows."""
    # 0. Exceed the former implicit fifty-row page boundary.
    host = Notebook.create(Notebook())
    for index in range(51):
        host.NOTE(f"note {index}", user=WRITER)
    # 1. No implicit truncation or execution-history projection is introduced.
    assert {row.desc for row in host.NOTES(user=READER)} == {
        f"note {index}" for index in range(51)
    }
    assert TTX.list() == []


@pytest.fixture
def bootstrap_storage(send_context, monkeypatch, tmp_path):
    """Isolate real app builds without importing optional agent capabilities."""
    # 0. Reuse native state restoration, but build on separate empty databases.
    saved_routes = list(router.routes)
    saved_auth = (auth._jwt_secret, auth._jwt_expiry_hours)
    monkeypatch.setattr(config, "DEBUG", False)
    monkeypatch.setattr(Notebook, "storage", Notebook.storage)
    storages = [
        SQLiteStorage(str(tmp_path / name), pool_size=1)
        for name in ("bootstrap.sqlite3", "override.sqlite3")
    ]
    router.routes[:] = []
    try:
        yield storages
    finally:
        # 1. Restore HTTP state and release every owned SQLite connection.
        router.routes[:] = saved_routes
        auth._jwt_secret, auth._jwt_expiry_hours = saved_auth
        for storage in storages:
            while True:
                try:
                    connection = storage._pool.get_nowait()
                except Empty:
                    break
                connection.rollback()
                connection.close()


def test_note_bootstrap_selects_only_native_note_infrastructure(
    bootstrap_storage,
):
    """Explicit NoteMixin hosts automatically select Note, not execution TTX."""
    # 0. Exercise the factory with only a real NoteMixin host selected.
    storage, _ = bootstrap_storage
    app = create_app(models=[Notebook], storage=storage, ssr=False)
    # 1. Registration, routes and persistence agree on Note-only selection.
    assert registered_models == {"notes_examples": Notebook, "notes": Note}
    assert Note.storage is storage
    paths = app.openapi()["paths"]
    assert "/notes" in paths
    assert not {"/ttx", "/threads", "/messages"} & paths.keys()
    host = Notebook.create(Notebook())
    note = host.NOTE("Bootstrap note", user=WRITER)
    assert Note.get(note.id).desc == "Bootstrap note"


@pytest.mark.parametrize("custom_model", [False, True])
def test_explicit_note_registration_preserves_override(
    bootstrap_storage, custom_model,
):
    """The builder retains explicit Note classes and their storage override."""

    class SelectedNote(Note, auto_register=False):
        """Use the reserved notes table through explicit application policy."""

    # 0. Explicit registration may use the native class or a replacement.
    storage, override = bootstrap_storage
    selected = SelectedNote if custom_model else Note
    app = (
        N3TXApp(storage=storage, ssr=False)
        .model(Notebook)
        .model(selected, storage=override)
        .build()
    )
    # 1. Automatic selection must not overwrite the explicit notes table.
    assert registered_models == {
        "notes_examples": Notebook, "notes": selected,
    }
    assert selected.storage is override
    assert Notebook.storage is storage
    assert "/notes" in app.openapi()["paths"]
    note = selected.create(selected(
        source="users/1", target="notes_examples/1", desc="Override",
    ))
    assert selected.get(note.id).desc == "Override"


def test_dm_bootstrap_does_not_select_notes_or_execution(bootstrap_storage):
    """Explicit User DM models do not opt into Notes or execution history."""
    # 0. Select both concrete DM models through the public factory.
    storage, _ = bootstrap_storage
    app = create_app(models=[Thread, Message], storage=storage, ssr=False)
    # 1. Storage registration and HTTP paths contain only the selected DMs.
    assert registered_models == {"threads": Thread, "messages": Message}
    assert Thread.storage is Message.storage is storage
    paths = app.openapi()["paths"]
    assert {"/threads", "/messages"} <= paths.keys()
    assert not {"/notes", "/ttx"} & paths.keys()


# Changelog (Python has no native block-comment syntax).
# - 2026-11-04: Replace Thread notes with host-authorized TTX integration;
#   cover native HTTP/Matrix callers, raw values and timestamp selection.
#   Preserve SQL injection strings/nested JSON as native bound SQLite data.
#   Require HTTP 400 for blank messages and direct invalid-input errors,
#   with no host changes or TTX inserts.
# - 2026-11-02: Move generic Notes HTTP/TX coverage out of agents;
#   retain independent guards and require exactly-once flag injection.
# - 2026-10-31: Cover flag-based notes fields, HTTP/tool/raw caller boundaries,
#   native action policies, immutable snapshots and transaction-time revocation.
#   - Use notes-only native bootstrap without fixture policy replacements.
#   - Replace Thread grants with inherited scope policy; retain transport-only
#     Notes caller expiry and preflight notes-pointer integrity checks.
# - 2026-10-31: Align with approved native owner/admin Notes cleanup.
#   - Retire removed caller-capability expiry, UUID pinning, scope-inherited
#     access and transactional pointer/source checks; scope is metadata only.
#   - Retain named HTTP caller injection, native raw caller metadata, snapshot
#     conversion, protected notes fields and parent/action/Thread permissions.
# - 2026-12-23: Use explicit NoteMixin and independent native Note storage;
#   preserve literal text, host grants and generic HTTP denial coverage.
# - 2026-12-23: Select Note for note bootstrap; keep agent/capture TTX
#   infrastructure and explicit DM registration separate.
# - 2026-12-23: Document the focused invocation and fixture boundary.
# - 2026-12-23: Require empty successful LIST under native NEVER SQL filtering;
#   preserve forbidden responses for all generic Note mutations and reads.
# - 2026-12-23: Keep review and DM HTTP actions on their native owners.
# - 2026-12-24: Replace private bootstrap assertions with real factory/builder
#   coverage for Note-only selection, explicit overrides and DM-only selection.
