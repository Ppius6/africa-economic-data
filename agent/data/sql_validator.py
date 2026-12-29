"""Checks SQL written by the language model before it is sent to ClickHouse.

The read-only ai_agent user already stops writes and reads outside marts. This check
runs first, so that a bad query never reaches the database and the model gets a short
message it can act on.
"""
import logging

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from agent.data.names import switched_off_filter
from agent.data.rounding import divides_rounded_numbers
from agent.data.years import adds_up_years_unseen

logger = logging.getLogger(__name__)

ALLOWED_SCHEMA = "marts"
MAX_SQL_LENGTH = 20_000

ALLOWED_FUNCTIONS = frozenset("""
    count countif sum sumif avg avgif min minif max maxif any anyvalue anylast
    argmin argmax median quantile uniq approxdistinct uniqexact uniqexactif grouparray groupuniqarray
    stddevpop stddevsamp varpop varsamp corr

    rownumber rank denserank ntile lag laginframe lead leadinframe firstvalue lastvalue

    and or xor not if multiif case coalesce ifnull nullif isnull isnotnull assumenotnull exists

    abs round floor ceil greatest least power sqrt exp ln log log10 intdiv

    cast trycast tostring toint32 toint64 tofloat64 todecimal64

    lower upper trim length concat substring startswith endswith
    position strposition positioncaseinsensitive replace replaceall

    toyear todate makedate today currentdate datediff

    array arraycontains indexof arrayjoin explode struct
""".split())

ROUNDED_NUMBERS = (
    "This calculates a percentage or ratio from rounded numbers, which makes it wrong. Calculate it from the "
    "unrounded values in the tables, and round only the result, as in "
    "round((sumIf(v, year = 2023) / sumIf(v, year = 2013) - 1) * 100, 1).")

SWITCHED_OFF_FILTER = (
    "The result name '{name}' replaces the column '{name}', so the filter compares the value with itself and every "
    "row passes. Leave that result out, or give it a name that is not a column, such as shown_{name}.")
SEVERAL_YEARS = (
    "This adds up several years into one figure. For one year, filter with year = 2023. For each year, group by "
    "year. If the question asks for the total of a period, also select min(year) AS first_year and max(year) AS "
    "last_year, and name that period in the answer.")

class SqlRejected(ValueError):
    """The query broke a rule. The message is safe to show to the model."""

def validate_sql(sql: str) -> str:
    """Returns the query, ready to run, or raises SqlRejected with the reason."""
    if len(sql) > MAX_SQL_LENGTH:
        raise SqlRejected(f"The query is longer than {MAX_SQL_LENGTH} characters.")

    query = _parse_single_select(sql)
    _check_clauses(query)
    _check_tables(query)
    _check_functions(query)
    _check_figures(query)
    return sql.strip().rstrip(";").rstrip()

def source_tables(sql: str) -> list[str]:
    """Returns the marts tables a query reads, such as ["marts.dim_country"]."""
    tables = _parse_single_select(sql).find_all(exp.Table)
    return sorted({f"{table.db}.{table.name}" for table in tables if table.db})

def _parse_single_select(sql: str) -> exp.Query:
    try:
        statements = [s for s in sqlglot.parse(sql, dialect="clickhouse") if s is not None]
    except (SqlglotError, RecursionError) as exc:
        raise SqlRejected("The query could not be parsed as ClickHouse SQL.") from exc

    if len(statements) != 1:
        raise SqlRejected("Send exactly one statement.")
    if not isinstance(statements[0], exp.Query):
        raise SqlRejected("Only SELECT queries are allowed.")
    return statements[0]

def _check_clauses(query: exp.Query) -> None:
    for node in query.find_all(exp.Query):
        for clause in ("settings", "format", "into"):
            if node.args.get(clause):
                raise SqlRejected(f"Remove the {clause.upper()} clause.")

def _check_tables(query: exp.Query) -> None:
    cte_names = {cte.alias for cte in query.find_all(exp.CTE)}

    for table in query.find_all(exp.Table):
        # A table function such as url(...) has a function here instead of a name.
        if not isinstance(table.this, exp.Identifier):
            raise SqlRejected("Table functions are not allowed.")
        is_cte = not table.db and table.name in cte_names
        if not is_cte and (table.catalog or table.db != ALLOWED_SCHEMA):
            raise SqlRejected(
                f"Table '{table.sql()}' is not allowed. Write tables as {ALLOWED_SCHEMA}.<table>.")

    # ClickHouse also reads a table from "x IN some_table" and "x IN (some_table)".
    # SQLGlot sees that name as a column, so the loop above misses it.
    for condition in query.find_all(exp.In):
        values = condition.expressions
        is_bare_name = len(values) == 1 and isinstance(values[0].unnest(), exp.Column)
        if condition.args.get("field") or is_bare_name:
            raise SqlRejected("Write IN with a list or a subquery: IN (SELECT ... FROM ...).")

def _check_functions(query: exp.Query) -> None:
    for function in query.find_all(exp.Func):
        name = _function_name(function)
        if name.lower().replace("_", "") not in ALLOWED_FUNCTIONS:
            raise SqlRejected(f"Function '{name}' is not allowed.")


def _check_figures(query: exp.Query) -> None:
    """Refuses a query whose result would be a wrong figure, although it runs without an error."""
    try:
        rounded, name, hides_years = divides_rounded_numbers(query), switched_off_filter(query), adds_up_years_unseen(query)
    except Exception:  # These checks are about quality, not safety, so a fault in one must not cost the answer.
        logger.exception("Could not check the figures of a query")
        return
    if rounded:
        raise SqlRejected(ROUNDED_NUMBERS)
    if name:
        raise SqlRejected(SWITCHED_OFF_FILTER.format(name=name))
    if hides_years:
        raise SqlRejected(SEVERAL_YEARS)


def _function_name(function: exp.Func) -> str:
    # SQLGlot keeps the written name only for functions it has no class for.
    if isinstance(function, (exp.Anonymous, exp.AnonymousAggFunc)):
        return function.name
    return function.sql_name()