"""A1 to A8: an agent job's line on its account's week (`week_under`). A run starts only while the weekly meter of the account it
would run on reads under the line, as the status card reads it (status.reading over the stream's reading and the kept one, no
new ask), from a reading under 30 minutes old; else its run is held, not started, and the machine room told once a streak,
never a room with people; the next fire tries again. The daemon's own Jobs, the owner's job as `yerk schedule add` writes it
(stamped with who its room answers) on fake timers, and the timer's step (jobs.run) handing each run over. Every room, person,
account and job here is made up; A2 and A7 are guards, green before the line was built (the job then set without it).
A9 to A15: the line read again at the worker's launch, on every road to its unit (its account busy, the PC held, a restart,
the start's own launch); A14 and A15 are guards.
A16 to A23: the line a run fires under kept on its own row and read at its launch with that of the file's job of its name, kind
and room now, the lowest, so a run whose job left the file (a one-shot taken out once its start answered, a job removed) or
changed while it waited is read too; A23 is a guard."""
import asyncio
import dataclasses
import hashlib
import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from test_jobs import EVERY, FakeSystemd, Rec, retried, unheard, write_jobs
from test_people_workers import assert_held, go, job_fire, machine, people
from test_workers import Busy, setup  # noqa: F401  (the worker fixture the retry's manager takes)

from yerk_ai import cli, hold, jobs, ledger, usage, words, workers
from yerk_ai.daemon import Yerkd
from yerk_ai.jobs import JobError, make_job

DAY = 86400.0
NEXT = datetime(2031, 3, 4, 5, 6, tzinfo=timezone.utc).timestamp()     # the job's timer's next fire, a made-up time
WIDE = "apply-" + "x" * 54                                             # the widest name a job takes (60)
AGENT = {"kind": "agent", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "Apply for the posts."}


def kept(p, **weeks):
    """Each account's kept reading in <state>/usage.json, as the daemon's keeper writes it: name=(percent of its week, minutes old)."""
    now = time.time()
    (p.state / usage.FILE).write_text(json.dumps({n: {"seven_day": {"pct": float(pct), "resets": now + 3 * DAY}, "at": now - age * 60,
                                                      "source": "live"} for n, (pct, age) in weeks.items()}))


def lined(tmp_path, monkeypatch, name="apply", line=70, room="family-room", when="*:00", **fields):
    """The people layout (test_people_workers: the owner's work-room, the machine room here, and family-room, a room with people
    and walls of its own), and the owner's agent job `name` for `room` as `yerk schedule add` writes it, stamped with who the
    room answers, `line` its week_under (left out where the code has no such key: the guards run there too)."""
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    j = p.y.jobs
    j.units = FakeSystemd(tmp_path / "units")
    under = {"week_under": line} if "week_under" in jobs.KEYS else {}
    out = jobs.schedule_add(j.path, j.units, j.env(), name, "agent", when, "Apply for the posts.", room, "UTC",
                            made=p.y.workers.answering(room), **fields, **under)
    assert out["ok"], out
    j.units.next[f"{jobs.UNIT}{name}.timer"] = NEXT
    return p, ops, fam


def started(p, run):
    """The worker row of a run that started one; {} for none."""
    return p.y.ledger.worker_get(str(run["worker"] or "")) or {}


@pytest.mark.parametrize("pct", [72, 70, 100])
def test_a1_a_job_whose_accounts_week_reads_at_or_past_its_line_starts_no_worker_and_the_machine_room_alone_is_told(tmp_path, monkeypatch, pct):
    p, ops, fam = lined(tmp_path, monkeypatch, WIDE, account="a0")
    kept(p, a0=(pct, 29))
    rc, run = job_fire(p, tmp_path, WIDE)
    assert not run["worker"] and p.units.calls == [], f"a worker started at {pct}% of a week whose line is 70%"
    assert assert_held(run, words.JOB_WEEK_PAST) and rc == 0 and words.JOB_WEEK_PAST == "held: its account's week reads past the job's line"
    line = f"job {WIDE}: not started, a0 reads {pct}% of its week, its line is 70%; next try Mar 4 05:06"
    assert ops.notified == [("work-room", line)] and len(line) <= jobs.ALERT_MAX
    assert fam.notified == fam.sent == [] and ops.sent == [], "the job's room was told of its account's week"


