"""Asks the agent questions with known answers and reports which it gets wrong.

This calls the real language model, so a full run costs about one or two US cents.

Usage:
    python -m agent.evaluation                       # Every question once.
    python -m agent.evaluation --repeat 3            # Three times, to find unsteady answers.
    python -m agent.evaluation inflation customs-union
    python -m agent.evaluation --holdout --repeat 5  # Questions the agent was not adjusted for.
"""
import argparse
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from agent.agent import UNAVAILABLE, Answer, answer_question, connect_to_model
from agent.answers.figures import has_figures, starts_with_percentage, states_value
from agent.data.database import connect, run_query
from agent.data.schema import describe_schema
from agent.evaluation.cases import CASES, Case
from agent.evaluation.holdout_cases import HOLDOUT_CASES

WORKERS = 6
# The person asking should never see how the answer was found.
INTERNAL_TERMS = ("marts.", "fct_", "dim_", "trade_value_usd", "DSML")

# An amount below one billion belongs in millions, or 0.135 billion is easily shown as 0.13.
SMALL_IN_BILLIONS = re.compile(r"(?<![\d.,])0[.,]\d+\s*(?:billion|milliard|mil millones|bilh)", re.IGNORECASE)


def problems(case: Case, answer: Answer, expected: list) -> list[str]:
    """Returns what is wrong with the answer. An empty list means that it passed."""
    text = _plain(" ".join([answer.text, *answer.notes]))  # A person reads the notes as well.
    found = []

    if expected and not answer.answered:
        return ["gave no answer"]
    for value in expected:
        if isinstance(value, str):
            if _plain(_short_name(value)) not in text:
                found.append(f"does not name {value}")
        elif not states_value(answer.text, value):
            found.append(f"does not give {value:,.4g}")

    for alternatives in case.mentions:
        if not any(_plain(word) in text for word in alternatives.split("|")):
            found.append(f"does not mention {alternatives}")
    # Repeating a word from the question gives nothing away.
    internal = [term for term in INTERNAL_TERMS if term not in case.question]
    for word in (*case.must_not_mention, *internal):
        if _plain(word) in text:
            found.append(f"mentions {word.strip()}")
    if case.no_figures and has_figures(answer.text):
        found.append("gives a figure that the data does not have")
    if SMALL_IN_BILLIONS.search(answer.text):
        found.append("gives an amount below one billion in billions")
    if case.percentage_first and not starts_with_percentage(answer.text):
        found.append("does not start with the percentage")
    return found


def _plain(text: str) -> str:
    """Lower case and without accents, so that Côte and Cote are the same."""
    decomposed = unicodedata.normalize("NFKD", text.replace("’", "'"))
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def _short_name(name: str) -> str:
    return name.split(",")[0]  # 'Egypt, Arab Rep.' is usually written as Egypt.


def _expected_values(database, case: Case) -> list:
    if not case.expected_sql:
        return []
    result = run_query(database, case.expected_sql)
    if result.status != "ok":
        raise RuntimeError(f"The expected answer for {case.name} failed: {result.error or 'no rows'}")
    return [value for row in result.rows for value in row]


def main() -> int:
    parser = argparse.ArgumentParser(description="Checks the agent against known answers.")
    parser.add_argument("names", nargs="*", help="only these questions")
    parser.add_argument("--repeat", type=int, default=1, help="times to ask each question")
    parser.add_argument("--holdout", action="store_true", help="use the questions in holdout_cases.py")
    options = parser.parse_args()

    all_cases = HOLDOUT_CASES if options.holdout else CASES
    unknown = set(options.names) - {case.name for case in all_cases}
    if unknown:
        parser.error(f"unknown question: {', '.join(sorted(unknown))}")
    cases = [case for case in all_cases if not options.names or case.name in options.names]

    database, model = connect(), connect_to_model()
    schema = describe_schema(database)
    expected = {case.name: _expected_values(database, case) for case in cases}

    def ask(case: Case) -> tuple[Answer, float]:
        started = time.monotonic()
        return answer_question(case.question, model, database, schema, case.history), time.monotonic() - started

    attempts = [case for case in cases for _ in range(options.repeat)]
    failed, unavailable, answers = 0, 0, []
    with ThreadPoolExecutor(WORKERS) as pool:
        for case, (answer, seconds) in zip(attempts, pool.map(ask, attempts)):
            answers.append(answer)
            if answer.text == UNAVAILABLE:  # The provider failed, so this says nothing about the agent.
                unavailable += 1
                print(f"----  {case.name}  (the model was not available)")
                continue
            found = problems(case, answer, expected[case.name])
            failed += bool(found)
            print(f"{'FAIL' if found else 'pass'}  {case.name}  ({len(answer.queries)} queries, {seconds:.0f}s)")
            if found:
                print(f"      {'; '.join(found)}\n      answer: {' '.join(answer.text.split())}")

    asked = len(attempts) - unavailable
    print(f"\n{asked - failed} of {asked} passed, {unavailable} not tested. Tokens: "
          f"{sum(a.input_tokens for a in answers):,} in ({sum(a.cached_tokens for a in answers):,} cached), "
          f"{sum(a.output_tokens for a in answers):,} out.")
    return 1 if failed or unavailable else 0


if __name__ == "__main__":
    sys.exit(main())
