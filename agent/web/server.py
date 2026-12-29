"""Serves the chat page and the data agent over HTTP.

Usage:
    uv run uvicorn agent.web.server:app --port 8000
"""
import asyncio
import json
import logging
import os
import re
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from threading import BoundedSemaphore, Event, Thread
from typing import Annotated, Any

from clickhouse_connect.driver.exceptions import ClickHouseError
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.datastructures import State

from agent.agent import MAX_QUERIES, UNAVAILABLE, Answer, add_usage, answer_question, connect_to_model
from agent.answers.language import translate
from agent.conversation import Turn
from agent.data.database import QueryResult, connect
from agent.data.schema import describe_schema, first_incomplete_trade_year
from agent.data.sql_validator import MAX_SQL_LENGTH
from agent.web import question_log
from agent.web.limits import QuestionLimits

logger = logging.getLogger(__name__)

MAX_QUESTION_LENGTH = 1_000
MAX_ANSWER_LENGTH = 10_000
MAX_EARLIER_TURNS = 10
MAX_QUESTIONS_AT_ONCE = 4

KEEP_ALIVE_SECONDS = 15
# Without these, a cache or a proxy may hold the steps back until the answer is ready.
NO_BUFFERING = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
DATABASE_UNAVAILABLE = "The database is not available. Please try again later."
FAILED = "Something went wrong. Please try again."
BUSY = "The assistant is busy. Please try again in a moment."

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)]
Query = Annotated[str, StringConstraints(max_length=MAX_SQL_LENGTH)]


class EarlierTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    answer: str = Field(max_length=MAX_ANSWER_LENGTH)
    queries: list[Query] = Field(default=[], max_length=MAX_QUERIES)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    # The service stores no conversations, so the page sends the recent turns, oldest first.
    history: list[EarlierTurn] = Field(default=[], max_length=MAX_EARLIER_TURNS)


class ResultTable(BaseModel):
    """A query result, which the page shows as a table and, when it suits one, as a chart."""
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool
    incomplete_from: int | None  # The first year with incomplete data. Only trade has one.


class ChatResponse(BaseModel):
    answer: str
    answered: bool  # False when the answer is a fixed message, such as "I could not find any data".
    queries: list[str]
    tables: list[ResultTable]
    notes: list[str]  # What the reader must know about the figures, such as a change of borders.
    suggestions: list[str]


class VisitorLeft(Exception):
    """Stops the agent when nobody is waiting for the answer any more."""


@asynccontextmanager
async def lifespan(app: FastAPI):
    # connect() also loads .env, so it must run before connect_to_model().
    app.state.database = connect()
    app.state.model = connect_to_model()
    app.state.free_places = BoundedSemaphore(MAX_QUESTIONS_AT_ONCE)
    app.state.limits = QuestionLimits()
    yield
    app.state.database.close()


app = FastAPI(title="World economic data agent", lifespan=lifespan)

@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# This is a plain function, not an async one, so FastAPI runs it in a thread. An async function
# would block every other request while it waits for the model.
@app.post("/api/chat")
def chat(body: ChatRequest, request: Request) -> ChatResponse:
    """Returns the answer when it is ready. This is the simplest way to ask from a script."""
    _take_place(request)
    try:
        return _answer(request.app.state, body)
    except ClickHouseError:
        logger.exception("The database is not available")
        raise HTTPException(503, _translated(DATABASE_UNAVAILABLE, request.app.state, body)) from None


@app.post("/api/chat/stream")
async def chat_stream(body: ChatRequest, request: Request) -> StreamingResponse:
    """Reports each step while the agent works, then sends one result or one error."""
    state = request.app.state
    _take_place(request)
    loop = asyncio.get_running_loop()
    events: asyncio.Queue[dict] = asyncio.Queue()
    visitor_left = Event()

    def send(type_: str, **content) -> None:
        loop.call_soon_threadsafe(events.put_nowait, {"type": type_, **content})

    def on_step(text: str) -> None:
        if visitor_left.is_set():
            raise VisitorLeft
        send("step", text=text)

    def work() -> None:
        try:
            send("result", **_answer(state, body, on_step).model_dump())
        except VisitorLeft:
            logger.info("Stopped, because the visitor left")
        except ClickHouseError:
            logger.exception("The database is not available")
            send("error", text=_translated(DATABASE_UNAVAILABLE, state, body))
        except Exception:
            logger.exception("The question failed")
            send("error", text=_translated(FAILED, state, body))

    async def stream() -> AsyncIterator[str]:
        try:
            while True:
                try:
                    event = await asyncio.wait_for(events.get(), KEEP_ALIVE_SECONDS)
                except TimeoutError:
                    yield ": keep-alive\n\n"  # A proxy may close a connection that stays quiet.
                    continue
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                if event["type"] != "step":
                    return
        finally:  # This also runs when the visitor presses Stop or closes the page.
            visitor_left.set()

    # The agent code is not async, so it works in its own thread and reports through the queue.
    Thread(target=work, daemon=True).start()
    return StreamingResponse(stream(), media_type="text/event-stream", headers=NO_BUFFERING)


