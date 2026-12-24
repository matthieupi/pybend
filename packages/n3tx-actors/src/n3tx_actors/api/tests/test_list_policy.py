"""test_list_policy — check LIST isolation through Matrix and native HTTP.

list_boundary(tmp_path) wires disposable SQLite and synthetic identities.
await request_list(boundary, transport, user, **data) returns status and
payload via Matrix or an in-process list handler. No live credentials.
Usage: pytest -q test_list_policy.py"""

import json
from typing import ClassVar
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from n3tx_actors.api.auth_interceptor import auth_interceptor
from n3tx_actors.api.network_api import NetworkAPI, create_api_routes
from n3tx_actors.matrix import Matrix
from n3tx_actors.models.actor_model import ActorModel
from n3tx_actors.tx import TX
from n3tx_core.api.routes_fastapi import make_get_all_instances
from n3tx_core.authorize import ANYONE, AUTHENTICATED, OWNER, Where
from n3tx_core.authorize.rules import AccessRule
from n3tx_core.storage.sqlite_storage import SQLiteStorage

pytestmark = pytest.mark.unit
TRANSPORTS = [
    'matrix', '/rows', '/ListActor/_', '/direct/rows',
]


class NoSQLRule(AccessRule):
    """Allow evaluation but deliberately provide no SQL pushdown."""

    def evaluate(self, ctx):
        """Permit a context without claiming a safe collection predicate."""
        return True

    def to_dict(self):
        """Describe this synthetic rule without any runtime dependencies."""
        return {'rule': 'test-no-sql'}


@pytest.fixture
def list_boundary(tmp_path):
    """Wire isolated native transports to synthetic owner-partitioned rows."""
    # 0. Reuse the local autouse Actor/Matrix state isolation fixture.
    root = Matrix()

    class ListActor(ActorModel, auto_register=False):
        """Keep collection ownership independent from public member reads."""

        __tablename__: ClassVar[str] = 'rows'
        __storable__: ClassVar[bool] = True
        __access__: ClassVar[dict] = {'list': OWNER, 'read': ANYONE}
        user_owner: int = 0
        score: int = 0

    backend = SQLiteStorage(database=str(tmp_path / 'list-policy.db'))
    ListActor.set_storage(backend)
    backend.create_table(ListActor)
    for owner, score in [(1, 10), (2, 15), (1, 20), (2, 25), (1, 30)]:
        ListActor.create(ListActor(user_owner=owner, score=score))
    root.register(ListActor)
    adapter = NetworkAPI()
    root.register(adapter)
    adapter.use(auth_interceptor, on='request')
    app = FastAPI()

    @app.middleware('http')
    async def synthetic_identity(request, call_next):
        """Stand in for verified middleware with a test-only caller header."""
        caller = request.headers.get('x-test-user')
        request.state.user = {'user_id': int(caller)} if caller else {}
        return await call_next(request)

    app.include_router(create_api_routes(adapter, {'rows': ListActor}))
    handler = make_get_all_instances(ListActor)
    app.get('/direct/rows')(handler)
    # 1. Never open a server, provider, shared database or live identity.
    try:
        with TestClient(app) as client:
            yield root, ListActor, client
    finally:
        while not backend._pool.empty():
            backend._pool.get_nowait().close()


