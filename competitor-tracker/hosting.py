"""Rules for running as a public website, where strangers share one server."""

import os
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager

import streamlit as st

from fetch import PageError

AT_ONCE = 3  # checks running at the same time, for all visitors together
PER_HOUR = 60  # checks an hour, for all visitors together
PER_VISITOR = 10  # checks an hour in one browser tab
SECONDS = 240  # the longest one check may spend reading pages


def is_private() -> bool:
    """True only if nobody but this computer can open the app.

    Anything else counts as public, so forgetting a setting can't expose saved details.
    """
    if os.getenv("TRACKER_PUBLIC"):
        return False
    return st.get_option("server.address") in ("localhost", "127.0.0.1", "::1")


class Limits:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = 0
        self._starts: deque[float] = deque()

    @contextmanager
    def check(self, visitor: list[float]) -> Iterator[None]:
        """Hold a place for one check. `visitor` is that visitor's own start times."""
        now = time.monotonic()
        with self._lock:
            while self._starts and now - self._starts[0] > 3600:
                self._starts.popleft()
            visitor[:] = [t for t in visitor if now - t <= 3600]
            if len(visitor) >= PER_VISITOR:
                raise PageError("You've run a lot of checks. Please try again in an hour.")
            if self._running >= AT_ONCE:
                raise PageError("Other people are running checks. Try again in a minute.")
            if len(self._starts) >= PER_HOUR:
                raise PageError("The app is very busy. Please try again in an hour.")
            self._running += 1
            self._starts.append(now)
            visitor.append(now)
        try:
            yield
        finally:
            with self._lock:
                self._running -= 1


@st.cache_resource
def limits() -> Limits:
    """One shared counter for the whole server."""
    return Limits()
