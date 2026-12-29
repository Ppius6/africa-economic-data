import pytest

from agent.database import QueryResult
from agent.figures import results_behind, unsupported_figures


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
