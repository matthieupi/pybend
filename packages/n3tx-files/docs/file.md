# File capability: metadata, bytes, and materialization

Use multipart upload to save both bytes and metadata. Ordinary `File` CRUD
changes only the `files` table. Keep the response `$id` for typed action
inputs and use the numeric `id` for downloads.

## Concepts

```text
multipart upload -> authorize create -> FileStore.put_stream
                                          ↓ key, size, sha256
                                      File.create(metadata)
                                        ├─ saved -> 201 + File response
                                        └─ failed -> bytes may remain

download by id -> load row -> authorize read -> parse Range
                                                 ├─ invalid -> 416
                                                 └─ valid -> stream bytes
```

Call `configure_file_store(store: FileStore) -> None` before serving requests.
Otherwise `get_file_store() -> FileStore` creates a `LocalFileStore` on first
use. Set `N3TX_FILE_STORE_DIR` before import to override `.n3tx-files/blobs`.

## Provider-free local example

Run in a fresh process with `n3tx-files`, `python-multipart`, FastAPI TestClient
and httpx. This uploads ten bytes with a synthetic caller, reads four bytes
anonymously under the default policy, then passes the URL to an action.

```python
import tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from n3tx_actors.models.actor_model import ActorModel
from n3tx_core.app import create_app
from n3tx_core.authorize import AUTHENTICATED, create_token
from n3tx_core.storage.sqlite_storage import SQLiteStorage
from n3tx_core.utils.decorators import expose_route
from n3tx_files import File, LocalFileStore, configure_file_store

class Inspector(ActorModel):
    __tablename__ = "inspectors"
    __storable__ = False

    @staticmethod
    @expose_route("/inspect", methods=["POST"], access=AUTHENTICATED)
    async def inspect_file(file: File) -> dict:
        return {"filename": file.filename, "size": file.size}

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    configure_file_store(LocalFileStore(root / "blobs"))
    app = create_app(
        models=[File, Inspector], storage=SQLiteStorage(str(root / "files.db")),
        static_dir=None, jwt_secret="documentation-test-secret-not-for-production",
    )
    headers = {"x-access-token": create_token(1, "test@example.com", "user")}
    with TestClient(app) as client:
        uploaded = client.post("/files/upload", headers=headers,
            files={"upload": ("n.txt", b"0123456789", "text/plain")})
        assert uploaded.status_code == 201
        record = uploaded.json()
        ranged = client.get(f"/File/{record['id']}/download",
                            headers={"Range": "bytes=2-5"})
        assert ranged.status_code == 206 and ranged.content == b"2345"
        inspected = client.post("/inspectors/inspect", headers=headers,
                                json={"file": record["$id"]})
        assert inspected.json() == {"filename": "n.txt", "size": 10}
```

## Metadata reference

| Field | Default / constraint |
|---|---|
| `filename` | Required nonempty string |
| `content_type` | `"application/octet-stream"`; declared MIME, not inspected content |
| `size` | `0`, nonnegative |
| `sha256`, `storage_key` | `""`; populated by upload |
| `origin` | `None`; descriptive source |
| `public` | `False`; descriptive only |
| `user_owner` | `None`; upload assigns verified caller ID |
| `meta` | `{}` |

**Restrict generic File CREATE separately.** It accepts client-supplied
`storage_key`, `sha256` and `size` without verifying an upload. Route untrusted
clients through `POST /files/upload`.

