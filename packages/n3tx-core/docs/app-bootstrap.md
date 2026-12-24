# App Bootstrap

Use `create_app` for a list of models, `N3TXApp` for per-model storage or
multiple asset directories, and `FastAPIBackend` for manual route and CORS
setup. Start the returned ASGI app with a separate listener.

## Architecture

```text
Environment → capability imports → model declarations
  ├─ create_app(models=...) → configure builder internally
  └─ N3TXApp(...).model(...) → configure builder explicitly

Both paths → build()
              ├─ prepare explicit models, capability dependencies and links
              ├─ clear registry → apply each registration (table writes)
              ├─ run selected provisioners (possible record writes)
              ├─ FastAPIBackend → direct routes OR actor routes
              └─ discovery → static mounts → return ASGI app

ASGI server → bind listener → serve requests
```

## Interface

### Construction versus routing

Both factory and builder default to `routing='direct'`. To dispatch HTTP through
Matrix, select `routing='actor'` and use actor-capable models. Raw construction
requires wiring the chosen routes yourself.

### create_app

From `n3tx_core.app`:

```python
create_app(models=None, storage=None, routing='direct', ws=False,
           static_dir=None, jwt_secret=None, jwt_expiry_hours=24,
           cors_origins=None, debug=None, ssr=None, app_agent=None,
           app_meta=None, remotes=None, service_name=None, service_token=None,
           name='N3TX', version='1.0.0', description='', **kwargs)
```

| Option | Contract |
|---|---|
| `models` | Explicit storable classes, including related children |
| `storage` | AbstractStorage instance, `sqlite:///path`, or None for config.SQLITE_DB_FILE; other URI schemes rejected |
| `routing`, `ws` | Direct or actor; WebSocket bridge only in actor mode |
| `static_dir` | Application asset directory |
| `jwt_secret` | Explicit secret or config.JWT_SECRET |
| `jwt_expiry_hours` | Defaults to 24 even if config differs |
| `cors_origins` | Accepted but currently not forwarded to backend |
| `debug` | None reads config; True sets global DEBUG; False does not reset it |
| `ssr` | Modes below |
| `app_agent` | Startup assistant provisioning |
| `app_meta` | Public discovery metadata |
| `remotes`, `service_name`, `service_token` | Explicit process configuration overrides |
| `name`, `version`, `description` | Public discovery values; `BaseBackend` resets the OpenAPI title, version and description to backend defaults |

For `labels: list[Label]`, register `Label` alongside its parent. No link model
is required; `join_models` raises `TypeError`. See the
[complete tutorial](../../../docs/GETTING_STARTED.md).

### N3TXApp

The constructor takes the factory's storage/routing/auth/configuration options,
excluding models, static_dir and application identity. Chain:

| Method | Result |
|---|---|
| `model(model_class, storage=None)` | Builder; optional per-model storage |
| `static(directory)` | Builder; append app asset directory |
| `build(name='N3TX', version='1.0.0', description='')` | FastAPI app |

