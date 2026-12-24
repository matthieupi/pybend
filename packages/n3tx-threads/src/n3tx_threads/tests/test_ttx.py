"""test_ttx — protect native envelopes, wire payloads and execution history.

From the N3TX root with a prepared interpreter:
    python -m pytest --pyargs n3tx_threads.tests.test_ttx -q
Reuse attach_db for disposable per-model SQLite storage without providers.
Exercise strict content, detached conversions and execution-only links."""

from copy import deepcopy
from dataclasses import asdict

import pytest
from pydantic import ValidationError

from n3tx_actors import TX
from n3tx_core.authorize import ANYONE, NEVER
from n3tx_core.utils.decorators import exposed_method_info
from n3tx_core.utils.registrar import register_model
from n3tx_threads import Message, Note, Thread, TTX

from .test_attach import attach_db


pytestmark = pytest.mark.unit


def _event(**changes):
    """Build an opaque synthetic execution envelope."""
    values = {
        "name": "EVENT", "source": "worker", "target": "sink",
        "uuid": "synthetic-event", "timestamp": 123.5,
        "data": {"desc": "opaque", "nested": [1, None, "123"]},
        "meta": {"trace": [1]},
    }
    values.update(changes)
    return TX(**values)


def test_from_tx_and_wire_projection_are_detached(attach_db):
    """Keep raw payload, envelope identity and transport kind intact."""
    # 0. Keep nested input mutable to expose shallow-copy regressions.
    tx = _event(meta={"kind": "SyntheticUnknown", "trace": [1]})
    before = deepcopy(asdict(tx))
    record = TTX.from_tx(tx, user_owner=7)
    # 1. Storage separates kind while wire transport retains its discriminator.
    saved = TTX.create(record)
    wire = saved.tx()
    assert asdict(wire) == before
    assert saved.kind == "SyntheticUnknown"
    assert saved.meta == {"trace": [1]}
    assert saved.data == before["data"]
    assert not hasattr(saved, "value")
    assert not hasattr(saved, "ttx")
    # 2. Neither direction aliases the original or persisted JSON.
    wire.data["nested"].append("wire-only")
    tx.meta["trace"].append("input-only")
    assert TTX.get(saved.id).data == before["data"]
    assert TTX.get(saved.id).meta == {"trace": [1]}


@pytest.mark.parametrize("model", [Message, Note])
def test_text_is_top_level_and_opaque_data_is_not_promoted(attach_db, model):
    """Text content never packs into or overrides the opaque data payload."""
    # 0. A colliding opaque key must remain independent of validated text.
    draft = model(
        source="users/1", target="synthetic/2", desc=" 123 ",
        data={"desc": "opaque text", "nested": [None]},
    )
    # 1. Native persistence retains declared text outside data.
    saved = model.create(draft)
    assert saved.kind == model.__name__
    assert saved.desc == " 123 "
    assert saved.data == {"desc": "opaque text", "nested": [None]}
    assert saved.model_dump()["desc"] == " 123 "
    wire = saved.tx()
    assert wire.data == {"desc": " 123 ", "nested": [None]}
    assert wire.meta["kind"] == model.__name__


@pytest.mark.parametrize("model", [Message, Note])
@pytest.mark.parametrize("desc", [None, 123, {}, "", " \n\t"])
def test_text_validation_precedes_storage(attach_db, model, desc):
    """Reject nontext and blank text without creating rows."""
    # 0. Construct through the same declared model used by native CRUD.
    with pytest.raises(ValidationError):
        model.create(model(source="users/1", target="sink", desc=desc))
    # 1. Validation cannot leave partial execution or content records.
    assert model.list() == []
    assert TTX.list() == []


def test_execution_links_ignore_other_tables_with_colliding_ids(attach_db):
    """Execution history includes only base TTX rows, never DMs or notes."""
    # 0. Native per-table IDs deliberately collide with the execution root.
    root = TTX.create(TTX.from_tx(_event()))
    child = root.ATTACH(TTX.from_tx(_event(data={"child": True})))
    outgoing = TTX.create(TTX.from_tx(_event(source=f"ttx/{root.id}")))
    thread = Thread.create(Thread(source="users/2", target="users/1"))
    message = Message.create(Message(
        source=f"ttx/{root.id}", target=f"ttx/{root.id}", desc="DM",
    ))
    note = Note.create(Note(
        source=f"ttx/{root.id}", target=f"ttx/{root.id}", desc="Note",
    ))
    # 1. Equal numeric IDs do not merge independent actor histories.
    assert root.id == thread.id == message.id == note.id
    assert [row.id for row in root.history()] == [child.id]
    assert [row.id for row in root.threads()] == [outgoing.id]
    assert all(type(row) is TTX for row in root.history())


