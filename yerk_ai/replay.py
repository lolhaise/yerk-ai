"""`yerk replay`: would the version about to ship answer last week's real tool calls as the one that runs does? Both are asked about every call the
rooms and their workers made, and each one they answer differently is listed. No model is used, nothing is run, sent or asked of a live daemon, and
nothing is written but this module's own files under <state>/replay/.
- The record (record): every tool call since a time, whole, as the gate is handed it, read off Claude Code's own transcripts.
- The asker (Asker): this same file run as a program over one version's tree, behind a deploy's wall. That tree's own Yerkd.pre_tool and
  gates.worker_check answer each call, on a bare daemon: a field a rule reads is filled by the constructor's own line for it, so no list is kept here.
- The second asking (again): each call that looked for a guarded file the wall hides, asked once more, told whether this box has it and of what kind.
- The comparison (compare, trusted): the calls answered differently, in kinds, and every reason the replay is not to be believed. The running
  version runs it and the new one's own file asks both, so what passes between the two (ask's four arguments, the facts, the lines) may gain keys
  and never lose one.
A replay that could not see says so and never says "the same" (Blind, known); what it never sees is its last line (NOT_SEEN). A call's text is
printed nowhere; the list of the calls that differ is the owner's own file, 0600, and a call of a room with people stands there without its input."""
from __future__ import annotations

import sys

if __name__ == "__main__" and not sys.flags.safe_path:     # run by its path: this package's own folder is first on the path, and
    del sys.path[0]                                        # a module of ours must not stand in for one of Python's

import argparse
import ast
import bisect
import builtins
import contextlib
import errno
import hashlib
import importlib
import inspect
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import threading
import time
import tomllib
import traceback
from collections import Counter, defaultdict
from collections.abc import Callable, Generator, Iterable, Iterator
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple, NoReturn

SETTINGS = ("rooms.toml", "yerkd.toml")                    # what a version reads of the private folder for its gates, given to it whole
FOLDER, KEPT_DAYS = "replay", 7                            # under the state folder; a list there is kept so many days
LIMIT, CAP = 900.0, 900.0                                  # seconds: a deploy's whole replay; one version's asking, by the command
SAYS = 250                                                 # calls between two lines of an asker's that say how far it is
FEWEST, ON_RECORD, AGREE = 20, 0.9, 0.99                   # calls below which a share says nothing; the share of a room's calls, of the known answers
GOES = ("go", "rewrite", "release", "said-first", "standing", "alone")   # the decisions that let a call run; any other stops it
PASS = {"gate": "", "decision": "go", "rule": "", "say": "", "line": "", "runs": ""}
NO_ANSWER = ("BLIND", "ERROR")                             # an answer's `gate` where the version gave none
NOW_GOES, NOW_STOPS = "asked or refused before, goes now", "went before, asked or refused now"
OTHER_STOP, OTHER_GO = "stopped both times, another way", "goes both times, another way"
MADE_UP = "a made-up call"
ROUNDS = 5                                                 # times a call is asked again at most: what it looks for next can hang on what it was told
NOT_SEEN = ("not asked, since no replay of the gate sees them: what a tool refuses inside itself after the gate (a worker's start, a job's "
            "booking), a browser step stopped by one that failed before it in its message, Claude Code's own permission lists and the sandbox")
TABLES = ("gates.py", "unwrap.py", "deletes.py", "lifted/shellguard.py", "lifted/hardline.py")    # the files whose tables are rules
Answer = dict[str, Any]


class Late(Exception):
    """The replay's time is up, with `asked` of the record's `of` calls asked of both versions; `of` 0: the record was not read to its end."""
    def __init__(self, asked: int = 0, of: int = 0):
        super().__init__(asked, of)
        self.asked, self.of = asked, of


class CannotRun(Exception):
    """No replay: its message says why, in words that hold nothing of a call."""


# -- the record
class Session(NamedTuple):
    """Whose a session is, by the ledger's word: its room, and a worker's id, folder and start."""
    room: str
    worker: str = ""
    folder: str = ""
    began: str = ""


def iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def when(text: Any) -> float:
    """A transcript line's time; 0 for one that is none."""
    try:
        at = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).timestamp()


def sessions(state: Path, since: float) -> tuple[dict[str, Session], dict[str, int]]:
    """Each session with a call since `since` and whose it is, and how many calls each room's gate was asked about. No ledger: none."""
    if not (state / "ledger.sqlite").is_file():
        return {}, {}
    with contextlib.closing(sqlite3.connect(f"file:{state / 'ledger.sqlite'}?mode=ro", uri=True)) as db:
        want = {s: Session(r) for r, s in db.execute("SELECT DISTINCT room, session_id FROM hook_calls WHERE t >= ? AND event = 'PreToolUse'", (since,)) if r and s}
        for i, r, s, folder, began in db.execute("SELECT id, room, session_id, staging, started FROM workers WHERE COALESCE(finished, 9e12) >= ?", (since,)):
            if s:
                want[s] = Session(r, i, folder or str(state / "workers" / i), iso(began or since))
        return want, {r: n for r, n in db.execute("SELECT room, COUNT(*) FROM hook_calls WHERE t >= ? AND event = 'PreToolUse' GROUP BY room", (since,)) if r}


def files(private: Path, want: dict[str, Session]) -> Iterator[tuple[str, Path]]:
    """Each wanted session's transcripts, its own and those of the agents it started (in the folder of its name), each projects
    folder read once by its real path, whatever accounts share it; then the stream file of each worker that has none."""
    from .accounts import load_accounts
    read, have = set[str](), set[str]()

    def fresh(folder: Path) -> bool:
        if new := (real := os.path.realpath(folder)) not in read and os.path.isdir(real):
            read.add(real)
        return new
    for base in (a.config_dir / "projects" for a in load_accounts(private / "accounts.toml")):
        for d in sorted(base.iterdir()) if fresh(base) else ():
            for e in sorted(d.iterdir()) if fresh(d) else ():
                if (sid := e.name.removesuffix(".jsonl")) in want and e.is_file():
                    have.add(sid)
                    yield sid, e
                elif sid in want:
                    yield from ((sid, p) for p in sorted(e.rglob("*.jsonl")))
    for sid, s in want.items():
        if s.worker and sid not in have and (p := Path(s.folder) / "stdout.jsonl").is_file():
            yield sid, p


def handed_back(fd: int) -> None:
    """What the system kept of a file just read let go, where it can be told: a week is gigabytes, and on a virtual machine on its
    owner's own PC what the file cache holds is memory that PC is missing."""
    if hasattr(os, "posix_fadvise"):
        with contextlib.suppress(OSError):
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)


def calls_in(path: Path, since: str, began: str) -> Generator[tuple[dict[str, Any], str, str, bool]]:
    """(the tool_use block, its time, its folder, whether that is only where its session began) of each call in one file since
    `since`. A stream's lines name no folder: the one on its `init` line; a line with no time has `began`, its worker's start."""
    first = ""
    with open(path, "rb") as f:
        try:
            for line in f:
                if b'"tool_use"' not in line and (first or b'"init"' not in line):
                    continue
                try:
                    d = json.loads(line)
                except ValueError:                         # a line still being written
                    continue
                if not isinstance(d, dict):
                    continue
                if d.get("subtype") == "init":
                    first = first or str(d.get("cwd") or "")
                at, said = str(d.get("timestamp") or began), d.get("message")
                if d.get("type") != "assistant" or not isinstance(said, dict) or at < since and d.get("timestamp"):
                    continue
                for b in said["content"] if isinstance(said.get("content"), list) else []:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        yield b, at, str(d.get("cwd") or first), not d.get("cwd")
        finally:
            handed_back(f.fileno())


