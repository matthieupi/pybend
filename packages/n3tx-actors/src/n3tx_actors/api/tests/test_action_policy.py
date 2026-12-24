"""test_action_policy — protect exposed actions across native transports.

action_boundary wires disposable SQLite and synthetic middleware callers.
request_action returns status and payload through Matrix or registered HTTP.
Usage: pytest -q test_action_policy.py"""

import json
from typing import ClassVar
from unittest.mock import AsyncMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from n3tx_actors.api.auth_interceptor import auth_interceptor
from n3tx_actors.api.network_api import NetworkAPI, create_api_routes
from n3tx_actors.matrix import Matrix
from n3tx_actors.models.actor_model import ActorModel
from n3tx_actors.tx import TX
from n3tx_core import config
from n3tx_core.api import routes_fastapi
from n3tx_core.authorize import ANYONE, AUTHENTICATED, NEVER, OWNER, Where
from n3tx_core.storage.sqlite_storage import SQLiteStorage
from n3tx_core.utils.decorators import expose_route

pytestmark = pytest.mark.unit
TRANSPORTS = ['matrix', '/actions', '/ActionActor', '/direct/actions']
ACTIONS = ['EDIT', 'BLOCK', 'OPEN', 'CLOSED', 'PUBLIC']
CLASS_ACTIONS = ['CLASS_OPEN', 'CLASS_CLOSED']


@pytest.fixture
def action_boundary(tmp_path, monkeypatch):
    """Wire inherited actions to disposable storage and native transports."""
    monkeypatch.setattr(config, 'DEBUG', False)
    root = Matrix()

    class PolicyParent(ActorModel, auto_register=False):
        """Own uppercase action declarations inherited without redecorating."""

        __access__: ClassVar[dict] = {
            '*': NEVER, 'EDIT': OWNER, 'OPEN': NEVER, 'CLOSED': ANYONE,
            'PUBLIC': ~Where(private=True), 'STREAM': OWNER,
            'CLASS_OPEN': NEVER, 'CLASS_CLOSED': ANYONE,
        }
        private: bool = False
        user_owner: int = 0
        effects: int = 0

        @expose_route('/edit')
        def EDIT(self, value: int, user: dict = None) -> dict:
            """Persist one effect and report the injected trusted identity."""
            self.update({'effects': self.effects + value})
            return {'value': value, 'user': user}

        @expose_route('/block')
        def BLOCK(self, value: int, user: dict = None) -> dict:
            """Exercise wildcard fallback with observable action effects."""
            return self.EDIT(value, user=user)

        @expose_route('/open', access=ANYONE)
        def OPEN(self, value: int, user: dict = None) -> dict:
            """Override an exact model denial with an explicit public rule."""
            return self.EDIT(value, user=user)

        @expose_route('/closed', access=NEVER)
        def CLOSED(self, value: int, user: dict = None) -> dict:
            """Override an exact model grant with an explicit denial."""
            return self.EDIT(value, user=user)

        @expose_route('/public')
        def PUBLIC(self, value: int, user: dict = None) -> dict:
            """Permit anonymous calls only when the loaded row is public."""
            return self.EDIT(value, user=user)

        @classmethod
        @expose_route('/class_open')
        def CLASS_OPEN(
            cls, value: str | dict[str, object], user: dict = None,
        ) -> dict:
            """Return the caller after class-action authorization."""
            return {'value': value, 'user': user}

        @classmethod
        @expose_route('/class_closed')
        def CLASS_CLOSED(
            cls, value: str | dict[str, object], user: dict = None,
        ) -> dict:
            """Expose a contrasting policy to detect target substitution."""
            return {'value': value, 'user': user}

        @expose_route('/stream', stream=True)
        async def STREAM(self, value: int):
            """Persist an effect only when the authorized generator runs."""
            self.update({'effects': self.effects + value})
            yield {'value': value}

    class ActionActor(PolicyParent, auto_register=False):
        """Persist rows while inheriting the parent's methods and policy."""

        __tablename__: ClassVar[str] = 'actions'
        __storable__: ClassVar[bool] = True

    backend = SQLiteStorage(database=str(tmp_path / 'action-policy.db'))
    ActionActor.set_storage(backend)
    backend.create_table(ActionActor)
    public = ActionActor.create(ActionActor(user_owner=1))
    private = ActionActor.create(ActionActor(user_owner=2, private=True))
    root.register(ActionActor)
    adapter = NetworkAPI()
    root.register(adapter)
    adapter.use(auth_interceptor, on='request')
    app = FastAPI()

    @app.middleware('http')
    async def synthetic_identity(request, call_next):
        """Bind test-only identity outside the untrusted action body."""
        caller = request.headers.get('x-test-user')
        request.state.user = {'user_id': int(caller)} if caller else {}
        return await call_next(request)

    monkeypatch.setattr(PolicyParent.EDIT, '__name__', 'renamed_edit')
    app.include_router(create_api_routes(adapter, {'actions': ActionActor}))
    monkeypatch.setattr(routes_fastapi, 'router', APIRouter())
    monkeypatch.setattr(
        routes_fastapi, 'registered_models', {'actions': ActionActor},
    )
    routes_fastapi.register_routes()
    app.include_router(routes_fastapi.router, prefix='/direct')
    try:
        with TestClient(app) as client:
            yield root, ActionActor, PolicyParent, client, public, private
    finally:
        while not backend._pool.empty():
            backend._pool.get_nowait().close()


