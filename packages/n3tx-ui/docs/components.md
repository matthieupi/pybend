# Component lifecycle and extension

Extend `NTTItem` for a custom card with the standard editor. Use `NTTElement`
when the view must keep its DOM mounted. For collections, extend `NTTList`
to keep keyed cards, paging and creation, or implement those controls on `ListElement`.

## Choose a base

```text
Component (core: HTMLElement + actor bridge + schema + shadow styles)
  +-- NTTElement (entity data, subscriptions, save)
  |     +-- NTTItem (forms, actions, adaptive display)
  |           +-- NTTRow / NTTUser / app renderers
  +-- ListElement (collection data, pagination, selection)
  |     +-- NTTList / NTTTable / app collections
  +-- NTTMethod (method inputs and invocation)
  |     +-- NTTStream (stream event handling)
  +-- NTTRouter (view mounting)
```

Import base classes from `/core/Component.js`, `/components/NTTElement.js`
and `/components/ListElement.js`. Import [registered elements](../../../docs/frontend/COMPONENTS.md)
by tag name. `Component` already applies `Actor.subclass()`.

## Lifecycle

```text
Connection → prerender() builds the shell (may run again on reconnect)

DESCRIBE → set schema and initial value → subscribe to entity
                                              └─ signals → later values

Value assignment with schema (initial or changed)
  └─ update(prev,next)
       ├─ true  → DOM already patched; keep mounted controls
       └─ false → scheduleRender() → styles ready + frame → render()

Disconnect → release listeners and subscriptions
```

| Hook | When to use it |
|---|---|
| Constructor | `super()` creates the shadow root, registers the actor, initializes data and starts stylesheet adoption |
| `connectedCallback()` | Starts `ResizeObserver` and calls `prerender()` on each connection |
| `prerender()` | Create structure once; allow calls before schema or data arrives |
| `define(proto)` → `definedCallback()` | Read the model schema; records may arrive later |
| `DESCRIBE({proto,data})` | `NTTElement` receives the entity and subscribes to its signal |
| `update(prev,next)` | On `value` assignment with schema ready, return `true` after patching the DOM or `false` to schedule rendering |
| `scheduleRender()` | Combine requests into an animation frame after pending stylesheet adoption |
| `render()` | Apply current state. Set `_rendered = true` after mounting so equivalent values can skip work. |
| `connectedMoveCallback()` | Keep subscriptions during a state-preserving DOM move |
| `disconnectedCallback()` | Release app listeners and call `super.disconnectedCallback()` to stop observers and subscriptions |