async def request_list(boundary, transport, user, **data):
    """Return status and payload through Matrix or an HTTP list route."""
    # 0. Bind identity at the trusted envelope or middleware boundary.
    root, model, client = boundary
    if transport == 'matrix':
        reply = await root.request(TX(
            name='LIST', source=root.addr, target=model.addr, data=data,
            meta={'user': user},
        ))
        return (reply.data['code'] if reply.is_error else 200), reply.data
    headers = {'x-test-user': str(user['user_id'])} if user else {}
    params = {
        key: json.dumps(value) if key == 'where' else value
        for key, value in data.items()
    }
    # 1. Exercise generated actor routes or the real direct list factory.
    response = client.get(transport, params=params, headers=headers)
    return response.status_code, response.json()


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
@pytest.mark.parametrize(('owner', 'scores'), [(1, [20, 30]), (2, [15, 25])])
async def test_list_owner_precedes_where_count_and_paging(
    list_boundary, transport, owner, scores,
):
    """Public member access cannot widen explicit LIST ownership or totals."""
    # 0. Include another owner's interleaved rows in the public predicate.
    query = {'where': {'score__gte': 15}, 'order_asc': 'score', 'limit': 1}
    # 1. Read successive pages under each of two independent identities.
    status, first = await request_list(
        list_boundary, transport, {'user_id': owner}, **query,
    )
    last_status, last = await request_list(
        list_boundary, transport, {'user_id': owner}, offset=1, **query,
    )
    # 2. Only authorized rows contribute to order, page contents and count.
    assert status == last_status == 200
    assert [row['score'] for row in first['data']] == scores[:1]
    assert [row['score'] for row in last['data']] == scores[1:]
    assert first['meta'] == {
        'total': 2, 'limit': 1, 'offset': 0, 'has_more': True,
    }
    assert last['meta'] == {
        'total': 2, 'limit': 1, 'offset': 1, 'has_more': False,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
async def test_anonymous_owner_list_is_empty(list_boundary, transport):
    """An explicit empty caller is untrusted, not an internal bypass."""
    # 0. Exercise both historical collection response shapes anonymously.
    status, rows = await request_list(list_boundary, transport, {})
    page_status, page = await request_list(
        list_boundary, transport, {}, limit=1,
    )
    # 1. Public read policy grants neither list rows nor count disclosure.
    assert status == page_status == 200
    assert rows == []
    assert page['data'] == []
    assert page['meta']['total'] == 0
    assert page['meta']['has_more'] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('sql_filter', 'scores'),
    [
        (('1=1 OR 1=1', []), [10, 20, 30]),
        (('score >= ? OR user_owner = ?', [20, 2]), [20, 30]),
        (('user_owner = ?', [2]), []),
        ((
            'score IN (SELECT "score" FROM rows WHERE score >= ?) '
            "AND 'it''s )safe(' = ?",
            [20, "it's )safe("],
        ), [20, 30]),
    ],
)
async def test_matrix_filters_only_narrow_and_body_user_is_ignored(
    list_boundary, sql_filter, scores,
):
    """Neither trusted SQL OR branches nor data identity replace ownership."""
    # 0. Supply body identity for the other owner and a separate SQL predicate.
    root, model, _ = list_boundary
    tx = TX(
        name='LIST', source=root.addr, target=model.addr,
        data={'user': {'user_id': 2}, 'order_asc': 'score', 'limit': 10},
        meta={'user': {'user_id': 1}, 'sql_filter': sql_filter},
    )
    # 1. Bypass NetworkAPI while retaining handler-owned authorization.
    reply = await root.request(tx)
    # 2. SQL can intersect the caller's rows but cannot introduce foreign rows.
    assert not reply.is_error, reply.data
    assert [row['score'] for row in reply.data['data']] == scores
    assert reply.data['meta']['total'] == len(scores)


@pytest.mark.asyncio
@pytest.mark.parametrize('meta', [{}, {'user': None}])
@pytest.mark.parametrize('filtered', [False, True])
async def test_missing_or_none_caller_keeps_internal_contract(
    list_boundary, meta, filtered,
):
    """Trusted internal LIST keeps optional SQL without inferring body user."""
    # 0. Only absent/None metadata bypasses caller-bound policy resolution.
    root, model, _ = list_boundary
    meta = dict(meta)
    if filtered:
        meta['sql_filter'] = ('user_owner = ?', [2])
    # 1. A body user alone must not change the internal-call convention.
    reply = await root.request(TX(
        name='LIST', source=root.addr, target=model.addr,
        data={'user': {'user_id': 1}, 'order_asc': 'score'}, meta=meta,
    ))
    # 2. Preserve unrestricted Python/internal behavior and supplied filtering.
    assert not reply.is_error, reply.data
    expected = [15, 25] if filtered else [10, 15, 20, 25, 30]
    assert [row['score'] for row in reply.data] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
async def test_unsupported_list_sql_is_forbidden(
    list_boundary, transport, monkeypatch,
):
    """Refuse unsupported SQL pushdown for authenticated callers."""
    # 0. Evaluation alone cannot authorize an unfiltered collection query.
    _, model, _ = list_boundary
    monkeypatch.setattr(
        model, '__access__', {'list': NoSQLRule(), 'read': ANYONE},
    )
    # 1. Exercise the real refusal at each enabled boundary.
    status, _ = await request_list(
        list_boundary, transport, {'user_id': 1}, limit=1,
    )
    assert status == 403


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', TRANSPORTS)
async def test_explicit_authenticated_list_filters_anonymous(
    list_boundary, transport, monkeypatch,
):
    """AUTHENTICATED returns an empty collection for anonymous callers."""
    # 0. Keep member reads public to isolate the collection identity gate.
    _, model, _ = list_boundary
    monkeypatch.setattr(
        model, '__access__', {'list': AUTHENTICATED, 'read': ANYONE},
    )
    # 1. Compare empty middleware identity with a synthetic authenticated user.
    anonymous_status, empty = await request_list(
        list_boundary, transport, {}, limit=1,
    )
    allowed, page = await request_list(
        list_boundary, transport, {'user_id': 2}, limit=1,
    )
    # 2. SQL denial filters rows and counts rather than rejecting the request.
    assert anonymous_status == allowed == 200
    assert empty['data'] == []
    assert empty['meta']['total'] == 0
    assert empty['meta']['has_more'] is False
    assert page['meta']['total'] == 5


