import pytest

from agent.data.sql_validator import SqlRejected, validate_sql

UNION = "FROM marts.fct_bilateral_trade WHERE exporter_m49 = 711"

REFUSED = {
    "no year": f"SELECT sum(trade_value_usd) {UNION}",
    "a period that is not shown": f"SELECT sum(trade_value_usd) {UNION} AND year < 2000",
    "two years": f"SELECT sum(trade_value_usd) {UNION} AND year IN (1998, 1999)",
    "either of two years": f"SELECT sum(trade_value_usd) {UNION} AND (year = 2013 OR year = 2023)",
    "a condition on something else": "SELECT sumIf(trade_value_usd, exporter_m49 = 711) FROM marts.fct_bilateral_trade",
    "any year": f"SELECT any(year) AS y, sum(trade_value_usd) {UNION}",
    "only the last year": f"SELECT max(year), sum(trade_value_usd) {UNION}",
    "in a subquery": f"SELECT total FROM (SELECT sum(trade_value_usd) AS total {UNION})",
    "rows of a subquery": f"SELECT sum(trade_value_usd) FROM (SELECT * {UNION})",
    "totals of each year": f"SELECT sum(t) FROM (SELECT year, sum(trade_value_usd) AS t {UNION} GROUP BY year)",
    "years joined to each other": """
        SELECT sum(a.exports_usd) FROM marts.fct_country_year a JOIN marts.fct_country_year b ON a.year = b.year""",
    "a union": f"SELECT sum(v) FROM (SELECT trade_value_usd AS v {UNION} UNION ALL SELECT 1 AS v)",
}

ACCEPTED = {
    "one year": f"SELECT sum(trade_value_usd) {UNION} AND year = 1998",
    "one year and a choice": "SELECT sum(exports_usd) FROM marts.fct_country_year WHERE (country_code = 'KEN' OR country_code = 'UGA') AND year = 1998",
    "one year in a list": f"SELECT sum(trade_value_usd) {UNION} AND year IN (1998)",
    "the latest year": "SELECT sum(exports_usd) FROM marts.fct_country_year f WHERE f.year = (SELECT max(year) FROM marts.fct_country_year)",
    "each year": f"SELECT year, sum(trade_value_usd) {UNION} GROUP BY year",
    "each year by position": f"SELECT year, sum(trade_value_usd) {UNION} GROUP BY 1",
    "each year by its new name": f"SELECT year AS y, sum(trade_value_usd) {UNION} GROUP BY y",
    "each year with ALL": f"SELECT year, sum(trade_value_usd) {UNION} GROUP BY ALL",
    "the year in the sum": f"SELECT sumIf(trade_value_usd, year = 2013), sumIf(trade_value_usd, year = 2023) {UNION}",
    "a period that is shown": f"SELECT min(year) AS first_year, max(year) AS last_year, sum(trade_value_usd) {UNION}",
    "a list of the years": f"SELECT groupUniqArray(year), sum(trade_value_usd) {UNION}",
    "the year in a subquery": f"SELECT sum(trade_value_usd) FROM (SELECT * {UNION} AND year = 1998)",
    "the sum of one year for each country": """
        SELECT sum(b) FROM (SELECT country_code, sumIf(exports_usd, year = 2023) AS b
        FROM marts.fct_country_year GROUP BY country_code)""",
    "the latest value of each country": """
        SELECT sum(p) FROM (SELECT country_code, argMax(population, year) AS p
        FROM marts.fct_country_year GROUP BY country_code)""",
    "a running total": "SELECT year, sum(exports_usd) OVER (ORDER BY year) FROM marts.fct_country_year WHERE country_code = 'KEN'",
    "no sum": "SELECT max(exports_usd), avg(gdp_usd) FROM marts.fct_country_year",
    "a table without years": "SELECT sum(is_in_scope) FROM marts.dim_trade_area",
}


@pytest.mark.parametrize("sql", REFUSED.values(), ids=REFUSED)
def test_refuses_a_hidden_sum_of_several_years(sql):
    with pytest.raises(SqlRejected, match="several years"):
        validate_sql(sql)


@pytest.mark.parametrize("sql", ACCEPTED.values(), ids=ACCEPTED)
def test_accepts_a_sum_when_the_years_are_clear(sql):
    assert validate_sql(sql) == sql.strip()