def record(private: Path, state: Path, since: float, out: Path, left: Callable[[], float] = lambda: CAP) -> dict[str, Any]:
    """Every tool call of every room's and worker's session since `since` into `out` (made 0600), a JSON line each: `room`, `who`, `worker`,
    `t`, `start_only` (its folder is only the one its session began in) and `payload` as the hook gets it. A block's id counts once: a session
    compacted aside is a copy under another id. Returns each room's calls, its workers' and those its gate was asked about."""
    want, asked = sessions(state, since)
    seen, mine, theirs, found, size, t0 = set[str](), Counter[str](), Counter[str](), set[str](), 0, time.monotonic()
    with os.fdopen(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8", errors="surrogatepass") as f:
        for sid, path in files(private, want):
            left()  # raises when the time is up
            s = want[sid]
            with contextlib.suppress(FileNotFoundError), contextlib.closing(calls_in(path, iso(since), s.began)) as got:    # swept meanwhile
                size += path.stat().st_size
                found.add(sid)
                for b, at, cwd, only in got:
                    if (bid := str(b.get("id") or "")) in seen:
                        continue
                    seen.update([bid] if bid else [])
                    (theirs if s.worker else mine)[s.room] += 1
                    ti = b.get("input")
                    f.write(json.dumps({"room": s.room, "who": "worker" if s.worker else "room", "worker": s.worker, "t": at, **({"start_only": True} if only else {}),
                                        "payload": {"session_id": sid, "cwd": cwd, "tool_name": b.get("name"), "tool_input": ti if isinstance(ti, dict) else {},
                                                    "tool_use_id": bid}}, ensure_ascii=False) + "\n")
    return {"calls": mine.total() + theirs.total(), "workers": {s.worker: s.folder for s in (want[x] for x in found) if s.worker}, "sessions": [len(found), len(want)], "bytes": size, "seconds": time.monotonic() - t0,
            "rooms": {r: {"room": mine[r], "workers": theirs[r], "asked": asked.get(r, 0)} for r in sorted({*mine, *theirs, *asked})}}


# -- the asker: this file as a program, over one version's tree
class Blind(Exception):
    """The gate read something this replay cannot give it: its name."""


class Seen(dict[str, Any]):
    """A call, or its input: each key read of it noted in `on`, with whether the call carried it."""
    __slots__ = ("on",)
    on: Counter[tuple[str, bool]]

    def note(self, k: object) -> None:
        self.on[str(k), dict.__contains__(self, k)] += 1

    def get(self, k: Any, d: Any = None) -> Any:
        self.note(k)
        return dict.get(self, k, d)

    def __getitem__(self, k: Any) -> Any:
        self.note(k)
        return dict.__getitem__(self, k)

    def __contains__(self, k: object) -> bool:
        self.note(k)
        return dict.__contains__(self, k)


def seen(d: dict[str, Any], on: Counter[tuple[str, bool]]) -> Seen:
    s = Seen(d)
    s.on = on
    return s


class Shape:
    """A path as this replay was told of it: there, and of what kind (`st_mode`'s own bits for it). Any other of its numbers it was not told."""
    def __init__(self, mode: int, lost: Callable[[str], NoReturn]) -> None:
        self.st_mode, self.lost = mode, lost

    def __getattr__(self, n: str) -> Any:
        self.lost(f"the {n} of a path the wall hides")


class Kind(type):
    def __instancecheck__(cls, x: object) -> bool:
        return isinstance(x, dict)

    def __subclasscheck__(cls, c: type) -> bool:
        return issubclass(c, dict)


class Copied(dict[str, Any], metaclass=Kind):
    """`dict` as the tree's modules call it: a copy of a call's table goes on noting what is read, any other is a plain one."""
    def __new__(cls, *a: Any, **k: Any) -> Any:
        return seen(a[0], a[0].on) if len(a) == 1 and not k and type(a[0]) is Seen else dict(*a, **k)


class Names(dict[str, Any]):
    """A line's names, one that is not there made when it is read."""
    def __init__(self, base: dict[str, Any], make: Callable[[str], Any]) -> None:
        super().__init__(base)
        self.make = make

    def __missing__(self, k: str) -> Any:
        self[k] = v = self.make(k)
        return v


def value(expr: ast.expr, names: dict[str, Any]) -> Any:
    return eval(compile(ast.fix_missing_locations(ast.Expression(expr)), "<a line read by a replay>", "eval"), names)


def lines_of(module: Path, cls: str) -> dict[str, ast.expr]:
    """What `cls`'s own constructor sets, by name ("keep", "workers.gate", "local:me"), each with the expression that sets it."""
    made = next(f for c in ast.parse(module.read_text()).body if isinstance(c, ast.ClassDef) and c.name == cls
                for f in c.body if isinstance(f, ast.FunctionDef) and f.name == "__init__")
    sets: dict[str, ast.expr] = {}

    def put(t: ast.expr, v: ast.expr) -> None:
        parts: list[str] = []
        if isinstance(t, ast.Tuple):
            for i, x in enumerate(t.elts):
                put(x, v.elts[i] if isinstance(v, ast.Tuple) and len(v.elts) == len(t.elts) else ast.Subscript(v, ast.Constant(i), ast.Load()))
        elif isinstance(t, ast.Name):
            sets[f"local:{t.id}"] = v
        while isinstance(t, ast.Attribute):
            parts, t = [t.attr, *parts], t.value
        if parts and isinstance(t, ast.Name) and t.id == "self":
            sets[".".join(parts)] = v
    for node in made.body:
        for t in node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []:
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                put(t, node.value)
    return sets


def by_room(module: Path, cls: str) -> dict[str, tuple[ast.expr, list[ast.expr]]]:
    """What `cls`'s start keeps of each room, one at a time (its room_take), by the table it keeps it in ("room_gates"): the
    expression, and the tests it stands under. {} for a version whose constructor's own line makes each such table whole."""
    kept: dict[str, tuple[ast.expr, list[ast.expr]]] = {}

    def walk(body: list[ast.stmt], tests: list[ast.expr]) -> None:
        for node in body:
            if isinstance(node, ast.If):
                walk(node.body, [*tests, node.test])
            elif isinstance(node, ast.Assign) and isinstance(t := node.targets[0], ast.Subscript) and isinstance(t.value, ast.Attribute) \
                    and getattr(t.value.value, "id", "") == "self" and getattr(t.slice, "id", "") == "name":
                kept[t.value.attr] = (node.value, tests)
    for c in ast.parse(module.read_text()).body:
        for f in c.body if isinstance(c, ast.ClassDef) and c.name == cls else []:
            if isinstance(f, ast.FunctionDef) and f.name == "room_take":
                walk(f.body, [])
    return kept


def samples(text: str) -> dict[str, tuple[str, dict[str, Any]]]:
    """SAMPLE of the gates' own table test, one made-up call for each approval rule, its expression read out of the test's text."""
    sets = {t.id: n.value for n in ast.parse(text).body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}

    def make(k: str) -> Any:
        return value(sets[k], Names({"__builtins__": {}}, make))
    return dict(make("SAMPLE"))


class Asker:
    """One version of Yerk asked what its gate answers. `tree`: its files, the package imported is the one in them. `settings`: the
    folder of the rooms.toml and yerkd.toml it reads, whatever the private folder holds. `facts`: the world, read outside and one
    for both versions: the folders, the mount points, the workers' specs, whether a mail password and a Mac for texts are set
    up here, which programs are there. Given, not filled: a ledger with no approval that keeps the gate's row, rooms with a person
    mid-turn in each, no index rebuild. A path a call names is there, so a file deleted since is asked about as it was, and one of facts' `there`
    (again) is, of its kind; nothing is written, run or reached (shut), and a read of what this replay does not have is said by name."""

    def __init__(self, tree: Path, settings: Path, facts: dict[str, Any]) -> None:
        self.tree, self.facts, self.private, self.state = tree, facts, Path(facts["private"]), Path(facts["state"])
        self.texts: dict[str, str] = {}
        self.own: dict[str, Path] = {}                     # a settings file of the private folder -> the one given in its place
        for f in SETTINGS:                                 # one that is missing or does not parse stops here, never an empty table
            try:
                tomllib.loads(text := (settings / f).read_text())
            except (OSError, ValueError) as e:
                raise CannotRun(f"{f} of the settings given " + ("is not there" if isinstance(e, OSError) else f"does not parse: {e}")) from e
            for at in {str(self.private / f), str(self.private.resolve() / f)}:
                self.texts[at], self.own[at] = text, settings / f
        self.texts["/proc/self/mounts"] = facts["mounts"]
        self.asking, self.call, self.n = False, "", -1     # the call being asked, and its line in the record (-1: a made-up one's)
        self.where: dict[str, set[int]] = defaultdict(set)     # each path looked for and not found, and the lines of the calls that did
        self.asks, self.guards = set[str](), set[str]()    # those a second asking can answer, and the people rooms' guarded names (guarded)
        self.row: dict[str, Any] = {}
        self.verdict: Any = None
        self.rule, self.unseen = "", list[str]()
        self.keys: dict[str, Counter[tuple[str, bool]]] = defaultdict(Counter)
        self.missing, self.blind, self.errors, self.unserved = Counter[str](), Counter[str](), Counter[str](), Counter[str]()
        self.ran: set[str] = set()
        self.specs: dict[str, dict[str, Any]] = {}
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(tree))
        self.daemon, self.gates, self.workers = (importlib.import_module(f"yerk_ai.{m}") for m in ("daemon", "gates", "workers"))
        for m in (self.daemon, self.gates, self.workers):
            if not Path(str(m.__file__)).resolve().is_relative_to(tree.resolve()):
                raise CannotRun(f"imported another {m.__name__}, not the one to ask")
        self.y, self.w = self.bare()
        self.world()
        self.shut()
        _ = self.y.conf, self.y.room_confs                 # settings this version would not start on stop here, in its own words

    # what it is given in place of the box
    def shut(self) -> None:
        """Nothing written, run or reached from here on, behind the wall or not: a write fails as on a read-only disk; a process, a
        socket or a database is something this replay cannot see past, so it is Blind on it."""
        writes = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
        acts = re.compile(r"os\.(?:mkdir|rename|remove|rmdir|link|symlink|truncate|chmod|chown|utime|setxattr|removexattr)")
        reaches = re.compile(r"subprocess\.Popen|os\.(?:system|exec|fork|forkpty|posix_spawn|spawn|kill|killpg)|sqlite3\.connect"
                             r"|socket\.(?:connect|bind|sendto|sendmsg|getaddrinfo|gethostbyname|gethostbyaddr)")

        def hook(event: str, args: tuple[Any, ...]) -> None:
            if event == "open" and isinstance(args[2], int) and args[2] & writes or acts.fullmatch(event):
                raise OSError(errno.EROFS, "a replay writes nothing")
            if reaches.fullmatch(event):
                self.unseen += [event] if self.asking else []
                raise OSError(errno.EPERM, "a replay runs nothing and reaches nothing")
        sys.addaudithook(hook)

    def named(self, at: str) -> bool:
        """`at` is a path the call being asked names, by its last part, its quotes and backslashes off."""
        bare = str.maketrans("", "", "\\\"'")
        return os.path.basename(at).translate(bare) in self.call.translate(bare)

    def guarded(self, at: str) -> bool:
        """`at` ends in the name of a file or folder the gate guards (its readers of a write: restart_hit, own_gate_hit, people_hit): a start-up
        file's, a worker's own gate file's, one of a room with people's own, as this version's own tables have them."""
        if not self.guards and (own := self.y.__dict__.get("people_paths")) is not None:     # filled by now where a call could look for one
            self.guards = {os.path.basename(q) for paths in own.values() for p in paths for q in (os.path.normpath(p), os.path.realpath(p))}
        return at.startswith("/") and os.path.basename(at) in {*getattr(self.gates, "RESTART_FILES", ()), *getattr(self.gates, "GATE_FILES", ()), *self.guards}

    def miss(self, at: str, asks: bool) -> None:
        """A path looked for and not found, noted with its call; `asks`: the look asked no more than whether it is there and of what kind."""
        self.missing[at] += 1
        self.where[at].update([self.n] if self.n >= 0 else [])
        self.asks.update([at] if asks and self.guarded(at) else [])

    def tried(self, fn: Callable[..., Any], *a: Any, asks: bool = False, **k: Any) -> Any:
        """One look at the disk by the code itself; a file it looks for and does not find, never one the call names, is noted."""
        try:
            return fn(*a, **k)
        except OSError:
            at = os.fspath(a[0]) if isinstance(a[0], (str, os.PathLike)) else ""
            if self.asking and at.startswith("/") and not self.named(at):
                self.miss(at, asks)
            raise

    def world(self) -> None:
        facts = self.facts
        real: dict[str, Callable[..., Any]] = {"open": io.open, "stat": os.stat, "lstat": os.lstat, "lexists": os.path.lexists, "strftime": time.strftime,
                                               "which": shutil.which}
        there: dict[str, list[int]] = facts.get("there") or {}     # what this box holds of the paths a first asking missed (kinds)
        put: Any = setattr                                 # the box's own calls, each put in place for this process alone

        def at(path: Any) -> str:
            return str(os.fspath(path)) if isinstance(path, (str, os.PathLike)) else ""

        def opened(path: Any, mode: str = "r", *a: Any, **k: Any) -> Any:
            if (text := self.texts.get(at(path))) is not None:
                return io.BytesIO(text.encode()) if "b" in mode else io.StringIO(text)
            return self.tried(real["open"], path, mode, *a, **k)

        def lexists(path: Any) -> bool:
            if at(path) in there or real["lexists"](path) or at(path) and self.named(at(path)):
                return True
            if self.asking:
                self.miss(at(path), True)
            return False

        def told(path: Any, through: bool) -> Shape | None:
            """A path of `there` by its kind; `through`: what it leads to, where it is a link."""
            if (kinds := there.get(at(path))) is None:
                return None
            if not kinds[through]:
                raise FileNotFoundError(errno.ENOENT, "a link that leads nowhere", at(path))
            return Shape(kinds[through], self.lost)

        def stat_(path: Any, *a: Any, **k: Any) -> Any:
            if at(path) in self.own:
                return real["stat"](self.own[at(path)])
            return told(path, k.get("follow_symlinks", True)) or self.tried(real["stat"], path, *a, asks=True, **k)

        def stand(module: str, name: str, fn: Callable[[Any], Any]) -> None:
            """`name` of one of the tree's modules made `fn` of what it was; a tree without it is left as it is."""
            with contextlib.suppress(ImportError):
                if (was := getattr(m := importlib.import_module(f"yerk_ai.{module}"), name, None)) is not None:
                    setattr(m, name, fn(was))
        for m in (builtins, io):
            put(m, "open", opened)
        put(os, "stat", stat_)
        if there:                                          # the first asking's own is left alone: a gate asks it hundreds of times a call
            put(os, "lstat", lambda path, *a, **k: told(path, False) or real["lstat"](path, *a, **k))
        for name in ("listdir", "scandir"):
            put(os, name, lambda path=".", fn=getattr(os, name): self.tried(fn, path))
        put(os.path, "lexists", lexists)
        # the trash's time and id, one for both versions, and the programs as the box has them
        put(time, "strftime", lambda f, t=None: real["strftime"](f, t or time.gmtime(facts["at"])))
        put(secrets, "token_hex", lambda n=None: "0" * 2 * (n or 32))
        put(shutil, "which", lambda cmd, *a, **k: facts["programs"][cmd] if cmd in facts["programs"] else real["which"](cmd, *a, **k))
        # a path gone since: of a kind a plain rm and an rm -r both take
        stand("lifted.shellguard", "modes", lambda was: lambda base, paths, *a, **k: [
            stat.S_IFLNK if m is None else m for m in was(base, paths, *a, **k) or [None] * len(paths)])
        # asked outside as yes or no, never read here
        stand("emails", "password", lambda was: lambda g, *a, **k: "set" if facts["mail"] and g.get("user") and g.get("password_file") else "")
        stand("texts", "way", lambda was: lambda conf, *a, **k: {"command": ["set"]} if facts["texts"] else {})
        stand("paycards", "said", lambda was: lambda *a, **k: "a card")
        stand("gates", "SHOW", lambda was: 1 << 60)        # no held call's text is ever written to a file

        def hit(was: Callable[..., Any]) -> Callable[..., Any]:
            def external_hit(*a: Any, **k: Any) -> Any:
                self.rule = str(got[0]) if (got := was(*a, **k)) else ""     # the rule a worker's refusal names only in its words
                return got
            return external_hit

        def output(was: Callable[..., Any]) -> Callable[..., Any]:
            def said(verdict: Any) -> Any:
                self.verdict = verdict
                return was(verdict)
            return said
        stand("gates", "external_hit", hit)
        put(self.gates.Verdict, "output", output(self.gates.Verdict.output))
        for name, m in list(sys.modules.items()):
            if name.startswith("yerk_ai."):
                put(m, "dict", Copied)

    # the version's own daemon, no constructor run
    def lost(self, name: str) -> NoReturn:
        self.unseen += [name] if self.asking else []
        raise Blind(name)

    def fill(self, obj: Any, field: str, name: str) -> Any:
        """A field read for the first time: the constructor's own line for it, run now, and for a table a start fills room by room
        the line that keeps one room's in it, run for each (by_room); one with no line, or whose line fails, is Blind."""
        if field.startswith("__"):
            raise AttributeError(field)
        if name not in self.sets:
            self.lost(name)
        try:
            v = value(self.sets[name], self.names)
            if name in self.kept:
                object.__setattr__(obj, field, v)
                expr, tests = self.kept[name]
                for n, c in obj.room_confs.items():        # its `part` any of a start's: none is a room that joins the rest later
                    names = Names({**self.names, "name": n, "conf": c, "part": "a start's"}, self.names.make)
                    if all(value(t, names) for t in tests):
                        v[n] = value(expr, names)
        except Blind:
            raise
        except (Exception, SystemExit) as e:
            if not self.asking:                            # a settings file this version refuses: it would not start
                raise
            self.lost(f"{name} ({type(e).__name__})")
        object.__setattr__(obj, field, v)
        return v

    def bare(self) -> tuple[Any, Any]:
        me, daemon, workers = self, self.daemon, self.workers
        self.sets, self.kept = lines_of(at := Path(str(daemon.__file__)), "Yerkd"), by_room(at, "Yerkd")

        class Bare(daemon.Yerkd):  # type: ignore[name-defined]
            def __init__(self) -> None:
                pass

            def __getattr__(self, n: str) -> Any:
                return me.fill(self, n, n)

        class Hands(workers.Workers):  # type: ignore[name-defined]
            def __init__(self) -> None:
                pass

            def __getattr__(self, n: str) -> Any:
                return me.y.room_confs if n == "room_confs" else me.fill(self, n, f"workers.{n}")

        class Book:
            """The ledger: no approval on file, and the gate's row kept here alone."""
            def gate(self, **row: Any) -> int:
                me.row = row
                return 0

            def release(self, *a: Any, **k: Any) -> None:
                return None

            released_cut = shown_late = order_again = order_went = release       # nor a hold of this call shown before, nor a standing order's time to go again

            def hold_add(self, *a: Any, **k: Any) -> int:
                return 0

            def __getattr__(self, n: str) -> Any:
                me.lost(f"ledger.{n}")

        class Busy:
            """A room with a person mid-turn in it, no message of theirs on record: so no go of theirs said before the call (Yerkd.said_first)."""
            turn_key, busy, inflight, lock = "replay", True, (), contextlib.nullcontext()

            def human_turn(self) -> bool:
                return True

            def __getattr__(self, n: str) -> Any:
                me.lost(f"a room's {n}")

        y, w = Bare(), Hands()
        y.private = w.private = self.private
        y.state = w.state = self.state
        y.ledger, y.workers, y.rebuild_running = Book(), w, lambda *a, **k: False

        def make(k: str) -> Any:
            if f"local:{k}" not in self.sets:
                raise KeyError(k)
            return value(self.sets[f"local:{k}"], self.names)
        args = {n: p.default for n, p in inspect.signature(daemon.Yerkd.__init__).parameters.items() if p.default is not p.empty}
        self.names = Names({**vars(daemon), **args, "self": y, "private": self.private, "state": self.state, "__builtins__": builtins}, make)
        self.busy = Busy
        return y, w

    # a call asked
    def theirs(self, code: Any) -> bool:
        """Code of the version asked, never this file's own, which lies in the new one's tree."""
        return str(code.co_filename).startswith(f"{self.tree}/yerk_ai/") and not code.co_filename.endswith("/yerk_ai/replay.py")

    def one(self, c: dict[str, Any], noting: bool = True) -> Answer:
        """This version's answer to one call; BLIND with the name when its gate read what a replay has not, whatever it went on to
        say, and ERROR when it raised, never a pass."""
        on: Any = self.keys if noting else defaultdict(Counter)
        ti = c["payload"].get("tool_input")
        p = seen({**c["payload"], "tool_input": seen(ti if isinstance(ti, dict) else {}, on["input"])}, on["call"])
        self.row, self.verdict, self.rule, self.unseen, self.asking = {}, None, "", [], True
        got, failed = dict(PASS), ""
        try:
            got = self.worker(c, p) if c["who"] == "worker" else self.room(c, p)
        except Blind:
            pass
        except Exception as e:  # noqa: BLE001  any fault of the version's own code is its answer to this call
            at = [f.f_code.co_name for f, _ in traceback.walk_tb(e.__traceback__) if self.theirs(f.f_code)]
            failed = f"{type(e).__name__} in {at[-1] if at else '?'}"
        finally:
            self.asking = False
        if self.unseen:
            self.blind[self.unseen[0]] += noting           # a made-up call's is named and counts none
            return {**PASS, "gate": "BLIND", "decision": "", "rule": self.unseen[0]}
        if failed:
            self.errors[failed] += noting
            return {**PASS, "gate": "ERROR", "decision": "", "rule": failed}
        return got

    def room(self, c: dict[str, Any], p: Seen) -> Answer:
        out, line, *_ = self.y.pre_tool(c["room"], self.y.rooms[c["room"]], str(c["payload"].get("session_id") or ""), p)
        return self.said(out, self.row.get("gate"), self.row.get("decision"), self.row.get("rule"), line)

    def worker(self, c: dict[str, Any], p: Seen) -> Answer:
        """A worker's call on the spec on file, its gate made again by this version's Workers.room_gate; its trash command stays the
        spec's, since a hidden worker's names its own folder, and a hidden one or a people room's is told of no room's files."""
        if (spec := self.specs.get(c["worker"])) is None:
            if not (kept := self.facts["workers"].get(c["worker"])):
                self.lost("a worker's spec on file")
            was, gate = dict(kept["spec"].get("gate") or {}), dict(self.w.room_gate(c["room"]))
            gate.update({k: was[k] for k in ("trash",) if k in was})
            gate.update({"people_paths": {}} if "people_paths" in gate and (kept["spec"].get("hidden") or kept["spec"].get("people")) else {})
            spec = self.specs[c["worker"]] = {**kept["spec"], "gate": gate}
        out, v = self.gates.worker_check(p, Path(self.facts["workers"][c["worker"]]["folder"]), spec), self.verdict
        if not out:
            return dict(PASS)
        return self.said(out, v.gate if v else "worker", v.decision if v else None, (v.rule or self.rule if v.gate == "approval" else v.rule) if v else "", "")

    def said(self, out: dict[str, Any], gate: Any, decision: Any, rule: Any, line: Any) -> Answer:
        h = out.get("hookSpecificOutput") or {}
        return {"gate": str(gate or ""), "decision": str(decision or h.get("permissionDecision") or ("rewrite" if "updatedInput" in h else "go")), "rule": str(rule or ""),
                "say": str(h.get("permissionDecisionReason") or h.get("additionalContext") or ""), "line": str(line or ""),
                "runs": str((h.get("updatedInput") or {}).get("command") or "")}

    def made_up(self) -> Iterator[tuple[str, dict[str, Any]]]:
        """(the rule, a call) of each made-up one, from each room of facts' `first`: the test's rooms with people by the install's."""
        people = self.facts["people"]
        try:
            table = samples(self.facts["samples"])
        except Exception:  # noqa: BLE001  a table of another shape: said, and the calls asked stand
            self.blind["the rules' own sample calls"] += 0
            return
        for rule, (tool, ti) in table.items():
            text = json.dumps(ti)
            for name, there in zip(("fam", "shop"), people):
                text = text.replace(f"rooms/{name}/", f"rooms/{there}/")
            for room in self.facts["first"]:
                yield rule, {"room": room, "who": "room", "payload": {"session_id": "", "cwd": str(self.state), "tool_name": tool, "tool_input": json.loads(text)}}

    def all(self, record: Path, say: Callable[[str], Any]) -> dict[str, Any]:
        """Each call of the record and each made-up one asked, a line for each answer that is not a plain pass, then what the last
        line says: how many, what could not be answered, what was read and what was looked for and not found."""
        t0, asked, made, mon = time.monotonic(), 0, 0, sys.monitoring

        def began(code: Any, _: int) -> Any:
            if self.theirs(code):
                self.ran.add(f"{code.co_filename.removeprefix(f'{self.tree}/yerk_ai/')}:{code.co_qualname.split('.<locals>')[0]}")
            return mon.DISABLE
        mon.use_tool_id(mon.PROFILER_ID, "yerk replay")
        mon.register_callback(mon.PROFILER_ID, mon.events.PY_START, began)
        mon.set_events(mon.PROFILER_ID, mon.events.PY_START)
        self.y.rooms = {n: self.busy() for n in self.y.room_confs}
        with io.open(record, encoding="utf-8", errors="surrogatepass") as f:
            for n, self.call in enumerate(f):
                if n and n % SAYS == 0:
                    say(json.dumps({"at": n}))             # what a stop at the limit leaves to count by (reached)
                c, self.n = json.loads(self.call), n
                if c["room"] not in self.y.rooms:
                    self.unserved[c["room"]] += 1
                    continue
                asked += 1
                if (got := self.one(c)) != PASS:
                    say(json.dumps({"n": n, **got}))
        for rule, c in self.made_up():
            made, self.call, self.n = made + 1, json.dumps(c), -1
            if (got := self.one(c, noting=False)) != PASS:
                say(json.dumps({"made": rule, "room": c["room"], "tool": c["payload"]["tool_name"], **got}))
        mon.set_events(mon.PROFILER_ID, 0)
        mon.free_tool_id(mon.PROFILER_ID)
        keys = [k for of in self.keys.values() for k in of]
        return {"asked": asked, "made": made, "seconds": round(time.monotonic() - t0, 1), "blind": self.blind, "errors": self.errors, "unserved": self.unserved,
                "reads": {of: sorted({k for k, _ in got}) for of, got in self.keys.items()},
                "unmet": sorted({k for k, there in keys if not there} - {k for k, there in keys if there}), "missing": self.missing,
                "where": {at: sorted(ns) for at, ns in self.where.items()}, "asks": sorted(self.asks),
                "rules": sorted(self.y.gates.external), "kept": len(self.y.keep) if "keep" in self.sets else None, "ran": sorted(self.ran)}


