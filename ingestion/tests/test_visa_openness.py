import pytest

from config import AFRICA_ISO3
from visa_openness import pipeline
from visa_openness.client import VisaReportFetchError, _page_texts, find_scores
from visa_openness.loader import check_score, land_scores, with_country_codes
from visa_openness.reports import COUNTRY_CODES, plain_name
from visa_openness import client, pipeline
from wdi.loader import IncompleteLoadError

PAGE = """Country No visa Visa on arrival Visa required* Score Rank
The Gambia 53 0 0 1.000 1
Sierra Leone 15 35 3 0. 811 10
Côte d'Ivoire 22 0 31 0.415 22
Western Sahara
48"""


def line(name="Kenya", no_visa="51", on_arrival="0", required="2", score="0.962"):
    return {"country_name": name, "no_visa": no_visa, "visa_on_arrival": on_arrival,
            "visa_required": required, "score": score, "rank": "5"}


def test_finds_the_table_among_the_other_pages():
    found = find_scores(["Kenya 51 0 2 0.962 5", PAGE, "Ghana climbed to 5th place."])

    assert [(row["country_name"], row["score"], row["rank"]) for row in found] == [
        ("The Gambia", "1.000", "1"), ("Sierra Leone", "0.811", "10"), ("Côte d'Ivoire", "0.415", "22")]


def test_a_report_without_a_table_gives_nothing():
    assert find_scores(["Foreword"]) == find_scores([]) == []


def test_a_file_that_is_no_pdf_is_refused():
    with pytest.raises(VisaReportFetchError, match="not a readable PDF"):
        _page_texts(b"<html>Not found</html>")

def test_downloads_a_report_only_once(monkeypatch, tmp_path):
    downloads = []
    monkeypatch.setattr(client, "REPORTS_FOLDER", tmp_path / "files")
    monkeypatch.setattr(client, "_download", lambda name: downloads.append(name) or b"the report")
    monkeypatch.setattr(client, "_page_texts", lambda pdf: [pdf.decode()])

    assert client._read_report("2026.pdf") == client._read_report("2026.pdf") == ["the report"]
    assert downloads == ["2026.pdf"]


def test_does_not_keep_a_broken_download(monkeypatch, tmp_path):
    monkeypatch.setattr(client, "REPORTS_FOLDER", tmp_path)
    monkeypatch.setattr(client, "_download", lambda name: b"<html>Not found</html>")

    with pytest.raises(VisaReportFetchError):
        client._read_report("2026.pdf")
    assert list(tmp_path.iterdir()) == []

@pytest.mark.parametrize("name, code", [
    ("Côte d’Ivoire", "CIV"), ("São tome et Principe", "STP"), ("Guinea Bissau", "GNB"), ("Guinea", "GIN"),
    ("eSwatini (Swaziland)", "SWZ"), ("Congo, Republic", "COG"), ("Congo, Democratic Republic", "COD")])
def test_reads_the_different_spellings(name, code):
    assert with_country_codes("test", [line(name)])[0][0] == code


def test_every_country_has_a_name():
    assert set(COUNTRY_CODES.values()) == AFRICA_ISO3
    assert all(plain_name(name) == name for name in COUNTRY_CODES)


def test_leaves_out_western_sahara_but_refuses_an_unknown_name():
    assert with_country_codes("test", [line("Western Sahara")]) == []
    with pytest.raises(IncompleteLoadError, match="atlantis"):
        with_country_codes("test", [line("Atlantis")])


@pytest.mark.parametrize("right", [
    line(), line("Ghana", "29", "22", "2", "0.879"), line("DRC", "6", "6", "88", "0.100")])
def test_accepts_a_score_that_matches_its_counts(right):
    check_score("test", right)


@pytest.mark.parametrize("wrong", [line(score="0.692"), line(no_visa="15"), line(no_visa="5", required="48")])
def test_refuses_a_misread_number(wrong):
    with pytest.raises(IncompleteLoadError, match="Kenya"):
        check_score("test", wrong)


def test_a_missing_country_stops_the_load_before_the_database():
    with pytest.raises(IncompleteLoadError, match="missing"):
        land_scores(None, 2026, [line()])


def test_one_failed_report_does_not_stop_the_others(monkeypatch):
    class Connection:
        def rollback(self): pass
        def close(self): pass

    def fetch(year):
        if year == 2025:
            raise VisaReportFetchError("no answer")
        return []

    landed = []
    monkeypatch.setattr(pipeline, "connect", Connection)
    monkeypatch.setattr(pipeline, "ensure_raw_tables", lambda conn: None)
    monkeypatch.setattr(pipeline, "fetch_scores", fetch)
    monkeypatch.setattr(pipeline, "land_scores", lambda conn, year, lines: landed.append(year))

    with pytest.raises(RuntimeError, match="2025"):
        pipeline.run([2024, 2025, 2026])
    assert landed == [2024, 2026]
