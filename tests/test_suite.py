"""tests/suite.py, the whole suite in parts: which files fall where, the parts side by side each in folders of their own, one
closing line, a red, a dead and a stopped run, one whole run at a time in a temp folder, the parts' niceness, and the slow line.
Each runs the launcher's copy in a made-up tree under tmp_path with a temp folder of its own there; a part shows it ran beside the
other by waiting for that one's file, with a deadline only on the failing road."""
import fcntl
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

SUITE = Path(__file__).resolve().parent / "suite.py"
ONE = "def test_one():\n    pass\n"
TWO = ONE + "\n\ndef test_two():\n    pass\n"
SKIP = """

import pytest


@pytest.mark.skip
def test_skipped():
    pass
"""
WROTE = 'import os\nfrom pathlib import Path\n\n\ndef test_{me}():\n    Path(os.environ["SEEN"], "{me}").write_text("")\n'
# a part's test: writes its temp folder, its state folder and its niceness, then waits for the other part's file
SEE = '''import os
import time
from pathlib import Path


def test_{me}(tmp_path):
    seen = Path(os.environ["SEEN"])
    (seen / ".{me}").write_text(" ".join((os.environ["TMPDIR"], os.environ["YERK_STATE"], str(os.getpriority(os.PRIO_PROCESS, 0)))))
    (seen / ".{me}").rename(seen / "{me}")
    assert str(tmp_path).startswith(os.environ["TMPDIR"] + "/") and Path(os.environ["YERK_STATE"]).is_dir()
    end = time.monotonic() + 10
    while not (seen / "{other}").exists():
        assert time.monotonic() < end, "the other part never started"
        time.sleep(0.01)
'''
# a part's test that writes its process id and stays until it is stopped
NAP = '''import os
import time
from pathlib import Path


def test_{me}():
    seen = Path(os.environ["SEEN"])
    (seen / ".{me}").write_text(str(os.getpid()))
    (seen / ".{me}").rename(seen / "{me}")
    time.sleep(60)
'''
# a room's turn that outlives its test, one that never ends, and the test between them, which reads its own output
LEFT = '''import threading
import time

import conftest


def turn(does):
    threading.Thread(target=does, name="room-example", daemon=True).start()


def test_a_turn_is_left_running():
    turn(lambda: (time.sleep(0.3), print("its last words")))


def test_the_next_one_reads_its_own_output(capfd):
    time.sleep(0.6)
    assert capfd.readouterr().out == ""


def test_one_that_never_ends():
    conftest.ROOMS_OVER = 0.2
    turn(threading.Event().wait)
'''
BUSY = "another whole run of the suite is going here: one at a time; wait for it to end, then run again\n"
IN = r"in \d+\.\d\ds"
FRESH = """import pytest


def test_old():
    pass


@pytest.mark.parametrize("x", ["a b", "c"])
def test_fresh(x):
    pass
"""
CLOSING = IN + r" \(0:00:\d\d\)"


def load():
    """tests/suite.py as a module, by its path."""
    spec = importlib.util.spec_from_file_location("suite_under_test", SUITE)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def tree(top: Path, tests: dict[str, str]) -> Path:
    """A made-up repository: pyproject.toml setting pytest as Yerk's does, the launcher's copy in tests/, and `tests` (path: text)."""
    t = top / "tree"
    (t / "tests").mkdir(parents=True)
    (t / "pyproject.toml").write_text('[tool.pytest.ini_options]\ntestpaths = ["tests"]\npythonpath = ["."]\n')
    shutil.copy(SUITE, t / "tests" / "suite.py")
    for name, text in tests.items():
        (t / "tests" / name).parent.mkdir(parents=True, exist_ok=True)
        (t / "tests" / name).write_text(text)
    return t


def env(top: Path, tmp: str = "t", **more: str) -> dict[str, str]:
    """The launcher's environment: a temp folder and a state folder of its own under `top`, and SEEN where the made-up tests write."""
    for d in (tmp, "seen"):
        (top / d).mkdir(parents=True, exist_ok=True)
    return {"PATH": os.environ["PATH"], "HOME": str(top), "TMPDIR": str(top / tmp), "YERK_STATE": str(top / "state"), "SEEN": str(top / "seen"),
            "YERK_CLAUDE": "/bin/false", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", **more}


def launch(t: Path, e: dict[str, str], *words: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(t / "tests" / "suite.py"), *words], cwd=t, env=e, capture_output=True, text=True, timeout=60)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = Path(f"/proc/{pid}/stat")
    return not stat.exists() or stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"


