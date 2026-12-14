# File capability: metadata, bytes, and materialization

Use `POST /files/upload` with `upload` and `scope`, the canonical `$id` of a
saved local parent. Keep the file `$id` for typed action inputs and its numeric
`id` for downloads. The uploader's identity is attribution, not a grant.

## Concepts

```text
upload → parent update → FileStore.put_stream → recheck → save File(scope)
list   → parent read   → indexed WHERE scope = ? → count and page
member → load File     → current parent read or update → result

GET /File/7/download → load file 7 → parent read → parse Range → stream
```

`ScopedMixin` delegates to the parent's native `__access__` policy. Missing,
foreign, ambiguous and nested `ScopedMixin` parents grant no access. No
independent `public` flag, uploader or administrator exception exists.
For public files, make the parent readable by anonymous users.

**Upgrade:** SQLite refuses to reconcile an old `files` table automatically.
Back up both stores and assign real parents offline before switching schemas.
Do not infer sharing from old `public` or `user_owner` values. Keep file IDs
and byte keys stable. See [storage](../../n3tx-core/docs/storage.md#migrations).

Call `configure_file_store(store: FileStore) -> None` before serving requests.
Otherwise `get_file_store() -> FileStore` creates a `LocalFileStore` on first
use. Set `N3TX_FILE_STORE_DIR` before import to override `.n3tx-files/blobs`.

## Provider-free local example

Run in a fresh process with `n3tx-files`, `python-multipart`, FastAPI TestClient
and httpx. This attaches ten bytes to a private record and reads four of them.

```python
import tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from n3tx_actors.models.actor_model import ActorModel
from n3tx_core.app import create_app
from n3tx_core.authorize import AUTHENTICATED, NEVER, OWNER, create_token
from n3tx_core.storage.sqlite_storage import SQLiteStorage
from n3tx_core.utils.decorators import expose_route
from n3tx_files import File, LocalFileStore, configure_file_store

class Issue(ActorModel):
    __tablename__ = "issues"
    __storable__ = True
    __access__ = {"*": NEVER, "read": OWNER, "update": OWNER}
    user_owner: int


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
        models=[Issue, File, Inspector],
        storage=SQLiteStorage(str(root / "files.db")),
        static_dir=None, jwt_secret="documentation-test-secret-not-for-production",
    )
    headers = {"x-access-token": create_token(1, "test@example.com", "user")}
    with TestClient(app) as client:
        scope = Issue.create(Issue(user_owner=1)).model_response()["$id"]
        uploaded = client.post("/files/upload", headers=headers,
            data={"scope": scope},
            files={"upload": ("n.txt", b"0123456789", "text/plain")})
        assert uploaded.status_code == 201
        record = uploaded.json()
        path = f"/File/{record['id']}/download"
        assert client.get(path).status_code == 403
        ranged = client.get(path, headers={**headers, "Range": "bytes=2-5"})
        assert ranged.status_code == 206 and ranged.content == b"2345"
        page = client.post("/files/for_scope", headers=headers,
                           json={"scope": scope})
        assert page.json()["meta"]["total"] == 1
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
| `scope` | Required canonical local parent `Ref`, protected on update |
| `user_owner` | `None`; upload assigns verified caller ID |
| `meta` | `{}` |

Generic HTTP creation is denied. Only multipart upload takes client bytes.
Generated updates and deletion require parent `update` permission.

Generated updates strip `scope`, `user_owner`, `storage_key`, `sha256` and `size`.
These fields remain visible to authorized readers. File actor CRUD treats an
absent caller as anonymous, closes global lists and rejects protected patches.
Python CRUD is trusted; never pass it unchecked client input. Do not embed
files as hydrated children of unrelated models. Hydration bypasses member
authorization; use the scoped endpoint or reauthorize the file reference.

## Routes and methods

| Interface | Contract |
|---|---|
| `POST /files/upload` | Authenticated `upload` + `scope`; parent update; 201 |
| `POST /files/for_scope` | Parent read; `{scope, limit=50, offset=0}` |
| Global LIST | No rows, including when filtered by the caller |
| `GET /files/{id}/download`, `GET /File/{id}/download` | Authorize record read, return binary content |
| `await File.resolve(ref: str, user=None)` | Read-authorized local File; POST class suffix `/resolve` with `{ref}` |
| `await file.ensure_local(user=None) -> dict` | Python only; reload and check read before returning `{path, sha256, size}` |
| `File.register_extra_routes(router, *, tag)` | Mount byte routes in either direct or actor HTTP |

Both HTTP modes mount the same direct byte handlers at fixed `files`/`File`
paths. Subclasses share that namespace. `for_scope` returns `{data, meta}`;
`limit` is 1–100. Parent checks use the transport identity, not body fields.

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
| File instance or dictionary | Extract `$id`, discard metadata, reload and authorize |
| Missing or invalid identity | Reject |
| Other annotation | Not handled |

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
| Policy | Every request uses the saved parent's current rules; deletion denies subsequent access |
| Local paths | Keep `ensure_local` results private; existence is not checksum verification |
| Upload | No total-byte quota/rate/concurrency limit; application owns resource and untrusted-content validation |
| Split persistence | Bytes precede metadata; failures can orphan blobs; back up and reconcile both stores |
| Deletion/overwrite | Metadata delete leaves bytes; explicit keys can overwrite; checksum keys can be shared, so GC must account for all references |
| Filesystem | Resolved path containment is not protection against hostile filesystem races; restrict root writes |
| Provider | One per process; do not replace during concurrent requests or statically serve its directory |

## Distributed extension boundary

Implement `FileStore` to change where bytes live. `ensure_local` requires
`LocalFileStore` and `File.resolve` accepts local URLs only. The gateway in
the [two-node test](../src/n3tx_files/tests/test_distributed_nodes.py) is a test fixture.

## Changelog

- 2026-12-13: Replace independent file visibility with a required local scope.
