"""Register exact File arguments for authorized direct and actor resolution."""

from __future__ import annotations

from n3tx_core.utils.materialize import register_materializer

from .file import File


@register_materializer
async def materialize_file(value, expected_type, *, user=None, context=None):
    """Resolve the canonical URL or $id and discard all inbound metadata."""
    if expected_type is not File:
        return False, value
    return True, await File.resolve(value, user=user)


# Changelog
# - 2026-12-13: Reauthorize all File inputs through stored metadata.
