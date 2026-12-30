"""Checks that a jobs file that does not read, or that something emptied, takes no timer out (jobs.unfit), on every road that syncs: the schedule tool in the
owner's room and in a room with people, `yerk jobs sync`, `yerk schedule`, `yerk setup`, a one-shot at its own end and one stopped by hand. Each time the timers
stand as they were, whoever asked is told what is wrong with the file, and with the file put right the next sync is a plain one. A file its last job was taken
out of is no such file, nor is one beside another install's timers. systemd is the jobs tests' stand-in."""
import asyncio
import json
import logging
import shlex
import shutil
import tomllib

import pytest

from yerk_ai import cli, doctor, jobs, setup, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.ledger import Ledger

from test_jobs import FakeSystemd, script
from test_jobs_care import Units, stop
from test_jobs_care import setup as worker_setup, care  # noqa: F401  (the worker fixture: fake units, a room)
from test_room_scope import install

NAMES = ("one", "two", "three")
THREE = "".join(script(n, "true") for n in NAMES)
ONCE = '[jobs.once]\nkind = "script"\nat = "2026-01-02 09:00"\ntz = "UTC"\nroom = "r"\ncommand = {}\n'
BEFORE, GONE = 1767225600.0, "is gone"                                # BEFORE: 2026-01-01 UTC, a day before the one-shot's time
BAD = {"a-bad-bracket": (lambda text: text.encode() + b"\n[broken\n", "jobs.toml does not read at line {n}"),
       "bytes-that-are-no-text": (lambda text: text.encode() + b"\n# \xff\n", "jobs.toml does not read at line {n}"),
       "no-table-of-jobs": (lambda text: b"jobs = 5\n", "jobs.toml: [jobs] must be a table of tables"),
       "no-bytes": (lambda text: b"", "jobs.toml is empty while timers made from it stand"),
       "a-comment-alone": (lambda text: b"# my jobs\n\n", "jobs.toml names no job while timers made from it stand"),
       "gone": (lambda text: None, "jobs.toml is not there while timers made from it stand")}
FAULTS = pytest.mark.parametrize("how", BAD)


def spoil(path, how, text=None):
    """The jobs file at `path` in the state `how`: what is said to be wrong with it."""
    text = path.read_text() if text is None else text
    data, why = BAD[how]
    path.unlink() if data(text) is None else path.write_bytes(data(text))
    return why.format(n=text.count("\n") + 2)


def told(why):
    return f"{why}, so nothing was added or removed and every timer stands as it was; put the file right, then ask again"


def as_is(sd, path):
    """The timers and the jobs file as they stand: each unit's text, the enabled ones, the file's bytes."""
    return {p.name: p.read_text() for p in sorted(sd.folder.iterdir())}, sorted(sd.enabled), path.read_bytes() if path.is_file() else GONE


@pytest.fixture
def box(tmp_path, monkeypatch, capsys):
    """An install whose family room has a note of its own beside the three jobs, their timers made. `y`, its yerkd; `yerk("jobs sync")` -> (exit, stdout, stderr)."""
    y = install(tmp_path, family=True)
    y.jobs.units = sd = Units(tmp_path / "units")
    monkeypatch.setattr(jobs, "Systemd", lambda *a: sd)
    (y.jobs.path).write_text(THREE.replace('room = "r"', 'room = "example-room"'))
    assert ask(y, "family-room", action="add", name="tea", kind="note", when="2099-01-03 10:00", what="Tell them the tea is ready.")["ok"]
    y.jobs.stamp_all()                                                          # as a start does: each job is then known for who it was set for
    assert ask(y, "example-room", action="sync")["ok"] and sorted(sd.enabled) == [f"yerk-job-{n}.timer" for n in ("one", "tea", "three", "two")]
    capsys.readouterr()

    def yerk(line):
        code = cli.main([*shlex.split(line), "--private", str(y.private), "--state", str(y.state)])
        return (code, *capsys.readouterr())
    y.sd, y.yerk = sd, yerk
    return y


def ask(y, room, **req):
    return asyncio.run(y.tool_schedule(room, req))


FOUR = dict(action="add", name="four", kind="script", when="*:30", what="true")
TOOL = {"an-add": ("example-room", FOUR), "a-remove": ("example-room", dict(action="remove", name="one")), "a-sync": ("example-room", dict(action="sync")),
        "a-remove-of-no-job": ("example-room", dict(action="remove", name="no-such")),
        "a-note-added-by-people": ("family-room", dict(action="add", name="cake", kind="note", when="2099-01-03 11:00", what="Tell them the cake is ready.")),
        "a-note-removed-by-people": ("family-room", dict(action="remove", name="tea")), "a-list-by-people": ("family-room", dict(action="list"))}


