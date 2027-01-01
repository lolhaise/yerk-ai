"""Checks scheduled jobs, the timed tasks in jobs.toml, on a fake systemd (units and timers as files).
The cases: the three schedule kinds compute the right next fire, sync is idempotent and shows the right
diff, a removed job is cleaned, a script job's three exit cases deliver, stay silent and alert, an agent
job becomes a worker with the right account and cap and relays, NO_REPLY is silent, a note is told by
its room's own session (late after a restart, never twice), the schedule tool round-trips through the
file, and a room that is not the owner's keeps its own notes and nothing else, under its caps."""
import asyncio
import dataclasses
import hashlib
import io
import json
import os
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from yerk_ai import cli, jobs
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai import words as W
from yerk_ai.jobs import Env, JobError, make_job

from test_workers import Chan, cut, ended, setup, told  # noqa: F401  (the worker fixture: fake units, fake claude, a room)

UTC, TOR, TOK = ZoneInfo("UTC"), ZoneInfo("America/Toronto"), ZoneInfo("Asia/Tokyo")
ENV = Env(python="/opt/yerk/bin/python", repo=Path("/opt/yerk"), private=Path("/opt/private"), state=Path("/opt/state"))
HOUR = 3600


class FakeSystemd:
    """systemd as sync and the runner rely on it: unit files in a folder, every call recorded, a timer
    known once enabled; its next and last fire times are whatever the test puts there, and a service
    runs while the test has it in `active`."""

    def __init__(self, folder):
        self.folder, self.calls, self.enabled, self.next, self.last, self.active, self.lists = folder, [], {}, {}, {}, set(), 0
        folder.mkdir(parents=True, exist_ok=True)

    def running(self, unit):
        return unit in self.active

    def going(self):
        self.lists += 1
        return {u.removesuffix(".service") for u in self.active}

    def read(self, unit):
        p = self.folder / unit
        return p.read_text() if p.is_file() else None

    def write(self, unit, text):
        (self.folder / unit).write_text(text)
        self.calls.append(("write", unit))

    def remove(self, unit):
        (self.folder / unit).unlink(missing_ok=True)
        self.calls.append(("remove", unit))

    def ours(self):
        return sorted({p.name.removeprefix(jobs.UNIT).removesuffix(".timer").removesuffix(".service")
                       for p in self.folder.glob(f"{jobs.UNIT}*") if p.read_text().startswith(jobs.HEADER)})

    def reload(self):
        self.calls.append(("reload",))

    def enable_now(self, timer):
        self.calls.append(("enable", timer))
        self.enabled[timer] = True
        return ""

    def restart(self, timer):
        self.calls.append(("restart", timer))
        return ""

    def disable_now(self, timer):
        self.calls.append(("disable", timer))
        self.enabled.pop(timer, None)
        return ""

    def check(self, spec):
        return f"systemd does not take {spec!r}" if "Mars/" in spec else ""

    def timers(self):
        return {t: {"next": self.next.get(t, 2.0e9), "last": self.last.get(t)} for t in self.enabled if t.endswith(".timer")}


class Rec(Chan):
    """The worker fixture's channel plus the two sends a job uses."""

    def __init__(self):
        super().__init__()
        self.sent, self.notified = [], []

    async def send_text(self, room, text, key=None):
        self.sent.append((room, text, key))
        return [f"s{len(self.sent)}"]

    async def notify(self, room, text):
        self.notified.append((room, text))
        return [f"n{len(self.notified)}"]