def git(t: Path, *a: str) -> str:
    return subprocess.run(["git", "-C", str(t), "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "-c", "user.email=nobody",
                           "-c", "user.name=t", *a], check=True, capture_output=True, text=True).stdout


def test_each_test_file_falls_in_exactly_one_part_by_both_of_pytests_patterns_and_in_subfolders_and_nothing_else_does(tmp_path):
    suite = load()
    t = tree(tmp_path, {"test_a.py": ONE, "test_b.py": TWO, "sub/test_c.py": ONE, "sub/deeper/d_test.py": ONE, "e_test.py": ONE,
                        "conftest.py": "", "sub/conftest.py": "", "helper.py": ONE, "fake_thing.py": ONE, "sub/tests_of.py": ONE})
    want = ["tests/e_test.py", "tests/sub/deeper/d_test.py", "tests/sub/test_c.py", "tests/test_a.py", "tests/test_b.py"]
    assert suite.files(t) == want
    for n in (1, 2, 3, 5, 8):
        got = [f for _, fs in suite.parts(t, n) for f in fs]
        assert sorted(got) == want and len(got) == len(set(got)), (n, got)


def test_with_a_record_the_longest_file_goes_first_to_the_part_with_the_least_and_a_file_it_lacks_counts_by_its_tests(tmp_path, monkeypatch):
    suite = load()
    t = tree(tmp_path, {"test_a.py": ONE, "test_b.py": ONE, "test_c.py": ONE, "test_d.py": ONE, "test_new.py": TWO})
    rec = tmp_path / "record.json"
    rec.write_text(json.dumps({"files": {"tests/test_a.py": 10.0, "tests/test_b.py": 6.0, "tests/test_c.py": 5.0, "tests/test_d.py": 1.0,
                                         "tests/test_gone.py": 99.0}}))
    monkeypatch.setenv("YERK_SUITE_RECORD", str(rec))
    assert suite.parts(t, 2) == [(11.3, ["tests/test_a.py", "tests/test_d.py", "tests/test_new.py"]), (11.0, ["tests/test_b.py", "tests/test_c.py"])]
    r = launch(t, env(tmp_path, YERK_SUITE_RECORD=str(rec)), "--parts-of", "2")
    assert (r.returncode, r.stdout) == (0, "part 1: 11 s, 3 files: test_a.py test_d.py test_new.py ...\npart 2: 11 s, 2 files: test_b.py test_c.py ...\n")
    by_count = [(0.3, ["tests/test_new.py"]), (0.3, ["tests/test_a.py", "tests/test_c.py"]), (0.3, ["tests/test_b.py", "tests/test_d.py"])]
    for broken in ("not json", '{"files": [1, 2]}', '{"seconds": {}}'):
        rec.write_text(broken)
        assert suite.parts(t, 3) == by_count, broken
    monkeypatch.delenv("YERK_SUITE_RECORD")
    assert suite.parts(t, 3) == by_count


def test_one_part_and_yerk_suite_parts_1_are_plain_pytest_and_more_parts_than_files_is_a_part_a_file(tmp_path, monkeypatch):
    suite = load()
    t = tree(tmp_path, {"test_a.py": ONE, "test_b.py": ONE})
    for words, more in ((["--parts", "1"], {}), ([], {"YERK_SUITE_PARTS": "1"})):
        r = launch(t, env(tmp_path, **more), *words)
        assert r.returncode == 0 and re.fullmatch(rf"2 passed {IN}", r.stdout.splitlines()[-1]) and "== part" not in r.stdout, r.stdout
    monkeypatch.delenv("YERK_SUITE_PARTS", raising=False)
    assert suite.plan(t, 4) == suite.plan(t, 8) == [["tests/test_a.py"], ["tests/test_b.py"]]
    assert suite.plan(t, 1) == suite.plan(t, 0) == []
    monkeypatch.setenv("YERK_SUITE_PARTS", "1")
    assert suite.plan(t) == []