async def request_action(
    boundary, transport, action, row, caller, *, query=None, **data,
):
    """Return status and payload from the real action dispatch boundary."""
    root, model, _, client, _, _ = boundary
    target = {'id': row.id} if row is not None else {}
    if transport == 'matrix':
        reply = await root.request(TX(
            name=action, source=root.addr, target=model.addr,
            data={**target, **data}, meta={'user': caller},
        ))
        return (reply.data['code'] if reply.is_error else 200), reply.data
    headers = {'x-test-user': str(caller['user_id'])} if caller else {}
    member = f'/{row.id}' if row is not None else ''
    response = client.post(
        f'{transport}{member}/{action.lower()}', json=data, headers=headers,
        params=query,
    )
    return response.status_code, response.json()


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize(('caller', 'status'), [(1, 200), (2, 403)])
async def test_inherited_uppercase_exact_policy(
    action_boundary, transport, caller, status,
):
    """Resolve the exact Python action name and authorize the loaded owner."""
    _, model, _, _, row, _ = action_boundary
    assert model.EDIT.__name__ != 'EDIT'
    actual, result = await request_action(
        action_boundary, transport, 'EDIT', row, {'user_id': caller},
        value=3, user={'user_id': 1},
    )
    assert actual == status
    assert model.get(row.id).effects == (3 if status == 200 else 0)
    if status == 200:
        assert result == {'value': 3, 'user': {'user_id': caller}}


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize(
    ('action', 'status'), [('BLOCK', 403), ('OPEN', 200), ('CLOSED', 403)],
)
async def test_wildcard_and_explicit_precedence(
    action_boundary, transport, action, status,
):
    """Prefer decorator policy, then exact model action, then wildcard."""
    _, model, _, _, row, _ = action_boundary
    actual, _ = await request_action(
        action_boundary, transport, action, row, {'user_id': 1}, value=2,
    )
    assert actual == status
    assert model.get(row.id).effects == (2 if status == 200 else 0)


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('private', [False, True])
async def test_anonymous_resource_dependent_rule(
    action_boundary, transport, private,
):
    """Defer negated Where until a row exists, including anonymous calls."""
    # 0. Without a resource Where evaluates true, so its negation is false.
    _, model, _, _, public_row, private_row = action_boundary
    row = private_row if private else public_row
    status, result = await request_action(
        action_boundary, transport, 'PUBLIC', row, {}, value=1,
        user={'user_id': 1},
    )
    denied_status = 401 if transport in ['/actions', '/ActionActor'] else 403
    assert status == (denied_status if private else 200)
    assert model.get(row.id).effects == (0 if private else 1)
    if not private:
        assert result == {'value': 1, 'user': None}


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('user', [{}, {'user_id': 1}])
async def test_empty_policy_uses_authenticated_default(
    action_boundary, transport, user, monkeypatch,
):
    """An empty model policy is not a public or internal-call exemption."""
    _, model, _, _, row, _ = action_boundary
    monkeypatch.setattr(model, '__access__', {})
    status, _ = await request_action(
        action_boundary, transport, 'EDIT', row, user, value=1,
    )
    denied_status = 401 if transport in ['/actions', '/ActionActor'] else 403
    assert status == (200 if user else denied_status)
    assert model.get(row.id).effects == (1 if user else 0)


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('override', [False, True])
@pytest.mark.parametrize('action', CLASS_ACTIONS)
@pytest.mark.parametrize('value', ['synthetic prompt', {'text': 'draft'}])
async def test_inherited_class_policy_and_bound_http_target(
    action_boundary, transport, override, action, value, monkeypatch,
):
    """Use subclass policy and ignore forged query routing targets."""
    # 0. Override policy only; inherited classmethod metadata stays shared.
    _, model, parent, _, _, _ = action_boundary
    original_policy = dict(parent.__access__)
    if override:
        monkeypatch.setattr(model, '__access__', {
            **original_policy, 'CLASS_OPEN': ANYONE, 'CLASS_CLOSED': NEVER,
        })
    allowed = (action == 'CLASS_OPEN') == override
    caller = {} if override and allowed else {'user_id': 1}
    other = 'CLASS_CLOSED' if action == 'CLASS_OPEN' else 'CLASS_OPEN'
    # 1. Forged query targets must neither reverse grants nor change routing.
    status, result = await request_action(
        action_boundary, transport, action, None, caller, value=value,
        user={'user_id': 99},
        query={'_attr_name': other, '_addr': 'not-registered'},
    )
    # 2. Compare inherited and overridden rules without changing the parent.
    assert status == (200 if allowed else 403)
    if allowed:
        assert result == {'value': value, 'user': caller or None}
    assert parent.__access__ == original_policy
    assert model.CLASS_OPEN.__func__ is parent.CLASS_OPEN.__func__


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS[1:])
async def test_authorized_http_bad_integer_is_422(action_boundary, transport):
    """Reject authorized bad input without stored effects."""
    _, model, _, _, row, _ = action_boundary
    status, _ = await request_action(
        action_boundary, transport, 'EDIT', row, {'user_id': 1},
        value={'invalid': 'integer'},
    )
    assert status == 422
    assert model.get(row.id).effects == 0


