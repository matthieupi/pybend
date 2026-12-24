"""Only the owner can submit a pinned proposal batch to an opted-in target."""

import asyncio
import sqlite3
from contextlib import closing
from unittest.mock import AsyncMock

import pytest

from n3tx_actors import TX
from n3tx_actors.models.actor_model import ActorModel
from n3tx_core import config
from n3tx_core.authorize import ANYONE, NEVER
from n3tx_core.models.ref import Ref, public_id_url
from n3tx_core.utils.decorators import exposed_method_info
from n3tx_core.utils.erroring import MethodError
from n3tx_core.utils.registrar import register_model
from n3tx_threads import TTX

from .test_attach import attach_db


@pytest.fixture
def batch(attach_db, monkeypatch):
    """Pin two proposals to a saved root in disposable SQLite storage."""

    access = {"read": ANYONE, "create": ANYONE, "update": ANYONE}

    class Reviewer(ActorModel, auto_register=False):
        __tablename__ = "users"
        __storable__ = True
        __access__ = access
        name: str

    class Venue(ActorModel, auto_register=False):
        __tablename__ = "venues"
        __storable__ = True
        __access__ = access
        name: str
        capacity: int

    class Event(ActorModel, auto_register=False):
        __tablename__ = "events"
        __storable__ = True
        __access__ = access
        __proposal_models__ = {"plan": (Venue,)}
        name: str
        venue: Ref[Venue] | None = None

        def ERASE(self, *args, **kwargs):
            pytest.fail("Stored action names must never be replayed")

    monkeypatch.setattr(config, "DEBUG", False)
    for model in (Reviewer, Venue, Event):
        register_model(model, storage=TTX.storage)
    owner = Reviewer.create(Reviewer(name="Owner"))
    peer = Reviewer.create(Reviewer(name="Peer"))
    event = Event.create(Event(name="Concert"))
    root = TTX.create(TTX.from_tx(
        TX("plan", f"users/{owner.id}", f"events/{event.id}", data={}),
        user_owner=owner.id,
    ))

    def propose(model, target, draft, editable):
        return root.ATTACH(TTX.from_tx(TX(
            "PROPOSE", root.target, root.source,
            data={
                "model": model.__name__, "target": target,
                "draft": draft, "editable": editable,
            },
        )))

    first = propose(Venue, None, {"name": "Hall", "capacity": 50}, ["name"])
    ref = public_id_url(first.id, target_cls=TTX)
    second = propose(
        Event, public_id_url(event.id, target_cls=Event), {"venue": ref}, [],
    )
    refs = [ref, public_id_url(second.id, target_cls=TTX)]
    root = TTX.update(root.id, {
        "meta": {"review": {"state": "ready", "items": refs}},
    })
    return root, first, second, event, Venue, peer


@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
def test_review_routes_deny_by_default(action):
    info = exposed_method_info(TTX, action)
    assert info.requires_instance
    assert info.endpoint["route"] == "/" + action.lower()
    assert info.endpoint["methods"] == ["POST"]
    assert info.endpoint["access"] is NEVER


@pytest.mark.parametrize("edit", [False, True])
def test_authorize_resolves_earlier_proposal_and_records_receipt(batch, edit):
    root, _, _, event, Venue, _ = batch
    first, second = root.meta["review"]["items"]
    caller = {"user_id": root.user_owner}
    if edit:
        result = root.AUTHORIZE({first: {"name": "Arena"}}, user=caller)
    else:
        result = root.AUTHORIZE(user=caller)
    venue, = Venue.list()
    assert venue.name == ("Arena" if edit else "Hall")
    assert venue.capacity == 50
    ref = public_id_url(venue.id, target_cls=Venue)
    assert type(event).get(event.id).venue == ref
    receipt = TTX.get(root.id).meta["review"]
    assert receipt["state"] == result["state"] == "applied"
    assert receipt["applied_refs"] == result["applied_refs"] == {
        first: ref, second: public_id_url(event.id, target_cls=type(event)),
    }
    with pytest.raises(MethodError) as stale:
        root.AUTHORIZE(user=caller)
    assert stale.value.status_code == 409
    assert len(Venue.list()) == 1


def test_dismiss_prevents_stale_approval(batch):
    root, _, _, event, Venue, _ = batch
    caller = {"user_id": root.user_owner}
    assert root.DISMISS(user=caller)["state"] == "dismissed"
    assert TTX.get(root.id).meta["review"]["state"] == "dismissed"
    with pytest.raises(MethodError) as stale:
        root.AUTHORIZE(user=caller)
    assert stale.value.status_code == 409
    assert not Venue.list()
    assert type(event).get(event.id).venue is None


