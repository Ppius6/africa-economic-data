"""Serves the data agent over HTTP.

Usage:
    uv run uvicorn agent.server:app --port 8000
"""
import logging
from contextlib import asynccontextmanager
from threading import BoundedSemaphore
from typing import Annotated

from clickhouse_connect.driver.exceptions import ClickHouseError
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from agent.agent import MAX_QUERIES, answer_question, connect_to_model
from agent.conversation import Turn
from agent.database import connect
from agent.schema import describe_schema
from agent.sql_validator import MAX_SQL_LENGTH

logger = logging.getLogger(__name__)

MAX_QUESTION_LENGTH = 1_000
MAX_ANSWER_LENGTH = 10_000
MAX_EARLIER_TURNS = 10
MAX_QUESTIONS_AT_ONCE = 4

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


class ChatResponse(BaseModel):
    answer: str
    answered: bool  # False when the answer is a fixed message, such as "I could not find any data".
    queries: list[str]

@asynccontextmanager
async def lifespan(app: FastAPI):
    # connect() also loads .env, so it must run before connect_to_model().
    app.state.database = connect()
    app.state.model = connect_to_model()
    app.state.free_places = BoundedSemaphore(MAX_QUESTIONS_AT_ONCE)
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
    state = request.app.state
    history = [Turn(turn.question, turn.answer, tuple(turn.queries)) for turn in body.history]
    if not state.free_places.acquire(blocking=False):
        raise HTTPException(503, "The assistant is busy. Please try again in a moment.")
    try:
        # Reading the schema takes about 25 ms, and doing it each time means that a data refresh
        # needs no restart.
        schema = describe_schema(state.database)
        answer = answer_question(body.question, state.model, state.database, schema, history)
    except ClickHouseError:
        logger.exception("The database is not available")
        raise HTTPException(503, "The database is not available. Please try again later.") from None
    finally:
        state.free_places.release()
    return ChatResponse(answer=answer.text, answered=answer.answered, queries=answer.queries)