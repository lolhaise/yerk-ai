"""`yerk rehearse REF -- COMMAND...`: the code of commit REF runs the command over this install as it stands, every write lands in a
layer that is thrown away, and what the run did is said after it. A made-up install has neither the real sizes nor the real leftovers.

The wall (wall) is bubblewrap's, 0.11 or newer for its overlays. A run may write in each folder of the install (Install.lows): the state
folder, the private layer, each account's, the workers' disk, systemd's for the user's units, and each the memory index reads, since an
index pass forgets what it does not see. The commit's files stand at the path of the daemon's own tree: a job's unit names the folder its
code runs from, and from any other every timer reads changed. The rest of the home, /tmp, /run and the workers' DOORS are empty folders,
thrown away too: no user bus, no Docker socket; a socket bound anywhere else as the wall is built (sockets) is an empty file. No network, a
process list and an environment of its own; `systemctl` and `systemd-run` write down what they are asked and do nothing; `claude` is /bin/false.

A secret (Install.shut, Install.files) is an empty file in there, counted and deleted as the real one would be: what no room reads
(walls.secrets_at), a file named like one (KEYS), what lies at the top of an account's folder, other programs' units, the backups. A
browser's profile is an empty folder. A transcript or a log that quotes a key is not one: its text is what a command reads.

Each database of the state folder, one folder down at most, is a copy by SQLite's own backup, whole while yerkd writes on: a lock taken
through an overlay is none its owner sees. The memory index is gigabytes: its files are the live ones, read only, and the last lines say so; `--index` gives a copy.

What a run did is read off the layer, never off the live folders, which move meanwhile (changes, rows), and what it could not see is said
too, for that is where a sandbox is wrong. All of it is the owner's own data: it goes to the terminal and to a file under <state>/rehearse/
(0600, KEPT_DAYS), nowhere else. The layer goes once nothing holds its lock (ended): a process of its own waits for that, so a run that is
killed leaves none; one whose waiter was killed too goes at the next rehearsal's start, in the night's sweep (retention.run) or with an
erase (erase.rehearsed), whichever comes first (layers). An erase takes the files that name its room too, the night's sweep those past their
days (old). The needs pipeline runs one by itself for each risky build (Pipeline.rehearsal), in a unit of its own whose end is read back here (outcome).

Not in there: yerkd, yerk-index and each model, so a command that asks one finds it away; the processes that hold a file of the install
open; the checkout's .git; a package the commit wants and this version has not installed. An AF_VSOCK socket, a virtual machine's way to its host, is no network a wall of this kind shuts."""
from __future__ import annotations

import contextlib
import fcntl
import filecmp
import inspect
import json
import os
import re
import select
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

from .config import EXAMPLE_PRIVATE, REPO, load_toml, rooms

FOLDER, KEPT_DAYS = "rehearse", 7                       # under the state folder: what each run said, kept so many days
NOT_RUN = 125                                           # nothing ran, the code `timeout` and `env` give for it; any other is the command's
LEFT = 1 << 30                                          # bytes of the disk no run takes: under it a run is ended, and none starts without twice that
SHOWN = 40                                              # folders the terminal names; the run's file has every file
MADE = re.compile(r"\d+-[a-z0-9_]{8}")                  # a layer's name (layer)
PARTS = {"lock", "deploy-check", "out", "held", "up", "work", "empty", "stand"}       # and all that lies at the top of one
# the ExecStopPost of a run in a unit of its own (Pipeline.rehearsal_argv): systemd's word on its end, the last line of its file
ENDS = '{ echo; echo "unit ended: $SERVICE_RESULT $EXIT_CODE $EXIT_STATUS"; } >> "$0"'
ENDED = re.compile(r"unit ended: (\S*) (\S*) (\S*)")
EXIT = re.compile(r"exit (\d+) in ([\d.]+) s(: ended, with under .+ left on the disk)?")             # a run's own line on its command (rehearsed)
TAIL = 1 << 18                                          # bytes of a run's file its end is read in: its own lines are the last ones
STAND = Path("/run/yerk-rehearse")                      # in there: systemd's stand-in, what it was asked, and `moves`
LOGINS = ("backups", "session-env", "shell-snapshots")  # of an account's folder, beside the files at its top (its login, its servers' keys): their copies
KEYS = (".key", ".token", ".secret", ".pem", ".env", "credentials.json")     # a file named so in the private layer or a memory folder
SIDES = ("-wal", "-shm")                                # what SQLite keeps beside a database that is open
SYSTEMD = """#!/bin/sh
# stands in for systemd in a rehearsal: what it is asked is written down, and nothing runs
echo "${0##*/} $*" >> "${0%/*}/asked"
case "${0##*/} $*" in systemd-run*) echo "a rehearsal starts no unit" >&2; exit 1;; *is-active*) echo inactive; exit 3;; esac
"""


