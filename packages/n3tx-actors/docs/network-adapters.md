# Network adapters and remote references

Use `create_app(..., routing="actor")` for generated HTTP. For another
protocol, import the adapter and route factory from `n3tx_actors.api.<module>`,
register the adapter with Matrix and mount the routes on the app.

## Base adapter

`NetworkAdapter` in `network_adapter` supplies:

| Signature | Contract |
|---|---|
| `await request(tx, timeout=30.0) -> TX` | Run request interceptors, then await correlated reply |
| `stream(tx, timeout=120.0)` | Request interceptors, then async TX stream |
| `await inbox(tx)` | Resolve pending replies before Actor dispatch |

```text
matrix.register(adapter)          registers a local reply address
  adapter.request -> Matrix -> actor -> reply to adapter.addr
                                           └─ adapter.inbox matches meta.req

matrix.register_adapter(adapter)   adds an outbound transport
  Matrix -> no local child -> can_handle(tx)? -> if first match, adapter.send
```

Check each TX for errors. The same
[timeout and cancellation limits](actor-messaging.md#matrix-correlation-and-http-aliases)
apply here.

## Protocol decision table

| Module / class | Route factory | Surface |
|---|---|---|
| `network_api.NetworkAPI` | `create_api_routes(api_adapter, models_dict)` | Generated HTTP/schema/SSE |
| `network_ws.NetworkWebSocket` | `create_ws_routes(ws_adapter)` | `/ws?token=JWT` |
| `network_mcp.NetworkMCP` | `create_mcp_routes(mcp_adapter)` | POST `/mcp`, GET `/mcp/tools` |
| `network_ap.NetworkAP` | `create_federation_routes(ap_adapter)` | WebFinger, table inbox/outbox |
| `remote_matrix.RemoteMatrix` | No ingress routes | Outbound HTTP(S), explicit SSE |

### NetworkAPI

Bootstrap registers finalized models, NetworkAPI and its auth interceptor.
For manual mounting, supply authentication middleware and register the
[request interceptor](interceptors.md#auth-interceptor-requirements).

Schema is `GET /ClassName`; table paths provide CRUD; mirrors use `/ClassName/_`
for lists and `/ClassName/{id}` for members. Only declared literal exposed
methods get action routes. Capability `register_view_routes` and
`register_extra_routes` hooks can mount direct handlers, including HTML and
File byte routes.

For custom actions, body fields override query values. The parser skips null
and omitted values and calls the annotated type for ordinary inputs.
After authorization, actor and direct HTTP share strict union and typed
list validation. Invalid values return 422 without invoking the action.
See [ActorModel](actor-model.md) for caller injection and access checks.

SSE sends `event: chunk|done|error` and `data: <serialized TX>`. For a
streaming action that yields application events:

```text
SSE event     serialized TX             application payload in TX.data
chunk         STREAM                    {name: "text", ...}
chunk         STREAM                    {name: "done", ...}  <- result
done          STREAM, stream_end=true   end of transport
```

An error TX ends the stream with SSE `error` instead. Comment padding,
`Cache-Control: no-cache, no-transform` and `X-Accel-Buffering: no` discourage
proxy buffering but cannot guarantee flush timing.

### WebSocket

Register the adapter and `ws.use(auth_interceptor, on="request")`, then mount
the route factory. It maps frontend READ to list/get and LOAD to schema, strips
the configured API URL and maps registered class names to tables. Connection
identity supplies caller metadata.

| Limit | Consequence |
|---|---|
| Invalid JWT accepted as anonymous | Connection acceptance is not permission |
| `ClassName/_` forces LIST | Even CREATE to that target becomes LIST |
| Lifecycle broadcasts reach every connection | Never subscribe private model data assuming per-recipient authorization |
| Custom methods skip NetworkAPI argument parser | Validate the enabled action path |
| No complete disconnect stream-task registry | Disconnect is not proof all work stopped |

### MCP

JSON-RPC supports `initialize`, `ping`, `tools/list`, `tools/call`.
`invalidate_cache()` refreshes schema discovery after registry changes.
Names split with `rsplit("_", 1)`, making underscores in method names ambiguous.
Results use text JSON content; error TXs set `isError=True`.

Restrict stock `tools/call` to trusted callers. It omits caller and model
metadata, so `auth_interceptor` passes requests through. MCP discovery also
lacks agent discovery's storable checks and instance-ID handling.

### ActivityPub

NetworkAP produces actor documents, WebFinger, Follow/Undo and in-memory
followers/outbox. LIFECYCLE creates activities. Route mounting includes table
inbox/outbox, not every URL advertised by actor documents.

Authenticate and authorize inbound federation separately. CRUD uses `send`
with federation metadata alone. `__federated__` controls discovery. NetworkAP
provides neither HTTP signature verification nor durable delivery.

## RemoteMatrix and RemoteRef

```text
RemoteMatrix(remotes=None, service_name=None, service_token=None,
             timeout=30.0, **kwargs)
```

Targets are absolute HTTP(S) class/entity URLs without query/fragment.
Configured remote bases resolve API prefixes and credentials.

| Operation | Behavior |
|---|---|
| `get` | GET entity URL |
| Other name | Resolve method route/scope from class schema, POST JSON |
| Missing method metadata | Synthesize instance `/<Class>/<id>/<method>`; class calls need schema metadata |
| `remote.stream(tx, timeout=120.0)` | POST SSE and reconstruct TX until error/end |
| `Model.ref(address, *, matrix=None, user=None)` | RemoteRef with matching model schema |
| `await ref.get()` / `await ref.call(method, **data)` | Response data; error TX raises RemoteRefError |

Non-get operations are not a general CRUD HTTP-verb mapper. Ordinary Matrix
adapter delegation does not automatically use the explicit remote streaming API.

Wiring fragment with existing `matrix`, storage and reviewed `remote_config`:

```python
from n3tx_actors.api.remote_matrix import RemoteMatrix, MatrixReferenceResolver

remote = RemoteMatrix(remotes=remote_config)
matrix.register(remote)
matrix.register_adapter(remote)
storage.set_reference_resolver(MatrixReferenceResolver(matrix))
```

Requests carry `X-N3TX-Service`, optional `X-N3TX-User` JSON and remote-token or
service-token Bearer authentication. Receiving core accepts delegated identity
only with a matching service token; that credential can assert users.

Configured remotes are **not an allowlist**: unconfigured entity URLs can receive
the fallback service token. Restrict destinations before dispatch and enforce
egress/SSRF controls. MatrixReferenceResolver may block synchronous storage
during remote resolution.

## Changelog

- 2026-12-23: Document shared post-authorization HTTP conversion.
