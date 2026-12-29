"""Runs the agent's queries on ClickHouse as the read-only ai_agent user.

Every outcome, including a refused or failed query, comes back as a QueryResult, so the
model always sees the same structure and can tell "no rows" from "the query failed".
"""
import logging
import math
import os
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal

import clickhouse_connect
from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.exceptions import ClickHouseError
from dotenv import load_dotenv

from agent.data.sql_validator import SqlRejected, source_tables, validate_sql

logger = logging.getLogger(__name__)

AGENT_USER = "ai_agent"
MAX_ROWS = 50
CONNECT_TIMEOUT_SECONDS = 5
# Slightly above the 30 seconds in agent-user.xml, so ClickHouse stops a slow query first.
RESPONSE_TIMEOUT_SECONDS = 35

# ClickHouse error codes for mistakes in the SQL itself. Their text only describes the
# query, so the model may see it and correct itself.
SQL_MISTAKE_CODES = frozenset({
    42,   # wrong number of arguments
    43,   # wrong argument type
    47,   # unknown column
    53,   # type mismatch
    60,   # unknown table
    62,   # syntax error
    184,  # aggregate function in WHERE
    215,  # column missing from GROUP BY
    386,  # no common type
})

LIMIT_MESSAGES = {
    158: "The query reads too many rows. Filter it, for example by year.",
    159: "The query took too long. Simplify it or filter it.",
    241: "The query needs too much memory. Filter it or group by fewer columns.",
    396: "The result is too large. Aggregate it or select fewer columns.",
}
GENERIC_ERROR = "The database could not run the query."

@dataclass
class QueryResult:
    status: Literal["ok", "empty", "error"]
    columns: list[str] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    source_tables: list[str] = field(default_factory=list)
    truncated: bool = False
    error: str | None = None


def connect() -> Client:
    load_dotenv()
    return clickhouse_connect.get_client(
        host=os.environ["CLICKHOUSE_HOST"],
        port=int(os.environ["CLICKHOUSE_PORT"]),
        username=AGENT_USER,
        password=os.environ["AGENT_CLICKHOUSE_PASSWORD"],
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
        send_receive_timeout=RESPONSE_TIMEOUT_SECONDS,
        # Queries in one ClickHouse session cannot run at the same time.
        autogenerate_session_id=False,
    )

def run_query(client: Client, sql: str) -> QueryResult:
    """Validates and runs one query, and returns at most MAX_ROWS rows."""
    try:
        query = validate_sql(sql)
    except SqlRejected as exc:
        return QueryResult(status="error", error=str(exc))

    try:
        # One extra row shows whether there was more to return. The line breaks keep a
        # trailing "-- comment" from hiding the closing bracket.
        response = client.query(f"SELECT * FROM (\n{query}\n) LIMIT {MAX_ROWS + 1}")
    except ClickHouseError as exc:
        logger.warning("Query failed: %s", exc)
        return QueryResult(status="error", error=_safe_message(exc))

    rows = [[_json_value(value) for value in row] for row in response.result_rows]
    return QueryResult(
        status="ok" if rows else "empty",
        columns=list(response.column_names),
        rows=rows[:MAX_ROWS],
        source_tables=source_tables(query),
        truncated=len(rows) > MAX_ROWS,
    )

def _safe_message(error: ClickHouseError) -> str:
    """Returns text the model may see. Raw errors can include hosts, users and versions."""
    code = getattr(error, "code", None)
    if code in LIMIT_MESSAGES:
        return LIMIT_MESSAGES[code]
    if code in SQL_MISTAKE_CODES:
        reason = re.search(r"DB::Exception: (.*?)(?::? In (?:scope|query) | \([A-Z_]+\)|$)", str(error), re.S)
        if reason:
            return reason[1]
    return GENERIC_ERROR


def _json_value(value: Any) -> Any:
    """Converts a ClickHouse value to one that JSON can hold."""
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None  # Dividing by zero gives inf or nan, which JSON does not have.
    if isinstance(value, date):  # This includes datetime.
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value