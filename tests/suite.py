"""The whole test suite as several pytest processes side by side, and the slow line for a change.

  python tests/suite.py [--parts N] [--durations]   the suite of the tree this file is in, run from that tree
  python tests/suite.py --slow OUTPUT [TREE]        each test in OUTPUT that took 2 s or more and that origin/main's copy of its file lacks
  python tests/suite.py --parts-of [N]              how the test files fall, for a person

The test files (pytest's own two name patterns, test_*.py and *_test.py, under tests/) go in N lists of near-equal seconds, one pytest
process a list, all started together. N is --parts, else YERK_SUITE_PARTS, else 4, held to 1 to 8. One part, or fewer than two lists
with a file, is one plain `python -m pytest -q -p no:cacheprovider` with the same words. A file's seconds are those of the record
YERK_SUITE_RECORD names (JSON: {"files": {"tests/test_x.py": 12.3, ...}}) where it is set and reads, else 0.15 s a test.
--durations gives every part pytest's `--durations=0 --durations-min=0.05`, the times --slow reads.

Each part has a temp folder of its own one character long (beside TMPDIR when that is a folder named tmp in a folder this run may
write, since a socket's path holds 107 characters) and its own YERK_STATE and XDG_STATE_HOME where those are set. The output: each
part's whole output under `== part i of n: k files, s s`, then one closing line in pytest's own form ending `, N parts`
("12 passed, 1 skipped in 3.07s (0:00:03), 4 parts"), so whatever reads pytest's last line reads this one.

Exit 0 only when every part ran and passed. A part that ended with no closing line, or ran no test, is an `ERROR part-N` line and
exit 1; a failed run's temp folders stay for whoever reads them. SIGTERM, SIGINT or SIGHUP ends every part: exit 128 plus the signal.
One whole run at a time in a temp folder: a second prints one line and exits 75 with nothing started (wait for the first to end, then
run again). The parts run at a niceness of 10 or more, so a whole suite never outranks the machine's own work. Standard library only,
so it runs under `python -I` and on a tree whose package does not import."""
import contextlib
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TREE = Path(__file__).resolve().parents[1]
PARTS = 4                    # by default; --parts N or YERK_SUITE_PARTS over it
SLOW_S = 2.0                 # a test a change adds that takes this long is named to its author (--slow)
A_TEST_S = 0.15              # seconds a test, for a file the record does not hold
NICE = 10                    # the parts' least niceness
HELD = 75                    # another whole run holds this temp folder: nothing was started
LOCK = "yerk-suite.lock"
BUSY = "another whole run of the suite is going here: one at a time; wait for it to end, then run again"
ARGS = ("-q", "-p", "no:cacheprovider")
DURATIONS = ("--durations=0", "--durations-min=0.05")


def count(path: Path) -> int:
    """The tests a file holds, by its `def test_` lines."""
    return len(re.findall(r"^\s*(?:async )?def test_", path.read_text(errors="replace"), re.M))


def files(tree: Path) -> list[str]:
    """The files pytest collects in `tree`/tests by its own two name patterns, as paths from `tree`."""
    top = Path(tree, "tests")
    return sorted({str(p.relative_to(tree)) for pat in ("test_*.py", "*_test.py") for p in top.rglob(pat) if "__pycache__" not in p.parts})


def record() -> dict[str, float]:
    """Seconds a file from the record YERK_SUITE_RECORD names; {} when it names none or one that does not read."""
    try:
        secs = json.loads(Path(os.environ["YERK_SUITE_RECORD"]).read_text())["files"]
        return {k: float(v) for k, v in secs.items()}
    except (KeyError, OSError, ValueError, TypeError, AttributeError):
        return {}


def parts(tree: Path, n: int) -> list[tuple[float, list[str]]]:
    """`tree`'s test files in `n` lists of near-equal seconds, the longest file first, each to the list with the least so far."""
    secs = record()
    cost = {f: secs.get(f) or A_TEST_S * max(count(Path(tree, f)), 1) for f in files(tree)}
    n = max(1, min(n, len(cost) or 1))
    bins: list[list] = [[0.0, []] for _ in range(n)]
    for f, s in sorted(cost.items(), key=lambda kv: (-kv[1], kv[0])):
        least = min(bins, key=lambda b: b[0])
        least[0] += s
        least[1].append(f)
    return [(round(s, 1), sorted(fs)) for s, fs in bins]