On explicit commit, `NTTElement.save()` sends `UPDATE` with the full `value`
to `ref`. Handle the [write reply](../../../docs/frontend/MESSAGE_PROTOCOL.md#writes-and-responses)
before reporting success. Use `error` for persistent text and
`onValidationError(errors)` for `{field,message,type,input}` entries.

### Full DOM control

Keep inputs, child controllers and stream output mounted by patching existing
nodes. Save as `static/components/issue-summary.js`, import it, then use
`<issue-summary ref="Issue/1"></issue-summary>` for an existing readable entity:

```javascript
import { NTTElement } from '/components/NTTElement.js';

class IssueSummary extends NTTElement {
  prerender() {
    if (this.shadowRoot.querySelector('h2')) return;
    const title = document.createElement('h2');
    title.textContent = 'Loading issue...';
    this.shadowRoot.append(title);
  }

  render() {
    this.prerender();
    this.shadowRoot.querySelector('h2').textContent =
      this.error || this.value?.name || 'Untitled issue';
    this._rendered = true;
  }
}
customElements.define('issue-summary', IssueSummary);
```

### Custom item renderer

`NTTItem.render()` replaces card markup. Return fixed HTML from a size method
and insert values in the matching post-mount hook. Here the `md`, `lg` and
`xl` views show a title and a permission-gated Edit button:

```javascript
// Application static/components/issue-card.js
import { NTTItem } from '/components/ntx-item.js';
import { permissions } from '/utils/Permissions.js';

class IssueCard extends NTTItem {
  md() {
    const edit = permissions.canAction(this.schema.access, 'update', this.value);
    return '<h2 class="issue-title"></h2>' +
      (edit ? '<button class="edit-btn">Edit</button>' : '');
  }
  md_mounted() {
    const title = this.shadowRoot.querySelector('.issue-title');
    if (title) title.textContent = this.value?.name || 'Untitled issue';
  }
  lg_mounted() { this.md_mounted(); }
  xl_mounted() { this.md_mounted(); }
  update(prev, next) {
    // Custom display markup lacks the standard data-value targets.
    return this.mode === 'edit' && super.update(prev, next);
  }
}
customElements.define('issue-card', IssueCard);
```

Import `/components/issue-card.js` in the app shell, then choose it explicitly
with `item-tag="issue-card"` or declare model renderer hints:

```python
# Inside the application's Issue model; import n3tx_ui before defining it.
__ui__ = {'renderer': {'item': 'issue-card', 'detail': 'issue-card'}}
```

The `usesCustomEditLayout` getter defaults to `false`, preserving the
Formidable editor. Override it to return `true` when supplying the complete
editor, input handling and validation. Server policy still applies to writes.

## Collections

Without a `query`, a list displays the model's shared cache:

| Surface | Behavior |
|---|---|
| `definedCallback()` | Subscribes to class UPDATE; first READ uses limit 20, offset 0 and UI population depth (default 1) |
| `loadMore()` | Legacy mode: increments offset by 20 and requests another page |
| `proto._paginationMeta` | Last paginated response metadata |
| `value` | Array of cached entity addresses |
| `createChild(addr)` | Stamps a template or resolved tag with entity reference and select target |
| `selected`, `select(addr)`, `deselect(addr)`, `toggle(addr)`, `clearSelection()` | Local Set-based selection |
| `SELECT(data,tx)` | Toggles selection, forwards NAVIGATE when `router` is set |

### Independent native list queries

For filtered views of one model, give each list a `query`. Lists share NTT
entities but store separate result IDs and page metadata. Set the property
before connecting or supply JSON:

```html
<ntx-list
  model="Issue"
  query='{"where":{"status":"open"},"limit":20}'>
</ntx-list>
```

Equivalent assignment: `list.query = {where: {status: 'open'}, limit: 20}`.
The latest assignment wins. The getter returns a clone; setting the property
leaves the HTML attribute unchanged.

Example after two accepted pages (URLs abbreviated to IDs):

```text
Query A: open issues     [1, 4] + meta A ─┐
                                          ├─ both observe Issue/4
Query B: newest issues   [4, 7] + meta B ─┘

Issue.instances → "1", "4", "7" and any other cached records
  └─ list without query → all cached addresses

A.loadMore() → upsert rows in shared cache → extend A's page only
```

| Only accepted query keys | Contract/default |
|---|---|
| `where` | Native field conditions and logical groups such as `$or`; default `{}` |
| `order_asc`, `order_desc` | Optional nonempty field name; mutually exclusive |
| `limit` | Integer 1–100; default 20 |
| `depth` | Integer 0–3; default 0 |
| `populate` | Optional string |

`READ` JSON-encodes `where` for `GET /Issue/_`. The server applies policy and
filters before counting and paging. It returns `{data, meta}`: records carry
`$schema` and `$id`; metadata contains `total`, `limit`, `offset` and `has_more`.

| Query-list surface | Behavior |
|---|---|
| `query` | Changes retire pending replies and reload when connected and ready. Switching between query and shared modes resets page state. |
| `invalidateQuery(message)` | Clear configuration and membership, block shared reads and set `queryInvalid` |
| `value`, `meta` | Accepted canonical `$id` URLs and this list's page metadata |
| `loadPage(offset=0, {retain=false, append=false}={})` | Nonnegative integer offset; replaces by default; `retain` keeps a confirmed same-context page while refreshing |
| `loadMore()` | Appends using the last page's actual returned count |
| `state`, `error`, `pending`, `hasCurrentPage` | `loading`/`ready`/`empty`/`error`, failure text, pending request, accepted-page visibility |
| `retainChild(child)`, `isVisibleRetainedChild(child)` | Keep a controller outside membership/counts and choose its visibility within the same caller/model context |
| `isVisibleRecord(record)` | Hide records locally after pagination |
| `focusFallback` | Connected, focusable target before a focused card is hidden/removed; defaults to heading. Supply a visible target for headless views |
| `canCreate`, `openCreateModal()` | Creation affordance and overridable creation intent |

**Invalid filters block reads.** A bad property throws `TypeError`; a bad
attribute (including JSON `null`) displays an error. `query` returns `null`
while `hasQuery` and `queryInvalid` stay true. Preserve that state through
refresh, reconnect and adapter defaults until explicit valid input arrives.
Setting the property to `null` or removing the attribute selects shared reads.

```text
loadPage() → pending READ
  ├─ stale reply → discard
  ├─ matching ERROR or malformed page → failPage()
  └─ matching RESULT → validate rows + meta → publish rows via proto.READ
       └─ still current? → yes → replace/append IDs, set meta
                                  └─ ready or empty → ntx:page-loaded
```

`loadPage()` normally hides the previous page. Use `{retain:true}` to keep
confirmed results during a same-context refresh. Replies must match the
request, schema, model and caller. Failure hides results and retained work;
model changes and disconnect reset pages. Caller checks run on activity.
Concurrent writes can change later pages.

`NTTList` keeps stable references to `items`, `heading`, `status`, `create`,
`refresh`, `paging` and `next` (load more/retry). It reorders keyed children
when descendants support safe moves. Otherwise it preserves mounted controllers,
marks `data-order-deferred` and retries on a later render. Keep visible drafts
and external focus in place.

| Composed, bubbling event | Detail |
|---|---|
| `ntx:page-loaded` | `{value, meta}` after an accepted query page |
| `ntx:list-rendered` | No additional detail; presentation reconciled |

### Child rendering

An `item-template` takes priority and preserves its display attributes:

```html
<!-- Import issue-card.js and ntx-list.js first. -->
<ntx-list model="Issue" allow-create>
  <template item-template>
    <issue-card display="md"></issue-card>
  </template>
</ntx-list>
```

Otherwise `childTag` tries `item-tag`, then `schema.ui.renderer.item`, then
`ntx-item`. Delegate to `super.childTag` to preserve that lookup.

`item-display` overrides the default cascade: `xl → md`, `lg/md → sm`,
`sm/xs → xs`, `row → row`. Wide default lists pack `md` cards using measured
grid row spans while preserving DOM order.

## Adaptive display and styles

| Size | Alias | Minimum width |
|---|---|---:|
| xs | pill | 0 |
| sm | list-item | 200 |
| md | card | 400 |
| lg | detail | 600 |
| xl | page | 800 |
| row | row | Explicit table mode |

`display="md"` forces a size; `display="auto"` restores width-based selection.
Customize `displayBreakpoints` or `displayModeChanged(oldMode,newMode)` for
container-specific layouts. Default `lg()` and `xl()` delegate to `md()`.
Add component CSS through the [styles getter](styling.md#shadow-dom-styles).

## Methods and streams

See [method attributes and readiness](../../../docs/frontend/COMPONENTS.md#method-controls).
Import `{ NTTStream }` from `/components/ntx-stream.js`; it registers `ntx-stream`.

| Surface | Contract |
|---|---|
| `callMethod()` | Sends current `value` with `meta.stream=true` and `meta.req`. Read and validate mounted inputs before calling it. |
| `STREAM(data,tx)` | Dispatches typed event names to uppercase handlers; untyped data goes to TEXT |
| `TEXT(data)` | Accepts string or `{text}`, `{chunk}`, `{content}`; `show-output` enables plain output |
| `STREAM_END(data)`, `STREAM_ERROR(data)` | Finish local stream / show error; application `DONE` is a separate event |
| `cancel()` / disconnect | Suppress later chunks and send STREAM_CANCEL |

Handle additional payload shapes in your stream subclass. Check
[SSE completion and cancellation](../../../docs/frontend/TRANSPORT.md#streaming)
before tying controls to a terminal event.

## Source and tests

[Component](../../n3tx-core/src/n3tx_core/static/core/Component.js),
[NTTElement](../src/n3tx_ui/static/components/NTTElement.js),
[ListElement](../src/n3tx_ui/static/components/ListElement.js),
[NTTItem](../src/n3tx_ui/static/components/ntx-item.js),
[NTTStream](../src/n3tx_ui/static/components/ntx-stream.js).
Tests live in [frontend component tests](../../../tests/frontend/tests/components/)
and [integration tests](../../../tests/frontend/tests/integration/).
