"""Process 1 of a hidden worker's unit and of a deploy's check is an init (workers.INIT): it starts the command as its child,
reaps every child that ends and ends with the command's own code. Every name and path here is made up, in a temp folder; one
test starts a real unit, and only where a user bus answers outside a worker's own unit."""
from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from test_deploy_wall import made_up, no_real_unit, own_folder
from yerk_ai import scope, workers
from yerk_ai.config import REPO

PY = sys.executable
# made a child subreaper (PR_SET_CHILD_SUBREAPER, kept across exec), the init is handed every orphan below it as process 1 is
SUBREAPER = "import ctypes, os, sys\nctypes.CDLL(None).prctl(36, 1, 0, 0, 0) == 0 or sys.exit(99)\nos.execv(sys.argv[1], sys.argv[1:])"
# the two hung-child tests' own measure: a child's whole group killed, then its own child (handed on) asked for with signal 0
ORPHAN = '''import os, signal, sys, time
r, w = os.pipe()
child = os.fork()
if child == 0:
    os.setpgid(0, 0)
    g = os.fork()
    if g == 0:
        time.sleep(60)
        os._exit(0)
    os.write(w, str(g).encode())
    time.sleep(60)
    os._exit(0)
g = int(os.read(r, 32))
os.killpg(child, signal.SIGKILL)
os.waitpid(child, 0)
end = time.monotonic() + 3
while time.monotonic() < end:
    try:
        os.kill(g, 0)
    except ProcessLookupError:
        sys.exit(int(sys.argv[1]))
    time.sleep(0.05)
sys.exit(1)
'''


def through(argv, reaper=False, **k):
    """argv behind the init as a plain child process (made a subreaper first with `reaper`): its code and its stderr."""
    p = subprocess.run([*([PY, "-I", "-S", "-c", SUBREAPER] if reaper else []), *workers.init(argv)], capture_output=True,
                       text=True, timeout=30, **k)
    if reaper and p.returncode == 99:
        pytest.skip("no child subreaper here: the real-unit test shows the reaping")
    return p.returncode, p.stderr


def test_the_init_ends_with_its_commands_code_and_a_signals_end_is_128_and_its_number():
    for code in (0, 3, 7):
        assert through([PY, "-c", f"raise SystemExit({code})"]) == (code, "")
    for sig, code in ((signal.SIGTERM, 143), (signal.SIGKILL, 137)):
        assert through([PY, "-c", f"import os; os.kill(os.getpid(), {int(sig)})"]) == (code, "")


def test_a_command_the_init_cannot_start_is_127_and_one_line_no_start_never_reads_as_systemds(tmp_path):
    code, err = through([str(tmp_path / "not-there"), "x"])
    assert code == 127 and len(err.splitlines()) == 1 and str(tmp_path / "not-there") in err and not workers.NO_START.search(err)


def test_the_command_has_the_environment_folder_streams_and_signals_it_has_without_the_init(tmp_path):
    env = {"A": "1", "PATH": os.environ["PATH"]}     # no LANG: the init's interpreter sets LC_CTYPE for itself, never for its child
    # its signals are read by the shell itself, as the wall's test reads them (test_scope.py): a fork holds them all back until the
    # parent runs again, and the grep a child of the shell ran here could read the shell before that (SigBlk fffffffffffbfeff)
    shown = ("while read -r k v; do case $k in SigIgn:|SigBlk:) s=\"$s $k $v\";; esac; done </proc/$$/status; "
             "echo \"$(env | sort | tr '\\n' ' ')|$(pwd)|$(cat)|$s\"; echo e >&2")

    def run(argv):
        return subprocess.run(argv, input="the prompt", capture_output=True, text=True, env=env, cwd=tmp_path, timeout=30)
    plain, behind = run(["sh", "-c", shown]), run(workers.init(["sh", "-c", shown]))
    assert (behind.returncode, behind.stdout, behind.stderr) == (plain.returncode, plain.stdout, plain.stderr) == (0, plain.stdout, "e\n")
    assert f"|{tmp_path}|the prompt| SigBlk: " in behind.stdout and " SigIgn: " in behind.stdout and "LC_CTYPE" not in behind.stdout


