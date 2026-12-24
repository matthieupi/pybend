"""N3TX Core — public model, storage, registration and HTTP primitives."""

import logging

from .models.proto_model import ProtoModel
from .models.documentable_mixin import DocumentableMixin
from .models.scoped_mixin import ScopedMixin
from .models.storable_mixin import StorableMixin
from .models.base_user import BaseUser
from .models.relationships import ManyToMany, Relationship
from .utils.typer import Ref
from .storage.abstract_storage import AbstractStorage
from .storage.json_storage import JSONStorage
from .storage.sqlite_storage import SQLiteStorage
from .api.backend import FastAPIBackend
from .utils.decorators import expose_route
from .utils.registrar import register_model, registered_models

logging.getLogger('n3tx').addHandler(logging.NullHandler())

# Changelog
# - 2026-12-13: Export ScopedMixin for parent-authorized models.
