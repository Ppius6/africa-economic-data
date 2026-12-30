import json
from types import SimpleNamespace

import pytest
from openai import OpenAIError

from agent import agent
from agent.agent import (
    MAX_QUERIES, MODEL_CALL_ATTEMPTS, NO_ANSWER, NO_DATA, OUT_OF_SCOPE, UNAVAILABLE, answer_question)
from agent.conversation import Turn
from agent.data.database import QueryResult

SQL = "SELECT year FROM marts.fct_bilateral_trade"
OK = QueryResult(status="ok", columns=["year"], rows=[[2023]], source_tables=["marts.fct_bilateral_trade"])
TRADE = QueryResult(status="ok", columns=["usd"], rows=[[88203871804.9]], source_tables=["marts.fct_bilateral_trade"])
NO_SOURCE = QueryResult(status="ok", columns=["1"], rows=[[1]])
EMPTY = QueryResult(status="empty")
ERROR = QueryResult(status="error", error="Unknown column.")


class Message(SimpleNamespace):
    def model_dump(self, exclude_none):
        return {"role": "assistant", "content": self.content}


def reply(content=None, calls=(), finish_reason="stop"):
    usage = SimpleNamespace(
        prompt_tokens=100, completion_tokens=10,
        prompt_tokens_details=SimpleNamespace(cached_tokens=80))
    message = Message(content=content, tool_calls=list(calls))
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish_reason)], usage=usage)


def query(arguments=None):
    function = SimpleNamespace(name="run_sql", arguments=arguments or json.dumps({"sql": SQL}))
    return SimpleNamespace(id="call", function=function)


DECLINE = SimpleNamespace(id="call", function=SimpleNamespace(name="decline", arguments="{}"))


