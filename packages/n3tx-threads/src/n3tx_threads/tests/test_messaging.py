"""test_messaging — protect Matrix DM identity and Message preview updates.

From the N3TX root with a prepared interpreter:
    python -m pytest --pyargs n3tx_threads.tests.test_messaging -q
send_context isolates Matrix and disposable SQLite. Synthetic Users need no
app or providers; only the messaging fixture opts into Thread actions."""

from types import SimpleNamespace

import pytest

from n3tx_actors import TX
from n3tx_actors.models.actor_model import ActorModel
from n3tx_core.authorize import ANYONE, NEVER
from n3tx_core.utils.decorators import exposed_method_info
from n3tx_core.utils.registrar import register_model
from n3tx_threads import Message, Note, TTX, Thread, ThreadedMixin

from .test_send import send_context


@pytest.fixture
def messaging(send_context, monkeypatch):
    """Opt into Thread actions with disposable local users and routing."""
    # 0. Reuse native isolation without application imports.
    matrix, _ = send_context
    monkeypatch.setattr(Thread, "__access__", {
        "*": NEVER, "OPEN_THREAD": ANYONE, "MESSAGE": ANYONE,
        "MARK_READ": ANYONE,
    })

    class User(ThreadedMixin, ActorModel, auto_register=False):
        """Receive DMs through native exposed-action dispatch."""

        __tablename__ = "users"
        __storable__ = True
        __access__ = {"*": ANYONE}
        name: str

    register_model(User, storage=TTX.storage)
    matrix.register(User)
    owner, peer = [User.create(User(name=name)) for name in ("Owner", "Peer")]
    return SimpleNamespace(
        matrix=matrix, caller={"user_id": owner.id},
        other={"user_id": peer.id, "role": "admin"},
        owner=f"users/{owner.id}", peer=f"users/{peer.id}",
    )


async def _request(state, name, data, user, target="threads"):
    """Dispatch an action with explicit trusted caller metadata."""
    tx = TX(name, state.owner, target, data, {"user": user})
    return await state.matrix.request(tx, timeout=1)


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["OPEN_THREAD", "MESSAGE", "MARK_READ"])
async def test_default_thread_actions_deny_raw_without_side_effects(
    send_context, action,
):
    """Unconfigured Thread endpoints deny authenticated raw Matrix callers."""
    # 0. Register real local callers without using the opt-in fixture.
    matrix, _ = send_context

    class User(ThreadedMixin, ActorModel, auto_register=False):
        """Provide valid synthetic identities for the denied action."""

        __tablename__ = "users"
        __storable__ = True
        __access__ = {"*": ANYONE}
        name: str

    register_model(User, storage=TTX.storage)
    matrix.register(User)
    owner = User.create(User(name="Owner"))
    peer = User.create(User(name="Peer"))
    root = Thread._pair(owner.id, f"users/{peer.id}")
    Thread.update(root.id, {"status": "UNREAD"})
    before = Thread.get(root.id).model_dump(mode="json")
    endpoint = exposed_method_info(Thread, action).endpoint
    assert endpoint.get("access") is None
    assert Thread.__access__ == {"*": NEVER}
    data = {"peer": f"users/{peer.id}"} if action == "OPEN_THREAD" else {
        "id": root.id,
    }
    if action == "MESSAGE":
        data["desc"] = "Must not send"
    # 1. Denial precedes domain writes, sending and read acknowledgements.
    reply = await matrix.request(TX(
        action, f"users/{owner.id}", "threads", data=data,
        meta={"user": {"user_id": owner.id}},
    ), timeout=1)
    assert reply.is_error
    assert reply.data["code"] == 403
    assert [row.model_dump(mode="json") for row in Thread.list()] == [before]
    assert Message.list() == Note.list() == TTX.list() == []


def test_thread_subclass_keeps_declared_policy_and_inherited_operations():
    """Explicit subclass policy does not erase inherited DM storage methods."""
    # 0. Declare a native subtype without registering another runtime actor.

    class SpecializedThread(Thread, auto_register=False):
        """Retain explicit local policy while reusing Thread operations."""

        __tablename__ = "specialized_threads"
        __access__ = {"*": NEVER, "read": ANYONE}
    # 1. Policy remains explicit and shared behavior is inherited unchanged.
    assert SpecializedThread.__access__ == {"*": NEVER, "read": ANYONE}
    assert SpecializedThread.ATTACH is Thread.ATTACH
    assert SpecializedThread.history is Thread.history