def _take_place(request: Request) -> None:
    """Lets the question in, or refuses it when the service is busy or a limit is reached."""
    state = request.app.state
    if not state.free_places.acquire(blocking=False):
        raise HTTPException(503, BUSY)
    refusal = state.limits.refusal(_visitor(request))
    if refusal:
        state.free_places.release()
        raise HTTPException(429, refusal)


def _visitor(request: Request) -> str:
    """The visitor's network address.

    Behind a proxy, every connection comes from the proxy, which puts the real address in a
    header. Anyone can send such a header, so it only counts when the setting names it.
    """
    header = os.environ.get("VISITOR_ADDRESS_HEADER")
    return (header and request.headers.get(header)) or request.client.host


def _answer(state: State, body: ChatRequest, on_step: Callable[[str], None] = lambda step: None) -> ChatResponse:
    """Runs the agent, gives back the place that _take_place took, and logs the question."""
    started = time.monotonic()
    answer, outcome = None, "error"
    try:
        history = [Turn(turn.question, turn.answer, tuple(turn.queries)) for turn in body.history]
        # Reading the schema takes about 25 ms, and doing it each time means that a data refresh
        # needs no restart.
        schema = describe_schema(state.database)
        incomplete_from = first_incomplete_trade_year(state.database)
        answer = answer_question(body.question, state.model, state.database, schema, history, on_step)
        outcome = question_log.outcome_of(answer)
        text, notes = _in_the_visitors_language(answer, state, body)
    except VisitorLeft:
        outcome = "stopped by the visitor"
        raise
    except ClickHouseError:
        outcome = "database not available"
        raise
    finally:
        state.free_places.release()
        question_log.record(body.question, bool(body.history), outcome, time.monotonic() - started, answer)
    return ChatResponse(
        answer=text, answered=answer.answered, queries=answer.queries, notes=notes, suggestions=answer.suggestions,
        tables=[_result_table(result, incomplete_from) for result in answer.results])


def _in_the_visitors_language(answer: Answer, state: State, body: ChatRequest) -> tuple[str, list[str]]:
    """Returns the text and the notes of the answer. The answer keeps the English ones, for the log."""
    if answer.text == UNAVAILABLE:  # Then the model cannot translate either.
        return answer.text, answer.notes
    if answer.answered:
        # The answer shows its language better than a question such as "And Ghana?" does.
        notes, usage = translate(answer.notes, [answer.text], state.model)
        text = answer.text
    else:
        (text, *notes), usage = translate([answer.text, *answer.notes], _questions(body), state.model)
    if usage:
        add_usage(answer, usage)
    return text, notes


def _translated(message: str, state: State, body: ChatRequest) -> str:
    return translate([message], _questions(body), state.model)[0][0]


def _questions(body: ChatRequest) -> list[str]:
    return [*(turn.question for turn in body.history), body.question]


def _result_table(result: QueryResult, incomplete_from: int) -> ResultTable:
    is_trade = any("trade" in table for table in result.source_tables if "fct_" in table)
    # This table has population and GDP as well, which are complete.
    if any(table.endswith("fct_country_year") for table in result.source_tables):
        is_trade = is_trade or any(re.search("export|import|trade|balance", column, re.I) for column in result.columns)
    return ResultTable(
        columns=result.columns, rows=result.rows, truncated=result.truncated,
        incomplete_from=incomplete_from if is_trade else None)


# This comes last, because it answers every address that is not matched above. Without the
# directory check, the API also works when the page is not there.
app.mount("/", StaticFiles(directory=Path(__file__).parents[1] / "frontend" / "dist", html=True, check_dir=False))
