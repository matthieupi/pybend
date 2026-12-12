# Frontend guide

Add profile navigation and theme support to the [tutorial](../GETTING_STARTED.md).
The browser reads the `Issue` schema, loads a page of records and binds each
card to an NTT entity.

## 1. Bootstrap through the native app

Use the tutorial's `create_app` settings (`static_dir` pointing to `static/`,
`ssr='off'`) and login routes. Save this local demo as `static/index.html`.
Use **trusted input** throughout the demo: [generated forms interpolate HTML](../../packages/n3tx-ui/docs/formidable.md#custom-form-path).

```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Issues</title>
  <link rel="stylesheet" href="/theme-base.css">
  <link rel="stylesheet" href="/dark-theme.css">
  <link rel="stylesheet" href="/light-theme.css">
  <script>window.NTX_THEME_CONFIG = {themes: ['dark', 'light']};</script>
  <script type="module">
    import '/utils/theme.js';
    import { permissions } from '/utils/Permissions.js';
    await permissions.init();
    await import('/core/NTT.js');
    await import('/components/ntx-item.js');
    await import('/components/ntx-list.js');
    await import('/components/ntx-router.js');
    await import('/components/ntx-topbar.js');
    await import('/components/ntx-profile.js');
  </script>
</head>
<body>
  <ntx-topbar brand="Issues"></ntx-topbar>
  <main>
    <ntx-router name="main">
      <ntx-list model="Issue" allow-create></ntx-list>
    </ntx-router>
  </main>
</body>
</html>
```

Log in at `/login.html`, then open `/index.html`. Import each additional
renderer in the shell, including tags selected by schema hints.

```text
index.html
  ├─ CSS + theme config → theme.js applies the palette
  └─ await permissions.init()
       │ user or null (no token, rejected or failed lookup)
       ↓
     import NTT.js → initialize Matrix
       ↓
     import tag modules → upgrade matching elements → attach to NTT
```

### One URL namespace, several source packages

The first matching file wins: **app → agents (if available) → UI → core**.
Serve `/core/NTT.js` and `/components/ntx-list.js` from that shared root so
relative imports resolve. An app `config.js` replaces the entire framework
file. Set [transport origins](TRANSPORT.md#configuration) before loading NTT.

## 2. Schema and data are separate readiness states

```text
First attachment, empty cache
  GET /Issue → register $defs → build DynamicClass
    ↓
  CLASS READY: schema, possibly zero records → replay attachments
    ├─ list model="Issue" → definedCallback()
    │    └─ GET /Issue/_ (default limit 20, depth 1)
    │         └─ upsert entities and notify lists
    └─ card ref="Issue/1"
         ├─ cached → use existing entity
         └─ missing → queue attachment; start or join GET /Issue/1

  ENTITY READY (either card path)
    └─ DESCRIBE {proto,data} → assign value → patch or render
```

Use `definedCallback()` for `properties`, `methods`, `ui` and `access`.
Wait for the entity before reading field values.

`$schema` identifies the model; `$id` identifies the record. The default list
shows cached addresses. For two filters on `Issue`, give each list a
[`query`](../../packages/n3tx-ui/docs/components.md#independent-native-list-queries).
They share [entity values](ACTORS.md) and track membership and pages independently.

## 3. Choose an extension point

| Need | Use | Reference |
|---|---|---|
| Change field order, groups, renderer hints | Model `__ui__` / field `json_schema_extra` | [ViewableMixin](../../packages/n3tx-ui/docs/viewable-mixin.md) |
| Change one item's appearance, retain editing | Extend `NTTItem` | [Custom renderer](../../packages/n3tx-ui/docs/components.md#custom-item-renderer) |
| Own an entity's full DOM | Extend `NTTElement` | [Lifecycle](../../packages/n3tx-ui/docs/components.md#lifecycle) |
| Change collection presentation | Extend `NTTList`, or implement `ListElement.render()` | [Collections](../../packages/n3tx-ui/docs/components.md#collections) |
| Assemble an editor from the runtime schema | `Formidable` | [Forms](../../packages/n3tx-ui/docs/formidable.md) |
| Change one field type's presentation | Register a widget | [Widgets](../../packages/n3tx-ui/docs/widgets.md) |
| Change palette, layout, shadow CSS | Theme tokens / `styles` getter | [Styling](../../packages/n3tx-ui/docs/styling.md) |
| Navigate between views | `ntx-router` and schema renderer hints | [Routes](COMPONENTS.md#routing) |

## 4. Security and lifecycle limits

Apply [authorization](../AUTHORIZATION.md) and validation on every backend
entrypoint. Browser permissions and `ui.display` control presentation.
Wait for a [write reply](MESSAGE_PROTOCOL.md#writes-and-responses) before showing success.

### Preloading

NTT consumes inline `application/json` scripts once. Key schema by class
and data by `__tablename__`. Preloading can still result in a network read:

```text
data-ntx-schema="Issue" → NTT.SCHEMA
  1. Register classes and replay queued attachments
       └─ a list can request GET /Issue/_ now
  2. Consume data-ntx-data="issues" if present
       └─ pass inline records to Issue.READ
```

Keep private data out of shared cached HTML. Build component structure in
[`prerender()`](../../packages/n3tx-ui/docs/components.md#lifecycle).

## Troubleshooting

| Symptom | Inspect first |
|---|---|
| Unknown/empty element | Module import, HTTP status and `customElements.get(tag)` |
| Schema succeeds, list empty | `/Issue/_` response, auth state, registration/storage, pagination |
| Wrong origin in requests | Backend schema `$id`, browser `config.API_URL` |
| Custom view fails after direct navigation | `/components/{tag}.js` exists and dependencies are imported |
| Custom renderer stops updating | Inherited `update()` patch policy versus new DOM structure |
| Widget loses its handler | Formidable HTML serialization; use native inputs or custom elements |

The numbered proposals and [packaging plan](PACKAGE_ARCHITECTURE.md) preserve design history.