def write_jobs(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def epoch(*a, tz):
    return datetime(*a, tzinfo=tz).timestamp()


# the schedules
def test_a_calendar_line_and_a_time_are_the_two_schedules_and_a_cron_line_is_refused_with_its_calendar_line():
    weekdays = make_job("brief", {"kind": "agent", "schedule": "Mon..Fri 09:00", "tz": "America/Toronto", "room": "r",
                                  "message": "m"})
    assert weekdays.calendar() == ["Mon..Fri 09:00 America/Toronto"] and weekdays.when == "calendar"
    assert weekdays.describe() == "calendar `Mon..Fri 09:00` America/Toronto"
    assert weekdays.planned(epoch(2026, 3, 9, 9, 0, 4, tz=TOR)) == epoch(2026, 3, 9, 9, 0, 4, tz=TOR)     # planned when it fired
    # plain lines first: the replacement is the OnCalendar text the old parser wrote for each, so a swapped unit is unchanged
    for cron, line in (("0 10 * * 1", "Mon *-*-* 10:0:00"), ("45 22 * * *", "*-*-* 22:45:00"), ("30 4 * * *", "*-*-* 4:30:00"),
                       ("*/15 8-10 * * 1-5", "Mon..Fri *-*-* 8..10:0/15:00"), ("0 0 */2 * *", "*-*-1/2 0:0:00"),
                       ("0 9 * * 5-7", "Fri..Sun *-*-* 9:0:00")):
        with pytest.raises(JobError) as e:
            make_job("x", {"kind": "note", "schedule": cron, "tz": "UTC", "room": "r", "message": "m"})
        assert str(e.value) == f'`schedule` takes a systemd calendar line now, not cron: replace schedule = "{cron}" with schedule = "{line}"'
    with pytest.raises(JobError, match=r'replace schedule = "0 9 \* \* 0-4" with a calendar line \(`man systemd.time`'):
        make_job("x", {"kind": "note", "schedule": "0 9 * * 0-4", "tz": "UTC", "room": "r", "message": "m"})   # Sun..Thu: systemd refuses it
    with pytest.raises(JobError, match=r'replace schedule = "0 0 1 \* 1" with a calendar line \(`man systemd.time`'):
        make_job("x", {"kind": "note", "schedule": "0 0 1 * 1", "tz": "UTC", "room": "r", "message": "m"})   # both day fields
    assert jobs.cron_refusal("Mon 10:00") == jobs.cron_refusal("*-*-* 04:30:00 UTC") == jobs.cron_refusal("hourly") == ""
    # at: a naive time is read in tz, one with an offset keeps its instant, a past one is refused
    at = make_job("a", {"kind": "script", "at": "2099-01-02 09:00", "tz": "Asia/Tokyo", "room": "r", "command": "true"})
    assert at.at_epoch == epoch(2099, 1, 2, 9, 0, tz=TOK) and at.calendar() == ["2099-01-02 09:00:00 Asia/Tokyo"]
    assert at.planned(at.at_epoch + 2) == at.at_epoch
    offs = make_job("a", {"kind": "script", "at": "2099-01-02T09:00:00+09:00", "tz": "America/Toronto", "room": "r",
                          "command": "true"})
    assert offs.at_epoch == at.at_epoch and offs.calendar() == ["2099-01-01 19:00:00 America/Toronto"]
    with pytest.raises(JobError, match="in the past"):
        make_job("a", {"kind": "script", "at": "2020-01-02 09:00", "tz": "UTC", "room": "r", "command": "true"})


@pytest.mark.parametrize("raw, why", [
    ({"kind": "cron", "schedule": "* * * * *", "tz": "UTC", "room": "r", "command": "x"}, '`kind` must be "script", "agent" or "note"'),
    ({"kind": "script", "schedule": "*:00", "at": "2099-01-01 00:00", "tz": "UTC", "room": "r", "command": "x"}, "exactly one of"),
    ({"kind": "script", "schedule": "*-*-* 09:00", "room": "r", "command": "x"}, "needs `tz`"),
    ({"kind": "script", "schedule": "0 9 * * *", "tz": "UTC", "room": "r", "command": "x"}, "takes a systemd calendar line now, not cron"),
    ({"kind": "script", "every": "1h", "room": "r", "command": "x"}, "unknown key every"),
    ({"kind": "script", "schedule": "*-*-* 09:00", "tz": "Mars/Olympus", "room": "r", "command": "x"}, "not a time zone name"),
    ({"kind": "script", "schedule": "*:00", "tz": "UTC", "command": "x"}, "`room` is required"),
    ({"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "x"}, "has `command`, not `message`"),
    ({"kind": "agent", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "x"}, "has `message`, not `command`"),
    ({"kind": "agent", "schedule": "*:00", "tz": "UTC", "room": "r"}, "needs `message`"),
    ({"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "x", "account": "one"}, "runs with no account"),
    ({"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "x", "colour": "red"}, "unknown key colour"),
    ({"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "x", "deliver": "loud"}, '"announce", "silent" or "tell"'),
    ({"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "x", "cap": 0}, "above 0"),
    ({"kind": "note", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "x", "command": "echo x"}, "runs nothing, so it takes no `command`"),
    ({"kind": "note", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "x", "account": "one"}, "takes no `account`"),
    ({"kind": "note", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "x", "cap": 5}, "takes no `cap`"),
    ({"kind": "note", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "x", "effort": "high"}, "takes no `effort`"),
    ({"kind": "note", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "x", "model": "sonnet"}, "takes no `model`"),
    ({"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "x", "effort": "low"}, "runs no model; `effort` is for agent"),
    ({"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "x", "model": "opus"}, "runs no model; `model` is for agent"),
    ({"kind": "agent", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "x", "effort": "turbo"},
     "`effort` must be one of low, medium, high, xhigh, max, or left out for the room's level"),
    ({"kind": "note", "schedule": "*:00", "tz": "UTC", "room": "r"}, "a note needs `message`, the text its room is told"),
])
def test_a_job_that_cannot_be_scheduled_is_named_with_why(raw, why):
    with pytest.raises(JobError, match=why):
        make_job("ok-name", raw)
    with pytest.raises(JobError, match="lowercase"):
        make_job("Not OK", {"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "x"})


# the sync
def test_sync_is_idempotent_shows_the_diff_and_cleans_a_removed_job(tmp_path):
    sd = FakeSystemd(tmp_path / "units")
    path = write_jobs(tmp_path / "private" / "jobs.toml", "# my jobs\n\n"
                      '[jobs.brief]\nkind = "agent"\nschedule = "Mon..Fri 09:00"\ntz = "America/Toronto"\nroom = "r"\n'
                      'account = "two"\ncap = 20\nmessage = "the brief"\n\n'
                      '[jobs.beat]\nkind = "script"\nschedule = "*:0/2"\ntz = "UTC"\nroom = "r"\ndeliver = "silent"\ncommand = "true"\n')
    p, back = jobs.sync(path, sd, ENV)
    assert (p.added, p.changed, p.unchanged, p.removed, p.errors) == (["brief", "beat"], [], [], [], {})
    assert [c for c in sd.calls if c[0] != "write"] == [("reload",), ("enable", "yerk-job-brief.timer"),
                                                         ("enable", "yerk-job-beat.timer")]
    timer, service = sd.read("yerk-job-brief.timer"), sd.read("yerk-job-brief.service")
    assert timer.startswith(jobs.HEADER + "brief.") and "OnCalendar=Mon..Fri 09:00 America/Toronto" in timer
    assert "Persistent=true" in timer and "AccuracySec=1s" in timer and "Unit=yerk-job-brief.service" in timer
    assert "ExecStart=/opt/yerk/bin/python -P -m yerk_ai.jobs run brief" in service and "TimeoutStartSec=120" in service
    assert 'Environment="YERK_PRIVATE=/opt/private"' in service and "WorkingDirectory=/opt/yerk" in service
    beat = sd.read("yerk-job-beat.timer")
    assert "OnCalendar=*:0/2 UTC" in beat and "Persistent=true" in beat     # the line as written, in its zone
    assert "TimeoutStartSec=720" in sd.read("yerk-job-beat.service")          # the 10-minute default cap plus 120 s
    assert set(back) == {"brief", "beat"} and all(r["scheduled"] for r in back.values())
    assert jobs.diff_lines(p)[0] == "+ brief (new): calendar `Mon..Fri 09:00` America/Toronto"
    # the same file again: nothing written, nothing enabled, nothing restarted
    n = len(sd.calls)
    p2, _ = jobs.sync(path, sd, ENV)
    assert (p2.added, p2.changed, p2.unchanged, p2.removed) == ([], [], ["brief", "beat"], []) and len(sd.calls) == n
    assert jobs.diff_lines(p2) == ["= 2 unchanged: brief, beat"]
    # one job changed: its units rewritten and its timer restarted; the other untouched
    path.write_text(path.read_text().replace('schedule = "*:0/2"', 'schedule = "*:0/7"'))
    p3, _ = jobs.sync(path, sd, ENV)
    assert (p3.changed, p3.unchanged) == (["beat"], ["brief"])
    beat = sd.read("yerk-job-beat.timer")
    assert "OnCalendar=*:0/7 UTC" in beat and "Persistent=true" in beat
    assert sd.calls[n:] == [("write", "yerk-job-beat.service"), ("write", "yerk-job-beat.timer"), ("reload",),
                            ("enable", "yerk-job-beat.timer"), ("restart", "yerk-job-beat.timer")]
    # a job removed from the file: disabled, both files gone; a broken one named with why, its unit never written
    path.write_text(path.read_text().split("[jobs.beat]")[0] + '[jobs.broken]\nkind = "script"\nschedule = "0 9 * * *"\n'
                    'tz = "UTC"\nroom = "r"\ncommand = "true"\n')
    n = len(sd.calls)
    p4, back4 = jobs.sync(path, sd, ENV)
    assert p4.removed == ["beat"] and list(p4.errors) == ["broken"] and "not cron" in p4.errors["broken"]
    assert sd.calls[n:] == [("disable", "yerk-job-beat.timer"), ("remove", "yerk-job-beat.timer"),
                            ("remove", "yerk-job-beat.service"), ("reload",)]
    assert sd.ours() == ["brief"] and set(back4) == {"brief"}
    assert jobs.diff_lines(p4) == ["- beat (removed: not in the jobs file)", "= 1 unchanged: brief",
                                   '! broken: cannot be scheduled: `schedule` takes a systemd calendar line now, not cron: replace '
                                   'schedule = "0 9 * * *" with schedule = "*-*-* 9:0:00"']
    # a calendar systemd itself refuses is named too, and a stray timer is named in the read-back
    path.write_text(path.read_text().replace('tz = "UTC"', 'tz = "UTC"').replace("[jobs.broken]", "[jobs.mars]")
                    .replace('schedule = "0 9 * * *"', 'schedule = "*-*-* 09:00"'))
    sd.check = lambda spec: "systemd does not take it"                                           # every spec refused
    p5, _ = jobs.sync(path, sd, ENV)
    assert set(p5.errors) == {"brief", "mars"} and p5.removed == ["brief"] and sd.ours() == []
    assert jobs.diff_lines(p5)[-1] == "! mars: cannot be scheduled: systemd does not take it"
    sd.enabled["yerk-job-stray.timer"] = True
    lines = jobs.status_lines(path, sd)
    assert lines[:2] == [f"{jobs.NOTHING} brief: not scheduled", f"{jobs.NOTHING} mars: not scheduled"]
    assert f"{jobs.NOT_DONE} timer stray: not in the jobs file" in lines
    path.write_text(path.read_text().replace('schedule = "*-*-* 09:00"', 'schedule = "0 9 * * *"'))
    lines = jobs.status_lines(path, sd)
    assert lines[-1] == f"{jobs.NOT_DONE} mars: cannot be scheduled"
    assert all(x[0] in (jobs.DONE, jobs.NOT_DONE, jobs.NOTHING) and len(x) <= jobs.PHONE - 2 for x in lines)   # state first, phone width
    assert jobs.phone("x" * 60) == "x" * 37 + "\N{HORIZONTAL ELLIPSIS}" and jobs.phone("short") == "short"


def test_a_test_with_no_stand_in_for_systemd_fails_and_reaches_no_timer_of_this_machine():
    for would in (lambda s: s.enable_now("yerk-job-x.timer"), lambda s: s.reload(), lambda s: s.write("yerk-job-x.timer", ""), lambda s: s.remove("yerk-job-x.timer")):
        with pytest.raises(pytest.fail.Exception, match="a test would"):
            would(jobs.Systemd())


def test_a_sync_leaves_the_timers_of_another_install_of_the_same_user_alone_and_takes_over_those_of_a_folder_that_is_gone(tmp_path):
    """2026-12-26: a sync on a made-up private folder took out all 137 timers of the install that ran, since every generated unit counted as its own."""
    sd, line = FakeSystemd(tmp_path / "units"), '[jobs.{}]\nkind = "script"\nschedule = "*:0/30"\ntz = "UTC"\nroom = "r"\ncommand = "true"\n'
    path = {n: write_jobs(tmp_path / n / "jobs.toml", "".join(line.format(x) for x in names)) for n, names in (
        ("it's 5 % of $mine", ("brief", "both")), ("theirs", ("both", "tea")))}
    mine, theirs = path.values()
    env = lambda f: Env("/opt/yerk/bin/python", Path("/opt/yerk"), f.parent, tmp_path / "state")  # noqa: E731
    units = lambda: {f.name: f.read_text() for f in sd.folder.iterdir()}  # noqa: E731
    jobs.sync(mine, sd, env(mine))
    before = units()
    p, back = jobs.sync(theirs, sd, env(theirs))
    assert (p.added, p.changed, p.removed, list(p.errors)) == (["tea"], [], [], ["both"]) and set(back) == {"both", "tea"}
    assert jobs.diff_lines(p)[1:] == ["! both: cannot be scheduled: " + W.JOB_ANOTHERS.format(private=mine.parent)]
    assert before.items() <= units().items() and set(sd.enabled) == {f"yerk-job-{n}.timer" for n in ("brief", "both", "tea")}
    for f, own in ((mine, {"brief", "both"}), (theirs, {"both", "tea"})):                       # nor does either name the other's as in no jobs file
        assert {r["name"] for r in jobs.schedule_list(f, sd)["jobs"]} == own and "NOT IN" not in "\n".join(jobs.status_lines(f, sd))
    jobs.schedule_remove(theirs, sd, env(theirs), "both")                                        # out of this file alone
    assert before.items() <= units().items() and jobs.plan(mine, sd, env(mine)).unchanged == ["brief", "both"]
    (tmp_path / "moved").mkdir()                                                                 # the folder moved: its timers follow it, and those of
    moved = mine.rename(tmp_path / "moved" / "jobs.toml")                                        # a folder with no jobs file any more go, as ever
    p, _ = jobs.sync(moved, sd, env(moved))
    assert (p.changed, p.removed) == (["brief", "both"], []) and before.keys() < units().keys()
    theirs.unlink()
    assert jobs.sync(moved, sd, env(moved))[0].removed == ["tea"] and sd.ours() == ["both", "brief"]
    sd.write("yerk-job-odd.service", f'{jobs.HEADER}odd.\nEnvironment="YERK_PRIVATE=\'"\n')       # a unit edited by hand, no folder in it
    assert jobs.plan(moved, sd, env(moved)).removed == ["odd"]


TWO_JOBS = ('[jobs.kettle]\nkind = "script"\nschedule = "*:0/5"\ntz = "UTC"\nroom = "r"\ncommand = "true"\n\n'
            '[jobs.lamp]\nkind = "agent"\nschedule = "Mon..Fri 09:00"\ntz = "America/Toronto"\nroom = "r"\nmessage = "m"\n')


def venv_bin(root):
    """A venv's bin as venv and uv make it on Linux, and the system's bin it points into: the venv's `python` a link to the
    system's one file (a stand-in; the fake systemd runs nothing), its `python3` and `python3.13` links to `python` beside it."""
    (system := root / "system" / "bin").mkdir(parents=True)
    (system / "python3.13").write_text("a stand-in interpreter\n")
    (system / "python3").symlink_to("python3.13")
    (b := root / "venv" / "bin").mkdir(parents=True)
    (b / "python").symlink_to(system / "python3.13")
    for name in ("python3", "python3.13"):
        (b / name).symlink_to("python")
    return b, system


def on(python):
    return Env(str(python), ENV.repo, ENV.private, ENV.state)


def test_two_spellings_of_one_interpreter_plan_every_job_unchanged_both_ways_round(tmp_path):
    b, _ = venv_bin(tmp_path)
    path = write_jobs(tmp_path / "jobs.toml", TWO_JOBS)
    for first, then in (("python", "python3"), ("python3", "python"), ("python3.13", "python3")):   # the daemon's, the yerk command's
        sd = FakeSystemd(tmp_path / f"units-{first}")
        assert jobs.sync(path, sd, on(b / first))[0].added == ["kettle", "lamp"]
        n = len(sd.calls)
        p, _ = jobs.sync(path, sd, on(b / then))
        assert (p.added, p.changed, p.unchanged) == ([], [], ["kettle", "lamp"]) and len(sd.calls) == n    # nothing rewritten or restarted
        assert jobs.diff_lines(p) == ["= 2 unchanged: kettle, lamp"]
        # the daemon's own spelling, the one the units already hold when it synced last: the first sync after the deploy rewrites none
        assert f"ExecStart={jobs.unit_line(str(b / 'python'), '-P', '-m', 'yerk_ai.jobs', 'run', 'lamp')}\n" in sd.read("yerk-job-lamp.service")


def test_a_unit_on_another_interpreter_file_plans_its_job_changed(tmp_path):
    b, system = venv_bin(tmp_path)
    other, _ = venv_bin(tmp_path / "other")
    (old := tmp_path / "old" / "bin").mkdir(parents=True)          # a box whose `python` is Python 2: two files in one folder
    (old / "python").write_text("python 2\n")
    (old / "python3").write_text("python 3\n")
    path = write_jobs(tmp_path / "jobs.toml", TWO_JOBS)
    # the system's python3 is the venv's file and runs without the venv; another venv; the folder's other file
    for i, (was, now) in enumerate(((b / "python3", system / "python3"), (b / "python", other / "python"), (old / "python3", old / "python"))):
        sd = FakeSystemd(tmp_path / f"units-{i}")
        jobs.sync(path, sd, on(was))
        assert jobs.plan(path, sd, on(now)).changed == ["kettle", "lamp"] and jobs.plan(path, sd, on(was)).changed == []
    assert f"ExecStart={jobs.unit_line(str(old / 'python3'), '-P')}" in sd.read("yerk-job-kettle.service")   # never the folder's other file


def test_one_jobs_unit_text_is_the_same_from_either_spelling_and_an_install_with_only_python3_keeps_python3(tmp_path):
    b, system = venv_bin(tmp_path)
    job = make_job("kettle", {"kind": "script", "schedule": "*:0/5", "tz": "UTC", "room": "r", "command": "true"})
    assert jobs.unit_texts(job, on(b / "python")) == jobs.unit_texts(job, on(b / "python3")) == jobs.unit_texts(job, on(b / "python3.13"))
    # no virtual environment and no `python` in the folder: the unit names python3, a name that is there
    timer, service = jobs.unit_texts(job, on(system / "python3.13"))
    assert (timer, service) == jobs.unit_texts(job, on(system / "python3"))
    assert f"ExecStart={jobs.unit_line(str(system / 'python3'), '-P')} -m yerk_ai.jobs run kettle\n" in service


def test_the_read_back_comes_from_systemd_in_the_jobs_zone(tmp_path):
    sd = FakeSystemd(tmp_path / "units")
    path = write_jobs(tmp_path / "jobs.toml", '[jobs.tokyo]\nkind = "script"\nschedule = "*-*-* 09:00"\ntz = "Asia/Tokyo"\n'
                                              'room = "r"\ncommand = "true"\n')
    p, back = jobs.sync(path, sd, ENV)
    sd.next["yerk-job-tokyo.timer"] = epoch(2026, 10, 19, 9, 0, tz=TOK)
    sd.last["yerk-job-tokyo.timer"] = epoch(2026, 10, 18, 9, 0, tz=TOK)
    now = epoch(2026, 10, 19, 8, 30, tz=TOK)
    back = jobs.readback(p.jobs, sd, now)
    line, = jobs.read_lines(back, p.jobs, now)
    assert line.startswith("tokyo: next Mon 2026-10-19 09:00:00 JST (in 30m 00s), last Sun 2026-10-18 09:00:00 JST; "
                           "calendar `*-*-* 09:00` Asia/Tokyo, room r, script")
    assert jobs.status_lines(path, sd, now) == [f"{jobs.DONE} tokyo: in 30m 00s"]      # the detail is `yerk jobs list`
    sd.enabled.clear()
    assert jobs.status_lines(path, sd, now) == [f"{jobs.NOTHING} tokyo: not scheduled"]

    def broken():
        raise OSError("systemctl --user list-timers exited 1: no manager")
    sd.timers = broken
    assert jobs.status_lines(path, sd, now) == [f"{jobs.NOT_DONE} jobs: the timer list could not be read"]


def test_the_real_adapter_writes_reads_and_removes_unit_files_and_a_removed_timers_stamp(tmp_path, monkeypatch):
    sd = jobs.Systemd(folder=tmp_path / "units", stamps=tmp_path / "stamps")
    states = {f"yerk-job-{s}.service": s for s in ("active", "activating", "deactivating", "inactive", "failed")}
    monkeypatch.setattr(jobs.subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(
        cmd, 0 if cmd[2:] == ["is-active", "yerk-job-active.service"] else 3, states[cmd[3]] + "\n", ""))
    assert [u for u in states if sd.running(u)] == ["yerk-job-active.service", "yerk-job-activating.service"]
    monkeypatch.undo()
    sd.write("yerk-job-x.timer", jobs.HEADER + "x.\n[Timer]\n")
    sd.write("yerk-job-x.service", jobs.HEADER + "x.\n[Service]\n")
    (tmp_path / "units" / "yerk-job-hand.timer").write_text("[Timer]\n")          # not ours: never listed, never removed
    (tmp_path / "stamps").mkdir()
    (tmp_path / "stamps" / "stamp-yerk-job-x.timer").touch()                         # systemd's last-trigger stamp
    assert sd.read("yerk-job-x.timer") == jobs.HEADER + "x.\n[Timer]\n" and sd.read("nothing.timer") is None
    assert sd.ours() == ["x"]
    sd.remove("yerk-job-x.timer")
    sd.remove("yerk-job-x.service")
    sd.remove("yerk-job-x.service")                                                  # gone already: no error
    assert sorted(p.name for p in (tmp_path / "units").iterdir()) == ["yerk-job-hand.timer"]
    assert list((tmp_path / "stamps").iterdir()) == []                              # the stamp went with the timer


def test_a_systemctl_that_cannot_start_raises_so_the_tool_keeps_the_job_and_a_removal_keeps_its_units(tmp_path, monkeypatch):
    fail = {"enable": OSError(12, "Cannot allocate memory")}               # verb -> raised (a failed fork) or its exit

    def run(cmd, **k):
        why = fail.get(cmd[2]) if cmd[0] == "systemctl" else None
        if isinstance(why, OSError):
            raise why
        return subprocess.CompletedProcess(cmd, why or 0, "[]", "boom\n")
    monkeypatch.setattr(jobs.subprocess, "run", run)
    sd = jobs.Systemd(folder=tmp_path / "units", stamps=tmp_path / "stamps")
    with pytest.raises(OSError, match="Cannot allocate memory"):
        sd.enable_now("yerk-job-x.timer")
    fail["restart"] = 1                                                             # only a nonzero exit is a refusal
    assert sd.restart("yerk-job-x.timer") == "systemctl --user restart yerk-job-x.timer exited 1: boom"
    path = write_jobs(tmp_path / "jobs.toml", "")
    assert jobs.schedule_add(path, sd, ENV, "x", "script", "*:00", "true", "r", "UTC") == \
        {"ok": False, "error": "the sync failed: [Errno 12] Cannot allocate memory"}
    assert "[jobs.x]" in path.read_text()                                          # kept for the next sync
    fail.clear()
    jobs.sync(path, sd, ENV)
    jobs.remove(path, "x")
    fail["disable"] = OSError(12, "Cannot allocate memory")
    with pytest.raises(OSError, match="Cannot allocate memory"):
        jobs.sync(path, sd, ENV)
    assert sd.ours() == ["x"]                                                       # the error comes before the files go


# the runs
def manager(setup, tmp_path, rooms, channels, conf=None, room_confs=None, daemon_conf=None):
    s = setup
    w = s.make(rooms, channel=channels[next(iter(rooms))])
    priv, state = tmp_path / "private", tmp_path / "state"
    priv.mkdir(exist_ok=True)
    state.mkdir(exist_ok=True)
    sd = FakeSystemd(tmp_path / "units")
    j = jobs.Jobs(priv, state, s.ledger, conf or {}, rooms, channels, room_confs or {n: {"model": "m", "timezone": "UTC"}
                                                                                 for n in rooms},
                  daemon_conf or {}, w, units=sd)
    return j, w, sd, priv, state


def test_a_script_jobs_three_exit_cases_deliver_stay_silent_and_alert(setup, tmp_path):
    s = setup
    rec, ops = Rec(), Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room(), "ops": s.room("ops")}, {"r": rec, "ops": ops},
                                    conf={"ops_room": "ops"})
    s.ledger.__init__(state / "ledger.sqlite")          # the runner opens the ledger at <state>/ledger.sqlite
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", "\n".join(
        f'[jobs.{n}]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\n{extra}command = {c!r}\n'.replace("'", '"')
        for n, c, extra in (("out", "echo hello from the job", ""), ("quiet", "true", ""),
                            ("bad", "echo oops >&2; exit 3", ""), ("envy", "env | sort", 'deliver = "silent"\n'),
                            ("slow", "sleep 30", "cap = 0.02\n"))))
    jobs.sync(priv / "jobs.toml", sd, ENV)
    handoff = lambda payload: asyncio.run(j.handle("", payload["job"]))  # noqa: E731  (the daemon's /control)
    codes = {n: jobs.run(n, priv, state, units=sd, handoff=handoff) for n in ("out", "quiet", "bad", "envy", "slow")}
    runs = {r["job"]: r for r in s.ledger.job_runs()}
    assert codes == {"out": 0, "quiet": 0, "bad": 1, "envy": 0, "slow": 1}
    # exit 0 with output: the output, as is, in the job's room
    assert (runs["out"]["exit"], runs["out"]["result"], runs["out"]["delivery"], runs["out"]["message_ids"]) == \
        ("exited 0", "output", "delivered", "s1")
    assert rec.sent == [("r", "hello from the job", f"job-{runs['out']['id']}-out")]
    # exit 0 with nothing: nothing
    assert (runs["quiet"]["result"], runs["quiet"]["delivery"]) == ("nothing", "silent (no output)")
    # a failure: one alert line in the ops room, with the stderr tail; a timeout alerts too
    assert (runs["bad"]["exit"], runs["bad"]["result"], runs["bad"]["delivery"]) == ("exited 3", "exit 3", "alert")
    assert (runs["slow"]["exit"], runs["slow"]["result"], runs["slow"]["delivery"]) == ("timed out", "timed out", "alert")
    # the room line in plain words through words.py; the exit code and the stderr tail stay in the run's note
    assert ops.notified == [("ops", f"{W.NOT_DONE} job bad failed: it ended with an error"),
                            ("ops", W.job_line("slow", "timed out", 0.02 * 60))]
    assert ops.notified[1][1].startswith(f"{W.NOT_DONE} job slow stopped: timed out at ")
    assert not [t for _, t in ops.notified if "exit" in t or "oops" in t]
    assert (runs["bad"]["note"], runs["slow"]["note"]) == ("exit 3: oops", "timed out after 0.02 min")
    assert ops.sent == [] and rec.notified == []
    # deliver = silent: the output is kept, nothing posted; the environment is account-free, with the job's zone
    assert (runs["envy"]["result"], runs["envy"]["delivery"]) == ("output", "silent (deliver = silent)")
    env = (Path(runs["envy"]["folder"]) / "stdout").read_text()
    assert "TZ=UTC" in env and "YERK_JOB=envy" in env and "YERK_ROOM=r" in env and "PATH=" in env
    assert not any(x.startswith(("CLAUDE", "ANTHROPIC", "YERK_TOKEN", "SSH_AUTH")) for x in env.splitlines())
    for r in runs.values():                               # the run that ended well and said nothing left no folder, every other did
        assert r["fired"] >= r["planned"] and r["ended"] >= r["fired"] and (Path(r["folder"]) / "stderr").is_file() == (r["job"] != "quiet")


def script(name, command, extra=""):
    return f'[jobs.{name}]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\n{extra}command = {json.dumps(command)}\n\n'


def runner(setup, tmp_path, table):
    """A daemon's jobs on the runner's own ledger with the table synced, and `run(name)`: that job's run as its unit makes it, handed to
    that daemon (or to `handoff`), its row and its folder."""
    s, rec, ops = setup, Rec(), Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room(), "ops": s.room("ops")}, {"r": rec, "ops": ops}, conf={"ops_room": "ops"})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    jobs.sync(write_jobs(priv / "jobs.toml", table), sd, ENV)

    def run(name, handoff=lambda p: asyncio.run(j.handle("", p["job"])), now=None):
        jobs.run(name, priv, state, units=sd, handoff=handoff, now=now)
        row = s.ledger.job_runs(job=name, limit=1)[0]
        return row, Path(row["folder"])
    return NS(j=j, w=w, sd=sd, priv=priv, state=state, rec=rec, ops=ops, ledger=s.ledger, run=run)


def down(payload):
    raise ConnectionRefusedError("no daemon")


def test_a_script_run_that_ended_well_and_said_nothing_leaves_its_row_and_no_folder(setup, tmp_path):
    """Two empty files in a folder for 14 days, a minute's job after a minute's job: over half a million files on one install. The row
    stays as it was, with the folder it had; the job's own folder and what is in it (its taking, a watch's memory) stay too."""
    v = runner(setup, tmp_path, script("plain", "true") + script("hushed", ":", 'deliver = "silent"\n') + watch("looks", 'echo x >> "$YERK_WATCH_STATE/seen"')
               + '[jobs.once]\nkind = "script"\nat = "2030-03-09 09:00"\ntz = "UTC"\nroom = "r"\ncommand = "true"\n')
    for name in ("plain", "hushed", "looks", "once"):
        r, folder = v.run(name)
        assert not folder.exists() and folder.parent == v.state / "jobs" / name and folder.parent.is_dir(), name
        assert (r["exit"], r["result"], r["delivery"], r["chars"], r["message_ids"]) == ("exited 0", "nothing", "silent (no output)", 0, "") and r["ended"], name
    assert jobs.taken(v.state, "plain") and (v.state / "jobs" / "looks" / "watch" / "seen").read_text() == "x\n"
    assert "[jobs.once]" not in (v.priv / "jobs.toml").read_text() and "once" not in v.sd.ours(), "a one-shot leaves the file as before"
    assert v.rec.sent == v.ops.notified == []


@pytest.mark.parametrize("command, extra, result, files", [
    ("exit 3", "", "exit 3", {"stdout": "", "stderr": ""}),                                       # failed, and said nothing
    ("sleep 30", "cap = 0.005\n", "timed out", {"stdout": "", "stderr": ""}),                     # cut at its cap
    ("echo hello", "", "output", {"stdout": "hello\n", "stderr": ""}),                            # said something
    ("echo hello", 'deliver = "silent"\n', "output", {"stdout": "hello\n", "stderr": ""}),       # and nobody was told
    ("echo", "", "nothing", {"stdout": "\n", "stderr": ""}),                                      # an empty line alone is a byte of its own
    ("echo a warning >&2", "", "nothing", {"stdout": "", "stderr": "a warning\n"}),               # ended well, and said a word nobody is told
    ("touch mark", "", "nothing", {"stdout": "", "stderr": "", "mark": ""}),                      # a file of its own, empty or not, is the script's
    ("rm stderr; ln -s /dev/null stderr", "", "nothing", {"stdout": "", "stderr": ""})])          # no file of the run's
def test_a_script_run_that_failed_was_cut_or_left_anything_keeps_its_folder(setup, tmp_path, command, extra, result, files):
    v = runner(setup, tmp_path, script("kettle", command, extra))
    r, folder = v.run("kettle")
    assert r["result"] == result and {p.name: p.read_text() for p in folder.iterdir()} == files


def test_a_run_whose_words_are_not_delivered_or_are_held_keeps_its_folder_and_so_does_one_no_daemon_took_until_that_is_settled(setup, tmp_path, monkeypatch):
    v = runner(setup, tmp_path, script("kettle", "true") + script("bad", "exit 3") + script("held", "echo hello"))
    made = v.j.workers.answering("r")
    jobs.stamp(v.state, "held", "r", made, jobs.taken(v.state, "held"))
    monkeypatch.setattr(v.w, "answering", lambda room: "others")                    # who the room answers changed since: the words are held
    r, folder = v.run("held")
    assert str(r["delivery"]).startswith("held: ") and (folder / "stdout").read_text() == "hello\n"
    r, kept = v.run("kettle", down)
    assert (r["exit"], r["result"], r["delivery"]) == ("exited 0", "nothing", "undelivered: the daemon is not running (ConnectionRefusedError)")
    b, failed = v.run("bad", down)
    assert {p.name for p in kept.iterdir()} == {p.name for p in failed.iterdir()} == {"stdout", "stderr"}, "the next start reads them"
    asyncio.run(v.j.reattach())
    r, b = v.ledger.job_run_get(r["id"]), v.ledger.job_run_get(b["id"])
    assert (r["delivery"], r["result"]) == ("silent (late; no output or deliver = silent)", "nothing") and (b["delivery"], b["result"]) == ("alert", "exit 3")
    assert jobs.quiet(r) and not jobs.quiet(b) and not jobs.quiet({**r, "exit": "exited 3"}), "one that failed read silent and nothing too, before it was judged by its exit"
    for k, v_ in (("kind", "agent"), ("ended", None), ("exit", "exited 1"), ("exit", "stopped"), ("result", "output"), ("result", None),
                  ("delivery", None), ("delivery", "undelivered: x"), ("delivery", "held: x"), ("delivery", "delivered"), ("delivery", "alert")):
        assert not jobs.quiet({**r, k: v_}), (k, v_)


def test_a_folder_that_will_not_go_costs_the_run_nothing(setup, tmp_path, monkeypatch):
    v = runner(setup, tmp_path, script("kettle", "true"))
    monkeypatch.setattr(jobs, "cleared", lambda *a: (_ for _ in ()).throw(PermissionError("not this one")))
    assert jobs.run("kettle", v.priv, v.state, units=v.sd, handoff=lambda p: asyncio.run(v.j.handle("", p["job"]))) == 0
    r, = v.ledger.job_runs()
    assert (r["result"], r["delivery"]) == ("nothing", "silent (no output)") and Path(r["folder"]).is_dir(), "the night's sweep takes it"


def test_a_script_run_with_no_daemon_is_ledgered_undelivered_and_delivered_late_at_the_next_start(setup, tmp_path):
    s = setup
    rec = Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", '[jobs.late]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncommand = "echo while you were out"\n')

    def down(payload):
        raise OSError("connection refused")
    assert jobs.run("late", priv, state, units=sd, handoff=down) == 1
    r, = s.ledger.job_runs()
    assert (r["exit"], r["result"], r["delivery"]) == ("exited 0", "output", "undelivered: the daemon is not running (OSError)")
    assert rec.sent == []
    asyncio.run(j.reattach())
    r, = s.ledger.job_runs()
    assert r["delivery"] == "delivered late" and r["message_ids"] == "s1"
    assert rec.sent[0][1].startswith("(late: the daemon was not running when job late ran at ") and \
        rec.sent[0][1].endswith("\nwhile you were out")


def test_a_job_fired_before_the_daemon_listens_is_handed_off_once_it_does_until_the_units_own_limit(setup, tmp_path, monkeypatch):
    """At boot the job timers start a few seconds before yerkd. An agent job's hand-off that finds no daemon listening
    (nothing on the port, or the pid of a yerkd.json from before the box went down) is tried again every few seconds, the
    one-shot still in the file, until the unit's own limit less a margin; then it gives up as before. A daemon that answered
    is not asked again. A script and a note give up at once, as before: the start sweep delivers them late."""
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    shot = '[jobs.boot]\nkind = "agent"\nat = "2099-01-02 09:00"\ntz = "UTC"\nroom = "r"\nmessage = "the brief"\n'
    path = write_jobs(priv / "jobs.toml", shot)
    jobs.sync(path, sd, ENV)
    monkeypatch.setattr(jobs, "RETRY_EVERY", 0.0, raising=False)          # raising=False: main has none
    calls = []

    def boot(payload):
        calls.append(payload)
        assert "[jobs.boot]" in path.read_text() and sd.ours() == ["boot"]          # not removed while it waits
        if len(calls) == 1:
            raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
        if len(calls) == 2:
            raise ProcessLookupError(3, "No such process")
        return {"ok": True}
    assert (jobs.run("boot", priv, state, units=sd, handoff=boot), len(calls)) == (0, 3)
    r, = s.ledger.job_runs(job="boot")
    assert (r["exit"], r["delivery"]) == (None, None) and sd.ours() == [] and "[jobs.boot]" not in path.read_text()
    limit = jobs.start_limit(jobs.make_job("boot", {"kind": "agent", "at": "2099-01-02 09:00", "tz": "UTC", "room": "r",
                                                    "message": "m"}))
    assert limit == 120                                    # the TimeoutStartSec the unit is written with

    def refused(payload):
        calls.append(payload)
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    for ago, waits in ((limit - jobs.RETRY_SPARE + 1, False), (limit - jobs.RETRY_SPARE - 2, True)):
        write_jobs(path, shot)
        jobs.sync(path, sd, ENV)
        calls.clear()
        monkeypatch.setattr(jobs, "RETRY_EVERY", 0.5)
        t0 = time.time()
        assert jobs.run("boot", priv, state, units=sd, handoff=refused, now=t0 - ago) == 1
        assert (len(calls) > 1, time.time() - t0 < 5) == (waits, True) and sd.ours() == []
        r = s.ledger.job_runs(job="boot")[0]
        assert (r["exit"], r["result"], r["delivery"]) == ("not run", "did not start",
                                                           "undelivered: the daemon is not running (URLError)")
    for answered in (urllib.error.HTTPError("http://127.0.0.1:1/control", 500, "boom", {}, None), TimeoutError("slow")):
        write_jobs(path, shot)                              # it answered, or took the request: never asked twice
        calls.clear()

        def took(payload, e=answered):
            calls.append(payload)
            raise e
        assert jobs.run("boot", priv, state, units=sd, handoff=took) == 1 and len(calls) == 1
    for kind, what in (("script", 'command = "echo while you were out"'), ("note", 'message = "the note"')):
        write_jobs(path, f'[jobs.boot]\nkind = "{kind}"\nat = "2099-01-02 09:00"\ntz = "UTC"\nroom = "r"\n{what}\n')
        jobs.sync(path, sd, ENV)
        calls.clear()
        ago = jobs.start_limit(jobs.load(path, 0)[0]["boot"]) - jobs.RETRY_SPARE - 2      # time left to wait, were it an agent
        assert jobs.run("boot", priv, state, units=sd, handoff=refused, now=time.time() - ago) == 1 and len(calls) == 1
        r = s.ledger.job_runs(job="boot")[0]
        assert (r["kind"], r["delivery"], sd.ours()) == (kind, "undelivered: the daemon is not running (URLError)", [])


SHOT = '[jobs.boot]\nkind = "agent"\nat = "2099-01-02 09:00"\ntz = "UTC"\nroom = "r"\nmessage = "the brief"\n'
EVERY = SHOT.replace('at = "2099-01-02 09:00"', 'schedule = "*:00"')


def unheard(s, priv, state, sd, text=SHOT, ago=0.0, took=None):
    """jobs.run past its hand-off window with no daemon listening (`took`: the hand-off that answers instead): its run."""
    jobs.sync(write_jobs(priv / "jobs.toml", text), sd, ENV)

    def refused(payload):
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    jobs.run("boot", priv, state, units=sd, handoff=took or refused, now=time.time() - 200 - ago)
    return s.ledger.job_runs(job="boot")[0]


def retried(setup, tmp_path, monkeypatch):
    s = setup
    ops = Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room(), "ops": s.room("ops")}, {"r": Rec(), "ops": ops},
                                    conf={"ops_room": "ops"})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    briefs = []

    async def start(room, brief, **kw):                     # the workers' start, as fire calls it
        briefs.append(brief)
        return {"ok": True, "id": f"w{len(briefs)}"}
    monkeypatch.setattr(w, "start", start)
    return s, j, sd, priv, state, ops, briefs


def test_a_one_shot_no_daemon_took_is_kept_in_its_runs_folder_the_file_loads_and_one_taken_goes_as_before(setup, tmp_path, monkeypatch):
    s, j, sd, priv, state, ops, briefs = retried(setup, tmp_path, monkeypatch)
    r = unheard(s, priv, state, sd)
    kept = Path(r["folder"]) / jobs.KEPT
    assert (r["result"], r["delivery"]) == ("did not start", "undelivered: the daemon is not running (URLError)")
    assert jobs.load(priv / "jobs.toml") == ({}, {}) and sd.ours() == []           # loads: nothing past its time is left in it
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600
    assert json.loads(kept.read_text()) == json.loads(json.dumps(dataclasses.asdict(jobs.load(write_jobs(tmp_path / "x.toml", SHOT), 0)[0]["boot"])))
    r = unheard(s, priv, state, sd, ago=-100, took=lambda payload: {"ok": True})     # taken: removed as before, nothing kept
    assert "[jobs.boot]" not in (priv / "jobs.toml").read_text() and not (Path(r["folder"]) / jobs.KEPT).exists()
    real = jobs.write_private

    def full(path, text):
        if path.name == jobs.KEPT:
            raise OSError(28, "No space left on device")
        return real(path, text)
    monkeypatch.setattr(jobs, "write_private", full)
    r = unheard(s, priv, state, sd, ago=-50)                                      # it could not be kept: it stays in the file
    assert "[jobs.boot]" in (priv / "jobs.toml").read_text() and not (Path(r["folder"]) / jobs.KEPT).exists()


def test_the_next_start_fires_a_run_no_daemon_took_once_and_a_second_start_fires_nothing(setup, tmp_path, monkeypatch):
    s, j, sd, priv, state, ops, briefs = retried(setup, tmp_path, monkeypatch)
    r = unheard(s, priv, state, sd)
    asyncio.run(j.reattach())
    again = s.ledger.job_run_get(r["id"])
    assert len(briefs) == 1 and f"(run {r['id']})" in briefs[0] and again["worker"] == "w1"
    assert (again["result"], again["delivery"], again["ended"], again["note"]) == (None, None, None, "retried at a daemon start")
    asyncio.run(j.reattach())                                                       # one retry a run
    assert len(briefs) == 1 and ops.notified == []


@pytest.mark.parametrize("case", ["a day old", "changed", "a later run", "a worker", "a worker of the job in the table"])
def test_a_run_no_daemon_took_that_cannot_be_retried_alerts_once_and_fires_nothing(setup, tmp_path, monkeypatch, case):
    s, j, sd, priv, state, ops, briefs = retried(setup, tmp_path, monkeypatch)
    r = unheard(s, priv, state, sd, EVERY if case == "changed" else SHOT, ago=86400 if case == "a day old" else 0)
    why = {"a day old": "it is more than a day old", "changed": "its job was changed or removed since",
           "a later run": "a later run of it has fired since", "a worker": "a worker of it started since",
           "a worker of the job in the table": "a worker of it started since"}[case]
    if case == "changed":
        write_jobs(priv / "jobs.toml", EVERY.replace("the brief", "another brief"))
    if case == "a later run":
        s.ledger.job_run_add(job="boot", kind="agent", room="r", unit="yerk-job-boot", planned=time.time(), fired=time.time())
    if case == "a worker":
        s.ledger.job_run_set(r["id"], worker="w0")                                  # the daemon took it after all
    if case == "a worker of the job in the table":                                 # the run row never learned its worker: the table knows
        s.ledger.worker_add(id="w9", room="r", job="boot", started=time.time())
    for _ in range(2):
        asyncio.run(j.reattach())
    when = jobs.when_text(r["planned"], "UTC")
    assert briefs == [] and ops.notified == [("ops", W.JOB_NOT_RETRIED.format(name="boot", when=when, why=why))]
    assert s.ledger.job_run_get(r["id"])["note"] == f"not retried: {why}"


def test_a_run_a_live_daemon_refused_is_never_fired_again_nor_alerted_twice_by_the_next_start(setup, tmp_path, monkeypatch):
    s, j, sd, priv, state, ops, briefs = retried(setup, tmp_path, monkeypatch)
    r = unheard(s, priv, state, sd, took=lambda payload: {"ok": False, "error": "no room 'r'"})     # it answered: it was up
    assert r["delivery"] == "undelivered: no room 'r'" and (Path(r["folder"]) / jobs.KEPT).is_file()   # its definition is there too
    for _ in range(2):
        asyncio.run(j.reattach())
    assert briefs == [] and ops.notified == [] and s.ledger.job_run_get(r["id"])["delivery"] == "undelivered: no room 'r'"


def test_a_script_run_its_unit_cut_mid_run_is_closed_at_the_next_start_with_the_failed_run_alert(setup, tmp_path):
    """A script run whose unit was stopped mid-run (its start limit, or any stop) never writes its end. The daemon's sweep
    after a restart closes it once its fired time plus its cap plus the margin has passed: the row gets its end and says it
    was cut, and the failed-run alert goes out, once. A run of a job no longer in the file is closed the same way on the
    default script cap, and nothing is sent for it: nobody is left to tell. A run that may still be going and an agent run
    are left as they are."""
    s = setup
    rec, ops = Rec(), Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room(), "ops": s.room("ops")}, {"r": rec, "ops": ops},
                                    conf={"ops_room": "ops"})
    write_jobs(priv / "jobs.toml", '[jobs.slow]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncap = 1\ncommand = "sleep 600"\n'
                                   '[jobs.think]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "the brief"\n')
    now = time.time()

    def started(job, kind, ago):                          # the row a run writes as it starts (jobs.run), and nothing after
        return s.ledger.job_run_add(job=job, kind=kind, room="r", unit=f"{jobs.UNIT}{job}", planned=now - ago, fired=now - ago)
    cut, going, agent, gone, recent = started("slow", "script", 181), started("slow", "script", 120), \
        started("think", "agent", 999), started("old", "script", 9999), started("old", "script", 700)
    asyncio.run(j.reattach())
    r = s.ledger.job_run_get(cut)
    assert (r["ended"], r["exit"], r["result"], r["delivery"], r["message_ids"]) == (now - 181 + 180, "cut", "cut", "alert", "n1")
    assert ops.notified == [("ops", W.job_line("slow", "failed", result="signal"))]
    assert ops.notified[0][1] == f"{W.NOT_DONE} job slow failed: it was killed"
    r = s.ledger.job_run_get(gone)                          # its job is gone: the default script cap, 10 min plus the margin
    assert (r["ended"], r["exit"], r["result"], r["delivery"], r["message_ids"]) == (now - 9999 + 720, "cut", "cut", "none", None)
    assert [s.ledger.job_run_get(i)["ended"] for i in (going, agent, recent)] == [None, None, None]
    asyncio.run(j.reattach())                                                     # closed once, told once
    assert len(ops.notified) == 1 and rec.notified == rec.sent == []


def test_a_script_run_its_unit_cut_is_closed_and_alerts_however_many_reminders_wait_that_came_after_it(setup, tmp_path):
    """A reminder's run has no end until it was told. Fifty that wait for a busy room, each newer than the run that was cut, are as many as the
    sweep once read of the runs with no end: the one that was cut stood behind them, open and unsaid."""
    s = setup
    rec, ops = Rec(), Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room(), "ops": s.room("ops")}, {"r": rec, "ops": ops},
                                    conf={"ops_room": "ops"})
    write_jobs(priv / "jobs.toml", '[jobs.slow]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncap = 1\ncommand = "sleep 600"\n')
    now, asked = time.time(), []
    j.tell = lambda r: asked.append(int(r["id"]))         # its room is at work: each is put back in line, and told later
    cut = s.ledger.job_run_add(job="slow", kind="script", room="r", planned=now - 9000, fired=now - 9000)
    notes = [s.ledger.job_run_add(job=f"n{i}", kind="note", room="r", planned=now - 8000 + i, fired=now - 8000 + i, delivery=jobs.WAITING)
             for i in range(50)]
    asyncio.run(j.reattach())
    r = s.ledger.job_run_get(cut)
    assert (r["ended"], r["exit"], r["result"], r["delivery"]) == (now - 9000 + 180, "cut", "cut", "alert")
    assert ops.notified == [("ops", f"{W.NOT_DONE} job slow failed: it was killed")] and asked == notes
    assert {s.ledger.job_run_get(i)["ended"] for i in notes} == {None}, "a reminder that waits is no run that was cut"


def test_an_agent_job_becomes_a_worker_with_the_right_account_and_cap_and_relays(setup, tmp_path):
    s = setup
    rec = Rec()
    room = s.room()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": room}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml",
               '[jobs.brief]\nkind = "agent"\nschedule = "*-*-* 09:00"\ntz = "UTC"\nroom = "r"\naccount = "two"\ncap = 7\n'
               'message = "FAKE report=\\"Three things happened\\" result=\\"Three things happened today\\""\n\n'
               '[jobs.hush]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\n'
               'message = "FAKE report=\\"NO_REPLY\\" result=\\"NO_REPLY\\""\n\n'
               '[jobs.mute]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ndeliver = "silent"\n'
               'message = "FAKE report=\\"kept\\" result=\\"kept to the ledger\\""\n\n'
               '[jobs.crash]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "FAKE report=\\"half\\" exit=3"\n')
    jobs.sync(priv / "jobs.toml", sd, ENV)

    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731
        out = []
        for name in ("brief", "hush", "mute", "crash"):
            rc = await asyncio.to_thread(jobs.run, name, priv, state, sd, handoff)
            run = s.ledger.job_runs(job=name)[0]
            assert rc == 0 and run["worker"], (name, rc, run)
            out.append((run["id"], await ended(s.ledger, run["worker"], relay=name == "brief")))
            await asyncio.sleep(0.2)                     # the hook's ledger writes after the worker row
        for _ in range(2000):                            # the one that failed asks its room: that turn ends too
            if (s.ledger.inbound_get(f"repair-{out[-1][0]}") or {}).get("state") == "answered":
                break
            await asyncio.sleep(0.01)
        return out
    (run_brief, brief), (run_hush, hush), (run_mute, mute), (run_crash, crash) = asyncio.run(go())
    # the worker: the job's account and cap, the job named on its row, its brief is the message
    call = s.units.calls[0]
    assert call["cap"] == 7 * 60 and call["env"]["CLAUDE_CONFIG_DIR"].endswith("cfg2")
    assert (brief["account"], brief["job"], brief["exit"], brief["result"]) == ("two", "brief", "done", "Three things happened")
    assert "FAKE report=" in Path(brief["brief"]).read_text() and "scheduled job brief" in (Path(brief["staging"]) / "PROMPT.md").read_text()
    # its last message relayed by the room's own session; the run row says delivered
    assert brief["relay"] == "relayed"
    (reply, inbound), (asked, repair) = s.chan.replies
    assert inbound == [f"relay-{brief['id']}"] and "Three things happened today" in reply and "[job brief finished]" in reply
    r = s.ledger.job_run_get(run_brief)
    assert (r["kind"], r["worker"], r["exit"], r["result"], r["delivery"], r["message_ids"]) == \
        ("agent", brief["id"], "done", "done", "delivered", "m1")
    # NO_REPLY: nothing in the room, ledgered as silent; deliver = silent likewise; a death alerts
    assert (hush["relay"], hush["relay_note"]) == ("skipped", "the job answered NO_REPLY")
    assert (s.ledger.job_run_get(run_hush)["result"], s.ledger.job_run_get(run_hush)["delivery"]) == ("no_reply", "silent (NO_REPLY)")
    card = {k.removeprefix("worker:"): t for k, t, _, _ in rec.settled}     # its card settles quiet, never the token
    assert card[hush["id"]].splitlines()[0] == f"{W.DONE} worker {W.QUIET_WORKER}" and W.NO_REPLY not in card[hush["id"]]
    assert card[brief["id"]].splitlines()[:2] == [f"{W.DONE} worker finished clean", "Three things happened"]   # as before
    assert (mute["relay"], s.ledger.job_run_get(run_mute)["delivery"]) == ("skipped", "silent (deliver = silent)")
    assert crash["exit"] == "died" and s.ledger.job_run_get(run_crash)["delivery"] == "alert"
    assert rec.notified == [("r", f"{W.NOT_DONE} job crash failed: it ended with an error")]
    assert s.ledger.job_run_get(run_crash)["note"] == f"worker {crash['id']}: exit-code, exited 3"
    assert repair == [f"repair-{run_crash}"] and "[job crash ran at " in asked       # the room is asked (tests/test_broken_job.py); hush and mute posted nothing


def test_an_agent_job_whose_last_line_is_exactly_no_reply_is_silent_whatever_stands_above_it(setup, tmp_path):
    """need-2027-01-01-235: a job's run was silent only when its whole last message was the token, so one that closed on a
    sentence, a blank line and NO_REPLY was told to its room, token and all. A job's end reads the last line as a worker's
    does (workers.unsaid): that run is ledgered silent, asks no turn and settles its card quiet over its report's line; the
    token above the message's last words is no such end, and that run is told as ever."""
    s = setup
    rec = Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml",
               '[jobs.aside]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\n'
               'message = "FAKE report=\\"Two tables filed\\" result=\\"Both tables are filed.\\\\n\\\\nNO_REPLY\\""\n\n'
               '[jobs.after]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\n'
               'message = "FAKE report=\\"Two tables filed\\" result=\\"NO_REPLY\\\\n\\\\nBoth tables are filed.\\""\n')
    jobs.sync(priv / "jobs.toml", sd, ENV)

    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731
        out = []
        for name in ("aside", "after"):
            assert await asyncio.to_thread(jobs.run, name, priv, state, sd, handoff) == 0
            run = s.ledger.job_runs(job=name)[0]
            out.append((run["id"], await ended(s.ledger, run["worker"])))
            await asyncio.sleep(0.2)                     # the hook's ledger writes after the worker row
        return out
    (run_aside, aside), (run_after, after) = asyncio.run(go())
    assert (aside["exit"], aside["relay"], aside["relay_note"]) == ("done", "skipped", "the job answered NO_REPLY")
    r = s.ledger.job_run_get(run_aside)
    assert (r["exit"], r["result"], r["delivery"], r["chars"]) == ("done", "no_reply", "silent (NO_REPLY)", len("Both tables are filed.\n\nNO_REPLY"))
    assert s.ledger.inbound_get(f"relay-{aside['id']}") is None                      # no turn was asked of the room's session
    card = next(t for k, t, _, _ in rec.settled if k == f"worker:{aside['id']}").splitlines()
    assert card[:2] == [f"{W.DONE} worker finished clean", "Two tables filed"] and card[2].startswith("-# job aside, done in ")
    assert not any(W.NO_REPLY in x for x in card), card
    ((reply, inbound),) = s.chan.replies                                             # the other run alone was told, its message whole
    assert inbound == [f"relay-{after['id']}"] and "[job after finished]" in reply and "NO_REPLY\n\nBoth tables are filed." in reply
    assert (after["relay"], s.ledger.job_run_get(run_after)["result"], s.ledger.job_run_get(run_after)["delivery"]) == ("relayed", "done", "delivered")


def test_quiet_job_cards_name_their_job_and_show_the_reports_line_so_each_run_is_told_apart(setup, tmp_path, capsys):
    """need-2026-11-16-100: a room's six quiet job cards read alike ("worker finished clean, nothing to add", the time,
    "report saved"): four runs of a forecast job whose reports each held its one line, two of another job with nothing, all
    answering NO_REPLY. The job brief says the card shows REPORT.md's line, yet a quiet card hid it and named no job, and
    on a phone the report command is out of reach. Fired as jobs, each card now names its job, a quiet run with a line in
    its report shows that line whole, and one with nothing says so as before; neither asks its room for a turn, and the
    worker list and report name the job, in the tool's answer and `yerk worker list|report`. The job's brief asks every run
    for that line, a NO_REPLY run's too, where it said to write the same text as the last message: the token itself."""
    s = setup
    rec = Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml",
               '[jobs.rain-odds]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\n'
               'message = "FAKE report=\\"Rain at the coast on Saturday: median 12 mm (5-95: 3 to 30)\\" result=\\"NO_REPLY\\""\n\n'
               '[jobs.calm-check]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\n'
               'message = "FAKE report=\\"NO_REPLY\\" result=\\"NO_REPLY\\""\n')
    jobs.sync(priv / "jobs.toml", sd, ENV)

    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731
        out = {}
        for name in ("rain-odds", "calm-check"):
            assert await asyncio.to_thread(jobs.run, name, priv, state, sd, handoff) == 0
            out[name] = await ended(s.ledger, s.ledger.job_runs(job=name)[0]["worker"])
            await asyncio.sleep(0.2)                     # the hook's ledger writes after the worker row
        return out
    rows = asyncio.run(go())
    rain, calm = rows["rain-odds"]["id"], rows["calm-check"]["id"]
    prompt = (Path(rows["calm-check"]["staging"]) / "PROMPT.md").read_text()   # a line on every run, a quiet one's too
    assert f"one-line result (what it found or did) as the first line of REPORT.md in your folder, even when your last " \
           f"message is {W.NO_REPLY}: the card shows it with the job's name." in prompt
    card = {k.removeprefix("worker:"): t.splitlines() for k, t, _, _ in rec.settled}
    assert card[rain][:3] == [f"{W.DONE} worker finished clean", "Rain at the coast on Saturday: median 12", "mm (5-95: 3 to 30)"]
    assert card[rain][3].startswith("-# job rain-odds, done in ") and card[rain][-1] == f"-# report saved: `yerk worker report {rain}`"
    assert card[calm][0] == f"{W.DONE} worker {W.QUIET_WORKER}" and card[calm][1].startswith("-# job calm-check, done in ")
    assert all(W.width(x) <= W.PHONE and x != W.NO_REPLY for t in card.values() for x in t)
    assert s.chan.replies == []                          # neither asked its room for a turn: silence, as before
    capsys.readouterr()
    for name, wid in (("rain-odds", rain), ("calm-check", calm)):
        assert (rows[name]["job"], rows[name]["relay"], rows[name]["relay_note"]) == (name, "skipped", "the job answered NO_REPLY")
        assert s.ledger.job_runs(job=name)[0]["delivery"] == "silent (NO_REPLY)"
        assert asyncio.run(w.handle("r", {"action": "report", "id": wid}))["job"] == name          # the worker tool's report
        assert cli.main(["worker", "report", wid, "--state", str(state)]) == 0
        assert capsys.readouterr().out.startswith(f"worker {wid} done, job {name}, account ")
    listed = asyncio.run(w.handle("r", {"action": "list"}))["workers"]                             # the worker tool's list
    assert {x["id"]: x["job"] for x in listed} == {rain: "rain-odds", calm: "calm-check"}
    assert cli.main(["worker", "list", "--state", str(state)]) == 0
    out = capsys.readouterr().out
    assert f"{rain} done for job rain-odds in r on " in out and f"{calm} done for job calm-check in r on " in out


def test_a_job_workers_end_for_memory_reads_as_its_card_reads_it(setup, tmp_path):
    rec, told = Rec(), []
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": setup.room()}, {"r": rec})

    async def relay(row, end, text=None, after=None):
        told.append(text)
        return ""
    w.relay = relay
    ends = [{"exit": "died", "result_code": "signal", "status": "KILL", "oom_kill": 1},       # the main process, for memory
            {"exit": "timed out", "result_code": "timeout", "status": "TERM", "oom_kill": 2},
            {"exit": "done", "result_code": "success", "status": "0", "oom_kill": 1}]
    for i, end in enumerate(ends):
        (tmp_path / f"w{i}").mkdir()
        asyncio.run(j.worker_done({"id": f"w{i}", "job": "nightly", "room": "r", "staging": str(tmp_path / f"w{i}"), "started": 1000.0,
                                   "cap": 600.0}, {**end, "finished": 1060.0, "result": "", "detail": ""}))
    assert rec.notified == [("r", f"{W.NOT_DONE} job nightly failed: it ran out of memory"),
                            ("r", W.job_line("nightly", "timed out", 600.0) + "\n" + W.OOM_LOST[1].format(n=2))]
    assert f"ended done after 1m 00s; {W.OOM_LOST[0]}. Its message for the room" in told[0]


def test_an_agent_jobs_worker_runs_at_the_jobs_own_model_and_thinking_level_not_the_rooms(setup, tmp_path, capsys):
    """need-2026-11-09-79: a room on max thinking started a bot's research runs as standing agent jobs (deliver silent), and
    every job's worker took the room's level, since neither the schedule tool nor `yerk schedule add` had a model or a
    thinking level: a run at max cost about eight times the same run at high. An agent job now sets its worker's `effort` and
    `model` (an alias or a full id on the install's list; an alias is kept by its name, so the job follows the list, and the
    worker gets its full id); a job that sets neither runs on the room's live ones as before. A model off the list, a level
    that is not one, and either on a note are refused, the file left as it was; the list says what each job sets."""
    s = setup
    rec = Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    w.models = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5"}
    (s.tmp / "rooms" / "r").mkdir(parents=True)
    (s.tmp / "rooms" / "r" / "override.json").write_text(json.dumps({"effort": "max"}))      # the room's own level: max
    path = write_jobs(priv / "jobs.toml", "# the owner's comment stays\n")
    add = lambda **k: asyncio.run(j.handle("r", {"action": "add", "kind": "agent", "when": "Mon..Fri 09:00", **k}))  # noqa: E731
    lean = add(name="lean", what='FAKE report="NO_REPLY" result="NO_REPLY"', deliver="silent", model=" Sonnet", effort="HIGH ")
    assert lean["ok"] and (lean["model"], lean["effort"]) == ("sonnet", "high"), lean
    plain = add(name="plain", what='FAKE report="NO_REPLY" result="NO_REPLY"', deliver="silent")
    assert plain["ok"] and "model" not in plain and "effort" not in plain
    assert ('[jobs.lean]\nkind = "agent"\nschedule = "Mon..Fri 09:00"\ntz = "UTC"\nroom = "r"\nmodel = "sonnet"\neffort = "high"\n'
            'deliver = "silent"\n') in path.read_text() and "[jobs.plain]" in path.read_text()
    before = path.read_bytes()
    assert add(name="odd", what="x", model="gpt-9") == {"ok": False, "error": W.NOT_LISTED.format(
        model="gpt-9", models="opus (Opus 5.5), sonnet (Sonnet 5.5)")}
    assert add(name="odd", what="x", effort="turbo")["error"].startswith("`effort` must be one of low, medium, high, xhigh, max")
    assert add(name="odd", kind="note", what="x", effort="low")["error"].startswith("a note runs nothing, so it takes no `effort`")
    assert path.read_bytes() == before and sd.ours() == ["lean", "plain"]
    listed = asyncio.run(j.handle("r", {"action": "list"}))
    assert [x.split("; ", 1)[1] for x in listed["lines"]] == ["calendar `Mon..Fri 09:00` UTC, room r, agent, model sonnet, effort high",
                                                              "calendar `Mon..Fri 09:00` UTC, room r, agent"]
    assert [(x["name"], x.get("model"), x.get("effort")) for x in listed["jobs"]] == [("lean", "sonnet", "high"), ("plain", None, None)]

    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731
        rows = {}
        for name in ("lean", "plain"):
            assert await asyncio.to_thread(jobs.run, name, priv, state, sd, handoff) == 0
            rows[name] = await ended(s.ledger, s.ledger.job_runs(job=name)[0]["worker"])
        return rows
    rows = asyncio.run(go())
    for name, model, level in (("lean", "claude-sonnet-5-5", "high"), ("plain", "m", "max")):     # the job's own, else the room's
        argv = json.loads((Path(rows[name]["staging"]) / "fake-record.json").read_text())["argv"]
        assert (argv[argv.index("--model") + 1], argv[argv.index("--effort") + 1]) == (model, level), (name, argv)
        assert (rows[name]["model"], rows[name]["job"], rows[name]["relay"]) == (model, name, "skipped")
        assert json.loads((Path(rows[name]["staging"]) / "worker.json").read_text())["effort"] == level
    # `yerk schedule add` takes the same two, checked against the install's list
    capsys.readouterr()
    monkey = pytest.MonkeyPatch()
    monkey.setattr(jobs, "Systemd", lambda: sd)
    monkey.setattr(cli, "rooms", lambda p: {"r": {"timezone": "UTC"}})
    try:
        rc = cli.main(["schedule", "add", "cli-lean", "--when", "*:0/45", "--what", "look", "--room", "r", "--model", "opus",
                       "--effort", "low", "--private", str(priv), "--state", str(state)])
        odd = cli.main(["schedule", "add", "cli-odd", "--when", "*:0/45", "--what", "look", "--room", "r", "--model", "gpt-9",
                        "--private", str(priv), "--state", str(state)])
    finally:
        monkey.undo()
    out, err = capsys.readouterr()
    assert (rc, odd) == (0, 1)
    assert out.startswith("cli-lean: calendar `*:0/45` UTC, agent job, room r, deliver announce, model opus, effort low; next ")
    assert err.startswith("not on the list: gpt-9\nthe list: opus (") and "cli-odd" not in path.read_text()
    assert jobs.load(path)[0]["cli-lean"].runs_on() == {"model": "opus", "effort": "low"}


def test_a_one_shot_is_removed_from_the_file_and_its_units_go_after_it_fires(setup, tmp_path):
    s = setup
    rec = Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    path = write_jobs(priv / "jobs.toml", "# keep this comment\n\n[jobs.keep]\nkind = \"script\"\nschedule = \"*:00\"\ntz = \"UTC\"\nroom = \"r\"\n"
                      "command = \"true\"\n\n[jobs.once]  # the reminder\nkind = \"script\"\nat = \"2099-01-02 09:00\"\n"
                      "tz = \"UTC\"\nroom = \"r\"\ncommand = \"echo Reminder: it is time\"\n")
    jobs.sync(path, sd, ENV)
    assert sd.ours() == ["keep", "once"]
    rc = jobs.run("once", priv, state, units=sd, handoff=lambda p: asyncio.run(j.handle("", p["job"])))
    assert rc == 0 and rec.sent[0][1] == "Reminder: it is time"
    assert path.read_text() == "# keep this comment\n\n[jobs.keep]\nkind = \"script\"\nschedule = \"*:00\"\ntz = \"UTC\"\nroom = \"r\"\ncommand = \"true\"\n"
    assert sd.ours() == ["keep"] and ("disable", "yerk-job-once.timer") in sd.calls and sd.read("yerk-job-once.service") is None
    r, = s.ledger.job_runs(job="once")
    assert r["planned"] == epoch(2099, 1, 2, 9, 0, tz=UTC) and r["delivery"] == "delivered"
    # a job whose timer fires after it left the file: said, ledgered, exit 2
    assert jobs.run("gone", priv, state, units=sd, handoff=lambda p: {"ok": True}) == 2
    assert s.ledger.job_runs(job="gone")[0]["result"] == "no such job: not in the jobs file"


def test_a_run_keeps_its_own_unit_through_the_reload_that_takes_its_job_away_and_drops_it_last(setup, tmp_path):
    """Its service's file gone at the reload, systemd put the run, in its last second, on its own start limit of 90 s and killed it as
    late: fourteen one-shots that had done their work read failed (live, Dec 2026). One removed by hand in mid-run keeps its unit too."""
    s = setup
    sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()})[2:]
    job = '[jobs.{n}]\nkind = "script"\n{when}\ntz = "UTC"\nroom = "r"\ncommand = "true"\n'
    path = write_jobs(priv / "jobs.toml", job.format(n="once", when='at = "2099-01-02 09:00"'))
    jobs.sync(path, sd, ENV)
    n, sd.active = len(sd.calls), {"yerk-job-once.service"}
    assert jobs.run("once", priv, state, units=sd, handoff=lambda p: {"ok": True}) == 0
    assert sd.calls[n:] == [("disable", "yerk-job-once.timer"), ("remove", "yerk-job-once.timer"), ("reload",), ("remove", "yerk-job-once.service")]
    assert sd.ours() == [] and "once" not in path.read_text()
    write_jobs(path, job.format(n="long", when='schedule = "*:00"'))
    jobs.sync(path, sd, ENV)
    sd.active = {"yerk-job-long.service"}
    assert jobs.schedule_remove(path, sd, ENV, "long")["ok"]
    assert sd.read("yerk-job-long.timer") is None and sd.read("yerk-job-long.service"), "its run goes on, on its own limit"
    sd.active = set()
    jobs.sync(path, sd, ENV)                                      # the run over: the next sync takes it
    assert sd.ours() == []


