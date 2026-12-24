"""test_review — verify non-replayable decisions via async Matrix requests.

The native Matrix addresses a synthetic domain actor; TTX, reviewer identities,
same-ID siblings and a synthetic subclass use disposable storage.
No business CRUD or providers are involved.
batch(send_context, monkeypatch) returns an isolated ready root and actor.
From the N3TX root with a prepared interpreter:
    python -m pytest --pyargs n3tx_threads.tests.test_review -q
Only opaque decision persistence belongs here; domain receipts do not."""

import asyncio
from copy import deepcopy
from types import SimpleNamespace
from typing import ClassVar

import pytest

from n3tx_actors import TX
from n3tx_actors.models.actor_model import ActorModel
from n3tx_core import config
from n3tx_core.authorize import ANYONE, NEVER
from n3tx_core.models.ref import public_id_url
from n3tx_core.utils.decorators import exposed_method_info
from n3tx_core.utils.erroring import MethodError
from n3tx_core.utils.registrar import register_model
from n3tx_threads import Message, Note, Thread, TTX
from n3tx_threads.ttx import current_review

from .test_send import send_context


@pytest.fixture
def batch(send_context, monkeypatch):
    """Pin proposals to a domain actor on the isolated native Matrix."""
    # 0. Use the existing native routing/storage isolation fixture.
    matrix, _ = send_context
    state = SimpleNamespace(
        matrix=matrix, calls=[], denied=None, snapshots=[],
        entered=asyncio.Event(), release=None, terminal="applied",
    )

    class Reviewer(ActorModel, auto_register=False):
        """Supply the saved local caller required by native settlement."""

        __tablename__ = "users"
        __storable__ = True
        __access__ = {"*": ANYONE}
        name: str

    class Event(ActorModel, auto_register=False):
        """Accept only context-bound review messages for a synthetic event."""

        __tablename__ = "events"
        __review_operations__: ClassVar[set[str]] = {"plan"}

        @classmethod
        async def REVIEW(cls, data, tx):
            """Replace complete opaque snapshots through the bound root."""
            # 0. Verify exact local binding and retain detached payloads.
            assert current_review.get()[0] is tx
            assert tx.target == state.root.target
            assert tx.source == f"ttx/{state.root.id}"
            assert tx.meta["user"] == state.caller
            assert data == {
                "operation": "plan", "review": state.ready,
                "edits": state.edits,
            }
            state.calls.append((tx.name, deepcopy(data)))
            # 1. Domain policy and source validity remain the callee's rule.
            if state.denied:
                return tx.error(state.denied, code=403)
            meta = {"review": tx.uuid, "user": state.caller}
            states = (
                ["dismissed"] if data["edits"] is None
                else ["applying", state.terminal]
            )
            # 2. The actor owns snapshot contents and stops on failed saves.
            for status in states:
                snapshot = {
                    "state": status,
                    "opaque": {"values": [status, None, {"count": 3}]},
                }
                saved = await matrix.request(TX(
                    "SET_REVIEW", tx.target, tx.source, snapshot, meta,
                ))
                if saved.is_error:
                    return tx.error("snapshot rejected", saved.data["code"])
                assert saved.data == {}
                state.snapshots.append(deepcopy(snapshot))
                if status == "applying":
                    state.entered.set()
                    if state.release is not None:
                        await state.release.wait()
            return {}

    monkeypatch.setattr(config, "DEBUG", False)
    register_model(Reviewer, storage=TTX.storage)
    register_model(Event)
    matrix.register(Event)
    owner = Reviewer.create(Reviewer(name="Owner"))
    peer = Reviewer.create(Reviewer(name="Peer"))
    state.caller = {"user_id": owner.id}
    state.peer = {"user_id": peer.id, "role": "admin"}
    state.Event = Event
    state.root = TTX.create(TTX.from_tx(
        TX("plan", f"users/{owner.id}", "events/7", data={}),
        user_owner=owner.id,
    ))
    # 1. A ready decision needs no manifest or domain-specific fields.
    state.ready = {"state": "ready", "opaque": {"choices": [1, None, "3"]}}
    state.root = TTX.update(state.root.id, {
        "meta": {"review": deepcopy(state.ready)},
    })
    state.edits = {}
    return state


