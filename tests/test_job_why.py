"""Checks that a job can say why it was made and what ends it: `why` and `ends` in its table, from the `schedule` tool and from `yerk schedule add`, one line of 200
characters at most each. The jobs list shows them, and neither changes when or how the job runs, nor which taking of its name it is. systemd is the jobs tests' stand-in."""
import asyncio
import json
import re
import shlex
import tomllib

import pytest

from yerk_ai import cli, jobs, mcp_server
from yerk_ai.jobs import JobError, make_job

from test_jobs import watch, watching
from test_jobs_care import Units, setup  # noqa: F401  (the worker fixture: fake units, a room)
from test_jobs_file import ask
from test_room_scope import install

FAIR = dict(action="add", name="fair", kind="script", when="*:0/30", what="true", deliver="tell")


@pytest.fixture
def box(tmp_path, monkeypatch):
    y = install(tmp_path)
    y.jobs.units = y.sd = Units(tmp_path / "units")
    monkeypatch.setattr(jobs, "Systemd", lambda *a: y.sd)
    return y


def tree(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_the_schedule_tool_takes_why_and_ends_and_the_list_shows_them(box):
    out = ask(box, "example-room", **FAIR, why="  the fair is on their list ", ends="2099-01-05")
    assert (out["why"], out["ends"]) == ("the fair is on their list", "2099-01-05")
    assert tomllib.loads(box.jobs.path.read_text())["jobs"]["fair"]["ends"] == "2099-01-05"
    listed = ask(box, "example-room", action="list")
    row, = [r for r in listed["jobs"] if r["name"] == "fair"]
    assert (row["why"], row["ends"]) == ("the fair is on their list", "2099-01-05")
    assert [x for x in listed["lines"] if " why: " in x or " ends: " in x] == [x for x in listed["lines"] if x.startswith("fair: ")]
    assert next(x for x in listed["lines"] if x.startswith("fair: ")).endswith("; why: the fair is on their list; ends: 2099-01-05")
    assert not [r for r in listed["jobs"] if r["name"] != "fair" and {"why", "ends"} & r.keys()]


def test_a_rooms_own_call_hands_both_through_the_server(box, monkeypatch):
    server = mcp_server.build(box, box.port, box.hook)
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "example-room")
    got = asyncio.run(server.call_tool("schedule", {**FAIR, "why": "on their list", "ends": "the fair closes"}))
    out = json.loads((got[0] if isinstance(got, tuple) else got)[0].text)
    assert out["ok"] and (box.jobs.jobs()["fair"].why, box.jobs.jobs()["fair"].ends) == ("on their list", "the fair closes")


def test_the_command_line_books_a_job_with_them_and_lists_them(box, capsys):
    yerk = lambda line: cli.main([*shlex.split(line), "--private", str(box.private), "--state", str(box.state)])  # noqa: E731
    assert yerk("schedule add fair --kind script --when *:0/30 --what true --room example-room --why 'on their list' --ends 'the fair closes'") == 0
    capsys.readouterr()
    assert yerk("jobs list") == 0 and capsys.readouterr().out.endswith("; why: on their list; ends: the fair closes\n")


@pytest.mark.parametrize("key", ["why", "ends"])
@pytest.mark.parametrize("value", ["x" * 201, "one line\nand another", 5, ["x"]])
def test_why_and_ends_are_one_line_of_200_characters_at_most(box, key, value):
    said = f"`{key}` must be one line of text, 200 characters at most"
    with pytest.raises(JobError, match=re.escape(said)):
        make_job("fair", {"kind": "script", "schedule": "*:0/30", "tz": "UTC", "room": "r", "command": "true", key: value})
    if isinstance(value, str):
        assert ask(box, "example-room", **FAIR, **{key: value}) == {"ok": False, "error": said} and "fair" not in box.jobs.jobs()


def test_ends_may_be_a_date_as_toml_writes_one():
    table = tomllib.loads('kind = "script"\nschedule = "*:0/30"\ntz = "UTC"\nroom = "r"\ncommand = "true"\nends = 2026-12-20\nwhy = "' + "x" * 200 + '"\n')
    assert (job := make_job("fair", table)).ends == "2026-12-20" and len(job.why) == 200


def test_a_job_whose_why_or_ends_changed_is_the_same_job_its_taking_and_its_timer_untouched(box):
    assert ask(box, "example-room", **FAIR, why="the fair")["ok"] and ask(box, "example-room", action="sync")["ok"]      # the example's own jobs' timers made too
    was, files, calls = box.jobs.jobs()["fair"], tree(box.state / "jobs"), len(box.sd.calls)
    units = {p.name: p.read_text() for p in box.sd.folder.iterdir()}
    box.jobs.path.write_text(box.jobs.path.read_text().replace('why = "the fair"', 'why = "the winter fair"\nends = "2099-01-05"'))
    p, _ = jobs.sync(box.jobs.path, box.sd, box.jobs.env())
    now = box.jobs.jobs()["fair"]
    assert "fair" in p.unchanged and (p.added, p.changed, p.removed) == ([], [], []) and box.sd.calls[calls:] == [] and tree(box.state / "jobs") == files
    assert {p.name: p.read_text() for p in box.sd.folder.iterdir()} == units and (now.why, now.ends) == ("the winter fair", "2099-01-05")
    assert now == was and jobs.fingerprint(now) == jobs.fingerprint(was) and not {"why", "ends"} & {*jobs.CONTENT}      # an agent run is retried over it too


def test_a_run_goes_on_with_its_job_as_a_why_changes_under_it(setup, tmp_path, monkeypatch):  # noqa: F811
    """The runner reads the job twice, and one that differs between is another's: its run would be of no taking, and held from a room with people."""
    v = watching(setup, tmp_path, watch("fair", "echo open"))
    jobs.run("fair", v.priv, v.state, v.sd, lambda p: {"ok": True})
    gen, real, seen = jobs.taken(v.state, "fair"), jobs.table_of, []

    def edited(path, name, text=None):                              # asked between the two reads
        if not seen:
            path.write_text(path.read_text().replace("command =", 'why = "the fair"\ncommand ='))
        seen.append(name)
        return real(path, name, text)
    monkeypatch.setattr(jobs, "table_of", edited)
    jobs.run("fair", v.priv, v.state, v.sd, lambda p: {"ok": True})
    assert seen and gen and [r["generation"] for r in v.j.ledger.job_runs(job="fair")] == [gen, gen] and jobs.load(v.priv / "jobs.toml")[0]["fair"].why == "the fair"
