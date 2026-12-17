"""What one install, and the relay as a whole, may ask of Discord and hold in the relay's memory, so that no one person can get the shared bot
banned for everyone or keep another's Yerk from working, and the one clock all of it reads. Toward Discord a call waits in the relay for its turn
(`Line`). One past its own server's rate is told a turn of its own to come back at: told one same wait, the calls of a busy install would all come
back together, one would pass, and after the five tries a Discord library makes the rest would be lost."""
from __future__ import annotations

import asyncio
import contextlib
import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timezone

MIB = 1024 * 1024
EARLY = 0.05                                              # a call back this much before its turn is on time: a clock is not exact
OWED = 1000                                               # turns one install may have waiting; past it a call is told to come after them
NEVER = float("-inf")


class Clock:
    """`now` in seconds, for spans; `today`, for the dates in the table; `sleep`, for the line between two turns."""

    def now(self) -> float:
        return time.monotonic()

    def today(self) -> date:
        return datetime.now(timezone.utc).date()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


@dataclass(frozen=True)
class Limits:
    """Toward Discord each is under one of Discord's: 50 requests a second a bot, 10,000 refused in ten minutes an address. An install's are its
    server's, whatever key it comes with."""
    rate: float = 5.0                                     # an install's calls a second
    burst: int = 20                                       # and how many of them at once
    heavy: int = 8 * 1024                                 # so many bytes of JSON in a call cost it one turn more, each time
    flow: int = MIB                                       # its bytes a second, up and down
    store: int = 100 * MIB                                # and how many of them at once
    bare: int = 40                                        # its calls in the relay at once that bring no body
    under: int = 20                                       # and those that do
    bodies: int = 50 * MIB                                # and the bytes of their bodies: two of the largest
    unread: int = 8 * MIB                                 # on their way down its wire; past it the wire is closed, and it starts again
    untaken: int = 16 * MIB                               # its answers that wait to be taken, past which it is given no turn
    memory: int = 512 * MIB                               # everyone's bytes in the relay, past which whoever holds most is let go
    rising: int = 200 * MIB                               # and those of large bodies Discord takes at once, let go or not: more than one person's servers bring
    wide: int = 40                                        # turns toward Discord in any one second, all installs' and the relay's own
    refused: int = 50                                     # refusals of Discord's to one server, inside `pause` seconds, that pause it as long
    address: int = 5000                                   # and to everyone in that time, past which `tight` of them pause a server
    tight: int = 10
    pause: float = 600.0
    behind: float = 60.0                                  # seconds its connects may have taken turns ahead; past it one is told to come back
    frames: int = 120                                     # up one install's wire in a minute, as Discord has it


class Bucket:
    """`rate` a second, `burst` at once, of calls or of bytes. A turn is given once: the next call's comes after every turn given before."""

    def __init__(self, rate: float, burst: int) -> None:
        self.each, self.full, self.free = 1 / rate, (burst - 1) / rate, NEVER

    def wait(self, now: float) -> float:
        """The seconds until the next turn, 0 for now."""
        return wait if (wait := self.free - now) > 1e-6 else 0.0

    def spend(self, now: float, turns: float) -> None:
        self.free = max(self.free, now - self.full) + turns * self.each       # the turns no one took, at most a burst of them

    def take(self, now: float, share: float = 0.0) -> float:
        """The next turn, taken: the seconds until it. Turns that are told stand `share` seconds apart where that is slower than the bucket's rate."""
        wait = self.wait(now)
        self.spend(now, max(1.0, share / self.each) if wait else 1.0)
        return wait


class Line:
    """Everyone's second. A call waits here, in its server's own queue, and one turn is given every `1 / count` seconds, none before `held`: to the
    server, among those that wait, that had its last one longest ago, so that what a server asks delays itself alone. No turn is told or booked ahead,
    so none can be saved up. A server for which `full` is true, its next call's body being so many bytes, is passed over."""

    def __init__(self, count: int, clock: Clock, full: Callable[[str, int], bool] = lambda server, size: False) -> None:
        self.each, self.clock, self.full, self.held, self.next = 1 / count, clock, full, NEVER, NEVER
        self.waiting: dict[str, deque[tuple[asyncio.Future[None], int]]] = {}      # a server -> its calls that wait, "" for the relay's own
        self.last: dict[str, float] = {}                  # a server -> when it had its last turn, the longest ago first
        self.giving: asyncio.Task[None] | None = None

    def hold(self, until: float) -> None:
        """No turn before then, nor before an earlier word that was for longer."""
        self.held = max(self.held, until)

    def share(self) -> float:
        """The seconds between two turns of one server while as many wait as do now."""
        return len(self.waiting) * self.each

    async def turn(self, server: str, size: int = 0) -> None:
        """Over when it is this call's turn, with a body of `size`. A wait that is cancelled uses none."""
        mine: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self.waiting.setdefault(server, deque()).append((mine, size))
        if self.giving is None or self.giving.done():
            self.giving = asyncio.create_task(self._give())
        await mine

    def close(self) -> None:
        """The relay stops: who still waits is told by the end of its wait."""
        for mine in [*([self.giving] if self.giving else []), *(m for q in self.waiting.values() for m, _ in q)]:
            mine.cancel()

    async def _give(self) -> None:
        while self.waiting:
            for server, calls in [*self.waiting.items()]:
                while calls and calls[0][0].done():       # cancelled: whoever waited has gone
                    calls.popleft()
                if not calls:
                    del self.waiting[server]
            now, ready = self.clock.now(), [s for s, calls in self.waiting.items() if not self.full(s, calls[0][1])]
            if (wait := max(self.next, self.held) - now) > 0 or not ready:
                await self.clock.sleep(min(wait, 1.0) if wait > 0 else self.each)        # a hold may end sooner than it said
                continue
            server = min(ready, key=lambda s: self.last.get(s, NEVER))
            mine, _ = self.waiting[server].popleft()
            self.last.pop(server, None)
            self.last[server], self.next = now, now + self.each
            while self.last[first := next(iter(self.last))] < now - 60:       # as good as never
                del self.last[first]
            mine.set_result(None)


