"""test_typed_crud — protect native identities, CRUD and schema isolation.

From the N3TX root with a prepared interpreter:
    python -m pytest --pyargs n3tx_threads.tests.test_typed_crud -q
Reuse attach_db with disposable SQLite and deliberately overlapping IDs.
Trusted Python CRUD checks do not imply HTTP or Matrix authorization."""

import pytest

from n3tx_core.models.ref import public_id_url
from n3tx_core.utils.registrar import registered_models
from n3tx_threads import Message, Note, Thread, TTX

from .test_attach import attach_db, _draft


MODELS = (TTX, Thread, Message, Note)


def test_native_tables_and_public_identities_do_not_alias(attach_db):
    """Equal numeric IDs remain distinct registered models and routes."""
    # 0. Each empty table starts its own native ID sequence.
    records = [
        model.create(_draft(model, archived=False)) for model in MODELS
    ]
    assert len({record.id for record in records}) == 1
    # 1. Native class identities and registry entries belong to each model.
    for model, record, table in zip(
        MODELS, records, ("ttx", "threads", "messages", "notes"),
    ):
        assert model.__tablename__ == table
        assert registered_models[table] is model
        assert type(model.get(record.id)) is model
        assert record.kind == ("" if model is TTX else model.__name__)
        response = record.model_response()
        assert response["$id"] == public_id_url(record.id, target_cls=model)
        assert response["$schema"].endswith(f"/{model.__name__}")
        assert not hasattr(record, "ttx")
        assert not hasattr(record, "value")
    # 2. Updating/deleting one native ID cannot mutate equal IDs elsewhere.
    before = [record.model_dump() for record in records]
    Message.update(records[2].id, {"desc": "updated"})
    Note.delete(records[3].id)
    assert TTX.get(records[0].id).model_dump() == before[0]
    assert Thread.get(records[1].id).model_dump() == before[1]
    assert Message.get(records[2].id).desc == "updated"
    assert Note.get(records[3].id) is None


@pytest.mark.parametrize("instance", [False, True])
@pytest.mark.parametrize("archived", [False, True])
def test_native_updates_merge_fresh_top_level_content(
    attach_db, monkeypatch, instance, archived,
):
    """Stale Note updates preserve fresh opaque data and native identity."""
    # 0. Retain a stale view while independent native fields change.
    stale = Note.create(_draft(Note, archived=False))
    original = stale.model_dump()
    fresh = Note.update(stale.id, {
        "archived": archived, "status": "ASK", "meta": {"trace": [2]},
        "data": {"desc": "opaque", "items": [3]},
    })
    expected = {**fresh.model_dump(), "desc": " updated "}
    events = []
    monkeypatch.setattr(Note, "_publish_lifecycle", classmethod(
        lambda cls, event, entity: events.append((event, entity)),
    ))
    # 1. Both native update shapes validate the fresh merged record.
    patch = {"desc": " updated "}
    saved = stale.update(patch) if instance else Note.update(stale.id, patch)
    assert type(saved) is Note
    assert saved.model_dump() == expected
    assert stale.model_dump() == original
    assert events == [("after_update", saved.model_response())]
    # 2. Returned nested objects detach from storage and prior snapshots.
    saved.meta["trace"].append(9)
    saved.data["items"].append(9)
    assert fresh.meta == {"trace": [2]}
    assert Note.get(stale.id, archived=archived).model_dump() == expected
    assert TTX.list() == []


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("archived", [False, True])
def test_stored_lookup_reads_storage_once(
    attach_db, monkeypatch, model, archived,
):
    """Archive-independent mutation lookup needs only one native storage GET."""
    # 0. Observe storage without replacing lookup or archive behavior.
    saved = model.create(_draft(model, archived=archived))
    storage_type = type(model.storage)
    get = storage_type.get
    calls = []

    def counted_get(self, target_cls, id, *args, **kwargs):
        """Count real storage reads while preserving normal materialization."""
        calls.append((target_cls, id))
        return get(self, target_cls, id, *args, **kwargs)

    monkeypatch.setattr(storage_type, "get", counted_get)
    # 1. A private mutation lookup returns either state without rereading.
    found = model._stored(saved.id)
    assert type(found) is model
    assert found.model_dump() == saved.model_dump()
    assert calls == [(model, saved.id)]


@pytest.mark.parametrize("model", [Message, Note])
def test_invalid_native_text_patch_cannot_hide_in_data(attach_db, model):
    """Top-level validation cannot be bypassed by valid-looking opaque text."""
    # 0. Opaque text remains valid data but never satisfies declared desc.
    saved = model.create(_draft(model, archived=False))
    before = saved.model_dump()
    # 1. Invalid top-level patches do not partially change either field.
    for desc in (" ", 123, None):
        with pytest.raises(ValueError):
            model.update(saved.id, {
                "desc": desc, "data": {"desc": "apparently valid"},
            })
        assert model.get(saved.id).model_dump() == before


def test_schema_declares_content_on_its_native_owner(attach_db):
    """Native schemas expose top-level content without packed kind machinery."""
    # 0. Inspect ordinary declared properties for each independent model.
    for model in MODELS:
        schema = model.schema()
        assert "kind" in schema["properties"]
        assert "data" in schema["properties"]
        assert "ttx" not in schema.get("methods", {})
        assert "value" not in schema["properties"]
        assert "ttx" not in schema
    # 1. Text and preview contracts belong to the models that persist them.
    for model in (Message, Note):
        schema = model.schema()
        assert schema["properties"]["desc"]["type"] == "string"
        assert "desc" in schema["required"]
    assert "desc" not in TTX.schema()["properties"]
    assert "latest" in Thread.schema()["properties"]
    assert "latest" not in TTX.schema()["properties"]


@pytest.mark.parametrize("model", MODELS)
def test_kind_is_plain_metadata_not_a_storage_discriminator(attach_db, model):
    """Changing kind text never redirects native model, table or schema."""
    # 0. Deliberately use another concrete model name as opaque metadata.
    draft = _draft(model, archived=False, kind="UnregisteredKind")
    # 1. Native persistence depends on the class, never a kind-name registry.
    saved = model.create(draft)
    assert saved.kind == "UnregisteredKind"
    assert type(model.get(saved.id)) is model
    assert saved.model_response()["$schema"].endswith(f"/{model.__name__}")


@pytest.mark.parametrize("model", MODELS)
def test_save_updates_its_native_row_without_cloning(attach_db, model):
    """Repeated save preserves model-local identity and its own snapshot."""
    # 0. Save an unsaved instance through the inherited native API.
    saved = _draft(model, archived=False).save()
    original_id = saved.id
    # 1. Native save updates that model's row, never an execution projection.
    saved.data = {"revision": [2]}
    updated = saved.save()
    assert type(updated) is model
    assert updated.id == original_id
    assert updated.data == {"revision": [2]}
    assert len(model.list()) == 1
    for other in MODELS:
        if other is not model:
            assert other.list() == []


# Changelog (Python has no native block-comment syntax).
# - 2026-12-23: Cover typed CRUD using disposable native SQLite.
# - 2026-12-23: Check canonical and typed projection routing addresses.
# - 2026-12-23: Replace projections with native per-model CRUD, identities,
#   schema declarations and overlapping numeric-ID isolation.
# - 2026-12-23: Document the focused invocation and fixture boundary.
# - 2026-12-23: Count one lifecycle event per fresh stale-instance update
#   and one storage GET per active or archived mutation lookup.
