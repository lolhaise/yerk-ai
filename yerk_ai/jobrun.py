"""A scheduled script's run the light way: jobs.py, as a unit starts it (`-m yerk_ai.jobs run NAME`), looks here before its own imports, which cost
ten times what a check with nothing to say does (2026-12-25: 42,379 of a day's 42,428 runs, 32 of them in the same second of every minute).
The standard library alone, and little of it: an import added here is paid by every run.

The whole way (jobs.run) leaves what it made of the job in its folder (`leave`), with each file that came from as it stood (`marks`). While they
stand so, the next run goes on from there (`light`): the same row, the script by the same function (run_script) and, where it ended well with
nothing to say after a run that ended well, the same end, the daemon not asked. Every other end is the whole way's (jobs.over)."""
from __future__ import annotations

import os
import sqlite3
import stat
import subprocess
import sys
import time
from contextlib import suppress
from types import SimpleNamespace

from .scope import behind

TYPE_CHECKING = False               # mypy reads it as true; typing's own import would be a fifth of a run
if TYPE_CHECKING:
    from typing import Any, Callable

    from .jobs import Job

ENV_KEEP = ("PATH", "HOME", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TZ", "TMPDIR",
            "XDG_RUNTIME_DIR", "UV_CACHE_DIR")  # what a script, and a worker's claude, gets of the unit's environment (workers.claude_env)
QUIET = "silent (no output)"       # the delivery of a run that ended well and said nothing (Jobs.result, light; the ledger's LOUD is every other)
NOTE = "light"                     # state/jobs/NAME/: what the whole way last made of the job (leave), its fields parted by NUL
YOUNG = 2.0                        # a file changed less than these seconds ago could change again and look the same (its time's own step)
ROOMS = "science/bin"              # under the state folder: the rooms' data-science Python's own bin (science.folder; that import is a run's to pay)


def mark(path: str | os.PathLike[str]) -> str:
    """A file as it stands, by its inode, its size and when it was last written and changed; "" for none. The same mark is the same content."""
    try:
        s = os.stat(path)
    except OSError:
        return ""
    return f"{s.st_ino} {s.st_size} {s.st_mtime_ns} {s.st_ctime_ns}"


def settled(at: str) -> bool:
    """Whether a mark can be told from the next change's: not of a file changed under YOUNG seconds ago."""
    return not at or time.time() - max(map(int, at.split()[2:])) / 1e9 >= YOUNG


def marks(private: str, state: str, name: str) -> list[str]:
    """What a run of job `name` stands on: the jobs file, the job's taking and its stamp (jobs.FILE, TAKEN, MADE), and the code of both ways."""
    here = os.path.dirname(os.path.abspath(__file__))
    return [mark(p) for p in (f"{private}/jobs.toml", f"{state}/jobs/{name}/generation.json", f"{state}/jobs/{name}/audience.json",
                              f"{here}/jobs.py", f"{here}/jobrun.py")]


def path_for(state: str, path: str) -> str:
    """A script's PATH: the rooms' data-science bin first and once, as every shell room's process has it (science.path_for), so the
    `python3` of a line a room booked is the one that line ran under in the room's shell, with the libraries it found there; then this
    install's own bin, the first that holds a `yerk`; then `path`, the unit's. No state folder named: none to stand first."""
    first = [f"{state}/{ROOMS}"] if state else []
    rest = [p for p in path.split(os.pathsep) if p not in first] if path else []
    return os.pathsep.join([*first, os.path.dirname(sys.executable), *rest])


