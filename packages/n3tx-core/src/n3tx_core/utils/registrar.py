"""Model registry — bind storage and resolve canonical local record URLs.

Registration is explicit. Callers must authorize any returned record."""

import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional, Type

from n3tx_core.models.ref import Ref, local_ref_id, public_id_url
from n3tx_core.storage.abstract_storage import (
    AbstractStorage as StorageInterface,
)

logger = logging.getLogger('n3tx.utils')

registered_models: Dict[str, Type[Any]] = {}


def local_record(ref: str):
    """Load one saved, unambiguous local model without remote resolution."""
    # 0. Check both the configured origin and the exact stored identity.
    if not isinstance(ref, str):
        raise ValueError("Expected a canonical local reference")
    ident = local_ref_id(ref)
    if type(ident) is not int or not 0 < ident < 2**63:
        raise ValueError("Expected a local record reference")
    name = Ref.schema(ref)
    models = [
        model for model in registered_models.values()
        if model.__name__ == name and getattr(model, "__storable__", False)
    ]
    if len(models) != 1 or public_id_url(ident, target_cls=models[0]) != ref:
        raise ValueError("Expected a registered canonical reference")
    # 1. Ignore caller-supplied record contents and stale instances.
    record = models[0].get(ident)
    if record is None:
        raise ValueError("Missing record")
    return record


@dataclass
class RegistrationResult:
    """Pure description of what register_model() will do."""
    model_class: Type[Any]
    tablename: str
    storage: Optional[StorageInterface]
    is_storable: bool


def prepare_model(
    model_class: Type[Any], storage: StorageInterface = None,
) -> RegistrationResult:
    """Describe registration without modifying storage or the registry."""
    is_storable = getattr(model_class, '__storable__', False)
    if is_storable and storage is None:
        raise ValueError(
            "Storage backend must be provided for model "
            f"'{model_class.__name__}'"
        )

    return RegistrationResult(
        model_class=model_class,
        tablename=model_class.__tablename__,
        storage=storage,
        is_storable=is_storable,
    )


def apply_registration(result: RegistrationResult) -> None:
    """Execute the side effects described by a RegistrationResult."""
    model = result.model_class
    logger.info("Registering model: %s", model.__name__)

    if result.is_storable:
        model.set_storage(result.storage)
        model.create_table()
        if hasattr(result.storage, 'migrate_table'):
            result.storage.migrate_table(model)

    registered_models[result.tablename] = model


def register_model(model_class: Type[Any], storage: StorageInterface = None):
    """Backward-compatible wrapper: prepare + apply in one call."""
    result = prepare_model(model_class, storage)
    apply_registration(result)


# Changelog
# - 2026-12-13: Share saved local record resolution across model capabilities.
