# Frontend contributor orientation

To build a page, connect the [tutorial app](docs/GETTING_STARTED.md) to the
[browser shell](docs/frontend/ARCHITECTURE.md). To change the framework,
trace the model schema through the browser layer you need:

```text
Server                                      Browser
Issue model ── schema ────────────────────→ NTT class → fields and actions
     │                                           │
     ├── authorized reads ────────────────→ entities → cards and editors
     │                                                     │
     └── policy + validation ←── HTTP or WS ←── Matrix ←───┘ save/action
```

## Boundaries

| Change | Guide | Source under `packages/` |
|---|---|---|
| Model hints and HTML routes | [ViewableMixin](packages/n3tx-ui/docs/viewable-mixin.md) | `n3tx-ui/src/n3tx_ui/mixin.py` |
| Entity cache and subscriptions | [Browser actors](docs/frontend/ACTORS.md) | `n3tx-core/src/n3tx_core/static/core/NTT.js` |
| Requests and replies | [TX protocol](docs/frontend/MESSAGE_PROTOCOL.md), [transport](docs/frontend/TRANSPORT.md) | Core `static/core/Matrix.js`, `static/core/transport/` |
| Tags and navigation | [Component catalog](docs/frontend/COMPONENTS.md) | `n3tx-ui/src/n3tx_ui/static/components/`, core `static/core/Router.js` |
| Cards, lists and paging | [Renderer lifecycle](packages/n3tx-ui/docs/components.md) | Core `Component.js`, UI `NTTElement.js`, `ListElement.js` |
| Editors and field types | [Formidable](packages/n3tx-ui/docs/formidable.md), [widgets](packages/n3tx-ui/docs/widgets.md) | UI `static/generators/`, `static/widgets/` |
| Themes and shadow CSS | [Styling](packages/n3tx-ui/docs/styling.md) | UI `static/*.css`, core `static/utils/theme.js` |

## Invariants

- Derive fields, methods and controls from runtime schemas. Enforce permissions
  and validate writes on the server.
- Keep visual imports out of core. Put app renderers and CSS in the app's
  static directory and register each tag in the shell.
- Reuse NTT subscriptions and method dispatch. Preserve live editors and streams
  across renders, call superclass cleanup and insert record text with `textContent`.

## Verification

Use the [frontend harness](tests/frontend/README.md) for jsdom contracts and
browser interactions. Check authorization through the enabled backend route.