@pytest.mark.asyncio
@pytest.mark.parametrize('transport', ['/rows', '/ListActor/_'])
async def test_actor_http_preserves_narrower_read_filter(
    list_boundary, transport, monkeypatch,
):
    """Handler LIST policy must intersect the existing HTTP read predicate."""
    # 0. A valid owner has three rows, but HTTP read allows only two.
    _, model, _ = list_boundary
    monkeypatch.setattr(
        model, '__access__', {'list': OWNER, 'read': Where(score__gte=20)},
    )
    # 1. Retain both HTTP ingress and caller-bound handler restrictions.
    status, page = await request_list(
        list_boundary, transport, {'user_id': 1},
        order_asc='score', limit=10,
    )
    # 2. Neither read-disallowed nor foreign-owned rows can leak into totals.
    assert status == 200
    assert [row['score'] for row in page['data']] == [20, 30]
    assert page['meta']['total'] == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('clause', [
    '1) OR 1=1 --', '(score > 0', 'score > 0)',
    '1 -- comment', '1 /* comment */', '1; SELECT 1',
    "score = 'open", 'score = "open', 'score = `open', 'score = [open',
])
async def test_matrix_malformed_extra_sql_filter_is_forbidden(
    list_boundary, monkeypatch, clause,
):
    """Reject malformed extra SQL before storage can count or load rows."""
    # 0. Detect any accidental storage access, not only successful disclosure.
    root, model, _ = list_boundary
    storage_list = Mock(side_effect=AssertionError('Storage must not run'))
    monkeypatch.setattr(model.storage, 'list', storage_list)
    tx = TX(
        name='LIST', source=root.addr, target=model.addr, data={'limit': 1},
        meta={
            'user': {'user_id': 1},
            'sql_filter': (clause, []),
        },
    )
    # 1. Exercise the receiving handler through Matrix, not HTTP interception.
    reply = await root.request(tx)
    # 2. Unsafe metadata must fail closed without exposing rows or counts.
    assert reply.is_error
    assert reply.data['code'] == 403
    storage_list.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('clause', [
    '1) OR 1=1 --', '(score > 0', "score = 'open",
])
async def test_matrix_malformed_policy_sql_is_forbidden(
    list_boundary, monkeypatch, clause,
):
    """Validate policy-generated SQL even without an extra restriction."""
    # 0. Replace unsupported pushdown with an unsafe synthetic policy result.
    root, model, _ = list_boundary
    monkeypatch.setattr(
        NoSQLRule, 'sql_filter', lambda self, ctx: (clause, []),
    )
    monkeypatch.setattr(
        model, '__access__', {'list': NoSQLRule(), 'read': ANYONE},
    )
    storage_list = Mock(side_effect=AssertionError('Storage must not run'))
    monkeypatch.setattr(model.storage, 'list', storage_list)
    # 1. Derive policy at the receiver rather than trusting its SQL structure.
    reply = await root.request(TX(
        name='LIST', source=root.addr, target=model.addr, data={'limit': 1},
        meta={'user': {'user_id': 1}},
    ))
    # 2. Refusal must precede the first storage query.
    assert reply.is_error
    assert reply.data['code'] == 403
    storage_list.assert_not_called()


@pytest.mark.asyncio
async def test_interceptor_preserves_upstream_server_restriction(
    list_boundary, monkeypatch,
):
    """Intersect upstream, HTTP read and receiver LIST SQL before counting."""
    # 0. Each predicate removes a distinct decoy from the synthetic collection.
    root, model, _ = list_boundary
    monkeypatch.setattr(
        model, '__access__', {'list': OWNER, 'read': Where(score__gte=20)},
    )
    tx = TX(
        name='LIST', source=root.addr, target=model.addr,
        data={'limit': 1, 'order_asc': 'score'},
        meta={
            'user': {'user_id': 1}, 'model_cls': model,
            'sql_filter': ('score <= ?', [25]),
        },
    )
    # 1. Run the real ingress interceptor before native Matrix dispatch.
    admitted = await auth_interceptor(tx)
    assert not admitted.is_error, admitted.data
    reply = await root.request(admitted)
    # 2. Only score 20 satisfies ownership and both server restrictions.
    assert not reply.is_error, reply.data
    assert [row['score'] for row in reply.data['data']] == [20]
    assert reply.data['meta'] == {
        'total': 1, 'limit': 1, 'offset': 0, 'has_more': False,
    }


# Changelog
# - 2026-12-23: Cover caller-bound LIST across Matrix and native HTTP handlers.
#   Preserve internal bypass, filter intersection and fail-closed SQL policy.
#   Expect empty anonymous AUTHENTICATED lists and reject SQL breakouts.
#   Cover quoted subqueries, pre-storage SQL refusal and upstream filters.
