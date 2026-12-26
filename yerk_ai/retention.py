"""`yerk retention`: the daily sweep that keeps the state folder from growing forever, run by units/yerk-retention.timer.
Each kind keeps a number of days, [retention] in the private yerkd.toml over DAYS: a room's stream log (logs/<room>.jsonl)
and assembled log (rooms/<room>/assembled.jsonl, after the parts it rolled to, in order) are gzipped whole each day into
<name>.<day of their last write>.jsonl.gz beside them, a day's file kept `logs` or `assembled` days (read() reads them back
in order); a
Yerk room's Claude Code transcripts are kept `transcripts` days after the session's last write, and never one
whose session sessions.json binds, one a room's standing move names (moving: `yerk room freshen ROOM --back` goes
back to the one, the other is the copy the seed's summary names), one written in the last 24 hours, or any of a room with
a turn in flight or waiting; rows of the timing tables (TIMED: no reader looks back past a day) are kept `ledger` days and the WAL
is checkpointed; a job run's folder (jobs/<name>/<stamp>/) is kept `jobs` days after it ended, and while the ledger
marks it undelivered whatever its age (the daemon's restart sweep reads it), but one whose row says the run ended well and said
nothing (jobs.quiet) and which holds at most its two files, both empty (jobs.cleared), goes at any age, deleted where it stands: the run
takes it along as it ends, so these are from before that or were left by one, and they go last, EMPTY_S seconds of them a sweep
at most, so no other work waits for them; the layer a rehearsal left that was killed with its waiter, a whole copy of the ledger
in it (rehearse.layers), goes at any age, deleted where it stands, and one in use never, and so does each file of what a rehearsal
said past its days (rehearse.old); a finished worker's folder and its project
folder are kept `workers` days, its pytest temp trees (a folder named pytest-of-*, anywhere in it) `pytest` days, what its run
built `built` days and, in the machine room, the big folders it left `scratch_workers` days (both below); a room's scratch
(scratch(): its work folder but the person's files and a top folder holding a file named KEEP, and the copies of
the files it sent) is kept `scratch` days, and past `scratch_mb` a room loses its oldest files first, never one
written in the last hour and never while it has a turn in flight; the room finds what went where in its
work/RETENTION.md, and the morning diff names the room and its top folders. What leaves, what is deleted where it
stands in a worker's folder (DELETED, below) aside, moves to <state>/trash/YYYY-MM-DD/ first (a cut log's original, a table's rows as gzipped JSON lines; a room's scratch
under trash/scratch/), and only the trash past `trash` days is deleted, scratch's past `scratch_trash`, so a
wrong rule costs a week (scratch: a day), not data; a room's own trash too, what its deletes became (work/.trash/<day>/,
gates.moved), a day's folder past `trash` days, a real folder only and never while the room has a turn in flight. A
trash's day folder goes whole, a folder in it left read-only given its owner's write back first (opened), and one that
still will not go fails the sweep without keeping the rest of the trash from emptying. Never touched: the memory tree,
the private layer (yerkd.toml and accounts.toml are read), attachments in work/inbox and the KEEP folders (their size
is said), anything a process holds open or runs in (from /proc), anything else outside the state folder. What a
finished worker's run built leaves its folder after `built` days, found in the one walk that finds its pytest trees: a
virtual environment (a folder holding a regular file named pyvenv.cfg, never the worker's own folder) and a folder named
__pycache__, .mypy_cache, .ruff_cache, .pytest_cache or node_modules, each anywhere in the folder, never walked into, a
link never followed or removed. These are rebuildable, so each is deleted whole where it stands (DELETED), never through
the trash, as a room's trash day is: its folder held from the worker's own (nolink), the tree opened, read and removed
through that hold and never by its path, so a link on the way (the worker's folder too) is passed over, nothing removed or
counted; one that will not go stays and fails the sweep after the rest. The same way go, `scratch_workers` days after its
end, the folders a worker of the machine room (rooms.toml `role = "machine"`) left at the top of its own: each real folder of
SMALL of disk or more, whatever its run built in it not counted, with no KEEP at its top and no `.git` anywhere in it (spent).
Only where it ended clean (`done`): one that was cut may hold work no commit has, so it keeps everything its `workers` days.
The floor keeps every script and every judge's test, which a later build reads, at next to no disk; the files at the top (the
brief, the report, the tasks, the stream) are never touched. A worker that stood on the workers' disk ([workers] scratch) has all of
this read off its ground there (workers.ground), its .trash with what its run built, and at `workers` days, its KEEP folders in its
record first, the ground is deleted where it stands, never through the trash, and only then does its record go. And that disk looks
after itself: with under a quarter of it free (EARLY) once those days took theirs, what ended workers left there goes before its
days until ROOM of it is free, what nobody reads again first (early), and yerkd starts this sweep by day for it, ten minutes apart at least,
as a worker starts (Workers.sweep_early). A ground whose record is gone goes at any sweep, a day after its last change (orphans)."""
from __future__ import annotations

import contextlib
import gzip
import json
import fnmatch
import os
import re
import shutil
import stat
import sys
import time
import zlib
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from . import nolink, rehearse, status, words, workers
from .accounts import load_accounts
from .config import load_toml, write_private
from .engine import project_dir
from .gates import BIN
from .hooks import rolled
from .jobs import HELD, cleared, quiet
from .ledger import Ledger
from .workers import settings as worker_settings