def how_many(n: int | None = None) -> int:
    """--parts, else YERK_SUITE_PARTS, else PARTS, held to 1 to 8."""
    try:
        return max(1, min(8, int(n if n is not None else (os.environ.get("YERK_SUITE_PARTS") or PARTS))))
    except ValueError:
        return PARTS


def plan(tree: Path, n: int | None = None) -> list[list[str]]:
    """The test files of `tree` in their parts, or [] where the suite runs as one plain pytest."""
    k = how_many(n)
    got = parts(tree, k) if k > 1 else []
    return [fs for _, fs in got] if len(got) >= 2 and all(fs for _, fs in got) else []


def hold(top: str) -> int | None:
    """The lock of one whole run at a time in the temp folder `top`, held: its open file. None when another run holds it."""
    path = os.path.join(top, LOCK)
    while True:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            return None
        with contextlib.suppress(FileNotFoundError):
            if os.path.samestat(os.fstat(fd), os.stat(path)):
                return fd
        os.close(fd)                 # the run before removed the file between this open and this lock: the one there now is the lock


def let_go(fd: int, top: str) -> None:
    with contextlib.suppress(OSError):
        os.unlink(os.path.join(top, LOCK))
    os.close(fd)


def own(top: str) -> str:
    """A new folder in `top` one character long, else one tempfile names."""
    for c in "123456789abcdefghijklmnopqrstuvwxyz":
        try:
            os.mkdir(os.path.join(top, c), 0o700)
            return os.path.join(top, c)
        except FileExistsError:
            pass
    return tempfile.mkdtemp(dir=top)