def run_script(job: Job | SimpleNamespace, folder: str | os.PathLike[str]) -> dict[str, Any]:
    """The command under /bin/sh with an account-free environment, the job's cap, stdout and stderr
    to files in the run folder. Returns exit, timed_out, output and the stderr tail. A `yerk` line in it is this install's
    on this install's folders (the unit's YERK_PRIVATE and YERK_STATE), never the fake example layer it falls back to."""
    env = {k: v for k, v in os.environ.items() if k in ENV_KEEP or k in ("YERK_PRIVATE", "YERK_STATE")}
    env.update(TZ=job.tz or "UTC", YERK_JOB=job.name, YERK_JOB_DIR=str(folder), YERK_ROOM=job.room,
               PATH=path_for(env.get("YERK_STATE", ""), env.get("PATH", "")))      # its `python3` the one a room's shell runs
    if job.deliver == "tell":                   # a watch's own memory, the same folder every run: Yerk never reads it
        os.makedirs(watch := os.path.join(os.path.dirname(folder), "watch"), 0o700, exist_ok=True)
        os.chmod(watch, 0o700)
        env["YERK_WATCH_STATE"] = watch
    t0 = time.time()
    with open(os.path.join(folder, "stdout"), "wb") as out, open(os.path.join(folder, "stderr"), "wb") as err:
        # behind the wall: the script and all it starts signal each other and nothing else of the user's (scope.py)
        p = subprocess.Popen(behind(["/bin/sh", "-c", job.payload]), cwd=folder, env=env, stdout=out, stderr=err,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            rc, timed_out = p.wait(timeout=job.cap * 60), False
        except subprocess.TimeoutExpired:
            from .lifted.killtree import stop_group
            stop_group(p, grace=10)                    # SIGTERM to its process group, SIGKILL 10 s on
            rc, timed_out = p.wait(), True
    return {"exit": rc, "timed_out": timed_out, **said(folder), "seconds": round(time.time() - t0, 3)}


def said(folder: str | os.PathLike[str]) -> dict[str, Any]:
    """What a run's script printed, off its folder: its output, how long that is, and the last line of its errors."""
    with open(os.path.join(folder, "stdout"), errors="replace") as out, open(os.path.join(folder, "stderr"), errors="replace") as err:
        text, tail = out.read(), err.read().strip().splitlines()
    return {"output": text, "chars": len(text), "stderr_tail": tail[-1][:200] if tail else ""}


def cleared(folder: str | os.PathLike[str], dry: bool = False, free: Callable[[list[os.stat_result]], bool] = lambda found: True) -> int | None:
    """The folder of a quiet run deleted where it stands, never through a trash, and the disk that gave back (`dry`: would give). None, with
    nothing of it touched, where it holds anything but the run's own two files, each a plain file with no byte in it as it is read here,
    where it is a link, or where it or a file in it is not `free`. Read and emptied through the folder held open."""
    if os.path.islink(folder):
        return None
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        found, here = {n: os.stat(n, dir_fd=fd, follow_symlinks=False) for n in os.listdir(fd)}, os.fstat(fd)
        if not found.keys() <= {"stdout", "stderr"} or any(s.st_size or not stat.S_ISREG(s.st_mode) for s in found.values()) or not free([here, *found.values()]):
            return None
        for name in found if not dry else ():
            os.unlink(name, dir_fd=fd)
    finally:
        os.close(fd)
    if not dry:
        os.rmdir(folder)
    return here.st_blocks * 512


def tables(private: str) -> dict[str, str]:
    """Each job's own table in the jobs file, every key and value, the file read whole as every reader of it does: one that does not parse has none."""
    import tomllib                       # a run whose jobs file stands as it did never comes here
    with open(f"{private}/jobs.toml", "rb") as f:
        return {name: repr(sorted(table.items())) for name, table in tomllib.load(f)["jobs"].items()}


def leave(state: str, name: str, fields: list[str]) -> None:
    """The note of job `name` written, for its next run: the marks taken before anything was read, then what was made of it. None is left where a file
    marked, the code's two aside (a release comes as new files), changed under YOUNG seconds ago, or a field holds the parting; and one that cannot be
    written is only a run the whole way more."""
    if not all(map(settled, fields[:3])) or any("\0" in f for f in fields):
        return
    tmp = f"{state}/jobs/{name}/.{NOTE}.{os.getpid()}.tmp"
    with suppress(OSError):
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "w", encoding="utf-8", newline="") as f:
            f.write("\0".join(fields))
        os.replace(tmp, f"{state}/jobs/{name}/{NOTE}")


