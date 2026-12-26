"""`yerk room erase ROOM`: the person in one sealed room taken out of everything Yerk keeps of them, the room left standing as a new
one (its block in rooms.toml, its layer, its channel, the web sender its override names), so the next person can have it. A command
a script runs with no model, the last step of a "delete my account" button, that goes by the exit code: 0 hands the room on.

EXIT 0 AND "ERASED" ARE READ OFF WHAT STANDS AT THE END, never off the absence of an error: every kind (KINDS) read back empty, and
under a running yerkd the room in its table, as a Room made after the last file went. The first line says which of five it is, each
in words of its own (words.ERASE_*): erased and served; erased, not served yet; something left; refused for now; never erased. With
no --go it is a dry run: a line a kind with how many it found, never a word, a name or a path of the person's, nothing written.

Which rooms: those [erase] rooms in yerkd.toml names (allowed; no default), and of those only a sealed room with people that
rooms.toml holds (refusal), never an owner's, whatever is typed; `--go ROOM`, the name a second time, does it. yerkd asks the same
on its side, off the files as they are then.

The hold (hold, Yerkd.erase_hold). Refused while a turn runs or waits there or a worker runs for it. The room leaves every table
of yerkd, and what yerkd keeps of it in memory goes with it; its process ends on a thread, never the loop's; the answer is a token
and a time. A job's run that began before is waited for, and so is a rehearsal, which holds a copy of the ledger (going). What the
install's own script jobs fire after it is not the person's: neither erased nor counted, by its row and by its folder (its, strays).
Each kind is erased by what is there now, so a run that died half way is run again and takes the rest; what only a file that goes can
tell is noted first (listed), and the note goes last.

The serve (served, Yerkd.erase_serve). Once all read back empty, the hold the token names is ended by a start's own steps. yerkd
started again in between made the Room of files half erased: the command goes round again (ROUNDS). A serve that fails keeps the
hold, and the next run tries it again.

The kinds, in the order they go: the notes and agent jobs booked for the room, their text the person's; its session's row; the
copies the doctor made of its files and its lines in the day logs' copies; the reports that name its files; what rehearsals left
(rehearse.py), each layer for the ledger in it and each kept file that names the room; everything in <state>/rooms/ROOM but the
`sites` of its override.json; the files a moved chat brought; its stream logs; its transcripts in every
account, with what Claude Code keeps of each session beside them; the folders of the workers and job runs started for it with all
each names (places); what the nightly sweep moved of its own into the trash; its page's key and kept words; its saved logins; what
it filed as needs; its rows in every table of the ledger that has a room, turns and spend included, and of each copy of the ledger
Yerk made (books), but a worker's or a job run's while anything it names still stands (held): that row alone says where the folder
is; its lines in the day logs, each with the attachment lines under it; the recall index's entries made from all of those; and
every message in its channel and every thread under it, by Discord's REST.

Never touched, and the last lines say so (rest): what other rooms wrote about the person; the install's script jobs; the backups,
with the night the last one from before now ages out; a layer a restore moved into the trash. Not said there: <state>/heard keeps a
hash of who the room answered and no word of anyone's; and an account taken out of accounts.toml, which nothing names any more, is
looked in only where the others' transcripts lie in its folder. Both SQLite files are written with secure_delete, so what a row held is
zeroed where it stood; a file written by a Yerk from before that may still have an old copy of a row in its unused space, which
no program reads: `yerk-index --rebuild` writes the index anew, and a VACUUM with yerkd stopped the ledger."""
from __future__ import annotations

import asyncio
import contextlib
import fcntl
import fnmatch
import gzip
import json
import logging
import os
import re
import shutil
import sqlite3
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from . import backup, context, deploy, doctor, jobs, logins, memindex, memory, needs, pipeline, rehearse, retention, status, words, workers
from .accounts import load_accounts
from .config import change_override, flag, load_toml, room_id, rooms, trusted, write_private, writes_own
from .engine import SessionTable, project_dir
from .ledger import LINKED, OPEN

log = logging.getLogger("yerk.erase")

HEAD = re.compile(r"^(?:… )?- \d\d:\d\d:\d\d(?:[+-]\d\d:\d\d)? (\S+?)(?:#(\S+))? ")    # a day-log line's start; a cut one's first piece in the index
YOUNG = 14 * 86400 - 3600                         # seconds: Discord deletes many messages in one call only under 14 days old
HOLD_S = 300.0                                    # the wait for yerkd's hold and its serve: a room's process may take 15 s to close
WAIT = 60.0                                       # seconds: for a job's run still going at the hold, and for a yerkd that is starting again to answer
PART = 500                                        # rows of the ledger deleted in one go: yerkd's own writes wait for each no longer than that
ROUNDS = 3                                        # the most times it goes round when yerkd started again while the files went
LATER = re.compile(r"\.\d{15,}$")                 # what a second file of one name gets, in the trash (retention.run) and in a doctor's copies (doctor.keep)
RUN = re.compile(r"\d{8}-\d{6}")                  # a job run's folder in <state>/jobs/NAME (jobs.run)
SID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")     # a Claude Code session's id, which names its transcript
SIDE = ("file-history", "session-env", "tasks", "todos", "debug")     # what Claude Code keeps of one session beside projects/, by that id


def allowed(private: Path) -> list[str]:
    """[erase] rooms in yerkd.toml as the file is now: the names or patterns (fnmatch, matched whole) of the rooms this command may
    erase. No default: none where it is not set, and none where it is no list of names (a bare string would be read letter by letter)."""
    try:
        got = dict((load_toml(f) if (f := private / "yerkd.toml").is_file() else {}).get("erase") or {}).get("rooms")
    except (SystemExit, OSError, ValueError, TypeError):
        return []
    return [str(x) for x in got] if isinstance(got, list) and all(isinstance(x, str) and x for x in got) else []


def refusal(private: Path, room: str) -> str:
    """Why `room` is never erased, "" for a room that may be: named by [erase] rooms (allowed), and, whatever that list says, in
    rooms.toml as a sealed room with people."""
    if not (names := allowed(private)):
        return words.ERASE_NO_SETTING.format(room=words.line(room, 40))
    if not any(fnmatch.fnmatchcase(room, x) for x in names) or Path(room).name != room:
        return words.ERASE_NOT_LISTED.format(room=words.line(room, 40))
    try:
        conf = rooms(private).get(room)
    except (SystemExit, OSError, ValueError):
        conf = None
    if conf is None:
        return words.ERASE_NO_ROOM.format(room=room)
    if str(conf.get("privacy", "owner")) == "owner" or not flag(conf.get("sealed")):
        return words.ERASE_NOT_SEALED.format(room=room)
    return ""