DAY = 86400.0
DAYS = {"logs": 14, "assembled": 14, "transcripts": 30, "ledger": 90, "jobs": 14, "workers": 30, "pytest": 1, "built": 1,
        "scratch_workers": 3, "scratch": 2, "trash": 7, "scratch_trash": 1}
BUILT = ("__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache", "node_modules")   # built trees by name; an environment by pyvenv.cfg
DELETED = ("built", "pytest", "scratch_workers", "ground", "rehearsals", "empty_runs")     # deleted where they stand, never through the trash; their bytes the disk freed
EMPTY_S = 300.0                       # seconds a sweep gives the empty runs not past their days, its last work: a first night may find half a million files
SMALL = 1 << 20                       # a folder under this much disk is no scratch_workers: a script, a judge's tests, next to no space
CAP = {"scratch_mb": 500}             # past this a room's scratch loses its oldest files first
TIMED = {"outbound": "sent", "hook_calls": "t", "tool_times": "t", "evidence": "t", "shadow": "t"}
SESSION = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
DATED = re.compile(r"\.(\d{4}-\d{2}-\d{2})\.jsonl\.gz$")
PROC, LAST = Path("/proc"), "retention.json"
KEEP, NOTE = "KEEP", "RETENTION.md"   # in a top folder of work/: the room keeps it; at the top of work/: what the sweep took
SHOWN = 6                             # the rooms' top folders the morning line names, the biggest first, then "and N more"
EARLY, ROOM = 0.25, 0.40              # of the workers' disk: under the one free, what ended workers left there goes before its days (early), until the other is
WID = re.compile(r"[0-9a-f]{6}")      # a worker's id, its ground's name (Workers.start): no other name on that disk is an orphan's


def day(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t))


def keep(conf: dict[str, Any]) -> dict[str, float]:
    """[retention] over DAYS and CAP: a value that is not a positive number is the default."""
    got = dict(conf.get("retention", {}))
    return {k: float(v) if isinstance(v := got.get(k, d), (int, float)) and not isinstance(v, bool) and v > 0 else d
            for k, d in (DAYS | CAP).items()}


def held(proc: Path = PROC) -> set[tuple[int, int]]:
    """(device, inode) of every file a process holds open and every folder one runs in; no /proc, no guess."""
    if not (proc / "self" / "fd").is_dir():
        raise OSError(2, "no /proc here to say which files are open")
    found = set()
    for p in [*proc.glob("[0-9]*/fd/*"), *proc.glob("[0-9]*/cwd")]:
        with contextlib.suppress(OSError):
            found.add(((st := p.stat()).st_dev, st.st_ino))
    return found


def tree(path: Path, at: int | None = None) -> list[os.stat_result]:
    """`path` and everything under it, links never followed. With `at`, `path.name` in the folder open there (a held one):
    each folder read through its own fd (fwalk), never by a path."""
    if at is not None:
        top = os.stat(path.name, dir_fd=at, follow_symlinks=False)
        return [top, *(os.stat(f, dir_fd=fd, follow_symlinks=False) for _, ds, fs, fd in os.fwalk(path.name, dir_fd=at)
                       for f in [*ds, *fs])] if stat.S_ISDIR(top.st_mode) else [top]
    if path.is_symlink() or not path.is_dir():
        return [path.lstat()]
    return [path.lstat(), *(Path(d, f).lstat() for d, ds, fs in os.walk(path) for f in [*ds, *fs])]


def opened(path: Path, at: int | None = None) -> None:
    """`path` and every real folder in it given its owner's read, write and search, each before it is read, so rmtree can
    empty them: a folder left read-only (a module cache, `chmod a-w`) moves into a trash whole. Only the owner's own bits
    change; a link is never followed or changed. With `at`, `path.name` in the folder open there (a room's own trash, held):
    each folder opened at its parent's fd with O_NOFOLLOW and changed through that open, never by its path."""
    if at is not None:
        with contextlib.suppress(OSError):
            fds = [os.open(path.name, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=at)]
            while fds:
                fd = fds.pop()
                try:
                    if stat.S_ISDIR(m := os.fstat(fd).st_mode):
                        if m & stat.S_IRWXU != stat.S_IRWXU:
                            os.chmod(f"/proc/self/fd/{fd}", stat.S_IMODE(m) | stat.S_IRWXU)    # the folder opened, not a name
                        for name in os.listdir(f"/proc/self/fd/{fd}"):
                            with contextlib.suppress(OSError):
                                fds.append(os.open(name, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd))
                except OSError:
                    pass
                finally:
                    os.close(fd)
        return
    todo = [str(path)]
    while todo:
        with contextlib.suppress(OSError):
            if stat.S_ISDIR(m := os.lstat(p := todo.pop()).st_mode):
                if m & stat.S_IRWXU != stat.S_IRWXU:
                    os.chmod(p, stat.S_IMODE(m) | stat.S_IRWXU)
                todo += [e.path for e in os.scandir(p) if e.is_dir(follow_symlinks=False)]