class CannotRun(Exception):
    """No rehearsal: its message is the one line why."""


def outer(paths: Iterable[Path]) -> list[Path]:
    """`paths` less each that lies inside another."""
    every = set(paths)
    return sorted(p for p in every if not any(p != q and p.is_relative_to(q) for q in every))


class Install:
    """What of this install a run is shown: `lows`, the folders it may write, each by its real path; `reads`, the memory's single files;
    `hidden`, the folders around them it finds empty; `shut`, the folders of secrets, and whether their files' names are seen; `files`, the
    secrets anywhere else; `dbs` and `index`, its databases."""

    def __init__(self, private: Path, state: Path) -> None:
        from . import backup, deploy, jobs, memindex, memory, walls, workers
        from .accounts import load_accounts
        self.private, self.state, home, own = private, state, Path.home().resolve(), state.resolve()
        self.conf = load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {}
        accounts = load_accounts(private / "accounts.toml") if (private / "accounts.toml").is_file() else []
        units, scratch = jobs.Systemd(), workers.scratch(dict(self.conf.get("workers") or {}), state)
        self.named = [private, state, *(a.config_dir for a in accounts), *([scratch] if scratch else []), units.folder, units.stamps]
        homes = {p for a in accounts for p in (a.config_dir.resolve(), (a.config_dir / "projects").resolve().parent) if p.is_dir()}
        roots = [r for r in memory.settings(private, state, keep=False).scope.roots if r.exists() and not home.is_relative_to(r)]    # one around the home opens it
        apart, linked = ({p.resolve() for p in d.iterdir() if p.is_symlink()} for d in (state, private))       # what each keeps on another disk, by a link
        self.lows = outer(p.resolve() for p in (*self.named, *homes, *roots, *apart, *linked) if p.is_dir())
        self.reads = [r for r in roots if r.is_file()]
        self.hidden = outer((home, Path("/tmp"), Path("/var/tmp"), *(d for d, _ in workers.DOORS if d.is_dir() and not d.is_relative_to("/dev")),
                             *([disk] if scratch and (disk := workers.mount(scratch)) else [])))
        folders, files = walls.secrets_at(private, state, self.conf, rooms(private), accounts)
        self.shut = {d.resolve(): False for d in (*state.glob("rooms/*/work/browser"), *state.glob("web/*/*profile*"))}
        self.shut |= dict.fromkeys((*folders, backup.settings(private, state)[0].resolve(), *(h / x for h in homes for x in LOGINS)), True)
        self.files = {*files, *(p for h in homes for p in h.iterdir() if not p.is_dir()),
                      *(p.resolve() for name in (workers.MEMORY_TOKEN, workers.ADDONS) for p in state.glob(f"workers/*/{name}"))}
        for low in (p for p in self.lows if p not in (*homes, own, scratch, *apart)):       # those are never walked whole: millions of files
            for r, ds, fs in os.walk(low):
                ds[:] = [d for d in ds if Path(r, d) != own]
                other = low == units.folder.resolve() and not any(x.startswith("yerk") for x in Path(r).relative_to(low).parts)
                self.shut |= {Path(r, d): True for d in ds if d == "secrets"}
                self.files |= {Path(r, f) for f in fs if f.endswith(KEYS) or other and not f.startswith("yerk")}      # a unit's Environment may be a key
        self.index = memindex.live(state / "memory" / "index.sqlite")
        self.dbs = [p.resolve() for p in (state / "ledger.sqlite", *sorted(state.glob("*/*.sqlite")))
                    if p.is_file() and not p.is_symlink() and p.parent.name not in ("memory", deploy.KEPT)]     # the copy a deploy kept never moves

    def shown(self, p: Path) -> bool:
        return any(p.is_relative_to(low) for low in self.lows)

    def away(self, p: Path) -> bool:
        return not self.shown(p) and any(p.is_relative_to(h) for h in self.hidden)

    def place(self, p: Path, top: Path, kind: str) -> Path:
        """Where the layer `top` keeps a file of the install's: `held` as the run was given it, `up` as the run wrote it."""
        i, low = next((i, low) for i, low in enumerate(self.lows) if p.is_relative_to(low))
        return top / kind / str(i) / p.relative_to(low)

    def unseen(self, seen: Iterable[Path]) -> list[str]:
        """The paths the settings name that are there and no run sees, but for the secrets: what a command says of one is not so."""
        text = "\n".join(json.dumps(load_toml(f), default=str) for x in ("yerkd", "rooms", "jobs", "accounts") if (f := self.private / f"{x}.toml").is_file())
        found = {Path(p).expanduser().resolve() for p in re.findall(r"(?<![\w.~/-])~?/[\w./@+-]+", text) if os.path.lexists(os.path.expanduser(p))}
        return sorted(str(p) for p in found if self.away(p) and p not in self.files
                      and not any(p.is_relative_to(s) or s.is_relative_to(p) for s in (*seen, *self.shut, *self.lows)))