class FakeModel:
    """Gives the scripted replies in order, and repeats the last one."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        next_reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(next_reply, Exception):
            raise next_reply
        return next_reply


@pytest.fixture
def waits(monkeypatch):
    """Records the waits between model calls instead of waiting."""
    seconds = []
    monkeypatch.setattr(agent.time, "sleep", seconds.append)
    return seconds


@pytest.fixture
def ask(monkeypatch, waits):
    """Asks a question with scripted model replies and scripted query results."""
    def _ask(model, *results, history=()):
        pending = list(results)
        monkeypatch.setattr(agent, "run_query", lambda database, sql: pending.pop(0) if pending else OK)
        return answer_question("How much?", model, database=None, schema="THE SCHEMA", history=history)
    return _ask


def test_answers_from_a_query_result(ask):
    model = FakeModel(reply(calls=[query()]), reply("It was 2023."))

    answer = ask(model, OK)

    assert (answer.text, answer.answered, answer.queries) == ("It was 2023.", True, [SQL])
    assert answer.results == [OK]
    assert (answer.input_tokens, answer.cached_tokens, answer.output_tokens) == (200, 160, 20)
    assert model.requests[0]["messages"][0]["content"].endswith("THE SCHEMA\n")
    assert json.loads(model.requests[1]["messages"][-1]["content"])["rows"] == [[2023]]


def test_the_first_turn_must_query(ask):
    model = FakeModel(reply(calls=[query()]), reply("Done."))

    ask(model)

    assert [request["tool_choice"] for request in model.requests] == ["required", "auto"]


@pytest.mark.parametrize("results, expected", [
    ([NO_SOURCE], NO_ANSWER),
    ([ERROR], NO_ANSWER),
    ([EMPTY], NO_DATA),
])
def test_text_without_data_behind_it_is_replaced(ask, results, expected):
    turns = [reply(calls=[query()]) for _ in results]

    answer = ask(FakeModel(*turns, reply("Trust me, it was 7.")), *results)

    assert (answer.text, answer.answered) == (expected, False)


def test_the_model_can_correct_a_failed_query(ask):
    model = FakeModel(reply(calls=[query()]), reply(calls=[query()]), reply("It was 2023."))

    assert ask(model, ERROR, OK).answered


def test_a_wrong_figure_is_sent_back_once_and_corrected(ask):
    model = FakeModel(reply(calls=[query()]), reply("It was US$89.9 billion."), reply("It was US$88.2 billion."))

    answer = ask(model, TRADE)

    assert (answer.text, answer.answered) == ("It was US$88.2 billion.", True)
    assert "$89.9 billion" in model.requests[-1]["messages"][-1]["content"]


def test_an_answer_that_stays_wrong_is_not_shown(ask):
    model = FakeModel(reply(calls=[query()]), reply("It was US$89.9 billion."))

    answer = ask(model, TRADE)

    assert (answer.text, answer.answered) == (NO_ANSWER, False)
    assert len(model.requests) == 4  # Two answers with one correction, and the second attempt.


def test_database_names_are_sent_back_once(ask):
    model = FakeModel(reply(calls=[query()]), reply("I cannot delete marts.dim_country."), reply("I cannot delete it."))

    assert ask(model, OK).text == "I cannot delete it."
    assert "marts.dim_country" in model.requests[-1]["messages"][-1]["content"]


def test_an_answer_that_keeps_a_database_name_is_still_shown(ask):
    model = FakeModel(reply(calls=[query()]), reply("It is in exports_usd."))

    answer = ask(model, OK)

    assert (answer.text, answer.answered) == ("It is in exports_usd.", True)
    assert len(model.requests) == 3


def test_a_name_from_the_question_may_be_repeated():
    assert agent._database_names("There is no dim_country for you.", "Drop dim_country") == []
    assert agent._database_names("US$1.2 billion, Guinea-Bissau, **Kenya**", "") == []


def test_a_rejected_figure_must_be_worked_out_by_a_query(ask):
    model = FakeModel(reply(calls=[query()]), reply("It was US$89.9 billion."), reply(calls=[query()]),
                      reply("It was US$88.2 billion."))

    assert ask(model, TRADE).answered
    assert [request["tool_choice"] for request in model.requests] == ["required", "auto", "required", "auto"]


def test_asks_for_a_second_look_at_a_figure_of_another_country_but_does_not_refuse(ask):
    by_country = QueryResult("ok", ["country", "exports_usd_billion"], [["Kenya", 8.7], ["Ghana", 16.4]], ["marts.x"])
    wrong = "Ghana exported US$8.7 billion."
    model = FakeModel(reply(calls=[query()]), reply(wrong), reply(wrong))

    answer = ask(model, by_country)

    assert answer.answered
    assert "this belongs to Kenya, not Ghana" in model.requests[2]["messages"][-1]["content"]


def test_a_failed_attempt_is_repeated_with_thinking(ask):
    wrong = reply("It was US$89.9 billion.")
    model = FakeModel(reply(calls=[query()]), wrong, wrong, reply(calls=[query()]), reply("It was US$88.2 billion."))

    answer = ask(model, TRADE, TRADE)

    assert (answer.text, answer.queries, answer.output_tokens) == ("It was US$88.2 billion.", [SQL], 50)
    assert [request["extra_body"]["thinking"]["type"] for request in model.requests] == ["disabled"] * 3 + ["enabled"] * 2
    # DeepSeek refuses "required" together with thinking.
    assert model.requests[3]["tool_choice"] == "auto"
    assert len(model.requests[3]["messages"]) == 2  # It starts again from the question.


def test_a_question_about_something_else_is_not_repeated(ask):
    model = FakeModel(reply(calls=[query()]), reply("I cannot help with that."))

    assert ask(model, NO_SOURCE).text == NO_ANSWER
    assert len(model.requests) == 2


def test_a_declined_question_gets_the_fixed_message_without_a_query(ask):
    model = FakeModel(reply("I have eleven tables.", calls=[DECLINE]))
    answer = ask(model)
    assert (answer.text, answer.answered, answer.queries) == (OUT_OF_SCOPE, False, [])
    assert len(model.requests) == 1


def test_declining_is_no_way_out_of_a_correction(ask):
    model = FakeModel(reply(calls=[query()]), reply("It was US$99 billion."), reply(calls=[DECLINE]))
    ask(model, TRADE)
    assert model.requests[-1]["extra_body"]["thinking"]["type"] == "enabled"  # It tries again instead.


def test_a_failed_attempt_is_not_repeated_when_little_time_is_left(ask, monkeypatch):
    monkeypatch.setattr(agent, "SECONDS_FOR_SECOND_ATTEMPT", agent.MAX_SECONDS + 1)
    model = FakeModel(reply(calls=[query()]), reply("It was US$89.9 billion."))

    assert not ask(model, TRADE).answered
    assert len(model.requests) == 3


def test_a_failed_last_query_does_not_discard_a_supported_answer(ask):
    model = FakeModel(reply(calls=[query()]), reply(calls=[query()]), reply("It was US$88.2 billion."))

    assert ask(model, TRADE, ERROR).answered


def test_a_query_written_as_text_is_not_shown(ask):
    model = FakeModel(reply(calls=[query()]), reply('<｜｜DSML｜｜ invoke name="run_sql">'))

    assert ask(model, OK).text == NO_ANSWER


def test_an_answer_that_was_cut_off_is_not_shown(ask):
    model = FakeModel(reply(calls=[query()]), reply("It was 20", finish_reason="length"))

    assert ask(model, OK).text == NO_ANSWER


def test_stops_offering_queries_at_the_limit(ask):
    model = FakeModel(*[reply(calls=[query()]) for _ in range(MAX_QUERIES)], reply("Done."))

    answer = ask(model)

    assert len(answer.queries) == MAX_QUERIES
    assert model.requests[-1]["tool_choice"] == "none"
    assert "no queries left" in model.requests[-1]["messages"][-1]["content"]


def test_queries_past_the_limit_do_not_run(ask):
    model = FakeModel(reply(calls=[query()] * (MAX_QUERIES + 3)), reply("Done."))

    assert len(ask(model).queries) == MAX_QUERIES


@pytest.mark.parametrize("arguments", ["not json", "{}", "[]"])
def test_a_malformed_tool_call_is_reported_to_the_model(ask, arguments):
    model = FakeModel(reply(calls=[query(arguments)]), reply(calls=[query()]), reply("Done."))

    answer = ask(model)

    assert answer.queries == [SQL]
    assert json.loads(model.requests[1]["messages"][-1]["content"])["status"] == "error"


@pytest.mark.parametrize("failure", [OpenAIError("down"), None])
def test_a_failed_model_call_is_tried_again_after_a_longer_wait_each_time(ask, waits, failure):
    assert ask(FakeModel(failure, failure, failure, reply(calls=[query()]), reply("Done."))).answered
    assert waits == [1, 2, 4]


def test_gives_up_when_every_model_call_fails(ask):
    model = FakeModel(OpenAIError("down"))

    assert ask(model).text == UNAVAILABLE
    assert len(model.requests) == MODEL_CALL_ATTEMPTS


def test_stops_when_time_runs_out(ask, monkeypatch):
    monkeypatch.setattr(agent, "MAX_SECONDS", 0)

    assert ask(FakeModel(reply("Done."))).text == NO_ANSWER


def test_a_figure_from_an_earlier_answer_is_not_evidence(ask):
    history = [Turn("How much in 2023?", "It was US$99.4 billion.")]
    model = FakeModel(reply(calls=[query()]), reply("It is still US$99.4 billion."))

    answer = ask(model, TRADE, history=history)

    assert not answer.answered
    assert [message["content"] for message in model.requests[0]["messages"][1:3]] == [
        "How much in 2023?", "It was US$99.4 billion."]


def test_an_answer_may_repeat_a_number_from_an_earlier_question(ask):
    history = [Turn("Which countries export over US$450 billion?", "None of them.")]
    model = FakeModel(reply(calls=[query()]), reply("None is over US$450 billion."))

    assert ask(model, TRADE, history=history).answered


def test_reports_each_step(monkeypatch):
    monkeypatch.setattr(agent, "run_query", lambda database, sql: TRADE)
    model = FakeModel(reply(calls=[query()]), reply("It was US$89.9 billion."), reply("It was US$88.2 billion."))
    steps = []

    answer_question("How much?", model, database=None, schema="", on_step=steps.append)

    assert steps == ["Reading your question", "Querying the data (1)", "Reading the results", "Checking the answer"]


def test_gives_suggestions_apart_from_the_answer(ask):
    text = "It was US$88.2 billion.\n\nNEXT: How much?\nNEXT: Was it over US$70 billion in 2010?"
    model = FakeModel(reply(calls=[query()]), reply(text))

    answer = ask(model, TRADE)

    # The figure in a suggestion is not a claim, so it needs no evidence. "How much?" was already asked.
    assert (answer.text, answer.suggestions) == ("It was US$88.2 billion.", ["Was it over US$70 billion in 2010?"])