def test_a_sync_while_a_one_shot_runs_keeps_it_and_its_units_until_its_own_run_takes_them_out(setup, tmp_path):
    """Two one-shots at one minute: the first to finish syncs while the other still runs. That one keeps its place in the
    file and both its units (counted unchanged, never checked for a next fire), so systemd does not stop it; its own run
    takes it out. A past one-shot whose own unit is not running (its run was cut) is refused and its units go, as before
    this fix; so is one with no units."""
    s = setup
    rec = Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    at = datetime.fromtimestamp(time.time() - 120, UTC).strftime("%Y-%m-%d %H:%M")
    shot = '[jobs.{n}]\nkind = "script"\nat = "' + at + '"\ntz = "UTC"\nroom = "r"\ncommand = "echo {n}"\n'
    path = write_jobs(priv / "jobs.toml", shot.format(n="first") + "\n" + shot.format(n="second"))
    jobs.sync(path, sd, ENV, now=time.time() - HOUR)              # written while both were still to come
    second, n = (sd.read("yerk-job-second.timer"), sd.read("yerk-job-second.service")), len(sd.calls)
    checked = []
    sd.check = lambda spec: checked.append(spec) or f"{spec!r} never fires again (it is in the past)"
    handoff = lambda payload: asyncio.run(j.handle("", payload["job"]))  # noqa: E731  (the daemon's /control)
    sd.active = {"yerk-job-first.service", "yerk-job-second.service"}           # both units running
    assert jobs.run("first", priv, state, units=sd, handoff=handoff) == 0
    assert sd.ours() == ["second"] and (sd.read("yerk-job-second.timer"), sd.read("yerk-job-second.service")) == second
    assert "[jobs.second]" in path.read_text() and "[jobs.first]" not in path.read_text()
    assert not [c for c in sd.calls[n:] if "second" in str(c)] and checked == []      # not disabled, removed or rewritten
    sd.next["yerk-job-second.timer"], sd.last["yerk-job-second.timer"] = None, time.time() - 120     # fired: no next
    assert jobs.status_lines(path, sd) == [f"{W.WORKING} second: running"]             # yerk status reads it as the sync
    listed, told = jobs.schedule_list(path, sd), asyncio.run(j.handle("", {"action": "list"}))     # the command, the tool
    assert listed["lines"] == told["lines"] == [f"second: running; {jobs.load(path, 0)[0]['second'].describe()}, room r, script"]
    assert listed["errors"] == told["errors"] == {} and [r["name"] for r in listed["jobs"] if not r.get("stray")] == ["second"]
    p, _ = jobs.sync(path, sd, ENV)                                # any other sync keeps it too
    assert (p.unchanged, p.removed, p.errors, checked) == (["second"], [], {}, [])
    assert jobs.run("second", priv, state, units=sd, handoff=handoff) == 0
    assert sd.ours() == [] and "[jobs.second]" not in path.read_text() and [t for _, t, _ in rec.sent] == ["first", "second"]
    write_jobs(path, shot.format(n="cut"))                         # its run was cut (a box shutdown): its unit is not running
    sd.check = lambda spec: ""                                     # written while it was still to come
    jobs.sync(path, sd, ENV, now=time.time() - HOUR)
    assert sd.ours() == ["cut"]
    assert jobs.status_lines(path, sd) == [f"{W.NOT_DONE} timer cut: not in the jobs file", f"{W.NOT_DONE} cut: cannot be scheduled"]
    n = len(sd.calls)
    p, _ = jobs.sync(path, sd, ENV)                                # the next sync removes it as before
    assert (p.removed, p.unchanged, sd.ours()) == (["cut"], [], []) and p.errors["cut"].endswith("is in the past")
    assert sd.calls[n:] == [("disable", "yerk-job-cut.timer"), ("remove", "yerk-job-cut.timer"),
                            ("remove", "yerk-job-cut.service"), ("reload",)]
    write_jobs(path, shot.format(n="late"))                        # never scheduled: refused as before
    p, _ = jobs.sync(path, sd, ENV)
    assert p.errors["late"].endswith("is in the past") and (p.unchanged, sd.ours()) == ([], [])


