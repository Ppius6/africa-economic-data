"""Finds figures in an answer that the query results do not support.

The model copies figures from query results into its answer. It sometimes copies one wrongly,
works one out in its head, or writes million for billion, and it can give one country's figure
to another. This check compares each figure with the results. It still cannot tell when a real
figure is given for the wrong year, or when the words around it are wrong.
"""
import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import lru_cache

from agent.answers.language import is_english
from agent.data.database import QueryResult

PERCENT = "percent"
# What a unit stands for, in an answer or at the end of a column name. An answer may also be in
# French, Spanish or Portuguese.
UNIT_WORDS = {
    PERCENT: ("%", "percent", "per cent", "pour cent", "por ciento", "por cento", "pct"),
    1e3: ("thousand", "mille", "mil"),
    1e6: ("million", "millions", "millón", "millones", "milhão", "milhões", "mn"),
    1e9: ("billion", "billions", "milliard", "milliards", "mil millones", "bilhão", "bilhões", "bn"),
    1e12: ("trillion", "trillions"),
}
UNITS = {word: unit for unit, words in UNIT_WORDS.items() for word in words}
_UNIT = "|".join(rf"{re.escape(word)}(?!\w)" for word in sorted(UNITS, key=len, reverse=True))

# A number, with its currency sign before it or its unit after it. Digits inside a word, as
# in CO2, are skipped, and so is the base of a rate, as in "per 1,000 live births". Thousands
# are written 1,551 or 1 551, and decimals 23.07 or, in many languages, 23,07. Some languages also
# write 57.532.493 and 1.234,5.
FIGURE = re.compile(
    r"(?P<currency>\$\s?)?"
    r"(?<![A-Za-z\d.,])(?<!per )"
    r"(?P<number>\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:\.\d{3}){2,}|\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)(?:,\d+)?|\d+(?:[.,]\d+)?)"
    rf"(?P<unit>[\s\u00a0\u202f]?(?:{_UNIT}))?",
    re.IGNORECASE,
)

# A query may return dollars, and the answer may give millions or billions.
SCALES = (1, 1e3, 1e6, 1e9, 1e12)
# Whole numbers up to this one, without a unit, are ranks, counts and days of the month.
LARGEST_PLAIN_COUNT = 31
# The instructions and descriptions give this number to the model.
AFRICAN_COUNTRIES = 54
# A visa on arrival counts this much in the visa openness score. The table's description says so.
ARRIVAL_WEIGHT = {("80", PERCENT), ("0.8", None)}
ARRIVAL = re.compile(r"arriv|llegada|chegada", re.IGNORECASE)

COUNTRY_COLUMN = re.compile(r"country|area|exporter|importer|partner|buyer|customer|supplier|seller", re.IGNORECASE)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
# Other names for a country that the data writes in its own way.
OTHER_NAMES = {
    "usa": ("united states", "u.s."), "united kingdom": ("uk", "britain"), "united arab emirates": ("uae", "emirates"),
    "united rep. of tanzania": ("tanzania",), "rep. of korea": ("south korea", "korea"), "viet nam": ("vietnam",),
    "turkiye": ("turkey",), "russian federation": ("russia",), "cote d'ivoire": ("ivory coast",),
    "cabo verde": ("cape verde",), "dem. rep. of the congo": ("congo", "drc"), "congo, dem. rep.": ("congo", "drc"),
    "central african rep.": ("central african republic",), "eswatini": ("swaziland",),
}


@dataclass(frozen=True)
class Value:
    """A number from a query result, with what its column and its row say about it."""
    number: float
    unit: str | float | None = None  # PERCENT, or what one unit is worth, such as 1e9 for billions.
    countries: tuple[str, ...] = ()


def unsupported_figures(answer: str, results: Iterable[QueryResult], question: str) -> list[str]:
    """Returns the figures in the answer that match no query result, as they are written."""
    values = _values(results)
    has_visa_scores = any(table.endswith("fct_visa_openness") for result in results for table in result.source_tables)
    return [figure[0].strip() for figure in _figures(answer, question)
            if not any(_matches(figure, value) for value in values)
            and not (has_visa_scores and _is_arrival_weight(figure))]


