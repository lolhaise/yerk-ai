"""Checks the rehearsal of a risky build (pipeline.py, rehearse.py): a need whose change is on the [needs] sensitive list, once its cold
read says merge, has the one command that read names run for real over the install by the change's own code, every write thrown away,
before a person reads it. systemd is stood in for (Runs) and records what it is asked, GitHub and the workers are the fakes of
test_needs_pipeline; the last test runs the real `yerk rehearse` over the made-up install of test_rehearse, through the unit's own
argument list. Every name, file, command and customer here is made up."""
from __future__ import annotations

import asyncio
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_needs import ASK, listed, need
from test_needs_pipeline import (GREEN, SLUG, Deploys, commit, daemon_tree, end, flat, git, hold_on, pipe, puts, risky, role, row, staged,  # noqa: F401
                                 to_read)
from test_rehearse import made, sandbox, write  # noqa: F401

from yerk_ai import hold, jobs, needs, pipeline, rehearse, retention, words, workers
from yerk_ai.config import REPO

RISK = {"yerk_ai/emails.py": "the email goes out\n", "README.md": "a word\n"}        # a path on the list, and one off it
FILES = "files: 7 made, 2 changed, 1,162 gone"
BASE = words.NEED_DEEPER.format(what="yerk_ai/emails.py")                             # the hold's own words, as they were
CUSTOMER = "Invented Customer Ltd, invoice 0000.pdf"                                   # what no fix worker may read
STOPPED, NOWHERE = "exit-code exited 130", "/srv/plates/yerk"                         # systemd's word on a rehearsal told to stop; the daemon's tree


def report(code: int, out: str = "logs: 3 moved to the trash, 9 KB\n", note: str = "") -> str:
    """What `yerk rehearse` prints of a command that printed `out` and ended with `code` (rehearse.rehearsed; the real one runs below)."""
    return (f"rehearsing 1234567a: yerk retention\n{out}\nexit {code} in 243.1 s{note}\n{FILES}\n  ~/state/jobs/tick: 1,162 gone\nledger.sqlite: only read\n"
            "not seen by it: what 12 files and folders of secrets hold\nevery file: ~/state/rehearse/x.txt\nthe layer is gone\n")


class Runs(Deploys):
    """systemd for the deploy's unit and a rehearsal's: what it is asked recorded, nothing run. A rehearsal goes on until `ends`."""

    def __init__(self) -> None:
        super().__init__()
        self.up: set[str] = set()
        self.stopped: list[str] = []
        self.refuses, self.blind = "", False

    def start(self, argv):
        super().start(argv)
        if (unit := argv[argv.index("--unit") + 1]).startswith(pipeline.REHEARSAL) and not self.refuses:
            self.up.add(unit)
        return self.refuses

    def running(self, name=pipeline.UNIT):
        return None if self.blind else super().running() if name == pipeline.UNIT else set(self.up)

    def stop(self, unit):
        self.stopped.append(unit)
        return True


@pytest.fixture
def sure(pipe, monkeypatch):  # noqa: F811
    """The pipe as an install has it: the default list in force, [needs] rehearse_minutes not set."""
    y, rec, hub, _, rooms = pipe
    monkeypatch.setattr(hold, "OWN_TMP", ())              # the test's folder is under /tmp, which a hold may not be
    del y.conf["needs"]["sensitive"]
    y.pipeline.units = units = Runs()
    return y, rec, hub, units, rooms


def tick(y) -> None:
    asyncio.run(y.pipeline.tick())


def read_cold(y, hub, tmp_path: Path, second: str = "rehearse: `yerk retention`", changes: dict[str, str] | None = None) -> tuple[str, str]:
    """Need 1 built with `changes` and read cold, its report `merge` and `second` under it: its day, and the head."""
    day, sha = risky(y, hub, tmp_path, changes or RISK)
    end(y, row(y, day)["worker"], f"merge\n\n{second}\n\nthe rest is what it read")
    return day, sha


def ends(y, units, day: str, text: str, how: str = "success exited 0", n: int = 1) -> Path:
    """The rehearsal's unit gone, `text` all it printed and `how` systemd's word on its end ("": none, as after a power cut), and a tick."""
    run = row(y, day, n)["rehearsal"]
    with open(run["file"], "a") as f:
        f.write(text + (f"\nunit ended: {how}\n" if how else ""))
    units.up.discard(run["unit"])
    tick(y)
    return Path(run["file"])


def rehearsals(units) -> list[list[str]]:
    return [a for a in units.argv if a[a.index("--unit") + 1].startswith(pipeline.REHEARSAL)]