@FAULTS
@pytest.mark.parametrize("asked", TOOL)
def test_the_schedule_tool_touches_no_timer_and_no_line_of_a_jobs_file_that_lost_its_jobs_and_says_so(box, how, asked):
    """Every timer of the install went, that of each room's every job, and the tool said `removed: True`."""
    whole, room, req = box.jobs.path.read_text(), *TOOL[asked]
    why = spoil(box.jobs.path, how)
    was, calls = as_is(box.sd, box.jobs.path), len(box.sd.calls)
    assert ask(box, room, **req) == {"ok": False, "error": told(why)}
    assert (as_is(box.sd, box.jobs.path), box.sd.calls[calls:]) == (was, [])
    box.jobs.path.write_text(whole)                                             # put right: the next sync finds nothing to do
    p, _ = jobs.sync(box.jobs.path, box.sd, box.jobs.env())
    assert (sorted(p.unchanged), p.added, p.changed, p.removed, p.errors) == (["one", "tea", "three", "two"], [], [], [], {}) and box.sd.calls[calls:] == []


def test_a_removal_that_leaves_a_file_that_does_not_read_says_that_the_job_is_out_of_it_and_takes_no_timer_out(box, monkeypatch):
    """The file reads as it is asked and no more once the job's table is cut: that nothing was removed would not be so."""
    real = jobs.remove
    monkeypatch.setattr(jobs, "remove", lambda path, *a, **k: real(path, *a, **k) and bool(spoil(path, "a-bad-bracket")))
    timers = as_is(box.sd, box.jobs.path)[:2]
    out = ask(box, "example-room", action="remove", name="one")
    n = box.jobs.path.read_text().count("\n")
    assert out == {"ok": False, "error": f"one is out of the jobs file, but jobs.toml does not read at line {n}, so its timer stands with every other; put the file right, "
                                         "then sync"}
    assert as_is(box.sd, box.jobs.path)[:2] == timers and "[jobs.one]" not in box.jobs.path.read_text()
    box.jobs.path.write_text(box.jobs.path.read_text().removesuffix("\n[broken\n"))
    assert ask(box, "example-room", action="sync")["ok"] and sorted(box.sd.enabled) == [f"yerk-job-{n}.timer" for n in ("tea", "three", "two")]


def test_a_file_that_breaks_under_an_add_does_not_keep_the_new_job(box, monkeypatch):
    """It read as it was asked, and no more once the job was in it: told that nothing was added, so nothing of it stays."""
    real, timers = jobs.add, as_is(box.sd, box.jobs.path)[:2]
    monkeypatch.setattr(jobs, "add", lambda path, *a, **k: (real(path, *a, **k), spoil(path, "a-bad-bracket"))[0])
    out = ask(box, "example-room", **FOUR)
    assert not out["ok"] and out["error"].startswith("jobs.toml does not read at line ") and "[jobs.four]" not in box.jobs.path.read_text()
    assert as_is(box.sd, box.jobs.path)[:2] == timers


def test_a_jobs_file_that_cannot_be_opened_is_one_that_does_not_read(box, monkeypatch):
    def shut(path):
        raise PermissionError(13, "Permission denied", str(path))
    monkeypatch.setattr(jobs, "load_toml", shut)
    was = as_is(box.sd, box.jobs.path)
    assert ask(box, "example-room", action="remove", name="one") == {"ok": False, "error": told("jobs.toml cannot be read (Permission denied)")}
    assert as_is(box.sd, box.jobs.path) == was


@FAULTS
@pytest.mark.parametrize("line", ["jobs sync", "schedule remove one", "schedule add four --kind script --when *:30 --what true --room example-room"])
def test_no_command_touches_a_timer_from_a_jobs_file_that_lost_its_jobs(box, how, line):
    why = spoil(box.jobs.path, how)
    was, calls = as_is(box.sd, box.jobs.path), len(box.sd.calls)
    code = 2 if line == "jobs sync" or "does not read" in why else 1
    assert box.yerk(line) == (code, "", (why if "does not read" in why else told(why)) + "\n")            # the first: any command's line on such a file (cli.main)
    assert (as_is(box.sd, box.jobs.path), box.sd.calls[calls:]) == (was, [])


@pytest.mark.parametrize("how", ["no-bytes", "gone"])
def test_the_jobs_list_says_that_the_file_lost_its_jobs_and_promises_no_sync(box, how):
    why = spoil(box.jobs.path, how)
    code, out, err = box.yerk("jobs list")
    assert (code, err) == (1, "") and out.splitlines() == [f"timer yerk-job-{n}.timer: NOT IN THE JOBS FILE" for n in ("one", "tea", "three", "two")] + [
        f"! (file): cannot be scheduled: {why}"]