Generated updates strip `user_owner`, `storage_key`, `sha256` and `size`.
These fields remain visible. Guard direct Python and [raw TX writes](../../n3tx-actors/docs/actor-model.md#caller-arguments-and-protected-fields)
separately.

## Routes and methods

| Interface | Contract |
|---|---|
| `POST /files/upload` | Multipart field `upload`; authorize create, write bytes then metadata; 201 with canonical response |
| `GET /files/{id}/download`, `GET /File/{id}/download` | Authorize record read, return binary content |
| `await File.resolve(ref: str, user=None)` | Read-authorized local File; POST class suffix `/resolve` with `{ref}` |
| `await file.ensure_local(user=None) -> dict` | Local `{path, sha256, size}`; POST instance suffix `/ensure_local` |
| `File.register_extra_routes(router, *, tag)` | Mount byte routes in either direct or actor HTTP |

Both HTTP modes mount the same direct byte handlers at fixed `files`/`File`
paths. Subclasses share that namespace.

Without `Range`, downloads return 200. Request one inclusive range with
`bytes=start-end`, `bytes=start-` or `bytes=-N` for 206 and `Content-Range`.
Rejected ranges return 416. Conditional GET and multi-range are unsupported.
Headers use stored size, SHA-256 ETag, attachment filename and `nosniff`
without a `stat()` preflight. Validate filenames and MIME types on ingestion.

```text
Example payload   0 1 2 3 4 5 6 7 8 9
bytes=2-5             └─────┘           206  bytes 2-5/10  -> 2345
bytes=7-                        └───┘   206  bytes 7-9/10  -> 789
bytes=-2                          └─┘   206  bytes 8-9/10  -> 89
bytes=10-                             ↑ 416  past last byte
```

## Store protocol

| Signature | Result |
|---|---|
| `await put_stream(source, *, key: str \| None = None, meta: dict \| None = None)` | `FileStat(key, size, sha256, content_type="application/octet-stream")` |
| `open_stream(key: str, *, start=None, end=None)` | `AsyncIterator[bytes]`; offsets inclusive |
| `await stat(key: str)` | FileStat |
| `await delete(key: str) -> None` | Remove bytes |
| `LocalFileStore(root: str \| os.PathLike)` | Create root and `.tmp` |
| `store.path_for(key: str) -> Path` | Resolve and reject escape outside root |

Pass bytes, a bytearray, a local path or an object with sync/async `read()`
to `LocalFileStore.put_stream`. A bare async iterator is insufficient. The store
hashes input through `.tmp` and moves it to `key` or `<digest[:2]>/<digest>`.
Chunks default to 1 MiB. `stat()` rereads and hashes the file and returns the
default MIME type. Filesystem work runs synchronously inside async methods.

## Typed materialization

Importing `n3tx_files` registers a materializer for exact `File` annotations:

| Input | Behavior |
|---|---|
| URL string | `File.resolve`: reload and authorize read |
| File instance | Return unchanged, no new authorization |
| Dictionary | `File.model_validate`, no stored-record lookup or authorization |
| Other annotation/value | Not handled |

Use the upload `$id`: an absolute HTTP(S) URL under `config.API_URL` ending
in `/File/<nonnegative integer>`. `resolve` rejects invalid references (400),
missing rows (404) and denied reads (403). Plain strings, unions, subclasses
and collection annotations skip the materializer.

## Security and operations

```text
Two identical uploads to LocalFileStore (default keys)

files row 7 ── storage_key ──┐
                             ├──> one checksum-addressed blob
files row 8 ── storage_key ──┘

File.delete(7)    -> row 8 still refers to the bytes
store.delete(key) -> row 8 now points to missing bytes
```

| Boundary | Current contract |
|---|---|
| Read policy | `ANYONE`: metadata/downloads are public even when `public=False`; private files need an explicit verified policy |
| Create/update/delete | Create requires authentication; update/delete require owner or admin |
| Typed dict/instance input | Not proof of read access; re-resolve at the application boundary for private processing |
| `ensure_local` | Checks local path existence only; ignores `user`, does not authorize read or verify checksum; keep paths server-side |
| Upload | No total-byte quota/rate/concurrency limit; application owns resource and untrusted-content validation |
| Split persistence | Bytes precede metadata; failures can orphan blobs; back up and reconcile both stores |
| Deletion/overwrite | Metadata delete leaves bytes; explicit keys can overwrite; checksum keys can be shared, so GC must account for all references |
| Filesystem | Resolved path containment is not protection against hostile filesystem races; restrict root writes |
| Provider | One per process; do not replace during concurrent requests or statically serve its directory |

## Distributed extension boundary

Implement `FileStore` to change where bytes live. `ensure_local` requires
`LocalFileStore` and `File.resolve` accepts local URLs only. The gateway in
the [two-node test](../src/n3tx_files/tests/test_distributed_nodes.py) is a test fixture.
