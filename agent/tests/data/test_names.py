import pytest

from agent.data.sql_validator import SqlRejected, validate_sql

TABLE = "FROM marts.fct_country_year"

REFUSED = {
    "year": f"SELECT 1998 AS year, sum(exports_usd) {TABLE} WHERE year = 1998",
    "country": f"SELECT 'KEN' AS country_code, sum(exports_usd) {TABLE} WHERE country_code = 'KEN' AND year = 2023",
    "in the sum": f"SELECT 2023 AS year, sumIf(exports_usd, year = 2023) {TABLE}",
    "a list": f"SELECT 2023 AS year, sum(exports_usd) {TABLE} WHERE year IN (2023)",
    "a period": f"SELECT 2023 AS year, sum(exports_usd) {TABLE} WHERE year BETWEEN 2020 AND 2023",
    "a converted value": f"SELECT toInt32(2023) AS year, sum(exports_usd) {TABLE} WHERE year = 2023",
    "named in WITH": f"WITH 2023 AS year SELECT sum(exports_usd) {TABLE} WHERE year = 2023",
    "in one part of a union": f"SELECT 1 AS a {TABLE} UNION ALL SELECT 2023 AS year {TABLE} WHERE year = 2023",
    "in a subquery": f"SELECT * FROM (SELECT 2023 AS year, sum(exports_usd) {TABLE} WHERE year = 2023)",
}

ACCEPTED = {
    "the column by its table": f"SELECT 2023 AS year, sum(f.exports_usd) {TABLE} AS f WHERE f.year = 2023",
    "another name": f"SELECT 2023 AS shown_year, sum(exports_usd) {TABLE} WHERE year = 2023",
    "a value used in a filter": f"WITH 2023 AS y SELECT sum(exports_usd) {TABLE} WHERE year = y",
    "a value from a query": f"WITH (SELECT max(year) {TABLE}) AS latest SELECT sum(exports_usd) {TABLE} WHERE year = latest",
    "the column itself": f"SELECT year, sum(exports_usd) {TABLE} WHERE year = 2023 GROUP BY year",
    "a result used in a filter": f"SELECT exports_usd / 1e9 AS billion {TABLE} WHERE billion > 1",
}


@pytest.mark.parametrize("sql", REFUSED.values(), ids=REFUSED)
def test_refuses_a_filter_that_compares_a_value_with_itself(sql):
    with pytest.raises(SqlRejected, match="replaces the column"):
        validate_sql(sql)


@pytest.mark.parametrize("sql", ACCEPTED.values(), ids=ACCEPTED)
def test_accepts_a_filter_on_a_real_column(sql):
    assert validate_sql(sql) == sql
