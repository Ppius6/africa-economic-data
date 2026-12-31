"""Checks the scores of one visa openness report and lands them in the Postgres raw schema."""
from datetime import datetime, timezone
import json

from psycopg2.extras import execute_values

from config import AFRICA_ISO3
from wdi.loader import IncompleteLoadError, check_ids_complete

from .reports import COUNTRY_CODES, OUT_OF_SCOPE, plain_name

# The index gives a visa on arrival 80% of the weight of visa-free entry.
VISA_ON_ARRIVAL_WEIGHT = 0.8
SCORE_TOLERANCE = 0.001
# The 2016 report gives whole percentages instead of numbers of countries, which is less exact.
PERCENTAGE_SCORE_TOLERANCE = 0.01


def with_country_codes(label: str, lines: list[dict]) -> list[tuple[str, dict]]:
    """Pairs each line with its ISO3 code, and leaves out the areas that are out of scope."""
    named = [(plain_name(line["country_name"]), line) for line in lines]
    unknown = sorted({name for name, _ in named} - COUNTRY_CODES.keys() - OUT_OF_SCOPE)
    if unknown:
        raise IncompleteLoadError(f"{label}: unknown country names {unknown}; add them to COUNTRY_CODES")
    return [(COUNTRY_CODES[name], line) for name, line in named if name not in OUT_OF_SCOPE]


def check_score(label: str, line: dict) -> None:
    """Works the score out again, so that a number misread from the PDF is not saved."""
    no_visa, on_arrival, required = (int(line[key]) for key in ("no_visa", "visa_on_arrival", "visa_required"))
    total = no_visa + on_arrival + required
    if total not in (53, 54, 100):  # The other countries, those and Western Sahara, or percentages.
        raise IncompleteLoadError(f"{label}: {line['country_name']} adds up to {total}; keeping existing rows")

    expected = (no_visa + VISA_ON_ARRIVAL_WEIGHT * on_arrival) / total
    tolerance = PERCENTAGE_SCORE_TOLERANCE if total == 100 else SCORE_TOLERANCE
    if abs(expected - float(line["score"])) > tolerance:
        raise IncompleteLoadError(
            f"{label}: {line['country_name']} has score {line['score']}, but its counts give {expected:.3f}; "
            "keeping existing rows")


def ensure_raw_tables(conn):
    with conn.cursor() as cur:
        cur.execute("""
            CREATE SCHEMA IF NOT EXISTS raw;
            CREATE TABLE IF NOT EXISTS raw.visa_openness_raw (
                report_year INTEGER NOT NULL,
                country_code TEXT NOT NULL,
                raw_record JSONB NOT NULL,
                ingested_at TIMESTAMPTZ NOT NULL
            );
        """)
    conn.commit()


def land_scores(conn, report_year: int, lines: list[dict]):
    """Replaces the rows of one report in a single transaction."""
    label = f"visa openness {report_year}"
    records = with_country_codes(label, lines)
    check_ids_complete(label, [code for code, _ in records], AFRICA_ISO3)
    for _, line in records:
        check_score(label, line)

    ingested_at = datetime.now(timezone.utc)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM raw.visa_openness_raw WHERE report_year = %s", (report_year,))
        execute_values(
            cur,
            "INSERT INTO raw.visa_openness_raw (report_year, country_code, raw_record, ingested_at) VALUES %s",
            [(report_year, code, json.dumps(line, ensure_ascii=False), ingested_at) for code, line in records],
        )
    conn.commit()
