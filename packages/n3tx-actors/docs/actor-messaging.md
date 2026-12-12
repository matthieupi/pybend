# Messaging reference

Send a fresh `TX` for each call. Use `await matrix.request(tx)` for a single
reply or `async for part in matrix.stream(tx)` for chunks. Check `is_error`
before consuming `data`. [Local example](../../../docs/ACTORS.md#runnable-local-messaging-example).

## TX envelope

`TX(name, source, target, data={}, meta={}, timestamp=<epoch>, uuid=<12-char hex>)`
creates independent dictionaries and supplies time and identity. Validate the
payload in the handler. Replies can carry non-dictionary data.

| Method/property | Contract |
|---|---|
| `reply(data=None, name=None) -> TX` | Swap source/target; copy metadata with `req=original.uuid`; default name `<name>_RESPONSE` |
| `error(message: str, code=500) -> TX` | Correlated `ERROR`, `{message, code}`, `meta.error=True` |
| `chunk(data, seq: int) -> TX` | Correlated `STREAM`, `meta.stream=True`, sequence; non-dict data becomes `{chunk: data}` |
| `end(data=None, seq=0) -> TX` | `STREAM` with `stream_end=True` |
| `exception(e)` / `TX.from_exception(e, tx)` | Structured error mapping; validation 422, value/type/key 400, permission 403, fallback 500 |
| `is_error` | Name `ERROR` or truthy `meta.error` |

Routing can rewrite addresses. Keep secrets out of `meta`: replies copy it.

## Actor class and instance state

Core `fullmethod`/`fullproperty` bind to either a class or instance.

| State | Class backing | Instance backing |
|---|---|---|
| `addr` | `__addr__` | `_addr` |
| `children` | `__children__` | `_children` |
| `parent` | `__matrix__` | `_parent`, initially its class |
| Interceptors | `__interceptors__` | `_interceptors` |

Each subclass has fresh child/interceptor dictionaries. Class address precedence
is explicit `__addr__`, then `__tablename__`, then class name. Instance precedence
is nonempty `addr=`, then `<class-address>/<truthy-id>`, then class address.

| Interface | Contract |
|---|---|
| `Actor.root(actor=None)` | Get/set process-wide root; `Matrix()` sets it only if absent |
| `register(child) -> Actor` | Register by child address; set instance child's parent |
| `spawn(addr: str, actor_cls: type, *args, **kwargs) -> Actor` | Construct/register; duplicate address raises |
| `has(addr: str) -> bool` | Check first address segment |
| `await inbox(tx: TX) -> None` | Run inbox interceptors and dispatch locally |
| `await send(tx: TX) -> None` | Route through children/parent |

Set `Actor.root(root)` before declaring classes to register them in another
tree. Use `class Worker(Actor, auto_register=False)` to register workers
individually. Assigning an address alone leaves an instance unregistered.

## Dispatch and routing

Plain Actor calls the exact method named by `tx.name` as `(data, tx)`: classmethod
for class actors, instance method for instances.

| Handler return | Reply |
|---|---|
| TX | Send unchanged |
| dict | Reply data |
| Other non-None | `{result: value}` |
| None | Empty reply, except one-way LIFECYCLE |
| Exception | Error TX |

ERROR handlers run for side effects; their results/failures are dropped.
Unhandled errors/responses are dropped to prevent loops.

Class `send` looks up the first segment as a child, then tries the second
if the first names the class. On a miss it prefixes the source and forwards
to its parent. Instance `send` uses
the parent class's `send` or the parent instance's `inbox`. For a stored
[ActorModel action](actor-model.md), target the model and pass `data.id`.

## Matrix correlation and HTTP aliases

```text
Matrix.inbox(tx)
  ├─ meta.req matches a pending UUID -> deliver reply, stop routing
  └─ no match -> inbox interceptors
                   ├─ rejected -> drop
                   └─ accepted -> translate HTTP alias, inspect first segment
                                    ├─ Matrix itself -> drop
                                    ├─ local child -> child.inbox(tx)
                                    └─ otherwise -> try adapters in order
                                         ├─ first can_handle -> adapter.send
                                         └─ no route -> 404 for pending call
```

The caller registers `tx.uuid` **before** sending. Replies carry that value in
`meta.req`, so they can arrive during dispatch, before [interception](interceptors.md).

```text
request: register Future -> await send
                              ├─ dispatch raises -> exception reaches caller
                              └─ wait for Future
                                   ├─ reply -> inspect is_error
                                   └─ timeout -> ERROR 504

stream:  register Queue -> start send task
                         └─ wait for next TX -> yield
                              ↑                   ├─ error/end -> stop
                              └───────────────────┘  otherwise repeat
```

| Signature | Contract |
|---|---|
| `await matrix.request(tx, timeout=30.0) -> TX` | One correlated reply; inspect `is_error`; timeout returns error 504 |
| `matrix.stream(tx, timeout=120.0)` | Async TX iterator until error/stream_end; per-chunk timeout |
| `matrix.register_adapter(adapter)` | Add outbound `can_handle(tx)` / `send(tx)` adapter |
| `matrix.add_alias(url: str) -> Matrix` | HTTP(S) origin only; no path/query/fragment |

A slow inline handler can exceed the request `timeout`. Closing a stream
clears pending state and cancels unfinished send work; completed effects
remain. Actor-mode `app.add_alias(...)`
changes routing only. Canonical `$id` and permissions stay the same.

## ActorProxy

`ActorProxy(target, addr="", parent=None)` wraps a local object/class.
It supplies `inbox/send`, `children`, `register(child)`,
`spawn(target, addr="")` and `has(addr)`, but no Actor interceptor API.
Register it with a parent before sending. Explicit address wins; class fallback
is `__addr__`, `__tablename__`, class name; instance fallback is `addr`, `_addr`,
class name. Remote identities use [RemoteRef](network-adapters.md#remotematrix-and-remoteref).