def test_a_job_fired_in_the_instant_a_one_shot_takes_itself_out_of_the_jobs_file_still_starts(setup, tmp_path, monkeypatch):
    """need-2026-11-16-101: a one-shot's run ended and took itself out of the jobs file in the second a script started
    another job's service. That job's runner found it and ledgered its run, but the daemon's fire answered "no job": add
    and remove wrote the file in place, and load, which fire calls, takes no lock, so it read the file empty or cut, every
    job gone. Each new text is now swapped in whole: a fire that lands while the one-shot's run rewrites the file finds
    its job in the file as it was and starts the worker, and the one-shot still leaves the file and its units go."""
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    path = write_jobs(priv / "jobs.toml", '[jobs.steady]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\n'
                      'message = "FAKE report=\\"checked\\" result=\\"NO_REPLY\\""\n\n'
                      '[jobs.once]\nkind = "script"\nat = "2099-01-02 09:00"\ntz = "UTC"\nroom = "r"\ncommand = "true"\n')
    jobs.sync(path, sd, ENV)
    swap, fired = os.replace, []

    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731

        def mid_rewrite(src, dst):               # the one-shot's run takes it out of the file: steady fires in that instant
            if Path(dst) == path.resolve() and not fired:
                fired.append((jobs.run("steady", priv, state, sd, handoff), "[jobs.once]" in path.read_text()))
            return swap(src, dst)
        monkeypatch.setattr(os, "replace", mid_rewrite)
        assert await asyncio.to_thread(jobs.run, "once", priv, state, sd, handoff) == 0
        assert fired == [(0, True)]                       # it fired mid-rewrite, the file as it was until the swap
        run, = s.ledger.job_runs(job="steady")
        assert (run["exit"], run["result"], run["delivery"]) == (None, None, None) and run["worker"]   # started, not "no job"
        return run, await ended(s.ledger, run["worker"])
    run, worker = asyncio.run(go())
    assert (worker["id"], worker["job"], worker["exit"]) == (run["worker"], "steady", "done")
    assert "[jobs.once]" not in path.read_text() and "[jobs.steady]" in path.read_text() and sd.ours() == ["steady"]