@pytest.mark.parametrize("field,value", [
    ("kind", "Thread"), ("archived", True), ("source", "users/99"),
    ("target", "events/99"), ("user_owner", 99), ("agent_history", True),
    ("state", "dismissed"),
])
def test_review_reloads_root_before_deciding(batch, field, value):
    """Reject stale decisions when the stored root is no longer eligible."""
    root, *_ = batch
    patch = {field: value}
    if field == "agent_history":
        patch = {"meta": {**root.meta, **patch}}
    elif field == "state":
        patch = {"meta": {"review": {**root.meta["review"], **patch}}}
    TTX.update(root.id, patch)
    with pytest.raises(MethodError):
        root.DISMISS(user={"user_id": root.user_owner})


@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
def test_review_requires_owner_and_operation_opt_in(batch, monkeypatch, action):
    root, _, _, event, _, peer = batch
    with pytest.raises(MethodError):
        getattr(root, action)(user={"user_id": peer.id, "role": "admin"})
    monkeypatch.delattr(type(event), "__proposal_models__")
    with pytest.raises(MethodError):
        getattr(root, action)(user={"user_id": root.user_owner})
    assert TTX.get(root.id).meta["review"]["state"] == "ready"


@pytest.mark.parametrize("invalid", [
    "unknown edit", "locked field", "action", "raw reply", "self reference",
    "missing reference", "foreign reference", "other member", "create source",
])
def test_authorize_rejects_invalid_batch(batch, invalid):
    root, first, second, event, Venue, _ = batch
    Event = type(event)
    edits = {}
    if invalid == "unknown edit":
        edits = {"ERASE": {}}
    elif invalid == "locked field":
        edits = {public_id_url(first.id, target_cls=TTX): {"capacity": 100}}
    elif invalid == "action":
        TTX.update(first.id, {"data": {"action": "ERASE"}})
    elif invalid == "raw reply":
        TTX.update(first.id, {"name": "ERASE"})
    elif invalid in ("other member", "create source"):
        target = None
        if invalid == "other member":
            other = Event.create(Event(name="Other"))
            target = public_id_url(other.id, target_cls=Event)
        TTX.update(second.id, {"data": {
            **second.data, "target": target, "draft": {"name": "Changed"},
        }})
    else:
        ref = {
            "self reference": public_id_url(second.id, target_cls=TTX),
            "missing reference": public_id_url(999, target_cls=TTX),
            "foreign reference": f"https://other.invalid/TTX/{first.id}",
        }[invalid]
        TTX.update(second.id, {"data": {
            **second.data, "draft": {"venue": ref},
        }})
    with pytest.raises(MethodError):
        root.AUTHORIZE(edits, user={"user_id": root.user_owner})
    assert not Venue.list()
    assert Event.get(event.id).venue is None
    assert TTX.get(root.id).meta["review"]["state"] == "ready"


@pytest.mark.asyncio
async def test_only_committed_review_publishes_update(
    batch, attach_db, monkeypatch,
):
    """A failed receipt rolls back both writes and emits no lifecycle TX."""
    root, _, _, event, Venue, _ = batch
    Event = type(event)
    caller = {"user_id": root.user_owner}
    send = AsyncMock()
    monkeypatch.setattr(Event, "_subscribers", ["audit/logger"])
    monkeypatch.setattr(Event, "send", send)

    with closing(sqlite3.connect(attach_db)) as conn:
        conn.execute("""
            CREATE TRIGGER reject_receipt BEFORE UPDATE OF meta ON ttx
            WHEN json_extract(NEW.meta, '$.review.state') = 'applied'
            BEGIN SELECT RAISE(ABORT, 'receipt failed'); END
        """)
        with pytest.raises(MethodError) as failure:
            root.AUTHORIZE(user=caller)
        assert failure.value.status_code == 409
        assert not Venue.list()
        assert Event.get(event.id).venue is None
        assert TTX.get(root.id).meta["review"]["state"] == "ready"
        await asyncio.sleep(0)
        send.assert_not_called()
        conn.execute("DROP TRIGGER reject_receipt")

    root.AUTHORIZE(user=caller)
    assert TTX.get(root.id).meta["review"]["state"] == "applied"
    await asyncio.sleep(0)
    send.assert_awaited_once()
    tx, = send.await_args.args
    assert tx.name == "LIFECYCLE"
    assert tx.target == "audit/logger"
    assert tx.data["event"] == "after_update"
    assert tx.data["entity"]["venue"] == Event.get(event.id).venue


# Changelog (Python has no block-comment syntax).
# - 2026-12-17: Check lifecycle delivery on rollback and committed retry.
# - 2026-12-17: Exercise native proposal settlement and atomic rollback.
# - 2026-12-17: Cover owner-only decisions and reject stored action replay.
