"""`yerk room erase ROOM`: the person in one customer room taken out of everything Yerk keeps of them, the room left standing
as a new one (its block in rooms.toml, its layer, its channel, the web sender its override names), so the next person can have
it. A command a script runs with no model: the last step of a "delete my account" button, after the site's own data.

Hard to misuse. Only a room named customer-NN-on-yerk that rooms.toml holds, with people and sealed (refusal): never an owner's
room, whatever is typed. With no --go it is a dry run: a line a kind with how many it found, never a word, a name or a path of
the person's, and nothing written. `--go ROOM`, the name typed a second time, does it. Refused while a turn runs or waits there
or a worker runs for it. Under a running yerkd the room first leaves every table (Yerkd.room_erase, "hold": no message reaches
it and no process of its runs while its files go), and once every kind reads back empty it is served again by a start's own
steps ("serve"): a Room that never held a word. Each kind is erased by what is there now, so a run that died half way is run
again and takes the rest; one that left anything leaves the room held, unanswered, until a run ends clean.

The kinds, in the order they go (KINDS): its session's row in sessions.json; everything in <state>/rooms/ROOM (work with the
inbox and the room's own trash, outbox, tmp, context.md, the assembled logs, the settings the room was given) but the `sites`
of its override.json; the files a moved chat brought into its layer (context.attachments_dir), the folder left; its stream logs; its Claude Code transcripts, in every account's projects folder; the folders of the
workers and job runs started for it, their transcripts and grounds; what the nightly sweep moved of all those into the trash,
its rows in a trashed table's lines too; its saved logins (secrets/rooms/ROOM); its rows in every table of the ledger that has
a room, with their message links, deleted with SQLite's secure_delete so the pages are zeroed; its lines in the day logs, each
with the attachment lines under it, under the writers' lock; the recall index's chunks made from those lines and from its
inbox (one pass of the index's own sync, the vectors of what went deleted, then the mention and due lists made again); every
message in its channel, by Discord's REST as `yerk room add` reads one (the bot's token, never printed).

Never touched, and the last lines say so (rest): a line another room wrote about the person; the backups, counted with the
night the last one from before now ages out ([backup] keep, a backup a night); a layer a restore moved into the trash, counted
with the day the sweep deletes it; the jobs booked for the room in jobs.toml, counted and left to `yerk schedule remove`, since
ending one ends its timer too. The index file's keyword lists may hold single words of a deleted chunk until SQLite merges
them: no recall reads one, and `yerk-index --rebuild` writes a file that never held them."""
from __future__ import annotations

import asyncio
import contextlib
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

from . import backup, context, jobs, logins, memindex, memory, retention, status, words, workers
from .accounts import load_accounts
from .config import flag, load_toml, room_id, rooms, write_private
from .engine import SessionTable, project_dir
from .ledger import LINKED, OPEN

log = logging.getLogger("yerk.erase")

NAME = re.compile(r"customer-\d\d-on-yerk")       # the one kind of room this erases
HEAD = re.compile(r"^(?:… )?- \d\d:\d\d:\d\d(?:[+-]\d\d:\d\d)? (\S+?)(?:#(\S+))? ")    # a day-log line's start; a cut one's first piece in the index
YOUNG = 14 * 86400 - 3600                         # seconds: Discord deletes many messages in one call only under 14 days old
HOLD_S = 300.0                                    # the wait for yerkd's hold and its serve: a room's process may take 15 s to close


