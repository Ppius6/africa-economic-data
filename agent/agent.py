"""Answers a question by letting the language model query the marts.

The model plans the queries and writes the answer. This code decides everything that keeps
it safe: how many queries it may run, how long it may take, and whether its answer rests on
data.
"""
import json
import logging
import os
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from clickhouse_connect.driver.client import Client
from openai import OpenAI, OpenAIError

from agent.answers.coverage import coverage_notes
from agent.answers.figures import misattributed_figures, results_behind, unsupported_figures
from agent.answers.suggestions import split_suggestions
from agent.conversation import Turn, conversation_messages
from agent.data.database import QueryResult, run_query

logger = logging.getLogger(__name__)

BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
MAX_QUERIES = 15
MAX_SECONDS = 90
MODEL_CALL_SECONDS = 20  # A normal call takes 1 to 5 seconds.
MODEL_CALL_ATTEMPTS = 4
# The second attempt lets the model think before it writes, which is slower but more careful.
THINKING_CALL_SECONDS = 40
THINKING_OUTPUT_TOKENS = 6_000  # The thinking counts as output too.
SECONDS_FOR_SECOND_ATTEMPT = 40
FIRST_RETRY_WAIT_SECONDS = 1  # The wait doubles after each failure: 1, 2, then 4 seconds.
MAX_OUTPUT_TOKENS = 1_500

INSTRUCTIONS = (Path(__file__).parent / "instructions.md").read_text()

RUN_SQL_TOOL = {
    "type": "function",
    "function": {
        "name": "run_sql",
        "description": "Runs one read-only ClickHouse SELECT and returns up to 50 rows.",
        "parameters": {
            "type": "object",
            "properties": {"sql": {"type": "string", "description": "The SELECT to run."}},
            "required": ["sql"],
        },
    },
}
# The person then gets a fixed message, so that nothing about the tables or the instructions gets out.
DECLINE_TOOL = {
    "type": "function",
    "function": {
        "name": "decline",
        "description": "Ends the conversation turn, for a message that the data on African economies, trade and visa openness is not for. "
                       "Not for questions about which countries, years, topics or sources the data covers, or how recent it is.",
        "parameters": {"type": "object", "properties": {}},
    },
}
CORRECTION_REQUEST = """These figures in your answer do not match the query results: {figures}.
Check the number, its unit (million or billion) and the country it belongs to. If you worked a
figure out yourself, write a query that works out exactly the same thing, such as a ratio of two
totals. Do not replace it with a different measure that a query happened to return, such as an
average. Then write the whole answer again, without mentioning this correction."""

PLAIN_WORDS_REQUEST = """Your answer shows names from the database: {names}. The person does not know them. Write
the whole answer again in plain words, without names of tables or columns and without SQL. Keep the
figures and the language as they are, and do not mention this correction. If the person asked for the
SQL or the query, name the source of the figure instead."""
# Names such as marts.dim_country and exports_usd. Normal text has no underscores inside words.
DATABASE_NAME = re.compile(r"\bmarts\.\w+|\b[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+\b")

FINAL_ANSWER_REQUEST = """You have no queries left. Write the final answer now, from the results you
already have. If they do not cover part of the question, say so."""
# When DeepSeek may not call a tool, it sometimes writes the call as text, with this marker.
TOOL_CALL_MARKUP = "DSML"
NO_DATA = "I could not find any data matching that question."
NO_ANSWER = "I could not get the data needed to answer that. Please try rephrasing the question."
OUT_OF_SCOPE = ("I cannot answer that from my data. It covers African economies, trade and visa openness, such as a country's "
                "exports, GDP, inflation or visa rules for African visitors. For example, you can ask: What did Kenya export in 2023?")
UNAVAILABLE = "The assistant is not available at the moment. Please try again in a few minutes."

@dataclass
class Answer:
    text: str
    answered: bool  # False when the text is one of the fixed messages above.
    queries: list[str] = field(default_factory=list)
    results: list[QueryResult] = field(default_factory=list)  # Only those behind the figures.
    notes: list[str] = field(default_factory=list)  # What the reader must know about the figures.
    suggestions: list[str] = field(default_factory=list)  # Questions to ask next.
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0


