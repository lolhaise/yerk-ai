"""A unit signals only its own (yerk_ai/scope.py): behind the wall a kill of a process it did not start is refused, by the shell's
kill, pkill, killall or a program's own call, with the number typed or in a variable, and what it started itself it stops as
before; an open worker's unit, a job's script and a room's Claude Code each start behind it; Yerk's own checks of what runs read the
refusal as running, of the user's own process alone; a room is told of a refused kill with that very call, and `yerk stop` says stopped of what
is gone. The bystander is a sleep this test starts; every name and folder is made up. The tests that need the kernel's
wall are skipped where it has none, and one shows such a kernel starts the command all the same."""
from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from fake_channel import ConsoleChannel
from helpers import Driven
from test_people_workers import go, people
from test_trusted_room import layout
from yerk_ai import cli, curate, deploy, doctor, jobrun, jobs, memory, retention, scope, setup, status, words, workers
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomSpec

PY, FAKE, REPO = sys.executable, Path(__file__).with_name("fake_claude.py"), Path(__file__).parent.parent
MARK = f"bystander-of-the-wall-test-{os.urandom(5).hex()}"       # this run's alone: another run on the machine has a bystander too
WALLED = scope.walled               # this kernel's own answer: every other test's is conftest's, a yes
needs_wall = pytest.mark.skipif(not scope.walled(), reason="this kernel scopes no signals (Landlock's signal scope, Linux 6.12)")


@pytest.fixture
def bystander():
    """A process the test started, so one outside every wall made after it: still running at the end unless a test's kill got through."""
    p = subprocess.Popen([PY, "-I", "-S", "-c", "import time; time.sleep(120)", MARK])
    yield p
    p.kill()
    p.wait()


def behind(script, sh="sh", **k):
    return subprocess.run(scope.behind([sh, "-c", script]), capture_output=True, text=True, timeout=60, **k)


@needs_wall
def test_behind_the_wall_a_kill_of_a_process_it_did_not_start_is_refused_typed_or_from_a_variable(bystander):
    p = behind(f'kill {bystander.pid}; echo "typed $?"; P={bystander.pid}; kill -9 $P; echo "variable $?"; '
               f'kill -s TERM "$(echo {bystander.pid})"; echo "answer $?"; /bin/kill -KILL {bystander.pid}; echo "program $?"')
    assert p.stdout.split("\n")[:4] == ["typed 1", "variable 1", "answer 1", "program 1"]
    assert p.stderr.count("Operation not permitted") == 4 and bystander.poll() is None
    q = behind(f'exec {PY} -c "import os, signal; os.kill({bystander.pid}, signal.SIGKILL)"')         # a program's own call
    assert q.returncode == 1 and "PermissionError" in q.stderr and bystander.poll() is None


@needs_wall
def test_pkill_and_killall_behind_the_wall_end_nothing_outside_it(bystander):
    # "[b]ystander": the pattern names the bystander and never the shell that carries the pattern
    p = behind(f'pkill -KILL -f "[b]{MARK[1:]}"; echo "pkill $?"')
    assert "Operation not permitted" in p.stderr and bystander.poll() is None
    if shutil.which("killall"):
        # killall goes by a process's name: a bystander that takes a name this run made up (prctl 15, PR_SET_NAME; a copy of sleep
        # under it does not run where sleep is one program of many), so the line names that one process and no other on the
        # machine. The same line with no wall then ends it: the name found it, and the refusal was the wall's
        name = f"wall{os.urandom(5).hex()}"
        named = subprocess.Popen([PY, "-I", "-S", "-c", "import ctypes, sys, time\nctypes.CDLL(None).prctl(15, sys.argv[1].encode(), 0, 0, 0)\n"
                                  "print(1, flush=True)\ntime.sleep(120)", name], stdout=subprocess.PIPE)
        try:
            assert named.stdout is not None and named.stdout.readline() == b"1\n"             # it bears the name from here
            q = behind(f'killall -KILL {name}; echo "killall $?"')
            assert q.stdout == "killall 1\n" and "Operation not permitted" in q.stderr and named.poll() is None
            assert subprocess.run(["killall", "-KILL", name], capture_output=True, timeout=60).returncode == 0
            assert named.wait(timeout=30) == -signal.SIGKILL
        finally:
            named.kill()
            named.wait()
    if shutil.which("bash"):                                           # bash's own kill, the number in a variable
        b = subprocess.run(scope.behind(["bash", "-c", f'P={bystander.pid}; kill -KILL "$P"; echo "bash $?"']), capture_output=True, text=True, timeout=60)
        assert b.stdout == "bash 1\n" and "Operation not permitted" in b.stderr and bystander.poll() is None


# what another process holds open is not read from behind the wall: the sweep's and the doctor's look at it (retention.held) refuses
SEES = """import os, sys
from pathlib import Path
from yerk_ai import retention
want = {((st := os.stat(p)).st_dev, st.st_ino) for p in sys.argv[2:]}
try:
    print("sees", len(want & retention.held(Path(sys.argv[1]))))
except OSError as e:
    print("refused:", e.strerror)
"""