@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
def test_review_routes_deny_by_default(action):
    """Require application opt-in for either HTTP settlement route."""
    # 0. Inspect native route declarations without executing them.
    info = exposed_method_info(TTX, action)
    assert info.requires_instance
    assert info.endpoint["route"] == "/" + action.lower()
    assert info.endpoint["methods"] == ["POST"]
    assert info.endpoint.get("access") is None
    assert TTX.__access__ == {"*": NEVER}


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
@pytest.mark.parametrize("enabled", [False, True])
async def test_matrix_review_requires_exact_model_opt_in(
    batch, monkeypatch, action, enabled,
):
    """Model action grants enable review without changing route metadata."""
    # 0. Keep generic access denied even when one decision is enabled.
    policy = {"*": NEVER}
    if enabled:
        policy[action] = ANYONE
    monkeypatch.setattr(TTX, "__access__", policy)
    batch.edits = {} if action == "AUTHORIZE" else None
    before = TTX.get(batch.root.id).model_dump(mode="json")
    # 1. Exercise native caller-aware Matrix authorization and settlement.
    reply = await batch.matrix.request(TX(
        action, batch.root.source, "ttx", {"id": batch.root.id},
        {"user": batch.caller},
    ), timeout=2)
    if enabled:
        assert not reply.is_error, reply.data
        expected = "applied" if action == "AUTHORIZE" else "dismissed"
        assert reply.data["state"] == expected
        assert len(batch.calls) == 1
    else:
        assert reply.is_error
        assert reply.data["code"] == 403
        assert batch.calls == []
        assert TTX.get(batch.root.id).model_dump(mode="json") == before
    assert exposed_method_info(TTX, action).endpoint.get("access") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
@pytest.mark.parametrize("model", [None, Thread, Message, Note])
async def test_subtype_cannot_review_colliding_base_execution(
    batch, monkeypatch, action, model,
):
    """A real saved subtype cannot borrow base TTX decision authority."""
    # 0. Copy every review field into an independent same-ID subtype row.

    class SpecializedTTX(TTX, auto_register=False):
        """Persist a separate execution-like envelope without base authority."""

        __tablename__ = "specialized_ttx"

    if model is None:
        model = SpecializedTTX
        register_model(model, storage=TTX.storage)
        model.__children__, model.__interceptors__ = {}, {}
        batch.matrix.register(model)
    monkeypatch.setattr(model, "__access__", {
        "*": NEVER, "AUTHORIZE": ANYONE, "DISMISS": ANYONE,
    })
    fields = {**batch.root.model_dump(), "id": 0}
    if model in (Message, Note):
        fields["desc"] = "Not an execution decision"
    row = model.create(model(**fields))
    assert row.id == batch.root.id
    before = TTX.get(batch.root.id).model_dump(mode="json")
    # 1. Matrix denies every subtype; only actual subclasses inherit actions.
    reply = await batch.matrix.request(TX(
        action, batch.root.source, model.__tablename__,
        {"id": row.id}, {"user": batch.caller},
    ), timeout=2)
    assert reply.is_error
    if model is SpecializedTTX:
        with pytest.raises(MethodError):
            await getattr(row, action)(user=batch.caller)
    else:
        assert not hasattr(model, action)
    assert batch.calls == []
    assert TTX.get(batch.root.id).model_dump(mode="json") == before
    assert model.get(row.id).meta == row.meta


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
async def test_review_dispatches_bound_operation_and_opaque_snapshot(
    batch, action,
):
    """Bind caller and snapshot without interpreting domain data or edits."""
    # 0. Exercise both async actions through the real local Matrix.
    state = batch
    state.edits = (
        {"opaque-key": {"name": "Revised"}} if action == "AUTHORIZE" else None
    )
    if action == "AUTHORIZE":
        result = await state.root.AUTHORIZE(state.edits, user=state.caller)
    else:
        result = await state.root.DISMISS(user=state.caller)
    # 1. Persist the complete opaque outcome and prevent resubmission.
    expected = "applied" if action == "AUTHORIZE" else "dismissed"
    assert result["state"] == expected
    review = TTX.get(state.root.id).meta["review"]
    assert review["state"] == expected
    assert [name for name, _ in state.calls] == ["REVIEW"]
    assert review == state.snapshots[-1]
    assert result == {
        **review, "ttx_ref": public_id_url(state.root.id, target_cls=TTX),
    }
    assert [snapshot["state"] for snapshot in state.snapshots] == (
        ["applying", "applied"] if action == "AUTHORIZE" else ["dismissed"]
    )
    calls = deepcopy(state.calls)
    for repeat in ("AUTHORIZE", "DISMISS"):
        with pytest.raises(MethodError) as stale:
            await getattr(state.root, repeat)(user=state.caller)
        assert stale.value.status_code == 409
    assert state.calls == calls
    assert current_review.get() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
