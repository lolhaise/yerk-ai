"""What one install, and the relay as a whole, may ask of Discord, so that no one person can get the shared bot banned for everyone, and
the one clock all of it reads. A call over a limit is told a turn of its own: told one same wait, the calls of a busy install would all
come back together, one would pass, and after the five tries a Discord library makes the rest would be lost."""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timezone

EARLY = 0.05                                              # a call back this much before its turn is on time: a clock is not exact
OWED = 1000                                               # turns one install may have waiting; past it a call is told to come after them


class Clock:
    """`now` in seconds, for spans; `today`, for the dates in the table."""

    def now(self) -> float:
        return time.monotonic()

    def today(self) -> date:
        return datetime.now(timezone.utc).date()


@dataclass(frozen=True)
class Limits:
    """Each under one of Discord's: 50 requests a second a bot, 10,000 refused in ten minutes an address, 120 frames a minute a connection."""
    rate: float = 5.0                                     # an install's calls a second
    burst: int = 20                                       # and how many of them at once
    wide: int = 40                                        # the bot's calls in any one second, all installs' and the relay's own
    refused: int = 50                                     # refusals of Discord's to one install, inside `pause` seconds, that pause it as long
    pause: float = 600.0
    frames: int = 120                                     # up one install's wire in a minute


class Bucket:
    """`rate` calls a second, `burst` at once. A turn is given once: the next call's comes after every turn given before."""

    def __init__(self, rate: float, burst: int) -> None:
        self.each, self.full, self.free = 1 / rate, (burst - 1) / rate, float("-inf")

    def take(self, now: float) -> float:
        """The next turn, taken: the seconds until it, 0 for now."""
        self.free = max(self.free, now - self.full)       # the turns no one took, at most a burst of them
        wait, self.free = self.free - now, self.free + self.each
        return wait if wait > 1e-6 else 0.0


class Second:
    """At most `count` turns in any one second."""

    def __init__(self, count: int) -> None:
        self.turns: deque[float] = deque(maxlen=count)

    def take(self, now: float) -> float:
        turn = max(now, self.turns[0] + 1.0) if len(self.turns) == self.turns.maxlen else now
        self.turns.append(turn)
        return turn - now


class Meter:
    """One install: its bucket, the turns its refused calls were told, and what Discord refused it."""

    def __init__(self, limits: Limits) -> None:
        self.limits, self.bucket, self.until = limits, Bucket(limits.rate, limits.burst), float("-inf")
        self.owed: list[tuple[float, str, bool]] = []     # a turn told: when, to which call, and whether the relay's second is in it
        self.refusals: deque[float] = deque(maxlen=limits.refused)

    def claim(self, mark: str, now: float) -> tuple[bool, bool]:
        """Whether this call was told to come back now, known by its mark (its method, path and length, the same in a library's second try):
        its turn in the bucket is its own already, and in the relay's second if it waited for that. A new call's mark is not there."""
        late = max(1.0, self.limits.burst / self.limits.rate)     # a turn no one comes for is spent, as a full bucket spills
        self.owed = [o for o in self.owed if o[0] + late >= now]
        due = min((o for o in self.owed if o[1] == mark and o[0] - EARLY <= now), default=None)
        if due is None:
            return False, False
        self.owed.remove(due)
        return True, due[2]

    def turn(self, mark: str, now: float, second: Second | None = None) -> float:
        """The seconds until this call's turn, 0 for now: in the install's bucket, or in the relay's `second`."""
        if len(self.owed) >= OWED:
            return max(self.owed)[0] - now + self.bucket.each
        if wait := (second or self.bucket).take(now):
            self.owed.append((now + wait, mark, second is not None))
        return wait

    def refusal(self, now: float) -> bool:
        """One call Discord refused this install. True when it is the one that pauses it."""
        self.refusals.append(now)
        if len(self.refusals) < self.limits.refused or self.refusals[0] <= now - self.limits.pause:
            return False
        self.refusals.clear()
        self.until = now + self.limits.pause
        return True

    def paused(self, now: float) -> float:
        """The seconds left of its pause, 0 for none."""
        return max(0.0, self.until - now)
