"""A command that keeps starting copies of itself is ended and nothing else is (yerk_ai/runaway.py), over made-up cgroup and /proc trees in a
temporary folder whose kernel is played here: no test starts a process that starts another of its kind. What is ended and what is left alone
(W1 to W3), whose sessions are never touched (W4), that the watcher waits on nothing (W5), what the room and the machine room are told, once (W6), the
cap behind it (W7), and the thread itself (W8). The one test with real processes (W9) starts three that sleep. Every room, job and worker is made up."""
import asyncio
import builtins
import io
import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

import pytest

from fake_channel import ConsoleChannel
from yerk_ai import cgroups, runaway, words, workers
from yerk_ai.engine import SessionTable

from test_cgroups import KILLED, OTHER, ROOM, daemon, unit  # noqa: F401  (unit: a fixture)

STOPPED = ("[stopped] A command of yours kept starting copies of itself, {n} by then, so they were all ended; nothing else of yours was. Find what makes "
           "a copy start the next one before you run it again.")
REFUSED = ("[refused] Your last commands came to the {most} processes and threads this room may have at a time, so {n} more could not start; a program "
           "says only \"Resource temporarily unavailable\" where one did not. Run fewer of them at a time.")
OWN, SYSTEMD = 900, 2                 # the made-up yerkd's session, and who takes an orphan


class Kernel:
    """A made-up machine: its processes, the group each is in, its clock, which only a test moves, and signals, which take a whole process group at once."""

    def __init__(self, root, rooms):
        self.proc, self.rooms, self.manager = root / "proc", rooms, root / "user"
        self.procs, self.at, self.n, self.signals, self.meanwhile = {}, {}, 1000, [], []
        for d in (self.proc, self.manager / "app.slice", root / "workers", root / "jobs"):
            d.mkdir(parents=True)
        self.root, self.said, self.now = root, [], 5000.0

    def group(self, at, kills=0, refused=0):
        at.mkdir(parents=True, exist_ok=True)
        (at / "memory.events").write_text(f"low 0\nhigh 0\nmax 0\noom {kills}\noom_kill {kills}\noom_group_kill 0\n")
        (at / "pids.events").write_text(f"max {refused}\n")
        self.file(at)
        return at

    def start(self, at, name, parent=SYSTEMD, sid=None, age=0.5):
        """One process of group `at`, `age` seconds old; `sid`: the session it is in, 0 one of its own, none its parent's."""
        self.n += 1
        self.procs[self.n] = (name, parent, self.procs[parent][2] if sid is None else sid or self.n, self.now - age)
        self.at[self.n] = at
        self.write(self.n)
        return self.n

    def write(self, pid):
        name, parent, sid, born = self.procs[pid]
        (self.proc / str(pid)).mkdir(exist_ok=True)
        (self.proc / str(pid) / "stat").write_text(f"{pid} ({name}) S {parent} {sid} {sid} 0 -1 4194304 {'0 ' * 12}{int(born * runaway.TICK)} 7000000 1500 {'0 ' * 27}\n")

    def file(self, at):
        (at / "cgroup.procs").write_text("".join(f"{p}\n" for p in self.procs if self.at[p] == at))

    def files(self):
        for at in set(self.at.values()):
            self.file(at)

    def gone(self, pid):
        del self.procs[pid]
        (self.proc / str(pid) / "stat").unlink()
        for p, (name, parent, sid, born) in list(self.procs.items()):
            if parent == pid:
                self.procs[p] = (name, SYSTEMD, sid, born)
                self.write(p)

    def killpg(self, pgrp, sig):
        self.signals.append((pgrp, sig))
        for pid in [p for p, x in self.procs.items() if x[2] == pgrp]:
            self.gone(pid)
        if self.meanwhile:                              # a copy that had got away while the signals went out
            self.meanwhile.pop(0)()
        self.files()

    def watcher(self, rooms=True):
        w = runaway.Watcher(self.rooms if rooms else None, self.manager, self.root / "workers", self.root / "jobs", self.said.append, self.proc)
        w.own, w.tell = OWN, lambda fn, *a: fn(*a)        # the loop's part, at once
        return w


@pytest.fixture
def box(tmp_path, monkeypatch):
    k = Kernel(tmp_path, tmp_path / "unit")
    monkeypatch.setattr(runaway.time, "clock_gettime", lambda clock: k.now)
    monkeypatch.setattr(runaway.os, "killpg", k.killpg)
    monkeypatch.setattr(runaway.os, "kill", lambda pid, sig: pytest.fail(f"one process alone signalled: {pid}"))
    return k


