"""Keeps a record of each question, to see what people ask, what goes wrong and what it costs.

It is a small SQLite file, and not a ClickHouse table, so that the agent never needs the right
to write to the warehouse. It holds no names or addresses, and old questions are deleted.

Usage:
    python -m agent.web.question_log            # The last 7 days.
    python -m agent.web.question_log --days 30
"""
import argparse
import json
import logging
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agent.agent import DEFAULT_MODEL, NO_DATA, OUT_OF_SCOPE, UNAVAILABLE, Answer

logger = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).parents[2] / "logs" / "questions.db"
# The chat page tells visitors about this period.
DAYS_KEPT = 90

ANSWERED = "answered"
CREATE_TABLE = """
    CREATE TABLE IF NOT EXISTS questions (
        asked_at TEXT NOT NULL,  -- UTC
        question TEXT NOT NULL,
        is_follow_up INTEGER NOT NULL,
        outcome TEXT NOT NULL,
        answer TEXT,
        queries TEXT,            -- a JSON list
        seconds REAL NOT NULL,
        input_tokens INTEGER,
        cached_tokens INTEGER,
        output_tokens INTEGER,
        cost_usd REAL            -- NULL when the question was stopped or failed
    )
"""

# US dollars for a million tokens of DEFAULT_MODEL, outside peak hours. Peak hours cost double.
# See https://api-docs.deepseek.com/quick_start/pricing
INPUT_PRICE, CACHED_PRICE, OUTPUT_PRICE = 0.15, 0.003, 0.60
PEAK_HOURS_UTC = {1, 2, 3, 6, 7, 8, 9}  # From Monday to Friday.


def record(question: str, is_follow_up: bool, outcome: str, seconds: float, answer: Answer | None = None) -> None:
    """Saves one question. A failure here must never cost the visitor their answer."""
    now = datetime.now(UTC)
    row = (_text(now), question, is_follow_up, outcome, answer and answer.text, answer and json.dumps(answer.queries),
           round(seconds, 1), answer and answer.input_tokens, answer and answer.cached_tokens,
           answer and answer.output_tokens, answer and cost_usd(answer, now))
    try:
        with closing(_connect()) as database, database:
            database.execute(f"INSERT INTO questions VALUES ({', '.join('?' * len(row))})", row)
            database.execute("DELETE FROM questions WHERE asked_at < ?", (_text(now - timedelta(days=DAYS_KEPT)),))
    except (sqlite3.Error, OSError):
        logger.exception("The question could not be logged")


def outcome_of(answer: Answer) -> str:
    if answer.answered:
        return ANSWERED
    return {
        NO_DATA: "no data found", OUT_OF_SCOPE: "outside the data", UNAVAILABLE: "model not available",
    }.get(answer.text, "no reliable answer")


def cost_usd(answer: Answer, asked_at: datetime) -> float | None:
    if os.environ.get("LLM_MODEL", DEFAULT_MODEL) != DEFAULT_MODEL:
        return None  # The prices of another model are not known here.
    new_tokens = answer.input_tokens - answer.cached_tokens
    cost = new_tokens * INPUT_PRICE + answer.cached_tokens * CACHED_PRICE + answer.output_tokens * OUTPUT_PRICE
    is_peak = asked_at.weekday() < 5 and asked_at.hour in PEAK_HOURS_UTC
    return cost / 1_000_000 * (2 if is_peak else 1)


def report(days: int) -> str:
    since = (_text(datetime.now(UTC) - timedelta(days=days)),)
    with closing(_connect()) as database:
        count, cost, seconds = database.execute(
            "SELECT count(*), total(cost_usd), avg(seconds) FROM questions WHERE asked_at >= ?", since).fetchone()
        if count == 0:
            return f"No questions in the last {days} days."
        outcomes = database.execute(
            "SELECT outcome, count(*) FROM questions WHERE asked_at >= ? GROUP BY outcome ORDER BY 2 DESC", since)
        lines = [f"Last {days} days: {count} questions, about US${cost:.4f}, {seconds:.1f} seconds on average", ""]
        lines += [f"{number:>6}  {outcome}" for outcome, number in outcomes]
        unanswered = database.execute(
            "SELECT asked_at, outcome, question FROM questions WHERE asked_at >= ? AND outcome != ? "
            "ORDER BY asked_at DESC LIMIT 20", (*since, ANSWERED)).fetchall()
    if unanswered:
        lines += ["", "Latest questions without an answer (times in UTC):"]
        lines += [f"  {asked_at}  {outcome}: {' '.join(question.split())}" for asked_at, outcome, question in unanswered]
    return "\n".join(lines)


def _connect() -> sqlite3.Connection:
    path = Path(os.environ.get("QUESTION_LOG") or DEFAULT_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    database = sqlite3.connect(path)  # It waits up to 5 seconds while another question is being saved.
    database.execute(CREATE_TABLE)
    return database


def _text(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M:%S")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Shows what people asked, what went wrong and what it cost.")
    parser.add_argument("--days", type=int, default=7)
    print(report(parser.parse_args().days))
