"""Finds figures in an answer that no query returned.

The model copies figures from query results into its answer, and it sometimes copies one
wrongly or works one out in its head. This check compares each figure with the results. It
cannot tell when a real figure is given for the wrong year or country.
"""
import re
from collections.abc import Iterable

from agent.database import QueryResult

# A number, with its currency sign before it or its unit after it. Digits inside a word, as
# in CO2, are skipped, and so is the base of a rate, as in "per 1,000 live births".
FIGURE = re.compile(
    r"(?P<currency>\$\s?)?"
    r"(?<![A-Za-z\d.,])(?<!per )(?P<number>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<unit>\s?(?:%|percent|per cent|thousand|million|billion|trillion|bn))?",
    re.IGNORECASE,
)

# A query may return dollars, and the answer may give millions or billions.
SCALES = (1, 1e3, 1e6, 1e9, 1e12)
# Whole numbers up to this one, without a unit, are ranks, counts and days of the month.
LARGEST_PLAIN_COUNT = 31
# The instructions and descriptions give this number to the model.
AFRICAN_COUNTRIES = 54


def unsupported_figures(answer: str, results: Iterable[QueryResult], question: str) -> list[str]:
    """Returns the figures in the answer that match no query result, as they are written."""
    # A query without a table, such as SELECT 88.2 - 66.7, only repeats what the model typed.
    rows = [row for result in results if result.source_tables for row in result.rows]
    values = [abs(value) for row in rows for value in _numbers(row)]
    in_question = {match["number"] for match in FIGURE.finditer(question)}

    return [
        match[0].strip()
        for match in FIGURE.finditer(answer)
        if match["number"] not in in_question
        and not _is_year_or_count(match)
        and not _matches_any(match["number"], values)
    ]


def results_behind(answer: str, results: Iterable[QueryResult]) -> list[QueryResult]:
    """Returns the results that the answer's figures come from, for the page to show.

    The model also runs queries to look something up, and showing those would confuse people.
    """
    with_data = [result for result in results if result.status == "ok" and result.source_tables]
    figures = [match["number"] for match in FIGURE.finditer(answer) if not _is_year_or_count(match)]
    used = []
    for result in with_data:
        values = [abs(value) for row in result.rows for value in _numbers(row)]
        is_repeat = result in used  # The model sometimes runs the same query twice.
        if not is_repeat and any(_matches_any(figure, values) for figure in figures):
            used.append(result)
    # An answer such as a list of countries has no figures. The last query usually led to it.
    return used or with_data[-1:]


def has_figures(answer: str) -> bool:
    """True if the answer gives any number other than a year or a small count."""
    return any(not _is_year_or_count(match) for match in FIGURE.finditer(answer))


def starts_with_percentage(answer: str) -> bool:
    """True if the first figure, other than a year or a small count, is a percentage."""
    first = next((match for match in FIGURE.finditer(answer) if not _is_year_or_count(match)), None)
    return first is not None and (first["unit"] or "").strip().lower() in ("%", "percent", "per cent")


def states_value(answer: str, value: float) -> bool:
    """True if the answer gives this value, rounded or in thousands, millions or billions."""
    return any(
        _matches_any(match["number"], [abs(value)])
        for match in FIGURE.finditer(answer)
        if not _is_year_or_count(match) or int(match["number"]) == value
    )


def _numbers(cell) -> list[float]:
    if isinstance(cell, list):
        return [number for item in cell for number in _numbers(item)]
    try:
        return [float(cell)]  # Codes such as HS chapter '10' arrive as text.
    except (TypeError, ValueError):
        return []


def _is_year_or_count(match: re.Match) -> bool:
    number = match["number"]
    if match["currency"] or match["unit"] or not number.isdigit():
        return False
    count = int(number)
    return count <= LARGEST_PLAIN_COUNT or count == AFRICAN_COUNTRIES or 1900 <= count <= 2100


def _matches_any(number: str, values: list[float]) -> bool:
    """Compares at the precision the answer uses, so 1.7 matches 1686.7 million."""
    figure = float(number.replace(",", ""))
    tolerance = 0.5 * _precision(number) + 1e-9
    if any(abs(value / scale - figure) <= tolerance for value in values for scale in SCALES):
        return True
    # A query may also return 0.288 billion, and the answer may call it 288 million. With decimals,
    # as in 288.4 million, the answer would claim more than the query gave.
    return "." not in number and any(abs(value * 1e3 - figure) <= tolerance for value in values if value < 1)


def _precision(number: str) -> float:
    if "." in number:
        return 10.0 ** -len(number.split(".")[1])
    digits = number.replace(",", "")
    trailing_zeros = len(digits) - len(digits.rstrip("0"))
    # 19,400 is rounded to hundreds, but 90 should still mean 90.
    return 10.0 ** trailing_zeros if len(digits) > 3 else 1.0
