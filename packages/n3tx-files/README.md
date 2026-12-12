# n3tx-files

Upload bytes through `POST /files/upload` and pass the returned `$id` to
actions that accept `File`. **Stock downloads are public**, even with
`public=False`. Set an explicit read policy before handling private data.

```text
201 upload response
  ├─ $id = https://api.example/File/7 -> JSON argument {"file": <URL>}
  ├─ id  = 7                          -> GET /File/7/download
  └─ storage_key                      -> server-side byte lookup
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
`FileStore` per process, then include `File` in `create_app(models=...)` to
register metadata storage and mount the byte routes.

| Guide | Contract |
|---|---|
| [Local example](docs/file.md#provider-free-local-example) | Temporary upload, range download and typed File input |
| [Metadata and methods](docs/file.md#metadata-reference) | Fields, routes and authorization |
| [Store protocol](docs/file.md#store-protocol) | Provider signatures and local byte lifecycle |
| [Materialization](docs/file.md#typed-materialization) | Which inputs reload/authorize |
| [Security and operations](docs/file.md#security-and-operations) | Public-read default and split-storage limits |
