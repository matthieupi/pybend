"""File byte routes — multipart upload and authorized range streaming.

File.register_extra_routes installs the same handlers for both HTTP modes.
Only middleware supplies the caller; File owns the parent access rules."""

from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse

from n3tx_core import Ref
from n3tx_core.authorize import AccessContext, AccessDenied, DefaultResolver

from .file import File, get_file_store


_resolver = DefaultResolver()


def register_file_routes(
    router: APIRouter, file_model: type[File], *, tag: str,
) -> None:
    """Register byte-oriented routes for the File capability."""

    @router.post(
        "/files/upload", tags=[tag], status_code=201, name="files_upload",
    )
    async def upload_file(
        request: Request, upload: UploadFile, scope: Ref = Form(...),
    ):
        """Check the parent before writing bytes and before publication."""
        # 0. Construct the draft from the upload and the verified caller.
        user = _get_user(request)
        metadata = file_model(
            scope=scope,
            filename=upload.filename or "file",
            content_type=upload.content_type or "application/octet-stream",
            user_owner=user.get("user_id"),
        )
        _authorize(file_model, "upload", user=user, resource=metadata)
        # 1. Only the provider can establish byte identity.
        stat = await get_file_store().put_stream(
            upload, meta={"content_type": metadata.content_type},
        )
        metadata.size = stat.size
        metadata.sha256 = stat.sha256
        metadata.storage_key = stat.key
        metadata.filename = upload.filename or stat.key
        metadata.content_type = upload.content_type or stat.content_type
        _authorize(file_model, "upload", user=user, resource=metadata)
        created = file_model.create(metadata)
        if not created:
            raise HTTPException(status_code=409, detail="File create failed")
        return created.model_response()

    @router.get("/files/{id:int}/download", tags=[tag], name="files_download")
    @router.get("/File/{id:int}/download", tags=[tag], name="File_download")
    async def download_file(request: Request, id: int):
        """Check parent read access before revealing size or streaming bytes."""
        # 0. Authorize the stored row, not a parent selected by the caller.
        file = file_model.get(id)
        if not file:
            raise HTTPException(status_code=404, detail="File not found")

        _authorize(file_model, "read", user=_get_user(request), resource=file)
        # 1. Keep shared caches out of authorization and range decisions.
        start, end = _parse_range(request.headers.get("range"), file.size)
        if start is None:
            status_code = 200
            content_length = file.size
        else:
            status_code = 206
            content_length = end - start + 1

        headers = {
            "Cache-Control": "private, no-store",
            "Content-Length": str(content_length),
            "ETag": file.sha256,
            "X-Content-Type-Options": "nosniff",
        }
        if start is not None:
            headers["Content-Range"] = f"bytes {start}-{end}/{file.size}"
        if file.filename:
            headers["Content-Disposition"] = (
                f'attachment; filename="{file.filename}"'
            )

        return StreamingResponse(
            get_file_store().open_stream(
                file.storage_key, start=start, end=end,
            ),
            status_code=status_code,
            media_type=file.content_type or "application/octet-stream",
            headers=headers,
        )


def _get_user(request: Request) -> dict:
    """Read the middleware identity, including anonymous requests."""
    return getattr(request.state, "user", {}) or {}


def _authorize(model_class, action: str, *, user: dict, resource: File) -> None:
    """Apply the registered model's native policy to the file."""
    try:
        _resolver.authorize(
            AccessContext(
                user=user,
                action=action,
                model_class=model_class,
                resource=resource,
            )
        )
    except AccessDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def _parse_range(
    header: str | None, size: int,
) -> tuple[int | None, int | None]:
    """Return the inclusive byte interval or reject an unsatisfiable range."""
    # 0. Support one explicit, open or suffix range.
    if not header:
        return None, None
    if not header.startswith("bytes="):
        raise HTTPException(status_code=416, detail="Unsupported range")

    raw_start, _, raw_end = header[len("bytes="):].partition("-")
    try:
        if raw_start == "":
            # Suffix range: bytes=-N
            length = int(raw_end)
            if length <= 0:
                raise ValueError
            start = max(size - length, 0)
            end = size - 1
        else:
            start = int(raw_start)
            end = int(raw_end) if raw_end else size - 1
    except ValueError as exc:
        raise HTTPException(status_code=416, detail="Invalid range") from exc

    # 1. Clamp only the end of a satisfiable interval.
    if start < 0 or end < start or start >= size:
        raise HTTPException(status_code=416, detail="Range not satisfiable")
    return start, min(end, size - 1)


# Changelog
# - 2026-12-13: Require an authorized parent for upload and uncached reads.
