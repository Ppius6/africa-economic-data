import asyncio
import json
import time
from contextlib import closing
from threading import Event
from types import SimpleNamespace

import pytest
from clickhouse_connect.driver.exceptions import OperationalError
from fastapi.testclient import TestClient

from agent.agent import NO_DATA, UNAVAILABLE, Answer
from agent.conversation import Turn
from agent.data.database import QueryResult
from agent.web import limits, question_log, server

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
def client(monkeypatch, asked, tmp_path):
    """The service with a fake database and a fake agent."""
    def answer_question(question, model, database, schema, history, on_step):
        on_step("Reading your question")
        asked.append((question, schema, history))
        return Answer("It was 2023.", answered=True, queries=[SQL], results=[TRADE, PRICES],
                      notes=["It includes South Sudan."], suggestions=["And in 2022?"], input_tokens=100)

    monkeypatch.setenv("QUESTION_LOG", str(tmp_path / "questions.db"))
    monkeypatch.delenv("VISITOR_ADDRESS_HEADER", raising=False)
    monkeypatch.setattr(server, "connect", lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(server, "connect_to_model", lambda: None)
    monkeypatch.setattr(server, "describe_schema", lambda database: "THE SCHEMA")
    monkeypatch.setattr(server, "first_incomplete_trade_year", lambda database: 2024)
    monkeypatch.setattr(server, "answer_question", answer_question)
    monkeypatch.setattr(server, "translate", lambda texts, *others: (list(texts), None))
    with TestClient(server.app) as test_client:
        yield test_client


def ask(client, question="Which year?"):
    return client.post("/api/chat", json={"question": question})


def stream(client, question="Which year?"):
    """The events that the page receives."""
    response = client.post("/api/chat/stream", json={"question": question})
    return [json.loads(line.removeprefix("data: ")) for line in response.text.splitlines() if line]


def logged():
    """The outcome and the question of everything in the log."""
    with closing(question_log._connect()) as database, database:
        return database.execute("SELECT outcome, question FROM questions").fetchall()


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_returns_the_answer_and_its_queries(client, asked):
    response = ask(client, "  Which year?  ")

    assert response.status_code == 200
    assert response.json() == {
        "answer": "It was 2023.", "answered": True, "queries": [SQL], "tables": TABLES,
        "notes": ["It includes South Sudan."], "suggestions": ["And in 2022?"]}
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
        {"type": "result", "answer": "It was 2023.", "answered": True, "queries": [SQL], "tables": TABLES,
        "notes": ["It includes South Sudan."], "suggestions": ["And in 2022?"]},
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
        response = await server.chat_stream(body, SimpleNamespace(app=client.app, client=SimpleNamespace(host="1.2.3.4")))
        await anext(response.body_iterator)
        await response.body_iterator.aclose()
        left.set()
        assert await asyncio.to_thread(stopped.wait, 5)

    asyncio.run(leave_after_the_first_step())
    for _ in range(100):  # The log entry follows a moment later, from the agent's own thread.
        if logged():
            break
        time.sleep(0.02)
    assert logged() == [("stopped by the visitor", "Which year?")]


def test_limits_the_questions_of_one_visitor(client, monkeypatch, asked):
    monkeypatch.setattr(limits, "VISITOR_QUESTIONS_PER_MINUTE", 2)

    # More refusals than there are places shows that a refusal gives its place back.
    statuses = [ask(client).status_code for _ in range(3 + server.MAX_QUESTIONS_AT_ONCE)]

    assert statuses == [200, 200] + [429] * (1 + server.MAX_QUESTIONS_AT_ONCE)
    assert "wait a minute" in client.post("/api/chat/stream", json={"question": "Which year?"}).json()["detail"]
    assert len(asked) == len(logged()) == 2


@pytest.mark.parametrize("setting, statuses", [("X-Visitor", [200, 200]), (None, [200, 429])])
def test_trusts_the_address_header_only_when_it_is_set_up(client, monkeypatch, setting, statuses):
    monkeypatch.setattr(limits, "VISITOR_QUESTIONS_PER_MINUTE", 1)
    if setting:
        monkeypatch.setenv("VISITOR_ADDRESS_HEADER", setting)

    responses = [client.post("/api/chat", json={"question": "Which year?"}, headers={"X-Visitor": address})
                 for address in ("1.1.1.1", "2.2.2.2")]

    assert [response.status_code for response in responses] == statuses


def test_logs_answers_and_failures(client, monkeypatch):
    def fail(database):
        raise OperationalError("down")

    ask(client, "First?")
    monkeypatch.setattr(server, "describe_schema", fail)
    ask(client, "Second?")

    assert logged() == [("answered", "First?"), ("database not available", "Second?")]


def test_an_answer_is_given_even_if_it_cannot_be_logged(client, monkeypatch, tmp_path):
    monkeypatch.setenv("QUESTION_LOG", str(tmp_path))  # A folder, not a file.

    assert ask(client).status_code == 200


@pytest.mark.parametrize("column, incomplete_from", [("exports_usd_billion", 2024), ("population_million", None)])
def test_only_the_trade_in_the_country_table_is_incomplete(column, incomplete_from):
    result = QueryResult("ok", ["year", column], [[2024, 1.0]], source_tables=["marts.fct_country_year"])

    assert server._result_table(result, 2024).incomplete_from == incomplete_from


PORTUGUESE = "Quais foram as exportações do Sudão em 2010?"


@pytest.fixture
def translated(monkeypatch):
    """The texts that were sent for translation."""
    texts = []

    def translate(originals, samples, model):
        texts.extend(originals)
        return [f"PT {text}" for text in originals], SimpleNamespace(
            prompt_tokens=50, completion_tokens=5, prompt_tokens_details=None)
    monkeypatch.setattr(server, "translate", translate)
    return texts


def test_translates_the_notes_but_not_the_answer(client, translated):
    response = ask(client, PORTUGUESE).json()

    assert (response["answer"], response["notes"]) == ("It was 2023.", ["PT It includes South Sudan."])


def test_a_fixed_message_is_translated_but_logged_as_usual(client, monkeypatch, translated):
    monkeypatch.setattr(server, "answer_question", lambda *arguments: Answer(NO_DATA, answered=False))

    assert ask(client, PORTUGUESE).json()["answer"] == f"PT {NO_DATA}"
    assert logged() == [("no data found", PORTUGUESE)]


def test_a_failure_is_translated(client, monkeypatch, translated):
    def fail(database):
        raise ValueError
    monkeypatch.setattr(server, "describe_schema", fail)

    assert stream(client, PORTUGUESE) == [{"type": "error", "text": f"PT {server.FAILED}"}]


def test_does_not_ask_a_failed_model_or_pay_for_a_refusal(client, monkeypatch, translated):
    monkeypatch.setattr(server, "answer_question", lambda *arguments: Answer(UNAVAILABLE, answered=False))
    monkeypatch.setattr(limits, "VISITOR_QUESTIONS_PER_MINUTE", 1)

    assert ask(client, PORTUGUESE).json()["answer"] == UNAVAILABLE
    assert ask(client, PORTUGUESE).json()["detail"] == limits.MINUTE_LIMIT_REACHED
    assert translated == []
