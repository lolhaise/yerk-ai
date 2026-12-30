"""Checks how scheduled jobs are stopped, alerted on and reviewed, on the fakes of the jobs tests. The cases: a job's
run in progress stopped by `yerk jobs stop` or the schedule tool (J1), one whose runner died closed by the minute's look,
one alert per unchanged failure, edited in place (J2), the doctor's review of the jobs (J3), and a held finding's folder
kept by the sweep (J4)."""
import asyncio
import calendar
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import time
from contextlib import redirect_stdout

import pytest

from yerk_ai import cli, jobs
from yerk_ai import words as W

from test_jobs import ENV, FakeSystemd, Rec, manager, runner, script, settled, write_jobs
from test_remember import daemon
from test_workers import ended, setup, told  # noqa: F401  (the worker fixture: fake units, fake claude, a room)

SCRIPT = '[jobs.{n}]\nkind = "script"\n{key} = "{when}"\ntz = "UTC"\nroom = "r"\ncommand = "sleep 600"\n'


class Units(FakeSystemd):
    """The jobs tests' systemd and its stop: the service is down once it returns."""

    def stop(self, unit):
        self.calls.append(("stop", unit))
        self.active.discard(unit)
        return ""


class Edits(Rec):
    """The machine room's channel with edit_post, as discord.py has it; `fail`: every edit refused (a deleted post)."""

    def __init__(self, fail=False):
        super().__init__()
        self.edits, self.fail = [], fail

    async def edit_post(self, room, message_id, text):
        if self.fail:
            raise RuntimeError("404 Not Found (error code: 10008): Unknown Message")
        self.edits.append((room, message_id, text))


def care(setup, tmp_path, table, conf=None, ops=None, tz="UTC"):
    """A manager with a room and the machine room, the jobs file synced, on a ledger at the runner's path."""
    s = setup
    rec, ops = Rec(), ops or Rec()
    j, w, _, priv, state = manager(setup, tmp_path, {"r": s.room(), "ops": s.room("ops")}, {"r": rec, "ops": ops},
                                   conf=conf or {}, room_confs={"r": {"model": "m", "timezone": "UTC"},
                                                                "ops": {"model": "m", "timezone": tz, "role": "machine"}})
    j.units = sd = Units(tmp_path / "units")
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", table)
    jobs.sync(priv / "jobs.toml", sd, ENV)
    return j, w, sd, priv, state, rec, ops


def started(ledger, job, ago, kind="script"):
    """The row jobs.run writes as a run starts, and nothing after it (the runner is killed with its unit)."""
    now = time.time()
    return ledger.job_run_add(job=job, kind=kind, room="r", unit=f"{jobs.UNIT}{job}", planned=now - ago, fired=now - ago)


def stop(j, name, caller=""):
    return asyncio.run(j.handle(caller, {"action": "stop", "name": name}))


# J1: stop a running job
def test_a_running_script_job_is_stopped_its_row_closed_as_stopped_one_line_said_and_its_timer_left(setup, tmp_path):
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, SCRIPT.format(n="nightly", key="schedule", when="*:00"))
    rid = started(s.ledger, "nightly", 800)                   # past its unit's limit (10 min and 2): what reattach closes
    sd.active.add("yerk-job-nightly.service")
    before = list(sd.calls)
    out = stop(j, "nightly")
    assert out["ok"] and out["line"].startswith(f"stopped nightly's script run {rid} after 13 min; next fire ")
    assert sd.calls[len(before):] == [("stop", "yerk-job-nightly.service")]                # the timer is never touched
    assert sd.enabled == {"yerk-job-nightly.timer": True} and sd.read("yerk-job-nightly.timer")
    r = s.ledger.job_run_get(rid)
    assert (r["exit"], r["result"], r["delivery"], r["note"]) == ("stopped", "stopped", "none", "stopped from the command line")
    assert r["ended"] >= r["fired"]
    assert ops.notified == [("ops", W.job_line("nightly", "stopped"))] and "failed" not in ops.notified[0][1]
    asyncio.run(j.reattach())                                     # an ended row is never closed again, nothing alerts
    assert s.ledger.job_run_get(rid) == {**r, "message_ids": "n1"} and len(ops.notified) == 1 and rec.notified == []
    assert "nightly" in jobs.load(priv / "jobs.toml")[0]


def test_a_one_shot_stopped_leaves_the_file_and_its_units_go(setup, tmp_path):
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, SCRIPT.format(n="once", key="at", when="2099-01-01 09:00")
                                           + SCRIPT.format(n="stay", key="schedule", when="*:00"))
    started(s.ledger, "once", 30)
    sd.active.add("yerk-job-once.service")
    out = stop(j, "once", "r")
    assert out["ok"] and out["line"].endswith("next fire none: a one-shot, out of the jobs file, its units gone")
    assert list(jobs.load(priv / "jobs.toml")[0]) == ["stay"]
    assert sd.read("yerk-job-once.timer") is None and sd.read("yerk-job-once.service") is None
    assert s.ledger.job_runs(job="once")[0]["note"] == "stopped from room r"


def test_a_row_the_runner_ended_first_is_left_as_it_is(setup, tmp_path):
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, SCRIPT.format(n="nightly", key="schedule", when="*:00"))
    rid = started(s.ledger, "nightly", 60)
    s.ledger.job_run_set(rid, ended=time.time() - 1, exit="exited 0", result="output", delivery="delivered", message_ids="s9")
    kept = s.ledger.job_run_get(rid)
    sd.active.add("yerk-job-nightly.service")                      # its hand-off still going when the stop came
    assert stop(j, "nightly")["ok"]
    assert s.ledger.job_run_get(rid) == kept and ops.notified == []          # its own end says it


def test_a_stop_with_nothing_running_says_when_it_last_ran_and_an_unknown_name_gets_removes_refusal(setup, tmp_path):
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, SCRIPT.format(n="nightly", key="schedule", when="*:00")
                                           + '[jobs.nudge]\nkind = "note"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "x"\n')
    rid = started(s.ledger, "nightly", 60)
    s.ledger.job_run_set(rid, ended=time.time(), exit="exited 0", result="nothing")
    out = stop(j, "nightly")
    assert not out["ok"] and out["error"].startswith("nothing of nightly is running; it last ran ") and ", next " in out["error"]
    assert stop(j, "nudge")["error"].startswith("nothing of nudge is running; it last ran never, next ")
    assert ("stop", "yerk-job-nightly.service") not in sd.calls and ops.notified == []
    gone = stop(j, "nope")
    assert gone == {"ok": False, "error": jobs.no_job("nope", ["nightly", "nudge"])}
    assert gone["error"] == jobs.schedule_remove(priv / "jobs.toml", sd, ENV, "nope")["error"]


def test_an_agent_jobs_worker_is_stopped_and_its_run_reads_stopped_with_one_line(setup, tmp_path):
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path,
                                           '[jobs.think]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "FAKE sleep=30"\n')

    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731
        assert await asyncio.to_thread(jobs.run, "think", priv, state, sd, handoff) == 0
        run = s.ledger.job_runs(job="think")[0]
        await asyncio.sleep(0.3)
        out = await j.handle("r", {"action": "stop", "name": "think"})
        row, end = await ended(s.ledger, run["worker"], relay=False), time.monotonic() + 30
        while not (ops.notified and s.ledger.job_run_get(run["id"])["delivery"]):
            assert time.monotonic() < end, "the job never heard of its worker's end, in 30 s"
            await asyncio.sleep(0.02)
        await asyncio.sleep(0.2)                                              # and nothing is said after it
        return out, run, row
    out, run, row = asyncio.run(go())
    assert out["ok"] and out["line"].startswith(f"stopped think's worker {row['id']} after ") and row["exit"] == "stopped"
    r = s.ledger.job_run_get(run["id"])
    assert (r["exit"], r["result"], r["delivery"]) == ("stopped", "stopped", "none")
    assert ops.notified == [("ops", W.job_line("think", "stopped"))]          # today's path says it, once
    asyncio.run(j.reattach())
    assert len(ops.notified) == 1


def test_systemds_stop_waits_out_the_unit_and_clears_the_failed_state_a_killed_run_leaves(monkeypatch, tmp_path):
    """A oneshot ended by `systemctl stop` reads failed (Result=signal, measured on the box 2026-11-23): the state goes."""
    import subprocess
    sent = []

    def systemctl(*args, timeout=60, check=""):
        sent.append((args, timeout))
        return subprocess.CompletedProcess(args, 0, "", "")
    monkeypatch.setattr(jobs, "systemctl", systemctl)
    assert jobs.Systemd(tmp_path, tmp_path).stop("yerk-job-x.service") == ""
    assert sent == [(("stop", "yerk-job-x.service"), jobs.STOP_WAIT), (("reset-failed", "yerk-job-x.service"), 60)]
    monkeypatch.setattr(jobs, "systemctl", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "no such unit"))
    assert jobs.Systemd(tmp_path, tmp_path).stop("yerk-job-x.service").startswith("systemctl --user stop yerk-job-x.service exited 1")


def test_a_run_that_ends_by_itself_while_the_unit_stops_keeps_its_own_end_and_says_itself(setup, tmp_path):
    """The script finishes in the second the stop goes out: the runner's row and hand-off win, and no stopped line is posted."""
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, SCRIPT.format(n="nightly", key="schedule", when="*:00"))
    rid = started(s.ledger, "nightly", 60)
    sd.active.add("yerk-job-nightly.service")
    down = sd.stop

    def stops(unit):
        s.ledger.job_run_set(rid, ended=time.time(), exit="exited 0", chars=5)
        asyncio.run(j.result({"name": "nightly", "run": rid, "exit": 0, "timed_out": False, "output": "done!", "stderr_tail": ""}))
        return down(unit)
    sd.stop = stops
    assert stop(j, "nightly")["ok"]
    r = s.ledger.job_run_get(rid)
    assert (r["exit"], r["result"], r["delivery"]) == ("exited 0", "output", "delivered") and ops.notified == [] and rec.sent


