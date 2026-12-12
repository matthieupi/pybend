# N3TX JSON Fields

Use a dictionary or primitive list for values that change with the parent,
such as settings. SQLite stores the whole field as JSON in a TEXT column.

## Supported Field Shapes

| Shape | Stored value | Lifecycle |
|---|---|---|
| `dict`, typed dict | JSON object | Embedded in parent |
| Primitive list | JSON array | Embedded in parent |
| `list[T]` | Ordered local ID array | Independent child rows, hydrated on read |
| `list[Ref[T]]` | URL array | Explicit pointers |
| Nullable dict/list | Nullable JSON where supported | Verify exact annotation through storage/migration |
| `ManyToMany[T]` | Legacy link mechanism | Separate link tables |

Use `Field(default_factory=dict)` or `Field(default_factory=list)` for an
independent empty value on each instance.

## JSON Field vs Relationship Field

Give items their own model when they need an ID, route or separate updates.
Embedded values share the parent's permissions. Related rows have their own
policies, but [parent hydration](AUTHORIZATION.md#schema-exposure) can expose
them. Promote searchable keys to declared fields: public `where` accepts field
names rather than paths into JSON.

## Write Path

This update removes `tags` because the patch replaces `payload`:

```python
# Job is registered with name and payload fields.
saved = Job.create(Job(name='scan', payload={'tags': ['energy'], 'status': 'queued'}))
Job.update(saved.id, {'payload': {'status': 'done'}})
```

```text
Starting payload: {"tags":["energy"],"status":"queued"}
  ├─ omit payload → both keys preserved
  ├─ send {"payload":{"status":"done"}} → only status remains
  └─ send {"payload":{}} → no keys remain (if valid)
```

The same rule applies to lists and `[]`. A read-modify-write of one nested key
can overwrite concurrent edits to another key.

## Read Path

Storage encodes with `json.dumps(..., default=str)` and decodes before model
validation. Non-JSON values can come back as strings. Malformed JSON reaches
validation unchanged and may fail there.

## Migration Behavior

When adding columns, migration uses `{}` for dictionaries and `[]` for typed
lists. Check nullable and union annotations on both fresh and existing tables.
Review [registration settings](../packages/n3tx-core/docs/storage.md#migrations)
before renaming a field: reconciliation may drop the previous column.

## Implementation map

Under `packages/n3tx-core/src/n3tx_core/`:

| Path | Check |
|---|---|
| `utils/introspection.py` | Field detection |
| `storage/sqlite_storage.py` | Encoding, decoding, hydration |
| `storage/sqlite_migration.py` | Types/defaults |
| `tests/unit/test_json_fields.py`, `test_introspection.py` | Round-trip/detection checks |

## Change Checklist

Verify detection, create/migrate table, CRUD and population with disposable storage.
Cover omitted/empty/null values, invalid JSON, missing children and URL pointers.
[Test commands](../AGENTS.md#tests).
