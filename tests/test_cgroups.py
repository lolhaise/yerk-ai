"""A memory group for each room, apart from yerkd's own (yerk_ai/cgroups.py), over a made-up cgroup tree in a temporary folder:
yerkd's start readies its unit's group, a room's Claude Code is in its room's group before it starts anything, with the three
numbers of [rooms], and the group goes once its last process has ended (T1); with no such group over yerkd every room starts as
before and the doctor says so (T2); a process the kernel killed for memory is told to its room once, at its next message (T4).
The finder's and the unit file's own tests are in test_deploy.py (T3, T5). Part two, test_2t...: the same line beside the next tool
call of the turn it fell in (2T1, 2T2), whom a kill takes, a command before Claude Code before yerkd (2T3; the unit's own line, 2T4, in
test_deploy.py), no line that slows a room unless set (2T5), and yerkd's own minute (2T6). Every room, account and folder is made up."""
import asyncio
import contextlib
import errno
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from fake_channel import ConsoleChannel
from helpers import Driven, ask
from yerk_ai import cgroups, context, doctor, hidden, hooks, retention, scope, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE, budgets, rooms
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomSpec, SessionTable

FAKE = Path(__file__).with_name("fake_claude.py")
ROOM, OTHER = "example-room", "example-quiet"
UNIT = f"user.slice/user-{os.getuid()}.slice/user" + chr(64) + f"{os.getuid()}.service/app.slice/yerkd-test.service"
KILLED = ("[killed] Your last commands went past the memory this room has (4 GB), so the system stopped {n} of their processes; a "
          "shell says only Killed where it did. Run fewer of them at a time.")
SHARED = ("[killed] The memory all rooms share ran out{most}, so the system stopped {n} of the processes your last commands started; a "
          "shell says only Killed where it did. Run fewer of them at a time.")
TOGETHER = (f"{words.WORKING} rooms' memory: yerkd has no group apart from its rooms', so one room's heavy commands can slow or stop them "
            "all; run it from units/yerkd.service as that file is now (systemd 254 or newer)")


