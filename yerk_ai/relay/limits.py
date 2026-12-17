"""The relay's one clock, which codes, interactions' tokens and the table's dates all read, so that a test can move it."""
from __future__ import annotations

import time
from datetime import date, datetime, timezone


class Clock:
    """`now` in seconds, for spans; `today`, for the dates in the table."""

    def now(self) -> float:
        return time.monotonic()

    def today(self) -> date:
        return datetime.now(timezone.utc).date()