@pytest.mark.parametrize("denied", ["read", "update", "source_changed"])
async def test_domain_policy_denial_blocks_settlement(batch, action, denied):
    """Domain checks can reject either decision without partial application."""
    # 0. Reject the saved source at its domain owner.
    state = batch
    state.denied = denied
    state.edits = {} if action == "AUTHORIZE" else None
    with pytest.raises(MethodError) as error:
        await getattr(state.root, action)(user=state.caller)
    # 1. No proposal is dispatched or settled after a failed preflight.
    assert error.value.status_code == 403
    assert [name for name, _ in state.calls] == ["REVIEW"]
    assert TTX.get(state.root.id).meta["review"] == state.root.meta["review"]
    assert current_review.get() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
async def test_review_requires_owner_and_operation_opt_in(
    batch, monkeypatch, action,
):
    """Reject forged ownership and absent opt-in before domain dispatch."""
    # 0. An unrelated admin cannot settle the owner's review.
    state = batch
    with pytest.raises(MethodError):
        await getattr(state.root, action)(user=state.peer)
    monkeypatch.setattr(state.Event, "__review_operations__", set())
    with pytest.raises(MethodError):
        await getattr(state.root, action)(user=state.caller)
    # 1. Neither rejection reaches the domain actor.
    assert state.calls == []
    assert TTX.get(state.root.id).meta["review"] == state.root.meta["review"]


@pytest.mark.asyncio
@pytest.mark.parametrize("forged", ["source", "target", "user", "review"])
async def test_snapshot_requires_exact_live_binding(batch, monkeypatch, forged):
    """Reject an altered causal address, caller or correlation token."""
    # 0. Corrupt only the bound snapshot request, not the outer decision.
    matrix_type = type(batch.matrix)
    request = matrix_type.request

    async def forge_binding(self, tx, *args, **kwargs):
        """Alter one authority-bearing field before native dispatch."""
        if tx.name == "SET_REVIEW":
            if forged == "source":
                tx.source = "events/99"
            elif forged == "target":
                tx.target = f"ttx/{batch.root.id + 99}"
            elif forged == "user":
                tx.meta["user"] = batch.peer
            else:
                tx.meta["review"] = "forged-token"
        return await request(self, tx, *args, **kwargs)

    monkeypatch.setattr(matrix_type, "request", forge_binding)
    with pytest.raises(MethodError) as error:
        await batch.root.AUTHORIZE(user=batch.caller)
    # 1. Failed binding cannot consume a ready decision or leak authority.
    assert error.value.status_code == 403
    assert batch.snapshots == []
    assert TTX.get(batch.root.id).meta["review"] == batch.ready
    assert current_review.get() is None