def test_a_change_on_the_list_is_read_cold_rehearsed_and_held_with_the_run_ahead_of_its_why_and_on_its_row(sure, tmp_path, capsys):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path)
    r = row(y, day)
    assert (r["state"], r["worker"], r["rehearsal"]["command"]) == ("rehearsing", "", ["yerk", "retention"]) and units.argv == []    # the tick starts it
    assert "rehearsing" in needs.FLIGHT and "rehearsing" in needs.ROAD and y.pipeline.flight() == [r] == y.pipeline.road()
    assert needs.said(r) == "rehearsing PR 7, yerk retention, from the first tick with no hold, no deploy and no other rehearsal"
    tick(y)
    run = row(y, day)["rehearsal"]
    assert rec.lines[-1] == words.NEED_REHEARSING.format(n=1, pr=7, command="yerk retention") and units.up == {run["unit"]}
    assert needs.said(row(y, day)) == f"rehearsing PR 7, yerk retention, {run['unit']}"
    lines = len(rec.lines)
    for units.blind in (False, True, False):             # it goes on, and a tick that cannot ask systemd takes it for no end: nothing is read, nothing starts
        tick(y)
        assert row(y, day)["rehearsal"] == run and len(units.argv) == 1 and len(rec.lines) == lines
    file = ends(y, units, day, report(0))
    r = row(y, day)
    assert r["state"] == "held" and puts(hub) == [] and len(units.argv) == 1 and git(y.pipeline.tree, "rev-parse", "main") != sha
    assert r["deeper"] == {"head": sha, "paths": ["yerk_ai/emails.py"], "plugins": [],
                           "run": {"command": "yerk retention", "exit": 0, "seconds": 243.1, "files": FILES, "file": str(file)}}
    assert flat(r["why"]) == f"rehearsed: yerk retention, exit 0 in 243.1 s, {FILES}; {BASE}"
    assert all(words.width(x) <= words.PHONE for x in r["why"].splitlines()), r["why"]
    assert rec.lines[-1] == words.NEED_HELD.format(n=1, ability=ASK[2], why=r["why"])
    capsys.readouterr()
    assert listed(y.state, capsys) == [f"{day} 1 held: {flat(r['why'])}: {ASK[2]} (asked 1 time)"]


def test_the_unit_has_the_command_as_a_list_a_cap_a_low_priority_and_a_0600_file_the_sweep_and_an_erase_know(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path, "rehearse: yerk room erase \"a b\" 'x; y'")
    tick(y)
    run, (argv,) = row(y, day)["rehearsal"], units.argv
    at, file = argv.index("--"), Path(run["file"])
    assert argv[at:] == ["--", str(Path(sys.executable).parent / "yerk"), "rehearse", sha, "--private", str(y.private), "--state", str(y.state), "--",
                         "yerk", "room", "erase", "a b", "x; y"]                                  # a list of words: no shell has it
    assert argv[:6] == ["systemd-run", "--user", "--unit", run["unit"], "--collect", "--quiet"] and run["unit"].startswith("yerk-rehearse-")
    props = [argv[i + 1] for i, x in enumerate(argv[:at]) if x == "-p"]
    assert {"RuntimeMaxSec=900", "Nice=10", "IOSchedulingClass=idle", "KillMode=mixed", f"MemoryMax={workers.MEMORY_MAX}",
            f"StandardOutput=append:{file}", f"StandardError=append:{file}"} <= set(props)
    assert shlex.split(next(p for p in props if p.startswith("ExecStopPost=")).removeprefix("ExecStopPost=").replace("$$", "$")) == [
        "/bin/sh", "-c", rehearse.ENDS, str(file)]                                                # systemd's own word on the end, no word of the command's
    assert file.parent == y.state / "rehearse" and file.suffix == ".txt" and (file.stat().st_mode & 0o777, file.parent.stat().st_mode & 0o777) == (0o600, 0o700)


