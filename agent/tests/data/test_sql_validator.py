import pytest

from agent.data import sql_validator
from agent.data.sql_validator import MAX_SQL_LENGTH, SqlRejected, validate_sql

ALLOWED = {
    "aggregate": "SELECT year, sum(trade_value_usd) AS v FROM marts.fct_bilateral_trade GROUP BY year ORDER BY v DESC LIMIT 10",
    "join": """
        SELECT a.area_name, round(sum(f.trade_value_usd) / 1e9, 1) AS bn
        FROM marts.fct_bilateral_trade AS f
        JOIN marts.dim_trade_area AS a ON a.m49_code = f.importer_m49
        WHERE f.year = 2023 GROUP BY a.area_name
    """,
    "cte": "WITH t AS (SELECT year FROM marts.fct_bilateral_trade) SELECT count() FROM t",
    "subquery": """
        SELECT sum(trade_value_usd) FROM marts.fct_bilateral_trade
        WHERE year = 2023 AND exporter_m49 IN (SELECT m49_code FROM marts.dim_trade_area WHERE iso3 = 'KEN')
    """,
    "union": "SELECT 1 FROM marts.dim_country UNION ALL SELECT 2 FROM marts.dim_indicator",
    "window": "SELECT year, lagInFrame(value) OVER (PARTITION BY country_code ORDER BY year) FROM marts.fct_economic_indicator",
    "conditional": "SELECT sumIf(value, year = 2020), countIf(value > 0), quantile(0.5)(value) FROM marts.fct_economic_indicator",
    "array": "SELECT area_name FROM marts.dim_trade_area WHERE has(member_iso3, 'KEN')",
    "functions SQLGlot renames": "SELECT uniq(iso3), any(position(area_name, 'a')), any(pow(m49_code, 2)) FROM marts.dim_trade_area",
    "in a list": "SELECT country_name FROM marts.dim_country WHERE country_code IN ('KEN') OR country_code IN ('UGA', 'TZA')",
    "keyword in a string": "SELECT 'drop table x; delete' FROM marts.dim_country",
}

REJECTED = {
    "insert": ("INSERT INTO marts.dim_country SELECT * FROM marts.dim_country", "Only SELECT"),
    "drop": ("DROP TABLE marts.dim_country", "Only SELECT"),
    "alter": ("ALTER TABLE marts.dim_country DELETE WHERE 1", "Only SELECT"),
    "set": ("SET max_rows_to_read = 0", "Only SELECT"),
    "show": ("SHOW TABLES", "Only SELECT"),
    "two statements": ("SELECT 1; DROP TABLE marts.dim_country", "exactly one"),
    "empty": ("", "exactly one"),
    "comment only": ("-- nothing", "exactly one"),
    "not sql": ("SELECT FROM WHERE (", "parsed"),
    "bridge table": ("SELECT * FROM pg_bridge.stg_countries", "not allowed"),
    "system table": ("SELECT * FROM system.users", "not allowed"),
    "no schema": ("SELECT * FROM dim_country", "marts.<table>"),
    "table in a subquery": ("SELECT * FROM (SELECT * FROM system.one)", "not allowed"),
    "table in a cte": ("WITH t AS (SELECT * FROM system.one) SELECT * FROM t", "not allowed"),
    "table in a union": ("SELECT 1 FROM marts.dim_country UNION ALL SELECT 1 FROM system.one", "not allowed"),
    "table in a condition": ("SELECT 1 FROM marts.dim_country WHERE 1 IN (SELECT 1 FROM system.one)", "not allowed"),
    "cte name used as cover": ("WITH one AS (SELECT 1) SELECT * FROM system.one", "not allowed"),
    "table after IN": ("SELECT 1 FROM marts.dim_country WHERE country_code IN pg_bridge.stg_countries", "IN with a list"),
    "table after IN, in brackets": ("SELECT 1 FROM marts.dim_country WHERE country_code IN (pg_bridge.stg_countries)", "IN with a list"),
    "table after IN, in two brackets": ("SELECT 1 FROM marts.dim_country WHERE country_code IN ((pg_bridge.stg_countries))", "IN with a list"),
    "url function": ("SELECT * FROM url('http://example.com', 'CSV')", "Table functions"),
    "postgresql function": ("SELECT * FROM postgresql('h', 'd', 't', 'u', 'p')", "Table functions"),
    "numbers function": ("SELECT * FROM numbers(1000000000)", "Table functions"),
    "dictionary": ("SELECT dictGet('d', 'a', 1)", "dictGet"),
    "sleep": ("SELECT sleep(3)", "sleep"),
    "unknown function": ("SELECT brandNewFunction(1)", "brandNewFunction"),
    "settings": ("SELECT 1 FROM marts.dim_country SETTINGS max_rows_to_read = 0", "SETTINGS"),
    "settings in a subquery": ("SELECT * FROM (SELECT 1 FROM marts.dim_country SETTINGS max_threads = 1)", "SETTINGS"),
    "format": ("SELECT 1 FORMAT JSON", "FORMAT"),
    "into outfile": ("SELECT 1 INTO OUTFILE '/tmp/x'", "parsed"),
    "deep nesting": ("SELECT " + "(" * 5000 + "1" + ")" * 5000, "parsed"),
    "too long": ("SELECT '" + "x" * MAX_SQL_LENGTH + "'", "longer than"),
}


@pytest.mark.parametrize("sql", ALLOWED.values(), ids=ALLOWED.keys())
def test_allows_read_queries_on_marts(sql):
    assert validate_sql(sql) == sql.strip()


@pytest.mark.parametrize("sql, reason", REJECTED.values(), ids=REJECTED.keys())
def test_rejects_with_a_reason_the_model_can_use(sql, reason):
    with pytest.raises(SqlRejected, match=reason):
        validate_sql(sql)


def test_removes_the_trailing_semicolon():
    assert validate_sql("SELECT 1 ;\n") == "SELECT 1"


def test_a_fault_in_a_quality_check_does_not_stop_the_query(monkeypatch):
    def fail(query):
        raise ValueError
    monkeypatch.setattr(sql_validator, "divides_rounded_numbers", fail)

    assert validate_sql("SELECT 1 FROM marts.dim_country")
