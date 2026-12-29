import asyncio
import json
import time
from threading import Event
from types import SimpleNamespace

import pytest
from clickhouse_connect.driver.exceptions import OperationalError
from fastapi.testclient import TestClient

from agent import server
from agent.agent import Answer
from agent.conversation import Turn
from agent.database import QueryResult

SQL = "SELECT year FROM marts.fct_bilateral_trade"
TRADE = QueryResult("ok", ["year"], [[2023]], source_tables=["marts.fct_bilateral_trade", "marts.dim_trade_area"])
PRICES = QueryResult("ok", ["year"], [[2023]], source_tables=["marts.fct_economic_indicator"], truncated=True)
TABLES = [
    {"columns": ["year"], "rows": [[2023]], "truncated": False, "incomplete_from": 2024},
    {"columns": ["year"], "rows": [[2023]], "truncated": True, "incomplete_from": None},
]
EARLIER = {"question": "Which country?", "answer": "Kenya.", "queries": [SQL]}


@pytest.fixture
def asked():
    """The questions that reached the agent."""
    return []


@pytest.fixture
def client(monkeypatch, asked):
    """The service with a fake database and a fake agent."""
    def answer_question(question, model, database, schema, history, on_step):
        on_step("Reading your question")
        asked.append((question, schema, history))
        return Answer("It was 2023.", answered=True, queries=[SQL], results=[TRADE, PRICES], input_tokens=100)

    monkeypatch.setattr(server, "connect", lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(server, "connect_to_model", lambda: None)
    monkeypatch.setattr(server, "describe_schema", lambda database: "THE SCHEMA")
    monkeypatch.setattr(server, "first_incomplete_trade_year", lambda database: 2024)
    monkeypatch.setattr(server, "answer_question", answer_question)
    with TestClient(server.app) as test_client:
        yield test_client


def ask(client, question="Which year?"):
    return client.post("/api/chat", json={"question": question})


def stream(client, question="Which year?"):
    """The events that the page receives."""
    response = client.post("/api/chat/stream", json={"question": question})
    return [json.loads(line.removeprefix("data: ")) for line in response.text.splitlines() if line]


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_returns_the_answer_and_its_queries(client, asked):
    response = ask(client, "  Which year?  ")

    assert response.status_code == 200
    assert response.json() == {
        "answer": "It was 2023.", "answered": True, "queries": [SQL], "tables": TABLES}
    assert asked == [("Which year?", "THE SCHEMA", [])]


@pytest.mark.parametrize("body", [
    {},
    {"question": ""},
    {"question": "   "},
    {"question": 5},
    {"question": "a" * (server.MAX_QUESTION_LENGTH + 1)},
    {"question": "Which year?", "model": "a-more-expensive-one"},
    {"question": "Which year?", "history": [{"question": "Which country?"}]},
    {"question": "Which year?", "history": [EARLIER | {"answer": "a" * (server.MAX_ANSWER_LENGTH + 1)}]},
    {"question": "Which year?", "history": [EARLIER] * (server.MAX_EARLIER_TURNS + 1)},
])
def test_refuses_a_bad_request_before_it_reaches_the_agent(client, asked, body):
    assert client.post("/api/chat", json=body).status_code == 422
    assert asked == []


def test_passes_the_earlier_turns_to_the_agent(client, asked):
    response = client.post("/api/chat", json={"question": "And in 2022?", "history": [EARLIER]})

    assert response.status_code == 200
    assert asked[0][2] == [Turn("Which country?", "Kenya.", (SQL,))]


def test_refuses_a_question_when_every_place_is_taken(client, asked):
    places = client.app.state.free_places
    for _ in range(server.MAX_QUESTIONS_AT_ONCE):
        places.acquire()

    assert ask(client).status_code == 503
    assert asked == []

    places.release()
    assert ask(client).status_code == 200


def test_hides_the_details_of_a_database_failure(client, monkeypatch):
    def fail(database):
        raise OperationalError("could not reach secret-host:8123")
    monkeypatch.setattr(server, "describe_schema", fail)

    # One request more than there are places shows that a failure gives its place back.
    responses = [ask(client) for _ in range(server.MAX_QUESTIONS_AT_ONCE + 1)]

    assert {response.status_code for response in responses} == {503}
    assert all("database is not available" in response.text for response in responses)
    assert "secret-host" not in responses[0].text


def test_streams_the_steps_and_then_the_result(client):
    assert stream(client) == [
        {"type": "step", "text": "Reading your question"},
        {"type": "result", "answer": "It was 2023.", "answered": True, "queries": [SQL], "tables": TABLES},
    ]


@pytest.mark.parametrize("error, message", [
    (OperationalError("secret-host"), "The database is not available. Please try again later."),
    (ValueError("secret-host"), "Something went wrong. Please try again."),
])
def test_a_failure_in_the_stream_hides_its_details_and_gives_its_place_back(client, monkeypatch, error, message):
    def fail(database):
        raise error
    monkeypatch.setattr(server, "describe_schema", fail)

    for _ in range(server.MAX_QUESTIONS_AT_ONCE + 1):
        assert stream(client) == [{"type": "error", "text": message}]


def test_a_quiet_stream_is_kept_open(client, monkeypatch):
    monkeypatch.setattr(server, "KEEP_ALIVE_SECONDS", 0.01)
    monkeypatch.setattr(server, "describe_schema", lambda database: time.sleep(0.1))

    text = client.post("/api/chat/stream", json={"question": "Which year?"}).text

    assert text.startswith(": keep-alive\n\n")
    assert '"result"' in text


def test_the_agent_stops_when_the_visitor_leaves(client, monkeypatch):
    left, stopped = Event(), Event()

    def answer_question(*arguments):
        on_step = arguments[-1]
        on_step("Reading your question")
        left.wait(timeout=5)
        try:
            on_step("Querying the data (1)")
        except server.VisitorLeft:
            stopped.set()
            raise
    monkeypatch.setattr(server, "answer_question", answer_question)

    async def leave_after_the_first_step():
        body = server.ChatRequest(question="Which year?")
        response = await server.chat_stream(body, SimpleNamespace(app=client.app))
        await anext(response.body_iterator)
        await response.body_iterator.aclose()
        left.set()
        assert await asyncio.to_thread(stopped.wait, 5)

    asyncio.run(leave_after_the_first_step())