# a one-shot, whose own end syncs with nobody asking
@pytest.fixture
def shot(worker_setup, tmp_path):  # noqa: F811
    """Three jobs and a one-shot whose command is the test's, their timers made while its time was to come: shot(command) -> the jobs tests' manager."""
    def made(command):
        j, w, sd, priv, state, rec, ops = care(worker_setup, tmp_path, THREE)
        j.path.write_text(THREE + ONCE.format(json.dumps(command)))
        jobs.sync(j.path, sd, j.env(), now=BEFORE)
        assert len(sd.enabled) == 4
        j.sd, j.rec, j.ops = sd, rec, ops
        return j
    return made


@FAULTS
def test_a_one_shot_that_ends_on_a_jobs_file_that_lost_its_jobs_takes_no_timer_out_and_is_not_lost(shot, tmp_path, caplog, capsys, how):
    """Any one-shot that fired took every timer out so, with nobody asking. Its run is told and on record as ever, and it never fires again: its time is past."""
    j = shot(f"cat {tmp_path / 'spoilt'} > {tmp_path / 'private' / 'jobs.toml'}; echo done" if how != "gone" else f"rm {tmp_path / 'private' / 'jobs.toml'}; echo done")
    whole = j.path.read_text()
    (tmp_path / "spoilt").write_bytes(BAD[how][0](whole) or b"")
    timers = as_is(j.sd, j.path)[:2]
    with caplog.at_level(logging.INFO, "yerk.jobs"):
        assert jobs.run("once", j.private, j.state, units=j.sd, handoff=lambda p: asyncio.run(j.handle("", p["job"]))) == 0
    assert as_is(j.sd, j.path)[:2] == timers and ([x[1] for x in j.rec.sent], j.ops.notified) == (["done"], [])
    left = j.path.read_text(errors="replace") if j.path.is_file() else ""
    n = left.rstrip("\n").count("\n") + 1
    said = [r.getMessage() for r in caplog.records if r.name == "yerk.jobs" and "stands" in r.getMessage()]
    assert said == [f"job once: one-shot fired; {BAD[how][1].format(n=n)}, so its timer, which never fires again, stands until the file is put right "
                    "and synced"] and capsys.readouterr().err.count("one-shot") == 0
    row, = j.ledger.job_runs(job="once")
    assert (row["exit"], row["result"], row["delivery"]) == ("exited 0", "output", "delivered")
    assert ("[jobs.once]" in left) == (how == "bytes-that-are-no-text")          # its own lines are out where they can be told as they were when it fired
    j.path.write_text(left.split("\n[broken")[0] if how == "a-bad-bracket" else whole)                 # mended by hand, or put back as it was
    p, _ = jobs.sync(j.path, j.sd, j.env())
    assert (p.removed, sorted(p.unchanged), sorted(j.sd.enabled)) == (["once"], sorted(NAMES), sorted(f"yerk-job-{x}.timer" for x in NAMES))
    assert set(p.errors) <= {"once"} and all("is in the past" in x for x in p.errors.values())         # put back as it was, it is refused and runs no more


def test_a_one_shot_whose_lines_are_not_as_it_fired_in_a_file_that_does_not_read_leaves_them(shot, tmp_path):
    """The next table's header lost its bracket, so it reads as the one-shot's own last lines: they would go with it."""
    j = shot(f"cp {tmp_path / 'spoilt'} {tmp_path / 'private' / 'jobs.toml'}")
    j.path.write_text(ONCE.format(json.dumps(f"cp {tmp_path / 'spoilt'} {j.path}")) + "\n" + THREE)
    (tmp_path / "spoilt").write_text(text := j.path.read_text().replace("[jobs.one]", "jobs.one]"))
    timers = as_is(j.sd, j.path)[:2]
    assert jobs.run("once", j.private, j.state, units=j.sd, handoff=lambda p: asyncio.run(j.handle("", p["job"]))) == 0
    assert (as_is(j.sd, j.path)[:2], j.path.read_text()) == (timers, text)