def connect_to_model() -> OpenAI:
    return OpenAI(api_key=os.environ["DEEPSEEK_API_KEY"], base_url=BASE_URL, max_retries=0)

def answer_question(
    question: str, model: OpenAI, database: Client, schema: str, history: Sequence[Turn] = (),
    on_step: Callable[[str], None] = lambda step: None,
) -> Answer:
    """Answers one question. It calls on_step with a short text before each part of the work.

    Most questions need no thinking, and it makes every answer slower. So only a question that
    fails gets a second attempt with it. That attempt starts from the question again, so that it
    does not build on the mistakes of the first.
    """
    deadline = time.monotonic() + MAX_SECONDS
    first, may_succeed = _try_to_answer(question, model, database, schema, history, on_step, deadline)
    if not may_succeed or deadline - time.monotonic() < SECONDS_FOR_SECOND_ATTEMPT:
        return first

    logger.warning("Trying again with thinking")
    on_step("Thinking it through")
    second, _ = _try_to_answer(question, model, database, schema, history, on_step, deadline, thinking=True)
    second.input_tokens += first.input_tokens
    second.cached_tokens += first.cached_tokens
    second.output_tokens += first.output_tokens
    if second.text == UNAVAILABLE:
        second.text = first.text
    return second


def _try_to_answer(
    question: str, model: OpenAI, database: Client, schema: str, history: Sequence[Turn],
    on_step: Callable[[str], None], deadline: float, thinking: bool = False,
) -> tuple[Answer, bool]:
    """Returns the answer, and whether another attempt may do better."""
    # The part that never changes comes first, so the provider can reuse it from its cache.
    messages = [
        {"role": "system", "content": INSTRUCTIONS.replace("{schema}", schema)},
        *conversation_messages(history, question, today=f"Today is {date.today():%d %B %Y}.\n\n"),
    ]
    # An answer may repeat a number that the person gave, now or earlier.
    questions = [*(turn.question for turn in history), question]
    answer = Answer(text=NO_ANSWER, answered=False)
    results: list[QueryResult] = []
    correction_requested = must_query = False

    if not thinking:
        on_step("Reading your question")
    while time.monotonic() < deadline:
        response = _call_model(model, messages, _tool_choice(len(results), must_query), deadline, thinking)
        if response is None:
            answer.text = UNAVAILABLE
            return answer, False

        must_query = False
        add_usage(answer, response.usage)
        choice = response.choices[0]
        if not choice.message.tool_calls:
            text, suggestions = split_suggestions(_finished_text(choice) or "", questions)
            has_data = any(result.status == "ok" and result.source_tables for result in results)
            if not text or not has_data:
                nothing_found = results and all(result.status == "empty" for result in results)
                answer.text = NO_DATA if nothing_found else NO_ANSWER
                # Text without data and without a failed query means that the question is about
                # something else, and thinking does not change that.
                went_wrong = not text or any(result.status == "error" for result in results)
                return answer, went_wrong and not nothing_found

            unsupported = unsupported_figures(text, results, " ".join(questions))
            misattributed = misattributed_figures(text, results, " ".join(questions))
            names = _database_names(text, question)
            # Whose figure it is depends on how a sentence is read, so this check may be wrong, and a
            # name does no harm. Both ask for a second look, but they do not refuse the answer.
            if not unsupported and (correction_requested or not (misattributed or names)):
                answer.text, answer.answered = text, True
                answer.results = results_behind(text, results)
                answer.suggestions = suggestions
                tables = {table for result in answer.results for table in result.source_tables}
                answer.notes = coverage_notes(question, text, answer.queries, tables)
                return answer, False

            logger.warning("Figures not in any result: %s, or of another country: %s. Database names: %s",
                           unsupported, misattributed, names)
            if correction_requested:
                return answer, True
            correction_requested = True
            # Without a new query, the model tends to pick another figure that it already has.
            must_query = bool(unsupported)
            on_step("Checking the answer")
            # When the model thinks, DeepSeek wants its reasoning back, which is part of the message.
            messages.append({**choice.message.model_dump(exclude_none=True), "content": text})
            requests = []
            if unsupported or misattributed:
                requests.append(CORRECTION_REQUEST.format(figures=", ".join([*unsupported, *misattributed])))
            if names:
                requests.append(PLAIN_WORDS_REQUEST.format(names=", ".join(names)))
            messages.append({"role": "user", "content": "\n\n".join(requests)})
            continue

        if any(call.function.name == "decline" for call in choice.message.tool_calls):
            if correction_requested:  # The question was within scope, so this only avoids the correction.
                return answer, True
            answer.text = OUT_OF_SCOPE
            return answer, False

        messages.append(choice.message.model_dump(exclude_none=True))
        for call in choice.message.tool_calls:
            on_step(f"Querying the data ({len(results) + 1})")
            result = _run_tool(call.function.arguments, database, answer, len(results))
            results.append(result)
            messages.append({
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(asdict(result), ensure_ascii=False),
            })
        on_step("Reading the results")
        if len(results) >= MAX_QUERIES:
            messages.append({"role": "user", "content": FINAL_ANSWER_REQUEST})

    logger.warning("Out of time after %d queries", len(results))
    return answer, False

