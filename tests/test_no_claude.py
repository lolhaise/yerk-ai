"""The program every test gets in place of Claude Code when it names none of its own (conftest.py, no_claude): it starts nothing and says so,
whatever the shell the suite is run from holds, for a test, for a module's fixture made before any test's own, for a thread that outlives the
run, and for each child a test starts, a scheduled job's script too, whose environment keeps the least of the test's. The cases run conftest's
copy on planted tests, started from a shell whose YERK_CLAUDE and whose PATH both lead to a program that writes a file the moment it runs, in
the real one's place."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAID = "a test reached for the real Claude Code: nothing was started (tests/conftest.py, no_claude)\n"
PLANTED = f'''import atexit
import os
import subprocess
from types import SimpleNamespace

import pytest

from yerk_ai import jobrun
from yerk_ai.engine import claude_bin


def ask(*argv, **more):
    p = subprocess.run([*argv, "-p", "hi"], capture_output=True, text=True, timeout=30, **more)
    return p.returncode, p.stdout, p.stderr


@pytest.fixture(scope="module")
def early():
    return ask(claude_bin())


def test_a_forked_child_that_ends_as_python_does_takes_nothing_away():
    if not (pid := os.fork()):
        atexit._run_exitfuncs()
        os._exit(0)
    assert os.waitpid(pid, 0)[1] == 0 and os.path.isfile(claude_bin())


def test_a_fixture_of_its_modules(early):
    assert early == (1, "", {SAID!r})


def test_a_child_with_the_path_alone():
    assert ask("claude", env={{"PATH": os.environ["PATH"]}}) == (1, "", {SAID!r})


def test_a_jobs_script(tmp_path):
    job = SimpleNamespace(name="look", tz="", room="r", deliver="", cap=1, payload="claude -p hi")
    done = jobrun.run_script(job, tmp_path)
    assert done["exit"] == 1 and (tmp_path / "stderr").read_text() == {SAID!r}


def test_that_names_its_own(monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", "/bin/echo")
    assert ask(claude_bin()) == (0, "-p hi\\n", "")


def test_that_asks_for_none():
    pass


@pytest.mark.live
def test_marked_live_in_a_run_that_asks_for_none_of_those():
    assert ask(claude_bin()) == (1, "", {SAID!r})
'''
GREEN = '''import subprocess
import threading

import pytest

from yerk_ai.engine import claude_bin


@pytest.mark.live
def test_marked_live():
    assert claude_bin() == "claude" and subprocess.run([claude_bin()]).returncode == 1


def test_that_leaves_a_thread_which_asks_once_pytest_is_over():
    def late():
        threading.main_thread().join()
        for x in (claude_bin(), "claude"):
            print("late:", subprocess.run([x], capture_output=True, text=True).stderr, end="", flush=True)
    threading.Thread(target=late).start()
'''


def run(tmp_path: Path, planted: str, named: bool = True, **more: str) -> tuple[str, Path]:
    """What pytest printed on the planted tests under conftest's copy, from such a shell (`named`: its YERK_CLAUDE too, not its PATH alone), and
    the file its program writes when it is started."""
    shutil.copy(HERE / "conftest.py", tmp_path)
    (tmp_path / "test_planted.py").write_text(planted)
    fired, own = tmp_path / "fired", tmp_path / "bin" / "claude"
    own.parent.mkdir()
    own.write_text(f"#!/bin/sh\necho started >> {fired}\nexit 1\n")
    own.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k not in ("YERK_CLAUDE", "YERK_LIVE")} | ({"YERK_CLAUDE": str(own)} if named else {})
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "tmp_path_retention_policy=failed", "test_planted.py"],
                       cwd=tmp_path, capture_output=True, text=True,
                       env={**env, "PYTHONPATH": str(HERE.parent), "PATH": f"{own.parent}{os.pathsep}{env['PATH']}", **more}, timeout=120)
    return p.stdout, fired


def test_whatever_its_shell_holds_a_test_that_names_none_starts_nothing_and_is_red_by_its_name_its_children_too(tmp_path):
    out, fired = run(tmp_path, PLANTED)
    assert re.findall(r"^ERROR test_planted\.py::(\w+)", out, re.M) == [
        "test_a_fixture_of_its_modules", "test_a_child_with_the_path_alone", "test_a_jobs_script",
        "test_marked_live_in_a_run_that_asks_for_none_of_those"], out[-3000:]
    assert out.count("\nreached for the real Claude Code, which no test starts: ") == 4, out[-3000:]
    assert re.search(r"^7 passed, (?:\d+ warnings?, )?4 errors in ", out, re.M) and not fired.exists(), out[-3000:]


def test_one_marked_live_in_a_run_that_asks_for_those_gets_what_its_shell_holds_and_a_thread_that_outlives_a_green_run_nothing(tmp_path):
    out, fired = run(tmp_path, GREEN, named=False, YERK_LIVE="1")
    assert re.search(r"^2 passed", out, re.M) and out.endswith(2 * f"late: {SAID}"), out[-3000:]
    assert fired.read_text() == "started\n"              # the live one's
