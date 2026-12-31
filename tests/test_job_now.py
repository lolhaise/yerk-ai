"""N1 to N9: an agent job marked `now`. Each run's worker starts the moment the job fires, as a worker given `now` does: past
its account's line (one heavy worker an account, [workers] per_account) and past the PC's hold, its card saying where it
started and why, and nothing more posted for it than for any job. The wall: a job's worker stood in the account line as any
start, so a run with a deadline waited behind a long worker until its time had passed, and neither the jobs file nor the
schedule tool had a key for it. The daemon's own Jobs and Workers on the people layout (test_people_workers: the owner's
work-room, the machine room here, and family-room, a room with people), the timer's step (jobs.run) handing each run over,
fake units and timers, nothing run. Every room, account and job here is made up; N2 and the unmarked halves of N3 and N7 are
guards, green before the key was built."""
import asyncio
import dataclasses
import hashlib
import json
import re
import time
from pathlib import Path

import pytest
from test_job_week import busy, kept, lined, units
from test_jobs import FakeSystemd, write_jobs
from test_people_workers import OWN, assert_held, go, job_fire, machine, people

from yerk_ai import cli, hold, jobs, mcp_server, words, workers
from yerk_ai.jobs import JobError, make_job

AGENT = {"kind": "agent", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "Tally the shelf."}
MARKED = "each run starts at once, past the line"


def owners(tmp_path, monkeypatch):
    """The people layout with fake timers, one heavy worker an account: the daemon, the machine room's channel, the family room's."""
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    p.y.jobs.units = FakeSystemd(tmp_path / "units")
    p.y.workers.conf = dataclasses.replace(p.y.workers.conf, per_account=1)
    return p, ops, fam


def full(p):
    """The owner room's own long worker on every account: none has room, so the next start waits in a line."""
    out = [go(p.y.workers.start("work-room", f"Sort shelf {a.name}.", account=a.name))[0] for a in p.y.accounts]
    assert len(out) > 1 and all(o["ok"] and not o.get("waiting") for o in out), out
    return [o["id"] for o in out]


def card_of(ch, wid):
    """The newest text of a worker's card in a recording channel, running or settled."""
    return [t for k, t, *_ in [*ch.cards, *ch.settled] if k == f"worker:{wid}"][-1]


def hold_on(p, tmp_path, monkeypatch):
    """The PC's hold driven ([workers] hold, its file in the test's own scratch folder, as test_job_week's)."""
    monkeypatch.setattr(hold, "OWN_TMP", ())
    pc = tmp_path / "pc" / "hold"
    pc.parent.mkdir()
    pc.write_text(f"{int(time.time())}\n")
    p.y.workers.conf = dataclasses.replace(p.y.workers.conf, hold=str(pc), hold_key="[workers] hold", hold_minutes=10.0)
    return pc


def test_n1_a_job_marked_now_starts_its_worker_at_once_with_every_account_busy_and_its_card_says_where_and_why(tmp_path, monkeypatch):
    p, ops, fam = owners(tmp_path, monkeypatch)
    long = full(p)
    rc, run = job_fire(p, tmp_path, "tally", room="work-room", now=True)
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row and not row["waiting"] and units(p) == [*long, row["id"]], f"a job marked now waited in a line ({run}, {row})"
    first = p.y.accounts[0].name
    line = words.WORKER_PAST_JOB.format(was=first, by=long[0], to=first)
    assert row["moved"] == line == f"{first} was busy with {long[0]}: started on {first} past the line, as its job says"
    for said in (words.WORKER_PAST_JOB, words.WORKER_PAST_LINE):       # whole on a phone's two lines, the why with it
        assert not [x for x in words.wrap(said.format(was="four", by="0a1b2c", to="five")) if x.endswith("...")], said
    shown = card_of(ops, row["id"]).splitlines()
    assert shown[1:1 + len(words.wrap(line))] == words.wrap(line), shown
    assert json.loads((Path(row["staging"]) / "worker.json").read_text())["asked"]["now"] is True and row["job"] == "tally"
    assert ops.notified == ops.sent == [] and fam.notified == fam.sent == [], "a job's start past the line posted a line of its own"
    assert not run["delivery"] and "on the owner's word" not in "\n".join(shown)