def listed(tmp_path, pid):
    """A process list of process `pid` alone, each entry the kernel's own: what held reads says nothing of the machine's other processes."""
    (proc := tmp_path / "proc").mkdir()
    for name in ("self", str(pid)):
        (proc / name).symlink_to(f"/proc/{name}")
    return proc


@needs_wall
def test_behind_the_wall_what_another_process_holds_open_is_not_read_and_held_refuses_where_it_said_nothing_is_held(tmp_path):
    (runs_in := tmp_path / "runs-in").mkdir()
    (opened := tmp_path / "open.txt").write_text("x")
    with open(opened) as f:
        holder = subprocess.Popen(["sleep", "120"], stdin=f, cwd=runs_in)        # outside the wall: a file open, running in a folder
    try:
        argv = [PY, "-c", SEES, str(listed(tmp_path, holder.pid)), str(opened), str(runs_in)]
        plain = subprocess.run(argv, capture_output=True, text=True, timeout=60, cwd=REPO)
        walled = subprocess.run(scope.behind(argv), capture_output=True, text=True, timeout=60, cwd=REPO)
        assert (plain.stdout, walled.stdout) == ("sees 2\n", f"refused: {retention.WALLED}\n"), (plain.stderr, walled.stderr)
    finally:
        holder.kill()
        holder.wait()


@needs_wall
@pytest.mark.parametrize("link", ["cwd", "fd/0"])
def test_a_refusal_on_a_working_folders_link_alone_or_an_open_files_alone_is_never_read_as_free(tmp_path, bystander, link):
    """The bystander's one link in a process list that names nothing else of it: refused from behind the wall, `held` says so."""
    (at := tmp_path / "proc" / str(bystander.pid) / link).parent.mkdir(parents=True)
    at.symlink_to(f"/proc/{bystander.pid}/{link}")
    (tmp_path / "proc" / "self").symlink_to("/proc/self")
    p = subprocess.run(scope.behind([PY, "-c", SEES, str(tmp_path / "proc"), os.devnull]), capture_output=True, text=True, timeout=60, cwd=REPO)
    assert p.stdout == f"refused: {retention.WALLED}\n", p.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every folder")
def test_a_process_with_a_right_this_one_has_not_is_no_wall_where_a_signal_reaches_it(tmp_path, bystander):
    """The user's own systemd has a right none of their other processes has, so the kernel keeps its folder from them all and its links are still
    theirs. Outside every wall, where the nightly sweep and doctor run beside it, held passes it by as before; from behind one it says so."""
    (shut := tmp_path / "shut").mkdir()
    (at := tmp_path / "proc" / str(bystander.pid) / "cwd").parent.mkdir(parents=True)
    at.symlink_to(shut / "in")
    (tmp_path / "proc" / "self").symlink_to("/proc/self")
    shut.chmod(0)
    try:
        with pytest.raises(PermissionError):
            os.stat(at)
        assert os.lstat(at).st_uid == os.geteuid() and retention.held(tmp_path / "proc") == set()
        if WALLED():
            p = subprocess.run(scope.behind([PY, "-c", SEES, str(tmp_path / "proc"), os.devnull]), capture_output=True, text=True, timeout=60, cwd=REPO)
            assert p.stdout == f"refused: {retention.WALLED}\n", p.stderr
    finally:
        shut.chmod(0o700)


def test_the_tests_ask_who_holds_a_file_of_a_process_list_with_this_run_alone_in_it(tmp_path):
    """What makes the sweep's and the doctor's tests as green behind a unit's wall as outside it (conftest, a_process_list_of_its_own): the
    machine's own list names the file another process holds, or refuses to say, and theirs names what this run holds and no more."""
    (ours := tmp_path / "ours.txt").write_text("x")
    (another := tmp_path / "another.txt").write_text("x")
    with open(another) as f:
        holder = subprocess.Popen(["sleep", "120"], stdin=f)
    try:
        with open(ours) as f:
            seen, at = retention.held(), [((st := os.stat(p)).st_dev, st.st_ino) for p in (ours, another)]
        assert at[0] in seen and at[1] not in seen
        assert at[1] in retention.held(listed(tmp_path, holder.pid))              # a list a test gives is read as it is
    finally:
        holder.kill()
        holder.wait()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every process's open files")
def test_a_process_that_shows_no_one_its_open_files_is_no_wall_and_held_goes_on_as_before(tmp_path):
    """One of this user's own that keeps them from every other process (not dumpable: the user's own session keeps such a one) is
    refused with no wall too, and the kernel gives its links to root: held passes it by as it does another user's."""
    shy = subprocess.Popen([PY, "-I", "-S", "-c", "import ctypes, time\nctypes.CDLL(None).prctl(4, 0, 0, 0, 0)\nprint(1, flush=True)\ntime.sleep(120)"],
                           stdout=subprocess.PIPE)
    try:
        assert shy.stdout is not None and shy.stdout.readline() == b"1\n"
        proc = listed(tmp_path, shy.pid)
        with pytest.raises(PermissionError):
            os.stat(proc / str(shy.pid) / "cwd")
        assert os.lstat(proc / str(shy.pid) / "cwd").st_uid != os.geteuid() and retention.held(proc) == set()
    finally:
        shy.kill()
        shy.wait()