@pytest.mark.asyncio
async def test_snapshot_without_live_review_is_denied(batch):
    """A plausible source and caller cannot replace an unbound decision."""
    # 0. Send directly without entering the originating REVIEW context.
    reply = await batch.matrix.request(TX(
        "SET_REVIEW", batch.root.target, f"ttx/{batch.root.id}",
        {"state": "dismissed"},
        {"user": batch.caller, "review": "unbound-token"},
    ), timeout=2)
    # 1. The root stays ready without an in-process authority binding.
    assert reply.is_error
    assert reply.data["code"] == 403
    assert TTX.get(batch.root.id).meta["review"] == batch.ready
    assert current_review.get() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("transport", [
    {"req": "captured-request"},
    {"seq": 0},
    {"stream": True},
    {"stream_end": True},
    {"error": True},
    {
        "req": "captured-request", "seq": 3, "stream": True,
        "stream_end": True, "error": False,
    },
])
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
async def test_review_preserves_captured_transport_metadata(
    batch, transport, action,
):
    """Allow native transport siblings without interpreting opaque reviews."""
    # 0. Retain captured transport metadata beside the ready decision.
    TTX.update(batch.root.id, {
        "meta": {**deepcopy(transport), "review": deepcopy(batch.ready)},
    })
    batch.edits = {} if action == "AUTHORIZE" else None
    # 1. Both decisions replace only review and preserve transport siblings.
    result = await getattr(batch.root, action)(user=batch.caller)
    expected = "applied" if action == "AUTHORIZE" else "dismissed"
    assert result["state"] == expected
    assert TTX.get(batch.root.id).meta == {
        **transport, "review": batch.snapshots[-1],
    }
    assert result == {
        **batch.snapshots[-1],
        "ttx_ref": public_id_url(batch.root.id, target_cls=TTX),
    }
    assert len(batch.calls) == 1
    assert current_review.get() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("sibling", ["agent_history", "unrelated"])
@pytest.mark.parametrize("history", [
    None, False, True, {}, {"scope": "synthetic"},
])
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
async def test_mixed_agent_history_cannot_review(
    batch, history, action, sibling,
):
    """Reject any nontransport sibling, including falsey history markers."""
    # 0. Preserve the opaque decision while adding incompatible metadata.
    before = {"review": batch.ready, sibling: history}
    TTX.update(batch.root.id, {"meta": before})
    # 1. Mixed history never reaches the operation or changes persistence.
    with pytest.raises(MethodError) as error:
        await getattr(batch.root, action)(user=batch.caller)
    assert error.value.status_code == 409
    assert batch.calls == []
    assert TTX.get(batch.root.id).meta == before
    assert current_review.get() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    {"agent_history": None},
    {"agent_history": False},
    {"agent_history": True},
    {"unrelated": {"marker": "concurrent"}},
    {"seq": 2},
])
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
async def test_metadata_change_between_preflight_and_claim_is_preserved(
    batch, monkeypatch, change, action,
):
    """Compare all metadata so a competing write cannot lose an update."""
    # 0. Start with allowed transport metadata and inject after preflight.
    initial = {
        "review": deepcopy(batch.ready), "req": "captured-request", "seq": 1,
    }
    TTX.update(batch.root.id, {"meta": initial})
    batch.edits = {} if action == "AUTHORIZE" else None
    matrix_type = type(batch.matrix)
    request = matrix_type.request
    injected = []

    async def change_metadata(self, tx, *args, **kwargs):
        """Persist a competing metadata edit before the first snapshot CAS."""
        if tx.name == "SET_REVIEW" and not injected:
            before = TTX.get(batch.root.id).meta
            assert before == initial
            updated = {**deepcopy(before), **deepcopy(change)}
            TTX.update(batch.root.id, {"meta": updated})
            injected.append(updated)
        return await request(self, tx, *args, **kwargs)

    monkeypatch.setattr(matrix_type, "request", change_metadata)
    with pytest.raises(MethodError) as error:
        await getattr(batch.root, action)(user=batch.caller)
    # 1. The failed CAS leaves the concurrent metadata and ready state intact.
    assert error.value.status_code == 409
    assert injected == [{**initial, **change}]
    assert TTX.get(batch.root.id).meta == injected[0]
    assert TTX.get(batch.root.id).meta["review"] == batch.ready
    assert len(batch.calls) == 1
    assert batch.snapshots == []
    assert not batch.entered.is_set()
    assert current_review.get() is None