def test_n2_the_same_job_unmarked_waits_in_its_accounts_line_as_before_and_starts_when_it_frees(tmp_path, monkeypatch):
    p, ops, fam = owners(tmp_path, monkeypatch)
    long = full(p)
    rc, run = job_fire(p, tmp_path, "tally", room="work-room")
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row.get("waiting") == 1 and units(p) == long and row["moved"] is None, (run, row)
    assert card_of(ops, row["id"]).splitlines()[0] == f"{words.WORKING} worker waiting for an account"
    go(p.y.workers.complete(long[0]))                          # its account frees: the line goes on
    assert units(p) == [*long, row["id"]] and p.y.ledger.worker_get(row["id"])["waiting"] == 0


@pytest.mark.parametrize("marked", [True, False])
def test_n3_a_job_marked_now_starts_past_the_pcs_hold_its_card_saying_so_and_an_unmarked_one_waits_for_room(tmp_path, monkeypatch, marked):
    p, ops, fam = owners(tmp_path, monkeypatch)
    hold_on(p, tmp_path, monkeypatch)
    rc, run = job_fire(p, tmp_path, "tally", room="work-room", **({"now": True} if marked else {}))
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row, run
    if not marked:
        assert units(p) == [] and row["waiting"] == 1 and p.y.workers.live[row["id"]]["held"], "the PC's hold was not driven"
        assert words.WAITING_PC in card_of(ops, row["id"])
        return
    assert units(p) == [row["id"]] and not row["waiting"] and row["past"] == "now", f"a job marked now waited for the PC ({row})"
    shown = card_of(ops, row["id"])
    assert shown.count(words.PAST_NOW) == 1 and words.PAST_NOW == "started past the PC's hold, as asked"
    assert ops.notified == ops.sent == []


def test_n4_a_job_marked_now_with_a_line_on_its_week_starts_on_that_account_past_its_line_and_a_week_past_the_line_still_holds_it(tmp_path, monkeypatch):
    p, ops, fam = lined(tmp_path, monkeypatch, "tally", room="work-room", account="a0", now=True)
    first = busy(p)                                            # a0 busy, a1 free: a job with a line never moves off its account
    kept(p, a0=(69, 5), a1=(10, 5))
    rc, run = job_fire(p, tmp_path, "tally")
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row and not row["waiting"] and row["account"] == "a0" and units(p) == [first, row["id"]], (run, row)
    assert row["moved"] == words.WORKER_PAST_JOB.format(was="a0", by=first, to="a0")
    kept(p, a0=(72, 5), a1=(10, 5))                            # past its line: the mark starts no run the line holds
    rc, held = job_fire(p, tmp_path, "tally")
    assert assert_held(held, words.JOB_WEEK_PAST) and len(units(p)) == 2
    assert ops.notified == [("work-room", "job tally: not started, a0 reads 72% of its week, its line is 70%; next try Mar 4 05:06")]


