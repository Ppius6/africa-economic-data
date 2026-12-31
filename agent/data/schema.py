"""Describes the marts to the language model, as text for the start of its instructions.

The text is read from ClickHouse, where dbt stores its descriptions, so it always matches
the tables. It is in a fixed order: the model provider charges much less for a prompt that
starts the same way as the previous one.
"""
import re
from collections import defaultdict

from clickhouse_connect.driver.client import Client

from agent.data.sql_validator import ALLOWED_SCHEMA

# Text columns with only a few values. Listing the values stops the model from guessing
# them, such as 'Low-income' for 'Low income'.
COLUMNS_WITH_LISTED_VALUES = {
    "dim_country": ["region_name", "subregion_name", "income_level_name"],
    "dim_indicator": ["category"],
    "dim_trade_area": ["area_type"],
}
FACT_TABLES = ["fct_bilateral_product_trade", "fct_bilateral_trade", "fct_country_partner_trade", "fct_country_year",
               "fct_economic_indicator", "fct_subregion_trade", "fct_visa_openness"]

# dbt builds a table under a temporary name that contains __dbt_ before swapping it in.
TABLES_SQL = """
    SELECT name, comment FROM system.tables
    WHERE database = {schema:String} AND position(name, '__dbt_') = 0
    ORDER BY name
"""
COLUMNS_SQL = """
    SELECT table, name, type, comment FROM system.columns
    WHERE database = {schema:String} AND position(table, '__dbt_') = 0
    ORDER BY table, position
"""

def describe_schema(client: Client) -> str:
    """Returns every table with its columns, then the year ranges and the indicators."""
    parameters = {"schema": ALLOWED_SCHEMA}
    tables = client.query(TABLES_SQL, parameters=parameters).result_rows
    if not tables:
        raise RuntimeError(f"No tables found in {ALLOWED_SCHEMA}; build the marts first.")

    columns = defaultdict(list)
    for table, name, type_, comment in client.query(COLUMNS_SQL, parameters=parameters).result_rows:
        columns[table].append(_describe_column(client, table, name, type_, comment))

    sections = [
        "\n".join([f"## {ALLOWED_SCHEMA}.{table}", _one_line(comment), *columns[table]])
        for table, comment in tables
    ]
    return "\n\n".join([*sections, _describe_subregions(client), _describe_years(client), _describe_indicators(client)])

def first_incomplete_trade_year(client: Client) -> int:
    """Countries report late, so trade for the last two years covered is still incomplete."""
    return client.query(f"SELECT max(year) - 1 FROM {ALLOWED_SCHEMA}.fct_bilateral_trade").result_rows[0][0]


def _describe_column(client: Client, table: str, name: str, type_: str, comment: str) -> str:
    text = f"- {name} ({_simple_type(type_)}): {_one_line(comment)}"
    if name in COLUMNS_WITH_LISTED_VALUES.get(table, []):
        rows = client.query(
            f"SELECT DISTINCT {name} FROM {ALLOWED_SCHEMA}.{table} "
            f"WHERE {name} IS NOT NULL ORDER BY {name}").result_rows
        text += " Values: " + ", ".join(f"'{value}'" for (value,) in rows) + "."
    return text


def _describe_subregions(client: Client) -> str:
    """Lists the members, because the model otherwise adds countries from its own memory."""
    rows = client.query(
        f"SELECT subregion_name, arraySort(groupArray(country_name)) FROM {ALLOWED_SCHEMA}.dim_country "
        "WHERE is_current = 1 GROUP BY subregion_name ORDER BY subregion_name").result_rows
    return "\n".join(["## Countries in each subregion", *(f"- {name}: {'; '.join(members)}" for name, members in rows)])


def _describe_years(client: Client) -> str:
    lines = ["## Years covered"]
    for table in FACT_TABLES:
        first, last = client.query(
            f"SELECT min(year), max(year) FROM {ALLOWED_SCHEMA}.{table}").result_rows[0]
        lines.append(f"- {ALLOWED_SCHEMA}.{table}: {first} to {last}")
    # Left to work this out, the model sometimes counts back from today or from an incomplete year.
    incomplete = first_incomplete_trade_year(client)
    default = incomplete - 1
    lines.append(f"- Trade is complete up to {default}, which is its default year. "
                 f"{incomplete} and {incomplete + 1} are incomplete.")
    lines.append(f"- For trade, the past 10 years are {default - 10} to {default}, "
                 f"and the past 5 years are {default - 5} to {default}.")
    return "\n".join(lines)


def _describe_indicators(client: Client) -> str:
    rows = client.query(
        f"SELECT indicator_code, indicator_name FROM {ALLOWED_SCHEMA}.dim_indicator "
        "ORDER BY indicator_code").result_rows
    return "\n".join(["## Indicator codes", *(f"- {code}: {name}" for code, name in rows)])


def _simple_type(type_: str) -> str:
    """Removes LowCardinality(...), which is about storage and changes nothing in a query."""
    return re.sub(r"LowCardinality\((\w+(?:\(\w+\))?)\)", r"\1", type_)


def _one_line(text: str) -> str:
    return " ".join(text.split())