@FAULTS
@pytest.mark.parametrize("by", ["the-tool", "no-daemon"])
def test_a_one_shot_stopped_as_the_jobs_file_lost_its_jobs_is_stopped_and_takes_no_timer_out(shot, monkeypatch, how, by):
    j = shot("sleep 600")
    j.ledger.job_run_add(job="once", kind="script", room="r", unit="yerk-job-once", planned=BEFORE, fired=BEFORE)
    j.sd.active, whole = {"yerk-job-once.service"}, j.path.read_text()
    monkeypatch.setattr(j.sd, "stop", lambda unit: spoil(j.path, how) and Units.stop(j.sd, unit))        # a stop may take minutes, and the file goes meanwhile
    timers = as_is(j.sd, j.path)[:2]
    out = stop(j, "once", "r") if by == "the-tool" else jobs.stop_now(j.private, j.state, j.sd, "once")
    n = (j.path.read_text(errors="replace") if j.path.is_file() else "").rstrip("\n").count("\n") + 1
    assert out["ok"] and out["line"].split("; next fire ")[1].split(f"; {words.JOB_STOP_UNTOLD}")[0] == (
        f"none: a one-shot; {BAD[how][1].format(n=n)}, so its timer, which never fires again, stands until the file is put right and synced")
    assert as_is(j.sd, j.path)[:2] == timers and [r["result"] for r in Ledger(j.state / "ledger.sqlite").job_runs(job="once")] == ["stopped"]
    j.path.write_text(whole)
    assert jobs.sync(j.path, j.sd, j.env())[0].removed == ["once"]


def test_a_one_shot_stopped_by_hand_leaves_lines_that_somebody_wrote_anew_in_a_file_that_does_not_read(shot, monkeypatch):
    j = shot("sleep 600")
    j.ledger.job_run_add(job="once", kind="script", room="r", unit="yerk-job-once", planned=BEFORE, fired=BEFORE)
    j.sd.active, new = {"yerk-job-once.service"}, j.path.read_text().replace("sleep 600", "sleep 900") + "\n[broken\n"
    monkeypatch.setattr(j.sd, "stop", lambda unit: j.path.write_text(new) and Units.stop(j.sd, unit))      # edited while the stop took its time
    assert jobs.stop_now(j.private, j.state, j.sd, "once")["ok"] and j.path.read_text() == new


@FAULTS
@pytest.mark.parametrize("by", ["the-tool", "no-daemon"])
def test_a_stop_asked_on_such_a_file_is_told_of_the_file_and_never_that_there_is_no_such_job(shot, how, by):
    j = shot("sleep 600")
    j.sd.active, why = {"yerk-job-once.service"}, spoil(j.path, how)
    was = as_is(j.sd, j.path)
    out = stop(j, "once", "r") if by == "the-tool" else jobs.stop_now(j.private, j.state, j.sd, "once")
    assert out == {"ok": False, "error": why} and as_is(j.sd, j.path) == was and j.sd.active


# `yerk setup`
@pytest.fixture
def layer(tmp_path, monkeypatch, capsys):
    """An install with three jobs, their timers made, and email on, which the mail watch, an ability that is a job, asks for first."""
    shutil.copytree(EXAMPLE_PRIVATE, priv := tmp_path / "private")
    (tmp_path / "state").mkdir()
    (priv / "jobs.toml").write_text(THREE)
    (priv / "secrets").mkdir(mode=0o700)
    (priv / "secrets" / "g").write_text("made-up\n")
    (priv / "secrets" / "g").chmod(0o600)
    (priv / "yerkd.toml").write_text(((priv / "yerkd.toml").read_text() if (priv / "yerkd.toml").is_file() else "") + (
        '\n[gmail]\nuser = "me' + '@example.test"\npassword_file = "secrets/g"\n'))
    monkeypatch.setattr(jobs, "Systemd", lambda *a: sd)
    jobs.sync(priv / "jobs.toml", sd := FakeSystemd(tmp_path / "units"), jobs.env_for(priv, tmp_path / "state"))

    def switch(to):
        code = setup.switch("mail-watch", to, priv, tmp_path / "state", restart=False)
        return code, capsys.readouterr().out.splitlines()
    return priv / "jobs.toml", sd, switch


@pytest.mark.parametrize("how", [h for h in BAD if h not in ("bytes-that-are-no-text", "no-table-of-jobs")])         # setup ends on those two before it writes
def test_setup_turns_no_job_on_or_off_over_a_jobs_file_that_lost_its_jobs(layer, how):
    path, sd, switch = layer
    assert switch(True)[0] == 0 and len(sd.enabled) == 4
    whole, why = path.read_text(), spoil(path, how)
    was, calls = as_is(sd, path), len(sd.calls)
    assert switch(True) == (2, [f"{words.NOT_DONE} mail-watch is not on: {why}; nothing written"])
    code, said = switch(False)
    assert (code, said) == (2, [f"{words.NOT_DONE} mail-watch is not off: {why}; nothing written"]) or how != "a-bad-bracket" and code == 0
    assert (as_is(sd, path), sd.calls[calls:]) == (was, [])
    path.write_text(whole)
    assert switch(False)[0] == 0 and sorted(sd.enabled) == sorted(f"yerk-job-{n}.timer" for n in NAMES)


