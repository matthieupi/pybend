"""DefaultResolver — derive model policy for HTTP and actor dispatch.

resolve_rule(model_class, action) selects the model's rule. For an exposed
method, authorize(ctx, explicit=endpoint.get('access')) checks that override
or the receiving class's exact action policy against the supplied resource.
sql_filter_for(ctx, *, restriction=None) asks storage to intersect the
policy and server restriction or raises AccessDenied before counting rows.
Only server code may supply extra SQL; public filters belong in where.
Usage: clause, params = DefaultResolver().sql_filter_for(ctx)"""

from __future__ import annotations

from typing import Any, Optional, Protocol, Type, runtime_checkable

from n3tx_core.storage.utils import SQLFilter, intersect_sql

from .context import AccessContext
from .rules import AccessRule, AUTHENTICATED
from .errors import AccessDenied


@runtime_checkable
class AuthorizationResolver(Protocol):
    """Implement this protocol to swap authorization strategies."""

    def resolve_rule(self, model_class: Type[Any], action: str) -> AccessRule:
        """Return the AccessRule that governs the given action on the model."""
        ...

    def authorize(self, ctx: AccessContext) -> None:
        """Raise AccessDenied if the rule denies access."""
        ...

    def sql_filter_for(self, ctx: AccessContext) -> Optional[SQLFilter]:
        """Return SQL and parameters for list pushdown, or None."""
        ...


class DefaultResolver:
    """Resolve exact action, wildcard, then AUTHENTICATED."""

    def resolve_rule(self, model_class: Type[Any], action: str) -> AccessRule:
        """Select the rule declared for the requested operation."""
        access = getattr(model_class, '__access__', None)
        if access is None:
            return AUTHENTICATED
        if action in access:
            return access[action]
        if '*' in access:
            return access['*']
        return AUTHENTICATED

    def authorize(
        self, ctx: AccessContext, *, explicit: AccessRule | None = None,
    ) -> None:
        """Prefer an explicit endpoint rule over the receiver's policy."""
        rule = explicit
        if rule is None:
            rule = self.resolve_rule(ctx.model_class, ctx.action)
        if not rule.evaluate(ctx):
            raise AccessDenied(
                action=ctx.action,
                model=ctx.model_class.__name__,
                user_id=ctx.user_id,
            )

    def sql_filter_for(
        self, ctx: AccessContext, *, restriction: SQLFilter | None = None,
    ) -> SQLFilter:
        """Require policy pushdown and intersect any extra server predicate."""
        rule = self.resolve_rule(ctx.model_class, ctx.action)
        try:
            return intersect_sql(rule.sql_filter(ctx), restriction)
        except (NotImplementedError, ValueError) as error:
            raise AccessDenied(ctx.action, ctx.model_class.__name__) from error


# Changelog
# - 2026-12-23: Centralize endpoint precedence for exposed action dispatch.
# - 2026-12-23: Require usable policy SQL and intersect server restrictions.
# - 2026-12-24: Delegate predicate validation and intersection to storage.