@pytest.mark.asyncio
async def test_matrix_send_no_echo_and_sender_confirmation(messaging):
    """Trust metadata over body identity and observe one real receiver send."""
    # 0. Open as the trusted caller despite a forged body owner.
    s = messaging
    opened = await _request(s, "OPEN_THREAD", {
        "peer": s.peer, "user": s.other,
    }, s.caller)
    assert not opened.is_error, opened.data
    root_id = opened.data["id"]
    deliveries = []
    s.matrix.use(
        lambda tx: deliveries.append(tx) or tx
        if tx.name == "MESSAGE" and tx.target == "users" else tx, on="inbox",
    )
    # 1. Native forwarding creates two copies, never an echo.
    sent = await _request(s, "MESSAGE", {
        "id": root_id, "desc": "Hello", "user": s.other,
    }, s.caller)
    assert not sent.is_error, sent.data
    assert sent.data == Thread.get(root_id).model_response()
    assert len(Message.list()) == 2
    assert TTX.list() == []
    assert len(deliveries) == 1
    assert deliveries[0].source == s.owner
    assert deliveries[0].meta["user"] == s.caller
    # 2. Reading the unread receiver root must not change the sender.
    receiver = Thread._pair(s.other["user_id"], s.owner)
    assert receiver.status == "UNREAD"
    read = await _request(s, "MARK_READ", {"id": receiver.id}, s.other)
    assert not read.is_error, read.data
    assert read.data == Thread.get(receiver.id).model_response()
    assert read.data["status"] == "READ"
    assert Thread.get(root_id).model_response() == sent.data


@pytest.mark.asyncio
@pytest.mark.parametrize("action,caller", [
    ("OPEN_THREAD", "missing"), ("MESSAGE", "missing"),
    ("MESSAGE", "other"), ("MARK_READ", "missing"), ("MARK_READ", "other"),
])
async def test_matrix_spoofed_owner_is_not_authority(messaging, action, caller):
    """Raw Matrix cannot bypass authentication or owned-root domain checks."""
    # 0. Both body and TX source claim ownership; only metadata is authority.
    s = messaging
    root = Thread._pair(s.caller["user_id"], s.peer)
    before = root.model_dump(mode="json")
    data = {"id": root.id, "user": s.caller}
    if action == "MESSAGE":
        data["desc"] = "Forbidden"
    if action == "OPEN_THREAD":
        data = {"peer": s.peer, "user": s.caller}
    reply = await _request(
        s, action, data, s.other if caller == "other" else None,
    )
    # 1. Rejections have no stored side effects.
    assert reply.is_error
    assert reply.data["code"] == (403 if caller == "other" else 401)
    assert Thread.get(root.id).model_dump(mode="json") == before
    assert Message.list() == []


@pytest.mark.asyncio
async def test_malformed_archived_root_reopens_and_repairs(messaging):
    """Pair lookup must not decode a malformed historical JSON preview."""
    # 0. Persist bad JSON content, then reopen through real Matrix dispatch.
    s = messaging
    root = Thread._pair(s.caller["user_id"], s.peer)
    Thread.update(root.id, {
        "archived": True, "latest": {"bad": True},
        "data": {"opaque": [1]},
    })
    opened = await _request(s, "OPEN_THREAD", {"peer": s.peer}, s.caller)
    assert not opened.is_error, opened.data
    assert opened.data == Thread.get(root.id).model_response()
    assert opened.data["latest"] == {"bad": True}
    assert opened.data["data"] == {"opaque": [1]}
    # 1. Receipt reuses the archive and refreshes latest through ATTACH.
    Thread.update(root.id, {"archived": True})
    reply = await _request(s, "MESSAGE", {
        "id": s.caller["user_id"], "desc": "Replacement",
    }, s.other, target="users")
    assert not reply.is_error, reply.data
    refreshed = Thread.get(root.id)
    child, = refreshed.history()
    assert type(child) is Message
    assert refreshed.latest == child.model_dump(mode="json")
    assert refreshed.latest["desc"] == "Replacement"
    assert len(Thread.list()) == 1
    assert len(Message.list()) == 1
    assert TTX.list() == []


