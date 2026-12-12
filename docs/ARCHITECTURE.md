# N3TX Architecture Overview

Start with the Python model. Use fields and validators for data invariants,
`__access__` for permissions and exposed methods for operations. Choose how
requests reach the model separately from how you construct the application.

## High-Level Architecture

```text
Model declaration
  ├─ class schema → browser entities, forms and actions
  └─ registration → storage binding and table → generated routes

HTTP request → configured routing mode
  ├─ direct (default) → route handler → model call
  └─ actor → NetworkAPI → TX → Matrix → addressed ActorModel

Both can use model CRUD → registered storage
```

### Construction and capability choices

| Decision | When to choose each option |
|---|---|
| Construction | `create_app` for a model list; `N3TXApp` for per-model storage; raw registration for custom backend setup |
| Model | `ProtoModel` for validation and schema; `ActorModel` for addressed messages and lifecycle events |
| HTTP routing | `direct` calls the model; `actor` sends TX through Matrix and requires actor-capable targets |
| Capabilities | Import UI, threads, agents or files before declaring models that use their hooks |

For example, an `ActorModel` can still receive direct HTTP. Select
`routing='actor'` explicitly for Matrix dispatch. [Bootstrap](../packages/n3tx-core/docs/app-bootstrap.md)
returns a FastAPI app; the ASGI server binds the listener.

## Core Components

| Component | What to inspect |
|---|---|
| [Models](MODELS.md) | Pydantic validation, schema, response identity, relationships |
| [Storage](../packages/n3tx-core/docs/storage.md) | CRUD, hydration, population and migrations |
| [Direct HTTP](API_INDEX.md) | Request parsing, access checks, caller injection and responses |
| [Actors](ACTORS.md) | Addressed TX dispatch, Matrix and protocol adapters |
| [Frontend](frontend/ARCHITECTURE.md) | Runtime entities/transport; UI forms, components and extension hooks |
| [Threads](../packages/n3tx-threads/README.md) | TTX storage, typed User messaging and Notes |
| [Agents](../packages/n3tx-agents/README.md) | Model reasoning, tools, invocation and TTX history policy |
| [Files](../packages/n3tx-files/docs/file.md) | Metadata plus separate byte-store lifecycle |

## Data Flow

### Model registration

Pass every storable class, including related children, to the factory or builder.
Registration attaches storage and creates or reconciles tables before route,
discovery and static setup. Review [migration settings](../packages/n3tx-core/docs/storage.md#migrations)
before letting registration touch existing data.

### Read and response identity

An authorized `GET /issues/1` returns an entity whose `$schema` ends in `/Issue`
and `$id` ends in `/Issue/1`. A child label keeps its own `/Label/1` URL.
Use `/Issue/_` for collection JSON and `/Issue/@` for an optional HTML shell.
[Write responses](API_CRUD_ENDPOINTS.md#get-single-resource) can omit child metadata.

### Write boundary

```text
Direct PUT → load → normalize and strip patch → check policy
  ├─ denied → 403
  └─ allowed → validate merged model → persist supplied fields → response
               (nonempty patch)
```

Send [narrow patches](API_CRUD_ENDPOINTS.md#update-resource). Writes to the same
field are last-write-wins. If an operation depends on a previous read, protect
the whole sequence against competing writers.

## Extension Points

| Need | Extension |
|---|---|
| Domain operation | [`@expose_route`](API_CUSTOM_ENDPOINTS.md) |
| Schema metadata or model capability | [Named stage / `register_mixin`](../packages/n3tx-core/docs/schema-pipeline.md) |
| Response enrichment | [`@dump_extension`](MODELS.md#dump-pipeline-proto_dump) |
| Persistence backend | [AbstractStorage](../packages/n3tx-core/docs/storage.md#interface) |
| Visual presentation | [Renderer/widget](frontend/ARCHITECTURE.md) |
| Multipart/binary routes | [`register_extra_routes`](../packages/n3tx-files/docs/file.md) |
| Protocol adapter | [Actor network adapters](../packages/n3tx-actors/docs/network-adapters.md) |

## Security Considerations

Check [each enabled entrypoint](AUTHORIZATION.md#architecture). Python CRUD
skips HTTP policy, and a parent read can expose children without a separate
read check. Hiding a control in the UI grants no protection.

## Testing Architecture

Use isolated file-backed SQLite and generated routes for schema, policy and
persistence checks. Add browser and transport-specific checks where enabled.
Commands: [contributor guide](../AGENTS.md#tests).
