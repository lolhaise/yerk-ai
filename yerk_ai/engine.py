"""The only code that speaks Claude Code's headless protocol.

One long-lived `claude -p` per active room, stream-json both ways:
- stdin: one JSON line per user message
- stdout: one JSON event per line (system, replayed user lines, stream events, assistant, result)

Yerk AI mints every session id and keeps the room-to-session table, so no other run can rebind
a room, and a lock file lets one live process own a session at a time. Settings come only from
`--settings` (`--setting-sources ""`), MCP servers only from `--mcp-config` (`--strict-mcp-config`),
tools only from the `--tools` allowlist, and the assembled context from
`--append-system-prompt-file`.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import hmac
import json
import logging
import math
import os
import queue
import re
import secrets
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import IO, Any, Callable

from . import hidden, words
from .accounts import Account, account_env
from .cgroups import Groups, into
from .config import BUILT, OWNER_AUDIENCE, SIZES, STARTS, write_private
from .ledger import Ledger
from .lifted.classify import Failure, FailureTable
from .transcribe import is_audio
from .watch import is_video
from .words import unmarked

log = logging.getLogger("yerk.engine")
STREAM_FLAGS = ["-p", "--input-format", "stream-json", "--output-format", "stream-json",
                "--verbose", "--include-partial-messages", "--replay-user-messages"]
CONTEXT = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")   # a call's usage: the session's size
# Fast mode bills usage credits, never the plan: it reaches a process only through fast_reaches. Fable 5.2 alone, by its full
# id: on an Opus model "fastMode" in --settings turns fast mode on at launch with no command (Claude Code's fast mode page,
# 2026-11-11), and an alias is resolved by Claude Code, not here.
FAST_MODELS, FAST_ON, FAST_WAIT = frozenset({"claude-fable-5-2"}), "/fast on", 60.0
SIZE_WAIT = 15.0     # seconds RoomProcess.size waits for its answer (2.1.321 answered in 0.1 s, a session's first in 1.2 s)
# seconds RoomProcess.reconnect waits: 2.1.321 answers once the add-on is back (0.1 s for a quick one, a slow one's start
# whole) and with its own error past its connect timeout (MCP_TIMEOUT, 30 s unless set)
RECONNECT_WAIT = 60.0
# seconds RoomProcess.side waits for a side question's answer: Claude Code 2.1.354 gives up on one by itself after 11 minutes,
# with an error of its own, and an answer took it 1 to 3 s (probed 2026-12-22)
SIDE_WAIT = 690.0
SIDE = "side-"        # a side question's request id starts so: _read hands its answer to its asker, never to control's queue
# Claude Code 2.1.333 on streams {"type": "keep_alive"} now and then, while a turn runs or a control request waits: a liveness
# line with no payload that "receivers must ignore" (the Agent SDK's types). Read as an event it would restart a hung turn's
# silence window for good, so it is this exact type alone that is never one (RoomProcess._read)
KEEP_ALIVE = "keep_alive"
# seconds read_turn waits, once a turn's stream ended, for its process's own word on how it ended (its exit code or signal)
EXIT_WAIT = 2.0
CUT_BY_STOP = "cut by yerkd's stop"     # the note of a turn whose process ended while yerkd itself was stopping
LOST = ("failed", "needs-auth")          # an add-on's status in Claude Code's init that is named (RoomProcess.lost); never
                                         # `pending`, which can still connect
TOOLS_LOST = "tools lost at start: "     # the row's note of a turn that named an add-on its process started without


CRASHED = "error_during_execution"   # a crash's result subtype: its usage, total and modelUsage may be zeroed, so no known use
COUNT_MOST = 2**53                  # the largest token count a result's figure is taken at (SQLite's integers end at 2**63)
# the two lines Claude Code 2.1.348 on writes on stderr at a -p start whose own settings file in the config folder is
# damaged, under CLAUDE_CODE_RESTORE_CONFIG_FROM_BACKUP (account_env): put back from its newest good backup, or not and run
# on a backup (the docs' error reference: "Restored <path> from <backup>", "Claude Code couldn't restore <path>, so this
# run uses a backup").
# Read on every line of a process's stderr a turn's row has not read yet, whatever the turn's outcome (RoomProcess.record)
RESTORES = ((re.compile(r"^\W*Restored \S.* from \S"), words.CONFIG_RESTORED),
            (re.compile(r"^\W*Claude Code couldn['\u2019]t restore \S.*, so this run uses a backup"), words.CONFIG_ON_BACKUP))
STDERR_READ = 1 << 20               # the most of a process's unread stderr one row reads; its start, where a restore is said


def count_of(v: Any) -> int | None:
    """A token count as a result says one: an int that is no bool, or a finite float with no fraction, from 0 to COUNT_MOST;
    None for anything else, so a figure that is none never stops a turn's row or a worker's settle."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or isinstance(v, float) and not (math.isfinite(v) and v.is_integer()):
        return None
    return int(v) if 0 <= v <= COUNT_MOST else None


def total_of(v: Any) -> float | None:
    """A running total_cost_usd as a result says one: a finite number from 0 that is no bool; None for anything else."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    with contextlib.suppress(OverflowError):
        if math.isfinite(x := float(v)) and x >= 0:
            return x
    return None


def used(result: dict[str, Any] | None) -> dict[str, int | None]:
    """A turn's own tokens from its result's `usage` (stream-json input: that turn's alone, its every step summed, the main
    loop's; Claude Code's cost tracking page, 2026-12-10): input with cache writes, those writes alone, cache reads and output; None each where
    the result said none, a crash's (CRASHED) or a count that is none (count_of), so a turn with no result is never counted
    as one that used nothing."""
    u = (result or {}).get("usage")
    none: dict[str, int | None] = {"tokens_in": None, "tokens_written": None, "tokens_cached": None, "tokens_out": None}
    if not isinstance(u, dict) or (result or {}).get("subtype") == CRASHED:
        return none
    got = [count_of(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")]
    if None in got:
        return none
    inp, write, read, out = (int(x or 0) for x in got)
    return {"tokens_in": inp + write, "tokens_written": write, "tokens_cached": read, "tokens_out": out}


def claude_bin() -> str:
    return os.environ.get("YERK_CLAUDE", "claude")


def project_dir(cwd: Path) -> str:
    """Claude Code's folder for a working directory under <config dir>/projects/ (its 2.1.301 sanitizer; the docs agree):
    each UTF-16 unit outside [a-zA-Z0-9] a "-"; past 200, the first 200, "-" and |the path's string hash| in base 36."""
    units, h, tail = memoryview(str(cwd).encode("utf-16", "surrogatepass")[2:]).cast("H"), 0, ""
    for u in units:                               # JavaScript's 32-bit string hash: h * 31 + unit
        h = (h * 31 + u) % 2 ** 32
    name, h = "".join(chr(u) if chr(u).isascii() and chr(u).isalnum() else "-" for u in units), min(h, 2 ** 32 - h)
    while h or not tail:                          # h is now the signed 32-bit value's absolute value
        h, tail = h // 36, "0123456789abcdefghijklmnopqrstuvwxyz"[h % 36] + tail
    return name if len(name) <= 200 else f"{name[:200]}-{tail}"


