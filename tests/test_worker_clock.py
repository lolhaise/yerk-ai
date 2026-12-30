"""Checks the clock a worker sees: the line yerk_ai/clock.py makes ("[clock] 23 min of 60 ..."), at most once a minute, and the
one hook that puts it beside a tool's result (yerk_ai/hidden.py run as the program workers.gate_settings writes), which goes on
taking hidden characters out of that result whatever is wrong with the clock, and never waits for it."""
import asyncio
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_hidden_roads import PAGE, SHOWN
from test_worker_problem import daemon, launched
from test_workers import Busy, Record, Units, ended, setup  # noqa: F401

from yerk_ai import clock, workers
from yerk_ai.config import PACKAGE

LINE = "[clock] 3 min of 15 (past the cap the run is stopped)"
DIRTY, CLEAN = PAGE, "a clean result"
REWRITE = {"hookEventName": "PostToolUse", "updatedToolOutput": SHOWN}


def worker(folder, cap=900, began=180.0, now=None):
    """A worker's folder as its start and its run step leave it: a cap of 15 minutes, its claude started 180 s ago (before `now`, the test's own where it asks with one)."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "worker.json").write_text(json.dumps({"id": folder.name, **({"cap": cap} if cap is not None else {})}))
    (folder / ".started").write_text(f"{(now or time.time()) - began:.0f}")
    return folder


def payload(result, event="PostToolUse"):
    return json.dumps({"hook_event_name": event, "tool_name": "Read", "tool_input": {}, "tool_response": result}).encode()


def hook(command, stdin, cwd):
    """The hook's command run as Claude Code runs it, within 5 s: (its answer, how it ended, what it said on stderr)."""
    r = subprocess.run(command, shell=True, input=stdin, capture_output=True, cwd=cwd, timeout=5, env={"PATH": os.environ.get("PATH", "")})
    return r.stdout, r.returncode, r.stderr


def written(folder):
    """The PostToolUse command a worker's settings hold."""
    return json.loads(workers.gate_settings(folder).read_text())["hooks"]["PostToolUse"][0]["hooks"][0]["command"]


# T11: the line, and the program that says it
def test_the_clock_says_the_minutes_of_the_cap_at_most_once_a_minute_and_nothing_with_no_cap(tmp_path):
    w = worker(tmp_path / "w", now=(now := time.time()))
    assert clock.worker_clock(w, now) == LINE
    assert clock.worker_clock(w, now) == clock.worker_clock(w, now + 59) == ""
    assert clock.worker_clock(w, now + 61) == "[clock] 4 min of 15 (past the cap the run is stopped)"
    assert clock.worker_clock(w, now + 62) == "" and clock.worker_clock(str(w), now + 16 * 60) == "[clock] 19 min of 15 (past the cap the run is stopped)"
    assert clock.worker_clock(worker(tmp_path / "none", cap=None), now) == clock.worker_clock(worker(tmp_path / "zero", cap=0), now) == ""
    assert clock.worker_clock(worker(tmp_path / "wide", cap=10200.0, began=9000, now=now), now) == "[clock] 150 min of 170 (past the cap the run is stopped)"
    assert clock.worker_clock(worker(tmp_path / "day", cap=86400, began=86399, now=now), now) == "[clock] 1439 min of 1440 (past the cap the run is stopped)"
    assert clock.worker_clock(worker(tmp_path / "short", cap=20, began=0, now=now), now) == "[clock] 0 min of 1 (past the cap the run is stopped)"
    for name, text in (("gone", None), ("odd", "not json"), ("list", "[900]")):           # a worker.json that does not read: no line
        d = worker(tmp_path / name)
        (d / "worker.json").unlink() if text is None else (d / "worker.json").write_text(text)
        assert clock.worker_clock(d, now) == "" and not (d / ".clock").exists(), name
    assert clock.worker_clock(tmp_path / "nowhere", now) == ""


def test_a_start_kept_to_the_second_never_takes_a_whole_minute_off_whatever_part_of_a_second_the_hook_runs_at(tmp_path):
    w = worker(tmp_path / "w")
    for part in range(10):
        t = 1_000_000 + part / 10
        (w / ".started").write_text(f"{t:.0f}")                                  # as the run step writes it
        (w / ".clock").unlink(missing_ok=True)
        assert clock.worker_clock(w, t + 180) == LINE, part
        (w / ".clock").unlink()
        assert clock.worker_clock(w, t + 178) == LINE.replace("3 min", "2 min"), part


