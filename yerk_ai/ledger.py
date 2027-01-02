"""The ledger, one SQLite database that records each message in and out, each turn, worker and approval, so that after a crash no message is lost
or posted twice. The tables that hold that: inbound (every channel message by its id, before anything runs), outbound (every message Yerk AI
posted), deliveries (every outbound part by its idempotency key, written before the post), cards (open until their turn or worker ends).

Inbound states: `received` (nothing ran: run it plainly after a crash), `running` (sent to Claude Code: after a crash run it once more, marked as a
redelivery), `answered`, `failed`, `abandoned` (redelivered once already), `ignored`, `stopped` (the owner's /stop: never run again), `aside` (the
owner's /btw, never a turn's: nothing a restart takes up).

The schema is versioned (PRAGMA user_version) and moves by the ordered MIGRATIONS list, each step run once, inside one transaction. Lists of message
ids live as rows in `message_links`, beside the comma text the older readers still split."""
from __future__ import annotations

import contextlib
import logging
import math
import re
import sqlite3
import threading
import time
from itertools import islice, takewhile
from pathlib import Path
from types import EllipsisType
from typing import Any, Callable, Collection, Iterator

from . import words
from .jobrun import QUIET

log = logging.getLogger("yerk.ledger")

COLUMNS = ("room", "account", "config_dir", "session_id", "started", "first_visible", "ended",
           "outcome", "failure", "action", "output_chars", "models", "fallback_model", "accepted", "inbound",
           "source", "hop", "recap", "turn_key", "model", "out_of", "context", "note", "keep_alive",
           "tokens_in", "tokens_written", "tokens_cached", "tokens_out", "usd", "spent")
ADDED = {"turns": {"inbound": "TEXT", "source": "TEXT", "hop": "TEXT", "recap": "INTEGER",   # newer than run 1
                   "turn_key": "TEXT", "model": "TEXT", "out_of": "TEXT",   # the model asked for; the pinned one every account was out of
                   "context": "INTEGER",                    # the session's tokens at the turn's last call (the idle compaction's)
                   "note": "TEXT",                          # a copy's take or drop, said (Room._precompact); COMPACTED_IN_TURN
                   "keep_alive": "INTEGER",                 # the keep_alive lines Claude Code sent while the turn was read (NULL: none)
                   # the turn's own use of its account, its result's (engine.used): input and cache writes, of those the writes
                   # alone (dearer than input; NULL on a row from before the column), cache reads, output; its dollars at API list prices (Claude Code's estimate, NULL: not known) and the session's running total
                   "tokens_in": "INTEGER", "tokens_written": "INTEGER", "tokens_cached": "INTEGER", "tokens_out": "INTEGER", "usd": "REAL", "spent": "REAL"},
         "outbound": {"body": "TEXT"},                      # a card's text, each post and edit
         "workers": {"job": "TEXT"},                        # the scheduled job a worker runs for (jobs.py)
         "evidence": {"tool_use_id": "TEXT"},               # joins a call to its time (tool_times)
         "approvals": {"call": "TEXT", "cwd": "TEXT"},      # the held call an approval releases, exactly
         "inbound": {"created": "REAL"},                   # the message's own time on its channel (ordering)
         # who the session whose words a part holds was made for (config.audience; room.OWN: no session's words), compared
         # again before a redelivery after a restart; NULL, a row from before the column, read as the owner's alone
         "deliveries": {"audience": "TEXT"}}
PROBLEM_KEY = re.compile(r"problem-(\d+)-(\w+)(?::\d+)?")     # problem_key's, and a part's of it
COMPACTED_IN_TURN = "compacted in the turn"   # the note on an ordinary turn's row inside which Claude Code compacted the session

SCHEMA = """CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY,
  room TEXT, account TEXT, config_dir TEXT, session_id TEXT,
  started REAL, first_visible REAL, ended REAL,
  outcome TEXT, failure TEXT, action TEXT,
  output_chars INTEGER, models TEXT, fallback_model TEXT, accepted INTEGER, inbound TEXT,
  source TEXT, hop TEXT, recap INTEGER, turn_key TEXT, model TEXT, out_of TEXT, context INTEGER);
CREATE TABLE IF NOT EXISTS inbound (
  message_id TEXT PRIMARY KEY, room TEXT, channel TEXT, sender TEXT,
  received REAL, chars INTEGER, state TEXT, attempts INTEGER DEFAULT 0,
  folded INTEGER DEFAULT 0, accepted REAL, answered REAL, turn_id INTEGER, reply_ids TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS outbound (
  id INTEGER PRIMARY KEY, room TEXT, channel TEXT, kind TEXT, message_id TEXT,
  chars INTEGER, file TEXT, inbound TEXT, sent REAL, error TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS deliveries (
  key TEXT PRIMARY KEY, room TEXT, kind TEXT, body TEXT, file TEXT, size INTEGER, type TEXT, inbound TEXT,
  state TEXT, message_id TEXT, attempts INTEGER DEFAULT 0, created REAL, sent REAL, error TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS attachments (
  id INTEGER PRIMARY KEY, message_id TEXT, room TEXT, name TEXT, size INTEGER, type TEXT, path TEXT,
  state TEXT, error TEXT, at REAL);
CREATE TABLE IF NOT EXISTS cards (
  message_id TEXT PRIMARY KEY, room TEXT, kind TEXT, opened REAL, closed REAL, how TEXT);
CREATE TABLE IF NOT EXISTS holds (
  id INTEGER PRIMARY KEY, room TEXT, wait_for TEXT, reason TEXT, at REAL);
CREATE TABLE IF NOT EXISTS workers (
  id TEXT PRIMARY KEY, room TEXT, account TEXT, unit TEXT, model TEXT, session_id TEXT, brief TEXT,
  staging TEXT, report TEXT, tasks TEXT, cap REAL, card TEXT, started REAL, finished REAL, exit TEXT,
  exit_detail TEXT, result TEXT, stop_requested REAL, relay TEXT, relay_note TEXT, relay_chars INTEGER, job TEXT);
CREATE TABLE IF NOT EXISTS job_runs (
  id INTEGER PRIMARY KEY, job TEXT, kind TEXT, room TEXT, unit TEXT, planned REAL, fired REAL, ended REAL,
  exit TEXT, result TEXT, delivery TEXT, message_ids TEXT, worker TEXT, chars INTEGER, folder TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS health (
  id INTEGER PRIMARY KEY, at REAL, account TEXT, config_dir TEXT, ok INTEGER, failure TEXT, source TEXT,
  login TEXT, identity TEXT, identity_ok INTEGER, model TEXT, ms INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS evidence (
  id INTEGER PRIMARY KEY, t REAL, room TEXT, session_id TEXT, turn TEXT, tool TEXT, target TEXT, chars INTEGER);
CREATE TABLE IF NOT EXISTS shadow (
  id INTEGER PRIMARY KEY, t REAL, room TEXT, session_id TEXT, turn TEXT, rule TEXT, detail TEXT,
  reply_chars INTEGER);
CREATE TABLE IF NOT EXISTS gates (
  id INTEGER PRIMARY KEY, t REAL, room TEXT, session_id TEXT, turn TEXT, gate TEXT, decision TEXT, tool TEXT,
  rule TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY, room TEXT, rule TEXT, what TEXT, held REAL, approved REAL, approved_by TEXT,
  released REAL, gate_id INTEGER, call TEXT, cwd TEXT);
CREATE TABLE IF NOT EXISTS hook_calls (
  id INTEGER PRIMARY KEY, t REAL, room TEXT, session_id TEXT, turn TEXT, event TEXT, ms REAL, outcome TEXT);
CREATE TABLE IF NOT EXISTS tool_times (
  tool_use_id TEXT PRIMARY KEY, t REAL, room TEXT, session_id TEXT, turn TEXT, tool TEXT, ms INTEGER,
  failed INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS tamper (
  id INTEGER PRIMARY KEY, t REAL, who TEXT, room TEXT, session_id TEXT, source TEXT, file TEXT, sha_before TEXT,
  sha_after TEXT, diff_sha TEXT, diff_lines INTEGER);
CREATE TABLE IF NOT EXISTS stalls (
  id INTEGER PRIMARY KEY, began REAL, seconds REAL, doing TEXT, dump TEXT);
CREATE TABLE IF NOT EXISTS deploys (
  id INTEGER PRIMARY KEY, at REAL, kind TEXT, unit TEXT, before TEXT, after TEXT, outcome TEXT, cut INTEGER,
  proof TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS spend (
  id INTEGER PRIMARY KEY, t REAL, room TEXT, tool TEXT, engine TEXT, usd REAL, note TEXT);
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY, t REAL, room TEXT, session_id TEXT, turn TEXT, whom TEXT, call TEXT, reads TEXT, no_reads INTEGER,
  fixed REAL, source TEXT, correction TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS texting (
  id INTEGER PRIMARY KEY, t REAL, person TEXT, handle TEXT, inbound TEXT, decision TEXT, parts TEXT, react TEXT,
  reply_to TEXT, statements TEXT, verdict TEXT, delay REAL, fire_at REAL, state TEXT, reason TEXT,
  approval_id INTEGER, card TEXT, handed REAL, claimed TEXT, account TEXT, seconds REAL, tokens INTEGER, mode TEXT);
CREATE TABLE IF NOT EXISTS message_links (
  tbl TEXT, row_key TEXT, col TEXT, message_id TEXT, pos INTEGER,
  PRIMARY KEY (tbl, row_key, col, message_id));
CREATE TABLE IF NOT EXISTS naming_cards (
  card TEXT PRIMARY KEY, key TEXT, first TEXT, conv TEXT, name TEXT, asked REAL, ended REAL, how TEXT);
CREATE TABLE IF NOT EXISTS problems (
  id INTEGER PRIMARY KEY, at REAL, worker TEXT, room TEXT, kind TEXT, what TEXT, line INTEGER, first INTEGER, post TEXT)"""
# the comma-joined id columns and the key column of their table: every write of one also writes its rows
LINKED = {("turns", "inbound"): "id", ("inbound", "reply_ids"): "message_id", ("outbound", "inbound"): "id",
          ("deliveries", "inbound"): "key", ("job_runs", "message_ids"): "id", ("texting", "inbound"): "id"}
# the few runs a question is about (not a check's silence, told to a room, or still going) among the thousands of quiet ones, each by its job: with
# none of these a question no row answers read every run the job ever had, a page of the disk each, with the ledger's lock held (17 s on the
# event loop, 2026-12-25). A query is served only by naming the same condition word for word
LOUD = f"delivery != '{QUIET}'"
RUN_INDEXES = {"job_runs_loud": f"(job, delivery) WHERE {LOUD}", "job_runs_told": "(job, told) WHERE told IS NOT NULL",
               "job_runs_going": "(job) WHERE ended IS NULL", "job_runs_unsaid": "(job) WHERE ended IS NOT NULL AND delivery IS NULL"}
# a need answered with what is here and not filed (Yerkd.tool_need), and how long the room's second call about it is filed (handed)
MET, HANDED = "gate = 'need' AND decision = 'met, not filed'", 24 * 3600.0
# every index a daemon's start makes (index_runs), by its table with the last column it reads there. The other four are for a room's newest reply (last_reply:
# each message of the owner's asks), what a room last said (last_outbound: a card's edits, nearly every row of the table, are no entry of it), one turn's
# gates (did, cut_of) and what a room was last handed for a need (handed): each read a whole table off the disk on the event loop, up to 10 s
START_INDEXES = {"job_runs": ("delivery", RUN_INDEXES), "outbound": ("kind", {"outbound_said": "(room) WHERE kind NOT IN ('progress', 'progress-edit')"}),
                 "deliveries": ("sent", {"deliveries_replied": "(room, sent) WHERE kind = 'reply' AND state = 'sent'"}),
                 "gates": ("turn", {"gates_turn": "(turn)", "gates_met": f"(room) WHERE {MET}"})}
