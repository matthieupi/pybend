# Browser actors and NTT entities

Use `NTT.attach` to wait for a model, `NTT.get` to inspect the browser cache
and `call` to send a request. For mounted views, the
[component hooks](../../packages/n3tx-ui/docs/components.md#lifecycle) handle subscriptions.

## Runtime map

| Module in core `static/core/` | Responsibility |
|---|---|
| `Actor.js` (default export) | Addressed inbox/send and class/instance wiring |
| `Matrix.js` (`Matrix`, `matrix`) | Singleton local router and network gateway |
| `TX.js` (default or named `TX`) | Message envelope |
| `Observable.js` (default export) | Signal/property subscriptions |
| `NTT.js` (`NTT`) | Runtime schema registry, entity base, internal DynamicClass factory |
| `Router.js` | Navigation state, separate from entity state |
| `Component.js` | HTMLElement/actor bridge |

## Actor and Matrix

Import `{ matrix }` from `/core/Matrix.js` for the shared root. For a new actor
type, `Actor.subclass(Type, ...Mixins)` adds class and instance routing and
calls each mixin's `apply(Type)`. Component subclasses inherit this wiring.

| Existing surface | Meaning |
|---|---|
| `actor.addr`, `actor.children` | Routing identity and child registry |
| `actor.send(event)`, `actor.inbox(event)` | Send/receive a TX-shaped message |
| `actor.register(child)`, `actor.spawn(addr,Type,...args)` | Child management |
| `Actor.root`, `Actor.registerRoot(actor)` | Root identity/initialization |
| `Actor.isActor(value)` | Actor marker/instance check |
| `matrix.dispatch(event)`, `matrix.inbox(event)` | Local routing entry |
| `matrix.has(addr)` | Checks the first address segment against local children |

Class `send()` checks its children and address prefix first, then prefixes the
source and delegates to Matrix. Matrix routes registered first segments locally
and sends other targets to [transport](TRANSPORT.md). A handler named for the
TX receives `(data, tx)`, e.g. `UPDATE(data, tx)`. Inspect logs for handler
failures and handle replies separately from dispatch.

## NTT registry and DynamicClass

```text
NTT registry entry for Issue                    NTT.has('Issue')
  absent                                         false
    │ first attach, schema requested
    ↓
  null ─── more attachments queue here           true
    │ SCHEMA registers compatible $defs
    ↓
  DynamicClass (DC) → replay attachments         true
    └─ instances === children
         ├─ "1" → entity returned by NTT.get('Issue/1')
         └─ "2" → another entity of the same class
```

Request records once the class is ready. `has()` alone cannot tell you when.

| Surface | Contract |
|---|---|
| `NTT.get('Issue')` | Loaded DynamicClass or undefined |
| `NTT.get('Issue/1')` | Cached entity or undefined; no network request |
| `NTT.has(model)` | Registry membership, including a pending null entry |
| `NTT.attach(model,callback)` | Immediate callback/subscription if loaded, otherwise queued; returns unsubscribe only on the already-loaded path |
| `DC.schema`, `DC.href` | Runtime schema and class-name API base |
| `DC.instances` / `DC.children` | Same Map, keyed by string IDs |
| `DC.call(method,data={},meta={})` | Dispatch collection TX; target starts as `/Model/_` |
| `DC.observe('UPDATE',callback)` | Shared-cache address-list changes; returns unsubscribe |
| `DC.observe('ERROR',callback)` | Failed requests deliver `{data, tx}`; returns unsubscribe |
| `entity.value`, `entity.schema`, `entity.href` | Values, schema and authoritative entity URL |
| `entity.pull()` | Refresh entity, returns the entity immediately |
| `entity.call(method,data={},meta={})` | Dispatch a member TX to `entity.href` |

### Observe a collection

In a browser module, subscribe before asking for the first page:

```javascript
import { NTT } from '/core/NTT.js';

let stopObserving;
let active = true;
const stopAttaching = NTT.attach('Issue', Issue => {
  if (!active) return;
  stopObserving?.();
  console.log('Fields:', Object.keys(Issue.schema.properties));
  stopObserving = Issue.observe('UPDATE', addresses => {
    console.log(addresses.map(address => NTT.get(address)?.value));
  });
  Issue.call('READ', {limit: 20, offset: 0});
});
window.addEventListener('pagehide', () => {
  active = false;
  stopObserving?.();
  stopAttaching?.();
}, {once: true});
```

The `active` guard handles a queued callback that arrives after cleanup.

## Entity identity and state

| Concern | Contract |
|---|---|
| URLs | `DC.href` derives from schema `$id` and model name; collection adds `/_`, member adds ID; response `$id` wins for entity href |
| Values | `entity.value` includes `$schema` and `$id`; setters check some types and `readOnly` locally. Send a write to persist changes. |
| Reads | Upsert existing instances in place; missing member ATTACH waits for individual READ |
| Legacy collection | Notifies all cached addresses and stores pagination on the class |
| Filtered collection | [List query](../../packages/n3tx-ui/docs/components.md#independent-native-list-queries) owns returned IDs/pages independently |
| Relationships | Hydrated children keep flat identities; see [Models](../MODELS.md#references) |
| Domain action | `entity.call(methodName, payload, {inbox: '_response_'})`; see [response handling](MESSAGE_PROTOCOL.md#writes-and-responses) |

## Observable

| Method | Behavior |
|---|---|
| `signal(callback, wait=false)` | Subscribe to entity signal; immediate callback unless waiting |
| `signal()` | Notify signal callbacks |
| `observe(property,callback)` | Subscribe to a property; returns unsubscribe |
| `notify(property,newValue,oldValue)` | Notify property observers |

DynamicClass also supports class-level `signal` and `observe`. Notifications
reach local consumers; unsubscribe when the view closes.

## Sources

[Actor](../../packages/n3tx-core/src/n3tx_core/static/core/Actor.js) ·
[Matrix](../../packages/n3tx-core/src/n3tx_core/static/core/Matrix.js) ·
[NTT](../../packages/n3tx-core/src/n3tx_core/static/core/NTT.js) ·
[Observable](../../packages/n3tx-core/src/n3tx_core/static/core/Observable.js) ·
[schema bootstrap tests](../../tests/frontend/tests/integration/schema-bootstrap.test.js).