def test_two_green_parts_run_side_by_side_each_in_folders_of_its_own_and_close_on_one_line_that_adds_them_up(tmp_path):
    t = tree(tmp_path, {"test_a.py": SEE.format(me="a", other="b"), "test_b.py": SEE.format(me="b", other="a") + SKIP})
    r = launch(t, env(tmp_path, "run/tmp"), "--parts", "2")
    assert r.returncode == 0, r.stdout
    lines = r.stdout.splitlines()
    assert re.fullmatch(rf"2 passed, 1 skipped {CLOSING}, 2 parts", lines[-1]), r.stdout
    assert [re.sub(r"\d+ s$", "s", x) for x in lines if x.startswith("== ")] == ["== part 1 of 2: 1 files, s", "== part 2 of 2: 1 files, s"]
    seen = {n: (tmp_path / "seen" / n).read_text().split() for n in "ab"}
    run = tmp_path / "run"                       # TMPDIR is a folder named tmp: each part's is beside it, one character long
    assert {Path(seen[n][0]).parent for n in "ab"} == {run} and [len(Path(seen[n][0]).name) for n in "ab"] == [1, 1]
    assert seen["a"][0] != seen["b"][0]
    assert {n: seen[n][1] for n in "ab"} == {"b": str(tmp_path / "state" / "p1"), "a": str(tmp_path / "state" / "p2")}   # b holds two tests: first
    assert sorted(x.name for x in run.iterdir()) == ["tmp"] and list((run / "tmp").iterdir()) == []


def test_a_failure_in_one_part_is_exit_1_with_its_failed_line_every_parts_count_and_its_temp_folders_kept(tmp_path):
    t = tree(tmp_path, {"test_a.py": ONE, "test_b.py": "def test_fine():\n    pass\n\n\ndef test_wrong():\n    assert 1 == 2\n"})
    r = launch(t, env(tmp_path), "--parts", "2")
    assert r.returncode == 1, r.stdout
    assert "\nFAILED tests/test_b.py::test_wrong - assert 1 == 2\n" in r.stdout
    assert re.fullmatch(rf"1 failed, 2 passed {CLOSING}, 2 parts", r.stdout.splitlines()[-1]), r.stdout
    assert sorted(x.name for x in (tmp_path / "t").iterdir()) == ["1", "1.out", "2", "2.out"]


def test_a_part_that_dies_with_exit_0_and_no_closing_line_is_an_error_line_and_exit_1_never_a_green(tmp_path):
    t = tree(tmp_path, {"test_a.py": ONE, "test_b.py": "import os\n\n\ndef test_gone():\n    os._exit(0)\n"})
    r = launch(t, env(tmp_path), "--parts", "2")
    assert r.returncode == 1, r.stdout
    assert "\nERROR part-2 - no closing line with a test in it, exit 0\n" in r.stdout
    assert re.fullmatch(rf"1 passed {CLOSING}, 2 parts", r.stdout.splitlines()[-1]), r.stdout


def test_a_part_that_ran_no_test_is_an_error_line_and_exit_1_never_a_green(tmp_path):
    t = tree(tmp_path, {"test_a.py": ONE, "test_b.py": "NOTHING = 1\n"})
    r = launch(t, env(tmp_path), "--parts", "2")
    assert r.returncode == 1, r.stdout
    assert "\nERROR part-2 - no closing line with a test in it, exit 5\n" in r.stdout
    assert re.fullmatch(rf"1 passed {CLOSING}, 2 parts", r.stdout.splitlines()[-1]), r.stdout


def test_a_sigterm_once_both_parts_started_ends_every_part_and_exits_143_with_no_child_left(tmp_path):
    t = tree(tmp_path, {"test_a.py": NAP.format(me="a"), "test_b.py": NAP.format(me="b")})
    seen, pids = tmp_path / "seen", []
    p = subprocess.Popen([sys.executable, str(t / "tests" / "suite.py"), "--parts", "2"], cwd=t, env=env(tmp_path), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    try:
        end = time.monotonic() + 30
        while not all((seen / n).exists() for n in "ab"):
            assert time.monotonic() < end and p.poll() is None, "the parts never started"
            time.sleep(0.01)
        pids = [int((seen / n).read_text()) for n in "ab"]
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=30)
        assert p.returncode == 128 + signal.SIGTERM
        assert [x for x in pids if alive(x)] == []
    finally:
        for x in pids:
            if alive(x):
                os.kill(x, signal.SIGKILL)
        if p.poll() is None:
            p.kill()
            p.wait()