@needs_wall
def test_what_it_started_itself_it_stops_as_before_by_number_and_by_name():
    # "sleep $N": the name pkill is given is the sleep's and never this shell's own line. Its seconds are this run's alone: a sleep of
    # the same seconds that another run started is outside the wall, and pkill would name the refusal. pkill is sent until it finds
    # the sleep: the shell's copy that becomes it bears the shell's line until then, and a pkill that looked that early found nothing
    own = f"60.{int.from_bytes(os.urandom(5), 'big'):013d}"
    p = behind(f'sleep 60 & kill $!; wait $!; echo "number $?"; N={own}; sleep $N & '
               'until pkill -f "[s]leep $N"; do sleep 0.01; done; wait $!; echo "name $?"')
    assert p.stdout == "number 143\nname 143\n" and "not permitted" not in p.stderr


@needs_wall
def test_a_stop_from_outside_reaches_a_process_behind_the_wall_and_it_is_the_command_under_the_same_number():
    p = subprocess.Popen(scope.behind(["sh", "-c", "echo $$; exec sleep 60"]), stdout=subprocess.PIPE, text=True)
    assert p.stdout is not None and int(p.stdout.readline()) == p.pid            # the wall became the command: no process between
    p.terminate()
    assert p.wait(timeout=30) == -signal.SIGTERM


def test_the_command_has_the_environment_folder_streams_and_signals_it_has_without_the_wall(tmp_path):
    env = {"A": "1", "PATH": os.environ["PATH"]}     # no LANG: the wall's interpreter sets LC_CTYPE for itself, never for the command
    # its signals are read by the shell itself: a fork holds them all back for a moment, and a reader it forks can come upon it in one
    shown = ("while read -r k v; do case $k in SigIgn:|SigBlk:) s=\"$s $k $v\";; esac; done </proc/$$/status; "
             "echo \"$(env | sort | tr '\\n' ' ')|$(pwd)|$(cat)|$s\"; echo e >&2; exit 7")

    def run(argv):
        return subprocess.run(argv, input="the prompt", capture_output=True, text=True, env=env, cwd=tmp_path, timeout=30)
    plain, walled = run(["sh", "-c", shown]), run(scope.behind(["sh", "-c", shown]))
    assert (walled.returncode, walled.stdout, walled.stderr) == (plain.returncode, plain.stdout, plain.stderr) == (7, plain.stdout, "e\n")
    assert f"|{tmp_path}|the prompt| SigBlk: " in walled.stdout and " SigIgn: " in walled.stdout and "LC_CTYPE" not in walled.stdout


def test_a_command_the_wall_cannot_start_is_127_and_one_line(tmp_path):
    p = subprocess.run(scope.behind([str(tmp_path / "not-there"), "x"]), capture_output=True, text=True, timeout=30)
    assert p.returncode == 127 and len(p.stderr.splitlines()) == 1 and str(tmp_path / "not-there") in p.stderr
    assert p.stderr.startswith("yerk wall: cannot start")


def test_a_kernel_with_no_such_wall_starts_the_command_all_the_same_and_the_doctor_says_so(bystander, monkeypatch, tmp_path):
    """A kernel that does not know the call (its number here one no kernel has): the command runs with no wall, nothing said to it."""
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (state := tmp_path / "state").mkdir()
    y = Yerkd(private, state, only_account=Account("one", tmp_path / "cfg"))

    def said():
        found: list[str] = []
        doctor.checks(y.private, y.state, {}, y.memory, time.time(), {}, found, True)
        return [x for x in found if "signals" in x]
    monkeypatch.setattr(scope, "walled", WALLED)                      # the doctor asks this kernel, as it does outside a test
    assert said() == ([] if scope.walled() else [f"{words.WORKING} {words.NO_SIGNAL_WALL}"])
    assert scope.WALL.count("c_long(444)") == 1
    monkeypatch.setattr(scope, "WALL", scope.WALL.replace("c_long(444)", "c_long(100444)"))
    assert scope.walled() is False
    p = behind(f'kill -0 {bystander.pid}; echo "reached $?"')
    assert (p.stdout, p.stderr, p.returncode) == ("reached 0\n", "", 0)
    assert said() == [f"{words.WORKING} {words.NO_SIGNAL_WALL}"]
    assert words.NO_SIGNAL_WALL.startswith("signals: ") and "Linux 6.12" in words.NO_SIGNAL_WALL and "\u2014" not in words.NO_SIGNAL_WALL


# what asks whether a process is there gets the wall's refusal for one of the user's outside it, and it is there; another user's refuses too, and is
# none of Yerk's: a number an old file names, handed on since
def refused(pid, sig):
    raise PermissionError(1, "Operation not permitted")


def gone(pid, sig):
    raise ProcessLookupError(3, "No such process")