def test_each_rewrite_of_the_jobs_file_is_swapped_in_whole_so_a_read_at_any_instant_finds_every_job(tmp_path):
    """need-2026-11-16-101: load, which the daemon's fire, a job's runner and a sync each call, takes no lock, and add and
    remove wrote the file in place, so a read in the instant of a rewrite found it empty or cut. Each new text is now
    written beside the file and swapped in with one rename: a read that had the file open still reads it whole, a reader
    beside a hundred rewrites never misses a job, a rewrite that fails leaves the file as it was with no temp file beside
    it, the file is 0600 as every private file, and a jobs file that is a symlink keeps its link."""
    keep = '[jobs.steady]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "m"\n'
    path = write_jobs(tmp_path / "private" / "jobs.toml", keep)
    path.chmod(0o644)
    shot = jobs.fields_for("script", "2099-01-02 09:00", "true", "r", "UTC")
    for change in (lambda: jobs.add(path, "once", shot), lambda: jobs.remove(path, "once")):
        before = path.read_text()
        with open(path) as held:                         # a read that had the file open when the rewrite began
            change()
            assert held.read() == before                 # never emptied or cut under it
    assert path.read_text() == keep and stat.S_IMODE(path.stat().st_mode) == 0o600
    stop, ready, reads, missed = threading.Event(), threading.Event(), [0], []

    def read():                                          # as the daemon's fire, a runner and a sync read it
        while not stop.is_set():
            reads[0] += 1
            if "steady" not in jobs.load(path, now=0)[0]:
                missed.append(reads[0])
            ready.set()
    reader = threading.Thread(target=read)
    reader.start()
    try:
        assert ready.wait(10)
        for _ in range(100):
            jobs.add(path, "once", shot)
            jobs.remove(path, "once")
    finally:
        stop.set()
        reader.join()
    assert (missed, path.read_text()) == ([], keep), f"{len(missed)} of {reads[0]} reads found no job"
    with pytest.raises(UnicodeEncodeError):              # a rewrite that fails partway: the file as it was, no temp file
        jobs.rewrite(path, keep + 'note = "\ud800"\n')
    assert path.read_text() == keep and sorted(p.name for p in path.parent.iterdir()) == [".jobs.toml.lock", "jobs.toml"]
    real = write_jobs(tmp_path / "kept" / "jobs.toml", keep)       # a symlinked jobs file: the file it points at is swapped
    (link := tmp_path / "linked" / "jobs.toml").parent.mkdir()
    link.symlink_to(real)
    jobs.add(link, "once", shot)
    assert link.is_symlink() and "[jobs.once]" in real.read_text() and link.read_text() == real.read_text()


# notes: a reminder its room's own session tells
NOTE = 'kind = "note"\nat = "2099-01-03 10:00"\ntz = "UTC"\nroom = "r"\nmessage = "Remind them to call the clinic."\n'


async def settled(ledger, run_id, timeout=20.0):
    """The run's row once its told turn has ended, delivered or failed."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if (r := ledger.job_run_get(run_id)) and r["delivery"] in ("delivered", "failed"):
            return r
        await asyncio.sleep(0.05)
    raise AssertionError(f"run {run_id} was not told: {ledger.job_run_get(run_id)}")


def test_a_message_toml_cannot_hold_raw_is_written_so_the_file_still_parses_and_no_other_timer_goes(tmp_path):
    """Any room writes a note's message now. A DEL in it made the jobs file unparseable, so the add's own sync took
    every other job's timer away; a lone surrogate truncated the file to nothing. Both are written so the file parses."""
    keep = '[jobs.keep]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncommand = "true"\n'
    path, sd = write_jobs(tmp_path / "jobs.toml", keep), FakeSystemd(tmp_path / "units")
    jobs.sync(path, sd, ENV)
    for name, text in (("del", "call\x7f the clinic"), ("half", "call \ud800 the clinic")):
        assert jobs.schedule_add(path, sd, ENV, name, "note", "2099-01-03 10:00", text, "r", "UTC")["ok"], name
    assert sd.ours() == ["del", "half", "keep"] and path.read_text().startswith(keep)
    assert [j.payload for j in jobs.load(path)[0].values()] == ["true", "call\x7f the clinic", "call ? the clinic"]


def test_a_note_builds_syncs_and_reads_back_like_any_timed_job(tmp_path):
    note = make_job("call-clinic", {"kind": "note", "at": "2099-01-03 10:00", "tz": "UTC", "room": "r",
                                    "message": "Remind them to call the clinic."})
    assert (note.kind, note.payload, note.cap, note.account) == ("note", "Remind them to call the clinic.", 0.0, "")
    path, sd = write_jobs(tmp_path / "jobs.toml", f"[jobs.call-clinic]\n{NOTE}"), FakeSystemd(tmp_path / "units")
    p, back = jobs.sync(path, sd, ENV)
    assert p.added == ["call-clinic"] and back["call-clinic"]["scheduled"]
    assert "OnCalendar=2099-01-03 10:00:00 UTC" in sd.read("yerk-job-call-clinic.timer")
    assert "TimeoutStartSec=120" in sd.read("yerk-job-call-clinic.service")          # the step only hands it on
    assert jobs.read_lines(back, p.jobs)[0].endswith("; one-shot Sat 2099-01-03 10:00:00 UTC, room r, note")
    assert jobs.sync(path, sd, ENV)[0].unchanged == ["call-clinic"]
    assert 'or "note" (a reminder' in jobs.KEYS["kind"] and "Notes: the text" in jobs.KEYS["message"]   # yerk explain jobs


def test_a_note_is_told_by_its_rooms_own_session_and_then_leaves_the_file(setup, tmp_path):
    """No worker, no shell, no post as is: the runner keeps the text in the run's folder and hands the run on, and
    the daemon asks one harness turn of the room's own session; that turn's end is the run's delivery. A one-shot
    then leaves the file like any one-shot."""
    s = setup
    rec = Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": rec})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    path = write_jobs(priv / "jobs.toml", f'[jobs.keep]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ncommand = "true"\n\n'
                      f"[jobs.call-clinic]\n{NOTE}")
    jobs.sync(path, sd, ENV)

    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731
        rc = await asyncio.to_thread(jobs.run, "call-clinic", priv, state, sd, handoff)
        return rc, await settled(s.ledger, s.ledger.job_runs(job="call-clinic")[0]["id"])
    rc, r = asyncio.run(go())
    assert rc == 0 and (r["kind"], r["exit"], r["result"], r["delivery"], r["message_ids"]) == ("note", "done", "note", "delivered", "m1")
    (reply, inbound), = s.chan.replies                               # the fake room says back what it was told
    assert inbound == [f"note-{r['id']}"] and reply.startswith("echo: [reminder call-clinic due] Remind them to call the clinic.\n")
    assert "do what it says now and tell the room in your own voice" in reply
    assert (Path(r["folder"]) / "message").read_text() == "Remind them to call the clinic."      # the receipt
    assert rec.sent == rec.notified == s.units.calls == []          # nothing posted as is, no alert, no worker
    assert "call-clinic" not in path.read_text() and sd.ours() == ["keep"]


def test_a_note_the_daemon_missed_is_told_at_the_next_start_and_one_already_said_is_not_said_again(setup, tmp_path):
    """A note that fires with no daemon up waits in the ledger as undelivered with its text in the run's folder, as a
    script's output does, and is told at the next start; one whose reply reached the room before a restart cut its
    turn's end is marked delivered there, and one fired after the start is this process's, so never said twice."""
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", '[jobs.water]\nkind = "note"\nschedule = "0/2:00"\ntz = "UTC"\nroom = "r"\nmessage = "Water the plants."\n')
    jobs.sync(priv / "jobs.toml", sd, ENV)

    def down(payload):
        raise OSError("connection refused")
    assert jobs.run("water", priv, state, units=sd, handoff=down) == 1
    rid = s.ledger.job_runs(job="water")[0]["id"]
    assert s.ledger.job_run_get(rid)["delivery"] == "undelivered: the daemon is not running (OSError)"

    async def go():
        w.begin(asyncio.get_running_loop())
        j.started = time.time()                                     # a daemon start
        await j.reattach()
        first = await settled(s.ledger, rid)
        while w.asked.get("r"):                                     # the told turn hands the room back
            await asyncio.sleep(0.01)
        turn = s.ledger.inbound_get(f"note-{rid}")["turn_id"]        # its reply posted, then a restart before the
        key = s.ledger.db.execute("SELECT turn_key FROM turns WHERE id = ?", (turn,)).fetchone()[0]    # end was ledgered
        s.ledger.delivery_plan(f"{key}:0", "r", "reply", "said", f"note-{rid}")
        s.ledger.delivery_set(f"{key}:0", state="sent", message_id="d1")
        s.ledger.job_run_set(rid, delivery="undelivered: waiting for the room's turn")
        j.started = time.time()                                     # another start
        await j.reattach()
        again = s.ledger.job_run_get(rid)
        assert jobs.run("water", priv, state, units=sd, handoff=lambda p: {"ok": True}) == 0     # fired after the start:
        mine = max(r["id"] for r in s.ledger.job_runs(job="water"))                               # its turn is in hand
        s.ledger.job_run_set(mine, delivery="undelivered: waiting for the room's turn")
        await j.reattach()
        assert not w.waiting.get("r") and "r" not in w.asked and len(s.chan.replies) == 1   # no turn queued, running or said
        return first, again
    first, again = asyncio.run(go())
    assert first["delivery"] == "delivered" and s.chan.replies[0][0].startswith("echo: [reminder water due] Water the plants.")
    assert (again["delivery"], again["message_ids"]) == ("delivered", "d1") and len(s.chan.replies) == 1


def test_a_note_and_a_workers_relay_one_restart_cut_are_each_told_once_and_the_workers_pass_leaves_the_note_alone(setup, tmp_path):
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", '[jobs.water]\nkind = "note"\nschedule = "0/2:00"\ntz = "UTC"\nroom = "r"\nmessage = "Water the plants."\n')
    jobs.sync(priv / "jobs.toml", sd, ENV)
    assert jobs.run("water", priv, state, units=sd, handoff=lambda p: {"ok": True}) == 0
    rid = s.ledger.job_runs(job="water")[0]["id"]
    s.ledger.job_run_set(rid, delivery=jobs.WAITING)               # told, its turn begun, then the restart
    s.ledger.inbound_add(f"note-{rid}", "r", "note", "yerk", 10)
    s.ledger.inbound_set(f"note-{rid}", state="running", attempts=1)
    cut(s, "both01")                                                 # a worker's relay the same restart left open

    async def go():
        w.begin(asyncio.get_running_loop())
        j.started = time.time()                                     # the start: the workers' pass, then the jobs', as yerkd runs them
        await w.reattach()
        assert s.ledger.inbound_get(f"note-{rid}")["state"] == "running"       # a note's row is not the workers' to redo
        await j.reattach()
        return await told(s.ledger, "both01"), await settled(s.ledger, rid)
    row, run = asyncio.run(go())
    assert [inb for _, inb in s.chan.replies] == [["relay-both01"], [f"note-{rid}"]]      # each told once, in its turn
    assert row["relay"] == "relayed" and run["delivery"] == "delivered"


def test_a_note_whose_hand_off_failed_after_the_start_is_told_by_that_start(setup, tmp_path):
    """Jobs.started is stamped in the daemon's __init__, before /control answers, so a note that fires in between fails
    its hand-off with a fire time after the start (a reboot fires Persistent timers as the daemon starts). No process
    has it in hand, so that start's reattach tells it; only a note this process told waits on its own turn."""
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", '[jobs.water]\nkind = "note"\nschedule = "0/2:00"\ntz = "UTC"\nroom = "r"\nmessage = "Water the plants."\n')
    jobs.sync(priv / "jobs.toml", sd, ENV)
    j.started = time.time() - 1                                     # the start, before /control answers

    def down(payload):
        raise OSError("connection refused")
    assert jobs.run("water", priv, state, units=sd, handoff=down) == 1
    rid = s.ledger.job_runs(job="water")[0]["id"]

    async def go():
        w.begin(asyncio.get_running_loop())
        await j.reattach()
        return await settled(s.ledger, rid)
    assert asyncio.run(go())["delivery"] == "delivered"
    assert s.chan.replies[0][0].startswith("echo: [reminder water due] Water the plants.")


# watches: a script job with deliver = "tell"
def watch(name, command, extra=""):
    return (f'[jobs.{name}]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ndeliver = "tell"\n{extra}'
            f"command = {json.dumps(command)}\n\n")


def watching(setup, tmp_path, table):
    """The note tests' manager with an ops room, the runner's ledger, the table synced, and every turn the jobs ask
    recorded as Workers.ask gets it (the room, the Inbound) before it is queued."""
    s, rec, ops = setup, Rec(), Rec()
    rooms, chans = {"r": s.room(), "ops": s.room("ops")}, {"r": rec, "ops": ops}
    j, w, sd, priv, state = manager(setup, tmp_path, rooms, chans, conf={"ops_room": "ops"})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    jobs.sync(write_jobs(priv / "jobs.toml", table), sd, ENV)
    asked, ask = [], w.ask
    w.ask = lambda room, msg: (asked.append((room, msg)), ask(room, msg))[1]
    restart = lambda: jobs.Jobs(priv, state, s.ledger, {"ops_room": "ops"}, rooms, chans,  # noqa: E731  (a new daemon's)
                                {n: {"model": "m", "timezone": "UTC"} for n in rooms}, {}, w, units=sd)
    return NS(j=j, w=w, sd=sd, priv=priv, state=state, rec=rec, ops=ops, asked=asked, restart=restart)


async def ran(v, *names, handoff=None, now=None):
    """Each job's run in turn through the daemon's /control on this loop (`handoff` in its place), its row's id."""
    loop = asyncio.get_running_loop()
    handoff = handoff or (lambda p: asyncio.run_coroutine_threadsafe(v.j.handle("", p["job"]), loop).result(30))
    out = {}
    for n in names:
        out[n] = await asyncio.to_thread(jobs.run, n, v.priv, v.state, v.sd, handoff, now)
    return out


def test_a_watch_that_finds_something_is_told_by_its_rooms_own_session_as_a_note_is_and_one_that_finds_nothing_costs_nothing(setup, tmp_path):
    """deliver = "tell": output is told to the room's own session in a harness turn of its own (as a due note is), cut at
    OUTPUT_MAX with the path of the whole output; no output asks no turn and posts nothing; a failure alerts the machine
    room and is no finding: the room is asked to see to it (tests/test_broken_job.py); nothing is posted as is."""
    s = setup
    v = watching(setup, tmp_path, watch("found", "echo a new message from the shop") +
                 watch("long", "python3 -c \"print('x' * 4100 + 'TAIL')\"") + watch("quiet", "true") +
                 watch("bad", "echo half a finding; exit 3"))

    async def go():
        v.w.begin(asyncio.get_running_loop())
        codes = await ran(v, "found", "long", "quiet")
        rows = {r["job"]: r for r in s.ledger.job_runs()}
        told = {n: await settled(s.ledger, rows[n]["id"]) for n in ("found", "long")}
        codes |= await ran(v, "bad")                                # once both are told, so what it asks is a turn of its own
        rows["bad"] = s.ledger.job_runs(job="bad")[0]
        while s.ledger.inbound_get(f"repair-{rows['bad']['id']}")["state"] != "answered":
            await asyncio.sleep(0.01)
        return codes, rows, told
    codes, rows, told = asyncio.run(go())
    assert codes == {"found": 0, "long": 0, "quiet": 0, "bad": 1}
    found, long = rows["found"], rows["long"]
    assert [(room, m.id, m.sender, m.alone) for room, m in v.asked] == [("r", f"watch-{found['id']}", jobs.HARNESS, True),
                                                                      ("r", f"watch-{long['id']}", jobs.HARNESS, True),
                                                                      ("r", f"repair-{rows['bad']['id']}", jobs.HARNESS, True)]
    under = W.under(v.w.conf.relay_reply)
    assert v.asked[0][1].text == W.WATCH_FOUND.format(name="found", at=W.clock(found["planned"]), held="",
                                                      output="a new message from the shop", under=under)
    assert "[watch found ran at " in v.asked[0][1].text and "the watch found:\na new message from the shop\n" in v.asked[0][1].text
    cut = v.asked[1][1].text
    assert "x" * jobs.OUTPUT_MAX in cut and "x" * (jobs.OUTPUT_MAX + 1) not in cut and "TAIL" not in cut
    assert f"\n[cut at 4,000 characters; the whole output is in {long['folder']}/stdout]\n" in cut
    assert (Path(long["folder"]) / "stdout").read_text().strip().endswith("TAIL")       # the whole of it stays there
    for n in ("found", "long"):
        assert (told[n]["exit"], told[n]["result"], told[n]["delivery"]) == ("exited 0", "output", "delivered")
        assert told[n]["message_ids"] and told[n]["told"] >= told[n]["fired"]
    assert [inbound for _, inbound in s.chan.replies] == [[f"watch-{found['id']}"], [f"watch-{long['id']}"], [f"repair-{rows['bad']['id']}"]]
    assert s.chan.replies[0][0].startswith("echo: [watch found ran at ")
    assert (rows["quiet"]["result"], rows["quiet"]["delivery"], rows["quiet"]["told"]) == ("nothing", "silent (no output)", None)
    assert (rows["bad"]["result"], rows["bad"]["delivery"], rows["bad"]["told"]) == ("exit 3", "alert", None)
    assert v.ops.notified == [("ops", f"{W.NOT_DONE} job bad failed: it ended with an error")]
    assert v.rec.sent == v.ops.sent == v.rec.notified == []                                 # nothing posted as is