def _call_model(model: OpenAI, messages: list[dict], tool_choice: str, deadline: float, thinking: bool):
    """Returns the model's response, or None if every attempt failed or time ran out."""
    if thinking:
        # DeepSeek refuses "required" together with thinking.
        options = {"tool_choice": "none" if tool_choice == "none" else "auto", "max_tokens": THINKING_OUTPUT_TOKENS,
                   "extra_body": {"thinking": {"type": "enabled"}, "reasoning_effort": "low"}}
    else:
        options = {"tool_choice": tool_choice, "max_tokens": MAX_OUTPUT_TOKENS,
                   "extra_body": {"thinking": {"type": "disabled"}}}
    call_seconds = THINKING_CALL_SECONDS if thinking else MODEL_CALL_SECONDS
    for attempt in range(1, MODEL_CALL_ATTEMPTS + 1):
        if attempt > 1:
            time.sleep(FIRST_RETRY_WAIT_SECONDS * 2 ** (attempt - 2))
        seconds_left = deadline - time.monotonic()
        if seconds_left <= 0:
            break
        try:
            response = model.chat.completions.create(
                model=os.environ.get("LLM_MODEL", DEFAULT_MODEL),
                messages=messages,
                tools=[RUN_SQL_TOOL, DECLINE_TOOL],
                timeout=min(call_seconds, seconds_left),
                **options,
            )
        except OpenAIError as exc:
            logger.warning("Model call %d failed: %s", attempt, exc)
            continue
        if response and response.choices:
            return response
        logger.warning("Model call %d returned an empty response", attempt)
    return None


def _tool_choice(queries_so_far: int, must_query: bool) -> str:
    if queries_so_far == 0 or (must_query and queries_so_far < MAX_QUERIES):
        return "required"  # The model may not answer before looking at the data.
    return "auto" if queries_so_far < MAX_QUERIES else "none"

def _run_tool(arguments: str, database: Client, answer: Answer, queries_so_far: int) -> QueryResult:
    if queries_so_far >= MAX_QUERIES:
        return QueryResult(status="error", error="No queries left. Answer from the results you have.")
    try:
        sql = json.loads(arguments)["sql"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return QueryResult(status="error", error='Send the query as {"sql": "SELECT ..."}.')

    answer.queries.append(sql)
    return run_query(database, sql)


def _database_names(text: str, question: str) -> list[str]:
    """Returns the names of tables and columns in the text, except those that the person wrote."""
    return sorted({name for name in DATABASE_NAME.findall(text) if name not in question})


def _finished_text(choice) -> str | None:
    """Returns the model's text, or None if it was cut off or is not meant for a reader."""
    text = choice.message.content or ""
    if choice.finish_reason != "stop" or TOOL_CALL_MARKUP in text:
        return None
    return text.strip()

def add_usage(answer: Answer, usage) -> None:
    answer.input_tokens += usage.prompt_tokens
    answer.output_tokens += usage.completion_tokens
    details = usage.prompt_tokens_details
    answer.cached_tokens += (details.cached_tokens or 0) if details else 0