def test_n5_the_mark_is_true_or_false_never_a_script_jobs_and_a_job_without_it_holds_what_it_held(tmp_path):
    assert make_job("tally", {**AGENT, "now": True}).now is True and make_job("tally", AGENT).now is False
    assert make_job("tally", {**AGENT, "now": False}).now is False and "now" in jobs.KEYS and "deadline" in jobs.KEYS["now"]
    when = {"schedule": "*:00", "tz": "UTC", "room": "r"}
    for raw, said in (({**AGENT, "now": "yes"}, "`now` must be true or false: true, and each run's worker starts at once, past the PC's "
                       "hold and its account's line"),
                      ({**AGENT, "now": 1}, "`now` must be true or false: true, and each run's worker starts at once, past the PC's "
                       "hold and its account's line"),
                      ({"kind": "script", "command": "true", "now": True, **when}, "a script job runs no worker, so it waits in no line; "
                       "`now` is for agent jobs"),
                      ({"kind": "note", "message": "x", "now": 1, **when}, "`now` must be true or false: true, and a note joins the turn "
                       "running in its room as it is due")):       # a note's own mark (tests/test_note_joins.py)
        with pytest.raises(JobError) as e:
            make_job("tally", raw)
        assert str(e.value) == said, raw
    plain, marked = make_job("tally", AGENT), make_job("tally", {**AGENT, "now": True})
    before = [[k, getattr(plain, k)] for k in jobs.CONTENT if k not in jobs.LATER]     # a taking's content before the key
    assert jobs.fingerprint(plain) == hashlib.sha256(json.dumps(before).encode()).hexdigest()[:16], "a job without the mark is another taking's"
    assert jobs.fingerprint(marked) != jobs.fingerprint(plain) and "now" in jobs.CONTENT and "now" in jobs.LATER
    path = write_jobs(tmp_path / "jobs.toml", '[jobs.tally]\nkind = "agent"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\nnow = true\n'
                                               'message = "Tally the shelf."\n')
    assert jobs.load(path) == ({"tally": marked}, {})         # the jobs file by hand


def test_n6_yerk_schedule_add_takes_the_mark_and_the_add_and_the_list_say_it(tmp_path, monkeypatch, capsys):
    priv, state = tmp_path / "private", tmp_path / "state"
    state.mkdir()
    path, sd = write_jobs(priv / jobs.FILE, ""), FakeSystemd(tmp_path / "units")
    monkeypatch.setattr(jobs, "Systemd", lambda: sd)
    monkeypatch.setattr(cli, "rooms", lambda p: {"r": {"timezone": "UTC"}})
    rest = ["--when", "*:0/45", "--what", "Tally the shelf.", "--room", "r", "--private", str(priv), "--state", str(state)]
    assert cli.main(["schedule", "add", "tally", "--now", *rest]) == 0
    assert capsys.readouterr().out.startswith(f"tally: calendar `*:0/45` UTC, agent job, room r, deliver announce, {MARKED}; next ")
    assert "\nnow = true\n" in path.read_text() and jobs.load(path)[0]["tally"].now is True and MARKED == words.JOB_NOW
    assert cli.main(["schedule", "add", "plain", *rest]) == 0
    assert MARKED not in capsys.readouterr().out and path.read_text().count("now = true") == 1
    assert cli.main(["jobs", "list", "--private", str(priv), "--state", str(state)]) == 0
    listed = {x.split(":")[0]: x for x in capsys.readouterr().out.splitlines()}
    assert listed["tally"].endswith(f"room r, agent, {MARKED}") and listed["plain"].endswith("room r, agent")
    assert cli.main(["schedule", "add", "poll", "--kind", "script", "--now", *rest]) == 1
    assert capsys.readouterr().err == "a script job runs no worker, so it waits in no line; `now` is for agent jobs\n"
    assert "poll" not in path.read_text() and sd.ours() == ["plain", "tally"]


