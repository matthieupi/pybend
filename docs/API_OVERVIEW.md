# N3TX API Overview

Start with a registered class name. In the [tutorial](GETTING_STARTED.md),
`GET /Issue` describes fields and actions; `/openapi.json` lists the routes.
The examples below use direct HTTP with DEBUG off.

## Routing Modes

| Mode | Path |
|---|---|
| `direct` | HTTP -> policy/model call -> storage |
| `actor` | HTTP -> NetworkAPI -> TX -> Matrix -> ActorModel |

The factory defaults to `direct`. For TX correlation, caller forwarding and
stream errors see [actor adapters](../packages/n3tx-actors/docs/network-adapters.md).

## General API Conventions

### Base URL and request format

Set `N3TX_API_URL` before import (default `http://localhost:5000`) to the public
origin/prefix. It controls advertised identities; the ASGI server sets its own
bind address. Send JSON with `Content-Type: application/json`.

### Authentication

Send the [login JWT](AUTHORIZATION.md#authentication-jwt) in `x-access-token`.
Verify the claims before debugging a policy denial:

```sh
curl -i http://localhost:5000/auth/me -H "x-access-token: $TOKEN"
```

Expect `{user_id, email, role}` or 401. A missing token leaves other handlers
with anonymous identity; an invalid or expired token returns 401.

### Response format

| Operation | Shape |
|---|---|
| Schema | JSON Schema with N3TX extensions |
| Create/read/update | Fields plus top-level `$schema` and `$id` |
| List without limit | Entity array |
| List with limit | `{data: [...], meta: {total, limit, offset, has_more}}` |
| Delete | `{"message":"Deleted successfully"}` |
| Action | Declared method result |
| Stream | `text/event-stream` |

GET enriches local children; create/update validation can omit nested identity
metadata. See [CRUD](API_CRUD_ENDPOINTS.md).

### Entity URLs

```text
GET /issues/1 → entity (URL suffixes shown)
                 ├─ $id → /Issue/1
                 ├─ $schema → /Issue
                 └─ labels[0].$id → /Label/1

GET /Issue   → schema
GET /Issue/_ → collection JSON
GET /Issue/@ → optional HTML shell
```

## Foreign Keys & Relationships

For `list[T]`, send saved local IDs and expect hydrated children. For `Ref[T]`,
send an absolute HTTP(S) URL. Check the
[effective annotation](MODELS.md#scalar-annotation-rewriting) for scalar fields.

## Data Types

Use JSON arrays and objects for lists and dictionaries, timestamp strings for
datetimes, and declared values for Enum/Literal. Check null handling by operation:
[action arguments](API_CUSTOM_ENDPOINTS.md#request-format) differ from CRUD fields.

## Error Handling

Errors normally use `{"detail": ...}`; detail may be text or a validation list.
Unhandled failures need not return JSON. Check HTTP status first.

### Status codes

| Status | Typical use |
|---|---|
| 200 | Read/list/update/delete, actions, login/register |
| 201 | CRUD create |
| 400 | Missing action argument, rejected update shape, default MethodError |
| 401 | Invalid token/login |
| 403 | Access denied |
| 404 | Missing resource |
| 409 | Duplicate registration or explicit conflict |
| 422 | Request/model validation or argument conversion |
| 500 | Unhandled failure |

Direct PUT forwards Pydantic error details; raw exception objects in validator
context can cause JSON serialization to fail with 500. Use JSON-safe
`PydanticCustomError` context as in the tutorial. List denial may instead produce
an empty result: [SQL pushdown](AUTHORIZATION.md#sql-pushdown).

## OpenAPI / Swagger Documentation

`/ClassName` and `/openapi.json` are public discovery endpoints.
`/docs` and `/redoc` require global DEBUG. Keep DEBUG false on exposed services;
[registration behavior](AUTHORIZATION.md#authentication-jwt) changes with it.

## Optional File API (`n3tx-files`)

| Route | Format |
|---|---|
| `POST /files/upload` | Multipart `upload` and `scope`; parent update |
| `POST /files/for_scope` | JSON `scope`, optional `limit`, `offset`; parent read |
| `GET /files/{id}/download`, `/File/{id}/download` | Parent-authorized bytes |

`scope` is the saved parent's canonical `$id`. No global listing or generic
creation is permitted. Server filesystem paths are not an HTTP capability.

[File guide](../packages/n3tx-files/docs/file.md): ranges, materialization,
authorization and byte lifecycle.

## CORS

Check actual response headers. The factory accepts `cors_origins` but leaves
the backend wildcard in place. [Set origins directly](../packages/n3tx-core/docs/app-bootstrap.md#raw-primitives).

## Rate Limiting and Versioning

Set request limits at ingress or in the app. Check existing clients against
the deployed routes and schemas before [release](OPERATIONS.md#release-verification).

## Changelog

- 2026-12-13: Specify the scoped File upload, list and download contracts.
