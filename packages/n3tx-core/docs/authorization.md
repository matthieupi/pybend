# Authorization

Import rules and helpers from `n3tx_core.authorize`. Choose a rule by checking
both columns below: a member request calls `evaluate`, while a direct list uses
only the SQL result. See [enforcement by entrypoint](../../../docs/AUTHORIZATION.md#architecture).

## Architecture

```text
Exposed method has explicit access= rule?
  ├─ yes → evaluate that rule
  └─ no, or generated CRUD → DefaultResolver (first match)
                              ├─ __access__[action]
                              ├─ __access__['*']
                              └─ AUTHENTICATED
```

Direct HTTP and ActorModel use the exact case-sensitive method name, not
the URL, on the receiving class. Inherited methods retain explicit rules.
Schema consumers check `methods[name].access`, `access[name]`, then
`access['*']`. Missing model fallbacks appear as authenticated method rules.
The server checks instance policy against the loaded row before converting
arguments or invoking the method.

## Interface

### Access Rules

| Rule | `evaluate(ctx)` | SQL |
|---|---|---|
| `ANYONE` | True | `1=1` |
| `NEVER` | False | `1=0` |
| `AUTHENTICATED` | Nonempty user_id | `1=1` if authenticated, else `1=0` |
| `OWNER` | Requires login; when a resource exists its owner must match | Owner-column filter; anonymous `1=0` |
| `ROLE(*roles)` | Authenticated role in set | All/none |
| `Where(**conditions)` | Resource conditions; true without resource | Bound predicate |
| `FEDERATED` | `user['federated']` truthy | All/none |
| `LOCAL` | Federation flag false/absent; does not require login | All/none |
| `FOLLOWER` | Authenticated caller follows resource owner | Owner membership; anonymous/empty graph deny, absent graph permits all |

`OWNER` reads `__owner_field__` (default `user_owner`). Member evaluation can
extract an object's `id` or a URL's final integer. SQL compares the stored
column directly with `user_id`; check the representation before using it on lists.

### Rule Composition

`OWNER | ROLE('admin')`, `AUTHENTICATED & Where(status='published')`, `~ANYONE`.
Composite SQL returns None if a child has no SQL implementation.
Direct-list consequences: [SQL pushdown](../../../docs/AUTHORIZATION.md#sql-pushdown).

### Where Operators

Equality, `__lt`, `__gt`, `__lte`, `__gte`, `__ne`, `__in`, `__contains`;
`$or`/`$and` groups. See [predicate shapes](../../../docs/API_CRUD_ENDPOINTS.md#list-resources).
`Where.sql_filter(ctx)` requires the real model's declared fields, binds values,
and permits hidden/excluded fields only through its internal trusted compiler mode.
Temporal values retain native representation without UTC normalization.

### AccessContext

```python
@dataclass(frozen=True)
class AccessContext:
    user: dict
    action: str
    model_class: type
    resource: Any = None
    parent_id: int = None
    patch: Mapping[str, Any] | None = None
```

Read `user_id`, `user_role`, `user_email` and `is_authenticated` from the
trusted transport identity. `resource` holds the current instance for a member
request and is absent for create/list.

Only direct generated PUT automatically supplies `patch`:

| Stage/property | Contract |
|---|---|
| Normalize | Resolve aliases/validation aliases/string AliasChoices; remove `$id`/`$schema`; duplicate spellings return 400 |
| Strip | Remove `id` and protected fields |
| Stability | Re-normalizing must preserve the mapping; alias chains redirecting keys return 400 before policy, including for admins |
| Values | Canonical keys, uncoerced input; unknown keys remain for allowlist checks |
| Snapshot | Deep-copied values, read-only outer mapping; nested values can mutate without changing the write payload |
| Empty | `{}` still requires policy; allowed empty input is a no-op |
| Absent | `None` on other entrypoints; patch-dependent rules must deny |

For example, to allow an owner to change only `active`, check the resource
and the exact key set. A request containing `active` plus a stripped protected
field looks identical to `active` alone. Use another source for auditing attempts.

```text
PUT {"active":false, "user_owner":9}    (user_owner protected)
  └─ effective patch {"active":false}
      ├─ deep copy → ctx.patch → ChangeActive checks owner and keys
      └─ original effective patch → only on approval → instance.update
```

```python
from n3tx_core.authorize import AccessRule, OWNER

class ChangeActive(AccessRule):
    def evaluate(self, ctx):
        return (ctx.resource is not None and OWNER.evaluate(ctx)
                and ctx.patch is not None and set(ctx.patch) == {'active'})

    def to_dict(self):
        return {'rule': 'change_active'}
```

Use `ChangeActive()` for `update` only. After approval `instance.update` validates
the merged model and persists supplied fields. A body field named `user` or
`context` cannot establish authority.

### DefaultResolver

| Method | Result |
|---|---|
| `resolve_rule(model_class, action)` | AccessRule |
| `authorize(ctx, *, explicit=None)` | None or raises AccessDenied |
| `sql_filter_for(ctx, *, restriction=None)` | `(WHERE, params)` or AccessDenied |

`explicit` is a `DefaultResolver` option for decorator rules.
`AuthorizationResolver` describes the base protocol. Factory-wide resolver
injection is not available.

### Auth Functions

Import from `n3tx_core.authorize`:

| Call | Result |
|---|---|
| `configure(*, jwt_secret=None, jwt_expiry_hours=None)` | Set supplied process auth values; `None` leaves each unchanged |
| `hash_password(plain)` | bcrypt hash |
| `verify_password(plain, hashed)` | Boolean |
| `create_token(user_id, email, role='user')` | HS256 JWT |
| `decode_token(token)` | Verified payload with identity, role, `iat`, `exp`; invalid tokens raise |

JWT security/defaults: [Authentication](../../../docs/AUTHORIZATION.md#authentication-jwt).

## Usage Patterns

Declare policy on models; set explicit action access with
`@expose_route('/publish', access=OWNER & Where(status='draft'))`.
Custom rules subclass `AccessRule`, implementing `evaluate(ctx) -> bool`,
`to_dict() -> dict` and, for list protection,
`sql_filter(ctx) -> tuple[str, list] | None`.

## Gotchas

Use the [entrypoint matrix](../../../docs/AUTHORIZATION.md#architecture) before
exposing trusted Python operations, hydration or alternate transports.

`DefaultResolver` requires policy SQL even when an extra server restriction
is present. It delegates [predicate composition](storage.md#storablemixin-crud)
to storage and raises `AccessDenied` for unsupported or unsafe predicates.
Accept public input only via native `where`.

## Changelog

- 2026-12-23: Document mandatory default policy pushdown and extra SQL.
- 2026-12-23: Describe shared method resolution and sparse schema fallback.
- 2026-12-24: Separate policy denial from storage predicate composition.
