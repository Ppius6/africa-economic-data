"""Takes the suggested follow-up questions out of the model's text.

The model ends its answer with lines such as "NEXT: How much did Ghana export to China in 2021?".
Asking for them in the same answer costs less, and is faster, than a second model call.
"""
import re
from collections.abc import Iterable

MAX_SUGGESTIONS = 3
MAX_LENGTH = 120  # A longer one does not fit well on a button.
# The model sometimes adds a bullet or bold text, as in "- **NEXT:** ...".
SUGGESTION = re.compile(r"^[ \t*-]*NEXT:[ \t*]*(.*?)[ \t*]*$", re.MULTILINE)


def split_suggestions(text: str, already_asked: Iterable[str]) -> tuple[str, list[str]]:
    """Returns the answer without the suggestions, and the suggestions that are worth showing."""
    seen = {question.strip().casefold() for question in already_asked}
    suggestions = []
    for question in SUGGESTION.findall(text):
        if question and len(question) <= MAX_LENGTH and question.casefold() not in seen:
            seen.add(question.casefold())
            suggestions.append(question)
    return SUGGESTION.sub("", text).strip(), suggestions[:MAX_SUGGESTIONS]