@pytest.mark.parametrize("to", [True, False], ids=["on", "off"])
@pytest.mark.parametrize("how", [h for h in BAD if h != "bytes-that-are-no-text"])                                      # setup's own way back ends on that one
def test_a_file_that_goes_as_setup_writes_it_takes_no_timer_out_and_setup_puts_it_back(layer, monkeypatch, how, to):
    path, sd, switch = layer
    assert to or switch(True)[0] == 0
    real, was, why = setup.sync_jobs, as_is(sd, path), []

    def sync(private, state):                                                   # the file goes between its write and its sync
        why or why.append(spoil(path, how))
        return real(private, state)
    monkeypatch.setitem(setup.switch.__kwdefaults__, "sync", sync)
    code, said = switch(to)
    assert (code, said[-1]) == (1, f"{words.NOT_DONE} mail-watch failed: {told(why[0])}") and as_is(sd, path) == was


# what is no fault
def test_the_last_jobs_timer_goes_with_it_and_one_job_of_a_sound_file_goes_alone(box):
    for name in ("one", "two"):
        left = {n for n in ("one", "two", "three", "tea") if n >= name or n in ("three", "tea")} - {name}
        out = ask(box, "example-room", action="remove", name=name)
        assert out["ok"] and out["removed"] and f"- {name} (removed: not in the jobs file)" in out["diff"]
        assert set(jobs.load(box.jobs.path)[0]) == {n for n in left} - ({"one"} if name == "two" else set())
    assert box.yerk("schedule remove three")[0] == 0 and sorted(box.sd.enabled) == ["yerk-job-tea.timer"]
    assert ask(box, "family-room", action="remove", name="tea") == {"ok": True, "name": "tea", "removed": True}
    assert (box.sd.ours(), box.sd.enabled, box.jobs.path.read_text()) == ([], {}, "")                        # of no bytes, and by right
    assert box.yerk("jobs sync")[0] == 0 and ask(box, "example-room", **FOUR)["ok"]


def test_the_last_job_taken_out_beside_timers_of_jobs_that_left_the_file_by_hand_takes_all_of_them_along(box):
    """The file named a job as it was asked, so its having none is that removal's doing."""
    box.jobs.path.write_text(script("one", "true").replace('room = "r"', 'room = "example-room"'))
    assert ask(box, "example-room", action="remove", name="one")["ok"] and (box.sd.ours(), box.jobs.path.read_text()) == ([], "")


def test_a_person_who_emptied_the_file_to_end_every_job_puts_one_back_syncs_and_removes_it(box):
    """The guide's way, since an emptied file alone cannot be told from one that a full disk left."""
    whole, one = box.jobs.path.read_text(), script("one", "true").replace('room = "r"', 'room = "example-room"')
    box.jobs.path.write_text("")
    assert box.yerk("jobs sync")[0] == 2 and len(box.sd.enabled) == 4 and one in whole
    box.jobs.path.write_text(one)
    assert box.yerk("jobs sync")[0] == 0 and sorted(box.sd.enabled) == ["yerk-job-one.timer"]
    assert box.yerk("schedule remove one")[0] == 0 and (box.sd.ours(), box.sd.enabled) == ([], {})


def test_two_timers_beside_an_empty_file_are_a_fault_and_the_service_a_run_goes_on_with_is_no_timer(box):
    """Two is the least that the last job's own removal cannot leave behind."""
    box.jobs.path.write_text("".join(script(n, "true") for n in ("one", "two")).replace('room = "r"', 'room = "example-room"'))
    assert box.yerk("jobs sync")[0] == 0 and len(box.sd.enabled) == 2
    box.jobs.path.write_text("")
    assert box.yerk("jobs sync")[0] == 2 and len(box.sd.enabled) == 2
    (box.sd.folder / "yerk-job-two.timer").unlink()
    assert box.yerk("jobs sync")[0] == 0 and box.sd.ours() == []


