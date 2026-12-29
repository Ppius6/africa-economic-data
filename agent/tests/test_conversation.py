import pytest

from agent.conversation import (
    MAX_HISTORY_CHARACTERS,
    MAX_QUERY_CHARACTERS,
    QUERIES_PER_TURN,
    Turn,
    conversation_messages,
)
from agent.web.server import MAX_ANSWER_LENGTH, MAX_QUESTION_LENGTH


def test_a_first_question_is_sent_alone():
    assert conversation_messages([], "How much?") == [{"role": "user", "content": "How much?"}]


def test_earlier_turns_come_first_and_their_queries_stay_out_of_the_answers():
    history = [Turn("Q1", "A1", ("SELECT 1",)), Turn("Q2", "A2", ("SELECT 2",))]

    *earlier, last = conversation_messages(history, "Q3")

    assert [(message["role"], message["content"]) for message in earlier] == [
        ("user", "Q1"), ("assistant", "A1"), ("user", "Q2"), ("assistant", "A2")]
    assert "For the question: Q1\nSELECT 1\n\nFor the question: Q2\nSELECT 2" in last["content"]
    assert 'The most recent earlier question was: "Q2"' in last["content"]
    assert "\n\nQ3\n\n" in last["content"]


@pytest.mark.parametrize("question, language", [
    ("What about Ghana?", "in English.)"), ("Et le Ghana ?", "of the earlier question.)")])
def test_the_last_words_say_which_language_to_answer_in(question, language):
    last = conversation_messages([Turn("Q1", "A1")], question, today="Today is 05 May 2026.\n\n")[-1]

    assert f"Today is 05 May 2026.\n\n{question}\n\n" in last["content"]
    assert last["content"].endswith(language)


def test_the_oldest_turns_are_dropped_when_the_history_is_too_long():
    long_answer = "a" * (MAX_HISTORY_CHARACTERS // 2 - 10)
    history = [Turn(f"Q{number}", long_answer, (f"SELECT {number}",)) for number in (1, 2, 3)]

    messages = conversation_messages(history, "Q4")

    assert [message["content"] for message in messages[:-1:2]] == ["Q2", "Q3"]
    assert "SELECT 1" not in messages[-1]["content"]


def test_only_the_last_short_queries_of_a_turn_are_kept():
    queries = ("SELECT 'first'", *(f"SELECT {n}" for n in range(QUERIES_PER_TURN)), "x" * (MAX_QUERY_CHARACTERS + 1))

    content = conversation_messages([Turn("Q1", "A1", queries)], "Q2")[-1]["content"]

    assert "SELECT 'first'" not in content and "xxx" not in content
    assert "SELECT 0" in content


def test_the_turn_just_before_the_question_always_fits():
    largest = Turn(
        "q" * MAX_QUESTION_LENGTH, "a" * MAX_ANSWER_LENGTH, ("s" * MAX_QUERY_CHARACTERS,) * QUERIES_PER_TURN)

    assert len(conversation_messages([largest], "And in 2022?")) == 3