INDEXES = """CREATE INDEX IF NOT EXISTS inbound_room_received ON inbound (room, received);
CREATE INDEX IF NOT EXISTS inbound_channel_created ON inbound (channel, created, received);
CREATE INDEX IF NOT EXISTS inbound_state ON inbound (state);
CREATE INDEX IF NOT EXISTS turns_session_outcome ON turns (session_id, outcome);
CREATE INDEX IF NOT EXISTS turns_turn_key ON turns (turn_key);
CREATE INDEX IF NOT EXISTS deliveries_state_key ON deliveries (state, key);
CREATE INDEX IF NOT EXISTS deliveries_room_created ON deliveries (room, created);
CREATE INDEX IF NOT EXISTS approvals_room_held ON approvals (room, held, approved, released);
CREATE INDEX IF NOT EXISTS hook_calls_t_turn ON hook_calls (t, turn);
CREATE INDEX IF NOT EXISTS evidence_turn ON evidence (turn);
CREATE INDEX IF NOT EXISTS workers_finished_started ON workers (finished, started);
CREATE INDEX IF NOT EXISTS job_runs_job_id ON job_runs (job, id);
CREATE INDEX IF NOT EXISTS job_runs_worker ON job_runs (worker);
CREATE INDEX IF NOT EXISTS cards_room_closed ON cards (room, closed);
CREATE INDEX IF NOT EXISTS health_account_id ON health (account, id);
CREATE INDEX IF NOT EXISTS message_links_message ON message_links (message_id, tbl)"""
HEALTH = ("at", "account", "config_dir", "ok", "failure", "source", "login", "identity", "identity_ok", "model", "ms", "note")

WORKERS = ("room", "account", "unit", "model", "session_id", "brief", "staging", "report", "tasks", "cap", "card",
           "started", "finished", "exit", "exit_detail", "result", "stop_requested", "relay", "relay_note",
           "relay_chars", "job", "queued", "waiting", "past", "tokens_in", "tokens_written", "tokens_cached", "tokens_out", "usd", "moved")
JOB_RUNS = ("job", "kind", "room", "unit", "planned", "fired", "ended", "exit", "result", "delivery", "message_ids",
            "worker", "chars", "folder", "note", "told", "made", "deliver", "generation", "cap", "tz", "week_under", "card", "now")
ADDED["job_runs"] = {"told": "REAL"}     # when the run's room was asked its told turn (a note, a watch's finding: its wakes)
ADDED["job_runs"] = {**ADDED["job_runs"], "made": "TEXT", "deliver": "TEXT"}   # who and how the run was made for (jobs.run)
ADDED["job_runs"] = {**ADDED["job_runs"], "generation": "TEXT", "cap": "REAL", "tz": "TEXT"}   # the taking of its job's name, its minutes and clock
ADDED["job_runs"] = {**ADDED["job_runs"], "week_under": "REAL"}   # the line on its account's week it fired under (0 or NULL: none)
ADDED["job_runs"] = {**ADDED["job_runs"], "card": "INTEGER"}   # 1: its told turn, when it ends silent, keeps its card (jobs.card_of)
ADDED["job_runs"] = {**ADDED["job_runs"], "now": "INTEGER"}   # 1: a note that joins the turn running in its room (jobs.now_of)
MADE_WITH = ("room", "made", "deliver", "generation", "cap", "tz", "week_under", "card", "now")  # a run's own record: written at its making, never again
TEXTING = ("person", "handle", "inbound", "decision", "parts", "react", "reply_to", "statements", "verdict", "delay",
           "fire_at", "state", "reason", "approval_id", "card", "handed", "claimed", "account", "seconds", "tokens", "mode",
           "shown", "why", "shown_at")
ADDED["workers"] = {**ADDED["workers"], "queued": "REAL", "waiting": "INTEGER"}   # in line for its account
ADDED["workers"] = {**ADDED["workers"], "tokens_in": "INTEGER", "tokens_written": "INTEGER", "tokens_cached": "INTEGER", "tokens_out": "INTEGER",
                    "usd": "REAL"}   # the run's use of its account, its last result's (workers.run_use)
ADDED["workers"] = {**ADDED["workers"], "past": "TEXT"}   # past the machine's hold: "ask" given `now`, "now" started so, "most" held past hold_most
ADDED["workers"] = {**ADDED["workers"], "moved": "TEXT"}   # its account was full: where it started instead and why, its card's line (Workers.move)
ADDED["texting"] = {"shown": "TEXT", "why": "TEXT"}   # a held card as last shown (texting/holds.py); the writer's whole reason, never on a card
ADDED["texting"] = {**ADDED["texting"], "shown_at": "REAL"}   # when its card first showed this draft: his said send counts only after it
ADDED["inbound"] = {**ADDED["inbound"], "digest": "TEXT"}   # a text's words, hashed: the sender's recheck (texting/)
# who the room answered when the message was ledgered (config.audience, the adapter's take), compared with who it answers at a
# restart before the message runs again (discord.py _reopen); NULL a harness row's, or a row from before the column
ADDED["inbound"] = {**ADDED["inbound"], "audience": "TEXT"}
# the message whose word or go-ahead approved the hold (Yerkd's UserPromptSubmit): one message approves once, across a restart too
ADDED["approvals"] = {**ADDED["approvals"], "word_id": "TEXT"}
# a planned stop's mark on each message of the turn it cut (cut): that turn's key, until the message is written into a session
# again, and how many stops its own room asked for cut it (discord.py CUT_MOST)
ADDED["inbound"] = {**ADDED["inbound"], "cut_turn": "TEXT", "cuts": "INTEGER"}
ADDED["gates"] = {"tool_use_id": "TEXT"}     # the call the gate decided on (Yerkd.pre_tool); NULL on a row that is of none, or older
# the call an approval let through, by its tool_use id, and when that call came back (Yerkd._hook): with a `use` and no `ended`
# it may have run, whatever stopped it
ADDED["approvals"] = {**ADDED["approvals"], "use": "TEXT", "ended": "REAL"}
ADDED["deploys"] = {"ran": "TEXT"}     # the unit the deploy itself ran in (deploy.ran_in), so a need knows its own; NULL: not known, or older
INBOUND = ("room", "channel", "sender", "received", "chars", "state", "attempts", "folded", "accepted",
           "answered", "turn_id", "reply_ids", "note", "created", "digest", "audience", "cut_turn", "cuts")
LATE = 10.0   # a message read more than these seconds after it was written was read late (approve): its own time counts, not the read's
OPEN = ("received", "running")
ASIDE, SIDE_CHANNEL = "aside", "btw"   # a side question's state, from its first write, and its channel: never a Discord channel's
# id, since the newest row of one is where the channel is read on from after a gap (last_inbound), and its id is the command's
# what takes up, at a start, the row a stop or a crash left open, by its channel: a Discord channel's is its id, a texting row's `imessage:` and the person.
# An open row holds its room busy, so one of a channel that is not here (a newer release's, after a rollback), that nothing takes up ("") or that its room has
# left (a Discord one) is closed then, and said (inbound_untaken, Yerkd.untaken). Every channel the code writes stands here: tests/test_open_rows.py
TAKERS = {"discord": "DiscordChannel.recover", "page": "DiscordChannel.recover", "imessage": "Intake.recover", "worker": "Workers.reattach",
          "go-on": "Workers.go_on_left", "note": "Jobs.reattach", "watch": "Jobs.reattach", "repair": "Jobs.left_asks", "ask": "Yerkd.rehand",
          SIDE_CHANNEL: "Ledger.asides_lost", "transcripts": ""}
TAKEN_BACK = "taken back"      # a delivery's note: posted, then deleted by `unsend` (Ledger.taken_back)


def ids_of(text: Any) -> list[str]:
    """The ids in a comma-joined column, in order, empties dropped."""
    return [x for x in str(text or "").split(",") if x]


def known(cols: dict[str, Any], allowed: tuple[str, ...] | set[str], table: str) -> None:
    """Every column named is one `table` has: the names go into the SQL text, so an unknown one fails loudly."""
    if bad := set(cols) - set(allowed):
        raise ValueError(f"unknown {table} columns: {sorted(bad)}")


# the migrations, in order: (version, what it does). Each runs once, inside one transaction, on a
# ledger whose user_version is below it; the version is written as the step's last statement.
def missing(db: sqlite3.Connection) -> list[str]:
    """What adds each column newer than a table's first shape (ADDED) that this ledger has not. A look alone: it takes no write lock."""
    have = {table: {r[1] for r in db.execute(f"PRAGMA table_info({table})")} for table in ADDED}
    return [f"ALTER TABLE {table} ADD COLUMN {col} {kind}" for table, cols in ADDED.items() for col, kind in cols.items() if col not in have[table]]


def add_columns(db: sqlite3.Connection) -> None:
    """Every such column added (idempotent: the first migration, and run on an open that misses one, so it is there before anything reads it). In a write
    transaction (Ledger.whole), what is missing being looked for in it: two opens that had both seen one missing both added it, and one of them died."""
    for add in missing(db):
        db.execute(add)


MIGRATIONS: list[tuple[int, str, Callable[[sqlite3.Connection], Any]]] = [
    (1, "the run-1 tables and every column added since", add_columns),
    (3, "the indexes the hot queries need", lambda db: [db.execute(x) for x in INDEXES.split(";") if x.strip()]),
]


def problem_key(r: dict[str, Any]) -> str:
    """The key the post of a worker's problem (its ledger row) goes out under, down to its `deliveries` row and the post's nonce,
    so asked again, by a later round or after a restart, it is the same post. The worker's id beside the row's: a row's number
    may come again once rows are gone, a worker's id does not."""
    return f"problem-{r['id']}-{r['worker']}"