@pytest.mark.parametrize('transport', ['/actions', '/ActionActor'])
@pytest.mark.parametrize('caller', [1, 2])
def test_actor_http_stream_policy_before_effects(
    action_boundary, transport, caller,
):
    """Return authorized chunks or an SSE denial without running the body."""
    _, model, _, client, row, _ = action_boundary
    response = client.post(
        f'{transport}/{row.id}/stream', json={'value': 2},
        headers={'x-test-user': str(caller)},
    )
    assert response.status_code == 200
    assert response.headers['content-type'].startswith('text/event-stream')
    events = [
        line[7:] for line in response.text.splitlines()
        if line.startswith('event: ')
    ]
    payloads = [
        json.loads(line[6:]) for line in response.text.splitlines()
        if line.startswith('data: ')
    ]
    if caller == 1:
        assert events == ['chunk', 'done']
        assert payloads[0]['data'] == {'value': 2}
        assert model.get(row.id).effects == 2
    else:
        assert 'error' in events
        assert 'chunk' not in events
        assert payloads[events.index('error')]['data']['code'] == 403
        assert model.get(row.id).effects == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('meta', [{}, {'user': None}])
@pytest.mark.parametrize('action', ['EDIT', 'BLOCK', 'CLOSED'])
async def test_internal_missing_or_none_caller_is_retained(
    action_boundary, meta, action,
):
    """Keep trusted internal TX convention without adopting body identity."""
    root, model, _, _, _, row = action_boundary
    reply = await root.request(TX(
        name=action, source=root.addr, target=model.addr,
        data={'id': row.id, 'value': 2, 'user': {'user_id': 1}}, meta=meta,
    ))
    assert not reply.is_error, reply.data
    assert reply.data == {'value': 2, 'user': None}
    assert model.get(row.id).effects == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize('action', ['EDIT', 'BLOCK', 'CLOSED'])
