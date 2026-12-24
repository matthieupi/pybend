"""test_attach — protect trusted attachments and native archive selection.

From the N3TX root with a prepared interpreter:
    python -m pytest --pyargs n3tx_threads.tests.test_attach -q
attach_db registers four independent models with disposable SQLite storage.
These trusted Python checks do not grant transport access or deliver DMs."""

from copy import deepcopy
from queue import Empty

import pytest
from pydantic import ValidationError

from n3tx_actors import TX
from n3tx_core.models import proto_dump
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.storage.sqlite_storage import SQLiteStorage
from n3tx_core.utils.erroring import MethodError
from n3tx_core.utils.registrar import register_model, registered_models
from n3tx_threads import Message, Note, Thread, TTX


MODELS = (TTX, Thread, Message, Note)


@pytest.fixture
def attach_db(tmp_path):
    """Register independent tables and restore fixture-owned native state."""
    # 0. Preserve bindings and caches changed by native registration.
    missing = object()
    bindings = {
        model: model.__dict__.get("storage", missing) for model in MODELS
    }
    registries = (
        registered_models, ProtoModel._schema_cache,
        proto_dump._schema_url_cache, proto_dump._instance_url_cache,
    )
    snapshots = [dict(registry) for registry in registries]
    database = tmp_path / "attach.sqlite3"
    storage = SQLiteStorage(database=str(database), pool_size=1)
    try:
        for model in MODELS:
            register_model(model, storage=storage)
        yield database
    finally:
        # 1. Close disposable connections and restore surrounding model state.
        while True:
            try:
                connection = storage._pool.get_nowait()
            except Empty:
                break
            connection.rollback()
            connection.close()
        for model, original in bindings.items():
            if original is missing:
                delattr(model, "storage")
            else:
                model.storage = original
        for registry, snapshot in zip(registries, snapshots):
            registry.clear()
            registry.update(snapshot)


def _draft(model=TTX, **changes):
    """Build a synthetic independent model with nested opaque evidence."""
    values = {
        "uuid": "synthetic-attach-event", "timestamp": 123.75,
        "source": "users/2", "target": "synthetic/9",
        "data": {"opaque": {"items": [1, None]}},
        "meta": {"user": {"user_id": 99}, "trace": {"items": [1]}},
        "user_owner": 99, "archived": True, "status": "ASK",
    }
    if model is TTX:
        values["name"] = "EVENT"
    elif model in (Message, Note):
        values["desc"] = "  literal attachment  "
    values.update(changes)
    return model(**values)


def _rows():
    """Snapshot each table using compound identity, including archived rows."""
    return {
        (model.__tablename__, row.id): row.model_dump(mode="json")
        for model in MODELS
        for archived in (False, True)
        for row in model.list(archived=archived)
    }


@pytest.mark.parametrize("model", MODELS)
def test_archive_selector_precedes_counts_and_pages(attach_db, model):
    """Each table selects exactly one archive state before native pagination."""
    # 0. Separate active and archived rows within this model's own table.
    active = model.create(_draft(model, archived=False))
    first = model.create(_draft(model))
    second = model.create(_draft(model))
    # 1. Member reads and pages obey the same exact archive restriction.
    assert model.get(active.id).id == active.id
    assert model.get(active.id, archived=True) is None
    assert model.get(first.id) is None
    assert type(model.get(first.id, archived=True)) is model
    assert model.get(first.id, as_dict=True, archived=True)["archived"] is True
    assert [row.id for row in model.list()] == [active.id]
    page = model.list(archived=True, order_asc="id", limit=1, offset=1)
    assert [row.id for row in page["data"]] == [second.id]
    assert page["meta"] == {
        "total": 2, "limit": 1, "offset": 1, "has_more": False,
    }
    assert model.list(archived=True, where={"archived": False}) == []
    assert model.list(where={"$or": [{"archived": True}]}) == []
    for invalid in (None, 0, 1, "true"):
        with pytest.raises(TypeError, match="archived"):
            model.get(first.id, archived=invalid)
        with pytest.raises(TypeError, match="archived"):
            model.list(archived=invalid)


def test_base_attach_clones_without_mutating_parent_or_input(attach_db):
    """Base TTX attachment uses fresh ownership and changes no existing row."""
    # 0. Persist ownership changes after retaining a stale parent snapshot.
    parent = TTX.create(_draft(archived=False, user_owner=1))
    TTX.update(parent.id, {"archived": True, "user_owner": 17})
    entry = TTX.create(_draft())
    before = _rows()
    original = deepcopy(entry.model_dump(mode="json"))
    stale = deepcopy(parent.model_dump(mode="json"))
    # 1. Attach copies only the entry and uses the authoritative stored owner.
    saved = parent.ATTACH(entry)
    expected = {
        **original, "id": saved.id, "target": f"ttx/{parent.id}",
        "user_owner": 17, "archived": False,
    }
    expected["meta"] = {"trace": {"items": [1]}}
    assert type(saved) is TTX
    assert saved.id not in (parent.id, entry.id)
    assert saved.model_dump(mode="json") == expected
    after = _rows()
    assert after == {**before, ("ttx", saved.id): expected}
    assert entry.model_dump(mode="json") == original
    assert parent.model_dump(mode="json") == stale
    # 2. Mutations of either snapshot never alias stored evidence.
    saved.data["opaque"]["items"].append("returned-only")
    entry.meta["trace"]["items"].append("input-only")
    assert _rows() == after