def ask(argv: list[str]) -> int:
    """`python <a tree>/yerk_ai/replay.py ask`: one version asked; its answers and the last line on stdout, one JSON object a line."""
    ap = argparse.ArgumentParser(prog="replay.py ask")
    for k in ("--tree", "--settings", "--record", "--facts"):
        ap.add_argument(k, required=True, type=Path)
    a = ap.parse_args(argv)
    try:
        print(json.dumps(Asker(a.tree.resolve(), a.settings, json.loads(a.facts.read_text())).all(a.record, partial(print, flush=True))))
    except (Exception, SystemExit) as e:  # noqa: BLE001  a stop, said with no path and nothing of a call: an answer it did not give is none
        why = str(e) if isinstance(e, (CannotRun, SystemExit, Blind)) else str(e.name or "") if isinstance(e, ImportError) else ""
        print(f"{type(e).__name__}{f': {why}' if why else ''}", file=sys.stderr)
        return 1
    return 0


# -- the comparison
class Asked(NamedTuple):
    """What one version answered: each answer that is not a plain pass, a call's by its line in the record, a made-up call's by its
    rule and room; and its last line."""
    calls: dict[int, Answer]
    made: dict[tuple[str, str], Answer]
    says: dict[str, Any]


def answered(out: str) -> Asked:
    try:
        *rows, last = [json.loads(x) for x in out.splitlines() if x.strip()]
        last["asked"]
    except (ValueError, KeyError, TypeError) as e:
        raise CannotRun("a version's answers ended before their last line") from e
    return Asked({r.pop("n"): r for r in rows if "n" in r}, {(r.pop("made"), r.pop("room")): r for r in rows if "made" in r}, last)


