from agent.answers.suggestions import MAX_LENGTH, split_suggestions


def test_separates_the_answer_from_the_suggestions():
    text = "Spain bought **most**.\n\n- A bullet\n\nNEXT: And in 2021?\n- **NEXT:** What about Ghana?\n"

    assert split_suggestions(text, []) == (
        "Spain bought **most**.\n\n- A bullet", ["And in 2021?", "What about Ghana?"])


def test_leaves_an_answer_without_suggestions_alone():
    assert split_suggestions("The next: Spain.", []) == ("The next: Spain.", [])


def test_shows_only_new_short_questions_and_at_most_three():
    questions = ["Asked before?", "A?", "a?", "", "x" * (MAX_LENGTH + 1), "B?", "C?", "D?"]
    text = "Answer.\n" + "\n".join(f"NEXT: {question}" for question in questions)

    assert split_suggestions(text, ["asked BEFORE? "]) == ("Answer.", ["A?", "B?", "C?"])