class Case:
    """One room's erase: where each kind of what Yerk keeps of it is, and the hold this run was given."""

    def __init__(self, private: Path, state: Path, room: str, conf: dict[str, Any]) -> None:
        self.private, self.state, self.room, self.conf = private, state, room, conf
        self.rid, self.rdir, self.db = room_id(room, conf), state / "rooms" / room, state / "ledger.sqlite"
        self.m = memory.settings(private, state, keep=False)
        accounts = load_accounts(private / "accounts.toml") if (private / "accounts.toml").is_file() else []
        self.projects = sorted({(a.config_dir / "projects").resolve() for a in accounts})     # accounts that share one, once
        # each account's folder, and the one its transcripts really lie in: accounts that share theirs by a link often share those of one
        # taken out of accounts.toml since, whose folder still holds what Claude Code kept of the sessions it ran (beside)
        self.homes = sorted({a.config_dir.resolve() for a in accounts} | {p.parent for p in self.projects})
        self.work = (self.rdir / "work").resolve()
        self.project = project_dir(self.work)
        own = dict((load_toml(f) if (f := private / "yerkd.toml").is_file() else {}).get("workers") or {})
        self.roots = {(state / "workers").resolve(), Path(str(own.get("root", state / "workers"))).expanduser().resolve()}     # workers.settings' root
        self.runs = (state / "jobs").resolve()
        self.log = re.compile(re.escape(room) + r"\.(?:jsonl(?:\.\d+)?|\d{4}-\d{2}-\d{2}\.jsonl\.gz)(?:\.\d+)?")
        self.at, self.token = time.time(), ""      # the hold: when it was given, and yerkd's word for it (Yerkd.room_erase)
        self.back = False                          # this pass is the read-back
        self.dated: list[Path] | None = None       # the trash as this pass listed it (days, binned)
        self.bins: dict[str, dict[str, list[Path]]] = {}

    def new(self, back: bool = False) -> None:
        """A pass begins (found): what the last one listed of the trash is listed again."""
        self.back, self.dated, self.bins = back, None, {}

    def mine(self, line: str) -> bool:
        """A day-log line this room filed: its name as the label, or its id; one a power cut zeroed in part, as the doctor reads it (doctor.mend)."""
        said = (line, line.rsplit("\0", 1)[1], line.replace("\0", "")) if "\0" in line else (line,)
        return any((m := HEAD.match(x)) and (m.group(1) == self.room or self.rid in (m.group(2), m.group(1))) for x in said)


def count(path: Path) -> int:
    """The files under `path`, itself one when it is no folder; a link is counted and never followed; 0 when nothing is there."""
    if path.is_symlink() or path.is_file():
        return 1
    return sum(len(fs) + sum(os.path.islink(os.path.join(top, d)) for d in ds) for top, ds, fs in os.walk(path)) if path.is_dir() else 0


def there(path: Path) -> bool:
    """Is anything at `path`, a link too. Only its absence says no: any other error is raised, never read as gone."""
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    return True


def stands(path: Path) -> int:
    """What is left at `path`: its files (count), and one for whatever stands there with none that can be counted."""
    return count(path) or int(there(path))


def gone(path: Path) -> None:
    """`path` deleted where it stands, never through a trash: a link unlinked, a folder emptied, its owner's write given back first."""
    if path.is_symlink() or not path.is_dir():
        path.unlink(missing_ok=True)
        return
    retention.opened(path)
    with contextlib.suppress(FileNotFoundError):      # gone meanwhile: a run may take its folder with it (jobs.cleared)
        shutil.rmtree(path)


@contextlib.contextmanager
def ledger(c: Case, at: Path | None = None, look: bool = False) -> Iterator[sqlite3.Connection | None]:
    """The ledger's file, or a copy of it (`at`: books), opened for this run alone (None: an install with none yet). `look`: a
    copy only read, no byte of it or beside it written."""
    if not (p := at or c.db).is_file():
        yield None
        return
    db = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro&immutable=1" if look else p, timeout=30.0, isolation_level=None, uri=look)
    try:
        yield db
    finally:
        db.close()


def asked(c: Case, table: str, sql: str, *args: Any) -> list[tuple[Any, ...]]:
    """One read of the ledger; [] where the file or its `table` is not there. Any other error is raised: a read that failed is
    no empty list."""
    with ledger(c) as db:
        if db is None or db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is None:
            return []
        return list(db.execute(sql, args))


def its(c: Case, table: str) -> tuple[str, tuple[Any, ...]]:
    """Which rows of `table` are the room's, as a WHERE and its values: each that names it, but a script job's run that began after
    the hold. That job is the install's own and goes on firing while the room is held (jobs.run writes its row and its folder
    itself), so what it leaves then is not the person's."""
    if table == "job_runs":
        return "room = ? AND NOT (coalesce(kind, '') = 'script' AND coalesce(fired, 0) > ?)", (c.room, c.at)
    return "room = ?", (c.room,)


def stash(c: Case) -> Path:
    return c.m.index_db.with_name(f"erase-{c.room}.json")


def noted(c: Case) -> dict[str, list[str]]:
    """What a run put on file before it changed any (listed), {} for none: so one that died half way is run again with it."""
    try:
        got = json.loads(stash(c).read_text())
    except (OSError, ValueError):
        return {}
    got = got if isinstance(got, dict) else {"index": got}
    return {str(k): [str(x) for x in v] for k, v in got.items() if isinstance(v, list)}


def note(c: Case, had: dict[str, list[str]]) -> None:
    stash(c).parent.mkdir(parents=True, exist_ok=True)
    write_private(stash(c), json.dumps(had))


def listed(c: Case) -> None:
    """What only the files that go can tell, put on file before one changes: the hashes of the index's entries, the ids of its
    sessions, the names of the notes booked for it, what else a rehearsal's file may know it by (names) and where the doctor's copies
    of its uploads are. Each is looked for until it is gone, by this run or the next, and the list goes last. One that cannot be read
    is logged, and its own kind says so. The index deletes for real from here (secure): the index program running beside this may read
    a changed day log first."""
    def entries() -> list[str]:
        if not memindex.live(c.m.index_db).is_file():
            return []
        conn = memindex.connect(c.m.index_db, readonly=True)
        try:
            return doomed(c, conn)
        finally:
            conn.close()
    had = noted(c)
    reads: dict[str, Callable[[], list[str]]] = {
        "sessions": lambda: sorted(sessions(c)), "jobs": lambda: [n for n, kind in booked(c).items() if kind != "script"],
        "copies": lambda: [str(p) for p in uploaded(c)], "names": lambda: names(c), "index": entries}
    for k, read in reads.items():
        try:
            had[k] = list(dict.fromkeys([*had.get(k, ()), *read()]))
        except (Exception, SystemExit) as e:
            log.warning("erase %s: its %s could not be noted before the files went (%s)", c.room, k, type(e).__name__)
    if any(had.values()):
        note(c, had)
    if had.get("index"):
        with contextlib.suppress(sqlite3.Error), contextlib.closing(memindex.connect(c.m.index_db, readonly=False)) as conn:
            conn.execute("PRAGMA busy_timeout = 30000")
            secure(conn, True)                    # asked again as the entries go (index)


def booked(c: Case) -> dict[str, str]:
    """The jobs booked for the room in jobs.toml, name to kind, read off the file itself: one Yerk refuses (a wrong schedule, a
    time that has passed) holds its words too."""
    table = (load_toml(f) if (f := c.private / jobs.FILE).is_file() else {}).get("jobs") or {}
    return {str(n): str(j.get("kind", "")) for n, j in dict(table).items() if isinstance(j, dict) and str(j.get("room", "")) == c.room}


