"""Checks the tests' own way to run a program without paying for its imports (forks.py): forked from a process that has its modules loaded, it answers
as the same command started on its own does, its exit code, its two outputs, its arguments, its folder and its environment."""
import os
import subprocess
import sys

import pytest
from forks import Forks

from yerk_ai.config import REPO

FORKS = Forks("yerk_ai.workers")
SAYS = "import os, sys; print(sys.argv, os.getcwd(), os.environ.get('SAID'), sys.path[0] == '', len(os.environ)); print('aside', file=sys.stderr); "


@pytest.mark.parametrize("words", [
    ["-c", SAYS + "sys.exit(3)", "a", "b c"], ["-B", "-c", SAYS + "sys.exit('why')"], ["-P", "-c", SAYS], ["-c", SAYS + "raise ValueError('no')"],
    ["-c", SAYS + "os.kill(os.getpid(), 9)"], ["-B", "says.py", "one"], ["-P", "-m", "yerk_ai.workers", "nothing"], ["-m", "says", "two"]],
    ids=["a-code", "words", "plain", "a-fault", "killed", "a-script", "a-units-step", "a-module"])
def test_a_forked_program_answers_as_the_same_command_started_on_its_own(tmp_path, words):
    (tmp_path / "says.py").write_text(SAYS.replace("; ", "\n") + "\nprint(__name__)\n")
    argv = [sys.executable, *[str(tmp_path / w) if w == "says.py" else w for w in words]]
    env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(REPO), "LANG": "C.UTF-8", "SAID": "yes"}       # with no locale named, python adds one to its own
    own = subprocess.run(argv, cwd=tmp_path, env=env, capture_output=True, text=True)
    got = FORKS.run(argv, tmp_path, env)
    assert (got.returncode, got.stdout, got.stderr.splitlines()[-1:]) == (own.returncode, own.stdout, own.stderr.splitlines()[-1:])
    assert own.stderr and own.returncode == {"nothing": 2, "one": 0, "two": 0, SAYS: 0}.get(words[-1], own.returncode or 1)
