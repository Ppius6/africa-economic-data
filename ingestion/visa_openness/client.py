"""Downloads the Africa Visa Openness reports and reads the country scores from their PDF files."""
import io
import re
import time

import requests
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from pathlib import Path

from .reports import BASE_URL, REPORT_FILES

MAX_RETRIES = 4
BACKOFF_BASE_SECONDS = 2
REQUEST_TIMEOUT = (10, 120)  # Seconds to connect, and to wait for data.
# Copies of the reports, in case the website moves or removes one. Git ignores this folder,
# because the reports are copyrighted.
REPORTS_FOLDER = Path(__file__).parent / "files"
# One line of the table, such as "Kenya 51 0 2 0.962 5". Some lines have a space inside the
# score, such as "Sierra Leone 15 35 3 0. 811 10".
SCORE_LINE = re.compile(
    r"^(?P<country_name>[^\d\n]+?) +(?P<no_visa>\d+) +(?P<visa_on_arrival>\d+) +(?P<visa_required>\d+)"
    r" +(?P<score>[01]\. ?\d{3}) +(?P<rank>\d+) *$", re.MULTILINE)


class VisaReportFetchError(RuntimeError):
    """A report could not be downloaded or opened."""


def fetch_scores(year: int) -> list[dict]:
    """Returns the lines of the score table in the report of that year."""
    return find_scores(_read_report(REPORT_FILES[year]))


def find_scores(page_texts: list[str]) -> list[dict]:
    """Returns the score lines from the page that has the most of them, because its number changes every year.

    The values stay as text, as they are in the report. Only the space inside a score is removed.
    """
    tables = [[match.groupdict() for match in SCORE_LINE.finditer(text)] for text in page_texts]
    table = max(tables, key=len, default=[])
    return [{**line, "score": line["score"].replace(" ", "")} for line in table]

def _read_report(file_name: str) -> list[str]:
    """Returns the text of each page. It downloads the report only if there is no local copy yet."""
    local_copy = REPORTS_FOLDER / file_name
    if local_copy.exists():
        return _page_texts(local_copy.read_bytes())

    pdf = _download(file_name)
    texts = _page_texts(pdf)  # This comes before saving, so that a broken download is never kept.
    REPORTS_FOLDER.mkdir(exist_ok=True)
    local_copy.write_bytes(pdf)
    return texts
    
def _download(file_name: str) -> bytes:
    url = f"{BASE_URL}/{file_name}"
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(url, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            return response.content
        except requests.RequestException as exc:
            print(f"  attempt {attempt}/{MAX_RETRIES} failed ({exc})")
            if attempt == MAX_RETRIES:
                raise VisaReportFetchError(f"Failed after {MAX_RETRIES} attempts: {url}") from exc
            time.sleep(BACKOFF_BASE_SECONDS ** attempt)


def _page_texts(pdf: bytes) -> list[str]:
    try:
        return [page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages]
    except PyPdfError as exc:  # For example, a web page with an error message instead of a report.
        raise VisaReportFetchError(f"The file is not a readable PDF: {exc}") from exc
