# Standard CRUD Endpoints

Use the table name for ordinary requests. The class name also works, with one
important distinction: `GET /Issue` describes the model, while `GET /Issue/_`
lists rows. Both examples use the [tutorial](GETTING_STARTED.md).

## Endpoint Pattern

| Operation | Table route | Class route |
|---|---|---|
| Schema | — | `GET /Issue` |
| Create | `POST /issues` | `POST /Issue` |
| List | `GET /issues` | `GET /Issue/_` |
| Read | `GET /issues/{id}` | `GET /Issue/{id}` |
| Update | `PUT /issues/{id}` | `PUT /Issue/{id}` |
| Delete | `DELETE /issues/{id}` | `DELETE /Issue/{id}` |

Registration generates both sets of direct routes for a storable model. They
share handlers and integer row IDs. Paths with `@` open HTML views.

## Get Model Schema

`GET /Issue` returns [schema JSON](API_DATA_MODELS.md). Add `?scaffold=item`
to retrieve starter component source as plain text. Supported kinds are `item`,
`list`, `css` and `list-css`; an unknown kind returns 400.

## Create Resource

POST `{"name":"Fix keyboard navigation","labels":[1]}` to `/issues` after
saving label 1. Expect **201** and an entity with top-level `$schema` and `$id`.

FastAPI validates the model before the handler can inject the authenticated
owner. Give protected `user_owner` a valid default. Other protected fields can
still arrive on create. Restrict generic User writes and use
[registration](AUTHORIZATION.md#authentication-jwt) for onboarding.

## List Resources

| Query | Constraint / meaning |
|---|---|
| `limit` | Integer 1–100; enables pagination |
| `offset` | Integer 0–`2**63-1`; use with limit |
| `populate` | Comma-separated paths, e.g. `labels,comments.likes` |
| `depth` | Integer 0–3 |
| `where` | JSON condition object encoded as a query string |
| `order_asc`, `order_desc` | One declared stored field; mutually exclusive |

```sh
curl -G http://localhost:5000/issues \
  -H "x-access-token: $TOKEN" \
  --data-urlencode 'where={"status":"open","name__contains":"keyboard"}' \
  --data-urlencode 'order_asc=name' --data-urlencode 'limit=20'
```

| Predicate | Shape / semantics |
|---|---|
| Equality | `{"status":"open"}`; sibling fields are ANDed |
| Comparison | `field__lt`, `__gt`, `__lte`, `__gte`, `__ne` |
| Membership | `{"status__in":["open","closed"]}`; empty array matches nothing |
| Contains | `{"name__contains":"key"}`; literal, case-sensitive text substring |
| Groups | `{"$or":[{"status":"open"},{"name__contains":"key"}]}`; `$and` also supported |
| Null | Field equality/inequality uses IS NULL / IS NOT NULL; top-level `where=null` is invalid |

Groups require nonempty arrays of nonempty objects, with at most eight nested
levels. Caller predicates always AND with row-policy SQL before counts/pages.
Direct and actor HTTP return 422 for invalid JSON, fields/operators, value shapes
or conflicting order directions.

Filtering/ordering excludes private/dunder, hidden, excluded fields, methods and
undeclared aliases. Readable write-protected fields remain queryable. Contains
requires a text field; nested JSON paths/raw SQL are unsupported. This restriction
protects query selection, not general response redaction.

Without `limit`, SQLite ignores `offset` and returns an array. With `limit`,
an empty page looks like this:

```json
{"data": [], "meta": {"total": 0, "limit": 20, "offset": 0, "has_more": false}}
```

```text
Direct SQLite list with limit=20
  policy SQL AND caller's where
    ├─ COUNT(*) → meta.total (all matches)
    └─ SELECT → optional ORDER BY → LIMIT 20 OFFSET n → hydrate → data
```

SQLite uses native column/NULL ordering
without a secondary tie order; no requested order means no promised sort.
Count/page reads are not one concurrent snapshot.

**Lists require SQL-capable policy.** AUTHENTICATED excludes anonymous
requests; see [SQL pushdown](AUTHORIZATION.md#sql-pushdown).

## Get Single Resource

```text
GET /issues/1 → load with requested populate and depth
                 ├─ missing → 404
                 └─ found → check read on Issue
                             ├─ denied → 403
                             └─ allowed → model_response() → 200
```

A successful `model_response()` includes
flat identities such as `/Issue/1` and `/Label/1`. Create and update responses
can omit child `$id` and `$schema`. Check what the parent exposes:
[hydration skips child read checks](AUTHORIZATION.md#schema-exposure).

## Update Resource

Send only changed fields. This PUT keeps the issue's labels and status:

```http
PUT /Issue/1
Content-Type: application/json
x-access-token: <JWT>

{"name":"Fix keyboard focus order"}
```

The direct handler loads the row, prepares the patch below and checks policy
against the resulting keys and raw values. It validates the merged model, writes
only supplied fields and returns the updated entity.

| Input | Result |
|---|---|
| Omitted field | Unchanged |
| Supplied scalar | Validated replacement |
| Supplied list/dict | Whole-field replacement; `[]`/`{}` clears if valid |
| Null | Accepted only where model/update path supports it |
| Alias conflict / unstable normalization | 400 before policy, including for admins |
| `$id`, `$schema`, `id`, protected fields | Removed before direct-update policy |
| Unknown key | Visible to policy; no extra write grant |
| Empty effective patch | Policy still runs; allowed update is a no-op |

Only direct PUT supplies [AccessContext.patch](../packages/n3tx-core/docs/authorization.md#accesscontext)
automatically. Other paths through `Model.update` share merged validation.
Derived changes to omitted fields do not persist. Concurrent writes to the same
field are [last-write-wins](../packages/n3tx-core/docs/storage.md#update-boundary-contract).

## Delete Resource

An authorized `DELETE /issues/1` removes the row and returns 200 with
`{"message":"Deleted successfully"}`. Further reads and deletes return 404.
Labels survive. Handle dependent rows and file bytes separately.

## Nested Resource Endpoints

List labels at `/labels` or `/Label/_`. Edit label 2 at `/labels/2`; change
its association by sending `{"labels":[2]}` to `PUT /issues/1`. Local lists
have no nested CRUD routes. Registered link models have their own collections.

[Full curl workflow](GETTING_STARTED.md#test-your-api) ·
[Client types](API_DATA_MODELS.md#typescript-interface)

## Changelog

- 2026-12-23: Clarify anonymous collection access.
