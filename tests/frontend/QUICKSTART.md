# Frontend test quickstart

From N3TX `tests/frontend/`, use a [prepared environment](README.md#prerequisites-and-commands).

```text
What needs to work?
  ├─ schema → component in jsdom → Vitest (mocked network)
  └─ page → live local app → disposable SQLite → Playwright
```

Start with one mocked schema test or run the full Vitest suite:

```bash
npm test -- tests/integration/schema-bootstrap.test.js
npm test
```

For browser coverage, run the core Playwright suite:

```bash
npm run test:e2e
```

The [worker fixture](README.md#browser-isolation) starts and removes a server
and temporary database per worker. Keep it isolated from live data.
