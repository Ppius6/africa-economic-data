import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from clickhouse_connect.driver.exceptions import DatabaseError, OperationalError

from agent.data.database import GENERIC_ERROR, LIMIT_MESSAGES, MAX_ROWS, run_query

SQL = "SELECT year FROM marts.fct_bilateral_trade"


class FakeClient:
    """Stands in for ClickHouse. It returns the given rows or raises the given error."""

    def __init__(self, rows=(), columns=("year",), error=None):
        self.rows, self.columns, self.error = rows, columns, error
        self.sent = []

    def query(self, sql):
        self.sent.append(sql)
        if self.error:
            raise self.error
        return SimpleNamespace(result_rows=list(self.rows), column_names=self.columns)


def database_error(code, text):
    error = DatabaseError(
        f"Received ClickHouse exception, code: {code}, server response: Code: {code}. "
        f"DB::Exception: {text} (version 26.9.27.3) (for url http://secret-host:8123)")
    error.code = code
    return error


def test_returns_rows_with_their_source():
    result = run_query(FakeClient(rows=[(2023,), (2024,)]), SQL)

    assert result.status == "ok"
    assert result.columns == ["year"]
    assert result.rows == [[2023], [2024]]
    assert result.source_tables == ["marts.fct_bilateral_trade"]
    assert not result.truncated


def test_no_rows_is_empty_and_not_an_error():
    result = run_query(FakeClient(), SQL)

    assert result.status == "empty"
    assert result.error is None


@pytest.mark.parametrize("available, truncated", [(MAX_ROWS, False), (MAX_ROWS + 1, True)])
def test_caps_the_rows_and_says_so(available, truncated):
    result = run_query(FakeClient(rows=[(n,) for n in range(available)]), SQL)

    assert len(result.rows) == MAX_ROWS
    assert result.truncated is truncated


def test_a_rejected_query_never_reaches_the_database():
    client = FakeClient()

    result = run_query(client, "SELECT * FROM system.users")

    assert result.status == "error"
    assert "not allowed" in result.error
    assert client.sent == []


def test_a_trailing_comment_cannot_hide_the_row_cap():
    client = FakeClient()

    run_query(client, SQL + " -- note")

    assert client.sent[0].endswith(f"-- note\n) LIMIT {MAX_ROWS + 1}")


@pytest.mark.parametrize("code, text, expected", [
    (47, "Unknown expression identifier `yeer`. Maybe you meant: ['year']. In scope SELECT yeer. (UNKNOWN_IDENTIFIER)",
     "Unknown expression identifier `yeer`. Maybe you meant: ['year']."),
    (43, "Illegal type Int32 of argument of function lower: In scope SELECT lower(year). (ILLEGAL_TYPE_OF_ARGUMENT)",
     "Illegal type Int32 of argument of function lower"),
    (158, "Limit for rows exceeded. (TOO_MANY_ROWS)", LIMIT_MESSAGES[158]),
    (497, "ai_agent: Not enough privileges. (ACCESS_DENIED)", GENERIC_ERROR),
])
def test_error_messages_are_useful_and_safe(code, text, expected):
    result = run_query(FakeClient(error=database_error(code, text)), SQL)

    assert result.status == "error"
    assert result.error == expected


def test_a_lost_connection_does_not_reveal_the_host():
    result = run_query(FakeClient(error=OperationalError("no route to secret-host:8123")), SQL)

    assert result.error == GENERIC_ERROR


def test_values_fit_in_json():
    row = (date(2023, 1, 1), Decimal("1.5"), float("nan"), float("inf"), None, ["KEN"])

    result = run_query(FakeClient(rows=[row], columns=list("abcdef")), SQL)

    assert result.rows == [["2023-01-01", 1.5, None, None, None, ["KEN"]]]
    json.dumps(result.rows, allow_nan=False)
