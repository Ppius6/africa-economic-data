"""Finds filters that a result name has switched off.

In SELECT 1998 AS year ... WHERE year = 1998, ClickHouse takes year for the result, not for the
column. So it compares 1998 with itself, every row passes, and the sum covers all years. In the same
way, 'KEN' AS country_code turns the exports of all countries into those of Kenya.
"""
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope


def switched_off_filter(query: exp.Query) -> str | None:
    """Returns the name that replaces a column in a filter, or None if there is none."""
    return next((name for scope in traverse_scope(query) for name in _names_compared_with_a_value(scope)), None)


def is_constant(expression: exp.Expression) -> bool:
    return expression.find(exp.Column, exp.Query, exp.AggFunc) is None


def _names_compared_with_a_value(scope: Scope) -> list[str]:
    names = _names_of_constants(scope.expression)
    found = []
    for comparison in scope.find_all(exp.Predicate):
        columns = list(comparison.find_all(exp.Column))
        # In year = y, with 1998 AS y, there is a real column left, so the filter works. f.year is
        # always the column.
        if (columns and all(not column.table and column.name in names for column in columns)
                and not comparison.find(exp.Query, exp.AggFunc)):
            found.append(columns[0].name)
    return found


def _names_of_constants(select: exp.Expression) -> set[str]:
    with_ = select.args.get("with_")
    named = [*select.selects, *(with_.expressions if with_ else ())]
    return {each.alias for each in named if each.alias and is_constant(each.this)}
