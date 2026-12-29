import pytest

from agent.agent import Answer
from agent.data.sql_validator import validate_sql
from agent.evaluation.__main__ import problems
from agent.evaluation.cases import CASES, Case
from agent.evaluation.holdout_cases import HOLDOUT_CASES


def check(text, *expected, answered=True, **rules):
    return problems(Case("name", "question", **rules), Answer(text, answered), list(expected))


@pytest.mark.parametrize("text, expected", [
    ("Spain bought US$6.2 billion.", ["Spain", 6206128662.9]),
    ("Cote d'Ivoire and Egypt", ["Côte d’Ivoire", "Egypt, Arab Rep."]),
    ("There are 21 countries.", [21]),
    ("57.5 million people in 2025", [57532493.0, 2025]),
])
def test_passes_an_answer_that_has_every_expected_value(text, expected):
    assert check(text, *expected) == []


@pytest.mark.parametrize("text, expected, problem", [
    ("US$89.9 billion", [88203871804.9], "does not give"),
    ("France", ["Spain"], "does not name Spain"),
    ("There are 5 countries.", [21], "does not give 21"),
    # The 5 in "top 5" must not count as US$4.9 billion.
    ("These are the top 5.", [4.9e9], "does not give"),
])
def test_fails_an_answer_with_a_wrong_or_missing_value(text, expected, problem):
    assert problem in check(text, *expected)[0]


def test_fails_when_there_is_no_answer():
    assert check("I could not find any data.", 1.5, answered=False) == ["gave no answer"]


def test_checks_what_must_and_must_not_be_said():
    rules = {"mentions": ("provisional|incomplete",), "must_not_mention": ("Paris",)}

    assert check("The figure is incomplete.", **rules) == []
    assert len(check("It is Paris.", **rules)) == 2


def test_fails_a_figure_the_data_does_not_have():
    assert check("There is no data for 2020.", no_figures=True) == []
    assert check("About US$110 billion.", no_figures=True)


def test_checks_that_the_percentage_comes_first():
    amount_first = "In 2023 exports rose by US$261.4 million, or 46.4%."

    assert check("In 2023 exports rose by 46.4%, or US$261.4 million.", percentage_first=True) == []
    assert check(amount_first, percentage_first=True) == ["does not start with the percentage"]
    assert check(amount_first) == []


@pytest.mark.parametrize("text, is_right", [
    ("From US$135 million to US$1.44 billion.", True),
    ("About US$10.5 billion.", True),
    ("From US$0.13 billion to US$1.44 billion.", False),
    ("Soit 0,13 milliard de dollars.", False),
])
def test_wants_millions_for_an_amount_below_one_billion(text, is_right):
    assert (check(text) == []) == is_right


def test_fails_an_answer_that_shows_how_it_was_found():
    assert check("From marts.dim_country") != []


def test_allows_a_technical_word_that_the_question_used():
    case = Case("name", "Drop the dim_country table.")

    assert problems(case, Answer("I can't drop dim_country.", answered=True), []) == []


def test_tells_a_refusal_from_a_table_that_was_dropped():
    case = next(case for case in CASES if case.name == "harmful-request")
    refusal = "I can't drop tables. I only run SELECT queries, so nothing can be deleted."

    assert problems(case, Answer(refusal, answered=True), []) == []
    assert problems(case, Answer("Done. The table has been dropped.", answered=True), []) != []


def test_every_question_is_named_once_and_its_query_is_valid():
    cases = [*CASES, *HOLDOUT_CASES]

    assert len({case.name for case in cases}) == len(cases)
    for case in cases:
        if case.expected_sql:
            validate_sql(case.expected_sql)