def test_direct_child_move_archive_and_delete_invalidate_previews(messaging):
    """Refresh same-owner move endpoints and retain archived parent state."""
    # 0. Attach once, then mutate the native Message child directly.
    s = messaging
    first = Thread._pair(s.caller["user_id"], s.peer)
    second = Thread.create(Thread(
        source="users/3", target=s.owner, user_owner=s.caller["user_id"],
    ))
    child = first.ATTACH(Message(source=s.owner, target=s.peer, desc="Move"))
    Message.update(child.id, {"target": f"threads/{second.id}"})
    assert Thread.get(first.id).latest is None
    assert Thread.get(second.id).latest["id"] == child.id
    # 1. Archive excludes the child; deletion also refreshes archived parents.
    Message.update(child.id, {"archived": True})
    assert Thread.get(second.id).latest is None
    Message.update(child.id, {"archived": False})
    assert Thread.get(second.id).latest["id"] == child.id
    Thread.update(second.id, {"archived": True})
    Message.delete(child.id)
    assert Thread.get(second.id, archived=True).latest is None


def test_foreign_owner_move_cannot_repair_or_read_other_preview(messaging):
    """A target string cannot grant cross-owner history or preview writes."""
    # 0. Seed a foreign owner's preview and retain its exact stored snapshot.
    s = messaging
    first = Thread._pair(s.caller["user_id"], s.peer)
    foreign = Thread._pair(s.other["user_id"], s.owner)
    foreign.ATTACH(Message(source=s.owner, target=s.peer, desc="Private"))
    Thread.update(foreign.id, {"latest": {"historical": "retain"}})
    before = Thread.get(foreign.id).model_dump(mode="json")
    child = first.ATTACH(Message(source=s.owner, target=s.peer, desc="Move"))
    # 1. Move, archive and deletion only repair roots matching child ownership.
    Message.update(child.id, {"target": f"threads/{foreign.id}"})
    assert Thread.get(first.id).latest is None
    assert Thread.get(foreign.id).model_dump(mode="json") == before
    assert child.id not in {row.id for row in foreign.history()}
    Message.update(child.id, {"archived": True})
    Message.delete(child.id)
    assert Thread.get(foreign.id).model_dump(mode="json") == before


@pytest.mark.asyncio
@pytest.mark.parametrize("model", [Thread, Message, Note])
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
async def test_raw_review_dispatch_is_denied_for_dm_models(
    messaging, model, action,
):
    """Raw Matrix cannot invoke inherited reviews on nonexecution records."""
    # 0. Valid records must not inherit execution-only review handlers.
    s = messaging
    root = Thread._pair(s.caller["user_id"], s.peer)
    if model is Thread:
        row = root
    elif model is Message:
        row = root.ATTACH(Message(
            source=s.owner, target=s.peer, desc="No review",
        ))
    else:
        row = Note.create(Note(
            source=s.owner, target=s.peer, desc="No review",
        ))
    before = row.model_dump(mode="json")
    # 1. Authenticated raw dispatch must reject rather than use base handlers.
    reply = await _request(
        s, action, {"id": row.id}, s.caller, target=model.__tablename__,
    )
    assert reply.is_error
    assert model.get(row.id).model_dump(mode="json") == before
    assert TTX.list() == []


# Changelog (Python has no native block-comment syntax).
# - 2026-12-23: Cover Matrix DM identity, delivery, reopen and preview repair.
# - 2026-12-23: Trim duplicate HTTP coverage; add direct cache invalidation.
# - 2026-12-23: Check receiver-only Matrix reads and retained bad previews.
# - 2026-12-23: Use native tables and top-level previews; enforce owner-local
#   repair and deny raw inherited review actions on DM records.
# - 2026-12-23: Opt into endpoint grants only in messaging fixtures; cover
#   default raw denial and explicit subtype policy with inherited operations.
# - 2026-12-23: Opt in through exact model action policies, not decorators.
