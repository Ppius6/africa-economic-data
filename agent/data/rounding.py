"""Finds percentages and ratios that a query calculates from rounded numbers.

Djibouti's exports grew by 384%, from US$0.135 billion to US$0.652 billion. Calculated from 0.13
and 0.65, it becomes 400%. The figure check cannot notice this, because the wrong percentage does
come from a query. So such a query is refused before it runs.
"""
import logging

from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import Scope, traverse_scope

logger = logging.getLogger(__name__)

ROUNDED_DIGITS = 6  # A typed figure with more digits than this is exact enough.


def divides_rounded_numbers(query: exp.Query) -> bool:
    try:
        return any(_uses_rounded_numbers(division, scope)
                   for scope in traverse_scope(query) for division in scope.find_all(exp.Div))
    except SqlglotError as exc:  # This check is about quality, not safety, so the query may still run.
        logger.warning("Could not check a query for rounded numbers: %s", exc)
        return False


def _uses_rounded_numbers(division: exp.Div, scope: Scope) -> bool:
    above, below = division.this, division.expression
    if _is_constant(above) and _is_constant(below):
        return _has_typed_figure(division)
    if _is_constant(below):
        return False  # This only changes the unit, as in round(x) / 1e9.
    return _is_rounded(above, scope) or _is_rounded(below, scope)


def _has_typed_figure(expression: exp.Expression) -> bool:
    """Finds rounded figures copied from an earlier result, as in (0.65 - 0.13) / 0.13.

    Whole numbers are fine, as in 1 / 10, and so are figures with all their digits.
    """
    return any(not float(number.this).is_integer() and len(number.this.replace(".", "").strip("0")) <= ROUNDED_DIGITS
               for number in expression.find_all(exp.Literal) if number.is_number)


def _is_constant(expression: exp.Expression) -> bool:
    return expression.find(exp.Column, exp.Query, exp.AggFunc) is None


def _is_rounded(expression: exp.Expression, scope: Scope, seen: frozenset[int] = frozenset()) -> bool:
    """Follows the names in the expression back to where the query defines them."""
    if id(expression) in seen:
        return False
    seen |= {id(expression)}
    if expression.find(exp.Round):
        return True
    return any((_is_constant(definition) and _has_typed_figure(definition)) or _is_rounded(definition, where, seen)
               for column in expression.find_all(exp.Column)
               for definition, where in _definitions(column, scope))


def _definitions(column: exp.Column, scope: Scope) -> list[tuple[exp.Expression, Scope]]:
    if not column.table:
        # For a name without a table, ClickHouse prefers a result of the same SELECT to a column. In
        # round(e) AS e, the inner e is the column.
        for result in scope.expression.selects:
            if result.alias == column.name and isinstance(result, exp.Alias) and column.find_ancestor(exp.Alias) is not result:
                return [(result.this, scope)]
        with_ = scope.expression.args.get("with_")
        for constant in with_.expressions if with_ else ():  # As in WITH round(...) AS x.
            if constant.alias == column.name and not isinstance(constant.this, exp.Query):
                return [(constant.this, scope)]
    sources = [source for name, source in scope.sources.items()
               if isinstance(source, Scope) and column.table in ("", name)]
    return [definition for source in sources for definition in _results_named(column.name, source)]


def _results_named(name: str, scope: Scope) -> list[tuple[exp.Expression, Scope]]:
    """The definitions of one result of a subquery. A UNION has one in each part, at the same position."""
    names = [result.alias_or_name for result in scope.expression.selects]
    if name not in names:
        return []
    parts = [scope]
    while any(part.union_scopes for part in parts):
        parts = [inner for part in parts for inner in (part.union_scopes or [part])]
    position = names.index(name)
    return [(part.expression.selects[position].unalias(), part)
            for part in parts if position < len(part.expression.selects)]