@pytest.mark.asyncio
async def test_opaque_partial_snapshot_is_terminal(batch):
    """Preserve a domain-chosen partial snapshot without interpreting it."""
    # 0. The operation, not TTX, chooses the opaque terminal result.
    batch.terminal = "partial"
    result = await batch.root.AUTHORIZE(user=batch.caller)
    # 1. No domain receipts are required to persist a terminal decision.
    review = TTX.get(batch.root.id).meta["review"]
    assert review == batch.snapshots[-1]
    assert result == {
        **review, "ttx_ref": public_id_url(batch.root.id, target_cls=TTX),
    }
    assert review["state"] == "partial"
    with pytest.raises(MethodError) as stale:
        await batch.root.AUTHORIZE(user=batch.caller)
    assert stale.value.status_code == 409
    assert len(batch.calls) == 1
    assert TTX.get(batch.root.id).meta["review"] == review
    assert current_review.get() is None


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["AUTHORIZE", "DISMISS"])
async def test_outer_lost_reply_returns_durable_terminal_result(
    batch, monkeypatch, action,
):
    """A lost outer reply cannot erase a confirmed terminal decision."""
    # 0. Lose the outer acknowledgement after terminal persistence.
    state = batch
    state.edits = {} if action == "AUTHORIZE" else None
    matrix_type = type(state.matrix)
    request = matrix_type.request

    async def lose_reply(self, tx, *args, **kwargs):
        """Discard the outer reply while preserving native dispatch."""
        reply = await request(self, tx, *args, **kwargs)
        if tx.name == "REVIEW":
            raise asyncio.TimeoutError("Synthetic lost acknowledgement")
        return reply

    monkeypatch.setattr(matrix_type, "request", lose_reply)
    result = await getattr(state.root, action)(user=state.caller)
    # 1. Return the durable result rather than inventing uncertainty.
    review = TTX.get(state.root.id).meta["review"]
    assert review == state.snapshots[-1]
    assert review["state"] == (
        "applied" if action == "AUTHORIZE" else "dismissed"
    )
    assert result == {
        **review, "ttx_ref": public_id_url(state.root.id, target_cls=TTX),
    }
    assert len(state.calls) == 1
    with pytest.raises(MethodError):
        await state.root.AUTHORIZE(user=state.caller)
    assert len(state.calls) == 1
    assert current_review.get() is None


@pytest.mark.asyncio
async def test_lost_claim_reply_never_reopens_decision(batch, monkeypatch):
    """A committed claim remains non-replayable after its reply is lost."""
    # 0. Drop the claim acknowledgement only after its native persistence.
    matrix = type(batch.matrix)
    request = matrix.request

    async def lose_progress(self, tx, *args, **kwargs):
        """Drop the saved applying acknowledgement after persistence."""
        reply = await request(self, tx, *args, **kwargs)
        if tx.name == "SET_REVIEW" and tx.data["state"] == "applying":
            return tx.error("Lost snapshot acknowledgement", 504)
        return reply

    monkeypatch.setattr(matrix, "request", lose_progress)
    with pytest.raises(MethodError):
        await batch.root.AUTHORIZE(user=batch.caller)
    # 1. No terminal snapshot or second dispatch follows an unconfirmed claim.
    review = TTX.get(batch.root.id).meta["review"]
    assert review["state"] == "applying"
    assert batch.snapshots == []
    for action in ("AUTHORIZE", "DISMISS"):
        with pytest.raises(MethodError) as stale:
            await getattr(batch.root, action)(user=batch.caller)
        assert stale.value.status_code == 409
    assert len(batch.calls) == 1
    assert TTX.get(batch.root.id).meta["review"] == review
    assert current_review.get() is None


