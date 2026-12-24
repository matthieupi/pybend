# Storage Layer

Pass `storage='sqlite:///app.db'` to `create_app` for a local file. **By default,
registration can drop columns.** For an existing database, review
[migration modes](#migrations) and [backup steps](../../../docs/OPERATIONS.md#migrations)
before starting the app.

## Architecture

`register_model(Model, storage=backend)` attaches the backend and prepares the
table. Use [model CRUD](../../../docs/MODELS.md#storablemixin) for writes:
`StorableMixin.update` validates the merged model. Raw storage bypasses that
validation. Neither Python path runs route policy.

## Interface

To supply another backend, implement `n3tx_core.storage.abstract_storage.AbstractStorage`:

```text
create_table(self, model_class)
create(self, model_class, data)
list(self, model_class, sql_filter=None, limit=None, offset=None,
     populate=None, ids=None, *, order_asc=None, order_desc=None)
get(self, model_class, id_=None, as_dict=False, populate=None, **kwargs)
update(self, model_class, id_, data)
delete(self, model_class, id_)
```

Pass IDs positionally: SQLite calls the argument `id`. Its `create` returns
an instance, `get` returns an instance, dictionary or `None`, and `list` uses
the [page contract](#pagination-response-shape). Storage `update` and `delete`
write without returning a model. The model layer reloads after an update.

### SQLiteStorage Internals

```text
SQLiteStorage(database='database.db', pool_size=4, reference_resolver=None,
              *, auto_migrate=True)
```

| Property | Contract |
|---|---|
| Connections | Pooled, `check_same_thread=False`, WAL, 5000 ms busy timeout |
| Concurrency | SQLite single-writer behavior; timeout can still end in lock errors |
| Failure cleanup | Roll back failed writes; discard unfinished leases |
| Test storage | File-backed temporary database; separate `:memory:` connections may see different stores |
| Identifiers | `^[a-zA-Z_][a-zA-Z0-9_]*$`; values are bound parameters |
| `auto_migrate` | Keyword-only Boolean controlling model registration, detailed below |

After an uncertain write, verify the stored state before retrying. Keep raw
SQL filters and identifiers under application control.

#### Private synchronous transactions

`with storage._transaction():` starts `BEGIN IMMEDIATE` before the first
read. Native CRUD on that same `SQLiteStorage` instance and thread shares
one connection. Normal exit commits once. Let exceptions, including late
validation failures, escape the block to roll back all its writes.

Actor lifecycle notifications wait for commit and are dropped on rollback.
Configured subscribers require a running event loop.
Do not nest on the same storage, await, or switch tasks inside the block.
Other threads, storage instances, in-memory object changes and external
effects are outside the transaction. Ordinary CRUD still commits per write.

### StorableMixin CRUD

With the [example Product](../../../examples/core/models/product.py) registered:

```python
saved = Product.create(Product(name='Widget', price=9.99))
page = Product.list(
    where={'name__contains': 'Widget', 'price__lt': 100},
    order_asc='name', limit=20,
)
updated = Product.update(saved.id, {'price': 19.99})
Product.delete(saved.id)
```

Use `Product.get(saved.id, as_dict=True)` for storage data before deletion,
or `updated.model_response()` for an enriched response. `list(ids=[1, 2])`
selects IDs. With `sql_filter=('price > ?', [10])`, the mixin combines that
trusted condition and the public `where` with AND before calling the backend.

`storage.utils.intersect_sql` groups each server `(clause, params)` before
joining with AND. SQLite adds selected IDs the same way before counting and
paging. Supply one value per anonymous `?` in each group. Named or numbered
bindings, comments, statement delimiters and unbalanced groups or quotes
raise `ValueError`. This checks composition, not SQL syntax or safety for
untrusted input. Only pass application-owned SQL.

Shared [predicate syntax](../../../docs/API_CRUD_ENDPOINTS.md#list-resources)
supports comparisons, membership, literal text contains and `$or`/`$and`.
Invalid names/operators/values or non-finite/out-of-range numbers raise ValueError.
Public predicates/order reject hidden/excluded/private fields; readable protected
fields remain queryable. Trusted Where policy may use hidden/excluded fields.
Date/datetime bindings use native ISO representation without UTC normalization;
mixed-offset ordering is not guaranteed.

### Update Boundary Contract

```text
Source of current values
  ├─ Model.update(id, patch) → load row (missing → return None)
  └─ instance.update(patch) → use saved instance (may be stale)

Resolve aliases → strip identity metadata
  ├─ empty patch → return current instance
  └─ merge with current values → validate whole model
      └─ select supplied fields → storage.update → reload
```

Pass a dictionary or a Pydantic model (only set fields).
Use the returned instance.

| Input | Result |
|---|---|
| Omitted field | Unchanged, even if a validator derives a new value |
| List/dict | Whole-field replacement; empty clears if valid |
| Alias plus canonical key | Ambiguity rejected |
| Unresolved local list child | Reject rather than persist a shortened list |
| Empty patch | Current entity, no write |

Generated HTTP adds [protected-field and patch-policy checks](../../../docs/API_CRUD_ENDPOINTS.md#update-resource);
trusted Python updates do not. By default, read/validate/write has no optimistic
version check or spanning transaction. Saves and domain collection actions are
last-write-wins unless the application supplies concurrency control.

### Pagination Response Shape

`limit`/`offset` accept integer 0–`2**63-1` or None. Boolean, string, float,
negative/oversized values raise ValueError before connection acquisition.
Internal `limit=0` count probes work; HTTP separately restricts limit to 1–100
and maps invalid pagination to 422.

Without `limit`, SQLite ignores `offset` and returns `[instances]`. A limit returns
`{'data': [instances], 'meta': {'total': ..., 'limit': ..., 'offset': ..., 'has_more': ...}}`.
Outside a transaction, count and page reads are not a concurrent snapshot.

### Native list ordering

`order_asc`/`order_desc` are mutually exclusive, keyword-only stored field names.
SQLite requires a declared public field and physical column. Ordering follows
filtering and precedes pagination. Native NULL ordering applies, with no
secondary tie order; absent order is unspecified.

### Datetime limitations

Native SQLite/Pydantic behavior supports timestamp microseconds and ordinary
minute-aligned UTC offsets. Offsets containing seconds/fractional seconds are
unsupported and can fail hydration or lose precision.

### JSON Field Handling

Dict/list TEXT uses `json.dumps(..., default=str)` and decoding before model
construction. Invalid JSON remains unchanged and can fail validation; rich
nested values can lose type information. [JSON design/shapes](../../../docs/JSON_FIELDS.md).
Legacy empty-string sentinels normalize to false for bools or None for supported
nullable numerics; numeric/bool strings otherwise use Pydantic parsing.

### Local Relationships and URL Refs

SQLite stores `list[T]` as ordered IDs and loads children in batches. Ordinary
reads can omit missing children. A supplied update list must resolve completely.
For scalar rewriting, deletion and inverse links see [relationships](../../../docs/MODELS.md#references).
Unpopulated `Ref` values stay URLs.

### Eager Loading (Populate)

```python
from n3tx_core.utils.populate import parse_populate

fields = parse_populate('comments.likes,tags', None)
one_level = parse_populate(None, 1)
# Pass populate=fields to Model.get(...) or Model.list(...).
```

HTTP accepts `populate`/`depth`. Results in `_populated` overlay response output;
traversal tracks visited model names to limit cycles.
URL population needs an injected reference resolver; pointer lists may retain
per-reference errors. Population/hydration does not independently enforce every
child's HTTP read policy or guarantee propagated caller credentials.

## Migrations

**Scoped records:** `ScopedMixin` requires a parent URL in `scope`. SQLite
creates `idx_<table>_scope` on new tables for equality lookups. It checks
existing scoped columns even in automatic mode, instead of adding a default
parent or dropping old columns. Review legacy attachments offline, back up
metadata and bytes together, and assign verified parents explicitly.

```text
SQLite model registration
  ├─ table absent → create in either mode
  └─ table exists → auto_migrate?
                     ├─ True (default) → add missing / try to drop surplus
                     └─ False → validate names and marked constraints
                                 ├─ match → continue without table changes
                                 └─ mismatch → stop; earlier tables can remain

Explicit run_migrations() → consult _migrations → run pending files in order
                           (independent of auto_migrate)
```

### Default model reconciliation

`auto_migrate=True` creates tables, adds missing columns and attempts to drop
columns absent from the model, including underscore-prefixed columns. Added
columns normally get type-based defaults that can differ from `Field` defaults.
Migrate renames, type changes, backfills and join-to-JSON conversions explicitly.

### Non-migrating model registration

```python
from n3tx_core.storage.sqlite_storage import SQLiteStorage

storage = SQLiteStorage('app.db', auto_migrate=False)
# Pass storage=storage to create_app(...) or register_model(...).
```

With this setting, both `create_table` and `migrate_table` follow these rules:

| Table state | Behavior |
|---|---|
| Absent | Create table and native relationship indexes |
| Existing | Compare exact native column names, including `id` and nested `_id` columns |
| Missing/surplus columns | ValueError before that model's DDL |
| Existing matching names | No ADD/DROP/rebuild/index creation or repair |
| Marked fields below | Also compare type, NOT NULL and literal default via PRAGMA |
| Unmarked fields / unrelated tables | No type/default/nullability or unrelated-table comparison |

This setting still permits WAL setup, new tables and CRUD. Registration skips
the `_migrations` ledger. If a later model fails validation, tables already
created for earlier models can remain.

### Opt-in NOT NULL defaults

```python
from pydantic import Field

# Inside a model:
status: str = Field(default='created',
                    json_schema_extra={'x-sqlite-not-null-default': True})
```

Supply marked fields explicitly on Python `Model.create()`. SQLite binds
`NULL` for omitted values, bypassing the SQL default.

The hint derives SQL constraints from a static string/Boolean default:

| Default | SQL |
|---|---|
| `'created'` | `TEXT NOT NULL DEFAULT 'created'` |
| False / True | `INTEGER NOT NULL DEFAULT 0` / `1` |

Strings are quote-escaped data. Missing/None/factory/non-string-non-Boolean/NUL
defaults raise ValueError; factories are never executed.
Marked bools use INTEGER and native model round trips; unmarked bool storage
retains its legacy behavior.

With `auto_migrate=False`, the PRAGMA type must match ignoring case, and NOT NULL
and the literal default must match exactly. With `True`, the hint applies to new
columns only. Migrate existing constraints explicitly.

### Explicit manual migrations

Import `Migration` and `SQLiteMigration` from `n3tx_core.storage.sqlite_migration`.
Put a `Migration` subclass with `up(cursor)` and `down(cursor)` in each
`YYYYMMDD_NNN_description.py` file. The runner loads non-private Python files
in filename order.

`SQLiteMigration(database='database.db', migrations_dir='migrations', *, auto_migrate=True)`
uses a ledger even with `auto_migrate=False`. The first explicit call, including
status, can initialize that ledger.

| Call | Result |
|---|---|
| `migration_status()` | `{'applied': [(name, timestamp), ...], 'pending': [name, ...]}` |
| `run_migrations()` | Newly applied names, in order |
| `rollback(steps=1)` | Reversed migrations' names, newest first; requires their files |

Each migration commits separately. A later failure leaves earlier commits in
place. `down()` cannot recover dropped data; keep a tested backup.

## Changelog

- 2026-12-13: Describe scope indexes and scoped-table compatibility checks.
- 2026-12-17: Document private SQLite transactions and pool cleanup.
- 2026-12-24: Document grouped LIST predicates and positional binding checks.