@pytest.mark.parametrize("inbound", [False, True])
@pytest.mark.parametrize("status", ["READ", "UNREAD", "ASK"])
def test_thread_attach_owns_message_snapshot_and_read_state(
    attach_db, inbound, status,
):
    """Message attachment reopens the root and caches top-level JSON text."""
    # 0. Stored owner/read state takes precedence over a stale root instance.
    parent = Thread.create(_draft(
        Thread, archived=False, target="users/1", user_owner=1,
    ))
    Thread.update(parent.id, {
        "archived": True, "target": "users/17", "user_owner": 17,
        "status": status, "data": {"fresh": [2]},
        "latest": {"malformed": True},
    })
    entry = Message.create(_draft(
        Message, source="users/2" if inbound else "users/17",
    ))
    original = deepcopy(entry.model_dump(mode="json"))
    before = _rows()
    # 1. Native Message storage and the root preview share the clone snapshot.
    saved = parent.ATTACH(entry)
    root = Thread.get(parent.id)
    assert type(saved) is Message
    assert saved.target == f"threads/{parent.id}"
    assert saved.user_owner == 17 and saved.archived is False
    assert saved.status == ("UNREAD" if inbound else "READ")
    assert saved.desc == entry.desc
    assert saved.meta == {"trace": {"items": [1]}}
    assert root.archived is False
    assert root.status == ("UNREAD" if inbound else status)
    assert root.data == {"fresh": [2]}
    assert type(root.latest) is dict
    assert root.latest == saved.model_dump(mode="json")
    assert root.latest["desc"] == "  literal attachment  "
    assert [row.id for row in root.history()] == [saved.id]
    assert Message.get(entry.id, archived=True).model_dump(
        mode="json",
    ) == original
    # 2. Exactly one child and one parent change; nested data stays detached.
    after = _rows()
    assert set(after) == set(before) | {("messages", saved.id)}
    assert {
        key: value for key, value in after.items()
        if key not in {("threads", parent.id), ("messages", saved.id)}
    } == {
        key: value for key, value in before.items()
        if key != ("threads", parent.id)
    }
    saved.data["opaque"]["items"].append("returned-only")
    assert _rows() == after


@pytest.mark.parametrize("parent_model,entry_model", [
    (TTX, Message), (TTX, Note), (TTX, Thread),
    (Thread, TTX), (Thread, Note), (Thread, Thread),
])
def test_attach_rejects_cross_domain_entries(
    attach_db, parent_model, entry_model,
):
    """Execution attachments and DM attachments cannot cross model domains."""
    # 0. Valid native rows isolate the entry-type boundary.
    parent = parent_model.create(_draft(parent_model, archived=False))
    entry = _draft(entry_model)
    before = _rows()
    # 1. No clone, preview repair or parent mutation occurs on rejection.
    with pytest.raises(MethodError):
        parent.ATTACH(entry)
    assert _rows() == before


@pytest.mark.parametrize("parent_model", [TTX, Thread])
@pytest.mark.parametrize("state", ["unsaved", "deleted", "tx", "dict", "none"])
def test_invalid_attach_never_inserts(attach_db, parent_model, state):
    """Missing parents and nonmodel entries fail without partial writes."""
    # 0. Use the appropriate valid entry type unless testing invalid input.
    parent = _draft(parent_model)
    if state != "unsaved":
        parent = parent_model.create(parent)
    if state == "deleted":
        parent_model.delete(parent.id)
    entry = _draft(Message if parent_model is Thread else TTX)
    if state == "tx":
        entry = TX("EVENT", "sender", "sink", data={})
    elif state == "dict":
        entry = entry.model_dump()
    elif state == "none":
        entry = None
    before = _rows()
    # 1. A rejected operation preserves every table, not just the parent table.
    with pytest.raises(MethodError):
        parent.ATTACH(entry)
    assert _rows() == before


@pytest.mark.parametrize("timestamp", [float("nan"), float("inf")])
def test_nonfinite_entry_time_is_rejected(attach_db, timestamp):
    """Envelope validation rejects nonfinite times before persistence."""
    # 0. Invalid time must fail during ordinary model construction.
    before = _rows()
    with pytest.raises(ValidationError):
        _draft(Message, timestamp=timestamp)
    # 1. No attachment or preview update can precede model validation.
    assert _rows() == before


# Changelog (Python has no native block-comment syntax).
# - 2026-12-04: Check exact archive selection in canonical and typed storage.
#   Snapshot both states when proving ATTACH leaves existing evidence intact.
# - 2026-11-11:
#   - Cover generic ATTACH cloning, native persistence, fresh parents,
#     Thread-only state/cache effects, nested Thread snapshots and rejection.
#   - Preserve existing or empty previews on Thread entry attachment;
#     assert inbound reopen/read behavior and no descendant-row cloning.
#   - Use runner-controlled temporary storage across runner identities.
#   - Seed previews as canonical TTX snapshots rather than typed Message dumps.
# - 2026-12-23: Register four independent models; restrict execution and DM
#   attachment domains and preserve clone, archive and invalid-input checks.
# - 2026-12-23: Document the focused invocation and fixture boundary.