def light(argv: list[str]) -> bool:
    """`run NAME`, as a unit's line has it, the light way: whether the run is over, well and with nothing to say. False, and the whole way goes on: with
    `argv` as it was, nothing begun; or with `over NAME ID EXIT ENDED` in it, the script run and its end the whole way's to write and hand over."""
    private, state = os.environ.get("YERK_PRIVATE", ""), os.environ.get("YERK_STATE", "")
    if len(argv) != 3 or argv[1] != "run" or not private or not state:
        return False
    name, fired = argv[2], time.time()
    folder = f"{state}/jobs/{name}/{time.strftime('%Y%m%d-%H%M%S', time.localtime(fired))}"
    try:
        with open(f"{state}/jobs/{name}/{NOTE}", encoding="utf-8", newline="") as f:
            had = f.read().split("\0")
        at, (table, room, payload, deliver, cap, tz, card, made, gen) = marks(private, state, name), had[5:]
        if had[1:5] != at[1:] or had[0] != at[0] and tables(private)[name] != table:
            return False
        if had[0] != at[0]:                              # another job's change: this one's table is what it was
            leave(state, name, [*at, *had[5:]])
        job = SimpleNamespace(name=name, room=room, payload=payload, deliver=deliver, cap=float(cap), tz=tz)
        db = sqlite3.connect(f"file:{state}/ledger.sqlite?mode=rw", uri=True, isolation_level=None, timeout=5.0)
        for own in ("synchronous=NORMAL", "secure_delete=ON", "wal_autocheckpoint=500"):     # Ledger's, but for the last, half the daemon's:
            db.execute(f"PRAGMA {own}")                  # these runs carry the log into the file, never its event loop
        os.makedirs(folder, exist_ok=True)
        run_id = db.execute("INSERT INTO job_runs (job, kind, room, unit, planned, fired, folder, made, deliver, generation, cap, tz, week_under, card, now) "
                            "VALUES (?, 'script', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, ?, 0)",
                            (name, room, f"yerk-job-{name}", fired, fired, folder, made, deliver, gen, job.cap, tz, int(card))).lastrowid
    except (OSError, ValueError, LookupError, TypeError, AttributeError, sqlite3.Error):     # no note, or a file or a ledger it cannot read
        return False
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(fired))},{int(fired % 1 * 1000):03d} yerk.jobs job {name}: run {run_id} fired 0.0 s after "
          "its time", file=sys.stderr, flush=True)       # the whole way's own line in the journal
    r = run_script(job, folder)
    ended, how = time.time(), "timed out" if r["timed_out"] else f"exited {r['exit']}"
    try:                                                 # the newest run before it, a stopped one passed over: only a good one leaves nothing to say
        before = db.execute("SELECT generation, result FROM job_runs WHERE job = ? AND id < ? AND ended IS NOT NULL AND result IS NOT 'stopped' "
                            "ORDER BY id DESC LIMIT 1", (name, run_id)).fetchone()          # (Jobs.recovered)
        if how == "exited 0" and not r["output"].strip() and before in ((gen, "nothing"), (gen, "output")):
            db.execute("UPDATE job_runs SET ended = ?, exit = ?, chars = ?, result = 'nothing', delivery = ?, message_ids = '' WHERE id = ?",
                       (ended, how, r["chars"], QUIET, run_id))
            db.close()
            with suppress(OSError):                      # one that will not go now goes at night (retention.run)
                cleared(folder)
            return True
        db.close()
    except sqlite3.Error:
        pass
    argv[1:] = ["over", name, str(run_id), how, repr(ended)]
    return False
