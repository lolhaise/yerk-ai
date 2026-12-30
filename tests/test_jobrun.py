"""Checks a scheduled script's run the light way (yerk_ai/jobrun.py): what a unit starts, without the package's imports, where nothing its job stands on
changed since the whole way last ran it. The case behind it: 32 checks with nothing to say began in the same second of every minute, each a fresh
import of the package and three reads of its job's whole past on the daemon's event loop, and no message a person sent was heard meanwhile.
The cases: every ending is the whole way's, by its row, its files, its posts and its exit code; each file the note was made from sends the run the whole
way once it changes, and another job's change does not; a person's message in the middle of a burst; a script that hangs and one that dies beside
others; a daemon that goes down in the burst; and what a run's end costs the daemon, counted in sqlite's own steps, whatever the job ran before.
Every job, room and sentence is made up."""
import asyncio
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from yerk_ai import jobrun, jobs
from yerk_ai import words as W
from yerk_ai.config import REPO
from yerk_ai.ledger import RUN_INDEXES, MIGRATIONS, Ledger

from test_audience import until
from test_card_quiet import DEN, house  # noqa: F401  (house: a fixture)
from test_discord import ROOM_CH
from test_jobs import ran, runner, script, settled, setup, watch, watching  # noqa: F401  (setup: a fixture)
from test_ledger_hot_reads import steps

PLAY = '. "$YERK_STATE/play"'                       # a job's command: what the test last wrote there, so its table never changes
HEAVY = {"asyncio", "json", "logging", "pathlib", "tomllib", "typing", "urllib.request", "zoneinfo", "yerk_ai.config", "yerk_ai.ledger", "yerk_ai.workers"}


@pytest.fixture
def way(monkeypatch):
    """Both ways of a job of `v` (runner's, watching's) in this process: `whole`, as its unit's runner goes with no note; `light`, its exit code, or None
    where it left all of the run to the whole way. `asked`: each payload the daemon was handed."""
    monkeypatch.setattr(jobrun, "YOUNG", 0.0)       # the test's files are all a moment old

    class Way:
        asked: list = []

        def on(self, v, loop=None):
            self.v, self.asked = v, []
            v.j.stamp_all()                         # as the daemon's start leaves an install: each job's taking and its stamp kept
            monkeypatch.setenv("YERK_PRIVATE", str(v.priv))
            monkeypatch.setenv("YERK_STATE", str(v.state))

            def post(state, payload, *a, **k):
                self.asked.append(payload["job"])
                go = v.j.handle("", payload["job"])
                return asyncio.run_coroutine_threadsafe(go, loop).result(20) if loop else asyncio.run(go)
            monkeypatch.setattr(jobs, "post_control", post)
            return self

        def play(self, line):
            (self.v.state / "play").write_text(line + "\n")

        def whole(self, name):
            return jobs.run(name, self.v.priv, self.v.state, units=self.v.sd)

        def light(self, name):
            argv = ["-m", "run", name]
            if jobrun.light(argv):
                return 0
            return None if argv == ["-m", "run", name] else jobs.main(argv[1:])

        def row(self, name):
            return self.v.j.ledger.job_runs(job=name, limit=1)[0]
    return Way()


def files(folder):
    return {p.name: p.read_bytes() for p in Path(folder).iterdir()} if Path(folder).is_dir() else None


ENDS = {"nothing": "true", "a-finding": "echo a made-up finding", "a-blank-line": "printf ' \\n'", "a-word-on-stderr": "echo hm >&2",
        "a-file-of-its-own": "echo x > left", "an-error": "echo oops >&2; exit 3", "killed": "kill -9 $$", "a-hang": "sleep 30",
        "no-utf-8": "printf 'a\\377b\\n'", "too-much": "yes made-up | head -c 9000"}