def test_n7_the_schedule_tool_takes_the_mark_in_an_owner_room_and_a_room_with_people_sets_its_own_notes_alone(tmp_path, monkeypatch):
    p, ops, fam = owners(tmp_path, monkeypatch)
    tool = next(t for t in asyncio.run(mcp_server.build(p.y, p.y.port, p.y.hook).list_tools()) if t.name == "schedule")
    said = " ".join(str(tool.description).split())
    assert tool.inputSchema["properties"]["now"]["default"] is False and "`now` true for a run with a deadline" in said
    server, caller = mcp_server.build(p.y, p.y.port, p.y.hook), ["work-room"]
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: caller[0])

    def call(**args):
        got = asyncio.run(server.call_tool("schedule", {"action": "add", "when": "*:00", **args}))
        return json.loads((got[0] if isinstance(got, tuple) else got)[0].text)
    out = call(name="tally", what="Tally the shelf.", now=True)
    assert out["ok"] and out["now"] is True and out["kind"] == "agent", out
    plain = call(name="plain", what="Tally the shelf.")
    assert plain["ok"] and "now" not in plain and p.y.jobs.path.read_text().count("now = true") == 1
    found, rows = p.y.jobs.jobs(), {r["name"]: r for r in call(action="list")["jobs"]}
    assert found["tally"].now is True and found["plain"].now is False and rows["tally"]["now"] is True and "now" not in rows["plain"]
    kept_text, caller[0] = p.y.jobs.path.read_text(), "family-room"
    got = call(name="sort", kind="agent", what="Sort the recipes.", now=True)   # a room with people: its own notes alone, no worker's mark
    assert not got["ok"] and p.y.jobs.path.read_text() == kept_text, got
    tea = call(name="tea", kind="note", what="Tea at five.", now=True)    # ... and its own note's mark is the note's: it joins the turn running there
    assert tea["ok"] and tea["now"] is True and p.y.jobs.jobs()["tea"].now is True and "`now` true for one that must reach a turn" in said, tea
    assert call(name="scones", kind="note", what="Scones at six.")["ok"] and p.y.jobs.jobs()["scones"].now is False


def test_n8_a_silent_job_marked_now_posts_nothing_more_than_a_silent_job_does(tmp_path, monkeypatch):
    p, ops, fam = owners(tmp_path, monkeypatch)
    long = full(p)
    rc, run = job_fire(p, tmp_path, "tally", room="work-room", now=True, deliver="silent")
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and units(p) == [*long, row.get("id")], (run, row)
    posts = len(ops.cards)
    for name, text in OWN.items():                             # the run's files as its unit leaves them: it ended well
        (Path(row["staging"]) / name).write_text(text)
    go(p.y.workers.complete(row["id"]))
    run, row = p.y.ledger.job_run_get(run["id"]), p.y.ledger.worker_get(row["id"])
    assert (run["exit"], run["result"], run["delivery"]) == ("done", "done", "silent (deliver = silent)"), run
    assert (row["exit"], row["relay"], row["relay_note"]) == ("done", "skipped", "deliver = silent"), row
    assert ops.notified == ops.sent == [] and fam.notified == fam.sent == [] and not p.y.workers.waiting.get("work-room")
    assert {k for k, *_ in [*ops.cards[posts:], *ops.settled]} <= {f"worker:{w}" for w in (*long, row["id"])}


def test_n9_a_job_marked_now_for_a_room_with_people_is_that_rooms_one_worker_at_a_time_and_its_card_names_no_account(tmp_path, monkeypatch):
    p, ops, fam = owners(tmp_path, monkeypatch)
    long = full(p)
    rc, run = job_fire(p, tmp_path, "recipes", now=True)
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row.get("room") == "family-room" and units(p) == [*long, row["id"]], f"the job's worker waited in a line ({run}, {row})"
    spec = json.loads((Path(row["staging"]) / "worker.json").read_text())
    assert spec.get("people") is True and spec["asked"]["now"] is True and workers.kind_of(row) == "job"
    first, shown = p.y.accounts[0].name, card_of(fam, row["id"])
    assert row["moved"] == words.WORKER_PAST_JOB.format(was=first, by=long[0], to=first)       # the ledger's, the owner's to read
    assert words.wrap(row["moved"])[0] not in shown and not re.search(rf"\b({'|'.join(a.name for a in p.y.accounts)})\b", shown), shown
    rc, second = job_fire(p, tmp_path, "recipes")
    assert assert_held(second, words.JOB_ROOM_BUSY) and units(p) == [*long, row["id"]], "the mark started a second worker of a room with people"
    assert ops.notified == [("work-room", words.JOB_ROOM_BUSY_LINE.format(name="recipes", room="family-room", id=row["id"]))]
    assert fam.notified == fam.sent == []
