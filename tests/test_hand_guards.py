"""Checks three guards of the hand-off (handoff.RUN, Yerkd.handed) on their own, each one a test whose break turns it red: the
wait's end kills the hand command's whole process group (M9), the command runs in a session of its own (M10), and `handed`
holds an answer for a session made for another audience at the hand itself (M14), before the room's own guard at delivery.
Every value here is a placeholder (decision 22)."""
from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from helpers import hand, handed_from
from test_ask import ANSWER, ASKED, handing

from yerk_ai import handoff, words
from yerk_ai.config import audience


def ended(pid: int, within: float = 30.0) -> bool:
    """The process is gone, or a zombie its new parent has not reaped yet, within `within` seconds."""
    status, until = Path("/proc") / str(pid) / "status", time.monotonic() + within
    while True:
        try:
            if "\nState:\tZ" in status.read_text():
                return True
        except OSError:
            return True
        if time.monotonic() > until:
            return False
        time.sleep(0.05)


def test_m9_the_waits_end_kills_the_commands_whole_group_so_a_child_holding_none_of_its_pipes_is_gone_too(tmp_path, monkeypatch):
    """The command starts a child that holds none of its pipes and outlives the wait: at the wait's end the whole group
    goes, the child with it. A kill of the command alone returns as soon (no pipe keeps the read open) and leaves the
    child running, which is what this test reads; the child sleeps past the command, so a group never killed leaves it too."""
    (spawns := tmp_path / "spawns.py").write_text(
        "import pathlib, subprocess, sys, time\n"
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], stdin=subprocess.DEVNULL,\n"
        "                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "pathlib.Path(sys.argv[1]).write_text(str(c.pid))\n"
        "time.sleep(20)\n")
    handed_from(monkeypatch, kept := tmp_path / "pid")
    try:
        assert hand([sys.executable, str(spawns), str(kept)], ASKED, tmp_path / "asks", wait=0.3) == {
            "ok": False, "late": True, "error": ""}
        assert ended(int(kept.read_text()))
    finally:
        with contextlib.suppress(OSError, ValueError):
            os.kill(int(kept.read_text()), signal.SIGKILL)


def test_m10_the_hand_command_runs_in_a_session_of_its_own_never_the_daemons(tmp_path):
    """The command leads a session of its own (its session's id, its group's and its own pid are one), never the session of
    the daemon that runs it (this test's), so the kill at the wait's end reaches its group and nothing of the daemon's."""
    (says := tmp_path / "says.py").write_text("import os\nprint(os.getsid(0), os.getpgid(0), os.getpid())\n")
    r = hand([sys.executable, str(says)], ASKED, tmp_path / "asks")
    assert r["ok"] and len(ids := [int(x) for x in r["answer"].split()]) == 3
    assert ids[0] == ids[1] == ids[2] and ids[0] != os.getsid(0)


def test_m14_handed_holds_an_answer_for_a_session_made_for_another_audience_at_the_hand_itself(tmp_path):
    """`handed`'s first guard, read in the turn it queues, never at delivery (the room's own `fits` there is a second guard
    this test does not reach: the queue is a list here): an answer for a session made for an audience the room does not
    answer now is queued as HAND_HELD with no session stamp; for the audience it answers, the line with that stamp."""
    y, got = handing(tmp_path)
    cmd, now, at = y.conf["watch"]["hand"], y.workers.answering("example-room"), datetime.now(timezone.utc)
    other = audience("example-room", {"privacy": "family"})
    assert other != now
    for mid, made in (("ask-1", other), ("ask-2", now)):
        argv = handoff.begin(cmd, y.state / "asks", mid, ASKED, {"who": "the other assistant", "at": at.isoformat(), "text": ASKED,
                                                                 "made": made, "started": time.time()})
        asyncio.run(y.handed("example-room", mid, argv))
    assert [room for room, _ in got] == ["example-room", "example-room"]
    held, said = got[0][1], got[1][1]
    assert (held.text, held.made, held.held, held.alone, held.card) == (words.HAND_HELD, "", words.HAND_HELD, True, True)   # owed: its card too
    line = f"{words.HANDED.format(who='the other assistant', at=at.strftime('%H:%M'), text=ASKED)}\n" + words.HAND_ANSWERED.format(
        who="the other assistant", text=ANSWER)
    assert (said.text, said.made, said.held, said.alone, said.card) == (line, now, words.HAND_HELD, True, False)
