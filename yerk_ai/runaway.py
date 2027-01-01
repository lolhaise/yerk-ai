"""Ends a command that keeps starting copies of itself, within seconds and before the memory of its group is full: past that the kernel kills one
copy while the others start two, and any start of a process on the machine may be held up with them, yerkd's own too.

- One thread of yerkd's (Watcher) looks once a second at each group Yerk made: a room's (cgroups.py), a running worker's unit and a running job's,
  found by their units' names in whatever slice they sit. Under MANY processes it reads the group's `cgroup.procs` and nothing more.
- It never waits on the kernel: while such a command has the machine a start hangs, and a read of /proc/PID/cmdline or a write to a cgroup file can.
  It starts, writes and logs nothing, reads `cgroup.procs`, the two events files and /proc/PID/stat, and ends by signals; the event loop tells.
- It goes by how the copies started each other (Copies.runaway), never by how many there are: a pool, a browser and a heavy test run are none.
- It ends the sessions the copies are in, whole, until nothing is left (Watcher.sweep); never yerkd's own, where each room's Claude Code and
  add-ons are, nor that of a unit's first process, a worker's Claude Code or a job's runner.
- Copies too quick for a look a second come to the cap on their group first (cgroups.LIMITS, workers.TASKS_MAX), and are ended there."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import signal
import threading
import time
from collections import Counter
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, NamedTuple

from . import words
from .cgroups import ROOM, count

log = logging.getLogger("yerk.runaway")
MANY, LINE = 60, 6                  # processes of one program in one command before it is looked at closer; a line of them, each started by the one before
EVERY, QUICK, SWEEP = 1.0, 0.25, 0.02     # seconds between looks: at rest, with a group in doubt, and the first ones of a doubt and after an end
FRESH = 1.5                         # seconds: a start or a kill this new is of now
APART = 1.0                         # seconds with no copy started, at most, inside one run of starts
SAID, WAIT = 10.0, 5.0              # seconds: an end that takes longer is said with what is left; a room's hook waits this long for one, under its own 10
BLIND = 60.0                        # seconds without a look before that is said
TICK, CLOCK = os.sysconf("SC_CLK_TCK"), getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC)     # what /proc counts a start in, and from when
UNIT = re.compile(r"yerk-(worker|job)-(.+)\.service")
INIT = "bwrap"                      # who takes an orphan inside Claude Code's sandbox, which has a process list of its own: no parent of it


class Proc(NamedTuple):
    """One process as /proc/PID/stat has it; `born` in seconds since the machine started."""
    pid: int
    name: str
    ppid: int
    pgrp: int
    sid: int
    born: float


class Copies(NamedTuple):
    """The processes of one program in one command, the first to start first, and how they started each other."""
    of: list[Proc]
    line: int          # the longest line of them, each started by the one before, by itself or through a shell between the two, that one still there or not
    starters: int      # how many have started another one that runs
    broods: int        # how many have started two or more
    levels: int        # at how many places of a line one has started two or more
    left: int          # how many were seen to start one that runs and have ended since
    fresh: int         # how many began a moment ago (commands' `fresh`) and have outlived what started them already

    def runaway(self, struck: bool) -> bool:
        """Whether they are a command that keeps starting itself: a line of LINE that is half of all, or behind which MANY / 4 ended, or that branches at four
        places or more where a fifth have started two (a pool whose workers have helpers, in a runner five deep, branches at two). Or, `struck` (a start
        refused or one killed for memory a moment ago), LINE beside one they started, and two in three are `fresh`, MANY / 4 ended so, or such a line."""
        n, deep = len(self.of), self.line >= LINE and self.levels >= LINE - 2
        return (deep and 5 * self.broods >= n or self.line >= LINE and (4 * self.left >= MANY or 2 * self.line >= n)
                or struck and self.starters >= LINE and (3 * self.fresh >= 2 * n or 4 * self.left >= MANY or deep))


@dataclass
class Found:
    """One that is being ended, and as it was when it was seen."""
    kind: str                       # "room", "worker" or "job", and its name
    name: str
    program: str
    copies: int
    ran: float                      # seconds since the run of starts began, `since` on the machine's clock
    since: float
    shut: set[int]                  # the sessions nothing is ended in
    sids: set[int]                  # those that end
    seen: float = field(default_factory=time.monotonic)
    left: int = 0                   # what the last look still found of it
    hit: set[int] = field(default_factory=set)     # those signalled so far, and how many looks have found none but them
    stuck: int = 0
    said: bool = False


def read(path: str) -> str:
    with open(path, "rb", 0) as f:
        return f.read().decode(errors="replace")


def began(of: list[Proc]) -> float:
    """When the run of starts the newest of them is in began, a program that had stood long before it left out."""
    at = of[-1].born
    for p in reversed(of):
        if at - p.born > APART:
            break
        at = p.born
    return at


def commands(procs: dict[int, Proc], shut: set[int], fresh: float, known: dict[tuple[int, float], tuple[int, int]] | None = None) -> list[Copies]:
    """Each program that runs MANY times or more in one command of a group: a session (each of a room's shell commands is one) with those its copies made for
    themselves, or copies each in one of its own whose parents are gone, started one right after the other. `shut`: the sessions that are nobody's
    command; `fresh`: since when a start is a fresh one; `known`: each copy's place in its line as last seen and which one started it, written anew."""
    free, out, was = {pid: p for pid, p in procs.items() if p.sid not in shut}, [], dict(known or {})
    if known is not None:
        known.clear()
    for name, n in Counter(p.name for p in free.values()).most_common():
        if n < MANY:
            break
        head: dict[int, int] = {}                     # a session -> an earlier one of the same command, itself for the first
        step, kids, left, lost = dict[int, int](), Counter[int](), dict[int, int](), set[int]()
        stray: dict[int, Proc] = {}

        def first(sid: int) -> int:
            while head.setdefault(sid, sid) != sid:
                sid = head[sid]
            return sid
        same = sorted((p for p in free.values() if p.name == name), key=lambda p: (p.born, p.pid))
        for p in same:
            up = free.get(p.ppid)
            if orphan := p.ppid not in procs or up is not None and up.name == INIT:
                up = None
            for _ in range(LINE):                     # past the shells between two copies, and never round and round
                if up is None or up.name == name:
                    break
                up = free.get(up.ppid)
            if up is not None and up.name == name:
                step[p.pid], kids[up.pid], by = step.get(up.pid, 1) + 1, kids[up.pid] + 1, up.pid
                head[first(p.sid)] = first(up.sid)
            else:
                step[p.pid], by = was.get((p.pid, p.born), (1, 0))
                if by:
                    left[p.pid] = by
                if (orphan or p.ppid not in free and p.sid != p.pid) and p.born >= fresh:      # its parent gone, and no command's own shell
                    lost.add(p.pid)
                if p.sid == p.pid and orphan:                 # in a session of its own and its parent gone: with the one started right before it
                    if (last := stray.get(p.ppid)) is not None and p.born - last.born <= APART:
                        head[first(p.sid)] = first(last.sid)
                    stray[p.ppid] = p
            if known is not None:
                known[p.pid, p.born] = step[p.pid], by
        sets: dict[int, list[Proc]] = {}
        for p in same:
            sets.setdefault(first(p.sid), []).append(p)
        for of in sets.values():
            ids = [p.pid for p in of]
            if len(of) >= MANY:
                out.append(Copies(of, max(step[i] for i in ids), sum(kids[i] > 0 for i in ids), sum(kids[i] > 1 for i in ids),
                                  len({step[i] for i in ids if kids[i] > 1}), len({left[i] for i in ids if i in left}), sum(i in lost for i in ids)))
    return out


class Watcher:
    """The one thread that looks (watch), what it has found and not told yet, and the loop's side of it (keep). `rooms`: the group the rooms' own are
    made in, None for none; `manager`: that of the user's systemd; `workers`, `jobs`: the folders with one for each of this install's; `say`: to the machine room."""

    def __init__(self, rooms: Path | None, manager: Path, workers: Path, jobs: Path, say: Callable[[str], Any], proc: Path = Path("/proc")):
        self.rooms, self.manager, self.say, self.proc = rooms, str(manager), say, str(proc)
        self.folders, self.own = {"worker": str(workers), "job": str(jobs)}, os.getsid(0)
        self.here: list[tuple[str, str, str]] = []           # the groups as they were last listed
        self.ends: dict[str, Found] = {}                     # a group -> the one being ended in it
        self.struck: dict[str, tuple[tuple[int, int], float]] = {}   # a group past MANY -> its refusals and kills, and when they last grew
        self.known: dict[str, dict[tuple[int, float], tuple[int, int]]] = {}     # a group past MANY -> what commands keeps of each copy
        self.doubt: dict[str, float] = {}                    # a group -> since when a command in it starts itself, and grows or was struck
        self.stopped: dict[str, list[int]] = {}              # a room -> how many copies each one ended in it had, not told yet
        self.wrong: dict[str, str] = {}                      # a group -> what its last look failed with, said once
        self.stop, self.looked, self.looks = threading.Event(), time.monotonic(), 0
        self.thread: threading.Thread | None = None
        self.fell = False                                    # the thread has ended once, and that was said
        self.loop: asyncio.AbstractEventLoop | None = None

    # the thread's side
    def watch(self) -> None:
        pause = EVERY
        while not self.stop.wait(pause):
            pause = self.round()
            self.looked, self.looks = time.monotonic(), self.looks + 1

    def round(self) -> float:
        """One look at every group; the seconds until the next. None is looked for anew while one that was found is being ended: that waits for nothing else."""
        if all(f.said for f in self.ends.values()):
            self.here = list(self.groups())
        here = {at for _, _, at in self.here}
        for kind, name, at in self.here:
            try:
                self.look(kind, name, at)
            except OSError:                                  # it went, with the last of what was in it
                here.discard(at)
            except Exception as e:
                if self.wrong.get(at) != (why := f"{type(e).__name__}: {e}"):
                    self.wrong[at] = why
                    self.tell(log.error, "%s %s: the look for a runaway command failed: %s", kind, name, why)
        for at in self.ends.keys() - here:                   # its group went with the last of it
            (f := self.ends.pop(at)).left = 0
            self.over(f)
        for at in {*self.struck, *self.wrong} - here:
            self.calm(at)
        now = time.clock_gettime(CLOCK)                      # a doubt is followed from copy to copy for a second, then looked at four times one
        return min([EVERY, *(SWEEP * 2 ** min(f.stuck, 9) for f in self.ends.values()), *(SWEEP if now - t < 1 else QUICK for t in self.doubt.values())])

    def groups(self) -> Iterator[tuple[str, str, str]]:
        """Every group Yerk made that stands now: its kind, its name, where it is."""
        with suppress(OSError):
            for name in os.listdir(self.rooms) if self.rooms else ():
                if name.startswith(ROOM):
                    yield "room", name.removeprefix(ROOM), f"{self.rooms}/{name}"
        todo = [self.manager]
        while todo:
            at = todo.pop()
            with suppress(OSError):
                for name in os.listdir(at):
                    if name.endswith(".slice"):
                        todo.append(f"{at}/{name}")
                    elif (m := UNIT.fullmatch(name)) and os.path.isdir(f"{self.folders[m[1]]}/{m[2]}"):
                        yield m[1], m[2], f"{at}/{name}"

    def scan(self, pids: list[str]) -> dict[int, Proc]:
        """Those of `pids` that run, as they stand."""
        out = {}
        for pid in pids:
            with suppress(OSError, ValueError, IndexError):
                text = read(f"{self.proc}/{pid}/stat")
                f = text[text.rindex(")") + 2:].split()
                if f[0] not in ("Z", "X"):
                    out[int(pid)] = Proc(int(pid), text[text.index("(") + 1:text.rindex(")")], int(f[1]), int(f[2]), int(f[3]), int(f[19]) / TICK)
        return out

    def look(self, kind: str, name: str, at: str) -> None:
        pids = read(f"{at}/cgroup.procs").split()
        if f := self.ends.get(at):
            self.sweep(f, self.scan(pids))
            if f.left:
                return
            del self.ends[at]
            return self.over(f)
        if len(pids) < MANY:
            return self.calm(at)
        procs, now = self.scan(pids), time.clock_gettime(CLOCK)
        shut = {0, self.own} if kind == "room" or not procs else {0, self.own, min(procs.values(), key=lambda p: (p.born, p.pid)).sid}
        counts = count(f"{at}/memory.events", "oom_kill"), count(f"{at}/pids.events", "max")
        was, grew = self.struck.get(at, (counts, -FRESH))
        self.struck[at] = counts, (grew := now if counts != was else grew)
        struck, doubt = now - grew < FRESH, False
        fresh = max(self.doubt.get(at, now), now - FRESH) - FRESH      # from the first look that doubted it, not this one: looks are far apart on a full machine
        for c in commands(procs, shut, fresh, self.known.setdefault(at, {})):
            if c.runaway(struck):
                start = began(c.of)
                self.ends[at] = f = Found(kind, name, c.of[0].name, len(c.of), now - start, start, shut, {p.sid for p in c.of})
                if kind == "room":                           # kept before the first signal: its call may come back before the last one
                    self.stopped[name] = [*self.stopped.get(name, []), f.copies]
                return self.sweep(f, procs)
            doubt = doubt or c.starters >= LINE and (struck or 4 * sum(now - p.born < FRESH for p in c.of) >= len(c.of))
        if doubt:
            self.doubt.setdefault(at, now)
        else:
            self.doubt.pop(at, None)

    def calm(self, at: str) -> None:
        for kept in (self.struck, self.doubt, self.wrong, self.known):
            kept.pop(at, None)

    def sweep(self, f: Found, procs: dict[int, Proc]) -> None:
        """Every process of the sessions that end killed, by its whole process group at once; with them what one of those started in a session of its own,
        and a copy in one of its own that lost its parent to the sweep before this one."""
        mine: dict[int, Proc] = {}
        for p in sorted(procs.values(), key=lambda p: (p.born, p.pid)):
            if p.sid not in f.shut and (p.sid in f.sids or p.ppid in mine or p.name == f.program and p.born >= f.since
                                        and p.sid == p.pid and p.ppid not in procs):
                f.sids.add(p.sid)
                mine[p.pid] = p
        for group in {p.pgrp if p.pgrp > 1 else -p.pid for p in mine.values()}:
            kill(group)
        f.left, f.stuck = len(mine), f.stuck + 1 if mine.keys() <= f.hit else 0        # one more that got away is looked for again at once
        f.hit |= mine.keys()
        if f.left and not f.said and time.monotonic() - f.seen > SAID:
            self.over(f)

    def over(self, f: Found) -> None:
        if not f.said:
            f.said = True
            self.tell(self.found, f)

    def tell(self, fn: Callable[..., Any], *args: Any) -> None:
        """`fn` on the loop, which is the one that logs, posts and waits."""
        with suppress(RuntimeError):                         # the loop is closed: yerkd ends
            if self.loop is not None:
                self.loop.call_soon_threadsafe(fn, *args)

    # the others' side
    def told(self, room: str, struck: bool = False) -> list[int]:
        """How many copies each runaway ended in the room had, those not told yet, each told once. One that is being ended is waited for, but for one the kernel
        does not let go of (SAID), so what was killed or refused of it meanwhile is counted by now; and, `struck` just now, the look that would find one."""
        end, at, first = time.monotonic() + WAIT, f"{self.rooms}/{ROOM}{room}", self.looks
        struck = struck and self.many(at)
        while time.monotonic() < end and ((f := self.ends.get(at)) and not f.said or struck and (self.looks < first + 2 or at in self.doubt)):
            time.sleep(SWEEP)
        return self.stopped.pop(room, [])

    def many(self, at: str) -> bool:
        with suppress(OSError):
            return len(read(f"{at}/cgroup.procs").split()) >= MANY
        return False

    def found(self, f: Found) -> None:
        line = (f"{words.WORKING if f.left else words.DONE} " + words.RUNAWAY.format(
            who=f"{f.kind} {f.name}", n=f"{f.copies:,}", program=words.line(f.program, 20), ran=words.span(max(f.ran, 1)))
            + (words.RUNAWAY_LEFT.format(n=f.left) if f.left else ""))
        log.warning("%s", line)
        self.say(line)

    async def keep(self, every: float = 5.0) -> None:
        """The loop's side, for as long as yerkd runs: the thread started, and started again if it ever ends; that, and one that has not looked for a
        minute, is said to the machine room once."""
        self.loop, blind = asyncio.get_running_loop(), False
        self.stop.clear()
        try:
            while True:
                try:
                    if self.thread is None or not self.thread.is_alive():
                        again, self.looked = self.thread is not None, time.monotonic()
                        self.thread = threading.Thread(target=self.watch, name="yerk-runaway", daemon=True)
                        self.thread.start()
                        if again:
                            log.error("%s", words.RUNAWAY_AGAIN)
                            if not self.fell:
                                self.say(f"{words.WORKING} {words.RUNAWAY_AGAIN}")
                            self.fell = True
                    was, blind = blind, time.monotonic() - self.looked > BLIND
                    if blind and not was:
                        log.error("%s", words.RUNAWAY_BLIND)
                        self.say(f"{words.NOT_DONE} {words.RUNAWAY_BLIND}")
                except Exception:                            # a thread that could not start is tried again, and never ends yerkd
                    log.exception("the watch over runaway commands could not be seen to")
                await asyncio.sleep(every)
        finally:
            self.stop.set()


def kill(group: int) -> None:
    """SIGKILL to a whole process group, which no start can slip out of; a number under 0 is one process alone, its group's being none that can be named."""
    with suppress(OSError):
        os.killpg(group, signal.SIGKILL) if group > 1 else os.kill(-group, signal.SIGKILL)