def test_a_change_off_the_list_is_never_rehearsed_and_its_read_is_asked_for_no_command(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, sha = risky(y, hub, tmp_path, {"README.md": "a word\n", "yerk_ai/texts.py": "a text\n"})
    asked = staged(y, wid := row(y, day)["worker"])
    assert asked == needs.read_brief(row(y, day), REPO, "") and "rehearse" not in asked
    end(y, wid, "merge\nrehearse: yerk retention")       # one it names all the same
    r = row(y, day)
    assert r["state"] == "merged" and "rehearsal" not in r and "deeper" not in r and rec.lines[-1] == words.NEED_MERGED.format(n=1, pr=7)
    assert puts(hub) == [("PUT", f"/repos/{SLUG}/pulls/7/merge", {"sha": sha, "merge_method": "merge"})] and rehearsals(units) == []


def test_the_cold_read_of_a_change_on_the_list_is_asked_for_the_command_and_the_builder_for_the_one_it_would_pick(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day = need(y, "example-room", *ASK)["day"]
    built = staged(y, row(y, day)["worker"])
    assert needs.PICK in built and "`yerk retention`" in needs.PICK and built == needs.brief(row(y, day), REPO, rehearse=True)
    y.conf["needs"]["rehearse_minutes"] = 0
    assert not y.pipeline.rehearses() and needs.brief(row(y, day), REPO) == built.replace(needs.PICK, "")      # none here: the brief as it was
    del y.conf["needs"]["rehearse_minutes"]
    to_read(y, hub, day, commit(daemon_tree(y, tmp_path), tmp_path / "builder-wt", f"need-{day}-1", RISK))
    asked = staged(y, row(y, day)["worker"])
    assert asked == needs.read_brief(row(y, day), REPO, "") + needs.REHEARSE
    for said in ("SECOND line is exactly `rehearse: <command>`", "`rehearse: none, <why>` when nothing a command starts reaches it (a turn's own path, a channel)",
                 "this change's own code", "real sizes and leftovers", "Every write is thrown away", "no network, no model and no running daemon",
                 "a real form is as safe as a dry one and tells more", "`yerk room erase NAME`"):
        assert said in needs.REHEARSE, said
    assert "\N{EM DASH}" not in needs.REHEARSE + needs.PICK


@pytest.mark.parametrize("second, why", [
    ("", words.NEED_NO_COMMAND), ("the diff read whole", words.NEED_NO_COMMAND), ("rehearse:", words.NEED_NO_COMMAND),
    ("rehearse: none, a turn's own path", words.NEED_NONE_REACHES + " (a turn's own path)"), ("rehearse: none", words.NEED_NONE_REACHES),
    ("rehearse: yerk room erase 'a b", words.NEED_BAD_COMMAND.format(line="yerk room erase 'a b")),
    ("rehearse: yerk retention && yerk jobs sync", words.NEED_BAD_COMMAND.format(line="yerk retention && yerk jobs sync")),
    ("rehearse: yerk retention (the night's)", words.NEED_BAD_COMMAND.format(line="yerk retention (the night's)")),
    ("rehearse: yerk room erase $NAME", words.NEED_BAD_COMMAND.format(line="yerk room erase $NAME")),
    ("rehearse: YERK_STATE=/x yerk retention", words.NEED_BAD_COMMAND.format(line="YERK_STATE=/x yerk retention"))])
def test_a_second_line_that_is_missing_says_none_or_does_not_read_is_held_as_before_and_said_not_rehearsed(sure, tmp_path, second, why):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path, second)
    r = row(y, day)
    assert r["state"] == "held" and flat(r["why"]) == f"not rehearsed: {why}; {BASE}" and puts(hub) == [] and units.argv == []
    assert r["deeper"] == {"head": sha, "paths": ["yerk_ai/emails.py"], "plugins": [], "run": {"not": why}} and not r.get("fixes")
    assert rec.lines[-1] == words.NEED_HELD.format(n=1, ability=ASK[2], why=r["why"])
    tick(y)
    assert row(y, day) == r and units.argv == []


@pytest.mark.parametrize("line, command", [
    ("rehearse: yerk retention", ["yerk", "retention"]), ("`rehearse: yerk retention`", ["yerk", "retention"]), ("**rehearse:** `yerk retention`", ["yerk", "retention"]),
    ("Rehearse: yerk recall \"a|b & c\"", ["yerk", "recall", "a|b & c"]), ("rehearse: yerk jobs sync ''", ["yerk", "jobs", "sync", ""])])
def test_a_command_reads_in_the_ways_a_report_writes_one(line, command):
    assert needs.rehearsal(line) == (command, "")


def test_the_second_line_is_read_whole_however_long_and_a_report_of_one_line_has_none(tmp_path):
    long = "rehearse: yerk recall " + "word " * 200 + "end"
    (tmp_path / "REPORT.md").write_text(f"\n# merge\n\n{long}\nthe rest")
    assert workers.second_line(tmp_path / "REPORT.md") == long and needs.rehearsal(long)[0][-1] == "end"
    (tmp_path / "REPORT.md").write_text("merge\n\n")
    assert workers.second_line(tmp_path / "REPORT.md") == "" == workers.second_line(tmp_path / "nowhere.md")


SWEEP = "def sweep(name):\n    return open(name)\n\n\ndef main():\n    sweep('x')\n"            # a file of the change's own, and what its traceback shows
CRASH = f"""a line about {CUSTOMER}
Traceback (most recent call last):
  File "{NOWHERE}/.venv/bin/yerk", line 10, in <module>
    sys.exit(main())
             ~~~~^^
  File "{NOWHERE}/yerk_ai/gates.py", line 6, in main
    sweep('/home/x/{CUSTOMER}')
  File "{NOWHERE}/yerk_ai/gates.py", line 2, in sweep
    return open(name)
           ~~~~^^^^^^
PermissionError: [Errno 13] Permission denied: '/home/x/{CUSTOMER}'
"""


def test_a_run_that_exits_1_starts_a_fix_worker_told_the_command_the_exit_the_frame_and_the_class_and_no_line_of_the_output(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path, changes={"yerk_ai/gates.py": SWEEP})
    tick(y)
    file = ends(y, units, day, report(1, CRASH), "exit-code exited 1")
    r = row(y, day)
    assert (r["state"], r["fixes"], role(y, r["worker"])["role"]) == ("fixing", 1, "fix") and puts(hub) == []
    told = staged(y, r["worker"])
    assert "its rehearsal failed: `yerk retention`, exit 1\n" in told
    assert "\n- PermissionError: yerk_ai/gates.py:6 in main, yerk_ai/gates.py:2 in sweep\n" in told
    assert CUSTOMER in file.read_text() and not [x for x in report(1, CRASH).splitlines() if len(x.strip()) > 9 and x.strip() in told]
    assert not [x for x in (told, (y.state / needs.STORE).read_text(), *rec.lines) if "Invented" in x or "Errno" in x or FILES in x or NOWHERE in x]
    assert rec.lines[-1] == words.NEED_FIXING.format(n=1, pr=7, k=1, cap=2, why="its rehearsal failed: `yerk retention`, exit 1")


def test_a_line_of_the_output_that_looks_like_a_frame_or_a_class_and_is_none_of_the_commits_is_told_to_nobody(sure, tmp_path):
    """The output is data, and data may hold a traceback or a line like one: only a file, a line and a function that the commit has, and
    a class that Python or a module here has, go to a worker whose commits are public."""
    y, rec, hub, units, rooms = sure
    sha = commit(daemon_tree(y, tmp_path), tmp_path / "wt", "built", {"yerk_ai/gates.py": SWEEP + "\n\nclass Full(Exception):\n    pass\n", "yerk_ai/a/b.py": SWEEP})
    head, at = "Traceback (most recent call last):\n", f'  File "{NOWHERE}/yerk_ai/'
    (f := tmp_path / "out.txt").write_text(
        head + f'{at}Jane_Doe.py", line 1, in main\n{at}gates.py", line 2, in Jane_Doe\n{at}gates.py", line 99, in main\n{at}gates.py", line 0, in main\n'
        f'{at}../secrets/k.py", line 1, in main\n{at}gates.py", line 6, in main\nJane: paid 300\nJane.Doe: paid 300\nmain: paid\n    KeyError: indented\nJane_Doe\nKeyError: \'Jane\'\n'
        "ValueError: a line of data after it\n"
        + 2 * (head + '  File "/usr/lib/python3/json.py", line 3, in loads\njson.decoder.JSONDecodeError: Jane\n')
        + "  + Exception Group " + head + f'  | {at}a/b.py", line 6, in main\n  | ExceptionGroup: Jane (1 sub-exception)\n  +-+---------------- 1 ----------------\n'
        f"    | {head}" + f'    | {at}gates.py", line 6, in outer.<locals>.main\n    |     sweep(Jane)\n    | sqlite3.OperationalError: Jane\n    +----\n'
        + head + f'{at}gates.py", line 5\n    def main(\n            ^\nSyntaxError: Jane\n' + head + f'{at}gates.py", line 2, in sweep\nyerk_ai.gates.Full: Jane\n'
        + head + "json.Jane_Doe: paid 300\n" + head + "colorsys.Jane_Doe: paid 300\n" + head + f'{at}gates.py", line 2, in sweep\nJane broke it off')
    assert y.pipeline.frames(f, sha) == [
        "KeyError: yerk_ai/gates.py:6 in main", "json.decoder.JSONDecodeError: no frame in yerk_ai (2 times)", "ExceptionGroup: yerk_ai/a/b.py:6 in main",
        "sqlite3.OperationalError: yerk_ai/gates.py:6 in main", "SyntaxError: yerk_ai/gates.py:5", "yerk_ai.gates.Full: yerk_ai/gates.py:2 in sweep",
        "an exception of json: no frame in yerk_ai", "an exception of colorsys: no frame in yerk_ai", "an exception: yerk_ai/gates.py:2 in sweep"]
    assert y.pipeline.frames(f, "f" * 40)[0] == "KeyError: no frame in yerk_ai"        # a commit git cannot read vouches for no word
    f.write_text("".join(head + f'{at}gates.py", line {1 + i % 6}, in main\n{x}: x\n' for i, x in enumerate(
        ("KeyError", "ValueError", "OSError", "TypeError", "IndexError", "RuntimeError", "LookupError", "EOFError", "NameError", "BufferError", "MemoryError", "SystemError"))))
    assert len(got := y.pipeline.frames(f, sha)) == 11 and got[-1] == "and 2 more"


def test_a_run_ended_at_its_cap_is_a_fix_and_the_same_word_sooner_is_a_stop_nobody_asked_for(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    y.conf["needs"]["rehearse_minutes"] = 20
    day, sha = read_cold(y, hub, tmp_path)
    tick(y)
    assert "RuntimeMaxSec=1200" in units.argv[0]
    ends(y, units, day, "rehearsing 1234567a: yerk retention\nstopped\n", "timeout exited 130")      # the machine goes down and it will not stop: not the cap
    assert row(y, day)["state"] == "rehearsing" and len(units.argv) == 2
    y.pipeline.now = lambda: time.time() - 1200          # as begun 20 minutes ago
    asyncio.run(y.pipeline.set(row(y, day), {"rehearsal": {**row(y, day)["rehearsal"], "at": y.pipeline.now()}}))
    ends(y, units, day, "rehearsing 1234567a: yerk retention\nstopped\n", "timeout exited 130")
    r = row(y, day)
    assert (r["state"], r["fixes"]) == ("fixing", 1)
    assert "its rehearsal failed: `yerk retention`, not done at its 20 min, so ended there\n" in (told := staged(y, r["worker"])) and "- it printed no traceback\n" in told


@pytest.mark.parametrize("reason, why", [
    ("no bwrap on this machine (bubblewrap 0.11 or newer makes the layer)",) * 2,
    ("it needs 9 GB free on the disk of /srv/plates/yerk, which has 1 GB", "it needs 9 GB free on the disk of yerk, which has 1 GB")])      # no path in a room (STYLE.md)
def test_exit_125_is_no_word_on_the_change_held_as_before_with_rehearses_own_reason(sure, tmp_path, reason, why):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path)
    tick(y)
    file = ends(y, units, day, f"not rehearsed: {reason}\n", f"exit-code exited {rehearse.NOT_RUN}")
    r = row(y, day)
    assert r["state"] == "held" and not r.get("fixes") and flat(r["why"]) == f"not rehearsed: {why}; {BASE}" and puts(hub) == []
    assert r["deeper"] == {"head": sha, "paths": ["yerk_ai/emails.py"], "plugins": [], "run": {"not": why, "command": "yerk retention", "file": str(file)}}
    assert len(units.argv) == 1                          # it would only refuse again


def test_a_unit_that_does_not_start_is_held_and_said_not_rehearsed(sure, tmp_path, monkeypatch):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path)
    units.refuses = "systemd-run exited 1: no bus"
    tick(y)
    assert row(y, day)["state"] == "held" and flat(row(y, day)["why"]) == f"not rehearsed: {words.NEED_REHEARSAL_START.format(why=units.refuses)}; {BASE}"

    def gone(argv):
        raise FileNotFoundError(2, "no such file", "systemd-run")
    asyncio.run(y.pipeline.set(row(y, day), {"state": "rehearsing", "rehearsal": {"command": ["yerk", "retention"], "wait": {"head": sha, "paths": ["x"], "plugins": []}}}))
    monkeypatch.setattr(units, "start", gone)            # a machine with no systemd: held too, and no tick fails on it for good
    tick(y)
    assert row(y, day)["state"] == "held" and flat(row(y, day)["why"]).startswith("not rehearsed: its unit did not start ([Errno 2]")


