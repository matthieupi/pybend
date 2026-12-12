# Schema Pipeline

Add metadata to `GET /ClassName` with a schema stage. To change individual
entity responses, use a [dump stage](../../../docs/MODELS.md#dump-pipeline-proto_dump).

## Architecture

| Default stage | Contribution |
|---|---|
| `base` | Pydantic schema and scalar Ref patching |
| `strip_hidden` | `__hidden_fields__` removal |
| `methods` | Exposed signatures and stream event metadata |
| `defs` | Referenced contracts in `$defs` |
| `access` | Serialized model rules |
| `ui` | Field display/protection hints |
| `metadata` | `$schema`, `$id` |

Check `get_pipeline()` after imports. Core widgets insert `widget` before `ui`,
UI inserts `viewable` after `ui`, and agents insert `agent` after `methods`.

```text
Model.schema() → cache entry for this class?
                  ├─ hit  → deep copy → caller
                  └─ miss → run default pipeline → cache → deep copy → caller
                              │
                              └─ seed(cls) → transform(cls, schema) → ...
```

Each stage returns a dictionary. Register before the first `Model.schema()`
call. For a late change call `Model.invalidate_schema_cache()` on each affected
class; the next call rebuilds that entry.

### Method signatures

`methods` skips `self`, `cls` and `user`. Parameters without Python defaults go
in `required`. Both `typing.Union` and `A | B` become recursive `anyOf` choices;
for example `int | None` gives `{"anyOf":[{"type":"integer"},{"type":"null"}]}`.
Referenced models inside unions and collections contribute to `$defs`.
The [HTTP parser](../../../docs/API_CUSTOM_ENDPOINTS.md#request-format) distinguishes
omission from a supplied null.

```text
preview(lines: int | list[int], title: str | None = None)
  ├─ required → ["lines"]                 ← no Python default
  └─ parameters
      ├─ lines → anyOf → integer OR array of integers
      └─ title → anyOf → string OR null   ← omit to use None over direct HTTP
```

## Interface

### Pipeline Registration

From `n3tx_core.models.proto_schema`:

| Signature | Effect |
|---|---|
| `register_stage(name, func, *, after=None, before=None, pipeline='default')` | Insert relative to a named stage, or append |
| `schema_extension(*, after=None, before=None, pipeline='default')` | Decorator; function name becomes stage name |
| `run_pipeline(cls, pipeline='default')` | Execute; missing/empty pipeline raises RuntimeError |

Duplicate names, both positioning arguments, or missing anchor stages raise
ValueError. Named pipelines are created on first registration.

```python
from n3tx_core.models.proto_schema import schema_extension

@schema_extension(after='defs')
def provenance(cls, schema: dict) -> dict:
    schema['x-source-type'] = cls.__name__
    return schema
```

### Pipeline Introspection

| Signature | Result |
|---|---|
| `get_pipeline(pipeline='default')` | Ordered stage names |
| `remove_stage(name, pipeline='default')` | Remove named stage |
| `clear_pipeline(pipeline=None)` | Test-only reset of one/all pipelines |

### Named Pipelines

Register a seed and transforms with the same `pipeline='name'`, then call
`run_pipeline(Model, pipeline='name')`. `Model.schema()` uses `default`.

## Mixin Registry

`n3tx_core.models.proto_model.register_mixin(flag, mixin_cls, *, also_if=None)`
registers a class-definition hook. A truthy flag prepends the mixin if absent.
Truthy alternative attributes listed in `also_if` also trigger injection and
normalize the primary flag to True.

| Package import | Registration |
|---|---|
| `n3tx_ui` | `__viewable__` -> ViewableMixin, also `__ui__` |
| `n3tx_agents` | `__agent__` -> AgentMixin |

Import before declaring enabled models; later imports do not inject retroactively.
StorableMixin has a separate hook with
[scalar annotation rewriting](../../../docs/MODELS.md#scalar-annotation-rewriting).

## Typed Argument Materialization Registry

From `n3tx_core.utils.materialize`:

| Signature | Contract |
|---|---|
| `register_materializer(fn)` | Register sync/async callable; returns fn |
| `await materialize_arg(value, expected_type, *, user=None, context=None)` | First handled value, otherwise original input |
| `fn(value, expected_type, *, user=None, context=None)` | Return `(True, replacement)` or `(False, value)` |

Direct methods, actor HTTP and actor dispatch pass caller context to registered
functions. Check `expected_type` before touching input. Return `(False, value)`
to let the next function try. Import `n3tx_files` for
[File URL resolution and access checks](../../n3tx-files/docs/file.md).

## Gotchas

- Scalar Ref's enriched schema remains `{"type":"$ref","$ref":"#/$defs/Target"}`;
  Ref's Pydantic schema and list items use URI strings with `x-ref`. URL input
  validation is unchanged.
- Core defaults `ui.display=false` for `id`, `image`, `created_at`, `updated_at`
  and `*_id` only when display is unset.
- Class `__ui__` configuration is emitted by UI's `viewable` stage. Field hints,
  hidden schema fields and serialized access rules do not enforce permissions.
