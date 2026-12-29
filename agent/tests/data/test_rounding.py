import pytest

from agent.data.sql_validator import SqlRejected, validate_sql

VALUES = "sumIf(exports_usd, year = 2013) AS a, sumIf(exports_usd, year = 2023) AS b FROM marts.fct_country_year"
ROUNDED = "round(sumIf(exports_usd, year = 2013) / 1e9, 2) AS a, round(sumIf(exports_usd, year = 2023) / 1e9, 2) AS b"

REFUSED = {
    "names in the same select": f"SELECT {ROUNDED}, (b / a - 1) * 100 AS growth_percent FROM marts.fct_country_year",
    "directly": "SELECT round(sum(exports_usd)) / round(sum(imports_usd)) FROM marts.fct_country_year",
    "from a subquery": f"SELECT round((b - a) / a * 100, 1) FROM (SELECT {ROUNDED} FROM marts.fct_country_year)",
    "from a CTE": f"WITH t AS (SELECT {ROUNDED} FROM marts.fct_country_year) SELECT (t.b - t.a) / t.a FROM t",
    "through two levels": f"SELECT b / a FROM (SELECT a, b FROM (SELECT {ROUNDED} FROM marts.fct_country_year))",
    "same name as the column": f"SELECT round(a / 1e9, 2) AS a, b / a AS ratio FROM (SELECT {VALUES})",
    "from a union": f"SELECT b / a FROM (SELECT {VALUES} UNION ALL SELECT {ROUNDED} FROM marts.fct_country_year)",
    "a constant in WITH": "WITH round(3.4) AS x SELECT sum(exports_usd) / x FROM marts.fct_country_year",
    "in the order": f"SELECT {ROUNDED} FROM marts.fct_country_year ORDER BY b / a DESC",
    "typed figures with a name": "WITH 0.13 AS a, 0.65 AS b SELECT (b - a) / a FROM marts.fct_country_year",
    "typed figures with an exponent": "SELECT (63.247e9-7.31e9)/26.62e9 FROM marts.fct_country_year",
    "typed figures": "SELECT round((0.65 - 0.13) / 0.13 * 100, 1) FROM marts.fct_country_year",
}

ACCEPTED = {
    "rounds the result": f"SELECT round((b / a - 1) * 100, 1) AS growth_percent, round(b / 1e9, 2) AS b_billion FROM (SELECT {VALUES})",
    "rounds outside only": f"SELECT country, round(a, 1) AS a FROM (SELECT b / a AS country, a FROM (SELECT {VALUES}))",
    "the unrounded column by its table": f"SELECT round(t.a / 1e9, 2) AS a, t.b / t.a AS ratio FROM (SELECT {VALUES}) AS t",
    "a typed factor": "SELECT sum(exports_usd) * 0.5 / sum(imports_usd) FROM marts.fct_country_year WHERE year = 2023",
    "typed figures with all digits": "SELECT 6169372862.164 / 11085138762.152 - 1 FROM marts.fct_country_year",
    "a round number with an exponent": "SELECT 5e9 / 2.0e3 FROM marts.fct_country_year",
    "changes the unit": "SELECT round(sum(exports_usd)) / 1e9 FROM marts.fct_country_year WHERE year = 2023",
    "a yearly rate": f"SELECT pow(b / a, 1 / 10.0) FROM (SELECT {VALUES})",
    "rounds next to a division": f"SELECT round(a, 1) AS x, b / a AS y FROM (SELECT {VALUES})",
}


@pytest.mark.parametrize("sql", REFUSED.values(), ids=REFUSED)
def test_refuses_a_ratio_of_rounded_numbers(sql):
    with pytest.raises(SqlRejected, match="rounded numbers"):
        validate_sql(sql)


@pytest.mark.parametrize("sql", ACCEPTED.values(), ids=ACCEPTED)
def test_accepts_a_ratio_of_unrounded_numbers(sql):
    assert validate_sql(sql) == sql