def test_one_timer_beside_an_empty_file_may_be_its_last_jobs_and_goes_and_another_installs_count_for_nothing(box, tmp_path):
    (other := tmp_path / "other").mkdir()
    (other / "jobs.toml").write_text(script("mine", "true"))
    env = jobs.env_for(other, tmp_path / "other-state")
    jobs.sync(other / "jobs.toml", box.sd, env)
    (other / "jobs.toml").write_text("")
    was = sorted(box.sd.enabled)
    assert jobs.sync(other / "jobs.toml", box.sd, env)[0].removed == ["mine"] and sorted(box.sd.enabled) == [t for t in was if "mine" not in t]
    assert jobs.sync(other / "jobs.toml", box.sd, env)[0].removed == []


# yerkd's start, a timer that fires, and the doctor
@FAULTS
def test_a_start_on_a_jobs_file_that_lost_its_jobs_ends_no_jobs_taking_so_each_keeps_who_it_was_set_for(box, how):
    """The taking of a name that is not in the file ends at a start. With the file back a job had none, and a room with people holds a job nobody is known for."""
    had = {n: (jobs.taken(box.state, n), jobs.stamped(box.state, n, r)) for n, r in (("tea", "family-room"), ("one", "example-room"))}
    assert all(map(all, had.values()))
    whole = box.jobs.path.read_text()
    spoil(box.jobs.path, how)
    box.jobs.stamp_all()
    box.jobs.path.write_text(whole)
    assert {n: (jobs.taken(box.state, n), jobs.stamped(box.state, n, r)) for n, r in (("tea", "family-room"), ("one", "example-room"))} == had


@FAULTS
def test_a_job_that_fires_on_such_a_file_does_not_run_and_its_row_says_why(box, capsys, how):
    why, handed = spoil(box.jobs.path, how), []
    assert jobs.run("one", box.private, box.state, units=box.sd, handoff=lambda p: handed.append(p) or {"ok": True}) == 2
    row = box.ledger.job_runs(job="one", limit=1)[0]
    assert handed == [{"job": {"action": "no-jobs", "name": "one", "run": row["id"]}}]                # for the machine room's line, and nothing of the job
    assert (row["exit"], row["result"], capsys.readouterr().err) == ("not run", why, f"job one: {why}\n")


@FAULTS
def test_the_doctor_names_such_a_file_and_says_nothing_of_one_whose_last_job_was_taken_out(box, how):
    why = spoil(box.jobs.path, how)
    line, = doctor.job_review(box.private, box.state, BEFORE, box.sd)
    assert line.startswith(f"{doctor.RED} jobs: ") and (why in line or "cannot be read" in line) and line.endswith("no job was reviewed")
    for n in ("one", "two", "three"):
        for x in ("timer", "service"):
            box.sd.remove(f"yerk-job-{n}.{x}")
    assert how not in ("no-bytes", "a-comment-alone", "gone") or doctor.job_review(box.private, box.state, BEFORE, box.sd) == []


# Yerk's own removal: a job written by hand may have a text of several lines, and a line of that may begin with `[`, which was taken for the next table's
HAND = {"boxes": '"""Go down the list:\n[ ] milk\n[ ] eggs\n"""', "a-literal-text": "'''\n[the list](https://example.com) has a \\ in it\n'''",
        "the-tables-of-others": '"""They were booked so:\n[jobs.one]\nkind = "note"\n\n[jobs.two]\nkind = "note"\n"""',
        "quotes-of-its-own": '"""\\"""\n[x] says "it is done"\n[ ] ends in a "quote""""', "a-header-after-a-hash": '"""# no comment\n[jobs.two]  # nor this\n"""'}


@pytest.mark.parametrize("place", ["first", "in-the-middle", "last"])
@pytest.mark.parametrize("text", HAND)
def test_a_job_whose_own_text_has_a_line_that_begins_with_a_bracket_is_read_whole_and_removed_whole(tmp_path, text, place):
    """The rest of its text stayed behind, and the file read no more: no job ran and no timer could be touched until a person mended it."""
    by_hand = f'[jobs.by-hand]   # ["mine"], written by hand\nkind = "agent"\nschedule = "Mon 10:00"\ntz = "UTC"\nroom = "r"\nmessage = {HAND[text]}\n'
    tables = [script("one", "true", "# [ ] Sam's\n"), script("two", "echo '['")]
    tables.insert(["first", "in-the-middle", "last"].index(place), by_hand + "\n")
    (path := tmp_path / "jobs.toml").write_text(whole := "# my jobs\n\n" + "".join(tables))
    every = tomllib.loads(whole)["jobs"]
    assert sorted(every) == ["by-hand", "one", "two"] and jobs.table_of(path, "by-hand") == by_hand.strip()
    assert all(tomllib.loads(jobs.table_of(path, n)) == {"jobs": {n: every[n]}} for n in every)
    for name in every:                                                          # it goes whole, and so does each that stands beside it
        path.write_text(whole)
        assert jobs.remove(path, name) and tomllib.loads(path.read_text())["jobs"] == {n: x for n, x in every.items() if n != name}
        assert path.read_text().startswith("# my jobs\n") and jobs.table_of(path, name) == ""
        left = path.read_text()                                                 # gone, it is not found again in another's words
        assert not jobs.remove(path, name) and path.read_text() == left and jobs.add(path, name, every[name]).name == name