def refusal(private: Path, room: str) -> str:
    """Why `room` is never erased, "" for a room that may be: its name, its block in rooms.toml, people and sealed."""
    if not NAME.fullmatch(room):
        return words.ERASE_NOT_CUSTOMER.format(room=words.line(room, 40))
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
    """One room's erase: where each kind of what Yerk keeps of it is."""

    def __init__(self, private: Path, state: Path, room: str, conf: dict[str, Any]) -> None:
        self.private, self.state, self.room, self.conf = private, state, room, conf
        self.rid, self.rdir, self.db = room_id(room, conf), state / "rooms" / room, state / "ledger.sqlite"
        self.m = memory.settings(private, state, keep=False)
        accounts = load_accounts(private / "accounts.toml") if (private / "accounts.toml").is_file() else []
        self.projects = sorted({(a.config_dir / "projects").resolve() for a in accounts})     # accounts that share one, once
        self.project = project_dir((self.rdir / "work").resolve())
        self.log = re.compile(re.escape(room) + r"\.(?:jsonl(?:\.\d+)?|\d{4}-\d{2}-\d{2}\.jsonl\.gz)(?:\.\d+)?")

    def mine(self, line: str) -> bool:
        """A day-log line this room filed: its name as the label, or its id."""
        return bool((m := HEAD.match(line)) and (m.group(1) == self.room or self.rid in (m.group(2), m.group(1))))


def count(path: Path) -> int:
    """The files under `path`, itself one when it is no folder; a link is counted and never followed; 0 when nothing is there."""
    if path.is_symlink() or path.is_file():
        return 1
    return sum(len(fs) + sum(os.path.islink(os.path.join(top, d)) for d in ds) for top, ds, fs in os.walk(path)) if path.is_dir() else 0


def gone(path: Path) -> None:
    """`path` deleted where it stands, never through a trash: a link unlinked, a folder emptied, its owner's write given back first."""
    if path.is_symlink() or not path.is_dir():
        path.unlink(missing_ok=True)
        return
    retention.opened(path)
    shutil.rmtree(path)


@contextlib.contextmanager
def ledger(c: Case) -> Iterator[sqlite3.Connection | None]:
    """The ledger's file, opened for this run alone (None: an install with none yet)."""
    if not c.db.is_file():
        yield None
        return
    db = sqlite3.connect(c.db, timeout=30.0, isolation_level=None)
    try:
        yield db
    finally:
        db.close()


def asked(c: Case, sql: str, *args: Any) -> list[tuple[Any, ...]]:
    """One read of the ledger; [] where the file or the table is not there."""
    with ledger(c) as db, contextlib.suppress(sqlite3.Error):
        return list(db.execute(sql, args)) if db is not None else []
    return []


def session(c: Case, go: bool) -> int:
    try:
        had = c.room in dict(json.loads((c.state / "sessions.json").read_text()))
    except (OSError, ValueError):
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
                    write_private(p, json.dumps(kept))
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


def transcripts(c: Case, go: bool) -> int:
    n = 0
    for d in (p / c.project for p in c.projects):
        n += count(d)
        if go:
            gone(d)
    return n


def theirs(c: Case) -> list[Path]:
    """The folders of the workers started for the room and of its jobs' runs, as the ledger names them: each inside
    <state>/workers or <state>/jobs, never a path from anywhere else."""
    tops, out = [(c.state / k).resolve() for k in ("workers", "jobs")], []
    for (raw,) in [*asked(c, "SELECT staging FROM workers WHERE room = ?", c.room), *asked(c, "SELECT folder FROM job_runs WHERE room = ?", c.room)]:
        if raw and any((p := c.state / str(raw)).resolve().is_relative_to(t) and p.resolve() != t for t in tops):
            out.append(p)
    return out


def spots(c: Case, f: Path) -> list[Path]:
    """A worker's or a job run's folder, its transcripts in each account and, on the workers' disk, its ground."""
    g = workers.ground(f) if f.is_dir() and not f.is_symlink() else f
    return [f, *(p / project_dir(f.resolve()) for p in c.projects), *([g] if g != f and g.name == f.name and g.is_dir() and not g.is_symlink() else [])]


