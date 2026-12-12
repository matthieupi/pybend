# Components and navigation

In the [app shell](ARCHITECTURE.md#1-bootstrap-through-the-native-app), import
`/components/<tag>.js` for each element the page or router mounts. Use `model`
for a collection and `ref` for a record.

## Component catalog

| Tag / module under `/components/` | Purpose | Main inputs |
|---|---|---|
| `ntx-item.js` | Entity display/edit, validation, methods, delete | `ref="Issue/1"`, `display` |
| `ntx-list.js` | Paginated grid and create modal | `model`, `allow-create`, `headless`, `item-tag`, `item-display`, `router`; optional `query` property or JSON attribute |
| `ntx-table.js` | Sortable table, inline create | `model`, `allow-create`, `router` |
| `ntx-row.js` | Table row with inline editing | Entity ref; normally created by table |
| `ntx-user.js` | User avatar/summary, default larger views | Entity ref |
| `ntx-method.js` | Schema-declared method form/action | `model`, `uuid`, `method`, `layout`, `label` |
| `ntx-stream.js` | Streaming method consumer | Method inputs plus `show-output` |
| `ntx-router.js` | Mounts route views, preserves home slot | `name`, `no-hash` disables URL sync |
| `ntx-sidebar.js` | Model navigation and route templates | `router`, `brand`, `subtitle`, `brand-logo` |
| `ntx-topbar.js` | Auth-aware header and user menu | `brand`, slotted navigation |
| `ntx-profile.js` | Profile view | Import when exposing topbar profile route |
| `ntx-theme-button.js` | Configured theme cycling | Explicit placement in shell slots |
| `ntx-icon.js` | Registered SVG, image, emoji or text icon | `value`, `label`, `title`, `decorative` |
| `ntx-modal.js` | Modal overlay | [Modal API](#modal-api) |
| `ntx-ref-picker.js` | Reference selection/creation | Used by field rendering |
| `ntx-list-field.js` | Array field display/edit | Used by Formidable |

See [n3tx-agents](../../packages/n3tx-agents/README.md) for agent tags.

## Entity and collection usage

```html
<!-- With matching module imports and a registered Issue model. -->
<ntx-list model="Issue" allow-create item-display="sm"></ntx-list>
<ntx-item ref="Issue/1" display="lg"></ntx-item>
<ntx-table model="Issue" allow-create></ntx-table>
```

`allow-create` shows the create control when permissions allow. Set `item-display`
to force a [card size](../../packages/n3tx-ui/docs/components.md#adaptive-display-and-styles)
or use a [child template](../../packages/n3tx-ui/docs/components.md#collections)
for custom markup. Give each filtered list its own
[`query`](../../packages/n3tx-ui/docs/components.md#independent-native-list-queries).

## Method controls

Mount the control once its caller is available:

```text
Issue class loaded → schema.methods[method]
  ├─ class method ──────────────────────→ Issue.call(...)
  └─ instance method → wait for Issue/1 → entity.call(...)

Instance example: dispatch resolve with {resolution}
  ├─ immediately → status: 'sent'
  └─ later       → Issue/1 receives _response_ or ERROR
```

For example, the tutorial's `resolve` asks for a `resolution`:

```html
<ntx-method model="Issue" uuid="1" method="resolve" label="Resolve"></ntx-method>
```

| Attribute | Meaning |
|---|---|
| `method` | Method name from `schema.methods` |
| `uuid` | Member ID for instance-scoped methods |
| `layout` | `fieldset` (default), `inline`, or `button` |
| `mode` | `manual` (default) submits explicitly; `auto` invokes on input/change |
| `label`, `button-label`, `placeholder`, `widget` | Presentation overrides |
| `icon`, `count-field`, `show-label` | Compact button presentation |

`ui.attach_to` places the action after a field. Expand the disclosure to edit
optional or defaulted inputs. `callMethod()` reads and validates controls, calls
the class or entity with `meta.inbox='_response_'` and records `status:'sent'`.
Inline forms clear on dispatch. The class or entity receives the reply.
Only the entity implements [`_response_`](MESSAGE_PROTOCOL.md#writes-and-responses).
Class actions need explicit result handling to update the control or refresh the list.
[Stream controls](../../packages/n3tx-ui/docs/components.md#methods-and-streams)
require their own input handling.

## Routing

Place the home view inside `<ntx-router name="main">`. The router reuses that
slot on return and synchronizes the URL hash unless you set `no-hash`.

| Hash | Meaning |
|---|---|
| Empty hash / `#` | Home slot |
| `#Issue` | Legacy collection, `renderer.list -> ntx-list` |
| `#Issue/@` | Default collection: `renderer.page → renderer.list → ntx-list` |
| `#Issue/@table` | Named collection view |
| `#Issue/1` or `#Issue/1/@` | Default member: `renderer.detail → renderer.item → ntx-item` (`display="lg"`) |
| `#Issue/1/@detail` | Named member view |
| `#Issue/1/resolve` | Method/action view |
| `#Issue/1/@resolve` | Named view; requires a declared `renderer.resolve` |
| `#@profile` | App view, conventionally `ntx-profile` |
| `#Issue/1/Comment/2` | Nested alias; mounts `data-model="Comment" ref="Comment/2"` |

Named views use `renderer[view]`, then built-in fallbacks (`list`, `table`
for collections; `item`, `detail`, `chat` for members). Unknown names fail
resolution. `@view` takes priority over `?view=...`; other parameters become
attributes. [Direct HTML routes](../../packages/n3tx-ui/docs/viewable-mixin.md#html-view-routes)
load a separate shell.

Programmatic navigation after the router is connected:

```javascript
import { getRouter } from '/core/Router.js';
const router = getRouter('main');
router.NAVIGATE({route: 'Issue/@table', reset: true});
router.NAVIGATE('Issue/1/@');
router.BACK();
```

Pass a route string or `{route,reset}`. The router saves the previous route:

```text
          Back stack      Current
reset →   []              Issue/@table
push  →   [Issue/@table]  Issue/1/@
BACK  →   []              Issue/@table
```

## Shell composition

Sidebar children describe routes. Table dropdowns use compact lists; custom list
surfaces retain their tag with `model`, `router`, `headless`, `sidebar-dropdown`.

```html
<ntx-sidebar router="main" brand="Tracker">
  <ntx-table model="Issue" allow-create sidebar-label="Issues"></ntx-table>
  <a href="#" icon="dashboard">Home</a>
  <a href="#@profile" icon="user">Profile</a>
  <ntx-theme-button slot="footer"></ntx-theme-button>
</ntx-sidebar>
```

`sidebar-label` sets link text. Record links use `#Model/id/@`; the brand resets
navigation to home. Topbar uses `slot="nav"` for navigation
and `slot="user-menu"` for [theme controls](../../packages/n3tx-ui/docs/styling.md).
Register icons with `registerIcons({...})` from `/utils/icon-resolver.js`.
Registry SVG must be trusted; unknown tokens may display as text.

## Modal API

Import `{ NTTModal }` from `/components/ntx-modal.js`.

| Surface | Contract |
|---|---|
| `NTTModal.open({title='Modal', showFooter=true, submitLabel='Create', cancelLabel='Cancel'}={})` | Appends modal, returns instance |
| `modal.body` | Content container; append DOM nodes here |
| `onSubmit`, `onCancel` | Footer callbacks; onSubmit must explicitly close after success; onCancel runs only for footer Cancel |
| `close(reason='cancel')` | Removes modal after exit, restores scroll/focus; reasons include submit/cancel/backdrop/escape |
| `modal-close` | Listen on modal itself; non-bubbling event with `detail={reason}` after removal |
| `NTTModal.prompt(config={})` | Opens modal; Promise resolves `{reason}` on close |

```javascript
import { NTTModal } from '/components/ntx-modal.js';
const modal = NTTModal.open({title: 'Details', showFooter: false});
modal.body.textContent = 'Record details';
```

Use trusted titles and footer labels because the modal interpolates them into HTML.
Escape, backdrop and X dismiss the dialog. Provide Tab containment in the app.

## Verification references

[Router source](../../packages/n3tx-core/src/n3tx_core/static/core/Router.js),
[route parser/resolver tests](../../tests/frontend/tests/core/route-functions.test.js),
[component tests](../../tests/frontend/tests/components/),
[browser route smoke](../../tests/frontend/tests/e2e/route-grammar-smoke.spec.js).