class SessionBusy(RuntimeError):
    """Another live process holds this session."""


@dataclass
class RoomSpec:
    room: str
    model: str
    cwd: Path
    tools: list[str] = field(default_factory=list)           # --tools allowlist; [] means none
    allow: list[str] = field(default_factory=list)           # --allowedTools permission rules
    settings: dict[str, Any] = field(default_factory=dict)   # written to a file for --settings
    context_file: Path | None = None                         # --append-system-prompt-file
    mcp_config: Path | None = None                           # --mcp-config
    add_dirs: list[Path] = field(default_factory=list)       # --add-dir: folders the room may read
    extra_args: list[str] = field(default_factory=list)
    token: str = ""                                          # this process's credential for /hook and /mcp (bound with the session)
    fast: bool = False                                       # the room's own /fast on; reaches Claude Code only by fast_reaches
    sizes: dict[str, int] | None = None                      # each appended part's characters in context_file (kept_start keeps them)
    audience: str = ""                                       # who the room answers (config.audience), bound with its session
    env: dict[str, str] = field(default_factory=dict)        # over the account's environment: a shell room's PATH (science.py)


def fast_reaches(spec: RoomSpec) -> bool:
    """Fast mode for this process: the room asked for it and the model it launches on, read at launch (Room._start may
    change it after the spec was built), is Fable 5.2."""
    return spec.fast is True and spec.model in FAST_MODELS


