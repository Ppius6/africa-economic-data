"""Limits how many questions people may ask, because every question costs money.

The counts are kept in memory, so a restart sets them back to zero.
"""
import time
from collections import deque
from collections.abc import Callable
from threading import Lock

VISITOR_QUESTIONS_PER_MINUTE = 10
# For everyone together. This is what limits the cost if someone asks from many addresses.
QUESTIONS_PER_DAY = 1_000

DAY_LIMIT_REACHED = "The assistant has reached its limit for today. Please come back tomorrow."
MINUTE_LIMIT_REACHED = "You have asked a lot of questions in a short time. Please wait a minute and try again."

MINUTE = 60
DAY = 24 * 60 * 60


class QuestionLimits:
    def __init__(self, now: Callable[[], float] = time.monotonic):
        self._now = now
        self._lock = Lock()  # Several questions may arrive at the same moment.
        self._last_day: deque[float] = deque()
        self._last_minute: dict[str, deque[float]] = {}

    def refusal(self, visitor: str) -> str | None:
        """Counts the question and returns None, or returns the reason why it is refused."""
        with self._lock:
            now = self._now()
            self._forget_old_questions(now)
            if len(self._last_day) >= QUESTIONS_PER_DAY:
                return DAY_LIMIT_REACHED
            if len(self._last_minute.get(visitor, ())) >= VISITOR_QUESTIONS_PER_MINUTE:
                return MINUTE_LIMIT_REACHED
            self._last_day.append(now)
            self._last_minute.setdefault(visitor, deque()).append(now)
            return None

    def _forget_old_questions(self, now: float) -> None:
        _drop_before(now - DAY, self._last_day)
        for visitor, times in list(self._last_minute.items()):
            _drop_before(now - MINUTE, times)
            if not times:
                del self._last_minute[visitor]


def _drop_before(limit: float, times: deque[float]) -> None:
    while times and times[0] <= limit:
        times.popleft()
