"""A unit signals only its own (yerk_ai/scope.py): behind the wall a kill of a process it did not start is refused, by the shell's
kill, pkill, killall or a program's own call, with the number typed or in a variable, and what it started itself it stops as
before; an open worker's unit, a job's script and a room's Claude Code each start behind it; Yerk's own checks of what runs read the
refusal as running. The bystander is a sleep this test starts; every name and folder is made up. The tests that need the kernel's
wall are skipped where it has none, and one shows such a kernel starts the command all the same."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from helpers import Driven
from yerk_ai import cli, deploy, doctor, jobrun, jobs, memory, retention, scope, status, words, workers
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


def behind(script, **k):
    return subprocess.run(scope.behind(["sh", "-c", script]), capture_output=True, text=True, timeout=60, **k)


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


# what asks whether a process is there gets the wall's refusal for one outside it: it is there
def test_a_refused_signal_reads_as_running_and_no_such_process_as_gone(monkeypatch):
    def refused(pid, sig):
        raise PermissionError(1, "Operation not permitted")

    def gone(pid, sig):
        raise ProcessLookupError(3, "No such process")
    assert scope.runs(os.getpid()) and not scope.runs(0) and not scope.runs(-1) and not scope.runs(2 ** 70)
    monkeypatch.setattr(os, "kill", refused)
    assert scope.runs(4242) and deploy.live(4242) and not scope.runs(0)
    monkeypatch.setattr(os, "kill", gone)
    assert not scope.runs(4242) and not deploy.live(4242)


def test_the_daemon_and_the_index_are_found_running_from_behind_the_wall(tmp_path, monkeypatch):
    """Each check of Yerk's own that a room's shell, its tools or a job's run makes: the daemon's pid and the index's refuse the signal."""
    def refused(pid, sig):
        raise PermissionError(1, "Operation not permitted")
    (state := tmp_path / "state").mkdir()
    (state / "secret").write_text("made-up-secret\n")
    (state / "yerkd.json").write_text(json.dumps({"pid": 4242, "port": 9, "secret_file": str(state / "secret"), "mode": "m", "rooms": ["a-room"]}))
    (state / "memory").mkdir()
    (state / "memory" / "index.json").write_text(json.dumps({"pid": 4243, "port": 9, "commit": "abc1234", "embeddings": {"key": True, "vectors": 3}}))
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

    def gone(pid, sig):
        raise ProcessLookupError(3, "No such process")
    monkeypatch.setattr(os, "kill", gone)                             # and one that is gone is still gone
    assert status.alive(state) is False and deploy.indexed(state) == ""
    assert memory.meaning_state(NS(index_status=state / "memory" / "index.json")) == "no-index"      # type: ignore[arg-type]
    with pytest.raises(ProcessLookupError):
        jobs.post_control(state, {"action": "x"})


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


# what an earlier start of a room left running: its shell's own kill no longer reaches it, and `yerk stop` does, in the room's own group alone
def made_up_proc(tmp_path, monkeypatch, own):
    """A process list in a folder: this process in group `own`, 4242 beside it in the same group, 4243 the system's own, and no 4244."""
    for pid, group in (("self", own), ("4242", own), ("4243", "/user.slice/init.scope")):
        (tmp_path / "proc" / pid).mkdir(parents=True)
        (tmp_path / "proc" / pid / "cgroup").write_text(f"0::{group}\n")
    monkeypatch.setattr(scope, "PROC", str(tmp_path / "proc"))
    sent: list[tuple[int, int]] = []
    asked: list[list[str]] = []
    monkeypatch.setattr(scope.subprocess, "run", lambda argv, **k: asked.append(argv) or NS(returncode=0))
    return sent, asked


def test_yerk_stop_reaches_a_process_of_the_rooms_own_group_and_no_other(tmp_path, monkeypatch, capsys):
    sent, asked = made_up_proc(tmp_path, monkeypatch, "/user.slice/yerkd.service/room-a-room")
    monkeypatch.setattr(os, "kill", lambda pid, sig: sent.append((pid, sig)))
    assert scope.group() == scope.group(4242) == "/user.slice/yerkd.service/room-a-room" and scope.group(4244) == ""
    assert scope.stop(4242) == "sent" and sent == [(4242, signal.SIGTERM)] and asked == []      # this start's own: sent from here
    assert scope.stop(4243) == "other" and scope.stop(4244) == "gone" and len(sent) == 1 and asked == []
    assert cli.main(["stop", "4242", "4243", "4244", "--kill"]) == 1 and sent[1:] == [(4242, signal.SIGKILL)]
    assert capsys.readouterr().out.splitlines() == [f"{words.DONE} stopped 4242", f"{words.NOT_DONE} 4243 is not a process this room started: nothing sent",
                                                    f"{words.NOT_DONE} no process 4244 runs"]
    assert cli.main(["stop", "4242"]) == 0


def test_what_this_starts_wall_refuses_the_users_systemd_sends_in_a_rooms_group_and_nowhere_else(tmp_path, monkeypatch):
    def refused(pid, sig):
        raise PermissionError(1, "Operation not permitted")
    sent, asked = made_up_proc(tmp_path, monkeypatch, "/user.slice/yerkd.service/room-a-room")
    monkeypatch.setattr(os, "kill", refused)
    assert scope.stop(4242) == "sent" and asked == [["systemd-run", "--user", "--wait", "--collect", "--quiet", "kill", "-TERM", "4242"]]
    assert scope.stop(4243) == "other" and scope.stop(4244) == "gone" and len(asked) == 1           # never asked for another group's
    monkeypatch.setattr(scope.subprocess, "run", lambda argv, **k: NS(returncode=1))
    assert scope.stop(4242, "KILL") == "failed"
    (tmp_path / "proc" / "self" / "cgroup").write_text("0::/user.slice/yerkd.service/daemon\n")     # no group of its room's own: the daemon's
    (tmp_path / "proc" / "4242" / "cgroup").write_text("0::/user.slice/yerkd.service/daemon\n")
    monkeypatch.setattr(scope.subprocess, "run", lambda argv, **k: pytest.fail("asked the system's manager outside a room's group"))
    assert scope.stop(4242) == "failed"