def test_a_refused_signal_reads_as_running_where_the_process_is_the_users_own_and_as_gone_where_it_is_not(tmp_path, monkeypatch):
    assert scope.runs(os.getpid()) and not scope.runs(0) and not scope.runs(-1) and not scope.runs(2 ** 70)
    (tmp_path / "proc" / "4242").mkdir(parents=True)                  # this user's, as /proc shows whose a process is
    monkeypatch.setattr(scope, "PROC", str(tmp_path / "proc"))
    monkeypatch.setattr(os, "kill", refused)
    assert scope.runs(4242) and deploy.live(4242) and not scope.runs(0)
    assert not scope.runs(4243)                                       # in no list this user sees
    monkeypatch.setattr(os, "geteuid", lambda me=os.geteuid(): me + 1)
    assert not scope.runs(4242) and not deploy.live(4242)             # another user's
    monkeypatch.undo()
    monkeypatch.setattr(os, "kill", gone)
    assert not scope.runs(4242) and not deploy.live(4242)


@pytest.mark.skipif(os.geteuid() == 0 or os.stat("/proc/1").st_uid == os.geteuid(), reason="the first process here is this user's own")
def test_the_systems_first_process_is_there_and_is_not_one_of_yerks():
    with pytest.raises(PermissionError):
        os.kill(1, 0)
    assert not scope.runs(1)


def test_the_daemon_and_the_index_are_found_running_from_behind_the_wall(tmp_path, monkeypatch):
    """Each check of Yerk's own that a room's shell, its tools or a job's run makes: the daemon's pid and the index's refuse the signal. The same
    refusal of another user's process under an old file's number, and a number nobody has, read as nothing running."""
    for pid in ("4242", "4243"):
        (tmp_path / "proc" / pid).mkdir(parents=True)
    monkeypatch.setattr(scope, "PROC", str(tmp_path / "proc"))
    (state := tmp_path / "state").mkdir()
    (state / "secret").write_text("made-up-secret\n")
    (state / "yerkd.json").write_text(json.dumps({"pid": 4242, "port": 9, "secret_file": str(state / "secret"), "mode": "m", "rooms": ["a-room"]}))
    (state / "memory").mkdir()
    (state / "memory" / "index.json").write_text(json.dumps({"pid": 4243, "port": 9, "commit": "abc1234", "embeddings": {"key": True, "vectors": 3}}))
    (state / curate.RUN).write_text(json.dumps({"pid": 4242, "at": time.time(), "lines": []}))
    asked: list[str] = []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

        def read(self):
            return b'{"ok": true}'
    monkeypatch.setattr(jobs.urllib.request, "urlopen", lambda req, timeout=0: asked.append(req.full_url) or Answer())
    monkeypatch.setattr(os, "kill", refused)
    assert status.alive(state) is True
    assert jobs.post_control(state, {"action": "x"}) == {"ok": True} and asked == ["http://127.0.0.1:9/control"]
    assert deploy.indexed(state) == "abc1234"
    monkeypatch.delenv(memory.INDEX_SEEN, raising=False)
    assert memory.meaning_state(NS(index_status=state / "memory" / "index.json")) == "ok"      # type: ignore[arg-type]
    assert curate.line(state, time.time())[0] == ""                   # a curator's run goes on
    with deploy.index_held(state):
        assert os.environ.pop(memory.INDEX_SEEN) == "4243"
    me = os.geteuid()
    for why, said in (("another user's", refused), ("gone", gone)):
        monkeypatch.setattr(os, "kill", said)
        monkeypatch.setattr(os, "geteuid", lambda n=me + (said is refused): n)
        assert status.alive(state) is False and deploy.indexed(state) == "", why
        assert memory.meaning_state(NS(index_status=state / "memory" / "index.json")) == "no-index", why      # type: ignore[arg-type]
        with pytest.raises(ProcessLookupError) as e:
            jobs.post_control(state, {"action": "x"})
        assert jobs.not_listening(e.value) and len(asked) == 1, why
        assert curate.line(state, time.time())[0] == "curate cut off", why
        with deploy.index_held(state):
            assert memory.INDEX_SEEN not in os.environ, why


# the three starts
def test_an_open_workers_unit_starts_behind_the_wall_and_a_hidden_ones_behind_its_init_alone(tmp_path, monkeypatch):
    lines: list[list[str]] = []
    monkeypatch.setattr(workers.subprocess, "run", lambda cmd, **kw: lines.append(cmd) or NS(returncode=0, stderr=""))
    folder = tmp_path / "state" / "workers" / "abc123"
    unit = workers.Systemd(tmp_path / "state")
    unit.start("yerk-worker-abc123", ["the-command", "run"], {}, folder, folder / "o", folder / "e", 60, ["true"])
    monkeypatch.setattr(unit, "hides", lambda spec: True)              # its process list is its own: no other process to signal
    monkeypatch.setattr(unit, "sandbox", lambda cwd, env: [])
    unit.start("yerk-worker-abc124", ["the-command", "run"], {}, folder, folder / "o", folder / "e", 60, ["true"])
    told = [c[c.index("--") + 1:] for c in lines]
    assert told == [scope.behind(["the-command", "run"]), workers.init(["the-command", "run"])]
    assert told[0][:4] == [PY, "-I", "-S", "-c"] and told[0][4] == scope.WALL and scope.WALL not in told[1]


def test_an_open_worker_is_told_the_wall_before_it_meets_it_in_one_line_of_plain_words():
    assert workers.SIGNAL_WALL.startswith("- A signal from in here reaches only what your run started") and workers.SIGNAL_WALL.endswith(".\n")
    assert len(workers.SIGNAL_WALL) < 400 and "Operation not permitted" in workers.SIGNAL_WALL and "\u2014" not in workers.SIGNAL_WALL
    assert workers.SIGNAL_WALL.count("\n") == 1