def isdir_at(at: int, name: str) -> bool:
    """Whether `name` in the folder open at `at` is a real folder, never through a link."""
    try:
        return stat.S_ISDIR(os.stat(name, dir_fd=at, follow_symlinks=False).st_mode)
    except OSError:
        return False


def venv(path: str) -> bool:
    """A virtual environment: a folder holding a regular file named pyvenv.cfg, the mark, never the folder's name."""
    with contextlib.suppress(OSError):
        return stat.S_ISREG(os.lstat(os.path.join(path, "pyvenv.cfg")).st_mode)
    return False


def rebuilt(folder: Path, due: set[str], trash: bool = False) -> Iterator[tuple[str, Path]]:
    """(kind, path) of each tree in a finished worker's folder that goes by days of its own, the kinds `due`: its pytest trees and
    what its run built, found in one walk for both; none is walked into, and a link is never one. `trash`: the folder is a ground,
    whose own .trash (what its deletes became) is one built tree, whole."""
    for at, ds, fs in os.walk(folder):
        if trash and "built" in due and at == str(folder) and BIN in ds and not os.path.islink(own := os.path.join(at, BIN)):
            ds.remove(BIN)
            yield "built", Path(own)
        if "built" in due and at != str(folder) and "pyvenv.cfg" in fs and venv(at):
            ds.clear()                                            # an environment, its own caches with it
            yield "built", Path(at)
        for name in [x for x in ds if x.startswith("pytest-of-") or "built" in due and x in BUILT]:
            ds.remove(name)                                       # deleted whole, never walked into; a link stays
            if (kind := "pytest" if name.startswith("pytest-of-") else "built") in due and not os.path.islink(tmp := os.path.join(at, name)):
                yield kind, Path(tmp)


def spent(sub: Path, trees: list[tuple[str, Path]]) -> bool:
    """Is this entry of a finished worker's folder its scratch: a real folder of SMALL of disk or more (`trees`, which go by their own
    days, not counted), with nothing named KEEP at its top and no `.git`, a file or a folder, anywhere in it (a worktree or a
    repository). One that cannot be read whole is not: what it holds is not known."""
    if sub.is_symlink() or not sub.is_dir() or sub.name == ".git" or os.path.lexists(sub / KEEP):
        return False

    def unread(e: OSError) -> None:
        raise e
    aside, disk = tuple(f"{p}{os.sep}" for _, p in trees), dict[tuple[int, int], int]()
    try:
        for at, ds, fs in os.walk(sub, onerror=unread):
            if ".git" in ds or ".git" in fs:
                return False
            if not f"{at}{os.sep}".startswith(aside):
                disk.update({(s.st_dev, s.st_ino): s.st_blocks * 512 for f in fs for s in [os.lstat(os.path.join(at, f))]})
    except OSError:
        return False
    return sum(disk.values()) >= SMALL


def size(found: list[os.stat_result]) -> int:
    return sum(s.st_size for s in found if stat.S_ISREG(s.st_mode))


def freed(found: list[os.stat_result]) -> int:
    """The disk a delete of `found` gives back: each regular file's blocks once, and only when every link to it is in `found`
    (a sparse file's holes and a file linked from elsewhere give back nothing); size() is the bytes a move carries."""
    links = Counter((s.st_dev, s.st_ino) for s in found if stat.S_ISREG(s.st_mode))
    return sum(s.st_blocks * 512 for s in {(s.st_dev, s.st_ino): s for s in found if stat.S_ISREG(s.st_mode)}.values()
               if links[s.st_dev, s.st_ino] >= s.st_nlink)


def kept(room: Path) -> list[Path]:
    """The top entries of work/ the sweep never takes and says the size of: inbox/ (the person's files) and each real
    folder holding a regular file named KEEP (the room's own work; the file's words are for a person, never read)."""
    return [p for p in (room / "work").glob("*") if p.name == "inbox" or not p.name.startswith(".") and not p.is_symlink()
            and p.is_dir() and os.path.isfile(p / KEEP) and not os.path.islink(p / KEEP)]


def scratch(room: Path) -> list[tuple[Path, os.stat_result]]:
    """A room's scratch, oldest first: every file under work/ but kept() (inbox/ and the KEEP folders), its RETENTION.md
    and the dot entries at its top (Claude Code's own and its sandbox's), and under outbox/ (a copy of each file the
    room sent, read only to send it again at the start after a crash). A link is a file of its own, never followed."""
    spared = kept(room)
    tops = [p for p in (room / "work").glob("*") if p not in spared and p.name != NOTE and not p.name.startswith(".")] + [room / "outbox"]
    found = [Path(d, f) for t in tops if t.is_dir() and not t.is_symlink() for d, _, fs in os.walk(t) for f in fs]
    return sorted(((p, p.lstat()) for p in found + [t for t in tops if t.is_symlink() or t.is_file()]), key=lambda x: x[1].st_mtime)