def test_the_tool_removes_such_a_job_and_the_file_reads_and_every_other_timer_stands(box):
    box.jobs.path.write_text(f'{box.jobs.path.read_text()}\n[jobs.by-hand]\nkind = "note"\nschedule = "Mon 10:00"\ntz = "UTC"\nroom = "example-room"\nmessage = {HAND["boxes"]}\n'
                             + script("four", "true").replace('room = "r"', 'room = "example-room"'))
    assert ask(box, "example-room", action="sync")["ok"] and len(box.sd.enabled) == 6
    out = ask(box, "example-room", action="remove", name="by-hand")
    assert (out["ok"], out["removed"]) == (True, True) and sorted(jobs.load(box.jobs.path)[0]) == ["four", "one", "tea", "three", "two"]
    assert sorted(box.sd.enabled) == [f"yerk-job-{n}.timer" for n in ("four", "one", "tea", "three", "two")]


def test_a_removal_from_a_sound_file_of_150_jobs_goes_over_it_once_and_parses_none_of_it(tmp_path, monkeypatch):
    """The work is counted and never timed: the look at where a table ends is one pass, and it ends at that table."""
    (path := tmp_path / "jobs.toml").write_text(whole := "".join(script(f"job-{i:03}", "true") for i in range(150)))
    seen, real = [], jobs.HEADS

    class Passes:
        def finditer(self, text):
            seen.append(0)
            for m in real.finditer(text):
                seen[-1] = m.end()
                yield m
    monkeypatch.setattr(jobs, "HEADS", Passes())
    monkeypatch.setattr(jobs.tomllib, "loads", lambda *a, **k: pytest.fail("the file was parsed"))
    for name, at in (("job-000", 2 * len(whole) // 150), ("job-149", len(whole) + 1)):
        path.write_text(whole)
        assert jobs.remove(path, name) and path.read_text().count("[jobs.") == 149 and f"[jobs.{name}]" not in path.read_text()
        assert len(seen) == 1 and seen.pop() <= at


# and while it stays so no job runs: the machine room hears of it once, and once more when it is over
STOPPED, GOING = "\N{LARGE RED CIRCLE} {why}: no job runs until it is put right", "\N{LARGE GREEN CIRCLE} the jobs file is put right: jobs run again"


@pytest.fixture
def firing(worker_setup, tmp_path):  # noqa: F811
    """Three jobs, their timers made: fire(name) runs one as its unit does, handed to the yerkd that is up; `ops.notified`, the machine room's lines."""
    j, w, sd, priv, state, rec, ops = care(worker_setup, tmp_path, THREE)
    j.sd, j.rec, j.ops, j.up = sd, rec, ops, True

    def handoff(payload):
        if not j.up:
            raise ConnectionRefusedError("no daemon")
        return asyncio.run(j.handle("", payload["job"]))
    j.fire_one = lambda name: jobs.run(name, priv, state, units=sd, handoff=handoff)
    return j


def lines(j):
    return [text for room, text in j.ops.notified if room == "ops"]


@FAULTS
@pytest.mark.parametrize("seen_by", ["the-next-run", "the-minutes-look"])
def test_the_first_job_that_cannot_run_on_such_a_file_is_said_once_and_so_is_its_end_and_a_second_time_it_breaks(firing, how, seen_by):
    """Nobody was told: each timer that fired left a row, and the first to hear of it was whoever read the doctor's findings."""
    whole = firing.path.read_text()
    first = STOPPED.format(why=spoil(firing.path, how))
    assert [firing.fire_one(n) for n in NAMES] == [2, 2, 2] and lines(firing) == [first]
    rows = firing.ledger.job_runs()
    assert [(r["job"], r["exit"], r["delivery"], r["message_ids"]) for r in rows] == [
        ("three", "not run", "none", None), ("two", "not run", "none", None), ("one", "not run", "alert: no job runs", "n1")]
    asyncio.run(firing.reconcile())                                             # it stays so: neither the minute's look nor a later run says a thing
    assert firing.fire_one("one") == 2 and lines(firing) == [first]
    firing.path.write_text(whole)
    if seen_by == "the-next-run":
        assert firing.fire_one("two") == 0 and lines(firing) == [first, GOING]          # with no look between
    asyncio.run(firing.reconcile())
    assert firing.fire_one("three") == 0 and lines(firing) == [first, GOING] and firing.rec.notified == []
    again = STOPPED.format(why=spoil(firing.path, how))
    assert [firing.fire_one(n) for n in NAMES] == [2, 2, 2] and lines(firing) == [first, GOING, again]


def test_a_restart_of_yerkd_says_neither_again_and_a_file_put_right_while_it_was_down_is_said(firing, worker_setup):  # noqa: F811
    whole, first = firing.path.read_text(), STOPPED.format(why=spoil(firing.path, "a-bad-bracket"))
    assert firing.fire_one("one") == 2 and lines(firing) == [first]

    def restarted():
        return jobs.Jobs(firing.private, firing.state, firing.ledger, {}, firing.rooms, firing.channels, firing.room_confs, {}, firing.workers, units=firing.sd)
    j = restarted()
    asyncio.run(j.handle("", {"action": "no-jobs", "name": "two", "run": firing.ledger.job_run_add(job="two", fired=BEFORE, exit="not run")}))
    asyncio.run(j.reconcile())
    assert lines(firing) == [first]
    firing.path.write_text(whole)
    j = restarted()
    asyncio.run(j.reconcile())
    assert lines(firing) == [first, GOING]
    asyncio.run(j.reconcile())
    asyncio.run(restarted().reconcile())                                        # said, and its row holds no streak open any more
    assert lines(firing) == [first, GOING] and [r["delivery"] for r in firing.ledger.job_runs(job="one")] == ["alert"]


def test_jobs_that_fire_in_one_second_on_such_a_file_make_one_line_and_so_do_two_that_find_it_put_right(firing, monkeypatch):
    """Their timers go off together, and the first one's post is still on its way as the others are handed over."""
    whole, first = firing.path.read_text(), STOPPED.format(why=spoil(firing.path, "no-bytes"))
    real, ids = firing.ops.notify, [firing.ledger.job_run_add(job=n, fired=BEFORE, ended=BEFORE, exit="not run") for n in NAMES]

    async def slow(*a, **k):
        for _ in range(5):
            await asyncio.sleep(0)                                              # the others have their turn of the loop meanwhile
        return await real(*a, **k)
    monkeypatch.setattr(firing.ops, "notify", slow)

    async def together(*asked):
        return await asyncio.gather(*(firing.handle("", a) for a in asked))
    asyncio.run(together(*({"action": "no-jobs", "name": n, "run": i} for n, i in zip(NAMES, ids))))
    assert lines(firing) == [first]
    firing.path.write_text(whole)

    async def looks():
        await asyncio.gather(firing.reconcile(), firing.reconcile())
    asyncio.run(looks())
    assert lines(firing) == [first, GOING]


def test_with_no_yerkd_up_the_row_alone_has_it_and_a_line_that_did_not_go_out_is_the_next_runs_to_say(firing, monkeypatch, capsys):
    why = spoil(firing.path, "a-bad-bracket")
    firing.up = False
    assert firing.fire_one("one") == 2 and lines(firing) == [] and capsys.readouterr().err == f"job one: {why}\n"
    assert [(r["result"], r["delivery"]) for r in firing.ledger.job_runs()] == [(why, "none")]
    firing.up, real = True, firing.ops.notify

    async def shut(*a, **k):
        raise RuntimeError("503")
    monkeypatch.setattr(firing.ops, "notify", shut)
    assert firing.fire_one("two") == 2 and lines(firing) == []
    monkeypatch.setattr(firing.ops, "notify", real)
    assert firing.fire_one("three") == 2 and lines(firing) == [STOPPED.format(why=why)]
    assert [r["delivery"] for r in firing.ledger.job_runs()] == ["alert: no job runs", "none", "none"]


def test_a_room_cannot_have_that_line_said_and_a_job_that_is_only_gone_from_a_sound_file_says_none(firing):
    rid = firing.ledger.job_run_add(job="one", fired=BEFORE, exit="not run")
    spoil(firing.path, "a-bad-bracket")
    assert asyncio.run(firing.handle("r", {"action": "no-jobs", "name": "one", "run": rid})) == {
        "ok": False, "error": "no action 'no-jobs'; actions: add, remove, keep, list, sync, stop"}
    firing.path.write_text(THREE.replace("[jobs.two]", "[jobs.two-b]"))
    assert firing.fire_one("two") == 2 and lines(firing) == []
    assert firing.ledger.job_runs(job="two")[0]["result"] == "no such job: not in the jobs file"