def run(tree: Path, groups: list[list[str]], args: list[str]) -> int:
    """Each list of files a pytest process of its own, all side by side; each part's whole output, then one closing line.
    0 only when every part ran and passed."""
    t0, n = time.time(), len(groups)
    procs: list[tuple[subprocess.Popen[bytes], str]] = []

    def stop(sig: int, frame: object) -> None:
        for p, _ in procs:
            with contextlib.suppress(OSError):
                p.kill()
        for p, _ in procs:
            with contextlib.suppress(ChildProcessError):
                os.waitpid(p.pid, 0)
        os._exit(128 + sig)
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, stop)
    # A socket's path holds 107 characters and the tests' deepest takes 68 after TMPDIR, so a part's folder is one character long and,
    # where TMPDIR is a folder named tmp in one this run may write, beside it: never longer than one process had.
    top = tempfile.gettempdir()
    if os.path.basename(top) == "tmp" and os.access(os.path.dirname(top), os.W_OK):
        top = os.path.dirname(top)
    made = []
    for i, group in enumerate(groups, 1):
        env = dict(os.environ, TMPDIR=own(top))
        env.update({k: os.path.join(env[k], "p%d" % i) for k in ("YERK_STATE", "XDG_STATE_HOME") if env.get(k)})
        for k in ("YERK_STATE", "XDG_STATE_HOME"):
            if env.get(k):
                os.makedirs(env[k], mode=0o700, exist_ok=True)
        out = env["TMPDIR"] + ".out"
        made.append(env["TMPDIR"])
        with open(out, "wb") as f:
            procs.append((subprocess.Popen([sys.executable, "-m", "pytest", *args, *group], cwd=tree, env=env, stdin=subprocess.DEVNULL,
                                           stdout=f, stderr=subprocess.STDOUT), out))
    took: dict[int, float] = {}
    while len(took) < n:
        for i, (p, _) in enumerate(procs):
            if i not in took and p.poll() is not None:
                took[i] = time.time() - t0
        time.sleep(0.05)
    total: dict[str, int] = {}
    bad, notes = 0, []
    for i, (p, out) in enumerate(procs, 1):
        text = Path(out).read_text(encoding="utf-8", errors="replace")
        print("== part %d of %d: %d files, %.0f s" % (i, n, len(groups[i - 1]), took[i - 1]))
        print(text.rstrip("\n"))
        last = next((x.strip().strip("=").strip() for x in reversed(text.splitlines()) if re.search(r"\bin [\d.]+s\b", x) and re.search(r"\d+ [a-z]+", x)), "")
        for k, word in re.findall(r"(\d+) (passed|failed|skipped|deselected|xfailed|xpassed|warnings?|errors?)\b", last):
            word = {"warnings": "warning", "errors": "error"}.get(word, word)
            total[word] = total.get(word, 0) + int(k)
        if p.returncode != 0:
            bad = 1
        if not last or not re.search(r"\d+ (passed|failed|error)", last):
            bad = 1
            notes.append("ERROR part-%d - no closing line with a test in it, exit %s" % (i, p.returncode))
    for x in notes:
        print(x)
    s = time.time() - t0
    order = ("failed", "passed", "skipped", "deselected", "xfailed", "xpassed", "warning", "error")
    words = ", ".join("%d %s%s" % (total[w], w, "s" if w in ("warning", "error") and total[w] != 1 else "") for w in order if w in total)
    print("%s in %.2fs (%d:%02d:%02d), %d parts" % (words or "no tests ran", s, s // 3600, s % 3600 // 60, s % 60, n))
    sys.stdout.flush()
    if not bad:                                  # a failed run's folders stay for whoever reads them
        for d in made:
            shutil.rmtree(d, ignore_errors=True)
            os.unlink(d + ".out")
    return bad


def slow(text: str, tree: Path, over: float = SLOW_S, ref: str = "origin/main") -> list[tuple[float, str]]:
    """One line a test that took `over` seconds or more in `text` (the suite's output with its durations) and that `ref`'s copy of
    its file does not have: [(seconds, file::test, parameters and all)], slowest first. A file `ref` does not have is all new."""
    took: dict[str, float] = {}
    main: dict[str, set[str]] = {}
    for s, name in re.findall(r"^ *(\d+\.\d+)s (?:call|setup|teardown) +(\S.*?) *$", text, re.M):
        took[name] = took.get(name, 0.0) + float(s)
    out = []
    for name, secs in took.items():
        f, _, t = name.partition("::")
        if secs < over or not t:
            continue
        if f not in main:
            p = subprocess.run(["git", "-C", str(tree), "show", f"{ref}:{f}"], capture_output=True, text=True, errors="replace")
            main[f] = set(re.findall(r"^\s*(?:async )?def (test_\w+)", p.stdout, re.M)) if p.returncode == 0 else set()
        if re.split(r"[\[:]", t.rsplit("::", 1)[-1])[0] not in main[f]:
            out.append((round(secs, 1), name))
    return sorted(out, key=lambda x: (-x[0], x[1]))


def main(a: list[str]) -> int:
    if a[:1] == ["--slow"] and len(a) in (2, 3):
        for s, name in slow(Path(a[1]).read_text(errors="replace"), Path(a[2]) if len(a) == 3 else TREE):
            print(f"{s} s, new in this change: {name}. A test waits for the thing itself (an event, a file, a call held by the test), "
                  "never for a clock to run out")
        return 0
    if a[:1] == ["--parts-of"] and (len(a) == 1 or len(a) == 2 and a[1].isdigit()):
        for i, (s, fs) in enumerate(parts(TREE, how_many(int(a[1]) if len(a) == 2 else None)), 1):
            print(f"part {i}: {s:.0f} s, {len(fs)} files: {' '.join(Path(f).name for f in fs[:4])} ...")
        return 0
    n, durations, rest = None, False, list(a)
    while rest:
        w = rest.pop(0)
        if w == "--durations":
            durations = True
        elif w == "--parts" and rest and rest[0].isdigit():
            n = int(rest.pop(0))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    args = [*ARGS, *(DURATIONS if durations else ())]
    groups, top = plan(TREE, n), tempfile.gettempdir()
    fd = hold(top)
    if fd is None:
        print(BUSY, flush=True)
        return HELD
    os.setpriority(os.PRIO_PROCESS, 0, max(os.getpriority(os.PRIO_PROCESS, 0), NICE))
    if not groups:                               # one plain pytest, which holds the lock for its whole run
        os.set_inheritable(fd, True)
        os.chdir(TREE)
        os.execv(sys.executable, [sys.executable, "-m", "pytest", *args])
    try:
        return run(TREE, groups, args)
    finally:
        let_go(fd, top)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
