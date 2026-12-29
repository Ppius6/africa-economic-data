import pytest

from agent.answers.coverage import coverage_notes

TRADE_SQL = "SELECT year, exports_usd FROM marts.fct_country_year WHERE country_code = 'KEN'"


def notes(question, answer="", sql=TRADE_SQL, tables=("marts.fct_country_year",)):
    return coverage_notes(question, answer, [sql], tables)


@pytest.mark.parametrize("question, word", [
    ("How did Sudan's exports change between 2010 and 2013?", "South Sudan"),
    ("What did South Sudan export in 2009?", "South Sudan"),
    ("How did Ethiopia's exports change from 1991 to 2000?", "Eritrea"),
    ("How much did Botswana export in 1997?", "customs union"),
    ("What were Southern Africa's exports in 1998?", "customs union"),
])
def test_explains_trade_from_before_a_change(question, word):
    assert len(notes(question)) == 1
    assert word in notes(question)[0]


@pytest.mark.parametrize("question", [
    "How did Sudan's exports change between 2012 and 2020?",
    "How did Ethiopia's exports change between 2000 and 2010?",
    "How did Kenya's exports change between 1991 and 2000?",
    "What did Sudan export?",
])
def test_says_nothing_when_no_change_matters(question):
    assert notes(question) == []


def test_population_and_gdp_are_not_affected():
    sql = "SELECT population FROM marts.fct_country_year WHERE country_code = 'SDN' AND year = 2005"

    assert notes("What was Sudan's population in 2005?", sql=sql) == []
    assert notes("What was Sudan's inflation in 2005?", sql=sql, tables=["marts.fct_economic_indicator"]) == []


def test_finds_the_country_and_the_year_in_the_query():
    sql = "SELECT sum(exports_usd) FROM marts.fct_country_year WHERE subregion_name = 'Northern Africa' AND year = 2010"

    assert "South Sudan" in notes("And the whole region?", sql=sql)[0]


@pytest.mark.parametrize("condition", ["country_code = 'SDN'", "country_name = 'Sudan'"])
def test_works_in_any_language_because_the_query_is_english(condition):
    sql = f"SELECT exports_usd FROM marts.fct_country_year WHERE {condition} AND year = 2010"

    assert "South Sudan" in notes("Quais foram as exportações do Sudão em 2010?", "O Sudão exportou...", sql)[0]