def orphans(disk: Path, root: Path, rows: list[dict[str, Any]], now: float) -> list[Path]:
    """The grounds on the workers' disk whose record is gone, which no sweep of a record would ever reach: each real folder at its top
    named as a worker's id is (WID), with no record under `root` or where its ledger row says, and its own last change (ctime, so one
    just put there counts from then) over a day ago. Never one the ledger has running, and no other name there: that is somebody else's."""
    known, found = {str(w["id"]): w for w in rows}, list[Path]()
    for p in sorted(disk.iterdir()) if disk.is_dir() else []:
        w = known.get(p.name) or {"finished": now, "staging": None}
        if not WID.fullmatch(p.name) or not w["finished"] or any(os.path.lexists(x) for x in (root / p.name, w["staging"]) if x):
            continue
        with contextlib.suppress(OSError):                        # one taken away between the two
            if stat.S_ISDIR((s := p.lstat()).st_mode) and s.st_ctime < now - DAY:
                found.append(p)
    return found


def moving(state: Path, rooms: list[Path], now: float) -> set[str]:
    """The sessions a room's standing move names (context.moved: no `back`, younger than its days): the one it was moved from, and
    in a record from before 2026-12-26 the copy whose summary it was seeded with. A [retention] transcripts under those days would sweep them."""
    from .context import moved
    return {str(m[k]) for r in rooms if (m := moved(state, r.name, now)).get("stands") for k in ("from", "copy") if m.get(k)}


def in_flight(state: Path, ledger: Ledger, rooms: list[str]) -> set[str]:
    """Rooms with a turn running or waiting: yerkd's /status (every room when it runs and does not answer), and the
    ledger's open rows."""
    live = status.ask(state) if status.alive(state) else {"rooms": []}
    busy = {str(r["room"]) for r in live["rooms"] if r.get("busy") or r.get("waiting")} if live else set(rooms)
    return busy | {str(r["room"]) for r in ledger.inbound_open()}


