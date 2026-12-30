from contextlib import closing
from datetime import UTC, datetime

import pytest

from agent.agent import NO_ANSWER, NO_DATA, OUT_OF_SCOPE, UNAVAILABLE, Answer
from agent.web import question_log

ANSWER = Answer("Kenya.", answered=True, queries=["SELECT 1"], input_tokens=11_000, cached_tokens=10_000, output_tokens=200)
OFF_PEAK = 0.00015 + 0.00003 + 0.00012


@pytest.fixture(autouse=True)
def log(monkeypatch, tmp_path):
    monkeypatch.setenv("QUESTION_LOG", str(tmp_path / "new folder" / "questions.db"))
    monkeypatch.delenv("LLM_MODEL", raising=False)


@pytest.mark.parametrize("asked_at, cost", [
    (datetime(2026, 12, 29, 12, tzinfo=UTC), OFF_PEAK),
    (datetime(2026, 12, 29, 7, tzinfo=UTC), 2 * OFF_PEAK),  # A Tuesday.
    (datetime(2026, 12, 27, 7, tzinfo=UTC), OFF_PEAK),  # A Sunday.
])
def test_calculates_the_cost(asked_at, cost):
    assert question_log.cost_usd(ANSWER, asked_at) == pytest.approx(cost)


def test_does_not_guess_the_cost_of_another_model(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "another-model")

    assert question_log.cost_usd(ANSWER, datetime.now(UTC)) is None


@pytest.mark.parametrize("text, outcome", [
    (NO_DATA, "no data found"), (OUT_OF_SCOPE, "outside the data"), (UNAVAILABLE, "model not available"), (NO_ANSWER, "no reliable answer")])
def test_names_the_outcome(text, outcome):
    assert question_log.outcome_of(ANSWER) == "answered"
    assert question_log.outcome_of(Answer(text, answered=False)) == outcome


def test_reports_the_questions_and_lists_those_without_an_answer():
    assert question_log.report(7) == "No questions in the last 7 days."

    question_log.record("Which country?", False, "answered", 2.0, ANSWER)
    question_log.record("And\nin 2021?", True, "error", 4.0)

    report = question_log.report(7)
    assert "2 questions" in report and "3.0 seconds" in report
    assert "error: And in 2021?" in report
    assert "Which country?" not in report


def test_deletes_old_questions(monkeypatch):
    question_log.record("Old?", False, "answered", 1.0, ANSWER)
    with closing(question_log._connect()) as database, database:
        database.execute("UPDATE questions SET asked_at = '2020-01-01 00:00:00'")

    question_log.record("New?", False, "answered", 1.0, ANSWER)

    with closing(question_log._connect()) as database, database:
        assert database.execute("SELECT question FROM questions").fetchall() == [("New?",)]