`build()` clears the model registry and applies registrations in sequence.
It can [change existing tables](storage.md#migrations). Routers, caches,
actor roots and package registries can outlive a build. Isolate multiple apps
in separate processes or reset shared state in tests.

### Raw Primitives

Factory and builder accept `cors_origins` but do not forward it. Their backend
allows `*` without credentials. Passing an explicit list without `*` directly
to `FastAPIBackend` enables credentials for those origins:

```python
from n3tx_core import config
from n3tx_core.authorize import configure
from n3tx_core.storage.sqlite_storage import SQLiteStorage
from n3tx_core.utils.registrar import register_model, registered_models
from n3tx_core.api.backend import FastAPIBackend

# With the tutorial classes, replace the create_app call in a fresh process.
configure(jwt_secret=config.JWT_SECRET, jwt_expiry_hours=24)
storage = SQLiteStorage('app.db')
for model in (User, Label, Issue):
    register_model(model, storage=storage)
backend = FastAPIBackend(name='Issues', version='1.0.0', description='',
                         cors_origins=['https://issues.example'])
backend.register_routes(registered_models)
app = backend.get_app()
```

Raw construction does not automatically add factory discovery, actors, history,
assistant provisioning or relationship-helper preparation. CORS is not authorization.

### Config Module

Set environment before imports. `config.configure(**kwargs)` uppercases known
keys and rejects unknown keys; derived values do not all recompute (port does not
update API_URL). `N3TX_BACKEND` does not change factory's FastAPI selection.
[Environment table](../../../docs/OPERATIONS.md#configuration).

### SSR Modes

| Value | Behavior |
|---|---|
| `off` | Static HTML |
| `schema` | Schema injection/preloading |
| `bundle` | JS bundling |
| `full` | Schema injection and bundling |

`None` reads `config.SSR`; `True` selects `schema`, `False` selects `off`.
Check that esbuild is available for `bundle` and `full`. These modes optimize
the HTML and JavaScript delivered to the browser.

### Discovery Endpoints

Factory mounts `/_meta` and `/.well-known/agent.json`, using config.API_URL for
public base/model/login URLs. Keep app_meta and descriptions free of secrets.

### Capability dependencies

`build()` consults the existing `register_mixin` declarations and the bases
of explicitly selected models. It calls each declaring class's static
`__bootstrap__(models, options)` once. The hook receives the explicit model
classes and a build-local dictionary of explicit options. It consumes its
own options with `pop` and returns `(required_models, provisioner_or_none)`.
Return `(), None` when inactive. Unclaimed options stop the build before
registration. A provisioner receives `registered_models` after registration.

Only explicitly composed hosts select `NoteMixin`:

```python
class NoteMixin:
    @staticmethod
    def __bootstrap__(models, options):
        return (Note,), None
```

Automatic dependencies use the builder's storage and are added once per
table. An explicit registration takes precedence, including its storage.

### TTX Infrastructure and App Assistant Provisioning

Import `n3tx_agents` before declaring models or configuring `app_agent`.
Its registered `AgentMixin` selects `n3tx_threads.TTX` when a selected model
has a truthy `__agent__` or `__thread_roots__`, or when `app_agent` is
supplied (including `{}`). `NoteMixin` hosts select `Note` independently.
Imports alone leave storage inactive.

> [!IMPORTANT]
>
> `create_app(app_agent={})` no longer selects history without first importing
> `n3tx_agents`. If the capability is missing, both the builder and factory
> raise `RuntimeError` before registration rather than skipping provisioning.
> For history alone, register `TTX` explicitly and omit `app_agent`.

Register `Thread` and `Message` explicitly for User DMs. Register `TTX` or
`Note` explicitly to override storage. Automatic selection skips an existing
registration for the same table; reserve `ttx` and `notes` accordingly.

A nonempty `app_agent` configuration can write or overwrite records at startup;
review [provisioning rules](../../../docs/AGENTS.md#app_agent-startup-configuration).
Storage selection grants no execution permission. Check the
[direct action bridge](../../../docs/API_CUSTOM_ENDPOINTS.md#explicit-interaction-storage)
and [capture policy](../../n3tx-agents/docs/ttx-history.md) separately.

### Actor and remote setup

Actor mode registers finalized actor classes with Matrix and adds NetworkAPI with
its auth interceptor. `ws=True` adds the WebSocket bridge/lifecycle push.
Configured remotes add RemoteMatrix and inject a reference resolver into compatible
storage. [Remote trust and transport contracts](../../n3tx-actors/docs/network-adapters.md).

### Static File Resolution

```text
GET → first matching route
       ├─ API handler
       ├─ explicit app file route
       ├─ selected HTML page or index handler
       └─ framework catch-all → agents* → UI* → core → 404
                                * if importable; stop at first file match
```

Keep secrets, private uploads and symlinks to private files outside these roots.
App files are enumerated at build time; restart to expose a new file.

In the framework catch-all, Starlette containment checks apply per mount.
Escaping symlinks are skipped, allowing later mounts to serve; contained
symlinks work. GET/HEAD, MIME,
conditional responses and non-missing errors retain native handling. Root maps
to `index.html`; directory indexes are disabled.
Static package discovery can occur too late to inject model mixins.

### Generated Route Grammar

[CRUD grammar](../../../docs/API_CRUD_ENDPOINTS.md). Optional model hooks:
`register_view_routes(router, tag=...)` for HTML shells and
`register_extra_routes(router, tag=...)` for package wire formats.

<!-- Changelog
- 2026-12-23: Explain independent Note and execution storage selection.
- 2026-12-24: Document capability-owned dependencies and provisioning. -->