@pytest.mark.parametrize("extra", ["", 'deliver = "silent"\n'], ids=["announce", "silent"])
@pytest.mark.parametrize("end", ENDS)
def test_every_ending_is_the_whole_ways_by_its_row_its_files_its_posts_and_its_exit_code(setup, tmp_path, way, monkeypatch, end, extra):  # noqa: F811
    v = runner(setup, tmp_path, "".join(script(n, PLAY, extra) for n in ("way-whole", "way-light")))
    way.on(v).play("true")
    assert way.whole("way-whole") == way.whole("way-light") == 0 and way.light("way-light") == 0 and len(way.asked) == 2     # its third run asked nobody
    way.play(ENDS[end])

    class Late(subprocess.Popen):                   # a hang's ten minutes gone at once
        def wait(self, timeout=None):
            if timeout == 600.0:
                raise subprocess.TimeoutExpired(self.args, timeout)
            return super().wait(timeout)
    if end == "a-hang":
        monkeypatch.setattr(jobrun.subprocess, "Popen", Late)
    said = []
    for go, name in ((way.whole, "way-whole"), (way.light, "way-light")):
        way.asked.clear()
        code, r = go(name), way.row(name)
        its_own = ("id", "job", "unit", "planned", "fired", "ended", "folder", "message_ids", "generation")
        said.append((code, {k: x for k, x in r.items() if k not in its_own}, files(r["folder"]), bool(r["message_ids"]),
                     r["generation"] == jobs.taken(v.state, name) != "", r["fired"] == r["planned"] <= r["ended"], r["unit"] == f"yerk-job-{name}",
                     Path(r["folder"]).parent == v.state / "jobs" / name))
        assert len(way.asked) == (0 if (end, name) == ("nothing", "way-light") else 1) or end in ("a-word-on-stderr", "a-file-of-its-own", "a-blank-line")
    assert said[0] == said[1]
    texts = lambda sent: [x[1].replace("way-whole", "J").replace("way-light", "J") for x in sent]  # noqa: E731
    for sent in (texts(v.rec.sent), texts(v.ops.notified)):
        assert sent[:len(sent) // 2] == sent[len(sent) // 2:]
    assert bool(v.rec.sent) == (end in ("a-finding", "no-utf-8", "too-much") and not extra)
    assert bool(v.ops.notified) == (end in ("an-error", "killed", "a-hang"))


def test_a_light_runs_row_says_of_its_job_all_the_whole_ways_does_after_a_start_too(setup, tmp_path, way):  # noqa: F811
    """What the daemon reads of a run's row and nowhere else: who it was made for, its zone, its cap, how its words go, whether its card stays. A note
    a start left that said "for nobody" would hold a finding back from the very people the job was set for."""
    v = watching(setup, tmp_path, watch("looks", "true").replace('tz = "UTC"', 'tz = "Asia/Tokyo"\ncap = 3\ncard = true'))
    way.on(v)
    jobs.stamp(v.state, "looks", "r", "others", jobs.taken(v.state, "looks"))
    v.j.stamp_all()                                                                      # the next start: its note, and no run before it
    assert way.light("looks") == 0
    light = way.row("looks")
    (v.state / "jobs/looks" / jobrun.NOTE).unlink()
    assert way.light("looks") is None and way.whole("looks") == 0
    its = ("kind", "room", "unit", "made", "deliver", "generation", "cap", "tz", "week_under", "card")
    assert [light[k] for k in its] == [way.row("looks")[k] for k in its]
    assert (light["made"], light["tz"], light["cap"], light["card"], light["deliver"]) == ("others", "Asia/Tokyo", 3.0, 1, "tell")


def line(v, name):
    """The job's unit as the sync writes it: its command line and its environment, started here."""
    text = jobs.unit_texts(jobs.load(v.priv / "jobs.toml", now=0)[0][name], jobs.Env(sys.executable, REPO, v.priv, v.state))[1]
    mine = dict(shlex.split(x.partition("=")[2])[0].split("=", 1) for x in text.splitlines() if x.startswith("Environment="))
    return next(shlex.split(x.partition("=")[2]) for x in text.splitlines() if x.startswith("ExecStart=")), {**os.environ, **mine}


def start(v, name, **env):
    argv, mine = line(v, name)
    return subprocess.Popen(argv, env={**mine, **env}, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=REPO)


def test_a_units_own_line_takes_the_light_way_with_no_daemon_up_and_none_of_the_packages_imports(setup, tmp_path, way):  # noqa: F811
    """The line is the one every install's units have, unchanged: `-P -m yerk_ai.jobs run NAME`."""
    v = runner(setup, tmp_path, script("looks", "true"))
    way.on(v).whole("looks")
    first = way.row("looks")
    p = start(v, "looks", PYTHONPROFILEIMPORTTIME="1")
    err = p.communicate(timeout=60)[1].splitlines()
    r = way.row("looks")
    assert p.returncode == 0 and r["id"] == first["id"] + 1 and not (v.state / "yerkd.json").exists()       # nobody to ask, and nobody asked
    assert (r["exit"], r["result"], r["delivery"], r["message_ids"]) == ("exited 0", "nothing", "silent (no output)", "") and not Path(r["folder"]).exists()
    got = {x.rpartition("|")[2].strip() for x in err if x.startswith("import time:")}
    bare = subprocess.run([sys.executable, "-P", "-c", "pass"], env={**os.environ, "PYTHONPROFILEIMPORTTIME": "1"}, capture_output=True, text=True).stderr
    assert "yerk_ai.jobrun" in got and not (got - {x.rpartition("|")[2].strip() for x in bare.splitlines()}) & HEAVY
    [said] = [x for x in err if " yerk.jobs " in x]
    assert said.endswith(f" yerk.jobs job looks: run {r['id']} fired 0.0 s after its time") and time.strptime(said[:19], "%Y-%m-%d %H:%M:%S")


# what a note stands on
def edit(v, code):
    (p := v.priv / "jobs.toml").write_text(p.read_text().replace('room = "r"', 'room = "r"\ncap = 3', 1))


def taken_anew(v, code):
    jobs.take(v.state, "looks", jobs.load(v.priv / "jobs.toml", now=0)[0]["looks"])


def stamped_anew(v, code):
    jobs.stamp(v.state, "looks", "r", "others", jobs.taken(v.state, "looks"))


CHANGES = {"its-table": edit, "its-taking": taken_anew, "its-stamp": stamped_anew,
           "the-code": lambda v, code: (code / "jobs.py").write_text("# another release\n"),
           "its-own-code": lambda v, code: (code / "jobrun.py").write_text("# another release\n"),
           "the-jobs-file-broken": lambda v, code: (v.priv / "jobs.toml").open("a").write("\n[[[\n"),
           "its-table-gone": lambda v, code: (v.priv / "jobs.toml").write_text(script("other", "true")),
           "its-note-gone": lambda v, code: (v.state / "jobs" / "looks" / jobrun.NOTE).unlink(),
           "its-note-cut": lambda v, code: (n := v.state / "jobs" / "looks" / jobrun.NOTE).write_text(n.read_text()[:200])}


@pytest.mark.parametrize("change", CHANGES)
def test_a_change_to_anything_a_note_stands_on_sends_the_run_the_whole_way(setup, tmp_path, way, monkeypatch, change):  # noqa: F811
    """Yesterday's command is never run, and nothing goes to the people a room answered yesterday."""
    v = runner(setup, tmp_path, script("looks", "true"))
    (code := tmp_path / "code").mkdir()
    for f in ("jobs.py", "jobrun.py"):
        shutil.copy(Path(jobrun.__file__).with_name(f), code / f)
    monkeypatch.setattr(jobrun, "__file__", str(code / "jobrun.py"))
    way.on(v).whole("looks")
    assert way.light("looks") == 0
    n = len(v.ledger.job_runs(job="looks"))
    CHANGES[change](v, code)
    assert way.light("looks") is None and len(v.ledger.job_runs(job="looks")) == n        # nothing begun: no row of its own beside the whole way's
    way.whole("looks")
    if change == "its-table":                       # edited in place: that run took the name anew, so the next one leaves the note
        assert way.light("looks") is None and way.whole("looks") == 0
    r = way.row("looks")
    if change in ("the-jobs-file-broken", "its-table-gone"):
        why = "no such job: not in the jobs file" if change == "its-table-gone" else "jobs.toml does not read at line 9"
        assert (r["exit"], r["result"]) == ("not run", why) and way.light("looks") is None
    else:
        assert r["result"] == "nothing" and way.light("looks") == 0
        kept = jobs.load(v.priv / "jobs.toml", now=0)[0]["looks"].cap, jobs.taken(v.state, "looks"), jobs.stamped(v.state, "looks", "r")
        assert (r := way.row("looks")) and (r["cap"], r["generation"], r["made"]) == kept


def test_another_jobs_change_leaves_the_light_way_open_and_the_jobs_file_is_read_once_for_it(setup, tmp_path, way, monkeypatch):  # noqa: F811
    """A reminder booked changes the jobs file, a few dozen times a day: the next minute's checks are not all the whole way's for it."""
    v = runner(setup, tmp_path, script("looks", "true"))
    way.on(v).whole("looks")
    reads, real = [], jobrun.tables
    monkeypatch.setattr(jobrun, "tables", lambda *a: reads.append(a) or real(*a))
    with (v.priv / "jobs.toml").open("a") as f:
        f.write('[jobs.booked]\nkind = "note"\nat = "2099-01-01 09:00"\ntz = "UTC"\nroom = "r"\nmessage = "a made-up reminder"\n')
    assert way.light("looks") == 0 and len(reads) == 1 and way.light("looks") == 0 and len(reads) == 1
    assert (v.state / "jobs" / "looks" / jobrun.NOTE).stat().st_mode & 0o777 == 0o600 and len(way.asked) == 1


def test_no_note_is_left_off_a_file_that_could_change_again_and_look_the_same_nor_for_a_one_shot(setup, tmp_path, way, monkeypatch):  # noqa: F811
    v = runner(setup, tmp_path, script("looks", "true") + '[jobs.once]\nkind = "script"\nat = "2099-01-01 09:00"\ntz = "UTC"\nroom = "r"\ncommand = "true"\n')
    left, real = [], jobrun.leave
    monkeypatch.setattr(jobrun, "leave", lambda state, name, fields: left.append(name) or real(state, name, fields))
    monkeypatch.setattr(jobrun, "YOUNG", 3600.0)
    way.on(v).whole("once")
    assert "once" not in left and "[jobs.once]" not in (v.priv / "jobs.toml").read_text() # it runs once, by the whole way
    way.whole("looks")
    assert not (note := v.state / "jobs" / "looks" / jobrun.NOTE).exists() and way.light("looks") is None
    monkeypatch.setattr(jobrun, "YOUNG", 0.0)
    jobrun.leave(str(v.state), "looks", [""] * 5 + ["a", "b\0c"])                          # a field that holds the parting would shift the ones after it
    assert not note.exists()


def test_a_daemons_start_leaves_every_checks_note_so_the_minute_after_a_deploy_is_like_any_other(setup, tmp_path, way, monkeypatch):  # noqa: F811
    """A deploy changes the code every note stands on and starts the daemon, which has loaded the package already: what 32 whole runs at once would make
    of their jobs it makes in one read. A job edited by hand meanwhile is taken anew first, and its note is of what it runs now."""
    v = runner(setup, tmp_path, script("looks", "true") + script("edited", "true") + '[jobs.once]\nkind = "script"\nat = "2099-01-01 09:00"\ntz = "UTC"\n'
               'room = "r"\ncommand = "true"\n[jobs.told]\nkind = "note"\nschedule = "*-*-* 09:00"\ntz = "UTC"\nroom = "r"\nmessage = "hello"\n')
    (code := tmp_path / "code").mkdir()
    for f in ("jobs.py", "jobrun.py"):
        shutil.copy(Path(jobrun.__file__).with_name(f), code / f)
    monkeypatch.setattr(jobrun, "__file__", str(code / "jobrun.py"))
    way.on(v)                                                                             # the daemon's start
    assert [way.light(n) for n in ("looks", "edited", "looks", "edited")] == [0] * 4
    assert len(way.asked) == 2                                                            # a job's first run ever has no good one before it
    (code / "jobs.py").write_text("# another release\n")
    (p := v.priv / "jobs.toml").write_text(p.read_text().replace('[jobs.edited]\n', '[jobs.edited]\ncap = 3\n'))
    assert way.light("looks") is way.light("edited") is None
    fresh = {jobrun.mark(code / f) for f in ("jobs.py", "jobrun.py")}
    monkeypatch.setattr(jobrun, "settled", lambda at: at not in fresh)                    # a deploy's files are a second old as the daemon starts
    v.j.stamp_all()                                                                       # its start on the new code
    assert way.light("looks") == 0 and len(way.asked) == 2
    assert way.light("edited") == 0 and way.row("edited")["cap"] == 3 and way.row("edited")["generation"] == jobs.taken(v.state, "edited")
    notes = lambda: {x.parent.name for x in (v.state / "jobs").glob(f"*/{jobrun.NOTE}") if x.unlink() is None}  # noqa: E731
    real = jobrun.tables

    def meanwhile(private):                                                               # somebody edits the file as a start reads it
        got = real(private)
        with p.open("a") as f:
            f.write("# a made-up remark\n")
        return got
    assert notes() == {"looks", "edited"}                                                 # no one-shot's, and no reminder's
    monkeypatch.setattr(jobrun, "tables", meanwhile)
    v.j.stamp_all()
    assert notes() == set()


def test_a_job_out_of_the_jobs_file_leaves_no_note_of_the_line_it_ran(setup, tmp_path, way):  # noqa: F811
    v = runner(setup, tmp_path, script("looks", "true"))
    way.on(v).whole("looks")
    assert "true" in (note := v.state / "jobs" / "looks" / jobrun.NOTE).read_text()
    assert asyncio.run(v.j.handle("", {"action": "remove", "name": "looks"}))["ok"] and not note.exists() and way.light("looks") is None


def test_no_note_is_left_where_a_file_changes_as_it_is_read(setup, tmp_path, way, monkeypatch):  # noqa: F811
    """The room gains a person between the read of the job's stamp and the note: what the run read is of before, and the next one reads it all again."""
    v = runner(setup, tmp_path, script("looks", "true"))
    way.on(v)
    real, note = jobrun.tables, v.state / "jobs" / "looks" / jobrun.NOTE
    note.unlink()                                                                         # the start's own

    def meanwhile(*a):
        stamped_anew(v, None)
        return real(*a)
    monkeypatch.setattr(jobrun, "tables", meanwhile)
    was = jobs.stamped(v.state, "looks", "r")
    way.whole("looks")
    assert not note.exists() and way.row("looks")["made"] == was != "others"
    monkeypatch.setattr(jobrun, "tables", real)
    assert way.light("looks") is None and way.whole("looks") == 0 and way.light("looks") == 0 and way.row("looks")["made"] == "others"


def test_a_good_run_after_a_failed_one_asks_the_daemon_once_which_mends_its_alert(setup, tmp_path, way):  # noqa: F811
    """A person's stop between the two is passed over, as Jobs.recovered passes it."""
    from test_jobs_care import Edits
    v = runner(setup, tmp_path, script("looks", PLAY))
    v.j.channels["ops"] = ops = Edits()
    way.on(v).play("true")
    way.whole("looks")
    way.play("exit 3")
    assert way.light("looks") == 1 and len(way.asked) == 2 and len(ops.notified) == 1
    rid = v.ledger.job_run_add(**{k: x for k, x in way.row("looks").items() if k in ("job", "kind", "room", "generation")}, fired=time.time())
    v.ledger.job_run_set(rid, ended=time.time(), exit="stopped", result="stopped", delivery="none")
    way.play("true")
    assert way.light("looks") == 0 and len(way.asked) == 3 and way.row("looks")["delivery"] == "silent (no output)"
    [(_, _, text)] = ops.edits
    assert text.startswith(f"{W.DONE} job looks is ok again at ")
    assert way.light("looks") == 0 and len(way.asked) == 3                                # and the next one asks nobody


# the burst
def test_a_persons_message_in_the_middle_of_a_burst_is_answered_while_every_check_still_runs(house, tmp_path, monkeypatch):  # noqa: F811
    """32 units at once, each script held in the middle of its run until the room has answered; and none of them asks the daemon anything."""
    h, n = house, 32
    monkeypatch.setattr(jobrun, "YOUNG", 0.0)
    h.room(DEN, ROOM_CH)
    v = type("V", (), {"priv": h.y.private, "state": h.y.state, "j": h.y.jobs, "sd": h.sd})
    os.mkfifo(gate := tmp_path / "hold")
    hold = os.open(gate, os.O_RDWR)                                                      # open both ways, so no script waits to open it
    names = [f"check-{i:02d}" for i in range(n)]
    with (v.priv / "jobs.toml").open("a") as f:
        f.write("\n" + "".join(watch(x, f': > "$YERK_WATCH_STATE/up"; read go < {gate}').replace('room = "r"', f'room = "{DEN}"') for x in names))
    v.j.stamp_all()
    os.write(hold, b"\n" * n)
    for x in names:                                                                      # each once the whole way, which leaves its note
        assert jobs.run(x, v.priv, v.state, units=h.sd, handoff=lambda p: h.do(v.j.handle("", p["job"]))) == 0
        (v.state / "jobs" / x / "watch" / "up").unlink()
    asked, real = [], h.y.control

    async def control(payload, auth=None):
        asked.append(payload)
        return await real(payload, auth)
    monkeypatch.setattr(h.y, "control", control)
    serve = asyncio.run_coroutine_threadsafe(h.y.serve_http(), h.d.loop)
    until(h.y.listening)
    h.y.write_status("test")
    assert jobs.post_control(v.state, {"job": {"action": "nothing"}})["ok"] is False and len(asked) == 1    # the daemon can be asked here
    units = [start(v, x) for x in names]
    try:
        until(lambda: all((v.state / "jobs" / x / "watch" / "up").exists() for x in names), 60)
        h.ask(DEN, "701", "a made-up question")
        h.ended(DEN)
        going = [r for r in h.ledger.job_runs(unended=True, limit=99) if r["job"] in names]
        assert h.answered("701")[0] == "answered" and len(going) == n                    # answered, and every check still in the middle of its run
        assert [m.content for m in h.sent(DEN) if not m.deleted and "a made-up question" in m.content]
        os.write(hold, b"\n" * n)
        assert [p.wait(60) for p in units] == [0] * n
    finally:
        os.write(hold, b"\n" * n)
        [p.communicate(timeout=60) for p in units]
        h.y.http.should_exit = True
        serve.result(20)
        os.close(hold)
    rows = [r for r in h.ledger.job_runs(limit=n) if r["job"] in names]
    assert len(rows) == n and {(r["exit"], r["result"], r["delivery"]) for r in rows} == {("exited 0", "nothing", "silent (no output)")}
    assert len(asked) == 1, "a check with nothing to say asked the daemon"


def test_a_script_that_hangs_one_that_dies_and_a_runner_killed_take_no_other_with_them(setup, tmp_path, way):  # noqa: F811
    s = {"hangs": 'echo $$ > "$YERK_STATE/hangs"; sleep 30 & sleep 30', "dies": "kill -9 $$", "cut": 'echo $$ > "$YERK_STATE/cut"; sleep 30',
         "well-1": "true", "well-2": "true"}
    v = runner(setup, tmp_path, "".join(script(n, f'[ ! -e "$YERK_STATE/go" ] || {{ {x}; }}', "cap = 0.02\n" if n == "hangs" else "") for n, x in s.items()))
    way.on(v)
    assert [way.whole(n) for n in s] == [0] * 5
    (v.state / "go").touch()
    units = {n: start(v, n) for n in s}
    until(lambda: (v.state / "cut").exists() and (v.state / "cut").read_text().strip())
    units["cut"].send_signal(signal.SIGKILL)                                             # the runner itself, as the box's memory killer ends one,
    os.killpg(int((v.state / "cut").read_text()), signal.SIGKILL)                        # and the rest of its unit with it
    codes = {n: (p.communicate(timeout=60), p.returncode)[1] for n, p in units.items()}
    rows = {n: way.row(n) for n in s}
    assert codes == {"hangs": 1, "dies": 1, "cut": -9, "well-1": 0, "well-2": 0}
    assert {n: r["exit"] for n, r in rows.items()} == {"hangs": "timed out", "dies": "exited -9", "cut": None, "well-1": "exited 0", "well-2": "exited 0"}
    assert {rows[n]["delivery"] for n in ("well-1", "well-2")} == {"silent (no output)"}
    with pytest.raises(ProcessLookupError):                                               # and nothing it started is left, in its group or the background
        until(lambda: os.killpg(int((v.state / "hangs").read_text()), 0))
    v.ledger.job_run_set(rows["cut"]["id"], fired=time.time() - 3600)                     # its unit's limit gone by
    asyncio.run(v.j.reattach())                                                           # and the next start says it was cut, as it always has
    assert way.row("cut")["result"] == "cut" and [x for _, x in v.ops.notified if x.startswith(f"{W.NOT_DONE} job cut failed")]


def test_a_runner_killed_with_its_program_is_closed_by_the_next_look_and_the_one_that_goes_beside_it_is_not(setup, tmp_path, way):  # noqa: F811
    wait = 'echo $$ > "$YERK_STATE/{n}"; while [ ! -e "$YERK_STATE/end" ]; do sleep 0.05; done'
    v = runner(setup, tmp_path, "".join(script(n, f'[ ! -e "$YERK_STATE/go" ] || {{ {wait.format(n=n)}; }}') for n in ("killed", "goes")))
    way.on(v)
    assert [way.whole(n) for n in ("killed", "goes")] == [0, 0]
    (v.state / "go").touch()
    units = {n: start(v, n) for n in ("killed", "goes")}                                  # the light way, each in a process of its own
    until(lambda: all((v.state / n).exists() and (v.state / n).read_text().strip() for n in units))
    units["killed"].send_signal(signal.SIGKILL)
    os.killpg(int((v.state / "killed").read_text()), signal.SIGKILL)
    units["killed"].communicate(timeout=60)
    v.sd.active.add("yerk-job-goes.service")
    asyncio.run(v.j.reconcile())
    assert v.sd.lists == 0 and {way.row(n)["ended"] for n in units} == {None}              # too young to ask systemd about
    for n in units:
        v.ledger.job_run_set(way.row(n)["id"], fired=time.time() - 121)
    asyncio.run(v.j.reconcile())
    assert (way.row("killed")["exit"], way.row("goes")["exit"], v.sd.lists) == ("cut", None, 2)
    assert [x for _, x in v.ops.notified] == [f"{W.NOT_DONE} job killed failed: it was killed"]
    (v.state / "end").touch()
    units["goes"].communicate(timeout=60)
    asyncio.run(v.j.reconcile())
    assert way.row("goes")["exit"] == "exited 0" and len(v.ops.notified) == 1


def test_a_daemon_that_goes_down_in_the_burst_loses_nothing_a_script_said(setup, tmp_path, way):  # noqa: F811
    """What three units printed while none was up is said at the next start, once: a watch's told by its room's session, a job's posted late. A check that
    said nothing owes nobody anything."""
    s = setup
    v = watching(setup, tmp_path, watch("finds", PLAY.replace("play", "finds")) + script("posts", PLAY.replace("play", "posts")) + script("looks", "true"))
    for n in ("finds", "posts"):
        (v.state / n).write_text("true\n")
    way.on(v)
    assert [way.whole(n) for n in ("finds", "posts", "looks")] == [0] * 3
    for n in ("finds", "posts"):
        (v.state / n).write_text(f"echo what {n} said\n")
    assert [p.wait(60) for p in [start(v, n) for n in ("finds", "posts", "looks")]] == [1, 1, 0]           # no yerkd.json: nobody listens
    assert way.row("looks")["delivery"] == "silent (no output)" and not v.asked and not v.rec.sent
    assert all(way.row(n)["delivery"].startswith(jobs.UNHEARD) and way.row(n)["result"] == "output" for n in ("finds", "posts"))

    async def again():
        v.w.begin(asyncio.get_running_loop())
        for _ in range(2):                                                               # a second start finds nothing left to say
            j = v.restart()
            await j.reattach()
            await settled(s.ledger, way.row("finds")["id"])
    asyncio.run(again())
    [(_, told)], [(_, posted, _)] = v.asked, v.rec.sent
    assert "what finds said" in told.text and posted.endswith("what posts said") and way.row("posts")["delivery"] == "delivered late"


def test_a_release_that_lands_while_a_script_runs_costs_nothing_the_script_found(setup, tmp_path, way, monkeypatch):  # noqa: F811
    """A light run loads the package only once its script has ended, and a release may have come in between. A name it moved from one file to another,
    met under the jobs.py that began the run, ended the run there: no end in its row, and what it found told to nobody."""
    v, code = runner(setup, tmp_path, script("finds", PLAY)), tmp_path / "code" / "yerk_ai"
    shutil.copytree(REPO / "yerk_ai", code, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(jobrun, "__file__", str(code / "jobrun.py"))                     # the note stands on the copy, which the release changes
    way.on(v).play("true")
    assert way.whole("finds") == 0
    assert (v.state / "jobs/finds" / jobrun.NOTE).read_text().split("\0")[:5] == jobrun.marks(str(v.priv), str(v.state), "finds")      # the light way
    way.play('touch "$YERK_STATE/on"; until [ -e "$YERK_STATE/go" ]; do sleep 0.05; done; echo a made-up finding')
    p = start(v, "finds", PYTHONPATH=str(code.parent))
    until(lambda: (v.state / "on").exists())
    for f in ("workers.py", "jobs.py"):
        (code / f).write_text(re.sub(r"\blast_message\b", "last_message_of", (code / f).read_text()))
    (v.state / "go").touch()
    assert p.wait(60) == 1 and (r := way.row("finds"))["ended"] and r["exit"] == "exited 0"           # 1: no daemon is up to take it
    assert r["result"] == "output" and r["delivery"].startswith(jobs.UNHEARD) and (Path(r["folder"]) / "stdout").read_text() == "a made-up finding\n"
    assert [x["exit"] for x in v.j.ledger.job_runs(job="finds")] == ["exited 0"] * 2                  # and the script ran once


def test_a_check_stopped_by_hand_in_the_middle_of_its_run_has_its_row_closed_as_stopped(setup, tmp_path, way):  # noqa: F811
    """The row is there from before the script starts, so a stop finds it (J1)."""
    v = runner(setup, tmp_path, script("looks", '[ ! -e "$YERK_STATE/go" ] || { echo $$ > "$YERK_STATE/up"; sleep 30; }'))
    way.on(v).whole("looks")
    (v.state / "go").touch()
    p = start(v, "looks")
    until(lambda: (v.state / "up").exists() and (v.state / "up").read_text().strip())
    v.sd.active.add("yerk-job-looks.service")
    v.sd.stop = lambda unit: (p.terminate(), os.killpg(int((v.state / "up").read_text()), signal.SIGTERM), p.wait(60), v.sd.active.discard(unit))[0] or ""
    out = jobs.stop_script(v.priv / "jobs.toml", v.sd, v.j.env(), v.ledger, v.j.jobs()["looks"], "the command line")
    p.communicate(timeout=60)
    r = way.row("looks")
    assert out["ok"] and out["closed"] == [r["id"]] and (r["exit"], r["result"], r["note"]) == ("stopped", "stopped", "stopped from the command line")


# what a run's end costs the daemon
def planted(v, name, n, gen, told=None):
    """`n` earlier quiet runs of the job."""
    v.j.ledger.db.execute("BEGIN")
    v.j.ledger.db.executemany("INSERT INTO job_runs (job, kind, room, fired, planned, ended, exit, result, delivery, message_ids, generation, told) VALUES "
                              "(?, 'script', 'r', ?, ?, ?, 'exited 0', 'nothing', 'silent (no output)', '', ?, ?)",
                              [(name, t, t, t + 1, gen, told) for t in range(1000, 1000 + n)])
    v.j.ledger.db.execute("COMMIT")


@pytest.mark.parametrize("taking", ["its-own", "one-before-it"])
@pytest.mark.parametrize("output", ["", "a made-up finding\n"], ids=["quiet", "a-finding"])
def test_a_runs_end_costs_the_daemon_the_same_whatever_its_job_ran_before(setup, tmp_path, output, taking):  # noqa: F811
    """The 17 seconds: `found` asked whether a finding of the watch was held back, the ledger had no row to answer with and read all 17,000 the job ever
    had, a page of the disk each, with its lock held on the event loop. `one-before-it`: the first run after the job was set again."""
    v = watching(setup, tmp_path, watch("short", "true") + watch("long", "true"))
    v.j = v.restart()                               # the daemon's start on this ledger
    cost = {}

    async def go():
        v.w.begin(asyncio.get_running_loop())
        for name, n in (("short", 20), ("long", 6000)):
            gen = jobs.taken(v.state, name)
            planted(v, name, n, gen if taking == "its-own" else "0" * 16)
            rid = v.j.ledger.job_run_add(job=name, kind="script", room="r", planned=1e9, fired=1e9, ended=1e9, exit="exited 0", generation=gen,
                                         made="", deliver="tell", cap=10.0, tz="UTC", folder=str(tmp_path / name))
            (tmp_path / name).mkdir()
            (tmp_path / name / "stdout").write_text(output)
            counted = [0]
            v.j.ledger.db.set_progress_handler(lambda: counted.__setitem__(0, counted[0] + 1), 50)
            r = await v.j.handle("", {"action": "result", "name": name, "run": rid, "exit": 0, "timed_out": False, "output": output, "stderr_tail": ""})
            v.j.ledger.db.set_progress_handler(None, 50)
            cost[name] = counted[0]
            assert r["ok"] and r["result"] == ("output" if output else "nothing")
            if output:
                await settled(v.j.ledger, rid)
    asyncio.run(go())
    assert cost["long"] <= cost["short"] + 12, f"{cost}: in ticks of 50 of sqlite's steps, 20 runs before it against 6,000"


def test_the_minutes_look_costs_32_quiet_checks_one_short_read_of_the_ledger_and_asks_systemd_nothing(setup, tmp_path):  # noqa: F811
    """The look that finds a run whose runner died comes by each minute, and all 32 may be open as it does. What they ran before adds nothing to it."""
    names = [f"check-{i}" for i in range(32)]
    v = runner(setup, tmp_path, "".join(script(n, "true") for n in names))
    v.ledger.index_runs()                           # as the daemon's start leaves the ledger
    cost = []
    for before in (0, 500):
        for n in names:
            planted(v, n, before, jobs.taken(v.state, n))
        now = time.time()
        opened = [v.ledger.job_run_add(job=n, kind="script", room="r", unit=f"{jobs.UNIT}{n}", planned=now, fired=now) for n in names]
        cost.append(steps(v.ledger, lambda: asyncio.run(v.j.reconcile()))[0])
        assert {v.ledger.job_run_get(i)["ended"] for i in opened} == {None}
        for i in opened:
            v.ledger.job_run_set(i, ended=now, exit="exited 0", result="nothing", delivery="silent (no output)")
    assert v.sd.lists == 0 and cost[1] <= cost[0] + 2, f"{cost} in ticks of sqlite's steps, no run before it against 16,000"


def test_a_watch_past_its_wakes_a_stop_by_hand_and_a_start_read_only_the_runs_they_are_about(setup, tmp_path):  # noqa: F811
    """Each asks of the runs held back, told, undelivered, still going or ended with nobody told: a handful, whatever the number of quiet ones among them."""
    v = watching(setup, tmp_path, watch("looks", "echo a made-up finding", "wakes = 1\n"))
    v.j = v.restart()                               # the daemon's start on this ledger
    cost = []

    async def go():
        v.w.begin(asyncio.get_running_loop())
        for n in (20, 6000):
            planted(v, "looks", n, gen := jobs.taken(v.state, "looks"))
            led = v.j.ledger
            cost.append(sum(steps(led, ask)[0] for ask in (
                lambda: led.job_runs(job="looks", delivery=jobs.HELD, limit=1, generation=gen), lambda: led.job_told("looks", time.time() - 60, generation=gen),
                lambda: led.job_takings("looks", jobs.HELD), lambda: led.job_runs(job="looks", delivery=f"{jobs.BATCHED}7", limit=10**6, generation=gen),
                lambda: led.job_runs(job="looks", unended=True, limit=10**6), lambda: led.job_runs(unended=True, limit=10**6),
                lambda: led.job_runs(undelivered=True, limit=10**6), lambda: led.job_runs(delivery=jobs.HELD, limit=10**6),
                lambda: led.job_runs(unsaid=True, limit=10**6))))
        await ran(v, "looks")                       # told
        await ran(v, "looks")                       # past its one wake in the hour: held
        rows = v.j.ledger.job_runs(job="looks", limit=2)
        await settled(v.j.ledger, rows[1]["id"])
        v.j.ledger.job_run_set(rows[1]["id"], told=time.time() - jobs.HOUR - 1)
        assert rows[0]["delivery"] == jobs.HELD and v.j.ledger.job_takings("looks", jobs.HELD) == [jobs.taken(v.state, "looks")]
        v.j.release("looks")
        return await settled(v.j.ledger, rows[0]["id"])
    assert asyncio.run(go())["delivery"] == "delivered" and len(v.asked) == 2 and cost[1] <= cost[0] + 4, cost


def test_the_daemons_start_gives_a_ledger_the_four_indexes_and_no_new_shape(setup, tmp_path):  # noqa: F811
    """No migration: the release before opens the ledger as it did. A run or the command line never makes them, which would hold the ledger meanwhile."""
    v = watching(setup, tmp_path, watch("looks", "true"))
    led = Ledger(v.state / "ledger.sqlite")
    named = lambda: {r[0] for r in led.db.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'job_runs'")}  # noqa: E731
    before = named()
    for _ in range(2):
        v.restart()
        assert named() - before == {"job_runs_loud", "job_runs_told", "job_runs_going", "job_runs_unsaid"} == set(RUN_INDEXES) and led.version() == MIGRATIONS[-1][0]


def test_a_light_run_writes_the_ledger_under_its_own_settings_and_carries_the_log_into_the_file(setup, tmp_path, way, monkeypatch):  # noqa: F811
    """`yerk room erase` finds no copy of a row that was changed (secure_delete), whichever way it was written; and once the log is half as long as
    the daemon would let it grow, a run writes it back in its own process, so the event loop never has to."""
    v = runner(setup, tmp_path, script("looks", "true"))
    way.on(v).whole("looks")
    asked, seen, real = ("secure_delete", "synchronous", "busy_timeout", "journal_mode", "wal_autocheckpoint"), [], sqlite3.connect
    of = lambda db: [db.execute(f"PRAGMA {x}").fetchone()[0] for x in asked]  # noqa: E731

    class Seen(sqlite3.Connection):
        def close(self):
            seen.append(of(self))
            super().close()
    monkeypatch.setattr(jobrun.sqlite3, "connect", lambda *a, **k: real(*a, **{**k, "factory": Seen}))
    assert way.light("looks") == 0
    [got], own = seen, of((led := v.ledger).db)
    assert got[:-1] == own[:-1] == [1, 1, 5000, "wal"] and 2 * got[-1] == own[-1]
    led.checkpoint()
    led.db.execute("PRAGMA wal_autocheckpoint=0")
    led.db.execute("CREATE TABLE filler (x TEXT)")
    led.db.executemany("INSERT INTO filler VALUES (?)", [("made-up filler " * 260,)] * 600)
    small = (v.state / "ledger.sqlite").stat().st_size
    assert way.light("looks") == 0 and (v.state / "ledger.sqlite").stat().st_size > small + 500 * 4096


def test_the_jobs_file_is_read_once_for_many_scripts_ends_and_no_notes_words_are_kept_of_it(setup, tmp_path, way, monkeypatch):  # noqa: F811
    told = '[jobs.told]\nkind = "note"\nschedule = "*-*-* 09:00"\ntz = "UTC"\nroom = "r"\nmessage = "a made-up person\'s words"\n'
    way.on(v := runner(setup, tmp_path, script("looks", "true") + told))
    reads, real = [], jobs.load
    monkeypatch.setattr(jobs, "load", lambda path, now=None: reads.append(path) or real(path, now))
    run = v.ledger.job_run_get(v.ledger.job_run_add(job="looks", kind="script", room="r", fired=1.0, generation=jobs.taken(v.state, "looks")))
    assert [v.j.job_of(run).cap for _ in range(5)] == [10.0] * 5 and len(reads) == 1 and set(v.j.read[1]) == {"looks"}
    (v.priv / "jobs.toml").write_text((v.priv / "jobs.toml").read_text().replace('command = "true"', 'command = "false"'))
    assert v.j.job_of(run) is None and len(reads) == 2                                    # its content is another's now
    monkeypatch.setattr(jobrun, "YOUNG", 3600.0)                                          # a file that could change again and look the same is read each time
    v.j.read = ("", {})
    assert [v.j.job_of(run) for _ in range(3)] == [None] * 3 and len(reads) == 5