def fast_probe(account: Account, model: str, timeout: float = 20.0) -> tuple[str, str]:
    """Ask Claude Code itself whether `account` takes fast mode on `model`: /fast on, a local command that makes no model
    request (num_turns 0, cost 0: PROBES 2026-11-11), launched with fast mode in its --settings value as -p requires, under
    the account's environment in an empty folder, nothing loaded or kept. (fast_mode_state, its words); ("", why) when it
    gave no result."""
    argv = [claude_bin(), "-p", FAST_ON, "--model", model, "--output-format", "stream-json", "--verbose", "--no-session-persistence",
            "--setting-sources", "", "--strict-mcp-config", "--tools", "", "--settings", json.dumps({"fastMode": True, "disableAllHooks": True})]
    with tempfile.TemporaryDirectory(prefix="yerk-fast-") as cwd:
        try:
            p = subprocess.run(argv, cwd=cwd, env=account_env(account), capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("fast probe on account %s: %s", account.name, e)
            return "", ""
        finally:       # the folder Claude Code made for this working folder under projects/: empty, nothing is persisted
            with contextlib.suppress(OSError):
                (account.config_dir / "projects" / "".join(c if c.isalnum() else "-" for c in os.path.realpath(cwd))).rmdir()
    for raw in reversed(p.stdout.splitlines()):
        with contextlib.suppress(ValueError):
            if (ev := json.loads(raw)).get("type") == "result":
                return str(ev.get("fast_mode_state") or ""), str(ev.get("result") or "")
    log.warning("fast probe on account %s: no result, exit %s: %s", account.name, p.returncode, p.stderr.strip()[-300:])
    return "", ""


def token_hash(token: str) -> str:
    """A room token as the session table keeps it: its SHA-256, so the file holds no live token."""
    return hashlib.sha256(token.encode()).hexdigest()


def hashed(rows: dict[str, Any]) -> dict[str, Any]:
    """The rows with each plain `token` (a table from before the hashes) moved to `token_sha256`."""
    out: dict[str, Any] = {}
    for room, row in rows.items():
        if isinstance(row, dict) and "token" in row:
            row = dict(row)
            tok = str(row.pop("token") or "")
            row["token_sha256"] = token_hash(tok) if tok else ""
        out[room] = row
    return out


class SessionTable:
    """room -> {session_id, account, bound, token_sha256, transcript, audience, audience_for}: a JSON file only Yerk AI writes.
    `token_sha256` is the hash of the credential the room's process sends on every hook and MCP call
    (the daemon knows the room by it: identity from the binding, never from a header a caller picks);
    the token itself is never written, so a copy of the file opens nothing. `transcript` is the
    session's transcript path, learnt from the first hook call, so a hop resumes by path. `audience` is who the room
    answered when the session was made (config.audience), written by every bind with the session's id (`audience_for`), so a
    row whose session changed under it (an older bind that merged) is read as none (made_for).
    Every write holds the table's lock file (flock) and lands through a temp file of the writer's own,
    so two rooms binding together both keep their rows (restart test R3)."""

    def __init__(self, path: Path):
        self.path = path

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            return dict(json.loads(self.path.read_text()))
        except (OSError, ValueError):
            return {}

    def load(self) -> dict[str, dict[str, Any]]:
        """The rows; a table that still holds plain tokens is rewritten with their hashes, once."""
        data = self._read()
        if not any(isinstance(r, dict) and "token" in r for r in data.values()):
            return data
        try:
            return self._write(None, {})
        except OSError:                          # a reader that cannot write still finds rooms by the hash
            return hashed(data)

    def get(self, room: str) -> dict[str, Any] | None:
        return self.load().get(room)

    def by_token(self, token: str) -> str | None:
        """The room whose live process holds `token`, or None (an unbound call): the caller's value is
        hashed and each row's hash compared in constant time, like the install's secret (cold read F7)."""
        if not token:
            return None
        want = token_hash(token).encode()
        return next((room for room, row in self.load().items()
                     if hmac.compare_digest(str(row.get("token_sha256") or "").encode(), want)), None)

    def session_of_token(self, token: str) -> dict[str, str] | None:
        """The session whose live process holds `token`, as its row gives it in one read: {room, session_id, audience}, the
        audience that session was made for (made_for: "" for a row from before audiences), or None (an unbound call). The
        caller's value is hashed and each row's hash compared in constant time, as by_token does (cold read F7)."""
        if not token:
            return None
        want = token_hash(token).encode()
        return next(({"room": room, "session_id": str(row.get("session_id") or ""), "audience": made_for(row)}
                     for room, row in self.load().items()
                     if hmac.compare_digest(str(row.get("token_sha256") or "").encode(), want)), None)

    def session_of_id(self, session_id: str) -> dict[str, str] | None:
        """The row whose session is `session_id`, in session_of_token's shape: {room, session_id, audience} (made_for), or None
        when no row has it: a hook call that came with no room's token is compared as the session its payload names."""
        if not session_id:
            return None
        return next(({"room": room, "session_id": session_id, "audience": made_for(row)}
                     for room, row in self.load().items() if row.get("session_id") == session_id), None)

    def by_session(self, session_id: str) -> str | None:
        if not session_id:
            return None
        return next((room for room, row in self.load().items() if row.get("session_id") == session_id), None)

    def update(self, room: str, **fields: Any) -> dict[str, Any]:
        """Set fields of a room's row under the lock; the row is created when missing."""
        return dict(self._write(room, fields)[room])

    def drop(self, room: str) -> bool:
        """A room's row out of the table under the lock (`yerk room erase`): its next start binds a new session and no token
        or transcript of the old one is on file. True when it had one."""
        had = room in self._read()
        if had:
            self._write(room, {}, drop=True)
        return had

    def _write(self, room: str | None, fields: dict[str, Any], drop: bool = False) -> dict[str, dict[str, Any]]:
        """Under the lock: the table read again, `fields` set on `room`'s row (None: no change; `drop`: the row out), every
        plain token hashed, the whole table written."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path.with_suffix(".lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            data = self._read()
            if drop:
                data.pop(str(room), None)
            elif room is not None:
                data[room] = {**dict(data.get(room) or {}), **fields}
            data = hashed(data)
            write_private(self.path, json.dumps(data, indent=1))
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
        return data

    def bind(self, room: str, session_id: str, account: str, token: str = "", transcript: str = "", audience: str = "") -> None:
        """A process start: the session, the account, the hash of this process's token and the audience the session was made
        for, written every time; the transcript path is kept when the session is the same one (a hop) and cleared when it is new."""
        prev = self.get(room) or {}
        keep = transcript or (str(prev.get("transcript") or "") if prev.get("session_id") == session_id else "")
        self.update(room, session_id=session_id, account=account, bound=round(time.time(), 3),
                    token_sha256=token_hash(token or secrets.token_hex(16)), transcript=keep, audience=audience,
                    audience_for=session_id)


def answers(had: str, now: str) -> bool:
    """A session made for audience `had` (its row's, "" for a row from before audiences) goes on in a room that answers `now`
    (config.audience): the same one, or none on file in a room that answers the owner alone, whose sessions were all the
    owner's; never in a family or shared room, since whether it was switched cannot be read from the row."""
    return had == now or (not had and now == OWNER_AUDIENCE)


def made_for(row: dict[str, Any]) -> str:
    """Who a row's session was made for: its `audience` when written for that session (`audience_for`), else "", as a row from
    before audiences (answers). A bind that writes no audience (main's, after a rollback) merges a new session under the field."""
    return str(row.get("audience") or "") if row.get("audience_for") == row.get("session_id") else ""


class SessionLock:
    """An exclusive, non-blocking flock on <state>/locks/<session>.lock."""

    def __init__(self, path: Path):
        self.path = path
        self.fd: int | None = None

    def acquire(self) -> "SessionLock":
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise SessionBusy(self.path.stem) from None
        os.ftruncate(fd, 0)
        os.write(fd, str(os.getpid()).encode())
        self.fd = fd
        return self

    def release(self) -> None:
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None


def visible(e: dict[str, Any]) -> bool:
    """A stream event a progress card could show: the first words, or a tool starting."""
    if e.get("type") == "content_block_delta":
        return (e.get("delta") or {}).get("type") == "text_delta"
    if e.get("type") == "content_block_start":
        return (e.get("content_block") or {}).get("type") == "tool_use"
    return False


@dataclass
class Turn:
    started: float
    first_visible: float | None = None
    ended: float | None = None
    accepted: list[float] = field(default_factory=list)      # times our user lines were replayed
    replayed: list[str] = field(default_factory=list)         # their texts: one replay may carry several lines joined with "\n"
    text: str = ""
    subtype: str = ""
    is_error: bool = False
    error_type: str | None = None
    outcome: str = "running"                                  # ok, error, empty, timeout, exited, cut (yerkd's own stop)
    models: list[str] = field(default_factory=list)          # the models that executed
    fallback_model: str | None = None
    flags: list[str] = field(default_factory=list)            # stream events the failure table reads
    windows: dict[str, Any] | None = None                     # the last rate_limit_event's usage windows
    resets: float | None = None                               # when the limit a rejected rate_limit_event hit resets (epoch)
    tools: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    result: dict[str, Any] | None = None
    failure: Failure | None = None
    context: int = 0                                          # the session's tokens at its last call (0: none said)
    reached: int = 0                                          # ... as the turn runs, from each main-thread call's message_start
                                                              # on: a mid-turn copy's trigger (Room._midturn), never the row's
    compacted: dict[str, Any] | None = None                   # a compaction's compact_metadata (pre_tokens, post_tokens)
    fast_note: str = ""                                       # "Fast mode disabled · Out of usage credits", once a turn while it lasts
    keep_alive: int = 0                                       # the keep_alive lines that came while it was read (never events)
    usd: float | None = None                                  # its own dollars at API list prices (RoomProcess.spend)
    spent: float | None = None                                # its result's running total, the session's so far
    exit_note: str = ""                                       # how its process ended, once its stream did (RoomProcess.exit_said)
    down: dict[str, str] = field(default_factory=dict)        # each add-on its init said failed or needs-auth (LOST): its status
    lost: list[str] = field(default_factory=list)             # those this turn named, once a process start (RoomProcess.lost)

    def observe(self, t: float, ev: dict[str, Any]) -> None:
        kind = ev.get("type")
        if kind == "user" and ev.get("isReplay"):
            self.accepted.append(t)
            c = (ev.get("message") or {}).get("content")
            self.replayed.append(c if isinstance(c, str) else "".join(str(b.get("text") or "") for b in c or [] if b.get("type") == "text"))
        elif kind == "stream_event":
            e = ev.get("event") or {}
            if self.first_visible is None and visible(e):
                self.first_visible = t
            if e.get("type") == "message_start" and "parent_tool_use_id" in ev and not ev["parent_tool_use_id"]:   # the room's call as
                u = (e.get("message") or {}).get("usage") or {}       # it starts; 2.1.321 streams none of a subagent's (2026-11-18)
                self.reached = sum(int(u.get(k) or 0) for k in CONTEXT) or self.reached
        elif kind == "assistant":
            if ev.get("error"):
                self.error_type = str(ev["error"])
            for c in (ev.get("message") or {}).get("content") or []:
                if c.get("type") == "tool_use":
                    self.tools.append(str(c.get("name")))
            u = (ev.get("message") or {}).get("usage") or {}       # a subagent's calls (parent_tool_use_id) are not the room's
            if not ev.get("parent_tool_use_id") and (n := sum(int(u.get(k) or 0) for k in CONTEXT)):
                self.context = self.reached = n
        elif kind == "system" and ev.get("subtype") == "compact_boundary":
            self.compacted = dict(ev.get("compact_metadata") or {})
            self.context = int(self.compacted.get("post_tokens") or 0) or self.context
        elif kind == "system" and ev.get("subtype") == "init":       # at each turn's start (2.1.347), each add-on's status
            for s in ev.get("mcp_servers") or []:
                if isinstance(s, dict) and s.get("status") in LOST:
                    self.down.setdefault(str(s.get("name") or "an add-on"), str(s["status"]))
        elif kind == "system" and ev.get("subtype") == "model_refusal_fallback":
            self.fallback_model = ev.get("fallback_model") or "another model"
        elif kind == "system" and ev.get("subtype") == "notification" and str(ev.get("key") or "").endswith("-hook-error"):
            self.flags.append(f"hook_error:{unmarked(str(ev.get('text') or '')).split(' · ')[0][:120]}")   # its words, minus the key hint
        elif kind == "system" and ev.get("subtype") == "notification" and (note := unmarked(str(ev.get("text") or ""))).startswith("Fast mode"):
            self.fast_note = note[:200]     # the turn runs on at standard speed (fast mode page, 2026-11-11); past 2.1.337's mark
        elif kind == "rate_limit_event":
            info = ev.get("rate_limit_info") or {}
            self.windows = info.get("unifiedWindows") or self.windows
            if info.get("status") == "rejected":
                self.flags.append("credits_required" if info.get("errorCode") == "credits_required" else "rate_limit_rejected")
                self.resets = info.get("resetsAt") or ((self.windows or {}).get(str(info.get("rateLimitType"))) or {}).get("resetsAt")
        elif kind == "result" and (ev.get("origin") or {}).get("kind") != "task-notification":   # a result of Claude Code's
            self.result, self.ended = ev, t        # own turn for a background command's notice (a resume reports the orphans) ends nothing
            self.text = str(ev.get("result") or "")
            self.subtype = str(ev.get("subtype") or "")
            self.is_error = bool(ev.get("is_error"))
            self.models = list((ev.get("modelUsage") or {}).keys())
            self.errors = [str(x) for x in ev.get("errors") or []]
            self.outcome = "error" if self.is_error or self.subtype != "success" else "ok"

    def ms(self, t: float | None) -> int | None:
        return None if t is None else int((t - self.started) * 1000)


KEEP_STARTS = 12                      # a room's kept start files, newest first: a session older than these starts from the files


def kept_start(room_dir: Path, built: Path, sid: str, began: str = "", sizes: dict[str, int] | None = None) -> bool:
    """The start file a process is given (`built`, the room's context.md, which every reader of it then reads as sent). A
    session resumed, or copied for a compaction (`began`: its id, or the id it was copied from), is given the text it began
    with, kept in <room>/starts/<id>.md, so its system prompt never changes under it: Claude Fable 5.2's page, "Make these
    changes in new conversations only.", since on 5.2 the API checks the prefix for every account and thinking after a
    changed system prompt is invalid, so a resumed request can fail. Every change since rides the newest message
    (context.news, from <id>.json, the texts it tells the start was built from). A fresh session, or one begun before its start
    was kept, takes the current files and keeps them under its id, its .json with BUILT (now) and SIZES (`sizes`, each appended
    part's characters in that text); a resumed or a copied one carries its .json over whole, so both stay those of the text it
    is given. The oldest past KEEP_STARTS are removed, each with its .json, its .pack and its .seed (Room), never the one a copy
    is being made from, nor the one a move stands from (context.moved: `yerk room freshen ROOM --back` resumes it). True when
    the session took the current files (fresh, or its kept text gone), so its first message may owe a pack."""
    folder, mine = room_dir / STARTS, room_dir / STARTS / f"{sid}.md"
    src = folder / f"{began}.md" if began else None
    if not (took := src is None or not src.is_file()):
        assert src is not None
        text, seen = src.read_text(errors="replace"), src.with_suffix(".json")
        texts = seen.read_text(errors="replace") if seen.is_file() else ""
    else:
        text = built.read_text(errors="replace")
        try:
            told = dict(json.loads((room_dir / "rules-seen.json").read_text()).get("start", {}))
        except (OSError, ValueError, AttributeError, TypeError):
            told = {}
        texts = json.dumps({**told, BUILT: time.time(), **({SIZES: sizes} if sizes is not None else {})})
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if built.read_text(errors="replace") != text:
        write_private(built, text)
    write_private(mine, text)
    if texts:
        write_private(mine.with_suffix(".json"), texts)
    from .context import moved
    held = {began, *([str(m.get("from"))] if (m := moved(room_dir.parent.parent, room_dir.name)).get("stands") else [])}
    with contextlib.suppress(OSError):                  # a file another start of the room removed meanwhile: the next start prunes
        for old in sorted(folder.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[KEEP_STARTS:]:
            for gone in (old, old.with_suffix(".json"), old.with_suffix(".pack"), old.with_suffix(".seed")) if old.stem not in held else ():
                gone.unlink(missing_ok=True)
    return took


@dataclass(frozen=True)
class Side:
    """What came of a side question (RoomProcess.side, Room.aside): its answer, or why there is none, one of words.SIDE_WHYS'
    keys, with Claude Code's own words for it (`said`), and the session it was asked in with who that session was made for."""
    answer: str = ""
    why: str = ""
    said: str = ""
    session: str = ""
    audience: str = ""


class RoomProcess:
    """One Claude Code process for one room's session."""
    # each side question out, by its request id: its asker's own box (side); None before the first and once the stream ended
    sides: dict[str, queue.Queue[dict[str, Any] | None]] | None = None
    _sides_lock = threading.Lock()             # one for every process: held for a look at a table alone, never for a wait
    groups: Groups | None = None               # the rooms' memory groups (the daemon's): it starts in its room's; None, in yerkd's own

    def __init__(self, spec: RoomSpec, account: Account, state: Path, *, ledger: Ledger | None = None,
                 failures: FailureTable | None = None, log: Path | None = None,
                 meters: Callable[[str, dict[str, Any]], None] | None = None, evidence: Any = None,
                 told: Callable[[str, str], None] | None = None, stopping: threading.Event | None = None, groups: Groups | None = None):
        self.spec, self.account, self.state, self.groups = spec, account, state, groups
        self.stopping = stopping               # set while yerkd itself stops (the daemon's): a process that ends then is cut, never failed
        self.told = told                       # (room, line): a line for the machine room by the jobs' alert route (Yerkd.alerted)
        self.projects = account.config_dir / "projects" / project_dir(spec.cwd.resolve())   # its own sessions
        self.evidence = evidence               # the room's evidence ledger: every tool call and what it read
        self.ledger, self.failures, self.log_path, self.meters = ledger, failures, log, meters
        self.sessions = SessionTable(state / "sessions.json")
        self.events: queue.Queue[tuple[float, dict[str, Any] | None]] = queue.Queue()
        self.answers: queue.Queue[dict[str, Any] | None] = queue.Queue()   # control responses (size), never a turn's
        self.sides = {}
        self.proc: subprocess.Popen[bytes] | None = None
        self.no_launch = False                 # its end was asked, or its start failed: what is not launched yet never is (never_launch)
        self._launching = threading.Lock()     # held from start's last look at that to `proc`: an end is asked before it or after it
        self.session_id = ""
        self.resume_arg: str | None = None
        self.fork_of: str | None = None        # a copy's (start(fork=True)): the session it was copied from, until adopt()
        self.took_files = False                # its session took the current start files (kept_start): fresh, or its kept text gone
        self.lock: SessionLock | None = None
        self.room_dir = state / "rooms" / spec.room
        self.settings_path = self.room_dir / "settings.json"   # what it is launched with; a copy's is a file of its own (_open)
        self.stderr_path = self.room_dir / "stderr.log"
        self.stderr_from = 0                   # stderr.log's size when this process started: its own lines come after
        self.stderr_seen = 0                   # where the last turn's row read its restore lines to (restores)
        self._log: IO[str] | None = None
        self._log_lock = threading.Lock()
        self._stdin_lock = threading.Lock()
        self._ask_lock = threading.Lock()      # one control request at a time (control)
        self.read_paths: set[str] = set()      # every file the process asked to Read (the Stop check reads it)
        self.fast_state = self.fast_said = ""  # fast_mode_state from its newest result; what its own /fast on was answered
        self.fast_lost = False                 # its own /fast on ended with no result: a late one would answer the next line
        self.keep_alive = 0                    # the keep_alive lines _read dropped, this process's whole run
        self.spent: float | None = 0.0         # the session's running dollars at this process's newest result (spend)
        self.named: set[str] = set()           # the add-ons this process start named as lost (lost), each once

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def argv(self) -> list[str]:
        s = self.spec
        a = [claude_bin(), *STREAM_FLAGS, "--model", s.model, "--setting-sources", "", "--strict-mcp-config", "--tools", ",".join(s.tools)]
        a += ["--resume", self.resume_arg] if self.resume_arg else ["--session-id", self.session_id]
        if self.fork_of:                          # a copy under its own id (2.1.316 takes --session-id with --fork-session only)
            a += ["--fork-session", "--session-id", self.session_id]
        if s.mcp_config:
            a += ["--mcp-config", str(s.mcp_config)]
        for d in [*s.add_dirs, self.projects]:    # its own sessions' folder only, where a tool output too big to return
            a += ["--add-dir", str(d)]           # is saved (<session>/tool-results/), so it can Read it back
        if s.allow:
            a += ["--allowedTools", ",".join(s.allow)]
        if self.launch_settings():
            a += ["--settings", str(self.settings_path)]
        if s.context_file:
            a += ["--append-system-prompt-file", str(s.context_file)]
        return a + s.extra_args

    def start(self, *, fresh: bool = False, resume: str | None = None, fork: bool = False, audience: str = "") -> str:
        """Start the room's process: resume `resume` (a session id or a transcript path, made for `audience`), else
        the room's bound session, else a newly minted one (always when `fresh`). `fork`: a copy of the room's bound
        session under a new id (--fork-session), for a compaction off to the side (Room._precompact); it is never bound
        in the session table, so the room's row and its hooks' token stay the live process's until adopt(). The one place a
        session is chosen: one made for another audience than the spec's (answers) is never resumed (a new one is minted,
        as with no row) nor copied, and a `resume` of one is refused. Its end asked before it launched (never_launch): it raises,
        no settings written and nothing launched, and what it took is freed by close, as after any start that fails; one that
        failed launches nothing later either."""
        try:
            return self._open(fresh, resume, fork, audience)
        except BaseException:
            self.never_launch()
            raise

    def _open(self, fresh: bool, resume: str | None, fork: bool, audience: str) -> str:
        row = None if fresh else self.sessions.get(self.spec.room)
        if resume and not answers(audience, self.spec.audience):
            raise RuntimeError(f"room {self.spec.room}: the session to resume was made for another audience: never resumed here")
        if row and not resume and not answers(made_for(row), self.spec.audience):
            if fork:
                raise RuntimeError(f"room {self.spec.room}: its bound session was made for another audience: no copy of it is made")
            log.info("room %s: who it answers changed: a new session", self.spec.room)
            row = None
        made = self.session_id                    # a copy's, given as the room made it (Room._fork_off): never the live one's meanwhile
        if resume:
            self.resume_arg, sid = resume, Path(resume).stem if resume.endswith(".jsonl") else resume
        elif row:
            sid = str(row["session_id"])
            # Claude Code searches only its own account's projects folder for an id, and a session resumed by path goes
            # on writing where its transcript was: a transcript outside this account's folder (a hop, a room put on another
            # account, and every start after) resumes by its absolute path (restart test R1); one inside it, by id.
            path = str(row.get("transcript") or "")
            self.resume_arg = path if path and Path(path).parent != self.projects and os.path.isfile(path) else sid
        else:
            self.resume_arg, sid = None, str(uuid.uuid4())
        began = sid if self.resume_arg else ""          # a session resumed or copied: the one whose start it keeps
        if fork:
            if not self.resume_arg:
                raise RuntimeError(f"room {self.spec.room}: no bound session to copy")
            self.fork_of, sid = self.resume_arg, made or str(uuid.uuid4())
            self.settings_path = self.room_dir / f"settings-{sid}.json"   # a copy dropped as it launches never writes its
            # older wall over what the room's next process is launched with
        self.session_id = sid
        # a resumed session's totals come back with it, so its first turn is measured from its newest row's; a copy's, unknown
        self.spent = 0.0 if not self.resume_arg else None if fork or not self.ledger else self.ledger.last_spent(self.session_id)
        (self.state / "locks").mkdir(parents=True, exist_ok=True)
        self.room_dir.mkdir(parents=True, exist_ok=True)
        if self.spec.context_file and self.spec.context_file.is_file():
            self.took_files = kept_start(self.room_dir, self.spec.context_file, self.session_id, began, self.spec.sizes)
        with contextlib.suppress(OSError):        # an --add-dir missing at start is dropped; 0700 as Claude Code's own
            self.projects.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = SessionLock(self.state / "locks" / f"{self.session_id}.lock").acquire()
        if not fork:
            self.sessions.bind(self.spec.room, self.session_id, self.account.name, self.spec.token, audience=self.spec.audience)
        settings = self.launch_settings()
        with self._launching:
            if self.no_launch:
                raise RuntimeError(f"room {self.spec.room}: its end was asked before it was launched, so it is not")
            if settings:
                write_private(self.settings_path, json.dumps(settings, indent=1))
            if self.log_path:
                try:
                    self._log = open(self.log_path, "a")
                except OSError as e:              # the stream log is a record of the turn, never the turn (disk-full drill c)
                    log.warning("room %s: no stream log this process: %s", self.spec.room, e)
                self._note({"argv": self.argv(), "account": self.account.name, "session_id": self.session_id})
            err = open(self.stderr_path, "ab")
            self.stderr_from = self.stderr_seen = err.seek(0, os.SEEK_END)   # the file keeps every process's lines; a turn reads its own
            argv, env = self.argv(), {**account_env(self.account), **self.spec.env, "CLAUDE_CODE_MCP_ALLOWLIST_ENV": "1"}   # a stdio server: a baseline env, not ours
            if self.groups and (group := self.groups.enter(self.spec.room, self)):     # in its room's memory group before it starts
                argv, env = into(group, argv, env)                                     # anything: what it starts is born there too
            self.proc = subprocess.Popen(argv, cwd=self.spec.cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)
        err.close()
        threading.Thread(target=self._read, name=f"read-{self.spec.room}", daemon=True).start()
        if fast_reaches(self.spec):
            try:
                self._fast_on()
            except Exception as e:             # fast mode is never worth a turn: as no result (Room._start runs one as on main)
                log.warning("room %s: /fast on failed: %s", self.spec.room, e)
                self.fast_lost = True
        return self.session_id

    def launch_settings(self) -> dict[str, Any]:
        """The --settings file: the spec's settings, with "fastMode" where fast_reaches says and nowhere else."""
        out = {k: v for k, v in self.spec.settings.items() if k != "fastMode"}
        return {**out, "fastMode": True} if fast_reaches(self.spec) else out

    def _fast_on(self) -> None:
        """`/fast on` before the first line of a new process fast_reaches opens (on Fable 5.2 the launch setting does nothing
        until /fast runs; in -p it holds for that session only): read to the end of its result, its replay ahead of it, and
        never recorded, so no reply, ledger row, card or pairing of a result with its message sees it. A refusal leaves
        the session at standard speed; `fast_said` keeps Claude Code's words for the room's line."""
        t = self.read_turn(self.send(FAST_ON), FAST_WAIT, record=False)
        self.fast_said, self.fast_lost = t.text, t.result is None

    def _note(self, obj: dict[str, Any]) -> None:
        """One line in the stream log. A write that fails (the disk full, the file past a size limit) ends the log
        for this process and is said once; the turn goes on, since a reader thread that died here would leave the
        turn waiting out its whole silence timeout (disk-full drill c)."""
        if self._log:
            with self._log_lock:
                if self._log is None:             # closed under a shutdown while this line waited for the lock
                    return
                try:
                    self._log.write(json.dumps({"t": round(time.time(), 3), **obj}) + "\n")
                    self._log.flush()
                except (OSError, ValueError) as e:
                    log.warning("room %s: the stream log cannot be written, the rest of this process goes unlogged: %s", self.spec.room, e)
                    with contextlib.suppress(OSError):
                        self._log.close()
                    self._log = None

    def _read(self) -> None:
        assert self.proc and self.proc.stdout
        for raw in self.proc.stdout:
            t = time.time()
            try:
                ev = json.loads(raw)
            except ValueError:
                ev = {"type": "_raw", "text": raw.decode(errors="replace")[:2000]}
            if isinstance(ev, dict) and ev.get("type") == KEEP_ALIVE:   # counted, then gone: no log line, no observer, no event,
                self.keep_alive += 1          # so a hung turn still ends on its silence (read_turn gives its turn the count)
                continue
            self._note({"e": ev})
            if ev.get("type") == "control_response":
                if not self._to_side(ev):
                    self.answers.put(ev)
                continue
            if ev.get("type") == "assistant":
                for c in (ev.get("message") or {}).get("content") or []:
                    if c.get("type") == "tool_use" and c.get("name") in ("Read", "mcp__yerk__transcribe", "mcp__yerk__watch"):
                        p = str((c.get("input") or {}).get("file_path") or (c.get("input") or {}).get("path") or "")   # opened, heard, watched
                        if c.get("name") == "mcp__yerk__watch" or not is_video(p) and (c.get("name") != "Read" or not is_audio(p)):
                            self.read_paths.add(p)          # a recording is heard only by transcribing it, a video seen only by watching it
            if self.evidence is not None:
                with contextlib.suppress(Exception):   # the ledger never stops the stream
                    self.evidence.observe(ev)
            self.events.put((t, ev))
        with self._sides_lock:                    # every side question out is told its process ended, and none asks it again
            out, self.sides = self.sides or {}, None
        for box in out.values():
            box.put(None)
        self.answers.put(None)
        self.events.put((time.time(), None))
        if self.groups:                           # its room's memory group goes with it, closed or not (its stream ends just before it)
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.proc.wait(EXIT_WAIT)
            self.groups.leave(self.spec.room, self)

    def _to_side(self, ev: dict[str, Any]) -> bool:
        """Whether this control_response is a side question's (its request id SIDE): handed to its asker's own box (side), and one
        whose asker gave up dropped, so control's queue never sees either."""
        rid = r.get("request_id") if isinstance(r := ev.get("response"), dict) else None
        if not isinstance(rid, str) or not rid.startswith(SIDE):
            return False
        with self._sides_lock:
            if (box := (self.sides or {}).get(rid)) is not None:
                box.put(r)
        return True

    def send(self, text: str) -> float:
        """Write one user message on stdin; returns the time it was written. A process already gone
        (`--resume` of a session that is gone exits at once, before its first message under load) takes
        nothing: the turn reads its exit and stderr like any other, never a crashed turn."""
        assert self.proc and self.proc.stdin
        text = hidden.out(text)                  # the last door: no character a screen does not show reaches the process
        line = json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n"
        with self._stdin_lock:
            t = time.time()
            try:
                self.proc.stdin.write(line.encode())
                self.proc.stdin.flush()
            except BrokenPipeError:
                self._note({"unsent": text})
                return t
        self._note({"sent": text})
        return t

    def next_event(self, timeout: float) -> tuple[float, dict[str, Any] | None] | None:
        try:
            return self.events.get(timeout=max(timeout, 0.0))
        except queue.Empty:
            return None

    def read_turn(self, started: float, timeout: float = 600.0, record: bool = True,
                  on_event: Callable[[Turn, dict[str, Any]], None] | None = None) -> Turn:
        """Consume events until the turn's result, `timeout` seconds of silence, the 8-hour ceiling, or the process exiting.
        `on_event` sees every event after the turn has observed it (the progress card's feed). An exited turn keeps how its
        process ended (exit_said); one whose process ended while yerkd itself stops (`stopping`) is cut, never classed."""
        turn, kept = Turn(started=started), self.keep_alive
        deadline, ceiling = time.monotonic() + timeout, time.monotonic() + 8 * 3600     # silence ends a turn, never its length
        while turn.ended is None:
            if (item := self.next_event(min(deadline, ceiling) - time.monotonic())) is None:
                turn.outcome = "timeout"
                break
            (t, ev), deadline = item, time.monotonic() + timeout     # every event restarts the silence window
            if ev is None:
                turn.outcome, turn.exit_note = "exited", self.exit_said()
                if self.stopping is not None and self.stopping.is_set():     # yerkd's own stop ended it: no failure, and its
                    turn.outcome, turn.exit_note = "cut", f"{CUT_BY_STOP}; {turn.exit_note}"   # message runs again at the next start
                break
            turn.observe(t, ev)
            if self.meters and ev.get("type") == "rate_limit_event" and turn.windows:
                self.meters(self.account.name, turn.windows)
            if on_event:
                on_event(turn, ev)
        if turn.ended is None:
            turn.ended = time.time()
        turn.keep_alive = self.keep_alive - kept
        turn.usd = self.spend(turn)
        if turn.result and turn.result.get("fast_mode_state") in ("on", "cooldown", "off"):   # what Claude Code reports
            self.fast_state = str(turn.result["fast_mode_state"])
        if turn.outcome == "ok" and not turn.text.strip():
            turn.outcome = "empty"      # an empty reply is a failure to retry fresh, never a silence
        if turn.outcome not in ("ok", "empty", "cut") and self.failures:
            text = " ".join([turn.text, *turn.errors, self.stderr_tail()])
            turn.failure = self.failures.classify(turn.error_type, text, turn.flags)
        elif turn.outcome == "ok" and turn.fallback_model and self.failures:
            turn.failure = self.failures.event("model_refusal_fallback")   # the answer stands, marked
        if record:
            self.record(turn)
        return turn

    def ask(self, text: str, timeout: float = 600.0) -> Turn:
        return self.read_turn(self.send(text), timeout)

    def spend(self, turn: Turn) -> float | None:
        """The turn's own dollars at API list prices: its result's total_cost_usd, in stream-json input the running total of the process plus what a
        resume restored (Claude Code's cost tracking page, 2026-12-10: subagents and side calls in it, an estimate from its own price table), less the
        one before it. None where that is not known (a copy's first, a resume with no row of its session saying one, a total that is no finite number from
        0, a crash's result) or the total fell, the rest of the process measured from it. A crash's total is no row's running total (a crashed process
        saves none, and its figures may be zeroed): a resume goes on from the row before."""
        if (total := total_of((turn.result or {}).get("total_cost_usd"))) is None:
            return None                                                  # no total: a bool, a negative, NaN or infinite one
        was, self.spent = self.spent, total
        if (turn.result or {}).get("subtype") == CRASHED:                # a crash's figures may be zeroed: no known use, no row's total
            turn.spent = None
            return None
        fell = was is not None and self.spent < was                      # a crash's zeroed total, a resume that restored less
        turn.spent = None if fell and not (self.spent and turn.outcome == "ok") else self.spent   # a smaller restore's is a running total
        return None if was is None or fell else round(self.spent - was, 6)

    def control(self, kind: str, request: dict[str, Any], wait: float) -> tuple[dict[str, Any] | None, str]:
        """One control request and Claude Code's answer to it (its control_response's `response`), else None and why not:
        no answer in `wait` seconds, the process gone, not asked. One ask at a time, so an ask never takes another's answer,
        and a late answer to an earlier one is skipped by its request id. _read keeps answers off the turn's events, so an
        ask never takes or moves a turn's event, and a process that ends leaves its end marker there for the next turn."""
        rid = f"{kind}-{uuid.uuid4().hex[:12]}"
        with self._ask_lock:
            try:
                assert self.proc and self.proc.stdin
                with self._stdin_lock:
                    self.proc.stdin.write((json.dumps({"type": "control_request", "request_id": rid, "request": request}) + "\n").encode())
                    self.proc.stdin.flush()
                end = time.monotonic() + wait
                while (ev := self.answers.get(timeout=max(end - time.monotonic(), 0.0))) is not None:
                    if (r := ev.get("response") or {}).get("request_id") == rid:
                        return r, ""
                return None, "the process ended"
            except queue.Empty:
                return None, f"no answer in {wait:.0f} s"
            except Exception as e:                # a closed stdin, a process gone: never the caller's
                return None, f"not asked: {e}"

    def side(self, question: str, history: list[dict[str, str]] | None = None, wait: float | None = None) -> Side:
        """One side question asked of the session as it stands, a turn running or not, by Claude Code's side_question control
        request: answered from the conversation with no tools, in no line of the transcript, and the next turn never knows of it
        (2.1.354, probed 2026-12-22 on Yerk AI's own flags). `history`: earlier side questions with their answers, which it
        else knows nothing of. It can be out for minutes, so it holds no lock while it waits (_ask_lock, which control holds
        for its whole wait, least of all): _read hands its answer over by its request id (_to_side), and the process's end wakes
        it. A success marked `synthetic` is Claude Code's own line ("(API error: ...)", "(Side questions can't run tools. ...)"),
        never the model's answer. Nothing is asked twice. No answer: why, a key of words.SIDE_WHYS."""
        def none(why: str, said: str = "") -> Side:
            log.info("room %s: no answer to a side question (%s%s)", self.spec.room, why, f": {said[:200]}" if said else "")
            return Side(why=why, said=said, session=self.session_id, audience=self.spec.audience)
        rid, wait, box = f"{SIDE}{uuid.uuid4().hex[:12]}", SIDE_WAIT if wait is None else wait, queue.Queue[dict[str, Any] | None]()
        request = {"subtype": "side_question", "question": hidden.out(question), **({"history": hidden.deep(history)} if history else {})}
        with self._sides_lock:
            if self.sides is None:
                return none("ended")
            self.sides[rid] = box
        try:
            assert self.proc and self.proc.stdin
            with self._stdin_lock:
                self.proc.stdin.write((json.dumps({"type": "control_request", "request_id": rid, "request": request}) + "\n").encode())
                self.proc.stdin.flush()
            self._note({"side": request, "id": rid})
            r = box.get(timeout=wait)
        except queue.Empty:
            return none("silent")
        except Exception as e:                    # a closed stdin, a process gone: never the caller's
            return none("ended" if self.over() else "unasked", str(e))
        finally:
            with self._sides_lock:
                (self.sides or {}).pop(rid, None)
        if r is None:
            return none("ended")
        got = r.get("response") if isinstance(r.get("response"), dict) else {}
        said = str((got or {}).get("response") or "").strip()
        if r.get("subtype") != "success" or (got or {}).get("synthetic") or not said:
            return none("refused", str(r.get("error") or said or "an empty answer"))
        return Side(answer=said, session=self.session_id, audience=self.spec.audience)

    def size(self) -> int | None:
        """The session's tokens as its next call would send them, by Claude Code's get_context_usage control request (no
        model call; a compact_boundary's post_tokens counts only the messages kept), else None and one line in the log: an
        error answer, none in SIZE_WAIT, the process gone (control)."""
        r, why = self.control("size", {"subtype": "get_context_usage"}, SIZE_WAIT)
        if r is not None:
            if r.get("subtype") == "success" and type(n := (r.get("response") or {}).get("totalTokens")) is int and n > 0:
                return n
            why = f"answered {str(r.get('error') or r.get('subtype'))[:200]}"
        log.info("room %s: Claude Code did not say the session's size (%s)", self.spec.room, why)
        return None

    def reconnect(self, server: str) -> str:
        """The room's add-on `server`, by its --mcp-config name, started again in this process by Claude Code's mcp_reconnect
        control request, mid-turn too, so it reads a file it reads at its start alone (a person's room's browser.env) as the
        file is now: 2.1.321 answers once the add-on is back, and the turn's next call to it reaches the new start (probed on
        a stand-in add-on). "" when Claude Code says it is back, else why not in Yerk's own words, a line a way it fails
        (words.RESTART_WHYS): its error answer, none in RECONNECT_WAIT, the process gone, not asked; the log has its text."""
        r, why = self.control("reconnect", {"subtype": "mcp_reconnect", "serverName": server}, RECONNECT_WAIT)
        if r is not None and r.get("subtype") == "success":
            return ""
        why = str(r.get("error") or r.get("subtype"))[:200] if r is not None else why
        log.info("room %s: Claude Code did not start add-on %s again (%s)", self.spec.room, server, why)
        return words.RESTART_REFUSED if r is not None else words.RESTART_SILENT if why.startswith("no answer") else (
            words.RESTART_ENDED if why == "the process ended" else words.RESTART_UNASKED)

    def record(self, turn: Turn, inbound: list[str] | None = None, **extra: Any) -> int:
        """One ledger row for the turn; `extra` carries the room's hop, recap, out_of and note columns. Whatever the turn's
        outcome, each restore line Claude Code wrote on this process's stderr since the last row (restores) is said: in the
        row's note, after the room's own and how the process ended (an exited or cut turn's), and as one line of its own to the
        machine room (told), none folded into another. An add-on the turn's init said failed or needs-auth is named once a process
        start (lost): the row's note says it ("tools lost at start: <name> <status>"), and in a room with people, whose card never
        says it, the machine room has a line of its own for each; a room that answers the owner alone had it on the turn's card."""
        said, f, row = self.restores(), turn.failure, 0
        lost = self.lost(turn) if self.spec.audience != OWNER_AUDIENCE else []   # an owner room's card named its own (Room._lost)
        flag = TOOLS_LOST + ", ".join(f"{n} {turn.down[n]}" for n in turn.lost) if turn.lost else None
        said_too = [words.TOOLS_LOST_ROOM.format(room=self.spec.room, server=n) for n in lost]
        if self.ledger:
            note = "; ".join(x for x in (extra.pop("note", None), turn.exit_note, flag, *said) if x) or None
            row = self.ledger.record(
                room=self.spec.room, account=self.account.name, config_dir=str(self.account.config_dir),
                session_id=self.session_id, started=turn.started, first_visible=turn.first_visible,
                ended=turn.ended, outcome=turn.outcome, failure=f.cls if f else None,
                action=f.action if f else None, output_chars=len(turn.text), models=",".join(turn.models),
                fallback_model=turn.fallback_model, accepted=len(turn.accepted), model=self.spec.model,
                inbound=",".join(inbound) if inbound else None, source=f.source if f else None, context=turn.context or None,
                keep_alive=turn.keep_alive or None, **used(turn.result), usd=turn.usd, spent=turn.spent, **extra, note=note)
        for line in [*said, *said_too]:
            try:
                if self.told:
                    self.told(self.spec.room, line)
            except Exception:                    # the row stands; the log has the line that did not go
                log.exception("room %s: not said in the machine room: %s", self.spec.room, line)
        return row

    def lost(self, turn: Turn) -> list[str]:
        """The add-ons the turn's init said failed or needs-auth (Turn.down) that this process start has not named yet, named now
        (the turn's `lost`): Claude Code sends its init again at every turn's start, the same statuses each time (read in the
        rooms' stream logs), so each is named once a process start, by the first turn that says it on its card or in its row's
        record; a turn read and never recorded (its /fast on) or never carded names none."""
        new = [n for n in turn.down if n not in self.named]
        self.named.update(new)
        turn.lost += new
        return new

    def exit_said(self) -> str:
        """How the process ended, by its own exit read once its stream ended (EXIT_WAIT at most): "exited: code N", or "exited:
        signal NAME" for a negative code (the signal that ended this direct child), "exited: still running" if it has not ended."""
        if self.proc is None:
            return ""
        try:
            rc = self.proc.wait(EXIT_WAIT)
        except subprocess.TimeoutExpired:
            return "exited: still running"
        if rc >= 0:
            return f"exited: code {rc}"
        try:
            return f"exited: signal {signal.Signals(-rc).name}"
        except ValueError:                     # no signal this system names
            return f"exited: signal {-rc}"

    def restores(self) -> list[str]:
        """Each restore line (RESTORES) in this process's stderr after where the last row read it to, in Yerk's words by the
        account's name: one a line, a turn that failed or not. Claude Code says one at its start, before any turn; a
        process's turn that has no row (its /fast on) leaves it for the next row. The read moves on to the file's end."""
        try:
            with open(self.stderr_path, "rb") as f:
                end, start = f.seek(0, os.SEEK_END), max(self.stderr_seen, self.stderr_from)
                f.seek(start)
                got = f.read(min(max(end - start, 0), STDERR_READ)).decode(errors="replace")
        except OSError:
            return []
        self.stderr_seen = max(end, start)
        return [said.format(name=self.account.name) for line in got.splitlines() for pattern, said in RESTORES if pattern.search(line)]

    def stderr_tail(self, n: int = 2000) -> str:
        """The last `n` bytes of stderr this process wrote: an earlier process's line (a session missing on a resume days
        ago) is never this turn's failure."""
        try:
            with open(self.stderr_path, "rb") as f:
                f.seek(max(f.seek(0, os.SEEK_END) - n, self.stderr_from, 0))
                return f.read().decode(errors="replace")
        except OSError:
            return ""

    def copied(self) -> Path | None:
        """Where Claude Code wrote this copy's transcript: this account's own folder, else beside the transcript it was
        copied from (a session resumed by path, after a hop, writes there). None: not a copy, or nothing written."""
        near = Path(self.fork_of).parent if self.fork_of and self.fork_of.endswith(".jsonl") else None
        return next((p for d in (self.projects, near) if self.fork_of and d and (p := d / f"{self.session_id}.jsonl").is_file()), None)

    def adopt(self) -> None:
        """The room takes this copy as its session (Room._precompact): bound as a start binds, with the live process's
        token (the same spec), so the hooks go on answering, and its transcript's path, so a copy written beside a
        hop's transcript resumes by path; from here it is the room's process like any other."""
        path = self.copied()
        self.sessions.bind(self.spec.room, self.session_id, self.account.name, self.spec.token, transcript=str(path or ""),
                           audience=self.spec.audience)
        self.fork_of, self.resume_arg = None, self.session_id

    def discard(self) -> None:
        """A copy the room did not take: ended, and its transcript (Yerk AI's own copy of the room's) removed. An adopted
        process is never a copy any more, so nothing of the room's is ever removed here."""
        self.end_now()
        self.close()
        if (path := self.copied()) is not None:
            with contextlib.suppress(OSError):
                path.unlink()

    def retire(self) -> None:
        """A copy the room moved from (Room._move): ended as discard ends one, its transcript KEPT, since the summary that seeds
        the room's fresh session names that file; the reaper removes it once the move stops standing (Room.moved_sweep)."""
        self.end_now()
        self.close()

    def never_launch(self) -> None:
        """Its end is asked: a start that has not launched it yet never does (start). One in the middle of its launch is waited for,
        from its settings' write to its process and no further, so from here it is up, or over for good."""
        with self._launching:
            self.no_launch = True

    def over(self) -> bool:
        """Whether no process of it is up, by the operating system's own word, and none can still come up. Waits for nothing."""
        never = self.no_launch                    # read first: once it is set, `proc` has the process there is or stays None
        return self.proc.poll() is not None if self.proc else never

    def end_now(self, grace: float = 5.0) -> None:
        """/stop: TERM the process mid-turn, KILL it if it lingers; its reader then sees the end, and
        close() still frees the session. Not launched yet, it never is (never_launch)."""
        self.never_launch()
        if self.proc is None or self.proc.poll() is not None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(grace)
        except subprocess.TimeoutExpired:
            self.proc.kill()

    def close(self, grace: float = 15.0) -> int | None:
        """End the process (EOF on stdin, then terminate, then kill) and free the session. Not launched yet, it never is (never_launch)."""
        self.never_launch()
        rc = None
        if self.proc:
            if self.proc.stdin:
                with contextlib.suppress(OSError):
                    self.proc.stdin.close()
            try:
                rc = self.proc.wait(grace)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    rc = self.proc.wait(5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    rc = self.proc.wait()
            self._note({"exit": rc})
        if self.groups:                           # one whose start failed too: no process of it holds the group
            self.groups.leave(self.spec.room, self)
        if self.lock:
            self.lock.release()
        if self.settings_path.name != "settings.json":
            with contextlib.suppress(OSError):
                self.settings_path.unlink()
        with self._log_lock:                      # never under a line the reader thread is writing
            if self._log:
                self._log.close()
                self._log = None
        return rc

    def __enter__(self) -> "RoomProcess":
        return self

    def __exit__(self, et: type[BaseException] | None, ev: BaseException | None, tb: TracebackType | None) -> None:
        self.close()