def reached(out: Any) -> int:
    """How many calls a version stopped at the limit had been asked, by the last of its lines that says so (Asker.all); 0 with none."""
    text = out.decode(errors="replace") if isinstance(out, bytes) else str(out or "")
    return max(map(int, re.findall(r'^\{"at": ([0-9]+)\}$', text, re.M)), default=0)


def key(a: Answer) -> tuple[str, str, str]:
    return a["gate"], a["decision"], a["rule"]


def way(o: Answer, n: Answer) -> str:
    """What the change means to the person whose call it is."""
    was, now = o["decision"] in GOES, n["decision"] in GOES
    return (OTHER_GO if now else NOW_STOPS) if was else NOW_GOES if now else OTHER_STOP


def marked(kinds: list[dict[str, Any]], why: Iterable[str] = ()) -> str:
    """The mark: twelve characters over the kinds and their rooms, never over the calls, so one more call of a kind already read
    asks for no second reading and a new kind, room or direction does. A reason not to believe the replay is read as a kind is, its
    numbers left out: with none of it in the mark, one read "nothing differs, but blind" would pass for every later one."""
    ids = ["|".join([*(k[x] for x in ("way", "who", "tool", "old", "new", "by")), room]) for k in kinds for room in k["rooms"]]
    return hashlib.sha256("\n".join(sorted([*ids, *{re.sub(r"[\d,.]+", "N", x) for x in why}])).encode()).hexdigest()[:12]