def misattributed_figures(answer: str, results: Iterable[QueryResult], question: str) -> list[str]:
    """Returns the figures that belong to another country than the one their sentence names.

    It says nothing when it cannot be sure: when the sentence names no country from the results,
    or when a row with the figure names no country.
    """
    values = _values(results)
    all_countries = {country for value in values for country in value.countries}
    found = []
    for sentence in SENTENCE_END.split(answer):
        named = {country for country in all_countries if _is_named(country, sentence)}
        if not named:
            continue
        for figure in _figures(sentence, question):
            owners = [value.countries for value in values if _matches(figure, value)]
            if owners and all(owners) and not any(named.intersection(countries) for countries in owners):
                found.append(f"{figure[0].strip()} (this belongs to {owners[0][0]}, not {sorted(named)[0]})")
    return found


def results_behind(answer: str, results: Iterable[QueryResult]) -> list[QueryResult]:
    """Returns the results that the answer's figures come from, for the page to show.

    The model also runs queries to look something up, and showing those would confuse people.
    """
    with_data = [result for result in results if result.status == "ok" and result.source_tables]
    figures = list(_figures(answer))
    used = []
    for result in with_data:
        values = _values([result])
        is_repeat = result in used  # The model sometimes runs the same query twice.
        if not is_repeat and any(_matches(figure, value) for figure in figures for value in values):
            used.append(result)
    # An answer such as a list of countries has no figures. The last query usually led to it.
    return used or with_data[-1:]


def has_figures(answer: str) -> bool:
    """True if the answer gives any number other than a year or a small count."""
    return any(True for _ in _figures(answer))


def starts_with_percentage(answer: str) -> bool:
    """True if the first figure, other than a year or a small count, is a percentage."""
    first = next(_figures(answer), None)
    return first is not None and _unit_of(first) == PERCENT


def states_value(answer: str, value: float) -> bool:
    """True if the answer gives this value, rounded or in thousands, millions or billions."""
    return any(
        _matches(figure, Value(abs(value)))
        for figure in FIGURE.finditer(answer)
        if not _is_year_or_count(figure) or int(figure["number"]) == value
    )


def _figures(text: str, question: str = "") -> Iterator[re.Match]:
    """Yields the figures in the text, without years, small counts and numbers from the question."""
    in_question = {match["number"] for match in FIGURE.finditer(question)}
    return (match for match in FIGURE.finditer(text)
            if match["number"] not in in_question and not _is_year_or_count(match))


def _values(results: Iterable[QueryResult]) -> list[Value]:
    values = []
    for result in results:
        # A query without a table, such as SELECT 88.2 - 66.7, only repeats what the model typed.
        if not result.source_tables:
            continue
        columns = result.columns or [""] * max(map(len, result.rows), default=0)
        for row in result.rows:
            countries = tuple(cell for column, cell in zip(columns, row)
                              if COUNTRY_COLUMN.search(column) and isinstance(cell, str) and len(cell) > 3)
            values += [Value(abs(number), _column_unit(column), countries)
                       for column, cell in zip(columns, row) for number in _numbers(cell)]
    return values


def _column_unit(column: str) -> str | float | None:
    """Reads the unit at the end of a column name, such as exports_usd_billion or gdp_usd_2023."""
    words = re.sub(r"_(19|20)\d\d$", "", column.lower()).split("_")
    if words[-1] in ("usd", "people"):
        return 1.0
    return UNITS.get(words[-1])


def _numbers(cell) -> list[float]:
    if isinstance(cell, list):
        return [number for item in cell for number in _numbers(item)]
    try:
        return [float(cell)]  # Codes such as HS chapter '10' arrive as text.
    except (TypeError, ValueError):
        return []


def _is_arrival_weight(figure: re.Match) -> bool:
    is_weight = any((number, _unit_of(figure)) in ARRIVAL_WEIGHT for number in _readings(figure))
    return is_weight and ARRIVAL.search(_sentence_with(figure)) is not None