def notes(c: Case, go: bool) -> int:
    """The notes and agent jobs booked for the room (any that is no script job), each ended by the code `yerk schedule remove`
    runs: its line in jobs.toml, its taking and its timer, then its last run waited for and its folder in <state>/jobs, in the trash
    too. Its text is told to the room's session, so the next person's would be told the last one's. The folder goes first, while
    its line still says whose it is; a name a run noted (listed) counts while its timer or its folder stands."""
    table, units = booked(c), jobs.Systemd()
    every = dict((load_toml(f) if (f := c.private / jobs.FILE).is_file() else {}).get("jobs") or {})
    names = dict.fromkeys([*(n for n, kind in table.items() if kind != "script"), *(n for n in noted(c).get("jobs", ()) if n not in every)])

    def spots(name: str) -> list[Path]:
        return [c.state / "jobs" / name, *binned(c, f"jobs/{name}")]
    left = [n for n in names if n in table or any(units.read(f"{jobs.UNIT}{n}.{x}") is not None for x in ("timer", "service")) or any(map(there, spots(n)))]
    for name in left if go else []:
        for p in spots(name):
            gone(p)
        out = {"ok": True}
        if name in table or units.read(f"{jobs.UNIT}{name}.service") is not None or units.read(f"{jobs.UNIT}{name}.timer") is not None:
            out = jobs.schedule_remove(c.private / jobs.FILE, units, jobs.env_for(c.private, c.state), name)
        end = time.monotonic() + WAIT
        while units.running(f"{jobs.UNIT}{name}.service"):
            if time.monotonic() > end:
                raise TimeoutError("a run of a note still goes")
            time.sleep(0.1)
        gone(c.state / "jobs" / name)                 # what that run wrote meanwhile
        with ledger(c) as db:                         # one its timer had begun once its line was gone: a row of no room, with its name
            if db is not None:
                db.execute("PRAGMA secure_delete = ON")
                db.execute("DELETE FROM job_runs WHERE job = ? AND coalesce(room, '') = ''", (name,))
        if not out.get("ok"):
            raise OSError("a note's timer could not be ended")
    return len(left)


def session(c: Case, go: bool) -> int:
    """The room's row in sessions.json; a file that does not read is an error, never one with no row."""
    try:
        had = c.room in dict(json.loads((c.state / "sessions.json").read_text()))
    except FileNotFoundError:
        had = False
    if had and go:
        SessionTable(c.state / "sessions.json").drop(c.room)
    return int(had)


def folder(c: Case, go: bool) -> int:
    """Every file in the room's folder; override.json keeps its `sites`, the web sender the room answers, and nothing else."""
    if c.rdir.is_symlink():                       # never followed: it reads back as one left
        return 1
    n = 0
    for e in sorted(os.scandir(c.rdir), key=lambda e: e.name) if c.rdir.is_dir() else []:
        p = Path(e.path)
        if e.name == "override.json" and e.is_file(follow_symlinks=False):
            try:
                had = dict(json.loads(p.read_text()))
            except (OSError, ValueError, TypeError):
                had = {"unread": True}
            kept = {"sites": had["sites"]} if had.get("sites") else {}
            if had != kept:
                n += 1
                if go and kept:
                    change_override(c.state, c.room, lambda over: [over.pop(k) for k in set(over) - {"sites"}])
                elif go:
                    p.unlink()
            continue
        n += count(p)
        if go:
            gone(p)
    return n


def moved(c: Case, go: bool) -> int:
    """The files a moved chat brought into the room's layer; the folder stays, since the room's block may name it."""
    n, d = 0, context.attachments_dir(c.private, c.room, c.conf)
    for e in sorted(os.scandir(d), key=lambda e: e.name) if d.is_dir() and not d.is_symlink() else []:
        n += count(p := Path(e.path))
        if go:
            gone(p)
    return n


def logs(c: Case, go: bool) -> int:
    n = 0
    for p in sorted((c.state / "logs").glob(f"{c.room}.*")):
        if c.log.fullmatch(p.name):
            n += count(p)
            if go:
                gone(p)
    return n


def sessions(c: Case) -> set[str]:
    """The ids of the Claude Code sessions of the room and of its workers: those a run noted (listed), those sessions.json and
    the ledger's rows name, and those its transcripts are named by, in each account and in the trash."""
    out = set(noted(c).get("sessions", ()))
    with contextlib.suppress(OSError, ValueError, AttributeError):
        out.add(str(dict(json.loads((c.state / "sessions.json").read_text())).get(c.room, {}).get("session_id")))
    with ledger(c) as db:
        for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall() if db is not None else []:
            if db is not None and {"room", "session_id"} <= {str(r[1]) for r in db.execute(f'PRAGMA table_info("{t}")')}:
                out |= {str(s) for (s,) in db.execute(f'SELECT DISTINCT session_id FROM "{t}" WHERE room = ?', (c.room,))}
    for d in (*(p / c.project for p in c.projects), *binned(c, f"projects/{c.project}")):
        out |= {n[:36] for n in (os.listdir(d) if d.is_dir() else [])}
    return {s for s in out if SID.fullmatch(s)}


def beside(c: Case, ids: set[str]) -> list[Path]:
    """What Claude Code keeps of those sessions beside its transcripts, in each account's folder and where they are shared in that
    one too (Case.homes): its copies of every file a session changed (file-history) and the rest of SIDE, named by the session's id, and the record of a process that is over whose
    folder was the room's (sessions/PID.json, with the session's name)."""
    out = dict[Path, None]()
    for home in c.homes:
        for d in {(home / k).resolve() for k in SIDE}:
            out |= {d / n: None for n in (sorted(os.listdir(d)) if d.is_dir() else []) if (m := SID.match(n)) and m[0] in ids}
        for p in sorted((home / "sessions").resolve().glob("*.json")):
            with contextlib.suppress(OSError, ValueError, AttributeError):
                if str(json.loads(p.read_text()).get("cwd")) == str(c.work):
                    out[p] = None
    return list(out)


def transcripts(c: Case, go: bool) -> int:
    """The room's transcripts in every account, whole folders, and what Claude Code keeps of each session beside them (beside),
    which goes first: a transcript's name says which that is."""
    n = 0
    for p in beside(c, sessions(c)):
        n += stands(p)
        if go:
            gone(p)
    for d in (p / c.project for p in c.projects):
        n += count(d)
        if go:
            gone(d)
    return n


