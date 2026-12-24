# N3TX Python API Reference

Start a direct application with these imports. Load any optional mixin packages
before declaring the models. For client requests use the [HTTP index](API_INDEX.md).

```python
from n3tx_core.app import create_app
from n3tx_core.authorize import AUTHENTICATED, OWNER
from n3tx_core.models.proto_model import ProtoModel
from n3tx_core.utils.decorators import expose_route
```

## Models

| Import | Contract |
|---|---|
| `n3tx_core.models.proto_model.ProtoModel` | [Fields, schema, response methods](MODELS.md#protomodel) |
| `n3tx_core.models.storable_mixin.StorableMixin` | [CRUD signatures](MODELS.md#storablemixin) |
| `n3tx_core.models.base_user.BaseUser` | [Registration/login and identity fields](MODELS.md#baseuser) |
| `n3tx_ui.mixin.ViewableMixin` | [UI schema and HTML shells](../packages/n3tx-ui/docs/viewable-mixin.md) |

## Storage

| Import | Contract |
|---|---|
| `n3tx_core.storage.abstract_storage.AbstractStorage` | [Backend interface](../packages/n3tx-core/docs/storage.md#interface) |
| `n3tx_core.storage.sqlite_storage.SQLiteStorage` | [Constructor, persistence, migrations](../packages/n3tx-core/docs/storage.md) |

Use `SQLiteStorage` for the built-in backend. `JSONStorage` lacks required
abstract methods and cannot be instantiated.

## Types

`n3tx_core.models.ref.Ref`: [typed URL and helpers](MODELS.md#url-reference-contract).
`n3tx_core.utils.typer` retains a compatibility re-export.

## Decorators

| Import | Contract |
|---|---|
| `n3tx_core.utils.decorators.expose_route` | [Actions and streaming](API_CUSTOM_ENDPOINTS.md) |
| `n3tx_core.models.proto_schema.schema_extension` | [Schema stages](../packages/n3tx-core/docs/schema-pipeline.md) |
| `n3tx_core.models.proto_dump.dump_extension` | [Response stages](MODELS.md#dump-pipeline-proto_dump) |

## Canonical TTX history and Notes

Register `n3tx_threads.TTX` for execution history. For independent Thread,
Message and Note storage see the [threads package](../packages/n3tx-threads/README.md).

## Agents

| Import | Contract |
|---|---|
| `n3tx_agents.AgentMixin` | [Model policy and guarded execution](../packages/n3tx-agents/docs/mixin.md) |
| `n3tx_agents.AgentActor` | [Stored configuration](../packages/n3tx-agents/docs/agent-actor.md) |
| `n3tx_agents.Agent` | [History, invocation and SDK decoding](../packages/n3tx-agents/docs/ttx-history.md) |
| `n3tx_agents.agent.AgentDeps`, `n3tx_agents.tools.ToolSpec` | [Tool context and discovery](../packages/n3tx-agents/docs/tool-discovery.md) |

## Files (optional n3tx-files)

`n3tx_files.File`, `LocalFileStore`, `configure_file_store`:
[metadata, bytes, async signatures and access](../packages/n3tx-files/docs/file.md).

## Backends

Use `n3tx_core.app.create_app` for one model list or `n3tx_core.app.N3TXApp`
for per-model storage. Both build FastAPI apps. For explicit backend wiring see
[`n3tx_core.api.backend.FastAPIBackend`](../packages/n3tx-core/docs/app-bootstrap.md#raw-primitives).

## Utilities

In `n3tx_core.utils.registrar`, `register_model(Model, storage=backend)` attaches
storage and can migrate tables. Look up classes by table name in `registered_models`.
Raise `n3tx_core.utils.erroring.MethodError(message, status_code=400)` to reject
an HTTP action with a specific status.

## Configuration

[Environment variables and defaults](OPERATIONS.md#configuration).

<!-- Changelog
- 2026-12-23: Point to separate messaging and note models. -->
