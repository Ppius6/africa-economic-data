from types import SimpleNamespace

import pytest

from agent.schema import _simple_type, describe_schema


class FakeClient:
    """Answers each query by a piece of text that the query contains."""

    def __init__(self, tables):
        self.answers = {
            "system.tables": tables,
            "system.columns": [
                ("dim_country", "country_code", "String", "ISO3 code.\n"),
                ("dim_country", "income_level_name", "LowCardinality(String)", "Income\n  bracket."),
            ],
            "DISTINCT income_level_name": [("High income",), ("Low income",)],
            "min(year)": [(1990, 2025)],
            "marts.dim_indicator": [("SP.POP.TOTL", "Population, total")],
        }

    def query(self, sql, parameters=None):
        rows = next(rows for text, rows in self.answers.items() if text in sql)
        return SimpleNamespace(result_rows=rows)


def test_describes_tables_columns_values_years_and_indicators():
    text = describe_schema(FakeClient(tables=[("dim_country", "One row per country.\n")]))

    assert text.startswith("## marts.dim_country\nOne row per country.\n- country_code (String): ISO3 code.\n")
    assert "- income_level_name (String): Income bracket. Values: 'High income', 'Low income'." in text
    assert "- marts.fct_bilateral_trade: 1990 to 2025" in text
    assert text.endswith("- SP.POP.TOTL: Population, total")


def test_fails_clearly_when_the_marts_are_missing():
    with pytest.raises(RuntimeError, match="build the marts first"):
        describe_schema(FakeClient(tables=[]))


@pytest.mark.parametrize("stored, shown", [
    ("Int32", "Int32"),
    ("LowCardinality(String)", "String"),
    ("LowCardinality(Nullable(String))", "Nullable(String)"),
    ("Array(LowCardinality(String))", "Array(String)"),
])
def test_hides_storage_only_types(stored, shown):
    assert _simple_type(stored) == shown
