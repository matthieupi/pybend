# Interceptors

Call `actor.use(interceptor=None, *, on="inbox")` or decorate a sync or async
`TX -> TX` function. Return the original or transformed TX to continue. Return
`tx.error(message, code)` to stop. The chain propagates raised exceptions.

Register checks on each subclass. Its chain starts empty. For an instance
with two class checks and one instance check, in registration order:

```text
incoming TX -> class A -> class B -> instance C -> intercepted method
                  │          │           │
                  └──────────┴───────────┴─ first error TX stops the chain
```

## Interception points

| Owner / point | Rejection behavior |
|---|---|
| Actor `inbox` | Send error back; skip handler |
| Actor `send` | Drop outgoing TX |
| NetworkAdapter `request` | Return rejection before dispatch |
| NetworkAdapter `stream` | Use request chain; yield rejection then end |
| Matrix `inbox` | Drop rejection; pending replies correlate before interception |

Use the points above. Matrix overrides `request` and `send`, so register
request checks on the ingress adapter.

## Runnable registration example

```python
from n3tx_actors import TX
from n3tx_actors.api.network_api import NetworkAPI
from n3tx_actors.api.auth_interceptor import auth_interceptor

api = NetworkAPI()
api.use(auth_interceptor, on="request")

@api.use(on="request")
def require_trace(tx: TX) -> TX:
    return tx if tx.meta.get("trace_id") else tx.error("trace_id required", 400)
```

This example configures a standalone adapter. [Actor HTTP bootstrap](network-adapters.md)
registers its own adapter, authentication interceptor and routes.

## Auth interceptor requirements

Authenticate the connection first. Set `meta.user` from that identity and
`meta.model_cls` from the selected target. Without model metadata
`auth_interceptor` passes the TX through. Otherwise it computes LIST policy SQL
and applies [boundary checks](actor-model.md#authorization-two-tiers-not-universal-enforcement).
Denials return 401 for anonymous callers and 403 for authenticated callers.
