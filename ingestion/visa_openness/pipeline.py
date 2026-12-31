"""Runs the visa openness ingestion: download the reports, land their scores in the raw schema.

Usage:
    python -m visa_openness.pipeline              # Every report.
    python -m visa_openness.pipeline 2025 2026    # Only the reports of these years.
"""
import sys

from db import connect
from wdi.loader import IncompleteLoadError

from .client import VisaReportFetchError, fetch_scores
from .loader import ensure_raw_tables, land_scores
from .reports import REPORT_FILES


def run(years: list[int] | None = None):
    """Loads each report. If one fails, its existing rows stay as they are and the run moves on."""
    years = years or list(REPORT_FILES)
    conn = connect()
    skipped = []
    try:
        ensure_raw_tables(conn)
        for year in years:
            print(f"Loading the {year} report...")
            try:
                land_scores(conn, year, fetch_scores(year))
                print("  landed")
            except (VisaReportFetchError, IncompleteLoadError) as exc:
                conn.rollback()
                print(f"  SKIPPED: {exc}")
                skipped.append(str(year))
    finally:
        conn.close()

    if skipped:
        raise RuntimeError(f"Raw table not refreshed for {len(skipped)} report(s): {', '.join(skipped)}")
    print("Done.")


if __name__ == "__main__":
    chosen = [int(year) for year in sys.argv[1:]]
    unknown = set(chosen) - REPORT_FILES.keys()
    if unknown:
        sys.exit(f"no report for {sorted(unknown)}; there is one for each year from "
                 f"{min(REPORT_FILES)} to {max(REPORT_FILES)}")
    run(chosen)