def _sentence_with(figure: re.Match) -> str:
    before = SENTENCE_END.split(figure.string[:figure.start()])[-1]
    after = SENTENCE_END.split(figure.string[figure.start():])[0]
    return before + after


def _is_year_or_count(match: re.Match) -> bool:
    number = match["number"]
    if match["currency"] or match["unit"] or not number.isdigit():
        return False
    count = int(number)
    return count <= LARGEST_PLAIN_COUNT or count in (AFRICAN_COUNTRIES, AFRICAN_COUNTRIES - 1) or 1900 <= count <= 2100


def _unit_of(figure: re.Match) -> str | float | None:
    return UNITS.get((figure["unit"] or "").strip().lower())


def _matches(figure: re.Match, value: Value) -> bool:
    return any(_number_matches(number, _unit_of(figure), value) for number in _readings(figure))


def _number_matches(text: str, unit: str | float | None, value: Value) -> bool:
    """Compares at the precision the answer uses, so 1.7 matches 1686.7 million."""
    number, tolerance = float(text), 0.5 * _precision(text) + 1e-9

    if unit is not None and value.unit is not None:
        if PERCENT in (unit, value.unit):
            return unit == value.unit and abs(value.number - number) <= tolerance
        adds_detail = unit < value.unit and "." in text
        return not adds_detail and abs(value.number * value.unit / unit - number) <= tolerance

    # Written in full: 23,070,000 for 23.07 in a column of millions.
    if unit is None and isinstance(value.unit, float) and abs(value.number * value.unit - number) <= tolerance:
        return True
    # One of the two has no unit, so any scale may be meant.
    if any(abs(value.number / scale - number) <= tolerance for scale in SCALES):
        return True
    # A query may also return 0.288 billion, and the answer may call it 288 million. With decimals,
    # as in 288.4 million, the answer would claim more than the query gave.
    return "." not in text and value.number < 1 and abs(value.number * 1e3 - number) <= tolerance


def _readings(figure: re.Match) -> list[str]:
    """Returns the numbers that the figure may stand for.

    In English, 11,085 is a whole number and 11.085 is not. French, Portuguese and Spanish may mean
    it the other way round, so in an answer that is not English both are possible.
    """
    number = figure["number"]
    if re.fullmatch(r"\d{1,3}[.,]\d{3}", number) and not _is_english(figure.string):
        return [re.sub("[.,]", ".", number), re.sub("[.,]", "", number)]
    return [_plain_number(number)]


# The check compares every figure with every value, and always for the same few texts.
_is_english = lru_cache(maxsize=256)(is_english)


def _plain_number(number: str) -> str:
    """Writes 1,551 and 1 551 as 1551, 23,07 as 23.07, and 1.234,5 as 1234.5."""
    number = re.sub(r"[ \u00a0\u202f]", "", number)
    if re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+|\d{1,3}(\.\d{3}){2,}", number):
        return number.replace(".", "").replace(",", ".")
    is_thousands = re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", number)
    return number.replace(",", "" if is_thousands else ".")


def _precision(number: str) -> float:
    if "." in number:
        return 10.0 ** -len(number.split(".")[1])
    trailing_zeros = len(number) - len(number.rstrip("0"))
    # 19,400 is rounded to hundreds, but 90 should still mean 90.
    return 10.0 ** trailing_zeros if len(number) > 3 else 1.0


def _is_named(country: str, sentence: str) -> bool:
    """True if the sentence has the country's name, or its usual name: Egypt for 'Egypt, Arab Rep.'."""
    name, text = _simplify(country), _simplify(sentence)
    names = (name, name.split(",")[0], re.sub(r" \(.*\)$", "", name), *OTHER_NAMES.get(name, ()))
    return any(re.search(rf"(?<!\w){re.escape(each)}(?!\w)", text) for each in names)


def _simplify(text: str) -> str:
    """Lower case and without accents, so that Côte and Cote are the same."""
    decomposed = unicodedata.normalize("NFKD", text.replace("’", "'"))
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()