def test_a_watchs_finding_a_restart_kept_from_its_room_is_told_once_at_the_next_start_and_never_again(setup, tmp_path):
    """Three ways a restart comes between a finding and its turn: no daemon took the run (its result is had at the next
    start, as at its end); the room was asked and the restart cut the turn (asked again, unless its reply was in the room
    already); and one that ended after the start and was told by this process is in hand, never asked twice."""
    s = setup
    v = watching(setup, tmp_path, watch("missed", "echo found while you were out") + watch("cut", "echo found before the cut")
                 + watch("racing", "echo found as the daemon started"))

    def down(payload):
        raise OSError("connection refused")

    async def go():
        v.w.begin(asyncio.get_running_loop())
        await ran(v, "missed", handoff=down)
        await ran(v, "cut", handoff=lambda p: {"ok": True})                  # taken, its turn asked, then the restart
        m, c = (s.ledger.job_runs(job=n)[0]["id"] for n in ("missed", "cut"))
        assert s.ledger.job_run_get(m)["delivery"] == "undelivered: the daemon is not running (OSError)"
        s.ledger.job_run_set(c, delivery=jobs.WAITING, told=time.time())
        v.j = j2 = v.restart()                                                  # the next start
        await j2.reattach()
        first = [await settled(s.ledger, m), await settled(s.ledger, c)]
        await ran(v, "racing", now=j2.started - 30)                            # fired before the start, ended after it
        r = s.ledger.job_runs(job="racing")[0]["id"]
        await j2.reattach()                                                     # this start's reattach, late
        first.append(await settled(s.ledger, r))
        while v.w.asked.get("r") or v.w.waiting.get("r"):
            await asyncio.sleep(0.01)
        await v.restart().reattach()                                            # a second start
        await asyncio.sleep(0.2)
        turn = s.ledger.inbound_get(f"watch-{m}")["turn_id"]                     # its reply posted, then a restart before
        key = s.ledger.db.execute("SELECT turn_key FROM turns WHERE id = ?", (turn,)).fetchone()[0]    # its end was ledgered
        s.ledger.delivery_plan(f"{key}:0", "r", "reply", "said", f"watch-{m}")
        s.ledger.delivery_set(f"{key}:0", state="sent", message_id="d1")
        s.ledger.job_run_set(m, delivery=jobs.WAITING)
        await v.restart().reattach()
        await asyncio.sleep(0.2)
        first.append(s.ledger.job_run_get(m))
        return first, (m, c, r)
    first, ids = asyncio.run(go())
    assert [r["delivery"] for r in first] == ["delivered"] * 4 and first[3]["message_ids"] == "d1"
    assert sorted(m.id for _, m in v.asked) == sorted(f"watch-{i}" for i in ids)            # each asked once, and no more
    assert sorted(i for _, inbound in s.chan.replies for i in inbound) == sorted(f"watch-{i}" for i in ids)     # two waited, so one turn
    assert v.rec.sent == v.ops.notified == []


def test_a_watch_wakes_its_room_wakes_times_an_hour_and_tells_the_rest_together_as_one_turn_each_in_its_own_words(setup, tmp_path):
    """wakes = 2 and seven findings in an hour: two turns, the five past the bound held in their runs' folders, then one
    turn once the hour allows that carries each of the five in its own words, the oldest first under the time its run
    started; none told twice, none lost, and the same turn is read back from the ledger for a start that tells it again.
    The count is the ledger's told runs: a script that clears any file of its job's runs still wakes the room twice."""
    s = setup
    v = watching(setup, tmp_path, watch("w", "rm -f ../*/told; echo finding $(date +%s%N)", "wakes = 2\n"))
    t0 = time.time() - 600

    async def go():
        loop = asyncio.get_running_loop()
        v.w.begin(loop)
        for i in range(7):
            await ran(v, "w", now=t0 + i)                       # a folder of its own each, by its fire time
        rows = s.ledger.job_runs(job="w")[::-1]
        told = [await settled(s.ledger, r["id"]) for r in rows[:2]]
        held = [s.ledger.job_run_get(r["id"]) for r in rows[2:]]
        due = v.j.releases["w"].when() - loop.time()            # the release waits on the hour
        v.j.release("w")                                        # too soon: still held
        early = [s.ledger.job_run_get(r["id"])["delivery"] for r in rows[2:]]
        for r in told:                                          # the hour passes
            s.ledger.job_run_set(r["id"], told=r["told"] - jobs.HOUR - 1)
        v.j.release("w")
        last = await settled(s.ledger, rows[-1]["id"])
        v.j.release("w")
        await v.restart().reattach()                            # nor at a start
        await asyncio.sleep(0.2)
        return rows, told, held, due, early, last
    rows, told, held, due, early, last = asyncio.run(go())
    outs = [(Path(r["folder"]) / "stdout").read_text().strip() for r in rows]
    assert len(set(outs)) == 7 and all(o.startswith("finding ") for o in outs)
    assert [t["delivery"] for t in told] == ["delivered"] * 2 and [h["delivery"] for h in held] == [jobs.HELD] * 5
    assert all(h["told"] is None for h in held) and early == [jobs.HELD] * 5 and jobs.HOUR - 700 < due <= jobs.HOUR + 1
    assert [m.id for _, m in v.asked] == [f"watch-{rows[0]['id']}", f"watch-{rows[1]['id']}", f"watch-{rows[6]['id']}"]
    text = v.asked[2][1].text
    each = [f"[{W.clock(float(r['planned']))}]\n{o}" for r, o in zip(rows[2:], outs[2:])]
    assert ("] 5 findings held back in the last hour are below, each under the time its run started, the oldest first. the watch found:\n"
            + "\n\n".join(each) + "\n[tell the room what it found") in text          # each in its own words, the oldest first
    assert not any(o in text for o in outs[:2]) and all(text.count(o) == 1 for o in outs[2:])    # those told before: not again
    after = {r["id"]: s.ledger.job_run_get(r["id"]) for r in rows}
    assert v.restart().told_text(after[rows[6]["id"]]) == text  # a turn that waited at a stop is told again with the same words
    assert (last["delivery"], last["note"]) == ("delivered", jobs.HELD_BACK)
    assert [after[r["id"]]["delivery"] for r in rows[2:6]] == [f"held: told with run {rows[6]['id']}"] * 4
    assert [after[r["id"]]["told"] is None for r in rows[2:6]] == [True] * 4
    assert len(s.chan.replies) == 3 and v.rec.sent == v.ops.notified == []


def test_a_finding_that_comes_while_others_are_held_joins_their_turn_even_if_the_hour_has_opened(setup, tmp_path):
    """Past its wakes a finding waits; one found while it waits joins it, even when the hour has opened and no release ran yet,
    so one turn tells both, the older first, and none jumps the queue."""
    s = setup
    v = watching(setup, tmp_path, watch("w", "echo finding $(date +%s%N)", "wakes = 1\n"))
    t0 = time.time() - 600

    async def go():
        v.w.begin(asyncio.get_running_loop())
        await ran(v, "w", now=t0)                                         # told
        one = await settled(s.ledger, s.ledger.job_runs(job="w")[0]["id"])
        await ran(v, "w", now=t0 + 1)                                     # past the bound: held
        s.ledger.job_run_set(one["id"], told=one["told"] - jobs.HOUR - 1)  # the hour opens
        await ran(v, "w", now=t0 + 2)                                     # found while one waits
        rows = s.ledger.job_runs(job="w")[::-1]
        await settled(s.ledger, rows[2]["id"])
        return rows
    rows = asyncio.run(go())
    assert [m.id for _, m in v.asked] == [f"watch-{rows[0]['id']}", f"watch-{rows[2]['id']}"]
    text, outs = v.asked[1][1].text, [(Path(r["folder"]) / "stdout").read_text().strip() for r in rows]
    assert "2 findings held back" in text and outs[0] not in text and 0 < text.index(outs[1]) < text.index(outs[2])
    assert s.ledger.job_run_get(rows[1]["id"])["delivery"] == f"held: told with run {rows[2]['id']}"


def test_findings_held_when_a_daemon_stopped_are_told_by_the_next_start_once_the_hour_allows(setup, tmp_path):
    s = setup
    v = watching(setup, tmp_path, watch("w", "echo finding $(date +%s%N)", "wakes = 1\n"))
    t0 = time.time() - 600

    async def go():
        v.w.begin(asyncio.get_running_loop())
        await ran(v, "w", now=t0)
        one = await settled(s.ledger, s.ledger.job_runs(job="w")[0]["id"])
        await ran(v, "w", now=t0 + 1)                                     # held by the daemon that then stops
        two = s.ledger.job_runs(job="w")[0]["id"]
        assert s.ledger.job_run_get(two)["delivery"] == jobs.HELD
        s.ledger.job_run_set(one["id"], told=one["told"] - jobs.HOUR - 1)
        await v.restart().reattach()                                      # the next start's own release, no run of it needed
        return await settled(s.ledger, two)
    row = asyncio.run(go())
    assert (row["delivery"], row["note"]) == ("delivered", jobs.HELD_BACK)
    out = (Path(row["folder"]) / "stdout").read_text().strip()
    assert f"] 1 finding held back in the last hour is below. the watch found:\n{out}\n" in v.asked[-1][1].text


def test_held_findings_past_what_one_turn_holds_are_told_oldest_first_and_the_rest_at_the_hours_next_turns(setup, tmp_path, monkeypatch):
    """wakes = 1 and five findings held, a turn that holds two: the oldest two are told together and the turn says three
    more wait; they stay held, a release set for when the hour allows, and each later turn tells the next oldest, so every
    finding reaches the room once, in its own words, in the order it was found."""
    s = setup
    v = watching(setup, tmp_path, watch("w", "echo finding $(date +%s%N)", "wakes = 1\n"))
    t0 = time.time() - 600

    async def go():
        loop = asyncio.get_running_loop()
        v.w.begin(loop)
        await ran(v, "w", now=t0)                               # told: the hour's one turn
        first = await settled(s.ledger, s.ledger.job_runs(job="w")[0]["id"])
        for i in range(1, 6):
            await ran(v, "w", now=t0 + i)                       # held
        rows = s.ledger.job_runs(job="w")[::-1]
        monkeypatch.setattr(jobs, "TOGETHER_MOST", 2 * (len(jobs.each(rows[1])) + 2))    # what one turn holds: two of them
        seen, last = [], first
        for newest in (2, 4, 5):                                # the run each turn is told as: the newest of those in it
            s.ledger.job_run_set(last["id"], told=last["told"] - jobs.HOUR - 1)          # the hour allows one turn more
            v.j.release("w")
            last = await settled(s.ledger, rows[newest]["id"])
            waits = jobs.HOUR - 60 < v.j.releases["w"].when() - loop.time() <= jobs.HOUR + 1 if newest < 5 else "w" not in v.j.releases
            seen.append(([s.ledger.job_run_get(r["id"])["delivery"] for r in rows[1:]], waits))
        return rows, seen
    rows, seen = asyncio.run(go())
    outs = [(Path(r["folder"]) / "stdout").read_text().strip() for r in rows]
    with_run = lambda n: f"held: told with run {rows[n]['id']}"  # noqa: E731
    assert [d for d, _ in seen] == [[with_run(2), "delivered", jobs.HELD, jobs.HELD, jobs.HELD],
                                    [with_run(2), "delivered", with_run(4), "delivered", jobs.HELD],
                                    [with_run(2), "delivered", with_run(4), "delivered", "delivered"]]
    assert [w for _, w in seen] == [True] * 3                   # the rest kept, and a release set for when the hour allows again
    texts = [m.text for _, m in v.asked]
    assert [m.id for _, m in v.asked] == [f"watch-{rows[n]['id']}" for n in (0, 2, 4, 5)]
    assert ("] 2 findings held back in the last hour are below, each under the time its run started, the oldest first; the rest (3) is told "
            "when the hour allows again. the watch found:\n") in texts[1] and "; the rest (1) is told when the hour allows again. " in texts[2]
    assert "] 1 finding held back in the last hour is below. the watch found:\n" + outs[5] + "\n" in texts[3]
    assert [[o in t for o in outs] for t in texts[1:]] == [[False, True, True, False, False, False], [False, False, False, True, True, False],
                                                           [False, False, False, False, False, True]]       # each once, none lost
    assert all(t.index(outs[a]) < t.index(outs[a + 1]) for t, a in ((texts[1], 1), (texts[2], 3)))            # the oldest first
    assert len(s.chan.replies) == 4 and v.rec.sent == v.ops.notified == []


def test_a_held_finding_whose_run_folder_is_not_read_is_said_so_in_its_place_and_the_others_are_told(setup, tmp_path):
    """Two findings held and the older one's output gone from its run's folder: the turn says in its place that what it
    printed could not be read and where it was kept, and the other is told in its own words, so one folder holds up none."""
    s = setup
    v = watching(setup, tmp_path, watch("w", "echo finding $(date +%s%N)", "wakes = 1\n"))
    t0 = time.time() - 600

    async def go():
        v.w.begin(asyncio.get_running_loop())
        await ran(v, "w", now=t0)
        one = await settled(s.ledger, s.ledger.job_runs(job="w")[0]["id"])
        await ran(v, "w", now=t0 + 1)
        await ran(v, "w", now=t0 + 2)
        rows = s.ledger.job_runs(job="w")[::-1]
        gone = (Path(rows[1]["folder"]) / "stdout").read_text().strip()
        (Path(rows[1]["folder"]) / "stdout").unlink()
        s.ledger.job_run_set(one["id"], told=one["told"] - jobs.HOUR - 1)
        v.j.release("w")
        return rows, gone, await settled(s.ledger, rows[2]["id"])
    rows, gone, last = asyncio.run(go())
    text, kept = v.asked[-1][1].text, (Path(rows[2]["folder"]) / "stdout").read_text().strip()
    assert last["delivery"] == "delivered" and "2 findings held back" in text and gone not in text
    assert f"[what it printed could not be read; it was kept in {rows[1]['folder']}]\n\n[{W.clock(float(rows[2]['planned']))}]\n{kept}\n" in text


def test_held_findings_made_for_other_people_are_never_told_in_one_turn_with_the_rest(setup, tmp_path):
    """Two findings held in one taking, the older made for people the room does not answer now: it goes as a turn of its
    own, the line that it is kept for the owner and no word of it; the newer waits for the hour's next turn and is told
    alone, in its own words, so no turn carries what was set for others."""
    s = setup
    v = watching(setup, tmp_path, watch("w", "echo finding $(date +%s%N)", "wakes = 1\n"))
    t0 = time.time() - 600

    async def go():
        v.w.begin(asyncio.get_running_loop())
        await ran(v, "w", now=t0)
        one = await settled(s.ledger, s.ledger.job_runs(job="w")[0]["id"])
        await ran(v, "w", now=t0 + 1)
        await ran(v, "w", now=t0 + 2)
        rows = s.ledger.job_runs(job="w")[::-1]
        s.ledger.db.execute("UPDATE job_runs SET made = ? WHERE id = ?", ("people:placeholder", rows[1]["id"]))
        s.ledger.job_run_set(one["id"], told=one["told"] - jobs.HOUR - 1)
        v.j.release("w")
        await asyncio.sleep(0.3)
        mid = [s.ledger.job_run_get(r["id"]) for r in rows[1:]]
        s.ledger.job_run_set(mid[0]["id"], told=mid[0]["told"] - jobs.HOUR - 1)
        v.j.release("w")
        return rows, mid, await settled(s.ledger, rows[2]["id"])
    rows, mid, last = asyncio.run(go())
    outs = [(Path(r["folder"]) / "stdout").read_text().strip() for r in rows]
    assert [m["delivery"] for m in mid] == [W.JOB_HELD, jobs.HELD] and last["delivery"] == "delivered"
    assert [m.id for _, m in v.asked] == [f"watch-{r['id']}" for r in rows]
    assert v.asked[1][1].text == W.FOUND_HELD and not any(outs[1] in m.text for _, m in v.asked)
    assert "] 1 finding held back in the last hour is below. the watch found:\n" + outs[2] + "\n" in v.asked[2][1].text


def test_held_findings_kept_for_the_owner_go_as_one_line_for_all_of_them_whatever_their_size(setup, tmp_path, monkeypatch):
    """Three findings held, each made for people the room does not answer now, and a turn that would hold one: no word of
    them is told, so one turn says they are kept for the owner and none is left held to say it again an hour later."""
    s = setup
    v = watching(setup, tmp_path, watch("w", "echo finding $(date +%s%N)", "wakes = 1\n"))
    t0 = time.time() - 600

    async def go():
        v.w.begin(asyncio.get_running_loop())
        await ran(v, "w", now=t0)
        one = await settled(s.ledger, s.ledger.job_runs(job="w")[0]["id"])
        for i in range(1, 4):
            await ran(v, "w", now=t0 + i)
        rows = s.ledger.job_runs(job="w")[::-1]
        s.ledger.db.execute("UPDATE job_runs SET made = ? WHERE job = ? AND id > ?", ("people:placeholder", "w", one["id"]))
        monkeypatch.setattr(jobs, "TOGETHER_MOST", 1)
        s.ledger.job_run_set(one["id"], told=one["told"] - jobs.HOUR - 1)
        v.j.release("w")
        await asyncio.sleep(0.3)
        return rows, [s.ledger.job_run_get(r["id"])["delivery"] for r in rows[1:]]
    rows, after = asyncio.run(go())
    assert after == [f"held: told with run {rows[3]['id']}"] * 2 + [W.JOB_HELD] and "w" not in v.j.releases
    assert [(m.id, m.text) for _, m in v.asked[1:]] == [(f"watch-{rows[3]['id']}", W.FOUND_HELD)]


def test_a_watch_that_timed_out_while_no_daemon_was_up_alerts_as_timed_out_and_is_no_finding(setup, tmp_path):
    s = setup
    v = watching(setup, tmp_path, watch("t", "echo half a finding"))

    def down(payload):
        raise OSError("connection refused")

    async def go():
        v.w.begin(asyncio.get_running_loop())
        await ran(v, "t", handoff=down)
        rid = s.ledger.job_runs(job="t")[0]["id"]
        s.ledger.job_run_set(rid, exit="timed out")                        # the runner's own words when its cap ran out
        await v.restart().reattach()
    asyncio.run(go())
    rid = s.ledger.job_runs(job="t")[0]["id"]
    assert [(room, m.id) for room, m in v.asked] == [("r", f"repair-{rid}")]    # no finding: its room is asked to see to it, once
    assert len(v.ops.notified) == 1 and "timed out" in v.ops.notified[0][1]