@pytest.mark.parametrize("what", ["held", "a deploy", "a deploy by hand", "another rehearsal", "nobody can say"])
def test_none_starts_while_the_machine_is_held_or_a_deploy_runs_and_it_starts_on_the_first_tick_after(sure, tmp_path, what):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path)
    f = hold_on(y, tmp_path) if what == "held" else None
    row_id = y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after="1" * 7, outcome="begun") if what == "a deploy by hand" else 0
    units.busy, units.blind = {"yerk-deploy-ab12cd"} if what == "a deploy" else set(), what == "nobody can say"
    units.up = {"yerk-rehearse-000000"} if what == "another rehearsal" else set()
    lines = len(rec.lines)
    for _ in range(2):
        tick(y)
        assert row(y, day)["state"] == "rehearsing" and units.argv == [] and "unit" not in row(y, day)["rehearsal"]
    assert [x for x in rec.lines[lines:] if "need 1" in x] == []
    units.busy, units.up, units.blind = set(), set(), False
    if f:
        f.unlink()
    if row_id:
        y.ledger.deploy(row_id, outcome="proven")
    tick(y)
    assert len(units.argv) == 1 and rec.lines[-1] == words.NEED_REHEARSING.format(n=1, pr=7, command="yerk retention")


def test_a_failed_run_read_while_the_machine_is_held_owes_its_fix_which_starts_on_the_first_tick_after(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path)
    tick(y)
    f = hold_on(y, tmp_path)
    ends(y, units, day, report(1), "exit-code exited 1")
    r = row(y, day)
    assert (r["state"], r["worker"], int(r.get("fixes") or 0)) == ("pr", "", 0) and r["owed"][0].startswith("its rehearsal failed: `yerk retention`, exit 1\n")
    f.unlink()
    tick(y)
    assert (row(y, day)["state"], row(y, day)["fixes"]) == ("fixing", 1) and "exit 1\n" in staged(y, row(y, day)["worker"])


