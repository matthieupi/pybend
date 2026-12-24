# N3TX Backend Navigation

Start with the [contributor guide](AGENTS.md) and [README](README.md). Find the
request or declaration you need to change below. Core paths are relative to
`packages/n3tx-core/src/n3tx_core/`.

## Contract Map

| Task | Contract | Source |
|---|---|---|
| Declare models or change output | [Models](docs/MODELS.md) | `models/proto_model.py`, `models/proto_dump.py` |
| Extend schema or inspect action types | [Schema pipeline](packages/n3tx-core/docs/schema-pipeline.md) | `models/proto_schema.py`, `utils/introspection.py` |
| Storage, local relationships and migrations | [Storage](packages/n3tx-core/docs/storage.md), [JSON fields](docs/JSON_FIELDS.md) | Core `storage/`, `models/storable_mixin.py`, `models/ref.py` |
| Factory, builder and optional packages | [Bootstrap](packages/n3tx-core/docs/app-bootstrap.md) | Core `app.py`, `utils/registrar.py` |
| CRUD and partial updates | [CRUD](docs/API_CRUD_ENDPOINTS.md) | Core `api/routes_fastapi.py` |
| Parse action inputs, inject callers or stream SSE | [Custom endpoints](docs/API_CUSTOM_ENDPOINTS.md) | `utils/decorators.py`, `utils/materialize.py`, `api/routes_fastapi.py` |
| Authentication and authorization | [Enforcement](docs/AUTHORIZATION.md), [rule API](packages/n3tx-core/docs/authorization.md) | Core `authorize/`, `models/base_user.py`, `api/backend.py` |
| Actor dispatch and lifecycle | [Actor model](packages/n3tx-actors/docs/actor-model.md), [messaging](packages/n3tx-actors/docs/actor-messaging.md) | `packages/n3tx-actors/src/n3tx_actors/` |
| Adapters, remote refs and stream correlation | [Network adapters](packages/n3tx-actors/docs/network-adapters.md), [interceptors](packages/n3tx-actors/docs/interceptors.md) | Actor package `api/`, `remote_proxy.py` |
| Canonical TTX storage and User messaging | [TTX package](packages/n3tx-threads/README.md) | `packages/n3tx-threads/src/n3tx_threads/{ttx,thread,message,mixin}.py` |
| Agent history and execution capture | [TTX history guide](packages/n3tx-agents/docs/ttx-history.md) | Agent `history.py`, `agent.py`, `mixin.py`, `threaded_mixin.py` |
| Explicit Notes | [TTX package](packages/n3tx-threads/README.md) | `packages/n3tx-threads/src/n3tx_threads/note.py` |
| Model reasoning and stored agents | [Agents](docs/AGENTS.md), [mixin](packages/n3tx-agents/docs/mixin.md), [tools](packages/n3tx-agents/docs/tool-discovery.md) | `packages/n3tx-agents/src/n3tx_agents/{mixin,actor,agent,tools}.py` |
| File metadata, bytes and materialization | [Files](packages/n3tx-files/docs/file.md) | `packages/n3tx-files/src/n3tx_files/` |
| View hooks and widget hints | [ViewableMixin](packages/n3tx-ui/docs/viewable-mixin.md), [widgets](packages/n3tx-ui/docs/widgets.md) | UI `mixin.py`, core `widgets/` |

## Before Changing A Contract

```text
An exposed method is missing or fails
  ├─ absent from /ClassName → decorator and method introspection
  ├─ absent from HTTP paths → model registration and routing mode
  └─ reachable via direct HTTP
      ├─ rejected before call → identity, access rule, argument parser
      └─ result differs from stored data → dump stages and response model
```

1. Follow the declaration through [registration](packages/n3tx-core/docs/app-bootstrap.md)
   and inspect `GET /ClassName`. Before changing stored fields, review
   [migration behavior](docs/OPERATIONS.md#migrations).
2. Identify direct or actor dispatch. Verify the caller and policy before
   following storage and response serialization. Test successful, denied and
   invalid requests with the [backend runner](AGENTS.md#tests).
3. For a browser-visible change, also read [FRONTEND.md](FRONTEND.md) and check
   the entity, form or action that consumes the response.
