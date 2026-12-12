# Data Models Reference

To build a client, inspect the running model and its HTTP routes together:

```sh
curl -fsS http://localhost:5000/Issue
curl -fsS http://localhost:5000/openapi.json
```

## Schema Discovery

| Key | Meaning |
|---|---|
| `properties`, `required` | Field types, constraints and required inputs |
| `methods` | Map keyed by Python name; read `route`, `methods`, `scope`, `requires_instance`, `parameters`, `required`, `returns` |
| `access` | Serialized permission metadata |
| `ui`, property UI hints | Form/layout/renderer configuration |
| `$defs` | Related model contracts |
| `$id`, `$schema` | Schema identity and meta-schema URL |

```text
GET /Issue → methods.resolve
              ├─ methods + requires_instance + route → POST /Issue/1/resolve
              └─ parameters + required → {"resolution":"Fixed tab order"}

Server → self from issue 1, user from authenticated identity
```

Read each method's own `required` list; a union's `anyOf` describes possible
types, not whether the argument can be omitted. See the
[direct parsing examples](API_CUSTOM_ENDPOINTS.md#request-format).
Treat access metadata as a display hint; the server makes the access decision.

## Getting Your Own Model Schemas

Replace `Issue` with a registered class name, preserving case. The
[tutorial](GETTING_STARTED.md) defines Issue, Label and User; the
[core example](../examples/core/models/) defines Product, Comment and Like.
`docs/generated/` contains historical snapshots.

## Working with Foreign Keys

Send `labels: [1]` for an existing local label and expect hydrated objects on
read. Send absolute URLs for `related` and expect URL strings unless populated.
See [relationship types](MODELS.md#references).

## Complete Frontend Integration Example

Use the [tutorial shell](GETTING_STARTED.md#open-the-native-ui) and
[frontend architecture](frontend/ARCHITECTURE.md) for native entities and forms.

## TypeScript Interface

Keep write types separate from hydrated responses. For example, an association-only
patch and the corresponding subset of a tutorial GET look like this:

```ts
type LabelPatch = { labels?: number[]; related?: string[] };
type IssueLinks = { labels: { id: number; name: string }[]; related: string[] };
```

Check status and [pagination shape](API_OVERVIEW.md#response-format) at runtime.
