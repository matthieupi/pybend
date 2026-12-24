---
name: n3tx-files
description: N3TX uploads/downloads/blob storage: n3tx-files, File metadata, FileStore providers, /files/upload, /File/{id}/download, Range, file addresses, and File-typed method materialization. Use ONLY when adding or debugging user files, attachments, blob providers, upload/download routes, or file arguments.
argument-hint: "<file/upload/blob task>"
---

# N3TX Files

`n3tx-files` adds a first-class file resource without making core depend on
file storage. Files are scoped metadata records. A saved parent owns access;
a `FileStore` provider owns bytes.

Use this skill instead of generic backend guidance whenever the task mentions
uploads, downloads, blobs, attachments, `FileStore`, file addresses, range
requests, or passing files into exposed methods.

## App integration

```python
from n3tx_core.app import create_app
from n3tx_files import File, LocalFileStore, configure_file_store
from models import Issue

configure_file_store(LocalFileStore('./file-blobs'))

app = create_app(
    models=[Issue, File],
    storage='sqlite:///app.db',
)
```

If `configure_file_store()` is not called, `LocalFileStore` uses
`N3TX_FILE_STORE_DIR` or `.n3tx-files/blobs`.

## Routes and references

Package-owned routes:

```text
POST /files/upload          multipart upload + scope (saved parent $id)
POST /files/for_scope       JSON scope + optional limit, offset
GET  /files/{id}/download   binary download with optional Range support
GET  /File/{id}/download    class-name download mirror
```

Canonical File reference:

```text
{API_URL}/File/{id}
```

External HTTP imports are deliberately not enabled by default.

## File-typed materialization

Importing `n3tx_files` registers a typed argument materializer for parameters
annotated as `File`:

```python
from n3tx_files import File


class AudioJob(ActorModel):
    __tablename__ = 'audio_jobs'
    __storable__ = True

    @expose_route('/transcribe', methods=['POST'])
    async def transcribe(self, audio: File, user: dict) -> dict:
        local = await audio.ensure_local(user=user)
        # Process local without exposing server filesystem paths to clients.
        return {'filename': audio.filename}
```

Payloads like `{"audio": "http://localhost:5000/File/1"}` resolve to authorized `File` instances
before the method runs. Plain `str` parameters are not materialized.

URLs, dictionaries and existing instances must identify a saved file. N3TX
reloads it and authorizes the parent. The uploader has no separate grant.
`ensure_local` is Python-only and requires a local store. Review the
[File guide](../../../packages/n3tx-files/docs/file.md) before upgrading:
unscoped legacy tables require an offline decision.

## Extension points

- `FileStore` providers implement `put_stream`, `open_stream`, `stat`, and `delete`.
- `File.register_extra_routes()` mounts package-owned upload/download routes.
- `n3tx_files.materialize` registers File-typed argument materialization at import time.
- S3/R2/GCS/CDN/remote-node integrations should be optional providers that preserve the same metadata/auth/address contract.

## Guardrails

- Do not store blob bytes in SQLite.
- Do not serve dynamic user files through static asset mounting.
- Keep cloud/CDN dependencies optional.
- Keep this package absent-by-default; import it only when an app uses files.
- Do not auto-fetch plain strings; only `File`-typed method parameters resolve.
- Pass a canonical File `$id`, not a provider-specific handle.

## Verification

- `GET /File` returns the file schema when `File` is registered.
- Authenticated upload requires parent update and returns scoped metadata.
- Parent read gates scoped pages and totals. Global lists reveal no rows.
- Revoke parent access and verify metadata, bytes and typed inputs are denied.
- `GET /files/{id}/download` and `GET /File/{id}/download` stream bytes.
- Range requests return `206` and `Content-Range`.
- `File`-typed method parameters materialize canonical absolute File `$id` URLs.
- Bytes are written through the configured `FileStore` provider.

## Source-reading policy

Read `AGENTS.md`, `BACKEND.md`, and `packages/n3tx-files/docs/file.md` first.
Inspect source only when docs/skills are insufficient, stale, or contradicted by
observed behavior. Update or propose docs/skills when gaps are found.

## Changelog

- 2026-12-13: Align file examples and checks with parent permissions.
