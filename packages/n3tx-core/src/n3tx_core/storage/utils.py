"""storage.utils — compose bound predicates before LIST reaches storage.

intersect_sql(predicate, restriction=None) -> SQLFilter
    Require a (clause, positional values) pair; AND a second pair if given.
    DefaultResolver handles denial; models compile public where separately.
    Trusted SQL only. Raises ValueError for unsafe grouping or bindings;
    does not execute SQL or check database syntax.

    clause, values = intersect_sql(('active = ?', [True]), extra)"""

import re
from typing import Any

SQLFilter = tuple[str, list[Any]]


def intersect_sql(
    predicate: SQLFilter, restriction: SQLFilter | None = None,
) -> SQLFilter:
    """Keep each server predicate inside its group with its own bindings."""
    # 0. Reject missing or unusable predicates before combining their values.
    filters = (predicate,) if restriction is None else (predicate, restriction)
    for item in filters:
        if not (
            isinstance(item, (tuple, list)) and len(item) == 2
            and isinstance(item[0], str) and item[0].strip()
            and isinstance(item[1], (tuple, list))
        ):
            raise ValueError('Expected a bound SQL predicate')
        # 1. Skip quoted text. Named and numbered slots can alias another
        # group's values, so only anonymous positional bindings compose.
        depth = slots = 0
        for match in re.finditer(
            r"""('[^']*'|"[^"]*"|`[^`]*`|\[[^\]]*\])"""
            r"""|--|/\*|\?[0-9]*|[()'";`\[:@$\x00]""",
            item[0],
        ):
            if match[1]:
                continue
            token = match[0]
            if token == '(':
                depth += 1
            elif token == ')' and depth:
                depth -= 1
            elif token == '?':
                slots += 1
            else:
                raise ValueError('Unsafe SQL predicate boundary')
        if depth or slots != len(item[1]):
            raise ValueError('Unbalanced SQL grouping or bindings')
    # 2. Preserve a single predicate and bind distinct groups left to right.
    if restriction is None or restriction == predicate:
        return predicate
    clause, params = predicate
    extra, values = restriction
    return f'({clause}) AND ({extra})', [*params, *values]


# - 2026-12-24: Own bound LIST predicate validation and intersection.