def ran(c: Case) -> list[tuple[str, int, Path]]:
    """Each row of the room that names a folder, as (table, rowid, folder): a worker's record (`staging`, else its report's folder, as
    workers.started_for reads a row) and a job run's `folder`. Read with no error passed over: a read that failed is no empty list."""
    with ledger(c) as db:
        have = {str(t) for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")} if db is not None else set[str]()
        w = db.execute("SELECT rowid, staging, report FROM workers WHERE room = ?", (c.room,)).fetchall() if db is not None and "workers" in have else []
        where, of = its(c, "job_runs")
        j = db.execute(f"SELECT rowid, folder FROM job_runs WHERE {where}", of).fetchall() if db is not None and "job_runs" in have else []
    return [*(("workers", int(i), c.state / str(s or Path(str(r)).parent)) for i, s, r in w if s or r),
            *(("job_runs", int(i), c.state / str(f)) for i, f in j if f)]


def days(c: Case) -> list[Path]:
    """Each day of the trash, then each of its scratch, as this pass found them."""
    if c.dated is None:
        top = c.state / "trash"
        c.dated = [*sorted(top.glob("????-??-??")), *sorted((top / "scratch").glob("????-??-??"))]
    return c.dated


def binned(c: Case, rel: str) -> list[Path]:
    """`rel` in each day of the trash, as retention.run names what it moves there (move), a day's second one too (NAME.<ns>).
    Each folder there is listed once a pass, and every name asked for is looked up in that, however many rows ask."""
    at, name = str(Path(rel).parent), Path(rel).name
    if (have := c.bins.get(at)) is None:
        have = c.bins[at] = {}
        for d in (day / at for day in days(c)):
            for n in (sorted(os.listdir(d)) if d.is_dir() and not d.is_symlink() else []):
                for k in {n, LATER.sub("", n)}:
                    have.setdefault(k, []).append(d / n)
    return have.get(name, [])


def places(c: Case, table: str, f: Path) -> list[tuple[Path, bool]]:
    """Everything one such row names, in the order it goes, each with whether this command may delete it: a worker's ground on the
    workers' disk (workers.ground, read from its record and from a record the sweep moved into the trash; deleted as a real folder
    of the record's name, else counted and left), the transcripts of where it stood in each account and in the trash, the sweep's
    copies of the folder, and the folder itself last, since its worker.json is what names the ground: a run that died anywhere before
    it still finds the rest. Only a record in the workers' root ([workers] root, <state>/workers) and a run's folder two under
    <state>/jobs, as the sweep takes them (retention.run); a folder anywhere else, or a link, is counted and never deleted."""
    real = f.resolve()
    if f.is_symlink() or not (real.parent in c.roots if table == "workers" else real.parent.parent == c.runs):
        return [(f, False)]
    old = binned(c, f"workers/{f.name}" if table == "workers" else f"jobs/{f.parent.name}/{f.name}")
    grounds = list(dict.fromkeys(g for r in (f, *old) if r.is_dir() and not r.is_symlink() and (g := workers.ground(r)) != r))
    stood = [real, *(g.resolve() for g in grounds if not g.is_symlink())]
    return [*((g, g.name == f.name and g.is_dir() and not g.is_symlink()) for g in grounds),
            *((p / project_dir(x), True) for x in stood for p in c.projects),
            *((p, True) for x in stood for p in binned(c, f"projects/{project_dir(x)}")), *((p, True) for p in old), (f, True)]


def strays(c: Case) -> Iterator[Path]:
    """The folders of the runs of a script job booked for the room that no row names: the sweep keeps an undelivered run's folder
    past its row's days. None of a run that began after the hold (its), and none a row of any room names."""
    for name in (n for n, kind in booked(c).items() if kind == "script"):
        known = {Path(str(f)).name for (f,) in asked(c, "job_runs", "SELECT folder FROM job_runs WHERE job = ?", name)}
        for d in (c.state / "jobs" / name, *binned(c, f"jobs/{name}")):
            for p in sorted(d.iterdir()) if d.is_dir() and not d.is_symlink() else []:
                run = LATER.sub("", p.name)
                with contextlib.suppress(FileNotFoundError):          # a job that fires on: one gone with its run as it is looked at
                    if RUN.fullmatch(run) and run not in known and p.is_dir() and not p.is_symlink() and p.stat().st_mtime <= c.at:
                        yield p


def started(c: Case, go: bool) -> int:
    """The runs of the room's booked jobs and workers that anything stands of, each once however many files it left: by the folders
    they were given (ran, places), then the runs no row names (strays); with `go` each deleted in its order. A place that is there
    and not this command's to delete ends that row's deletes: its folder stays to name it."""
    n = 0
    for table, _, f in ran(c):
        had = stuck = False
        for p, ours in places(c, table, f):
            here = there(p)
            had, stuck = had or here, stuck or here and not ours
            if go and not stuck:
                gone(p)
        n += had
    for p in strays(c):
        n += 1
        if go:
            gone(p)
    return n


def held(c: Case) -> dict[str, list[int]]:
    """The rowids of the workers' and job runs' rows that still name something on disk (places), or whose places could not be
    read: the ledger keeps each until it is gone, since nothing else says where it is."""
    out: dict[str, list[int]] = {}
    for table, i, f in ran(c):
        try:
            left = any(there(p) for p, _ in places(c, table, f))
        except OSError:
            left = True
        if left:
            out.setdefault(table, []).append(i)
    return out


def rows_out(z: Path, room: str, go: bool) -> int:
    """The room's rows among a trashed table's lines; with `go` the file written again without them, or deleted when none stay."""
    def its(ln: str) -> bool:
        with contextlib.suppress(ValueError, AttributeError):
            return bool(json.loads(ln).get("room") == room)
        return False
    with gzip.open(z, "rt") as f:
        lines = f.readlines()
    keep = [ln for ln in lines if not its(ln)]
    if go and len(keep) < len(lines):
        if keep:
            with gzip.open(tmp := z.with_name(f".{z.name}.erase"), "wt") as f:
                f.writelines(keep)
            os.chmod(tmp, 0o600)
            os.replace(tmp, z)
        else:
            z.unlink()
    return len(lines) - len(keep)


def trash(c: Case, go: bool) -> int:
    """What the nightly sweep moved of the room's own into <state>/trash (retention.run's names), and its rows in a trashed table.
    A worker's and a job run's copies there go with their folder (places)."""
    n = 0
    for p in [*binned(c, f"rooms/{c.room}"), *binned(c, f"projects/{c.project}"),
              *(p for day in days(c) for p in sorted((day / "logs").glob(f"{c.room}.*")) if c.log.fullmatch(p.name))]:
        n += count(p)
        if go:
            gone(p)
    return n + sum(rows_out(z, c.room, go) for day in days(c) for z in sorted((day / "ledger").glob("*.jsonl.gz")))


def asides(c: Case) -> list[Path]:
    """The folders the doctor copies a day log, or a file with a secret in it, into before it changes it (doctor.repair,
    doctor.scrub): a day's each, in backups/ beside the private folder's files, or the state folder's for the example layer."""
    return [d for top in (c.private / "backups", c.state / "backups") for kind in ("doctor", "scrub")
            for d in sorted(top.glob(f"{kind}-????-??-??")) if d.is_dir() and not d.is_symlink()]


def inbox(folder: Path) -> dict[str, list[Path]]:
    """Each file in a room folder's inbox, by the name a doctor's copy of it gets (doctor.keep): its folder's name, then its own."""
    out = dict[str, list[Path]]()
    for top, _, files in os.walk(folder / "work" / "inbox") if not folder.is_symlink() else []:
        for f in files:
            out.setdefault(f"{Path(top).name}.{f}", []).append(Path(top) / f)
    return out


def alike(copy: Path, file: Path) -> bool:
    """Whether `copy` is `file` before the doctor's scrub: line by line the same, but where the scrub left its mark."""
    a, b = copy.read_bytes().split(b"\n"), file.read_bytes().split(b"\n")
    return len(a) == len(b) and all(x == y or doctor.MARK.encode() in y for x, y in zip(a, b))


def uploaded(c: Case) -> list[Path]:
    """The doctor's copies of files of the room's inbox. Such a copy's name says its folder there, the id of the message that
    brought it, and not the room: it is the room's by that id in the ledger, else by the file itself, there or in the trash (alike),
    or by its name alone where no other room's inbox has one named so. Those a run noted (listed) are looked for by their place,
    since the rows and the inbox go before the next run asks."""
    have = dict[str, list[Path]]()
    for folder in (c.rdir, *binned(c, f"rooms/{c.room}")):
        for k, v in inbox(folder).items():
            have.setdefault(k, []).extend(v)
    out = {Path(p): None for p in noted(c).get("copies", ()) if there(Path(p))}
    ids = {str(i) for (i,) in asked(c, "inbound", "SELECT message_id FROM inbound WHERE room = ?", c.room)}
    out |= {p: None for d in asides(c) for p in sorted(d.iterdir()) if (i := p.name.partition(".")[0]).isdigit() and i in ids}
    if (found := [(p, k) for d in asides(c) for p in sorted(d.iterdir()) if (k := LATER.sub("", p.name)) in have]):
        others = {k for r in sorted((c.state / "rooms").iterdir()) if r.name != c.room for k in inbox(r)}
        out |= {p: None for p, k in found if k not in others or any(alike(p, q) for q in have[k])}
    return list(out)


def mended(c: Case, go: bool) -> int:
    """The copies the doctor made before it changed a file: whole, the room's assembled log or a transcript of its in the trash
    (doctor.mend: the folder's name, then the file's), a file a moved chat brought and one of its inbox (uploaded); and the room's
    lines in each copy of a day log, as they go from the day log itself (without)."""
    whole = re.compile(rf"(?:{re.escape(c.room)}\.assembled\.jsonl|{re.escape(c.project)}\..+)")
    brought = f"{context.attachments_dir(c.private, c.room, c.conf).name}."
    mine = [p for d in (day / "doctor" for day in days(c)) if d.is_dir() for p in sorted(d.iterdir()) if whole.fullmatch(LATER.sub("", p.name))]
    mine += [p for d in asides(c) for p in sorted(d.iterdir()) if p.name.startswith(brought)]
    n = 0
    for p in dict.fromkeys([*mine, *uploaded(c)]):
        n += count(p)
        if go:
            gone(p)
    for p in (p for d in asides(c) for p in sorted(d.iterdir())):
        if p.name.startswith(f"{c.m.daily.name}.") and p.is_file() and memory.is_daylog(LATER.sub("", p.name.removeprefix(f"{c.m.daily.name}."))):
            n += cut(c, p, go)
    return n


def told(c: Case, go: bool) -> int:
    """What Yerk's own reports say of the room's files by their path (doctor.label), since a file's name is the person's: in
    doctor.json and in the morning's (<state>/morning)."""
    at, n = f"rooms/{c.room}/", 0

    def says(x: Any) -> bool:
        return isinstance(x, str) and at in x or isinstance(x, dict) and any(isinstance(v, str) and at in v for v in x.values())

    def left(x: Any) -> Any:
        nonlocal n
        if isinstance(x, dict):
            return {k: left(v) for k, v in x.items()}
        if isinstance(x, list):
            n += sum(map(says, x))
            return [left(v) for v in x if not says(v)]
        return x
    for p in (c.state / doctor.LAST, *sorted((c.state / "morning").glob("*"))):
        if at.encode() not in (was := p.read_bytes() if p.is_file() else b""):
            continue
        before = n
        if p.suffix == ".json":
            new = json.dumps(left(json.loads(was))).encode()
        else:
            lines = was.decode("utf-8", "surrogateescape").split("\n")
            new = "\n".join(keep := [ln for ln in lines if at not in ln]).encode("utf-8", "surrogateescape")
            n += len(lines) - len(keep)
        if at.encode() in new:                     # said where no line of a list is: never read as gone
            n += 1
        if go and n > before:
            write_private(p, new)
    return n


def names(c: Case) -> list[str]:
    """What ties a path to the room where its name does not, told by rows and lines that go, so noted first (listed): its workers' ids, each
    with the "/" before it, and the names of the notes and agent jobs booked for it, now or by its rows."""
    rows = [*asked(c, "workers", "SELECT '/' || id FROM workers WHERE room = ?", c.room),
            *asked(c, "job_runs", "SELECT DISTINCT job FROM job_runs WHERE room = ? AND coalesce(kind, '') != 'script'", c.room)]
    return list(dict.fromkeys([*noted(c).get("names", ()), *(str(n) for n, in rows if n), *(n for n, kind in booked(c).items() if kind != "script")]))


def rehearsed(c: Case, go: bool) -> int:
    """What rehearsals left (rehearse.py): each layer, which holds a whole copy of the ledger, one in use counted and left to its run; and
    each kept file, a run's own words and every path it touched, that names the room: by its name where that is no part of a longer room's,
    its id, the folder of its transcripts or of a moved chat's files, or what `names` tells."""
    n, mine = 0, [c.room, c.rid, c.project, f"/{context.attachments_dir(c.private, c.room, c.conf).name}", *names(c)]
    for top, used in rehearse.layers(c.state).items():
        n += 1
        if go and not used:
            gone(top)
    longer = sorted((r for r in rooms(c.private) if c.room in r and r != c.room), key=len, reverse=True)
    says = re.compile("(?<![A-Za-z0-9])(?:" + "".join(f"{re.escape(r)}|" for r in longer)              # those first: found, and none of it
                      + "(" + "|".join(f"(?<=/){re.escape(x[1:])}" if x[0] == "/" else re.escape(x) for x in mine) + "))(?![A-Za-z0-9])")
    for p in sorted(p for p in at.iterdir() if p.suffix == ".txt") if there(at := c.state / rehearse.FOLDER) else []:
        with contextlib.suppress(FileNotFoundError), open(p, errors="replace") as f:      # one past its week goes as a rehearsal starts
            if any(any(x in ln for x in mine) and any(m[1] for m in says.finditer(ln)) for ln in f):
                n += 1
                if go:
                    gone(p)
    return n


def page(c: Case, go: bool) -> int:
    """The key of the room's live page, so an address the last person held opens nothing of the next one's, and the words of its
    messages kept until their turn ended (channels/page.py, said_file)."""
    n, at, said = 0, c.state / "secrets" / "pages", re.compile(rf"page-{re.escape(c.room)}-\d+\.said")
    for p in sorted(at.iterdir()) if at.is_dir() else []:
        if p.name == f"{c.room}.secret" or said.fullmatch(p.name):
            n += count(p)
            if go:
                gone(p)
    return n


def filed(c: Case, go: bool) -> int:
    """The room's own filings in the needs it asked for (needs.file): what was asked, tried and needed, out of needs.json and of
    the day's page, under the writers' lock. The need stays, numbered, with nothing of the room's in it, so no room is told of it
    once it is live; one no other room asked for and no builder has begun is turned down (needs.DOWN), so none is built from it. Any need
    whose rehearsal's command named the room (Pipeline.rehearse) keeps nothing of that run: one still in it goes back to its checks."""
    name = re.compile(rf"(?<![\w-]){re.escape(c.room)}(?![\w-])")

    def named(r: dict[str, Any]) -> bool:
        return bool(name.search(json.dumps([r.get("rehearsal"), (r.get("deeper") or {}).get("run")], ensure_ascii=False)))

    def of(rows: list[dict[str, Any]]) -> int:
        return sum(isinstance(a, dict) and a.get("room") == c.room for r in rows for a in r.get("asks") or []) + sum(map(named, rows))
    if not (n := of(needs.load(c.state))) or not go:
        return n
    with memory.daily_lock(c.m.daily):
        rows, touched = needs.load(c.state), set[str]()
        for r in rows:
            if named(r):
                wait = {k: v for k, v in (r.get("deeper") or {}).items() if k != "run"}
                r.update(rehearsal={}, deeper=wait, owed=[], why=pipeline.deeper_why(wait) if wait else words.ERASE_NEED,
                         state="pr" if r.get("state") == "rehearsing" else r.get("state", "filed"))
                touched.add(str(r["day"]))
            went = [a for a in r.get("asks") or [] if a.get("room") == c.room]
            if not went:
                continue
            touched.add(str(r["day"]))
            rest = [a for a in r["asks"] if a.get("room") != c.room]
            if r.get("ability") in {a.get("needed") for a in went}:
                r["ability"] = rest[0]["needed"] if rest else words.ERASE_NEED
            r["asks"] = rest or [{k: "" if isinstance(v, str) else v for k, v in went[0].items()} | {"at": went[0].get("at")}]
            if not rest and str(r.get("state", "filed")) not in (*needs.ROAD, *needs.CLOSED):
                r.update(state=needs.DOWN, why="", worker="")
        write_private(c.state / needs.STORE, json.dumps(rows, indent=1, ensure_ascii=False))
        for day in sorted(touched):
            needs.page(c.m, rows, day)
    return n


def saved(c: Case, go: bool) -> int:
    """The room's saved logins, its browser's copy of them with them. An empty file is none: serving the room makes one for its browser
    to read (logins.ready), so a room just erased has it. It goes with the rest and is not counted."""
    n = count(d := logins.own(c.private, c.room))
    for e in os.scandir(d) if d.is_dir() and not d.is_symlink() else ():
        n -= e.is_file(follow_symlinks=False) and not e.stat(follow_symlinks=False).st_size
    if go:
        gone(d)
    return n


def books(c: Case) -> list[Path]:
    """The ledger, then each whole copy of it Yerk made: the one a deploy that changed its layout kept (deploy.keep), and each a
    rollback moved into the trash (deploy.set_aside)."""
    copies = [c.state / deploy.KEPT / "before.sqlite", *(d / "ledger.sqlite" for day in days(c) for d in sorted(day.glob("deploy-ledger-*")))]
    return [c.db, *(p for p in copies if p.is_file() and not p.is_symlink())]


def folded(db: sqlite3.Connection) -> None:
    """The write-ahead log folded into its file, so no deleted row waits in either. It is asked for a moment at a time, since a
    writer waits while it is (yerkd's own among them); a reader that holds it WAIT seconds is an error: what was deleted then
    still stands in the file."""
    db.execute("PRAGMA busy_timeout = 250")
    end = time.monotonic() + WAIT
    while db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
        if time.monotonic() > end:
            raise sqlite3.OperationalError("the log is held open")
        time.sleep(0.25)
    db.execute("PRAGMA busy_timeout = 30000")


def rows(c: Case, go: bool) -> int:
    """The room's rows (its) in every table that has a room, of the ledger and of each copy of it (books); with `go` each deleted
    with its message links, the freed pages zeroed (secure_delete) and the write-ahead log folded in, which the read-back asks
    again. A row that still names something on disk (held) stays with its links and is counted as left by the read-back."""
    n = 0
    for at in books(c):
        with ledger(c, at, look=at != c.db and not (go or c.back)) as db:
            if db is None:
                continue
            tables = {str(t): its(c, str(t)) for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
                      if any(r[1] == "room" for r in db.execute(f'PRAGMA table_info("{t}")'))}
            had = sum(int(db.execute(f'SELECT count(*) FROM "{t}" WHERE {where}', of).fetchone()[0]) for t, (where, of) in tables.items())
            n += had
            if go and had:
                keep = held(c) if at == c.db else {}
                db.execute("PRAGMA secure_delete = ON")
                for t, (where, of) in tables.items():
                    stay = set(keep.get(t, ()))
                    ids = [int(i) for (i,) in db.execute(f'SELECT rowid FROM "{t}" WHERE {where}', of).fetchall() if int(i) not in stay]
                    for some in (", ".join(map(str, ids[k:k + PART])) for k in range(0, len(ids), PART)):     # yerkd writes between two parts
                        db.execute("BEGIN IMMEDIATE")
                        with db:
                            for key in {key for (x, _), key in LINKED.items() if x == t}:
                                db.execute(f'DELETE FROM message_links WHERE tbl = ? AND row_key IN (SELECT CAST("{key}" AS TEXT) FROM "{t}" WHERE rowid IN ({some}))', (t,))
                            db.execute(f'DELETE FROM "{t}" WHERE rowid IN ({some})')
            if go or c.back:
                folded(db)
    return n


def cut(c: Case, f: Path, go: bool) -> int:
    """The room's lines in one day log or a copy of one, each with the attachment lines under it; with `go` the file written
    again without them, every other byte as it was."""
    keep, under = list[str](), False
    for line in (lines := f.read_bytes().decode("utf-8", "surrogateescape").split("\n")):     # by the file's own line ends alone
        under = c.mine(line) or (under and line.startswith("  - attachment: "))
        if not under:
            keep.append(line)
    if len(keep) < len(lines) and go:
        write_private(f, "\n".join(keep).encode("utf-8", "surrogateescape"))
    return len(lines) - len(keep)


def daylog(c: Case, go: bool) -> int:
    """The room's lines in Yerk's own day logs (cut), under the writers' lock with `go`; a day's file a stopped write left beside
    it (write_private's) is read too, since no writer is there while the lock is held."""
    with memory.daily_lock(c.m.daily) if go and c.m.daily.is_dir() else contextlib.nullcontext():
        return sum(cut(c, f, go) for f in [*sorted(c.m.daily.glob("*.md")), *sorted(c.m.daily.glob(".*.md.*.tmp"))]
                   if not f.is_symlink() and memory.is_daylog(f.name.lstrip(".").partition(".md")[0] + ".md"))


def chunks(c: Case, conn: sqlite3.Connection) -> list[str]:
    """The hashes of the index's chunks made from the room's lines in the day logs, from the files in its inbox, from those a
    moved chat brought and from the needs pages that say what it filed."""
    daily, asked_ = f"{c.m.daily}/", f"{c.m.root / needs.FOLDER}/"
    own = [f"{d.resolve()}/" for d in (c.rdir / "work" / "inbox", context.attachments_dir(c.private, c.room, c.conf))]
    at = [x for p in (daily, asked_, *own) for x in (len(p), p)]
    return [str(sha) for path, sha, body in conn.execute("SELECT path, sha, body FROM chunks WHERE " + " OR ".join(["substr(path, 1, ?) = ?"] * (len(at) // 2)), at)
            if str(path).startswith(tuple(own)) or str(path).startswith(asked_) and c.room in str(body) or any(c.mine(ln) for ln in str(body).split("\n"))]


def doomed(c: Case, conn: sqlite3.Connection) -> list[str]:
    """The hashes whose rows and vectors go with the room: its chunks' and their lines' as the index holds them now, and those a
    run put on file (listed) before it changed any file, whose vectors have no row left to be found by once a pass dropped it."""
    was = chunks(c, conn)
    return list(dict.fromkeys([*noted(c).get("index", ()), *was, *(str(u) for sha in was for (u,) in conn.execute("SELECT sha FROM units WHERE chunk = ?", (sha,)).fetchall())]))


def secure(conn: sqlite3.Connection, on: bool) -> None:
    """Whether the index's word lists give up a deleted entry's words at once (FTS5's own secure-delete) or as SQLite merges them,
    by every program that writes the index: kept in its file."""
    conn.execute("INSERT INTO chunks_fts(chunks_fts, rank) VALUES ('secure-delete', ?)", (int(on),))


def index(c: Case, go: bool) -> int:
    """The recall index's entries of the room (doomed); with `go` one pass of the index's own sync over the files as they are
    now, deleted rows zeroed and their words out of the word lists (secure), the vectors of what went deleted where no chunk or
    line still has their hash, and the mention and due lists made again. The hashes on file go last (listed): while they are there
    the entries read back as left."""
    def clear() -> None:
        if (had := noted(c)).pop("index", None):
            note(c, had)
    if not memindex.live(c.m.index_db).is_file():
        if go:
            clear()
        return 0
    if not go:
        conn = memindex.connect(c.m.index_db, readonly=True)
        try:
            return len(doomed(c, conn))
        finally:
            conn.close()
    from . import due, mentions
    idx = memindex.Index(c.m.index_db, c.m.scope)
    try:
        idx.conn.execute("PRAGMA secure_delete = ON")
        idx.conn.execute("PRAGMA busy_timeout = 30000")       # the index program may be in the middle of a pass
        secure(idx.conn, True)
        went = doomed(c, idx.conn)
        idx.sync()
        idx.conn.executemany("DELETE FROM vectors WHERE sha = ?1 AND NOT EXISTS (SELECT 1 FROM chunks WHERE sha = ?1) "
                             "AND NOT EXISTS (SELECT 1 FROM units WHERE sha = ?1)", [(s,) for s in went])
        secure(idx.conn, False)
        folded(idx.conn)
        if c.m.mentions.is_file():
            mentions.Builder(c.m.mentions, c.m.roots_for_mentions, c.m.curated, c.m.mentions_exclude, c.m.tz).refresh(idx.disk)
        if c.m.due.is_file():
            due.Builder(c.m).refresh(idx.disk)
        clear()
        return len(went)
    finally:
        idx.close()


async def threads(http: Any, cid: str) -> list[str]:
    """The threads under a channel, open and archived, public and private, by Discord's REST: each is a channel of its own, which
    its first message or its parent channel's going empty does not take along."""
    import discord
    at = await http.get_channel(cid)
    if not at.get("guild_id") or at.get("type") in (10, 11, 12):       # a chat with one person, or itself a thread: none under it
        return []
    out = [str(t["id"]) for t in (await http.get_active_threads(str(at["guild_id"])))["threads"] if str(t.get("parent_id")) == cid]

    async def archived(read: Any) -> None:
        before = None
        while (got := await read(cid, before=before, limit=100))["threads"]:
            out.extend(str(t["id"]) for t in got["threads"])
            if not got.get("has_more"):
                return
            before = got["threads"][-1]["thread_metadata"]["archive_timestamp"]
    await archived(http.get_public_archived_threads)
    try:
        await archived(http.get_private_archived_threads)
    except discord.Forbidden:                    # without Manage Threads the bot sees the private ones it is in, and no other
        await archived(http.get_joined_private_archived_threads)
    return list(dict.fromkeys(out))


async def messages(c: Case, go: bool) -> int:
    """The messages in the room's own channel, whoever sent each, and the threads under it (threads); with `go` each thread
    deleted whole, then each message: those under 14 days old a hundred a call, the rest one by one, as Discord allows."""
    import discord
    from . import move
    kind, _, cid = str(c.conf.get("channel", "")).partition(":")
    if kind != "discord" or not cid.isdigit():
        return 0
    client = await move.login(c.private, dict(load_toml(c.private / "yerkd.toml").get("discord") or {}))
    try:
        http: Any = client.http                      # the raw REST calls, as move.add makes them
        under = await threads(http, cid)
        for t in under if go else []:
            with contextlib.suppress(discord.NotFound):
                await http.delete_channel(t)
        ids = list[str]()
        while page := await http.logs_from(cid, 100, before=ids[-1] if ids else None):
            ids += [str(m["id"]) for m in page]
        if go:
            floor = time.time() - YOUNG
            young = [i for i in ids if discord.utils.snowflake_time(int(i)).timestamp() > floor]
            many, fresh = [young[i:i + 100] for i in range(0, len(young), 100)], set(young)
            for part in (p for p in many if len(p) > 1):
                await http.delete_messages(cid, part)
            for i in [*(i for i in ids if i not in fresh), *(p[0] for p in many if len(p) == 1)]:
                with contextlib.suppress(discord.NotFound):
                    await http.delete_message(cid, i)
        return len(ids) + len(under)
    finally:
        await client.close()


def channel(c: Case, go: bool) -> int:
    return asyncio.run(messages(c, go))


# each in the order it goes: the notes before any run of one can fire, the doctor's copies before the inbox they are told by
KINDS: dict[str, Callable[[Case, bool], int]] = {
    "jobs": notes, "session": session, "doctor": mended, "told": told, "rehearsed": rehearsed, "folder": folder, "moved": moved, "logs": logs,
    "transcripts": transcripts, "workers": started, "trash": trash, "page": page, "logins": saved, "needs": filed, "ledger": rows,
    "daylog": daylog, "index": index, "channel": channel}


def found(c: Case, go: bool, back: bool = False) -> dict[str, int | None]:
    """Each kind's count, erased as it is counted with `go`; `back`: the read-back after it. None for one that could not be read
    or erased, which is logged by its kind and the error's class alone: an error's own words name a file, and a file's name is
    the person's."""
    c.new(back)
    out: dict[str, int | None] = {}
    for kind, fn in KINDS.items():
        try:
            out[kind] = fn(c, go)
        except (Exception, SystemExit) as e:          # SystemExit: a file of the private folder that does not read (load_toml)
            log.warning("erase %s: its %s could not be %s (%s)", c.room, kind, "erased" if go else "read", type(e).__name__)
            out[kind] = None
    return out


def rest(c: Case, now: float) -> list[str]:
    """What an erase leaves and why, a line each: always, what other rooms wrote about the person; the script jobs booked for the
    room, the install's own; its layer, where the room could write in it; the backups from before now, with the night the last ages
    out (a backup a night, the newest `keep` kept); a layer a restore moved into the trash, with the day the sweep deletes it."""
    out = [words.ERASE_OTHERS]
    with contextlib.suppress(Exception, SystemExit):              # a file that does not read: its own kind said so
        out += [words.ERASE_SCRIPTS.format(n=n)] if (n := sum(kind == "script" for kind in booked(c).values())) else []
    if trusted(c.conf) and writes_own(c.conf):
        out.append(words.ERASE_LAYER)

    def said(d: date) -> str:
        return f"{d:%b} {d.day}"
    try:
        at, keep, _ = backup.settings(c.private, c.state)
        names = sorted(p.name for p in at.iterdir() if backup.NAME.fullmatch(p.name)) if at.is_dir() else []
    except (OSError, ValueError, TypeError):
        names, keep = [], backup.KEEP
    if names:
        last = max(datetime.strptime(names[-1][5:13], "%Y%m%d").date() + timedelta(days=1), date.fromtimestamp(now)) + timedelta(days=keep - 1)
        out.append(words.ERASE_BACKUPS.format(n=len(names), day=said(last), keep=keep))
    else:
        out.append(words.ERASE_NO_BACKUPS)
    if (old := sorted(p.parent.name for p in (c.state / "trash").glob("????-??-??/restore-*"))):
        conf = load_toml(f) if (f := c.private / "yerkd.toml").is_file() else {}
        with contextlib.suppress(ValueError):
            out.append(words.ERASE_RESTORES.format(n=len(old), day=said(date.fromisoformat(old[-1]) + timedelta(days=int(retention.keep(conf)["trash"]) + 1))))
    return out


def runs(state: Path) -> bool:
    """Whether a yerkd runs here: its process, or its lock held, whatever yerkd.json says."""
    return status.alive(state) or backup.running(state)


def ask(c: Case, step: str, wait: float) -> dict[str, Any] | None:
    """yerkd's answer to one step (Yerkd.room_erase), asked again for `wait` seconds while one runs and does not answer (it is
    starting); None: no answer."""
    end = time.monotonic() + wait
    while True:
        try:
            return jobs.post_control(c.state, {"erase": {"room": c.room, "step": step, "token": c.token}}, HOLD_S)
        except (OSError, ValueError, KeyError, TypeError):
            if time.monotonic() >= end or not runs(c.state):
                return None
        time.sleep(0.25)


def going(c: Case) -> bool:
    """Whether a run of a job of the room's that began before the hold still goes, by systemd's word on the job's unit: one whose
    row has no end, or whose row is not written yet (the unit runs, and its newest row is no run's from after the hold). A row
    with no end whose unit does not run is over: a power cut left it. A rehearsal goes while its layer is in use, whatever it runs."""
    if any(rehearse.layers(c.state).values()):
        return True
    units = jobs.Systemd()
    names = {str(u) for (u,) in asked(c, "job_runs", "SELECT DISTINCT unit FROM job_runs WHERE room = ? AND ended IS NULL AND fired <= ?", c.room, c.at) if u}
    for u in sorted(names | {f"{jobs.UNIT}{n}" for n in booked(c)}):
        if units.running(f"{u}.service"):
            newest = asked(c, "job_runs", "SELECT max(fired) FROM job_runs WHERE unit = ?", u)
            if not newest or float(newest[0][0] or 0) <= c.at:
                return True
    return False


def back(c: Case, why: str) -> str:
    """The room given back with nothing of it erased, and `why`; one yerkd could not serve then is said too."""
    out = ask(c, "serve", 0.0) if c.token else {"ok": True}
    return why if out and out.get("ok") else f"{why}; {words.ERASE_HELD}"


def hold(c: Case, up: bool, wait: float = 0.0) -> str:
    """The room held for this run, "" once nothing of it moves, else why nothing is erased now: a turn open in the ledger, a
    worker running for it; under a running yerkd its own word (Yerkd.room_erase), which takes the room out of every table, ends its
    process and gives the hold's token and time, or says why not; and a job's run that began before the hold, or a rehearsal, that
    still goes WAIT seconds on, the room then given back. With no yerkd up nothing serves the room, and the hold is now."""
    c.at, c.token = time.time(), ""
    try:
        if asked(c, "inbound", f"SELECT 1 FROM inbound WHERE room = ? AND state IN ({', '.join('?' * len(OPEN))}) LIMIT 1", c.room, *OPEN):
            return words.ERASE_BUSY.format(room=c.room)
        if asked(c, "workers", "SELECT 1 FROM workers WHERE room = ? AND finished IS NULL LIMIT 1", c.room):
            return words.ERASE_WORKER.format(room=c.room)
        if up:
            out = ask(c, "hold", wait)
            if out is None or not out.get("ok"):
                return str((out or {}).get("line") or words.ERASE_NO_ANSWER.format(room=c.room))
            c.at, c.token = float(out.get("at") or c.at), str(out.get("token") or "")
        end = time.monotonic() + WAIT
        while going(c):
            if time.monotonic() >= end:
                return back(c, words.ERASE_RUN.format(room=c.room))
            time.sleep(0.25)
    except (sqlite3.Error, OSError, ValueError, SystemExit) as e:
        log.warning("erase %s: whether anything of it runs could not be read (%s)", c.room, type(e).__name__)
        return back(c, words.ERASE_NO_LOOK.format(room=c.room))
    return ""


def served(c: Case) -> tuple[str, str]:
    """What yerkd says of the room once the last file went, and why it is not served: "served", by the hold this run was given and
    no other, so the Room there now was made after it; "anew", that hold is gone (yerkd started again meanwhile), so the Room it
    runs may be made of files half erased; "down", no yerkd runs any more; else "", it is not served."""
    out = ask(c, "serve", WAIT)
    if out is None:
        return ("", words.ERASE_SILENT) if runs(c.state) else ("down", "")
    if out.get("ok") and out.get("served"):
        return "served", ""
    return ("anew", "") if out.get("anew") else ("", words.ERASE_SERVE)


def row(kind: str, took: int | None, left: int | None) -> str:
    what = words.ERASE_KINDS[kind]
    if left is None:
        return words.ERASE_UNREAD.format(what=what)
    if took is None:
        return (words.ERASE_FAILED if left else words.ERASE_NONE).format(what=what, left=left)
    return (words.ERASE_KEPT if left else words.ERASE_GONE).format(what=what, n=took, left=left)


def main(private: Path, state: Path, room: str, go: str = "", say: Callable[[str], None] = print, now: float | None = None) -> int:
    """`yerk room erase ROOM [--go ROOM]`: the outcome first (erased), then a line a kind, then what is left and why. Exit 0 for a
    dry run, and for an erase whose every kind read back empty with the room, under a running yerkd, served by a Room made after
    that; 2 for a room never erased or a --go that names another; 1 for anything else, whichever its first line says."""
    now = time.time() if now is None else now
    if (no := refusal(private, room) or (words.ERASE_TWICE.format(room=room) if go and go != room else "")):
        say(f"{words.NOT_DONE} {no}")
        return 2
    c = Case(private, state, room, rooms(private)[room])
    if not go:
        say(f"{words.WORKING} {words.ERASE_DRY.format(room=room)}")
        for kind, n in found(c, False).items():
            say(words.ERASE_UNREAD.format(what=words.ERASE_KINDS[kind]) if n is None else words.ERASE_ROW.format(what=words.ERASE_KINDS[kind], n=n))
        for ln in [*rest(c, now), words.ERASE_GO.format(room=room)]:
            say(ln)
        return 0
    (state / "locks").mkdir(parents=True, exist_ok=True)
    with open(state / "locks" / f"erase-{room}.lock", "w") as one:
        try:
            fcntl.flock(one, fcntl.LOCK_EX | fcntl.LOCK_NB)      # two at once would each erase the room the other had served
        except BlockingIOError:
            say(f"{words.NOT_DONE} {words.ERASE_TWO.format(room=room)}")
            return 1
        return erased(c, say, now)


def erased(c: Case, say: Callable[[str], None], now: float) -> int:
    """The erase itself, and what it says is read off what stands at the end, never off the absence of an error: the room held
    (hold), every kind erased and read back while it is (found), then served again and looked at (served). Round again, ROUNDS times
    at most, when yerkd started again between the hold and the serve: that start made the room from what stood of its files."""
    took, left = dict[str, int | None](), dict[str, int | None]()
    end, why, up = "", "", False
    for n in range(ROUNDS):
        if (no := hold(c, up := runs(c.state), WAIT * bool(n))):
            say(f"{words.NOT_DONE} {no}")
            for kind in KINDS if n else []:
                say(row(kind, took[kind], left[kind]))
            return 1
        try:
            listed(c)
        except OSError as e:                          # no note, no way back to what a stopped run had left: nothing goes
            log.warning("erase %s: no note could be put on file before its files go (%s)", c.room, type(e).__name__)
            say(f"{words.NOT_DONE} {back(c, words.ERASE_NO_NOTE.format(room=c.room))}")
            return 1
        got = found(c, True)
        took = {k: None if (g := got[k]) is None else g + (took.get(k) or 0) for k in KINDS}
        left = found(c, False, back=True)             # while the room is still held: nothing writes there
        if not any(x != 0 for x in left.values()):
            with contextlib.suppress(OSError):
                stash(c).unlink(missing_ok=True)      # what a next run would look for: nothing
            left["index"] = int(there(stash(c)))
        if any(x != 0 for x in left.values()):
            end = "left"
            break
        end, why = served(c) if up else ("anew" if runs(c.state) else "down", "")
        if end != "anew":
            break
    ok = end in ("served", "down")
    say(f"{words.DONE} {(words.ERASE_DONE if end == 'served' else words.ERASE_DOWN).format(room=c.room)}" if ok else
        f"{words.NOT_DONE} {words.ERASE_LEFT.format(room=c.room, n=sum(1 if x is None else x for x in left.values()))}" if end == "left" else
        f"{words.NOT_DONE} {words.ERASE_UNSERVED.format(room=c.room, why=words.ERASE_ROUNDS.format(n=ROUNDS) if end == 'anew' else why)}")
    for kind in KINDS:
        say(row(kind, took[kind], left[kind]))
    for ln in [*rest(c, now), *([words.ERASE_HELD] if up and end == "left" else [])]:
        say(ln)
    return 0 if ok else 1