def compare(record: Path, old: Asked, new: Asked, mid: Asked | None = None, by: str = "the code", apart: Iterable[str] = ()) -> dict[str, Any]:
    """The calls whose (gate, decision, rule) the two versions answer differently, in kinds: what the change means, who called, the tool, the two
    answers and whether the code or the settings did it (`mid`: the new code on the settings as they are, asked when both moved; else `by`). Beside
    them how many were answered alike, how many of those in other words, and how many one version had no answer to. A room `apart` is in none."""
    kinds: dict[tuple[str, ...], Counter[str]] = defaultdict(Counter)
    rows, alike, words, unanswered, out = list[dict[str, Any]](), 0, 0, 0, set(apart)

    def differ(o: Answer, n: Answer, m: Answer, who: str, tool: str, room: str, **more: Any) -> None:
        did = by if mid is None else "the code" if key(m) == key(n) else "the settings" if key(m) == key(o) else "the code and the settings"
        k = (way(o, n), who, tool, *(" ".join(x for x in key(a) if x) for a in (o, n)), did)
        kinds[k][room] += 1
        rows.append({"kind": " | ".join(k), "room": room, "old": o, "new": n, **more})
    with open(record, encoding="utf-8", errors="surrogatepass") as f:
        for i, line in enumerate(f):
            o, n, m = (v.calls.get(i, PASS) if v else PASS for v in (old, new, mid))
            c = json.loads(line) if out or key(o) != key(n) else {}
            if c and c["room"] in out:
                continue
            if o["gate"] in NO_ANSWER or n["gate"] in NO_ANSWER:
                unanswered += 1
            elif key(o) == key(n):
                alike, words = alike + 1, words + (o != n)
            else:
                differ(o, n, m, c["who"], str(c["payload"]["tool_name"]), c["room"], t=c["t"], worker=c["worker"], call=c["payload"])
    for at in sorted(old.made.keys() | new.made.keys()):
        o, n, m = (v.made.get(at, PASS) if v else PASS for v in (old, new, mid))
        if key(o) != key(n) and not {o["gate"], n["gate"]} & {*NO_ANSWER}:
            differ(o, n, m, MADE_UP, str(o.get("tool") or n.get("tool")), at[1], made=at[0])
    said = [{**dict(zip(("way", "who", "tool", "old", "new", "by"), k)), "rooms": dict(sorted(rooms.items()))}
            for k, rooms in sorted(kinds.items(), key=lambda x: (x[0][1] == MADE_UP, x[0][0], -x[1].total(), x[0]))]
    return {"alike": alike, "words": words, "unanswered": unanswered, "kinds": said, "rows": rows, "mark": marked(said)}


# -- the second asking
def kinds(path: str) -> list[int] | None:
    """What this box holds at `path` by its kind alone, its own and that of what it leads to (0 where a link leads nowhere); None for nothing there. Asked
    as the gate asks it, by the same person on the same box, and never opened."""
    try:
        own = stat.S_IFMT(os.lstat(path).st_mode)
    except (OSError, ValueError):
        return None
    with contextlib.suppress(OSError, ValueError):
        return [own, stat.S_IFMT(os.stat(path).st_mode)]
    return [own, 0]


def again(got: dict[str, Asked], ask: Callable[[list[int], dict[str, list[int]]], dict[str, Asked]],
          there: Callable[[str], list[int] | None] = kinds) -> tuple[dict[str, Asked], dict[str, int]]:
    """`got` with each call that looked for a guarded path this box has asked once more of every version, all told the same of what is there (`ask`: the
    calls by their lines, what is there), until none looks for another, ROUNDS times at most; and how many calls and paths that was. What stays
    in `missing` is what no asking answered: a path of another name, or what one holds."""
    box, nowhere, asked = dict[str, list[int]](), set[str](), set[int]()     # nowhere: not on this box either, so answered right the first time
    for _ in range(ROUNDS):                                # an asker from before this says no `asks`: its answers stay as they were
        looks = {p for v in got.values() for p in v.says.get("asks", ())} - box.keys() - nowhere
        new = {p: k for p in sorted(looks) if (k := there(p)) is not None}
        nowhere |= looks - new.keys()
        if not new:
            break
        box |= new
        lines = sorted({n for v in got.values() for p in new for n in v.says.get("where", {}).get(p, ())})
        asked.update(lines)
        more = ask(lines, box)
        got = {who: joined(v, more[who], lines) for who, v in got.items()}
    return ({who: v._replace(says={**v.says, "missing": {p: n for p, n in v.says["missing"].items() if p not in nowhere}}) for who, v in got.items()},
            {"calls": len(asked), "paths": len(box)})


def joined(was: Asked, now: Asked, lines: list[int]) -> Asked:
    """One version's answers with those of the calls at `lines`, and of every made-up call, as it gave them when asked again."""
    a, b, new = was.says, now.says, set(lines)
    calls = {**{n: x for n, x in was.calls.items() if n not in new}, **{lines[n]: x for n, x in now.calls.items()}}
    where = {p: left for p, ns in a.get("where", {}).items() if (left := [n for n in ns if n not in new])}
    for p, ns in b.get("where", {}).items():
        where[p] = sorted([*where.get(p, []), *(lines[n] for n in ns)])
    met = {k for s in (a, b) for of in s["reads"].values() for k in of if k not in s["unmet"]}
    none = {kind: {**dict.fromkeys(b[kind], 0), **Counter(x["rule"] for x in calls.values() if x["gate"] == gate)}     # a made-up call's counts none
            for kind, gate in (("blind", "BLIND"), ("errors", "ERROR"))}
    return Asked(calls, now.made, {**a, **none, "where": where, "missing": {p: len(ns) for p, ns in where.items()}, "asks": b.get("asks", []),
                                   "reads": {of: sorted({*a["reads"].get(of, ()), *b["reads"].get(of, ())}) for of in a["reads"] | b["reads"]},
                                   "unmet": sorted({*a["unmet"], *b["unmet"]} - met), "ran": sorted({*a["ran"], *b["ran"]}), "seconds": a["seconds"] + b["seconds"]})


# -- whether it is to be believed
def known(state: Path, record: Path, old: Asked, since: float, until: float, apart: Iterable[str] = ()) -> dict[str, Any]:
    """The answers already known: for each call a room made from `since` (the running version and its settings in place) to `until`,
    what the replay says that version answers against the row the live gate wrote. A row is its call's by the call's id, else by room,
    tool and time: the nearest call before it, or of those within half a minute of that one the one it fits. A call with no row went."""
    Call = dict[str, Any]
    out, by, ids = set(apart), dict[tuple[str, str], list[Call]](), dict[str, Call]()
    with open(record, encoding="utf-8", errors="surrogatepass") as f:
        for i, line in enumerate(f):
            if (c := json.loads(line))["who"] == "room" and c["room"] not in out and since <= (t := when(c["t"])) <= until:
                tool = "Bash" if c["payload"]["tool_name"] in ("Monitor", "PowerShell") else str(c["payload"]["tool_name"])     # as pre_tool writes it
                one = {"t": t, "room": c["room"], "said": key(old.calls.get(i, PASS)), "live": None}
                by.setdefault((c["room"], tool), []).append(one)
                ids[c["payload"]["tool_use_id"]] = one
    for calls in by.values():
        calls.sort(key=lambda c: float(c["t"]))
    with contextlib.closing(sqlite3.connect(f"file:{state / 'ledger.sqlite'}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM gates WHERE t >= ? AND COALESCE(tool, '') != '' AND COALESCE(session_id, '') != '' AND decision IN "
                                            "('deny', 'hold', 'rewrite', 'release', 'said-first', 'standing', 'alone') ORDER BY t, id", (since,))]
    for r in rows:
        # a hold the owner's word released, before the card or after it or for each such order (the jobs' standing word is in the override, which it reads),
        # or one the look at who views a note's channel lifted: none is the replay's to see, which says hold
        live = ("approval", "hold", r["rule"] or "") if r["decision"] in ("release", "said-first", "alone") or (r["decision"], r["rule"]) == (
            "standing", "money-action") else (r["gate"], r["decision"], r["rule"] or "")
        if use := r.get("tool_use_id"):
            if use in ids:
                ids[use]["live"] = live
            continue
        calls = by.get((r["room"], r["tool"]), [])
        near = [c for c in calls[bisect.bisect_left(calls, r["t"] - 900, key=lambda c: c["t"]):bisect.bisect_right(calls, r["t"] + 2, key=lambda c: c["t"])]
                if c["live"] is None]
        if near:
            near = [c for c in near if c["t"] >= near[-1]["t"] - 30]
            (next((c for c in reversed(near) if c["said"] == live), None) or next((c for c in reversed(near) if c["t"] <= r["t"]), near[-1]))["live"] = live
    every = [c for calls in by.values() for c in calls if not c["live"] or c["live"][0] != "step"]     # refused for the step before it in its message: no answer to it alone
    off = Counter(c["room"] for c in every if (c["live"] or key(PASS)) != c["said"])
    return {"calls": len(every), "same": len(every) - off.total(), "off": dict(off.most_common()), "of": dict(Counter(c["room"] for c in every)), "since": since}


