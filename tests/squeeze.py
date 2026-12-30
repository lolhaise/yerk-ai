"""Tests under a squeeze: the files given, in four pytest processes side by side on ONE core with a busy loop on the same core, pass after
pass, and each test that went red with how often.

  python tests/squeeze.py [--passes 3] [--parts 4] [--busy 1] [--core N] [--tools DIR] FILE...      a FILE as pytest takes it, a test's own name too

A test that waits for the very thing it reads next is green here however little of the core it gets (CONTRIBUTING.md); one that gives that
thing a length of time, or reads a clock on the wall, is red sooner or later. Fewer files than parts: every part runs them all, so one test
is tried in four processes at once. The core is any one of the machine's, or the one --core names: two squeezes side by side are given one each.

With --tools (or YERK_TOOLS) naming the folder of the two programs a judging run goes through, `heavy-run` and `yerk-wall`, the whole of it runs
through them, as the gate's tests do: a turn of its own on the machine, behind the wall. Without, it runs where it is called.

The output: the words of every pass that had a red, a line a pass, then `2 of 3  tests/test_x.py::test_y` for each red test, the most often red
first, and one closing line. Exit 0 with no red, 1 with one or with a part that did not end as pytest does, 2 for words it does not know."""
import collections
import contextlib
import io
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import suite

# it ends with the run that started it, however that ends
BUSY = "import os\nrun = os.getppid()\nwhile os.getppid() == run:\n    pass"
# the most a pass is given behind the wall, in seconds: the whole suite's own processor time several times over
A_PASS = 3600
RED = re.compile(r"^(?:FAILED|ERROR) ((?:tests/\S+?\.py(?:::[^\[\s]+(?:\[.*?\])?)?|part-\d+))(?= - |$)", re.M)


def groups(given: list[str], n: int) -> list[list[str]]:
    """The files in `n` lists, dealt out from the one with the most tests down; every list holds them all where they are fewer than `n`."""
    if len(given) < n:
        return [list(given)] * n
    most = sorted(given, key=lambda f: -suite.count(suite.TREE / f.partition("::")[0]))
    return [most[i::n] for i in range(n)]


def once(parts: list[list[str]]) -> tuple[list[str], str]:
    """One pass: the red tests' names, one for each part that saw it red, and all that pytest said."""
    with contextlib.redirect_stdout(io.StringIO()) as said:
        bad = suite.run(suite.TREE, parts, list(suite.ARGS))
    red = RED.findall(said.getvalue())
    return red or ["a part that names no test"] * bad, said.getvalue()


def main(a: list[str]) -> int:
    cores = sorted(os.sched_getaffinity(0))
    n, tools, given = {"--passes": 3, "--parts": suite.PARTS, "--busy": 1, "--core": random.choice(cores)}, os.environ.get("YERK_TOOLS", ""), []
    while a:
        w, *a = a
        if w in n and a and a[0].isdigit():
            n[w], a = int(a[0]), a[1:]
        elif w == "--tools" and a:
            tools, a = a[0], a[1:]
        elif not w.startswith("-") and Path(suite.TREE, w.partition("::")[0]).exists():
            given.append(w)
        else:
            given = []
            break
    if not given or not n["--passes"] or not n["--parts"] or n["--core"] not in cores:
        print(__doc__, file=sys.stderr)
        return 2
    if tools:
        words = [x for k, v in n.items() for x in (k, str(v))]
        return subprocess.run([f"{tools}/heavy-run", "--hold-max", "60", "--", f"{tools}/yerk-wall", "--rw", str(suite.TREE), "--cwd", str(suite.TREE),
                               "--env", f"PYTHONPATH={suite.TREE}", "--timeout", str(A_PASS * n["--passes"]), "--",
                               sys.executable, "tests/squeeze.py", *words, *given]).returncode
    os.sched_setaffinity(0, {n["--core"]})                                  # and every process it starts
    parts, reds, began = groups(given, n["--parts"]), collections.Counter(), time.time()
    beside = [subprocess.Popen([sys.executable, "-I", "-S", "-c", BUSY]) for _ in range(n["--busy"])]
    try:
        for i in range(1, n["--passes"] + 1):
            t0 = time.time()
            red, said = once(parts)
            reds.update(red)
            print((said if red else "") + f"pass {i} of {n['--passes']}: {time.time() - t0:.0f} s, {len(red)} red, {said.splitlines()[-1]}", flush=True)
    finally:
        for p in beside:
            p.kill()
            p.wait()
    tries = n["--passes"] * (n["--parts"] if len(given) < n["--parts"] else 1)
    for name, k in reds.most_common():
        print(f"{k} of {tries}  {name}")
    print(f"{len(reds) or 'no'} test{'s' * (len(reds) != 1)} red in {n['--passes']} passes of {len(given)} files in {time.time() - began:.0f} s: "
          f"{n['--parts']} processes and {n['--busy']} busy beside them on one core")
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
