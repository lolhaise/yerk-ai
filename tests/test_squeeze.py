"""tests/squeeze.py, tests under a squeeze: the files dealt to the parts, each red test with how often, its words, the one core and what runs
beside the tests, and the way through a judging run's own programs. Its copy runs in a made-up tree under tmp_path."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GREEN = "def test_green():\n    pass\n"
# green in the first process that comes to it and red in every other: a red by luck, on the test's own word
LUCK = """import os
from pathlib import Path


def test_lucky():
    os.close(os.open(Path(os.environ["SEEN"], "lucky"), os.O_CREAT | os.O_EXCL))
"""
# one core, and on the same one a process that never rests and is no pytest
ONE_CORE = """import os
from pathlib import Path


def test_one_core():
    mine, beside = os.sched_getaffinity(0), []
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if int((p / "stat").read_text().rsplit(")", 1)[1].split()[1]) == os.getppid() and b"while os.getppid()" in (p / "cmdline").read_bytes():
                beside.append(os.sched_getaffinity(int(p.name)))
        except OSError:                                  # over since the folder was listed
            pass
    assert len(mine) == 1 and beside == [mine]
"""


def tree(tmp_path, **files):
    t = tmp_path / "tree"
    (t / "tests").mkdir(parents=True)
    (t / "pyproject.toml").write_text('[tool.pytest.ini_options]\ntestpaths = ["tests"]\n')
    for name in ("squeeze.py", "suite.py"):
        shutil.copy(HERE / name, t / "tests" / name)
    for name, body in files.items():
        (t / "tests" / f"{name}.py").write_text(body)
    (tmp_path / "seen").mkdir()
    (tmp_path / "t").mkdir()
    return t


def squeezed(t, *words, **env):
    r = subprocess.run([sys.executable, str(t / "tests" / "squeeze.py"), *words], cwd=t, capture_output=True, text=True, timeout=120, env={
        **{k: v for k, v in os.environ.items() if not k.startswith("YERK_")}, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "TMPDIR": str(t.parent / "t"), "SEEN": str(t.parent / "seen"), **env})
    return r.returncode, r.stdout.splitlines(), r.stderr


def test_each_red_test_is_named_with_how_often_after_its_words_on_one_core_with_what_runs_beside_it(tmp_path):
    t = tree(tmp_path, test_a=GREEN, test_b=LUCK, test_c=ONE_CORE, test_d="def test_red():\n    assert 1 == 2\n")
    code, out, err = squeezed(t, "--passes", "2", "--parts", "2", *(f"tests/test_{x}.py" for x in "abcd"))
    assert (code, err) == (1, "") and [x.split(" s, ")[1].split(",")[0] for x in out if x.startswith("pass ")] == ["1 red", "2 red"], (out, err)
    assert out[-3:-1] == ["2 of 2  tests/test_d.py::test_red", "1 of 2  tests/test_b.py::test_lucky"] and "E       assert 1 == 2" in out
    assert out[-1].startswith("2 tests red in 2 passes of 4 files in ") and out[-1].endswith(": 2 processes and 1 busy beside them on one core")


def test_fewer_files_than_parts_run_in_every_part_and_none_red_is_exit_0(tmp_path):
    t = tree(tmp_path, test_a=GREEN, test_b=LUCK)
    code, out, err = squeezed(t, "--passes", "1", "--parts", "2", "--busy", "0", "tests/test_a.py")
    assert (code, err) == (0, "") and "2 passed" in out[0] and out[1].startswith("no tests red in 1 passes of 1 files in "), (out, err)
    code, out, _ = squeezed(t, "--passes", "1", "--parts", "3", "--busy", "0", "tests/test_b.py::test_lucky")
    assert code == 1 and out[-2] == "2 of 3  tests/test_b.py::test_lucky", out
    (t / "tests" / "test_c.py").write_text("import os\n\n\ndef test_dies():\n    os._exit(3)\n")            # a part that ends naming no test
    code, out, _ = squeezed(t, "--passes", "1", "--parts", "1", "--busy", "0", "tests/test_c.py")
    assert code == 1 and out[-2] == "1 of 1  part-1", out


def test_a_judging_runs_own_programs_are_gone_through_and_a_word_it_does_not_know_runs_nothing(tmp_path):
    t = tree(tmp_path, test_a=GREEN)
    (tools := tmp_path / "tools").mkdir()
    (tools / "heavy-run").write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$SEEN/words"\nexit 75\n')
    (tools / "heavy-run").chmod(0o755)
    core = str(max(os.sched_getaffinity(0)))
    assert squeezed(t, "--passes", "2", "--core", core, "--tools", str(tools), "tests/test_a.py")[0] == 75       # its own exit, a hold here
    assert (tmp_path / "seen" / "words").read_text().splitlines() == [
        "--hold-max", "60", "--", f"{tools}/yerk-wall", "--rw", str(t), "--cwd", str(t), "--env", f"PYTHONPATH={t}", "--timeout", "7200", "--", sys.executable,
        "tests/squeeze.py", "--passes", "2", "--parts", "4", "--busy", "1", "--core", core, "tests/test_a.py"]
    for words in ((), ("tests/test_none.py",), *((k, v, "tests/test_a.py") for k, v in (("--pases", "2"), ("--passes", "0"), ("--core", "9999")))):
        code, out, err = squeezed(t, *words)
        assert code == 2 and out == [] and "python tests/squeeze.py [--passes 3]" in err, words
