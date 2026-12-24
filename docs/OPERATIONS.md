# Operations

Before starting an app against existing data, set the public URL and JWT secret,
turn off DEBUG and choose a [migration mode](#migrations). Registration runs
during [app construction](../packages/n3tx-core/docs/app-bootstrap.md), before
the listener accepts requests.

## Configuration

Set environment values before importing N3TX or declaring models. Keep secrets
outside Git, static directories, images and public discovery metadata.

| Variable | Default | Operational meaning |
|---|---|---|
| `N3TX_API_URL` | `http://localhost:5000` (port override applies) | Public canonical schema/entity URL; set explicitly behind a proxy |
| `N3TX_HOST`, `N3TX_PORT` | `0.0.0.0`, `5000` | Framework address configuration; separately configure your ASGI listener |
| `N3TX_SQLITE_DB` | `n3tx.db` | Database path when bootstrap does not supply storage |
| `N3TX_JWT_SECRET` | Development secret | Replace with a strong deployment secret |
| `N3TX_JWT_EXPIRY_HOURS` | `24` | Auth configuration; factory defaults to 24 unless explicitly passed |
| `N3TX_DEBUG` | `false` | `true` or `1` enables DEBUG, grants admin on registration and exposes more error detail |
| `N3TX_LOG_LEVEL` | WARNING, DEBUG when debug enabled | Framework logger verbosity |
| `N3TX_SSR` | `off` | `schema`, `bundle` or `full` optimize delivery; bundle modes require esbuild |
| `N3TX_SERVICE_NAME` | `api` | Distributed service identity |
| `N3TX_SERVICE_TOKEN` | Empty | Trusted service credential; do not expose to browsers |
| `N3TX_REMOTES` | `{}` | JSON remote-service configuration; review trust and network destinations |

```text
Client → https://example.org/api/Issue/1 → proxy → ASGI listener
         └─ advertised $id                         └─ e.g. 127.0.0.1:5000
            N3TX_API_URL + /Issue/1                   set by server options
```

Restart after changing configuration. For example, changing `PORT` with
`config.configure()` leaves `API_URL` unchanged. Check advertised URLs at
`/_meta` and compare them with the public proxy path. See
[bootstrap configuration](../packages/n3tx-core/docs/app-bootstrap.md#config-module).

## Before exposing HTTP

| Concern | Required setup/check |
|---|---|
| Ingress | TLS, proxy routing, canonical URLs and discovery |
| Identity/policy | Registration/User CRUD restrictions and allowed/denied requests for every enabled transport; [enforcement limits](AUTHORIZATION.md) |
| CORS | Check actual headers; [factory forwarding gap](../packages/n3tx-core/docs/app-bootstrap.md#raw-primitives) |
| Exposure | Public schema metadata and static-file collisions; keep secrets, databases and private uploads outside static roots |
| Limits | Ingress request sizes/timeouts, authentication throttling and agent budgets are application-owned |

## Migrations

1. Compare the model with existing columns. Default registration can drop
   surplus columns. To refuse drift, pass a
   [SQLiteStorage instance with `auto_migrate=False`](../packages/n3tx-core/docs/storage.md#non-migrating-model-registration).
   It can still create missing tables and write data.
2. Restore a consistent backup in isolation. Rehearse the intended registration
   and migration order there. Verify records, links and permissions.
3. After rollout approval, coordinate writers and use a single migration path
   before starting workers. Check the release against the table below.
4. Keep the compatible previous release and a tested restore procedure.
   A migration `down()` cannot reconstruct dropped values.

## Persistence and recovery

- Use a durable, writable volume with restricted access and monitor free space.
- Account for [SQLite concurrency and failed-write cleanup limits](../packages/n3tx-core/docs/storage.md#sqlitestorage-internals).
- Use a SQLite-consistent backup mechanism or stop writers before copying the
  database and required journal state. A casual live copy of only the main file
  is not a verified backup.
- Restore into isolation and check integrity, representative records, relationships,
  auth and a real process restart. Record recovery time and data-loss expectations.
- Keep backups and request logs free of avoidable tokens, passwords and private
  payloads. Protect them according to the data they actually contain.

## Release verification

| Check | Required evidence |
|---|---|
| Schema and CRUD | Correct canonical identities, validation and persisted values |
| Authorization | Allowed and denied requests, including private lists and actions |
| Relationships | Saved local children, replacements, unresolved targets and URL refs |
| Browser | Login, generated forms/actions, collection/member rendering and console errors |
| Restart | Existing data readable after stopping and restarting the process |
| Recovery | Restored backup works with the intended application release |
| Optional transports | Separate actor/WebSocket/tool caller and policy checks |

Record which checks ran. Exercise browser rendering, restart, concurrent writes
and remote resolution separately from in-process HTTP checks.