class Ledger:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.lock = threading.Lock()
        # WAL with NORMAL sync: a commit no longer waits on a disk sync (10 to 400 ms each on this box
        # under load, paid by every hook call); a crash still leaves the file consistent
        until = time.monotonic() + 5
        while True:                                    # of two that switch a new file to it at one moment one is told `locked` at once, whatever the timeout
            try:
                self.db.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError as e:
                if getattr(e, "sqlite_errorcode", 0) & 255 != sqlite3.SQLITE_BUSY or time.monotonic() > until:
                    raise
                time.sleep(0.01)
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute("PRAGMA secure_delete=ON")     # a row changed or deleted is zeroed where it stood: `yerk room erase` finds no copy
        self.db.execute("PRAGMA busy_timeout=5000")    # the CLI, the units and the daemon all write it
        if (v := self.version()) > MIGRATIONS[-1][0]:   # a downgrade: refused with one line before anything is written
            raise SystemExit(f"the ledger {path} is schema version {v}, newer than this code's {MIGRATIONS[-1][0]}: run the "
                             "version that wrote it, or restore the ledger from a backup; nothing was changed")
        self.db.executescript(SCHEMA)
        if missing(self.db):                           # a column the code gained is there before any read; with none, every hook call's open, no write
            self.whole(add_columns)
        self.migrated = self.migrate()

    def close(self) -> None:
        """The connection closed now, not when the collector gets to it: CPython keeps a connection in a reference
        cycle (its statement cache is bound to it), and a WAL database's -wal and -shm files, made at the umask's mode,
        stay beside it until its last connection closes (the doctor's modes check counted its own, 2026-10-21)."""
        self.db.close()

    @classmethod
    def read_only(cls, path: Path) -> Ledger:
        """The ledger opened ?mode=ro, no schema or migration run: a reader that cannot write (yerk bench latency)."""
        led = cls.__new__(cls)
        led.db, led.lock, led.migrated = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False), threading.Lock(), []
        return led

    def version(self) -> int:
        return int(self.db.execute("PRAGMA user_version").fetchone()[0])

    def migrate(self) -> list[int]:
        """Run every migration above the ledger's version, each in its own transaction; returns the
        versions applied. A ledger from before versions (user_version 0) starts at the first."""
        done = []
        for n, what, step in MIGRATIONS:
            if self.version() >= n:
                continue
            self.whole(lambda db: (step(db), db.execute(f"PRAGMA user_version = {int(n)}")))
            done.append(n)
        return done

    def whole(self, step: Callable[[sqlite3.Connection], Any]) -> None:
        """`step` in one write transaction: all of it or none."""
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                step(self.db)
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def _insert(self, table: str, row: dict[str, Any]) -> int:
        cols = ", ".join(row)
        with self.lock:
            cur = self.db.execute(f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
            rid = int(cur.lastrowid or 0)
            self._link(table, row, rid)
        return rid

    def _link(self, table: str, row: dict[str, Any], rid: int | None = None, key: Any = None) -> None:
        """The rows of every comma-joined id column in `row` (under the lock already)."""
        for (tbl, col), keycol in LINKED.items():
            if tbl != table or col not in row:
                continue
            row_key = key if key is not None else (row.get(keycol) if keycol != "id" else rid)
            self.db.execute("DELETE FROM message_links WHERE tbl = ? AND row_key = ? AND col = ?", (table, str(row_key), col))
            for pos, mid in enumerate(ids_of(row[col])):
                self.db.execute("INSERT OR IGNORE INTO message_links (tbl, row_key, col, message_id, pos) VALUES (?, ?, ?, ?, ?)",
                                (table, str(row_key), col, mid, pos))

    @contextlib.contextmanager
    def went(self, room: str, tool: str, notes: list[str]) -> Iterator[None]:
        """Around the rows of what has gone already (a post, a text, an email, a delete), never around its going: one that cannot be written then
        (the ledger locked past its five seconds, the disk full) takes nothing back, so the answer stays as it is and words.NO_RECORD joins
        `notes`, what it says beside that. One error line an answer names the room, the tool and the fault, never the words that went."""
        try:
            yield
        except (sqlite3.Error, OSError) as e:
            if words.NO_RECORD not in notes:
                log.error("room %s: %s: its row in the ledger was not written: %s: %s", room, tool, type(e).__name__, e)
                notes.append(words.NO_RECORD)

    def evidence(self, **row: Any) -> int:
        """One tool call of a turn and what it read (L185)."""
        return self._insert("evidence", row)

    def shadow(self, **row: Any) -> int:
        """One thing the shadow Stop check would have bounced, nothing blocked; or a `stub` bounce, which was."""
        return self._insert("shadow", row)

    # the gates (gates.py)
    def gate(self, **row: Any) -> int:
        """One gate decision: a rewrite, a refusal, a hold or a release."""
        return self._insert("gates", {"t": time.time(), **row})

    def handed(self, room: str) -> tuple[str, str]:
        """What `room` was handed in place of its newest need answered so (MET), if that was within HANDED: its kind, "ability" or "lend", and its
        name; ("", "") for none. The row alone remembers it, so a restart between a need's two calls changes nothing."""
        r = self._first(f"SELECT t, rule, detail FROM gates WHERE room = ? AND {MET} ORDER BY id DESC LIMIT 1", (room,))
        return (str(r["detail"]).split(":")[0], str(r["rule"])) if r and time.time() - float(r["t"]) <= HANDED else ("", "")

    def hold_add(self, room: str, rule: str, what: str, gate_id: int, call: str = "", cwd: str = "", waits: bool = False) -> int:
        """A hold of exactly this call. `waits` (a gate's hold, daemon pre_tool): made closed to the word, approved at -1 by
        `waiting`, a time no window reaches, until its line and its file went out (hold_shown)."""
        return self._insert("approvals", {"room": room, "rule": rule, "what": what, "held": time.time(),
                                          "gate_id": gate_id, "call": call, "cwd": cwd,
                                          **({"approved": -1.0, "approved_by": "waiting"} if waits else {})})

    def hold_shown(self, hold_id: int) -> None:
        """A waiting hold whose line, and its file where it has one, went out: open to the word from now. `held` is set to now,
        so a word written before the room was shown it never takes it (approve's `before`) and its window runs from then. A row
        that is not waiting (withheld, approved, released, or made before this) is left as it is."""
        with self.lock:
            self.db.execute("UPDATE approvals SET approved = NULL, approved_by = NULL, held = ? WHERE id = ? AND approved = -1.0",
                            (time.time(), hold_id))

    def approve(self, room: str, by: str, window_s: float, before: float | None = None, word: str = "",
                prev: float | None = None, late: tuple[str, ...] = ()) -> dict[str, Any] | None:
        """The owner's word: the room's newest hold not yet approved (inside the window) is approved; with none there, one shown however long ago
        that the word answers directly (unanswered; `prev`: when the previous human message came), where its rule is one of `late` ([gates]
        late_word). `word`, the id of the message that said it, is kept on the approved row, so one message approves once, a restart included."""
        own = self._first("SELECT received, created FROM inbound WHERE message_id = ?", (word,)) if word else None
        # a hold made after the word reached Yerk is never approved by it: nobody had read that hold when it was written
        at = time.time() if before is None else before
        if own and own["created"] is not None and float(own["received"] or at) - float(own["created"]) > LATE:
            # read at a catch-up it counts from when it was written; read sooner the two clocks may stand seconds apart, and a word is never
            # lost to that
            at = min(at, float(own["created"]))
        r = self._select("SELECT * FROM approvals WHERE room = ? AND approved IS NULL AND held > ? AND held <= ? AND rule != 'text-thread' "
                         "ORDER BY id DESC LIMIT 1", (room, time.time() - window_s, at))
        r = r or [h for h in self.unanswered(room, word, prev)[:1] if h["held"] <= at and h["rule"] in late and h["rule"] != "text-thread"]
        if not r:
            return None
        self._update("approvals", "id", r[0]["id"], {"approved": time.time(), "approved_by": by, "word_id": word or None})
        return r[0]

    def unanswered(self, room: str, said: str, prev: float | None) -> list[dict[str, Any]]:
        """The room's holds still waiting for a word with nothing heard in the room since each was shown but `said` (`prev`: the
        previous human message), newest first: a word said next answers such a hold however long it waited. [] unless the room's newest
        hold of any kind is one of them: with a hold answered since, or a text's card shown since, the word may be for that one."""
        r = self._select("SELECT * FROM approvals a WHERE room = ? AND approved IS NULL AND held >= ? AND NOT EXISTS (SELECT 1 FROM "
                         "inbound i WHERE i.room = a.room AND i.received > a.held AND i.message_id != ?) ORDER BY id DESC",
                         (room, prev or 0, said))
        last = self._first("SELECT MAX(id) AS id FROM approvals WHERE room = ?", (room,))
        return r if r and last and r[0]["id"] == last["id"] else []

    def posted_since(self, room: str, since: float) -> bool:
        """Whether Yerk posted anything in the room after `since` but what the turn going on then wrote there itself: its reply, its
        progress and its card, or a post taken back. Another room's message, a job's, a notice, a file, a question and a worker's
        card are each something the next thing said may answer."""
        own = ("reply", "progress", "progress-edit", "card-edit", "card-note", "unsend", "unsend-edit")
        return self._first(f"SELECT 1 FROM outbound WHERE room = ? AND sent > ? AND kind NOT IN ({', '.join('?' * len(own))}) LIMIT 1",
                           (room, since, *own)) is not None

    def lapsed(self, room: str, before: float, window_s: float) -> dict[str, Any] | None:
        """The hold a word that approved nothing came too late for: the room's newest, when it still waits for a word, was shown
        before `before` and is past the window. None when the newest was answered, closed or is a text's own card: an older
        hold under it is no longer what the room last asked a word for."""
        r = self._first("SELECT * FROM approvals WHERE room = ? AND rule != 'text-thread' ORDER BY id DESC LIMIT 1", (room,))
        return r if r and r["approved"] is None and r["held"] <= min(before, time.time() - window_s) else None

    def shown_late(self, room: str, rule: str, call: str, cwd: str | None, window_s: float) -> float | None:
        """When exactly this call (matched as release matches it) was last shown, if that hold still waits for a word and is past
        the window: the call is about to be held a second time, and its card and its reason say so. None when its last hold was
        answered, closed, never shown, or is inside the window still."""
        where, folder = ("AND cwd = ? ", (cwd,)) if cwd is not None else ("", ())
        r = self._first(f"SELECT held, approved FROM approvals WHERE room = ? AND rule = ? AND call = ? {where}ORDER BY id DESC LIMIT 1",
                        (room, rule, call, *folder))
        return float(r["held"]) if r and r["approved"] is None and r["held"] <= time.time() - window_s else None

    def word_used(self, message_id: str) -> bool:
        """Message `message_id` approved a hold already, by its word or its go-ahead (an approval row's word_id): it approves
        nothing more, whichever branch reads it and however many times a restart runs it again."""
        return bool(message_id) and self._first("SELECT 1 AS used FROM approvals WHERE word_id = ? LIMIT 1", (message_id,)) is not None

    def go_ahead(self, room: str, by: str, window_s: float, rules: tuple[str, ...], said: str, at: float, prev: float | None,
                 late: tuple[str, ...] = (), fits: Callable[[dict[str, Any]], bool] = lambda hold: True) -> tuple[dict[str, Any] | None, int]:
        """A plain go-ahead, new message `said` reaching the room `at`, the previous human one `prev`: the room's one hold waiting for a word, under one of
        `rules`, is approved as the word approves it when it was shown before the go-ahead was typed, nothing reached the room since, `said` was never edited
        and what it names `fits` the hold; past the window only under a `late` rule with nothing else posted since. (it, the holds still open in time)."""
        r = self._select("SELECT * FROM approvals WHERE room = ? AND approved IS NULL AND held > ? ORDER BY id DESC",
                         (room, time.time() - window_s))
        if old := not r:                                  # none inside it: the one it answers late
            r = self.unanswered(room, said, prev)
            # "do it" is ordinary talk: hours on it may be for what was posted last
            if len(r) != 1 or r[0]["rule"] not in late or self.posted_since(room, r[0]["held"]):
                return None, 0
        own = self._first("SELECT received, created, note FROM inbound WHERE message_id = ?", (said,)) or {}
        at = min([at, *(t for t in (own.get("received"), own.get("created")) if t is not None)])
        if len(r) != 1 or r[0]["rule"] not in rules or r[0]["held"] >= at or (prev or 0) > r[0]["held"] or not fits(r[0]) or "edited" in str(
                own.get("note") or "") or self._first("SELECT 1 FROM inbound WHERE room = ? AND received > ? AND message_id != ?",
                                                       (room, r[0]["held"], said)):
            return None, 0 if old else len(r)
        self._update("approvals", "id", r[0]["id"], {"approved": time.time(), "approved_by": by, "word_id": said or None})
        return r[0], 1

    def offered(self, room: str, said: str, since: float) -> list[str] | None:
        """The posts of the reply that message `said` (its Discord id) answers, in order and as they went out, else None: the last thing posted in `room`, up
        since `since` and before the message was written, with nothing posted or heard there after it but that message and its own turn's card. Any other
        last thing (a job's post, a card, a notice, a file, an edit) is none, and so is one answered by a message edited, deleted or run before."""
        # before is by both clocks, Yerk's and that of Discord's ids: what crossed the message on its way came between. A card's edits as a worker goes on
        # are no post, and a message with any note on its row (edited, deleted, one turn with others) is not as it was first written
        own, last = self.inbound_get(said), self._first("SELECT * FROM outbound WHERE room = ? AND kind NOT IN ('progress', 'progress-edit') "
                                                        "ORDER BY id DESC LIMIT 1", (room,))
        if not last or not own or not said.isdigit() or own["room"] != room or own["note"] or own["created"] is None or int(own["attempts"] or 0) > 1:
            return None
        at, parts, end = min(float(own["received"]), float(own["created"])), self.reply_parts(room), str(last["message_id"])
        if last["kind"] != "reply" or last["channel"] != own["channel"] or not since < last["sent"] <= at or not parts or str(
                parts[-1]["message_id"]) != end or not end.isdigit() or int(end) >= int(said) or self._first(
                "SELECT 1 FROM outbound WHERE id > ? AND room = ? AND kind = 'progress' AND (sent <= ? OR CAST(message_id AS INTEGER) < ?) LIMIT 1",
                (last["id"], room, at, int(said))) or self._first(
                "SELECT 1 FROM inbound WHERE room = ? AND received > ? AND message_id != ? LIMIT 1", (room, parts[0]["sent"], said)):
            return None
        return [str(p["body"]) for p in parts]

    def said_first(self, room: str, rule: str, what: str, call: str, cwd: str, by: str, said: str, use: str) -> bool:
        """A call let through on the owner's go `said`, which stood before it (Yerkd.said_first): its one row, held, approved and released in one step and
        kept with that message's id. False, and nothing written, where that message approved something already: of two calls at one moment, one."""
        with self.lock:
            now = time.time()
            return self.db.execute("INSERT INTO approvals (room, rule, what, held, approved, approved_by, released, call, cwd, word_id, use) SELECT ?, ?, ?, ?, "
                                   "?, ?, ?, ?, ?, ?, ? WHERE NOT EXISTS (SELECT 1 FROM approvals WHERE word_id = ?)",
                                   (room, rule, what, now, now, by, now, call, cwd, said, use or None, said)).rowcount == 1

    def orders_released(self, room: str) -> list[str]:
        """Each order of an add-on's (its call, paycards.ordered) that the owner's word on a card let through in `room`, the newest first; one that went on
        a standing word is none of them."""
        return [str(r["call"]) for r in self._select("SELECT call FROM approvals WHERE room = ? AND released IS NOT NULL AND approved_by IS NOT 'standing' "
                                                     "AND call LIKE '%\"action\": \"order\"%' ORDER BY released DESC, id DESC", (room,))]

    # an order that went in the last seconds of the first ?, or has its word on a card and has yet to go, the newest first
    ORDERS = ("SELECT a.call, t.error, a.released, a.approved FROM approvals a LEFT JOIN tool_times t ON t.tool_use_id = a.use WHERE a.room = ? AND "
              "(a.released > ? OR a.released IS NULL AND a.approved > ?) ORDER BY COALESCE(a.released, a.approved) DESC, a.id DESC")

    def order_went(self, room: str, every: float, window_s: float, same: Callable[[str, str], bool]) -> tuple[str, float] | None:
        """What holds an order back from order_again, for the words to its room: how the newest that is the `same` went ("went"; "may" where its call ended
        in an error; "yet" where it has its word on a card and has yet to go), and when. None where none does."""
        rows = self._select(self.ORDERS, (room, time.time() - every, time.time() - window_s))
        return next((("yet", float(r["approved"])) if r["released"] is None else ("may" if r["error"] else "went", float(r["released"]))
                     for r in rows if same(str(r["call"]), str(r["error"] or ""))), None)

    def order_again(self, room: str, rule: str, what: str, call: str, cwd: str, use: str, every: float, window_s: float,
                    same: Callable[[str, str], bool]) -> bool:
        """An order let through on the owner's standing word (Yerkd.order_goes), its one row written in one step. False, and nothing written, where one that
        is the `same` (its call, its error) went in the last `every` seconds, or has its word on a card and has yet to go: of two at one moment, one."""
        with self.lock:
            now = time.time()
            if any(same(str(r[0]), str(r[1] or "")) for r in self.db.execute(self.ORDERS, (room, now - every, now - window_s)).fetchall()):
                return False
            self.db.execute("INSERT INTO approvals (room, rule, what, held, approved, approved_by, released, call, cwd, use) VALUES (?, ?, ?, ?, ?, 'standing', "
                            "?, ?, ?, ?)", (room, rule, what, now, now, now, call, cwd, use or None))
        return True

    def release(self, room: str, rule: str, call: str, cwd: str | None, window_s: float, use: str = "") -> dict[str, Any] | None:
        """The approved hold of exactly this call (its normalised text, and its working folder unless `cwd` is None:
        gates.bound_to), not yet used, takes it through once; another call under the same rule is not released by it. `use`,
        the call's tool_use id, is kept on the row, so its end can be written (released_ended) and a missing end seen."""
        where, folder = ("AND cwd = ? ", (cwd,)) if cwd is not None else ("", ())
        r = self._select(f"SELECT * FROM approvals WHERE room = ? AND rule = ? AND call = ? {where}AND approved > ? "
                         "AND released IS NULL ORDER BY id DESC LIMIT 1", (room, rule, call, *folder, time.time() - window_s))
        if not r:
            return None
        self._update("approvals", "id", r[0]["id"], {"released": time.time(), "use": use or None})
        return r[0]

    def released_ended(self, use: str) -> None:
        """The released call with tool_use id `use` came back, done or failed (its PostToolUse or PostToolUseFailure)."""
        self._update("approvals", "use", use, {"ended": time.time()})

    def released_cut(self, room: str, rule: str, call: str, cwd: str | None, before: float) -> float | None:
        """When exactly this call (matched as release matches it) was last let through, if that was before `before` (this
        daemon's start) and it never came back: a restart cut it and it may have run. None when its last one did come back,
        since the one cut earlier was answered by that, or is from before a row kept its `use`."""
        where, folder = ("AND cwd = ? ", (cwd,)) if cwd is not None else ("", ())
        r = self._first(f"SELECT released, use, ended FROM approvals WHERE room = ? AND rule = ? AND call = ? {where}AND released "
                        "IS NOT NULL ORDER BY released DESC LIMIT 1", (room, rule, call, *folder))
        return float(r["released"]) if r and r["use"] and r["ended"] is None and r["released"] < before else None

    # a planned stop (Room.shutdown) and what the next start reads of it (cuts.of)
    def cut(self, room: str, turn: str, session_id: str, began: float, rows: dict[str, int], asked: bool = False) -> int:
        """A planned stop's record of the turn it cuts, written before that turn's process ends, all of it or none: on each message of `rows` still open
        the turn's key and its attempts before this run, so a stop is never a try of the message, and one more in `cuts` when its own room asked
        (`asked`); and one gate row with the session it was cut in and when the turn began. A crash writes nothing. How many messages it marked."""
        with self.lock:
            self.db.execute("BEGIN")
            try:
                n = sum(self.db.execute(f"UPDATE inbound SET cut_turn = ?, attempts = ?, cuts = COALESCE(cuts, 0) + ? WHERE message_id = ? "
                                        f"AND state IN ({', '.join('?' * len(OPEN))})", (turn, tries, int(asked), mid, *OPEN)).rowcount
                        for mid, tries in rows.items())
                if n:
                    self.db.execute("INSERT INTO gates (t, room, session_id, turn, gate, decision, tool, rule, detail) VALUES "
                                    "(?, ?, ?, ?, 'stop', 'cut', '', ?, ?)", (time.time(), room, session_id, turn,
                                                                              "asked" if asked else "", f"began {began:.3f}"))
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
        return n

    def cut_of(self, turn: str) -> dict[str, Any]:
        """What a planned stop wrote of the turn `turn` it cut: {at, session, began}; {} for a key no stop wrote."""
        r = self._first("SELECT t, session_id, detail FROM gates WHERE turn = ? AND gate = 'stop' AND decision = 'cut' ORDER BY id DESC "
                        "LIMIT 1", (turn,))
        return {"at": float(r["t"]), "session": str(r["session_id"] or ""), "began": float(str(r["detail"]).split()[-1])} if r else {}

    def owner_left(self, room: str, channel: str, since: float, who: tuple[str, ...] = ("owner",)) -> bool:
        """Whether a turn a message of the owner's began in `room` (of any of `who`) was asked to hand over and left something since `since`: a row of `channel`,
        whose id is that and the key of the turn that left it (room.go_on), and the sender of the first message of that turn, or of the one the asking line
        was written into, where it was answered after that turn in a result of its own (`handover-` and that turn's key: room.asks)."""
        left = self._select("SELECT coalesce(b.inbound, t.inbound) AS inbound FROM inbound i JOIN turns t ON t.turn_key = substr(i.message_id, ?) "
                            "LEFT JOIN turns b ON t.inbound LIKE 'handover-%' AND b.turn_key = substr(t.inbound, 10, 12) "
                            "WHERE i.room = ? AND i.received > ? AND i.channel = ?", (len(channel) + 2, room, since, channel))
        return any((self.inbound_get(str(r["inbound"] or "").split(",")[0]) or {}).get("sender") in who for r in left)

    def did(self, room: str, turn: str, began: float, until: float) -> dict[str, list[dict[str, Any]]]:
        """What is on record of one turn of `room`, for the line its session is told once a restart cut it: the `parts` it put in the
        room, by its key; the `gates` rows under its key; the `holds` its calls were held under; the approved calls it let through
        (`released`) and the `workers` it started, both by their times from `began` to `until`: a room runs one turn at a time."""
        parts = self._select("SELECT * FROM deliveries WHERE (key >= ? AND key < ? OR key >= ? AND key < ?) AND state = 'sent' AND kind IN "
                             # never a notice, which is Yerk's own line
                             "('reply', 'send', 'file') ORDER BY created, key", (f"{turn}:", f"{turn};", f"{turn}-s", f"{turn}-t"))
        return {"parts": parts, "gates": self._select("SELECT * FROM gates WHERE turn = ? AND room = ? ORDER BY id", (turn, room)),
                "holds": self._select("SELECT * FROM approvals WHERE room = ? AND gate_id IN (SELECT id FROM gates WHERE turn = ? AND "
                                      "decision = 'hold')", (room, turn)),
                "released": self._select("SELECT * FROM approvals WHERE room = ? AND use IS NOT NULL AND released BETWEEN ? AND ? ORDER BY released",
                                         (room, began, until)),
                "workers": self._select("SELECT * FROM workers WHERE room = ? AND job IS NULL AND COALESCE(queued, started) BETWEEN ? AND ? "
                                        "ORDER BY COALESCE(queued, started)", (room, began, until))}

    def approval(self, hold_id: int) -> dict[str, Any] | None:
        return self._first("SELECT * FROM approvals WHERE id = ?", (hold_id,))

    def hold_approve(self, hold_id: int, by: str) -> None:
        """One hold approved by its id (a text hold, by the owner's word on its card), never the room's newest."""
        self._update("approvals", "id", hold_id, {"approved": time.time(), "approved_by": by})

    def hold_withheld(self, hold_id: int) -> None:
        """A hold whose line or file was never shown (who the room answers changed since its session made it): closed, so a word
        said for a hold that was shown never releases this one. Approved at 0 by `withheld`, a time no window reaches. Only a
        hold not yet approved, open or waiting, is closed: an owner's approval, and a release, are never written over."""
        with self.lock:
            self.db.execute("UPDATE approvals SET approved = 0.0, approved_by = 'withheld' WHERE id = ? AND released IS NULL "
                            "AND (approved IS NULL OR approved < 0)", (hold_id,))

    def holds_open(self, room: str, since: float) -> list[dict[str, Any]]:
        """The room's holds made after `since` and not approved yet, a gate's hold still waiting for its line included: what a
        word said there could still approve, now or once it is shown (texting's bare-word guard reads it)."""
        return self._select("SELECT * FROM approvals WHERE room = ? AND (approved IS NULL OR approved < 0) AND held > ? ORDER BY id",
                            (room, since))

    def many(self, rows: list[tuple[str, dict[str, Any]]]) -> None:
        """Timing rows for hook_calls and tool_times in one transaction: one disk sync per batch, never
        one per hook call (a commit each cost 10 to 80 ms here under load)."""
        if not rows:
            return
        with self.lock:
            self.db.execute("BEGIN")
            try:
                for table, row in rows:
                    verb = "INSERT OR REPLACE" if table == "tool_times" else "INSERT"
                    self.db.execute(f"{verb} INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def tamper(self, **row: Any) -> int:
        """A setting file changed under a running session: who, what, when and the diff's hash."""
        return self._insert("tamper", row)

    def answered_in(self, session_id: str) -> int:
        """Turns a session answered (a session that never answered loses nothing when it is replaced)."""
        r = self._select("SELECT count(*) AS n FROM turns WHERE session_id = ? AND outcome = 'ok'", (session_id,))
        return int(r[0]["n"])

    def answered_since(self, room: str, since: float) -> int:
        """Turns a room answered that started at `since` or after, whatever their session (a moved room's way back)."""
        r = self._select("SELECT count(*) AS n FROM turns WHERE room = ? AND started >= ? AND outcome = 'ok'", (room, since))
        return int(r[0]["n"])

    def landed(self, turn_key: str) -> int:
        """Parts already in the room under a turn's key (its reply parts, its sends). Read by key range (`key:` up to
        `key;`, `key-s` up to `key-t`), so it costs what the turn posted, never every sent row there is (a LIKE on the key
        cannot use its index: sqlite's LIKE ignores case and the key's index does not)."""
        if not turn_key:
            return 0
        one = "(SELECT count(*) FROM deliveries WHERE key >= ? AND key < ? AND +state = 'sent')"      # +: the key's own index
        r = self._select(f"SELECT {one} + {one} AS n", (f"{turn_key}:", f"{turn_key};", f"{turn_key}-s", f"{turn_key}-t"))
        return int(r[0]["n"])

    def sends(self, turn_key: str, since: float) -> list[str]:
        """The words of a turn's sends in the room posted at or after `since` (a fold's take-in time: Room.fold_check), by
        the sends' key range landed reads."""
        if not turn_key:
            return []
        return [str(r["body"] or "") for r in self._select("SELECT body FROM deliveries WHERE key >= ? AND key < ? AND +state = 'sent' "
                                                           "AND sent >= ?", (f"{turn_key}-s", f"{turn_key}-t", since))]

    def turn_posts(self, room: str, turn_key: str) -> list[dict[str, Any]]:
        """What the `send`s keyed by a turn left standing in `room`, in the order they went: a text, a file, a voice note and its
        words, by the key range landed reads. Filed under this room alone: the turn's send into another is that room's. Never a
        part that failed, a notice, nor a post taken back since."""
        if not turn_key:
            return []
        rows = self._select("SELECT key, message_id, audience FROM deliveries WHERE key >= ? AND key < ? AND +room = ? AND +state = 'sent' "
                            "AND kind IN ('send', 'file') AND note IS NOT ? ORDER BY sent, rowid",
                            (f"{turn_key}-s", f"{turn_key}-t", room, TAKEN_BACK))
        return [r for r in rows if re.fullmatch(r"-s\d+(?:-t)?:\d+", r["key"][len(turn_key):])]

    def taken_back(self, room: str, message_id: str) -> None:
        """A post of the room's that `unsend` deleted (DiscordChannel.take_back), said on its delivery's row, whose state stays sent."""
        with self.lock:
            self.db.execute("UPDATE deliveries SET note = ? WHERE room = ? AND message_id = ? AND state = 'sent'", (TAKEN_BACK, room, message_id))

    def said(self, room: str, session_id: str, before: float) -> str:
        """The replies `room` posted in session `session_id` before `before`, its turn's start: what the Stop check read, so none
        of its narration, sends, captions and notes. Each turn of the session finds its own parts by key range: the read costs the
        session's replies, never the room's, under the ledger's one lock."""
        rows = self._select("SELECT d.body AS body, d.created AS created, d.rowid AS n FROM (SELECT DISTINCT turn_key FROM turns "
                            "WHERE session_id = ? AND room = ? AND turn_key IS NOT NULL AND turn_key != '') t CROSS JOIN deliveries d "
                            "ON d.key >= t.turn_key || ':' AND d.key < t.turn_key || ';' WHERE +d.room = ? AND d.kind = 'reply' "
                            "AND +d.state = 'sent' AND +d.created < ?", (session_id, room, room, before))   # +: by the key, never the room's rows
        rows.sort(key=lambda r: (r["created"], r["n"]))        # the order the room posted them in, as before
        return "\n".join(str(r["body"]) for r in rows)

    def deliveries_of(self, room: str, key: str) -> list[dict[str, Any]]:
        """The parts of one delivery (`key:0`, `key:1`, ...), in order, by key range: what a post of one reply needs, never read
        off the room's whole history. A longer key under the same start (`key:hooks:0`, a notice's) is another delivery and is
        left out."""
        rows = self._select("SELECT * FROM deliveries WHERE key >= ? AND key < ? AND +room = ?", (f"{key}:", f"{key};", room))
        rows.sort(key=lambda r: (r["created"] or 0, r["key"]))
        return [r for r in rows if r["key"].rsplit(":", 1)[0] == key]

    def refused(self, room: str, turn_key: str, session_id: str) -> None:
        """A reply refused as who `room` answers changed (Room._results) gives up its turn's key: the next run has the same key
        and plans its own parts, so it would find these in their place, failed, and post nothing. They stay on record as they
        ended, under TURN-SESSION, which no read by the turn's key takes in (landed, said, did)."""
        for r in self.deliveries_of(room, turn_key):
            key = f"{turn_key}-{session_id[:8]}:{r['key'].rsplit(':', 1)[1]}"
            with self.lock:
                self.db.execute("UPDATE deliveries SET key = ? WHERE key = ?", (key, r["key"]))
                self.db.execute("UPDATE message_links SET row_key = ? WHERE tbl = 'deliveries' AND row_key = ?", (key, r["key"]))

    def gave_up(self, room: str, turn_key: str) -> int:
        """How many answers of the turn `turn_key` were refused (refused): its rows under TURN-SESSION, a session's eight hex
        digits, never a send's TURN-sN. The next answer's parts are posted under other nonces than theirs (discord.py _deliver),
        since Discord answers a nonce it took a few minutes ago with the message it made then, and posts nothing. By key range."""
        rows = self._select("SELECT key FROM deliveries WHERE key >= ? AND key < ? AND +room = ?", (f"{turn_key}-", f"{turn_key}.", room))
        return len({m.group(1) for r in rows if (m := re.fullmatch(rf"{re.escape(turn_key)}-([0-9a-f]{{8}}):\d+", str(r["key"])))})

    # observability (beat.py, status.py, morning.py)
    def spend(self, row_id: int = 0, **row: Any) -> int:
        """One paid call (room, tool, engine, usd, note), so the morning diff carries the day's spend (decision 32); given one's
        id, its columns set instead (the `picture` tool writes its row before its run and sets it once the run is back)."""
        if not row_id:
            return self._insert("spend", {"t": time.time(), **row})
        known(row, {"room", "tool", "engine", "usd", "note"}, "spend")
        self._update("spend", "id", row_id, row)
        return row_id

    def stall(self, **row: Any) -> int:
        return self._insert("stalls", row)

    def stalls(self, since: float, until: float = math.inf) -> list[dict[str, Any]]:
        return self._select("SELECT * FROM stalls WHERE began >= ? AND began < ? ORDER BY began", (since, until))

    def deploy(self, row_id: int = 0, **row: Any) -> int:
        """A deploys row; given one's id, its columns set instead (deploy.py writes the row before the
        restart, outcome "begun", and sets it once the proof is in)."""
        if not row_id:
            return self._insert("deploys", {"at": time.time(), **row})
        known(row, {"kind", "unit", "before", "after", "outcome", "cut", "proof", "note", "ran"}, "deploys")
        self._update("deploys", "id", row_id, row)
        return row_id

    def deploys(self, since: float) -> list[dict[str, Any]]:
        return self._select("SELECT * FROM deploys WHERE at >= ? ORDER BY at, id", (since,))

    def dead_turns(self, since: float, until: float) -> list[dict[str, Any]]:
        """A person's messages in the window with no reply, notice or file in the room for them: no part sent under the key of a
        turn that took them, and no visible post linked to them. Every join is a lookup, a part by the key range under the turn's
        key, so the cost is per message. `cut_turn`: the turn a restart cut it in, while no start has taken it up again."""
        return self._select(
            "SELECT i.message_id, i.room, i.received, i.cut_turn FROM inbound i WHERE i.received >= ? AND i.received < ? AND "
            # a text in a watched chat gets a decision, never a turn
            "i.room != 'texting' AND i.sender != 'yerk' AND i.state NOT IN ('ignored', 'aside') AND NOT EXISTS (SELECT 1 FROM turns t JOIN "
            "(SELECT ':' AS lo, ';' AS hi UNION ALL SELECT '-s', '-t') k JOIN deliveries d ON d.state = 'sent' AND d.key >= t.turn_key || k.lo "
            "AND d.key < t.turn_key || k.hi WHERE t.turn_key != '' AND t.id IN (SELECT i.turn_id UNION ALL SELECT "
            "CAST(row_key AS INTEGER) FROM message_links WHERE message_id = i.message_id AND +tbl = 'turns' AND "
            "col = 'inbound')) AND NOT EXISTS (SELECT 1 FROM message_links l JOIN outbound o ON o.id = CAST(l.row_key "
            "AS INTEGER) WHERE l.message_id = i.message_id AND +l.tbl = 'outbound' AND l.col = 'inbound' AND "
            "o.message_id IS NOT NULL AND o.kind NOT IN ('progress', 'progress-edit', 'worker-card')) "
            "ORDER BY i.received", (since, until))

    def waits(self, since: float, until: float) -> list[dict[str, Any]]:
        """Each person's message in the window joined to the turn that answered it: `wait`, the turn's start after the message (0
        when it folded into a running turn), `first`, the turn's first visible line after the message (None when there was none),
        and the turn's `turn` length (None while it runs), `turn_id` and `room`."""
        return self._select("SELECT max(0, t.started - i.received) AS wait, CASE WHEN t.first_visible >= i.received "
                            "THEN t.first_visible - i.received END AS first, t.ended - t.started AS turn, t.id AS turn_id, "
                            "i.room FROM inbound i JOIN turns t ON i.turn_id = t.id WHERE i.received >= ? AND "
                            "i.received < ? AND i.sender != 'yerk'", (since, until))

    def timings(self, table: str, since: float, until: float) -> list[dict[str, Any]]:
        """The hook_calls or tool_times rows timed in the window (yerk bench latency)."""
        known({table: 1}, ("hook_calls", "tool_times"), "timing")
        return self._select(f"SELECT * FROM {table} WHERE t >= ? AND t < ?", (since, until))

    def shadow_rules(self, since: float, until: float) -> dict[str, int]:
        rows = self._select("SELECT rule || CASE rule WHEN 'stance' THEN ' ' || detail ELSE '' END AS rule, count(*) AS n "
                            "FROM shadow WHERE t >= ? AND t < ? GROUP BY 1", (since, until))     # stance by its label
        return {str(r["rule"]): int(r["n"]) for r in rows}

    def call(self, **row: Any) -> int:
        """One call a room made in a reply (claim 19): whom it was for, its sentence, the cites its turn read (JSON), none flagged."""
        return self._insert("calls", row)

    def calls(self, since: float, until: float) -> list[dict[str, Any]]:
        """The calls made in the window and those fixed in it, oldest first."""
        return self._select("SELECT * FROM calls WHERE t >= ? AND t < ? OR fixed >= ? AND fixed < ? ORDER BY id", (since, until, since, until))

    def call_row(self, cid: int) -> dict[str, Any] | None:
        return self._first("SELECT * FROM calls WHERE id = ?", (cid,))

    def call_fix(self, cid: int, **fix: Any) -> None:
        """`yerk calls fix`: when, the source line it names, the correction's cite and its note."""
        known(fix, ("fixed", "source", "correction", "note"), "calls")
        self._update("calls", "id", cid, fix)

    def spent(self, since: float, until: float) -> dict[str, Any]:
        """{n, usd}: the paid calls booked in the window (spend), as billed or at list price (decision 32)."""
        return self._first("SELECT count(*) AS n, coalesce(sum(usd), 0) AS usd FROM spend WHERE t >= ? AND t < ?", (since, until)) or {}

    def record(self, **row: Any) -> int:
        known(row, COLUMNS, "ledger")
        return self._insert("turns", row)

    def last_context(self, session_id: str) -> int:
        """The session's tokens at its newest turn that said them (0: none), so the idle compaction knows them after a restart."""
        r = self._first("SELECT context FROM turns WHERE session_id = ? AND context IS NOT NULL ORDER BY id DESC LIMIT 1", (session_id,))
        return int(r["context"]) if r else 0

    def last_spent(self, session_id: str) -> float | None:
        """The session's running dollars at its newest turn that said them (engine.RoomProcess.spend's start on a resume)."""
        r = self._first("SELECT spent FROM turns WHERE session_id = ? AND spent IS NOT NULL ORDER BY id DESC LIMIT 1", (session_id,))
        return float(r["spent"]) if r else None

    def use(self, since: float, until: float) -> list[dict[str, Any]]:
        """Each room's use of each account from `since` to `until` (the `usage` tool): its turns started then and its workers
        finished then, each counted where its tokens were recorded: {room, account, kind (turns, workers), n, tokens_in,
        tokens_cached, tokens_out, usd (the known estimates' sum), priced (how many had one)}."""
        sql = ("SELECT room, account, '{kind}' AS kind, count(*) AS n, sum(tokens_in) AS tokens_in, sum(tokens_cached) AS tokens_cached, "
               "sum(tokens_out) AS tokens_out, sum(usd) AS usd, count(usd) AS priced FROM {kind} WHERE {at} >= ? AND {at} < ? "
               "AND tokens_in IS NOT NULL GROUP BY room, account")
        return [*self._select(sql.format(kind="turns", at="started"), (since, until)),
                *self._select(sql.format(kind="workers", at="finished"), (since, until))]

    def use_from(self) -> float | None:
        """When the record of use begins: the earliest row with its tokens recorded, a turn's start or a worker's finish (the
        times use counts each by); a window before it holds no use."""
        r = self._first("SELECT min(t) AS t FROM (SELECT min(started) AS t FROM turns WHERE tokens_in IS NOT NULL "
                        "UNION ALL SELECT min(finished) FROM workers WHERE tokens_in IS NOT NULL)", ())
        return float(r["t"]) if r and r["t"] is not None else None

    def compactions(self, since: float) -> dict[str, int]:
        """Each room's compactions of its session ended since `since` (the room card's broom): a held or idle /compact and a
        copy taken (outcome 'compacted'), and Claude Code's own inside a turn (that turn's note, COMPACTED_IN_TURN, a restore's
        after it when its process said one: engine.RoomProcess.record)."""
        rows = self._select("SELECT room, count(*) AS n FROM turns WHERE ended >= ? AND (outcome = 'compacted' OR note = ? "
                            "OR note LIKE ?) GROUP BY room", (since, COMPACTED_IN_TURN, f"{COMPACTED_IN_TURN}; %"))
        return {str(r["room"]): int(r["n"]) for r in rows}

    def turn_summary(self, since: float) -> tuple[dict[str, float], list[dict[str, Any]]]:
        """(each room's last answered turn's end, the failed turns since `since` by room, outcome and class with a count). A turn
        yerkd's own stop cut (outcome `cut`, engine.read_turn) is no failed turn: its message runs again at the next start."""
        ok = self._select("SELECT room, max(ended) AS ended FROM turns WHERE outcome = 'ok' GROUP BY room", ())
        failed = self._select("SELECT room, outcome, failure, count(*) AS n FROM turns WHERE started >= ? "
                              "AND outcome NOT IN ('ok', 'compacted', 'dropped', 'cut') GROUP BY room, outcome, failure ORDER BY room", (since,))
        return {str(r["room"]): float(r["ended"]) for r in ok if r["ended"] is not None}, failed

    def rows(self, limit: int = 20, table: str = "turns") -> list[dict[str, Any]]:
        order = "received" if table == "inbound" else "id"
        return self._select(f"SELECT * FROM {table} ORDER BY {order} DESC LIMIT ?", (limit,))

    def _select(self, sql: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
        with self.lock:
            cur = self.db.execute(sql, args)
            names = [d[0] for d in cur.description]
            return [dict(zip(names, r)) for r in cur.fetchall()]

    def _first(self, sql: str, args: tuple[Any, ...]) -> dict[str, Any] | None:
        return next(iter(self._select(sql, args)), None)

    def _update(self, table: str, where: str, key: Any, fields: dict[str, Any]) -> None:
        """`fields` (names the caller checked) set on the row whose `where` is `key`, with the ids they link."""
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self.lock:
            self.db.execute(f"UPDATE {table} SET {sets} WHERE {where} = ?", (*fields.values(), key))
            self._link(table, fields, key=key)

    # inbound
    def inbound_add(self, message_id: str, room: str, channel: str, sender: str, chars: int, created: float | None = None,
                    audience: str = "", state: str = "received", note: str = "") -> bool:
        """Ledger a channel message before anything runs (`created`: its own time on the channel, the order messages are read back in; `audience`:
        who the room answered as it came in, which a restart compares before the message runs again; `state`: ASIDE for a side question, and
        `note`: what a long turn left says of itself, each in the one write, so no crash parts them). False when it is already ledgered."""
        try:
            self._insert("inbound", {"message_id": message_id, "room": room, "channel": channel, "sender": sender,
                                     "received": time.time(), "chars": chars, "state": state,
                                     "created": created, "audience": audience or None, "note": note or None})
        except sqlite3.IntegrityError:
            return False
        return True

    def inbound_set(self, message_id: str, **fields: Any) -> None:
        known(fields, INBOUND, "inbound")
        self._update("inbound", "message_id", message_id, fields)

    def inbound_get(self, message_id: str) -> dict[str, Any] | None:
        return self._first("SELECT * FROM inbound WHERE message_id = ?", (message_id,))

    def inbound_open(self, room: str | None = None) -> list[dict[str, Any]]:
        """Rows a crash left received or running, oldest first: one room's, or with none named every room's and no text
        of a watched chat (room `texting`: a burst a stop left open is no turn it cut, and the intake asks for its own)."""
        sql = f"SELECT * FROM inbound WHERE state IN ({', '.join('?' * len(OPEN))}) AND room " + ("= ?" if room else "!= 'texting'")
        args: tuple[Any, ...] = (*OPEN, room) if room else OPEN
        return self._select(sql + " ORDER BY received", args)

    def inbound_untaken(self, start: float, living: Collection[tuple[str, str]]) -> list[dict[str, Any]]:
        """The open rows from before `start`, a start of yerkd, that nothing in this release takes up then (TAKERS), oldest first. `living`: each (room, id) of a
        Discord channel a room has or watches, since its recovery takes up that room's rows in those alone: one of a channel the room has left is nobody's."""
        return [r for r in self.inbound_open() if float(r["received"] or 0) < start and
                ((r["room"], str(r["channel"])) not in living if str(r["channel"]).isdigit() else not TAKERS.get(str(r["channel"]).partition(":")[0]))]

    def asides_lost(self) -> list[dict[str, Any]]:
        """The side questions a stop or a crash of yerkd left out: neither answered nor told why not. Read once at its start."""
        return self._select("SELECT * FROM inbound WHERE state = ? AND answered IS NULL AND note IS NULL ORDER BY received", (ASIDE,))

    def last_inbound(self, channel: str) -> str | None:
        """The channel's newest message by its stored time (its own, else when it was received): an id
        is a name, never a number to cast (an iMessage id is not a snowflake)."""
        r = self._select("SELECT message_id FROM inbound WHERE channel = ? ORDER BY COALESCE(created, received) DESC, "
                         "received DESC LIMIT 1", (channel,))
        return str(r[0]["message_id"]) if r else None

    def last_received(self, room: str) -> float | None:
        """The last message a person (or the test webhook) sent this room; the harness's own are not, nor a side question, which
        the room never saw."""
        r = self._select("SELECT max(received) AS t FROM inbound WHERE room = ? AND sender != 'yerk' AND state IS NOT ?", (room, ASIDE))
        return float(r[0]["t"]) if r and r[0]["t"] is not None else None

    # health
    def health(self, **row: Any) -> int:
        known(row, HEALTH, "health")
        return self._insert("health", {"at": time.time(), **row})

    def health_last(self, account: str) -> dict[str, Any] | None:
        return self._first("SELECT * FROM health WHERE account = ? ORDER BY id DESC LIMIT 1", (account,))

    # workers (workers.py)
    def worker_add(self, **row: Any) -> None:
        known(row, {"id", *WORKERS}, "worker")
        self._insert("workers", row)

    def worker_set(self, worker_id: str, **fields: Any) -> None:
        known(fields, WORKERS, "worker")
        self._update("workers", "id", worker_id, fields)

    def worker_get(self, worker_id: str) -> dict[str, Any] | None:
        return self._first("SELECT * FROM workers WHERE id = ?", (worker_id,))

    def workers(self, running: bool = False, limit: int = 1000) -> list[dict[str, Any]]:
        """Running ones (no `finished`) oldest first; else the newest `limit`."""
        if running:
            return self._select("SELECT * FROM workers WHERE finished IS NULL ORDER BY started", ())
        return self._select("SELECT * FROM workers ORDER BY started DESC LIMIT ?", (limit,))

    # the problems workers file (workers.Workers.file_problems)
    def problem_add(self, worker: str, room: str, kind: str, what: str, line: int, at: float) -> int:
        """A problem a worker filed: `line` its place in the worker's file, `first` the row it counts on, the one its kind and
        words opened less than a day before `at` (with no words, a worker's of a room with people: its room and kind), else
        itself; `post` NULL until it is told (problem_told)."""
        same = self._first("SELECT id FROM problems WHERE first = id AND kind = ? AND what = ? AND (what != '' OR room = ?) AND at > ? "
                           "ORDER BY id DESC LIMIT 1", (kind, what, room, at - 86400))
        rid = self._insert("problems", {"at": at, "worker": worker, "room": room, "kind": kind, "what": what, "line": line})
        self._update("problems", "id", rid, {"first": same["id"] if same else rid})
        return rid

    def problem_told(self, rid: int, post: str) -> None:
        """Where the post that shows problem `rid` is, the room and its message ids ("": there is no room to say it in)."""
        self._update("problems", "id", rid, {"post": post})

    def problem_by_key(self, key: str) -> dict[str, Any] | None:
        """The problem whose post goes out under `key` (problem_key), or under a part's key of it; None for any other's."""
        m = PROBLEM_KEY.fullmatch(key)
        return self._first("SELECT * FROM problems WHERE id = ? AND worker = ?", (int(m[1]), m[2])) if m else None

    def problems(self, since: float = 0.0, worker: str = "") -> list[dict[str, Any]]:
        """The problems filed from `since` on, one worker's alone when it is named, oldest first."""
        return self._select("SELECT * FROM problems WHERE at >= ? AND (? = '' OR worker = ?) ORDER BY id", (since, worker, worker))

    def problems_untold(self, since: float) -> list[dict[str, Any]]:
        """The problems filed from `since` on with no post yet, oldest first."""
        return self._select("SELECT * FROM problems WHERE post IS NULL AND at >= ? ORDER BY id", (since,))

    def problem_last(self, worker: str) -> int:
        """The line of a worker's file its newest problem stands on (0: none)."""
        return int((self._first("SELECT line AS n FROM problems WHERE worker = ? ORDER BY id DESC LIMIT 1", (worker,)) or {}).get("n") or 0)

    def problem_same(self, rid: int) -> list[dict[str, Any]]:
        """Problem `rid` and those it counts with before it, the first of them first and itself last."""
        return self._select("SELECT * FROM problems WHERE id <= ? AND first = (SELECT first FROM problems WHERE id = ?) ORDER BY id", (rid, rid))

    # job runs (jobs.py): one row per fire of a scheduled job
    def index_runs(self) -> None:
        """START_INDEXES made where they are missing, once, at a daemon's start, and by no migration: the release before opens the ledger as it did. A
        table is read through first: an index is made with the ledger held, and a run that waits 5 s for it is lost."""
        have = {r["name"] for r in self._select("SELECT name FROM sqlite_master WHERE type = 'index'", ())}
        for table, (last, indexes) in START_INDEXES.items():
            if missing := {k: v for k, v in indexes.items() if k not in have}:
                self._select(f"SELECT max(length({last})) FROM {table}", ())
                with self.lock:
                    for name, of in missing.items():
                        self.db.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} {of}")

    def job_run_add(self, **row: Any) -> int:
        known(row, JOB_RUNS, "job_runs")
        return self._insert("job_runs", row)

    def job_run_set(self, run_id: int, **fields: Any) -> None:
        known(fields, JOB_RUNS, "job_runs")
        if kept := sorted(set(fields) & set(MADE_WITH)):
            raise ValueError(f"job_runs {kept}: written once, at the run's making")
        self._update("job_runs", "id", run_id, fields)

    def job_run_made(self, run_id: int, made: str, deliver: str) -> bool:
        """A run from before runs kept what they were made with given it once (jobs.Jobs.stamp_runs): only where none is kept."""
        with self.lock:
            cur = self.db.execute("UPDATE job_runs SET made = ?, deliver = ? WHERE id = ? AND made IS NULL", (made, deliver, run_id))
        return bool(cur.rowcount)

    def job_run_taken(self, run_id: int, generation: str, cap: float, tz: str) -> bool:
        """A run from before runs kept their taking given it once, with its cap and clock (jobs.Jobs.stamp_runs): only where none is kept."""
        with self.lock:
            cur = self.db.execute("UPDATE job_runs SET generation = ?, cap = ?, tz = ? WHERE id = ? AND generation IS NULL",
                                  (generation, cap, tz, run_id))
        return bool(cur.rowcount)

    def job_run_cut(self, run_id: int, ended: float, delivery: str, note: str | None = None) -> bool:
        """A run whose runner is gone closed as cut, only while it has no end: one its runner wrote meanwhile stands. True: closed here, now."""
        with self.lock:
            cur = self.db.execute("UPDATE job_runs SET ended = ?, exit = 'cut', result = 'cut', delivery = ?, note = COALESCE(?, note) "
                                  "WHERE id = ? AND ended IS NULL", (ended, delivery, note, run_id))
        return bool(cur.rowcount)

    def job_run_passed(self, run_id: int) -> bool:
        """Whether a later run of its job's name is on record, whatever its taking: they all go in the name's one unit, which runs one at a time."""
        return self._first("SELECT later.id FROM job_runs AS me JOIN job_runs AS later ON later.job = me.job AND later.id > me.id WHERE me.id = ? LIMIT 1",
                           (run_id,)) is not None

    def job_runs_unmade(self, *waits: str, col: str = "made") -> list[dict[str, Any]]:
        """The runs with no `made` kept still in flight: no end, or ended with no delivery yet, undelivered, or a delivery that
        starts with any of `waits` (a watch's findings its bound holds); oldest first."""
        held = "".join(" OR delivery LIKE ?" for _ in waits)
        known({col: 0}, ("made", "generation"), "job_runs")
        return self._select(f"SELECT * FROM job_runs WHERE {col} IS NULL AND (ended IS NULL OR delivery IS NULL OR "
                            f"delivery LIKE 'undelivered:%'{held}) ORDER BY id", tuple(w + "%" for w in waits))

    def texting_add(self, **row: Any) -> int:
        """One texting decision (texting/intake.py); `inbound`: the comma-joined guids of the texts it answers."""
        known(row, TEXTING, "texting")
        return self._insert("texting", {"t": time.time(), **row})

    def texting_set(self, row_id: int, **fields: Any) -> None:
        known(fields, TEXTING, "texting")
        self._update("texting", "id", row_id, fields)

    def texting_rows(self, person: str, state: str) -> list[dict[str, Any]]:
        return self._select("SELECT * FROM texting WHERE person = ? AND state = ? ORDER BY id", (person, state))

    def texting_day(self, person: str, start: float, end: float) -> list[dict[str, Any]]:
        """A person's texts (inbound rows of room texting, at their own time) and texting rows from `start` to `end`, by time."""
        return sorted([*self._select("SELECT *, COALESCE(created, received) AS t FROM inbound WHERE room = 'texting' AND channel = ? "
                                     "AND COALESCE(created, received) >= ? AND COALESCE(created, received) < ?", (f"imessage:{person}", start, end)),
                       *self._select("SELECT * FROM texting WHERE person = ? AND t >= ? AND t < ?", (person, start, end))], key=lambda r: r["t"])

    def texting_span(self, start: float, end: float) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Every person's texts (texting_day's inbound rows) and every texting row from `start` to `end`, each by time."""
        return (self._select("SELECT *, COALESCE(created, received) AS t FROM inbound WHERE room = 'texting' AND COALESCE(created, "
                             "received) >= ? AND COALESCE(created, received) < ? ORDER BY t", (start, end)),
                self._select("SELECT * FROM texting WHERE t >= ? AND t < ? ORDER BY t", (start, end)))

    def texting_get(self, row_id: int) -> dict[str, Any] | None:
        return self._first("SELECT * FROM texting WHERE id = ?", (row_id,))

    def texting_card(self, message_id: str) -> dict[str, Any] | None:
        """The newest decision a card shows (a newer burst takes over its card)."""
        return self._first("SELECT * FROM texting WHERE card = ? ORDER BY id DESC LIMIT 1", (message_id,))

    def texting_held(self) -> list[dict[str, Any]]:
        return self.texting_in("held")

    def texting_in(self, state: str) -> list[dict[str, Any]]:
        return self._select("SELECT * FROM texting WHERE state = ? ORDER BY id", (state,))

    def texting_last(self, person: str) -> dict[str, Any] | None:
        return self._first("SELECT * FROM texting WHERE person = ? ORDER BY id DESC LIMIT 1", (person,))

    def naming_add(self, card: str, key: str, first: str, conv: str, name: str) -> None:
        """A Discord naming card asked (daemon.discord_add), open until naming_end or naming_expire; never deleted."""
        self._insert("naming_cards", {"card": card, "key": key, "first": first, "conv": conv, "name": name, "asked": time.time()})

    def naming_end(self, card: str, how: str) -> None:
        """A naming card used up by the owner's answer: `how` yes or no."""
        self._update("naming_cards", "card", card, {"ended": time.time(), "how": how})

    def naming_expire(self, before: float) -> int:
        """Every open naming card asked before `before` ended as expired; their count."""
        with self.lock:
            return int(self.db.execute("UPDATE naming_cards SET ended = ?, how = 'expired' WHERE ended IS NULL AND asked < ?",
                                       (time.time(), before)).rowcount)

    def naming_open(self) -> list[dict[str, Any]]:
        """The naming cards still open, oldest first (daemon.discord_start loads them)."""
        return self._select("SELECT * FROM naming_cards WHERE ended IS NULL ORDER BY asked, rowid", ())

    def job_run_get(self, run_id: int) -> dict[str, Any] | None:
        return self._first("SELECT * FROM job_runs WHERE id = ?", (run_id,))

    def job_run_nth(self, run_id: int) -> int | None:
        """Which run of its own job in its own room run `run_id` is, 1 for the first: counted among that job's runs in that room OF
        ITS OWN TAKING (generation) alone, never a count of any other room's runs (the ledger's id is one counter over every
        room's) nor of a taking before it (the job set again for another audience). None for a run that keeps no taking."""
        row = self._first("SELECT COUNT(*) AS n FROM job_runs AS r JOIN job_runs AS me ON me.id = ? WHERE me.generation != '' "
                          "AND r.job IS me.job AND r.room IS me.room AND r.generation IS me.generation AND r.id <= me.id", (run_id,))
        return int((row or {}).get("n") or 0) or None

    def job_run_for_worker(self, worker_id: str) -> dict[str, Any] | None:
        return self._first("SELECT * FROM job_runs WHERE worker = ? ORDER BY id DESC LIMIT 1", (worker_id,))

    def job_runs(self, job: str | None = None, limit: int = 50, undelivered: bool = False, unended: bool = False, unsaid: bool = False,
                 delivery: str | None = None, before: int = 0, generation: str | None | EllipsisType = ...) -> list[dict[str, Any]]:
        """The newest runs (of one job when named); `undelivered`: runs whose delivery waits on a daemon; `unended`: no end yet; `unsaid`: an end and no delivery;
        `delivery`: runs whose delivery reads exactly that; `before`: runs with a lower id (jobs.paged); `generation`: runs of that one
        taking of the name alone (None: from before takings were kept); with `before`, the read ends at the first run of another."""
        sql, args = "", tuple[Any, ...]()
        if job:
            sql, args = sql + " AND job = ?", (*args, job)
        if generation is not ... and not before:
            sql, args = sql + " AND generation IS ?", (*args, generation)
        if before:
            sql, args = sql + " AND id < ?", (*args, before)
        if delivery is not None:
            sql, args = sql + " AND delivery = ?" + f" AND {LOUD}" * (delivery != QUIET), (*args, delivery)
        if undelivered:
            sql = sql + f" AND delivery LIKE 'undelivered:%' AND {LOUD}"
        if unended:
            sql = sql + " AND ended IS NULL"
        if unsaid:
            sql = sql + " AND ended IS NOT NULL AND delivery IS NULL"
        if not job and (undelivered or unended or unsaid or delivery is not None):       # of every job: the ids off the index first, never the whole table
            sql = f" AND id IN (SELECT id FROM job_runs WHERE 1{sql})"
        sql = "SELECT * FROM job_runs WHERE 1" + sql
        if generation is ... or not before:
            return self._select(sql + " ORDER BY id DESC LIMIT ?", (*args, limit))
        with self.lock:
            cur = self.db.execute(sql + " ORDER BY id DESC", args)
            at = (names := [d[0] for d in cur.description]).index("generation")
            own = (r for r in takewhile(lambda r: r[at] in (generation, ""), cur) if r[at] == generation)
            rows = [dict(zip(names, r)) for r in islice(own, limit)]
            cur.close()
        return rows

    # outbound and holds
    def outbound(self, **row: Any) -> int:
        return self._insert("outbound", {"sent": time.time(), **row})

    # deliveries: one row per outbound part, keyed by its turn and part index, before the post
    def delivery_plan(self, key: str, room: str, kind: str, body: str = "", inbound: str = "", state: str = "pending",
                      **extra: Any) -> dict[str, Any]:
        """The part's row, written once: a second plan for the same key returns the first row. `state` "sent" for an end that has
        nothing to post, so no crash leaves it pending."""
        with self.lock:
            cur = self.db.execute("INSERT OR IGNORE INTO deliveries (key, room, kind, body, inbound, state, created"
                                  f"{''.join(', ' + k for k in extra)}) VALUES (?, ?, ?, ?, ?, ?, ?"
                                  f"{', ?' * len(extra)})", (key, room, kind, body, inbound, state, time.time(), *extra.values()))
            if cur.rowcount:
                self._link("deliveries", {"inbound": inbound}, key=key)
        return self._select("SELECT * FROM deliveries WHERE key = ?", (key,))[0]

    def delivery_set(self, key: str, **fields: Any) -> None:
        self._update("deliveries", "key", key, fields)

    def delivery_again(self, key: str, room: str) -> None:
        """What `room` refused of `key` to be posted again, in `room`, under the same key: a problem's post, the one that is (any
        other's refused part is never posted again: DiscordChannel._deliver)."""
        with self.lock:
            self.db.execute("UPDATE deliveries SET state = 'pending', error = NULL, room = ? WHERE key >= ? AND key < ? AND state = 'failed'",
                            (room, f"{key}:", f"{key};"))

    def deliveries(self, room: str | None = None, state: str | None = None) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM deliveries WHERE 1", tuple[Any, ...]()
        if room:
            sql, args = sql + " AND room = ?", (*args, room)
        if state:
            sql, args = sql + " AND state = ?", (*args, state)
        return self._select(sql + " ORDER BY created, key", args)

    def files_sent_for(self, message_ids: list[str]) -> list[dict[str, Any]]:
        """Files already in the room for any of these inbound messages (a turn a crash cut short): from
        the messages' own id rows to each delivery by its key, never by a look at every sent delivery."""
        if not (want := [m for m in message_ids if m]):
            return []
        # +: found by the messages, whose rows are few; by the table's name, as sqlite takes it for two messages and more, it is every delivery's
        return self._select("SELECT DISTINCT d.* FROM message_links l CROSS JOIN deliveries d ON d.key = l.row_key WHERE "
                            f"l.message_id IN ({', '.join('?' * len(want))}) AND +l.tbl = 'deliveries' AND l.col = 'inbound' "
                            "AND d.kind = 'file' AND d.state = 'sent' ORDER BY d.created, d.key", tuple(want))

    def job_told(self, job: str, since: float, generation: str | None | EllipsisType = ...) -> list[float]:
        """When each run of the job (of that one taking of its name, `generation`) had its room told since `since`, oldest first:
        a watch's wakes (jobs.py), read here and never from a file its script could write."""
        of = " AND generation IS ?" if generation is not ... else ""
        return [float(r["told"]) for r in self._select(f"SELECT told FROM job_runs WHERE job = ? AND told >= ?{of} ORDER BY told",
                                                       (job, since, *([generation] if generation is not ... else [])))]

    def job_asked(self, job: str, of: str, channel: str, since: float) -> int:
        """How many failed runs of the job's name, whatever its takings, and of job `of` with those counted with it (jobs.counts_with), had their room
        asked since `since` (jobs.Jobs.broke): their asks' own rows, of `channel`, whose id is that and the run's, but one dropped before any turn."""
        return int((self._first("SELECT COUNT(*) AS n FROM inbound i JOIN job_runs r ON r.id = CAST(substr(i.message_id, ?) AS INTEGER) WHERE i.channel = ? "
                                "AND i.received >= ? AND (r.job IN (?, ?) OR r.generation LIKE '%:' || ?) AND (i.state != 'abandoned' OR i.attempts > 0)",
                                (len(channel) + 2, channel, since, job, of, of)) or {}).get("n") or 0)

    def job_takings(self, job: str, delivery: str) -> list[str | None]:
        """The takings of job `job` (generations; None for its runs from before takings were kept) that have runs whose delivery
        reads `delivery`, newest first: which of a watch's queues hold findings (jobs.Jobs.release), never a run of them."""
        return [r["generation"] for r in self._select(f"SELECT generation FROM job_runs WHERE job = ? AND delivery = ? AND {LOUD} "
                                                      "GROUP BY generation ORDER BY MAX(id) DESC", (job, delivery))]

    def delivered_for(self, message_id: str) -> list[str]:
        """The message ids a turn answering `message_id` posted, from the delivery ledger ([] if none)."""
        turns = self._select("SELECT t.turn_key FROM turns t JOIN message_links l ON l.tbl = 'turns' AND l.col = 'inbound' "
                             "AND l.row_key = CAST(t.id AS TEXT) WHERE l.message_id = ? AND t.outcome = 'ok'", (message_id,))
        keys = [str(t["turn_key"]) for t in turns if t["turn_key"]]
        out: list[str] = []
        for k in dict.fromkeys(keys):
            out += [str(r["message_id"]) for r in self._select(
                "SELECT message_id FROM deliveries WHERE state = 'sent' AND key LIKE ? AND key NOT LIKE ? "
                "ORDER BY created, key", (f"{k}:%", f"{k}:%:%"))]
        return out

    def room_said(self, room: str, message_id: str, running: frozenset[str] = frozenset()) -> bool:
        """Whether `message_id` went out as `room`'s own words (unsend takes back no other): a part of its reply, or of its `send`. Never the code's
        posts in its name: a notice, a card, a texting card, a held call's file. Nor a send another room made into its channel, keyed by the SENDING
        room's turn: one the turns table places in another room, or one of `running`, the turn each other room is in now or was last in."""
        return any(r["kind"] == "reply" or (r["kind"] in ("send", "file") and (m := re.fullmatch(r"(.+)-s\d+(?:-t)?:\d+", r["key"]))
                                            and m[1] not in running
                                            and not self._first("SELECT 1 FROM turns WHERE turn_key = ? AND room != ?", (m[1], room)))
                   for r in self._select("SELECT key, kind FROM deliveries WHERE room = ? AND message_id = ? AND state = 'sent'",
                                         (room, message_id)))

    def last_reply(self, room: str) -> dict[str, Any] | None:
        """The room's newest reply as it went out (taste.py): its parts in order, its first part's message id and time. Of two sent at one moment, the one
        planned first."""
        if not (parts := self.reply_parts(room)):
            return None
        return {"id": str(parts[0]["message_id"]), "sent": float(parts[0]["sent"]), "text": "\n".join(str(p["body"]) for p in parts)}

    def reply_parts(self, room: str) -> list[dict[str, Any]]:
        """last_reply's parts, each its key, message id, words and time, in order; [] for a room that never replied."""
        if (r := self._first("SELECT key FROM deliveries WHERE room = ? AND kind = 'reply' AND state = 'sent' "
                             "ORDER BY sent DESC, created, rowid LIMIT 1", (room,))) is None:
            return []
        base = str(r["key"]).rsplit(":", 1)[0]
        return sorted((p for p in self._select("SELECT key, message_id, body, sent FROM deliveries WHERE key >= ? AND key < ? "
                                                 "AND +state = 'sent'", (f"{base}:", f"{base};")) if p["key"].rsplit(":", 1)[0] == base),
                       key=lambda p: int(p["key"].rsplit(":", 1)[1]))

    def last_outbound(self, room: str, besides: str) -> dict[str, Any] | None:
        """What the room last said, message `besides` left out: its newest outbound row that is not a card's own
        progress (discord.py: a quiet card goes when the next one stands, if nothing came between them)."""
        return self._first("SELECT kind, message_id, body FROM outbound WHERE room = ? AND kind NOT IN ('progress', "
                           "'progress-edit') AND message_id IS NOT ? ORDER BY id DESC LIMIT 1", (room, besides))

    def is_posted(self, room: str, message_id: str) -> bool:
        """Whether a row names this post of the room's: False for one a process made and ended before it wrote it down."""
        return bool(self._select("SELECT 1 FROM outbound WHERE room = ? AND message_id = ? LIMIT 1", (room, message_id)))

    def posted(self, room: str, name: str) -> dict[str, Any] | None:
        """The newest message the room posted a file named `name` in (any case), its channel and message id, else None."""
        return self._first("SELECT channel, message_id FROM outbound WHERE room = ? AND kind = 'file' AND file = ? COLLATE NOCASE "
                           "AND message_id IS NOT NULL ORDER BY id DESC LIMIT 1", (room, name))

    def turn_for_key(self, turn_key: str) -> int | None:
        r = self._select("SELECT id FROM turns WHERE turn_key = ? ORDER BY id DESC LIMIT 1", (turn_key,))
        return int(r[0]["id"]) if r else None

    def turn_ok(self, turn_key: str) -> int | None:
        """The id of the newest turn of key `turn_key` when it ended ok (its turns row's outcome), else None."""
        r = self._first("SELECT id, outcome FROM turns WHERE turn_key = ? ORDER BY id DESC LIMIT 1", (turn_key,))
        return int(r["id"]) if r and r["outcome"] == "ok" else None

    # attachments and cards
    def attachment(self, **row: Any) -> int:
        return self._insert("attachments", {"at": time.time(), **row})

    def attachment_state(self, message_id: str, n: int, state: str) -> None:
        """The state of a message's `n`th file (0 first, in the order it was ledgered): texting's `seen`, or why not."""
        with self.lock:
            self.db.execute("UPDATE attachments SET state = ? WHERE id = (SELECT id FROM attachments WHERE message_id = ? "
                            "ORDER BY id LIMIT 1 OFFSET ?)", (state, message_id, n))

    def card_open(self, message_id: str, room: str, kind: str) -> None:
        self._insert("cards", {"message_id": message_id, "room": room, "kind": kind, "opened": time.time()})

    def card_close(self, message_id: str, how: str) -> None:
        self._update("cards", "message_id", message_id, {"closed": time.time(), "how": how})

    def cards_open(self, room: str) -> list[dict[str, Any]]:
        return self._select("SELECT * FROM cards WHERE room = ? AND closed IS NULL ORDER BY opened", (room,))

    def hold(self, room: str, wait_for: str, reason: str) -> int:
        return self._insert("holds", {"room": room, "wait_for": wait_for, "reason": reason, "at": time.time()})

    # retention (retention.py): a timing table's rows past their days, then the WAL into the database
    def older(self, table: str, column: str, before: float) -> list[dict[str, Any]]:
        return self._select(f"SELECT * FROM {table} WHERE {column} < ?", (before,))

    def expire(self, table: str, column: str, before: float) -> None:
        """Those rows deleted, the id rows of their list columns first."""
        with self.lock:
            for (tbl, col), key in ((k, v) for k, v in LINKED.items() if k[0] == table):
                self.db.execute(f"DELETE FROM message_links WHERE tbl = ? AND col = ? AND row_key IN (SELECT CAST({key} AS TEXT) "
                                f"FROM {table} WHERE {column} < ?)", (tbl, col, before))
            self.db.execute(f"DELETE FROM {table} WHERE {column} < ?", (before,))

    def checkpoint(self) -> None:
        with self.lock:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