def test_action_ownership_is_not_inherited_by_content_models(attach_db):
    """Only Thread exposes DM actions and only base TTX exposes reviews."""
    # 0. Schema discovery follows the native owning model.
    for model in (TTX, Message, Note):
        for action in ("OPEN_THREAD", "MESSAGE", "MARK_READ"):
            assert exposed_method_info(model, action) is None
    for model in (Thread, Message, Note):
        for action in ("AUTHORIZE", "DISMISS"):
            assert exposed_method_info(model, action) is None
            assert action not in model.schema().get("methods", {})
        for name in (
            "AUTHORIZE", "DISMISS", "SET_REVIEW", "_decide",
            "_store_review", "_pending_review", "threads", "_saved_addr",
        ):
            assert not hasattr(model, name)
    for model in (Message, Note):
        assert not hasattr(model, "ATTACH")
        assert not hasattr(model, "history")
    # 1. Owners retain their own actions instead of removing capabilities.
    for action in ("OPEN_THREAD", "MESSAGE", "MARK_READ"):
        assert exposed_method_info(Thread, action) is not None
    for action in ("AUTHORIZE", "DISMISS"):
        assert exposed_method_info(TTX, action) is not None


def test_model_policies_are_independent_and_closed(attach_db, monkeypatch):
    """Opting one model into an action never grants sibling model access."""
    # 0. Every concrete class owns a separate default-deny policy.
    models = (TTX, Thread, Message, Note)
    policies = [model.__dict__["__access__"] for model in models]
    assert all(policy == {"*": NEVER} for policy in policies)
    assert len({id(policy) for policy in policies}) == len(models)
    # 1. In-place application opt-in cannot mutate any sibling policy.
    monkeypatch.setitem(Thread.__access__, "MESSAGE", ANYONE)
    assert all(
        model.__access__ == {"*": NEVER}
        for model in (TTX, Message, Note)
    )


@pytest.mark.parametrize("query", ["history", "threads"])
def test_subclass_cannot_graph_colliding_base_execution(attach_db, query):
    """Inherited graph queries reject a saved independent subtype."""
    # 0. Seed base edges and an independent subclass with the same row ID.

    class SpecializedTTX(TTX, auto_register=False):
        """Represent an independent table with no base execution graph."""

        __tablename__ = "specialized_ttx"

    register_model(SpecializedTTX, storage=TTX.storage)
    root = TTX.create(TTX.from_tx(_event()))
    root.ATTACH(TTX.from_tx(_event()))
    TTX.create(TTX.from_tx(_event(source=f"ttx/{root.id}")))
    row = SpecializedTTX.create(SpecializedTTX.from_tx(_event()))
    assert row.id == root.id
    # 1. Shared numeric IDs cannot acquire the base row's incoming/outgoing TXs.
    assert callable(getattr(row, query))
    with pytest.raises(ValueError):
        getattr(row, query)()


@pytest.mark.parametrize("owner", [True, False, 0, -1, "7", 7.0])
def test_owner_validation_is_strict(attach_db, owner):
    """Stored attribution accepts only positive integers or None."""
    # 0. Attribution is explicit, not inferred from transport metadata.
    with pytest.raises(ValidationError):
        TTX.from_tx(_event(), user_owner=owner)
    # 1. Invalid attribution cannot allocate a persisted execution row.
    assert TTX.list() == []


# Changelog (Python has no native block-comment syntax).
# - 2026-12-24: Keep opaque review mutation exclusive to base execution TTX.
# - 2026-11-04: Cover trusted TTX child appends and immediate timestamp pages
#   with disposable native SQLite, strict attribution and no graph traversal.
# - 2026-12-23: Replace retired APPEND/value coverage with native envelopes,
#   opaque wire payloads, strict text and independent execution histories.
# - 2026-12-23: Document the focused invocation and fixture boundary.
# - 2026-12-23: Protect independent default policies, execution-only schema
#   actions and subtype graph rejection despite colliding execution IDs.
# - 2026-12-23: Distinguish absent sibling methods from guarded subtype methods.