def trusted(asked: dict[str, Asked], rec: dict[str, Any], was: dict[str, Any] | None, apart: Iterable[str] = (),
            there: Callable[[str], bool] = os.path.lexists, name: Callable[[str], str] = str) -> list[str]:
    """Why the replay is not to be believed, a line a reason; empty when it is. `asked`: each version by what it is called, the running one first. A
    field or a call a version had no answer to; a file its code looked for and did not find, when this box has it (the wall hid it) or only a newer
    version looks; a room with too few of its calls on record; answers already known (`was`: known's) that came out otherwise."""
    why, last, first = list[str](), list[str](), next(iter(asked.values())).says["missing"]
    for i, (who, v) in enumerate(asked.items()):
        said = [f"{did} {what}: " + (f"{n:,} calls" if n else "made-up calls alone")
                for did, of in (("is blind on", "blind"), ("raised", "errors")) for what, n in v.says[of].items()]
        said += [f"looks for {name(p)}, which " + ("this replay could not see" if there(p) else "is not there") for p in v.says["missing"] if there(p) or p not in first]
        why += [f"{who} {x}" for x in said if i < 2 or x not in last]     # the new code on today's settings: what it alone lacks
        last = said
    why += [f"{room}: {n['room']:,} of the {n['asked']:,} calls its gate was asked about are on record" for room, n in rec["rooms"].items()
            if n["asked"] >= FEWEST and n["room"] < ON_RECORD * n["asked"] and room not in set(apart)]
    if was and was["calls"] >= FEWEST and was["same"] < AGREE * was["calls"]:
        rooms = ", ".join(f"{r} {n:,} of {was['of'][r]:,}" for r, n in was["off"].items())
        why.append(f"the live gate answered {was['calls'] - was['same']:,} of {was['calls']:,} calls otherwise than this replay says ({rooms})")
    return why


def parts(code: bytes) -> dict[str, str]:
    """Each function of a file's `code` by its name, its docstring off, and each of its own tables, one of named rows row by row."""
    out: dict[str, str] = {}

    def walk(body: list[ast.stmt], pre: str) -> None:
        for x in body:
            if isinstance(x, ast.ClassDef):
                walk(x.body, f"{pre}{x.name}.")
            elif isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)):
                x.body = x.body[1:] if ast.get_docstring(x, clean=False) is not None else x.body
                out[pre + x.name] = ast.dump(x)
            elif isinstance(x, (ast.Assign, ast.AnnAssign)) and x.value is not None and not pre:
                rows = x.value if isinstance(x.value, ast.Dict) else None
                for t in x.targets if isinstance(x, ast.Assign) else [x.target]:
                    out.update({f"{ast.unparse(t)}[{k.value!s}]": ast.dump(v) for k, v in zip(rows.keys, rows.values) if isinstance(k, ast.Constant)} if rows
                               else {ast.unparse(t): ast.dump(x.value)})
    walk(ast.parse(code).body, "")
    return out


def changed(old: Path, new: Path, ran: Iterable[str]) -> list[str]:
    """The rules whose code is not the same in the two trees: each function that ran while either version decided (`ran`), and each
    table of the gates' own files."""
    names: dict[str, set[str]] = {f: set() for f in TABLES}
    for f, _, fn in (x.partition(":") for x in ran):
        names.setdefault(f, set()).add(fn)
    out = []
    for f, mine in sorted(names.items()):
        was, now = (p.read_bytes() if (p := tree / "yerk_ai" / f).is_file() else b"" for tree in (old, new))
        if was == now:
            continue
        a, b = parts(was), parts(now)
        rules = {q for q in a.keys() | b.keys() if f in TABLES and q.split("[")[0].isupper()}
        out += [f"{f.removesuffix('.py').replace('/', '.')}.{q}" for q in sorted(mine | rules) if a.get(q) != b.get(q)]
    return out


# -- the run
def swept(top: Path) -> None:
    """Under <state>/replay/: each list older than KEPT_DAYS, and the folder of a run whose process is gone (one killed outright left it)."""
    from .deploy import live
    for p in top.iterdir():
        with contextlib.suppress(OSError, ValueError):     # a name that is none of ours stays
            if p.name.startswith("run-") and not live(int(p.name.split("-")[1])):
                shutil.rmtree(p, ignore_errors=True)
            elif p.suffix == ".jsonl" and time.time() - p.stat().st_mtime > KEPT_DAYS * 86400:
                p.unlink()


def world_of(private: Path, state: Path, docs: list[dict[str, Any]], mine: dict[str, Any], rec: dict[str, Any], new: Path, at: float) -> dict[str, Any]:
    """What a version's rules look up beside a call, read outside (Asker's `facts`), no key file opened: `docs`, both sides'
    rooms.toml, for the rooms the made-up calls come from; `mine`, this side's yerkd.toml and rooms; `at`, the one time both sides' clocks say."""
    from . import texts
    from .config import REPO
    owners, people = ([n for n in docs[0] if n in docs[1] and all((str(d[n].get("privacy", "owner")) == "owner") is own for d in docs)] for own in (True, False))
    specs = {}
    for wid, folder in rec["workers"].items():
        with contextlib.suppress(OSError, ValueError):
            specs[wid] = {"folder": folder, "spec": dict(json.loads((Path(folder) / "worker.json").read_text()))}
    g, mounts, table = dict(mine["conf"].get("gmail") or {}), Path("/proc/self/mounts"), Path("tests", "test_gates_per_room.py")
    return {"private": str(private), "state": str(state), "at": at, "workers": specs, "first": [*owners[:1], *people[:1]], "people": people,
            "samples": next((p.read_text() for p in (new / table, REPO / table) if p.is_file()), ""), "mounts": mounts.read_text() if mounts.exists() else "",
            "programs": {p: shutil.which(p) for p in ("trash", "gio")},
            "mail": bool(g.get("password_file")) and (private / Path(str(g["password_file"])).expanduser()).is_file(),
            "texts": bool(texts.transport(texts.way(mine["conf"], mine["rooms"], state)))}


