"""`yerk doctor`: checks the install once a day, and repairs the files a crash or a power cut left damaged. units/yerk-doctor.timer
runs it after retention's (Layer 11, claim 6, decision 40): one green line when all is well, a red or orange line per finding with
its fix, kept in <state>/doctor.json for the morning diff; once a day it also fetches the Claude docs from the web (docs.py),
unless [docs] fetch = false in yerkd.toml. A hard power-off zeroes the line a file was writing, so on yerkd's start and daily a day
log, assembled log or bound transcript with a NUL byte is copied first (a day log to backups/doctor-<day>/ beside the private
layer, the rest to <state>/trash/<day>/doctor/), then each such line keeps what still reads (the line glued on after its NULs, else
itself without them), else is blank in a day log (recall cites file:line) or dropped."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import time
from contextlib import closing, suppress
from datetime import datetime, timedelta, timezone
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, Callable

from . import addons, backup, cgroups, deploy, docs, emails, files, gates, hooks, jobs, location, logins, memindex, memory, paycards, pictures, retention, scope, status, texts, words
from . import shape as rule_shape                      # the check named "rule shape"; "layout" is the private folder's
from . import lessons as lesson_files                  # the store's layout; doctor.lessons is the daily run
from .accounts import load_accounts, token_info
from .config import REPO, ROOM_KEYS, OverrideUnread, Unread, budgets, filled, flag, json_to_change, kept_json, load_toml, override_kept, room_defaults, room_id, rooms, uncapped, write_private
from .context import NONE, TOPICAL, attachments_dir, carries, chars, layer_dir, moved as way_back, owed_each, session_start
from .engine import SessionTable
from .ledger import Ledger
from .mentions import Builder
from .sources import PRIVATE_KEY, on_lines
from .texting import people as tpeople, sender as tsender
from .workers import low, scratch, space, systemctl

DAY, LAST, GROWTH_MB = 86400.0, "doctor.json", 500      # [doctor] growth_mb in yerkd.toml over GROWTH_MB
RED, ORANGE, SUNDAY = words.NOT_DONE, words.WORKING, 6  # a finding's severity, its first character; the weekly run's day
INDEX = "`systemctl --user restart yerk-index`"         # what a stale, re-scoped, failed or behind index wants
CGROUP, STUCK = Path("/sys/fs/cgroup"), 3               # where a process's memory cap is read; backfill pauses in a row that are a finding
PROBLEMS = 5                                            # workers' problems listed, each a line; the rest a count (worker_problems)
UNWRITTEN = 14 * DAY                                    # a room nobody wrote in for so long is not said to be owed: its next messages bring it all
# Secret-shaped text in memory (claim 4): the key shapes tests/test_scrub.py knows, then one-time codes and password or
# token lines. Said by file:line and kind, never the value; `yerk doctor --scrub` swaps each value (group v, else the whole
# match) for MARK, which no shape matches, and the owner rotates (a key in a log is already out). A one-time code is its own
# finding, orange: it works once, so nothing is rotated. Its digits stand alone, a whole word: the tail of a longer
# reference ("confirmation code starting Q4821", 2026-11-14 on, red each day) is no code. A line holding a saved login's
# password (logins.passwords) is a kind of its own before any shape, red: that password is out, so it is changed.
SECRETS = {"key": re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9]{32,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}"
                             r"|xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
                             r"|[MN][A-Za-z0-9]{23,25}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}"),
           "one-time code": re.compile(r"(?i)\b(?:(?:verification|security|one[- ]time|login|sign[- ]in|2fa|confirmation)\s+"
                                       r"(?:code|pin)|otp|passcode|your (?:code|pin) is)\b\D{0,12}\b(?P<v>\d{4,8})\b"),
           "password line": re.compile(r"(?i)\bpass(?:word|phrase)\s*(?:is|:|=)\s*(?=\S*[\d!#$%^&*])(?P<v>\S{6,})"),
           "token line": re.compile(r"(?i)\b(?:token|api[ _-]?key|secret|bearer)\s*[:=]\s*[\"'`]?(?P<v>[\w.-]{16,})")}
MARK, CODE, SAVED = "[scrubbed]", "one-time code", "saved password"
CARD = "saved card number"                              # need 140: its own kind, since a card is replaced, never changed
SHAPES = sorted(SECRETS.items(), key=lambda x: x[0] == CODE)     # a one-time code's shape last
WHOLE_KEY = re.compile(PRIVATE_KEY)                     # a private key with its body: "key" above names one by its header alone
TEXT = (".md", ".txt", ".json", ".jsonl", ".csv", ".eml")
SPENT = 2 * DAY                                         # a one-time code is dead this long after its own line's date


def dated(text: str, fmt: str) -> datetime | None:
    try:
        return datetime.strptime(text, fmt)
    except ValueError:
        return None


def used(path: Path) -> int:
    """The bytes every regular file at and under `path` holds on disk, links never followed, a file once however many links it
    has, added as the walk goes: a list of a state folder's million entries was most of the doctor's memory. A sparse file's holes
    and a second link are no growth."""
    if path.is_symlink() or not path.is_dir():
        s = path.lstat()
        return s.st_blocks * 512 if stat.S_ISREG(s.st_mode) else 0
    total, linked = 0, set[tuple[int, int]]()
    for d, _, fs in os.walk(path):
        for f in fs:
            with suppress(OSError):                         # a file gone mid-walk: a live state folder
                s = os.lstat(os.path.join(d, f))
                if not stat.S_ISREG(s.st_mode) or s.st_nlink > 1 and (s.st_dev, s.st_ino) in linked:
                    continue
                if s.st_nlink > 1:
                    linked.add((s.st_dev, s.st_ino))
                total += s.st_blocks * 512
    return total


def kind(line: str, values: tuple[str, ...] = (), code: bool = True) -> str:
    """The secret `line` holds, "" for none: CARD when it holds a saved card's number among `values` (paycards.is_number),
    SAVED when it holds another of them (a saved login's password), else its first shape, a one-time code's last and only
    with `code` (a dead code is no hit, and the `seen` tool files a code as it is)."""
    if held := [v for v in values if v in line]:
        return CARD if any(paycards.is_number(v) for v in held) else SAVED
    return next((k for k, rx in SHAPES if (code or k != CODE) and rx.search(line)), "")


def first_secret(parts: dict[str, str], values: tuple[str, ...]) -> tuple[str, int, str] | None:
    """(part, line from 1, kind) of the first line of `parts` (the `seen` tool's `text` and `shows`, as the room sent them)
    holding a key, a password line, a token line or one of `values`; None when none does, a one-time code's line too."""
    return next(((part, n, k) for part, said in parts.items() for n, line in enumerate(said.splitlines(), 1)
                 if (k := kind(line, values, code=False))), None)


def scan(f: Path, now: float | None = None, values: tuple[str, ...] = (), since: float | None = None) -> list[tuple[int, str]]:
    """(line, kind) of each secret-shaped line of `f`, by its first shape, a one-time code's last, and of each line holding one of `values`,
    kind SAVED before any shape. With `now` a one-time code is dead, and no hit, on a line whose own date is more than two days old: its
    entry's, else `since` (a room inbox file's own time), else the end of its month file or its day log's day; with no date it is said."""
    month, day = dated(f.stem, "%Y-%m"), dated(f.stem, "%Y-%m-%d")
    last = (month.replace(day=28) + timedelta(days=4)).replace(day=1) if month else day + timedelta(days=1) if day else None
    end = since if since is not None else last.timestamp() if last else None
    out, at = list[tuple[int, str]](), None
    for n, line in enumerate(f.read_bytes().decode(errors="replace").split("\n"), 1):     # by b"\n", as rewrite numbers them
        if line.startswith("- "):                           # an entry's first line: its own time, or none
            at = d.timestamp() if (d := dated(line[2:18], "%Y-%m-%d %H:%M")) else None
        if k := kind(line, values, code=not (now is not None and now - (at or end or now) > SPENT)):
            out.append((n, k))
    return out


def reads(line: bytes, daylog: bool) -> bool:
    """A line with its NULs out still says something: a day-log line, its header or an attachment line; a JSON object."""
    try:
        text = line.decode()
        if daylog:
            return bool(memory.parse_line(text) or memindex.DAY_HEAD.match(text) or text.startswith("  - attachment: "))
        return isinstance(json.loads(text), dict)          # a JSONL row is an object; a bare value is a fragment
    except ValueError:                                      # not UTF-8, or not JSON
        return False


def rewrite(path: Path, backup: Path, fix: Callable[[bytes], bytes | None], dry: bool) -> list[int]:
    """The lines of `path` (from 1) that `fix` changes (it gets each line with its newline and answers the new bytes,
    or None to keep it), rewritten unless `dry`, the file copied into `backup` first and its mode kept."""
    data = path.read_bytes()
    parts = [x + b"\n" for x in data.split(b"\n")]
    parts[-1] = parts[-1][:-1]                               # what follows the last newline, if anything
    new = {i: y for i, x in enumerate(parts) if (y := fix(x)) is not None and y != x}
    if new and not dry:
        keep(path, backup, data)
        write_private(path, b"".join(new.get(i, x) for i, x in enumerate(parts)), stat.S_IMODE(path.stat().st_mode))
    return [i + 1 for i in new]


def keep(path: Path, backup: Path, data: bytes | None = None) -> Path:
    """`path`'s bytes (`data`, as read) copied into `backup` as `<its folder>.<its name>`, a later copy of it with its time after."""
    backup.mkdir(parents=True, exist_ok=True)
    dest = backup / f"{path.parent.name}.{path.name}"
    return write_private(dest.with_name(f"{dest.name}.{time.time_ns()}") if dest.exists() else dest, path.read_bytes() if data is None else data)


def mend(path: Path, daylog: bool, backup: Path, dry: bool) -> list[int]:
    """The lines of `path` that hold a NUL byte (from 1), mended unless `dry`, the file copied into `backup` first."""
    def fix(line: bytes) -> bytes | None:                    # a long write's first page can outlive the rest: the line a
        if b"\0" not in line:                                # writer glued on after the NULs first, else the line without them
            return None
        x = line.rstrip(b"\n")
        x = next((y for y in (x.rsplit(b"\0", 1)[1], x.replace(b"\0", b"")) if reads(y, daylog)), b"")
        return x + b"\n" if x else b"\n" if daylog else b""
    return rewrite(path, backup, fix, dry)


def kept(private: Path, room: str = "") -> tuple[str, ...]:
    """The values a line is looked through for by value: each saved login's password and each saved card's number; a
    password a person saved with /login in `room` alone (logins.passwords), never in the owner's memory or another room."""
    return logins.passwords(private, room) + paycards.shown(private)


def leaked(private: Path, m: memory.Settings, now: float, values: tuple[str, ...] | None = None) -> dict[Path, list[tuple[int, str]]]:
    """Each file with a secret-shaped line, or a line holding a saved password or card number (`values`, else kept), and its
    (line, kind) hits: the day logs, notes and fact files, the text an import saved, and every room's inbox for the text kinds the
    index reads there, each inbox file dated by its own time."""
    values = kept(private) if values is None else values
    roots = [m.root] + [private / d for d in ("attachments", "imports") if (private / d).is_dir()]
    files: dict[Path, float | None] = {p: None for r in roots for p in r.rglob("*") if p.suffix in TEXT and p.is_file()}
    files.update({Path(p): ns / 1e9 for p, (_, ns) in (memindex.Scope(m.uploads).files() if m.uploads else {}).items()})
    found = ((f, scan(f, now, values, files[f])) for f in sorted(files))
    return {f: hits for f, hits in found if hits}


def label(f: Path, private: Path, state: Path) -> str:
    """A file as a finding names it: by its path under the private folder, a room's under the state folder, else its name."""
    rooms = state.resolve() / "rooms"
    return str(f.relative_to(private) if f.is_relative_to(private) else f.relative_to(rooms.parent) if f.is_relative_to(rooms) else f.name)


def unshaped(line: bytes, values: tuple[str, ...] = ()) -> bytes:
    """The line with each private key on it, its body too, then each secret-shaped value, then each of `values` it holds (the
    longest first), swapped for MARK until none is left in it, the rest of its bytes and its newline as they were: the file
    keeps its line count and a second scrub finds nothing."""
    text = WHOLE_KEY.sub(MARK, line.decode(errors="surrogateescape"))
    for _ in range(64):                                     # a value a pass; MARK matches no shape, so this ends
        if mo := next((x for rx in SECRETS.values() if (x := rx.search(text))), None):
            a, b = mo.span("v") if "v" in mo.re.groupindex else mo.span()
        elif v := next((v for v in values if v in text), ""):
            a, b = text.index(v), text.index(v) + len(v)
        else:
            break
        text = text[:a] + MARK + text[b:]
    return text.encode(errors="surrogateescape")


def keyed(data: bytes, at: set[int]) -> dict[tuple[int, bytes], bytes]:
    """Each line (from 1, and its bytes as read, a newline too) that a private key runs over whose header's line is in `at`, the
    key's part on it swapped for MARK: the check names a key by its header's line alone, a line of its body holding no shape, so a
    key goes whole from there to its END line, or cut short, its run of key letters; each line kept a line."""
    text = data.decode(errors="surrogateescape")
    swapped = WHOLE_KEY.sub(lambda mo: on_lines(mo[0], MARK) if text.count("\n", 0, mo.start()) + 1 in at else mo[0], text)
    old, new = ([x + b"\n" for x in b.split(b"\n")] for b in (data, swapped.encode(errors="surrogateescape")))
    old[-1], new[-1] = old[-1][:-1], new[-1][:-1]               # what follows the last newline, as rewrite parts the file
    return {(i, x): y for i, (x, y) in enumerate(zip(old, new), 1) if x != y}


def scrub(private: Path, state: Path, dry: bool = False, now: float | None = None) -> list[str]:
    """`yerk doctor --scrub`: each file the secrets check names copied first into <private>/backups/scrub-<day>/ (the example
    layer's into the state folder's), then the value on each line it named swapped for MARK, and each line of a private key whose
    header's line it named (keyed); a line per file, by file and line, never the value; `dry`: nothing written."""
    now = time.time() if now is None else now
    conf = load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {}
    m, out, values = memory.settings(private, state, dict(conf.get("memory", {}))), list[str](), kept(private)
    keep = (state if private.resolve().is_relative_to(REPO) else private) / "backups" / f"scrub-{retention.day(now)}"
    with memory.daily_lock(m.daily) if m.daily.is_dir() else suppress():      # capture's appends wait for the rename
        for f, hits in leaked(private, m, now, values).items():
            at, n, kinds = {h[0] for h in hits}, iter(range(1, 1 << 62)), ", ".join(dict.fromkeys(h[1] for h in hits))
            name = label(f, private, state)
            try:                                            # a key's line as read: one the file moved under since is no key's
                whole = keyed(f.read_bytes(), at)
                done = rewrite(f, keep, lambda x: unshaped(whole.get((i, x), x), values) if (i := next(n)) in at or (i, x) in whole else None, dry)
            except OSError as e:
                out.append(f"{RED} {name}: not scrubbed, {type(e).__name__}: {words.no_paths(str(e))[:80]}")
                continue
            lines = f"line{'s' * (len(done) > 1)} {', '.join(map(str, done[:8]))}{', ...' * (len(done) > 8)}"
            out.append(f"{ORANGE} {name}: would scrub {lines} ({kinds})" if dry else
                       f"{words.DONE} {name}: scrubbed {lines} ({kinds}), its copy in {keep.parent.name}/{keep.name}/")
    return out or [f"{words.DONE} scrub: no secret-shaped line"]


def exposed(root: Path) -> list[tuple[str, int]]:
    """(path under `root`, mode) of each file and folder, `root` too, that a group or other user can read: its read bit
    for them, every folder above it up to `root` searchable by them. A 0700 root hides everything in it. Links: not followed."""
    out, todo = [], [(root, 0o044)]                      # 0o044: the group and other read bits still reachable
    while todo:
        p, reach = todo.pop()
        with suppress(OSError):
            st = p.lstat()
            if (mode := stat.S_IMODE(st.st_mode)) & reach and not stat.S_ISLNK(st.st_mode):
                out.append((p.relative_to(root).as_posix(), mode))
            if stat.S_ISDIR(st.st_mode) and (inner := reach & (mode << 2)):   # x for a class, shifted onto its r bit
                todo += [(c, inner) for c in p.iterdir()]
    return sorted(out)


def repair(private: Path, state: Path, m: memory.Settings, flight: set[str], dry: bool = False,
           now: float | None = None, proc: Path = retention.PROC) -> list[str]:
    """A line per file with a NUL line: every day log, under the lock capture holds, then each room's assembled log
    and each transcript sessions.json binds, but those of a room in `flight` and any file a process holds open."""
    day, busy, files = retention.day(time.time() if now is None else now), retention.held(proc), []
    keep = (state if private.resolve().is_relative_to(REPO) else private) / "backups" / f"doctor-{day}"
    if m.daily.is_dir():
        with memory.daily_lock(m.daily):
            files = [(f"day log {p.name}", mend(p, True, keep, dry)) for p in sorted(m.daily.glob("*.md"))]
    bound = json.loads((state / "sessions.json").read_text()) if (state / "sessions.json").exists() else {}
    logs = [(r.name, "assembled log", r / "assembled.jsonl") for r in sorted((state / "rooms").glob("*"))]
    for room, what, p in logs + [(str(n), "transcript", Path(str(r.get("transcript") or ""))) for n, r in bound.items()]:
        if room not in flight and p.is_file() and ((st := p.stat()).st_dev, st.st_ino) not in busy:
            files.append((f"{room} {what}", mend(p, False, state / "trash" / day / "doctor", dry)))
    said = "would mend" if dry else "mended"
    return [f"{ORANGE} {what}: {said} line{'s' if len(n) > 1 else ''} {', '.join(map(str, n[:5]))}" for what, n in files if n]


def start(private: Path, state: Path, m: memory.Settings, flight: set[str]) -> str:
    """yerkd's crash repair before any room opens (`flight`: rooms a crash left with a message waiting); the
    morning line, for its log. A repair that cannot run is its own line and never stops yerkd's start."""
    try:
        save(state, time.time(), repair(private, state, m, flight))
        return line(state, time.time())[1]
    except Exception as e:                                  # a zeroed sessions.json, a folder it cannot write: the daily run says it
        return f"doctor: crash repair failed, {type(e).__name__}: {words.no_paths(str(e))[:120]}"


def drift(name: str, own: dict[str, Any], base: dict[str, Any]) -> str:
    """An owner room as rooms.toml writes it against [defaults] (`base`), one line, "" when it inherits clean: red for a default
    tool its own allow misses and its allow_remove does not name, orange for its own copy of a default, which is how the rooms
    come apart later."""
    mine = own["allow"] if isinstance(own.get("allow"), list) else None
    inherited = [t for t in base.get("allow", []) if t not in set(own.get("allow_remove") or [])]
    missing = [t for t in inherited if t not in mine] if mine is not None else []
    copies = ["allow"] if mine is not None and "allow" in base and set(mine) == set(inherited) else []
    servers = own["mcp"] if isinstance(own.get("mcp"), dict) else {}
    copies += [f"mcp.{s}" for s, v in (base.get("mcp") or {}).items() if servers.get(s) == filled(v, name)]
    said = [f"misses default tool{'s' * (len(missing) > 1)} {', '.join(missing)}"] if missing else []
    said += [f"carries a copy of the default {' and '.join([', '.join(copies[:-1]), copies[-1]] if len(copies) > 1 else copies)}"] if copies else []
    fix = ["add each to the room's allow or name it in allow_remove"] if missing else []
    fix += ["delete the copy so the room inherits [defaults]"] if copies else []
    return f"{words.NOT_DONE if missing else words.WORKING} room {name}: {'; '.join(said)}; in rooms.toml, {', and '.join(fix)}" if said else ""


def job_review(private: Path, state: Path, now: float, units: jobs.Systemd | None = None) -> list[str]:
    """The jobs as they stand, read only: a job whose room or account is not on file, a one-shot past its time still in the jobs file, a job's runs
    of the last day that did not start, were cut or are not delivered (unless its next run, begun inside the hour, ended well), a room that has not
    come to the reminders that wait for its turn, a recurring job that keeps failing, and a watch's findings held more than a day."""
    table, errors = jobs.load(path := private / jobs.FILE, now=0)
    if "(file)" in errors:
        return [f"{RED} jobs: the jobs file cannot be read ({words.no_paths(errors['(file)'])[:80]}); no job was reviewed"]
    if lost := jobs.unfit(path, units := units or jobs.Systemd(), (table, errors)):
        return [f"{RED} jobs: {lost}; no timer is touched until the file is put right, and no job was reviewed"]
    out, rs, accounts = list[str](), rooms(private), {a.name for a in load_accounts(private / "accounts.toml")}
    for n, j in table.items():
        out += [f"{RED} job {n}: room {j.room} is not in rooms.toml; add it there or give the job a room that is"] * (j.room not in rs)
        out += [f"{RED} job {n}: account {j.account} is not in accounts.toml; add it there or fix the job's account"] * bool(
            j.account and j.account not in accounts)
    if past := {n for n, j in table.items() if j.when == "at" and j.at_epoch <= now}:      # running: its own run takes it out
        out += [f"{ORANGE} job {n}: a one-shot whose time ({jobs.when_text(table[n].at_epoch, table[n].tz)}) has passed is still in the jobs file, not running; "
                f"`yerk schedule remove {n}`, or give it a time to come" for n in sorted(past - set(jobs.running_one_shots(
                    path, units, jobs.load(path, now)[1])))]
    try:
        with closing(sqlite3.connect((state / "ledger.sqlite").resolve().as_uri() + "?mode=rw", uri=True)) as db:   # never made
            runs = db.execute("SELECT id, kind, job, room, fired, result, delivery, lead(fired) OVER next, lead(result) OVER next, lead(delivery) OVER next, coalesce(ended, fired) "
                              "FROM job_runs WHERE fired >= ? OR delivery IN (?, ?) WINDOW next AS (PARTITION BY job ORDER BY fired, id) ORDER BY fired",
                              (now - DAY, jobs.HELD, jobs.WAITING)).fetchall()       # a SELECT alone: its -wal and -shm go as it closes
            taken = {m for m, in db.execute("SELECT message_id FROM inbound WHERE state = 'running'")}     # what a turn under way holds
            read = lambda job, limit, before=2**63 - 1: [dict(zip(("id", "kind", "ended", "result"), x)) for x in db.execute(  # noqa: E731
                "SELECT id, kind, ended, result FROM job_runs WHERE job = ? AND id < ? ORDER BY id DESC LIMIT ?", (job, before, limit))]
            failing = [failing_line(n, *f, next(jobs.ended(jobs.paged(read, job=n))), now) for n, f in jobs.failing_jobs(table, read).items()]
    except sqlite3.Error as e:
        return out + [f"{ORANGE} jobs: the ledger cannot be read ({e}); no run was reviewed"]
    bad, held, waits = dict[str, list[float]](), dict[str, list[float]](), dict[str, list[float]]()
    for rid, kind, job, room, fired, result, delivery, then, how, went, ready in runs:       # a stop is a person's: neither did not start nor cut; then: its next run's
        over = then is not None and then <= fired + 3600 and how in jobs.WELL and not str(went).startswith("undelivered")
        if delivery == jobs.WAITING:
            if jobs.told_id({"id": rid, "kind": kind}) not in taken:      # WAITING until the turn that has it ends, however long that is
                waits.setdefault(room, []).append(ready)  # a finding is there to hear from its run's end, a note from its time
        elif fired >= now - DAY and (result in ("did not start", "cut") and not over or str(delivery).startswith("undelivered")):
            bad.setdefault(job, []).append(fired)
        if delivery == jobs.HELD and fired < now - DAY:
            held.setdefault(job, []).append(fired)
    out += [f"{ORANGE} job {n}: {len(t)} of its runs in the last day did not start, were cut or are not delivered, the last at "
            f"{words.clock(t[-1], now)}; `yerk status --full` and the runs' folders say why" for n, t in bad.items()] + failing
    out += [f"{ORANGE} " + words.ROOM_WAITS.format(room=n, n=len(t), since=words.clock(min(t), now)) for n, t in waits.items() if min(t) <= now - 3600]
    return out + [f"{ORANGE} watch {n}: {len(t)} of its findings held more than a day, the oldest from {words.clock(t[0], now)}; "
                  "a daemon start tells them" for n, t in held.items()]


def failing_line(name: str, n: int, since: float, last: float, newest: dict[str, Any], now: float) -> str:
    """A recurring job whose runs keep failing (jobs.failing): orange in its first day, red from a day on, when it began and
    why its newest run failed in the words of its alert."""
    why, days = jobs.why(newest), int((now - since) // DAY)
    if now - since < DAY:
        return f"{ORANGE} " + (words.JOB_FAILING_1.format(name=name, at=words.clock(last, now), why=why) if n == 1 else
                               words.JOB_FAILING_N.format(name=name, n=n, since=words.clock(since, now), why=why))
    return f"{RED} " + words.JOB_FAILING_DAYS.format(name=name, span=f"{days} day{'s' * (days > 1)}", runs=f"{n} run{'s' * (n > 1)}",
                                                     since=words.clock(since, now), why=why,
                                                     folders="the runs' folders" if n > 1 else "the run's folder")


def worker_problems(state: Path, now: float) -> list[str]:
    """What workers reported broken in the last 7 days (the ledger's `problems`): one line for each kind and words, how many times
    and the last, the newest first, PROBLEMS at most and then how many more; a worker's of a room with people, whose words are not
    in the ledger, by its room and kind. A ledger with no such table is no problem and no error."""
    try:
        with closing(sqlite3.connect((state / "ledger.sqlite").resolve().as_uri() + "?mode=rw", uri=True)) as db:   # never made
            rows = db.execute("SELECT kind, what, CASE what WHEN '' THEN room ELSE '' END, count(*), max(at), worker FROM problems "
                              "WHERE at >= ? GROUP BY 1, 2, 3 ORDER BY 5 DESC", (now - 7 * DAY,)).fetchall()   # worker: max(at)'s row's
    except sqlite3.Error:
        return []
    out = [f"{ORANGE} " + (words.PROBLEM_FOUND if what else words.PROBLEM_FOUND_KEPT).format(
        kind=kind, what=what.removesuffix("."), room=room, n=f"{n} time{'s' * (n != 1)}", at=words.clock(at, now), id=worker)
        for kind, what, room, n, at, worker in rows[:PROBLEMS]]
    return out + [f"{ORANGE} " + words.PROBLEMS_MORE.format(n=len(rows) - PROBLEMS)] * (len(rows) > PROBLEMS)


def checks(private: Path, state: Path, conf: dict[str, Any], m: memory.Settings, now: float, last: dict[str, Any],
           found: list[str], dry: bool = False) -> dict[str, Any]:
    """Every check but the crash repair, each finding a line in `found`; returns the sizes and rule shape totals to keep."""
    def layout() -> None:
        for name in ("accounts.toml", "rooms.toml"):
            try:
                load_toml(private / name)
            except OSError as e:
                raise ValueError(f"{name} does not read: {e}") from e
        rs, known = rooms(private), ROOM_KEYS | addons.room_keys(state)     # an installed add-on's keys are known keys
        for n, c in rs.items():
            found.extend(f"{RED} room {n}: no {k} file; write {c[k]} in its layer folder or fix {k} in rooms.toml"
                         for k in ("persona", "rulebook", "voice") if c.get(k) and not (layer_dir(private, c) / str(c[k])).is_file())
            found.extend(f"{ORANGE} room {n}: rooms.toml key {k} is read by nothing; fix its name or delete it in rooms.toml"
                         for k in sorted(set(c) - known))
            found.extend([f"{RED} room {n}: no layer folder; `mkdir -m 700 {layer_dir(private, c)}`"] if not layer_dir(private, c).is_dir() else [])
            found.extend(f"{ORANGE} room {n}: gates_off names no rule {x}; it drops nothing" for x in c.get("gates_off") or [] if x not in gates.EXTERNAL)
        found.extend([f"{ORANGE} {words.GATES_OFF_OLD}"] if "off" in dict(conf.get("gates") or {}) else [])
        if base := room_defaults(load_toml(private / "rooms.toml")):     # each owner room as written, against [defaults]
            found.extend(x for n, c in rooms(private, own=True).items() if str(c.get("privacy", "owner")) == "owner" and (x := drift(n, c, base)))
        table = load_toml(private / jobs.FILE).get("jobs") if (private / jobs.FILE).is_file() else {}   # a cron line left in the jobs file
        found.extend(f"{RED} job {n}: {x}" for n, j in (table or {}).items() if isinstance(j, dict) and (x := jobs.cron_refusal(str(j.get("schedule", "")))))
        also = {(private / Path(str(x)).expanduser()).resolve() for c in rs.values() if isinstance(c.get("also"), list) for x in c["also"]}
        found.extend(f"{ORANGE} also root {r.name}: missing; put the folder back or drop it from also in rooms.toml"
                     for r in sorted(also | set(m.scope.roots[1:]) - set(m.uploads)) if not r.exists())
        named = [v for t in conf.values() if isinstance(t, dict) for k, v in t.items() if k.endswith(("_file", "_key")) and isinstance(v, str)]
        named += [str(r["token"]) for r in (load_toml(private / "accounts.toml").get("accounts") or {}).values() if r.get("token")]
        for p in (private / Path(x).expanduser() for x in named):
            mode = stat.S_IMODE(p.stat().st_mode) if p.is_file() else 0
            found.extend([] if mode == 0o600 else [f"{RED} secret {p.name}: " + (f"mode {mode:o}, not 600; `chmod 600 {p}`" if mode else
                                                                                   "missing; write it 0600 or fix its name in yerkd.toml or accounts.toml")])
        if (tx := dict(conf.get("texting") or {})) and (tmode := str(tx.get("mode") or "off")) != "off":   # texting/: on, so it must hold
            found.extend(f"{RED} [texting] {k}: not a number above 0; texting stays off" for k in (
                "burst_quiet", "burst_cap", "catch_up_hours", "hold_hours", "first_shot_window", "claim_seconds", "stale_minutes",
                "decide_seconds", "check_seconds", "parallel")
                         if k in tx and (isinstance(tx[k], bool) or not isinstance(tx[k], (int, float)) or tx[k] <= 0))
            for k in (k for k in ("first_shot", "send_delay", "morning", "quiet") if k in tx):    # as texting/sender.py reads them
                try:
                    tsender.quiet_of(tx[k]) if k == "quiet" else tsender.pair(tx[k], (0.0, 0.0))
                except ValueError as e:
                    found.append(f"{RED} [texting] {k}: {e}; texting stays off")
            found.extend([f"{RED} [texting] outbox: not a whole path on the Mac; live sends nothing"]
                         if tmode == "live" and not texts.WHOLE.fullmatch(str(tx.get("outbox") or "")) else [])
            found.extend([f"{RED} [texting] live with no host for the hands: no text can go; [imessage] host names the Mac (else ssh "
                          "in an owner room's add-on's mac.json), never one that begins with a dash"]
                         if tmode == "live" and not texts.head(texts.way(conf, rs, state)) else [])
            found.extend([f"{RED} [texting] mode: {tmode} is not off, dry or live"] if tmode not in ("dry", "live") else [])
            found.extend([f"{RED} [texting] no way to the Mac's bridge: texting stays off; [imessage] host and socket name it (else an "
                          "owner room's add-on's mac.json)"] if not texts.transport(texts.way(conf, rs, state)) else [])
            accts = load_accounts(private / "accounts.toml")                 # the check runs on an account's token alone (J28)
            found.extend([f"{RED} [texting] {words.TEXTING_NO_TOKEN}; `yerk accounts mint {accts[0].name}` makes one"]
                         if accts and not any(token_info(a, now)["token"] != "none" for a in accts) else [])
            try:
                tpeople.load(tpeople.path(private, tx))
            except (OSError, ValueError) as e:
                found.append(f"{RED} [texting] people: {e}; texting stays off")
            found.extend(f"{RED} [texting] {k}: {tx.get(k) or 'none'} is not an owner room in rooms.toml"
                         for k in ("report", "dry_report") if (k == "report" or tx.get(k)) and (
                             str(rs.get(str(tx.get(k) or ""), {"privacy": "none"}).get("privacy", "owner")) != "owner"
                             or rs.get(str(tx.get(k) or ""), {}).get("people")))
            off = rs.get(str(tx.get("report") or ""), {}).get("gates_off") or []     # its report room's own list
            found.extend([f"{RED} [texting] live with text-out off for its report room (its gates_off): no text goes, standing release "
                          "included"] if tmode == "live" and "text-out" in off else [])
            with suppress(OSError, ValueError):                   # the sender's last pass, while yerkd runs (J50)
                last = float(json.loads((state / "texting" / "status.json").read_text()).get("pass") or now)
                found.extend([f"{RED} [texting] the sender stopped {datetime.fromtimestamp(last):%H:%M}: no text is timed or sent; "
                              "`systemctl --user restart yerkd` starts it again"] if tmode in ("dry", "live") and now - last > 60 and status.alive(state) else [])

    def classes() -> None:
        for name in m.scope.files():
            with open(name, encoding="utf-8", errors="replace") as f:
                fm = memory.FRONT.match(f.read(400))            # where file_class reads it
            if fm:
                said = [v.strip() for k, _, v in (x.partition(":") for x in fm.group(1).splitlines()) if k.strip() == "class"]
                found.extend(f"{ORANGE} {Path(name).name}: class {v} is not one of {', '.join(memory.CLASSES)}; set its class: to one"
                             for v in said if v not in memory.CLASSES)
        for side in (s for r in m.scope.roots if r.is_dir() for s in r.rglob("*.class")):
            if (side.read_text().split() or [""])[0] not in memory.CLASSES:
                found.append(f"{ORANGE} {side.name}: not one of {', '.join(memory.CLASSES)}; write one of them in it")
        for p in sorted(m.daily.glob("*.md")):
            text = p.read_text(errors="replace").split("\n")
            bad = [i + 1 for i, x in enumerate(text) if x.strip() and "\0" not in x and not reads(x.encode(), True)]
            found.extend([f"{ORANGE} day log {p.name}: no day header; make its first line `# {p.stem}`"] if not memindex.DAY_HEAD.match(text[0]) else [])
            found.extend([f"{ORANGE} day log {p.name}: line {', '.join(map(str, bad[:5]))} does not parse; rewrite it in the day-log line shape"] if bad else [])

    def tokens() -> None:
        unknown = []
        for a in load_accounts(private / "accounts.toml"):
            if a.token_file and a.token_file.is_file():        # none: the config folder's own login, refreshed by Claude Code
                try:
                    issued = isinstance(d := json.loads(a.token_file.read_text()), dict) and bool(d.get("issued"))
                except ValueError:
                    issued = False                              # a bare pasted token: its file's time is no issue date
                if not issued:
                    unknown.append(a.name)
                elif (t := token_info(a, now))["token"] != "ok":
                    found.append(f"{RED if t['days_left'] <= 0 else ORANGE} token {a.name}: {t['days_left']} days left; `yerk accounts mint {a.name}`")
        found.extend([f"{ORANGE} token expiry unknown: {', '.join(unknown)}; `yerk accounts mint {unknown[0]}` dates it"] if unknown else [])

    def index() -> None:            # a scope change is said once, until the index runs on the new roots (its meta key moves)
        if (r := memindex.check(m.index_db, m.scope))["status"] == "scope-changed":
            said["scope"] = m.scope.key()
        if r["status"] not in ("fresh", "pending") and not (r["status"] == "scope-changed" and last.get("scope") == said["scope"]):
            found.append(f"{RED if r['status'] == 'failure' else ORANGE} memory index: {r['status']}"
                         f"{', still on the roots before a room came or went' * (r['status'] == 'scope-changed')}; {INDEX}")
        built = float(kept_json(m.mentions).get("built") or 0)
        src = Builder(m.mentions, m.roots_for_mentions, m.curated, m.mentions_exclude)
        if max((t / 1e9 for p, (_, t) in m.scope.files().items() if src.is_source(Path(p))), default=0.0) > built + memindex.GRACE:
            found.append(f"{ORANGE} mention index: older than a fact file; {INDEX}")
        if (e := memory.meaning_state(m)) in ("no-index", "empty"):
            found.append(f"{ORANGE} meaning search: {e}; {INDEX}")

    def hooked() -> None:
        if (live := status.ask(state) if status.alive(state) else None) is None:
            found.append(f"{ORANGE} hooks: not checked, no yerkd answers; `systemctl --user start yerkd`")
            return
        url = f"http://127.0.0.1:{json.loads((state / 'yerkd.json').read_text())['port']}/hook"
        for n in sorted({str(u["name"]) for u in live.get("units", [])} - {"yerkd"}):
            got = json.loads((state / "rooms" / n / "settings.json").read_text()).get("hooks") or {}
            want = hooks.settings_for(url)              # each posts to yerkd's own port, but for the one that prints a file (PreCompact)
            if set(got) != set(want) or any(h.get("type") != "command" or (url in str(want[k])) != (url in str(h.get("command")))
                                            for k, e in got.items() for x in e for h in x.get("hooks", [])):
                found.append(f"{RED} room {n}: hooks not as yerkd puts them; `systemctl --user restart yerkd` writes them again")

    def modes() -> None:             # the example layer is a public checkout: a private folder of the owner's own only
        for what, root in (("private folder", private), ("state folder", state)):
            if not (root == private and private.resolve().is_relative_to(REPO)) and (seen := exposed(root)):
                found.append(f"{RED} {what}: other users can read {len(seen)} of its files and folders, first "
                             f"{'the folder itself' if seen[0][0] == '.' else seen[0][0]} ({seen[0][1]:o}); `chmod 700 {root}`")

    def leaks() -> None:             # memory, imports and every room's inbox: said, scrubbed by command
        hits = [(f, n, kind) for f, hs in leaked(private, m, now).items() for n, kind in hs]
        for dot, said, of in ((RED, words.SECRET_LINES, ""), (RED, words.SAVED_PASSWORDS, SAVED), (RED, words.SAVED_CARDS, CARD),
                              (ORANGE, words.ONE_TIME_CODES, CODE)):
            if mine := [h for h in hits if (h[2] if h[2] in (SAVED, CARD, CODE) else "") == of]:   # a key, password or token; a saved one or card; a code
                (f, n, kind), files = mine[0], len({h[0] for h in mine})
                found.append(f"{dot} " + said.format(n=len(mine), files=f"{files} file{'s' * (files > 1)}", kind=kind,
                                                     first=f"{label(f, private, state)}:{n}"))

    def browsers() -> None:          # a person's room's browser.env made a folder: its browser takes no login, make refuses (need 160)
        try:
            persons = [n for n, c in rooms(private).items() if str(c.get("privacy", "owner")) != "owner"]
        except (OSError, ValueError, SystemExit):              # rooms.toml unreadable: layout says why, once
            return
        found.extend(f"{RED} " + words.BROWSER_FOLDER_DOCTOR.format(room=n) for n in logins.folded(private, persons))

    def overrides() -> None:         # a room's own settings file that does not read: a start says it in the log alone (2026-12-26)
        try:
            names = list(rooms(private))
        except (OSError, ValueError, SystemExit):              # rooms.toml unreadable: layout says why, once
            return
        for n in names:
            try:
                override_kept(state, n)
            except OverrideUnread:
                found.append(f"{ORANGE} " + words.OVERRIDE_DOCTOR.format(room=n))

    now_sizes: dict[str, int] = {}

    def growth() -> None:
        sizes = {"state folder": state, "memory tree": m.root, **{f"room {r.name}": r / "work" for r in sorted((state / "rooms").glob("*"))}}
        now_sizes.update({k: used(p) for k, p in sizes.items() if p.exists()})
        mb = (conf.get("doctor") or {}).get("growth_mb", GROWTH_MB)
        mb = mb if isinstance(mb, (int, float)) and not isinstance(mb, bool) and mb > 0 else GROWTH_MB
        days = (now - float(last.get("sized", 0))) / DAY
        for k, n in now_sizes.items():
            if days >= 0.75 and k in last.get("sizes", {}) and (n - last["sizes"][k]) / days > mb * 1e6:
                found.append(f"{ORANGE} {k}: grew {words.size(n - last['sizes'][k])} in {days:.0f} day{'s' if round(days) != 1 else ''}; "
                             "`yerk retention --dry-run` says what the sweep would move")

    def plates() -> None:                                       # the disk workers stand on ([workers] scratch): gone, or still nearly full
        if (at := scratch(dict(conf.get("workers") or {}), state)) is not None:       # though the night's sweep gave back what it may
            v = space(at)
            found.extend([f"{RED} {words.DISK_GONE}"] if v is None else [f"{ORANGE} " + words.DISK_LOW.format(
                left=words.size(v.f_bavail * v.f_frsize), of=words.size(v.f_blocks * v.f_frsize))] if low(v, retention.EARLY) else [])

    def high() -> None:                                         # yerk-index's memory cap against its unit's rule (F1, 2026-10-21)
        from . import embeddings                                # numpy stays out of yerkd, which imports this module
        e, f = (st := memory.index_status(m)).get("embeddings") or {}, retention.PROC / str(st.get("pid")) / "cgroup"
        cg = next((x[3:] for x in f.read_text().splitlines() if x.startswith("0::")), "") if f.is_file() else ""
        got = int(t) if cg and (p := CGROUP / cg.lstrip("/") / "memory.high").is_file() and (t := p.read_text().strip()).isdigit() else 0
        held = int((st.get("pin") or {}).get("bytes", 0))      # recall-warm: the keyword tables' pages the index holds mapped
        need = embeddings.HIGH_BASE + -(-int(e.get("vectors", 0)) // embeddings.BLOCK) * embeddings.BLOCK * (2 * int(e.get("width", 256)) + 20)
        found.extend([f"{ORANGE} memory index: memory capped at {got >> 20}M, under the {(need + held) >> 20}M its unit's rule gives "
                      f"{int(e.get('vectors', 0)):,} vectors" + (f" and {held >> 20}M of pinned keyword pages" if held else "")
                      + "; raise MemoryHigh with `systemctl --user edit yerk-index`"] if 0 < got < need + held else [])

    def apart() -> None:                                        # one memory group for yerkd and every room (cgroups.py)
        at = retention.PROC / str(json.loads((state / "yerkd.json").read_text())["pid"]) if status.alive(state) else None
        argv = cmd.read_bytes().split(b"\0") if at and (cmd := at / "cmdline").is_file() else []     # another program's pid by now: not said
        if at and any(a.rpartition(b"/")[2] in deploy.YERKD for a in argv) and not cgroups.handed(at / "cgroup"):
            found.append(f"{ORANGE} {words.ROOMS_TOGETHER}")

    def fenced() -> None:                                       # a kernel that scopes no signals: every unit starts with no wall (scope.py)
        found.extend([] if scope.walled() else [f"{ORANGE} {words.NO_SIGNAL_WALL}"])

    def backfill() -> None:                                     # the meaning backfill failing cycle after cycle (F2)
        e = memory.index_status(m).get("embeddings") or {}
        if e.get("paused") and (n := int(e.get("streak", e.get("failed", 0)))) >= STUCK:     # an index from before streak: failed
            found.append(f"{ORANGE} meaning search: backfill paused after {n} failures: "
                         f"{words.no_paths(' '.join(str(e.get('last_error')).split()))[:100]}; {INDEX} once the cause is fixed")

    def cites() -> None:                                        # two roots of one folder name and one cite: it opens only one (F3)
        named = [memory.cite(m, r) for r in m.scope.roots]
        found.extend(f"{ORANGE} memory roots: {named.count(n)} share the cite {n}; rename one of the folders"
                     for n in sorted(set(named)) if named.count(n) > 1)

    def moved() -> None:                                        # the files a moved owner room brought, with no sidecar: no recall finds them
        for n, c in rooms(private).items():
            if str(c.get("privacy", "owner")) != "owner" or not (f := attachments_dir(private, n, c)).is_dir():
                continue
            pics, sheets = len(pictures.pending(f, True)), len(files.pending(f, True))
            listed = f in m.scope.roots and f in [(private / Path(str(x)).expanduser()).resolve() for x in c.get("also") or []]
            cmds = "; ".join(x.format(room=n, folder=f) for x in words.BACKFILLS)
            found.extend([f"{words.WORKING} " + words.MOVED_IN.format(room=n, pics=pics, sheets=sheets, folder=f, commands=cmds)
                          + ("" if listed else words.MOVED_UNLISTED)] if pics or sheets else [])

    shaped, weekly, said = dict[str, int](), list[str](), {"scope": ""}

    def ruleshape() -> None:        # every room's rule files against the prompting guide: the counts a weekly line, a rule filed today daily
        rs, limits = rooms(private), dict(budgets().get("shape") or {})
        r = rule_shape.check(private, m, rs, dict(conf.get("docs") or {}), now)
        found.extend(f"{ORANGE} {x}" for x in rule_shape.findings({**r, "files": {}, "twice": {}}, limits))
        counted, t, before = rule_shape.findings({**r, "fresh": []}, limits), rule_shape.totals(r), last.get("shape") or {}
        up = {k: t[k] - int(before.get(k, 0)) for k in (*rule_shape.COUNTS, "twice") if t[k] > int(before.get(k, 0))}
        if counted and (up or time.localtime(now).tm_wday == SUNDAY):     # Sunday's run, or a day a count rose
            counts = ", ".join(f"{t[k]} {'topics said twice' if k == 'twice' else k}" + (f" (+{up[k]})" if k in up else "")
                               for k in (*rule_shape.COUNTS, "twice") if t[k])
            weekly.append(f"{ORANGE} {words.SHAPE.format(counts=counts)}; {len(counted)} past budgets.toml [shape], `yerk docs shape` names each line")
        shaped.update(t)
        at = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
        for name in [] if dry else r["rooms"]:                  # each room's own report, of its class: docs/shape/<room>.md
            (out := docs.root(state) / "shape").mkdir(mode=0o700, parents=True, exist_ok=True)
            write_private(out / f"{re.sub(r'[^\w.-]', '-', name)}.md",
                          f"---\nclass: room\nroom: {room_id(name, rs[name])}\n---\n" + rule_shape.report(name, r, limits, at))

    def code() -> None:                                         # yerk-index on older code than yerkd (four hours, 2026-10-20)
        ran, ix = ((status.ask(state) or {}) if status.alive(state) else {}).get("commit"), deploy.indexed(state)
        if ran and ix and ran != ix and not deploy.stays(state, private, REPO):    # on another commit, yet on the same code: a deploy left it up
            found.append(f"{ORANGE} memory index: runs {ix[:7]}, yerkd {str(ran)[:7]}; {INDEX}")

    def fits() -> None:                                         # a part past its line goes out cut (2026-10-22), a topic rule on demand
        over: dict[tuple[str, str], tuple[int, int, list[str]]] = {}      # (part, its file) -> its size, its line, the rooms
        b = budgets(load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {})   # uncapped: nothing is cut
        for n, c in rooms(private).items() if not uncapped(b) else []:
            for p in (p for p in session_start(private, c, b, rules=m.root / memory.RULES) if p.over):
                over.setdefault((p.name, p.source), (p.raw, int(p.budget or 0), []))[2].append(n)
        for (part, src), (raw, cap, names) in over.items():
            found.append(f"{RED} {Path(src).name or part}: {part} over its line by {raw - cap:,} characters ({raw:,} of {cap:,}), cut "
                         f"at every session start in {', '.join(names)}; raise its line in budgets.toml or trim the file")
        tier = [(x.whole, x.line) for x in lesson_files.store(m.root) if x.body] if lesson_files.converted(m.root) else [
            (x, x) for x in memory.live_rules(m.root / memory.TOPIC_RULES)]          # (what rides, the line its words and rooms are read off)
        most, on_file = NONE if uncapped(b) else int(b["per_message"]["on_hit"]["rules"]), set(rooms(private))
        never = [memory.topic(y) for x, y in tier if chars(x) + 1 > most - chars(TOPICAL) or (sc := memory.scope(y)) is not None and not sc & on_file]
        found.extend([f"{words.WORKING} {lesson_files.DIR + '/' if lesson_files.converted(m.root) else memory.TOPIC_RULES}: {len(never)} topic rule{'s' * (len(never) != 1)} never load, first \"{never[0]}\": "
                      f"longer than the per-message rules part's {most:,} or kept to no room in rooms.toml; shorten it or fix its [rooms: ...]"] if never else [])

    def starts() -> None:           # a room owed more than a message tells it: a correction that never reached it (2026-12-25)
        most, table = carries(budgets(conf)), SessionTable(state / "sessions.json").load()
        rows = [(n, c, *owed_each(state / "rooms" / n, str((table.get(n) or {}).get("session_id") or ""), private, c, m.root / memory.RULES, n))
                for n, c in rooms(private).items()]
        if not (rows := [r for r in rows if r[3] > most]):
            return
        with closing(Ledger(state / "ledger.sqlite")) as ledger:
            said = [words.owed_room(n, lessons, own) + (
                words.OWED_WAITS.format(room=n) if not flag(c.get("freshen", True)) or way_back(state, n).get("back") else "")
                for n, c, lessons, _, own in rows if (ledger.last_received(n) or 0) > now - UNWRITTEN]
        found.extend([f"{ORANGE} {words.OWED.format(rooms=', '.join(said))}"] if said else [])

    def timers() -> None:           # a timer in units/ the box never installed (yerk-curate.timer, 2026-10-24) or turned off
        if private.resolve().is_relative_to(REPO):
            return                  # the example layer: a public checkout's units are no box's
        names = sorted(p.name for p in (REPO / "units").glob("*.timer"))
        if len(got := systemctl("is-enabled", *names).stdout.split()) != len(names):
            raise OSError("systemctl --user is-enabled did not answer for every timer")
        found.extend(f"{ORANGE} timer {t}: {s}; " + ("`yerk deploy --timers` installs and enables it" if s == "not-found" else
                                                     f"`systemctl --user enable --now {t}`") for t, s in zip(names, got) if s != "enabled")

    def backed() -> None:                                       # one bad disk takes an install with no backup (2026-10-24)
        b, run = backup.newest(private, state), backup.last(state)
        if run is not None and run.get("ok") is False and not (b and b["at"] > run["at"]):  # a failed night, said that morning, until an archive is newer
            found.append(f"{RED} " + (words.BACKUP_FAILED if b else words.BACKUP_FAILED_NONE).format(
                ago=words.span(now - run["at"]), why=words.no_paths(str(run.get("why") or "")), age=words.span(now - b["at"]) if b else ""))
        elif b is None and "backup" in conf:                    # a [backup] table: the owner set it up, and nothing landed
            found.append(f"{RED} backup: none in {backup.settings(private, state)[0].name}; `yerk backup` makes one, yerk-backup.timer each night")
        elif b is not None and now - b["at"] > backup.STALE:
            found.append(f"{RED} backup: the newest, {b['name']}, is {(now - b['at']) / 3600:.0f} h old, past 36 h; is yerk-backup.timer on?")

    def lesson_shape() -> None:     # the whole store against the Claude docs' lesson shape and its pinned sentences, daily
        found.extend(f"{ORANGE} {x}" for x in lessons(private, state, m, now, dry))

    def feed() -> None:             # a [location] table whose phone stopped sending: no room knows the owner's place, and none can say why
        if (loc := location.settings(conf.get("location"), private)) and (said := location.stopped(loc, datetime.fromtimestamp(now, timezone.utc))):
            found.append(f"{ORANGE} {said}")

    def from_line() -> None:        # each email under the bare address, no name on its From line (need 102, 2026-11-16)
        found.extend([f"{ORANGE} {words.EMAIL_NAME_MISSING}"] if emails.nameless(dict(conf.get("gmail") or {})) else [])

    def holds() -> None:            # [deploy]'s own waits (deploy.Waits): one that does not read refuses each deploy, one that names no room holds none
        waits = deploy.Waits(conf)
        found.extend(f"{RED} {words.SETTING_REFUSES.format(key=k, why=why)}" for k, why in waits.unread)
        try:
            names = list(rooms(private)) if waits.rooms else []
        except (OSError, ValueError, SystemExit):              # rooms.toml unreadable: layout says why, once
            return
        found.extend(f"{ORANGE} {words.WAITS_FOR_NONE.format(name=x)}" for x in waits.rooms if not any(fnmatchcase(r, x) for r in names))

    for what, check in (("layout", layout), ("jobs", lambda: found.extend(job_review(private, state, now))),
                        ("workers' problems", lambda: found.extend(worker_problems(state, now))), ("classes", classes), ("tokens", tokens), ("index", index), ("hooks", hooked),
                        ("modes", modes), ("secrets", leaks), ("browser files", browsers), ("rooms' own settings", overrides), ("disk", growth), ("workers' disk", plates), ("memory cap", high), ("rooms' memory", apart), ("signals", fenced), ("backfill", backfill),
                        ("cites", cites), ("code", code), ("rule shape", ruleshape), ("lesson shape", lesson_shape), ("fit", fits), ("rooms' starts", starts),
                        ("moved in", moved), ("backup", backed), ("email name", from_line), ("location", feed), ("a deploy's waits", holds),
                        ("timers", timers)):
        try:
            check()
        except (Exception, SystemExit) as e:                    # a check that cannot run is a line; the others still run
            found.append(f"{ORANGE} {what}: not checked, {type(e).__name__}: {words.no_paths(str(e))[:80]}")
    old = (now - float(last.get("sized", 0))) / DAY < 0.75     # tomorrow compares against the run a day before it
    return {"sizes": last.get("sizes", {}) if old else now_sizes, "sized": last.get("sized", 0) if old else now, "shape": shaped,
            "weekly": weekly, "scope": said["scope"]}


LESSON_NEED = "the rule store kept in the Claude docs' lesson shape"            # the need the daily run files and folds into
PIN_NEED = "the lesson checks re-pinned to the Claude docs' sentences that moved"
MODEL_NEED = "the prompting page of a model a room runs added to the pages yerk docs fetches"   # shape.unpaged


def store_read(private: Path, state: Path, m: memory.Settings, parts: bool = False) -> tuple[dict[str, Any], dict[str, Any], dict[str, list[str]]]:
    """The store against the lesson shape as the daily run reads it (shape.store on the pages of every model a room runs), with
    yerkd.toml and the rooms by model it read by; `yerk curate --rules` reads the same, so it proposes a keep for each lesson found.
    `parts`, the daily run's: every lesson against the six parts too, its clash by curate.same's lines, their rows built once."""
    from .config import models
    try:
        conf = load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {}
        confs = rooms(private)
        by = rule_shape.run_by(confs, state, models(conf))
    except (OSError, ValueError):      # rooms.toml or yerkd.toml unreadable: the pages every room reads; layout and fit say why
        conf, by, confs = {}, {}, {}
    topics, built = rule_shape.install(dict(conf.get("docs") or {}))[0], list[list[dict[str, Any]]]()

    def hits(job: str, text: str) -> list[dict[str, Any]]:
        from . import curate           # curate imports this module
        built[:] = built or [curate.same_rows(private, m, confs)]
        return curate.same(private, m, confs, job, text, topics, built[0])
    return rule_shape.store(m, dict(budgets().get("shape") or {}), docs.root(state), rule_shape.pages(by), hits if parts else None,
                            confs), conf, by


def misses(private: Path, rows: list[list[Any]]) -> dict[str, list[list[str]]]:
    """shape.store's "parts" by the room that owns each lesson, the room in its `filed:` (a gone or sealed room's, the machine room's),
    oldest lesson first, one [cite, line] a part, the line the room rewrites from (shape.part_lines)."""
    try:
        confs = rooms(private)
    except (OSError, ValueError):
        confs = {}
    machine = next((n for n, c in confs.items() if c.get("role") == "machine"), "")
    out: dict[str, list[list[str]]] = {}
    for at, _, filed, job, got, *fix in sorted(rows, key=lambda r: str(r[2]).partition(", ")[2]):
        room = str(filed).partition(",")[0].strip()
        if room not in confs or str(confs[room].get("privacy", "owner")) != "owner" or flag(confs[room].get("sealed")):
            room = machine
        out.setdefault(room, []).extend([at, f'job "{job}", {x}'] for x in rule_shape.part_lines(got, since=False, fixes=next(iter(fix), None)))
    return out


def lessons(private: Path, state: Path, m: memory.Settings, now: float, dry: bool = False,
            post: Callable[[dict[str, Any]], dict[str, Any]] | None = None) -> list[str]:
    """The daily run of the Claude docs' lesson shape: every pinned sentence against its fetched page, the whole rule store against shape.LESSON,
    the index against code-memory's limits. Its lines are the doctor's, kept in docs/shape/lessons.md; a finding files a need (needs.file) so the
    pipeline builds the fix, and says one line in the machine room once a day. The pages read follow the models the rooms run (shape.pages)."""
    from . import needs
    limits, root = dict(budgets().get("shape") or {}), docs.root(state)
    r, conf, by = store_read(private, state, m, parts=not dry)      # a dry run writes no misses, so reads none
    out = rule_shape.unpaged_lines(rule_shape.unpaged(by, docs.pages(dict(conf.get("docs") or {})))) + \
        rule_shape.store_findings(r, limits, root, uncapped(budgets(conf)))
    if dry:
        return out
    with lesson_files.misses_lock(state):      # whole: a miss fixed since is gone, and so is the record of the rooms told
        write_private(state / lesson_files.MISSES, json.dumps(misses(private, r.get("parts", []))))
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    (folder := root / "shape").mkdir(mode=0o700, parents=True, exist_ok=True)
    write_private(folder / "lessons.md", "---\nclass: private\n---\n" + rule_shape.store_report(r, out, day))
    if not out:
        return out
    machine = next((n for n, c in rooms(private).items() if c.get("role") == "machine"), "")
    kinds = {PIN_NEED: [x for x in out if x.startswith("docs moved")], MODEL_NEED: [x for x in out if x.startswith("docs: no prompting")]}
    sized = [x for x in out if x.startswith(rule_shape.SIZED)]          # a measurement: said, never a need
    yours = [x for x in out if x.endswith(words.LESSON_YOURS)]          # a keep settles it: the owner's word, which no build supplies
    kinds[LESSON_NEED] = [x for x in out if x not in kinds[PIN_NEED] + kinds[MODEL_NEED] + sized + yours]
    filed = [needs.file(m, state, machine or "doctor", f"doctor-lessons-{day}", now=now, tried=said[0], needed=need,
                        asked="the owner's order of 2026-11-09: every rule written the way the Claude docs say, never out of date",
                        mine=lambda _room: True)        # the owner's machine's filing, whatever name it carries
             for need, said in kinds.items() if said][:1]
    if machine:
        s = "s" * (len(out) != 1)
        line = (words.LESSONS_LINE.format(first=next(x for x in out if x not in yours + sized), n=len(out), s=s,
                                          need=f"{filed[0].get('day', day)} {filed[0].get('n', '')}".strip()) if filed
                else words.LESSONS_YOURS_LINE.format(first=yours[0], n=len(out), s=s) if yours else sized[0])
        with suppress(OSError, ValueError):
            (post or (lambda p: jobs.post_control(state, p, 60)))({"machine": {"room": machine, "text": line, "key": f"doctor-lessons-{day}"}})
    return out


def load(state: Path) -> dict[str, Any]:
    return dict(kept_json(state / LAST))


def save(state: Path, now: float, repaired: list[str], full: dict[str, Any] | None = None) -> None:
    """doctor.json: the last full run (time, findings, sizes), and the repairs of the last day, from any run."""
    d = {**json_to_change(state / LAST), **(full or {})}
    d.setdefault("since", now)                              # when this install's doctor.json was first written (line)
    d["repaired"] = [r for r in d.get("repaired", []) if now - r["at"] <= DAY] + [{"at": now, "line": x} for x in repaired]
    write_private(state / LAST, json.dumps(d))


def run(private: Path, state: Path, dry: bool = False, now: float | None = None, proc: Path = retention.PROC,
        flight: Callable[[Path, Ledger, list[str]], set[str]] = retention.in_flight, refresh: bool = False) -> list[str]:
    """One run: the crash repair, the docs when due (`refresh`: `yerk doctor`, the daily unit), then the checks; every line,
    nothing changed when `dry`, else kept."""
    now = time.time() if now is None else now
    conf = load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {}
    m, found, last = memory.settings(private, state, dict(conf.get("memory", {}))), list[str](), json_to_change(state / LAST)
    names, ledger = [r.name for r in (state / "rooms").glob("*")], Ledger(state / "ledger.sqlite")
    try:
        busy = flight(state, ledger, names)
    finally:
        ledger.close()              # before the checks: its -wal and -shm files go with it, never counted as the install's
    try:
        fixed = repair(private, state, m, busy, dry, now, proc)
    except PermissionError as e:                                # behind a unit's wall no file is known free: none mended, the checks run
        if e.strerror != retention.WALLED:
            raise
        fixed, found = [], [f"{ORANGE} doctor: nothing mended, {retention.WALLED}; the nightly run mends"]
    if refresh and not dry and docs.due(state, dict(conf.get("docs") or {}), now):     # daily; a failure tries again next run
        try:
            found.extend(f"{ORANGE} {x}; `yerk docs refresh` tries again" for x in docs.failed(docs.refresh(state, dict(conf.get("docs") or {}), now=now)))
        except Exception as e:                                  # a refresh that cannot run is a line; the checks still run
            found.append(f"{ORANGE} docs: not refreshed, {type(e).__name__}: {words.no_paths(str(e))[:80]}")
    kept = checks(private, state, conf, m, now, last, found, dry)
    if not dry:
        save(state, now, fixed, {"at": now, "findings": found, **kept})
    return fixed + found + kept["weekly"]


def main(private: Path, state: Path, dry: bool = False, refresh: bool = False, scrubbing: bool = False) -> int:
    """A line per repair and finding, each its severity first (red, orange), and the weekly rule-shape line on a Sunday or
    a day a count rose; one green line when there is none. Exits 1 when there was any, 2 when it could not run; a settings file that does not read is kept for
    the morning and raised. With `scrubbing`, the scrub alone (scrub), exit 0, 1 when a file could not be scrubbed."""
    try:
        out = scrub(private, state, dry) if scrubbing else run(private, state, dry, refresh=refresh)
        code = int(any(x.startswith(RED) for x in out)) if scrubbing else 1
    except Exception as e:                                      # yerkd.toml unreadable, the state folder gone
        out, code = [f"{RED} doctor failed: {type(e).__name__}: {words.no_paths(str(e))[:120]}"], 2
        if not dry and not scrubbing:
            save(state, time.time(), [], {"at": time.time(), "findings": out})
        if isinstance(e, Unread):                               # kept for the morning; what `yerk doctor` says of it is cli.main's
            raise
    for x in out or [f"{words.DONE} {words.DOCTOR_OK}"]:
        print(x)
    return code if out else 0


def line(state: Path, now: float) -> tuple[str, str]:
    """The morning diff's (finding key, line): the last full run's findings and the last day's repairs, the count and
    the first; not run yet, a plain line, in an install's first two days with no full run; unknown after them or with none in the last day."""
    d = load(state)
    if not d.get("at") and now - float(d.get("since", now)) <= 2 * DAY:    # a new install's first two days: not run yet, no fault
        return "", words.line(f"{words.PLAIN} {words.DOCTOR_NOT_YET}")
    if now - float(d.get("at", 0)) > DAY:
        return "unknown doctor", words.line(f"{words.NOT_DONE} " + words.UNKNOWN.format(what="doctor", why=words.NO_RUN))
    found = [*(r["line"] for r in d.get("repaired", []) if now - r["at"] <= DAY), *d.get("findings", [])]
    if not found:
        return "", words.line(f"{words.DONE} {words.DOCTOR_OK}")
    first = found[0][2:] if found[0][:1] in (RED, ORANGE) else found[0]       # a line from before severities has none
    dot = ORANGE if all(x.startswith(ORANGE) for x in found) else RED
    return f"doctor {first}", words.line(f"{dot} " + words.DOCTOR.format(n=len(found), first=first))


def shape_line(state: Path, now: float) -> tuple[str, str] | None:
    """The morning diff's rule-shape line: the last full run's weekly line (a Sunday's, or a day a count rose); none else."""
    d = load(state)
    if now - float(d.get("at", 0)) > DAY or not (weekly := d.get("weekly")):
        return None
    return "", words.line(str(weekly[0]))