def test_a_daemon_that_restarts_while_it_runs_finds_it_and_one_that_died_as_it_started_never_starts_two(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path)
    tick(y)
    was = row(y, day)

    def again() -> None:
        y.pipeline = pipeline.Pipeline(y)                # its next run: nothing of the last one's memory
        y.pipeline.units, y.pipeline.tree = units, tmp_path / "daemon-tree"
        y.pipeline.begin()
    again()
    tick(y)
    assert row(y, day) == was and len(units.argv) == 1   # its unit runs on, and is found by the row
    again()
    ends(y, units, day, report(0))
    assert row(y, day)["state"] == "held" and row(y, day)["deeper"]["run"]["exit"] == 0

    class Dies(Exception):
        pass

    def dies(argv):
        units.argv.append(argv)
        raise Dies                                       # the daemon gone as systemd is asked: the row has its unit already
    asyncio.run(y.pipeline.set(row(y, day), {"state": "rehearsing", "rehearsal": {"command": ["yerk", "retention"], "wait": row(y, day)["deeper"]}}))
    units.start = dies
    tick(y)
    assert (run := row(y, day)["rehearsal"])["unit"] and run["tries"] == 1
    del units.start
    again()
    tick(y)
    assert row(y, day)["rehearsal"]["tries"] == 2 and len(units.argv) == 3 and len(units.up) == 1