def started(c: Case, go: bool) -> int:
    n = 0
    for p in (p for f in theirs(c) for p in spots(c, f)):
        n += count(p)
        if go:
            gone(p)
    return n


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
    """What the nightly sweep moved of the room into <state>/trash (retention.run's names), and its rows in a trashed table."""
    n, top, ran = 0, c.state / "trash", theirs(c)
    for day in [*top.glob("????-??-??"), *(top / "scratch").glob("????-??-??")]:
        for p in [day / "rooms" / c.room, day / "projects" / c.project, *(p for p in (day / "logs").glob(f"{c.room}.*") if c.log.fullmatch(p.name)),
                  *(day / f.parent.name / f.name for f in ran if f.parent.name == "workers"), *(day / "projects" / project_dir(f.resolve()) for f in ran),
                  *(day / "jobs" / f.parent.name / f.name for f in ran if f.parent.parent.name == "jobs")]:
            n += count(p)
            if go:
                gone(p)
        n += sum(rows_out(z, c.room, go) for z in sorted((day / "ledger").glob("*.jsonl.gz")))
    return n


def saved(c: Case, go: bool) -> int:
    n = count(d := logins.own(c.private, c.room))
    if go:
        gone(d)
    return n


def rows(c: Case, go: bool) -> int:
    """The room's rows in every table of the ledger that has a room; with `go` each deleted with its message links, the freed
    pages zeroed (secure_delete) and the write-ahead log folded in, so no copy of a row waits in either."""
    with ledger(c) as db:
        if db is None:
            return 0
        tables = [t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
                  if any(r[1] == "room" for r in db.execute(f'PRAGMA table_info("{t}")'))]
        n = sum(int(db.execute(f'SELECT count(*) FROM "{t}" WHERE room = ?', (c.room,)).fetchone()[0]) for t in tables)
        if go and n:
            db.execute("PRAGMA secure_delete = ON")
            db.execute("BEGIN IMMEDIATE")
            with db:
                for (t, _), key in LINKED.items():
                    if t in tables:
                        db.execute(f'DELETE FROM message_links WHERE tbl = ? AND row_key IN (SELECT CAST("{key}" AS TEXT) FROM "{t}" WHERE room = ?)', (t, c.room))
                for t in tables:
                    db.execute(f'DELETE FROM "{t}" WHERE room = ?', (c.room,))
            with contextlib.suppress(sqlite3.Error):
                db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return n


def daylog(c: Case, go: bool) -> int:
    """The room's lines in Yerk's own day logs, each with the attachment lines under it; with `go` each day's file written again
    without them under the writers' lock, every other byte as it was."""
    n = 0
    with memory.daily_lock(c.m.daily) if go and c.m.daily.is_dir() else contextlib.nullcontext():
        for f in sorted(c.m.daily.glob("*.md")):
            if f.is_symlink() or not memory.is_daylog(f.name):
                continue
            keep, under = list[str](), False
            for line in (lines := f.read_bytes().decode("utf-8", "surrogateescape").split("\n")):     # by the file's own line ends alone
                under = c.mine(line) or (under and line.startswith("  - attachment: "))
                if not under:
                    keep.append(line)
            if len(keep) < len(lines) and go:
                write_private(f, "\n".join(keep).encode("utf-8", "surrogateescape"))
            n += len(lines) - len(keep)
    return n


def chunks(c: Case, conn: sqlite3.Connection) -> list[str]:
    """The hashes of the index's chunks made from the room's lines in the day logs, from the files in its inbox and from those
    a moved chat brought."""
    daily, own = f"{c.m.daily}/", [f"{d.resolve()}/" for d in (c.rdir / "work" / "inbox", context.attachments_dir(c.private, c.room, c.conf))]
    return [str(sha) for path, sha, body in conn.execute("SELECT path, sha, body FROM chunks WHERE substr(path, 1, ?) = ? OR substr(path, 1, ?) = ? "
                                                         "OR substr(path, 1, ?) = ?", (len(daily), daily, len(own[0]), own[0], len(own[1]), own[1]))
            if str(path).startswith(tuple(own)) or any(c.mine(ln) for ln in str(body).split("\n"))]


