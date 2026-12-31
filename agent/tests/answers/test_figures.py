import pytest

from agent.answers.figures import misattributed_figures, results_behind, unsupported_figures
from agent.data.database import QueryResult


def check(answer, *cells, question="", source_tables=("marts.fct_bilateral_trade",)):
    result = QueryResult(status="ok", rows=[list(cells)], source_tables=list(source_tables))
    return unsupported_figures(answer, [result], question)


@pytest.mark.parametrize("answer, cell", [
    ("US$88.2 billion", 88203871804.9),
    ("US$88.2 billion", 88203.9),
    ("US$88.2 billion", 88.2),
    ("about US$1.7 billion", 1686.7),
    ("US$773 million", 772_900_000),
    ("US$288 million", 0.288),
    ("roughly US$19,400 per person", 19449.3),
    ("57,532,493 people", 57532493.0),
    ("down 6.7%", -6.71),
    ("6.7 percent", 6.71),
    ("chapter 71", "71"),
    ("63 years", [62.8]),
])
def test_accepts_a_figure_that_a_query_returned(answer, cell):
    assert check(answer, cell) == []


@pytest.mark.parametrize("answer, cell, flagged", [
    ("US$89.9 billion", 88203871804.9, ["$89.9 billion"]),
    ("US$1,380.6 billion", 1360.6, ["$1,380.6 billion"]),
    ("up 35%", 32.3, ["35%"]),
    ("about 90%", 88.2, ["90%"]),
    ("5%", 7.0, ["5%"]),
    ("63 years", 58.1, ["63"]),
    ("US$5 billion", None, ["$5 billion"]),
])
def test_flags_a_figure_that_no_query_returned(answer, cell, flagged):
    assert check(answer, cell) == flagged


@pytest.mark.parametrize("answer", [
    "From 2010 to 2023, and 2010–2023",
    "The top 5 partners, on 29 December",
    "All 54 African countries",
    "CO2 and H6",
    "per 1,000 live births, or per 100 people",
])
def test_ignores_numbers_that_are_not_figures(answer):
    assert check(answer) == []


def test_ignores_numbers_from_the_question():
    assert check("No country is above 250 million.", question="Which countries have over 250 million people?") == []


def test_a_query_without_a_table_supports_nothing():
    assert check("up 32.2%", 32.2, source_tables=()) == ["32.2%"]


def test_finds_the_results_that_the_figures_come_from():
    def result(*row, status="ok", tables=("marts.fct_bilateral_trade",)):
        return QueryResult(status, rows=[list(row)], source_tables=list(tables))
    lookup, exports, typed_in = result("KEN", 1990), result("Kenya", 88.2), result(88.2, tables=())

    assert results_behind("It was US$88.2 billion in 2023.", [lookup, exports, typed_in, exports]) == [exports]
    assert results_behind("Kenya and Ghana.", [exports, lookup, QueryResult("error")]) == [lookup]
    assert results_behind("Kenya and Ghana.", []) == []


@pytest.mark.parametrize("answer, cell", [("US$897.0 million", 0.897), ("US$289 million", 0.288), ("US$6,200 million", 6.3)])
def test_a_smaller_unit_may_not_add_detail_or_change_the_amount(answer, cell):
    assert check(answer, cell) != []


def result(columns, *rows):
    return QueryResult("ok", columns=columns, rows=[list(row) for row in rows], source_tables=["marts.x"])


@pytest.mark.parametrize("answer, column, cell, is_supported", [
    ("US$8.7 billion", "exports_usd_billion", 8.7, True),
    ("US$8.7 million", "exports_usd_billion", 8.7, False),
    ("US$288 million", "exports_usd_billion", 0.288, True),
    ("US$288.4 million", "exports_usd_billion", 0.2884, False),  # It adds detail.
    ("US$8.7 billion", "exports_usd_2023", 8_702_000_000, True),
    ("US$8.7 billion", "total", 8.7, True),  # The column does not say its unit.
    ("60.6 million", "population_million", 60_562_381, False),  # The column's name is wrong.
    ("8.7%", "exports_usd_billion", 8.7, False),
    ("8.7%", "share_percent", 8.7, True),
    ("US$8.7 billion", "share_percent", 8.7, False),
])
def test_compares_the_unit_with_the_column(answer, column, cell, is_supported):
    assert (unsupported_figures(answer, [result([column], [cell])], "") == []) == is_supported


