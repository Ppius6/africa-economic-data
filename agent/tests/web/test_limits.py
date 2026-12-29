from agent.web.limits import DAY, MINUTE, QUESTIONS_PER_DAY, VISITOR_QUESTIONS_PER_MINUTE, QuestionLimits


class Clock:
    seconds = 0.0

    def __call__(self):
        return self.seconds


def test_a_visitor_waits_until_the_oldest_question_is_a_minute_old():
    clock = Clock()
    limits = QuestionLimits(clock)

    for second in range(VISITOR_QUESTIONS_PER_MINUTE):
        clock.seconds = second
        assert limits.refusal("a") is None
    assert "wait a minute" in limits.refusal("a")
    assert limits.refusal("b") is None  # Other visitors are not affected.

    clock.seconds = MINUTE
    assert limits.refusal("a") is None
    assert limits.refusal("a") is not None


def test_everyone_together_has_a_daily_limit():
    clock = Clock()
    limits = QuestionLimits(clock)

    assert all(limits.refusal(f"visitor {number}") is None for number in range(QUESTIONS_PER_DAY))
    assert "limit for today" in limits.refusal("someone new")

    clock.seconds = DAY
    assert limits.refusal("someone new") is None


def test_forgets_visitors_so_that_memory_does_not_grow():
    clock = Clock()
    limits = QuestionLimits(clock)
    limits.refusal("a")
    clock.seconds = MINUTE
    limits.refusal("b")

    assert list(limits._last_minute) == ["b"]
