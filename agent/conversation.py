"""Prepares the earlier questions and answers, so the model can understand a follow-up question.

They only explain what the person means. A figure in an earlier answer is not evidence for a
new one: the browser sends the conversation, so anyone could have changed it.
"""
from collections.abc import Sequence
from dataclasses import dataclass

from agent.answers.language import is_english

# The history is sent with every model call, so these limits keep a long conversation affordable.
MAX_HISTORY_CHARACTERS = 24_000
QUERIES_PER_TURN = 3
MAX_QUERY_CHARACTERS = 4_000

QUERIES_NOTE = """These queries produced the earlier answers. They are only for you, to adapt if
they help. Their results are not available any more, so run a query for every figure you give.

{queries}

"""

# This stands right beside the new question. As rules in the long instructions, these were often missed.
LATEST_QUESTION_NOTE = """The most recent earlier question was: "{question}"
If the new question is short or incomplete, it continues that one and no older one.

"""

# After several answers in one language, the model stays in it, unless this is the last thing it reads.
LANGUAGE_NOTE = "\n\n(Write the whole answer and the suggested questions in {language}.)"
SAME_LANGUAGE = ("the language of the question just above, even if the earlier answers are in another one. "
                 "Only a name or a year continues in the language of the earlier question")


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str
    queries: tuple[str, ...] = ()


def conversation_messages(history: Sequence[Turn], question: str, today: str = "") -> list[dict]:
    """Returns the most recent turns that fit the limit, then the new question after today's date."""
    turns = _recent_turns(history)
    messages = []
    for turn in turns:
        messages.append({"role": "user", "content": turn.question})
        messages.append({"role": "assistant", "content": turn.answer})

    # The queries are kept apart from the answers, or the model copies them into its own answer.
    queries = [f"For the question: {turn.question}\n{query}" for turn in turns for query in _useful_queries(turn)]
    language_note = ""
    note = QUERIES_NOTE.format(queries="\n\n".join(queries)) if queries else ""
    if turns:
        note += LATEST_QUESTION_NOTE.format(question=turns[-1].question)
        language_note = LANGUAGE_NOTE.format(language="English" if is_english(question) else SAME_LANGUAGE)
    messages.append({"role": "user", "content": note + today + question + language_note})
    return messages


def _recent_turns(history: Sequence[Turn]) -> list[Turn]:
    recent, characters = [], 0
    for turn in reversed(history):
        characters += len(turn.question) + len(turn.answer) + sum(map(len, _useful_queries(turn)))
        if characters > MAX_HISTORY_CHARACTERS:
            break
        recent.insert(0, turn)
    return recent


def _useful_queries(turn: Turn) -> list[str]:
    """The last queries of a turn are the ones that led to its answer."""
    return [query for query in turn.queries if len(query) <= MAX_QUERY_CHARACTERS][-QUERIES_PER_TURN:]
