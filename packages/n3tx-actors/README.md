# n3tx-actors

Install `n3tx-actors` with [Python 3.10+ and core](pyproject.toml).
Start with the [local request example](../../docs/ACTORS.md#runnable-local-messaging-example)
to try dispatch without a server.

```python
from n3tx_actors import Actor, TX, Matrix, matrix, ActorProxy
from n3tx_actors.models.actor_model import ActorModel
```

For a storable `Ticket(ActorModel)` with `__tablename__ = "tickets"`:

```text
Declare Ticket  -> current root (normally matrix) -> children["tickets"]
Register Ticket -> storage backend -> tickets table

GET TX -> target="tickets" selects the class -> data.id=7 selects the row
```

Class registration is automatic by default. Register storage separately through
[bootstrap](../n3tx-core/docs/app-bootstrap.md). Choose `routing="actor"` when
generated HTTP requests should travel through Matrix.

| Guide | Purpose |
|---|---|
| [Messaging](docs/actor-messaging.md) | TX, Actor, Matrix, ActorProxy |
| [ActorModel](docs/actor-model.md) | CRUD/actions, authorization and caller contracts |
| [Interceptors](docs/interceptors.md) | `use()` chains |
| [Adapters](docs/network-adapters.md) | HTTP, WS, MCP, AP and RemoteRef |

Check each adapter's caller and authorization rules before exposing it.