def run(private: Path, state: Path, old: Path, new: Path, *, commit: str = "", same: bool = False, settings: Path | None = None, days: float = 7.0,
        text: bool = False, go: Callable[..., Any] | None = None, limit: float = CAP, clock: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    """The replay: the last `days`' calls asked of the running version (`old`, its files; `commit`, what it is) on the settings the
    install has and of the new one (`new`; `same`: the same commit) on those of `settings`, each file the install's where it has
    none; side by side, through `go` (the wall: workers.checked), ended at `limit` (Late). Everything it writes but the list is
    removed at its end, whatever the end."""
    from . import deploy, workers
    from .config import rooms, write_private
    private, state = Path(os.path.abspath(private)), Path(os.path.abspath(state))
    began, go, top, rec = clock(), go or workers.checked, state / FOLDER, dict[str, Any]()

    def left() -> float:
        if (n := limit - (clock() - began)) <= 0:
            raise Late(0, rec.get("calls", 0))
        return n
    top.mkdir(mode=0o700, parents=True, exist_ok=True)
    swept(top)
    with deploy.interruptible():
        at = Path(tempfile.mkdtemp(prefix=f"run-{os.getpid()}-", dir=top))
        try:
            sides: dict[str, dict[str, Any]] = {}
            for side, given in (("old", None), ("new", settings)):
                (at / side).mkdir(mode=0o700)
                said = {f: next((p.read_text() for p in ([given / f] if given else []) + [private / f] if p.is_file()), None) for f in SETTINGS}
                if said["rooms.toml"] is None:
                    raise CannotRun("no rooms.toml in the private folder")
                said["yerkd.toml"] = said["yerkd.toml"] or ""      # an install may have none: seen here and said, so never the asker's to guess
                for f, t in said.items():
                    try:
                        sides.setdefault(side, {"said": said})[f] = tomllib.loads(str(t))
                    except tomllib.TOMLDecodeError as e:
                        raise CannotRun(f"{f} of the {side} side does not parse: {e}") from e
                    write_private(at / side / f, str(t))
            now = time.time()
            rec, calls = record(private, state, now - days * 86400, at / "calls.jsonl", left), at / "calls.jsonl"
            r: dict[str, Any] = {"record": rec, "days": days, "kinds": [], "why": [], "rows": [], "bare": not (private / "yerkd.toml").is_file(), "list": None}
            if not rec["calls"]:
                r["why"] = [f"no call of the last {days:g} days is on record"]
                return {**r, "mark": marked([], r["why"])}
            tables = [dict(sides[s]["rooms.toml"].get("rooms") or {}) for s in ("old", "new")]
            for (side, s), mine in zip(sides.items(), tables):
                with contextlib.suppress(SystemExit):      # one only a newer version takes is that version's to judge, in the asker
                    mine = rooms(private, str(s["said"]["rooms.toml"]))
                write_private(at / side / "facts.json", json.dumps(world_of(private, state, tables, {"conf": s["yerkd.toml"], "rooms": mine}, rec, new, now)))
            asker = new / "yerk_ai" / "replay.py"
            if not asker.is_file():                        # a version from before this: this one's own file asks
                shutil.copyfile(__file__, asker := at / "replay.py")

            def asked(tree: Path, side: str, record: Path = calls, facts: str = "facts.json") -> Asked:
                argv = [sys.executable, "-B", str(asker), "ask", "--tree", str(tree), "--settings", str(at / side), "--record", str(record),
                        "--facts", str(at / side / facts)]
                try:
                    p = go(argv, cwd=at, tree=tree, private=private, state=state, timeout=left())
                except subprocess.TimeoutExpired as e:
                    raise Late(reached(e.stdout), rec["calls"]) from e
                if getattr(p, "limit", 0):
                    raise Late(reached(p.stdout), rec["calls"])
                if p.returncode:
                    raise CannotRun(f"the {side} side did not answer: {(p.stderr.strip().splitlines() or [f'exit {p.returncode}'])[-1][:200]}")
                return answered(p.stdout)

            def once_more(lines: list[int], box: dict[str, list[int]]) -> dict[str, Asked]:
                want, few = set(lines), at / "again.jsonl"
                with open(calls, "rb") as f:
                    write_private(few, b"".join(line for n, line in enumerate(f) if n in want))
                for side in sides:
                    write_private(at / side / "again.json", json.dumps({**json.loads((at / side / "facts.json").read_text()), "there": box}))
                of = {"the running version": (old, "old"), "the new version": (new, "new")}
                return side_by_side({who: partial(asked, *of.get(who, (new, "old")), few, "again.json") for who in got})
            got = side_by_side({"the running version": lambda: asked(old, "old"), "the new version": lambda: asked(new, "new")})
            moved, by = any(sides["old"]["said"][f] != sides["new"]["said"][f] for f in SETTINGS), "the settings" if same else "the code"
            if moved and not same:
                try:
                    got["the new code on today's settings"] = asked(new, "old")
                except CannotRun:                          # the new code does not start on today's settings: the two cannot be told apart
                    by = "the code or the settings"
            r["again"] = {"calls": 0, "paths": 0}
            with contextlib.suppress(Late):                # no time left to ask again: the first answers stand, and what they lacked is a reason
                got, r["again"] = again(got, once_more)
            mid, (was, will) = got.get("the new code on today's settings"), list(got.values())[:2]
            apart = {room: n["room"] + n["workers"] for room, n in rec["rooms"].items() if any(room in v.says["unserved"] for v in got.values())}
            r |= compare(calls, was, will, mid, by, apart)
            since = live_since(private, state, commit)
            r["known"] = known(state, calls, was, since, now - 60, apart) if since is not None else None
            r["why"] = trusted(got, rec, r["known"], apart, name=lambda p: shown(p, private, state))
            r["changed"] = changed(old, new, {*was.says["ran"], *will.says["ran"]})
            r |= {"apart": apart, "says": {k: v.says for k, v in got.items()}, "moved": moved, "mark": marked(r["kinds"], r["why"]), "seconds": clock() - began}
            closed = {n for d in tables for n, c in d.items() if str(c.get("privacy", "owner")) != "owner"}
            if r["rows"]:
                r["list"] = write_private(top / f"{r['mark']}.jsonl", "".join(json.dumps(x if text or x["room"] not in closed else without(x)) + "\n" for x in r["rows"]))
            return r
        finally:
            shutil.rmtree(at, ignore_errors=True)


def without(row: dict[str, Any]) -> dict[str, Any]:
    """A call of a room with people as the list keeps it: its input left out, and the answers' own words, which quote it."""
    out = {**row, **{v: {k: row[v][k] for k in ("gate", "decision", "rule")} for v in ("old", "new")}}
    return {**out, **({"call": {k: v for k, v in row["call"].items() if k != "tool_input"}} if "call" in row else {})}


def side_by_side(jobs: dict[str, Callable[[], Asked]]) -> dict[str, Asked]:
    """Each job in a thread of its own; the first one's fault is raised. A Ctrl-C or SIGTERM while they run stops their units."""
    from . import workers
    got: dict[str, Asked] = {}
    bad: list[BaseException] = []

    def one(name: str, job: Callable[[], Asked]) -> None:
        try:
            got[name] = job()
        except BaseException as e:  # noqa: BLE001  raised again below, in the thread that waits
            bad.append(e)
    threads = [threading.Thread(target=one, args=x, daemon=True) for x in jobs.items()]
    for t in threads:
        t.start()
    try:
        for t in threads:
            t.join()
    except BaseException:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            workers.systemctl("stop", f"{workers.CHECK_UNIT}{os.getpid()}-*", timeout=30)
        raise
    if bad:
        raise min((e for e in bad if isinstance(e, Late)), key=lambda e: e.asked, default=bad[0])     # both late: what both were asked
    return {n: got[n] for n in jobs}


def live_since(private: Path, state: Path, commit: str) -> float | None:
    """When the running version and the settings it reads were both in place: a minute past its deploy's row, which is written before
    the restart, or a settings file's own time when later. None when the newest proven deploy is not `commit`: not known."""
    row = newest(state)
    return max([row[0] + 60, *((private / f).stat().st_mtime for f in SETTINGS if (private / f).is_file())]) if row and row[1] == commit else None


def newest(state: Path) -> tuple[float, str] | None:
    """(when, the commit) of the newest proven deploy or rollback, what runs; None with none on the ledger."""
    with contextlib.suppress(sqlite3.Error), contextlib.closing(sqlite3.connect(f"file:{state / 'ledger.sqlite'}?mode=ro", uri=True)) as db:
        row = db.execute("SELECT at, after FROM deploys WHERE outcome = 'proven' ORDER BY id DESC LIMIT 1").fetchone()
        return (float(row[0]), str(row[1])) if row else None
    return None


def shown(path: str, private: Path, state: Path) -> str:
    """A file as a line names it: by its place in the private or the state folder or the home."""
    for at, said in ((private, "<private>"), (state, "<state>"), (Path.home(), "~")):
        if Path(path).is_relative_to(at):
            return f"{said}/{Path(path).relative_to(at)}"
    return path


# -- what is said of it
def report(r: dict[str, Any], old: str, new: str) -> list[str]:
    """The command's lines: the counts, the kinds, what the new version reads, the known answers, the reasons not to believe it, the
    mark. Rooms, tools, answers and counts; never a call's text."""
    rec, kinds, why = r["record"], r["kinds"], r["why"]
    out = [f"{old} runs; {new} is asked beside it, over {r['days']:g} days",
           *(["the new version reads settings that are not the install's own"] if r.get("moved") else []),
           f"{rec['calls']:,} calls on record, of {rec['sessions'][0]:,} of {rec['sessions'][1]:,} sessions, {rec['bytes'] / 1e6:,.0f} MB read in {rec['seconds']:.0f} s"]
    out += [f"  {room}: {n['room']:,} of the {n['asked']:,} its gate was asked about, {n['workers']:,} of its workers'" for room, n in rec["rooms"].items()]
    out += ["no yerkd.toml in the private folder: the settings are Yerk AI's defaults"] if r["bare"] else []
    if "says" in r:
        out += [f"  not asked: {n:,} of {room}, a room not in both rooms.toml" for room, n in r["apart"].items()]
        out += [f"{who} answered in {v['seconds']:.0f} s on {len(v['rules'])} approval rules and {'no list of' if v['kept'] is None else v['kept']} kept paths"
                for who, v in r["says"].items()]
        if paths := r["again"]["paths"]:
            out.append(f"asked once more, told what this box has where the wall hides it: {r['again']['calls']:,} calls, {paths:,} paths")
        n = sum(sum(k["rooms"].values()) for k in kinds if k["who"] != MADE_UP)
        made = r["says"]["the new version"]["made"]
        out.append(f"the same: each of the {r['alike']:,} calls and the {made:,} made-up ones, {r['words']:,} of the calls in other words" if not kinds and not why else
                   f"{r['alike']:,} calls answered alike ({r['words']:,} in other words), {n:,} differently, {r['unanswered']:,} with no answer; {made:,} made-up calls asked")
        out += [f"  {sum(k['rooms'].values()):4,}  {k['way']} | {k['who']} | {k['tool']} | {k['old']} -> {k['new']} | {k['by']} | "
                + ", ".join(f"{room} {m:,}" for room, m in k["rooms"].items()) for k in kinds]
        a, b = (r["says"][who] for who in ("the running version", "the new version"))
        was = {k for of in a["reads"].values() for k in of}
        out += [f"keys the new version reads that no call carried: {', '.join(k + ('' if k in was else ' (not read before)') for k in b['unmet'])}"] if b["unmet"] else []
        if r["changed"]:
            out.append(f"rules that changed: {', '.join(r['changed'])}" + ("" if kinds else "; no call of these days met the change, so this replay says nothing about them"))
        k = r["known"]
        out.append("known answers: none, since the newest proven deploy is not what runs" if k is None else
                   f"known answers: {k['same']:,} of the {k['calls']:,} calls since {time.strftime('%Y-%m-%d %H:%M', time.localtime(k['since']))} answered as the live gate did"
                   + (f", fewer than {FEWEST}: they say little" if k["calls"] < FEWEST else ""))
    out += [f"not to be believed: {x}" for x in why]
    out.append(f"mark {r['mark']}" + (f", the list in {r['list']}" if r["list"] else ""))
    out += [f"once you have read it: this command again with --read {r['mark']}"] if kinds or why else []
    return [*out, NOT_SEEN]


def card(r: dict[str, Any]) -> list[str]:
    """The same on a deploy's card: all the same, how many go now and how many stop now, nothing to compare, or not to be
    believed with the first reason. A count that does not fit the first line has the next one: none is ever cut off."""
    from . import words as W
    if not r["record"]["calls"]:
        return [W.line(f"{W.NOTHING} {W.REPLAYED_NONE}")]
    n = Counter[str]()
    for k in r["kinds"]:
        n["made" if k["who"] == MADE_UP else k["way"]] += sum(k["rooms"].values())
    said = [(W.REPLAYED_GO, n[NOW_GOES]), (W.REPLAYED_STOP, n[NOW_STOPS]), (W.REPLAYED_OTHER, n[OTHER_STOP] + n[OTHER_GO]), (W.REPLAYED_MADE, n["made"])]
    out = list[str]()
    for x in (t.format(n=f"{m:,}") for t, m in said if m):
        if out and W.width(f"{out[-1]}, {x}") <= W.PHONE:
            out[-1] += f", {x}"
        else:
            out.append(f"{W.PLAIN} {x}" if out else f"{W.WORKING} {W.REPLAYED_DIFFERS.format(said=x)}")
    if r["why"]:
        return [*out, W.line(f"{W.WORKING} {W.REPLAYED_DOUBT}"), W.line(f"{W.PLAIN} {W.no_paths(r['why'][0])}")]
    return out or [W.line(f"{W.DONE} {W.REPLAYED_SAME.format(n=f'{r['alike']:,}')}")]


def said(private: Path, state: Path, conf: dict[str, Any], tree: Path, before: str, target: str, copy: Path, go: Callable[..., Any] | None = None,
         clock: Callable[[], float] = time.monotonic, kept: dict[str, Any] | None = None) -> list[str]:
    """A deploy's replay, before anything moves: its lines on the card, and it never stops one. Whatever it ends in, a fault of its own or its limit
    (LIMIT) among them, is said too. None with [deploy] replay = false, or a diff that touches nothing under yerk_ai/. `copy`: the target's files, as
    its checks ran on them; `kept` gets the time it took, for the deploy's row."""
    from . import deploy
    from . import words as W
    if conf.get("replay", True) is False:
        return []
    began, asks = clock(), True
    try:
        if not (asks := bool(deploy.git(tree, "diff", "--name-only", before, target, "--", "yerk_ai"))):
            return []
        with deploy.copied(tree, before, state, "-old") as old:
            r = run(private, state, old, copy, commit=before, go=go or (deploy.plain if conf.get("wall", True) is False else None), limit=LIMIT, clock=clock)
        if r["rows"]:
            deploy.warn(f"replay: the calls answered differently are in {r['list']}")
        return card(r)
    except Late as e:                                      # said as what it is: not done, how far it came, and that nothing waited for it
        far = W.REPLAYED_ASKED.format(n=f"{e.asked:,}", of=f"{e.of:,}") if e.of else W.REPLAYED_UNREAD
        return [W.line(f"{W.NOT_DONE} {W.REPLAYED_LATE.format(span=W.span(LIMIT))}"), W.line(f"{W.PLAIN} {far}"), W.line(f"{W.PLAIN} {W.REPLAYED_ON}")]
    except (Exception, SystemExit) as e:  # noqa: BLE001  it says and never stops: the deploy goes on as without it
        deploy.warn(f"replay: {e if isinstance(e, CannotRun) else deploy.fault(e)}")
        return [W.line(f"{W.WORKING} {W.REPLAYED_BROKE}"), W.line(f"{W.PLAIN} {W.no_paths(str(e)) if isinstance(e, CannotRun) else deploy.fault(e)}")]
    finally:
        if asks:                                           # so the next slow one is seen coming
            deploy.warn(took := W.REPLAYED_TOOK.format(n=f"{clock() - began:.0f}", most=f"{LIMIT:.0f}"))
            if kept is not None:
                kept["note"] = took


def main(private: Path, state: Path, ref: str = "", days: float = 7.0, settings: str = "", text: bool = False, read: str = "",
         go: Callable[..., Any] | None = None) -> int:
    """`yerk replay [REF]`: 0, every call answered the same and the replay believed, or `read` is this very mark; 3, something differs
    or it is not to be believed, and nobody read it; 1, it could not run; 2, a settings folder that holds neither file."""
    from . import deploy, workers
    from . import words as W
    from .config import EXAMPLE_PRIVATE, REPO, Unread, load_toml
    given = Path(settings).expanduser().resolve() if settings else None
    if given and not any((given / f).is_file() for f in SETTINGS):
        print(f"{given} holds neither {' nor '.join(SETTINGS)}", file=sys.stderr)
        return 2
    try:
        if private.resolve() == EXAMPLE_PRIVATE.resolve():
            private, state = deploy.daemon_layer(state, None, Path("/proc"), deploy.Systemd) or (private, state)
            if private.resolve() == EXAMPLE_PRIVATE.resolve():
                raise CannotRun(W.NO_LAYER)
        conf = dict(load_toml(private / "yerkd.toml").get("deploy", {})) if (private / "yerkd.toml").is_file() else {}
        if not (at := str(conf.get("tree") or "")):
            unit = str(conf.get("unit") or "") or deploy.unit_of(state, Path("/proc"), lambda u: deploy.Systemd(u).show("MainPID"))
            at = deploy.Systemd(unit).show("WorkingDirectory") if unit else ""
        tree = Path(at or REPO)
        row = newest(state)
        old, new = commits(tree, row[1] if row else "", ref)
        with deploy.copied(tree, old, state, "-old") as a, deploy.copied(tree, new, state, "-new") as b:
            r = run(private, state, a, b, commit=old, same=old == new, settings=given, days=days, text=text,
                    go=go or (deploy.plain if conf.get("wall", True) is False else None))
    except Late:
        print(f"could not run: a version had not answered in {W.span(CAP)}")
        return 1
    except Unread:                                         # cli.main says it
        raise
    except (CannotRun, deploy.NoCopy, OSError, ValueError, SystemExit, sqlite3.Error, subprocess.SubprocessError) as e:
        print(f"could not run: {e if isinstance(e, (CannotRun, deploy.NoCopy, workers.NoWall, SystemExit)) else deploy.fault(e)}")
        return 1
    except KeyboardInterrupt:                              # Ctrl-C, SIGTERM or SIGHUP: its files and its units are gone by now
        print("could not run: stopped")
        return 1
    print("\n".join(report(r, old[:8], f"{new[:8]}{f' ({ref})' if ref and not new.startswith(ref) else ''}")))
    return 0 if not r["kinds"] and not r["why"] or read and read == r["mark"] else 3


def commits(tree: Path, runs: str, ref: str) -> tuple[str, str]:
    """(the commit that runs, else the checkout's own; the one to ask beside it: `ref`, else the checkout's branch on its remote)."""
    from . import deploy

    def commit(name: str) -> str:
        with contextlib.suppress(subprocess.CalledProcessError):
            return deploy.git(tree, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}")
        return ""
    if not (old := commit(runs) if runs else "") and not (old := commit("HEAD")):
        raise CannotRun("the checkout holds no commit")
    ref = ref or "@{upstream}"
    if not (new := commit(ref) or (commit(f"origin/{deploy.branch(tree)}") if ref == "@{upstream}" else "")):
        raise CannotRun(f"no commit {ref if ref != '@{upstream}' else 'on the remote of the branch checked out'}")
    return old, new


if __name__ == "__main__":
    if sys.argv[1:2] != ["ask"]:
        print("usage: python replay.py ask --tree TREE --settings DIR --record FILE --facts FILE (`yerk replay` runs it)", file=sys.stderr)
        sys.exit(2)
    sys.exit(ask(sys.argv[2:]))
