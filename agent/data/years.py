"""Finds sums that add up several years without saying so.

Southern Africa exported US$31 billion in 1998. Without the year, a query gives US$248 billion, the
total of ten years. The figure check cannot notice this, because the number does come from a query.
So such a query is refused, unless it shows which years it covers.
"""
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope

YEAR = "year"
LISTS_OF_VALUES = ("grouparray", "groupuniqarray")


def adds_up_years_unseen(query: exp.Query) -> bool:
    return any(_has_several_years(scope) and not _groups_by_year(scope) and not _shows_the_years(scope)
               and _has_plain_sum(scope) for scope in traverse_scope(query))


def _has_several_years(scope: Scope) -> bool:
    """True if the rows that this SELECT reads may belong to different years."""
    return not _is_limited_to_one_year(scope.expression) and any(map(_gives_several_years, scope.sources.values()))


def _gives_several_years(source: exp.Expression | Scope) -> bool:
    if isinstance(source, exp.Table):
        return source.name.startswith("fct_")  # Only these tables have a row for each year.
    if source.union_scopes:
        return any(map(_gives_several_years, source.union_scopes))
    # One row for each country, for example, no longer belongs to a year.
    is_total = source.expression.args.get("group") or any(source.find_all(exp.AggFunc))
    return _has_several_years(source) and (not is_total or _groups_by_year(source))


def _is_limited_to_one_year(select: exp.Expression) -> bool:
    """Looks for year = 2023, also in a join. A comparison of two year columns limits nothing."""
    conditions = [select.args.get("where"), select.args.get("prewhere"), *(select.args.get("joins") or [])]
    for condition in filter(None, conditions):
        for equal in condition.find_all(exp.EQ):
            # In year = 2013 OR year = 2023, each one is only a part of the years.
            is_alternative = isinstance(equal.find_ancestor(exp.Or, exp.Query), exp.Or)
            if _is_year(equal.left) != _is_year(equal.right) and not is_alternative:
                return True
        for in_list in condition.find_all(exp.In):
            if _is_year(in_list.this) and len(in_list.expressions) <= 1:  # One year, or a subquery.
                return True
    return False


def _groups_by_year(scope: Scope) -> bool:
    group = scope.expression.args.get("group")
    if not group:
        return False
    results = scope.expression.selects
    if group.args.get("all"):
        return any(_mentions_year(result) and not result.find(exp.AggFunc) for result in results)
    for key in group.find_all(exp.Column, exp.Literal):
        if _mentions_year(key):
            return True
        # GROUP BY 1 and GROUP BY y both stand for a result, as in year AS y.
        if isinstance(key, exp.Literal):
            named = results[int(key.this) - 1:int(key.this)] if key.this.isdigit() else []
        else:
            named = [result for result in results if result.alias == key.name]
        if any(_mentions_year(result) for result in named):
            return True
    return False


def _shows_the_years(scope: Scope) -> bool:
    """True if the results have the first and the last year, or a list of the years."""
    shown = [function for result in scope.expression.selects for function in result.find_all(exp.AggFunc)
             if _mentions_year(function)]
    return ({exp.Min, exp.Max} <= {type(function) for function in shown}
            or any(function.name.lower() in LISTS_OF_VALUES for function in shown))


def _has_plain_sum(scope: Scope) -> bool:
    """True if there is a sum that does not choose the year itself, as sumIf(value, year = 2023) does."""
    return any((isinstance(function, exp.Sum) or function.name.lower().startswith("sum"))
               and not _mentions_year(function) and not isinstance(function.parent, exp.Window)
               for function in scope.find_all(exp.AggFunc))


def _mentions_year(expression: exp.Expression) -> bool:
    return any(_is_year(column) for column in expression.find_all(exp.Column))


def _is_year(expression: exp.Expression) -> bool:
    return isinstance(expression, exp.Column) and expression.name.lower() == YEAR