def moves(disks: dict[str, int]) -> None:
    """Run at the start of every Python in there (sitecustomize). An overlay refuses to rename a folder it did not make, and any file from
    one of its folders to another (EXDEV), where the disk under them, `disks` by folder, renames both: such a rename is made by a copy. One
    between two real disks fails in there as it does outside."""
    import errno
    import os
    import subprocess

    def real(path: Any, at: int | None) -> tuple[str, int | None]:
        p = os.path.join(os.readlink(f"/proc/self/fd/{at}") if at is not None else os.getcwd(), os.fsdecode(path))
        p = os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p))
        return p, next((disks[d] for d in sorted(disks, key=len, reverse=True) if p.startswith(d + "/")), None)

    def by_copy(was: Any) -> Any:
        def rename(src: Any, dst: Any, *, src_dir_fd: Any = None, dst_dir_fd: Any = None) -> None:
            try:
                was(src, dst, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)
                return
            except OSError as e:
                (a, x), (b, y) = real(src, src_dir_fd), real(dst, dst_dir_fd)
                if e.errno != errno.EXDEV or x is None or x != y:
                    raise
            if os.path.isdir(a) and not os.path.islink(a) and os.path.isdir(b):
                os.rmdir(b)                              # a full one refuses, as the rename does
            for made in (["cp", "-aT", "--remove-destination", "--", a, b], ["rm", "-rf", "--", a]):
                subprocess.run(made, check=True)
        return rename
    os.rename, os.replace = by_copy(os.rename), by_copy(os.replace)


