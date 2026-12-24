# n3tx-ui

Use `n3tx-ui` to render Python models as Web Components. The package reads
schemas and entity values through `n3tx-core`.

## Start here

1. [Install core and UI](../../README.md#installation). In the
   [application](../../docs/GETTING_STARTED.md), `import n3tx_ui` before
   declaring models so Python registers the mixin and schema stage in time.
2. Pass the app's static directory to `create_app(static_dir=...)`. The browser
   resolves UI and core imports under one URL root. For tooling,
   `n3tx_ui.get_static_dir()` returns the UI asset directory.
3. In the [page shell](../../docs/frontend/ARCHITECTURE.md), initialize
   permissions and import the modules that register your tags.

```text
Python: import n3tx_ui
  ├─ register mixin → eligible models gain HTML routes
  └─ register schema stage → publish model UI hints
                                           │
Browser: NTT reads schema ←────────────────┘
  └─ renderer hint selects a tag → matching module must register it
```

## Reference map

| Topic | Guide |
|---|---|
| Tags, attributes, navigation and shell composition | [Frontend components](../../docs/frontend/COMPONENTS.md) |
| Component hierarchy, lifecycle, safe renderer extension | [Components](docs/components.md) |
| Runtime-schema forms, reading values, validation | [Formidable](docs/formidable.md) |
| Field rendering and custom widgets | [Widgets](docs/widgets.md) |
| Theme setup, tokens, shadow styles | [Styling](docs/styling.md) |
| Python capability, schema hints, HTML view routes | [ViewableMixin](docs/viewable-mixin.md) |
| Unit and browser checks | [Frontend tests](../../tests/frontend/README.md) |

Enforce access and validation on the backend. Review the
[HTML input requirements](docs/formidable.md#custom-form-path) before displaying user data.
