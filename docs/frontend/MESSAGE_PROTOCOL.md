# Browser message protocol

Trace a browser request by its `name`, `source` and `target`. Matrix routes
the TX to a local handler or a [network adapter](TRANSPORT.md#http-mapping).
Register the source before sending so Matrix can deliver the reply.

## Envelope

```javascript
import TX from '/core/TX.js';
const message = new TX({
  name: 'READ',
  source: 'Issue',
  target: `${window.location.origin}/Issue/_`,
  data: {limit: 20, offset: 0},
  meta: {inbox: 'UPDATE'},
});
console.log(message.repr()); // inspection only; not dispatched here
```

`new TX(objectOrJson)` defaults to `data={}`, `meta={}` and `timestamp=Date.now()`.
`repr()` returns an object and `str()` encodes it as JSON. Both serialize time
as `tst`; the constructor and `fromString` expect `timestamp`. Use the cached
`hash` for inspection only.

| Metadata | Use |
|---|---|
| `inbox` | Response handler name override |
| `remote` | Marks network traffic |
| `correlation` | Native query request/reply correlation |
| `stream`, `req`, `seq` | Stream marker, correlation and sequence |
| `stream_end` | Terminal transport message |
| `error`, `response`, `validationErrors` | Error marker and transport error details |

## Lifecycle trace

After `ATTACH` resolves the `Issue` class, follow the **reply address**:

```text
Shared list
  Issue class ── READ (inbox: UPDATE) → API
  Issue class ←─ UPDATE (records) ───── adapter
       └─ class.READ → UPDATE (all cached addresses) → shared list

Query list
  list ── READ (inbox: RESULT, correlation) → API
  list ←─ RESULT (page, same correlation) ── adapter
    └─ validate → publish rows to Issue class → commit this list's IDs

Each new card ── ATTACH Issue/1 via NTT → entity
         card ←─ DESCRIBE {proto,data} ── entity
```

## Message reference

| Name | From -> to | Payload/effect |
|---|---|---|
| `ATTACH` | Component -> `NTT` -> class/entity | Model name or `Model/id`; subscribe/resolve |
| `SCHEMA` | NTT <-> API | Schema request/response; `$defs` registration |
| `READ` | Class/entity -> API | Query data; response upserts entities |
| `RESULT` | Adapter -> query list | Correlated `{data,meta}` page for this list |
| `UPDATE` | Class -> list | Array of entity addresses |
| `DESCRIBE` | Entity -> component | `{proto, data}` initializes schema/value |
| `CREATE` | Class <-> API | New entity; success adds to cache and notifies lists |
| `UPDATE` | Component -> entity -> API | Save; local mutation may precede response |
| `DELETE` | Item through class <-> API | Success removes cached ID and notifies lists |
| `_response_` | API -> entity | Domain action result; local merge or pull |
| `ERROR` | Adapter -> request source | Original request in data, response details in meta |
| `CONNECT` | Component -> Matrix | Legacy local type connection path |
| `SELECT` | Item -> list | Toggle selected address, optionally navigate |
| `NAVIGATE`, `BACK` | UI -> Router | Push a route or revisit the previous view |
| `STREAM` / method-named reply | Adapter -> stream component | Typed event dispatch or text fallback |
| `STREAM_CANCEL` | Stream component -> transport | Request cancellation |

## Writes and responses

| Operation | Contract |
|---|---|
| Save | `save()` sends the full value to the entity ref. Local changes can appear before the reply and survive failure. |
| HTTP patch | Omitted fields survive; supplied collections replace whole fields; last-write-wins. See [CRUD](../API_CRUD_ENDPOINTS.md#update-resource) |
| Delete | Use the top-level item's class-routed `DELETE` so success clears the cached ID and notifies lists |
| Instance method reply | `{action,_field,id}` handles collection toggles. Otherwise `_response_` applies any object with `id` and no conflicting schema to the caller, **without comparing IDs**. Missing `id` or a conflicting schema triggers `pull()`. |

Wrap child results as `{child: ...}` without a top-level `id` to refresh the caller.

Confirm persistence from the response. Bind new records to the returned ID
before editing. Array **Remove** can [delete the referenced row](../../packages/n3tx-ui/docs/formidable.md#arrays-and-references).

## Streams

An SSE `chunk` can contain `{name:'done', data:{...}}`. `NTTStream` calls
`DONE` if the subclass implements it; otherwise it calls `TEXT`. Transport completion follows
the [adapter's framing rules](TRANSPORT.md#streaming). Validate payloads in
[stream handlers](../../packages/n3tx-ui/docs/components.md#methods-and-streams).

## Debugging order

For a missing update, check the cached model and ref, request status, reply
target and `meta.inbox`, then the subscriber and its render hook.

Sources: [TX](../../packages/n3tx-core/src/n3tx_core/static/core/TX.js),
[NTT](../../packages/n3tx-core/src/n3tx_core/static/core/NTT.js),
[NetworkAdapter](../../packages/n3tx-core/src/n3tx_core/static/core/transport/NetworkAdapter.js).