def run(private: Path, state: Path, dry: bool = False, now: float | None = None, proc: Path = PROC) -> dict[str, Any]:
    """One sweep: {"at", "dry", "kinds": {kind: [items, bytes]}, "scratch": {room: {top: [files, bytes]}}, "kept": bytes,
    "error", "why"}; with `dry` nothing moves, and with [workers] scratch a "disk" says how full that one is and whether the early order
    would run (None: not mounted), never what it would take, which hangs on what each delete gives back. A kind's bytes are what moved
    to the trash; DELETED's, trash's and scratch_trash's, the disk their delete gave back (freed). A top is a top entry of work/ the room's scratch left, or ../outbox (the sent copies)."""
    now = time.time() if now is None else now
    out: dict[str, Any] = {"at": now, "dry": dry, "kinds": {}, "scratch": {}, "kept": 0}
    trash, busy, stuck = state / "trash" / day(now), set[tuple[int, int]](), list[OSError]()   # stuck: said after the rest went
    disk: Path | None = None                              # [workers] scratch, and in bytes what went there (on a dry run, would)
    given = [0]
    rooms = sorted(p for p in (state / "rooms").glob("*") if p.is_dir())

    def tally(kind: str, n: int, nbytes: int) -> None:
        row = out["kinds"].setdefault(kind, [0, 0])
        row[0], row[1] = row[0] + n, row[1] + nbytes

    def free(found: list[os.stat_result]) -> bool:
        return not any((s.st_dev, s.st_ino) in busy for s in found)

    def move(kind: str, path: Path, rel: str, home: Path | None = None) -> Path | None:
        """`path` into today's trash as `rel` (the original itself when `dry`); None when a process holds any of it. `home`,
        the room's own folder `path` is below: path's folder held from there first (nolink) and `path` renamed through it, so
        a folder on the way swapped for a link after the walk moves nothing of elsewhere (a link met: None, left)."""
        try:
            at = nolink.Folder(home, *path.parent.relative_to(home).parts, make=False) if home else None
        except nolink.Linked:
            return None
        with contextlib.nullcontext() if at is None else at:
            if not free(found := tree(path)):
                return None
            tally(kind, 1, size(found))
            if dry:
                return path
            (dest := (trash.parent / "scratch" / trash.name if kind == "scratch" else trash) / rel).parent.mkdir(parents=True, exist_ok=True)
            dest = dest.with_name(f"{dest.name}.{time.time_ns()}") if os.path.lexists(dest) else dest
            if at is None:
                return Path(shutil.move(path, dest))
            os.rename(path.name, dest, src_dir_fd=at.fd)      # the trash is the state's own: no shell of a room writes there
            return dest

    def delete(kind: str, path: Path, home: Path) -> bool:
        """A DELETED kind's tree gone where it stands, as a room's trash day goes: its folder held from `home` (the worker's own,
        itself opened from the workers' root) one part at a time (nolink), the tree opened, read and removed whole through that
        hold and never by its path (rmtree removes no link as a tree). A link on the way, the worker's folder too, is passed
        over: nothing removed or counted there. One a process holds stays, one that will not go stays and is said after the
        rest (stuck). True when it went, or on a dry run would."""
        try:
            with nolink.Folder(home.parent, home.name, *path.parent.relative_to(home).parts, make=False) as at:
                if not dry:
                    opened(path, at.fd)
                if free(found := tree(path, at.fd)):
                    if not dry:
                        try:
                            shutil.rmtree(path.name, dir_fd=at.fd)
                        except OSError as e:              # named in full, as by its path (rmtree names it from the hold)
                            e.filename = os.path.join(path.parent, e.filename) if isinstance(e.filename, str) else e.filename
                            raise
                    tally(kind, 1, back := freed(found))  # counted once gone
                    given[0] += back * (disk is not None and path.is_relative_to(disk))
                    return True
        except nolink.Linked:
            pass                                          # a link on the way: passed over, nothing counted
        except OSError as e:
            stuck.append(e)
        return False

    def kept_first(folder: Path, at: Path) -> bool:
        """The KEEP folders of the ground `at` in its worker's record `folder`, before anything of that ground goes: False where one will
        not be copied, and then nothing of it does."""
        try:
            if at.name != folder.name:                    # the daemon names each by its worker's id: anything else is no worker's
                raise OSError(f"the ground of worker {folder.name} is not a folder of its own: {at}")
            if not dry:
                opened(at)                                # a folder in it left shut may hold a KEEP too, and it goes now
                workers.keep_out(folder)
        except (OSError, RecursionError) as e:
            stuck.append(e if isinstance(e, OSError) else OSError(str(e)))
            return False
        return True

    def left(folder: Path, at: Path) -> bool:
        """Is nothing of the worker whose record is `folder` left at its ground `at`, so its record may go? One that is there is deleted
        where it stands, never moved (from another disk that is a copy onto this one), its KEEP folders in the record first; where
        one of those will not be copied, or a process holds any of it, both stay. One that is not there is gone, unless its disk is
        only not mounted now, the setting naming it still: then the record waits for it."""
        if not os.path.lexists(at):
            return at.parent != disk or workers.mount(at) is not None
        return kept_first(folder, at) and delete("ground", at, at.parent)

    def early(rows: list[dict[str, Any]], scratch: Path, root: Path) -> None:
        """The workers' disk still under EARLY free once the days above took theirs: what ended workers left there goes before its
        days, until ROOM of it is free, each kind in turn from the worker that ended first to the last: the .trash and the pytest and
        built trees of every ground; the big folders (spent) of those that ended clean, of any room; their whole grounds; and
        the grounds of those that were cut, which may hold work no commit has. So the small folders, a script, a judge's tests, are in what
        goes last. A worker not finished loses nothing, nor does a ground whose KEEP folders are not in its record (kept_first)."""
        ended = [(folder, at, w["exit"] == "done") for w in sorted((w for w in rows if w["finished"]), key=lambda w: float(w["finished"]))
                 if (folder := Path(str(w["staging"] or ""))).is_absolute() and folder.parent.resolve() == root
                 and (at := workers.ground(folder)) != folder and at.parent == scratch and at.is_dir() and not at.is_symlink()]

        def order() -> Iterator[tuple[str, Path, Path, Path]]:         # each found as its turn comes, so none is read for nothing
            for folder, at, _ in ended:
                yield from [(kind, p, folder, at) for kind, p in rebuilt(at, {"pytest", "built"}, True)]
            for folder, at, clean in ended:
                if clean and not os.path.lexists(at / ".git"):         # the folder a repository: its folders are its files
                    with contextlib.suppress(OSError):
                        yield from [("scratch_workers", p, folder, at) for p in sorted(at.iterdir()) if spent(p, [])]
            for whole in (True, False):
                yield from (("ground", at, folder, at) for folder, at, clean in ended if clean is whole)
        ready = dict[Path, bool]()
        for kind, p, folder, at in order():
            if not workers.low(workers.space(scratch), ROOM):
                return
            if at not in ready:
                ready[at] = kept_first(folder, at)
            if ready[at] and os.path.lexists(p):
                delete(kind, p, at.parent if p == at else at)
    try:
        conf = load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {}
        days, ledger, busy = keep(conf), Ledger(state / "ledger.sqlite"), held(proc)
        flight = in_flight(state, ledger, [r.name for r in rooms])
        if not dry:                                       # the trash holds transcripts and ledger rows: the owner's alone
            (state / "trash").mkdir(mode=0o700, exist_ok=True)
            (state / "trash").chmod(0o700)
        logs = [("logs", p, p.name.removesuffix(".jsonl")) for p in sorted((state / "logs").glob("*.jsonl"))]
        for kind, path, room in logs + [("assembled", p, r.name) for r in rooms for p in [*rolled(r / "assembled.jsonl"), r / "assembled.jsonl"]]:
            if room in flight or not path.is_file() or not (st := path.stat()).st_size:
                continue
            if not (moved := move(kind, path, str(path.relative_to(state)))):
                continue
            dest = path.with_name(f"{path.name.partition('.jsonl')[0]}.{day(st.st_mtime)}.jsonl.gz")   # a part's too: assembled.<day>
            if not dry:                                                       # the original went first: the copy is cut from it
                os.close(os.open(dest, os.O_WRONLY | os.O_CREAT, st.st_mode & 0o777))   # its source's mode, never wider
                with open(moved, "rb") as f, gzip.open(dest, "ab") as g:      # a second cut the same day adds a member
                    shutil.copyfileobj(f, g)
        for kind, pattern in (("logs", "logs/*.jsonl.gz"), ("assembled", "rooms/*/assembled.*.jsonl.gz")):
            for p in sorted(state.glob(pattern)):
                if (m := DATED.search(p.name)) and m[1] < day(now - days[kind] * DAY):
                    move(kind, p, str(p.relative_to(state)))
        table = state / "sessions.json"                   # unreadable: the sweep fails, it never guesses that none is bound
        bound = {str(r.get("session_id")) for r in json.loads(table.read_text()).values()} if table.exists() else set()
        bound |= moving(state, rooms, now)
        accounts = load_accounts(private / "accounts.toml") if (private / "accounts.toml").is_file() else []
        projects = sorted({(a.config_dir / "projects").resolve() for a in accounts})    # accounts that share one, once
        for folder in (r for r in rooms if r.name not in flight):
            for d in (p / project_dir((folder / "work").resolve()) for p in projects):
                sessions: dict[str, list[Path]] = {}
                for p in [*d.glob("*"), *(d / "rotated").glob("*")]:
                    if (m := SESSION.match(p.name)):
                        sessions.setdefault(m[0], []).append(p)
                for sid, paths in sessions.items():                           # 24 hours is the floor under any setting
                    if sid not in bound and max(s.st_mtime for p in paths for s in tree(p)) < now - max(days["transcripts"], 1) * DAY:
                        for p in paths:
                            move("transcripts", p, f"projects/{d.name}/{p.relative_to(d)}")
        ws = worker_settings(state, dict(conf.get("workers", {})))
        root, disk, rows = ws.root.resolve(), ws.scratch, ledger.workers(limit=10**6)
        machine = set[str]()                              # the machine room's name; a rooms.toml gone or not read names none, so no
        with contextlib.suppress(OSError, ValueError, KeyError, AttributeError):    # worker's scratch goes and the rest of the sweep does
            machine = {str(n) for n, c in load_toml(private / "rooms.toml")["rooms"].items() if c.get("role") == "machine"}
        for w in rows:
            folder = Path(str(w["staging"] or ""))
            at = workers.ground(folder)                   # where it stood: its record, or a folder on the workers' disk
            if (w["finished"] and w["finished"] < now - days["workers"] * DAY and folder.is_absolute() and folder.is_dir()
                    and folder.parent.resolve() == root):
                gone = [p / project_dir(x.resolve()) for x in dict.fromkeys((folder, at)) for p in projects]  # its own Claude Code project folder goes with it
                if (at == folder or left(folder, at)) and move("workers", folder, f"workers/{folder.name}"):
                    for d in filter(Path.is_dir, gone):
                        move("workers", d, f"projects/{d.name}")
            due = {k for k in ("pytest", "built", "scratch_workers") if w["finished"]
                   and now - days["workers"] * DAY <= w["finished"] < now - days[k] * DAY}
            if w["exit"] != "done" or w["room"] not in machine:           # one that was cut keeps all: it may hold work no commit has
                due.discard("scratch_workers")
            if due and folder.is_absolute() and folder.is_dir() and not folder.is_symlink() and folder.parent.resolve() == root:
                trees, gone = list(rebuilt(at, due, at != folder)), list[Path]()    # its scratch first, each with the trees in it, counted once
                if "scratch_workers" in due and not os.path.lexists(at / ".git"):    # the folder a repository: its folders are its files
                    with contextlib.suppress(OSError):                    # one that will not be listed keeps all, and the sweep goes on
                        gone = [p for p in sorted(at.iterdir()) if spent(p, trees) and delete("scratch_workers", p, at)]
                for kind, p in trees:                                     # the rest of the folder waits its days
                    if not any(p.is_relative_to(g) for g in gone):
                        delete(kind, p, at)
        if disk is not None:
            try:
                for p in orphans(disk, root, rows, now) if workers.space(disk) else []:       # while it is mounted alone
                    delete("ground", p, disk)
                if dry:                                                   # what main says of it: its bytes, used and all, and whether
                    v = workers.space(disk)                               # the early order would run once what is counted above went
                    out["disk"] = v and [(v.f_blocks - v.f_bfree) * v.f_frsize, v.f_blocks * v.f_frsize,
                                         v.f_bavail * v.f_frsize + given[0] < EARLY * v.f_blocks * v.f_frsize]
                elif workers.low(workers.space(disk), EARLY):
                    early(rows, disk, root)
            except OSError as e:                                          # that disk will not be read: the rest of the sweep goes on
                stuck.append(e)
        runs, fired, before = (state / "jobs").resolve(), ledger.job_runs(limit=10**6), now - days["jobs"] * DAY

        def stood(at: str) -> Path | None:               # a run's folder where it stands, two under the jobs folder
            folder = Path(at)
            return folder if folder.is_absolute() and folder.is_dir() and folder.resolve().parent.parent == runs else None
        loud = {j["folder"] for j in fired if not quiet(j)}      # two runs in one second share a folder, and two in the hour the clocks go back
        empties = {str(j["folder"]): float(j["ended"]) for j in reversed(fired) if quiet(j) and j["folder"] not in loud}     # the oldest first

        def still(found: list[os.stat_result]) -> bool:  # held by no process, and no run has begun in it since this sweep did
            return free(found) and all(s.st_mtime < now for s in found if stat.S_ISREG(s.st_mode))

        def drop(folder: Path) -> bool:                  # an empty run's folder gone where it stands (jobs.cleared), or gone already
            try:
                if (back := cleared(folder, dry, still)) is None:
                    return False
                tally("empty_runs", 1, back)
            except FileNotFoundError:                    # its runner took it meanwhile
                pass
            except OSError as e:
                stuck.append(e)
            return True
        for j in fired:                                  # ended and delivered past its days; one marked undelivered stays, and a watch's
            if (j["ended"] and j["ended"] < before and j["delivery"] and not str(j["delivery"]).startswith("undelivered")
                    and j["delivery"] != HELD and (ran := stood(str(j["folder"] or "")))        # finding held (its output is what its room is told)
                    and not (str(j["folder"]) in empties and drop(ran))):
                move("jobs", ran, f"jobs/{ran.parent.name}/{ran.name}")
        empties = {spot: ended for spot, ended in empties.items() if ended >= before}        # deleted last, below
        del fired                                        # hundreds of thousands of rows, not kept while the rest goes
        for r in (r for r in rooms if r.name not in flight):              # scratch: past its days, then the oldest past the cap
            listed, emptied, work, took = scratch(r), set[Path](), r / "work", list[str]()
            total = size([s for _, s in listed])
            for p, s in listed:                                          # one written in the last hour stays, whatever the cap
                if s.st_mtime <= now - DAY / 24 and (s.st_mtime < now - days["scratch"] * DAY or total > days["scratch_mb"] * 1e6) \
                        and (moved := move("scratch", p, str(p.relative_to(state)), r)):
                    total -= size([s])
                    emptied.update(q for q in p.parents if q.is_relative_to(work) and len(q.relative_to(work).parts) > 1)
                    top = p.relative_to(work).parts[0] if p.is_relative_to(work) else "../outbox"
                    row = out["scratch"].setdefault(r.name, {}).setdefault(top, [0, 0])
                    row[0], row[1] = row[0] + 1, row[1] + size([s])
                    took.append(f"- {os.path.relpath(p, work)} -> {moved.relative_to(state)}")   # as the room sees it from work/
            for d in sorted(emptied, key=lambda q: -len(q.parts)) if not dry else []:   # the deepest first; a top folder stays
                with contextlib.suppress(OSError), nolink.Folder(r, *d.parent.relative_to(r).parts, make=False) as parent:
                    if free([d.lstat()]):
                        os.rmdir(d.name, dir_fd=parent.fd)               # empty, or it stays; through its parent held
            if took and not dry:                                         # the room's own note of what went, rewritten whole
                note(work, took, now, days["scratch_trash"])
        for name, col in TIMED.items():
            if (rows := ledger.older(name, col, cut := now - days["ledger"] * DAY)):
                lines = [json.dumps(r) + "\n" for r in rows]
                tally("ledger", len(rows), sum(map(len, lines)))
                if not dry:                               # a copy of the rows waits in the trash a week
                    (trash / "ledger").mkdir(parents=True, exist_ok=True)
                    with gzip.open(trash / "ledger" / f"{name}.jsonl.gz", "at") as z:
                        z.writelines(lines)
                    ledger.expire(name, col, cut)
        if not dry:
            ledger.checkpoint()
        out["kept"] = sum(size(tree(p)) for r in rooms for p in kept(r))
        trashes: list[nolink.Folder] = []                 # a room's own trash (what its deletes became), held from its folder
        for r in (r for r in rooms if r.name not in flight):
            with contextlib.suppress(OSError):            # none there, or a link on the way: never followed
                trashes.append(nolink.Folder(r, "work", BIN, make=False))
        bins = {b.real / x: b for b in trashes for x in os.listdir(b.fd) if fnmatch.fnmatch(x, "????-??-??") and isdir_at(b.fd, x)}
        try:
            for d in sorted([*(state / "trash").glob("????-??-??"), *(state / "trash" / "scratch").glob("????-??-??"), *bins]):
                if d.name >= day(now - days[(k := "scratch_trash" if d.parent.name == "scratch" else "trash")] * DAY):
                    continue
                bin_fd = bins[d].fd if d in bins else None    # a room's: opened and removed through its trash held, never by path
                try:                                      # one day's folder that will not go keeps no other from going
                    if not dry:
                        opened(d, bin_fd)
                    if free(found := tree(d)):
                        if not dry:
                            shutil.rmtree(d) if bin_fd is None else shutil.rmtree(d.name, dir_fd=bin_fd)
                        tally(k, 1, freed(found))         # counted once gone
                except OSError as e:
                    stuck.append(e)
        finally:
            for b in trashes:
                b.close()
        for dead in (*(p for p, used in rehearse.layers(state).items() if not used), *rehearse.old(state, now)):
            try:
                if not dry:
                    opened(dead)
                if free(found := tree(dead)):
                    if not dry:
                        shutil.rmtree(dead) if stat.S_ISDIR(found[0].st_mode) else dead.unlink()
                    tally("rehearsals", 1, freed(found))
            except FileNotFoundError:                    # a rehearsal's start takes it too
                pass
            except OSError as e:
                stuck.append(e)
        end = time.monotonic() + EMPTY_S                  # last, so nothing waits for it: the empty runs not past their days
        for spot in empties:
            if time.monotonic() >= end:
                break                                     # the rest at the next sweep
            if ran := stood(spot):
                drop(ran)
        if stuck:                                         # said as the first, after the rest went
            raise stuck[0]
    except Exception as e:      # any failure is said, kept for the morning diff, exits 1; what moved before it stays counted
        out["error"], out["why"] = f"{type(e).__name__}: {e}", words.no_paths(getattr(e, "strerror", None) or type(e).__name__)
    return out