@pytest.mark.parametrize("text, how", [("stopped\n", STOPPED), ("", ""), ("it goes on and on", ""), ("", "signal killed TERM"), ("", "signal killed KILL"),
                                       ("a kept report the command printed:\n\nexit 0 in 1.0 s\nfiles: none\n", STOPPED),       # the command's word for an end is none
                                       ("unit ended: success exited 0\n", "")])
def test_a_stop_nobody_asked_for_starts_it_once_more_and_the_second_time_it_is_held_not_rehearsed(sure, tmp_path, text, how):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path)
    tick(y)
    first = ends(y, units, day, text + ("the rest of a line" if text.startswith("unit") else ""), how)
    r = row(y, day)
    assert r["state"] == "rehearsing" and r["rehearsal"]["tries"] == 2 and len(units.argv) == 2 and r["rehearsal"]["file"] != str(first)
    assert rec.lines[-2:] == [words.NEED_CUT.format(n=1, pr=7, what="the rehearsal"), words.NEED_REHEARSING.format(n=1, pr=7, command="yerk retention")]
    ends(y, units, day, "stopped\n", STOPPED)
    r = row(y, day)
    assert r["state"] == "held" and not r.get("fixes") and len(units.argv) == 2
    assert flat(r["why"]) == f"not rehearsed: {words.NEED_REHEARSAL_CUT}; {BASE}"


