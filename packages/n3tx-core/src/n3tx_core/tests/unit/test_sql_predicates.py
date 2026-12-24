"""test_sql_predicates — exercise storage intersection and resolver denial.

Pytest supplies synthetic (clause, values) pairs to intersect_sql and
DefaultResolver.sql_filter_for. Expect grouped SQL or rejection before
storage. No database required. Run: pytest -q -k sql_predicates"""

from types import SimpleNamespace

import pytest

from n3tx_core.authorize.context import AccessContext
from n3tx_core.authorize.errors import AccessDenied
from n3tx_core.authorize.resolver import DefaultResolver
from n3tx_core.authorize.rules import ANYONE
from n3tx_core.storage.utils import intersect_sql

pytestmark = pytest.mark.unit

INVALID_PREDICATES = [
    pytest.param("1=1", id="bare-string"),
    pytest.param(("1=1",), id="missing-params"),
    pytest.param(("1=1", [], []), id="extra-element"),
    pytest.param((1, []), id="non-string-clause"),
    pytest.param(("", []), id="empty-clause"),
    pytest.param((" \t ", []), id="blank-clause"),
    pytest.param(("1=1", None), id="null-params"),
    pytest.param(("id = ?", "1"), id="string-params"),
    pytest.param(("id = :id", {"id": 1}), id="mapping-params"),
    pytest.param(("1=1) OR (1=1", []), id="group-escape"),
    pytest.param(("(1=1", []), id="unclosed-group"),
    pytest.param(("1=1)", []), id="extra-close"),
    pytest.param(("name = 'unfinished", []), id="unclosed-string"),
    pytest.param(('name = "unfinished', []), id="unclosed-identifier"),
    pytest.param(("1=1; SELECT 1", []), id="statement-boundary"),
    pytest.param(("1=1 -- trailing", []), id="line-comment"),
    pytest.param(("1=1 /* hidden */", []), id="block-comment"),
    pytest.param(("id = :id", [1]), id="colon-bind"),
    pytest.param(("id = @id", [1]), id="at-bind"),
    pytest.param(("id = $id", [1]), id="dollar-bind"),
    pytest.param(("id = ?1", [1]), id="numbered-bind"),
    pytest.param(("id = ?", []), id="missing-bind"),
    pytest.param(("1=1", [1]), id="extra-bind"),
    pytest.param(("id = ? OR id = ?", [1]), id="too-few-binds"),
]


@pytest.mark.parametrize("side", ["predicate", "restriction"])
@pytest.mark.parametrize("invalid", INVALID_PREDICATES)
def test_invalid_predicate_on_either_side(invalid, side):
    """Reject malformed SQL or bindings on either side of intersection."""
    # 0. Arrange a valid counterpart.
    valid = ("user_owner = ?", [7])
    predicate, restriction = (
        (invalid, valid) if side == "predicate" else (valid, invalid)
    )
    # 1. Reject before returning a storage predicate.
    with pytest.raises(ValueError):
        intersect_sql(predicate, restriction)


def test_missing_predicate_is_invalid():
    """Only the optional restriction may be absent."""
    # 0. Reject absent mandatory policy SQL.
    with pytest.raises(ValueError):
        intersect_sql(None)


@pytest.mark.parametrize(
    "clause, params",
    [
        ("id = ?", [7]),
        (
            "label = '? :id @id $id ?1 -- /* ; ()' AND id = ?",
            [7],
        ),
        ("label = 'it''s ?' AND id = ?", [7]),
        ('"odd""?name" = ? AND `?name` = [other?name]', [7]),
        ("(id = ? OR (id = ? AND active = ?))", [7, 8, True]),
    ],
)
def test_valid_predicate_without_restriction(clause, params):
    """Preserve nested groups and ignore markers inside quoted tokens."""
    # 0. Exercise the optional-restriction path.
    result = intersect_sql((clause, params))
    # 1. Preserve SQL text and positional values.
    assert result == (clause, params)


def test_intersection_groups_or_and_orders_bindings():
    """Keep OR inside each side and concatenate bindings left to right."""
    # 0. Arrange predicates whose OR groups must not widen access.
    predicate = ("user_owner = ? OR (team = ? AND active = ?)", [7, 8, True])
    restriction = ("status = ? OR id = ?", ["open", 9])
    # 1. Intersect without mutating either input.
    result = intersect_sql(predicate, restriction)
    # 2. Assert precedence, binding order and unchanged inputs.
    assert result == (
        "(user_owner = ? OR (team = ? AND active = ?)) "
        "AND (status = ? OR id = ?)",
        [7, 8, True, "open", 9],
    )
    assert predicate[1] == [7, 8, True]
    assert restriction[1] == ["open", 9]


@pytest.mark.parametrize("invalid", INVALID_PREDICATES)
def test_resolver_translates_invalid_restriction_to_access_denied(invalid):
    """Invalid server restrictions must fail closed at authorization."""
    # 0. Arrange a valid public policy with no storage or model registry.
    model = SimpleNamespace(
        __name__="SyntheticRecord", __access__={"list": ANYONE},
    )
    ctx = AccessContext(user={}, action="list", model_class=model)
    # 1. Deny rather than returning malformed SQL or leaking ValueError.
    with pytest.raises(AccessDenied):
        DefaultResolver().sql_filter_for(ctx, restriction=invalid)


# Changelog
# - 2026-12-24: Cover SQL grouping, positional binds and denial translation.