def test_a_stop_systemd_refuses_or_that_leaves_the_unit_up_is_no_stop(setup, tmp_path):
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, SCRIPT.format(n="nightly", key="schedule", when="*:00"))
    rid = started(s.ledger, "nightly", 60)
    sd.active.add("yerk-job-nightly.service")
    sd.stop = lambda unit: "systemctl --user stop yerk-job-nightly.service exited 1: no such unit"
    out = stop(j, "nightly")
    assert not out["ok"] and out["error"].startswith("nightly was not stopped: systemctl --user stop")
    sd.stop = lambda unit: ""                                        # it says it is down and the unit still runs
    out = stop(j, "nightly")
    assert not out["ok"] and out["error"] == "nightly was not stopped: yerk-job-nightly.service still runs"
    assert s.ledger.job_run_get(rid)["ended"] is None and ops.notified == []


def test_a_stop_before_the_run_is_on_record_names_no_older_run(setup, tmp_path):
    """The runner is up and its row not written yet (its first second): the last run, a day old and done, is not the one stopped."""
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, SCRIPT.format(n="nightly", key="schedule", when="*:00"))
    old = started(s.ledger, "nightly", 86400)
    s.ledger.job_run_set(old, ended=time.time() - 86000, exit="exited 0", result="nothing", delivery="silent (no output)")
    sd.active.add("yerk-job-nightly.service")
    out = stop(j, "nightly")
    assert out["ok"] and (out["run"], out["closed"]) == (0, []) and out["line"].startswith("stopped nightly's script, its run not on record yet after ")
    assert "24 h" not in out["line"] and f"run {old}" not in out["line"] and s.ledger.job_run_get(old)["result"] == "nothing"


def test_a_stop_ends_the_jobs_running_worker_though_a_newer_run_did_not_start(setup, tmp_path):
    """The newest run's worker is not the only one going: an older run's worker the account was busy with is what the person means."""
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path,
                                           '[jobs.think]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "FAKE sleep=30"\n')

    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731
        assert await asyncio.to_thread(jobs.run, "think", priv, state, sd, handoff) == 0
        run = s.ledger.job_runs(job="think")[0]
        await asyncio.sleep(0.3)
        now = time.time()
        s.ledger.job_run_add(job="think", kind="agent", room="r", unit="yerk-job-think", planned=now, fired=now, ended=now,
                             exit="not run", result="did not start", delivery="alert", note="its account is busy")
        out = await j.handle("r", {"action": "stop", "name": "think"})
        return out, run, await ended(s.ledger, run["worker"], relay=False)
    out, run, row = asyncio.run(go())
    assert out["ok"] and out["run"] == run["id"] and out["worker"] == row["id"] and row["exit"] == "stopped"


def test_the_command_line_stops_a_script_with_the_daemon_down_and_an_agent_job_not(setup, tmp_path, monkeypatch):
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, SCRIPT.format(n="nightly", key="schedule", when="*:00")
                                           + '[jobs.think]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "x"\n')
    rid = started(s.ledger, "nightly", 200)
    sd.active.add("yerk-job-nightly.service")
    monkeypatch.setattr(jobs, "Systemd", lambda: sd)
    buf = io.StringIO()
    with redirect_stdout(buf):                                                     # no yerkd.json: no daemon
        rc = cli.main(["jobs", "stop", "nightly", "--private", str(priv), "--state", str(state)])
        rc2 = cli.main(["jobs", "stop", "think", "--private", str(priv), "--state", str(state)])
        rc3 = cli.main(["jobs", "stop", "nightly", "--private", str(priv), "--state", str(state)])
    said = buf.getvalue().splitlines()
    assert (rc, rc2, rc3) == (0, 1, 1)
    assert said[0].startswith(f"stopped nightly's script run {rid} after 3 min; next fire ") and said[0].endswith(W.JOB_STOP_UNTOLD)
    assert said[1] == W.JOB_STOP_DOWN.format(name="think") and said[2].startswith("nothing of nightly is running")
    assert s.ledger.job_run_get(rid)["result"] == "stopped" and ops.notified == []


def test_the_tools_stop_works_in_an_owner_room_and_is_refused_elsewhere_with_todays_line(setup, tmp_path):
    s = setup
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, SCRIPT.format(n="nightly", key="schedule", when="*:00"))
    rid = started(s.ledger, "nightly", 60)
    sd.active.add("yerk-job-nightly.service")
    out = asyncio.run(j.notes("guests", {"action": "stop", "name": "nightly"}))
    assert out == {"ok": False, "line": W.JOBS_OWNER_ONLY} and sd.active and s.ledger.job_run_get(rid)["ended"] is None
    from yerk_ai.daemon import Yerkd
    d = Yerkd.__new__(Yerkd)
    d.jobs, d.owner, d.owner_only = j, lambda room: room == "r", lambda room, named: None
    assert asyncio.run(d.tool_schedule("guests", {"action": "stop", "name": "nightly"}))["line"] == W.JOBS_OWNER_ONLY
    assert asyncio.run(d.tool_schedule("r", {"action": "stop", "name": "nightly"}))["ok"]
    assert s.ledger.job_run_get(rid)["note"] == "stopped from room r" and not sd.active


# a script's run whose runner died with no end written (Jobs.reconcile, the daemon's look each minute)
def lone(setup, tmp_path, *names, ops=None):
    """`care` with a script job of each name every hour, and `row(id)`'s end as the look or the runner left it."""
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, "".join(SCRIPT.format(n=n, key="schedule", when="*:00") for n in names), ops=ops)
    return j, sd, rec, ops, lambda rid: tuple(setup.ledger.job_run_get(rid)[k] for k in ("exit", "result", "delivery", "message_ids", "note"))


OPEN = (None,) * 5


def test_a_run_whose_runner_died_is_closed_at_the_next_look_once_and_its_room_told_as_of_any_failed_run(setup, tmp_path):
    """The kernel's kill for memory takes a unit whole, the runner with its program: no end was ever written, and the row read as running until the next
    start past its cap. A run of a job that has left the file since is told too, as its failed end would have been."""
    j, sd, rec, ops, row = lone(setup, tmp_path, "dead", "long")
    dead, left, goes, young = (started(setup.ledger, n, ago) for n, ago in (("dead", 200), ("left", 190), ("long", 9000), ("dead", 5)))
    others = [started(setup.ledger, "think", 9000, "agent"), started(setup.ledger, "later", 9000, "note")]     # a worker's to end, and a room's
    setup.ledger.job_run_set(others[0], worker="aaaa01")
    j.told.add(others[1])
    sd.active.add("yerk-job-long.service")
    t0 = time.time()
    asyncio.run(j.reconcile())
    assert row(dead) == ("cut", "cut", "alert", "n1", W.JOB_CUT_NOTE) and row(left) == ("cut", "cut", "alert", "n2", W.JOB_CUT_NOTE)
    assert t0 <= setup.ledger.job_run_get(dead)["ended"] <= time.time()
    assert ops.notified == [("ops", f"{W.NOT_DONE} job {n} failed: it was killed") for n in ("dead", "left")] and rec.notified == rec.sent == []
    assert [row(i) for i in (goes, young, *others)] == [OPEN] * 4
    setup.ledger.job_run_set(goes, ended=time.time(), exit="exited 0", result="nothing", delivery="silent (no output)")
    for look in (j.reconcile, j.reconcile, j.reattach):               # closed once, told once, at the next start too
        asyncio.run(look())
    assert len(ops.notified) == 2 and row(young) == OPEN


@pytest.mark.parametrize("case", ["one stale list", "a list not read", "the second not read", "ended by itself meanwhile", "only being told", "a person stops it"])
def test_a_run_that_goes_or_has_an_end_of_its_own_is_never_closed_by_the_look(setup, tmp_path, case):
    j, sd, rec, ops, row = lone(setup, tmp_path, "nightly")
    rid = started(setup.ledger, "nightly", 9000)
    own = {"ended": time.time(), "exit": "exited 0", "chars": 3}      # what a runner writes as its script ends, before it hands it over to be told
    if case == "only being told":
        setup.ledger.job_run_set(rid, **own)
    if case == "a person stops it":
        j.stopping.add("nightly")
    lists = []

    def going():
        lists.append(1)
        if case in ("a list not read", "the second not read" if len(lists) == 2 else ""):
            raise OSError("systemctl --user list-units exited 1")
        if len(lists) == 2 and case == "ended by itself meanwhile":
            setup.ledger.job_run_set(rid, **own)
        return {"yerk-job-nightly"} if len(lists) == 2 and case == "one stale list" else set()
    sd.going = going
    asyncio.run(j.reconcile())
    assert len(lists) == {"a list not read": 1, "only being told": 0, "a person stops it": 0}.get(case, 2)
    assert row(rid) == (("exited 0", None, None, None, None) if case in ("ended by itself meanwhile", "only being told") else OPEN) and ops.notified == []


@pytest.mark.parametrize("over", [False, True], ids=["the-later-one-goes", "the-later-one-ended"])
def test_a_dead_run_is_closed_while_a_later_run_goes_in_the_same_unit(setup, tmp_path, over):
    """One unit runs one run at a time, so an earlier one still open is over, whatever the unit list says of the unit."""
    j, sd, rec, ops, row = lone(setup, tmp_path, "nightly")
    dead, later = started(setup.ledger, "nightly", 9000), started(setup.ledger, "nightly", 4000)
    if over:
        setup.ledger.job_run_set(later, ended=time.time() - 60, exit="exited 0", result="nothing", delivery="silent (no output)")
    kept = row(later)
    sd.active.add("yerk-job-nightly.service")
    asyncio.run(j.reconcile())
    assert row(dead)[:3] == ("cut", "cut", "alert") and row(later) == kept and len(ops.notified) == 1