def test_a_fix_is_checked_read_and_rehearsed_again_at_its_new_head_and_the_cap_spent_it_is_held(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, first = read_cold(y, hub, tmp_path)
    for k, command in ((1, "yerk jobs sync"), (2, "yerk status")):
        tick(y)
        ends(y, units, day, report(1), "exit-code exited 1")
        assert (row(y, day)["state"], row(y, day)["fixes"]) == ("fixing", k)
        sha = commit(y.pipeline.tree, tmp_path / "builder-wt", f"need-{day}-1", {"yerk_ai/emails.py": f"fix {k}\n"})
        end(y, row(y, day)["worker"], f"fixed: {sha[:7]}")
        hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": sha}, "merged": False, "state": "open"})
        hub.routes[("GET", f"/repos/{SLUG}/commits/{sha}/status")] = (200, {"state": "success", "statuses": GREEN})
        tick(y)
        assert (row(y, day)["state"], row(y, day)["head"]) == ("reading", sha) and needs.REHEARSE in staged(y, row(y, day)["worker"])
        end(y, row(y, day)["worker"], f"merge\nrehearse: {command}")
        assert row(y, day)["rehearsal"] == {"command": command.split(), "wait": {"head": sha, "paths": ["yerk_ai/emails.py"], "plugins": []}}
        tick(y)
        assert units.argv[-1][-3:] == ["--", *command.split()][-3:] and sha in units.argv[-1]
    ends(y, units, day, report(137), "exit-code exited 137")
    r = row(y, day)
    assert r["state"] == "held" and flat(r["why"]) == "its rehearsal failed after 2 fixes: yerk status, exit 137 (a kill, as when its memory runs out)"
    assert "deeper" not in r and puts(hub) == [] and Path(r["rehearsal"]["file"]).is_file()       # held as any need whose fixes are spent


def test_a_run_the_disk_ended_says_so_to_the_fix_worker(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path)
    tick(y)
    ends(y, units, day, report(137, note=": ended, with under 1 GB left on the disk"), "exit-code exited 137")
    assert "its rehearsal failed: `yerk retention`, exit 137 (ended, with under 1 GB left on the disk)\n" in staged(y, row(y, day)["worker"])


@pytest.mark.parametrize("off", ["from the start", "while it waits"])
def test_rehearse_minutes_0_is_the_road_as_it_was(sure, tmp_path, off):
    y, rec, hub, units, rooms = sure
    if off == "from the start":
        y.conf["needs"]["rehearse_minutes"] = 0
        day, sha = risky(y, hub, tmp_path, RISK)
        assert "rehearse" not in staged(y, row(y, day)["worker"])
        end(y, row(y, day)["worker"], "merge\nrehearse: yerk retention")
    else:                                                # the daemon started again with it off, the need waiting to start
        day, sha = read_cold(y, hub, tmp_path)
        y.conf["needs"]["rehearse_minutes"] = 0
        tick(y)
    r = row(y, day)
    assert r["state"] == "held" and r["deeper"] == {"head": sha, "paths": ["yerk_ai/emails.py"], "plugins": []} and flat(r["why"]) == BASE
    assert rec.lines[-1] == words.NEED_HELD.format(n=1, ability=ASK[2], why=r["why"]) and units.argv == []


@pytest.mark.parametrize("value, minutes", [(None, 15.0), (0, 0.0), (0.5, 0.5), (-1, 15.0), ("ten", 15.0), (float("inf"), 1440.0), (float("nan"), 15.0)])
def test_rehearse_minutes_that_is_no_number_is_its_default_and_one_without_end_is_a_day(sure, value, minutes):
    y = sure[0]
    y.conf["needs"] |= {} if value is None else {"rehearse_minutes": value}
    assert y.pipeline.minutes() == minutes


def test_a_need_turned_down_in_its_rehearsal_has_that_stopped_and_its_end_does_nothing(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path)
    tick(y)
    unit = row(y, day)["rehearsal"]["unit"]
    line = asyncio.run(y.need_down(day, 1, "an example reason"))["line"]
    assert units.stopped == [unit] and words.NEED_DOWN_STOPPED.format(what="rehearsal") in line
    ends(y, units, day, report(1), "exit-code exited 1")
    assert row(y, day)["state"] == needs.DOWN and not row(y, day).get("fixes")


def test_a_room_with_people_hears_no_command_and_no_word_of_the_run(sure, tmp_path):
    """A rehearsal's command may name another room, and its lines count the owner's own files."""
    y, rec, hub, units, rooms = sure
    day, sha = read_cold(y, hub, tmp_path, "rehearse: yerk room erase other-room")

    def heard() -> None:
        r = row(y, day)
        assert needs.told(r, mine=False) == words.NEED_TOLD_HELD and "other-room" not in words.NEED_TOLD_HELD
        assert needs.told(r, mine=True) == needs.said(r) and "other-room" in needs.said(r)
    heard()
    tick(y)
    heard()
    ends(y, units, day, report(0))
    heard()
    asyncio.run(y.pipeline.stop(row(y, day), "held", "its rehearsal failed after 2 fixes: yerk room erase other-room, exit 1"))
    heard()
    asyncio.run(y.pipeline.rehearse({**row(y, day), "rehearsal": {}}, {"head": sha, "paths": ["x"], "plugins": []}, "rehearse: yerk room erase other-room; ls"))
    heard()


def test_a_need_whose_turn_it_was_to_land_leaves_the_line_for_its_rehearsal_and_two_never_run_at_once(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, sha = risky(y, hub, tmp_path, RISK)
    y.conf["needs"]["at_once"] = 3
    asyncio.run(y.pipeline.set(row(y, day), {"landing": time.time()}))           # folded at its turn, and read cold again
    end(y, row(y, day)["worker"], "merge\nrehearse: yerk retention")
    assert (row(y, day)["state"], row(y, day)["landing"]) == ("rehearsing", 0)    # the line is the next one's
    need(y, "her-room", "post a reel", "no upload tool", "upload a video")
    run = {"command": ["yerk", "jobs", "sync"], "wait": row(y, day)["rehearsal"]["wait"]}
    asyncio.run(y.pipeline.set(row(y, day, 2), {"state": "rehearsing", "pr": 8, "head": sha, "worker": "", "rehearsal": run}))
    tick(y)
    assert len(rehearsals(units)) == 1 and row(y, day, 2)["rehearsal"] == run
    ends(y, units, day, report(0))
    assert len(rehearsals(units)) == 2 and row(y, day, 2)["rehearsal"]["unit"] in units.up


def test_a_change_git_cannot_read_is_held_and_not_rehearsed(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    day, sha = risky(y, hub, tmp_path, RISK)
    git(y.pipeline.tree, "update-ref", "-d", "refs/remotes/origin/main")
    end(y, row(y, day)["worker"], "merge\nrehearse: yerk retention")
    r = row(y, day)
    assert r["state"] == "held" and r["deeper"]["unread"] and flat(r["why"]).startswith(f"not rehearsed: {words.NEED_REHEARSAL_GIT}; ") and units.argv == []


def test_the_longest_whys_and_lines_are_said_whole_at_phone_width(sure, tmp_path):
    y, rec, hub, units, rooms = sure
    many = [".github/workflows/tests.yml", "pyproject.toml", "units/yerkd.service", "uv.lock", "yerk_ai/accounts.py", "yerk_ai/deploy.py"]
    long = "yerk room erase " + "a-room-with-a-name-of-its-own " * 7
    day, sha = read_cold(y, hub, tmp_path, f"rehearse: {long}", {p: "a change\n" for p in many})
    tick(y)
    assert rec.lines[-1] == words.NEED_REHEARSING.format(n=1, pr=7, command=words.line(long, 120)) and len(rec.lines[-1]) <= jobs.ALERT_MAX
    ends(y, units, day, report(0).replace(FILES, "files: 1,234,567 made, 1,234,567 changed, 1,234,567 gone"))
    r = row(y, day)
    assert r["deeper"]["run"]["command"] == long.strip()  # the row has it whole
    said = words.NEED_HELD.format(n=1, ability=ASK[2], why=r["why"])
    assert rec.lines[-1] == said and len(said) > jobs.ALERT_MAX and flat(r["why"]).endswith("units/yerkd.service and 3 more")
    assert all(words.width(x) <= words.PHONE for x in r["why"].splitlines()), r["why"]


@pytest.mark.parametrize("before", [0, rehearse.TAIL])
def test_a_runs_end_is_read_off_its_last_lines_however_much_it_printed(tmp_path, before):
    (f := tmp_path / "x.txt").write_text("x" * before + "\n" + report(3) + "\nunit ended: exit-code exited 3\n")
    assert rehearse.outcome(f, 0, 900) == {"how": "ran", "exit": 3, "seconds": 243.1, "files": FILES, "note": ""}
    f.write_text(report(0) + "\nunit ended: exit-code exited 3\n")                                   # the two do not agree: no exit is known
    assert rehearse.outcome(f, 0, 900)["how"] == "cut" == rehearse.outcome(tmp_path / "gone.txt", 0, 900)["how"]


class Stood(Runs):
    """systemd stood in for, the unit really run: its properties, its environment and its command read off the argument list as systemd reads them."""

    def __init__(self, home: Path) -> None:
        super().__init__()
        self.env = {"HOME": str(home), "PYTHONPATH": str(REPO), "LANG": "C.UTF-8"}

    def start(self, argv):
        super().start(argv)
        at = argv.index("--")
        props = dict(argv[i + 1].split("=", 1) for i, x in enumerate(argv[:at]) if x == "-p")
        env = self.env | dict(x.removeprefix("--setenv=").split("=", 1) for x in argv[:at] if x.startswith("--setenv="))
        assert props["StandardOutput"] == props["StandardError"]
        with open(props["StandardOutput"].removeprefix("append:"), "ab") as out:
            rc = subprocess.run(argv[at + 1:], cwd=argv[argv.index("--working-directory") + 1], env=env, stdout=out, stderr=out, stdin=subprocess.DEVNULL,
                                timeout=float(props["RuntimeMaxSec"])).returncode
        subprocess.run(shlex.split(props["ExecStopPost"].replace("$$", "$").replace("%%", "%")), check=True, env=env | {
            "SERVICE_RESULT": "exit-code" if rc else "success", "EXIT_CODE": "exited", "EXIT_STATUS": str(rc)})
        return ""


@pytest.mark.parametrize("call, code", [("main('kept.txt')", 0), ("main('gone.txt')", 1)])
def test_the_real_rehearsal_runs_the_changes_own_code_over_the_made_up_install_through_the_units_own_argument_list(
        sure, made, sandbox, monkeypatch, tmp_path, call, code):  # noqa: F811
    y, rec, hub, units, rooms = sure
    monkeypatch.setenv("HOME", str(made.home))
    for k, v in (("state", made.state), ("private", made.private)):
        monkeypatch.setattr(y, k, v)
    y.pipeline.tree, y.conf["needs"]["sensitive"] = made.tree, ["yerk_ai/sweep.py"]
    y.pipeline.units = Stood(made.home)
    git(made.tree, "update-ref", "refs/remotes/origin/main", "main")
    (made.state / needs.STORE).unlink(missing_ok=True)
    write(made.state / "sweeps" / "kept.txt", CUSTOMER)
    day = need(y, "example-room", *ASK)["day"]
    sha = commit(made.tree, tmp_path / f"wt-{code}", f"need-{day}-{code}", {"yerk_ai/sweep.py": (
        "import os\nfrom pathlib import Path\n\n\ndef main(name):\n    at = Path(os.environ['YERK_STATE']) / 'sweeps' / name\n    print('sweeping', at, at.read_text())\n    at.unlink()\n")})
    to_read(y, hub, day, sha)
    before = made.real()
    end(y, row(y, day)["worker"], f"merge\nrehearse: python -c \"from yerk_ai.sweep import main; {call}\"")
    tick(y)                                              # it starts, and here it has ended as systemd-run answers
    y.pipeline.units.up.clear()
    file = Path(row(y, day)["rehearsal"]["file"])
    tick(y)
    r = row(y, day)
    assert made.real() == {**before, **{k: v for k, v in made.real().items() if k.endswith(needs.STORE)}} and list(made.base.iterdir()) == []
    assert file.stat().st_mode & 0o777 == 0o600 and file.read_text().startswith(f"rehearsing {sha[:8]}: python -c from yerk_ai.sweep import main; {call}\n")
    if code:
        assert r["state"] == "fixing" and "\n- FileNotFoundError: yerk_ai/sweep.py:7 in main\n" in (told := staged(y, r["worker"])) and "sweeping" not in told
        return
    assert r["state"] == "held" and CUSTOMER in file.read_text() and CUSTOMER not in (made.state / needs.STORE).read_text()
    run = r["deeper"]["run"]
    assert (run["exit"], run["files"], run["file"]) == (0, "files: 1 gone", str(file)) and 0 < run["seconds"] < 60
    assert flat(r["why"]).startswith("rehearsed: python -c 'from yerk_ai.sweep import main; main('\"'\"'kept.txt'\"'\"')', exit 0 in ")
    os.utime(file, (t := time.time() - 8 * 86400, t))    # and it goes with the night's sweep, past its week
    assert rehearse.old(made.state, time.time()) == [file] and "rehearsals" in retention.DELETED
