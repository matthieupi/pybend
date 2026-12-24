# Browser transport

Send entity requests through NTT. Matrix hands nonlocal targets to
`NetworkAdapter`, which uses a ready WebSocket and falls back to HTTP while
the socket is unavailable. Replies return through Matrix.

## Configuration

| Setting | Contract |
|---|---|
| Core `config.API_URL` | Browser origin by default; schema discovery origin |
| Core `config.WS_URL` | Empty = HTTP; nonempty selects WS at Matrix initialization |
| Backend schema `$id` | Model API base used by DynamicClasses |

Set these values before runtime imports. Preserve the other `config.js` exports
and align schema URLs with browser origin and CORS. Restrict request targets
to trusted origins because the adapter sends credentials.

## HTTP mapping

| TX name | HTTP | Target handling |
|---|---|---|
| `SCHEMA`, `LOAD` | GET | Supplied URL |
| `READ` | GET | Object data as query params; `where` JSON-encoded, null entries skipped |
| `CREATE` | POST | Trailing collection `/_` removed; JSON body |
| `UPDATE` | PUT | Supplied member URL; JSON body |
| `DELETE` | DELETE | Supplied URL; no body |
| Other/domain method | POST | Remove trailing `/_`, append lowercased message name |
| Domain method with `meta.stream` | POST SSE | Same method URL construction |

```text
Matrix → nonlocal TX → NetworkAdapter.send()
  ├─ socket ready → send TX over WS
  └─ otherwise → HTTP mapping
       ├─ READ    target /Issue/_   data {limit:20} → GET /Issue/_?limit=20
       └─ resolve target /Issue/1                   → POST /Issue/1/resolve
```

Expose actions at the derived HTTP verb and path for native controls.

Register the source to receive replies. Success swaps source and target,
preserves `meta`, uses `meta.inbox || event.name` and unwraps `{data,_debug}`.
`ERROR` carries the request in `data`, details in `meta.response` and any
structured validation errors in `meta.validationErrors`.

## HTTP utility API

Import `HTTP` from `/core/transport/HTTP.js` and supply callbacks.
A successful JSON `null` reaches `onSuccess(null)` without changing the
session token. It is not an empty HTTP body or a transport failure.

```text
HTTP.get(url, onSuccess, onError)
HTTP.post(url, data, onSuccess, onError)
HTTP.put(url, data, onSuccess, onError)
HTTP.remove(url, onSuccess, onError)
HTTP.stream(url, data, onChunk, onDone, onError) -> {cancel}
```

HTTP sends `localStorage['jwtToken']` as `x-access-token`. Page scripts can
read that token. Ordinary 401s clear it and redirect to `/login.html`; SSE
reports failures through `onError`.

## Streaming

In the core example app, stream
[`Product.countdown(n)`](../../examples/core/models/product.py) for an existing product:

```javascript
import HTTP from '/core/transport/HTTP.js';
const handle = HTTP.stream('/Product/1/countdown', {n: 3},
  chunk => console.log('chunk', chunk),
  done => console.log('complete', done),
  error => console.error(error),
);
// Call handle.cancel() to stop reading.
```

Send `event: chunk`, `done` or `error` with one JSON `data:` line. The reader
can lose event names split across chunks. A parsed `done` calls `onDone` once.
`handle.cancel()` aborts the browser fetch.

```text
SSE frame                         HTTP.stream      NetworkAdapter.send()
chunk {name:"done", data:{...}} → onChunk ─┐
                                           ├→ same reply callback
done {}                         → onDone ──┘

NTTStream receives
  ├─ typed "done" payload → DONE if implemented; otherwise TEXT
  └─ meta.stream_end      → STREAM_END (transport completion)
```

The adapter drops the abort handle. A direct SSE `done {}` lacks
`meta.stream_end`, so `STREAM_END` needs an explicit terminal signal.
`NTTStream.cancel()` suppresses later chunks and sends `STREAM_CANCEL`
through generic method routing. Server work and its effects may continue.

## WebSocket

Import default `Socket` from `/core/transport/Socket.js`.

| Surface | Contract |
|---|---|
| `connect(token)`, `close()`, `ready` | Connection lifecycle; reconnect/backoff and heartbeat |
| `send(tx)` | Queue in memory while disconnected; delivery may be lost or repeated |
| `onmessage` | Every parsed non-heartbeat message; adapter dispatches through Matrix, including stream TXs |

Configure a compatible endpoint, exclude token-bearing query strings from logs
and verify authorization and ordering on the WebSocket path.

## Sources and tests

[NetworkAdapter](../../packages/n3tx-core/src/n3tx_core/static/core/transport/NetworkAdapter.js) ·
[HTTP](../../packages/n3tx-core/src/n3tx_core/static/core/transport/HTTP.js) ·
[Socket](../../packages/n3tx-core/src/n3tx_core/static/core/transport/Socket.js) ·
[transport tests](../../tests/frontend/tests/transport/) ·
[message protocol](MESSAGE_PROTOCOL.md).

## Changelog

- 2026-12-16: Document nullable JSON replies and token preservation.