def stash(c: Case) -> Path:
    return c.m.index_db.with_name(f"erase-{c.room}.json")


def doomed(c: Case, conn: sqlite3.Connection) -> list[str]:
    """The hashes whose rows and vectors go with the room: its chunks' and their lines' as the index holds them now, and those a
    run put on file (stash) before it changed any file, so one that died half way is run again with the first run's list."""
    try:
        had = [str(s) for s in json.loads(stash(c).read_text())]
    except (OSError, ValueError, TypeError):
        had = []
    was = chunks(c, conn)
    return list(dict.fromkeys([*had, *was, *(str(u) for sha in was for (u,) in conn.execute("SELECT sha FROM units WHERE chunk = ?", (sha,)).fetchall())]))


def listed(c: Case) -> None:
    """That list put on file, hashes and never a word, before a file changes: the index program running beside this may read a
    changed day log first, and the vectors of what it dropped would have no row left to be found by."""
    if memindex.live(c.m.index_db).is_file():
        conn = memindex.connect(c.m.index_db, readonly=True)
        try:
            if (went := doomed(c, conn)):
                write_private(stash(c), json.dumps(went))
        finally:
            conn.close()


def index(c: Case, go: bool) -> int:
    """The recall index's entries of the room (doomed); with `go` one pass of the index's own sync over the files as they are
    now, deleted rows zeroed, the vectors of what went deleted where no chunk or line still has their hash, and the mention
    and due lists made again. The list on file goes last: while it is there the entries read back as left."""
    if not memindex.live(c.m.index_db).is_file():
        if go:
            stash(c).unlink(missing_ok=True)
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
        went = doomed(c, idx.conn)
        idx.sync()
        idx.conn.executemany("DELETE FROM vectors WHERE sha = ?1 AND NOT EXISTS (SELECT 1 FROM chunks WHERE sha = ?1) "
                             "AND NOT EXISTS (SELECT 1 FROM units WHERE sha = ?1)", [(s,) for s in went])
        with contextlib.suppress(sqlite3.Error):
            idx.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if c.m.mentions.is_file():
            mentions.Builder(c.m.mentions, c.m.roots_for_mentions, c.m.curated, c.m.mentions_exclude, c.m.tz).refresh(idx.disk)
        if c.m.due.is_file():
            due.Builder(c.m).refresh(idx.disk)
        stash(c).unlink(missing_ok=True)
        return len(went)
    finally:
        idx.close()


async def messages(c: Case, go: bool) -> int:
    """The messages in the room's own channel, whoever sent each; with `go` each deleted: those under 14 days old a hundred a
    call, the rest one by one, as Discord allows."""
    import discord
    from . import move
    kind, _, cid = str(c.conf.get("channel", "")).partition(":")
    if kind != "discord" or not cid.isdigit():
        return 0
    client = await move.login(c.private, dict(load_toml(c.private / "yerkd.toml").get("discord") or {}))
    try:
        http: Any = client.http                      # the raw REST calls, as move.add makes them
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
        return len(ids)
    finally:
        await client.close()


def channel(c: Case, go: bool) -> int:
    return asyncio.run(messages(c, go))


KINDS: dict[str, Callable[[Case, bool], int]] = {
    "session": session, "folder": folder, "moved": moved, "logs": logs, "transcripts": transcripts, "workers": started, "trash": trash,
    "logins": saved, "ledger": rows, "daylog": daylog, "index": index, "channel": channel}


def found(c: Case, go: bool) -> dict[str, int | None]:
    """Each kind's count, erased as it is counted with `go`; None for one that could not be read or erased, which is logged by
    its kind and the error's class alone: an error's own words name a file, and a file's name is the person's."""
    out: dict[str, int | None] = {}
    for kind, fn in KINDS.items():
        try:
            out[kind] = fn(c, go)
        except Exception as e:
            log.warning("erase %s: its %s could not be %s (%s)", c.room, kind, "erased" if go else "read", type(e).__name__)
            out[kind] = None
    return out


