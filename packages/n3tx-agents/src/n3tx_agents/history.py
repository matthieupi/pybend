"""history — authorize execution TTX roots and decode SDK replay for Agent.

    create_history(target, *, user, scope=None) → saved TTX
    get_history(ttx_ref, *, user, action="read") → authorized TTX
    authorize_history(ttx, *, user, action="read", scope=None) → fresh TTX
    chat_history(ttx) → active SDK messages in insertion order

Register TTX with storage. Scope never grants business permissions and
subtype IDs never refer to execution records. Authorize before decoding:
    owner = Agent.get_history(reference, user=caller)
    messages = Agent.chat_history(owner)"""

from pydantic_ai.messages import ModelMessagesTypeAdapter

from n3tx_actors.actor import Actor
from n3tx_actors.tx import TX
from n3tx_core.authorize import AccessContext, OWNER, ROLE
from n3tx_core.models.ref import Ref, local_ref_id, public_id_url
from n3tx_threads import TTX

from .utils import _agent_addr, _caller_user


HISTORY_CODEC = "pydantic-ai/v1"
_HISTORY_ACCESS = OWNER | ROLE("admin")


def _scope_ref(scope: Ref | None) -> Ref | None:
    """Validate nullable canonical local metadata without reading its target."""
    if scope is None:
        return None
    # 0. Reject remote, numeric and noncanonical identifiers without I/O.
    reference = Ref(scope)
    ident = local_ref_id(reference)
    if (
        type(ident) is not int or not 0 < ident <= 2**63 - 1
        or Ref.id(reference) != str(ident) or str(scope) != str(reference)
    ):
        raise ValueError("History scope must be a canonical local reference")
    return reference


def _assert_scope(binding: Ref | None, scope: Ref | None) -> None:
    """Compare a supplied scope with a validated history binding."""
    if scope is not None and _scope_ref(scope) != binding:
        raise ValueError("History scope does not match")


def authorize_history(
    ttx: TTX, *, user, action: str = "read", scope: Ref | None = None,
) -> TTX:
    """Reload an agent root and apply private owner/admin history policy.

    A non-null supplied scope asserts equality, never rebinding. Callers needing
    an explicit null assertion compare the returned data.scope themselves.
    None callers retain trusted native semantics; DM roots never qualify."""
    if type(ttx) is not TTX or ttx.id <= 0:
        raise ValueError("History requires a saved TTX owner")
    return _authorize_id(ttx.id, user=user, action=action, scope=scope)


def _authorize_id(
    ident: int, *, user, action: str, scope: Ref | None = None,
) -> TTX:
    """Authorize one fresh active or archived root for a checked TTX ID."""
    # 0. Saved declaration and explicit scope presence distinguish agent roots.
    owner = TTX.get(ident) or TTX.get(ident, archived=True)
    if owner is None:
        raise ValueError("History owner is unavailable")
    if type(owner) is not TTX or owner.id != ident:
        raise ValueError("History requires a saved TTX owner")
    if owner.meta.get("agent_history") is not True or "scope" not in owner.data:
        raise ValueError("TTX is not an agent history root")
    _assert_scope(_scope_ref(owner.data["scope"]), scope)
    # 1. Use native rules without granting admins access to generic TTX/DMs.
    if action not in {"read", "update", "delete", "list"}:
        raise ValueError("Unsupported history action")
    caller = _caller_user(user)
    if caller is not None:
        if not isinstance(caller, dict):
            raise TypeError("Caller must be a native identity mapping")
        context = AccessContext(
            user=caller, action=action, model_class=TTX, resource=owner,
        )
        if not _HISTORY_ACCESS.evaluate(context):
            raise PermissionError("Access denied for agent history")
    return owner


def get_history(ttx_ref: str, *, user, action: str = "read") -> TTX:
    """Resolve one exact local /TTX/id URL and authorize its saved root."""
    # 0. A public handle is never an integer or an alias into another table.
    if not isinstance(ttx_ref, str) or not ttx_ref:
        raise ValueError("A canonical TTX reference is required")
    reference = Ref(ttx_ref)
    ident = local_ref_id(reference, target_cls=TTX)
    if (
        type(ident) is not int or not 0 < ident <= 2**63 - 1
        or ttx_ref != public_id_url(ident, target_cls=TTX)
    ):
        raise ValueError("A canonical local TTX reference is required")
    return _authorize_id(ident, user=user, action=action)


def create_history(target, *, user, scope: Ref | None = None) -> TTX:
    """Create one declared root with actual actor and caller attribution."""
    from .threaded_mixin import current_execution

    # 0. Validate metadata and identity before any storage write.
    binding = _scope_ref(scope)
    caller = _caller_user(user)
    if caller is not None and not isinstance(caller, dict):
        raise TypeError("Caller must be a native identity mapping")
    user_id = caller.get("user_id") if caller is not None else None
    if caller is not None and (type(user_id) is not int or user_id <= 0):
        raise PermissionError("An authenticated caller is required")
    router = Actor.root()
    if router is None:
        raise RuntimeError("No Matrix root is available")
    active = current_execution.get()
    source = (
        f"ttx/{active.id}" if active is not None
        else f"users/{user_id}" if user_id is not None else router.addr
    )
    cls = target if isinstance(target, type) else type(target)
    # 1. The declaration is written only by this trusted server creation path.
    return TTX.create(TTX.from_tx(TX(
        "AGENTIC", source, _agent_addr(target, cls),
        data={"scope": binding}, meta={"agent_history": True},
    ), user_owner=user_id))


def chat_history(ttx: TTX) -> list:
    """Decode active incoming codec records; callers own authorization."""
    # 0. Require a saved owner, but do not silently mutate or repair evidence.
    if type(ttx) is not TTX or ttx.id <= 0:
        raise ValueError("History requires a saved TTX owner")
    if not (TTX.get(ttx.id) or TTX.get(ttx.id, archived=True)):
        raise ValueError("History owner is unavailable")
    records = TTX.list(
        where={"target": f"ttx/{ttx.id}"}, order_asc="id",
    )
    # 1. Insertion order preserves checkpoints independently of event clocks.
    return list(ModelMessagesTypeAdapter.validate_python([
        record.data for record in records
        if record.meta.get("codec") == HISTORY_CODEC
    ]))


# Changelog (Python has no block-comment syntax).
# - 2026-12-04: Replay active SDK records; resolve known archived roots by ID.
# - 2026-11-11: Centralize TTX-only agent root policy and full SDK decoding;
#   preserve nullable scope, owner/admin access and deleted-source audits.
# - 2026-12-23: Reject subtype identities before lookup or replay.
# - 2026-12-23: Authorize one fresh root per URL or TTX admission.