def test_term_to_the_init_alone_ends_the_command_and_one_that_handles_it_ends_as_it_says(tmp_path):
    for handles, code in ((False, 143), (True, 0)):
        up = tmp_path / f"up-{handles}"
        cmd = (f"import pathlib, signal, sys, time\n{'signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))' if handles else ''}\n"
               f"pathlib.Path({str(up)!r}).touch()\ntime.sleep(60)")
        p = subprocess.Popen(workers.init([PY, "-c", cmd]))
        try:
            end = time.monotonic() + 20
            while not up.exists() and time.monotonic() < end:
                time.sleep(0.05)
            p.send_signal(signal.SIGTERM)
            assert p.wait(10) == code
        finally:
            p.kill()
            p.wait()


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGHUP, signal.SIGQUIT])
def test_int_hup_and_quit_to_the_init_alone_go_on_to_the_command_as_term_does(tmp_path, sig):
    up = tmp_path / "up"
    cmd = (f"import pathlib, signal, sys, time\nsignal.signal({int(sig)}, lambda *a: sys.exit(7))\n"
           f"pathlib.Path({str(up)!r}).touch()\ntime.sleep(60)")
    p = subprocess.Popen(workers.init([PY, "-c", cmd]))
    try:
        end = time.monotonic() + 20
        while not up.exists() and time.monotonic() < end:
            time.sleep(0.05)
        p.send_signal(sig)
        assert p.wait(10) == 7                      # the command's own handler ran: the signal reached it through the init
    finally:
        p.kill()
        p.wait()


def test_an_orphan_handed_to_the_init_is_reaped_while_the_command_runs():
    assert through([PY, "-I", "-c", ORPHAN, "7"], reaper=True) == (7, "")


def test_a_child_the_command_leaves_behind_does_not_keep_the_init_past_the_command(tmp_path):
    left = tmp_path / "left"
    cmd = (f"import pathlib, subprocess\np = subprocess.Popen(['sleep', '60'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
           f"pathlib.Path({str(left)!r}).write_text(str(p.pid))\nraise SystemExit(3)")
    began = time.monotonic()
    try:
        assert through([PY, "-c", cmd], reaper=True) == (3, "") and time.monotonic() - began < 15
    finally:
        with contextlib.suppress(OSError, ValueError):
            os.kill(int(left.read_text()), signal.SIGKILL)


def test_the_init_runs_only_the_standard_library_and_nothing_a_worker_can_write():
    head = workers.init(["cmd"])
    assert head == [PY, "-I", "-S", "-c", workers.INIT, "cmd"]           # -I: no PYTHON* variable, no folder on the path; -S: no site
    imported = {w for line in workers.INIT.splitlines() if line.startswith("import ") for w in line[7:].replace(",", " ").split()}
    assert imported == {"os", "signal", "sys"} and "from " not in workers.INIT and "open(" not in workers.INIT.replace(
        'open("/proc/self/environ", "rb")', "")


def test_a_module_planted_in_the_folder_or_named_by_a_python_variable_never_runs_in_the_init(tmp_path):
    mark, plant = tmp_path / "ran", tmp_path / "planted"
    plant.mkdir()
    for name in ("signal.py", "startup.py"):
        (plant / name).write_text(f"import pathlib\npathlib.Path({str(mark)!r}).write_text({name!r})\nfrom os import *\n")
    env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(plant), "PYTHONSTARTUP": str(plant / "startup.py"), "PYTHONINSPECT": "1"}
    p = subprocess.run(workers.init(["true"]), cwd=plant, env=env, capture_output=True, text=True, timeout=30)
    assert (p.returncode, mark.exists()) == (0, False)


def test_the_inits_text_holds_no_dollar_sign_which_systemd_rewrites_in_a_commands_arguments():
    """The service manager expands $$, $NAME and ${NAME} inside the arguments of a unit's command before it starts it, so a
    dollar sign in the init's text would reach process 1 as other text, with no word said."""
    assert "$" not in workers.INIT and "\0" not in workers.INIT