def test_a2_the_same_job_at_69_percent_starts_its_worker_on_that_account(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    kept(p, a0=(69, 29))
    rc, run = job_fire(p, tmp_path, "apply")
    row = started(p, run)
    assert rc == 0 and row.get("account") == "a0" and row.get("room") == "family-room" and len(p.units.calls) == 1, run
    assert ops.notified == [] and fam.notified == []


@pytest.mark.parametrize("case", ["none", "31_minutes_old", "reset_passed"])
def test_a3_no_reading_a_reading_31_minutes_old_or_a_week_whose_reset_passed_starts_no_worker(tmp_path, monkeypatch, case):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    now = time.time()
    if case == "31_minutes_old":
        kept(p, a0=(10, 31))
    if case == "reset_passed":            # a stream's reading a minute old (meters.json), its week's reset passed: read whole
        (p.state / "meters.json").write_text(json.dumps({"a0": {"at": now - 60, "source": "stream",
                                                                "seven_day": {"pct": 10.0, "resets": now - 60}}}))
    rc, run = job_fire(p, tmp_path, "apply")
    assert not run["worker"] and p.units.calls == [], f"{case}: a worker started with no reading of its account's week"
    assert assert_held(run, words.JOB_WEEK_NONE) and words.JOB_WEEK_NONE == "held: its account's week has no reading"
    line = "job apply: not started, a0 has no reading of its week from the last 30 minutes, its line is 70%; next try Mar 4 05:06"
    assert ops.notified == [("work-room", line)] and fam.notified == fam.sent == []


def test_a4_with_no_account_named_the_first_account_under_the_line_runs_it_and_none_when_every_one_is_past(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch)
    kept(p, a0=(80, 5), a1=(20, 5))
    rc, run = job_fire(p, tmp_path, "apply")
    row = started(p, run)
    assert row.get("account") == "a1", f"the job ran on {row.get('account')}, whose week reads past its line, or on none"
    assert ops.notified == [] and len(p.units.calls) == 1
    go(p.y.workers.complete(row["id"]))                    # its end (no record here: its own alert, not the line's)
    kept(p, a0=(80, 5), a1=(75, 5))
    n = len(ops.notified)
    rc, run = job_fire(p, tmp_path, "apply")
    assert assert_held(run, words.JOB_WEEK_PAST) and len(p.units.calls) == 1, "a worker started with every account past its line"
    assert ops.notified[n:] == [("work-room", "job apply: not started, a0 reads 80% of its week, its line is 70%; next try Mar 4 05:06")]


def test_a5_skips_in_a_row_are_told_once_and_a_started_run_between_them_tells_the_next_again(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    kept(p, a0=(72, 5))
    line = "job apply: not started, a0 reads 72% of its week, its line is 70%; next try Mar 4 05:06"
    first, second = job_fire(p, tmp_path, "apply")[1], job_fire(p, tmp_path, "apply")[1]
    assert assert_held(first, words.JOB_WEEK_PAST) and assert_held(second, words.JOB_WEEK_PAST)
    assert ops.notified == [("work-room", line)], "a second skip in a row was told again"
    kept(p, a0=(40, 5))
    third = job_fire(p, tmp_path, "apply")[1]
    assert third["worker"] and ops.notified == [("work-room", line)], third
    go(p.y.workers.complete(third["worker"]))              # its end (no record here: its own alert, not the line's)
    kept(p, a0=(72, 5))
    n = len(ops.notified)
    fourth = job_fire(p, tmp_path, "apply")[1]
    assert assert_held(fourth, words.JOB_WEEK_PAST) and ops.notified[n:] == [("work-room", line)], "a skip after a started run was not told"
    assert [x for x in ops.notified if x[1] == line] == [("work-room", line)] * 2
    assert fam.notified == fam.sent == [] and len(p.units.calls) == 1


ONE_TO_99 = "`week_under` must be a whole number from 1 to 99: the percent of its account's week a run starts under"


@pytest.mark.parametrize("value", [0, 100, "70%", True, "70", 70.0, -1])
def test_a6_a_line_that_is_not_a_whole_number_from_1_to_99_is_refused_in_one_line_naming_the_key(value):
    with pytest.raises(JobError) as e:
        make_job("apply", {**AGENT, "week_under": value})
    assert str(e.value) == ONE_TO_99


def test_a6_a_script_or_a_note_job_with_a_line_is_refused_naming_the_key_and_an_agent_job_takes_1_to_99():
    when = {"schedule": "*:00", "tz": "UTC", "room": "r", "week_under": 70}
    for raw, said in (({"kind": "script", "command": "true", **when}, "a script job runs with no account, so no week to read; `week_under` "
                       "is for agent jobs"),
                      ({"kind": "note", "message": "x", **when}, "a note runs nothing, so it takes no `week_under`: its `message` is "
                       "what its room is told")):
        with pytest.raises(JobError) as e:
            make_job("apply", raw)
        assert str(e.value) == said, raw["kind"]
    assert [make_job("apply", {**AGENT, "week_under": n}).week_under for n in (1, 99)] == [1, 99]
    assert make_job("apply", AGENT).week_under == 0 and "week_under" in jobs.KEYS


def schedule(tmp_path, monkeypatch):
    """`yerk schedule add` on a scratch install (one room, `r`, fake timers): the jobs file, the state folder, the fake units."""
    priv, state = tmp_path / "private", tmp_path / "state"
    state.mkdir()
    path, sd = write_jobs(priv / jobs.FILE, ""), FakeSystemd(tmp_path / "units")
    monkeypatch.setattr(jobs, "Systemd", lambda: sd)
    monkeypatch.setattr(cli, "rooms", lambda p: {"r": {"timezone": "UTC"}})
    return path, state, sd, ["--when", "*:0/45", "--what", "look", "--room", "r", "--private", str(priv), "--state", str(state)]


@pytest.mark.parametrize("value", ["0", "100"])
def test_a6_yerk_schedule_add_refuses_a_line_out_of_1_to_99_in_one_line_naming_the_key_and_writes_nothing(tmp_path, monkeypatch, capsys, value):
    path, state, sd, rest = schedule(tmp_path, monkeypatch)
    assert cli.main(["schedule", "add", "apply", "--week-under", value, *rest]) == 1
    assert capsys.readouterr().err == ONE_TO_99 + "\n" and "apply" not in path.read_text() and sd.ours() == []


def test_a7_an_agent_job_without_a_line_starts_whatever_its_account_reads(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    kept(p, a0=(100, 5), a1=(100, 5))
    rc, run = job_fire(p, tmp_path, "recipes")
    assert started(p, run).get("account") == "a0" and rc == 0 and ops.notified == [], run


@pytest.mark.parametrize("edit", ["line", "account"])
def test_a8_yerk_schedule_add_writes_the_line_and_an_edit_of_it_alone_in_place_is_a_new_taking_as_an_accounts_is(tmp_path, monkeypatch, capsys, edit):
    path, state, sd, rest = schedule(tmp_path, monkeypatch)
    assert cli.main(["schedule", "add", "apply", "--account", "a0", "--week-under", "70", *rest]) == 0, capsys.readouterr()
    assert "\nweek_under = 70\n" in path.read_text() and jobs.load(path)[0]["apply"].week_under == 70
    gen0, fp0 = jobs.taken(state, "apply"), jobs.held(state, "apply")
    old, new = ("week_under = 70", "week_under = 60") if edit == "line" else ('account = "a0"', 'account = "a1"')
    path.write_text(path.read_text().replace(old, new))                # the owner's hand: that line alone, in place
    p, _ = jobs.sync(path, sd, jobs.env_for(path.parent, state))
    assert "apply" in p.unchanged, "the road was not driven: its timer changed"
    assert jobs.taken(state, "apply") not in ("", gen0) and jobs.held(state, "apply") not in ("", fp0), f"an edit of its {edit} kept its taking"


def test_a8_a_job_without_a_line_holds_the_fingerprint_it_held_before_the_key_so_no_taking_is_renewed_by_the_upgrade():
    """A guard: the fingerprint of a job with no line is the one taken over the ten keys before the line was a key."""
    ten = ("kind", "room", "payload", "deliver", "cap", "account", "model", "effort", "addons", "wakes")
    for raw in (AGENT, {**AGENT, "account": "a0", "cap": 20}):
        job = make_job("apply", raw)
        assert jobs.fingerprint(job) == hashlib.sha256(json.dumps([[k, getattr(job, k)] for k in ten]).encode()).hexdigest()[:16]


def test_a_run_no_daemon_took_kept_before_the_line_was_a_key_is_retried_as_before(setup, tmp_path, monkeypatch):  # noqa: F811
    """A guard: a run's kept job (job.json) written before the line was a key, so without it, is its job as it was."""
    s, j, sd, priv, state, ops, briefs = retried(setup, tmp_path, monkeypatch)
    r = unheard(s, priv, state, sd, EVERY)
    kept_job = Path(r["folder"]) / jobs.KEPT
    kept_job.write_text(json.dumps({k: v for k, v in json.loads(kept_job.read_text()).items() if k != "week_under"}))
    asyncio.run(j.reattach())
    assert len(briefs) == 1 and ops.notified == [], ops.notified
    assert s.ledger.job_run_get(r["id"])["note"] == "retried at a daemon start"


def test_a_one_shot_held_by_its_line_is_spent_as_a_one_shot_that_fired_and_the_line_says_so(tmp_path, monkeypatch):
    """D8: a one-shot whose run its line held leaves the file as a one-shot that fired; its row reads the hold."""
    p, ops, fam = lined(tmp_path, monkeypatch, "once", when="2099-01-03 10:00", account="a0")
    kept(p, a0=(72, 5))
    rc, run = job_fire(p, tmp_path, "once")
    assert assert_held(run, words.JOB_WEEK_PAST) and rc == 0 and p.units.calls == [] and "once" not in p.y.jobs.jobs()
    assert ops.notified == [("work-room", "job once: not started, a0 reads 72% of its week, its line is 70%; a one-shot, so it is not "
                                          "tried again")] and fam.notified == []


# A9 to A15: the line read again at the launch. A start that waits (its account busy, the PC held) was read under the line at its
# fire; its unit starts later, on any of the roads to it, and only once the line is read again then, from the files.
PAST = "job {name}: not started, a0 reads {pct}% of its week, its line is 70%; next try Mar 4 05:06"
NONE = "job {name}: not started, a0 has no reading of its week from the last 30 minutes, its line is 70%; next try Mar 4 05:06"


def units(p):
    """The workers whose unit started, in order."""
    return [c["unit"].removeprefix(workers.UNIT) for c in p.units.calls]


def busy(p, brief="Sort the shelf."):
    """The owner room's own worker on a0 under [workers] per_account = 1: a0 busy, so the next start on it waits in its line."""
    p.y.workers.conf = dataclasses.replace(p.y.workers.conf, per_account=1)
    out, = go(p.y.workers.start("work-room", brief, account="a0"))
    assert out["ok"] and not out.get("waiting") and units(p)[-1] == out["id"], out
    return out["id"]


def waits(p, tmp_path, name="apply", **add):
    """The job fired, read under its line (69%), its worker in a0's line: the run, its worker named."""
    kept(p, a0=(69, 5))
    rc, run = job_fire(p, tmp_path, name, **add)
    assert rc == 0 and run["worker"] and p.y.ledger.worker_get(run["worker"])["waiting"] == 1, run
    return run


def held_at_launch(p, run, delivery):
    """Its run reads the fire's hold; its worker settled as one that did not start, its unit never started."""
    r, row = p.y.ledger.job_run_get(run["id"]), p.y.ledger.worker_get(run["worker"])
    assert (r["exit"], r["result"], r["delivery"]) == ("not run", "did not start", delivery), r
    assert (row["exit"], row["exit_detail"], row["relay"], row["waiting"]) == ("did not start", words.NOT_LAUNCHED, "skipped", 0), row
    assert run["worker"] not in units(p) and words.NOT_LAUNCHED == "it was not started"
    return True


def test_a9_a_job_worker_that_waited_for_its_account_starts_only_if_its_week_reads_under_its_line_when_the_account_frees(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, WIDE, account="a0")
    first = busy(p)
    run = waits(p, tmp_path, WIDE)
    behind, = go(p.y.workers.start("work-room", "Next on the shelf.", account="a0"))      # no line: in line behind it
    assert behind.get("waiting") and units(p) == [first], behind
    kept(p, a0=(72, 5))                                                                     # a fresh reading, past the line
    go(p.y.workers.complete(first))                                                         # a0 frees: the line goes on
    assert units(p) == [first, behind["id"]], "the job's worker started past its line, or the one behind it waited on"
    assert held_at_launch(p, run, words.JOB_WEEK_PAST)
    line = PAST.format(name=WIDE, pct=72)
    assert ops.notified == [("work-room", line)] and len(line) <= jobs.ALERT_MAX, ops.notified
    assert fam.notified == fam.sent == fam.replies == fam.notices == [] and not p.y.workers.waiting.get("family-room")
    card = [t for k, t, *_ in fam.settled if k == f"worker:{run['worker']}"]
    assert card == [f"\U0001f534 worker did not start\n-# job apply-{'x' * 27}...\n-# no report: `yerk worker report {run['worker']}`"], card
    again = waits(p, tmp_path, WIDE)                                                        # its other half: in line behind that one,
    go(p.y.workers.complete(behind["id"]))                                                  # 69% when a0 frees: it starts on a0
    assert units(p) == [first, behind["id"], again["worker"]] and p.y.ledger.worker_get(again["worker"])["account"] == "a0"
    assert not p.y.ledger.job_run_get(again["id"])["delivery"] and ops.notified == [("work-room", line)]


def test_a10_a_job_worker_held_for_the_pc_starts_no_unit_when_the_hold_ends_with_its_only_reading_31_minutes_old(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, WIDE, account="a0")
    monkeypatch.setattr(hold, "OWN_TMP", ())                  # the hold file in the test's own scratch folder, as test_worker_hold's
    pc = tmp_path / "pc" / "hold"
    pc.parent.mkdir()
    pc.write_text(f"{int(time.time())}\n")
    w = p.y.workers
    w.conf = dataclasses.replace(w.conf, hold=str(pc), hold_key="[workers] hold", hold_minutes=10.0)
    run = waits(p, tmp_path, WIDE)                             # read under its line at the fire; in line while the PC is held
    assert units(p) == [] and w.live[run["worker"]]["held"], "the PC's hold was not driven"
    kept(p, a0=(10, 31))                                       # its only reading now 31 minutes old
    pc.unlink()                                                # the hold ends: the loop's round starts the line
    go(w.look())
    assert units(p) == [], "a job's worker started with no reading of its account's week from the last 30 minutes"
    assert held_at_launch(p, run, words.JOB_WEEK_NONE)
    go(w.look())
    line = NONE.format(name=WIDE)
    assert ops.notified == [("work-room", line)] and len(line) <= jobs.ALERT_MAX and fam.notified == fam.sent == []


def test_a11_after_a_restart_a_job_worker_back_in_line_starts_no_unit_when_its_account_frees_past_its_line(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    first = busy(p)
    run = waits(p, tmp_path)
    y = Yerkd(p.private, p.state)                              # the restart: Workers and Jobs made again from the files and the ledger
    y.workers.launcher, y.workers.gate, y.jobs.units = p.units, p.y.workers.gate, p.y.jobs.units
    y.workers.conf = dataclasses.replace(y.workers.conf, per_account=1)
    p.units.running = lambda: {f"{workers.UNIT}{first}"}      # the owner room's worker still runs
    for name in ("work-room", "family-room"):
        y.rooms[name] = Busy()
    y.room_confs["work-room"]["role"] = "machine"
    y.channels["work-room"], y.channels["family-room"] = ops, fam = Rec(), Rec()
    go(y.workers.reattach())
    assert y.workers.live[run["worker"]]["waiting"] and first in y.workers.live and units(p) == [first], "the road was not driven"
    kept(p, a0=(72, 5))
    go(y.workers.complete(first))                              # a0 frees, past the line
    assert units(p) == [first], "a job's worker started past its line after a restart"
    assert held_at_launch(p, run, words.JOB_WEEK_PAST)
    assert ops.notified == [("work-room", PAST.format(name="apply", pct=72))] and fam.notified == fam.sent == []


def test_a12_the_starts_own_launch_reads_the_line_again_and_a_reading_past_it_since_the_fire_starts_no_unit(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    kept(p, a0=(69, 5))
    j, reads, real = p.y.jobs, [], p.y.jobs.week

    def week(account, now):                                    # the stand-in: each read is the real one, and the reading
        reads.append(account.name)                             # moves to 72% right after the fire's
        got = real(account, now)
        kept(p, a0=(72, 5))
        return got
    monkeypatch.setattr(j, "week", week)
    rc, run = job_fire(p, tmp_path, "apply")
    assert units(p) == [], "the start's own launch started a unit its line holds now"
    assert reads == ["a0", "a0"] and rc == 0 and held_at_launch(p, run, words.JOB_WEEK_PAST)
    assert ops.notified == [("work-room", PAST.format(name="apply", pct=72))], "told otherwise than as the fire's hold, or twice"
    assert fam.notified == fam.sent == []


def test_a13_a_hold_at_the_launch_and_one_at_the_fire_are_one_streak_and_a_started_run_between_them_tells_again(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    line = ("work-room", PAST.format(name="apply", pct=72))

    def told():
        return [x for x in ops.notified if x == line]

    def at_launch():                                           # read under it at the fire; past it when a0 frees
        first = busy(p)
        run = waits(p, tmp_path)
        kept(p, a0=(72, 5))
        go(p.y.workers.complete(first))
        assert held_at_launch(p, run, words.JOB_WEEK_PAST)

    def at_fire():
        kept(p, a0=(72, 5))
        assert assert_held(job_fire(p, tmp_path, "apply")[1], words.JOB_WEEK_PAST)
    at_fire()
    at_launch()
    assert told() == [line], "a hold at the launch right after one at the fire was told again"
    at_fire()
    assert told() == [line], "a hold at the fire right after one at the launch was told again"
    kept(p, a0=(40, 5))
    started = job_fire(p, tmp_path, "apply")[1]["worker"]
    assert started in units(p)
    go(p.y.workers.complete(started))                          # its end (no record here: its own alert, not the line's)
    at_launch()
    assert told() == [line, line], "a hold at the launch after a started run was not told"
    at_fire()
    assert told() == [line, line] and fam.notified == fam.sent == []


def test_a14_a_worker_in_line_with_no_line_starts_as_before_whatever_its_account_reads(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    first = busy(p)
    kept(p, a0=(100, 5), a1=(100, 5))
    rc, run = job_fire(p, tmp_path, "recipes", account="a0")   # a job without the key
    mine, = go(p.y.workers.start("work-room", "Sort the tins.", account="a0"))   # a room's own worker
    assert run["worker"] and p.y.ledger.worker_get(run["worker"])["waiting"] == 1 and mine.get("waiting"), (run, mine)
    go(p.y.workers.complete(first))
    assert units(p) == [first, run["worker"]], "a job worker with no line waited on, or did not start, past a full week"
    go(p.y.workers.complete(run["worker"]))
    assert units(p) == [first, run["worker"], mine["id"]], "a room's own worker waited on, or did not start, past a full week"
    assert p.y.ledger.job_run_get(run["id"])["delivery"] not in (words.JOB_WEEK_PAST, words.JOB_WEEK_NONE)


def test_a15_a_job_workers_folder_with_a_line_holds_what_one_without_holds_and_no_file_in_it_names_the_line(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    j = p.y.jobs
    out = jobs.schedule_add(j.path, j.units, j.env(), "plain", "agent", "*:00", "Apply for the posts.", "family-room", "UTC",
                            made=p.y.workers.answering("family-room"), account="a0")   # the same job, with no line
    assert out["ok"], out
    j.units.next[f"{jobs.UNIT}plain.timer"] = NEXT
    kept(p, a0=(10, 5))
    lined_worker = job_fire(p, tmp_path, "apply")[1]["worker"]
    go(p.y.workers.complete(lined_worker))                     # one at a time in a room with people
    plain_worker = job_fire(p, tmp_path, "plain")[1]["worker"]
    assert units(p) == [lined_worker, plain_worker], "the road was not driven"
    folders = [Path(p.y.ledger.worker_get(w)["staging"]) for w in (lined_worker, plain_worker)]
    names = [sorted(str(f.relative_to(d)) for f in d.rglob("*")) for d in folders]
    keys = [sorted(json.loads((d / "worker.json").read_text())) for d in folders]
    assert names[0] == names[1] and keys[0] == keys[1], (names, keys)
    assert [str(f) for f in folders[0].rglob("*") if f.is_file() and b"week_under" in f.read_bytes()] == []
    assert (j.jobs()["apply"].week_under, j.jobs()["plain"].week_under) == (70, 0)


# A16 to A23: the line a run fires under is kept on its own row (job_runs.week_under, written by jobs.run beside its cap and clock),
# and its launch reads it with the line of the file's job of its name, kind and room now, if any, the lowest: so a run whose job left
# the file (a one-shot jobs.run took out once its start answered, a job removed) or changed (edited, set again) while it waited, or
# whose jobs file does not parse, is read too, and told truly when its job does not fire again.
ONCE = "2099-01-03 10:00"                                              # a one-shot's time, made up
GONE = "its job does not fire again, so it is not tried again"


def one_shot(p, name, line=70):
    """The owner's one-shot agent job `name` for family-room on a0, as `yerk schedule add` writes it, `line` its week_under."""
    j = p.y.jobs
    out = jobs.schedule_add(j.path, j.units, j.env(), name, "agent", ONCE, "Apply for the posts.", "family-room", "UTC",
                            made=p.y.workers.answering("family-room"), account="a0", week_under=line)
    assert out["ok"], out


def test_a16_a_one_shot_whose_start_waited_and_that_left_the_file_reads_its_own_line_when_its_account_frees(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, WIDE, when=ONCE, account="a0")
    first = busy(p)
    run = waits(p, tmp_path, WIDE)                             # read under its line at the fire; its start waits, so jobs.run took
    assert WIDE not in p.y.jobs.jobs() and not jobs.taken(p.state, WIDE), "the road was not driven: the one-shot is still in the file"
    behind, = go(p.y.workers.start("work-room", "Next on the shelf.", account="a0"))      # no line: in line behind it
    assert behind.get("waiting") and units(p) == [first], behind
    kept(p, a0=(72, 5))                                                                     # a fresh reading, past its line
    go(p.y.workers.complete(first))                                                         # a0 frees: the line goes on
    assert units(p) == [first, behind["id"]], "a one-shot's worker started past its own line, or the one behind it waited on"
    assert held_at_launch(p, run, words.JOB_WEEK_PAST)
    line = f"job {WIDE}: not started, a0 reads 72% of its week, its line is 70%; its job does not fire again, so it is not tried again"
    assert ops.notified == [("work-room", line)] and len(line) <= jobs.ALERT_MAX, ops.notified
    assert fam.notified == fam.sent == fam.replies == fam.notices == [] and not p.y.workers.waiting.get("family-room")
    card = [t for k, t, *_ in fam.settled if k == f"worker:{run['worker']}"]
    assert card == [f"\U0001f534 worker did not start\n-# job apply-{'x' * 27}...\n-# no report: `yerk worker report {run['worker']}`"], card
    one_shot(p, "again")                                       # its other half: a one-shot in line behind that one, also out of the
    again = waits(p, tmp_path, "again")                        # file once its start answered, 69% when a0 frees: it starts on a0
    assert "again" not in p.y.jobs.jobs(), "the road was not driven: the one-shot is still in the file"
    go(p.y.workers.complete(behind["id"]))
    assert units(p) == [first, behind["id"], again["worker"]] and p.y.ledger.worker_get(again["worker"])["account"] == "a0"
    assert not p.y.ledger.job_run_get(again["id"])["delivery"] and ops.notified == [("work-room", line)]


def by_hand(p, old, new):
    """The owner's hand on the jobs file: `old` made `new`, in place, no sync."""
    path = p.y.jobs.path
    assert old in path.read_text(), old
    path.write_text(path.read_text().replace(old, new))


def test_a17_a_run_whose_job_was_edited_in_place_while_it_waited_reads_its_line_and_its_next_try_is_its_jobs_next_fire(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    first = busy(p)
    run = waits(p, tmp_path)
    by_hand(p, "Apply for the posts.", "Apply for the new posts.")                         # its message alone, its line kept
    j = p.y.jobs
    assert j.job_of(j.ledger.job_run_get(run["id"])) is None and j.jobs()["apply"].week_under == 70, "the road was not driven"
    kept(p, a0=(72, 5))
    go(p.y.workers.complete(first))
    assert units(p) == [first], "a job's worker started past its line after its job was edited in place"
    assert held_at_launch(p, run, words.JOB_WEEK_PAST)
    assert ops.notified == [("work-room", PAST.format(name="apply", pct=72))] and fam.notified == fam.sent == []


@pytest.mark.parametrize("edit", ["lowered", "raised"])
def test_a18_a_line_changed_by_hand_while_its_run_waited_holds_it_by_the_lower_of_its_own_and_the_files(tmp_path, monkeypatch, edit):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    first = busy(p)
    run = waits(p, tmp_path)
    now, pct, held_by = {"lowered": (50, 60, 50), "raised": (90, 80, 70)}[edit]
    by_hand(p, "week_under = 70", f"week_under = {now}")
    assert p.y.jobs.jobs()["apply"].week_under == now, "the road was not driven"
    kept(p, a0=(pct, 5))
    go(p.y.workers.complete(first))
    assert units(p) == [first], f"a job's worker started at {pct}% after its line of 70 was {edit} to {now} while it waited"
    assert held_at_launch(p, run, words.JOB_WEEK_PAST)
    line = f"job apply: not started, a0 reads {pct}% of its week, its line is {held_by}%; next try Mar 4 05:06"
    assert ops.notified == [("work-room", line)] and fam.notified == fam.sent == []


def test_a19_a_line_added_by_hand_while_a_run_of_its_job_waited_holds_it(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    first = busy(p)
    rc, run = job_fire(p, tmp_path, "recipes", account="a0")   # a job without the key: in line, no line read at its fire
    assert run["worker"] and p.y.ledger.worker_get(run["worker"])["waiting"] == 1, run
    p.y.jobs.units.next[f"{jobs.UNIT}recipes.timer"] = NEXT
    by_hand(p, 'account = "a0"', 'account = "a0"\nweek_under = 70')
    assert p.y.jobs.jobs()["recipes"].week_under == 70, "the road was not driven"
    kept(p, a0=(72, 5))
    go(p.y.workers.complete(first))
    assert units(p) == [first], "a job's worker started past a line added to its job while it waited"
    assert held_at_launch(p, run, words.JOB_WEEK_PAST)
    assert ops.notified == [("work-room", PAST.format(name="recipes", pct=72))] and fam.notified == fam.sent == []


@pytest.mark.parametrize("gone", ["removed", "set_again_for_another_room", "unparseable"])
def test_a20_a_run_whose_job_left_the_file_while_it_waited_reads_its_own_line_and_is_not_tried_again(tmp_path, monkeypatch, gone):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    first = busy(p)
    run = waits(p, tmp_path)
    j = p.y.jobs
    if gone != "unparseable":
        assert go(j.handle("", {"action": "remove", "name": "apply"}))[0].get("ok")
    if gone == "set_again_for_another_room":                   # the name set again for the owner's room, with no line
        req = {"action": "add", "room": "work-room", "kind": "agent", "when": "*:00", "name": "apply", "what": "Sort the shelf."}
        assert go(j.handle("", req))[0].get("ok"), req
    if gone == "unparseable":
        j.path.write_text(j.path.read_text() + "\n[jobs\n")
    assert getattr(j.jobs().get("apply"), "room", "") != "family-room", "the road was not driven"
    kept(p, a0=(72, 5))
    go(p.y.workers.complete(first))
    assert units(p) == [first], f"a job's worker started past its own line, its job {gone} while it waited"
    assert held_at_launch(p, run, words.JOB_WEEK_PAST)
    line = f"job apply: not started, a0 reads 72% of its week, its line is 70%; {GONE}"
    assert ops.notified == [("work-room", line)] and fam.notified == fam.sent == []
    assert words.JOB_WEEK_GONE == GONE and "next" not in GONE


def test_a21_after_a_restart_a_one_shot_that_left_the_file_reads_its_own_line_when_its_account_frees(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, when=ONCE, account="a0")
    first = busy(p)
    run = waits(p, tmp_path)
    assert "apply" not in p.y.jobs.jobs(), "the road was not driven: the one-shot is still in the file"
    y = Yerkd(p.private, p.state)                              # the restart: Workers and Jobs made again from the files and the ledger
    y.workers.launcher, y.workers.gate, y.jobs.units = p.units, p.y.workers.gate, p.y.jobs.units
    y.workers.conf = dataclasses.replace(y.workers.conf, per_account=1)
    p.units.running = lambda: {f"{workers.UNIT}{first}"}      # the owner room's worker still runs
    for name in ("work-room", "family-room"):
        y.rooms[name] = Busy()
    y.room_confs["work-room"]["role"] = "machine"
    y.channels["work-room"], y.channels["family-room"] = ops, fam = Rec(), Rec()
    go(y.workers.reattach())
    assert y.workers.live[run["worker"]]["waiting"] and first in y.workers.live and units(p) == [first], "the road was not driven"
    kept(p, a0=(72, 5))
    go(y.workers.complete(first))                              # a0 frees, past its line
    assert units(p) == [first], "a one-shot's worker started past its own line after a restart"
    assert held_at_launch(p, run, words.JOB_WEEK_PAST)
    assert ops.notified == [("work-room", f"job apply: not started, a0 reads 72% of its week, its line is 70%; {GONE}")]
    assert fam.notified == fam.sent == []


def test_a22_a_run_keeps_the_line_it_fired_under_on_its_own_row_once_and_one_made_before_the_column_reads_none(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    j, led = p.y.jobs, p.y.ledger
    for name, kind, what in (("memo", "note", "Water the plants."), ("tidy", "script", "true")):
        assert jobs.schedule_add(j.path, j.units, j.env(), name, kind, "*:00", what, "work-room", "UTC", made=p.y.workers.answering("work-room"))["ok"]
    j.units.next[f"{jobs.UNIT}plain.timer"] = NEXT
    kept(p, a0=(10, 5))
    lined_run = job_fire(p, tmp_path, "apply")[1]
    go(p.y.workers.complete(lined_run["worker"]))              # one at a time in a room with people
    plain_run = job_fire(p, tmp_path, "plain", account="a0")[1]      # a job without the key
    ran = {}
    for name in ("memo", "tidy", "nope"):                      # a note, a script, and no such job: their rows alone
        jobs.run(name, p.private, p.state, units=j.units, handoff=lambda payload: {"ok": True})
        ran[name] = max((r for r in led.job_runs() if r["job"] == name), key=lambda r: int(r["id"]))
    assert (lined_run["week_under"], plain_run["week_under"]) == (70, 0), "jobs.run's row does not keep the line its run fired under"
    assert [ran[n]["week_under"] for n in ("memo", "tidy", "nope")] == [0, 0, 0], ran
    with pytest.raises(ValueError) as e:
        led.job_run_set(int(lined_run["id"]), week_under=50.0)
    assert str(e.value) == "job_runs ['week_under']: written once, at the run's making"
    assert led.job_run_get(lined_run["id"])["week_under"] == 70
    now = time.time()                                          # a run from before runs kept their taking, in flight, of a job whose
    rid = led.job_run_add(job="apply", kind="agent", room="family-room", unit=f"{jobs.UNIT}apply", planned=now, fired=now)   # file
    j.stamp_runs()                                             # line is 70 now: its taking given, no line
    assert led.job_run_get(rid)["generation"] == jobs.taken(p.state, "apply") != "" and led.job_run_get(rid)["week_under"] is None
    db = sqlite3.connect(tmp_path / "old.sqlite", isolation_level=None)    # a ledger made before the column: its row as written then
    db.execute(f"CREATE TABLE job_runs (id INTEGER PRIMARY KEY, {', '.join(c for c in ledger.JOB_RUNS if c != 'week_under')})")
    db.execute("INSERT INTO job_runs (job, kind, room, generation, cap, tz) VALUES ('apply', 'agent', 'family-room', 'g1', 0.0, 'UTC')")
    db.execute(f"PRAGMA user_version = {ledger.MIGRATIONS[-1][0]}")
    db.close()
    old = ledger.Ledger(tmp_path / "old.sqlite")
    assert "week_under" in {r[1] for r in old.db.execute("PRAGMA table_info(job_runs)")}
    assert old.job_run_get(1)["week_under"] is None and not float(old.job_run_get(1)["week_under"] or 0)


def test_a23_a_run_with_no_line_whose_job_was_edited_while_it_waited_starts_as_before_whatever_its_account_reads(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    first = busy(p)
    kept(p, a0=(100, 5), a1=(100, 5))
    rc, run = job_fire(p, tmp_path, "recipes", account="a0")   # a job without the key: in line
    assert run["worker"] and p.y.ledger.worker_get(run["worker"])["waiting"] == 1, run
    by_hand(p, "Sort the recipes.", "Sort the new recipes.")   # its message alone, in place: no line anywhere
    assert p.y.jobs.job_of(p.y.ledger.job_run_get(run["id"])) is None, "the road was not driven"
    go(p.y.workers.complete(first))
    assert units(p) == [first, run["worker"]], "a job worker with no line waited on, or did not start, past a full week"
    assert not p.y.ledger.job_run_get(run["id"])["delivery"] and ops.notified == [] and not p.y.ledger.job_run_get(run["id"]).get("week_under")


# Z4-HARDEN. T1 (F1): jobs.run takes a one-shot out of the file only while the file's table is the one it fired, by its content,
# so a hand edit made between its fire and its removal stays in the file, is told once to the machine room and its line is read
# at the launch; a run no daemon took finds the edited job at its retry. T2 (F2): JOB_WEEK_ONCE only of the run's own one-shot.
# T3 (F3): a worker's card in a room with people names no account, waiting, running or settled. T4: M1 and M4. The judge's tests
# (F1 twice, F3, M1, M4) with every rule assert as the judge wrote it; their scaffolding's changes are named in the report.

FACTS = re.compile(r"\d+%|\bweek\b|its line|week_under|\b(?:a0|a1)\b")      # the hold's own facts, the account's name among them
LINE_WORDS = re.compile(r"\d+%|\bweek\b|its line|week_under")                # the percent and the line alone


def seen(ch):
    """Every text a room was given: sends, notices, replies, worker cards (opened and settled)."""
    return ([t for _, t, *_ in ch.sent] + [t for _, t in ch.notified] + [t for t, _ in ch.replies] + [t for t, _ in ch.notices]
            + [t for _, t, *_ in ch.cards] + [t for _, t, *_ in ch.settled])


def place(p, how):
    """Where an owners-only alert would land: the machine room the owner's (as machine() sets it), none and no ops room, the
    room with people as the machine room, or as [jobs] ops_room with no machine room."""
    confs = p.y.room_confs
    if how == "machine_owner":
        assert confs["work-room"].get("role") == "machine"
        return
    confs["work-room"].pop("role", None)
    p.y.jobs.ops_room = ""
    if how == "machine_people":
        confs["family-room"]["role"] = "machine"
    if how == "ops_people":
        p.y.jobs.ops_room = "family-room"
    assert p.y.jobs.alert_room("family-room") == "family-room" and str(confs["family-room"].get("privacy", "owner")) != "owner"


def no_facts_in(p, fam, run, rx=FACTS):
    """Nothing of the hold's reached the room with people (its channel and cards), and no file of the job worker's folder names
    the line, a percent or its week."""
    hits = [t for t in seen(fam) if rx.search(t)]
    assert hits == [], f"the room with people was given the owner's facts: {hits}"
    if run.get("worker"):
        folder = Path(p.y.ledger.worker_get(run["worker"])["staging"])
        bad = [str(f.relative_to(folder)) for f in folder.rglob("*") if f.is_file()
               and re.search(rb"week_under|\d+%|of its week|its line is", f.read_bytes())]
        assert bad == [], f"the job worker's folder holds the hold's facts: {bad}"
    return True


SETTINGS = ["machine_owner", "no_machine_no_ops", "machine_people", "ops_people"]


@pytest.mark.parametrize("how", SETTINGS)
@pytest.mark.parametrize("road", ["waited", "gone"])
def test_q1_a_hold_at_the_launch_says_nothing_of_the_owners_in_the_room_with_people(tmp_path, monkeypatch, how, road):
    p, ops, fam = lined(tmp_path, monkeypatch, WIDE, account="a0", **({"when": ONCE} if road == "gone" else {}))
    place(p, how)
    first = busy(p)
    run = waits(p, tmp_path, WIDE)
    if road == "gone":
        assert WIDE not in p.y.jobs.jobs(), "the road was not driven: the one-shot is still in the file"
    fam.cards.clear()                                          # the waiting card (main's own words name the account): test_q1_card
    kept(p, a0=(72, 5))
    go(p.y.workers.complete(first))
    assert units(p) == [first] and held_at_launch(p, run, words.JOB_WEEK_PAST)
    assert no_facts_in(p, fam, run)
    told = [t for _, t in ops.notified]
    tail = GONE if road == "gone" else "next try Mar 4 05:06"
    assert told == ([f"job {WIDE}: not started, a0 reads 72% of its week, its line is 70%; {tail}"]
                    if how == "machine_owner" else []), told



def test_q1_card_a_job_worker_waiting_in_a_room_with_people_names_no_account_on_its_card(tmp_path, monkeypatch):
    """Evidence, not of this build: main's IN_LINE words ("{nth} in line for account {name}") on the waiting card."""
    p, ops, fam = lined(tmp_path, monkeypatch, WIDE, account="a0")
    busy(p)
    waits(p, tmp_path, WIDE)
    hits = [t for t in seen(fam) if re.search(r"\ba0\b", t)]
    assert hits == [], f"the waiting card in the room with people names the account: {hits}"



@pytest.mark.parametrize("edit", ["line_added", "message"])
def test_q2_q3_a_one_shot_edited_by_hand_while_jobs_run_hands_it_over_and_then_taken_out(tmp_path, monkeypatch, edit):
    """The window between jobs.run's read of the file and its taking a one-shot out (its handoff answered): a hand edit there.
    line_added: the one-shot had no line when jobs.run read it; the owner adds week_under = 70 meanwhile; jobs.run then takes the
    one-shot out by name, so its run (row line 0) has no line anywhere when it launches."""
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    j = p.y.jobs
    j.units = FakeSystemd(tmp_path / "units")
    under = {} if edit == "line_added" else {"week_under": 70}
    assert jobs.schedule_add(j.path, j.units, j.env(), WIDE, "agent", ONCE, "Apply for the posts.", "family-room", "UTC",
                             made=p.y.workers.answering("family-room"), account="a0", **under)["ok"]
    first = busy(p)
    kept(p, a0=(69, 5))

    def handoff(payload):
        out = asyncio.run(j.handle("", payload["job"]))
        if payload["job"]["action"] != "fire":                 # H1's one line to the machine room, a hand-off of its own
            return out
        if edit == "line_added":
            by_hand(p, 'account = "a0"', 'account = "a0"\nweek_under = 70')
        else:
            by_hand(p, "Apply for the posts.", "Apply for the new posts.")
        return out

    jobs.run(WIDE, p.private, p.state, units=j.units, handoff=handoff)
    run = max((r for r in p.y.ledger.job_runs() if r["job"] == WIDE), key=lambda r: int(r["id"]))
    assert run["worker"] and p.y.ledger.worker_get(run["worker"])["waiting"] == 1, run
    assert WIDE in j.jobs() and j.jobs()[WIDE].week_under == 70, "jobs.run took the edited one-shot out of the file"   # H1
    kept(p, a0=(72, 5))
    go(p.y.workers.complete(first))
    assert run["worker"] not in units(p), f"{edit}: a one-shot's worker started at 72% with week_under = 70 set on its job"


# M1: the launch's own comparison at the line itself (A1[70] reads it at the fire alone).
def test_m1_a_launch_whose_week_reads_exactly_its_line_starts_no_unit(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    first = busy(p)
    run = waits(p, tmp_path)
    kept(p, a0=(70, 5))                                        # exactly the line, fresh
    go(p.y.workers.complete(first))
    assert units(p) == [first], "a job's worker started with its week reading exactly its line at its launch"
    assert held_at_launch(p, run, words.JOB_WEEK_PAST)
    assert [t for _, t in ops.notified] == ["job apply: not started, a0 reads 70% of its week, its line is 70%; next try Mar 4 05:06"]



# F1(b): the daemon down past the run's start limit; the owner adds a line to the one-shot by hand meanwhile.
def test_f1b_a_line_added_by_hand_to_a_one_shot_while_no_daemon_answers_is_read_when_it_is_retried(tmp_path, monkeypatch):
    import urllib.error
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    j = p.y.jobs
    j.units = FakeSystemd(tmp_path / "units")
    assert jobs.schedule_add(j.path, j.units, j.env(), "once", "agent", ONCE, "Apply for the posts.", "family-room", "UTC",
                             made=p.y.workers.answering("family-room"), account="a0")["ok"]

    def refused(payload):                                      # no daemon listening; the owner's hand meanwhile
        if 'week_under' not in j.path.read_text():
            by_hand(p, 'account = "a0"', 'account = "a0"\nweek_under = 70')
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))

    jobs.run("once", p.private, p.state, units=j.units, handoff=refused, now=time.time() - 3000)
    run = max((r for r in p.y.ledger.job_runs() if r["job"] == "once"), key=lambda r: int(r["id"]))
    assert str(run["delivery"]).startswith(jobs.UNHEARD) and "once" in j.jobs(), run      # H1: the edited one-shot stays
    kept(p, a0=(72, 5))
    go(j.retry(run))                                           # the daemon's start: the run no daemon took


KEPT_LINE = (f"job {WIDE}: a one-shot that fired, edited in the jobs file since, so the file keeps it as edited; remove it there or "
             "give it a new time")


@pytest.mark.parametrize("edit", ["line_added", "message"])
def test_t1_a_one_shot_edited_by_hand_after_its_fire_stays_in_the_file_is_told_once_and_its_line_is_read_at_the_launch(
        tmp_path, monkeypatch, edit):
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    j = p.y.jobs
    j.units = FakeSystemd(tmp_path / "units")
    assert jobs.schedule_add(j.path, j.units, j.env(), WIDE, "agent", ONCE, "Apply for the posts.", "family-room", "UTC",
                             made=p.y.workers.answering("family-room"), account="a0",
                             **({} if edit == "line_added" else {"week_under": 70}))["ok"]
    first = busy(p)
    kept(p, a0=(69, 5))

    def handoff(payload):                                      # the owner's hand after the fire's hand-off, before the removal
        out = asyncio.run(j.handle("", payload["job"]))
        if payload["job"]["action"] == "fire":
            old, new = ('account = "a0"', 'account = "a0"\nweek_under = 70') if edit == "line_added" else ("posts.", "new posts.")
            by_hand(p, old, new)
        return out

    assert jobs.run(WIDE, p.private, p.state, units=j.units, handoff=handoff) == 0
    run = max((r for r in p.y.ledger.job_runs() if r["job"] == WIDE), key=lambda r: int(r["id"]))
    assert run["worker"] and p.y.ledger.worker_get(run["worker"])["waiting"] == 1, run
    job = j.jobs().get(WIDE)
    assert job and job.week_under == 70 and (job.payload == "Apply for the new posts.") == (edit == "message"), "the edit left the file"
    assert ops.notified == [("work-room", KEPT_LINE)] and words.JOB_ONCE_KEPT_LINE.format(name=WIDE) == KEPT_LINE, ops.notified
    assert len(KEPT_LINE) <= jobs.ALERT_MAX and fam.notified == fam.sent == []
    j.units.next[f"{jobs.UNIT}{WIDE}.timer"] = NEXT            # the edited one-shot's own next fire
    kept(p, a0=(72, 5))
    go(p.y.workers.complete(first))
    assert units(p) == [first] and held_at_launch(p, run, words.JOB_WEEK_PAST), "the line in the file was not read at the launch"
    assert ops.notified == [("work-room", KEPT_LINE), ("work-room", PAST.format(name=WIDE, pct=72))], ops.notified


def test_t2_a_one_shot_set_again_while_its_run_waits_is_told_by_its_own_next_fire_never_as_not_tried_again(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, WIDE, when=ONCE, account="a0")
    first = busy(p)
    run = waits(p, tmp_path, WIDE)
    assert WIDE not in p.y.jobs.jobs(), "the road was not driven: the one-shot is still in the file"
    one_shot(p, WIDE)                                          # set again under the name: a one-shot of its own, line 70
    p.y.jobs.units.next[f"{jobs.UNIT}{WIDE}.timer"] = NEXT     # its own next fire
    assert jobs.taken(p.state, WIDE) not in ("", run["generation"])
    kept(p, a0=(70, 5))                                        # its week at the line at the launch
    go(p.y.workers.complete(first))
    assert units(p) == [first] and held_at_launch(p, run, words.JOB_WEEK_PAST) and WIDE in p.y.jobs.jobs()
    assert ops.notified == [("work-room", f"job {WIDE}: not started, a0 reads 70% of its week, its line is 70%; next try Mar 4 05:06")]
    assert words.JOB_WEEK_ONCE not in ops.notified[0][1] and fam.notified == []


def test_t2_the_runs_own_one_shot_held_at_the_line_is_said_not_to_be_tried_again_and_leaves_the_file(tmp_path, monkeypatch):
    """A guard: the run's own one-shot (the file's job the one it fired), held at its fire at the line, then gone."""
    p, ops, fam = lined(tmp_path, monkeypatch, "once", when=ONCE, account="a0")
    kept(p, a0=(70, 5))
    rc, run = job_fire(p, tmp_path, "once")
    assert assert_held(run, words.JOB_WEEK_PAST) and rc == 0 and p.units.calls == [] and "once" not in p.y.jobs.jobs()
    assert ops.notified == [("work-room", "job once: not started, a0 reads 70% of its week, its line is 70%; a one-shot, so it is not "
                                          "tried again")] and words.JOB_WEEK_ONCE == "a one-shot, so it is not tried again"


def cards_of(ch, wid):
    return [str(t) for k, t, *_ in ch.cards + ch.settled if k == f"worker:{wid}"]


def test_t3_a_job_workers_card_in_a_room_with_people_names_no_account_waiting_running_or_settled(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, WIDE, account="a0")
    first = busy(p)
    run = waits(p, tmp_path, WIDE)
    waiting = cards_of(fam, run["worker"])
    assert waiting and waiting[-1].splitlines()[1] == "\N{MIDDLE DOT} 1st in line for an account", waiting
    go(p.y.workers.complete(first))                            # a0 frees at 69%: it starts
    assert units(p) == [first, run["worker"]]
    go(p.y.workers.complete(run["worker"]))
    cards = cards_of(fam, run["worker"])
    assert [k for k, *_ in fam.settled if k == f"worker:{run['worker']}"], "the road was not driven: its card never settled"
    assert [t for t in cards if re.search(r"\b(?:a0|a1)\b|account a", t)] == [], cards


def test_t3_an_owner_rooms_job_worker_card_names_its_account_waiting_and_settled_as_before(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, room="work-room", account="a0")
    first = busy(p)
    run = waits(p, tmp_path)
    waiting = cards_of(ops, run["worker"])
    assert waiting and waiting[-1].splitlines()[1] == "\N{MIDDLE DOT} 1st in line for account a0", waiting
    go(p.y.workers.complete(first))
    go(p.y.workers.complete(run["worker"]))
    settled = [str(t) for k, t, *_ in ops.settled if k == f"worker:{run['worker']}"]
    assert settled and "account a0" in settled[-1], settled


# the kept line: never told for a one-shot whose name is another taking's, and never handed by a room's own schedule tool
def test_a_one_shot_set_again_between_its_fire_and_its_removal_is_never_told_as_edited_by_hand(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, "once1", when=ONCE, account="a0")
    kept(p, a0=(69, 5))
    j, sent, real = p.y.jobs, [], jobs.remove

    def racing(path, name, **kw):                       # the owner sets the name again just before the removal's lock
        if not sent.count("raced"):
            sent.append("raced")
            assert go(j.handle("", {"action": "remove", "name": name}))[0].get("ok")   # removed, then set again
            out = jobs.schedule_add(j.path, j.units, j.env(), name, "agent", "2099-01-04 10:00", "Apply again.", "family-room", "UTC",
                                    made=p.y.workers.answering("family-room"), account="a0")
            assert out["ok"], out
        return real(path, name, **kw)
    monkeypatch.setattr(jobs, "remove", racing)

    def handoff(payload):
        sent.append(payload["job"]["action"])
        return asyncio.run(j.handle("", payload["job"]))
    rc = jobs.run("once1", p.private, p.state, units=j.units, handoff=handoff)
    assert "raced" in sent and j.jobs()["once1"].payload == "Apply again.", "not driven: the name was not set again"
    assert "kept" not in sent, f"the kept line told for a one-shot that is another taking's: {sent}"
    assert not [t for _, t in ops.notified if t == words.JOB_ONCE_KEPT_LINE.format(name="once1")], ops.notified
    assert rc == 0


def test_a_rooms_schedule_tool_cannot_hand_the_kept_line(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, account="a0")
    kept(p, a0=(69, 5))
    rc, run = job_fire(p, tmp_path, "apply")
    for room in ("work-room", "family-room"):
        out, = go(p.y.tool_schedule(room, {"action": "kept", "name": "apply", "run": run["id"]}))
        assert not out.get("ok"), (room, out)
    assert not [t for _, t in ops.notified if t == words.JOB_ONCE_KEPT_LINE.format(name="apply")], ops.notified


def test_a_one_shot_set_again_mid_removal_is_logged_as_another_taking_standing_in_the_file(tmp_path, monkeypatch, caplog):
    """The removal rightly leaves the name's new taking in the file, and the log says so, never "removed from the file"."""
    p, ops, fam = lined(tmp_path, monkeypatch, "once1", when=ONCE, account="a0")
    kept(p, a0=(69, 5))
    j, real, raced = p.y.jobs, jobs.remove, []

    def racing(path, name, **kw):                       # the owner sets the name again just before the removal's lock
        if not raced:
            raced.append("raced")                       # first: the removal below takes this road too
            assert go(j.handle("", {"action": "remove", "name": name}))[0].get("ok")
            assert jobs.schedule_add(j.path, j.units, j.env(), name, "agent", "2099-01-04 10:00", "Apply again.", "family-room", "UTC",
                                     made=p.y.workers.answering("family-room"), account="a0")["ok"]
        return real(path, name, **kw)
    monkeypatch.setattr(jobs, "remove", racing)
    caplog.set_level("INFO", logger="yerk.jobs")
    assert jobs.run("once1", p.private, p.state, units=j.units, handoff=lambda payload: asyncio.run(j.handle("", payload["job"]))) == 0
    said = [r.getMessage() for r in caplog.records if r.getMessage().startswith("job once1: one-shot fired")]
    assert raced == ["raced"] and j.jobs()["once1"].payload == "Apply again."
    assert len(said) == 1 and said[0].startswith("job once1: one-shot fired, another taking of its name stands in the file"), said


def test_a_waiting_run_with_no_line_of_its_own_under_a_jobs_file_that_does_not_parse_is_held_and_said_once(tmp_path, monkeypatch):
    """A line the owner may have just written there cannot be read: the run is not started, in words of its own, and the machine
    room hears it once a streak. A run with its own line is held by it, as test_a20's "unparseable" holds."""
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    path, started = p.y.jobs.path, []
    for _ in range(2):                                  # two runs in a row, each waiting in a0's line as the file breaks
        first = busy(p)
        run = waits(p, tmp_path, "shelf", account="a0")             # no line on it
        good = path.read_text()
        path.write_text(good + "\n[jobs\n")                         # a hand's edit that does not parse
        kept(p, a0=(10, 5))                                          # its account reads far under any line
        go(p.y.workers.complete(first))
        started.append(first)
        assert units(p) == started and not p.y.ledger.job_run_get(run["id"]).get("week_under"), "a run whose line cannot be read started"
        assert held_at_launch(p, run, words.JOB_FILE_UNREAD)
        path.write_text(good)                                        # mended, until the next edit
    assert ops.notified == [("work-room", words.JOB_FILE_UNREAD_LINE.format(name="shelf", next=words.JOB_WEEK_LATER))] and fam.notified == []
