# N3TX Documentation

## Learning Path

1. [Build the issue tracker](GETTING_STARTED.md) and try it with two users.
2. [Choose direct or actor routing](ARCHITECTURE.md) and trace a request.
3. [Declare models](MODELS.md), relate records and inspect their responses.
4. [Protect reads, lists and actions](AUTHORIZATION.md) on each enabled transport.
5. [Prepare an existing database for release](OPERATIONS.md) and verify recovery.

## Reference Map

| Task | Start here | Details |
|---|---|---|
| Core concepts | [Core](CORE.md) | [Core package](../packages/n3tx-core/README.md) |
| Bootstrap | [Tutorial](GETTING_STARTED.md) | [App bootstrap](../packages/n3tx-core/docs/app-bootstrap.md) |
| HTTP API | [API index](API_INDEX.md), [overview](API_OVERVIEW.md) | [CRUD](API_CRUD_ENDPOINTS.md), [actions](API_CUSTOM_ENDPOINTS.md) |
| Python symbols | [API reference](API_REFERENCE.md) | [Models](MODELS.md) |
| Inspect data | [Schema discovery](API_DATA_MODELS.md), [JSON fields](JSON_FIELDS.md) | [Storage](../packages/n3tx-core/docs/storage.md) |
| Schema extensions | [Models](MODELS.md#schema-pipeline-proto_schema) | [Schema pipeline](../packages/n3tx-core/docs/schema-pipeline.md) |
| Access rules | [Authorization](AUTHORIZATION.md) | [Authorization API](../packages/n3tx-core/docs/authorization.md) |
| Frontend | [Frontend architecture](frontend/ARCHITECTURE.md) | [UI package](../packages/n3tx-ui/README.md) |
| Messaging | [Actors](ACTORS.md) | [Actor package](../packages/n3tx-actors/README.md) |
| Agent history and execution capture | [Agent package](../packages/n3tx-agents/README.md) | [Canonical TTX history](../packages/n3tx-agents/docs/ttx-history.md) |
| TTX, User messaging and explicit Notes | [TTX package](../packages/n3tx-threads/README.md) | [Storage and typed kinds](../packages/n3tx-threads/docs/thread.md) |
| Agents | [Agents](AGENTS.md) | [Agent package](../packages/n3tx-agents/README.md) |
| Files | [File package](../packages/n3tx-files/README.md) | [File capability](../packages/n3tx-files/docs/file.md) |
| Compare applications | [Examples](EXAMPLES.md) | [Core models](../examples/core/models/), [actor models](../examples/actors/models/) |

On a running factory app, follow discovery URLs (tutorial suffixes shown):

```text
GET /_meta → models.issues
              ├─ schema_url → GET /Issue → fields and methods
              └─ collection_url → GET /Issue/_ → visible rows

GET /openapi.json → HTTP paths across all registered models
```

## Current and Historical Material

Contributors: read [AGENTS](../AGENTS.md), then [BACKEND](../BACKEND.md) or
[FRONTEND](../FRONTEND.md). Use the guides above and live schemas for API work.
`changelogs/`, releases and `generated/` record snapshots; `.project/`,
`ttx-pre.py` and `ttx-draft.py` contain working material.