def read(path: Path, since: float) -> Iterator[str]:
    """A room's assembled log from `since` on, oldest first, as the sweep and the rolls left it: its day archives from since's
    day on (each holds what was cut on that day, in order), the parts it rolled to, then the live file. A row from before
    `since` is the caller's to skip; a file that cannot be read is skipped."""
    days = sorted(p for p in path.parent.glob(f"{path.stem}.*.jsonl.gz") if (m := DATED.search(p.name)) and m[1] >= day(since))
    for p in [*days, *rolled(path), path]:
        with contextlib.suppress(OSError, EOFError, zlib.error), gzip.open(p, "rt", errors="replace") if p.suffix == ".gz" \
                else open(p, errors="replace") as f:
            yield from f


def note(work: Path, took: list[str], now: float, days: float) -> None:
    """A swept room's work/RETENTION.md, rewritten whole: when, each path it lost and where that waits, by path, how long
    the trash keeps it, and KEEP. One that cannot be written is skipped: the morning line still names the room."""
    at, kept_for = time.strftime("%a %Y-%m-%d %H:%M", time.localtime(now)), f"{days:g} day" + "s" * (days != 1)
    with contextlib.suppress(OSError):
        write_private(work / NOTE, words.SWEPT_NOTE.format(at=at, moved="\n".join(sorted(took)), days=kept_for) + words.NEVER_SWEPT + "\n")