# the same of an agent job's run and of a note's: their runner died before the daemon heard of them
THINK = '[jobs.think]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "look at the list"\n'
WATER = '[jobs.water]\nkind = "note"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "water the ferns"\n'


def unheard(ledger, tmp_path, job, kind, ago, words="water the ferns"):
    """The row jobs.run writes for a run it is about to hand over, a note's words in its folder, and no word to the daemon after it."""
    rid, folder = started(ledger, job, ago, kind), tmp_path / f"{job}-{ago}"
    folder.mkdir()
    ledger.job_run_set(rid, folder=str(folder))
    if words:
        (folder / "message").write_text(words)
    return rid


def test_an_agent_jobs_run_the_daemon_never_heard_of_is_closed_at_the_look_and_said_as_a_failed_run_and_one_in_hand_never_is(setup, tmp_path, monkeypatch):
    """Its row had no end for good (2026-12-26). In hand: one with a worker, one whose worker is being started as the look comes by, however long that takes."""
    s = setup
    j, w, sd, priv, state, rec, ops = care(s, tmp_path, THINK)
    dead, works, starts, young = (unheard(s.ledger, tmp_path, "think", "agent", ago) for ago in (900, 800, 700, 5))
    s.ledger.job_run_set(works, worker="aaaa01")
    row = lambda rid: tuple(s.ledger.job_run_get(rid)[k] for k in ("exit", "result", "delivery", "message_ids", "note"))  # noqa: E731
    seen = []

    async def slow(*a, **k):                                         # the worker's start is on its way: two looks come by
        await j.reconcile()
        await j.reconcile()
        seen.append([row(rid) for rid in (dead, works, starts, young)])
        return {"ok": False, "error": "no account is free"}
    monkeypatch.setattr(w, "start", slow)
    asyncio.run(j.handle("", {"action": "fire", "name": "think", "run": starts}))
    assert seen == [[("cut", "cut", "alert", "n1", W.JOB_UNHEARD_NOTE), OPEN, OPEN, OPEN]] and j.firing == set()
    assert ops.notified[0] == ("ops", f"{W.NOT_DONE} job think failed: it was killed") and rec.notified == rec.sent == []
    said = len(ops.notified)
    for look in (j.reconcile, j.reattach, j.reconcile):
        asyncio.run(look())
    assert len(ops.notified) == said and [row(rid) for rid in (works, young)] == [OPEN] * 2


def test_a_reminder_the_daemon_never_heard_of_is_told_at_the_look_once_and_one_in_hand_never_again(setup, tmp_path, monkeypatch):
    """No start told it either, since its row said of no delivery that it waits (2026-12-26). In hand: one told already, by this process or the one before
    it, and any until the start's own walk is over, which would tell it a second time."""
    s = setup
    j, w, sd, priv, state, rec, ops = care(s, tmp_path, WATER)
    asked = []
    monkeypatch.setattr(w, "ask", lambda room, msg: asked.append((room, msg)))
    first = unheard(s.ledger, tmp_path, "water", "note", 900)
    asyncio.run(j.reconcile())
    assert asked == [] and s.ledger.job_run_get(first)["delivery"] is None                 # the start's walk is still to come
    asyncio.run(j.reattach())
    waits, young = unheard(s.ledger, tmp_path, "water", "note", 800), unheard(s.ledger, tmp_path, "water", "note", 5)
    s.ledger.job_run_set(waits, delivery=jobs.WAITING)                                     # one the process before told: that walk's
    for _ in range(3):
        asyncio.run(j.reconcile())
    [(room, msg)] = asked
    assert room == "r" and msg.id == jobs.told_id({"id": first, "kind": "note"}) and "water the ferns" in msg.text
    assert [s.ledger.job_run_get(i)["delivery"] for i in (first, waits, young)] == [jobs.WAITING, jobs.WAITING, None]
    msg.then("answered", ["m7"], 9)                                                      # its turn's end is its end, as of any reminder's
    run = s.ledger.job_run_get(first)
    assert (run["exit"], run["delivery"], run["message_ids"]) == ("done", "delivered", "m7") and run["ended"] and ops.notified == rec.notified == []


def test_a_reminder_whose_words_were_never_written_is_closed_and_said_as_a_failed_run(setup, tmp_path, monkeypatch):
    s = setup
    j, w, sd, priv, state, rec, ops = care(s, tmp_path, WATER)
    asyncio.run(j.reattach())
    monkeypatch.setattr(w, "ask", lambda room, msg: pytest.fail("there is nothing to tell"))
    rid = unheard(s.ledger, tmp_path, "water", "note", 900, words="")
    for _ in range(2):
        asyncio.run(j.reconcile())
    assert s.ledger.job_run_get(rid)["note"] == W.JOB_UNHEARD_NOTE and ops.notified == [("ops", f"{W.NOT_DONE} job water failed: it was killed")]


@pytest.mark.parametrize("kind", ["agent", "note"])
def test_a_run_taken_up_while_the_look_reads_the_unit_list_or_whose_runner_still_goes_is_left_alone(setup, tmp_path, monkeypatch, kind):
    s = setup
    j, w, sd, priv, state, rec, ops = care(s, tmp_path, THINK + WATER)
    monkeypatch.setattr(w, "ask", lambda room, msg: pytest.fail("told while in hand"))
    asyncio.run(j.reattach())
    rid = unheard(s.ledger, tmp_path, name := {"agent": "think", "note": "water"}[kind], kind, 900)
    sd.active.add(f"yerk-job-{name}.service")
    asyncio.run(j.reconcile())                                       # its runner still waits for the daemon to hear it
    assert s.ledger.job_run_get(rid)["ended"] is None
    sd.active.clear()
    lists = []

    def going():
        lists.append(1)
        if len(lists) == 2:
            j.firing.add(rid) if kind == "agent" else j.told.add(rid)
        return set()
    sd.going = going
    asyncio.run(j.reconcile())
    assert len(lists) == 2 and s.ledger.job_run_get(rid)["ended"] is None and ops.notified == []


def test_a_stop_by_hand_that_a_look_falls_into_is_a_stop_and_no_failure(setup, tmp_path):
    j, sd, rec, ops, row = lone(setup, tmp_path, "nightly")
    rid = started(setup.ledger, "nightly", 9000)
    sd.active.add("yerk-job-nightly.service")
    real, looked = sd.stop, []

    async def both():
        loop = asyncio.get_running_loop()

        def stops(unit):                                              # the unit is down, its row not closed yet: the minute's look comes by
            why = real(unit)
            asyncio.run_coroutine_threadsafe(j.reconcile(), loop).result(20)
            looked.append(row(rid))
            return why
        sd.stop = stops
        return await j.stop("nightly", "room r")
    assert asyncio.run(both())["ok"] and looked == [OPEN] and row(rid)[:2] == ("stopped", "stopped")
    assert ops.notified == [("ops", W.job_line("nightly", "stopped"))] and j.stopping == set()


def test_a_job_whose_runner_dies_each_time_is_one_post_edited_and_a_good_run_says_ok_again(setup, tmp_path):
    j, sd, rec, ops, row = lone(setup, tmp_path, "nightly", ops=Edits())
    runs = [started(setup.ledger, "nightly", ago) for ago in (9000, 6000)]        # two found at one look, the older told first
    asyncio.run(j.reconcile())
    runs.append(started(setup.ledger, "nightly", 3000))
    asyncio.run(j.reconcile())
    assert ops.notified == [("ops", f"{W.NOT_DONE} job nightly failed: it was killed")] and [row(i)[3] for i in runs] == ["n1"] * 3
    assert [text.split("\n")[1].split(" since ")[0] for _, _, text in ops.edits] == ["2 times", "3 times"]
    good = ended_at(j, "nightly", 0, 60)["id"]
    assert row(good)[1] == "nothing" and ops.edits[-1][1] == "n1" and ops.edits[-1][2].startswith(f"{W.DONE} job nightly is ok again") and len(ops.notified) == 1


def test_a_start_and_a_look_that_meet_close_and_tell_each_cut_run_once(setup, tmp_path):
    j, sd, rec, ops, row = lone(setup, tmp_path, "one", "two")
    runs = [started(setup.ledger, n, 9000) for n in ("one", "two")]
    real, met = ops.notify, []

    async def notify(room, text, **kw):                               # the minute's look comes by while the start tells the first of the two
        if not met:
            met.append(1)
            await j.reconcile()
        return await real(room, text, **kw)
    ops.notify = notify
    asyncio.run(j.reattach())
    assert sorted(ops.notified) == [("ops", f"{W.NOT_DONE} job {n} failed: it was killed") for n in ("one", "two")]
    assert [row(i)[:3] for i in runs] == [("cut", "cut", "alert")] * 2


def test_the_daemons_minute_makes_the_look_and_one_that_fails_stops_no_later_one(tmp_path):
    y, looks = daemon(tmp_path), []

    async def go():
        two = asyncio.Event()

        async def look():
            looks.append(1)
            if len(looks) == 1:
                raise sqlite3.OperationalError("database is locked")
            two.set()
        y.jobs.reconcile = look
        task = asyncio.create_task(y.reap(0.01))
        await asyncio.wait_for(two.wait(), 30)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(go())
    assert len(looks) >= 2


