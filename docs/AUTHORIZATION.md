# Authorization & Authentication

To keep records private, restrict both individual reads and collection queries.
Direct HTTP checks a member against a rule but selects list rows using SQL alone.
Test both routes as the owner, another user and an anonymous caller.

## Quick Start

For owner-only records, import `NEVER`, `AUTHENTICATED` and `OWNER` from
`n3tx_core.authorize` and add these declarations to a storable model:

```python
__owner_field__ = 'user_owner'
__protected_fields__ = {'user_owner'}
__access__ = {
    '*': NEVER, 'create': AUTHENTICATED,
    'read': OWNER, 'list': OWNER, 'update': OWNER, 'delete': OWNER,
}
user_owner: int = 0
```

An anonymous caller sees an empty collection and gets 403 on an existing member.
The [tutorial](GETTING_STARTED.md#test-your-api) shows the requests.

## Authentication (JWT)

| Boundary | Contract |
|---|---|
| Login | BaseUser verifies bcrypt; returns `{token, user}` |
| Header | `x-access-token: <JWT>` |
| Middleware | Verified payload becomes `request.state.user`; missing token gives empty identity, invalid/expired token gives 401 |
| Claims | `user_id`, `email`, `role`, `iat`, `exp` |
| Expiry | Factory defaults to 24 hours; pass `jwt_expiry_hours` explicitly to change it |
| Revocation | Roles are login-time snapshots; stored role changes do not revoke claims. Secret rotation invalidates old tokens; no per-token revocation service |

Set a private `N3TX_JWT_SECRET` before import or pass `jwt_secret` at bootstrap.
Static asset extensions bypass token processing. Keep private files outside
the static roots.

**Registration is public (`ANYONE`) and grants admin under global DEBUG.**
Set `N3TX_DEBUG=false` before import; factory `debug=False` does not reset a
previously true global. A model wildcard does not override registration's explicit
method rule. Closing registration requires changing that method/policy.

Deny generic User writes that could change a role or password hash. Add email
verification, password recovery, throttling and password requirements as needed.
Registration checks for duplicate emails before writing; concurrent requests
can pass the same check.

## Authorization (ABAC)

### Declaring Access Rules on Models

The resolver tries the action name, then `'*'`, then `AUTHENTICATED`. The
example denies unspecified actions. On direct create, authenticated identity
overrides protected `user_owner` after input validation, hence the default `0`.
Other protected fields can still be supplied on create. Direct PUT strips them all.

### Patch-Aware Direct Updates

To allow an owner to change only certain fields, inspect
[`ctx.patch`](../packages/n3tx-core/docs/authorization.md#accesscontext).
[Direct PUT](API_CRUD_ENDPOINTS.md#update-resource) supplies canonical keys
after removing protected fields. Fail closed when `patch` is `None`, as on
other entrypoints.

### Declaring Access Rules on Methods

Explicit `@expose_route(access=...)` wins; otherwise policy uses the Python method
name. Reserved `user` comes from middleware, never request-body identity.
An action must authorize any additional resources its body accesses.

### Built-in Rules

Choose a [rule](../packages/n3tx-core/docs/authorization.md#access-rules) for
the available context. Create and class actions have no existing resource:
`OWNER` checks authentication there and `Where` accepts without inspecting input.

### Composing Rules

`OWNER | ROLE('admin')` admits either group. Use `&` to require both conditions
or `~` to negate one. `AUTHENTICATED & Where(...)` requires an identified
caller as well as a matching row.

### The Where Rule

`Where(**conditions)` shares the [native predicate syntax](API_CRUD_ENDPOINTS.md#list-resources).
Trusted policy may reference hidden/excluded declared fields through internal
`public=False`; callers cannot select that flag. Names/operators remain validated
and values bound. SQLite NULL semantics can differ from Python evaluation,
especially in negated/composite predicates.

## Architecture

| Entrypoint | Enforcement | Limit |
|---|---|---|
| Schema / HTML shell | Public discovery/presentation | No entity access grant |
| Direct create/read/update/delete | Resolver authorization | Python calls bypass it |
| Direct list | `list` SQL policy | No member evaluation |
| Direct action | Explicit rule or resolver, caller injection | Body operations need target checks |
| Actor HTTP | NetworkAPI interceptor and handlers | Check each configured adapter/path |
| Raw TX LIST | `list` SQL for `meta.user`, even `{}` | Absent/None is trusted internal |
| Agent tool | TX execution | Discovery grants no permission |
| Python CRUD | Trusted application code | No automatic route policy |
| Hydrated/populated child | Storage/serialization | No independent child HTTP read check |

### Request Lifecycle

```text
Direct API request (JWT path)
  ├─ invalid or expired token → 401
  └─ valid token or no token → request.state.user (claims or {})
      └─ AccessContext
          ├─ member/action → evaluate → allow or 403
          └─ list → SQL filter → matching rows (no per-row evaluate)
```

### SQL Pushdown

Direct HTTP and caller-bound ActorModel LIST use
`DefaultResolver.sql_filter_for()` with action `list`. Generated actor HTTP
also keeps its `read` SQL restriction. Each predicate is ANDed with native
`where` before counting and paging. No individual member is evaluated.
Declare `list: ANYONE` explicitly for a public collection.

| List rule | What a caller can see |
|---|---|
| `OWNER` | Only the caller's rows; none anonymously |
| `AUTHENTICATED` | All rows when identified, none anonymously |
| Missing or unsupported SQL | Access denied, not an unrestricted query |
| `FOLLOWER` | An authenticated caller missing `following` gets all rows; supply the graph before using this rule |

Compare both `data` and `meta.total` for anonymous and other-user requests.

### Scoped records

`ScopedMixin` checks the saved parent on each request. An uploader, administrator
or other caller needs the parent's permission; the child grants no exception.
The parent receives its own action and record, never the child's update patch.
Parent rules that require a patch must deny an absent patch.

Global collections return no rows. `POST /files/for_scope` authorizes one
parent's `read` rule **before** selecting or counting that scope's files.
This avoids translating arbitrary parent rules into child SQL. A parent with
public read access also makes its attachments readable. See the
[file guide](../packages/n3tx-files/docs/file.md) for write and byte rules.

### Schema Exposure

Hiding a field in a form or schema leaves response and write checks separate.
Exercise both paths with the same caller. A readable parent can reveal a
private child:

```text
GET child  → child read policy denies → 403
GET parent → hydrate or populate child → parent read policy allows
             └─ no separate child read check → child data may appear in 200
```

### The Resolver Protocol

`resolve_rule`, `authorize`, `sql_filter_for` are the extension interface.
The app factory has no global resolver injection parameter; direct routes and
actor components construct resolvers independently.

## Extending the System

Implement evaluation, SQL filtering and serialization for custom rules. Verify
every enabled transport. Service-token forwarding introduces a separate trust
boundary: [remote adapters](../packages/n3tx-actors/docs/network-adapters.md#remotematrix-and-remoteref).

## Reference

[Rule API](../packages/n3tx-core/docs/authorization.md) ·
[Actions](API_CUSTOM_ENDPOINTS.md) · [Operations](OPERATIONS.md)

## Changelog

- 2026-12-13: Explain live parent checks and single-scope listing.
- 2026-12-23: Describe shared caller-bound collection policy and refusal.