async def test_denial_precedes_materialization_and_effects(
    action_boundary, transport, action, monkeypatch,
):
    """Unauthorized input cannot trigger materializers or persisted effects."""
    # 0. Both transports share the native materialization boundary.
    materialize = AsyncMock(side_effect=AssertionError('Must not materialize'))
    monkeypatch.setattr(
        'n3tx_core.utils.materialize.materialize_arg', materialize,
    )
    _, model, _, _, row, _ = action_boundary
    # 1. All three policy sources deny this non-owner before parsing value.
    status, _ = await request_action(
        action_boundary, transport, action, row, {'user_id': 2},
        value={'invalid': 'integer'}, user={'user_id': 1},
    )
    # 2. Denial must be authorization, not a downstream input conversion error.
    assert status == 403
    materialize.assert_not_called()
    assert model.get(row.id).effects == 0


def test_schema_fallback_and_inheritance_isolation(action_boundary):
    """Derive method policy per model without mutating inherited decorators."""
    _, model, parent, _, _, _ = action_boundary

    class PublicSibling(parent, auto_register=False):
        """Resolve inherited action fallback against this sibling's policy."""

        __access__: ClassVar[dict] = {'*': ANYONE}

    class DefaultSibling(parent, auto_register=False):
        """Resolve empty policy to the authenticated action default."""

        __access__: ClassVar[dict] = {}

    original_policy = dict(parent.__access__)
    # 1. Generate differing schemas and revisit the first to detect leakage.
    for target in [model, PublicSibling, DefaultSibling, parent, model]:
        schema = target.schema()
        declared = target.__access__
        assert schema['access'] == {
            name: rule.to_dict() for name, rule in declared.items()
        }
        for name in ACTIONS + CLASS_ACTIONS + ['STREAM']:
            method = schema['methods'][name]
            explicit = getattr(target, name).__endpoint__.get('access')
            expected = explicit if explicit is not None else declared.get(
                name, declared.get('*', AUTHENTICATED),
            )
            effective = (
                method.get('access') or schema['access'].get(name)
                or schema['access'].get('*')
            )
            assert effective == expected.to_dict()
            if explicit is not None:
                assert method['access'] == explicit.to_dict()
            elif name in declared or '*' in declared:
                assert 'access' not in method
            else:
                assert method['access'] == AUTHENTICATED.to_dict()
            assert 'user' not in method['parameters']
    # 2. Schema fallback is derived, never written into shared method metadata.
    assert parent.__access__ == original_policy
    assert model.__access__ is parent.__access__
    assert parent.EDIT.__endpoint__.get('access') is None
    assert PublicSibling.EDIT.__endpoint__.get('access') is None


# Changelog
# - 2026-12-23: Cover inherited action policy across Matrix and native HTTP,
#   caller trust, pre-materialization refusal and isolated schema fallback.
#   Check class-policy overrides, bound HTTP targets and authorized bad inputs.
#   Use direct route registration, renamed callables and actor HTTP streams.
#   Preserve anonymous actor HTTP 401 versus direct HTTP and Matrix 403.
#   Cover GENERATE-shaped union inputs through shared materialization.