def test_systemds_own_list_says_which_job_units_a_run_goes_in_and_one_it_cannot_give_is_an_error(monkeypatch, tmp_path):
    """`activating` is a one-shot service's whole run; `deactivating`, its end under way: the runner may still write its own. Never empty for unread."""
    out = subprocess.CompletedProcess([], 0, "yerk-job-a.service loaded activating start Yerk AI job a\nyerk-job-b.service loaded inactive dead Yerk AI job b\n"
                                             "yerk-job-c.service not-found failed failed yerk-job-c.service\nyerk-job-d.service loaded deactivating stop-sigterm x\n\n", "")
    asked = []
    monkeypatch.setattr("yerk_ai.workers.subprocess.run", lambda argv, **k: (asked.append(argv), out)[1])
    assert jobs.Systemd(tmp_path).going() == {"yerk-job-a", "yerk-job-d"}
    assert asked[0][:4] == ["systemctl", "--user", "list-units", "yerk-job-*.service"] and "--plain" in asked[0] and "--all" in asked[0]
    out.returncode = 1
    with pytest.raises(OSError):
        jobs.Systemd(tmp_path).going()


# J2: one alert per unchanged failure
def ended_at(j, name, code, ago, timed_out=False):
    """A script run as the runner leaves it (its row and its end, `ago` seconds back), handed to the daemon's result."""
    rid = started(j.ledger, name, ago + 5)
    j.ledger.job_run_set(rid, ended=time.time() - ago, exit="timed out" if timed_out else f"exited {code}")
    asyncio.run(j.handle("", {"action": "result", "name": name, "run": rid, "exit": code, "timed_out": timed_out,
                              "output": "", "stderr_tail": ""}))
    return j.ledger.job_run_get(rid)


def clock(row, tz="Asia/Tokyo"):
    """A run's end as its alert says it in `tz`, with its date when that is not today there: these tests' runs end up to half
    an hour back, so for half an hour a day they begin on the day before (D4)."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    at = datetime.fromtimestamp(row["ended"], ZoneInfo(tz))
    return f"{at:%H:%M}" if at.date() == datetime.now(ZoneInfo(tz)).date() else f"{at:%b} {at.day} {at:%H:%M}"


FLAKY = SCRIPT.format(n="flaky", key="schedule", when="*:0/10") + SCRIPT.format(n="other", key="schedule", when="*:0/10")
FAILED = f"{W.NOT_DONE} job flaky failed: it ended with an error"


def test_equal_failures_are_one_post_edited_with_the_count_since_the_first_in_the_machine_rooms_clock(setup, tmp_path):
    ops = Edits()
    j, *_ = care(setup, tmp_path, FLAKY, ops=ops, tz="Asia/Tokyo")
    one = ended_at(j, "flaky", 3, 1800)
    theirs = ended_at(j, "other", 3, 1700)                  # another job's equal failures count for it alone
    two = ended_at(j, "flaky", 3, 1200)
    assert ops.notified == [("ops", FAILED), ("ops", FAILED.replace("flaky", "other"))]
    assert ops.edits == [("ops", "n1", f"{FAILED}\n2 times since {clock(one)}, last {clock(two)}")]
    assert (two["message_ids"], j.ledger.job_run_get(two["id"])["message_ids"], theirs["message_ids"]) == ("n1", "n1", "n2")
    three = ended_at(j, "flaky", 3, 600)
    assert ops.edits[-1] == ("ops", "n1", f"{FAILED}\n3 times since {clock(one)}, last {clock(three)}")
    assert len(ops.notified) == 2 and three["delivery"] == "alert" and three["result"] == "exit 3"
    ended_at(j, "other", 3, 500)
    assert ops.edits[-1] == ("ops", "n2", f"{FAILED.replace('flaky', 'other')}\n2 times since {clock(theirs)}, last "
                                          f"{clock(j.ledger.job_runs(job='other')[0])}")
    ended_at(j, "flaky", 3, 400, timed_out=True)            # a time out is another failure: posted anew
    assert ops.notified[-1] == ("ops", W.job_line("flaky", "timed out", jobs.DEFAULT_CAP["script"] * 60)) and len(ops.notified) == 3


def test_a_different_exit_posts_anew_a_good_run_says_ok_again_once_and_the_next_failure_posts_anew(setup, tmp_path):
    ops = Edits()
    j, *_ = care(setup, tmp_path, FLAKY, ops=ops)
    ended_at(j, "flaky", 3, 1800)
    four = ended_at(j, "flaky", 4, 1200)
    assert [t for _, t in ops.notified] == [FAILED, FAILED] and ops.edits == [] and four["message_ids"] == "n2"
    good = ended_at(j, "flaky", 0, 600)
    assert ops.edits == [("ops", "n2", f"{W.DONE} job flaky is ok again at {clock(good, 'UTC')}; it failed at {clock(four, 'UTC')}")]
    assert (good["result"], good["delivery"]) == ("nothing", "silent (no output)")
    ended_at(j, "flaky", 0, 500)
    assert len(ops.edits) == 1                                                       # once
    ended_at(j, "flaky", 4, 400)
    assert len(ops.notified) == 3 and len(ops.edits) == 1                          # after a good run: anew


def test_ok_again_counts_the_failures_it_ends(setup, tmp_path):
    ops = Edits()
    j, *_ = care(setup, tmp_path, FLAKY, ops=ops)
    one, _, three = (ended_at(j, "flaky", 3, ago) for ago in (1800, 1200, 900))
    good = ended_at(j, "flaky", 0, 600)
    assert ops.edits[-1] == ("ops", "n1", f"{W.DONE} job flaky is ok again at {clock(good, 'UTC')}; it failed 3 times since "
                                          f"{clock(one, 'UTC')}, last {clock(three, 'UTC')}")


def test_an_edit_that_fails_or_a_channel_with_none_posts_anew(setup, tmp_path):
    ops = Edits(fail=True)
    j, *_ = care(setup, tmp_path, FLAKY, ops=ops)
    ended_at(j, "flaky", 3, 1800)
    two = ended_at(j, "flaky", 3, 1200)
    assert [t for _, t in ops.notified] == [FAILED, FAILED] and two["message_ids"] == "n2"
    three = ended_at(j, "flaky", 3, 600)                    # counted from the post it can edit: none
    assert len(ops.notified) == 3 and three["message_ids"] == "n3"


def test_a_channel_with_no_edit_posts_as_today(setup, tmp_path):
    j, w, sd, priv, state, rec, ops = care(setup, tmp_path, FLAKY)
    ended_at(j, "flaky", 3, 1800)
    ended_at(j, "flaky", 3, 1200)
    assert [t for _, t in ops.notified] == [FAILED, FAILED]


def test_a_failure_whose_alert_could_not_be_posted_is_posted_by_the_next_one(setup, tmp_path):
    """The first failure's post never went (no ids on its row): there is nothing to edit, so the next equal failure posts."""
    class Mute(Edits):
        muted = True

        async def notify(self, room, text):
            return [] if self.muted else await super().notify(room, text)
    ops = Mute()
    j, *_ = care(setup, tmp_path, FLAKY, ops=ops)
    one = ended_at(j, "flaky", 3, 1800)
    ops.muted = False
    two = ended_at(j, "flaky", 3, 1200)
    assert one["message_ids"] in (None, "") and ops.edits == [] and [t for _, t in ops.notified] == [FAILED] and two["message_ids"] == "n1"


def agent_end(j, n, exit, ago, worker):
    """An agent job's run and its worker's end (NO_REPLY, so a good one is told nowhere), handed to the daemon's completion."""
    rid = started(j.ledger, n, ago + 5, kind="agent")
    j.ledger.job_run_set(rid, worker=worker)
    asyncio.run(j.worker_done({"id": worker, "job": n, "staging": "/nonexistent", "room": "r", "cap": 15.0, "started": time.time() - ago - 5},
                              {"exit": exit, "finished": time.time() - ago, "detail": "exited 1", "result_code": "", "result": "NO_REPLY"}))
    return j.ledger.job_run_get(rid)


AGENT = '[jobs.think]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nmessage = "x"\n'


def test_an_agent_jobs_equal_ends_are_one_post_whose_id_every_run_keeps(setup, tmp_path):
    ops = Edits()
    j, *_ = care(setup, tmp_path, AGENT, ops=ops)
    one, two, three = (agent_end(j, "think", "died", ago, f"w{ago}") for ago in (1800, 1200, 600))
    assert [r["message_ids"] for r in (one, two, three)] == ["n1", "n1", "n1"] and len(ops.notified) == 1 and len(ops.edits) == 2
    assert ops.edits[-1][2].endswith("3 times since " + clock(one, "UTC") + ", last " + clock(three, "UTC"))


