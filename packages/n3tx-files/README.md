# n3tx-files

Attach an upload to a saved local parent using its canonical `$id` as `scope`.
The parent's current `read` rule governs metadata, downloads and listing.
Its `update` rule governs changes. Upload also requires authentication.

```text
POST /files/upload     multipart: scope=https://api.example/Issue/2 + upload
POST /files/for_scope  JSON: {"scope":"https://api.example/Issue/2"}
GET  /File/7/download  authorize the parent of file 7 before streaming
```

Use Python 3.10+, core and actors. Add `python-multipart` to the application
environment for route registration; this package does not declare it.

```python
from n3tx_files import (
    File, FileStore, FileStat, LocalFileStore,
    configure_file_store, get_file_store,
)
```

Importing the package enables typed argument resolution. Configure a single
`FileStore` per process, then register `File` and its parent models in
`create_app(models=...)`. No parent mixin or per-file grant is needed.
Existing unscoped tables require a reviewed offline migration before use.

| Guide | Contract |
|---|---|
| [Local example](docs/file.md#provider-free-local-example) | Temporary upload, range download and typed File input |
| [Metadata and methods](docs/file.md#metadata-reference) | Fields, routes and authorization |
| [Store protocol](docs/file.md#store-protocol) | Provider signatures and local byte lifecycle |
| [Materialization](docs/file.md#typed-materialization) | Which inputs reload/authorize |
| [Security and operations](docs/file.md#security-and-operations) | Scope and storage limits |

## Changelog

- 2026-12-13: Document parent-authorized attachments and scoped collections.
