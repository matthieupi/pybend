# N3TX Core

To trace a generated endpoint, find its model declaration first. The same
declaration feeds the Python backend and the JavaScript entity runtime.

## Schema-Driven Development

| Declare | Derived contract |
|---|---|
| Fields and validators | Input validation and property schema |
| `__storable__`, `__tablename__` | Storage capability and CRUD after registration |
| `__access__` | Policy metadata and entrypoint checks |
| `@expose_route` | Method schema and HTTP action |
| `list[T]`, `Ref[T]` | [Relationships and URL pointers](MODELS.md#references) |
| `__ui__` with UI imported first | View capability and rendering hints |

## Schema as Universal Contract

For the [tutorial](GETTING_STARTED.md), compare the class, the collection and
one saved instance:

| Python | Direct HTTP | Inspect |
|---|---|---|
| `Issue.schema()` | `GET /Issue` | `properties`, `methods.resolve`, policy and UI hints |
| `Issue.list()` | `GET /issues` | Collection shape; HTTP applies list policy |
| `issue.model_response()` | `GET /Issue/1` | Saved fields, `$schema`, `$id` and child identities |

The HTTP examples assume an authorized owner and issue 1. Trusted Python
calls bypass [route authorization](AUTHORIZATION.md#architecture).

```text
GET /issues/1 → Issue.get(1) → check read → issue.model_response()
                    ↑
Python caller ──────┘  receives the model directly; caller must check access
```

## Directory Structure

Under `packages/n3tx-core/src/n3tx_core/`:

| Path | Look here for |
|---|---|
| `app.py`, `config.py` | Construction and configuration |
| `models/` | Model, schema/dump, reference and storage capabilities |
| `api/` | HTTP, identity middleware, static serving, discovery |
| `storage/`, `authorize/` | Persistence/migrations and access rules |
| `utils/`, `widgets/` | Registration, introspection and field extensions |
| `static/` | JavaScript runtime and transport |

## Running

[Start a catalog API](../packages/n3tx-core/README.md#quick-start) ·
[Compare example applications](EXAMPLES.md)

## Testing

[Backend and frontend commands](../AGENTS.md#tests).