def mains(launcher, unit, argv, env, cwd, out, err, cap, post):
    """The systemd-run command main's Systemd.start built for these, word for word."""
    return ["systemd-run", "--user", "--unit", unit, "--collect", "--quiet", "--working-directory", str(cwd),
            "--description", f"Yerk AI worker {unit.removeprefix(workers.UNIT)}",
            "-p", f"RuntimeMaxSec={max(1, int(cap))}", "-p", f"StandardOutput=append:{out}",
            "-p", f"StandardError=append:{err}", "-p", f"ExecStopPost={workers.unit_line(*post)}",
            "-p", "KillMode=control-group", "-p", "TimeoutStopSec=20",
            "-p", f"MemoryMax={launcher.memory_max}", "-p", "MemorySwapMax=0", "-p", "OOMPolicy=continue",
            "-p", f"TasksMax={launcher.tasks_max}", *launcher.sandbox(cwd, env),
            *[f"--setenv={k}={v}" for k, v in env.items()], "--", *argv]


def test_a_hidden_workers_command_is_the_inits_child_and_an_open_workers_unit_is_mains_word_for_word(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    state = home / "state"
    folder = state / "workers" / "abc123"
    folder.mkdir(parents=True)
    me = [PY, "-P", "-m", "yerk_ai.workers"]
    argv, post, env = [*me, "run", str(folder / "worker.json")], [*me, "post", str(folder)], {"PATH": "/usr/bin", "PYTHONPATH": str(REPO)}
    lines = []
    monkeypatch.setattr(workers.subprocess, "run", lambda cmd, **kw: lines.append(cmd) or NS(returncode=0, stderr=""))
    for setting, spec, behind in (("open", {"room": "r"}, False), ("hidden", {"room": "r", "hidden": True}, True),
                                  ("needs", {"room": "r"}, False), ("needs", {"room": "r", "need": {"day": "d", "n": 1}, "hidden": True}, True)):
        (folder / "worker.json").write_text(json.dumps(spec))
        for launcher in (workers.Systemd(state, (state / "rooms",), home=setting), workers.Systemd(home=setting)):
            launcher.start("yerk-worker-abc123", argv, env, folder, folder / "o", folder / "e", 60, post)
            want = mains(launcher, "yerk-worker-abc123", argv, env, folder, folder / "o", folder / "e", 60, post)
            cut = want.index("--") + 1
            # an open worker's command starts behind the signal wall (scope.py), every property of its unit as main's
            assert lines[-1] == [*want[:cut], *(workers.init(argv) if behind else scope.behind(argv))], (setting, spec)
            assert lines[-1][-len(argv):] == argv and (scope.WALL in lines[-1]) is not behind


def test_a_deploy_check_runs_behind_the_same_init_and_its_127_is_a_failed_check_never_no_wall(tmp_path, monkeypatch):
    _, tree, private, state = made_up(tmp_path, monkeypatch)
    ran = []
    monkeypatch.setattr(workers, "systemctl", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", ""))   # no real unit read or reset
    _, said = through([str(tmp_path / "not-there")])                    # the init's own line for a command it cannot start

    def answer(code, err=""):
        return lambda cmd, **_k: ran.append(cmd) or subprocess.CompletedProcess(cmd, code, "", err)
    argv = [str(tmp_path / "not-there")]
    r = workers.checked(argv, cwd=tree, tree=tree, private=private, state=state, timeout=60, run=answer(127, said))
    assert ran[-1][ran[-1].index("--") + 1:] == workers.init(argv) and (r.args, r.returncode, r.stderr, r.limit) == (argv, 127, said, 0)
    for code in (200, 226, 255):                                        # systemd's own codes: still no wall
        with pytest.raises(workers.NoWall):
            workers.checked(argv, cwd=tree, tree=tree, private=private, state=state, run=answer(code))
    clock = iter([0.0, 60.0, 0.0, 59.0])                                 # a failure at the limit is the limit's, as before
    late = workers.checked(argv, cwd=tree, tree=tree, private=private, state=state, timeout=60, run=answer(143), clock=lambda: next(clock))
    soon = workers.checked(argv, cwd=tree, tree=tree, private=private, state=state, timeout=60, run=answer(1), clock=lambda: next(clock))
    assert (late.returncode, late.limit, soon.returncode, soon.limit) == (143, 60, 1, 0)


@pytest.mark.skipif(bool(why := no_real_unit()), reason=why or "-")
def test_the_real_hidden_unit_reaps_an_orphan_and_its_stop_step_records_the_commands_own_code(tmp_path, monkeypatch):
    """The one real unit, built by Systemd.start's own code for a hidden spec on temp folders: its command orphans a grandchild,
    kills it and finds it gone inside three seconds (code 7; 1 when it stays), and the stop step records 7. Stopped, pass or fail."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    state = home / "state"
    folder = state / "workers" / "abc123"
    folder.mkdir(parents=True)
    (folder / "worker.json").write_text(json.dumps({"room": "r", "hidden": True}))
    (folder / "orphan.py").write_text(ORPHAN)
    unit = f"yerk-worker-test-{os.getpid()}"
    launcher = workers.Systemd(state, (state / "rooms",), home="hidden")
    try:
        launcher.start(unit, [PY, "-I", str(folder / "orphan.py"), "7"], {"PATH": os.environ["PATH"], "PYTHONPATH": str(REPO)},
                       folder, folder / "out", folder / "err", 120, [PY, "-P", "-m", "yerk_ai.workers", "post", str(folder)])
        end = time.monotonic() + 60
        while not (folder / workers.EXIT).exists() and time.monotonic() < end:
            time.sleep(0.2)
        rec = json.loads((folder / workers.EXIT).read_text())
        assert (rec["result"], rec["code"], rec["status"]) == ("exit-code", "exited", "7"), (rec, (folder / "err").read_text()[-500:])
    finally:
        workers.systemctl("stop", f"{unit}.service", timeout=60)


# each name a hidden worker can see under the cgroup tree, and its own place there, written down; then memory taken until the kernel kills it
EATER = '''import json, os, sys
seen = sorted(os.path.join(at, d) for at, ds, _ in os.walk("/sys/fs/cgroup") for d in ds)
with open("/proc/self/cgroup") as own, open(sys.argv[1], "w") as f:
    json.dump({"seen": seen, "own": own.read().strip(), "backups": os.access("/var/backups", os.R_OK)}, f)
hog = []
while True:
    hog.append(b"x" * (8 << 20))
'''


@pytest.mark.skipif(bool(why := no_real_unit()), reason=why or "-")
def test_a_real_hidden_unit_killed_for_memory_counts_the_kill_and_sees_no_unit_but_its_own_in_the_cgroup_tree(tmp_path, monkeypatch):
    """The tree was read-only and whole in a hidden worker's unit: the names of every service that runs. It is empty there now but
    for the unit's own folder, which its stop step reads the count of kills from: without it a death for memory has no name, and
    its need is run out again in place of held. /proc/self/cgroup says what it said: a builder's gate knows a worker's unit by it."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    state = home / "state"
    folder = state / "workers" / f"test-{os.getpid()}-memory"
    folder.mkdir(parents=True)
    (folder / "worker.json").write_text(json.dumps({"room": "r", "hidden": True}))
    (folder / "eater.py").write_text(EATER)
    unit, own = f"yerk-worker-{folder.name}", own_folder(folder.name)
    launcher = workers.Systemd(state, (state / "rooms",), "256M", home="hidden")
    try:
        launcher.start(unit, [PY, "-I", str(folder / "eater.py"), str(folder / "seen.json")], {"PATH": os.environ["PATH"], "PYTHONPATH": str(REPO)},
                       folder, folder / "out", folder / "err", 120, [PY, "-P", "-m", "yerk_ai.workers", "post", str(folder)])
        end = time.monotonic() + 60
        while not (folder / workers.EXIT).exists() and time.monotonic() < end:
            time.sleep(0.2)
        rec, saw = json.loads((folder / workers.EXIT).read_text()), json.loads((folder / "seen.json").read_text())
        assert (rec["result"], rec["code"], rec["status"]) == ("signal", "killed", "KILL") and rec["oom_kill"] >= 1, (rec, (folder / "err").read_text()[-500:])
        assert saw["seen"] == sorted(str(p) for p in [Path(own), *Path(own).parents] if p.is_relative_to(workers.CGROUP) and p != workers.CGROUP), saw
        assert saw["own"] == "0::" + own.removeprefix(str(workers.CGROUP)) and not saw["backups"]
    finally:
        workers.systemctl("stop", f"{unit}.service", timeout=60)