@pytest.mark.parametrize("wall", [True, False])
def test_an_open_worker_is_told_of_the_wall_only_where_the_kernel_has_it_and_a_hidden_one_never(tmp_path, monkeypatch, wall):
    p = people(tmp_path, monkeypatch)
    monkeypatch.setattr(scope, "walled", lambda: wall)
    more = {"open": {}, "hidden": {"more": {"need": "need-7"}}}
    said = {k: (Path(go(p.y.workers.start("work-room", "Sort the shelf.", account="a0", **kw))[0]["staging"]) / "PROMPT.md").read_text() for k, kw in more.items()}
    assert said["open"].count(workers.SIGNAL_WALL) == int(wall) and workers.SIGNAL_WALL not in said["hidden"]
    assert ("A signal from in here" in said["open"]) is wall


@needs_wall
def test_a_jobs_script_runs_behind_the_wall_its_own_child_stopped_and_its_output_and_code_as_before(tmp_path, bystander):
    (folder := tmp_path / "run").mkdir()
    job = NS(name="a-job", room="a-room", tz="", deliver="", cap=1.0,
             payload=f'P={bystander.pid}; kill $P; echo "outside $?"; sleep 60 & kill $!; wait $!; echo "own $?"; exit 3')
    r = jobrun.run_script(job, folder)
    assert (r["exit"], r["timed_out"], r["output"]) == (3, False, "outside 1\nown 143\n")
    assert "Operation not permitted" in (folder / "stderr").read_text() and bystander.poll() is None


