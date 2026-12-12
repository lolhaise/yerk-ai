"""A1 to A8: an agent job's line on its account's week (`week_under`). A run starts only while the weekly meter of the account it
would run on reads under the line, as the status card reads it (status.reading over the stream's reading and the kept one, no
new ask), from a reading under 30 minutes old; else its run is held, not started, and the machine room told once a streak,
never a room with people; the next fire tries again. The daemon's own Jobs, the owner's job as `yerk schedule add` writes it
(stamped with who its room answers) on fake timers, and the timer's step (jobs.run) handing each run over. Every room, person,
account and job here is made up; A2 and A7 are guards, green before the line was built (the job then set without it)."""
import asyncio
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from test_jobs import EVERY, FakeSystemd, retried, unheard, write_jobs
from test_people_workers import assert_held, go, job_fire, machine, people
from test_workers import setup  # noqa: F401  (the worker fixture the retry's manager takes)

from yerk_ai import cli, jobs, usage, words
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
