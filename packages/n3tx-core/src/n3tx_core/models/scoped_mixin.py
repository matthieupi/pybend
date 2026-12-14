"""ScopedMixin — a protected local parent reference and native access rules.

Compose before a model base. Member reads and writes follow the saved parent.
Unscoped collections are closed; for_scope checks one parent before paging."""

from typing import ClassVar

from pydantic import Field

from n3tx_core.authorize import (
    ANYONE, NEVER, AccessContext, AccessDenied, AccessRule, DefaultResolver,
)
from n3tx_core.utils.decorators import expose_route
from n3tx_core.utils.erroring import MethodError
from n3tx_core.utils.registrar import local_record
from .ref import Ref


class ScopeAccess(AccessRule):
    """Delegate a child operation to the current parent's native rule."""

    def __init__(self, action: str):
        """Select the parent operation, independent of the child operation."""
        self.action = action

    def allows(self, scope: str, user: dict) -> bool:
        """Evaluate the saved parent's policy without any child data."""
        # 0. Missing parents and recursive scope chains grant no access.
        try:
            parent = local_record(scope)
        except ValueError:
            return False
        if isinstance(parent, ScopedMixin):
            return False
        # 1. Do not forward a child's patch as a proposed parent mutation.
        try:
            DefaultResolver().authorize(AccessContext(
                user or {}, self.action, type(parent), parent,
            ))
        except AccessDenied:
            return False
        return True

    def evaluate(self, ctx: AccessContext) -> bool:
        """Defer actor GET preflight until the member is available."""
        if ctx.resource is None:
            return ctx.action == "read"
        return self.allows(ctx.resource.scope, ctx.user)

    def sql_filter(self, ctx: AccessContext) -> tuple[str, list]:
        """Actor HTTP also uses the read rule for global collection queries."""
        return NEVER.sql_filter(ctx)

    def to_dict(self) -> dict:
        """Describe the parent policy in the generated schema."""
        return {"rule": "scope", "action": self.action}


class ScopedMixin:
    """Bind a record to one parent without copying its permissions."""

    scope: Ref = Field(frozen=True)
    __protected_fields__: ClassVar[set[str]] = {"scope"}
    __access__: ClassVar[dict] = {
        "*": NEVER,
        "read": ScopeAccess("read"),
        "update": ScopeAccess("update"),
        "delete": ScopeAccess("update"),
    }

    @classmethod
    @expose_route("/for_scope", access=ANYONE)
    def for_scope(
        cls, scope: Ref, user: dict = None, limit: int = 50, offset: int = 0,
    ) -> dict:
        """Page only this parent's children after a single read check."""
        # 0. No global list or client-supplied filter can widen this scope.
        rule = DefaultResolver().resolve_rule(cls, "read")
        if not isinstance(rule, ScopeAccess) or not rule.allows(scope, user):
            raise MethodError("Scope access denied", 403)
        if not 1 <= limit <= 100 or offset < 0:
            raise MethodError("Invalid page", 422)
        # 1. Apply the exact parent predicate before both count and selection.
        page = cls.list(where={"scope": scope}, limit=limit, offset=offset)
        return {
            "data": [item.model_response() for item in page["data"]],
            "meta": page["meta"],
        }


# Changelog
# - 2026-12-13: Derive child access and scoped pages from the saved parent.