@needs_wall
def test_a_rooms_claude_code_starts_behind_the_wall_under_the_number_yerkd_knows_and_answers_as_ever(tmp_path, monkeypatch, bystander):
    first = tmp_path / "first"
    (claude := tmp_path / "claude").write_text(f'#!/bin/sh\nkill {bystander.pid} 2>/dev/null; echo "$? $$" >"{first}"\nexec "{FAKE}" "$@"\n')
    claude.chmod(0o700)
    monkeypatch.setenv("YERK_CLAUDE", str(claude))
    with Driven(RoomSpec(room="a-room", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"), tmp_path / "state") as rp:
        rp.start(fresh=True)
        assert rp.ask("the plan for the week", 30).text == "echo: the plan for the week"
        end = time.monotonic() + 10
        while not first.is_file() and time.monotonic() < end:
            time.sleep(0.02)
        assert first.read_text().split() == ["1", str(rp.proc.pid)] and bystander.poll() is None


def test_a_room_whose_claude_code_is_not_on_the_path_fails_its_start_as_before(tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(tmp_path / "no-such-claude"))
    rp = Driven(RoomSpec(room="a-room", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"), tmp_path / "state")
    with pytest.raises(FileNotFoundError):
        rp.start(fresh=True)


# a room's kill that its start's wall refused is told with that very call, and how it ends one an earlier start left, where its shell can
TOLD = "[signals] Refused, and nothing is broken: a kill in here reaches only what this start of the room started, and that leaves out {pids}."
WAY = " One that an earlier start of this room left running is ended by `{command}`."


def roomy(tmp_path, monkeypatch, shell="[rooms.work-room.sandbox]\nenabled = false\n", group="room-work-room", room="work-room", allow=True):
    """A yerkd with an owner room, its shell outside Claude Code's sandbox and Bash allowed, and one with people. The room's Claude Code is a
    process of this test's, younger than the bystander, in `group`; the bystander is in it too."""
    home, private, state = layout(tmp_path, monkeypatch)
    with open(private / "rooms.toml", "a") as f:
        f.write(shell)
    y = Yerkd(private, state)
    y.add_room(room, ConsoleChannel())
    if allow:
        y.room_confs[room]["allow"] = ["Bash", *(y.room_confs[room].get("allow") or [])]
    claude = subprocess.Popen(["sleep", "120"])
    monkeypatch.setattr(y.rooms[room], "rp", NS(proc=claude, turn=None, alive=lambda: True))
    monkeypatch.setattr(scope, "group", lambda pid="self": f"/user.slice/yerkd.service/{group}")

    def back(command, out, code=1):
        """What yerkd's hook tells the room beside a shell command that came back with `out`; "" for nothing."""
        event = "PostToolUseFailure" if code else "PostToolUse"
        came = {"error": f"Exit code {code}\n{out}"} if code else {"tool_response": {"stdout": "", "stderr": out, "interrupted": False}}
        r = asyncio.run(y.hook({"hook_event_name": event, "session_id": "s", "tool_name": "Bash", "tool_use_id": "t", "tool_input": {"command": command}, **came},
                               {"kind": "room", "room": room}))
        return dict(r.get("hookSpecificOutput") or {}).get("additionalContext", "")
    return y, back, claude


@pytest.fixture
def ended():
    """The processes a test starts in a room's name, ended with it."""
    ps: list[subprocess.Popen] = []
    yield ps
    for p in ps:
        p.kill()
        p.wait()


def yerk(*args):
    """The command that ends one, in full: it is found whatever the room's PATH is."""
    return shlex.join([*setup.yerk_argv(), "stop", *(str(a) for a in args)])


@needs_wall
@pytest.mark.skipif(not shutil.which("bash"), reason="no bash here, a room's shell")
@pytest.mark.parametrize("sends", ["kill {p}", "P={p}; kill -9 $P", "kill {p} || true", "sh -c 'kill {p}'", "sh -c 'P={p}; kill $P'", "/bin/kill -KILL {p}",
                                   "pkill -KILL -f '[b]{mark}'", "echo {p} | xargs kill", "kill {p} 2>/dev/null",
                                   "kill -0 {p} 2>/dev/null && echo up || echo 'no kill needed: down'"])
def test_a_rooms_refused_kill_is_told_with_that_very_call_and_the_command_in_it_ends_the_process(tmp_path, monkeypatch, bystander, ended, sends):
    """The kernel's own refusal, as each program says it or keeps it to itself, then the hook's answer to that very call; and the command it
    names, run as it stands by a shell with nothing of Yerk's on its PATH, ends the process and says so."""
    y, back, claude = roomy(tmp_path, monkeypatch)
    ended.append(claude)
    command = sends.format(p=bystander.pid, mark=MARK[1:])
    p = behind(command, "bash")
    assert bystander.poll() is None                                  # refused: it runs on
    unsaid = sends.startswith("sh -c 'P=")                           # sh's own kill names no number, and here none was typed
    want = yerk("PID" if unsaid else bystander.pid)
    assert back(command, p.stdout + p.stderr, p.returncode) == TOLD.format(pids="this process" if unsaid else bystander.pid) + WAY.format(command=want)
    if sends == "kill {p}":
        asks = {"hook_event_name": "PreToolUse", "session_id": "s", "tool_name": "Bash", "tool_use_id": "u", "tool_input": {"command": want, "description": "end it"}}
        assert asyncio.run(y.hook(asks, {"kind": "room", "room": "work-room"})) == {}                       # no gate of Yerk's has a word on it
        env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(REPO), "HOME": str(tmp_path)}
        r = subprocess.run(["sh", "-c", want], capture_output=True, text=True, timeout=60, env=env)
        assert (r.returncode, r.stdout) == (0, f"{words.DONE} stopped {bystander.pid}\n") and bystander.wait(timeout=30) == -signal.SIGTERM, r.stderr


def test_what_each_kill_program_prints_of_a_refusal_is_read_with_its_number(tmp_path, monkeypatch, bystander, ended):
    y, back, claude = roomy(tmp_path, monkeypatch)
    ended.append(claude)
    n, word = bystander.pid, TOLD.format(pids=bystander.pid) + WAY.format(command=yerk(bystander.pid))
    for out in (f"bash: line 1: kill: ({n}) - Operation not permitted", f"./stop.sh: line 3: kill: ({n}) - Operation not permitted",
                f"/bin/kill: ({n}): Operation not permitted", f"kill: sending signal to {n} failed: Operation not permitted",
                f"pkill: killing pid {n} failed: Operation not permitted", f"tmux: server({n}): Operation not permitted\ntmux: no process found",
                f"(eval):kill:1: kill {n} failed: operation not permitted", f"bash: line 1: kill: (-{n}) - Operation not permitted"):
        assert back("./stop.sh", out) == word, out
    line = f"bash: line 1: kill: ({n}) - Operation not permitted"
    for tool, given, got in (("Bash", {}, line), ("TaskOutput", {"task_id": "b1"}, {"status": "done", "task": {"output": f"up\n{line}\n"}}),
                             ("Read", {"file_path": "/tmp/claude/a-room/tasks/b1.output"}, {"type": "text", "file": {"content": f"up\n{line}\n", "numLines": 2}})):
        r = asyncio.run(y.hook({"hook_event_name": "PostToolUse", "session_id": "s", "tool_name": tool, "tool_input": given, "tool_response": got},
                               {"kind": "room", "room": "work-room"}))              # a text alone; one left in the background, its output come later
        assert r["hookSpecificOutput"]["additionalContext"] == word, tool
    others = [2 ** 26, *([] if scope.runs(1) else [1])]                      # a number no process has, and the system's first where it is another user's
    many = "".join(f"pkill: killing pid {p} failed: Operation not permitted\n" for p in (n, *others, claude.pid))
    assert back("pkill -f x", many) == TOLD.format(pids=f"{n} and {claude.pid}") + WAY.format(command=yerk(n, claude.pid))


def test_a_command_that_failed_for_another_reason_is_told_nothing_of_a_wall(tmp_path, monkeypatch, bystander, ended):
    y, back, claude = roomy(tmp_path, monkeypatch)
    ended.append(claude)
    n, late = bystander.pid, subprocess.Popen(["sleep", "120"])                      # `late`: started since this start's Claude Code
    ended.append(late)
    over = subprocess.Popen(["true"])
    over.wait()
    for command, out in ((f"kill {over.pid}", f"bash: line 1: kill: ({over.pid}) - No such process"),
                         (f"kill {over.pid} 2>/dev/null", ""), (f"kill {late.pid} 2>/dev/null", ""),
                         ("kill 1", "bash: line 1: kill: (1) - Operation not permitted") if not scope.runs(1) else ("true", ""),   # another user's
                         (f"kill -FOO {n}", "bash: line 1: kill: FOO: invalid signal specification"),
                         ("chmod 600 kill", "chmod: changing permissions of 'kill': Operation not permitted"),
                         (f"cat /proc/{n}/environ", f"cat: /proc/{n}/environ: Permission denied"), (f"echo kill {n}", ""), ("false", ""),
                         (f"grep x old.log; kill {over.pid}", f"old.log: kill: ({over.pid}) - Operation not permitted"),
                         (f"kill {'9' * 5000}", f"bash: line 1: kill: ({'9' * 5000}) - Operation not permitted"), (f"kill {'9' * 5000}", "")):
        assert back(command, out) == back(command, out, 0) == "", command
    for path in ("notes.md", "/srv/tasks/notes.md", "/srv/a.output"):                # a file that holds such a line is no kill of the room's
        said = {"hook_event_name": "PostToolUse", "tool_name": "Read", "tool_input": {"file_path": path}, "session_id": "s",
                "tool_response": f"kill: ({n}) - Operation not permitted"}
        assert asyncio.run(y.hook(said, {"kind": "room", "room": "work-room"})) == {}, path
    monkeypatch.setattr(scope, "walled", lambda: False)                              # a kernel with no wall: a kill that says nothing went through
    assert back(f"kill {n} 2>/dev/null", "") == ""


@pytest.mark.parametrize("case", ["its shell in the sandbox", "in no group of its own", "Bash not allowed whole", "a room with people"])
def test_a_room_whose_shell_cannot_run_the_command_is_told_the_first_half_alone(tmp_path, monkeypatch, bystander, ended, case):
    how = {"its shell in the sandbox": {"shell": ""}, "in no group of its own": {"group": "daemon"}, "Bash not allowed whole": {"allow": False},
           "a room with people": {"room": "family-room", "group": "room-family-room"}}[case]
    y, back, claude = roomy(tmp_path, monkeypatch, **how)
    ended.append(claude)
    assert back(f"kill {bystander.pid}", f"bash: line 1: kill: ({bystander.pid}) - Operation not permitted") == TOLD.format(pids=bystander.pid)


def test_the_command_names_the_rooms_own_among_the_refused_and_a_refusal_rides_beside_the_memory_line(tmp_path, monkeypatch, bystander, ended):
    y, back, claude = roomy(tmp_path, monkeypatch)
    ended += [claude, (other := subprocess.Popen(["sleep", "120"]))]
    monkeypatch.setattr(scope, "group", lambda pid="self": "/user.slice/yerkd.service/room-" + ("another-room" if pid == other.pid else "work-room"))
    out = "\n".join(f"pkill: killing pid {p} failed: Operation not permitted" for p in (other.pid, bystander.pid))
    line = TOLD.format(pids=f"{other.pid} and {bystander.pid}") + WAY.format(command=yerk(bystander.pid))
    assert back("pkill sleep", out) == line
    monkeypatch.setattr(y, "killed_told", lambda room, sid: "[killed] the memory line")
    assert back("pkill sleep", out) == f"[killed] the memory line\n{line}" and back("true", "", 0) == "[killed] the memory line"
    assert "\u2014" not in line and len(line) - len(yerk(bystander.pid)) < 260


# what an earlier start of a room left running: its shell's own kill no longer reaches it, and `yerk stop` does, in the room's own group alone
class Listed:
    """A process list in a folder: this process in group `own`, 4242 beside it in the same group, 4243 the system's own, and no 4244. `kill` is what
    a signal to one does here, `asked` what the user's systemd was asked."""

    def __init__(self, tmp_path, monkeypatch, own):
        self.at, self.sent, self.asked, self.ends, self.walled = tmp_path / "proc", [], [], {signal.SIGTERM, signal.SIGKILL}, False
        for pid, group in (("self", own), ("4242", own), ("4243", "/user.slice/init.scope")):
            (self.at / pid).mkdir(parents=True)
            (self.at / pid / "cgroup").write_text(f"0::{group}\n")
            (self.at / pid / "stat").write_text(f"{pid} (a ) name) S " + "0 " * 18 + "777 0 0\n")
        monkeypatch.setattr(scope, "PROC", str(self.at))
        monkeypatch.setattr(scope, "LOOK", 0.2)
        monkeypatch.setattr(os, "kill", self.kill)
        monkeypatch.setattr(scope.subprocess, "run", self.systemd)

    def kill(self, pid, sig):
        if self.walled:
            raise PermissionError(1, "Operation not permitted")
        self.sent.append((pid, sig))
        if sig in self.ends:
            shutil.rmtree(self.at / str(pid))

    def systemd(self, argv, **k):
        self.asked.append(argv)
        self.walled = False
        self.kill(int(argv[-1]), getattr(signal, f"SIG{argv[-2][1:]}"))
        self.walled = True
        return NS(returncode=0)


def test_yerk_stop_reaches_a_process_of_the_rooms_own_group_and_no_other(tmp_path, monkeypatch, capsys):
    p = Listed(tmp_path, monkeypatch, "/user.slice/yerkd.service/room-a-room")
    assert scope.group() == scope.group(4242) == "/user.slice/yerkd.service/room-a-room" and scope.group(4244) == ""
    assert scope.stop([4243, 4244]) == ["other", "gone"] and p.sent == []
    assert cli.main(["stop", "4242", "4243", "4244", "--kill"]) == 1 and p.sent == [(4242, signal.SIGKILL)] and p.asked == []
    assert capsys.readouterr().out.splitlines() == [f"{words.DONE} stopped 4242", f"{words.NOT_DONE} 4243 is not a process this room started: nothing sent",
                                                    f"{words.NOT_DONE} no process 4244 runs"]


def test_yerk_stop_says_stopped_only_of_a_process_that_is_gone(tmp_path, monkeypatch, capsys):
    """4242 keeps a TERM to itself: asked, looked at for as long as LOOK says, and still there; then KILL. One that ends within the look is stopped, and
    so is one whose number another process has by then."""
    p = Listed(tmp_path, monkeypatch, "/user.slice/yerkd.service/room-a-room")
    p.ends = {signal.SIGKILL}
    t0 = time.monotonic()
    assert cli.main(["stop", "4242"]) == 1 and time.monotonic() - t0 >= 0.2 and p.sent == [(4242, signal.SIGTERM)]
    assert capsys.readouterr().out == f"{words.WORKING} 4242 was asked to stop and still runs: it ends in its own time, or at once with --kill\n"
    slept: list[float] = []

    def later(secs):                                                  # it goes, or its number comes round again, on the third look
        slept.append(secs)
        if len(slept) == 3:
            (p.at / "4242" / "stat").write_text("4242 (another) S " + "0 " * 18 + "778 0 0\n")
    monkeypatch.setattr(scope, "LOOK", 60.0)
    monkeypatch.setattr(scope.time, "sleep", later)
    assert scope.stop([4242]) == ["stopped"] and len(slept) == 3
    monkeypatch.undo()
    p = Listed(tmp_path / "two", monkeypatch, "/user.slice/yerkd.service/room-a-room")
    p.ends = set()                                                    # not even KILL: it waits on a disk that does not answer
    assert cli.main(["stop", "--kill", "4242"]) == 1
    assert capsys.readouterr().out == f"{words.WORKING} 4242 was sent KILL and still runs: the system ends it once what it waits for lets it go\n"
    (p.at / "4242" / "stat").write_text("4242 (name) Z " + "0 " * 18 + "777 0 0\n")      # ended, its parent has not asked yet: nothing to signal
    assert scope.stop([4242]) == ["gone"] and len(p.sent) == 1
    assert LOOKS == 5.0


LOOKS = scope.LOOK


def test_yerk_stop_of_real_processes_one_that_ends_and_one_that_keeps_the_signal_to_itself(monkeypatch, ended):
    monkeypatch.setattr(scope, "group", lambda pid="self": "/user.slice/yerkd.service/room-a-room")
    monkeypatch.setattr(scope, "LOOK", 0.3)
    keeps = subprocess.Popen(["sh", "-c", "trap '' TERM; echo up; while :; do sleep 0.05; done"], stdout=subprocess.PIPE)
    ends = subprocess.Popen(["sleep", "120"])
    ended += [keeps, ends]
    assert keeps.stdout is not None and keeps.stdout.readline() == b"up\n"
    assert scope.stop([keeps.pid, ends.pid]) == ["asked", "stopped"] and keeps.poll() is None and ends.wait(timeout=30) == -signal.SIGTERM
    assert scope.stop([keeps.pid], "KILL") == ["stopped"] and keeps.wait(timeout=30) == -signal.SIGKILL
    keeps.stdout.close()


def test_what_this_starts_wall_refuses_the_users_systemd_sends_in_a_rooms_group_and_nowhere_else(tmp_path, monkeypatch, capsys):
    p = Listed(tmp_path, monkeypatch, "/user.slice/yerkd.service/room-a-room")
    p.walled = True
    assert scope.stop([4243, 4244]) == ["other", "gone"] and p.asked == []           # never asked for another group's
    assert cli.main(["stop", "4242"]) == 0 and p.asked == [["systemd-run", "--user", "--wait", "--collect", "--quiet", "kill", "-TERM", "4242"]]
    assert capsys.readouterr().out == f"{words.DONE} stopped 4242\n"
    p = Listed(tmp_path / "two", monkeypatch, "/user.slice/yerkd.service/room-a-room")
    p.walled = True
    monkeypatch.setattr(scope.subprocess, "run", lambda argv, **k: NS(returncode=1))
    assert scope.stop([4242], "KILL") == ["failed"] and scope.roomed(scope.group())
    for pid in ("self", "4242"):                                                     # no group of its room's own: the daemon's
        (p.at / pid / "cgroup").write_text("0::/user.slice/yerkd.service/daemon\n")
    monkeypatch.setattr(scope.subprocess, "run", lambda argv, **k: pytest.fail("asked the system's manager outside a room's group"))
    assert scope.stop([4242]) == ["failed"] and not scope.roomed(scope.group()) and cli.main(["stop", "4242"]) == 1
    assert capsys.readouterr().out == f"{words.NOT_DONE} 4242 not stopped: the system's own manager did not send it\n"