@pytest.mark.parametrize("begun", [False, True])
def test_a_job_workers_relay_a_restart_cut_is_asked_again_with_its_line_and_delivered_and_nothing_is_said_twice(setup, tmp_path, begun):
    """Its hook runs once more (the job's line, its run's delivery when the turn ends), never its post's edit: the first
    telling made it. A telling that had begun is marked, the message giving way inside the cap, never the ask."""
    s, ops = setup, Edits()
    j, w, _, priv, state, rec, ops = care(setup, tmp_path, AGENT.replace('room = "r"\n', 'room = "r"\nrepair = false\n'), ops=ops)
    agent_end(j, "think", "died", 1800, "w0")             # an alerted failure: the good run's first telling edits its post
    rid, wid, d = started(j.ledger, "think", 65, kind="agent"), "jobw01", tmp_path / "workers" / "jobw01"
    d.mkdir(parents=True)
    (d / "REPORT.md").write_text("Five new things\n")
    said = "Five new things came in today" + " and one more line of them" * (120 if begun else 0)
    (d / "stdout.jsonl").write_text(json.dumps({"type": "result", "result": said}) + "\n")
    (d / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0", "ended": round(time.time() - 2, 3)}))
    s.ledger.worker_add(id=wid, room="r", account="one", unit=f"yerk-worker-{wid}", model="m", staging=str(d), job="think",
                        report=str(d / "REPORT.md"), tasks=str(d / "TASKS.md"), cap=900.0, started=time.time() - 60)
    j.ledger.job_run_set(rid, worker=wid)
    room = w.rooms["r"]
    room.busy = True                                       # the first telling waits for the room; then the daemon is gone
    asyncio.run(w.complete(wid))
    (first,) = w.waiting["r"]
    run, posts = dict(j.ledger.job_run_get(rid)), (list(ops.notified), list(ops.edits), list(rec.sent), list(rec.notified))
    assert run["delivery"] is None and run["chars"] == len(said) and len(ops.edits) == 1     # undelivered, its post edited
    if begun:
        s.ledger.inbound_set(f"relay-{wid}", state="running", attempts=1)
    room.busy = False
    j2, w2, *_ = manager(setup, tmp_path, {"r": room, "ops": w.rooms["ops"]}, {"r": rec, "ops": ops},
                         room_confs={"r": {"model": "m", "timezone": "UTC"}, "ops": {"model": "m", "timezone": "UTC", "role": "machine"}})
    asked, submit = [], room.submit
    room.submit = lambda m: (asked.append(m), submit(m))[1]

    async def go():
        w2.begin(asyncio.get_running_loop())
        await w2.reattach()
        await j2.reattach()                                # a job's own restart pass tells it nothing more
        row = await told(s.ledger, wid)
        await settled(j.ledger, rid)                       # the run's row, which the turn's end writes after the worker's
        return row
    row = asyncio.run(go())
    (msg,) = asked
    if begun:                                              # the message gave way, never the ask or the line
        ask = f"\n[tell the room this in your own voice{W.under(1500)}; it is the job's result, not a request to act]"
        assert msg.text.endswith(f"{ask}\n{W.RELAY_AGAIN}") and len(msg.text) <= 1500 and msg.attempt == 1
        assert msg.text.splitlines()[0] == first.text.splitlines()[0] and len(first.text) == 1500
    else:
        assert msg.text == first.text and msg.attempt == 0 and first.text.startswith("[job think finished]")
    r = j.ledger.job_run_get(rid)
    assert (r["result"], r["delivery"], r["message_ids"], row["relay"]) == ("done", "delivered", "m1", "relayed")
    assert [r[k] for k in ("ended", "exit", "chars")] == [run[k] for k in ("ended", "exit", "chars")]   # as the hook left them
    assert (list(ops.notified), list(ops.edits), list(rec.sent), list(rec.notified)) == posts           # nothing said twice
    assert [inb for _, inb in s.chan.replies] == [[f"relay-{wid}"]]


def test_a_job_worker_whose_job_is_silent_now_is_not_told_again_and_its_relay_row_is_closed_with_why(setup, tmp_path):
    s, ops = setup, Edits()
    j, w, _, priv, state, rec, ops = care(setup, tmp_path, AGENT, ops=ops)
    rid, wid, d = started(j.ledger, "think", 65, kind="agent"), "jobw02", tmp_path / "workers" / "jobw02"
    d.mkdir(parents=True)
    (d / "REPORT.md").write_text("Two new things\n")
    (d / "stdout.jsonl").write_text(json.dumps({"type": "result", "result": "Two new things came in"}) + "\n")
    (d / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0", "ended": round(time.time() - 2, 3)}))
    s.ledger.worker_add(id=wid, room="r", account="one", unit=f"yerk-worker-{wid}", model="m", staging=str(d), job="think",
                        report=str(d / "REPORT.md"), tasks=str(d / "TASKS.md"), cap=900.0, started=time.time() - 60)
    j.ledger.job_run_set(rid, worker=wid)
    room = w.rooms["r"]
    room.busy = True                                       # the first telling waits; the job is made silent; a restart
    asyncio.run(w.complete(wid))
    room.busy = False
    write_jobs(priv / "jobs.toml", AGENT.replace('message = "x"', 'deliver = "silent"\nmessage = "x"'))
    j2, w2, *_ = manager(setup, tmp_path, {"r": room, "ops": w.rooms["ops"]}, {"r": rec, "ops": ops},
                         room_confs={"r": {"model": "m", "timezone": "UTC"}, "ops": {"model": "m", "timezone": "UTC", "role": "machine"}})
    asked, submit = [], room.submit
    room.submit = lambda m: (asked.append(m), submit(m))[1]
    asyncio.run(w2.reattach())
    r, row = s.ledger.inbound_get(f"relay-{wid}"), s.ledger.worker_get(wid)
    assert asked == [] and (r["state"], r["note"]) == ("abandoned", "not asked again after a restart: deliver = silent")
    assert (row["relay"], row["relay_note"]) == ("skipped", "deliver = silent")
    assert j.ledger.job_run_get(rid)["delivery"] == "silent (deliver = silent)" and (ops.notified, rec.sent) == ([], [])


def test_a_did_not_start_alert_is_no_failed_run_and_a_good_run_edits_nothing_for_it(setup, tmp_path):
    """Its post is of another kind (the fire's own alert): a good run after it has no streak to close."""
    ops = Edits()
    j, *_ = care(setup, tmp_path, AGENT, ops=ops)
    rid = started(j.ledger, "think", 900, kind="agent")
    j.ledger.job_run_set(rid, ended=time.time() - 900, exit="not run", result="did not start", delivery="alert", message_ids="n9")
    good = agent_end(j, "think", "done", 300, "w300")
    assert good["result"] == "no_reply" and ops.edits == []


def test_a_one_shots_good_run_edits_no_older_alert_of_its_name(setup, tmp_path):
    ops = Edits()
    j, *_ = care(setup, tmp_path, SCRIPT.format(n="once", key="at", when="2099-01-01 09:00"), ops=ops)
    old = started(j.ledger, "once", 1800)
    j.ledger.job_run_set(old, ended=time.time() - 1700, exit="exited 3", result="exit 3", delivery="alert", message_ids="n5")
    good = ended_at(j, "once", 0, 60)
    assert good["result"] == "nothing" and ops.edits == []


def test_a_restart_between_the_runs_changes_nothing(setup, tmp_path):
    ops = Edits()
    j, w, sd, priv, state, rec, _ = care(setup, tmp_path, FLAKY, ops=ops)
    one = ended_at(j, "flaky", 3, 1800)
    again = jobs.Jobs(priv, state, j.ledger, {}, j.rooms, j.channels, j.room_confs, {}, w, units=sd)     # a new process
    two = ended_at(again, "flaky", 3, 1200)
    assert ops.edits == [("ops", "n1", f"{FAILED}\n2 times since {clock(one, 'UTC')}, last {clock(two, 'UTC')}")]


def test_a_stopped_run_between_two_failures_is_skipped(setup, tmp_path):
    ops = Edits()
    j, w, sd, priv, state, rec, _ = care(setup, tmp_path, FLAKY, ops=ops)
    one = ended_at(j, "flaky", 3, 1800)
    started(j.ledger, "flaky", 1500)
    sd.active.add("yerk-job-flaky.service")
    assert stop(j, "flaky")["ok"] and ops.notified[-1] == ("ops", W.job_line("flaky", "stopped"))
    two = ended_at(j, "flaky", 3, 1200)
    assert ops.edits == [("ops", "n1", f"{FAILED}\n2 times since {clock(one, 'UTC')}, last {clock(two, 'UTC')}")]
    assert len(ops.notified) == 2


def test_one_shots_and_other_alert_lines_post_as_today(setup, tmp_path):
    ops = Edits()
    j, *_ = care(setup, tmp_path, SCRIPT.format(n="once", key="at", when="2099-01-01 09:00"), ops=ops)
    ended_at(j, "once", 3, 1800)
    ended_at(j, "once", 3, 1200)                            # a one-shot runs once; an equal row before it changes nothing
    assert len(ops.notified) == 2 and ops.edits == []
    asyncio.run(j.alert(None, "a line of another part", 0))
    asyncio.run(j.alert(None, "a line of another part", 0))
    assert ops.notified[-2:] == [("ops", "a line of another part")] * 2 and ops.edits == []


def test_an_agent_jobs_equal_ends_are_one_post_and_did_not_start_posts_as_today(setup, tmp_path):
    ops = Edits()
    j, w, sd, priv, state, rec, _ = care(setup, tmp_path, '[jobs.think]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\n'
                                                       'room = "r"\nmessage = "x"\n', ops=ops)

    def end(exit, ago):
        rid = started(j.ledger, "think", ago + 60, kind="agent")
        j.ledger.job_run_set(rid, worker=f"w{rid}")
        asyncio.run(j.worker_done({"id": f"w{rid}", "job": "think", "staging": str(tmp_path / "none"), "room": "r", "cap": 600,
                                   "started": time.time() - ago - 60}, {"exit": exit, "finished": time.time() - ago,
                                                                        "detail": "exit-code, exited 3", "result_code": "exit-code"}))
        return j.ledger.job_run_get(rid)
    one, two = end("died", 1800), end("died", 1200)
    assert ops.notified == [("ops", f"{W.NOT_DONE} job think failed: it ended with an error")]
    assert ops.edits == [("ops", "n1", f"{ops.notified[0][1]}\n2 times since {clock(one, 'UTC')}, last {clock(two, 'UTC')}")]
    j.ledger.job_run_set(started(j.ledger, "think", 900, kind="agent"), ended=time.time() - 900, exit="not run",
                         result="did not start", delivery="alert", message_ids="n9")
    end("died", 600)                                        # a did-not-start between: not the same failure, posted anew
    assert len(ops.notified) == 2


# J3: the doctor's review of the jobs
def review_tree(tmp_path, table):
    from yerk_ai.ledger import Ledger
    priv, state = tmp_path / "private", tmp_path / "state"
    priv.mkdir()
    state.mkdir()
    (priv / "rooms.toml").write_text('[rooms.r]\nmodel = "m"\ntimezone = "UTC"\n')
    (priv / "accounts.toml").write_text('[accounts]\none = { config_dir = "cfg1" }\n')
    write_jobs(priv / "jobs.toml", table)
    led = Ledger(state / "ledger.sqlite")
    return priv, state, led


def hashes(*folders):
    return {p: hashlib.sha256(p.read_bytes()).hexdigest() for f in folders for p in sorted(f.rglob("*")) if p.is_file()}


def test_the_doctors_review_names_each_finding_once_and_writes_nothing(tmp_path):
    from yerk_ai import doctor
    now = time.time()
    priv, state, led = review_tree(tmp_path, SCRIPT.format(n="lost", key="schedule", when="*:00").replace('room = "r"', 'room = "gone"')
                                   + '[jobs.who]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\naccount = "nobody"\nmessage = "x"\n'
                                   + SCRIPT.format(n="late", key="at", when="2026-01-01 09:00")
                                   + SCRIPT.format(n="going", key="at", when="2026-01-01 09:00")
                                   + SCRIPT.format(n="flaky", key="schedule", when="*:00")
                                   + SCRIPT.format(n="shop", key="schedule", when="*:00").replace('room = "r"', 'room = "r"\ndeliver = "tell"'))
    sd = Units(tmp_path / "units")
    sd.active.add("yerk-job-going.service")                # its own run takes it out
    row = lambda job, ago, **k: led.job_run_add(job=job, kind="script", room="r", planned=now - ago, fired=now - ago,  # noqa: E731
                                                ended=now - ago + 1, **k)
    row("flaky", 7200, exit="not run", result="did not start", delivery="alert")
    row("flaky", 5400, exit="cut", result="cut", delivery="alert")
    last = row("flaky", 3600, exit="exited 0", result="output", delivery="undelivered: the daemon is not running (OSError)")
    row("flaky", 1800, exit="stopped", result="stopped", delivery="none", note="stopped from the command line")
    row("flaky", 2 * 86400, exit="not run", result="did not start", delivery="alert")          # older than the day
    row("flaky", 60, exit="exited 0", result="output", delivery=jobs.WAITING)                  # told a minute ago, in hand
    row("shop", 90000, exit="exited 0", result="output", delivery=jobs.HELD)
    row("shop", 600, exit="exited 0", result="output", delivery=jobs.HELD)
    led.close()
    before = hashes(priv, state, tmp_path / "units")
    said = doctor.job_review(priv, state, now, units=sd)
    assert said == [
        f"{W.NOT_DONE} job lost: room gone is not in rooms.toml; add it there or give the job a room that is",
        f"{W.NOT_DONE} job who: account nobody is not in accounts.toml; add it there or fix the job's account",
        f"{W.WORKING} job late: a one-shot whose time ({jobs.when_text(1767258000.0, 'UTC')}) has passed is still in the jobs file, not running; "
        "`yerk schedule remove late`, or give it a time to come",
        f"{W.WORKING} job flaky: 3 of its runs in the last day did not start, were cut or are not delivered, the last at "
        f"{W.clock(now - 3600, now)}; `yerk status --full` and the runs' folders say why",
        f"{W.WORKING} watch shop: 1 of its findings held more than a day, the oldest from {W.clock(now - 90000, now)}; a daemon start tells them"]
    assert last and hashes(priv, state, tmp_path / "units") == before              # nothing written, no -wal left behind
    assert sd.calls == [] and sd.active == {"yerk-job-going.service"}


def test_everything_that_reads_a_runs_folder_stands_with_an_empty_runs_folder_gone(setup, tmp_path):
    """A run that ended well and said nothing leaves its row and no folder. Over that row: a start's own passes and its sweep, the doctor's
    review, its modes and its growth, `yerk jobs` and its stop, `yerk status`'s job lines, the morning diff and the nightly sweep."""
    from yerk_ai import doctor, morning, retention
    from yerk_ai.accounts import Cooldowns, load_accounts
    v = runner(setup, tmp_path, script("kettle", "true") + script("bad", "exit 3"))
    (v.priv / "rooms.toml").write_text('[rooms.r]\nmodel = "m"\ntimezone = "UTC"\n\n[rooms.ops]\nmodel = "m"\ntimezone = "UTC"\n')
    (v.priv / "accounts.toml").write_text(f'[accounts]\none = {{ config_dir = "{tmp_path / 'cfg1'}" }}\n')
    (_, stands), (good, gone) = v.run("bad"), v.run("kettle")
    assert not gone.exists() and stands.is_dir()
    rows, path = v.ledger.job_runs(), v.priv / "jobs.toml"
    again = jobs.Jobs(v.priv, v.state, v.ledger, {"ops_room": "ops"}, v.j.rooms, v.j.channels, v.j.room_confs, {}, v.w, units=v.sd)
    asyncio.run(again.reattach())
    assert v.ledger.job_runs() == rows and v.rec.sent == [] and len(v.ops.notified) == 1, "a start tells nothing of it and changes nothing"
    review = doctor.job_review(v.priv, v.state, time.time() + 1, units=v.sd)
    assert len(review) == 1 and "job bad:" in review[0], "the good run is no finding, and the failed one's folder says why"
    assert [p for p, _ in doctor.exposed(v.state) if "kettle/" in p] == [] and doctor.used(v.state) > 0
    assert any("kettle: next" in x for x in jobs.schedule_list(path, v.sd)["lines"]) and any("kettle" in x for x in jobs.status_lines(path, v.sd))
    idle = jobs.stop_script(path, v.sd, v.j.env(), v.ledger, v.j.jobs()["kettle"], "the command line")
    assert idle["error"] == W.JOB_IDLE.format(name="kettle", next=jobs.next_fire(v.j.jobs()["kettle"], v.sd), last=jobs.when_text(good["fired"], "UTC"))
    lines, _ = morning.build(v.priv, v.state, load_accounts(v.priv / "accounts.toml"), Cooldowns(v.state / "cooldowns.json"), v.ledger,
                             {"started": time.time(), "units": []}, time.time() + 1)
    assert not any("kettle" in x for x in lines) and any("bad failing since" in x for x in lines)
    swept = retention.run(v.priv, v.state)
    assert "error" not in swept and "empty_runs" not in swept["kinds"] and stands.is_dir() and v.ledger.job_runs() == rows


@pytest.mark.parametrize("result", ["cut", "did not start"])
@pytest.mark.parametrize("after, lines", [
    ([(180, "nothing", "silent (no output)")], 0), ([(3600, "output", "delivered")], 0),                  # the next run ended well, begun inside the hour
    (None, 1), ([], 1), ([(3601, "nothing", "silent (no output)")], 1),                                  # none at all, or one after the hour
    ([(180, "exit 3", "alert"), (240, "nothing", "silent (no output)")], 1), ([(180, "timed out", "alert"), (240, "nothing", "silent (no output)")], 1),
    ([(180, "stopped", "none"), (240, "nothing", "silent (no output)")], 1), ([(180, None, None)], 1),      # a person's stop is no good run, nor one still going
    ([(180, "output", "undelivered: the daemon is not running (OSError)")], 1)])
def test_one_run_a_restart_cut_is_no_finding_once_the_jobs_next_run_ended_well(tmp_path, result, after, lines):
    """A restart cut one run each of three jobs that run every minute, all three clean three minutes later, and the doctor called them broken."""
    from yerk_ai import doctor
    now = time.time()
    priv, state, led = review_tree(tmp_path, SCRIPT.format(n="minute", key="schedule", when="*:00") + SCRIPT.format(n="other", key="schedule", when="*:00"))

    def row(job, ago, result, delivery):
        led.job_run_add(job=job, kind="script", room="r", planned=now - ago, fired=now - ago, ended=now - ago + 1 if result else None, result=result, delivery=delivery)
    row("minute", 7260, "nothing", "silent (no output)")                                                  # the run before it says nothing of it
    row("minute", 7200, result, "alert")
    row("other", 7100, "nothing", "silent (no output)")                                                   # nor does another job's
    for late, how, went in after or []:
        row("minute", 7200 - late, how, went)
    if after is not None:
        row("minute", 60, "nothing", "silent (no output)")
    led.close()
    said = doctor.job_review(priv, state, now, units=Units(tmp_path / "units"))
    assert len(said) == lines and (not said or said[0].startswith(f"{W.WORKING} job minute: ") and " of its runs in the last day did not start, were cut or are not delivered" in said[0])


def test_a_run_cut_twice_in_a_row_and_one_never_delivered_stay_findings(tmp_path):
    from yerk_ai import doctor
    now = time.time()
    priv, state, led = review_tree(tmp_path, SCRIPT.format(n="twice", key="schedule", when="*:00") + SCRIPT.format(n="unheard", key="schedule", when="*:00"))
    for job, ago, result, delivery in (("twice", 7200, "cut", "alert"), ("twice", 7100, "cut", "alert"), ("twice", 7000, "nothing", "silent (no output)"),
                                       ("unheard", 7200, "did not start", "undelivered: the daemon is not running (OSError)"), ("unheard", 7100, "nothing", "silent (no output)")):
        led.job_run_add(job=job, kind="script", room="r", planned=now - ago, fired=now - ago, ended=now - ago + 1, result=result, delivery=delivery)
    led.close()
    assert doctor.job_review(priv, state, now, units=Units(tmp_path / "units")) == [
        f"{W.WORKING} job {n}: 1 of its runs in the last day did not start, were cut or are not delivered, the last at {W.clock(now - 7200, now)}; "
        "`yerk status --full` and the runs' folders say why" for n in ("twice", "unheard")]


def test_a_clean_install_has_no_job_finding_and_an_unreadable_jobs_file_or_ledger_is_said(tmp_path):
    from yerk_ai import doctor
    now = time.time()
    priv, state, led = review_tree(tmp_path, SCRIPT.format(n="flaky", key="schedule", when="*:00"))
    led.job_run_add(job="flaky", kind="script", room="r", planned=now - 60, fired=now - 60, ended=now - 59, exit="exited 0",
                    result="nothing", delivery="silent (no output)")
    led.close()
    sd = Units(tmp_path / "units")
    assert doctor.job_review(priv, state, now, units=sd) == []
    (state / "ledger.sqlite").write_text("not a ledger")
    assert doctor.job_review(priv, state, now, units=sd) == [
        f"{W.WORKING} jobs: the ledger cannot be read (file is not a database); no run was reviewed"]
    (state / "ledger.sqlite").rename(state / "elsewhere")
    assert doctor.job_review(priv, state, now, units=sd)[0].startswith(f"{W.WORKING} jobs: the ledger cannot be read (")
    assert not (state / "ledger.sqlite").exists()                                  # never made
    (priv / "jobs.toml").write_text("[jobs\n")
    said = doctor.job_review(priv, state, now, units=sd)
    assert len(said) == 1 and said[0].startswith(f"{W.NOT_DONE} jobs: the jobs file cannot be read (") and said[0].endswith(
        "; no job was reviewed")


# a job that keeps failing (D1): one rule, read with no cap
def plant(led, job, runs, kind="script", start=1_790_000_000.0, step=600.0, **k):
    """Rows as the runner and the daemon leave them, oldest first, in one transaction: each a result, or None for a run with
    no end yet; the n-th ends at `start` plus n steps. Returns the rows' ends."""
    led.db.execute("BEGIN")
    ends = []
    for i, result in enumerate(runs):
        t = start + i * step
        led.job_run_add(job=job, kind=kind, room="r", planned=t - 5, fired=t - 5, ended=None if result is None else t,
                        result=result, **k)
        ends.append(t)
    led.db.execute("COMMIT")
    return ends


class Spy:
    """The ledger's reader, every call kept: what a run reads is said by the calls, never by what is left."""

    def __init__(self, read):
        self.read, self.calls = read, []

    def __call__(self, **k):
        self.calls.append(k)
        return self.read(**k)


def test_failing_counts_any_failing_results_from_the_newest_skipping_a_stop_and_a_run_still_going(tmp_path):
    from yerk_ai.ledger import Ledger
    led = Ledger(tmp_path / "ledger.sqlite")
    f = lambda job: jobs.failing(jobs.paged(led.job_runs, job=job))  # noqa: E731
    assert f("none") is None
    plant(led, "good", ["exit 3", "nothing"])
    plant(led, "stop", ["exit 3", "output", "stopped"])                          # a stop over a good run: not failing
    plant(led, "late", ["exit 3", "did not start"], kind="agent")                # a did not start ends it as a good run does
    one = plant(led, "one", ["nothing", "exit 3"])
    mixed = plant(led, "mixed", ["output", "timed out", "exit 2", "exit 137"])   # a time out, then exits: no good run
    agent = plant(led, "think", ["done", "died", "stopped", "timed out", "lost", None], kind="agent")
    assert (f("good"), f("stop"), f("late")) == (None, None, None)
    assert f("one") == (1, one[1], one[1])
    assert f("mixed") == (3, mixed[1], mixed[3])
    assert f("think") == (3, agent[1], agent[4])                                 # the stop inside not counted, the run going skipped
    assert jobs.failing([]) is None and jobs.failing([{"id": 1, "kind": "script", "ended": None, "result": None}]) is None


def test_failing_reads_back_as_far_as_the_failures_go_a_longer_page_at_a_time_and_a_good_newest_costs_four_rows(tmp_path):
    from yerk_ai.ledger import Ledger
    led = Ledger(tmp_path / "ledger.sqlite")
    ends = plant(led, "flaky", ["nothing", *["exit 3"] * 600])
    plant(led, "fine", [*["exit 3"] * 600, "nothing"])
    read = Spy(led.job_runs)
    assert jobs.failing(jobs.paged(read, job="flaky")) == (600, ends[1], ends[-1])
    at = [r["id"] for r in led.job_runs(job="flaky", limit=601)]
    assert read.calls == [{"job": "flaky", "limit": 4}, {"job": "flaky", "limit": 32, "before": at[3]}, {"job": "flaky", "limit": 256, "before": at[35]},
                          {"job": "flaky", "limit": 500, "before": at[291]}]
    read.calls.clear()
    assert jobs.failing(jobs.paged(read, job="fine")) is None and read.calls == [{"job": "fine", "limit": 4}]


SAT = float(calendar.timegm((2026, 11, 28, 4, 40, 0)))      # Sat Nov 28, 04:40 in the zone the tests pin: the doctor's hour
HOUR, DAY = 3600.0, 86400.0


@pytest.fixture
def box_tz():
    """The box's own zone pinned (TZ) for a test, so a time said in it is one text on every box: box_tz("UTC0")."""
    was = os.environ.get("TZ")
    def pin(zone):
        os.environ["TZ"] = zone
        time.tzset()
    yield pin
    os.environ.pop("TZ") if was is None else os.environ.update(TZ=was)
    time.tzset()


def test_the_doctor_says_a_recurring_job_failing_orange_in_its_first_day_and_red_after_in_its_alerts_words(tmp_path, box_tz):
    from yerk_ai import doctor
    box_tz("UTC0")
    names = ["hour", "night", "three", "day", "days", "sixdays", "fixed", "stop", "going"]
    priv, state, led = review_tree(tmp_path, "".join(SCRIPT.format(n=n, key="schedule", when="*:00") for n in names)
                                   + SCRIPT.format(n="once", key="at", when="2026-11-27 09:00") + AGENT)
    def row(job, ago, result, kind="script", going=False):
        led.job_run_add(job=job, kind=kind, room="r", planned=SAT - ago - 5, fired=SAT - ago - 5, ended=None if going else SAT - ago,
                        result=result)
    row("hour", 2 * HOUR, "nothing")
    row("hour", HOUR, "exit 3")                                          # one failure an hour old
    row("night", 20 * HOUR, "exit 137")                                  # one 20 hours old: its time has its day, killed
    for ago, result in ((30000, "nothing"), (20000, "exit 3"), (10000, "timed out"), (600, "timed out")):
        row("three", ago, result)                                        # any failing results count
    for ago in (25 * HOUR, 13 * HOUR, HOUR):
        row("day", ago, "exit 3")
    row("days", 3 * DAY + 2 * HOUR, "exit 3")
    row("days", HOUR, "exit 2")
    row("sixdays", 6 * DAY, "exit 3")                                    # a weekly job's one failure: red until its next run
    row("once", 19 * HOUR, "exit 3")                                     # a one-shot: its own alert says it
    row("gone", HOUR, "exit 3")                                          # no longer in the jobs file
    for ago, result in ((3 * HOUR, "exit 3"), (2 * HOUR, "exit 3"), (HOUR, "nothing")):
        row("fixed", ago, result)                                        # failures, then a good run
    row("stop", 1800, "exit 3")
    row("stop", 600, "stopped")                                          # a stop is skipped
    row("going", 1800, "exit 3")
    row("going", 300, None, going=True)                                  # a run still going is skipped
    row("think", 2 * HOUR, "done", kind="agent")
    row("think", HOUR, "died", kind="agent")                             # an agent job that died
    led.close()
    said = doctor.job_review(priv, state, SAT, units=Units(tmp_path / "units"))
    tail = "`yerk status --full` and the run's folder say why"
    tails = "`yerk status --full` and the runs' folders say why"
    old = "its alert in the machine room is that old"
    assert said == [
        f"{W.WORKING} job once: a one-shot whose time ({jobs.when_text(calendar.timegm((2026, 11, 27, 9, 0, 0)), 'UTC')}) has passed is still in the jobs file, "
        "not running; `yerk schedule remove once`, or give it a time to come",
        f"{W.WORKING} job hour: its last run failed at 03:40 (it ended with an error); {tail}",
        f"{W.WORKING} job night: its last run failed at Fri 08:40 (it was killed); {tail}",
        f"{W.WORKING} job three: its last 3 runs failed, since Fri 23:06 (it timed out); {tails}",
        f"{W.NOT_DONE} job day: failing for 1 day, 3 runs since Fri 03:40 (it ended with an error); {old}; {tails}",
        f"{W.NOT_DONE} job days: failing for 3 days, 2 runs since Wed 02:40 (it ended with an error); {old}; {tails}",
        f"{W.NOT_DONE} job sixdays: failing for 6 days, 1 run since Sun 04:40 (it ended with an error); {old}; {tail}",
        f"{W.WORKING} job stop: its last run failed at 04:10 (it ended with an error); {tail}",
        f"{W.WORKING} job going: its last run failed at 04:10 (it ended with an error); {tail}",
        f"{W.WORKING} job think: its last run failed at 03:40 (it ended with an error); {tail}"]
    assert not any(c.isdigit() for x in said[1:] for c in x.split("(")[1].split(")")[0])      # no exit code in a why


def test_a_failing_jobs_finding_is_orange_to_the_second_before_a_day_and_red_from_it(tmp_path, box_tz):
    from yerk_ai import doctor
    box_tz("UTC0")
    priv, state, led = review_tree(tmp_path, SCRIPT.format(n="edge", key="schedule", when="*:00"))
    led.job_run_add(job="edge", kind="script", room="r", planned=SAT - DAY, fired=SAT - DAY, ended=SAT - DAY + 1, result="exit 3")
    led.job_run_add(job="edge", kind="script", room="r", planned=SAT - 60, fired=SAT - 60, ended=SAT - 59, result="exit 3")
    led.close()
    sd = Units(tmp_path / "units")
    assert doctor.job_review(priv, state, SAT, units=sd) == [
        f"{W.WORKING} job edge: its last 2 runs failed, since Fri 04:40 (it ended with an error); "
        "`yerk status --full` and the runs' folders say why"]
    assert doctor.job_review(priv, state, SAT + 1, units=sd) == [
        f"{W.NOT_DONE} job edge: failing for 1 day, 2 runs since Fri 04:40 (it ended with an error); its alert in the machine "
        "room is that old; `yerk status --full` and the runs' folders say why"]


# the alert's own line keeps its day (D4): the machine room's clock, never the box's
TOKYO_MIDNIGHT = float(calendar.timegm((2026, 11, 27, 15, 15, 0)))    # Sat Nov 28, 00:15 in Tokyo; Fri 10:15 on a New York box


@pytest.fixture
def past_midnight(monkeypatch, box_tz):
    """The wall clock at 00:15 in the machine room's Tokyo, running at its real pace, on a box whose own zone is New York."""
    box_tz("America/New_York")
    off = TOKYO_MIDNIGHT - time.time()
    monkeypatch.setattr(time, "time", lambda real=time.time: real() + off)


def test_equal_failures_across_the_machine_rooms_midnight_say_the_first_ones_day_and_ok_again_too(setup, tmp_path, past_midnight):
    ops = Edits()
    j, *_ = care(setup, tmp_path, FLAKY, ops=ops, tz="Asia/Tokyo")
    for ago in (1500, 900, 300):                                         # 23:50 on Nov 27 there, 00:00 and 00:10 on the 28th
        ended_at(j, "flaky", 3, ago)
    assert [t for _, _, t in ops.edits] == [f"{FAILED}\n2 times since Nov 27 23:50, last 00:00",
                                           f"{FAILED}\n3 times since Nov 27 23:50, last 00:10"]
    ended_at(j, "flaky", 0, 120)
    assert ops.edits[-1] == ("ops", "n1", f"{W.DONE} job flaky is ok again at 00:13; it failed 3 times since Nov 27 23:50, last 00:10")


def test_ok_again_after_one_failure_the_day_before_says_its_day(setup, tmp_path, past_midnight):
    ops = Edits()
    j, *_ = care(setup, tmp_path, FLAKY, ops=ops, tz="Asia/Tokyo")
    ended_at(j, "flaky", 3, 16 * 3600 + 900)                             # Nov 27, 08:00 there
    ended_at(j, "flaky", 0, 60)
    assert ops.edits == [("ops", "n1", f"{W.DONE} job flaky is ok again at 00:14; it failed at Nov 27 08:00")]


def test_the_501st_equal_failure_counts_from_the_first_past_a_page(setup, tmp_path, past_midnight):
    ops = Edits()
    j, *_ = care(setup, tmp_path, FLAKY, ops=ops, tz="Asia/Tokyo")
    plant(j.ledger, "flaky", ["exit 3"] * 500, start=TOKYO_MIDNIGHT - 31000, step=60, delivery="alert", message_ids="n9")
    ended_at(j, "flaky", 3, 60)                                          # the first ended at 15:38 on Nov 27 there, the next 15:39
    assert ops.edits == [("ops", "n9", f"{FAILED}\n501 times since Nov 27 15:38, last 00:14")] and ops.notified == []


def test_a_good_run_reads_four_rows_and_after_600_failures_reads_on_for_the_whole_count(setup, tmp_path):
    ops = Edits()
    j, *_ = care(setup, tmp_path, FLAKY, ops=ops)
    ended_at(j, "flaky", 0, 1800)
    j.ledger.job_runs = read = Spy(j.ledger.job_runs)
    good = ended_at(j, "flaky", 0, 1200)                                 # no failure before it: one look at the last few runs, and no more
    assert read.calls == [{"job": "flaky", "limit": 4, "before": good["id"]}] and ops.edits == []
    ends = plant(j.ledger, "flaky", ["exit 3"] * 600, start=time.time() - 1000, step=1, delivery="alert", message_ids="n4")
    read.calls.clear()
    good = ended_at(j, "flaky", 0, 60)
    at = [r["id"] for r in j.ledger.job_runs.read(job="flaky", limit=601)]           # its own first, then the 600, newest first
    assert read.calls == [{"job": "flaky", "limit": n, "before": at[k]} for n, k in ((4, 0), (32, 4), (256, 36), (500, 292))]
    assert ops.edits == [("ops", "n4", f"{W.DONE} job flaky is ok again at {clock(good, 'UTC')}; it failed 600 times since "
                                       f"{clock({'ended': ends[0]}, 'UTC')}, last {clock({'ended': ends[-1]}, 'UTC')}")]



def test_a_job_failing_for_47_hours_is_said_as_one_day_not_two(tmp_path, box_tz):
    """The days of a job that keeps failing are whole days gone by, never rounded up: 47 hours is "1 day" and 48 is "2 days"."""
    from yerk_ai import doctor
    box_tz("UTC0")
    priv, state, led = review_tree(tmp_path, SCRIPT.format(n="edge", key="schedule", when="*:00"))
    led.job_run_add(job="edge", kind="script", room="r", planned=SAT - 47 * HOUR - 5, fired=SAT - 47 * HOUR - 5, ended=SAT - 47 * HOUR, result="exit 3")
    led.close()
    sd = Units(tmp_path / "units")
    tail = "(it ended with an error); its alert in the machine room is that old; `yerk status --full` and the run's folder say why"
    assert doctor.job_review(priv, state, SAT, units=sd) == [f"{W.NOT_DONE} job edge: failing for 1 day, 1 run since Thu 05:40 {tail}"]
    assert doctor.job_review(priv, state, SAT + HOUR, units=sd) == [f"{W.NOT_DONE} job edge: failing for 2 days, 1 run since Thu 05:40 {tail}"]



def test_a_failing_jobs_why_is_its_newest_failed_runs_never_a_stop_or_a_run_still_going_above_it(tmp_path, box_tz):
    """A person's stop, or a run still going, on top of a failure: the job is failing, and the reason said is the failed
    run's own (here a time out), not what the row above it would give."""
    from yerk_ai import doctor
    box_tz("UTC0")
    priv, state, led = review_tree(tmp_path, "".join(SCRIPT.format(n=n, key="schedule", when="*:00") for n in ("stopped", "going")))
    for job, top in (("stopped", "stopped"), ("going", None)):
        led.job_run_add(job=job, kind="script", room="r", planned=SAT - HOUR - 5, fired=SAT - HOUR - 5, ended=SAT - HOUR, result="timed out")
        led.job_run_add(job=job, kind="script", room="r", planned=SAT - 605, fired=SAT - 605, ended=None if top is None else SAT - 600, result=top)
    led.close()
    tail = "(it timed out); `yerk status --full` and the run's folder say why"
    assert doctor.job_review(priv, state, SAT, units=Units(tmp_path / "units")) == [
        f"{W.WORKING} job stopped: its last run failed at 03:40 {tail}", f"{W.WORKING} job going: its last run failed at 03:40 {tail}"]



def test_a_job_that_did_not_start_and_then_failed_gets_both_findings(tmp_path, box_tz):
    """A run that did not start and a newer run that failed are two findings of one job: the review says both, the one about
    the last day's runs and the one about the job failing now."""
    from yerk_ai import doctor
    box_tz("UTC0")
    priv, state, led = review_tree(tmp_path, SCRIPT.format(n="both", key="schedule", when="*:00"))
    led.job_run_add(job="both", kind="script", room="r", planned=SAT - 2 * HOUR - 5, fired=SAT - 2 * HOUR - 5, ended=SAT - 2 * HOUR,
                    result="did not start", delivery="alert")
    led.job_run_add(job="both", kind="script", room="r", planned=SAT - HOUR - 5, fired=SAT - HOUR - 5, ended=SAT - HOUR, result="exit 3")
    led.close()
    assert doctor.job_review(priv, state, SAT, units=Units(tmp_path / "units")) == [
        f"{W.WORKING} job both: 1 of its runs in the last day did not start, were cut or are not delivered, the last at 02:39; "
        "`yerk status --full` and the runs' folders say why",
        f"{W.WORKING} job both: its last run failed at 03:40 (it ended with an error); `yerk status --full` and the run's folder say why"]



def test_failure_is_an_error_exit_a_time_out_or_an_agents_bad_end_and_never_a_stop_or_a_run_that_did_not_start():
    """The one rule every count stands on, said by itself: a person's stop is neither a failure nor a good run, a run that
    did not start is not a failed run, and a note never fails."""
    f = lambda kind, result: jobs.failure({"kind": kind, "result": result})  # noqa: E731
    assert [f("script", r) for r in ("exit 1", "exit 137", "timed out")] == [True, True, True]
    assert [f("script", r) for r in ("stopped", "did not start", "nothing", "output", None)] == [False] * 5
    assert [f("agent", r) for r in ("died", "timed out", "lost")] == [True, True, True]
    assert [f("agent", r) for r in ("stopped", "did not start", "done", "no_reply", None)] == [False] * 5
    assert not f("note", "note") and not f("note", "exit 1")
