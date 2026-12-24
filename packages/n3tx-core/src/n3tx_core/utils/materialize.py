"""materialize — resolve typed action inputs after receiver authorization.

Core owns the neutral extension seam. Optional packages register materializers
when explicitly imported; core never imports those packages directly.
register_materializer(fn) installs a process-wide handler. Await
materialize_arg(value, expected_type, user=None, context=None) for TX inputs
or materialize_http_arg(name, value, expected_type, user=caller, route=None)
for HTTP conversion. Both return a typed value; handlers may load resources.
Example: count = await materialize_http_arg('count', '3', int, user={})"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from types import UnionType
from typing import Any, Union, get_origin

from pydantic import BaseModel, TypeAdapter

from .erroring import MethodError

_materializers: list[Callable[..., Any]] = []


def register_materializer(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Register a typed argument materializer.

    A materializer receives ``(value, expected_type, user=None, context=None)``
    and returns either:

    - ``(True, new_value)`` when it handled the value
    - ``(False, value)`` when the next materializer should try
    Handlers can perform I/O; callers must authorize the action first."""

    if fn not in _materializers:
        _materializers.append(fn)
    return fn


async def materialize_arg(value, expected_type, *, user=None, context=None):
    """Materialize one argument value if a registered package handles it."""

    for fn in list(_materializers):
        result = fn(value, expected_type, user=user, context=context)
        if inspect.isawaitable(result):
            result = await result
        handled, new_value = result
        if handled:
            return new_value
    return value


async def materialize_http_arg(name, value, expected_type, *, user, route=None):
    """Convert authorized HTTP arguments and preserve field error status."""
    # 0. Direct routes supply the path; actor HTTP supplies the field name.
    context = {'param': name}
    if route is not None:
        context['route'] = route
    try:
        raw = await materialize_arg(
            value, expected_type, user=user, context=context,
        )
        # 1. Validate unions and typed lists rather than calling annotations.
        if get_origin(expected_type) in (UnionType, Union, list):
            return TypeAdapter(expected_type).validate_python(raw, strict=True)
        if isinstance(expected_type, type) and issubclass(
            expected_type, BaseModel,
        ):
            if isinstance(raw, expected_type):
                return raw
            if isinstance(raw, dict):
                return expected_type(**raw)
            return expected_type.model_validate(raw)
        return expected_type(raw)
    except MethodError:
        raise
    except Exception as exc:
        raise MethodError(f"Invalid field '{name}': {exc}", 422) from exc


def materializer_count() -> int:
    """Test helper: return the number of registered materializers."""

    return len(_materializers)


# Changelog
# - 2026-12-23: Share post-authorization direct and actor HTTP conversion.