def test_a_watchs_huge_output_is_read_in_a_slice_and_told_cut(setup, tmp_path, monkeypatch):
    """A script that prints without end: the told turn reads a bounded slice of its stdout, never the whole file."""
    s = setup
    v = watching(setup, tmp_path, watch("big", "python3 -c \"print('y' * 9_000_000)\""))
    reads, whole = [], []
    real, said = jobs.Path.read_text, jobs.jobrun.said
    monkeypatch.setattr(jobs.Path, "read_text", lambda self, *a, **k: reads.append(str(self)) or real(self, *a, **k))
    monkeypatch.setattr(jobs.jobrun, "said", lambda folder: whole.append(str(folder)) or said(folder))

    async def go():
        v.w.begin(asyncio.get_running_loop())
        await ran(v, "big")
        return await settled(s.ledger, s.ledger.job_runs(job="big")[0]["id"])
    row = asyncio.run(go())
    assert row["delivery"] == "delivered" and f"[cut at 4,000 characters; the whole output is in {row['folder']}/stdout]" in v.asked[0][1].text
    assert len(v.asked[0][1].text) < 6_000 and whole == [row["folder"]] and f"{row['folder']}/stdout" not in reads     # the runner's own read, not the daemon's


@pytest.mark.parametrize("wakes", [0, 61, "x", 2.5, True])
def test_a_watchs_wakes_is_a_whole_number_from_1_to_60_and_only_a_watch_takes_one(wakes):
    raw = {"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "true", "deliver": "tell"}
    assert (make_job("w", raw).wakes, make_job("w", {**raw, "wakes": 60}).wakes, make_job("w", {**raw, "wakes": 1}).wakes) == (6, 60, 1)
    with pytest.raises(JobError, match="whole number of turns in an hour, 1 to 60"):
        make_job("w", {**raw, "wakes": wakes})
    with pytest.raises(JobError, match='`wakes` is for a script job with deliver = "tell"'):
        make_job("w", {**raw, "deliver": "announce", "wakes": 2})
    assert "1 to 60 (default 6)" in jobs.KEYS["wakes"] and '"tell", script jobs only' in jobs.KEYS["deliver"]


def test_a_watch_keeps_its_own_0700_state_folder_across_runs_and_no_other_job_shares_it(setup, tmp_path):
    """YERK_WATCH_STATE: <state>/jobs/<name>/watch, made by the runner at 0700, the same folder every run of the job (the
    script primes and marks what it has seen there itself), another watch's its own, and a script that tells nothing none."""
    s = setup
    seen = 'echo seen >> "${YERK_WATCH_STATE:?}/seen"; wc -l < "$YERK_WATCH_STATE/seen"; echo "$YERK_WATCH_STATE"'
    v = watching(setup, tmp_path, watch("a", seen) + watch("b", seen) +
                 '[jobs.plain]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ndeliver = "silent"\n'
                 'command = "echo ${YERK_WATCH_STATE-none}"\n')
    t0, took = time.time() - 60, lambda p: {"ok": True}           # the runs alone: no daemon tells them here  # noqa: E731
    assert asyncio.run(ran(v, "a", "b", "plain", handoff=took, now=t0)) == {"a": 0, "b": 0, "plain": 0}
    assert asyncio.run(ran(v, "a", handoff=took, now=t0 + 1)) == {"a": 0}
    out = {r["id"]: (Path(r["folder"]) / "stdout").read_text().split() for r in s.ledger.job_runs()}
    a1, a2 = (out[r["id"]] for r in s.ledger.job_runs(job="a")[::-1])
    (b1,), (plain,) = ([out[r["id"]] for r in s.ledger.job_runs(job=n)] for n in ("b", "plain"))
    folder = v.state / "jobs" / "a" / "watch"
    assert (a1, a2, b1) == (["1", str(folder)], ["2", str(folder)], ["1", str(v.state / "jobs" / "b" / "watch")])
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700 and (folder / "seen").read_text() == "seen\nseen\n"
    assert plain == ["none"] and not (v.state / "jobs" / "plain" / "watch").exists()


# the schedule tool
def test_the_schedule_tool_round_trips_through_the_file(setup, tmp_path):
    s = setup
    rec = Rec()
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room(), "q": s.room("q")}, {"r": rec, "q": rec},
                                    room_confs={"r": {"timezone": "Asia/Tokyo"}, "q": {}},
                                    daemon_conf={"memory": {"timezone": "America/Toronto"}})
    path = priv / "jobs.toml"
    write_jobs(path, "# the owner's comment stays\n")
    add = lambda **k: asyncio.run(j.handle("r", {"action": "add", **k}))  # noqa: E731
    out = add(name="remind", when="2099-01-02 09:00", what="echo hi", kind="script")
    assert out["ok"] and out["tz"] == "Asia/Tokyo" and out["room"] == "r" and out["unit"] == "yerk-job-remind.timer"
    assert out["schedule"] == "one-shot Fri 2099-01-02 09:00:00 JST" and out["diff"][0].startswith("+ remind (new)")
    loaded = jobs.load(path)[0]["remind"]
    assert loaded.at_epoch == epoch(2099, 1, 2, 9, 0, tz=TOK) and loaded.payload == "echo hi" and loaded.kind == "script"
    assert path.read_text().startswith("# the owner's comment stays\n\n[jobs.remind]\nkind = \"script\"\nat = \"2099-01-02 09:00\"\n"
                                       "tz = \"Asia/Tokyo\"\nroom = \"r\"\ncommand = \"echo hi\"\n")
    # the room's zone, the daemon's zone, an explicit zone; never UTC by accident
    assert add(name="weekdays", when="Mon..Fri 09:00", what="the brief", room="q")["tz"] == "America/Toronto"
    assert add(name="paris", when="0/2:00", what="the brief", tz="Europe/Paris", deliver="silent", cap_minutes=3)["tz"] == "Europe/Paris"
    j.daemon_conf = {}
    assert "give `tz`" in add(name="nozone", when="*-*-* 09:00", what="x", room="q")["error"]
    assert "nozone" not in path.read_text()
    paris = jobs.load(path)[0]["paris"]
    assert (paris.when, paris.spec, paris.deliver, paris.cap, paris.kind) == ("calendar", "0/2:00", "silent", 3.0, "agent")
    # list reads the timers back; a repeated name and a bad `when` leave the file as it was
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    assert "already in the file" in add(name="remind", when="2099-05-05 10:00", what="x", kind="script")["error"]
    assert add(name="odd", when="0 9 * * 1-5", what="x")["error"] == ('`schedule` takes a systemd calendar line now, not cron: '
                                                                    'replace schedule = "0 9 * * 1-5" with schedule = "Mon..Fri *-*-* 9:0:00"')
    assert "not a time zone" in add(name="odd", when="*-*-* 09:00", what="x", tz="Mars/Olympus")["error"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    listed = asyncio.run(j.handle("r", {"action": "list"}))
    assert [x["name"] for x in listed["jobs"]] == ["remind", "weekdays", "paris"] and all(x["scheduled"] for x in listed["jobs"])
    assert listed["lines"][0].startswith("remind: next ") and "JST" in listed["lines"][0]
    # remove: the block goes, the rest of the file byte for byte
    kept = path.read_text()
    out = asyncio.run(j.handle("r", {"action": "remove", "name": "weekdays"}))
    assert out["ok"] and "- weekdays (removed" in out["diff"][0] and sd.ours() == ["paris", "remind"]
    assert path.read_text() == kept.replace(kept[kept.index("\n[jobs.weekdays]"):kept.index("\n[jobs.paris]")], "")
    assert not asyncio.run(j.handle("r", {"action": "remove", "name": "weekdays"}))["ok"]
    # the same three actions from the command line, on the same file and timers
    monkey = pytest.MonkeyPatch()
    monkey.setattr(jobs, "Systemd", lambda: sd)
    monkey.setattr(cli, "rooms", lambda p: {"r": {"timezone": "Asia/Tokyo"}})
    try:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["schedule", "add", "cli-job", "--when", "*:0/45", "--what", "echo cli", "--kind", "script",
                           "--room", "r", "--private", str(priv), "--state", str(state)])
            rc2 = cli.main(["schedule", "list", "--private", str(priv), "--state", str(state)])
            rc3 = cli.main(["jobs", "sync", "--private", str(priv), "--state", str(state)])
            rc4 = cli.main(["schedule", "remove", "cli-job", "--private", str(priv), "--state", str(state)])
    finally:
        monkey.undo()
    text = buf.getvalue()
    assert (rc, rc2, rc3, rc4) == (0, 0, 0, 0)
    assert text.startswith("cli-job: calendar `*:0/45` Asia/Tokyo, script job, room r, deliver announce; next ") and "cli-job: next" in text
    assert "= 3 unchanged: remind, paris, cli-job" in text and "cli-job: removed" in text and "cli-job" not in path.read_text()


def test_the_schedule_tool_and_the_command_line_book_a_watch_and_refuse_tell_where_nothing_would_hear_it(setup, tmp_path, monkeypatch):
    """`deliver = "tell"` and `wakes` through the tool and `yerk schedule add`, the list saying a script that tells; a note
    or an agent job with deliver = "tell", wakes off a watch, and a hand-edited watch whose room is not in rooms.toml are
    refused with why, nothing written or scheduled."""
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()})
    path = priv / "jobs.toml"
    add = lambda **req: asyncio.run(j.handle("r", {"action": "add", "when": "*:0/15", "tz": "UTC", **req}))  # noqa: E731
    out = add(name="shop", kind="script", what="echo new", deliver="tell", wakes=3)
    assert out["ok"] and (out["kind"], out["deliver"], out["wakes"]) == ("script", "tell", 3)
    assert 'deliver = "tell"\nwakes = 3\n' in path.read_text() and jobs.load(path)[0]["shop"].wakes == 3
    listed = asyncio.run(j.handle("r", {"action": "list"}))
    assert "room r, script that tells the room, at most 3 turns an hour" in listed["lines"][0] and listed["jobs"][0]["wakes"] == 3
    kept = path.read_text()
    for req, why in ((dict(kind="note", what="x", deliver="tell"), "a note is told to its room already"),
                     (dict(kind="agent", what="x", deliver="tell"), "an agent job's last message is told by its room already"),
                     (dict(kind="script", what="x", wakes=2), '`wakes` is for a script job with deliver = "tell"'),
                     (dict(kind="script", what="x", deliver="tell", wakes=61), "1 to 60")):
        got = add(name="no", **req)
        assert not got["ok"] and why in got["error"] and '`deliver = "tell"` is for a script job (a watch)' in got["error"] \
            if "deliver" in req and req["kind"] != "script" else why in got["error"], (req, got)
    assert path.read_text() == kept and sd.ours() == ["shop"]
    monkeypatch.setattr(jobs, "Systemd", lambda: sd)
    monkeypatch.setattr(cli, "rooms", lambda p: {"r": {"timezone": "UTC"}})
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cli.main(["schedule", "add", "inbox", "--when", "*:0/10", "--what", "echo mail", "--kind", "script", "--deliver",
                       "tell", "--wakes", "2", "--room", "r", "--private", str(priv), "--state", str(state)])
        rc2 = cli.main(["jobs", "list", "--private", str(priv), "--state", str(state)])
    assert (rc, rc2) == (0, 0) and buf.getvalue().startswith("inbox: calendar `*:0/10` UTC, script job, room r, deliver tell, wakes 2; next ")
    assert "inbox: next " in buf.getvalue() and "script that tells the room, at most 2 turns an hour" in buf.getvalue()
    (priv / "rooms.toml").write_text('[rooms.r]\nmodel = "m"\n')                      # by hand: a watch for a room not there
    path.write_text(path.read_text() + '\n[jobs.lost]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "gone"\n'
                    'deliver = "tell"\ncommand = "echo x"\n')
    p = jobs.plan(path, sd, jobs.env_for(priv, state))
    assert p.errors == {"lost": "room 'gone' is not in rooms.toml, so the watch (deliver = \"tell\") has no room to tell"}
    assert "lost" not in p.added and {"shop", "inbox"} <= set(p.unchanged)


def test_a_room_with_people_keeps_its_own_notes_and_every_other_job_stays_the_owners(tmp_path):
    """Seen live: a person's room could not set the reminder they asked for, since every job ran as the owner. A
    room that is not the owner's now adds, lists and removes its own notes, and no answer names another job; an agent
    or script job, or a note for another room, gets the line that says what it can do instead; the owner's
    rooms and `yerk schedule` keep every form."""
    from test_room_scope import install
    y, mom = install(tmp_path, family=True), "family-room"
    y.jobs.units = sd = FakeSystemd(tmp_path / "units")
    path = y.jobs.path

    def ask(caller, **req):
        return asyncio.run(y.tool_schedule(caller, req))
    note = {"action": "add", "name": "trip-deals", "kind": "note", "when": "2099-01-03 10:00",
            "what": "Tell them what was signed on the example trip, and whether any of it ties to the example fund."}
    out = ask(mom, **note)
    assert out["ok"] and (out["kind"], out["room"], out["tz"]) == ("note", mom, "UTC") and "diff" not in out
    assert jobs.load(path)[0]["trip-deals"].room == mom and sd.read("yerk-job-trip-deals.timer")
    for req in ({**note, "name": "x", "kind": "agent"}, {**note, "name": "x", "kind": "script", "what": "echo hi"},
                {**note, "name": "x", "room": "example-room"}, {"action": "sync"}):
        assert ask(mom, **req) == {"ok": False, "line": W.JOBS_OWNER_ONLY}, req
    assert "[jobs.x]" not in path.read_text()
    assert W.JOBS_OWNER_ONLY.splitlines()[0] == "not scheduled: only this room's notes"        # state first, what it can do
    monkey = pytest.MonkeyPatch()
    monkey.setattr(jobs, "Systemd", lambda: sd)
    try:
        with redirect_stdout(io.StringIO()):
            rc = cli.main(["schedule", "add", "nightly", "--kind", "agent", "--when", "0/2:00", "--what", "look",
                           "--room", mom, "--private", str(path.parent), "--state", str(tmp_path / "state")])
    finally:
        monkey.undo()
    assert rc == 0 and jobs.load(path)[0]["nightly"].kind == "agent"                # `yerk schedule`: every kind, any room
    listed = ask(mom, action="list")                    # its notes alone: no job of the owner's, not even one for this room
    assert [x["name"] for x in listed["jobs"]] == ["trip-deals"] and listed["errors"] == {}
    assert not [x for x in listed["lines"] if "example" in x or "nightly" in x]
    assert ask(mom, action="remove", name="nightly") == {"ok": False, "error": "no note 'nightly' in this room; its notes: trip-deals"}
    assert ask(mom, action="remove", name="Trip-Deals ") == {"ok": True, "name": "trip-deals", "removed": True}
    assert "trip-deals" not in path.read_text() and "nightly" in path.read_text() and not sd.read("yerk-job-trip-deals.timer")
    assert {"example-heartbeat", "nightly"} <= {x["name"] for x in ask("example-room", action="list")["jobs"]}   # the owner's: all


def test_a_room_that_is_not_the_owners_keeps_room_notes_at_most_and_adds_one_per_room_note_minutes(tmp_path):
    """Cold read C7 (2026-10-21): a person's room could hold any number of notes and add one every 30 seconds, each a
    model turn on the owner's account and a post in her channel. [jobs] room_notes (20) and room_note_minutes (5) cap
    it; the refusal says the cap and when the next one fits; a refused add does not count; the owner's rooms have none."""
    from test_room_scope import install
    y, mom = install(tmp_path, family=True), "family-room"
    y.jobs.units = FakeSystemd(tmp_path / "units")
    y.jobs.conf.update(room_note_burst=1)                                            # one per window, as it was

    def ask(caller, name, when="2099-01-03 10:00"):
        return asyncio.run(y.tool_schedule(caller, {"action": "add", "kind": "note", "name": name, "when": when,
                                                    "what": "Remind them to call the clinic."}))
    assert not ask(mom, "bad", when="0 9 * * *")["ok"] and ask(mom, "one")["ok"]          # the refused add did not count
    wait = ask(mom, "two")
    assert wait == {"ok": False, "line": W.NOTES_WAIT.format(what="one note", every="5", wait="5 min")}
    assert wait["line"].splitlines() == ["not scheduled: one note per 5 min here", "the next in 5 min"]
    y.jobs.conf.update(room_notes=2, room_note_minutes=0)
    assert ask(mom, "two")["ok"]
    full = ask(mom, "three")
    assert full == {"ok": False, "line": W.NOTES_FULL.format(most=2)} and "[jobs.three]" not in y.jobs.path.read_text()
    assert full["line"].splitlines()[0] == "not scheduled: this room keeps 2 notes at most"
    assert asyncio.run(y.tool_schedule(mom, {"action": "remove", "name": "one"}))["ok"] and ask(mom, "three")["ok"]
    y.jobs.conf.update(room_notes=1, room_note_minutes=5)
    assert all(ask("example-room", f"owner-{i}")["ok"] for i in range(3))            # the owner's rooms: no cap
    out = io.StringIO()
    with redirect_stdout(out):
        assert cli.main(["explain", "jobs", "--private", str(y.jobs.path.parent), "--state", str(tmp_path / "state")]) == 0
    said = out.getvalue()
    assert "keys of [jobs] in the private yerkd.toml:" in said and "  ops_room: " in said
    assert all(f"  {k}: " in said and f"(default {d})" in said for k, d in (("room_notes", 20), ("room_note_minutes", 5),
                                                                           ("room_note_burst", 3), ("note_chars", 600)))


def test_a_room_with_people_adds_a_reminder_its_check_and_a_watch_in_one_turn(tmp_path):
    """2026-10-21: one note per five minutes refused a person's second note twice (a booking reminder's "is it booked?"
    check), and the room promised it for the person's next turn. [jobs] room_note_burst (3) notes go in one room_note_minutes
    window; the fourth waits for the oldest to leave it, a refused add does not count, and the window still bounds a loop."""
    from test_room_scope import install
    y, mom = install(tmp_path, family=True), "family-room"
    y.jobs.units = FakeSystemd(tmp_path / "units")

    def ask(name):
        return asyncio.run(y.tool_schedule(mom, {"action": "add", "kind": "note", "name": name, "when": "2099-01-03 10:00",
                                                 "what": "Remind them to book the dinner."}))
    assert [ask(n)["ok"] for n in ("book", "booked-check", "weekly")] == [True, True, True]
    wait = ask("fourth")
    assert wait["line"].splitlines() == ["not scheduled: 3 notes per 5 min here", "the next in 5 min"]
    assert len(y.jobs.added[mom]) == 3                                                # the refusal did not count
    y.jobs.added[mom] = [y.jobs.added[mom][0] - 301] + y.jobs.added[mom][1:]          # the oldest leaves the window
    assert ask("fourth")["ok"] and not ask("fifth")["ok"]

    async def at_once(*adds):                                                         # one turn's calls in parallel
        return await asyncio.gather(*(y.tool_schedule(mom, {"action": "add", "kind": "note", "name": n, "when": w,
                                                            "what": "Remind them to book the dinner."}) for n, w in adds))
    y.jobs.added[mom] = []
    bad, good = asyncio.run(at_once(("bad", "0 9 * * *"), ("sixth", "2099-01-03 10:00")))
    assert not bad["ok"] and good["ok"] and len(y.jobs.added[mom]) == 1              # the refused add gives back its own place only


