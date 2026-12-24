# Actors, TX, and Matrix

Use `Matrix.request` to call a handler by address and await its reply. Choose
`Actor` for a plain handler or `ActorModel` to call model actions and CRUD.

## Three independent decisions

1. Build with `create_app`, the `N3TXApp` builder or manual registration.
2. Give each model that receives messages an `ActorModel` base. Other models
   can use `ProtoModel`.
3. Keep `routing="direct"` for generated HTTP handlers. To route HTTP through
   Matrix, use actor-capable models and `routing="actor"` in the factory or
   builder. Internal TX calls work in either mode.

```text
Direct HTTP -> generated route -> model method or CRUD

Actor HTTP  -> NetworkAPI -> TX ─┐
                                 ├─> Matrix -> ActorModel -> action or CRUD
Internal caller -----------> TX ─┘

Internal caller -> TX -> Matrix -> plain Actor -> handler
```

## Primitives

| Primitive | Purpose |
|---|---|
| `TX` | Mutable message envelope and reply/error/stream correlation |
| `Actor` | Named-handler dispatch and class/instance routing |
| `Matrix` | Root routing, protocol adapter selection, request/stream correlation |
| `ActorModel` | Actor + ProtoModel; CRUD and exposed-action dispatch |
| `ActorProxy` | Local object/class wrapper |
| `RemoteRef` | Async HTTP(S) model handle |

## Runnable local messaging example

With Python 3.10+ and `n3tx-actors` installed, register a worker and send it
one `DOUBLE` request. The reply arrives as a TX, including on failure.

```python
import asyncio
from n3tx_actors import Actor, Matrix, TX

async def main():
    root = Matrix(addr="demo")

    class Worker(Actor, auto_register=False):
        def DOUBLE(self, data, tx):
            return {"value": data["value"] * 2}

    root.register(Worker(addr="worker"))
    reply = await root.request(TX("DOUBLE", root.addr, "worker", {"value": 21}))
    assert not reply.is_error, reply.data
    assert reply.data == {"value": 42}

asyncio.run(main())
```

## Trust boundaries

Authenticate callers and restrict targets and operations before forwarding TXs.
[ActorModel checks](../packages/n3tx-actors/docs/actor-model.md#authorization-two-tiers-not-universal-enforcement)
depend on the entrypoint. Handlers can overlap. Arrange serialization, durable
delivery, scheduling and rollback in the application when required.

## Reference map

| Guide | Use it for |
|---|---|
| [Package](../packages/n3tx-actors/README.md) | Imports and setup |
| [Messaging](../packages/n3tx-actors/docs/actor-messaging.md) | TX, addresses, dispatch, correlation and proxies |
| [ActorModel](../packages/n3tx-actors/docs/actor-model.md) | CRUD/actions, caller injection and lifecycle |
| [Interceptors](../packages/n3tx-actors/docs/interceptors.md) | Registration, order and rejection |
| [Adapters](../packages/n3tx-actors/docs/network-adapters.md) | Protocol mounting, remote refs and ingress limits |
| [Agents](AGENTS.md) | Model reasoning and tool execution |