@pytest.mark.parametrize("answer, is_supported", [
    ("23,07 millions d'habitants", True),
    ("23,9 millions d'habitants", False),
    ("23 070 000 habitants", True),
    ("23 900 000 habitants", False),
    ("23,07 millones", True),
])
def test_reads_numbers_in_other_languages(answer, is_supported):
    assert (unsupported_figures(answer, [result(["population_million"], [23.07])], "") == []) == is_supported


TRADE = result(["country", "exports_usd_billion"], ["Kenya", 8.7], ["Egypt, Arab Rep.", 42.1], ["USA", 5.85], ["Ghana", 16.4])


@pytest.mark.parametrize("answer", [
    "Kenya exported US$8.7 billion, and Egypt US$42.1 billion.",
    "Kenya came next. Its exports were US$8.7 billion.",
    "Kenya was behind the United States, at US$5.85 billion.",
    "The largest exporter reached US$42.1 billion.",
])
def test_accepts_a_figure_with_its_own_country(answer):
    assert misattributed_figures(answer, [TRADE], "") == []


def test_flags_a_figure_given_to_another_country():
    assert misattributed_figures("In 2023 Ghana exported US$8.7 billion.", [TRADE], "") == [
        "$8.7 billion (this belongs to Kenya, not Ghana)"]


def test_a_total_belongs_to_no_country():
    total = result(["exports_usd_billion"], [8.7])

    assert misattributed_figures("With Ghana, they exported US$8.7 billion.", [TRADE, total], "") == []


@pytest.mark.parametrize("answer, value", [
    ("Les exportations sont passées à 11,085 milliards de dollars", 11.085),
    ("As exportações foram de US$ 1.234 milhões", 1234.0),
    ("As exportações cresceram 1,2 milhão de dólares", 1.2),
    ("As exportações foram de US$ 1.234,5 milhões", 1234.5),
    ("La población es de 57.532.493 habitantes", 57532493.0),
])
def test_reads_commas_and_full_stops_the_other_way_round_in_other_languages(answer, value):
    unit = "usd_billion" if "milliards" in answer else "population" if "población" in answer else "usd_million"

    assert unsupported_figures(answer, [one_value(unit, value)], "") == []
    assert unsupported_figures(answer, [one_value(unit, value * 1.1)], "") != []


def test_a_comma_in_english_only_separates_thousands():
    assert unsupported_figures("Exports were US$11,085 billion", [one_value("usd_billion", 11.085)], "") != []


def one_value(column, value):
    return QueryResult(status="ok", columns=[column], rows=[[value]], source_tables=["marts.fct_country_year"])


@pytest.mark.parametrize(("answer", "table", "is_supported"), [
    ("A visa on arrival counts 80%, and visa-free entry counts fully.", "marts.fct_visa_openness", True),
    ("A visa on arrival counts 0.8.", "marts.fct_visa_openness", True),
    ("Un visa à l'arrivée compte pour 80 %.", "marts.fct_visa_openness", True),
    ("A visa on arrival counts 70%.", "marts.fct_visa_openness", False),
    ("Kenya lets 80% in without a visa. Others get a visa on arrival.", "marts.fct_visa_openness", False),
    ("On arrival, 80% of the goods were taxed.", "marts.fct_bilateral_trade", False),
])
def test_accepts_the_weight_of_a_visa_on_arrival_only_where_it_is_meant(answer, table, is_supported):
    found = QueryResult(status="ok", columns=["openness_score"], rows=[[0.962]], source_tables=[table])

    assert (unsupported_figures(answer, [found], "") == []) == is_supported


def test_accepts_the_number_of_other_african_countries():
    assert unsupported_figures("It covers the 53 other African nationalities.", [one_value("percent", 96.2)], "") == []
    assert unsupported_figures("It lets 53% in.", [one_value("percent", 96.2)], "") == ["53%"]