def up(pid):
    """A process that runs: one that ended and waits to be reaped is in no group any more."""
    try:
        return (Path("/proc") / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def until(test, timeout=10):
    end = time.monotonic() + timeout
    while not test() and time.monotonic() < end:
        time.sleep(0.01)
    assert test()


@pytest.fixture
def unit(tmp_path, monkeypatch):
    """The group of yerkd's unit in a made-up tree, yerkd in its subgroup. The kernel's part that a folder does not play: a group
    that holds a live process is not removed (EBUSY), one that is takes its own files with it, and a controller handed on stays so."""
    at = tmp_path / "cgroup" / UNIT
    (at / cgroups.DAEMON).mkdir(parents=True)
    (at / "cgroup.subtree_control").write_text("")
    (tmp_path / "own").write_text(f"0::/{UNIT}/{cgroups.DAEMON}\n")
    monkeypatch.setattr(cgroups, "ROOT", tmp_path / "cgroup")
    monkeypatch.setattr(cgroups, "OWN", tmp_path / "own")
    real, write = Path.rmdir, Path.write_text

    def write_text(self, text, *a, **kw):
        if self.name == "cgroup.subtree_control" and text.startswith("+"):       # each adds one to those handed on, and is read back so
            text = " ".join([*(self.read_text().split() if self.is_file() else []), text[1:]])
        return write(self, text, *a, **kw)
    monkeypatch.setattr(Path, "write_text", write_text)

    def rmdir(self):
        if self.parent == at and self.is_dir():
            procs = self / "cgroup.procs"
            if procs.is_file() and any(up(p) for p in procs.read_text().split()):
                raise OSError(errno.EBUSY, os.strerror(errno.EBUSY), str(self))
            for f in self.iterdir():
                f.unlink()
        real(self)
    monkeypatch.setattr(Path, "rmdir", rmdir)
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    return at


def daemon(tmp_path, table=""):
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (private / "yerkd.toml").write_text(table)
    (state := tmp_path / "state").mkdir()
    return Yerkd(private, state, only_account=Account("one", tmp_path / "cfg"))


def process(tmp_path, groups, room=ROOM):
    return Driven(RoomSpec(room=room, model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"), tmp_path / "state",
                       groups=groups)


def numbers(group):
    return {f: (group / f).read_text() for f in ("memory.high", "memory.max", "memory.swap.max", "pids.max")}


# T1
def test_t1_yerkds_start_readies_its_units_group_and_a_rooms_claude_code_is_in_its_own_before_its_first_child(unit, tmp_path, monkeypatch):
    """The whole road, a message to a room of yerkd's: the stand-in's first act is a child that reads who is in the room's group,
    and it is there already, under the pid yerkd knows it by; the numbers are [rooms]'s; idle, its process ends and the group goes."""
    group, first = unit / f"room-{ROOM}", tmp_path / "first"
    (claude := tmp_path / "claude").write_text(f'#!/bin/sh\ncat "{group}/cgroup.procs" >"{first}"\necho $$ >>"{first}"\nexec "{FAKE}" "$@"\n')
    claude.chmod(0o700)
    monkeypatch.setenv("YERK_CLAUDE", str(claude))
    y = daemon(tmp_path, '[rooms]\nmemory_high = "200M"\nmemory_max = "300m"\nswap_max = 52428800\ntasks_max = 700\n')
    assert (unit / "cgroup.subtree_control").read_text() == "memory pids"
    room = y.add_room(ROOM, ConsoleChannel())
    room._start(y.accounts[0], fresh=True)
    pid = str(room.rp.proc.pid)
    until(lambda: first.is_file() and len(first.read_text().split()) == 2)
    assert first.read_text().split() == [pid, pid]
    assert numbers(group) == {"memory.high": str(200 << 20), "memory.max": str(300 << 20), "memory.swap.max": str(50 << 20), "pids.max": "700"}
    assert ask(room.rp, "the plan for the week", 20).text == "echo: the plan for the week"      # started through it, it answers as ever
    assert sorted(p.name for p in unit.glob("*/")) == [cgroups.DAEMON, f"room-{ROOM}"]
    room.shutdown()
    until(lambda: not group.exists())


def test_t1_with_no_rooms_table_a_room_gets_4_gb_and_1_gb_of_swap_and_what_is_no_size_is_said_and_never_written(unit, caplog):
    usual = {"memory.max": 4 << 30, "memory.swap.max": 1 << 30, "pids.max": 1500}
    assert cgroups.limits({}) == usual and not caplog.text
    assert cgroups.limits({"memory_high": 1 << 30, "memory_max": "2g", "swap_max": 0}) == {
        "memory.high": 1 << 30, "memory.max": 2 << 30, "memory.swap.max": 0, "pids.max": 1500} and not caplog.text
    for bad in ("lots", "max", "50%", "1.5G", -1, 0, True, "9" * 30):
        for key, gets in (("memory_max", "4G"), ("memory_high", "none")):
            assert cgroups.limits({key: bad}) == usual and f"rooms: {key} {bad!r} is not a size; a room gets {gets}" in caplog.text
            caplog.clear()


def test_t1_the_group_stays_for_a_rooms_second_process_and_goes_when_the_last_ends_by_itself_with_nobody_closing_it(unit, tmp_path):
    """A copy compacting beside the live session is the same room's: one group, its lines over both. Neither end is asked here."""
    groups, group = cgroups.Groups({}), unit / f"room-{ROOM}"
    live, copy, other = process(tmp_path, groups), process(tmp_path, groups), process(tmp_path, groups, OTHER)
    try:
        for rp in (live, copy, other):
            rp.start(fresh=True)
        live.send("KILL:SIGKILL the plan")
        assert live.proc.wait(10) == -signal.SIGKILL
        until(lambda: groups.inside[ROOM] == {copy})
        assert group.is_dir() and (unit / f"room-{OTHER}").is_dir()
        copy.send("EXIT:3 the plan")
        until(lambda: not group.exists())
        assert (unit / f"room-{OTHER}").is_dir()                  # another room's is its own
    finally:
        for rp in (live, copy, other):
            rp.close()
    until(lambda: not (unit / f"room-{OTHER}").exists())


def test_t1_a_group_made_for_a_process_about_to_join_is_never_taken_from_under_it(unit):
    """Between its making and the join it holds nobody, so the kernel would let it go: the room's last process may end right then.
    And a group that stands is not written to again: over a room past its line, that would hold every other room up."""
    groups, group, ending, starting = cgroups.Groups({}), unit / f"room-{ROOM}", object(), object()
    assert groups.enter(ROOM, ending) == group
    (group / "memory.max").write_text("as it stands")
    assert groups.enter(ROOM, starting) == group and (group / "memory.max").read_text() == "as it stands"
    groups.leave(ROOM, ending)
    groups.leave(ROOM, ending)                                    # its reader and its close both say so
    groups.sweep()
    assert group.is_dir()
    groups.leave(ROOM, starting)
    assert not group.exists()


def test_t1_a_server_the_rooms_shell_left_running_keeps_the_group_until_it_ends_and_yerkds_minute_takes_it_then(unit, tmp_path):
    groups, group = cgroups.Groups({}), unit / f"room-{ROOM}"
    rp = process(tmp_path, groups)
    rp.start(fresh=True)
    left = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        until(lambda: (procs := group / "cgroup.procs").is_file() and procs.read_text() == f"{rp.proc.pid}\n")     # it has joined
        (group / "cgroup.procs").write_text(f"{rp.proc.pid}\n{left.pid}\n")          # a plain file keeps the last write alone
        rp.close()
        groups.sweep()
        assert group.is_dir() and up(left.pid) and groups.inside[ROOM] == set()      # never ended for the room, and its group stands
    finally:
        left.kill()
        left.wait()
    groups.sweep()
    assert not group.exists()


def test_t1_a_missing_claude_code_is_the_starts_own_error_and_leaves_no_group(unit, tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(tmp_path / "no-claude"))
    rp = process(tmp_path, cgroups.Groups({}))
    with pytest.raises(FileNotFoundError):
        rp.start(fresh=True)
    rp.close()
    assert [p.name for p in unit.glob("*/")] == [cgroups.DAEMON]


# T2
@pytest.mark.parametrize("own", [f"0::/{UNIT}\n",                                        # its unit's own group: no subgroup, or a systemd before 254
                                 "0::/user.slice/user-1000.slice/session-2.scope\n",     # by hand, in a terminal
                                 "0::/\n", "4:memory:/x/daemon\n", None])                # a container, cgroup v1, no /proc
def test_t2_a_yerkd_handed_no_group_starts_its_rooms_as_before_writes_nothing_and_raises_nothing(unit, tmp_path, own):
    (tmp_path / "own").unlink() if own is None else (tmp_path / "own").write_text(own)
    before = sorted(unit.rglob("*"))
    y = daemon(tmp_path)
    room = y.add_room(ROOM, ConsoleChannel())
    try:
        room._start(y.accounts[0], fresh=True)
        assert y.groups.unit is None and room.rp.proc.args == scope.behind(room.rp.argv())   # Claude Code behind its wall, through no shell
        assert ask(room.rp, "the plan for the week", 20).text == "echo: the plan for the week"
    finally:
        room.shutdown()
    y.groups.sweep()
    assert y.groups.killed(ROOM) == (0, False, 0) and sorted(unit.rglob("*")) == before and (unit / "cgroup.subtree_control").read_text() == ""


def test_t2_a_group_the_kernel_refuses_costs_the_room_nothing_but_the_group(unit, tmp_path, caplog):
    """The unit's group not readied, a room's own not made, or made and one of its lines refused: a line in the log each, nothing
    left half made, and the room starts as before."""
    (unit / "cgroup.subtree_control").unlink()
    (unit / "cgroup.subtree_control").mkdir()                        # a write there raises, as a kernel's refusal does
    assert cgroups.Groups({}).unit is None and "the unit's could not be readied" in caplog.text
    (unit / "cgroup.subtree_control").rmdir()
    groups = cgroups.Groups({})
    usual, groups.limits = groups.limits, {**groups.limits, "no such/line": 1}
    assert groups.enter(ROOM, object()) is None and not (unit / f"room-{ROOM}").exists() and caplog.text.count("no memory group of its own") == 1
    groups.limits = usual
    (unit / f"room-{ROOM}").write_text("no folder can be made here")
    rp = process(tmp_path, groups)
    try:
        rp.start(fresh=True)
        assert rp.proc.args == scope.behind(rp.argv()) and f"room {ROOM}: no memory group of its own, it starts in yerkd's" in caplog.text
        assert rp.ask("the plan for the week", 20).text == "echo: the plan for the week"
    finally:
        rp.close()


def test_t2_a_join_the_kernel_refuses_is_said_on_the_rooms_stderr_and_its_turn_runs(unit, tmp_path):
    (unit / f"room-{ROOM}" / "cgroup.procs").mkdir(parents=True)     # a write there fails, as a join refused does
    rp = process(tmp_path, cgroups.Groups({}))
    try:
        rp.start(fresh=True)
        assert rp.ask("the plan for the week", 20).text == "echo: the plan for the week"
        assert rp.stderr_path.read_text() == "yerk: not in the memory group of its room, in that of yerkd\n"
    finally:
        rp.close()


def test_t2_the_doctor_says_in_one_line_that_yerkd_and_its_rooms_share_one_group_and_nothing_once_they_do_not(unit, tmp_path, monkeypatch):
    y = daemon(tmp_path)
    (own := tmp_path / "proc" / str(os.getpid()) / "cgroup").parent.mkdir(parents=True)
    monkeypatch.setattr(retention, "PROC", tmp_path / "proc")

    def said(where):
        own.write_text(f"0::/{where}\n")
        found = []
        doctor.checks(y.private, y.state, {}, y.memory, time.time(), {}, found, True)
        return [x for x in found if "rooms' memory" in x]
    assert said(UNIT) == []                                                              # no yerkd runs: nothing to say
    (y.state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    for other in (None, b"/usr/bin/sleep\x00infinity\x00"):                              # its pid another program's since
        (own.parent / "cmdline").write_bytes(other) if other else None
        assert said(UNIT) == []
    (own.parent / "cmdline").write_bytes(b"/v/bin/python\x00-m\x00yerk_ai.daemon\x00")
    assert said(UNIT) == [TOGETHER] == said("user.slice/user-1000.slice/session-2.scope")
    (unit / "cgroup.subtree_control").write_text("memory\n")                             # as the kernel reads it back
    assert said(f"{UNIT}/{cgroups.DAEMON}") == []
    (unit / "cgroup.subtree_control").write_text("\n")                                   # handed a group its start never readied
    assert said(f"{UNIT}/{cgroups.DAEMON}") == [TOGETHER]


# T4
def events(group, kills, oom=None):
    """The group's counts as the kernel keeps them: a kill at its own line counts one `oom` more too, one at a line over it none."""
    group.mkdir(exist_ok=True)
    (group / "memory.events").write_text(f"low 0\nhigh 1462\nmax 31\noom {kills if oom is None else oom}\noom_kill {kills}\noom_group_kill 0\n")


def told(y, sid="sid-1", auth=None):
    """The [killed] lines a message of the room's gets from yerkd's own prompt hook."""
    out = asyncio.run(y.hook({"hook_event_name": "UserPromptSubmit", "session_id": sid, "prompt": "hi"}, auth))
    return [x for x in out["hookSpecificOutput"]["additionalContext"].splitlines() if "[killed]" in x or "Killed" in x]


def test_t4_a_kill_in_a_rooms_group_is_told_at_its_next_message_once_and_never_without_one(unit, tmp_path):
    y = daemon(tmp_path)
    for name, sid in ((ROOM, "sid-1"), (OTHER, "sid-2")):
        y.add_room(name, ConsoleChannel())
        SessionTable(y.state / "sessions.json").bind(name, sid, "one")
    group = unit / f"room-{ROOM}"
    assert told(y) == []                                          # no group yet
    events(group, 0)
    assert told(y) == []
    events(group, 2)
    assert told(y, "sid-2") == []                                 # another room's never
    assert told(y, "sid-copy", {"kind": "room", "room": ROOM}) == []     # nor a copy of its session compacting: it takes nothing
    assert told(y) == [KILLED.format(n=2)]
    assert told(y) == [] == told(y)
    events(group, 3)
    assert told(y) == [KILLED.format(n=1)] and told(y) == []


def test_a_kill_for_memory_names_the_line_that_was_met_the_rooms_own_or_the_one_over_all_rooms(unit, tmp_path):
    """Seen on the kernel (6.18, 2026-12-23): a room at its own 300 MB, `oom 1 oom_kill 1`; a room under it, killed as the unit met its 400 MB,
    `oom 0 oom_kill 1`. The number said is the line's that was met, the unit's read as it stands; with none on the unit, no number."""
    y = daemon(tmp_path)
    y.add_room(ROOM, ConsoleChannel())
    SessionTable(y.state / "sessions.json").bind(ROOM, "sid-1", "one")
    group, all_of = unit / f"room-{ROOM}", unit / "memory.max"
    all_of.write_text(f"{8 << 30}\n")
    events(group, 1, oom=0)
    assert told(y) == [SHARED.format(n=1, most=" (8 GB for all of them together)")] and told(y) == []
    events(group, 3, oom=2)                                       # its own line met since, whatever else was
    assert told(y) == [KILLED.format(n=2)] and told(y) == []
    events(group, 5, oom=2)                                       # met before, not since
    all_of.write_text("max\n")
    assert told(y) == [SHARED.format(n=2, most="")] and told(y) == []
    events(group, 5, oom=3)                                       # met with nothing killed: nothing said, and never counted to a later kill
    assert told(y) == []
    events(group, 6, oom=3)
    assert told(y) == [SHARED.format(n=1, most="")]


def test_a_kill_told_after_its_group_is_gone_names_the_line_that_was_met_too(unit, tmp_path):
    y = daemon(tmp_path)
    (unit / "memory.max").write_text(f"{8 << 30}\n")
    room = y.add_room(ROOM, ConsoleChannel())
    group = unit / f"room-{ROOM}"
    for oom, line in ((0, SHARED.format(n=1, most=" (8 GB for all of them together)")), (1, KILLED.format(n=1))):
        room._start(y.accounts[0], fresh=True)
        events(group, 1, oom=oom)
        room.rp.send("KILL:SIGKILL the plan")
        until(lambda: not group.exists())
        assert told(y, room.rp.session_id) == [line]
        room.rp.close()


def test_t4_a_kill_that_ended_the_rooms_claude_code_itself_is_told_at_its_next_message_too_its_group_gone(unit, tmp_path):
    y = daemon(tmp_path)
    room = y.add_room(ROOM, ConsoleChannel())
    group = unit / f"room-{ROOM}"
    for before, kills in ((1, 3), (0, 1)):                        # one told already in the group that goes is not told again after
        room._start(y.accounts[0], fresh=True)
        sid = room.rp.session_id
        events(group, before)
        assert told(y, sid) == [KILLED.format(n=1)] * before
        events(group, kills)
        room.rp.send("KILL:SIGKILL the plan")
        until(lambda: not group.exists())
        assert told(y, sid) == [KILLED.format(n=kills - before)] and told(y, sid) == []
        room.rp.close()


def test_t4_the_line_is_a_part_of_its_own_in_what_yerk_map_reads_back_beside_the_clock_and_never_the_recalls(tmp_path):
    SessionTable(tmp_path / "sessions.json").bind(ROOM, "sid-1", "one")
    line, now = words.ROOM_KILLED.format(n=2, most=words.size(4 << 30)), datetime(2026, 1, 7, 12, 0, tzinfo=timezone.utc)
    assert line == KILLED.format(n=2)
    out = hooks.user_prompt_submit({"session_id": "sid-1", "prompt": "hi"}, tmp_path, rooms(EXAMPLE_PRIVATE), lambda r, p: ("owner", None),
                                   budgets(), now=now, killed=lambda room, sid: line if (room, sid) == (ROOM, "sid-1") else "")
    said = out["hookSpecificOutput"]["additionalContext"]
    assert said.splitlines() == ["[clock] Wednesday 2026-01-07 12:00 UTC", f"[message] room {ROOM}, from owner, privacy owner", line]
    assert context.hook_parts("UserPromptSubmit", said)["killed"] == len(line) and "recall" not in context.hook_parts("UserPromptSubmit", said)
    row = json.loads((tmp_path / "rooms" / ROOM / "assembled.jsonl").read_text().splitlines()[-1])
    assert row["parts"]["killed"] == len(line)


# part two
ADJ = Path("/proc/self/oom_score_adj")       # what the kernel counts onto a process's memory as it picks whom to kill
linux = pytest.mark.skipif(not ADJ.is_file(), reason="the kernel's order of killing is Linux's")


def called(y, event, sid="sid-1", auth=None, **more):
    """What yerkd's own hook answers as a tool call of the room's came back."""
    more = more or ({"error": "Exit code 137\nKilled"} if event == "PostToolUseFailure" else {"tool_response": {"stdout": "", "stderr": "Killed"}})
    return asyncio.run(y.hook({"hook_event_name": event, "session_id": sid, "tool_name": "Bash", "tool_use_id": "toolu_1", **more}, auth))


def beside(event, n):
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": KILLED.format(n=n)}}


@pytest.mark.parametrize("event", ["PostToolUseFailure", "PostToolUse"])
def test_2t1_a_kill_is_told_beside_the_next_tool_call_to_come_back_once_and_at_the_next_message_when_none_did(unit, tmp_path, monkeypatch, event):
    """In the turn that ran the command, whether its call failed (the shell itself killed) or not (a child of it was). One count for both
    places, read in a thread: a wait for the groups' lock there never holds the event loop."""
    y = daemon(tmp_path)
    for name, sid in ((ROOM, "sid-1"), (OTHER, "sid-2")):
        y.add_room(name, ConsoleChannel())
        SessionTable(y.state / "sessions.json").bind(name, sid, "one")
    group, killed, on_loop = unit / f"room-{ROOM}", y.groups.killed, []
    monkeypatch.setattr(y.groups, "killed", lambda room: on_loop.append(threading.current_thread() is threading.main_thread()) or killed(room))
    assert called(y, event) == {}                                 # no group yet
    events(group, 0)
    assert called(y, event) == {}
    events(group, 2)
    assert called(y, event, "sid-2") == {}                        # another room's never
    assert called(y, event, "sid-copy", {"kind": "room", "room": ROOM}) == {}       # nor a copy of its session compacting: it takes nothing
    assert called(y, event) == beside(event, 2)
    assert called(y, event) == {} and told(y) == []
    events(group, 3)
    assert told(y) == [KILLED.format(n=1)] and called(y, event) == {}
    events(group, 5)
    assert called(y, event) == beside(event, 2) and told(y) == [] == told(y)
    assert len(on_loop) > 8 and not any(on_loop)


def test_2t2_a_result_with_a_character_taken_out_keeps_that_beside_the_line(unit, tmp_path):
    y = daemon(tmp_path)
    y.add_room(ROOM, ConsoleChannel())
    SessionTable(y.state / "sessions.json").bind(ROOM, "sid-1", "one")
    events(unit / f"room-{ROOM}", 1)
    got = {"stdout": "a pl" + chr(0x202E) + "an" + chr(0xE0041), "stderr": "Killed", "interrupted": False}
    clean = {"updatedToolOutput": {"stdout": "a plan", "stderr": "Killed", "interrupted": False}}
    assert hidden.answer({"hook_event_name": "PostToolUse", "tool_response": got}) == {"hookSpecificOutput": {"hookEventName": "PostToolUse", **clean}}
    assert called(y, "PostToolUse", tool_response=got)["hookSpecificOutput"] == {**beside("PostToolUse", 1)["hookSpecificOutput"], **clean}
    assert called(y, "PostToolUse", tool_response=got)["hookSpecificOutput"] == {"hookEventName": "PostToolUse", **clean}


@pytest.fixture
def low():
    """The test stands where yerkd does under its unit, at 100, for as long as it runs, and gives what it then stands at: the suite is often at
    200 already, where a raise to 200 would show nothing. The kernel lets a process go down again, but never under what root last gave the
    session it is of (100 for a user's own systemd). Where that is over 100 the test stays as it is and holds the raises to what they
    are, never a step down."""
    was = ADJ.read_text()
    with contextlib.suppress(PermissionError):
        ADJ.write_text("100")
    yield int(ADJ.read_text())
    ADJ.write_text(was)


@linux
def test_2t3_a_rooms_command_stands_first_in_the_order_of_a_kill_its_claude_code_and_add_ons_next_and_yerkd_last(unit, tmp_path, monkeypatch, low):
    """What the kernel reads of each, a stand-in Claude Code started by the whole road: the stand-in itself, an add-on it starts, and a
    command run as Claude Code 2.1.354 runs one, in one shell the text of the file CLAUDE_ENV_FILE names, a line end, the command."""
    said = tmp_path / "said"
    (claude := tmp_path / "claude").write_text(f"""#!{sys.executable}
import json, os, subprocess, sys
own, ask, ahead = open("{ADJ}").read(), "cat {ADJ}", os.environ.get("CLAUDE_ENV_FILE")
def run(*argv):
    p = subprocess.run(argv, capture_output=True, text=True)
    return p.stdout + p.stderr
text = open(ahead).read().rstrip() + "\\n" if ahead else ""
rows = [ahead, own, run("sh", "-c", ask), *(run(sh, "-c", text + ask) for sh in {[s for s in ("bash", "zsh") if shutil.which(s)]})]
open("{said}.part", "w").write(json.dumps(rows))
os.rename("{said}.part", "{said}")
os.execv("{FAKE}", ["{FAKE}", *sys.argv[1:]])
""")
    claude.chmod(0o700)
    monkeypatch.setenv("YERK_CLAUDE", str(claude))
    for groups, ahead, steps in ((cgroups.Groups({}), str(cgroups.COMMAND), (200, 300)), (None, None, (0, 0))):   # no group: no raise either
        rp = process(tmp_path, groups)
        try:
            rp.start(fresh=True)
            until(said.is_file)
            named, *stands = json.loads(said.read_text())
            most = [f"{max(low, n)}\n" for n in steps]
            assert (named, stands[:2], set(stands[2:])) == (ahead, [most[0]] * 2, {most[1]})
            assert rp.ask("the plan for the week", 20).text == "echo: the plan for the week"
        finally:
            rp.close()
        said.unlink()
    assert ADJ.read_text() == f"{low}\n"                          # yerkd itself stays where its unit put it


@linux
def test_2t3_a_raise_the_kernel_refuses_costs_nothing_and_says_nothing_and_one_that_stands_higher_is_never_let_down(tmp_path):
    ahead = cgroups.COMMAND.read_text()
    assert ahead.count("\n") == 1 and "#" not in ahead            # each line more moves the line numbers in a room's shell errors; a
    (locked := tmp_path / "locked").write_text("100\n")           # comment would take a command that follows on the same line with it
    locked.chmod(0o400)
    run = ["bash", "-c", 'echo "it ran, ${_yerk-nothing left}"; echo its own words >&2; exit 3']
    for at in (locked, tmp_path / "none"):                        # a write refused; no /proc at all
        for argv in (["sh", "-c", cgroups.JOIN.replace(str(ADJ), str(at)), str(tmp_path / "procs"), *run], [*run[:2], ahead.replace(str(ADJ), str(at)) + run[2]]):
            p = subprocess.run(argv, capture_output=True, text=True)
            assert (p.stdout, p.stderr, p.returncode) == ("it ran, nothing left\n", "its own words\n", 3)
    argv, env = cgroups.into(tmp_path, ["bash", "-c", f"{ahead}cat {ADJ}"], dict(os.environ))
    p = subprocess.run(["sh", "-c", f'echo 400 >{ADJ}; exec "$@"', "sh", *argv], env=env, capture_output=True, text=True)
    assert (p.stdout, p.stderr) == ("400\n", "")


def test_2t5_no_line_slows_a_room_unless_the_install_sets_one(unit, tmp_path):
    for n, (table, high) in enumerate((("", None), ('[rooms]\nmemory_max = "2G"\n', None), ('[rooms]\nmemory_high = "3G"\n', str(3 << 30)))):
        (at := tmp_path / str(n)).mkdir()
        y, who = daemon(at, table), object()
        group = y.groups.enter(ROOM, who)
        lines = {f.name: f.read_text() for f in group.iterdir()}
        assert lines.pop("memory.high", None) == high and sorted(lines) == ["memory.max", "memory.swap.max", "pids.max"], table
        y.groups.leave(ROOM, who)
        assert not group.exists()


def test_2t6_yerkds_own_minute_takes_a_group_away_once_what_a_room_left_running_in_it_has_ended(unit, tmp_path, monkeypatch):
    """Yerkd.reap itself, its minute cut to 0.01 s: the group stands through whole passes while a process is in it, and goes after."""
    y, group = daemon(tmp_path), unit / f"room-{ROOM}"
    left = subprocess.Popen(["sleep", "60"], start_new_session=True)
    group.mkdir()
    (group / "cgroup.procs").write_text(f"{left.pid}\n")
    passes, sweep = [], y.groups.sweep
    monkeypatch.setattr(y.groups, "sweep", lambda: passes.append(sweep()))

    async def minutes():
        async def come(test):
            while not test():
                await asyncio.sleep(0.01)
        task = asyncio.create_task(y.reap(0.01))
        try:
            await asyncio.wait_for(come(lambda: len(passes) > 1), 20)
            assert group.is_dir() and up(left.pid)
            left.kill()
            left.wait()
            await asyncio.wait_for(come(lambda: not group.exists()), 20)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    try:
        asyncio.run(minutes())
    finally:
        left.kill()
        left.wait()


def test_what_a_room_s_shell_left_running_ends_with_its_group_when_the_room_is_erased_and_no_other_room_s_does(unit, monkeypatch):
    """Groups.end (Yerkd.ended): the room's Claude Code is over, a server its shell started is not; the kernel's part is played here."""
    groups, real, left = cgroups.Groups({}), Path.write_text, {}
    for room in (ROOM, OTHER):
        assert (at := groups.enter(room, room)) is not None
        left[room] = subprocess.Popen(["sleep", "60"])
        (at / "cgroup.procs").write_text(f"{left[room].pid}\n")
        groups.leave(room, room)
        assert at.is_dir(), "its server keeps the group"

    def write(self, text, *a, **kw):
        if self.name == "cgroup.kill" and text == "1":
            for p in (self.parent / "cgroup.procs").read_text().split():
                os.kill(int(p), signal.SIGKILL)
                next(x for x in left.values() if x.pid == int(p)).wait()
            return real(self.parent / "cgroup.procs", "")
        return real(self, text, *a, **kw)
    monkeypatch.setattr(Path, "write_text", write)
    try:
        assert groups.end(ROOM) and left[ROOM].poll() is not None and not (unit / f"{cgroups.ROOM}{ROOM}").exists()
        assert left[OTHER].poll() is None and (unit / f"{cgroups.ROOM}{OTHER}").is_dir() and groups.end("no-such-room")
        monkeypatch.setattr(Path, "write_text", lambda self, text, *a, **kw: 1 if self.name == "cgroup.kill" else real(self, text, *a, **kw))
        assert not groups.end(OTHER, wait=0.05), "one the kernel does not end is said, never passed over"
    finally:
        for p in left.values():
            p.kill()
            p.wait()
