# N3TX Model Layer

Declare a `ProtoModel` for validated data. Add `__storable__ = True`, a table
name and an access policy to persist it. Pass the class and its related models
to `create_app(models=[...])`. See the [issue tracker](GETTING_STARTED.md#your-first-api)
for a complete declaration.

## ProtoModel

`n3tx_core.models.proto_model.ProtoModel` extends Pydantic v2. It supplies
`id: int = 0` and `image: str = ''`. Declare each persistent field, even though
the model accepts extras for response metadata.

| Declaration | Effect |
|---|---|
| `__storable__ = True` | Inject StorableMixin if absent |
| `__documentable__ = True` | Link saved local records with `DOCUMENT` |
| `__tablename__` | Storage table and collection route |
| `__access__` | Action policy; exact action -> wildcard -> AUTHENTICATED |
| `__owner_field__` | OWNER attribute, default `user_owner` |
| `__protected_fields__` | Generated update strips fields; create specially injects `user_owner` |
| `__hidden_fields__` | Remove fields from schema |
| `Field(exclude=True)` | Exclude from normal dumps; storage preserves declared fields |
| `__ui__` | UI configuration when UI was imported before declaration |

Use separate controls for schema visibility, dump exclusion and
[write authorization](AUTHORIZATION.md#architecture). For example, `BaseUser`
both hides `password_hash` and excludes it from dumps.

## Documenting a saved record

On an opted-in storable model, `host.DOCUMENT(doc, user=caller)` accepts
a saved model or its canonical local Ref. It reloads both records, checks
the host's explicit `DOCUMENT` rule (otherwise `update`) and the other
record's `read` rule. It persists the link once and returns the Ref.
The source does not have to be documentable. No network request, file
upload, agent invocation or HTTP route is involved.

Default storage is a private `documents: list[Ref]` on the host. Review
the column addition before enabling it on an existing table. Native CRUD
does not accept arbitrary links. The list is omitted from dumps; trusted
Python readers must reauthorize each source before disclosing it. A host
with its own relationship storage can implement `_store_document` instead.
Cooperating calls are serialized in one process, not across workers.

## Schema Pipeline (proto_schema)

Set the public URL and register [schema stages](../packages/n3tx-core/docs/schema-pipeline.md)
before calling `Model.schema()`. Each call returns a deep copy of the class's
cached schema. Clear one entry with `Model.invalidate_schema_cache()`.

Inspect `properties` for fields and `methods` for actions. Method inputs omit
`self`, `cls` and `user`. `required` follows Python defaults; union types use
`anyOf`. See [schema discovery](API_DATA_MODELS.md) for access, UI and `$defs`.

## Dump Pipeline (proto_dump)

| Operation | Result |
|---|---|
| `instance.model_dump()` | Pydantic data without synthesized identity |
| `instance.model_response(**kwargs)` | Enriched response |
| `Model.referenced_json_schema()` | Related-model schema fragment |
| `ProtoModel.blueprint()` | Registered schemas keyed by table/registry name |

```text
issue.model_response()                       URL suffixes for issue 1
  ├─ base → Pydantic dump
  ├─ relationships → each hydrated local child runs model_response()
  │                   └─ labels[0] → $schema /Label, $id /Label/2
  ├─ schema_url → $schema /Issue
  ├─ instance_url → $id /Issue/1
  └─ populate → overlay any _populated values → response dictionary
```

To add a value after identity is available:

```python
from n3tx_core.models.proto_dump import dump_extension

@dump_extension(after='instance_url')
def provenance(instance, data: dict) -> dict:
    data['source_type'] = type(instance).__name__
    return data
```

`dump_extension(*, after=None, before=None)` registers the function name globally.
`register_stage(name, func, *, after=None, before=None)` is its imperative form.
The seed takes `(instance, **kwargs)`; transforms take `(instance, data)`.
Names must be unique and anchors must exist; choose only one of before/after.
`get_pipeline()`, `remove_stage(name)` and test-only `clear_pipeline()` inspect/reset
the pipeline. Custom actions must explicitly return enriched data when needed.

## StorableMixin

Constructing a model validates it without saving. `Model(id=1)` alone triggers
a storage lookup; prefer `Model.get(1)` when the row might be missing.

| Call | Contract |
|---|---|
| `Model.create(Model(...))` | Accept an instance and return the saved model with ID |
| `Model.get(id, as_dict=False, populate=None)` | Instance/raw data or None |
| `Model.list(sql_filter=None, limit=None, offset=None, populate=None, ids=None, *, order_asc=None, order_desc=None, where=None)` | List or paginated `{data, meta}` |
| `Model.update(id, patch)` / `instance.update(patch)` | Validate merged state, persist supplied keys and return the updated model; missing lookup returns `None` |
| `Model.delete(id)` | Remove the row; returns `None` |
| `instance.save()` | Return the result of create for a falsey ID or update otherwise |

Authorize callers before using Python CRUD. These calls bypass HTTP policy.
Use the returned instance after an update; a previously loaded object may be
stale. See [storage](../packages/n3tx-core/docs/storage.md) for paging and concurrency.

## References

### Local relationships versus URL pointers

```text
Issue 1 in SQLite                         Ordinary GET /Issue/1
  ├─ labels: [2, 1]    → local batch read → [Label 2, Label 1]
  └─ related: [URL]    → no lookup        → [URL]

Issue 2 → labels: [2] → same Label 2 row
                         └─ survives deletion of either issue
```

| Annotation | Persistence / response |
|---|---|
| `list[T]` | Ordered local ID array; hydrated children |
| Scalar `T` remaining a model annotation | Supports child hydration; SQLite writes can fail (see below) |
| `Ref[T]` | Absolute HTTP(S) URL string |
| `list[Ref[T]]` | URL array |
| `Ref['self']` | Historical integer parent marker |
| `dict` / primitive lists | Embedded JSON |
| Explicit link model | Independent row/identity for relationship data |

### Scalar annotation rewriting

Check inheritance before choosing a scalar field. When `ProtoModel` first
injects `StorableMixin`, it converts bare Pydantic classes other than the model
itself to `Ref`. Subclasses that already have the mixin skip this conversion.

| Declaration | Effective field |
|---|---|
| Fresh storable ProtoModel, `child: Child` | `Ref[Child]`, requires URL |
| `children: list[Child]` | Local collection |
| `child: Optional[Child]` | Not rewritten |
| Subclass already inheriting StorableMixin, new `child: Child` | Local model annotation |

For a local scalar model, SQLite migration names the column `child_id` while
CREATE and UPDATE use `child`. Use `Ref[Child]` for a URL or declare an integer
`child_id` and resolve it explicitly.

Inspect `Model.model_fields[field].annotation` for nullable, cyclic or forward
references and before changing inheritance on persisted models.
Pydantic v2 rebuilding uses `model_rebuild()`.

### URL reference contract

```python
from n3tx_core.models.ref import Ref

# Label is an existing model class.
ref = Ref[Label]('https://labels.example/api/Label/42')
Ref.base_url(ref)  # 'https://labels.example/api'
Ref.schema(ref)    # 'Label'
Ref.id(ref)        # '42'
```

Supply an absolute HTTP(S) string ending in `/{ClassName}/{id}` with no query
or fragment. The target name must match the type. Surrounding whitespace and
trailing slashes are trimmed. `Ref.url(value)` can also extract `$id` from a
dictionary or a model response. `public_id_url` builds class-name identities;
`local_ref_id` extracts a URL's ID only for the configured local API.

Validating, dumping and reading an unpopulated pointer require no remote I/O.

```text
ref.hydrate(user=caller, context=resolver)
  ├─ no resolver → RuntimeError
  └─ resolver → resolve(url, target_cls=..., user=..., context=...)
                 └─ return result; ref still holds the URL
```

Both keywords default to `None`. Pass a
callable, an object with `resolve`, or a context containing `reference_resolver`
or `resolver`.

Enriched scalar Ref schema currently uses a legacy `$ref` shape while list items
retain URI metadata. Input remains a URL; see the
[schema limitation](../packages/n3tx-core/docs/schema-pipeline.md#gotchas).

### Relationship lifecycle

Register both classes and save children before associating them. Replacing the
list or deleting the parent leaves child rows intact. Maintain inverse links
explicitly. A parent read can expose a child without checking its read policy.

`ManyToMany[T]` is a legacy link-table mechanism. Existing join-backed data needs
explicit migration before conversion to JSON ID lists.

## BaseUser

Subclass `n3tx_core.models.base_user.BaseUser`, set `__tablename__` and
`__abstract__ = False`. Fields include `name`, `email`, `role='user'`,
excluded `password_hash`; owner field is `id`.

| Method | Route for `users` | Result |
|---|---|---|
| `register_user(name, email, password)` | `POST /users/register` | `{token, user}`; duplicate email 409 |
| `login(email, password)` | `POST /users/login` | `{token, user}`; invalid credentials 401 |

Registration lowercases email and hashes the password. Both methods explicitly
allow `ANYONE`, even when model CRUD is private. Set DEBUG false before import
to avoid [granting admin on registration](AUTHORIZATION.md#authentication-jwt).

## ActorModel

`n3tx_actors.models.actor_model.ActorModel` combines Actor and ProtoModel, adapts
CRUD TX messages and publishes lifecycle events. [Actor contract](ACTORS.md).

## ScopedMixin

Compose `ScopedMixin` before `ProtoModel` or `ActorModel` to require a saved
parent `scope: Ref`. Register both models. No parent mixin, inverse field or
copied grant is required. Scope targets must be local, unambiguous, storable
and not themselves `ScopedMixin` records.

The default member rules delegate `read` to parent `read` and `update` and
`delete` to parent `update`. Generic creation and global lists are closed.
Use `for_scope(scope, user=caller, limit=50, offset=0)` for one authorized page.
[Policy](AUTHORIZATION.md#scoped-records) ·
[SQLite compatibility](../packages/n3tx-core/docs/storage.md#migrations)

## Optional File Resource (`n3tx-files`)

`File(ScopedMixin, ActorModel)` owns metadata; FileStore owns bytes. Supply
the parent's canonical URL with the multipart upload.
[File routes, materialization and lifecycle](../packages/n3tx-files/docs/file.md)

## File Layout

Core models: `packages/n3tx-core/src/n3tx_core/models/`. ActorModel, ViewableMixin
and AgentMixin live in actors, UI and agents respectively.

## Changelog

- 2026-12-13: Document scoped models and File composition.