def room(k, name=ROOM, **counts):
    """An open room: its Claude Code and an add-on in yerkd's own session, and a second command of it that only sleeps."""
    at = k.group(k.rooms / f"room-{name}", **counts)
    (k.rooms / "daemon").mkdir(exist_ok=True)
    k.procs[OWN], k.at[OWN] = ("yerkd", 1, OWN, 1.0), k.rooms / "daemon"
    k.write(OWN)
    claude = k.start(at, "claude", OWN, OWN, 600)
    addon = k.start(at, "node", claude, OWN, 590)
    shell = k.start(at, "bash", claude, 0, 30)
    return at, claude, [claude, addon, shell, k.start(at, "sleep", shell, age=30)]


def tree(k, at, parent, n, wide=2, name="python3", own=False, age=0.9):
    """`n` copies, each of which has started `wide` more, `own`: each in a session of its own but the first, which is in its parent's."""
    out = [k.start(at, name, parent, age=age)]
    while len(out) < n:
        out.append(k.start(at, name, out[(len(out) - 1) // wide], 0 if own else None, age - .01 * len(out) / n))
    return out


def looks(w, n=1):
    for _ in range(n):
        pause = w.round()
    return pause


# W1: what is ended
@pytest.mark.parametrize("shape", ["its copies wait", "each in a session of its own", "a line of them", "through a shell each time"])
def test_w1_a_command_that_keeps_starting_itself_is_ended_whole_at_one_look_and_nothing_else_of_its_room(box, shape):
    at, claude, others = room(box)
    shell = box.start(at, "bash", claude, 0, 1)
    if shape == "through a shell each time":
        last, mine = [shell], [shell]
        for _ in range(6):
            last = [box.start(at, "python3", box.start(at, "sh", p)) for p in last for _ in "ab"]
            mine += last
        mine = [p for p in box.procs if p not in others and p != OWN]
    else:
        mine = [shell, *tree(box, at, shell, 64, 1 if shape == "a line of them" else 2, own="session" in shape)]
    box.files()
    w = box.watcher()
    assert looks(w) == runaway.SWEEP and not set(mine) & set(box.procs) and set(others) <= set(box.procs)
    assert {s for _, s in box.signals} == {signal.SIGKILL} and not {OWN, claude, others[2]} & {p for p, _ in box.signals}
    assert box.said == [] and looks(w) == runaway.EVERY and not w.ends          # said once a look found nothing left of it
    n, program = (126, "sh") if "shell" in shape else (64, "python3")       # as many of the one as of the other: the first to start names it
    assert box.said == [f"{words.DONE} ended a command that kept starting copies of itself: room {ROOM}, {n} copies of {program}, 1 s after the first"]
    assert w.told(ROOM) == [n] and w.told(ROOM) == [] and looks(w, 3) == runaway.EVERY and len(box.said) == 1


@pytest.mark.parametrize("own", [False, True])
def test_w1_copies_that_each_outlive_the_one_before_are_followed_from_look_to_look(box, own):
    """No line of them ever stands whole: at each look a copy has started the next two, and by the one after it is gone."""
    at, claude, others = room(box)
    last = [box.start(at, "python3", SYSTEMD, 0 if own else 5000, .3 + .001 * i) for i in range(50)]
    w, took = box.watcher(), 0
    while not box.signals and took < 12:
        up = [box.start(at, "python3", p, 0 if own else None, .1) for p in last[:12] for _ in "ab"]
        box.files()
        w.round()
        took += 1
        if not box.signals:
            for p in last[:12]:
                box.gone(p)
            last = up + last[12:]
    assert 4 <= took <= 7, "a line of six, seen as it grew"
    looks(w, 2)
    assert set(box.procs) == {OWN, *others} and w.told(ROOM) and box.said[0].startswith(f"{words.DONE} ended a command")


@pytest.mark.parametrize("struck", ["a start refused", "one killed for memory"])
@pytest.mark.parametrize("where", ["in the room's shell", "in its sandbox"])
def test_w1_copies_held_at_the_rooms_cap_are_ended_at_the_first_start_refused_or_kill_after_they_were_seen(box, struck, where):
    """A shell that calls itself has filled the cap in no time: each copy has lost its parent and waits to start the next, and no line stands. In the
    sandbox, which has a process list of its own, its init takes the orphans, a process of the very command."""
    at, claude, others = room(box, kills=3, refused=40)            # both from before: no news
    shell, heir = box.start(at, "bash", claude, 0, .6), SYSTEMD
    if where == "in its sandbox":
        heir = box.start(at, "bwrap", box.start(at, "bwrap", shell, age=.6), age=.6)
        shell = box.start(at, "bash", heir, 0, .6)
    for _ in range(8):
        box.start(at, "bash", box.start(at, "bash", heir, shell, .5), age=.5)
    for _ in range(70):
        box.start(at, "bash", heir, shell, .5)
    box.files()
    w = box.watcher()
    assert looks(w, 3) == runaway.SWEEP and not box.signals and w.told(ROOM) == []
    box.group(at, *((3, 41) if struck == "a start refused" else (4, 40)))
    looks(w, 2)
    left = {p for p in box.procs if box.procs[p][0] == "bwrap"}   # the kernel ends these with the command they hold
    assert set(box.procs) - left == {OWN, *others, *([shell - 3] if left else [])} and w.told(ROOM) == [87]


def test_w1_a_tree_too_wide_to_tell_by_its_branches_is_ended_at_the_first_start_refused(box):
    """Each copy started many: few of them have, so it may be a build. A line of six that branches all the way down as the cap is full is none."""
    at, claude, others = room(box)
    shell, top = box.start(at, "bash", claude, 0, 4), None
    for _ in range(6):                                            # six down, each of them with a second beside it that has ten of its own
        top = box.start(at, "python3", top or shell, age=3)
        side = box.start(at, "python3", top, age=3)
        for _ in range(13):
            box.start(at, "python3", side, age=3)
    box.files()
    w = box.watcher()
    looks(w, 2)
    assert not box.signals
    box.group(at, refused=5)
    looks(w, 2)
    assert set(box.procs) == {OWN, *others} and w.told(ROOM) == [90]


@pytest.mark.parametrize("later, ended", [(0.0, True), (1.2, True), (4.0, False)])
def test_w1_what_began_a_moment_ago_is_told_from_the_first_look_that_doubted_it(box, later, ended):
    """On a machine whose cores are all taken the next look comes late: what was fresh at the one before still is, for FRESH seconds and no longer."""
    at, claude, others = room(box)
    shell = box.start(at, "python3", claude, 0, 1)
    for _ in range(10):
        box.start(at, "python3", box.start(at, "python3", SYSTEMD, shell, .9), age=.9)
    for _ in range(60):
        box.start(at, "python3", SYSTEMD, shell, .9)
    box.files()
    w = box.watcher()
    looks(w)
    box.now += later
    box.group(at, refused=1)
    looks(w, 2)
    assert (set(box.procs) == {OWN, *others}) == ended == bool(w.told(ROOM))


# W2: it is looked for again until nothing is left
def test_w2_a_copy_started_while_the_rest_were_being_ended_is_ended_too_wherever_it_went(box):
    at, claude, others = room(box)
    shell = box.start(at, "bash", claude, 0, 1)
    box.meanwhile = [lambda: box.start(at, "python3", SYSTEMD, shell, -.1),         # in the command's own session
                     lambda: box.start(at, "python3", SYSTEMD, 0, -.2),             # in one of its own, its parent ended by the signals before it
                     lambda: tree(box, at, box.start(at, "python3", SYSTEMD, 0, -.2), 3, own=True, age=-.3)]
    tree(box, at, shell, 70)
    innocent = box.start(at, "python3", SYSTEMD, 0, 400)          # a server of the room's left running long ago, by the same program
    box.files()
    w = box.watcher()
    assert looks(w) == runaway.SWEEP and box.said == [] and len(box.procs) > len(others) + 2
    for _ in range(4):
        assert w.round() == runaway.SWEEP or not w.ends           # each look finds one more, so the next comes as soon
    assert set(box.procs) == {OWN, *others, innocent} and w.told(ROOM) == [70] and len(box.said) == 1


def test_w2_no_group_is_listed_while_one_is_being_ended_and_one_that_goes_with_the_last_of_it_ends_it(box, monkeypatch):
    """The end waits for no more of the kernel than its own group's two kinds of file; a room's group is taken away with its last process."""
    (box.root / "jobs" / "nightly").mkdir()
    at = box.group(box.manager / "app.slice" / "yerk-job-nightly.service")
    tree(box, at, box.start(at, "sh", box.start(at, "python3", SYSTEMD, 0, 9), 0, 1), 64)
    box.files()
    w, listed, real = box.watcher(rooms=False), [], os.listdir
    monkeypatch.setattr(runaway.os, "listdir", lambda d: listed.append(str(d)) or real(d))
    assert looks(w) == runaway.SWEEP and len(listed) == 2 and box.said == []            # the manager's folder and its one slice
    (at / "cgroup.procs").unlink()
    assert looks(w) == runaway.EVERY and len(listed) == 2 and len(box.said) == 1 and not w.ends
    looks(w)
    assert len(listed) == 4


def test_w2_one_the_kernel_does_not_let_go_of_is_said_with_what_is_left_once_and_goes_on_being_ended(box, monkeypatch):
    at, claude, others = room(box)
    tree(box, at, box.start(at, "bash", claude, 0, 1), 64)
    box.files()
    monkeypatch.setattr(runaway.os, "killpg", lambda pgrp, sig: box.signals.append((pgrp, sig)))
    w = box.watcher()
    pauses = [w.round() for _ in range(9)]
    assert pauses[0] == runaway.SWEEP and pauses[-1] == runaway.EVERY and len(box.signals) == 9 and box.said == []
    w.ends[str(at)].seen -= runaway.SAID
    looks(w, 3)
    assert box.said == [f"{words.WORKING} ended a command that kept starting copies of itself: room {ROOM}, 64 copies of python3, 1 s after the first; the "
                        "system has not let go of 65 of its processes yet"]
    began = time.monotonic()
    assert w.told(ROOM) == [64] and time.monotonic() - began < 2          # and no call of the room waits for it any more


# W3: what is left alone
def nested(k, at, top, packages, each, name="node"):
    """A test run over many packages, as npm starts one: a runner in each, with its own pool."""
    run = k.start(at, name, k.start(at, name, top, age=3), age=3)
    for _ in range(packages):
        runner = k.start(at, name, k.start(at, name, run, age=.4), age=.4)
        for _ in range(each):
            k.start(at, name, k.start(at, name, runner, age=.3), age=.2)


def lone(k, at, top, n, name="python3"):
    for _ in range(n):
        k.start(at, name, top, age=.4)


def workers_of(k, at, top):
    run = tree(k, at, top, 5, 1)[-1]
    return [k.start(at, "python3", run) for _ in range(12)]


ALONE = {
    "a pool of 200 under one parent": lambda k, at, sh: lone(k, at, k.start(at, "python3", sh), 200),
    "such a pool at the end of a line of five": lambda k, at, sh: lone(k, at, tree(k, at, sh, 5, 1)[-1], 200),
    "300 processes of ten programs": lambda k, at, sh: [tree(k, at, sh, 30, name=f"prog{i}") for i in range(10)],
    "twelve workers with four helpers each, in a runner five deep": lambda k, at, sh: [lone(k, at, w, 4) for w in workers_of(k, at, sh)],
    "such workers whose helpers have two of their own": lambda k, at, sh: [lone(k, at, k.start(at, "python3", w), 2) for w in workers_of(k, at, sh) for _ in "abc"],
    "a recursion five deep": lambda k, at, sh: tree(k, at, sh, 62, 3, name="make")[:0] or tree(k, at, sh, 31, name="make"),
    "a browser": lambda k, at, sh: lone(k, at, k.start(at, "chrome", k.start(at, "chrome", k.start(at, "chrome", sh))), 120, "chrome"),
    "a test run over ten packages": lambda k, at, sh: nested(k, at, sh, 10, 11),
    "sixteen runners with a line of four each": lambda k, at, sh: [tree(k, at, p, 4, 1) for p in tree(k, at, sh, 17, 16)[1:]],
    "80 jobs in the background with two workers each": lambda k, at, sh: [lone(k, at, k.start(at, "python3", SYSTEMD, sh, .4), 2) for _ in range(80)],
    "80 servers gone to the background": lambda k, at, sh: [k.start(at, "python3", SYSTEMD, 0, .4) for _ in range(80)]}


@pytest.mark.parametrize("what", ALONE)
@pytest.mark.parametrize("struck", ["", "a start refused", "one killed for memory"])
def test_w3_what_only_has_many_processes_is_left_alone_even_as_a_start_is_refused_or_one_is_killed(box, what, struck):
    at, claude, others = room(box)
    ALONE[what](box, at, box.start(at, "bash", claude, 0, 3))
    box.files()
    w, all_of_them = box.watcher(), set(box.procs)
    assert len(all_of_them) > runaway.MANY
    for n in range(8):
        if struck:
            box.group(at, *((0, n) if struck == "a start refused" else (n, 0)))
        looks(w)
    assert box.signals == [] and set(box.procs) == all_of_them and box.said == [] and w.told(ROOM) == []


def test_w3_a_pool_whose_parent_was_killed_for_memory_is_left_alone_too(box):
    """At the end of a line, its workers have all outlived what started them: one that started many is no line of starters."""
    at, claude, others = room(box)
    line = tree(box, at, box.start(at, "bash", claude, 0, 3), 5, 1)
    lone(box, at, line[-1], 100)
    box.files()
    w = box.watcher()
    looks(w, 2)
    box.gone(line[-1])
    box.group(at, kills=1)
    looks(w, 4)
    assert box.signals == [] and len(box.procs) > 100


def test_w3_a_command_of_20_processes_killed_for_memory_is_no_news_and_its_group_is_one_small_file(box, monkeypatch):
    at, claude, others = room(box, kills=1)
    tree(box, at, box.start(at, "bash", claude, 0, 3), 20)
    box.files()
    opened, real = [], builtins.open
    monkeypatch.setattr(builtins, "open", lambda f, *a, **k: opened.append(Path(f).name) or real(f, *a, **k))
    assert looks(box.watcher()) == runaway.EVERY and opened == ["cgroup.procs"] and box.signals == []


# W4: whose processes are never taken
@pytest.mark.parametrize("kind", ["worker", "job"])
@pytest.mark.parametrize("where", ["app.slice", "yerk.slice/yerk-jobs.slice"])
def test_w4_in_a_units_group_the_session_of_its_first_process_is_never_taken_wherever_the_unit_sits(box, kind, where):
    """A worker's Claude Code and its add-ons, or a job's runner: the shell it started is ended, and it lives to say so."""
    (box.root / f"{kind}s" / "ab12cd").mkdir()
    at = box.group(box.manager / where / f"yerk-{kind}-ab12cd.service")
    first = box.start(at, "python3", SYSTEMD, 0, 90)              # the same program as the copies
    beside, shell = box.start(at, "python3", first, age=80), box.start(at, "sh", first, 0, 2)
    tree(box, at, shell, 64)
    box.files()
    w = box.watcher(rooms=False)
    looks(w, 2)
    assert set(box.procs) == {first, beside} and box.said == [
        f"{words.DONE} ended a command that kept starting copies of itself: {kind} ab12cd, 64 copies of python3, 1 s after the first"]
    assert w.stopped == {}                                        # no room's: a job's is told by its run's end, as any


def test_w4_a_runaway_in_a_session_that_is_nobodys_command_is_left_to_the_cap(box):
    """An add-on that starts itself in yerkd's own session: ending that session would take the room's Claude Code, yerkd and every other room."""
    at, claude, others = room(box)
    tree(box, at, others[1], 64, name="node")
    box.files()
    looks(box.watcher(), 3)
    assert box.signals == [] and len(box.procs) > 64


def test_w4_only_this_installs_own_units_are_looked_at_and_no_add_ons_unit(box):
    (box.root / "workers" / "ab12cd").mkdir()
    for name in ("yerk-worker-ffffff", "yerk-worker-ab12cd-addons", "yerk-job-of-another", "someone-elses", "yerkd"):
        at = box.group(box.manager / "app.slice" / f"{name}.service")
        tree(box, at, box.start(at, "sh", box.start(at, "python3", SYSTEMD, 0, 90), 0, 2), 64)
    box.files()
    w = box.watcher()
    assert list(w.groups()) == [] and looks(w, 2) == runaway.EVERY and box.signals == []


def test_w4_a_signal_to_a_group_never_names_group_one_or_none(monkeypatch):
    """killpg(1) would be every process of the user's and killpg(0) yerkd's own group: a process with such a group is signalled alone."""
    sent = []
    monkeypatch.setattr(runaway.os, "killpg", lambda g, s: sent.append(("group", g, s)))
    monkeypatch.setattr(runaway.os, "kill", lambda p, s: sent.append(("one", p, s)))
    w = runaway.Watcher(None, Path("/nonexistent"), Path("/nonexistent"), Path("/nonexistent"), sent.append)
    f = runaway.Found("room", ROOM, "python3", 3, 1.0, 9.0, {0}, {77})
    w.sweep(f, {p: runaway.Proc(p, "python3", 2, g, 77, 5.0) for p, g in ((501, 0), (502, 1), (503, 503), (504, 503))})
    assert sorted(sent) == [("group", 503, signal.SIGKILL), ("one", 501, signal.SIGKILL), ("one", 502, signal.SIGKILL)] and f.left == 4


# W5: it waits on nothing
def test_w5_the_watcher_starts_nothing_writes_nothing_and_reads_four_kinds_of_file_alone(box, monkeypatch):
    """While a runaway has the machine a start hangs, and a read of cmdline can: one of either would end the watch with the rest."""
    at, claude, others = room(box)
    tree(box, at, box.start(at, "bash", claude, 0, 1), 64)
    box.files()
    w, opened, real = box.watcher(), set(), builtins.open
    w.tell = lambda fn, *a: None

    def no(*a, **k):
        raise AssertionError("the watcher started something, or wrote")

    def only(f, mode="r", *a, **k):
        opened.add(Path(f).name)
        assert mode in ("r", "rb"), (f, mode)
        return real(f, mode, *a, **k)
    killpg = box.killpg
    with monkeypatch.context() as m:
        m.setattr(runaway.os, "killpg", lambda g, s: box.signals.append((g, s)))
        for where, name in ((subprocess, "Popen"), (threading.Thread, "start"), (os, "fork"), (os, "posix_spawn"), (os, "system"), (os, "open"),
                            (io, "open"), (os, "write"), (runaway.log, "_log")):
            m.setattr(where, name, no)
        m.setattr(builtins, "open", only)
        w.round()
    assert box.signals and opened == {"cgroup.procs", "stat", "memory.events", "pids.events"} and not w.wrong
    killpg(box.signals[0][0], signal.SIGKILL)


# W6: what is said
def call(y, sid="sid-1", auth=None, event="PostToolUseFailure"):
    """What yerkd's hook answers as a tool call of the room's came back: the lines beside it."""
    out = asyncio.run(y.hook({"hook_event_name": event, "session_id": sid, "tool_name": "Bash", "tool_use_id": "toolu_1", "error": "Exit code 137"}, auth))
    return out.get("hookSpecificOutput", {}).get("additionalContext", "").splitlines()


@pytest.fixture
def told_room(unit, tmp_path):  # noqa: F811
    y = daemon(tmp_path)
    for name, sid in ((ROOM, "sid-1"), (OTHER, "sid-2")):
        y.add_room(name, ConsoleChannel())
        SessionTable(y.state / "sessions.json").bind(name, sid, "one")
    (group := unit / f"room-{ROOM}").mkdir()

    def counts(kills=0, refused=0):
        (group / "memory.events").write_text(f"low 0\nhigh 0\nmax 0\noom {kills}\noom_kill {kills}\noom_group_kill 0\n")
        (group / "pids.events").write_text(f"max {refused}\n")
    counts()
    return y, counts


def test_w6_the_room_is_told_once_beside_that_call_in_place_of_the_killed_line_and_never_to_a_copys_own_call(told_room):
    y, counts = told_room
    assert call(y) == []
    y.runaways.stopped[ROOM] = [1212]
    counts(kills=31, refused=900)                                 # the same event's: never beside it, nor at the next call
    assert call(y, "sid-copy", {"kind": "room", "room": ROOM}) == [] == call(y, "sid-2")
    assert call(y) == [STOPPED.format(n="1,212")]
    assert call(y) == [] == call(y, event="PostToolUse")
    counts(kills=33, refused=900)
    assert call(y) == [KILLED.format(n=2)] and call(y) == []      # a kill after it is news again


def test_w6_a_runaway_still_being_ended_is_waited_for_so_its_last_kills_are_counted_with_it(told_room):
    y, counts = told_room
    y.runaways.stopped[ROOM] = [70]
    y.runaways.ends[f"{y.runaways.rooms}/room-{ROOM}"] = runaway.Found("room", ROOM, "python3", 70, 1.0, 0.0, {0}, {77})
    waited, real = [], time.sleep

    def over(s):                                                  # the last of it ends, and the kernel's count with it, while the hook waits
        waited.append(s)
        if len(waited) == 3:
            counts(kills=5)
            y.runaways.ends.clear()
        real(0)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(runaway.time, "sleep", over)
        assert call(y) == [STOPPED.format(n=70)] and len(waited) == 3
    assert call(y) == []


@pytest.mark.parametrize("found", ["at the next look", "after it was in doubt", "never", "a group of under 60"])
def test_w6_a_call_that_comes_back_before_the_look_that_finds_its_runaway_waits_for_it_and_no_other_does(told_room, found):
    """The kernel killed the command's own shell, or the first copy failed: its call is back while the copies go on, and the next look ends them."""
    y, counts = told_room
    w, n = y.runaways, 64 if found != "a group of under 60" else 59
    at, waited, real = f"{w.rooms}/room-{ROOM}", [], time.sleep
    Path(at, "cgroup.procs").write_text("".join(f"{10 ** 6 + i}\n" for i in range(n)))
    counts(kills=7, refused=3)

    def go_on(s):                                                 # the watch's thread, a look at each of these
        waited.append(s)
        w.looks += 1
        if found == "after it was in doubt":
            w.doubt = {at: 1.0} if len(waited) < 5 else {}
        if len(waited) == {"at the next look": 1, "after it was in doubt": 5}.get(found):
            w.stopped[ROOM] = [64]
            counts(kills=9, refused=4)                            # what was killed or refused of it until its end
        real(0)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(runaway.time, "sleep", go_on)
        said = call(y)
    if found in ("never", "a group of under 60"):
        assert said == [KILLED.format(n=7), REFUSED.format(n=3, most="1,500")] and len(waited) == (2 if found == "never" else 0)
    else:
        assert said == [STOPPED.format(n=64)] and len(waited) == (2 if found == "at the next look" else 5)
    assert call(y) == []


def test_w6_starts_the_cap_refused_with_no_runaway_found_get_a_line_of_their_own(told_room):
    y, counts = told_room
    counts(refused=1234)
    assert call(y) == [REFUSED.format(n="1,234", most="1,500")] and call(y) == []
    counts(kills=2, refused=1236)
    assert call(y) == [KILLED.format(n=2), REFUSED.format(n=2, most="1,500")] and call(y) == []
    out = asyncio.run(y.hook({"hook_event_name": "UserPromptSubmit", "session_id": "sid-1", "prompt": "hi"}))
    assert "[refused]" not in out["hookSpecificOutput"]["additionalContext"]
    counts(kills=2, refused=1237)
    from yerk_ai import context
    said = asyncio.run(y.hook({"hook_event_name": "UserPromptSubmit", "session_id": "sid-1", "prompt": "hi"}))["hookSpecificOutput"]["additionalContext"]
    line = REFUSED.format(n=1, most="1,500")
    assert line in said.splitlines() and context.hook_parts("UserPromptSubmit", said)["killed"] == len(line)
    assert context.hook_parts("UserPromptSubmit", STOPPED.format(n=3)) == {"killed": len(STOPPED.format(n=3)), context.OTHER: 0}


def test_w6_the_daemons_own_watcher_looks_at_its_rooms_its_workers_and_its_jobs_and_tells_the_machine_room(told_room, unit, monkeypatch):  # noqa: F811
    y, counts = told_room
    w, said = y.runaways, []
    assert (w.rooms, Path(w.manager), w.folders) == (unit, workers.own_cgroup("x").parents[1], {"worker": str(y.workers.conf.root), "job": str(y.state / "jobs")})

    async def alert(job, line, run_id):
        said.append((job, line, run_id))

    async def one():
        monkeypatch.setattr(y.jobs, "alert", alert)
        w.found(runaway.Found("job", "nightly", "sh`\n@x", 1500, 62.0, 0.0, {0}, {7}))
        while not said:
            await asyncio.sleep(0)
    asyncio.run(one())
    assert said == [(None, f"{words.DONE} ended a command that kept starting copies of itself: job nightly, 1,500 copies of sh` @x, 1 min after the first", 0)]


# W7: the cap behind it
def test_w7_a_rooms_group_gets_its_cap_beside_its_memory_lines_and_a_refusal_of_the_one_keeps_the_others(unit, caplog, monkeypatch):  # noqa: F811
    groups, asked, real = cgroups.Groups({}), [], Path.write_text
    at = groups.enter(ROOM, 1)
    assert {f.name: f.read_text() for f in at.iterdir()} == {"memory.max": str(4 << 30), "memory.swap.max": str(1 << 30), "pids.max": "1500"}

    def write(self, text, *a, **k):
        if self.name == "cgroup.subtree_control":
            asked.append(text)
            if text == "+pids":
                raise OSError(22, "Invalid argument")
        return real(self, text, *a, **k)
    monkeypatch.setattr(Path, "write_text", write)
    groups = cgroups.Groups({"tasks_max": 900})
    assert asked == ["+memory", "+pids"] and groups.unit == unit and caplog.text.count("no cap on how many processes one may have") == 1
    at = groups.enter(OTHER, 1)
    assert {f.name for f in at.iterdir()} == {"memory.max", "memory.swap.max"} and "no memory group" not in caplog.text
    assert groups.enter(f"{OTHER}-2", 1) and caplog.text.count("no cap on") == 1           # said once, not at each room


def test_w7_an_install_sets_its_own_cap_and_what_is_no_count_is_said_and_never_written(caplog):
    assert cgroups.limits({"tasks_max": 4000})["pids.max"] == 4000 and workers.tasks_max({"tasks_max": 4000}) == 4000 and not caplog.text
    for bad in ("lots", 0, -1, True, 2.5):
        assert cgroups.limits({"tasks_max": bad})["pids.max"] == 1500 and f"rooms: tasks_max {bad!r} is not a count; a room gets 1500" in caplog.text
    for bad in ("1500", "max", 0, -1, True, 2.5):
        assert workers.tasks_max({"tasks_max": bad}) == 1500 and f"workers: tasks_max {bad!r} is not a count; a worker gets 1500" in caplog.text


# W8: the thread
def until(test, timeout=30):
    end = time.monotonic() + timeout
    while not test():
        assert time.monotonic() < end, "it did not come"
        time.sleep(0.005)


def test_w8_a_watch_that_ends_is_started_again_and_said_once_and_one_that_hangs_is_said_too(box, caplog, monkeypatch):
    w = box.watcher()
    monkeypatch.setattr(runaway, "EVERY", 0.005)
    died, hang, looked = [], threading.Event(), []

    def once(self=w):
        looked.append(1)
        if len(died) < 2:
            died.append(threading.current_thread())
            raise SystemExit                                      # ends a thread with nothing printed
        if len(looked) == 6:
            hang.wait(30)
        return 0.005
    w.round = once

    async def run():
        task = asyncio.create_task(w.keep(0.01))
        await asyncio.to_thread(until, lambda: len(looked) >= 5)
        assert box.said == [f"{words.WORKING} {words.RUNAWAY_AGAIN}"] and w.thread.is_alive() and w.thread not in died and w.thread.daemon
        await asyncio.to_thread(until, lambda: len(looked) == 6)
        monkeypatch.setattr(runaway, "BLIND", 0.05)
        await asyncio.to_thread(until, lambda: len(box.said) > 1)
        await asyncio.sleep(0.05)
        assert box.said[1:] == [f"{words.NOT_DONE} {words.RUNAWAY_BLIND}"]
        hang.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(run())
    w.thread.join(30)
    assert not w.thread.is_alive() and caplog.text.count(words.RUNAWAY_AGAIN) == 2          # the log has each


def test_w8_a_look_that_fails_at_one_group_is_logged_once_and_the_others_are_looked_at_all_the_same(box, caplog):
    at, claude, others = room(box, OTHER)
    box.group(box.rooms / "room-a-broken-one")
    at, claude, others2 = room(box)
    tree(box, at, box.start(at, "bash", claude, 0, 1), 64)
    box.files()
    w, real = box.watcher(), runaway.Watcher.look
    w.look = lambda kind, name, at: real(w, kind, name, at) if name != "a-broken-one" else (_ for _ in ()).throw(ValueError("no such thing"))
    looks(w, 4)
    assert set(box.procs) == {OWN, *others, *others2}
    assert caplog.text.count("room a-broken-one: the look for a runaway command failed: ValueError: no such thing") == 1


def test_w8_a_yerkd_handed_no_group_on_a_machine_with_no_units_looks_at_nothing_and_goes_on(tmp_path):
    w = runaway.Watcher(None, tmp_path / "none", tmp_path, tmp_path, pytest.fail)
    assert list(w.groups()) == [] and looks(w, 2) == runaway.EVERY and w.told(ROOM) == []


# W9: the real kernel
@pytest.mark.skipif(not Path("/proc/self/stat").is_file(), reason="reads Linux's /proc")
def test_w9_a_real_session_is_read_as_the_kernel_has_it_and_ended_whole_and_the_one_beside_it_is_not():
    ours = subprocess.Popen(["sh", "-c", "sleep 60 & sleep 60 & wait"], start_new_session=True)
    beside = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        w = runaway.Watcher(None, Path("/nonexistent"), Path("/nonexistent"), Path("/nonexistent"), pytest.fail)

        def group():
            return w.scan([p.name for p in Path("/proc").iterdir() if p.name.isdigit() and os.path.exists(f"/proc/{p.name}") and sid(p.name) in (ours.pid, beside.pid)])

        def sid(pid):
            try:
                return os.getsid(int(pid))
            except OSError:
                return 0
        until(lambda: sorted(p.name for p in group().values()) == ["sh", "sleep", "sleep", "sleep"])
        found = group()
        now = time.clock_gettime(runaway.CLOCK)
        assert {(p.sid, p.pgrp) for p in found.values()} == {(ours.pid, ours.pid), (beside.pid, beside.pid)} and all(-1 < now - p.born < 60 for p in found.values())
        assert sum(p.ppid == ours.pid for p in found.values()) == 2
        f = runaway.Found("room", ROOM, "sleep", 2, 1.0, now, {0, os.getsid(0)}, {ours.pid})
        w.sweep(f, found)
        assert f.left == 3 and ours.wait(30) == -signal.SIGKILL and beside.poll() is None
        until(lambda: [p.pid for p in group().values()] == [beside.pid])
    finally:
        for p in (ours, beside):
            p.kill()
            p.wait()


def test_the_settings_page_says_what_each_cap_is():
    from yerk_ai.config import YERKD_WORDS
    assert "1500" in YERKD_WORDS["rooms"]["tasks_max"] and "1500" in YERKD_WORDS["workers"]["tasks_max"]
    assert json.dumps(cgroups.LIMITS["tasks_max"]) == '["pids.max", "1500"]' and workers.TASKS_MAX == 1500