# -- the layer
def ended(top: Path, wait: bool = True) -> None:
    """`top` removed once no process holds its lock: when that comes, or without `wait` only if none does now."""
    with contextlib.suppress(OSError):                      # gone already, or a run's own
        fd = os.open(top / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            for r, ds, _ in os.walk(top):                   # overlayfs leaves a folder no one may open, and the install has some no one may write
                for d in ds:
                    if not os.path.islink(p := os.path.join(r, d)):      # chmod follows a link, out of the layer into the real folder
                        os.chmod(p, 0o700)
            shutil.rmtree(top, ignore_errors=True)
        finally:
            os.close(fd)


@contextlib.contextmanager
def layer(base: Path) -> Iterator[tuple[Path, int]]:
    """A folder of this run's under `base` (0700) and its lock, which the sandbox is handed too: a file, since from an open folder a run
    could walk out of its wall. What a rehearsal killed with its waiter left there goes first. The waiter removes the folder when this ends, on a
    kill as well."""
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    door = os.open(base, os.O_RDONLY)
    try:
        fcntl.flock(door, fcntl.LOCK_EX)                    # none sweeps between another's folder and its lock
        for left in laid(base):
            ended(left, wait=False)
        top = Path(tempfile.mkdtemp(prefix=f"{os.getpid()}-", dir=base))
        fcntl.flock(lock := os.open(top / "lock", os.O_RDWR | os.O_CREAT, 0o600), fcntl.LOCK_EX)
    finally:
        os.close(door)
    waiter = subprocess.Popen([sys.executable, "-P", "-m", "yerk_ai.rehearse", str(top)], env={**os.environ, "PYTHONPATH": str(REPO)}, start_new_session=True,
                              cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield top, lock
    finally:
        os.close(lock)
        waiter.wait()
        ended(top)


def laid(base: Path) -> Iterator[Path]:
    """Each folder in `base` that is a layer, by its name and by what it holds; any other there is somebody else's, and nothing here touches it.
    One half gone counts: a delete that was cut may have taken the lock and left the ledger."""
    for top in (p for p in sorted(base.iterdir()) if MADE.fullmatch(p.name) and p.is_dir() and not p.is_symlink()):
        with contextlib.suppress(OSError):                  # gone meanwhile with its run, or a folder this user may not read: none of ours
            if "lock" in (had := set(os.listdir(top))) or had <= PARTS:
                yield top


def layers(state: Path) -> dict[Path, bool]:
    """Each layer that stands (laid), and whether a process holds its lock: its run goes on, or its waiter takes it away now. Which folder above
    the state folder they lie in hangs on the settings of their day (rehearsed), so each is looked in."""
    state, out = state.resolve(), dict[Path, bool]()
    for base in (b for d in state.parents if (b := d / f"{state.name}-{FOLDER}").is_dir()):
        door = os.open(base, os.O_RDONLY)
        try:
            fcntl.flock(door, fcntl.LOCK_EX)                # as in layer: none is seen between its folder and its lock
            out |= {top: used(top / "lock") for top in laid(base)}
        finally:
            os.close(door)
    return out


def used(lock: Path) -> bool:
    with contextlib.suppress(FileNotFoundError):            # gone meanwhile, with its layer
        fd = os.open(lock, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        finally:
            os.close(fd)
    return False


def taken(src: Path, dst: Path) -> None:
    """The database `src` as it stands at one moment, by SQLite's own backup, at `dst`; an empty -wal and -shm there hide the live ones."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as f:                              # one in WAL mode with no -wal is open nowhere: read as a file that stands still, or
        still = f.read(20)[18:] == b"\2\2" and not os.path.exists(f"{src}-wal")         # its reader leaves a -wal and a -shm in the real folder
    with contextlib.closing(sqlite3.connect(f"{src.as_uri()}?mode=ro{'&immutable=1' * still}", uri=True)) as a, contextlib.closing(sqlite3.connect(dst)) as b:
        b.execute("PRAGMA synchronous=OFF")
        a.backup(b)
    if still and os.path.exists(f"{src}-wal"):              # opened meanwhile: again, as one that moves
        return taken(src, dst)
    for x in SIDES:
        Path(f"{dst}{x}").touch()


def closed(inst: Install, top: Path) -> None:
    """Each secret an empty file in the layer's `held`, which stands between a folder of the install's and what the run writes, and each
    folder of them closed over (overlayfs's own mark), so one saved there while the run goes is not seen either."""
    for d, named in inst.shut.items():
        if not d.is_dir() or not inst.shown(d):
            continue
        for r, ds, names in os.walk(d) if named else [(str(d), [], [])]:
            (at := inst.place(Path(r), top, "held")).mkdir(parents=True, exist_ok=True)
            for x in (*names, *(x for x in ds if os.path.islink(os.path.join(r, x)))):
                (at / x).touch()
        os.setxattr(inst.place(d, top, "held"), "user.overlay.opaque", b"y")
    for f in (f for f in inst.files if os.path.lexists(f) and inst.shown(f)):
        (at := inst.place(f, top, "held")).parent.mkdir(parents=True, exist_ok=True)
        at.touch()


def alike(inst: Install, top: Path) -> None:
    """All the layer holds before the run with the mode and times of what it stands for."""
    for i, low in enumerate(inst.lows):
        for of in (top / "held" / str(i), top / "up" / str(i)):
            for r, _, fs in os.walk(of, topdown=False):
                for p in (*(Path(r, f) for f in fs), Path(r)):
                    with contextlib.suppress(OSError):
                        shutil.copystat(low / p.relative_to(of), p, follow_symlinks=False)


# -- the wall
def sockets() -> Iterator[Path]:
    """Each socket a process has bound by a path, by its real one: a file, so it leads to that process from a network of the run's own too."""
    for row in os.fsdecode(Path("/proc/net/unix").read_bytes()).split("\n"):
        if (at := "".join(row.split(maxsplit=7)[7:])).startswith("/"):
            with contextlib.suppress(OSError):              # gone since, or where this user sees nothing
                if stat.S_ISSOCK(os.stat(at).st_mode):
                    yield Path(at).resolve()


def wall(inst: Install, top: Path, code: Path, tree: Path, reads: Sequence[Path], index: bool) -> tuple[list[str], list[Path]]:
    """bwrap's words for the run, up to its command, and what it is shown beside the install's folders. `code`, the commit's files, at `tree`."""
    from . import workers
    at, only = dict[Path, list[str]](), {tree: code, **{p: p for p in (*inst.reads, *reads) if not inst.shown(p)}}
    for i, h in enumerate(inst.hidden):
        (out := top / "out" / str(i)).mkdir(parents=True)
        at[h] = ["--bind", str(out), str(h)]
    for i, low in enumerate(inst.lows):
        held, up, work = (str(top / x / str(i)) for x in ("held", "up", "work"))
        for d in (held, up, work):
            os.makedirs(d, exist_ok=True)
        at[low] = ["--overlay-src", str(low), "--overlay-src", held, "--overlay", up, work, str(low)]
    for p in (Path(sys.prefix), Path(sys.base_prefix), *tree.glob("plugins/*/node_modules")):       # what the checkout has and no commit does
        if p.is_relative_to(tree):
            (code / p.relative_to(tree)).mkdir(parents=True, exist_ok=True)
        if p.is_relative_to(tree) or inst.away(p):
            only[p] = p
    if not index:                                           # the live files by name: a lock taken on one there is a lock yerk-index sees
        only |= {p: p for x in ("", *SIDES) if (p := Path(f"{inst.index}{x}")).is_file()}
    at |= {p: ["--ro-bind", str(src), str(p)] for p, src in only.items()}
    for q in (q for p in (Path(sys.executable), tree, *inst.named) for q in workers.links(p)[0]):       # a link on the way the settings name it
        if inst.away(q) and not any(q.is_relative_to(s) for s in only):
            at[q] = ["--symlink", os.readlink(q), str(q)]
    for p in (p for p in (*inst.shut, *inst.files) if p.exists() and not inst.shown(p) and (not inst.away(p) or any(p.is_relative_to(r) for r in reads))):
        at[p] = ["--tmpfs", str(p)] if p.is_dir() else ["--ro-bind", str(top / "empty"), str(p)]        # a secret no layer lies over

    def real(p: Path) -> bool:                              # whether what lies at `p` in there would be what does out here
        by = next((at[q] for q in (p, *p.parents) if q in at), ["--ro-bind", "/", "/"])
        return by[0] == "--ro-bind" and by[1] == by[2]
    over = [(top.parent, ["--tmpfs"]), *((s, ["--ro-bind", str(top / "empty")]) for s in sockets())]
    for p, laid in over:                                    # the layers, its own too, which an erase in there would wait for; a socket that answers
        if real(p):
            at[p] = [*laid, str(p)]
    (top / "empty").touch()
    (stand := top / "stand").mkdir()
    for name in ("systemctl", "systemd-run"):
        (stand / name).write_text(SYSTEMD)
        (stand / name).chmod(0o755)
    (stand / "asked").touch()
    disks = {str(p): p.stat().st_dev for p in (*inst.lows, *inst.hidden)}
    (stand / "sitecustomize.py").write_text(f"from __future__ import annotations\n\n{inspect.getsource(moves)}\n\nmoves({disks!r})\n")
    at[STAND] = ["--bind", str(stand), str(STAND)]
    env = {k: os.environ[k] for k in ("USER", "LOGNAME", "LANG", "TERM", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME") if os.environ.get(k)}
    env |= {"HOME": str(Path.home()), "PATH": f"{STAND}:{sys.prefix}/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "TMPDIR": "/tmp",
            "YERK_PRIVATE": str(inst.private), "YERK_STATE": str(inst.state), "YERK_CLAUDE": "/bin/false", "PYTHONPATH": f"{tree}:{STAND}",
            "PYTHONPYCACHEPREFIX": f"{STAND}/pycache", "PYTHONUNBUFFERED": "1"}
    return ["nice", "-n", "10", "bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv", *(x for k, v in env.items() for x in ("--setenv", k, v)),
            "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", *(x for p in sorted(at, key=lambda p: len(p.parts)) for x in at[p]),
            "--dir", str(Path.home()), "--chdir", str(tree), "--"], [*only, *(p for p, w in at.items() if w[0] == "--symlink")]


# -- what the run did
def changes(up: Path, lows: Sequence[Path]) -> Iterator[tuple[str, str]]:
    """What a run did to the files of one folder, read off its layer `up` over `lows`, the last on top: (made, changed or gone; the path in
    the folder). A file opened to write and left as it was is none of the three."""
    def files(top: Path) -> Iterator[Path]:                 # each at or below `top`, a link as the file it is
        if os.path.lexists(top) and (top.is_symlink() or not top.is_dir()):
            yield top
        for r, ds, fs in os.walk(top) if not top.is_symlink() else ():
            yield from (Path(r, x) for x in (*fs, *(d for d in ds if os.path.islink(os.path.join(r, d)))))
    there, gone = set[Path](), set[Path]()                  # what went by overlayfs's two words: a folder's mark (one made anew), a device 0, 0
    for r, _, _ in os.walk(up):
        with contextlib.suppress(OSError):
            if os.getxattr(r, "user.overlay.opaque") == b"y":
                gone |= {p.relative_to(b) for b in lows for p in files(b / Path(r).relative_to(up))}
    for p in files(up):
        rel, s = p.relative_to(up), p.lstat()
        was = next((b / rel for b in reversed(lows) if os.path.lexists(b / rel)), None)
        if (went := stat.S_ISCHR(s.st_mode) and s.st_rdev == 0) or was and was.is_dir() and not was.is_symlink():
            gone |= {q.relative_to(b) for b in lows for q in files(b / rel)}
            was = None
        there |= set() if went else {rel}
        if was is None:
            yield from () if went else [("made", str(rel))]
        elif not same(p, was):
            yield "changed", str(rel)
    yield from (("gone", str(x)) for x in sorted(gone - there))


def same(a: Path, b: Path) -> bool:
    """Of one kind, mode and content; not so when the live one goes while it is read."""
    with contextlib.suppress(OSError):
        return a.lstat().st_mode == b.lstat().st_mode and (os.readlink(a) == os.readlink(b) if a.is_symlink() else not a.is_file() or filecmp.cmp(a, b, shallow=False))
    return False


def rows(was: Path, now: Path) -> dict[str, tuple[int, int, int]]:
    """Each table a run wrote: its rows made, changed and gone between two copies of one database, a row known by the table's own key."""
    out = dict[str, tuple[int, int, int]]()
    with contextlib.closing(sqlite3.connect(now)) as db:
        db.execute("ATTACH ? AS was", (str(was),))

        def count(sql: str) -> int:
            return int(db.execute(f"SELECT count(*) FROM {sql}").fetchone()[0])
        new, old = ({t: {c[1]: c[5] for c in db.execute(f'PRAGMA {of}.table_info("{t}")')} for t, in db.execute(
            f"SELECT name FROM {of}.sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall()} for of in ("main", "was"))
        for t in sorted({*new, *old}):
            if t in new and t in old:
                on = " AND ".join(f'n."{c}" IS o."{c}"' for c, key in new[t].items() if key) or "n.rowid = o.rowid"
                differ = " OR ".join(f'n."{c}" IS NOT o."{c}"' for c in new[t] if c in old[t]) or "0"
                n = (count(f'main."{t}" n WHERE NOT EXISTS (SELECT 1 FROM was."{t}" o WHERE {on})'), count(f'main."{t}" n JOIN was."{t}" o ON {on} WHERE {differ}'),
                     count(f'was."{t}" o WHERE NOT EXISTS (SELECT 1 FROM main."{t}" n WHERE {on})'))
            else:
                n = (count(f'main."{t}"'), 0, 0) if t in new else (0, 0, count(f'was."{t}"'))
            out |= {t: n} if any(n) else {}
        a, b = (db.execute(f"PRAGMA {of}.user_version").fetchone()[0] for of in ("was", "main"))
        out |= {f"layout {a}, now {b}": (0, 0, 0)} if a != b else {}
    return out


def did(inst: Install, top: Path, shown: Sequence[Path], index: bool) -> tuple[list[str], list[str]]:
    """(the lines on what the run did, every file it made, changed or took away)."""
    from . import words as W

    def told(n: Sequence[int]) -> str:
        return ", ".join(f"{x:,} {w}" for x, w in zip(n, ("made", "changed", "gone")) if x) or "none"

    def short(p: Path) -> str:
        return f"~/{p.relative_to(h)}" if p.is_relative_to(h := Path.home()) else str(p)
    dbs = {Path(f"{p}{x}") for p in (*inst.dbs, inst.index) for x in ("", *SIDES, "-journal")}
    folders = [(low, top / "up" / str(i), [low, top / "held" / str(i)]) for i, low in enumerate(inst.lows)] + [(h, top / "out" / str(i), []) for i, h in enumerate(inst.hidden)]
    found = [(kind, p) for at, up, lows in folders for kind, rel in changes(up, lows) if (p := at / rel) not in dbs and p not in shown]
    tally = Counter((p.parent, kind) for kind, p in found)
    every = {f: [tally[f, k] for k in ("made", "changed", "gone")] for f in sorted({f for f, _ in tally})}
    out = [f"files: {told([sum(n[i] for n in every.values()) for i in range(3)])}", *(f"  {short(f)}: {told(n)}" for f, n in list(every.items())[:SHOWN])]
    out += [f"  and {len(every) - SHOWN} more folders"] if len(every) > SHOWN else []
    for db in inst.dbs:
        name, now = db.relative_to(inst.state.resolve()), inst.place(db, top, "up")
        if not now.is_file():                               # never opened to write, or taken away
            out += [f"{name}: gone"] if os.path.lexists(now) else [f"{name}: only read"] if db.name == "ledger.sqlite" else []
            continue
        for q in (Path(f"{now}{x}") for x in SIDES):
            if q.is_char_device():                          # SQLite took it away as the run closed the database: overlayfs's word again, no file to open
                q.unlink()
        try:
            n = rows(inst.place(db, top, "held"), now)
            out += [f"{name}, rows: {told([sum(x[i] for x in n.values()) for i in range(3)])}", *(f"  {t}{f': {told(x)}' if any(x) else ''}" for t, x in n.items())]
        except sqlite3.Error as e:
            out.append(f"{name}: not to be read after the run ({e})")
    if inst.index.is_file():
        size = W.size(inst.index.stat().st_size)
        out.append(f"memory index: a copy of its own ({size})" if index else f"memory index: read only in there (--index gives a run a copy to write, {size})")
    asked = Counter(" ".join([x for x in line.split() if not x.startswith("-")][:2 if line.startswith("systemctl ") else 1])
                    for line in (top / "stand" / "asked").read_text().splitlines())
    out += [f"systemd: asked {sum(asked.values()):,} times, nothing done: {', '.join(f'{n} {x}' for x, n in asked.most_common(6))}"] if asked else []
    return out, [f"{kind} {short(p)}" for kind, p in found]


# -- the command
def served(private: Path, state: Path) -> tuple[Install, Path]:
    """The install named, else the one the running yerkd serves; and the daemon's own tree."""
    from . import deploy
    from . import words as W
    if private.resolve() == EXAMPLE_PRIVATE.resolve():
        private, state = deploy.daemon_layer(state, None, Path("/proc"), deploy.Systemd) or (private, state)
        if private.resolve() == EXAMPLE_PRIVATE.resolve():
            raise CannotRun(W.NO_LAYER)
    inst = Install(Path(os.path.abspath(private)), Path(os.path.abspath(state)))
    conf = dict(inst.conf.get("deploy") or {})
    at = str(conf.get("tree") or "")
    with contextlib.suppress(OSError, subprocess.SubprocessError):      # no systemd here: this checkout
        unit = "" if at else str(conf.get("unit") or "") or deploy.unit_of(state, Path("/proc"), lambda u: deploy.Systemd(u).show("MainPID"))
        at = deploy.Systemd(unit).show("WorkingDirectory") if unit else at
    return inst, Path(at or REPO).resolve()


def room_for(inst: Install, base: Path, index: bool) -> None:
    """Refused with no bwrap, where the disk has no room for the copies and the run, or a folder of the install holds a mount."""
    from . import words as W
    if not shutil.which("bwrap"):
        raise CannotRun("no bwrap on this machine (bubblewrap 0.11 or newer makes the layer)")

    def size(p: Path) -> int:
        return sum(q.stat().st_size for x in ("", "-wal") if (q := Path(f"{p}{x}")).is_file())
    need = 2 * sum(map(size, inst.dbs)) + (size(inst.index) if index else 0) + 2 * LEFT     # a database is copied once more as it is first written
    if (free := shutil.disk_usage(next(p for p in (base, *base.parents) if p.is_dir())).free) < need:
        raise CannotRun(f"it needs {W.size(need)} free on the disk of {base.parent}, which has {W.size(free)}")
    points = [Path(x.split()[4].encode().decode("unicode_escape")) for x in Path("/proc/self/mountinfo").read_text().splitlines()]
    if inner := next((m for m in points for low in inst.lows if m != low and m.is_relative_to(low)), None):
        raise CannotRun(f"{inner} is a mount inside a folder of the install, and no layer can be laid over one (a worker's own unit has such)")


def go(words: list[str], command: Sequence[str], top: Path, lock: int, say: Callable[[bytes], None]) -> tuple[int, float, bool]:
    """The run: its output handed to `say` as it comes; its exit code, its seconds and whether the disk ended it."""
    began, full = time.monotonic(), False
    p = subprocess.Popen([*words, *command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, pass_fds=(lock,))
    assert p.stdout
    try:
        while True:
            if select.select([p.stdout], [], [], 1.0)[0]:
                if not (got := os.read(p.stdout.fileno(), 1 << 16)):
                    break
                say(got)
            if not full and shutil.disk_usage(top).free < LEFT:
                full = True
                p.kill()
        rc = p.wait()
        return rc if rc >= 0 else 128 - rc, time.monotonic() - began, full
    finally:
        p.kill()                                            # nothing, once it has ended; bwrap takes the rest of the sandbox with it
        p.wait()
        p.stdout.close()


def rehearsed(inst: Install, tree: Path, commit: str, command: Sequence[str], index: bool, reads: Sequence[Path], began: list[Path]) -> int:
    """One run over `inst`, all it says to the terminal and its file; `began` gets the layer's path as the command starts."""
    from . import deploy
    from . import words as W
    state = inst.state.resolve()
    base = next(d for d in state.parents if not inst.shown(d)) / f"{state.name}-{FOLDER}"        # beside the state folder, outside each it lies over
    room_for(inst, base, index)
    hold = deploy.index_held(state) if os.path.exists(f"{inst.index}-wal") else contextlib.nullcontext()       # open nowhere: nothing to hold
    with layer(base) as (top, lock), deploy.copied(tree, commit, top) as code, hold:
        words, shown = wall(inst, top, code, tree, reads, index)
        closed(inst, top)
        if (p := subprocess.run([*words, "true"], capture_output=True, text=True)).returncode:      # the very wall, before a gigabyte is copied
            raise CannotRun(f"bwrap cannot make the layer: {(p.stderr.strip() or 'no reason given').splitlines()[0][:300]}")
        for db in inst.dbs:
            taken(db, inst.place(db, top, "held"))
        if index and inst.index.is_file():
            taken(inst.index, inst.place(inst.index, top, "up"))
        if (link := (state / "memory").resolve() / "index.sqlite").is_symlink():        # a rebuild swaps it for another file, one that moves: the run keeps this one
            (pin := inst.place(link, top, "held")).parent.mkdir(parents=True, exist_ok=True)
            pin.symlink_to(os.readlink(link))
        alike(inst, top)
        (kept := state / FOLDER).mkdir(mode=0o700, exist_ok=True)
        for past in old(state, time.time()):
            past.unlink(missing_ok=True)
        fd, file = tempfile.mkstemp(".txt", f"{time.strftime('%Y%m%d-%H%M%S')}-{commit[:8]}-", kept)      # 0600
        with os.fdopen(fd, "wb") as f:
            def say(out: bytes) -> None:
                f.write(out)
                with contextlib.suppress(BrokenPipeError):  # nobody reads on: the file has it all
                    sys.stdout.buffer.write(out)
                    sys.stdout.buffer.flush()
            say(f"rehearsing {commit[:8]}: {' '.join(command)}\n".encode(errors="surrogateescape"))
            began.append(top)
            rc, took, full = go(words, command, top, lock, say)
            lines, every = did(inst, top, shown, index)
            hid = inst.unseen(shown)
            lines = [f"exit {rc} in {took:.1f} s" + f": ended, with under {W.size(LEFT)} left on the disk" * full, *lines,
                     f"not seen by it: what {sum(map(os.path.lexists, (*inst.files, *inst.shut))):,} files and folders of secrets hold"
                     + f", and {len(hid)} paths the settings name (in the file below; --read PATH shows one)" * bool(hid)]
            say(("\n".join(["", *lines, f"every file: {file}"]) + "\n").encode(errors="surrogateescape"))
            f.write("\n".join(["", *every, *(f"not seen: {x}" for x in hid), ""]).encode(errors="surrogateescape"))
    return rc


# -- what it left to read
def old(state: Path, now: float) -> list[Path]:
    """The files of what runs said (FOLDER) that are past their days: the next rehearsal's start takes them, and the night's sweep."""
    out = list[Path]()
    for p in sorted((state / FOLDER).glob("*.txt")):
        with contextlib.suppress(OSError):                  # gone meanwhile
            if stat.S_ISREG((s := p.lstat()).st_mode) and now - s.st_mtime > KEPT_DAYS * 86400:
                out.append(p)
    return out


def outcome(file: Path, began: float, cap: float) -> dict[str, Any]:
    """How a run in a unit of its own ended, begun at `began` and ended by systemd after `cap` seconds, off `file`, where all it printed went.
    Its exit is systemd's, in the last line (ENDS), written once every process of the unit is gone, so no output passes for one. `how`: "ran"
    (`exit`, `seconds`, the line on `files`, and `note`, why the disk ended it); "cap"; "not run" (NOT_RUN, `why` its own reason); "cut", ended
    with no exit of its command's: a shutdown, a kill, a power cut."""
    try:
        with open(file, "rb") as f:
            f.seek(max(0, (s := os.fstat(f.fileno())).st_size - TAIL))
            lines = f.read().decode(errors="replace").splitlines()
    except OSError:
        return {"how": "cut"}
    if not (end := ENDED.fullmatch(lines[-1]) if lines else None):
        return {"how": "cut"}
    if end[1] == "timeout" and s.st_mtime - began >= cap:   # one that will not stop as the machine goes down is a timeout too, and comes sooner
        return {"how": "cap"}
    if end[2] == "exited" and end[3] == str(NOT_RUN):
        said = next((x for x in reversed(lines) if x.startswith("not rehearsed: ")), f"exit {NOT_RUN}")
        return {"how": "not run", "why": said.removeprefix("not rehearsed: ")}
    ran = [(m, below) for x, below in zip(lines, lines[1:]) if (m := EXIT.fullmatch(x))]       # the run's own is the last
    if not ran or (end[2], end[3]) != ("exited", ran[-1][0][1]):
        return {"how": "cut"}
    m, files = ran[-1]
    return {"how": "ran", "exit": int(m[1]), "seconds": float(m[2]), "files": files, "note": (m[3] or "").removeprefix(": ")}


def main(private: Path, state: Path, ref: str, command: Sequence[str], index: bool = False, read: Sequence[str] = ()) -> int:
    """`yerk rehearse REF [--index] [--read PATH] -- COMMAND...`: the command's own exit code, or NOT_RUN and one line why nothing ran."""
    from . import deploy
    began = list[Path]()
    try:
        with deploy.interruptible():
            inst, tree = served(private, state)
            try:
                commit = deploy.git(tree, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}")
            except subprocess.CalledProcessError:
                raise CannotRun(f"no commit {ref} in {tree}") from None
            rc = rehearsed(inst, tree, commit, command, index, [Path(x).expanduser().resolve(strict=True) for x in read], began)
        print(f"the layer is still at {began[0]}" if began[0].exists() else "the layer is gone")
        return rc
    except KeyboardInterrupt:                              # Ctrl-C, SIGTERM or SIGHUP: the sandbox and the layer are gone by now
        print("stopped", file=sys.stderr)
        return 130
    except (CannotRun, deploy.NoCopy, OSError, ValueError, SystemExit, sqlite3.Error, subprocess.SubprocessError) as e:
        if began:
            raise
        print(f"not rehearsed: {' '.join((str(e) if isinstance(e, (CannotRun, SystemExit, OSError)) else deploy.fault(e)).split())}", file=sys.stderr)
        return NOT_RUN


if __name__ == "__main__":                                 # the layer's waiter: no signal but SIGKILL ends it before its work
    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, signal.SIG_IGN)
    ended(Path(sys.argv[1]))
