# N3TX Examples

For a runnable walkthrough, follow the [issue tutorial](GETTING_STARTED.md).
To compare routing modes, open the core and actors entrypoints below: both
register User, Product, Comment and Like.

## Checked-in applications

Read `main.py`, `config.py` and `seed.py` before running an example from its
directory. Point it at disposable storage first; registration can change tables.
Keep fixture credentials local. Get approval before live provider or service calls.

| Entrypoint | What to compare | Check before startup |
|---|---|---|
| [core](../examples/core/main.py) | Direct HTTP and [Product actions](../examples/core/models/product.py) | SQLite path and demo accounts |
| [actors](../examples/actors/main.py) | ActorModel with `routing='actor'` | Capability imports and transport setup |
| [chat](../examples/chat/main.py) | [Streaming conversation](../examples/chat/models/conversation.py) | Provider configuration |
| [grants](../examples/grants/main.py) | Grant scanner and agent tools | Startup runs manual migrations; review database, tools and provider policy |

## Capability examples

| Need | Guide |
|---|---|
| Authentication and private collections | [Authorization](AUTHORIZATION.md) |
| Files | [File package](../packages/n3tx-files/README.md) |
| Streaming actions | [Custom endpoints](API_CUSTOM_ENDPOINTS.md#streaming-endpoints) |
| Actor messaging | [Actors](ACTORS.md) |
| Provider-free agent execution | [Agents](AGENTS.md#provider-free-how-to) |
| Test commands | [Contributor guide](../AGENTS.md#tests) |
