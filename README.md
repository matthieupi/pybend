# N3TX

Define fields, validation, permissions and actions on a Python model.

```text
Issue model ──→ JSON Schema ──→ browser form and action controls
     │                                      │
     └─ register → FastAPI routes ←── HTTP requests
                       └─ model CRUD → SQLite
```

## Quick Start

For a first API, run the [read-only catalog](packages/n3tx-core/README.md#quick-start).
For an app with login and editing, build the [issue tracker](docs/GETTING_STARTED.md).
It shows how to share labels while keeping each user's issues private.

## Installation

Python 3.10+:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install n3tx-core n3tx-ui
```

For editable development, replace the last command with this one from the
N3TX repository root:

```bash
python -m pip install -e packages/n3tx-core -e packages/n3tx-ui
```

Install only `n3tx-core` for a direct API without visual components. Use
[`n3tx`](packages/n3tx/README.md) for the full published family, including agents.

## Package Landscape

| Package | Responsibility |
|---|---|
| [Core](packages/n3tx-core/README.md) | Models, SQLite, authorization, FastAPI, non-visual JS runtime |
| [UI](packages/n3tx-ui/README.md) | Web Components, forms, widgets, view shells |
| [Actors](packages/n3tx-actors/README.md) | Actor, Matrix, TX and protocol adapters |
| [Threads](packages/n3tx-threads/README.md) | Canonical TTX storage, typed User messaging, explicit Notes |
| [Agents](packages/n3tx-agents/README.md) | Pydantic AI, Matrix tools and TTX history |
| [Files](packages/n3tx-files/README.md) | File metadata and byte stores |
| [Meta-package](packages/n3tx/README.md) | Installation and `n3tx_meta` re-exports |

## Architecture

Import optional capabilities before defining models, then register each
storable class. `create_app` returns an ASGI app with direct routing by default.
Choose [actor routing](docs/ARCHITECTURE.md#construction-and-capability-choices)
for Matrix dispatch. Before using an existing database, review
[automatic migration](packages/n3tx-core/docs/storage.md#migrations).

## Documentation

| Need | Guide |
|---|---|
| Full map | [Documentation index](docs/README.md) |
| Model declarations and relationships | [Models](docs/MODELS.md) |
| HTTP routes and wire shapes | [API index](docs/API_INDEX.md) |
| Policies and enforcement limits | [Authorization](docs/AUTHORIZATION.md) |
| Configuration, persistence and migration | [Operations](docs/OPERATIONS.md) |
| UI extensions | [Frontend architecture](docs/frontend/ARCHITECTURE.md) |
| Agent execution/history | [TTX history](packages/n3tx-agents/docs/ttx-history.md) |
| Checked-in applications | [Examples](docs/EXAMPLES.md) |

## Testing

Backend suite commands and environment selection: [Contributor guide](AGENTS.md#tests).
Browser commands: [Frontend harness](tests/frontend/README.md).

## License

[MIT](LICENSE).