def test_a_second_whole_run_in_the_same_temp_folder_prints_one_line_and_exits_75_with_nothing_started(tmp_path):
    t = tree(tmp_path, {"test_a.py": WROTE.format(me="a"), "test_b.py": WROTE.format(me="b")})
    e = env(tmp_path)
    with open(tmp_path / "t" / "yerk-suite.lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        for words in (["--parts", "2"], ["--parts", "1"]):
            r = launch(t, e, *words)
            assert (r.returncode, r.stdout, r.stderr) == (75, BUSY, ""), words
    assert list((tmp_path / "seen").iterdir()) == [] and [x.name for x in (tmp_path / "t").iterdir()] == ["yerk-suite.lock"]


def test_every_part_runs_at_a_niceness_of_10_or_more_set_by_the_launcher_itself(tmp_path):
    t = tree(tmp_path, {"test_a.py": SEE.format(me="a", other="b"), "test_b.py": SEE.format(me="b", other="a")})
    # the launcher's least niceness set one above this test's own, so a part's can only come from the launcher (10 at the least)
    floor = max(10, min(19, os.getpriority(os.PRIO_PROCESS, 0) + 1))
    drive = ("import importlib.util, sys\nspec = importlib.util.spec_from_file_location('suite', sys.argv[1])\nmod = importlib.util.module_from_spec(spec)\n"
             "spec.loader.exec_module(mod)\nmod.NICE = int(sys.argv[2])\nsys.exit(mod.main(sys.argv[3:]))\n")
    r = subprocess.run([sys.executable, "-c", drive, str(t / "tests" / "suite.py"), str(floor), "--parts", "2"], cwd=t, env=env(tmp_path),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert [int((tmp_path / "seen" / n).read_text().split()[2]) for n in "ab"] == [floor, floor] and floor >= 10


def test_a_rooms_turn_a_test_leaves_running_is_over_before_the_next_test_and_one_that_never_ends_is_that_tests_own_error(tmp_path):
    """conftest's rooms_over, on a planted file of three tests."""
    shutil.copy(SUITE.with_name("conftest.py"), tmp_path)
    (tmp_path / "test_left.py").write_text(LEFT)
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_left.py"], cwd=tmp_path, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(SUITE.parents[1])}, timeout=120)
    assert re.search(rf"3 passed, 1 error {IN}", p.stdout) and p.returncode == 1, p.stdout[-2000:]
    assert "\nERROR test_left.py::test_one_that_never_ends" in p.stdout and "\nE       AssertionError: left running by the test: room-example\n" in p.stdout


def test_the_slow_line_names_only_a_test_main_lacks_at_2_s_or_more_with_its_setup_counted_in(tmp_path):
    t = tmp_path / "tree"
    (t / "tests").mkdir(parents=True)
    (t / "tests" / "test_a.py").write_text("def test_old():\n    pass\n")
    git(t, "init", "-q", "-b", "main")
    git(t, "add", "tests/test_a.py")
    git(t, "commit", "-q", "-m", "main")
    git(t, "update-ref", "refs/remotes/origin/main", "HEAD")
    (t / "tests" / "test_a.py").write_text(FRESH)
    out = tmp_path / "output"
    out.write_text("3.00s call     tests/test_a.py::test_old\n1.50s call     tests/test_a.py::test_fresh[a b]\n"
                   "0.60s setup    tests/test_a.py::test_fresh[a b]\n1.90s call     tests/test_a.py::test_fresh[c]\n")
    assert load().slow(out.read_text(), t) == [(2.1, "tests/test_a.py::test_fresh[a b]")]
    r = subprocess.run([sys.executable, "-I", str(SUITE), "--slow", str(out), str(t)], capture_output=True, text=True, timeout=60)
    assert (r.returncode, r.stdout) == (0, "2.1 s, new in this change: tests/test_a.py::test_fresh[a b]. A test waits for the thing itself (an event, "
                                           "a file, a call held by the test), never for a clock to run out\n")