def main(private: Path, state: Path, dry: bool = False, now: float | None = None, proc: Path = PROC) -> int:
    """A line per kind that moved, every kind on a dry run and, with [workers] scratch, one on the workers' disk; the run kept in
    <state>/retention.json (never a dry one)."""
    r = run(private, state, dry, now, proc)
    for kind in dict.fromkeys([*DAYS, *r["kinds"]]) if dry else r["kinds"]:     # a dry run names every kind, zeros too, and a ground when there is one
        n, nbytes = r["kinds"].get(kind, (0, 0))
        verb = ("would be " if dry else "") + ("deleted" if kind.endswith("trash") or kind in DELETED else "moved to the trash")
        print(f"{kind}: {n} {verb}, {words.size(nbytes)}")
    if dry or r["kinds"]:
        print(f"inbox and KEEP folders: {words.size(r['kept'])}, kept")
    if "disk" in r:                                                  # a dry run's, with [workers] scratch
        used, of, low = r["disk"] or (0, 0, False)
        print("workers' disk: " + (f"{words.size(used)} of {words.size(of)} used, " + (
            f"under {EARLY:.0%} free: what ended workers left there would go before its days, until {ROOM:.0%} is free" if low else
            f"{EARLY:.0%} or more free: nothing there would go before its days") if of else "not mounted: nothing there would go"))
    if r.get("error"):
        print(f"retention failed: {r['error']}", file=sys.stderr)
    if not dry:
        write_private(state / LAST, json.dumps(r))
    return 1 if r.get("error") else 0