class Load:
    """What one call, or one wire, has in the relay's memory, in bytes: counted for its server and for everyone, and dropped once, for good."""

    def __init__(self, meter: Meter) -> None:
        self.meter, self.bytes, self.untaken, self.over = meter, 0, 0, False

    def add(self, n: int) -> None:
        if not self.over:
            self.bytes += n
            self.meter.held += n
            self.meter.hold(n)

    def answer(self, n: int) -> None:
        """The call's body has gone up and its answer has come, which waits to be taken."""
        self.add(n - self.bytes)
        self.untaken = n
        self.meter.untaken += n

    def drop(self) -> None:
        self.meter.untaken -= self.untaken
        self.untaken = 0
        self.add(-self.bytes)
        self.over = True


class Meter:
    """One server's install: its buckets, the turns its refused calls were told, what of it is in the relay now, and what Discord refused it.
    It goes by the server and not by the key, so that a server unpaired and paired again under a new key begins nothing anew."""

    def __init__(self, limits: Limits, hold: Callable[[int], None] = lambda n: None) -> None:
        self.limits, self.hold, self.until = limits, hold, NEVER             # `hold` hears of each byte more or fewer, for the sum of everyone's
        self.bucket, self.flow = Bucket(limits.rate, limits.burst), Bucket(limits.flow, limits.store)
        self.owed: list[tuple[float, str]] = []           # a turn told: when, and to which call
        self.refusals: deque[float] = deque(maxlen=limits.refused)
        self.calls: dict[asyncio.Task[object] | None, int] = {}              # its calls in the relay -> the bytes of their bodies, 0 for none
        self.held = self.untaken = 0                      # its bytes in the relay's memory, and those of them that are answers

    def room(self, size: int) -> bool:
        """Whether one more call may come in, with a body of this size, or with none at 0."""
        sizes = [n for n in self.calls.values() if bool(n) == bool(size)]
        return len(sizes) < (self.limits.under if size else self.limits.bare) and sum(sizes) + size <= self.limits.bodies

    @contextlib.contextmanager
    def under_way(self, size: int) -> Iterator[Load]:
        """A call in the relay, from its first byte until its answer has been taken."""
        load, me = Load(self), asyncio.current_task()
        self.calls[me] = size
        try:
            yield load
        finally:
            del self.calls[me]
            load.drop()

    def turn(self, mark: str, now: float, share: float = 0.0, room: bool = True) -> float:
        """The seconds until this call's turn in its server's buckets, 0 for now. One that was told to come back now has its turn already, known by its
        mark (its method, path and length, the same in a library's second try). One there is no room for is told the next."""
        late = max(1.0, self.limits.burst / self.limits.rate)     # a turn no one comes for is spent, as a full bucket spills
        self.owed = [o for o in self.owed if o[0] + late >= now]
        if due := min((o for o in self.owed if o[1] == mark and o[0] - EARLY <= now), default=None):
            self.owed.remove(due)
            if room:
                return 0.0
        if len(self.owed) >= OWED:
            return max(self.owed)[0] - now + self.bucket.each
        if not room:
            self.bucket.free = max(self.bucket.free, now + max(self.bucket.each, share))
        if wait := max(self.bucket.take(now, share), self.flow.wait(now)):
            self.owed.append((now + wait, mark))
        return wait

    def refusal(self, now: float, most: int) -> bool:
        """One call Discord refused this server's install. True when it is the one that pauses it, the `most`-th in ten minutes."""
        self.refusals.append(now)
        if len(self.refusals) < most or self.refusals[-most] <= now - self.limits.pause:
            return False
        self.refusals.clear()
        self.until = now + self.limits.pause
        return True

    def counts(self, now: float) -> bool:
        """Whether something in it still runs: a pause, a refusal of the last ten minutes, a call."""
        return self.until > now or bool(self.refusals and self.refusals[-1] > now - self.limits.pause) or bool(self.calls)

    def paused(self, now: float) -> float:
        """The seconds left of its pause, 0 for none."""
        return max(0.0, self.until - now)