def booked(c: Case) -> int:
    """The jobs booked for the room in jobs.toml: counted, never ended here."""
    with contextlib.suppress(Exception):
        return sum(j.room == c.room for j in jobs.load(c.private / jobs.FILE)[0].values())
    return 0


def rest(c: Case, now: float) -> list[str]:
    """What an erase leaves and why, a line each: the jobs booked for the room; the backups from before now, with the night
    the last ages out (a backup a night, the newest `keep` kept); a layer a restore moved into the trash, with the day the
    sweep deletes it."""
    out = [words.ERASE_JOBS.format(n=n)] if (n := booked(c)) else []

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


def busy(c: Case, up: bool) -> str:
    """Why nothing is erased now, "" when it may be: a turn open in the ledger, a worker running for the room, and under a
    running yerkd its own word, which holds the room (Yerkd.room_erase) or says why not."""
    if asked(c, f"SELECT 1 FROM inbound WHERE room = ? AND state IN ({', '.join('?' * len(OPEN))}) LIMIT 1", c.room, *OPEN):
        return words.ERASE_BUSY.format(room=c.room)
    if asked(c, "SELECT 1 FROM workers WHERE room = ? AND finished IS NULL LIMIT 1", c.room):
        return words.ERASE_WORKER.format(room=c.room)
    if not up:
        return ""
    try:
        out = jobs.post_control(c.state, {"erase": {"room": c.room, "step": "hold"}}, HOLD_S)
    except (OSError, ValueError, KeyError, TypeError):
        return words.ERASE_NO_ANSWER.format(room=c.room)
    return "" if out.get("ok") else str(out.get("line") or words.ERASE_NO_ANSWER.format(room=c.room))


def row(kind: str, took: int | None, left: int | None) -> str:
    what = words.ERASE_KINDS[kind]
    if left is None:
        return words.ERASE_UNREAD.format(what=what)
    if took is None:
        return words.ERASE_FAILED.format(what=what, left=left)
    return (words.ERASE_KEPT if left else words.ERASE_GONE).format(what=what, n=took, left=left)


def main(private: Path, state: Path, room: str, go: str = "", say: Callable[[str], None] = print, now: float | None = None) -> int:
    """`yerk room erase ROOM [--go ROOM]`: the outcome first, then a line a kind, then what is left and why. Exit 0 for a dry run
    and for an erase that read back empty with the room served again; 2 for a room never erased or a --go that names another;
    1 for one refused for now, or one that left anything, the room then held until a run ends clean."""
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
    if (no := busy(c, up := status.alive(state) or backup.running(state))):     # its lock held: a yerkd runs, whatever yerkd.json says
        say(f"{words.NOT_DONE} {no}")
        return 1
    try:
        listed(c)
    except Exception as e:                            # the index kind then says what it could not do
        log.warning("erase %s: the index could not be read before the files went (%s)", room, type(e).__name__)
    took, left = found(c, True), found(c, False)      # the read-back while the room is still held: nothing writes there
    clean, served, more = all(n == 0 for n in left.values()), {"ok": True}, booked(c)
    if clean and up:
        try:
            served = jobs.post_control(state, {"erase": {"room": room, "step": "serve"}}, HOLD_S)
        except (OSError, ValueError, KeyError, TypeError):
            served = {"ok": False}
    ok = clean and bool(served.get("ok")) and not more
    say(f"{words.DONE} {words.ERASE_DONE.format(room=room)}" if ok else
        f"{words.NOT_DONE} {words.ERASE_LEFT.format(room=room, n=sum(n or 0 for n in left.values()) + sum(n is None for n in left.values()) + more)}")
    for kind in KINDS:
        say(row(kind, took[kind], left[kind]))
    for ln in [*rest(c, now), *([words.ERASE_HELD] if up and not clean else []), *([] if served.get("ok") else [words.ERASE_RESTART])]:
        say(ln)
    return 0 if ok else 1
