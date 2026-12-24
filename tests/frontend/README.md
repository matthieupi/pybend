# Frontend test harness

Choose Vitest for component and message behavior under mocks. Use Playwright
for browser navigation, computed styles and writes against a disposable app.

## Prerequisites and commands

Run npm commands in N3TX `tests/frontend/`. In an approved environment,
install the locked dependencies with `npm ci`. Browser suites also require
`npx playwright install chromium`, Chromium system libraries and the example
app's Python dependencies in the [selected interpreter](#browser-isolation).

| Command | Scope |
|---|---|
| `npm test` | Vitest unit and mocked integration suites |
| `npm run test:watch` | Vitest watch mode |
| `npm run test:integration` | Mocked integration tests only |
| `npm run test:coverage` | Coverage; may require the matching Vitest coverage provider |
| `npm run test:e2e` or `npm run test:e2e:parallel` | Parallel core suite with isolated workers |
| `npm run test:e2e:serial` | One worker with a shared core server |
| `npm run test:e2e:fast` | Parallel read-only/default UI smoke selection |
| `npm run test:e2e:veille` | Veille app-specific browser lane |
| `npm run test:all` | Unit tests, then parallel core browser suite |

Target the files affected by a change:

```bash
npm test -- tests/integration/schema-bootstrap.test.js
npm test -- tests/components/ntx-item.test.js tests/generators/form.test.js
npm test -- tests/utils/theme.test.js tests/components/ntx-theme-button.test.js
npm run test:e2e:serial -- tests/e2e/route-grammar-smoke.spec.js
```

From the repository root, `python3 scripts/test-frontend.py --help` lists the
aggregate runner's unit, core, Grants, Veille and performance lanes.

## Unit/integration architecture

[`vitest.config.js`](vitest.config.js) resolves imports such as `../../core/NTT.js`
to package sources. [`tests/setup.js`](tests/setup.js) mocks fetch, storage,
WebSocket and ResizeObserver in jsdom and detects unhandled rejections.

| Test area | Best use |
|---|---|
| `tests/core/` | Actor routing, NTT identity, Router grammar, Component primitives |
| `tests/components/` | Registered-element DOM, method input, edit/display behavior |
| `tests/generators/` | Schema normalization, field rendering, form reading/validation |
| `tests/widgets/` | Widget selection and serialized output |
| `tests/transport/` | HTTP/Socket/adapter behavior under mocks |
| `tests/integration/` | Schema/entity/component interactions and message flows |
| `tests/utils/` | Permissions presentation, themes and helpers |

Instantiate real elements for private-field methods. Flush microtasks and
animation frames with the suite helpers, then remove elements, release
subscriptions and reset singletons.

## Browser isolation

| Lane | Server/data ownership |
|---|---|
| Parallel/default | [Fixture](tests/e2e/fixtures/parallel.js) starts one app/temp SQLite DB per `parallelIndex`, ports 5100+; stops/removes them at teardown |
| Serial | [Launcher](tests/e2e/start-e2e-app.js) seeds one shared temp DB/server on port 5000; marker/PID files support global teardown |
| Fast | Same shared server, smoke selection parallelized across files |
| Grants / Veille / performance | App-specific configurations; Veille launcher sets `N3TX_CHAT_LLM=test` |

```text
Default parallel fixture                 Shared launcher
worker 0 → :5100 → temp DB A             serial: one worker ─┐
worker 1 → :5101 → temp DB B             fast: many files ───┴→ :5000 → one DB
          per worker, not per test                      per shared run
```

For parallel specs in `tests/e2e/`, import the fixture so each worker uses
its assigned server:

```javascript
import { test, expect } from './fixtures/parallel.js';
```

`N3TX_E2E_PARALLEL_WORKERS` defaults to 2. Each worker uses
`N3TX_E2E_PARALLEL_BASE_PORT` (default 5100) plus `parallelIndex`.
In shared suites `N3TX_E2E_REUSE_SERVER=1` reuses existing data. Leave it
unset for mutation checks. Never target live storage or paid providers.

[`paths.js`](tests/e2e/paths.js) derives the repo root (`N3TX_REPO_ROOT` overrides).
The launcher selects the first available Python: `$VIRTUAL_ENV/bin/python`,
repo `.venv-e2e/bin/python`, repo `.venv/bin/python`, then `python3`.
It adds package source trees to `PYTHONPATH`.

## Readiness, artifacts and limits

Open the app with [`gotoApp` or `reloadApp`](tests/e2e/fixtures/ui.js).
Wait for the view with `waitForTopbar`, `waitForProductList` or `waitForRouterItem`,
then wait for the shadow content or stream event under test.

Playwright writes failure screenshots/video and first-retry traces under
`test-results/`; Vitest may write cache/coverage. Aggregate/performance lanes have
additional configured output paths. Record the command, result and any blocked
checks. Verify backend policy and each enabled transport through its real entrypoint.