def test_with_no_start_on_file_the_clock_counts_from_when_the_prompt_was_written_and_a_mark_from_the_future_holds_no_line_back(tmp_path):
    now, w = time.time(), worker(tmp_path / "w")
    (w / ".started").unlink()
    assert clock.worker_clock(w, now) == ""                                      # neither: nothing to count from
    (w / "PROMPT.md").write_text("the brief")
    os.utime(w / "PROMPT.md", (now - 185, now - 185))
    assert clock.worker_clock(w, now) == LINE
    os.utime(w / ".clock", (now + 9000, now + 9000))                             # the worker's shell can date its own files
    assert clock.worker_clock(w, now) == LINE


def test_the_hook_as_a_workers_settings_write_it_says_the_clock_in_the_same_one_answer_as_the_cleaning(tmp_path):
    w = worker(tmp_path / "a worker's folder")                                   # a name a shell would cut
    command = written(w)
    out, code, err = hook(command, payload(DIRTY), w)
    assert (code, err, out.count(b"\n")) == (0, b"", 1) and json.loads(out) == {"hookSpecificOutput": {**REWRITE, "additionalContext": LINE}}
    out, code, err = hook(command, payload(DIRTY), w)                            # inside the minute: the cleaning alone
    assert (json.loads(out), code, err) == ({"hookSpecificOutput": REWRITE}, 0, b"")
    (w / ".clock").unlink()
    out, code, err = hook(command, payload(CLEAN), w)
    assert (json.loads(out), code, err) == ({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": LINE}}, 0, b"")
    (w / ".clock").unlink()
    for stdin in (payload(DIRTY, "PostToolUseFailure"), payload(CLEAN, "PreToolUse"), b"no json {", b"[1]", b""):
        assert hook(command, stdin, w) == (b"", 0, b""), stdin
    assert not (w / ".clock").exists()                                           # and no minute spent on them


def broken(case, w):
    """One thing wrong with the clock of the worker in `w`."""
    if case == "no folder":
        shutil.rmtree(w)
    elif case == "no worker.json":
        (w / "worker.json").unlink()
    elif case == "worker.json is not JSON":
        (w / "worker.json").write_text("{")
    elif case == "no cap":
        worker(w, cap=None)
    elif case == ".started is no number":
        (w / ".started").write_text("a while ago")
    elif case in (".started is a FIFO", ".clock is a FIFO"):
        (w / case.split()[0]).unlink(missing_ok=True)
        os.mkfifo(w / case.split()[0])
    elif case in (".started is a link", ".clock is a link"):
        (w.parent / "other").write_text("1")
        (w / case.split()[0]).unlink(missing_ok=True)
        (w / case.split()[0]).symlink_to(w.parent / "other")
    elif case == "inside the minute":
        assert clock.worker_clock(w) == LINE


@pytest.mark.parametrize("case", ["no folder", "no worker.json", "worker.json is not JSON", "no cap", ".started is no number", ".started is a FIFO",
                                  ".clock is a FIFO", ".started is a link", ".clock is a link", "inside the minute", "clock.py does not parse",
                                  "clock.py is gone"])
def test_whatever_is_wrong_with_the_clock_the_hook_answers_what_it_answers_with_no_folder_given(tmp_path, case):
    w, at = worker(tmp_path / "w"), PACKAGE
    if case.startswith("clock.py"):                                              # the program's two files in a folder of the test's own
        at = tmp_path / "copy"
        at.mkdir()
        shutil.copy(PACKAGE / "hidden.py", at)
        if case.endswith("parse"):
            (at / "clock.py").write_text("def worker_clock(folder:\n")
    else:
        broken(case, w)
    plain = shlex.join([sys.executable, "-I", "-S", str(at / "hidden.py")])
    for result in (DIRTY, CLEAN):
        bare, given = hook(plain, payload(result), tmp_path), hook(f"{plain} {shlex.quote(str(w))}", payload(result), tmp_path)
        assert given == bare and bare[1:] == (0, b""), result
        assert (json.loads(bare[0]) == {"hookSpecificOutput": REWRITE}) if result == DIRTY else bare[0] == b""


# T12: the settings
@pytest.mark.parametrize("name", [".clock", ".started"])
def test_the_clocks_own_files_are_opened_only_where_each_is_the_one_name_of_its_file(tmp_path, name):
    """A worker's shell can give another file of its folder the clock's name (a hard link): nothing is written in it or read from it."""
    w, now = worker(tmp_path / "w"), time.time()
    other = w / "settings.json"
    other.write_text("180")                                                        # what a start would read as, and no JSON any more if written
    (w / name).unlink(missing_ok=True)
    os.link(other, w / name)
    assert clock.worker_clock(w, now) == "" and other.read_text() == "180"
    (w / name).unlink()
    (w / ".started").write_text(f"{now - 180:.0f}")
    assert clock.worker_clock(w, now) == LINE


def test_a_workers_settings_hold_one_hook_after_a_tool_its_folder_the_one_argument_and_one_before_it_as_it_was(tmp_path):
    w = tmp_path / "a folder's name"
    w.mkdir()
    got = json.loads(workers.gate_settings(w, 400_000, {"enabled": True}).read_text())
    assert sorted(got) == ["autoCompactWindow", "hooks", "sandbox"] and sorted(got["hooks"]) == ["PostToolUse", "PreToolUse"]
    after, = got["hooks"]["PostToolUse"]
    one, = after["hooks"]
    assert after["matcher"] == "*" and one == {"type": "command", "timeout": 15, "command": f"{shlex.join([sys.executable, '-I', '-S', str(PACKAGE / 'hidden.py')])} "
                                               f"{shlex.quote(str(w))}"}
    assert shlex.split(one["command"])[-2:] == [str(PACKAGE / "hidden.py"), str(w)]
    before = shlex.join(["env", f"PYTHONPATH={PACKAGE.parent}", sys.executable, "-P", "-m", "yerk_ai.gates", "worker-hook", str(w)])
    assert got["hooks"]["PreToolUse"] == [{"matcher": "*", "hooks": [{"type": "command", "command": before, "timeout": 15, "onFailure": "block"}]}]


# T13: the start
def test_the_run_step_writes_when_the_clock_starts_before_claude_does_and_a_folder_it_cannot_write_stops_nothing(setup, monkeypatch):  # noqa: F811
    s = setup
    w = s.make({"r": Busy()}, launcher=Record(s.tmp))
    folder = Path(asyncio.run(w.start("r", "look"))["staging"])
    assert not (folder / ".started").exists()                                    # a worker may wait in line: its start is no run yet
    before = time.time()
    assert len(launched(monkeypatch, folder, s.accounts[0])) == 1
    text = (folder / ".started").read_text()
    assert text.isdigit() and before - 1 <= int(text) <= time.time() + 1
    (folder / ".started").unlink()
    (folder / ".started").mkdir()
    assert len(launched(monkeypatch, folder, s.accounts[0])) == 1                 # it could not be written: claude starts all the same


def test_the_start_is_on_file_when_claude_starts(setup, monkeypatch):  # noqa: F811
    s = setup
    w, seen = s.make({"r": Busy()}, launcher=Record(s.tmp)), []
    folder = Path(asyncio.run(w.start("r", "look"))["staging"])
    from test_worker_problem import Launch
    monkeypatch.setattr(Launch, "execvpe", lambda self, file, argv, env: (self.ran.append(argv), seen.append((folder / ".started").exists())))
    launched(monkeypatch, folder, s.accounts[0])
    assert seen == [True]


# T14: the whole way, through the stand-in's claude
@pytest.mark.parametrize("kw", [{}, {"job": "tidy", "cap_minutes": 10}])
def test_a_rooms_worker_and_an_agent_jobs_each_see_the_clock_beside_a_result(tmp_path, monkeypatch, kw):
    d = daemon(tmp_path, monkeypatch, launcher=Units())

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", 'FAKE clock=1 report="Told the time"', **kw)
        return out, await ended(d.ledger, out["id"], relay=False)
    out, row = asyncio.run(go())
    said = json.loads((Path(out["staging"]) / "fake-record.json").read_text())["clock"]
    assert json.loads(said)["hookSpecificOutput"]["additionalContext"] == f"[clock] 0 min of {10 if kw else 65} (past the cap the run is stopped)"
    assert row["exit"] == "done" and abs(int((Path(out["staging"]) / ".started").read_text()) - row["started"]) < 30
