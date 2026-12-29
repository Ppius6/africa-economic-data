"""Explains trade figures that cover a different territory than a reader would expect.

Some countries split up or were reported together. The figures are right, but comparing them over
such a change is misleading: much of the fall in Sudan's exports after 2011 is South Sudan leaving.
The code adds these notes, because the model often leaves them out.
"""
import re
from collections.abc import Iterable
from dataclasses import dataclass

YEAR = re.compile(r"\b(19[89]\d|20\d\d)\b")


@dataclass(frozen=True)
class Change:
    names: str  # In English, as a regular expression.
    codes: tuple[str, ...]
    subregions: tuple[str, ...]  # Whose total the change affects.
    last_year: int
    note: str


CHANGES = (
    Change(r"(?<!South )Sudan|South Sudan", ("SDN", "SSD"), ("Northern Africa", "Eastern Africa"), 2011,
           "Until its independence in July 2011, South Sudan's trade is included in Sudan's figures, so "
           "earlier years do not compare directly with later ones."),
    Change("Ethiopia|Eritrea", ("ETH", "ERI"), (), 1992,
           "Until 1992, Eritrea's trade is included in Ethiopia's figures, so earlier years do not compare "
           "directly with later ones."),
    Change("Southern Africa(?!n)|South Africa(?!n Customs)|Botswana|Eswatini|Lesotho|Namibia",
           ("ZAF", "BWA", "SWZ", "LSO", "NAM"), ("Southern Africa",), 1999,
           "Before 2000, the trade of Botswana, Eswatini, Lesotho, Namibia and South Africa was reported "
           "together, as one customs union, without the trade among the five."),
)


def coverage_notes(question: str, answer: str, queries: Iterable[str], source_tables: Iterable[str]) -> list[str]:
    """Returns the notes for an answer about trade that reaches back before one of the changes."""
    # Only trade is affected. The World Bank lists the countries separately for all years.
    if not any("trade" in table or table.endswith("fct_country_year") for table in source_tables):
        return []
    sql = "\n".join(queries)
    text = f"{question}\n{answer}"
    if "trade" not in sql and not re.search("export|import", sql, re.IGNORECASE):
        return []
    years = [int(year) for year in YEAR.findall(f"{text}\n{sql}")]

    def is_about(change: Change) -> bool:
        # The person may write in any language, but the query always has the English name or the code.
        return (re.search(rf"\b(?:{change.names})\b", f"{text}\n{sql}", re.IGNORECASE) is not None
                or any(f"'{value}'" in sql for value in (*change.codes, *change.subregions)))

    return [change.note for change in CHANGES if years and min(years) <= change.last_year and is_about(change)]
