"""auth_interceptor — enforce boundary checks on NetworkAPI requests.

await auth_interceptor(tx) returns the authorized TX or an error reply.
Register after authentication with adapter.use(auth_interceptor, on='request').
Supply trusted meta.user and meta.model_cls; never forward client SQL.

Fast gate at the protocol boundary. Rejects obviously unauthorized requests
before they enter the actor system. Does NOT replace Tier 2 (handler_crud
_authorize) — that handles resource-dependent OWNER checks.

Tier 1 handles:
    - schema: pass-through (always public)
    - exposed actions: authorize class calls; defer rows to ActorModel
    - list: retain the read filter; ActorModel applies list policy too
    - create: full rule check (no resource instance needed)
    - read/update/delete: identity gate only (OWNER check deferred to Tier 2)"""

from n3tx_actors.tx import TX
from n3tx_core.authorize import AccessContext, DefaultResolver, AccessDenied
from n3tx_core.utils.decorators import exposed_method_info

_resolver = DefaultResolver()

# CRUD message names handled at model level
_CRUD_OPS = frozenset({'schema', 'create', 'get', 'list', 'update', 'delete'})


async def auth_interceptor(tx: TX) -> TX:
    """Tier 1: Authentication gate + sql_filter computation.

    Interceptor signature: async (TX) -> TX
    Return an error TX to reject before dispatch."""
    model_cls = tx.meta.get('model_cls')
    if not model_cls:
        return tx  # No model context (e.g., non-model request)

    action = tx.name.lower()
    user = tx.meta.get('user', {})

    if action == 'schema':
        return tx  # Schemas are always public

    # 0. Only CRUD names are case-insensitive. Never evaluate a row rule
    # without its resource, even for an anonymous caller.
    if action not in _CRUD_OPS:
        exposed = exposed_method_info(model_cls, tx.name)
        if exposed is not None:
            # A boundary request cannot acquire internal-call privileges.
            user = tx.meta['user'] = user or {}
            if exposed.requires_instance:
                return tx
            try:
                _resolver.authorize(
                    AccessContext(user, exposed.name, model_cls),
                    explicit=exposed.endpoint.get('access'),
                )
            except AccessDenied:
                return _deny(tx, user)
            return tx
        # Non-exposed handlers keep their identity gate.
        if not user.get('user_id'):
            return tx.error("Authentication required", code=401)
        return tx

    # 1. Keep native CRUD checks separate from custom action dispatch.
    if action == 'list':
        # Keep declared read restrictions, not an implicit identity gate
        # over a public list. ActorModel always checks list at dispatch.
        access = getattr(model_cls, '__access__', None) or {}
        access_action = 'read' if 'read' in access or '*' in access else 'list'
        ctx = AccessContext(user, access_action, model_cls)
        try:
            tx.meta['sql_filter'] = _resolver.sql_filter_for(
                ctx, restriction=tx.meta.get('sql_filter'),
            )
        except AccessDenied as e:
            return _deny(tx, user, str(e))
        return tx

    if action == 'create':
        # Full check — no resource instance needed for create
        rule = _resolver.resolve_rule(model_cls, 'create')
        ctx = AccessContext(user=user, action='create', model_class=model_cls)
        if not rule.evaluate(ctx):
            return _deny(tx, user)
        return tx

    # read/update/delete: identity gate only
    # Full OWNER/Where check happens at Tier 2 (handler_crud has the instance)
    access_action = 'read' if action == 'get' else action
    rule = _resolver.resolve_rule(model_cls, access_action)
    ctx = AccessContext(user=user, action=access_action, model_class=model_cls)
    # Rules like ANYONE pass through even without a user.
    if not rule.evaluate(ctx):
        if not user.get('user_id'):
            return tx.error("Authentication required", code=401)
        # Authenticated user — pass through to Tier 2 for resource-level check
    return tx


def _deny(tx: TX, user: dict, message: str = None) -> TX:
    """Return 401 for unauthenticated, 403 for authenticated-but-forbidden."""
    if not user.get('user_id'):
        return tx.error("Authentication required", code=401)
    return tx.error(message or "Access denied", code=403)


# Changelog
# - 2026-12-23: Preserve action case and defer instance policy to its row.
# - 2026-12-23: Intersect actor HTTP read SQL with prior restrictions.