def test_a_notes_message_over_note_chars_is_refused_with_the_cap_and_never_cut(tmp_path):
    """Cold read A2: a note's text had no ceiling anywhere, and the tell cuts nothing. A note's message is at most
    [jobs] note_chars (600) characters in every room and from `yerk schedule`; a longer one is refused with the cap in
    the line and nothing is written."""
    from test_room_scope import install
    y, mom = install(tmp_path, family=True), "family-room"
    y.jobs.units = sd = FakeSystemd(tmp_path / "units")
    note = {"action": "add", "kind": "note", "when": "2099-01-03 10:00"}
    long = asyncio.run(y.tool_schedule(mom, {**note, "name": "long", "what": "x" * 601}))
    assert long == {"ok": False, "error": W.NOTE_LONG.format(most=600, n=601)}
    assert long["error"].splitlines() == ["not scheduled: a note is at most 600 characters", "this one is 601"]
    assert asyncio.run(y.tool_schedule("example-room", {**note, "name": "long", "what": "x" * 601})) == long
    assert "[jobs.long]" not in y.jobs.path.read_text()
    assert asyncio.run(y.tool_schedule(mom, {**note, "name": "fits", "what": "x" * 600}))["ok"]
    priv = y.jobs.path.parent
    (priv / "yerkd.toml").write_text((priv / "yerkd.toml").read_text() + "\n[jobs]\nnote_chars = 10\n")
    monkey, err = pytest.MonkeyPatch(), io.StringIO()
    monkey.setattr(jobs, "Systemd", lambda: sd)
    try:
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            rc = cli.main(["schedule", "add", "short", "--kind", "note", "--when", "2099-01-03 10:00", "--what", "x" * 11,
                           "--room", mom, "--private", str(priv), "--state", str(tmp_path / "state")])
    finally:
        monkey.undo()
    assert rc == 1 and "a note is at most 10 characters" in err.getvalue() and "[jobs.short]" not in y.jobs.path.read_text()


def test_the_schedule_tool_sets_a_note_by_default_in_a_room_that_is_not_the_owners(tmp_path, monkeypatch):
    """Cold read C3: the tool's `kind` defaulted to "agent", the one kind a person's room can never set, so her call
    with no kind was refused with a line that never says `kind "note"`. In a room that is not the owner's a missing
    kind is a note; the owner's rooms keep "agent"."""
    from test_room_scope import install

    from yerk_ai import mcp_server
    y, mom = install(tmp_path, family=True), "family-room"
    y.jobs.units = FakeSystemd(tmp_path / "units")
    server = mcp_server.build(y, y.port, y.hook)
    for room, kind in ((mom, "note"), ("example-room", "agent")):
        monkeypatch.setattr(mcp_server, "caller_room", lambda ctx, room=room: room)
        got = asyncio.run(server.call_tool("schedule", {"action": "add", "name": f"call-{kind}", "when": "2099-01-03 10:00",
                                                        "what": "Remind them to call the clinic."}))
        out = json.loads((got[0] if isinstance(got, tuple) else got)[0].text)
        assert out["ok"] and (out["kind"], out["room"]) == (kind, room), out


def test_the_schedule_tool_hands_a_watchs_wakes_through_the_server(tmp_path, monkeypatch):
    """A room's own call: the tool's `wakes` reaches the jobs file (the server's request once left it out)."""
    from test_room_scope import install

    from yerk_ai import mcp_server
    y = install(tmp_path, family=True)
    y.jobs.units = FakeSystemd(tmp_path / "units")
    server = mcp_server.build(y, y.port, y.hook)
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "example-room")
    got = asyncio.run(server.call_tool("schedule", {"action": "add", "name": "shop", "when": "*:0/15", "tz": "UTC", "kind": "script",
                                                    "what": "echo new", "deliver": "tell", "wakes": 3}))
    out = json.loads((got[0] if isinstance(got, tuple) else got)[0].text)
    assert out["ok"] and out["wakes"] == 3 and "wakes = 3" in y.jobs.path.read_text()


def test_a_script_job_runs_this_installs_yerk_on_this_installs_folders_and_never_an_account(tmp_path, monkeypatch):
    """A `yerk` line in a script job (the nightly `yerk curate --rules`): the unit's YERK_PRIVATE and YERK_STATE reach it and this
    install's bin is on PATH ahead of every folder but the rooms' Python's own (test_science.py), which holds no `yerk`, so it never
    falls back to the fake example layer; an account token still stays out."""
    monkeypatch.setenv("YERK_PRIVATE", str(tmp_path / "private"))
    monkeypatch.setenv("YERK_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-example")
    job = make_job("probe", {"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command":
                             'IFS=:; set -- $PATH; printf "%s|%s|%s|%s|%s" "$YERK_PRIVATE" "$YERK_STATE" "$1" "$2" "$CLAUDE_CODE_OAUTH_TOKEN"'})
    (folder := tmp_path / "run").mkdir()
    out = jobs.run_script(job, folder)
    assert out["exit"] == 0 and out["output"] == (f"{tmp_path / 'private'}|{tmp_path / 'state'}|{tmp_path / 'state' / 'science' / 'bin'}|"
                                                  f"{Path(sys.executable).parent}|")


def test_the_example_nightly_rules_job_reads_exit_1_as_proposals_to_read_and_2_as_a_failure(tmp_path):
    job = jobs.load(EXAMPLE_PRIVATE / jobs.FILE)[0]["example-curate-rules"]
    (b := tmp_path / "bin").mkdir()
    for code, rc in ((0, 0), (1, 0), (2, 1)):
        (y := b / "yerk").write_text(f"#!/bin/sh\n[ \"$*\" = \"curate --rules\" ] || exit 9\nexit {code}\n")
        y.chmod(0o755)
        assert subprocess.run(["/bin/sh", "-c", job.payload], env={"PATH": f"{b}:/usr/bin:/bin"}).returncode == rc


def test_an_agent_job_names_add_ons_and_a_note_or_a_script_naming_them_is_refused_by_the_key():
    base = {"schedule": "Mon 10:00", "tz": "UTC", "room": "r"}
    job = make_job("look", {**base, "kind": "agent", "message": "look", "addons": ["mcp__hands__browser", "mailbox"]})
    assert job.addons == ("mcp__hands__browser", "mailbox") and job.runs_on() == {"addons": "mcp__hands__browser mailbox"}
    assert make_job("plain", {**base, "kind": "agent", "message": "look"}).addons == () and "addons" in jobs.KEYS
    for kind, what, said in (("note", {"message": "x"}, "a note runs nothing, so it takes no `addons`"),
                             ("script", {"command": "true"}, "a script job runs no worker; `addons` is for agent jobs"),
                             ("agent", {"message": "x"}, "`addons` must be a list of the room's add-on tools or servers")):
        with pytest.raises(JobError) as e:
            make_job("x", {**base, "kind": kind, **what, "addons": ["mailbox"] if kind != "agent" else "mailbox"})
        assert str(e.value).startswith(said)


MAILBOX = {"model": "m", "timezone": "UTC", "allow": ["mcp__mailbox__search", "mcp__abacus__sum"],
           "mcp": {"mailbox": {"type": "stdio", "command": "mailbox"}, "abacus": {"type": "stdio", "command": "abacus"}}}
QUIET = 'FAKE report="NO_REPLY" result="NO_REPLY"'


def fired(j, w, s, sd, priv, state, name):
    """The job fired as its unit fires it, and its worker's row once it ended."""
    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731
        assert await asyncio.to_thread(jobs.run, name, priv, state, sd, handoff) == 0
        return await ended(s.ledger, s.ledger.job_runs(job=name)[0]["worker"])
    return asyncio.run(go())


def test_a_fired_agent_job_whose_brief_names_a_path_its_unit_hides_tells_its_worker_in_the_prompt(setup, tmp_path):
    """A job's run reads no start answer (Jobs.fire keeps the worker's id): its worker hears of the path in PROMPT.md."""
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    s.units.keep(w.state, (w.state / "rooms",))                    # the daemon's launcher: every room's folder hidden
    other = w.state / "rooms" / "other" / "work"
    write_jobs(priv / "jobs.toml", '[jobs.peek]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\n'
               f'message = "Read {other}/notes.md. FAKE report=\\"NO_REPLY\\" result=\\"NO_REPLY\\""\n')
    jobs.sync(priv / "jobs.toml", sd, ENV)
    row = fired(j, w, s, sd, priv, state, "peek")
    prompt = (Path(row["staging"]) / "PROMPT.md").read_text()
    assert f"- Not there for you, since your unit hides them: {other}/notes.md. " in prompt


def test_a_booked_agent_job_names_add_ons_its_room_has_and_its_fired_worker_gets_them(setup, tmp_path, capsys):
    """The schedule tool and `yerk schedule add` take `addons`, checked against the job's room when it is booked with
    room_addons' own sentence, nothing written when refused; the list names them and the fired worker has them."""
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()}, room_confs={"r": MAILBOX})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    w.room_confs["r"] = MAILBOX
    path = write_jobs(priv / "jobs.toml", "# the owner's comment stays\n")
    add = lambda **k: asyncio.run(j.handle("r", {"action": "add", "kind": "agent", "when": "Mon..Fri 09:00", "what": QUIET,  # noqa: E731
                                                 "deliver": "silent", **k}))
    booked = add(name="inbox", addons=["mcp__mailbox__search"])
    assert booked["ok"] and booked["addons"] == "mcp__mailbox__search", booked
    assert 'room = "r"\naddons = ["mcp__mailbox__search"]\ndeliver = "silent"\n' in path.read_text()
    before = path.read_bytes()
    assert add(name="odd", addons=["mcp__mailbox__send"]) == {"ok": False, "error": "this room has no add-on tool "
                                                              "'mcp__mailbox__send'; its add-on tools: mcp__mailbox__search, mcp__abacus__sum"}
    assert add(name="odd", kind="note", what="x", addons=["mailbox"])["error"].startswith("a note runs nothing, so it takes no `addons`")
    assert path.read_bytes() == before and sd.ours() == ["inbox"]
    listed = asyncio.run(j.handle("r", {"action": "list"}))
    assert listed["lines"][0].endswith("room r, agent, addons mcp__mailbox__search") and listed["jobs"][0]["addons"] == "mcp__mailbox__search"
    row = fired(j, w, s, sd, priv, state, "inbox")
    spec = json.loads((Path(row["staging"]) / "worker.json").read_text())
    assert spec["addon_tools"] == ["mcp__mailbox__search"] and row["job"] == "inbox"
    assert list(json.loads(Path(spec["mcp_config"]).read_text())["mcpServers"]) == ["mailbox", "yerk"]
    capsys.readouterr()
    monkey = pytest.MonkeyPatch()
    monkey.setattr(jobs, "Systemd", lambda: sd)
    monkey.setattr(cli, "rooms", lambda p: {"r": MAILBOX})
    try:
        rc = cli.main(["schedule", "add", "cli-inbox", "--when", "*:0/45", "--what", "look", "--room", "r", "--addon", "mailbox",
                       "--private", str(priv), "--state", str(state)])
        odd = cli.main(["schedule", "add", "cli-odd", "--when", "*:0/45", "--what", "look", "--room", "r", "--addon", "mcp__web__fetch",
                        "--private", str(priv), "--state", str(state)])
    finally:
        monkey.undo()
    out, err = capsys.readouterr()
    assert (rc, odd) == (0, 1) and ", addons mailbox; next " in out and err.startswith("this room has no add-on tool 'mcp__web__fetch'")
    assert jobs.load(path)[0]["cli-inbox"].addons == ("mailbox",) and "cli-odd" not in path.read_text()


def test_a_hand_edited_jobs_add_on_its_room_has_not_is_named_at_the_sync_and_never_scheduled(tmp_path):
    priv = tmp_path / "private"
    priv.mkdir()
    (priv / "rooms.toml").write_text('[rooms.r]\nchannel = "discord:1"\nallow = ["mcp__mailbox__search"]\n\n'
                                     '[rooms.r.mcp.mailbox]\ntype = "stdio"\ncommand = "mailbox"\n')
    path = write_jobs(priv / "jobs.toml", '[jobs.good]\nkind = "agent"\nschedule = "Mon 09:00"\ntz = "UTC"\nroom = "r"\n'
                      'addons = ["mailbox"]\nmessage = "look"\n\n[jobs.odd]\nkind = "agent"\nschedule = "Mon 09:00"\ntz = "UTC"\n'
                      'room = "r"\naddons = ["mcp__mailbox__send"]\nmessage = "look"\n')
    sd = FakeSystemd(tmp_path / "units")
    p, _ = jobs.sync(path, sd, Env(ENV.python, ENV.repo, priv, ENV.state))
    assert p.added == ["good"] and sd.ours() == ["good"]
    assert p.errors == {"odd": "this room has no add-on tool 'mcp__mailbox__send'; its add-on tools: mcp__mailbox__search"}
    (priv / "rooms.toml").unlink()
    p, _ = jobs.sync(path, sd, Env(ENV.python, ENV.repo, priv, ENV.state))      # where the rooms file cannot be read: left to the fire
    assert p.errors == {} and sorted(sd.ours()) == ["good", "odd"]


def test_a_rooms_file_that_refuses_to_load_never_ends_a_sync_and_the_jobs_add_ons_wait_for_the_fire(tmp_path):
    """Found by the judge's breaks. A rooms file the reader refuses stops a start with SystemExit, and a sync also runs
    inside the running daemon (the schedule tool's add and remove), where that exit would end the daemon. The add-ons'
    check is skipped instead and left to the fire."""
    priv = tmp_path / "private"
    priv.mkdir()
    (priv / "rooms.toml").write_text('[defaults]\nbogus = 1\n\n[rooms.r]\nchannel = "discord:1"\n')
    path = write_jobs(priv / "jobs.toml", '[jobs.inbox]\nkind = "agent"\nschedule = "Mon 09:00"\ntz = "UTC"\nroom = "r"\n'
                      'addons = ["mailbox"]\nmessage = "look"\n')
    sd = FakeSystemd(tmp_path / "units")
    p, _ = jobs.sync(path, sd, Env(ENV.python, ENV.repo, priv, ENV.state))
    assert p.errors == {} and sd.ours() == ["inbox"]


def test_a_jobs_add_on_name_that_is_not_an_add_ons_shape_is_refused_by_its_own_table():
    """Found by the judge's breaks. A name with a space or a dot, or an empty one, is refused when the job is read, before
    any room is asked: where the rooms file cannot be read nothing else would refuse it until the fire."""
    base = {"kind": "agent", "schedule": "Mon 10:00", "tz": "UTC", "room": "r", "message": "look"}
    for bad in ("not a tool", "mcp__mailbox.search", ""):
        with pytest.raises(JobError) as e:
            make_job("x", {**base, "addons": [bad]})
        assert str(e.value).startswith("`addons` must be a list of the room's add-on tools or servers")


def test_a_job_naming_no_add_on_in_a_room_giving_every_worker_one_starts_a_worker_that_has_it(setup, tmp_path):
    """The case itself, seen live: a booked agent job named no add-on (none could), its brief needed the room's mail
    tool, and its worker started without one. Its room's worker_addons now reach the job's worker with nothing named."""
    s = setup
    conf = {**MAILBOX, "worker_addons": ["mailbox"]}
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": s.room()}, {"r": Rec()}, room_confs={"r": conf})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    w.room_confs["r"] = conf
    path = write_jobs(priv / "jobs.toml", '[jobs.inbox]\nkind = "agent"\nschedule = "Mon..Fri 09:00"\ntz = "UTC"\nroom = "r"\n'
                      f"deliver = \"silent\"\nmessage = '{QUIET}'\n")
    jobs.sync(path, sd, j.env())
    row = fired(j, w, s, sd, priv, state, "inbox")
    folder = Path(row["staging"])
    spec = json.loads((folder / "worker.json").read_text())
    assert spec["addon_tools"] == ["mcp__mailbox__search"] and row["job"] == "inbox"
    assert list(json.loads(Path(spec["mcp_config"]).read_text())["mcpServers"]) == ["mailbox", "yerk"]
    assert "- You have the room's own mcp__mailbox__search too." in (folder / "PROMPT.md").read_text()


def test_the_schedule_and_worker_tools_hand_addons_on_and_say_what_a_worker_has(monkeypatch, tmp_path):
    """The schedule tool's `addons` reaches the daemon as the worker tool's does, and both tools say what a worker has: a
    shell, files and the web, of the room's tools only the add-ons the room gives every worker, those named and recall and
    read_memory where the install gives workers those (2026-11-18: a worker given both was told it had none)."""
    from yerk_ai import mcp_server
    asked: list[dict] = []

    class Daemon:
        async def tool_schedule(self, room, req):
            return asked.append(req) or {"ok": True}
        tool_worker = tool_schedule

    async def none(*a, **k):
        return {}
    server = mcp_server.build(Daemon(), 0, none)
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "r")
    asyncio.run(server.call_tool("schedule", {"action": "add", "name": "inbox", "when": "Mon 09:00", "what": "look", "addons": ["mailbox"]}))
    asyncio.run(server.call_tool("worker", {"action": "start", "brief": "look"}))
    assert asked[0]["addons"] == ["mailbox"] and asked[1]["addons"] == []
    said = {t.name: " ".join(str(t.description).split()) for t in asyncio.run(server.list_tools())}
    assert ("it has a shell, files and the web, of your tools only the add-ons this room gives every worker, those `addons` "
            "names and recall and read_memory where the install gives workers those, never send, text or email, so a light "
            "timed check needing your tools is a note") in said["schedule"]
    assert '<example>"remind me Saturday at 10 to call the clinic"' in said["schedule"]                    # the example kept
    assert ("unnamed it has a shell, files, the web and the add-ons this room gives every worker, and reads this room's memory "
            "with recall and read_memory where the install gives workers those; it reads no key in the secrets folder but its own "
            "login and no room's folder but its own room's work folder, so a step that needs one stays with you, and the brief has "
            "the worker leave it ready as one command; a step needing `confirmed` it leaves ready for you") in said["worker"]
    monkeypatch.setattr(cli, "_control", lambda state, payload, timeout: asked.append(payload["worker"]) or {"ok": True})
    (brief := tmp_path / "brief.md").write_text("look")
    assert cli.main(["worker", "start", "--brief", str(brief), "--room", "r", "--addon", "mailbox", "--addon", "mcp__abacus__sum"]) == 0
    assert asked[2]["addons"] == ["mailbox", "mcp__abacus__sum"]


def test_a_timed_jobs_call_to_the_daemon_loads_no_tool_server(tmp_path):
    """A job on a timer tells the daemon it fired, then ends. The call takes its header's name from config, so the MCP server and
    what it brings (pydantic, starlette) are never loaded for it: that was over half the CPU time of a watch that runs each minute."""
    secret = tmp_path / "secret"
    secret.write_text("x\n")
    secret.chmod(0o600)
    with socket.socket() as s:                       # a port nobody listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    (tmp_path / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": port, "secret_file": str(secret)}))
    code = ("import sys\nfrom pathlib import Path\nfrom yerk_ai import jobs\ntry:\n    jobs.post_control(Path(sys.argv[1]), {})\n"
            "except OSError:\n    print('nobody answered')\n"
            "print(sorted({m.partition('.')[0] for m in sys.modules} & {'mcp', 'pydantic', 'starlette'}))")
    got = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True, timeout=60,
                         cwd=Path(jobs.__file__).resolve().parents[1])
    assert (got.stdout, got.stderr) == ("nobody answered\n[]\n", "")