@pytest.mark.asyncio
async def test_terminal_storage_outage_prevents_replay(batch):
    """Keep a durable applying claim when the terminal snapshot cannot save."""
    # 0. Allow the claim, then reject only terminal snapshot writes.
    state = batch
    with TTX.storage._connection() as conn, conn:
        conn.execute("""
            CREATE TRIGGER reject_progress BEFORE UPDATE OF meta ON ttx
            WHEN json_extract(NEW.meta, '$.review.state') = 'applied'
            BEGIN SELECT RAISE(ABORT, 'checkpoint outage'); END
        """)
    with pytest.raises(MethodError):
        await state.root.AUTHORIZE(user=state.caller)
    # 1. A failed terminal save never reopens the durable claim.
    review = TTX.get(state.root.id).meta["review"]
    assert review == state.snapshots[0]
    assert review["state"] == "applying"
    assert len(state.snapshots) == 1
    assert len(state.calls) == 1
    # 2. A missing checkpoint never makes the operation eligible for replay.
    for action in ("AUTHORIZE", "DISMISS"):
        with pytest.raises(MethodError) as stale:
            await getattr(state.root, action)(user=state.caller)
        assert stale.value.status_code == 409
    assert len(state.calls) == 1
    assert TTX.get(state.root.id).meta["review"] == review
    assert current_review.get() is None


@pytest.mark.asyncio
async def test_cancelled_review_remains_claimed_and_cannot_replay(batch):
    """Propagate cancellation without reopening an in-flight decision."""
    # 0. Cancel while the actual domain apply waits on its fixture-owned gate.
    state = batch
    state.release = asyncio.Event()
    task = asyncio.create_task(state.root.AUTHORIZE(user=state.caller))
    try:
        await asyncio.wait_for(state.entered.wait(), timeout=2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        state.release.set()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    # 1. Keep the complete durable claim even without an operation reply.
    review = TTX.get(state.root.id).meta["review"]
    assert review["state"] == "applying"
    assert review == state.snapshots[0]
    assert len(state.calls) == 1
    # 2. Neither decision may replay an effect whose outcome is unconfirmed.
    for action in ("AUTHORIZE", "DISMISS"):
        with pytest.raises(MethodError) as stale:
            await getattr(state.root, action)(user=state.caller)
        assert stale.value.status_code == 409
    assert len(state.calls) == 1
    assert TTX.get(state.root.id).meta["review"] == review
    assert current_review.get() is None


@pytest.mark.asyncio
async def test_concurrent_submit_claims_one_decision(batch):
    """A competing submission cannot enter an in-flight review."""
    # 0. Hold the first apply while submitting the same saved root.
    state = batch
    state.release = asyncio.Event()
    first = asyncio.create_task(state.root.AUTHORIZE(user=state.caller))
    try:
        await asyncio.wait_for(state.entered.wait(), timeout=2)
        with pytest.raises(MethodError) as busy:
            await asyncio.wait_for(
                state.root.AUTHORIZE(user=state.caller), timeout=2,
            )
        assert busy.value.status_code == 409
    finally:
        state.release.set()
        await asyncio.wait_for(first, timeout=2)
    # 1. The losing request cannot claim or complete a competing decision.
    assert [name for name, _ in state.calls] == ["REVIEW"]
    assert [snapshot["state"] for snapshot in state.snapshots] == [
        "applying", "applied",
    ]
    assert TTX.get(state.root.id).meta["review"] == state.snapshots[-1]
    assert current_review.get() is None


# Changelog (Python has no block-comment syntax).
# - 2026-12-24: Cover closed review metadata, captured transport siblings and
#   full-metadata CAS conflicts without overwriting concurrent markers.
# - 2026-12-24: Exercise opaque SET_REVIEW snapshots without domain receipts;
#   retain review boundaries, failure isolation and durable lost-reply results.
# - 2026-12-23: Patch Matrix.request on its class for lost-reply simulation.
# - 2026-12-23: Preserve uncertain claims after checkpoint loss or cancellation.
# - 2026-12-23: Replace generic settlement with bound async domain dispatch.
# - 2026-12-23: Keep dismissal lock-free without bypassing source policies.
# - 2026-12-17: Check lifecycle delivery on rollback and committed retry.
# - 2026-12-17: Exercise native proposal settlement and atomic rollback.
# - 2026-12-17: Cover owner-only decisions and reject stored action replay.
# - 2026-12-23: Verify one domain dispatch with acknowledged progress.
# - 2026-12-23: Require exact model grants for Matrix review and reject
#   same-ID subtype attempts to settle base execution rows.
# - 2026-12-23: Test inherited review guards only on actual TTX subclasses.