def line(state: Path, now: float) -> tuple[str, str] | None:
    """The morning diff's (finding key, line) for a sweep inside the last day: its failure, else what left by kind (DELETED's said deleted), then
    the rooms its scratch left with their top folders and files, each the biggest first, SHOWN top folders and the count
    of the rest (a sweep kept before that says its kinds alone); None when it moved nothing."""
    try:
        r = json.loads((state / LAST).read_text())
    except (OSError, ValueError):
        return None
    if now - float(r["at"]) > DAY or not (r.get("error") or r["kinds"]):
        return None
    if r.get("error"):
        return "retention failed", words.line(f"{words.NOT_DONE} {words.SWEEP_FAILED.format(why=r['why'])}")
    kinds = sorted(r["kinds"].items(), key=lambda kv: -kv[1][1])
    said = words.SWEPT.format(kinds=", ".join(f"{k} {words.size(b)}" + " deleted" * (k in DELETED) for k, (_, b) in kinds))
    tops = [(room, top, n) for room, t in sorted(r.get("scratch", {}).items(), key=lambda kv: (-sum(b for _, b in kv[1].values()), kv[0]))
            for top, (n, _) in sorted(t.items(), key=lambda kv: (-kv[1][1], kv[0]))]
    rooms: dict[str, list[str]] = {}
    for i, (room, top, n) in enumerate(tops[:SHOWN]):                # the first says what its number counts
        rooms.setdefault(room, []).append(f"{top} ({n}" + (f" file{'s' * (n != 1)})" if not i else ")"))
    said += words.SWEPT_FROM.format(rooms="; ".join(f"{k} {', '.join(v)}" for k, v in rooms.items())) if rooms else ""
    said += words.SWEPT_MORE.format(n=len(tops) - SHOWN) if len(tops) > SHOWN else ""
    return "", words.line(f"{words.PLAIN} {said}", (1 + SHOWN) * words.PHONE if rooms else words.PHONE)   # a phone line, and one per folder named


def here(private: Path) -> str:
    """`yerk explain retention`'s line for this install."""
    conf = load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {}
    k = keep(conf)
    return ("Here: " + ", ".join(f"{n} {k[n]:g} days" for n in DAYS) + f", a room's scratch at most {k['scratch_mb']:g} MB"
            " ([retention] in yerkd.toml)")
