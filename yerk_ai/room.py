"""A room at run time: its Claude Code process, a message that comes in mid-turn, closing when idle, and a failed or empty turn run again.

Channel-agnostic: an adapter hands the room messages with `submit` and the room calls back the
adapter's `progress`, `reply` and `notice`. Turns run on one thread per busy room, never on the
adapter's event loop.

- A message for an idle room starts a turn; a message for a busy room goes straight to the
  process's stdin (the fold) and is answered inside the running turn, a line ahead of it (words.FOLDED)
  saying who sent it by class (the owner, a person; never a name), that they can see it reached the room,
  and to turn to it now, before the next step. The owner's message folds into any turn (folds_into), a
  person's only into a turn of that same person (joins compares key: the sender's class and, for a person,
  which person), and never past a waiting message of its own sender; a turn holding a person's message runs
  nothing that needs the owner's own turn (owner_turn). Claude Code's replay of a fold marks it taken on the
  sender's message (Channel.taken); a message queued behind a running turn is marked waiting until it is
  written (Channel.waiting, unwait), and one that waited while the turn's process started is written into
  that turn as it begins reading (_drain).
- Each `result` covers every message Claude Code replayed (accepted) before it, and one replay may
  carry several waiting messages joined with newlines (seen live on 2.1.316). A message written
  but not yet accepted when a result lands gets the next result, which Claude Code starts by itself.
- A failed turn takes the action failures.toml gives it: a transient failure reruns the same
  session; an overflow compacts it and runs the turn again; an auth or quota failure rests the
  account and continues the same turn on the next one, resuming the same session under the same
  card (the ledger row names the hop); a session that cannot be resumed starts fresh with a
  one-line recap; anything else ends in a visible notice, and a message that folded into the turn
  after it started runs next as its own turn. An empty reply resumes the same session once more,
  then starts fresh with the recap.
- A turn Claude Code answered on a fallback model after a block stands, marked on its card and
  ledger row; the room's next turn starts a fresh session on the room's own model.
- After `idle_seconds` without a turn the process closes; the next message resumes the session. A new
  model, effort or account (the settings tool) closes it when the running turn ends, never inside it.
- A session compacts between turns: at once when a turn ends within `compact_within` of Claude Code's own line (_ended),
  the room held, a message meanwhile waiting under its card. A turn that ends further out, within `precompact_within` of
  the line, and a room idle `compact_after` past `compact_at` of its window (idle_compact: with no process alive it starts
  one, the room held for that start only, and a fast room's waits for a turn) compact a copy of the session instead, the
  room left free (_precompact): a message meanwhile runs at once on the live session and the copy goes on compacting;
  once it has, it becomes the room's session in one step, at once when no turn runs, else as the running turn ends,
  before a message waiting runs, so the next message finds it small without waiting. What the live session said since
  the copy was made rides once, as text, in the first message the copy gets (_tail); while one compacts, the turn-end
  compaction waits for it as long as a turn still fits under the line ([session] copy_room). With a room's
  `precompact_midturn` on (off by default; `log` only says it would), a turn whose call reaches that band mid-turn starts
  the copy at that call (_midturn), its own exchange first in the tail, said to be one request already answered.
- With a room's `copy_first_at` set (0, off, by default) a turn nobody waits for, Yerk AI's own (a note, a watch's finding, a
  worker's report), next in a session that holds that share of its window, starts only once a copy was made, compacted and taken,
  so it runs on the small session (copy_first; workers.pump holds it). A person's message never waits for it, nor does a turn a
  restart cut, which goes ahead of Yerk AI's others (workers.cut_first).
- With a room's `handover_at` set (0, off, by default) a long turn Yerk AI's own messages started is asked once, at the first tool
  step of a call that started at that share of the window or more, to finish that step and end (_hand_over: words.HAND_OVER, a line
  written into the running turn as a fold is); what it left goes on by itself as the room's next turn (_rest: words.GO_ON, ahead of
  Yerk AI's other turns but one a restart cut), which copy_first gives a small session. What that one leaves in its turn stands behind
  all that waited when it came (Inbound.late, workers.in_place), and all that such turns left goes on in one (workers.together). A turn
  that starts there or past it, no copy having come, is asked a tenth of the window later (_ask_from). A turn a person's message started
  is never asked.
- Each turn owns one card (card.py), fed from the stream; every outbound part carries the turn's
  key. A turn that was sent an image and never read it is bounced once at Stop, naming the file;
  a working turn answering a person that ends with nothing visible in the room bounces once,
  naming what is owed (nothing that already landed under the turn's key is sent again); a final of exactly NO_REPLY
  posts nothing, its card kept saying the room read the message and had nothing to add, ledgered `silent`, and the
  quiet line before it goes when the room said nothing since, so one stands (a watched message's verdict owed by a
  `watch_audit` room: the card says none came, and stays); it leaves no card when the turn had posted its answer with
  `send` before it ended, or when nobody typed for it, Yerk AI itself having told the room (_no_card); a final
  text that only reports a filing (`remember`, `schedule`, `hold`, `settings`) bounces once (stub); a final opening with
  a note to itself before the answer (its plan for the reply, a rulebook tag) bounces once (note); in a room without
  people, a final holding a mark the install retired ([gates] retired_marks) outside a fenced block bounces once
  (retired); a fenced block the
  room posted on an earlier day is turned back once, in `send` before it posts and in the final text at Stop (paste); a
  document or a pasted block an owner's room ships with no claims sheet written that turn is turned back once the same
  way (sheet); a person's message that folded into the result and was taken in, whose content (its numbers, a short
  one's words) neither the final nor a `send` posted after it was taken in names, bounces once (fold).
- A message from the harness itself (sender `yerk`: a worker's relay) runs like any other but is
  not a human message for the clock line or the idle rule; it may cap its reply and name a line the
  reply must carry, and it hears how its turn ended. The reminders and findings that waited for the room
  while it worked come in one turn, written as one line, each ended as itself (Inbound.along, workers.together).
"""
from __future__ import annotations

import calendar
import contextlib
import json
import logging
import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Protocol

from . import hidden, memory, nolink, pictures, transcribe, watch, words
from .accounts import Account, Cooldowns, pick
from .card import Card
from .cgroups import Groups
from .config import OWNER_AUDIENCE, STARTS, audience, change_override, fast_on, flag, override, owner_alone, pinned, room_id, write_private
from .context import MOVE_KEPT_DAYS, PACK, PACK_KEPT, SEED_KEPT, carried, kept_pack, kept_seed, moved, packless, summary_of
from .hooks import record
from .engine import FAST_MODELS, RoomProcess, RoomSpec, SessionTable, Side, Turn, answers, fast_reaches, made_for
from .evidence import DOCUMENT, QUOTED, Evidence, fiction, pasted, people, quotes, read_any, sheet_written, shipped
from .ledger import COMPACTED_IN_TURN, Ledger
from .lifted.classify import Failure, FailureTable
from .meters import Meters, rest_until

log = logging.getLogger("yerk.room")


@dataclass
class Inbound:
    id: str
    sender: str
    text: str
    received: float = field(default_factory=time.time)
    prev_human: float | None = None       # when the previous human message reached this room
    attempt: int = 0
    files: list[dict[str, Any]] = field(default_factory=list)   # staged attachments (name, type, path, ok)
    cap: int = 0                          # a harness message: the most its reply may be (0: no cap)
    must: str = ""                        # ... a line the reply must carry (a relay's "report saved" line)
    then: Callable[[str, list[str], int], None] | None = None   # (answered or failed, message ids, chars)
    alone: bool = False                   # a harness turn of its own: never folded into a running turn, never
                                          # batched with another message (a relay, a note) but those `along`; in a
                                          # closed room it resumes the room's session, as any message does
    after: bool = False                   # it folded into a turn that failed: it runs next as its own turn, and its card says so
    sent: str = ""                        # the exact text written to stdin (a recap or the fold's line ahead of it too): what its replay carries
    made: str = ""                        # a worker's report: written only into a session made for this audience (RELAY_HELD else)
    held: str = ""                        # a note's, a watch's or a transcripts turn's own line in its place there (RELAY_HELD unset)
    card: bool = False                    # a harness message's alone: its turn keeps its card when it ends silent, for a job that
                                          # asks for it (jobs.card_of), and where `held`'s line is written: that line is owed.
                                          # One anybody typed keeps its card whatever this says (Room._no_card)
    by: str = ""                          # who sent it on the channel: its Discord author's id (a site's webhook id), "several"
                                          # for a watched channel's hold merged from more than one; "" from elsewhere
    cut: tuple[tuple[str, str, str], ...] = ()   # the reply to it a restart cut (cuts.of): the session that was cut, the
                                          # line in `text` that tells it so, and the line any other session is given there (_write)
    into: str = ""                        # the session it was last written into: the one a stop cuts it in (shutdown)
    late: bool = False                    # what a turn that itself went on left (go_on): behind all that waited when it came
    due: float = 0.0                      # when a reminder or a watch's finding was due, 0 for anything else and for `held`'s line told
                                          # in its place: what may go in one turn with others that wait (Workers.together)
    along: tuple[Inbound, ...] = ()       # ... those that go in this one's: a batch written as one line (_write), so Claude Code runs one
                                          # turn with one reply, each with its own row, its own end and its own `then`; one with no
                                          # text is said in this one's (what several long turns left: workers.goes_on)

    def __post_init__(self) -> None:
        self.text = hidden.out(self.text)  # whoever made it: never a character a screen does not show (hidden.py)
        self.cut = tuple((sid, hidden.out(told), hidden.out(plain)) for sid, told, plain in self.cut)   # still found in it


HARNESS = "yerk"                          # the sender of Yerk AI's own messages (a worker's relay)
SIDE_KEPT, SIDE_FOR = 5, 3600.0           # the earlier side questions a new one is asked with (Room.aside), and the seconds each is kept
SIDE_START = 30.0                         # seconds one waits for a room between two of its processes (a turn starting its own)
SEVERAL = "several"                       # Inbound.by of a hold merged from several people: no one person's
TRUST = ("person", "test-webhook", "owner", HARNESS)   # a turn's role, least trusted first: a batch's and a filing's one order


def key(m: Inbound) -> tuple[str, str]:
    """Who a message is from, for joins: its sender's class, and for a person which person (every person in a room is
    "person" to the adapter)."""
    return m.sender, m.by if m.sender == "person" else ""


def joins(msg: Inbound, turn: list[Inbound]) -> bool:
    """Whether `msg` may be answered in the turn of `turn` (folded into it, or batched with it): only when the one who sent
    the turn's first message sent it, by key, so one person's message never joins another's (nor a hold merged from several
    people anyone's). Yerk AI's own messages, and a turn with no one in it yet, keep the old rule: it joins."""
    who = next((key(m) for m in turn if m.sender != HARNESS), None)
    return msg.sender == HARNESS or who is None or key(msg) == who != ("person", SEVERAL)


def folds_into(msg: Inbound, turn: list[Inbound]) -> bool:
    """Whether `msg` may be written into the running turn of `turn` (submit, the drain): as joins, and the owner's own
    message in any turn, a person's too, since what needs the owner's own turn is refused in a mixed one (Room.owner_turn).
    A batch keeps joins: the owner's waiting message never starts as part of a person's turn."""
    return joins(msg, turn) or msg.sender == "owner"


def turn_role(msgs: list[Inbound]) -> str:
    """The role of a turn of `msgs`, as the channel set each sender: the first of TRUST any of them is, so a person's message
    makes it the person's and a test webhook's the test sender's, the owner's folded in or not; "" when there is none. Never
    read from what the room says (Yerkd.tool_need)."""
    senders = {m.sender for m in msgs}
    return next((s for s in TRUST if s in senders), "")
RESERVE = 33000                           # Claude Code compacts at its window less this (2.1.304's output reserve and buffer)
FILING = ("remember", "schedule", "hold", "settings", "people")   # Yerk AI's calls that file or set something, answering nothing
STUB_CHARS = 200                          # the stub rule's size line (Room.stub_check)
# the note rule's signals (Room.note_check), as measured 2026-10-29 over 2,571 finals: one hit, the reply seen live
SHAPE = re.compile(r"\b(?:in|to) (?:a|one|two|three) lines?\b|\bkeep it (?:to|short|tight|brief)\b|\b(?:one|two|three)[- ]liner\b|\bno need to\b|\b(?:and|then) move(?: on)?\b|\bstyle\b|\btone\b|\bregister\b|\bthe ask\b|\bthe one correction\b|\bnuance\b", re.I)
DIRECTIVE = re.compile(r"(?:^|[.;:!?]\s+)(?:Confirm|Keep|Say|Answer|Lead|Open|Close|Give|Tell|Name|Skip|Drop|Add|Use|Match|Mirror|Stay|Hold|Avoid|Don't|Do not|No need)\b")
YOU = re.compile(r"\b(?:you|your|you're|yours|yourself)\b", re.I)
RULEQUOTE = re.compile(r"\b(?:Landed|Bounced):")
NOTE_CHARS = 700                          # a first paragraph longer than this is never a note


def fit(text: str, cap: int, must: list[str]) -> str:
    """A reply held to `cap` characters, cut at a line or a sentence, carrying every `must` line as a
    room reads it (words.carried: a worker's report path is "report saved" and its command); one the
    reply already has, or whose `command` it already names, is not added twice."""
    lines = [words.carried(m) for m in dict.fromkeys(must) if m]

    def missing(t: str) -> str:              # judged on the reply as cut, so a cut never drops a carried line
        return "\n".join(m for m in lines if m not in t and not any(c in t for c in re.findall(r"`([^`]+)`", m)))

    def cut(t: str, room: int) -> str:
        if len(t) <= room:
            return t
        c = t[:max(room - 3, 0)]
        at = max(c.rfind("\n"), c.rfind(". ") + 1)
        return (c[:at] if at > room // 2 else c).rstrip() + "..."
    body = cut(text, cap)
    if tail := missing(body):
        body = cut(text, cap - len(tail) - 1)
        tail = missing(body)
    return f"{body}\n{tail}" if tail else body


def covered_by(replays: list[str], sent: list[str], found: set[int] | None = None) -> int:
    """How many of the messages written to stdin (`sent`, oldest first, as `_write` handed them) a turn's replays carry: one
    replay may carry every line waiting when a turn ends, joined with newlines (seen live on 2.1.316).
    A replay that matches nothing at the cursor counts as one, as before; a message no replay carries is never counted.
    `found` gets the index of each message a replay carries word for word (Room._taken's)."""
    i, found = 0, set() if found is None else found
    for r in replays:
        j = i
        while r and j < len(sent) and (r == sent[j] or r.startswith(sent[j] + "\n")):
            found.add(j)
            r, j = r[len(sent[j]) + 1:], j + 1      # one message taken: the rest of the replay is the next one's
        i = max(j, i + 1)                          # nothing matched at the cursor: one, today's count
    return i


def own_words(text: str) -> str:
    """A person's message without the lines the harness wrote into it ([attachment], [a reply to ...], the edit mark)."""
    return " ".join(x for x in text.splitlines() if not x.lstrip().startswith("["))


def fold_tokens(text: str) -> set[str]:
    """The fold rule's content tokens of a person's message (Room.fold_check): its numbers (41 in "EX-41") and, in a message
    of at most three words, its words of three or more letters less words.FILLER, lower case."""
    said = own_words(text)
    found = set(re.findall(r"\d+", said))
    return found | ({w.lower() for w in re.findall(r"[^\W\d_]{3,}", said)} - words.FILLER if len(said.split()) <= 3 else set())


def carries(text: str, token: str) -> bool:
    """A content token in a final text, case aside: a number as a whole number (41 in "EX-41", never in 410), a word at a word's start."""
    return re.search(rf"(?<!\d){token}(?!\d)" if token.isdigit() else rf"\b{re.escape(token)}", text, re.I) is not None


RESUME_RECAP = ("(Yerk AI: the earlier session of this room could not be resumed, so this is a new one; the day log "
                "holds what was said. The last reply here began: \"{last}\")")
REFUSAL_RECAP = ("(Yerk AI: this is a new session, so the earlier one's messages are not in this context. An automated safety check "
                 "stopped a response there, and another model finished that turn. If asked, say that much and do not guess why. It "
                 "says nothing about the person or about what is asked now.)")
NEW_RECAP = "(Yerk AI: the owner asked for a new session with /new, so this is a new one. The last reply here began: \"{last}\")"
AUDIENCE_RECAP = "(Yerk AI: who this room answers changed, so this is a new session; nothing of the earlier one is in this context.)"


class OtherAudience(Exception):
    """A post refused on the channel's loop right before its send (Room.fits, DiscordChannel.post_check): who the room answers is
    not who the session that made its words was made for. Nothing of it was posted."""


OWN = "own"      # a delivery row's audience when its post met no comparison: no session's words (Yerk's own line, the CLI's)


class Fits:
    """A post's comparison (Room.fits, Room.fits_kept), called right before each send, with the audience it compares (`made`):
    the channel writes that on the delivery's rows, so a redelivery after a restart compares the same (DiscordChannel.redeliver)."""
    __slots__ = ("made", "test")

    def __init__(self, made: str, test: Callable[[], bool]) -> None:
        self.made, self.test = made, test

    def __call__(self) -> bool:
        return self.test()


class CardText(str):
    """A card's text and its own comparison (`fits`: Room._card_fits for a turn's card, a worker's for its card; None: the
    harness's words alone) as one value, from the call that hands it over to the edit that shows it (DiscordChannel._edit),
    which makes that comparison right before the edit and never another text's. A channel with no guard reads the text."""
    fits: Callable[[], bool] | None = None

    @classmethod
    def of(cls, text: str, fits: Callable[[], bool] | None) -> CardText:
        said = cls(text)
        said.fits = fits
        return said
CARRY = ("seed.json", "copy-tail", "back-tail", "fresh-next", "freshen")   # what would carry a session's words into the next (_new_audience)
TAIL_HEAD = ("## Said after the summary above was written\n(Yerk AI: while the summary above was being written, this room "
             "went on talking. Here is each message and the room's reply since, word for word and in order, with their times. "
             "The tool output of those turns is not included; anything they wrote to memory or to disk is there.)")
TAIL_CUT = "Earlier, named by their day-log lines to keep this short:"
TAIL_RAN = ("(Yerk AI: the first exchange below was already running when the summary above was written, which is why the "
            "summary shows it unfinished or interrupted, a tool call of it cut off. It is one request, asked once, not two "
            "attempts: that same work went on and finished on the live session, as its reply says. Nothing in it is to be done "
            "or checked again.)")
SEED_HEAD = ("(Yerk AI: this room was moved to a new session so that its standing notes are the day's. Its earlier session was "
             "summarized just before the move. That summary follows as it was written, then the room's last reply before it. The "
             "summary names a file that holds the whole earlier conversation; read it if a detail is needed. Nothing in this block "
             "needs an answer of its own.)")
SEED_LAST = "## The room's last reply before the summary, word for word"
SEED_NO_LAST = "(Yerk AI: the summary's last line speaks of messages kept after it. They are not in this session.)"
MOVE_WHY = "asked to move to a new session"   # yerk room freshen's copy, in the copy's line
MOVE_TRIES, MOVE_RETRY_S = 3, 600               # the copies an ask makes at most (the command's own try the first), so far apart
MIDTURN = ("off", "log", "on")            # [session] precompact_midturn: a copy started mid-turn (Room._midturn); off by default
COPY_FIRST_MOST = 300.0                   # seconds a turn of Yerk AI's own waits for a copy, at most (Room.copy_first)
COPY_FIRST = "a turn of Yerk AI's own is next"   # ... and that copy, in the copy's line
GO_ON = "go-on"                           # the channel of the row, and the head of the id, of what goes on with a turn asked to end (go_on)
LATE = "left by a turn that itself went on"   # ... and that row's note, where it was (Inbound.late), so a restart knows it too


def go_on(turn: str, made: str, cap: int = 0, late: bool = False) -> Inbound:
    """The message that goes on with what turn `turn` (its key) left, once it was asked to end (Room._hand_over): Yerk AI's own, and
    only for a session `made` for who that turn's was (another gets the held line alone, as a report or a note does). `late`: that
    turn itself went on, so those that waited run between the two. What it says is settled as it starts (workers.goes_on)."""
    return Inbound(f"{GO_ON}-{turn}", HARNESS, words.GO_ON, cap=cap, alone=True, made=made, held=words.GO_ON_HELD, late=late)


def goes(m: Inbound) -> bool:
    """What a long turn left (go_on)."""
    return m.id.startswith(f"{GO_ON}-")


def begun(ledger: Ledger, m: Inbound) -> bool:
    """A turn taken up again: one a restart cut, planned (its row's `cut_turn`) or not (its attempts). Read before its message is written
    again, which clears the first. The row says it for every kind; a note a crash cut comes back with nothing on the message itself."""
    row = ledger.inbound_get(m.id) or {}
    return bool(m.attempt or m.cut or row.get("attempts") or row.get("cut_turn"))


def asks(m: Inbound) -> bool:
    """The line that asks a running turn to end (Room._hand_over): said into that turn alone, so it has no row and never runs again."""
    return m.sender == HARNESS and m.id.startswith("handover-")


class Channel(Protocol):
    def open_card(self, room: str, text: str) -> None: ...   # post the turn's card
    def progress(self, room: str, text: str) -> None: ...            # edit the room's card (a CardText: its comparison with it)
    def reply(self, room: str, text: str, inbound: list[str],          # card off (or kept with `card`), reply on
              card: str | None = None, key: str | None = None) -> list[str]: ...
    def notice(self, room: str, text: str, inbound: list[str],        # a visible failure: the card kept with
               card: str | None = None, key: str | None = None) -> list[str]: ...  # `card`, else `text` posted
    def silent(self, room: str, inbound: list[str], card: str | None,  # a final of exactly NO_REPLY: nothing posted,
               key: str | None = None, how: str = "") -> list[str]: ...   # the card kept with `card`; None: it goes (`how`: why)
    def taken(self, room: str, message_id: str) -> None: ...         # a fold Claude Code took into the running reply: marked
    def waiting(self, room: str, message_id: str) -> None: ...       # a message queued behind a running turn: marked
    def unwait(self, room: str, message_id: str) -> None: ...        # ... and that mark off where it is written


def started(rp: RoomProcess, fresh: bool) -> None:
    """A room's process started (Room._start), or closed before the raise goes on: a start that raises after it took its
    session's lock (Claude Code's program missing, say) would hold that lock until yerkd restarts, and the room's next start
    would wait on it. As a compaction copy's thread closes its own (_precompact)."""
    try:
        rp.start(fresh=fresh)
    except BaseException:
        with contextlib.suppress(Exception):
            rp.close(grace=0)
        raise


class Room:
    def __init__(self, name: str, conf: dict[str, Any], spec: Callable[[], RoomSpec], accounts: list[Account],
                 channel: Channel, state: Any, ledger: Ledger, failures: FailureTable, cooldowns: Cooldowns,
                 idle_seconds: float = 1800.0, turn_timeout: float = 900.0, log_dir: Any = None,
                 meters: Meters | None = None, compact: tuple[int, float, float, float] = (0, 0.0, 0.0, 0.0),
                 precompact: float = 0.0, copy: tuple[int, int] = (12000, 30000), midturn: str = "off", focus: str = "",
                 pack: Callable[[], str] | None = None, copy_first: float = 0.0, handover: float = 0.0):
        self.name, self.conf, self.spec, self.accounts, self.channel = name, conf, spec, accounts, channel
        self.state, self.ledger, self.failures, self.cooldowns = state, ledger, failures, cooldowns
        self.idle_seconds, self.turn_timeout, self.log_dir, self.meters = idle_seconds, turn_timeout, log_dir, meters
        self.lock = threading.Lock()
        self.rp: RoomProcess | None = None
        self.procs: list[RoomProcess] = []        # each process the room made, its copies too, until it is over (_made, _up)
        self.busy = False
        self.reading = False                      # a turn's stream is being read: a new message folds
        self.queue: deque[Inbound] = deque()      # waiting for a process
        self.pending: deque[Inbound] = deque()    # written to stdin, not yet accepted
        self.inflight: list[Inbound] = []         # written since the last delivered result
        self.folds: list[Inbound] = []            # of those, folded into the result being read, marked (the fold rule's)
        self.took: dict[str, float] = {}          # of those, each one a replay carried, by id: its take-in time, its mark asked once
        self.carried: list[Inbound] = []          # folds a result ended without taking: Claude Code runs each as its next result,
                                                  # its own message there (never fold_check's), marked taken at its replay (_taken)
        self.waited: set[str] = set()             # ids queued behind a running turn, marked waiting: unmarked where each is written
        self.replays: list[str] = []              # the replays of the result being read, as the stream gives them
        self.last_active = time.time()
        self.last_human: float | None = ledger.last_received(name)   # survives a daemon restart
        self.seen: dict[str, Inbound] = {}        # by text, for the hook's metadata line
        self.answered: set[str] = set()           # sessions with at least one delivered reply
        self.last_reply = ""                      # the first line of the last reply, for a recap
        self.reply_for = ""                       # who the session that gave it was made for (_said_for)
        self.fresh_next: str | None = None        # a recap: the next turn starts a fresh session
        self.fresh_for = ""                       # who the session whose reply it carries was made for ("": none)
        self.card = Card()
        self.card_made: set[str] = set()          # who each session whose words are on the card was made for (_card_fits)
        self.turn_key = ""                        # the idempotency key of the result being produced
        self.turn_began = time.time()             # ... and when that key was made: what the turn did is read from then (shutdown)
        self.fast_state, self.fast_told = "", False   # fast_mode_state Claude Code last reported; a refusal said already
        self.to_open: dict[str, str] = {}         # path -> name: images, voice notes and videos sent in since the last result
        self.bounced = False                      # the unopened-file check bounced this result already
        self.silent_bounced = False               # the silent-ending check bounced this result already
        self.stub_bounced = False                 # the stub check bounced this result already
        self.note_bounced = False                 # the note check bounced this result already
        self.filing_bounced = False               # the filing check bounced this result already
        self.board_bounced = False                # the board check bounced this result already
        self.retired_bounced = False              # the retired-marks check bounced this result already
        self.paste_bounced = False                # the paste check turned back a send or a final of this result already
        self.sheet_bounced = False                # the sheet check turned back a send or a final of this result already
        self.said_bounced = False                 # the person and quote check turned back a send or a final of this result already
        self.fold_bounced = False                 # the fold check bounced this result already
        self.evidence = Evidence(on_call=self._ledger_call)   # every tool call of the turn and what it read
        self.answering: set[str] = set()                      # ids of the batch the turn answers
        self.stale = False                        # the settings changed mid-turn: the process closes at its end
        self.ran: RoomSpec | None = None          # the spec of the last process started
        self.out_of = ""                          # the pinned model every account is out of: the turn runs on rooms.toml's
        self.turning = False                      # a turn runs (_turn to its end in _run): busy without it is a compaction, a take-back or a start
        self.stopped = False                      # /stop: the running turn ends now and is never run again
        self.stops = 0                            # ... how many so far: a call still at work after its turn sees one (Yerkd.tool_text)
        self.halt = threading.Event()             # ... and a rerun's wait ends at once
        self.closing = False                      # the daemon is stopping (shutdown): nothing more starts or is written
        self.window, self.compact_at, self.compact_after, self.compact_within = compact   # idle_compact's and _ended's; a 0 is off
        self.context = ledger.last_context(str((SessionTable(state / "sessions.json").get(name) or {}).get("session_id") or ""))
        self.grown = True                         # the session grew since an idle compaction was last tried
        self.shortening = self.early = False      # a compaction holds the room; a message waiting on it has its card up
        self.precompact_within = precompact       # _ended's copy compaction, a share of the window; 0 is off
        self.fork: RoomProcess | None = None      # the copy being compacted off to the side (_precompact), at most one
        self.forked: float | None = None          # ... when it started (_fork_off), while `fork` is set; /status's `copy`
        self.runs = 0                             # bumped by anything that changes or replaces the live session: a copy
                                                  # taken before a bump is stale (Claude Code's own prefix_changed rule)
        self.copy_tail, self.copy_room = copy     # [session] copy_tail (chars) and copy_room (tokens under the line)
        self.ready: tuple[RoomProcess, Turn, float] | None = None   # a copy compacted while a turn ran: taken as it ends
        self.tail: list[dict[str, Any]] = []      # each exchange on the live session since the copy was made (_said)
        self.overtook = 0                         # the turns that ran on the live session since the copy was made
        self.dropped = ""                         # why the copy in flight was ended (_drop_fork), for its thread's line
        self.shrunk = False                       # the live session compacted since the copy was made: the copy is moot
        self.compact_line = " ".join(("/compact", *focus.split()))   # what a compaction sends: one line, the focus its argument
        self.midturn = midturn if midturn in MIDTURN[1:] else "off"   # the copy started mid-turn too (_midturn): log, on, else off
        self.midturn_said, self.midturn_at = False, 0   # ... at most once a turn, and the most a call of this turn started at
        self.midturn_of = ""                      # the key of the turn the copy in flight was made in, mid-turn ("": none)
        self.copy_first_at = copy_first           # a share of the window from which Yerk AI's own next turn waits for a copy
        self.first: tuple[str, float, RoomProcess | None] = ("", 0.0, None)   # (copy_first; 0 is off): its id, since when, which copy
        self.handover_at = handover               # a share of the window past which a turn of Yerk AI's own is asked to end (_hand_over)
        self.own = False                          # Yerk AI's own messages alone started the result being read
        self.handed: Inbound | None = None        # the line that asked it to end, until a result took it in
        self.handed_at = 0                        # ... and the size it was asked at, for that result's row
        self.ask_from = 0.0                       # the size from which the running turn is asked (_ask_from)
        self.rest: Inbound | None = None          # what goes on with it, its row written, until its reply is out (_rest)
        self.ask_next: Callable[[str, Inbound], None] | None = None   # that message's way to the head of the line (the daemon's workers)
        self.exited = threading.Event()           # clear while reap_idle or respec closes the process: _start waits for it,
        self.exited.set()                         # since the closing process holds its session's lock until it is gone
        self.cite: Callable[[str, float], str] | None = None   # a message's day-log cite (the daemon's), for a long tail
        self.told: Callable[[str, str], None] | None = None   # a line for the machine room (the daemon's alerted), each process's
        self.stopping: threading.Event | None = None   # set while yerkd itself stops (the daemon's), each process's: its end is a cut
        self.groups: Groups | None = None         # the rooms' memory groups (the daemon's), each process's: it starts in this room's
        self.pack = pack                          # a first message's recall pack, built at its write (the daemon's first_pack)
        self.packed: RoomProcess | None = None    # the process the pack was last written to: a rerun to it goes bare
        self.pack_msg: Inbound | None = None      # the message that carried it, until Claude Code takes it (_results)
        self.seeded: RoomProcess | None = None    # the process a moved room's seed was last written to: a rerun to it goes bare
        self.sides: list[tuple[float, str, str]] = []   # this session's side questions with their answers (aside), in memory alone

    def _ledger_call(self, call: dict[str, Any]) -> None:
        self.ledger.evidence(t=round(time.time(), 3), room=self.name, session_id=self.rp.session_id if self.rp else "",
                             turn=self.turn_key, tool=call["tool"], target=call["target"], chars=call["chars"],
                             tool_use_id=call.get("id"))

    def human_turn(self) -> bool:
        """A turn is running that answers a person (not only the harness's own messages)."""
        with self.lock:
            return self.busy and any(m.sender != HARNESS for m in [*self.inflight, *self.pending])

    def owner_turn(self) -> list[Inbound]:
        """The running turn's messages when it is the owner's own: it holds a message, and every one of them not the harness's
        is the owner's, read under the lock in one go; else none. What needs the owner's own turn (Yerkd.owner_said, an
        `owner_yes`) reads it, so a turn that holds a person's or a test webhook's message runs none of it, by construction:
        a person's message never folds into the owner's turn (joins), only the owner's into a person's (folds_into). In a room
        that answers anyone but the owner alone (config.owner_alone of its conf, read as who it answers is read) the turn must
        hold a message of the owner's too: one of the harness's messages alone there (a relay, a job's result, a person's ask
        run later by a harness turn) carries no yes the owner never gave. In the owner's own rooms it reads as it always has."""
        with self.lock:
            turn = list(self.inflight)
            if not turn or not all(m.sender == "owner" for m in turn if m.sender != HARNESS):
                return []
            return turn if owner_alone(self.name, self.conf) or any(m.sender == "owner" for m in turn) else []

    def current_ids(self) -> set[str]:
        """The ids of the messages this turn is answering (the topic hit leaves them out)."""
        with self.lock:
            return {m.id for m in [*self.inflight, *self.queue]} | self.answering

    def compact_now(self) -> str:
        """`yerk room compact ROOM`: the same /compact the overflow path sends, when no turn runs."""
        with self.lock:
            if self.busy:
                return "busy"
            if self._seeding():                   # the session --back returns to is left as it is
                return words.COMPACT_MOVING
            self.busy = self.shortening = True
        t = self._compact_held("asked")
        return "ok" if t.outcome in ("ok", "empty", "compacted") else t.outcome

    def idle_compact(self, now: float | None = None, asked: bool = False) -> bool:
        """The daemon's idle compaction (its reaper's minute): a room with no turn and nothing queued for `compact_after`
        seconds, whose session holds `compact_at` of its window or more, compacts in the background, so the next message finds
        it small instead of waiting minutes in its own turn for Claude Code's compaction. Once per growth: a try, kept or
        failed, waits for a turn to grow the session again. Never when its next run starts a fresh session. True: started.
        With the room's process alive a copy compacts (_fork_off), launched without fast mode, the room free, and is taken
        (_take), so nobody waits on it (seen live: held 150 s on its own session, a message 66 s
        in waited 84 s). With none alive to copy, a room whose next process runs with fast mode (usage credits) waits for a
        turn, and any other starts its process first, the room held for that start only (_idle_start).
        A room asked to move (`freshen`, yerk room freshen) copies whatever its session's size or its window while the ask may
        make a copy (_forcing), once per growth as any other; `asked`: the command's own try, now, however short the room's
        quiet. Never while a seed waits (seed.json), nor once who the room answers changed (its next run starts a new session)."""
        now = time.time() if now is None else now
        fresh = self.fresh_next or (self.state / "rooms" / self.name / "fresh-next").is_file() or self._seeding() or not self._answers_now()
        forced = self._forcing(now)
        with self.lock:
            sized = bool(self.window and self.compact_at and self.context >= self.compact_at * self.window)
            if (self.busy or self.queue or self.closing or fresh or not (self.grown or asked) or self.fork
                    or (not asked and now - self.last_active < self.compact_after) or not (sized or forced)):
                return False
            self.grown, idle, fast = False, (now - self.last_active) / 60, self._fast_next()
            why = f"idle {idle:.0f} min{' with fast mode on' if fast else ''}" if sized and not asked else MOVE_WHY
            if copy := fast or bool(self.rp and self.rp.alive()):
                self._fork_off(why)
                started = self.fork is not None
            else:
                self.busy = True                  # for its process's start only (_idle_start)
        if copy:
            if fast and not started:
                log.info("room %s: idle %.0f min at %d of its %d tokens with no process alive, and the next one runs with fast "
                         "mode, so the compaction waits for a turn", self.name, idle, self.context, self.window)
            return started
        log.info("room %s: idle %.0f min at %d of its %d tokens with no process alive, starting one to copy", self.name, idle,
                 self.context, self.window)
        threading.Thread(target=self._idle_start, args=(why,), name=f"compact-{self.name}", daemon=True).start()
        return True

    def _idle_start(self, why: str) -> None:
        """idle_compact with no process alive (a daemon restart): the room's process starts, the room held for that start
        only, then a copy compacts (_fork_off) and a message that came in meanwhile runs at once on the live session."""
        try:
            self._start(self._account())
        except Exception as e:
            log.warning("room %s: the idle compaction could not start the room's process (%s); not tried again before the next "
                        "turn", self.name, e)
        with self.lock:
            if not self.closing:
                self._fork_off(why)
            waiting = list(self.queue)
            self.busy = run = bool(waiting) and not self.closing
        if run:
            log.info("room %s: %d message(s) waited up to %.0f s for the room's process to start (idle), running now", self.name,
                     len(waiting), time.time() - min(m.received for m in waiting))
            threading.Thread(target=self._run, name=f"room-{self.name}", daemon=True).start()

    def _fast_next(self) -> bool:
        """Under the lock, whether the room's /compact would reach a process launched with fast mode: the live one's key,
        else the next one's, by the room's own /fast on and model as status.fast_shown reads them (spec() mints a token)."""
        if self.rp is not None and self.rp.alive():
            return fast_reaches(self.rp.spec)
        return fast_on(self.state, self.name) and str(override(self.state, self.name).get("model") or self.conf.get("model") or "") in FAST_MODELS

    def _ended(self) -> bool:
        """Under the lock, a turn ended with nothing queued: a session within `compact_within` of its window under Claude Code's
        own line (the window less RESERVE) compacts now, in the background as idle_compact does, not `compact_after` later, so
        the next message finds it small instead of waiting in its own turn for Claude Code's (seen live: a turn ended at about
        763,900 of 800,000 and the message 4 min 55 s later waited 2 min for one). Once per growth; never after /stop or the
        daemon's stop, nor when the next run starts a fresh session. True: started, the room kept busy.
        A turn that ends short of that but within `precompact_within` of the line compacts a copy instead (_precompact) and
        the room stays free: False (seen live: a turn ended 37,362 under its line of 767,000,
        and the message after it waited 126 s behind the 206 s compaction; earlier a turn had ended 61,754 under it with
        305 s of quiet after, time for a copy's compaction, then ledgered at a median 161 s). While a copy compacts, the
        turn-end compaction is the last resort: it waits for the copy as long as a turn still fits, `copy_room` or more
        under the line (seen live: it ran at 917,284, 49,716 under the line, and the message
        107 s later waited 14 s under its card)."""
        line = self.window - RESERVE
        if (self.closing or self.stopped or self.fresh_next or (self.state / "rooms" / self.name / "fresh-next").is_file()
                or self._seeding()):
            return False
        if not self.grown or not self.window or not self.compact_within or self.context < line - self.compact_within * self.window:
            if self.grown and self.window and self.precompact_within and self.context >= line - self.precompact_within * self.window:
                self._fork_off()
            elif self._forcing(time.time()):     # yerk room freshen: a copy now, whatever the session's size (_move)
                self._fork_off(MOVE_WHY)
            return False
        if self.fork is not None and line - self.context >= self.copy_room:
            log.info("room %s: a turn ended at %d of its %d tokens, Claude Code's line %d; a copy is compacting and a turn "
                     "still fits, so the session waits for it", self.name, self.context, self.window, line)
            return False
        self.grown, self.shortening = False, True
        log.info("room %s: a turn ended at %d of its %d tokens, Claude Code's line %d, compacting", self.name, self.context, self.window, line)
        threading.Thread(target=self._idle_compact, args=("end-of-turn",), name=f"compact-{self.name}", daemon=True).start()
        return True

    def _idle_compact(self, why: str = "idle") -> None:
        try:
            if (t := self._compact_held(why)).compacted is None:     # said once: no retry until a turn grows the session
                log.warning("room %s: the %s compaction did not compact (%s); not tried again before the next turn", self.name, why, t.outcome)
        except Exception as e:
            log.warning("room %s: the %s compaction failed (%s); not tried again before the next turn", self.name, why, e)

    def _made(self, spec: RoomSpec, account: Account, evidence: Evidence | None = None) -> RoomProcess:
        """Under the lock, a process of the room's, on its list from here until it is over (_up). Not started yet."""
        rp = RoomProcess(spec, account, self.state, ledger=self.ledger, failures=self.failures, evidence=evidence,
                         log=self.log_dir / f"{self.name}.jsonl" if self.log_dir else None, meters=self.meters.seen if self.meters else None,
                         told=self.told, stopping=self.stopping, groups=self.groups)
        self.procs = [*self._up(), rp]
        return rp

    def _up(self) -> list[RoomProcess]:
        """Under the lock, the room's processes that are up or can still come up, its copies among them. One that is over
        (RoomProcess.over) leaves the list here: as the next one is made, as a respec asks for it, at the reaper's next minute."""
        self.procs = [rp for rp in self.procs if not rp.over()]
        return self.procs

    def _fork_off(self, why: str = "a turn ended", at: int | None = None) -> None:
        """Under the lock, a turn ended in the copy's band (_ended): the room's session copied (--fork-session) and compacted
        off to the side, on the live process's own spec and account, so the copy's requests read the prompt cache the live
        session warmed and its one hook (SessionStart compact: the recall pack again, on an old start) answers as the room's. One copy
        per growth: none while one compacts or waits to be taken; never without a live process to copy from. A quiet room's
        idle compaction comes here too (idle_compact), `why` saying so in the line, and a turn mid-turn (_midturn), `at`
        the size its call started at, for the line, which else gives the last turn's end."""
        if self.fork is not None or self.ready is not None or not (self.rp and self.rp.alive()) or self._seeding():
            return
        live, self.tail, self.overtook, self.dropped, self.shrunk, self.midturn_of = self.rp, [], 0, "", False, ""
        rp = self._made(replace(live.spec, fast=False), live.account)                 # never fast: credits
        rp.session_id = str(uuid.uuid4())         # its own from here, before its thread starts it: who reads `fork` finds which copy
        self.fork, self.forked = rp, time.time()
        n = self.context if at is None else at
        log.info("room %s: %s at %d of its %d tokens, %d under Claude Code's line, compacting a copy", self.name, why,
                 n, self.window, self.window - RESERVE - n)
        threading.Thread(target=self._precompact, args=(rp, self.runs), name=f"precompact-{self.name}", daemon=True).start()
        if why == MOVE_WHY:                       # a copy the ask made: the mark counts it, with its time (_forcing)
            self._tried(self.forked)

    def _precompact(self, rp: RoomProcess, runs: int) -> None:
        """The copy's /compact, the room free meanwhile: a turn that starts runs on the live session and the copy goes on.
        Compacted, it is taken in one step under the lock (_take) at once when no turn runs, else held (`ready`) and taken
        as the running turn ends, before a message waiting runs (_run). Dropped, its transcript copy with it, when its own
        compaction failed, when a change ended it (`runs`: a settings change, /new, a held compaction, the daemon's stop;
        _drop_fork), or when the next run starts a fresh session; the next turn's end may copy again. The live session never
        waits on it (seen live: a message within a minute of each answer dropped nine copies in a row
        while a copy took about two minutes, and the tenth turn's end compacted the live session with the room held)."""
        started, t, why = time.time(), None, ""
        try:
            rp.start(fork=True)
            t = rp.read_turn(rp.send(self.compact_line), self.turn_timeout, record=False)
            if t.compacted is not None:           # asked here, the copy idle and the room free; _take holds the lock
                t.context = rp.size() or t.context
        except Exception as e:
            why = f"its compaction failed: {e}"
        took = None
        with self.lock:
            ok = t is not None and t.compacted is not None and t.outcome in ("ok", "empty")
            why = next((w for w, hit in ((self.dropped or "a change ended it", self.runs != runs or self.fork is not rp),
                                         (why or f"its compaction failed ({t.outcome if t else 'no turn'})", not ok)) if hit), "")
            why = why or self._stale(rp)
            if self.fork is rp:
                self.fork = self.forked = None
                if why:
                    self.tail, self.overtook, self.midturn_of = [], 0, ""
            if not why and t is not None:
                if self.busy or self.queue:
                    self.ready = (rp, t, started)     # _run takes it as the running turn ends
                else:
                    took = self._take(rp, t, started)
        if why or t is None:
            self._dropped(rp, t, started, why)
        elif took:
            self._took(*took)
        else:
            log.info("room %s: compacted on a copy in %.0f s while a turn runs; taken as it ends", self.name, time.time() - started)

    def _stale(self, rp: RoomProcess) -> str:
        """Under the lock, why a compacted copy cannot become the room's session ("" when it can): the daemon is stopping,
        the next run starts a fresh session, a turn's run started one (the room's bound session is no longer the one it
        copied), or the live session compacted meanwhile (Claude Code's own inside a turn, or the overflow path's)."""
        origin = str(rp.fork_of or "")
        bound = str((SessionTable(self.state / "sessions.json").get(self.name) or {}).get("session_id") or "")
        return next((w for w, hit in (("the daemon is stopping", self.closing),
                                      ("the next run starts a fresh session", bool(self.fresh_next or (self.state / "rooms" / self.name / "fresh-next").is_file()
                                                                                   or self._seeding())),
                                      ("a turn started a fresh session", bound != (Path(origin).stem if origin.endswith(".jsonl") else origin)),
                                      ("the live session compacted meanwhile", self.shrunk)) if hit), "")

    def _take(self, rp: RoomProcess, t: Turn, started: float) -> tuple[Any, ...]:
        """Under the lock, a compacted copy becomes the room's session in one step, no model call made (adopt: bound, the
        room's process from here); what the live session said since it was made waits for the copy's first message, once,
        in the room's folder (`copy-tail`: a restart before that message keeps it). Where fast mode reaches the spec the room
        last ran (`ran`; spec() mints a new token) the copy, launched without it, ends between turns as an idle process does,
        and the next message resumes its session on a process launched with it (_start). The rest is _took's, unlocked.
        A room asked to move (`freshen`) is moved instead when the copy holds its summary (_move)."""
        if self._marked() and (moving := self._move(rp, t, started)) is not None:
            return moving
        rp.evidence = self.evidence
        rp.adopt()
        old, self.rp, self.ready = self.rp, rp, None
        before, self.context, self.grown, self.last_active = self.context, t.context or self.context, False, time.time()
        tail, turns = self._tail(), self.overtook
        self.tail, self.overtook, self.midturn_of = [], 0, ""
        path = self.state / "rooms" / self.name / "copy-tail"
        if tail:
            path.parent.mkdir(parents=True, exist_ok=True)
            write_private(path, json.dumps({"session_id": rp.session_id, "text": tail}))
        else:
            path.unlink(missing_ok=True)
        self._owe_pack(rp.session_id)             # the copy's first message carries the pack, on a start without one
        if end := self.ran is not None and fast_reaches(self.ran):   # last, as the idle close: nothing that can fail
            self.rp = None                        # stands between this and the close (_took), and _start waits for it:
            self.exited.clear()                   # the copy holds its session's lock
        return rp, t, started, old, before, turns, len(tail), end

    def _took(self, rp: RoomProcess, t: Turn, started: float, old: RoomProcess | None, before: int, turns: int, tail: int, end: bool,
              moved_with: int | None = None) -> None:
        """A take's row and line: how long the compaction took, how long it waited for a turn, how many turns overtook the
        copy and the tail's size; the old process closed off the room's path, so a message waiting never waits on it.
        `moved_with`: the summary's characters of a copy the room moved from (_move), its row's note "copy moved:"; the copy
        ends with its transcript kept, the old process closes as here."""
        took, waited = (t.ended or time.time()) - started, time.time() - (t.ended or time.time())
        t.outcome = "compacted"
        if moved_with is not None:
            origin = str(rp.fork_of or "")
            try:
                rp.record(t, note=f"copy moved: compacted in {took:.0f} s, summary {moved_with} chars, {turns} turn(s) overtook it, "
                                  f"tail {tail} chars")
                log.info("room %s: compacted on a copy in %.0f s and moved: the next message starts a new session seeded with the "
                         "copy's summary (%d chars); session %s and the copy %s kept on disk; %d turn(s) overtook it, the tail %d chars",
                         self.name, took, moved_with, Path(origin).stem if origin.endswith(".jsonl") else origin, rp.session_id, turns, tail)
            finally:
                if old and old is not rp:
                    threading.Thread(target=self._old_gone, args=(old,), name=f"precompact-old-{self.name}", daemon=True).start()
                threading.Thread(target=rp.retire, name=f"precompact-end-{self.name}", daemon=True).start()
            return
        try:
            rp.record(t, note=f"copy taken: compacted in {took:.0f} s, taken {waited:.0f} s later, {turns} turn(s) overtook it, "
                              f"tail {tail} chars")     # the copy's row, its size after: the room's session from here
            log.info("room %s: compacted on a copy in %.0f s, %d to %d tokens, session %s now the room's (was %s), taken %.0f s "
                     "later; %d turn(s) overtook it, the tail %d chars", self.name, took, before, self.context, rp.session_id,
                     old.session_id if old else "closed", waited, turns, tail)
            if old and old is not rp:
                threading.Thread(target=old.close, name=f"precompact-old-{self.name}", daemon=True).start()
        finally:                                  # a row or a thread that failed costs its turn, never the room: the copy
            if end:                               # still ends and its session's lock is freed
                try:
                    rp.close()
                finally:
                    self.exited.set()
                log.info("room %s: the copy runs without fast mode, so it is closed; the next message resumes it with fast mode", self.name)

    def _old_gone(self, old: RoomProcess) -> None:
        """A moved room's old process closed off the room's path, then `exited` set: the session table still names its session
        (a restart, `--back`), so a start waits for the lock it holds (_move, _start)."""
        try:
            old.close()
        finally:
            self.exited.set()

    def gone(self, before: list[RoomProcess], wait: float = 60.0) -> bool:
        """Whether every process of `before`, the list a respec was given, is over (RoomProcess.over): waited for `wait` seconds at
        most, whoever ends it and for whatever reason. One the room made since is none of them and is not waited for."""
        end = time.monotonic() + wait
        while not all(rp.over() for rp in before):
            if time.monotonic() >= end:
                return False
            time.sleep(0.02)
        return True

    def _dropped(self, rp: RoomProcess, t: Turn | None, started: float, why: str) -> None:
        """A copy the room did not take: ended, its transcript copy removed, the line and (when its /compact ran, the daemon
        not stopping) the row say why."""
        rp.discard()
        log.info("room %s: the compaction on a copy is dropped after %.0f s: %s", self.name, time.time() - started, why)
        if t is not None and not self.closing:
            t.outcome = "dropped"
            rp.record(t, note=f"copy dropped after {time.time() - started:.0f} s: {why}")

    def _drop_fork(self, why: str) -> None:
        """Under the lock, the live session is about to change (a settings change, /new, a held compaction, the daemon's
        stop): a copy being compacted, or one compacted and waiting for the running turn's end, is stale from here, so it
        ends now (a running one's thread drops it, saying `why`) instead of finishing a summary nobody takes. A turn that
        starts is no change: it runs on the live session and the copy goes on (_precompact)."""
        self.runs += 1
        if (rp := self.fork) is not None:
            self.fork, self.forked, self.dropped = None, None, why
            threading.Thread(target=rp.end_now, name=f"precompact-end-{self.name}", daemon=True).start()
        if (ready := self.ready) is not None:
            self.ready = None
            threading.Thread(target=self._dropped, args=(ready[0], ready[1], ready[2], why), name=f"precompact-end-{self.name}",
                             daemon=True).start()
        self.tail, self.overtook, self.midturn_of = [], 0, ""

    def _said(self, covered: list[Inbound], reply: str, at: float) -> None:
        """Under the lock, a result delivered on the live session while a copy compacts or waits to be taken: its exchange,
        for the copy's tail; `ran`: the turn the copy was made in, mid-turn (_midturn), which the copy holds cut off."""
        if (self.fork is not None or self.ready is not None) and covered:
            self.tail.append({"messages": [(m.id, m.sender, m.received, m.text) for m in covered if m.text or not goes(m)], "at": at, "reply": reply,
                              "ran": bool(self.midturn_of) and self.midturn_of == self.turn_key})

    def _tail(self) -> str:
        """Under the lock, what the live session said since the copy was made, as the copy's first message carries it: one
        heading (TAIL_HEAD), then each message and the room's reply with their times, word for word from the room's own
        record. Past `copy_tail` chars the newest exchanges stay whole and the oldest are named by their day-log lines
        (the daemon's cite), else by their times. "" when no turn overtook the copy. A copy made mid-turn (_midturn) has
        the turn it was made in first, under TAIL_RAN and whole whatever its size, counted against `copy_tail`: the copy
        holds that turn cut off, under a summary that says to pick it up, so its reply is what says it was answered."""
        def at(x: float) -> str:
            return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(x))

        def whole(x: dict[str, Any]) -> str:
            return "\n".join([*([TAIL_RAN] if x.get("ran") else []), *(f"[{at(w)}] {who}: {text}" for _, who, w, text in x["messages"]),
                              f"[{at(x['at'])}] the room: {x['reply']}"])
        if not self.tail:
            return ""
        ran = [whole(x) for x in self.tail[:1] if x.get("ran")]   # never cut: the cut starts at the exchange after it
        kept: list[str] = []
        size = len(TAIL_HEAD) + sum(len(x) + 2 for x in ran)
        for x in reversed(self.tail[len(ran):]):
            part = whole(x)
            if kept and size + len(part) + 2 > self.copy_tail:
                break
            kept.insert(0, part)
            size += len(part) + 2
        cut = self.tail[len(ran):len(self.tail) - len(kept)]
        named = [f"- [{at(w)}] {who}: {(self.cite(mid, w) if self.cite else '') or 'in the day log at that time'}"
                 for x in cut for mid, who, w, _ in x["messages"]]
        return "\n\n".join([TAIL_HEAD, *ran, *(["\n".join([TAIL_CUT, *named])] if named else []), *kept])

    def _due(self) -> tuple[RoomProcess, Turn, float] | None:
        """Under the lock, at a turn's end: the copy that compacted while it ran (`ready`), taken off it."""
        due, self.ready = self.ready, None
        return due

    def _marked(self) -> bool:
        """`yerk room freshen ROOM` stands (<room>/freshen): the room's next compacted copy is moved, not adopted (_move)."""
        return (self.state / "rooms" / self.name / "freshen").is_file()

    def _mark(self) -> dict[str, Any]:
        """The mark as read: the ask's time (`asked`), the copies made for it (`tries`) and the last one's time (`last`); {} with
        none, zeros for one that does not read."""
        try:
            held = json.loads((self.state / "rooms" / self.name / "freshen").read_text())
            return {"asked": float(held.get("asked") or 0), "tries": int(held.get("tries") or 0), "last": float(held.get("last") or 0)}
        except OSError:
            return {}
        except (ArithmeticError, AttributeError, TypeError, ValueError):   # no object, or a value that is no number: never a raise
            return {"asked": 0.0, "tries": 0, "last": 0.0}

    def _forcing(self, now: float) -> bool:
        """The mark may make a copy the room's own rules would not make now: fewer than MOVE_TRIES made for it, the last
        MOVE_RETRY_S or more before `now`. Past that it stands and forces nothing: the room copies by its own rules."""
        return bool(mark := self._mark()) and mark["tries"] < MOVE_TRIES and now - mark["last"] >= MOVE_RETRY_S

    def _tried(self, at: float | None) -> None:
        """Under the lock, a copy made for the ask (_fork_off, MOVE_WHY): the mark counts it, with its time."""
        if mark := self._mark():
            try:
                write_private(self.state / "rooms" / self.name / "freshen", json.dumps({**mark, "tries": mark["tries"] + 1, "last": at}))
            except OSError as e:
                log.warning("room %s: the mark could not count the copy made for the move (%s)", self.name, e)

    def _seeding(self) -> bool:
        """A moved room's seed waits for its fresh session (<room>/seed.json, one that reads): no copy is made, as with fresh-next."""
        return bool(self._held_seed())

    def _held_seed(self) -> dict[str, Any]:
        """seed.json as read, {} with none."""
        with contextlib.suppress(OSError, ValueError):
            if isinstance(held := json.loads((self.state / "rooms" / self.name / "seed.json").read_text()), dict):
                return held
        return {}

    def _seed_now(self, *made_for: str) -> dict[str, Any]:
        """seed.json as read while the room answers who it was moved under (its `audience`; none on file, as from before
        audiences: the owner's room alone, engine.answers), and so does the session it would ride (`made_for`: the live
        process's spec, fixed at its start, never the conf read again), {} otherwise: only then is it named (_seed_to) and
        given (_seed_due), and only then does it make a fresh start due (_seed_fresh)."""
        held = self._held_seed()
        return held if held and all(answers(str(held.get("audience") or ""), a) for a in (audience(self.name, self.conf), *made_for)) else {}

    def _move(self, rp: RoomProcess, t: Turn, started: float) -> tuple[Any, ...] | None:
        """Under the lock, a compacted copy of a room asked to move (`freshen`) whose session began on a start with the pack in
        it: nothing is adopted. The copy's summary and the room's last reply before it (context.summary_of, from the copy's
        transcript) and the tail are kept for a fresh session's first message (seed.json, whose standing makes the next run
        fresh: _seed_fresh), the way back written before it (moved.json), then the mark goes. The session table still names the old
        session, so a restart here resumes nothing new. None: taken as ever, when the copy holds no summary (the mark kept for
        the next copy) or when the session it copies took a start without a pack since (nothing to move: the mark goes)."""
        folder, origin = self.state / "rooms" / self.name, str(rp.fork_of or "")
        sid = Path(origin).stem if origin.endswith(".jsonl") else origin
        if packless(folder / STARTS / f"{sid}.md"):
            (folder / "freshen").unlink(missing_ok=True)
            log.info("room %s: asked to move, but session %s began on a start without a pack: nothing to move, the copy is taken", self.name, sid)
            return None
        copied = rp.copied()
        summary, last = summary_of(copied, since=started)    # this copy's own compaction, never an older one in its file
        if not summary:
            log.info("room %s: asked to move, but the copy %s holds no summary to seed a new session with: taken as ever, the move "
                     "waits for the next copy", self.name, rp.session_id)
            return None
        tail, turns, now, wrote = self._tail(), self.overtook, time.time(), []
        with contextlib.suppress(OSError, ValueError, AttributeError):    # a tail still owed to the session it moves from, first
            if str((owed := json.loads((folder / "copy-tail").read_text())).get("session_id")) == sid and owed.get("text"):
                tail = "\n\n".join(x for x in (str(owed["text"]), tail) if x)
        try:                                      # the way back first: a death between the two leaves a record the next copy's
            for name, rec in (("moved.json", {"from": sid, "from_transcript": origin if origin.endswith(".jsonl") else   # move
                                              str(rp.projects / f"{sid}.jsonl"), "from_account": rp.account.name,       # writes
                                              "copy": rp.session_id, "copy_transcript": str(copied), "to": "", "at": now,
                                              "from_audience": rp.spec.audience}),    # the copy's: start() copies a session made for it alone
                              ("seed.json", {"from": sid, "copy": rp.session_id, "copy_transcript": str(copied),
                                             "summary": summary, "last_reply": last, "tail": tail, "made": now,
                                             "audience": rp.spec.audience})):
                write_private(folder / name, json.dumps(rec))
                wrote.append(name)
            (folder / "freshen").unlink(missing_ok=True)
        except OSError as e:                      # never raised out of a take: not moved, no file of it left, the copy taken
            for name in wrote:                    # as ever and the mark kept for a later copy (_forcing)
                with contextlib.suppress(OSError):
                    (folder / name).unlink(missing_ok=True)
            log.warning("room %s: asked to move, but the move could not be written (%s): the copy %s is taken as ever, the mark "
                        "stands", self.name, e, rp.session_id)
            return None
        self.tail, self.overtook, self.midturn_of = [], 0, ""
        old, self.rp, self.ready = self.rp, None, None
        before, self.context, self.grown, self.last_active = self.context, 0, False, now
        if old:                                   # last, as the idle close: the room stays bound to the old session, whose
            self.exited.clear()                   # lock its closing process holds, and a start waits for it (_took, _start)
        return rp, t, started, old, before, turns, len(tail), False, memory.chars(summary)

    def _seed_fresh(self) -> bool:
        """A seed waits (seed.json) and names no session the room is bound to (`to`): the run starts a fresh session, as a recap does.
        One moved under another audience than the room's is never given (_seed_now): it goes, as a change's drop takes it (CARRY)."""
        if not (held := self._held_seed()):
            return False
        if not self._seed_now():
            (self.state / "rooms" / self.name / "seed.json").unlink(missing_ok=True)
            log.info("room %s: a seed moved under another audience than the room's goes unread", self.name)
            return False
        bound = str((SessionTable(self.state / "sessions.json").get(self.name) or {}).get("session_id") or "")
        return not bound or str(held.get("to") or "") != bound

    def _seed_to(self, sid: str) -> None:
        """A fresh session started while a seed waits: seed.json and moved.json name it (`to`), so a restart resumes it, owed."""
        folder = self.state / "rooms" / self.name
        if not self.rp or not self._seed_now(self.rp.spec.audience):
            return
        (folder / "freshen").unlink(missing_ok=True)      # the move is made: a mark left by a failure between its writes goes
        for name in ("seed.json", "moved.json"):
            with contextlib.suppress(OSError, ValueError):
                if isinstance(rec := json.loads((folder / name).read_text()), dict):
                    write_private(folder / name, json.dumps({**rec, "to": sid}))

    def _seed_due(self) -> tuple[str, str, dict[str, int]] | None:
        """The seed (SEED_HEAD, the summary as written, SEED_LAST and the last reply as written, or SEED_NO_LAST) and the tail
        for the live process's next first message, with their sizes, while seed.json names its session (`to`) and the seed
        was not written to this process yet: a rerun to the same process goes bare, a new process for the session writes it
        again while seed.json stands. None when none is owed."""
        assert self.rp
        held = self._seed_now(self.rp.spec.audience)
        if not held or str(held.get("to") or "") != self.rp.session_id or self.seeded is self.rp:
            return None
        if self._carried(kept_seed(self.state, self.name, self.rp.session_id)):
            return None                           # the session holds it already (a death, a failed turn): never twice
        summary, last, tail = str(held.get("summary") or ""), str(held.get("last_reply") or ""), str(held.get("tail") or "")
        text = "\n\n".join([SEED_HEAD, summary, *([SEED_LAST, last] if last else [SEED_NO_LAST])])
        return text, tail, {"summary": memory.chars(summary), "last_reply": memory.chars(last), "tail": memory.chars(tail)}

    def _seed_given(self, text: str, sizes: dict[str, int]) -> None:
        """Under the lock, before a message is written with the seed ahead of it: kept for the session beside its kept start (<id>.seed,
        0600, pruned with it), its UTF-8 bytes exactly, so the prompt hook takes it off; recorded as an event of its own, sizes
        only. Never given to the evidence: a compaction's summary is not today's."""
        assert self.rp
        self.seeded = self.rp
        write_private(self.state / "rooms" / self.name / STARTS / f"{self.rp.session_id}{SEED_KEPT}", text.encode("utf-8", "replace"))
        record(self.state, self.name, "seed", self.rp.session_id, sizes, "")

    def _seed_taken(self, sid: str) -> None:
        """Session `sid` answered a turn (_results): a seed that names it (`to`) is owed no more, so seed.json goes, the move's
        `since` written first (_since); one that could not be written keeps the seed owed to the next answer."""
        if str(self._held_seed().get("to") or "") == sid and self._since():
            with contextlib.suppress(OSError):    # one that cannot go now goes at the next answer: never a raise ahead of the reply
                (self.state / "rooms" / self.name / "seed.json").unlink(missing_ok=True)

    def _since(self) -> bool:
        """moved.json's `since`, written once: the time the room left the session it moved from for good (its seeded session's
        first answer, or /new while the seed waits), from which the way back's days run (context.moved). False: not written."""
        path = self.state / "rooms" / self.name / "moved.json"
        try:
            rec = json.loads(path.read_text())
        except (OSError, ValueError):
            return True                           # no record that reads: nothing to date
        if isinstance(rec, dict) and not rec.get("since") and not rec.get("back"):
            try:
                write_private(path, json.dumps({**rec, "since": time.time()}))
            except OSError as e:
                log.warning("room %s: the move's record could not take the time it left its old session (%s)", self.name, e)
                return False
        return True

    def _owe_pack(self, sid: str) -> None:
        """Session `sid` is owed the recall pack ahead of its next message when its kept start is one without a pack
        (context.packless): `pack-owed` in the room's folder names it, so a restart before that message keeps it owed, until
        Claude Code has taken the message that carried it (_results). An old start's session is owed none."""
        path = self.state / "rooms" / self.name / "pack-owed"
        if sid and packless(self.state / "rooms" / self.name / STARTS / f"{sid}.md"):
            write_private(path, json.dumps({"session_id": sid}))
        else:
            path.unlink(missing_ok=True)

    def _pack_due(self) -> str | None:
        """The recall pack for the live process's next first message, built now (the daemon's, the turn in flight's own lines
        left out), while its session is owed one and the pack was not written to this process yet: a rerun to the same process
        goes bare, a new process for the session writes it again while the mark stands. None when none is owed; a mark for
        another session is stale (a fresh start, /new) and goes."""
        assert self.rp
        path, sid = self.state / "rooms" / self.name / "pack-owed", self.rp.session_id
        try:
            owed = str(json.loads(path.read_text()).get("session_id") or "")
        except (OSError, ValueError, AttributeError):
            return None
        if owed != sid:
            path.unlink(missing_ok=True)
            return None
        if self.pack is None or self.packed is self.rp:
            return None
        if self._carried(kept_pack(self.state, self.name, sid)):   # taken before a daemon death, its receipt never read
            self._pack_taken(sid)
            return None
        return self.pack()

    def _carried(self, kept: str) -> bool:
        """A kept pack or seed (`kept`, "" for none written yet) is in a user row of the live process's session transcript
        already (context.carried): Claude Code took it before a daemon death and the room never read its receipt."""
        assert self.rp
        if not kept:
            return False
        arg = str(self.rp.resume_arg or "")
        return carried(Path(arg) if arg.endswith(".jsonl") else self.rp.projects / f"{self.rp.session_id}.jsonl", kept)

    def _pack_given(self, msg: Inbound, text: str) -> None:
        """Under the lock, before `msg` is written with the pack ahead of it: kept for the session beside its kept start (<id>.pack,
        0600, pruned with it: engine.kept_start), its UTF-8 bytes exactly, given to the evidence and recorded as a first message's
        (hooks.record). First, since the prompt hook takes the pack off the prompt by that file as soon as Claude Code reads it."""
        assert self.rp
        self.packed, self.pack_msg = self.rp, msg
        if text:
            write_private(self.state / "rooms" / self.name / STARTS / f"{self.rp.session_id}{PACK_KEPT}", text.encode("utf-8", "replace"))
            self.evidence.give(text)
            record(self.state, self.name, "first_message", self.rp.session_id, {PACK: memory.chars(text)}, text)

    def _pack_taken(self, sid: str) -> None:
        """Claude Code took the message that carried session `sid`'s pack (the room's proof of receipt): its mark goes."""
        path = self.state / "rooms" / self.name / "pack-owed"
        with contextlib.suppress(OSError, ValueError, AttributeError):
            if str(json.loads(path.read_text()).get("session_id") or "") == sid:
                path.unlink(missing_ok=True)

    def _tail_for(self, sid: str) -> tuple[str, Path] | None:
        """The tail a taken copy's first message carries (_take), for session `sid`; a file for another session is stale (a
        fresh start, /new) and goes, but one owed to the session a standing move left, set aside for its way back (back-tail)."""
        path = self.state / "rooms" / self.name / "copy-tail"
        try:
            held = json.loads(path.read_text())
        except (OSError, ValueError):
            return None
        if str(held.get("session_id")) != sid or not held.get("text"):
            rec = moved(self.state, self.name)    # owed to the session a standing move left: kept for its way back (back)
            if held.get("text") and rec.get("stands") and str(held.get("session_id")) == str(rec.get("from") or ""):
                path.replace(path.with_name("back-tail"))
            else:
                path.unlink(missing_ok=True)
            return None
        return str(held["text"]), path

    def _compact_held(self, why: str) -> Turn:
        """/compact in the room's session (resumed when its process is gone) while the caller holds the room busy. A message
        that came in meanwhile was queued, its card up from then (submit): it runs right after, and its wait is logged."""
        started = time.time()
        try:
            with self.lock:
                alive = self.rp is not None and self.rp.alive()
                self._drop_fork(f"the {why} compaction of the live session started")
            if not alive and not self._answers_now():    # no session of who it answers now to compact: its next run starts one
                return Turn(started, outcome="fresh")
            if not alive:
                self._start(self._account())
            t = self._slash_compact()
            before, self.context = self.context, t.context or self.context
            log.info("room %s: compact (%s) ended %s in %.0f s, %d to %d tokens", self.name, why, t.outcome, time.time() - started, before, self.context)
            return t
        finally:
            with self.lock:
                waiting, self.last_active, self.shortening = list(self.queue), time.time(), False
                self.busy = run = bool(waiting) and not self.closing
            if run:
                log.info("room %s: %d message(s) waited up to %.0f s for the compaction (%s), running now", self.name, len(waiting),
                         self.last_active - min(m.received for m in waiting), why)
                threading.Thread(target=self._run, name=f"room-{self.name}", daemon=True).start()

    # called by the channel adapter
    def idle_reason(self, seconds: float, now: float | None = None) -> str:
        """Why the room is not idle for a relay ("" when it is): a turn running, or a human message
        in the last `seconds`."""
        now = time.time() if now is None else now
        with self.lock:
            if self.busy or self.queue:
                return "a turn was running"
            if self.last_human is not None and now - self.last_human < seconds:
                return f"a human message {now - self.last_human:.0f} s ago (under {seconds:g} s)"
        return ""

    def copy_first(self, mid: str, now: float | None = None) -> str:
        """Why Yerk AI's own next turn (`mid`: a note, a watch's finding, a worker's report) waits, "" when it starts: the session
        holds `copy_first_at` of its window or more and a copy of it compacts or waits to be taken, so the turn runs on the small
        session that copy becomes. With no copy yet, in a session a turn grew since its last compaction, the copy starts here
        (_fork_off; with no process alive to copy, the room's starts first, the room held for that start alone: _idle_start). Asked
        by the pump, which holds those turns, with the room idle (Workers.copying): nobody waits for one, and each that runs while a
        copy compacts grows the live session (seen live: ten in 73 s took it from 878,889 to 942,184, nearer Claude Code's line than
        `copy_room`, so the copy was dropped after 77 s and the session compacted with the room held, a message waiting 75 s). A
        person's message never comes here: it runs at once (submit), the copy goes on, and the turn that waits comes after it. One
        copy for one turn and COPY_FIRST_MOST seconds at most: past that, or once its copy failed or was dropped, the turn starts
        on the live session."""
        if not self.copy_first_at or not self.window or self.context < self.copy_first_at * self.window:
            return ""
        now, waits, start = time.time() if now is None else now, "a copy of its session compacts first", False
        fresh = bool(self.fresh_next or (self.state / "rooms" / self.name / "fresh-next").is_file() or self._seeding() or not self._answers_now())
        with self.lock:
            if self.busy or self.queue:           # a message that came since the pump looked
                return "a turn was running"
            copy = self.fork or (self.ready[0] if self.ready else None)
            who, since, its = self.first
            if who == mid:
                if (its_own := copy is not None and (its is None or copy is its)) and now - since < COPY_FIRST_MOST:
                    self.first = (mid, since, copy)
                    return waits
                log.info("room %s: %s waited %.0f s for a copy and starts on the live session: %s", self.name, mid, now - since,
                         "the copy is not done" if its_own else "the copy was taken" if its and its is self.rp else "the copy failed or was dropped")
                return ""
            if copy is None and (self.closing or fresh or not self.grown):
                return ""
            if copy is None and self.rp and self.rp.alive():
                self._fork_off(COPY_FIRST)
                copy = self.fork
            elif copy is None and not self._fast_next():      # a process with fast mode runs on credits: none for a copy (idle_compact)
                self.busy = start = True          # for its process's start only (_idle_start)
            if copy is None and not start:
                return ""
            self.first = (mid, now, copy)
            log.info("room %s: %s, a turn of Yerk AI's own, waits for %s, the session at %d of its %d tokens", self.name, mid,
                     "the process to copy" if start else "the copy that compacts", self.context, self.window)
        if start:
            threading.Thread(target=self._idle_start, args=(COPY_FIRST,), name=f"compact-{self.name}", daemon=True).start()
        return waits

    def submit(self, msg: Inbound) -> str:
        with self.lock:
            if self.closing:                      # the daemon is stopping (shutdown): no card, no turn. Its row stays open and the
                return "closing"                  # next start runs it; a card posted now outlived the process (2026-12-15)
            msg.prev_human = self.last_human
            if msg.sender != HARNESS:
                self.last_human = msg.received
            self.seen[msg.text.strip()] = msg
            while len(self.seen) > 200:
                self.seen.pop(next(iter(self.seen)))
            if self.reading and self.rp and self.rp.alive() and not any(key(m) == key(msg) for m in self.queue) and not msg.alone \
                    and folds_into(msg, self.inflight) and answers(self.rp.spec.audience, audience(self.name, self.conf)):   # never
                # past a waiting message of its own sender, never into a session made for others
                self._write(msg, folded=True)
                self.ledger.inbound_set(msg.id, state="running", folded=1, attempts=msg.attempt + 1, cut_turn=None)
                return "folded"
            self.queue.append(msg)
            if self.shortening and not self.early:   # waiting on a compaction: its card says so from now, its turn takes it over
                self.early = True
                self._new_card(words.COMPACTING)
            if not (queued := self.busy):
                self.busy = True
        if queued:
            self._wait_mark(msg)
            return "queued"
        threading.Thread(target=self._run, name=f"room-{self.name}", daemon=True).start()
        return "started"

    def _wait_mark(self, msg: Inbound) -> None:
        """A message queued behind a running turn is marked waiting (outside the lock), then kept in `waited` for the write
        that takes the mark off (_unwait). Written already in that gap, it is unmarked here, so the mark is never asked off
        before it was asked on. The harness's own messages have no post to mark."""
        if msg.sender == HARNESS:
            return
        self._sign("waiting", [msg.id])
        with self.lock:
            if still := any(m is msg for m in self.queue):
                self.waited.add(msg.id)
        if not still:
            self._sign("unwait", [msg.id])

    def _unwait(self, written: list[Inbound]) -> None:
        """The waiting mark off each message just written (its own turn's batch, the drain) or ended unwritten (_end); the room's
        thread, outside the lock."""
        with self.lock:
            ids = [m.id for m in written if m.id in self.waited]
            self.waited.difference_update(ids)
        self._sign("unwait", ids)

    def _sign(self, how: str, ids: list[str]) -> None:
        """A mark on each message's own post (Channel.taken, waiting, unwait): best effort, never inside the room's lock, and
        never holding a turn: a channel that fails it is logged and the turn goes on."""
        for mid in ids:
            try:
                getattr(self.channel, how)(self.name, mid)
            except Exception as e:
                log.warning("room %s: the %s mark on message %s was not asked: %s", self.name, how, mid, e)

    def revise(self, message_id: str, text: str) -> bool:
        """An edit of a message still waiting for its turn: it runs as edited, the line on its cut reply kept. False once written."""
        with self.lock:
            for m in self.queue:
                if m.id == message_id:
                    m.text = text = "".join([hidden.out(text), *(told for _, told, _ in m.cut)])
                    self.seen[text.strip()] = m
                    return True
        return False

    def withdraw(self, message_id: str) -> bool:
        """A message deleted while still waiting for its turn never runs. False once written."""
        with self.lock:
            for m in list(self.queue):
                if m.id == message_id:
                    self.queue.remove(m)
                    self.waited.discard(message_id)    # its post is gone, and its mark with it
                    return True
        return False

    def inbox(self, message_id: str) -> nolink.Folder:
        """The folder a message's files are staged in, held open: inside the room's working folder, so the room's process
        can read them, made from the room's own folder with no link followed (nolink: a link at work, inbox or the id refused)."""
        return nolink.Folder(self.state / "rooms" / self.name, "work", "inbox", message_id)

    def unopened(self) -> list[tuple[str, str]]:
        """(name, path) of the images, voice notes and videos sent in this result that the process never Read, transcribed or
        watched."""
        with self.lock:
            read = self.rp.read_paths if self.rp else set()
            return [(n, p) for p, n in self.to_open.items() if p not in read]

    def unfiled(self) -> list[tuple[str, str]]:
        """(name, path) of the pictures sent to this room in this result that it Read and did not file with `seen`."""
        with self.lock:
            read = self.rp.read_paths if self.rp else set()
            return [(n, p) for p, n in self.to_open.items() if p in read and pictures.is_picture(Path(p))
                    and not pictures.sidecar(Path(p)).exists()]

    def stop_check(self, active: bool) -> str | None:
        """The Stop hook's rule, no judge: an image sent in and never read, a voice note never transcribed or a video never
        watched bounces once, naming it, so a room never answers a note it did not hear or a video it did not see; so does a
        picture read and not filed."""
        unread, unfiled = self.unopened(), self.unfiled()
        if not (unread or unfiled) or active or self.bounced:
            return None
        self.bounced = True
        heard, watched = [x for x in unread if transcribe.is_audio(x[0])], [x for x in unread if watch.is_video(x[0])]
        seen = [x for x in unread if x not in heard and x not in watched]
        return " ".join(([f"You were sent {', '.join(n for n, _ in seen)} and have not opened it. Read {' '.join(p for _, p in seen)} "
                          "with the Read tool, then answer with what it shows."] if seen else []) +
                        ([f"You were sent {', '.join(n for n, _ in heard)}, a recording, and have not transcribed it. Call transcribe "
                          f"on {' '.join(p for _, p in heard)}, then open your answer with what it says."] if heard else []) +
                        ([words.UNWATCHED.format(names=", ".join(n for n, _ in watched), paths=" ".join(p for _, p in watched))]
                         if watched else []) +
                        ([words.UNSEEN.format(names=", ".join(n for n, _ in unfiled), paths=" ".join(p for _, p in unfiled))]
                         if unfiled else []))

    def silent_check(self, active: bool, text: str | None, landed: int) -> str | None:
        """The Stop hook's second rule, no judge: a turn that ran tools for a person and ends with
        nothing visible (no final text, nothing landed under the turn's key) bounces once, naming the
        message it owes. `text` None means the payload did not say, and that never bounces."""
        if active or text is None or text.strip() or landed or self.silent_bounced:
            return None
        with self.lock:
            asked = [m for m in self.inflight if m.sender != HARNESS]
        with self.evidence.lock:
            worked = bool(self.evidence.calls)
        if not asked or not worked:
            return None
        self.silent_bounced = True
        head = " ".join(asked[0].text.split())[:160]
        return (f"Your turn is ending with nothing visible in the room, and the room is still waiting on: \"{head}\". "
                "Reply now with the answer, or one plain line on where it stands.")

    def stub_check(self, active: bool, text: str | None) -> tuple[str, str] | None:
        """The Stop hook's third rule, no judge (2026-10-21: "Filed." and a canned rule line went out in place of answers):
        the result's last call is one of FILING and its final text, all the room sees, reports it, the answer above the call
        (a text block over STUB_CHARS and twice the final's length) or never written (a final under STUB_CHARS opening
        with words.FILED). It bounces once, quoting the final's start: (the bounce, what was found), or None."""
        with self.evidence.lock:
            trail = list(self.evidence.trail)
        calls = [i for i, (kind, _) in enumerate(trail) if kind == "tool"]
        if active or not text or text.strip() == words.NO_REPLY or self.stub_bounced or not calls or (   # NO_REPLY: filed, nothing to say
                tool := trail[calls[-1]][1].rsplit("__", 1)[-1]) not in FILING:
            return None
        n, above = len(text.strip()), max((len(t.strip()) for kind, t in trail[:calls[-1]] if kind == "text"), default=0)
        found = (f"{above} characters above the {tool} call, {n} after it" if above > STUB_CHARS and above >= 2 * n else
                 f"{n} characters after the {tool} call, opening as a filing" if n < STUB_CHARS and words.FILED.match(text) else "")
        self.stub_bounced = bool(found)
        return (words.STUB.format(head=" ".join(text.split())[:80]), found) if found else None

    def filing_check(self, active: bool, text: str | None, docs: Path | None = None) -> tuple[str, str] | None:
        """The Stop hook's rule after the stub rule, no judge (2026-11-09, the owner: a rule rewritten, then "Filed: ..." told
        back): in a result that called one of FILING, a final holding a filing report (words.FILING_REPORT: a line opening Filed
        or Logged, "the rule now says", a rules file's cite restated) bounces once with the Claude docs' readability sentence,
        read off the fetched page under `docs`, the rest of the answer kept: (the bounce, what was found), or None."""
        from . import shape
        with self.evidence.lock:
            trail = list(self.evidence.trail)
        if active or not text or text.strip() == words.NO_REPLY or self.filing_bounced or self.stub_bounced or not any(
                kind == "tool" and t.rsplit("__", 1)[-1] in FILING for kind, t in trail):
            return None
        if not (hit := words.FILING_REPORT.search(text)):
            return None
        self.filing_bounced = True
        line = text[text.rfind("\n", 0, hit.end() - 1) + 1:].split("\n", 1)[0].strip()      # the line the report ends on
        return (words.FILING_TOLD.format(head=" ".join(line.split())[:80], sentence=shape.sentence("reader", docs).rsplit(" (", 1)[0]),
                f"a filing report: {' '.join(line.split())[:80]}")

    def note_check(self, active: bool, text: str | None) -> tuple[str, str] | None:
        """The Stop hook's rule after the stub rule, no judge (seen live: a turn with no thinking wrote its plan for the
        reply above the answer, and the room posted both whole): the final's first paragraph, at most NOTE_CHARS, is a note to
        itself when it holds a rulebook tag (RULEQUOTE), or, with a paragraph after it, a directive at a sentence start
        (DIRECTIVE) and a reply-shape word (SHAPE) and no second-person word (YOU), since advice to the owner on their own
        message says you or your. It bounces once, quoting the note's start: (the bounce, what was found), or None."""
        if active or not text or text.strip() == words.NO_REPLY or self.note_bounced:
            return None
        p1, *rest = re.split(r"\n\s*\n", text.strip())
        told = bool(rest) and bool(DIRECTIVE.search(p1) and SHAPE.search(p1)) and not YOU.search(p1)
        hits = [w for w, hit in (("a directive and a shape word", told), ("a rulebook tag", RULEQUOTE.search(p1))) if hit]
        if len(p1) > NOTE_CHARS or not hits:
            return None
        self.note_bounced = True
        return words.NOTE.format(head=" ".join(p1.split())[:80]), f"a {len(p1)}-character note before the answer: {', and '.join(hits)}"

    def board_check(self, active: bool, text: str | None) -> tuple[str, str] | None:
        """The Stop hook's fourth rule, no judge, in a room with people only (2026-10-21: the owner rooms' status board,
        its ⛔ 🟨 items, "Unblocks: allow workers here" and ☐ lines, went out in a person's room): a final holding the
        board's marks (words.BOARD_LINE) bounces once, saying how many lines hold them: (the bounce, what was found), or None."""
        if active or not text or self.board_bounced or not self.conf.get("people"):
            return None
        n = sum(1 for x in text.splitlines() if words.BOARD_LINE.search(x))
        self.board_bounced = bool(n)
        found = f"{n} line{'s' * (n != 1)} with a checklist mark, the colour key or what unblocks it"
        return (words.BOARD.format(found=found), found) if n else None

    def retired_check(self, active: bool, text: str | None, marks: tuple[str, ...]) -> tuple[str, str] | None:
        """The rule after the board rule, no judge, in every room without people (an owner room, the machine room; a room
        with people keeps the board rule alone): a final holding one of the install's retired `marks` (yerkd.toml [gates]
        retired_marks, none by default, and then it never bounces) anywhere in a line outside a fenced block (an unclosed one
        runs to the end, as memory.fenced reads it) bounces once, saying how many lines and which marks: (the bounce, what
        was found), or None."""
        if active or not text or not marks or self.retired_bounced or self.conf.get("people"):
            return None
        plain = re.sub(f"{memory.FENCE}.*?(?:{memory.FENCE}|\\Z)", lambda m: "\n" * m[0].count("\n"), text.replace("\ufe0f", ""), flags=re.S)
        hit = [x for x in plain.splitlines() if any(m in x for m in marks)]
        self.retired_bounced = bool(hit)
        found = f"{len(hit)} line{'s' * (len(hit) != 1)} with {' '.join(m for m in marks if any(m in x for x in hit))}"
        return (words.RETIRED.format(found=found), found) if hit else None

    def paste_check(self, active: bool, text: str | None,
                    earlier: Callable[[], dict[str, tuple[str, str]]]) -> tuple[str, str] | None:
        """The paste rule, no judge, in the `send` tool before it posts and as the Stop hook's fifth rule, one flag for both
        (2026-10-22: a block posted the evening before went out again through `send`, word for word, its "tomorrow" and its
        times that day's): a fenced block that memory.fenced() makes equal to one `earlier` holds (the daemon's view of the
        room's earlier days, asked for only when the text holds three backticks) is turned back once, naming when it first
        went out: (the bounce, what was found), or None."""
        if active or not text or self.paste_bounced or memory.FENCE not in text:
            return None
        view = earlier()
        if (hit := next((b for b in memory.fenced(text) if b in view), None)) is None:
            return None
        self.paste_bounced = True
        day, at = view[hit]
        when, n = f"{calendar.month_abbr[int(day[5:7])]} {int(day[8:10])} at {at[:5]}", hit.count(" / ") + 1
        return words.PASTE.format(when=when), words.PASTE_FOUND.format(n=n, s="s" * (n != 1), when=when)

    def in_owner_name(self) -> bool:
        """What this room ships goes out in the owner's name: an owner room (rooms.toml privacy, "owner" when unset), no people."""
        return str(self.conf.get("privacy", "owner")) == "owner" and not self.conf.get("people")

    def sheet_check(self, active: bool, text: str | None, file: str = "", stop: bool = False) -> tuple[str, str] | None:
        """The sheet rule, no judge, in an owner's room (a person's room keeps the shadow row), in `send` before it posts and
        at Stop (`stop`), one flag for both (2026-10-22: eight sends in the owner's name in one morning with no claims sheet,
        each logged, none stopped): a document (evidence.DOCUMENT) or a pasted block (evidence.pasted) with no sheet written
        this turn (evidence.sheet_written, the shadow rule's test, also looking beside the file, else in the work folder) is
        turned back once, saying what the sheet is and where it goes: (the refusal, what was found), or None."""
        doc, paste = [Path(file).name] if file.lower().endswith(DOCUMENT) else [], bool(text) and pasted(str(text))
        if active or self.sheet_bounced or not self.in_owner_name() or not (doc or paste):
            return None
        folder = Path(file).expanduser().resolve().parent if file else (self.state / "rooms" / self.name / "work").resolve()
        if sheet_written(self.evidence, folder):
            return None
        self.sheet_bounced = True
        done, again, nxt = words.SHEET_STOP if stop else words.SHEET_SEND
        what = " and ".join([*doc, *([f"the fenced block in {'your final message' if stop else 'this message'}"] if paste else [])])
        where = f"{folder / (Path(file).stem + '-claims.md')}, beside it" if doc else str(folder / "claims.md")
        return (words.SHEET.format(done=done, what=what, where=where, thing="document" if doc else "block", again=again, next=nxt),
                f"{shipped(doc, paste)} with no claims sheet written this turn")

    def said_check(self, active: bool, text: str | None, said: Callable[[], str] = str,
                   owner: tuple[str, ...] = ()) -> tuple[str, str, str] | None:
        """The person and quote rules, no judge, in an owner's room and a person's (an owner's room with people keeps the
        shadow rows), in `send` before it posts and at Stop, one flag for both (2026-10-22: what a colleague said, decided or
        wrote went out from turns that read nothing): a third person's words, decision or wants (evidence.people) or a quote no
        read, prompt or earlier reply holds (evidence.quotes; `said` gives the session's earlier replies, asked for past the
        guards) from a turn with no reading call (evidence.read_any) is turned back once, naming whose: (the refusal, its shadow
        rule, what was found), or None. `owner`: the names the owner's words go by, their own only in their rooms; a person's room is
        pointed at its own sources (words.SAID_HERE), never a file outside its layer. A turn a message of which asks for made-up
        writing (evidence.fiction: a story, a poem, a scene) is left alone: its dialogue is no third person's words."""
        mine, person = self.in_owner_name(), str(self.conf.get("privacy", "owner")) != "owner"
        if active or self.said_bounced or not text or not (mine or person) or read_any(self.evidence):
            return None
        with self.lock:
            asked = "\n".join(str(getattr(m, "text", "")) for m in self.inflight if getattr(m, "sender", "") != HARNESS)
        if fiction(asked):
            return None
        owner = owner if mine else ()        # in a person's room the owner is a third person: their words need a read too
        found = [(who, "person-refused", d) for who, d in people(text, self.evidence, owner)]
        found += [(who, "quote-refused", d) for who, d in quotes(text, self.evidence, said() if QUOTED.search(text) else "", owner)]
        if not found:
            return None
        self.said_bounced = True
        who, rule, detail = found[0]
        return (words.SAID if mine else words.SAID_HERE).format(name=who[:1].upper() + who[1:]), rule, detail

    def fold_check(self, active: bool, text: str | None) -> tuple[str, str] | None:
        """The Stop hook's last rule, no judge (seen live: a number fixed 0.8 s after the question it corrected folded
        into that turn, and the one reply covering both answered the first and never said the second): a person's message
        that folded into this result and was taken in (its marked text in a replay of the result being read), whose content
        tokens (fold_tokens) the final carries none of, bounces once, quoting it: (the bounce, what was found), or None. A
        fold Claude Code runs as its next result is that result's own message, never checked; nor is a final of NO_REPLY.
        A `send` of this turn posted at or after the fold's take-in time (`took`) that carries one of its tokens answered it
        already (the fold's line asks for that when the work left is long), so it passes too; one posted before never does."""
        if active or not text or text.strip() == words.NO_REPLY or self.fold_bounced:
            return None
        with self.lock:
            taken = [f"\n{r}\n" for r in self.replays]
            folds = [m for m in self.folds if m.sender != HARNESS and any(f"\n{m.sent}\n" in r for r in taken)]
            took, turn_key = dict(self.took), self.turn_key
        for m in folds:
            if (tokens := fold_tokens(m.text)) and not any(carries(text, t) for t in tokens) and not (
                    m.id in took and any(carries(s, t) for s in self.ledger.sends(turn_key, took[m.id]) for t in tokens)):
                self.fold_bounced = True
                return (words.FOLD.format(text=" ".join(own_words(m.text).split())[:60]),
                        f"message {m.id} folded in with {', '.join(sorted(tokens)[:5])}, and the final names none of it")
        return None

    def _blank_card(self, note: str = "") -> None:
        """A card with nothing on it but the harness's line `note`: no session's words or steps, so none to compare (card_made)."""
        privacy = str(self.conf.get("privacy", "owner"))
        self.card = Card(thinking=flag(self.conf.get("thinking_panel")) and privacy == "owner", owner=self.in_owner_name(),
                         people=self.name if self.conf.get("people") and self.conf.get("card") == "count" else "")   # only "count": the short card
        self.card.narration, self.card_made = note, set()

    def _new_card(self, note: str = "", edit: bool = False) -> None:
        self._blank_card(note)                    # a harness line from the first post, until the model's first words
        self.turn_key, self.bounced, self.silent_bounced, self.stub_bounced = uuid.uuid4().hex[:12], False, False, False
        self.turn_began = time.time()
        self.note_bounced = self.board_bounced = self.retired_bounced = self.paste_bounced = self.sheet_bounced = self.said_bounced = False
        self.filing_bounced = False
        self.fold_bounced = False
        if edit:                                  # the card its message got while it waited on a compaction (submit): a new
            self.channel.progress(self.name, self.card.render())   # card's harness line, no session's words, so no comparison
        else:
            self.channel.open_card(self.name, self.card.render())   # state first from the first post

    def meta_for(self, prompt: str) -> tuple[str, float | None]:
        """Sender and previous human message time for a prompt the hook saw."""
        with self.lock:
            m = self.seen.get(prompt.strip())
            return (m.sender, m.prev_human) if m else ("unknown", self.last_human)

    def reap_idle(self, now: float | None = None, force: bool = False) -> bool:
        """Close the process after idle_seconds without a turn (at once with `force`, still never
        mid-turn); the session stays bound."""
        now = time.time() if now is None else now
        with self.lock:
            self._up()                            # what has ended since its last look leaves the room's list
            if self.busy or not self.rp or (not force and now - self.last_active < self.idle_seconds):
                return False
            rp, self.rp = self.rp, None
            self.exited.clear()
        try:
            rp.close()
        finally:
            self.exited.set()
        log.info("room %s: idle process closed, session %s kept", self.name, rp.session_id)
        return True

    def respec(self, why: str = "the room's model, effort or account changed", before: list[RoomProcess] | None = None) -> bool:
        """The room's model, effort or account changed, or a file its add-ons read at their start alone did (a person's
        /login, its browser.env): never mid-turn. With no turn running the process closes now, else when the turn ends (True);
        the next message resumes the same session on the new spec (another account: as a hop does). `before`: filled with every
        process of the room's that is up as this is asked (_up), for a caller that waits until each is over (gone)."""
        with self.lock:
            self.stale = self.busy
            rp, self.rp = (None, self.rp) if self.busy else (self.rp, None)
            self._drop_fork(why)                  # a copy runs on the old spec, its add-ons on the old files
            later = self.stale
            if before is not None:
                before += self._up()
            if rp:
                self.exited.clear()
        if rp:
            try:
                rp.close()
            finally:
                self.exited.set()
        return later

    def reconnect(self, servers: list[str], why: str) -> str:
        """Each of `servers`, the room's add-ons that read a file at their start alone (a person's room's browser.env, which a
        make just wrote), started again in its live process, mid-turn too (RoomProcess.reconnect), so they read it now; a
        copy compacting off to the side runs its add-ons on the old file and is dropped (_drop_fork). "" once every one is
        back; else why not, and the process closes at its turn's end, or now with no turn running (respec), so its next turn
        starts them on the file."""
        with self.lock:
            rp = self.rp if self.rp is not None and self.rp.alive() else None
            if rp is not None:
                self._drop_fork(why)
        if not (not_back := next((w for s in servers if (w := rp.reconnect(s))), "") if rp else words.ROOM_NOT_RUNNING):
            return ""
        self.respec(why)
        return not_back

    def renew(self) -> None:
        """/new: the room's next run (the next message, or a running turn's messages still waiting) starts a
        fresh session (memory stays: its start is built as every start is) with the room's recap line. The
        line is also the daemon's own file, `fresh-next` beside the room's override, with its label (_said_for), so a restart
        before the next message keeps both. A move asked (`freshen`) or a seed waiting (seed.json) goes: the owner asked for a clean session."""
        with self.lock:
            self._drop_fork("/new: the next run starts a fresh session")
            self.fresh_next, self.fresh_for = NEW_RECAP.format(last=self.last_reply or "nothing yet"), self._said_for("")
            self.sides = []
            (self.state / "rooms" / self.name).mkdir(parents=True, exist_ok=True)
            if self._seeding():                   # the room leaves its old session here: the way back's days run from now
                self._since()
            for asked in ("freshen", "seed.json"):           # the owner asked for a clean session: no move, no seed
                (self.state / "rooms" / self.name / asked).unlink(missing_ok=True)
            write_private(self.state / "rooms" / self.name / "fresh-next", json.dumps({"recap": self.fresh_next, "for": self.fresh_for}))

    def freshen(self) -> tuple[bool, str]:
        """`yerk room freshen ROOM`: the room's next compacted copy is not adopted but moved (_move): a fresh session, on today's
        start, is seeded with the copy's summary. Refused, saying why, with no bound session (its next message starts fresh
        already), when that session's kept start has no pack (context.packless: nothing to freshen), with /new or a seed
        pending, and when asked already. Else the mark (<room>/freshen, 0600, the time in it), which survives a restart, and a
        copy compacts by the idle compaction's road: now when no turn runs, nothing waits and no copy is in flight
        (idle_compact, asked), else as the running turn ends (_ended); a copy in flight is the one moved."""
        folder = self.state / "rooms" / self.name
        sid = str((SessionTable(self.state / "sessions.json").get(self.name) or {}).get("session_id") or "")
        with self.lock:
            why = next((w for w, hit in ((words.FRESHEN_NONE, not sid), (words.FRESHEN_PACKLESS, bool(sid) and packless(folder / STARTS / f"{sid}.md")),
                                         (words.FRESHEN_NEW, bool(self.fresh_next) or (folder / "fresh-next").is_file()),
                                         (words.FRESHEN_SEED, self._seeding()),
                                         (words.FRESHEN_ASKED, self._mark().get("tries", MOVE_TRIES) < MOVE_TRIES)) if hit), "")
            if why:
                return False, why
            folder.mkdir(parents=True, exist_ok=True)       # a mark whose tries are spent starts its count again
            write_private(folder / "freshen", json.dumps({"asked": time.time(), "tries": 0, "last": 0}))
            inflight = self.fork is not None or self.ready is not None
        log.info("room %s: asked to move to a new session at its next copy (%s)", self.name, "the copy in flight" if inflight else "now, or as its turn ends")
        if inflight:
            return True, words.FRESHEN_COPYING
        return True, words.FRESHEN_NOW if self.idle_compact(asked=True) else words.FRESHEN_LATER

    def back(self, now: float | None = None, if_unanswered: bool = False) -> tuple[bool, str]:
        """`yerk room freshen ROOM --back`: a moved room goes back to the session it was moved from (moved.json), never
        mid-turn, and only while the move stands (no `back` in it, younger than MOVE_KEPT_DAYS). The room is held meanwhile:
        a copy in flight ends, the live process closes as respec closes it, the session table binds `from` with its
        transcript, then seed.json, a fresh start asked before it and the fresh session's pack-owed and copy-tail go, a tail set aside for `from` is owed to it
        again (back-tail), a standing ask goes, and last `back` is written. The answer says how many turns the room answered
        since the move (the ledger's, by room and time), since the old session does not hold them. The next message resumes
        the old session on its own kept start, as any resume does. A room asked to move and not moved: the ask is withdrawn.
        `if_unanswered` (--if-unanswered): refused with nothing changed once the room has answered a turn since the move, counted
        in the one hold of the lock that then holds the room: an ended turn has its row by then, and none starts in between."""
        folder = self.state / "rooms" / self.name
        with self.lock:
            rec = {} if self._unfinished(rec := moved(self.state, self.name, now)) else rec
            if self._marked() and not rec.get("stands"):    # asked and not moved: the ask is withdrawn
                (folder / "freshen").unlink(missing_ok=True)
                log.info("room %s: the ask to move is withdrawn (yerk room freshen --back)", self.name)
                return True, words.BACK_WITHDRAWN
            why = next((w for w, hit in ((words.BACK_BUSY, self.busy), (words.BACK_NONE, not rec),
                                         (words.BACK_ALREADY, bool(rec.get("back"))),
                                         (words.BACK_OLD.format(days=MOVE_KEPT_DAYS), not rec.get("stands")),
                                         (words.BACK_AUDIENCE, not answers(str(rec.get("from_audience") or ""), audience(self.name, self.conf))))
                        if hit), "")
            if why:
                return False, why
            if if_unanswered and (n := self.ledger.answered_since(self.name, float(rec.get("at") or 0))):
                return False, words.BACK_ANSWERED.format(n=n)
            self.busy = True                      # a message meanwhile waits, and runs right after (as _compact_held's)
            self._drop_fork("the room goes back to the session it was moved from")
            rp, self.rp = self.rp, None
            if rp:
                self.exited.clear()
        try:
            if rp:
                try:
                    rp.close()
                finally:
                    self.exited.set()
            sid, to = str(rec["from"]), str(rec.get("to") or "")
            SessionTable(self.state / "sessions.json").bind(self.name, sid, str(rec.get("from_account") or ""),
                                                            transcript=str(rec.get("from_transcript") or ""), audience=str(rec.get("from_audience") or ""))
            (folder / "seed.json").unlink(missing_ok=True)
            self._take_fresh()                    # a fresh start asked before this (/new, a refusal's) goes too: the later ask wins
            for name in ("pack-owed", "copy-tail"):           # the fresh session's, where they name it
                with contextlib.suppress(OSError, ValueError, AttributeError):
                    if to and str(json.loads((folder / name).read_text()).get("session_id") or "") == to:
                        (folder / name).unlink(missing_ok=True)
            if (folder / "back-tail").is_file():  # a tail owed to that session's next message when it moved: owed again
                (folder / "back-tail").replace(folder / "copy-tail")
            (folder / "freshen").unlink(missing_ok=True)    # an ask standing beside the move goes with it
            write_private(folder / "moved.json", json.dumps({**{k: v for k, v in rec.items() if k not in ("stands", "until")}, "back": time.time()}))
            n, self.context = self.ledger.answered_since(self.name, float(rec.get("at") or 0)), self.ledger.last_context(sid)
            log.info("room %s: back on session %s, moved from on %s; the room answered %d turn(s) since the move", self.name, sid,
                     time.strftime("%Y-%m-%d", time.localtime(float(rec.get("at") or 0))), n)
            return True, words.BACK_DONE.format(n=n)
        finally:
            with self.lock:
                waiting, self.last_active = list(self.queue), time.time()
                self.busy = run = bool(waiting) and not self.closing
            if run:
                threading.Thread(target=self._run, name=f"room-{self.name}", daemon=True).start()

    def moved_sweep(self, now: float | None = None) -> bool:
        """The reaper's minute: a move that no longer stands (gone back, or MOVE_KEPT_DAYS old) loses its record and the copy's
        transcript; while it stands nothing of ours removes either transcript. True when something went. A move that died
        between its two writes (_unfinished) goes the same way, and a seed.json that does not read, with a warning. Under the
        room's lock, so a move written meanwhile is never the one removed."""
        folder = self.state / "rooms" / self.name
        with self.lock:
            if (folder / "seed.json").is_file() and not self._seeding():
                (folder / "seed.json").unlink(missing_ok=True)
                log.warning("room %s: seed.json does not read as a seed: removed, no move waits on it", self.name)
            rec = moved(self.state, self.name, now)
            if not rec or (rec.get("stands") and not self._unfinished(rec)):
                return False
            bound = str((SessionTable(self.state / "sessions.json").get(self.name) or {}).get("session_id") or "")
            if (copy := str(rec.get("copy_transcript") or "")).endswith(".jsonl") and bound != Path(copy).stem == str(rec.get("copy") or ""):
                Path(copy).unlink(missing_ok=True)    # never the session the room is bound to (a failed move whose undoing failed too)
            (folder / "back-tail").unlink(missing_ok=True)  # a tail kept for a way back no longer there
            (folder / "moved.json").unlink(missing_ok=True)
        log.info("room %s: the move to session %s no longer stands (%s): its record and the copy's transcript removed", self.name,
                 rec.get("to") or "(none)", "gone back" if rec.get("back") else f"{MOVE_KEPT_DAYS} days")
        return True

    def _unfinished(self, rec: dict[str, Any]) -> bool:
        """A way-back record a move left when it died between its two writes (_move): no session named (`to`), no `since`, no
        seed.json beside it and the session table still on `from`. Not a move: --back and the reaper treat it as none."""
        bound = str((SessionTable(self.state / "sessions.json").get(self.name) or {}).get("session_id") or "")
        return bool(rec) and not rec.get("to") and not rec.get("since") and bound == str(rec.get("from") or "") \
            and not (self.state / "rooms" / self.name / "seed.json").is_file()

    def _take_fresh(self) -> tuple[str | None, str]:
        """The recap the next run starts a fresh session with (a refusal fallback's, or /new's, from its file
        after a restart), taken once: the file goes with it. With it, who the session whose reply it carries was made for
        (renew: _said_for, kept with it in the file), "" when it carries none or comes from a file from before the label was
        kept (the bare line, read as ever)."""
        path = self.state / "rooms" / self.name / "fresh-next"
        with self.lock:
            recap, said, self.fresh_next, self.fresh_for = self.fresh_next, self.fresh_for, None, ""
            if recap is None and path.is_file():
                recap = path.read_text(errors="replace") or None
                with contextlib.suppress(ValueError):     # renew's own form, the line with its label
                    if recap and isinstance(kept := json.loads(recap), dict) and isinstance(kept.get("recap"), str):
                        recap, said = kept["recap"] or None, str(kept.get("for") or "")
            path.unlink(missing_ok=True)
        return recap, said

    def _answers_now(self) -> bool:
        """The session the room's next run would go on with was made for who it answers now (config.audience, of the conf it
        reads, which the people tool changes in place): its live process's, else its session table row's, as the one place a
        session is chosen reads it (engine.answers). True with no session at all."""
        now = audience(self.name, self.conf)
        with self.lock:
            rp = self.rp if self.rp is not None and self.rp.alive() else None
        if rp is not None:
            return answers(rp.spec.audience, now)
        row = SessionTable(self.state / "sessions.json").get(self.name)
        return row is None or answers(made_for(row), now)

    def _answers_run(self, answering: str) -> bool:
        """At every pass of a run, before it starts or writes to a process (the run's first, the empty reply's resume, the
        fresh retry, a hop, a dead process, a rerun, a compaction's): the room answers who the run's sessions are made for
        (`answering`: who the run began on, until a change). The run's top (D7) held the live process to it, and every
        process started in the run since was made for it. The people tool changes the conf in place during the owner's turn.
        The live process too, whatever `answering` says: one made for others than the room answers now is a change, so a change
        and its change back inside one pass never hide it. A spec with no audience (built by hand, never by the daemon's
        spec_for) is unstamped: never a change, here or at the write."""
        now = audience(self.name, self.conf)
        with self.lock:
            rp = self.rp if self.rp is not None and self.rp.alive() else None
        return now == answering and (rp is None or not rp.spec.audience or answers(rp.spec.audience, now))

    def _retry_recap(self, began: str) -> str:
        """The fresh retry's line: RESUME_RECAP with the start of the last reply only while the room answers who the run began
        on; after a change inside the run, AUDIENCE_RECAP alone, for every retry of it (the next pass's _answers_run drops
        the rest)."""
        if audience(self.name, self.conf) != began:
            return AUDIENCE_RECAP
        return RESUME_RECAP.format(last=self.last_reply or "nothing yet")

    def _said_for(self, otherwise: str) -> str:
        """Who a line built from the last reply (RESUME_RECAP, NEW_RECAP) may be given to, the label the write's comparison
        reads: the audience of the session that gave the reply, never a read of the conf; `otherwise` with no reply kept."""
        return self.reply_for if self.last_reply else otherwise

    def _fresh_recap(self, otherwise: str) -> tuple[str | None, str]:
        """At the top of every run, before a recap or a seed is taken: when who the room answers changed (_answers_now), the
        session made for the others and all it would carry go (_new_audience) and the run starts fresh with AUDIENCE_RECAP,
        which carries nothing of it; else the recap _take_fresh gives, if any. With it, who it may be given to (the write
        compares it): /new's line, the audience of the session whose reply it carries; else `otherwise`. First, whatever sessions
        exist, who it answers goes on record (memory.heard_now, D4), so no read of this run's is of a change not on record."""
        try:
            memory.heard_now(self.state, room_id(self.name, self.conf), audience(self.name, self.conf))
        except OSError as e:                      # its record stays as it was; the run goes on
            log.warning("room %s: who it answers could not be put on record: %s", self.name, e)
        if self._answers_now():
            recap, said = self._take_fresh()
            return recap, said or otherwise
        self._new_audience()
        return AUDIENCE_RECAP, otherwise

    def _new_audience(self, keep: RoomProcess | None = None) -> None:
        """Who the room answers changed: none of the earlier session reaches the next. Each file that would carry its words
        (CARRY: the moved room's seed, a copy's tail and the one kept for a way back, /new's or a refusal's recap) and an ask to
        move go unread, a copy in flight is dropped, the live process closes as respec closes it, and the last reply and the
        size are forgotten. Its memory stays, read as the room reads it now; the way back (moved.json) stays for back to refuse.
        `keep`: the live process, started for another audience than its run's recap was chosen for, nothing written to it yet
        (the run's write): it stays, the rest goes as ever. The change goes on record first (memory.heard_now, D4; "same" when
        the run's top put it there): a line filed with no mark before it is given only to the audience on record then (memory.heard)."""
        folder = self.state / "rooms" / self.name
        try:
            memory.heard_now(self.state, room_id(self.name, self.conf), audience(self.name, self.conf))
        except OSError as e:                      # a line filed before audiences stays as it was read; the session still goes
            log.warning("room %s: the change of who it answers could not be put on record: %s", self.name, e)
        with self.lock:
            self._drop_fork("who the room answers changed")
            rp, self.rp, self.fresh_next, self.last_reply, self.context = None if keep else self.rp, keep, None, "", 0
            self.reply_for = self.fresh_for = ""
            self.sides = []
            for name in CARRY:                    # with `keep`, a seed stays: _seed_now gives it to no session made for others
                if not (keep and name == "seed.json"):
                    (folder / name).unlink(missing_ok=True)
            if rp:
                self.exited.clear()
        if rp:
            try:
                rp.close()
            finally:
                self.exited.set()
        log.info("room %s: who it answers changed: the next run starts a new session, nothing of the earlier one carried", self.name)

    def aside(self, question: str) -> Side:
        """/btw: one side question, asked of the room's live process beside its turn or between two (RoomProcess.side), and never
        a turn: nothing is queued, written as a message or read off the turn's events, so the turn, its card and the message
        after it are as if nobody had asked. It is asked with this session's earlier ones (`sides`: SIDE_KEPT, each for
        SIDE_FOR s), which Claude Code keeps nowhere; /new, a new session and a change of who the room answers forget them.
        With the room asleep its process starts first (_wake), unless its next run starts a new session or it has none: that
        one's start is a message's to make. Off the loop: it waits for the answer, minutes at most, holding nothing meanwhile."""
        end, woke = time.monotonic() + SIDE_START, False
        while True:
            fresh = bool(self.fresh_next or (self.state / "rooms" / self.name / "fresh-next").is_file() or self._seeding()
                         or not self._answers_now() or not SessionTable(self.state / "sessions.json").get(self.name))
            with self.lock:
                if self.closing:
                    return Side(why="stopping")
                if (rp := self.rp) is not None and rp.alive():
                    now = self.last_active = time.time()       # the reaper leaves the process up while the answer is out
                    kept = self.sides
                    kept[:] = [x for x in kept if now - x[0] < SIDE_FOR][-SIDE_KEPT:]
                    history = [{"question": q, "response": a} for _, q, a in kept]
                    break
                if start := not self.busy:
                    if fresh or woke:
                        return Side(why="unstarted" if woke else "asleep")
                    self.busy = woke = True       # for its process's start only (_wake)
            if start:
                self._wake()
            elif time.monotonic() > end:          # a turn that is still starting its process, or a compaction with none
                return Side(why="starting")
            else:
                time.sleep(0.1)
        side = rp.side(question, history)
        with self.lock:
            self.last_active = time.time()
            if side.answer and self.sides is kept:             # not one /new or a new session forgot while it was out
                kept.append((time.time(), question, side.answer))
        return side

    def _wake(self) -> None:
        """An asleep room's process started for a side question, the room held (busy) for that start only, as _idle_start holds
        it for a copy: a message that came in meanwhile runs right after on it, and no turn starts without one."""
        with self.lock:
            old, self.rp = self.rp, None
        try:
            if old:                               # ended by itself: its session's lock is freed first, as a turn frees it
                old.close(grace=0)
            self._start(self._account())
        except Exception as e:
            log.warning("room %s: its process did not start for a side question: %s", self.name, e)
        with self.lock:
            self.last_active = time.time()
            late, self.rp = (self.rp, None) if self.closing else (None, self.rp)     # yerkd stopped meanwhile: nothing outlives it
            self.busy = run = bool(self.queue) and not self.closing
        if late:
            late.close(grace=0)
        if run:
            threading.Thread(target=self._run, name=f"room-{self.name}", daemon=True).start()

    def stop(self) -> bool:
        """/stop: the running turn ends now and for good (L82): never rerun, hopped or retried fresh, its
        messages ledgered stopped, so a restart does not run them again. Only the live process is touched
        (L136); between two runs of the turn (a hop, a rerun's wait, a retry) no next run starts and nothing
        is written again. False when no turn runs (`turning`): a compaction, a take-back or a process's start that holds the room
        (busy) goes on to its end."""
        with self.lock:
            if not self.busy or not self.turning:
                return False
            self.stopped, rp = True, self.rp if self.reading else None
            self.stops += 1
            self.halt.set()
        if rp:
            rp.end_now()
        return True

    def closes(self) -> None:
        """Nothing starts or is written in the room from here: shutdown's own first step, which waits for nothing (Yerkd.room_drop)."""
        with self.lock:
            self.closing = True
            self.halt.set()

    def shutdown(self, asked: bool = False) -> bool:
        """A daemon stop (SIGTERM): the room's process ends now, a turn mid-run cut with it. Its messages stay `running` in the
        ledger, never a `failed` row and never a notice, and each is marked with the turn's key, its attempts back to what they
        were before this run (Ledger.cut), so the next start takes the turn up again and tells its session what was cut
        (discord.py _reopen), however many stops come; `asked`, this room asked for this stop itself: that is counted. A crash
        marks nothing: its messages run once more, marked as a redelivery, and are ended at two tries. Nothing starts or is
        written after this. True when a turn was cut."""
        with self.lock:
            self.closing, rp, busy = True, self.rp, self.busy
            self.halt.set()
            self._drop_fork("the daemon is stopping")
            if busy and (cut := [*self.inflight, *self.pending]):
                try:
                    self.ledger.cut(self.name, self.turn_key, next((m.into for m in reversed(cut) if m.into), ""), self.turn_began,
                                    {m.id: m.attempt for m in cut}, asked)
                except Exception as e:            # the disk full: its messages run again as a crash's do, never a stop held up
                    log.warning("room %s: the turn this stop cuts was not marked, its messages count as tried: %s", self.name, e)
        if rp:
            if busy:
                rp.end_now()
            rp.close()                            # and the session's lock freed: the next start resumes it
        return busy

    # the room's thread
    def _write(self, msg: Inbound, recap: str | None = None, folded: bool = False, part: bool = False) -> str:
        """`folded`: submit's path, a turn being read. The fold's line goes ahead of the text, decided here and never kept on
        the message, so the same message written again (a rerun, its own turn after a failed one) goes bare; a message from
        the channel the room watches says how it is answered (words.THERE) and goes bare too. Its seconds are since the
        message written before it (the person's previous one, unless the turn is a relay's); it names who sent it by class
        (the owner, a person), never by name. A message with others `along` is one line with them, each still pending and in flight as
        itself (`part`: such a one, its text handed back for that line): joined as covered_by takes a replay apart. One of them with no
        text adds nothing to that line, so no replay is waited for that would carry it: in flight alone, it ends with the line (_results)."""
        assert self.rp
        if folded and not msg.text.startswith(words.THERE):
            above = self.inflight[-1].received if self.inflight else (msg.prev_human or msg.received)
            who = words.OWNER if msg.sender == "owner" else words.A_PERSON
            recap = words.FOLDED.format(who=who, n=max(round(msg.received - above), 0))      # placed as a recap is
            if msg.sender == "owner" and next((m.sender for m in self.inflight if m.sender != HARNESS), "owner") != "owner":
                recap = f"{recap[:-1]}{words.FOLDED_OWNER_IN}]"     # into a person's turn: what that turn cannot do
            self.folds.append(msg)
        if msg.text or not part:
            self.pending.append(msg)
        self.inflight.append(msg)
        for f in msg.files:
            kind, name = str(f.get("type", "")), str(f.get("name", ""))
            if f.get("ok") and (kind.startswith("image/") or transcribe.is_audio(name, kind) or watch.is_video(name, kind)):
                self.to_open[str(f["path"])] = name
        msg.into = into = str(getattr(self.rp, "session_id", ""))
        if others := [c for c in msg.cut if c[0] != into]:    # not the session a restart cut (a fresh one, for a new audience or
            for c in others:                                  # since the old one could not be resumed): what that one did is never
                msg.text = msg.text.replace(c[1], c[2], 1)    # told to it
            msg.cut = tuple(c for c in msg.cut if c[0] == into)
        text = hidden.out(f"{recap}\n\n{msg.text}" if recap else msg.text)   # stored for the hook's match as written
        if recap or others:
            self.seen[text.strip()] = msg
        msg.sent = text
        if msg.along:
            text = "\n".join([text, *filter(None, [self._write(m, part=True) for m in msg.along])])
            self.seen[text.strip()] = msg
        if not part:
            self.rp.send(text)
        return text

    def _start(self, account: Account, fresh: bool = False) -> None:
        self.exited.wait(30)                      # a message that came in while the idle close still waited for the old process
        spec = self.spec()
        if self.stale and self.ran:              # a hop or retry inside the turn that changed the settings
            spec.model, spec.extra_args = self.ran.model, self.ran.extra_args       # stays on the turn's own
        spec.model = str(self.conf["model"]) if self.out_of else spec.model   # every account out of the pinned model: the room's own
        self.ran = spec
        with self.lock:
            rp = self._made(spec, account, self.evidence)
        try:
            started(rp, fresh)
        finally:                                 # owed from the step that keeps the start: a start that fails after it (its
            if rp.took_files:                    # session's lock still held, no process launched) must not lose the mark
                self._owe_pack(rp.session_id)
        took = rp.took_files                     # a fresh session, or one whose kept start was gone: on today's start files
        if lost := rp.fast_lost:                 # its /fast on got no result: a late one would be read as the next line's reply,
            rp.close()                           # so the room runs on a process launched as on main, without fast mode
            spec.fast = False
            with self.lock:
                rp = self._made(spec, account, self.evidence)
            started(rp, fresh)
            took = rp.took_files or (took and not fresh)
        self.rp = rp
        if not rp.resume_arg:                     # a new session: no side question of an earlier one is told to it
            with self.lock:
                self.sides = []
        if took:                                  # owed the pack ahead of its first message when that start has none
            self._owe_pack(rp.session_id)
        self.hooked = self.hooks_warned = False   # per process start: its first hook call proves the hooks alive; the notice went out
        self._fast_said(rp, words.FAST_NO_ANSWER if lost else "", at_start=True)

    def _fast_said(self, rp: RoomProcess, note: str = "", at_start: bool = False) -> None:
        """What Claude Code answered this process's own /fast on (engine.RoomProcess._fast_on), or the notice it streams once
        a turn while the account is out of usage credits (`note`): a refusal is said in the room once, in one line, until fast
        mode is on again; the reply still comes, at standard speed. Its answer is read `at_start` only: a later result's
        state (cooldown, its rate limit's pause) is no refusal."""
        self.fast_state = rp.fast_state or self.fast_state
        refused = note or (rp.fast_said if at_start and rp.fast_said and rp.fast_state != "on" else "")
        if rp.fast_said and rp.fast_state == "on" and not note:
            self.fast_told = False
        elif refused and not self.fast_told:
            self.fast_told = True
            log.info("room %s: fast mode is not running: %s", self.name, refused[:200])
            self.channel.notice(self.name, f"{words.WORKING} {words.FAST_LOST.format(why=words.fast_why(refused, rp.account.name))}",
                                [], key=f"{self.turn_key}:fast")

    def account_now(self) -> Account:
        """The account the room's process runs on, else the one its next turn would pick (/fast asks Claude Code on it)."""
        with self.lock:
            rp = self.rp
        return rp.account if rp else self._account(str(override(self.state, self.name).get("model") or self.conf.get("model") or ""))

    def _account(self, model: str = "") -> Account:
        """The first account not resting (for `model`, when named), in the room's order with the one it is put on (config.pinned) first."""
        return pick(self.accounts, self.cooldowns, first=pinned(self.state, self.name, [a.name for a in self.accounts]), model=model)

    def _fall_back(self, model: str, account: Account) -> tuple[str, Account] | None:
        """When `account` (pick's answer for `model`, the one the room was put on) rests for it, every account does: the turn
        runs on rooms.toml's model, when that is another one, on the first account free for it, and the card says so (an owner
        room hears the models and when the first account comes back; any other the hop's plain line). None: nothing to fall to."""
        usual = str(self.conf.get("model") or "")
        if usual in ("", model) or self.cooldowns.until(account.name, model=model) is None:
            return None
        self.out_of, back = model, min(filter(None, (self.cooldowns.until(a.name, model=model) for a in self.accounts)))
        log.info("room %s: every account is out of %s until %s, the turn runs on %s", self.name, model, words.clock(back), usual)
        self._note(words.out_of(usual, model, back) if str(self.conf.get("privacy", "owner")) == "owner" else words.MOVED_ON)
        return usual, self._account(usual)

    def _run(self) -> None:
        batch: list[Inbound] = []
        try:
            while True:
                with self.lock:
                    due, took = self._due(), None        # a copy compacted while the turn ran: taken before anything queued
                    if due and not (stale := self._stale(due[0])):
                        took = self._take(*due)
                    elif due:
                        threading.Thread(target=self._dropped, args=(*due, stale), name=f"precompact-end-{self.name}", daemon=True).start()
                    batch = []
                    if not self.queue or self.closing:   # a stop: what waits stays open for the next start, no card is opened for it
                        self.busy = self._ended()        # near Claude Code's line: compacted now, in the background
                        self.last_active = time.time()
                    else:
                        batch = [self.queue.popleft()]
                        batch += batch[0].along
                        while not batch[0].alone and self.queue and not self.queue[0].alone and joins(self.queue[0], batch):
                            batch.append(self.queue.popleft())
                if took:
                    self._took(*took)
                if not batch:
                    return
                try:
                    self._turn(batch)
                finally:                         # a turn that raised has ended too
                    with self.lock:              # the settings changed in that turn: it has ended, so its
                        self.turning = False
                        rp, self.rp, self.stale = (self.rp, None, False) if self.stale else (None, self.rp, False)
                    if rp:                       # process goes and the next message resumes on the new spec
                        rp.close()
                        log.info("room %s: settings changed, process closed, session %s kept", self.name, rp.session_id)
        except Exception as e:
            log.exception("room %s: turn crashed", self.name)
            with self.lock:
                self.busy = self.reading = False
            if batch and not self.closing:        # said in the room, its rows closed (disk-full drill c: a card left at
                with contextlib.suppress(Exception):   # "working on it" for good); when the ledger or the channel is what
                    from .channels.discord import DeliveryFailed     # failed, the rows stay open for the next start; a reply
                    why = "undelivered" if isinstance(e, DeliveryFailed) else None   # Discord never took is said so (imported
                    self._end(batch, words.why(why, "crashed"), "crashed")         # here: discord.py imports this module)

    def _on_event(self, turn: Turn, ev: dict[str, Any]) -> None:
        """The card from the stream: narration, thinking line, tool rows; the result's replays, for the fold rule and the
        taken mark (_taken); the size each of the room's calls starts at, once it is the turn's most yet, for a copy started
        mid-turn (_midturn)."""
        self.replays = turn.replayed
        if ev.get("type") == "user" and ev.get("isReplay"):
            self._taken(turn)
        if turn.reached > self.midturn_at and self.midturn != "off":
            try:
                self._midturn(turn)
            except Exception:                     # a copy is never worth the turn it would be made in
                log.exception("room %s: the copy mid-turn could not start", self.name)
        self.card_made.add(self.rp.spec.audience if self.rp else "")   # this turn's thread: the process whose stream it reads
        if self.card.feed(ev) | self._lost(turn, ev):
            self._show()
        level = self.handover_at * self.window
        if 0 < turn.reached < level:              # its session is small again: a new one, or Claude Code compacted it inside the turn
            self.ask_from = level
        if level and self.own and self.handed is None and turn.reached >= self.ask_from and (
                ev.get("type") == "assistant" and not ev.get("parent_tool_use_id")
                and any(c.get("type") == "tool_use" for c in (ev.get("message") or {}).get("content") or [])):
            try:
                self._hand_over(turn)
            except Exception:                     # the line is never worth the turn it is for
                log.exception("room %s: the turn could not be asked to hand over", self.name)

    def _lost(self, turn: Turn, ev: dict[str, Any]) -> bool:
        """An add-on Claude Code's init said failed or needs-auth (Turn.down), named on this turn's card in a room that answers
        the owner alone, once a process start (RoomProcess.lost): True when the card got a line. A room with people's card never
        says it: its row's record says it in the machine room (RoomProcess.record)."""
        if not (self.rp and ev.get("type") == "system" and ev.get("subtype") == "init" and self.rp.spec.audience == OWNER_AUDIENCE):
            return False
        said = self.rp.lost(turn)
        self.card.notes += [words.TOOLS_LOST.format(server=s) for s in said]
        return bool(said)

    def _taken(self, turn: Turn) -> None:
        """A replay came: each fold the result's replays carry, matched as covered_by walks them (one replay may carry several
        joined with newlines), not marked yet, gets its take-in time (`took`, the fold rule's) and the taken mark, once. So does
        a fold an earlier result ended without taking (`carried`), at the replay of the next result Claude Code runs it as."""
        with self.lock:
            found: set[int] = set()
            covered_by(turn.replayed, [m.sent for m in self.pending], found)
            new = [m for j, m in enumerate(self.pending) if j in found and m.id not in self.took and any(
                m is f for f in (*self.folds, *self.carried))]
            for m in new:
                self.took[m.id] = turn.accepted[-1] if turn.accepted else time.time()
            self.carried = [c for c in self.carried if not any(c is m for m in new)]
        self._sign("taken", [m.id for m in new if m.sender != HARNESS])

    def _midturn(self, turn: Turn) -> None:
        """A call of the running turn started at more tokens than any before it in the turn (`reached`, from its message_start;
        the turn's thread, unlocked). Past the start of the copy's band (_ended's own) the copy starts at that call, not at
        the turn's end, which a turn that grows across the whole band in one go reaches only for the held compaction (the
        96 hours measured: 7 of 1,189 turns grew over 100,000, one ended 7,544 under the held line). Once a turn,
        and never while a copy compacts or waits, the daemon stops, the turn was stopped, a compaction holds the room, the
        next run starts a fresh session or no process is alive to copy from; `log` says it would have and starts nothing.
        The turn copied runs on past the copy: it overtakes it, and its exchange comes first in the copy's tail (_said)."""
        with self.lock:
            self.midturn_at = n = turn.reached
            line = self.window - RESERVE
            if (self.midturn_said or not self.window or not self.precompact_within or n < line - self.precompact_within * self.window
                    or self.fork is not None or self.ready is not None or self.closing or self.stopped or self.shortening
                    or self.fresh_next or not (self.rp and self.rp.alive()) or (self.state / "rooms" / self.name / "fresh-next").is_file()):
                return
            self.midturn_said = True
            if self.midturn == "log":
                log.info("room %s: would have started a copy mid-turn at %d of its %d tokens, %d under Claude Code's line, %.0f s "
                         "into the turn", self.name, n, self.window, line - n, time.time() - turn.started)
                return
            self._fork_off("a turn crossed the copy's band mid-turn", at=n)
            if self.fork is not None:
                self.overtook, self.midturn_of = 1, self.turn_key

    def _ask_from(self, batch: list[Inbound]) -> float:
        """The size from which the turn of `batch`, about to start, is asked to hand over: `handover_at` of the window. One that starts
        there or past it had no copy (it failed, or took over COPY_FIRST_MOST), so it is asked once it has grown by a tenth of the
        window: at its first step it would end there, and post, and what it left would do the same, for as long as the copies fail.
        One taken up again after a restart cut it (begun) is asked from `handover_at` on: what it leaves has a copy made for it."""
        level = self.handover_at * self.window
        if not level or self.context < level or any(begun(self.ledger, m) for m in batch):
            return level
        return self.context + self.window / 10

    def _hand_over(self, turn: Turn) -> None:
        """A turn Yerk AI's own messages started has a call that started at `ask_from` or more (_ask_from): it is asked, once, to
        finish the step it is on and end (words.HAND_OVER), so it ends far from Claude Code's line, and the rest goes on as a turn of
        its own (_rest). Seen live: such turns grew by up to 759,231 tokens, and one ended past the copy's whole band, the room held.
        The line goes to stdin as a fold does, and Claude Code takes it in as that step's tool ends. Written at a tool step alone,
        never as the call starts: a call that uses no tool is the turn's last, and a line written into it runs after the turn as a
        result of its own (both seen live on 2.1.354), which on a big session would be asked again, and again. To the room it is no
        fold: no line of a person's ahead of it, no mark, no word of it owed in the reply (fold_check). A person's message folded
        into the turn, before it or after, changes nothing."""
        with self.lock:
            if self.handed is not None or not self.reading or self.stopped or self.closing or not (self.rp and self.rp.alive()):
                return
            self.handed_at = n = turn.reached     # its cap the turn's own, so a report's line is still held to it (_results)
            self.handed = line = Inbound(f"handover-{self.turn_key}", HARNESS, words.HAND_OVER, cap=min((m.cap for m in self.inflight), default=0))
            self.seen[line.text.strip()] = line
            self._write(line)
        log.info("room %s: a turn of Yerk AI's own started a call at %d of its %d tokens, asked to end after this step", self.name, n, self.window)
        self._note(words.HANDING_OVER)

    def _rest(self, covered: list[Inbound], quiet: bool) -> None:
        """A result that took in the line asking it to end (_hand_over), before its reply goes out: the message that goes on with
        what it left (go_on), its row written now, so a restart between that reply and its turn starts it all the same
        (Workers.reattach). None after a /stop, nor once a turn that went on says nothing is left (NO_REPLY, as its message asks)."""
        if not any(asks(m) for m in covered):
            return
        self.handed, went_on = None, any(goes(m) for m in covered)
        if self.stopped or self.ask_next is None or quiet and went_on:
            return
        self.rest = go_on(self.turn_key, made := self.rp.spec.audience if self.rp else "",
                          min((m.cap for m in covered if m.sender == HARNESS and not asks(m)), default=0), went_on)
        self.ledger.inbound_add(self.rest.id, self.name, GO_ON, HARNESS, len(self.rest.text), audience=made)
        if went_on:
            self.ledger.inbound_set(self.rest.id, note=LATE)

    def _no_rest(self, why: str) -> None:
        """The turn that was asked to end did not end well (its reply never went out): nothing goes on by itself."""
        self.handed, rest, self.rest = None, self.rest, None
        if rest:
            self.ledger.inbound_set(rest.id, state="abandoned", note=why)

    def _note(self, line: str) -> None:
        """A harness line on the card (a hop, a compaction) until the model's next words."""
        self.card.narration = line
        self._show()                              # the line is the harness's; the rows under it are the sessions'

    def _show(self) -> None:
        """The card to the channel with its own comparison (_card_fits) as one value (CardText), so the edit that shows the
        text makes the comparison that came with it, never the room's newest."""
        self.channel.progress(self.name, CardText.of(self.card.render(), self._card_fits()))

    def fits(self, made: str) -> Fits:
        """The comparison a post of a session's words meets right before its send: the session was made for `made` (its spec's
        audience; unstamped, "", never a change, as _answers_run reads one) and the room answers that now."""
        return Fits(made, lambda: not made or answers(made, audience(self.name, self.conf)))

    def fits_kept(self, made: str | None) -> Fits:
        """The comparison of words whose session's audience a row keeps, not a live process (the session table's row at a tool
        call's token check, a delivery's row after a restart): `made` and who the room answers now the same; none on file (None,
        "": a row from before the field) read as made for the owner alone (engine.answers), so they post in a room that answers
        the owner alone and never in one that answers people. Where no audience is known, none of the words is posted."""
        kept = str(made or "")
        return Fits(kept, lambda: answers(kept, audience(self.name, self.conf)))

    def _card_fits(self) -> Callable[[], bool]:
        """The card's comparison: every session whose words are on it (card_made: a run that changed audience mid-turn leaves
        the earlier session's rows there) and the running one were made for who the room answers now."""
        each = [self.fits(m) for m in {*self.card_made, self.rp.spec.audience if self.rp else ""}]
        return lambda: all(f() for f in each)

    def _guard(self, key: str, fits: Callable[[], bool] | None = None) -> None:
        """Before a post of the running session's words under `key` (its reply; with `fits`, _card_fits, a post of its card:
        the silent card, the owed one): the comparison handed to the channel, which makes it on its own loop inside the post's
        coroutine right before each send (DiscordChannel.post_check), where join_added changes who the room answers, so the
        two never interleave; a difference posts nothing of the session's (OtherAudience; a notice's own line alone). A
        channel with no guard posts as it did."""
        if (check := getattr(self.channel, "post_check", None)) is not None:
            check(self.name, key, fits or self.fits(self.rp.spec.audience if self.rp else ""))

    def _turn(self, batch: list[Inbound]) -> None:
        with self.lock:
            self.to_open, self.stopped, self.turning = {}, False, True
            self.midturn_said, self.midturn_at = False, 0   # a copy mid-turn: at most one a turn (_midturn)
            self.own, self.handed, self.handed_at = all(m.sender == HARNESS for m in batch), None, 0   # and one ask to end (_hand_over)
            self.ask_from = self._ask_from(batch)
            self.halt.clear()
            self.answering = {m.id for m in batch}
            self.overtook += self.fork is not None   # it runs at once on the live session; a copy compacting goes on (_precompact)
            early, self.early = self.early, False   # a card is up for it already: this turn takes it over
        self.evidence.reset()
        ctx = self.state / "rooms" / self.name / "context.md"
        if ctx.is_file():
            self.evidence.give(ctx.read_text(errors="replace"))     # the session-start file was read too
        self._new_card(words.AFTER_FAILED if any(m.after for m in batch) else words.PICKED_UP if any(m.cut for m in batch) else "", early)
        self.out_of, model = "", str(override(self.state, self.name).get("model") or self.conf.get("model") or "")   # the pinned model
        on, account = self._fall_back(model, a := self._account(model)) or (model, a)   # `on`: the model the turn runs on
        began = audience(self.name, self.conf)                  # who the run began on answering, read first (_retry_recap)
        recap, under = self._fresh_recap(began)                 # who it answers changed, a refusal fallback last turn, or /new
        moving = self._seed_fresh()                             # a moved room's seed waits for a fresh session (seed.json)
        fresh, retried, emptied, compacted, reruns, hops, hop = bool(recap) or moving, False, False, False, 0, 0, None
        recap_sid = None                       # the session that already got the recap
        kept_sid = None                        # the session whose kept pack the evidence was given
        answering = began                      # who this run's sessions are made for (_answers_run, the write)
        resend = batch
        while True:
            if self.closing:                      # the daemon is stopping: no next run, no row, no notice (Room.shutdown)
                return
            if self.stopped:                      # /stop between two runs: no next run is started or fed
                self._end(resend, words.STOPPED, "/stop", "stopped")
                return
            if not self._answers_run(answering):  # who it answers changed inside the run: as at its top (D7), nothing of the
                self._new_audience()              # earlier session reaches the next, whatever made this pass start one
                fresh, recap = True, AUDIENCE_RECAP
                under = answering = audience(self.name, self.conf)
            if (fresh or compacted) and (still := [m for m in resend if not asks(m)]):
                resend, self.handed = still, None     # that session is small again: nothing to hand over
            with self.lock:
                old = self.rp
                if (restart := old is None or not old.alive() or old.account != account or old.spec.model != on or fresh):
                    self.rp = None
            if restart:
                if old:
                    old.close()
                self._start(account, fresh=fresh)
                if fresh and self.rp:             # a seed waiting rides this session's first message: seed.json names it
                    self._seed_to(self.rp.session_id)
                fresh = False
                model = on = self.rp.spec.model if self.rp and not self.out_of else model   # the process's model is the truth: an override off the list was ignored
            assert self.rp
            if self.rp.session_id != kept_sid:    # the pack the first message of the session this process runs carried
                kept_sid = self.rp.session_id     # (none: an old session), never a session this turn replaced (a fresh start)
                self.evidence.give(kept_pack(self.state, self.name, kept_sid))
            note = recap if self.rp.session_id != recap_sid else None   # a recap rides until a session has it
            made = self.rp.spec.audience          # unstamped (""): never a change (_answers_run), its recap read as the owner's
            if made and not answers(made, answering) or note and not answers(made, under):
                self._new_audience(self.rp)       # started for others than the run's (a change after the pass's check, recap or
                note = recap = AUDIENCE_RECAP if note else None   # none) or than its recap was chosen for: what the earlier
                under = answering = self.rp.spec.audience  # session carried goes, and this process, theirs, gets the line alone
            seed = self._seed_due()                     # a moved room's fresh session: the summary it was moved with, its tail
            tail = self._tail_for(self.rp.session_id)   # a taken copy's first message: what the live session said meanwhile
            pack = self._pack_due()                     # and the recall pack, while its session is owed one, built now
            first = "\n\n".join(x for x in (*(seed[:2] if seed else ()), tail[0] if tail else "", note or "", pack or "") if x) or None
            if made and not answers(made, now := audience(self.name, self.conf)):   # read last before the write: made for
                self._new_audience()              # others than the room answers now (a change inside its start and back, or one
                fresh, recap, under, answering = True, AUDIENCE_RECAP if note else None, now, now   # while the pack was
                continue                          # built), it is never written to: the run starts fresh for who it answers
            for m in resend:                      # a report briefed for others than the session it is written into (`made`, read
                if m.made and not answers(made, m.made):   # once; unstamped, the owner's), never the conf again: the line alone,
                    m.text, m.must, m.made, m.card = m.held or words.RELAY_HELD, "", "", True   # owed to the room, card and all
                    m.along = ()                  # ... and a line of its own again, for each that went along
            drained: list[Inbound] = []           # what waited meanwhile and is written into the turn as it starts (_drain)
            with self.lock:                       # Room.stop sets `stopped` under this lock: it sees `reading`
                halted = self.stopped             # and TERMs the process, or nothing is written here
                if not halted:
                    self.pending.clear()
                    self.inflight, self.folds, self.took, self.carried = [], [], {}, []   # written now, with no turn read: no fold
                    if seed is not None and resend:       # kept before the write too, and owed as the pack is
                        self._seed_given(seed[0], seed[2])
                    if pack is not None and resend:       # kept before the write: the prompt hook takes it off by that file
                        self._pack_given(resend[0], pack)     # owed until Claude Code takes the message (_results)
                    for i, m in enumerate(resend):
                        if not any(m is x for x in self.inflight):     # else written already, along with the one before it
                            self._write(m, first if i == 0 else None)
                        self.ledger.inbound_set(m.id, state="running", attempts=m.attempt + 1, cut_turn=None)
                    if tail:
                        tail[1].unlink(missing_ok=True)   # given once: a rerun of this message goes without it
                    self.reading = True
                    drained = self._drain()
            if halted:                            # it landed while the process started
                self._end(resend, words.STOPPED, "/stop", "stopped")
                return
            self._unwait([*resend, *drained])     # written: a waiting mark comes off
            recap_sid = self.rp.session_id if note else recap_sid
            step, turn = self._results(account, hop, bool(note))
            with self.lock:
                self.reading = False
                resend = list(self.inflight)
            if step == "done" or self.closing:    # closing: the process was ended under the turn; its rows stay open
                return
            if self.stopped:                      # /stop: no rerun, hop or fresh retry, here or after a restart
                self._end(resend, words.STOPPED, "/stop", "stopped")
                return
            if step == "fresh":                   # answered on a fallback model (or /new) with messages still waiting
                fresh, (recap, under) = True, self._fresh_recap(answering)
                continue
            assert turn
            f = turn.failure
            action = f.action if f else None
            if turn.outcome == "empty" and not emptied:   # the same session once more, on a new process: it holds the day's context
                log.info("room %s: empty reply, resuming the same session once more", self.name)
                self._note(words.EMPTY_AGAIN)
                emptied = True
                self.rp.close()
                continue
            if action == "rerun" and (wait := self.failures.rerun_wait(reruns)) is not None:
                log.info("room %s: %s, rerun %d in %.0f s", self.name, f and f.source, reruns + 1, wait)
                reruns += 1
                self.halt.wait(wait)              # /stop ends the wait at once
                continue
            if action == "compact_then_rerun" and not compacted:
                compacted = True
                self._compact(account)
                continue
            if (action == "fresh_with_recap" or turn.outcome == "empty") and not retried:   # empty twice: fresh, through the recap
                log.info("room %s: %s, starting fresh with a recap", self.name,
                         "empty again" if turn.outcome == "empty" else "the session could not be resumed")
                self._note(words.NEW_SESSION)
                fresh, retried, recap, under = True, True, self._retry_recap(began), self._said_for(answering)
                continue
            if action == "hop_account" and f:
                kind = f.kind or "auth"                       # a rate limit rests the account for this model until its reset
                self.cooldowns.fail(account.name, kind, lambda r: self.failures.cooldown_seconds(kind, r),
                                    model=on if kind == "rate_limit" else "", until=rest_until(turn.resets, self.meters, account.name, kind))
                nxt = self._account(on)
                if not self.out_of and (fell := self._fall_back(model, nxt)):   # every account is out of the pinned model now
                    (on, nxt), hops = fell, 0
                if (nxt != account and hops < len(self.accounts) - 1) or on != self.rp.spec.model:   # a model switch, once; hops capped
                    log.info("room %s: %s on %s, continuing on %s", self.name, f.cls, account.name, nxt.name)
                    hop = ",".join(filter(None, [hop, f"{f.cls}:{account.name}"]))
                    hops, account = hops + 1, nxt
                    if on == self.rp.spec.model:              # the hop's own line; a model switch said its line already
                        self._note(words.MOVED.format(name=nxt.name) if str(self.conf.get("privacy", "owner")) == "owner" else words.MOVED_ON)
                    # a session that never answered may have no transcript to resume elsewhere
                    fresh = not (self.rp and (self.rp.resume_arg or self.rp.session_id in self.answered))
                    continue
            plain = self._off_model(f) or words.why(f.cls if f else None, turn.outcome)
            self._end(resend, plain, f.cls if f else turn.outcome)
            return

    def _drain(self) -> list[Inbound]:
        """Under the lock, the turn's batch just written and read from now: each message that waited meanwhile (it came while
        the process started or the room was held) and would have folded had the turn been reading (folds_into, not alone,
        the session made for whom the room answers) is written into it now as a fold, in order, never past a message of its
        own sender still waiting; the rest wait for their own turn."""
        drained: list[Inbound] = []
        if not (self.rp and self.rp.alive() and answers(self.rp.spec.audience, audience(self.name, self.conf))):
            return drained
        waiting, ahead = list(self.queue), set()
        self.queue.clear()
        for m in waiting:
            if m.alone or key(m) in ahead or not folds_into(m, self.inflight):
                self.queue.append(m)
                ahead.add(key(m))
                continue
            self._write(m, folded=True)
            self.ledger.inbound_set(m.id, state="running", folded=1, attempts=m.attempt + 1, cut_turn=None)
            drained.append(m)
        return drained

    def _end(self, resend: list[Inbound], plain: str, why: str, state: str = "failed") -> None:
        """A turn that ends unanswered: its card kept saying what was owed, its messages ledgered `state`. A message
        that folded into a failed turn after it started (seen live: a greeting during a 36-step job) is no part
        of its failure: it runs next, in order, as its own turn, its card saying so; /stop stops them all. A copy made in
        this turn (_midturn) goes: it holds the turn cut off under a summary that says to pick it up, and no reply says
        it ended."""
        resend = [m for m in resend if not asks(m)] or resend      # Yerk AI's line in it is no message to answer or run again
        own = [m for m in resend if m.id in self.answering or state != "failed"] or resend[:1]
        asked = own[0].text if own else ""
        self._guard(self.turn_key, self._card_fits())   # the owed card renders the card, the sessions' rows on it; `plain`
        notice_ids = self.channel.notice(self.name, f"{words.NOT_DONE} {words.NOT_ANSWERED}\n{plain}",   # is the harness's
                                         [m.id for m in own], card=self.card.owed(plain, asked), key=self.turn_key)
        for m in own:
            self.ledger.inbound_set(m.id, state=state, note=why, reply_ids=",".join(notice_ids))
            self._then(m, "failed", notice_ids, 0)
        with self.lock:
            old, self.rp, self.inflight, self.folds, self.took, self.carried = self.rp, None, [], [], {}, []
            self.pending.clear()
            self.queue.extendleft(reversed([replace(m, after=True) for m in resend if m not in own]))
            if self.midturn_of and self.midturn_of == self.turn_key:
                self._drop_fork("the turn the copy was made in ended unanswered")
        self._no_rest("the turn it goes on from ended unanswered")
        self._unwait(resend)                      # one never written (/stop as it started): its notice stands, the mark goes
        if old:
            old.close()

    def _off_model(self, f: Failure | None) -> str:
        """A turn that failed because its model was not found, on the model of the room's override: the
        override loses the model, so the next start is on rooms.toml's, and the room's line says so."""
        bad, usual = str(override(self.state, self.name).get("model") or ""), str(self.conf.get("model") or "")
        if not (f and f.source in ("type:model_not_found", "pattern:model") and bad and bad != usual
                and self.rp and self.rp.spec.model == bad):
            return ""
        fast = fast_on(self.state, self.name)     # off its model, fast mode goes with it, as /model's does (Yerkd.tool_settings);
        change_override(self.state, self.name, lambda over: over.get("model") == bad and (over.pop("model"), over.pop("fast", None)))   # one put on since stays
        log.info("room %s: %s was not found, the override's model dropped", self.name, bad)
        return words.BACK_ON.format(model=words.model_name(bad), usual=words.model_name(usual) if usual else words.USUAL) + (
            f"\n{words.FAST_OFF}" if fast else "")

    def _results(self, account: Account, hop: str | None, recapped: bool) -> tuple[str, Turn | None]:
        """Deliver each result of the running process until nothing waits: "done"; a failed turn:
        "failed"; a reply on a fallback model while messages still wait: "fresh"."""
        started = time.time()
        while True:
            assert self.rp
            if self.stopped:                      # /stop came between two runs: this one ends as it starts
                self.rp.end_now()
            turn = self.rp.read_turn(started, self.turn_timeout, record=False, on_event=self._on_event)
            self._fast_said(self.rp, turn.fast_note)
            if turn.context:                      # the session's size now: the idle compaction's to read
                self.context, self.grown = turn.context, True
            self.shrunk = self.shrunk or turn.compacted is not None   # Claude Code compacted it inside the turn
            if self.stopped and turn.outcome != "ok":
                turn.outcome, turn.failure = "stopped", None
            with self.lock:
                n = max(covered_by(turn.replayed, [m.sent for m in self.pending]), len(turn.accepted)) or (1 if turn.outcome == "ok" else 0)
                covered = [self.pending.popleft() for _ in range(min(n, len(self.pending)))]
                while self.pending and any(self.pending[0] is a for m in covered for a in m.along):    # one line, so one end, whatever
                    covered.append(self.pending.popleft())                                             # its replay reads
                covered = [x for m in covered for x in (m, *(a for a in m.along if not a.text))]        # said in its words: over with it
                self.carried = [m for m in (*self.carried, *self.folds) if any(m is p for p in self.pending)]   # its mark, there
                self.folds, self.took = [], {}    # its Stop has run: a fold it did not take opens the next result
                if self.pack_msg is not None and any(m is self.pack_msg for m in covered):   # Claude Code took the pack:
                    self.pack_msg = None          # the session holds it, the mark goes
                    self._pack_taken(self.rp.session_id)
            ids = [m.id for m in covered]
            asked, self.handed_at = words.HANDED_OVER.format(n=self.handed_at, window=self.window) if self.handed_at else "", 0
            turn_id = self.rp.record(turn, ids, hop=hop, recap=1 if recapped else None, turn_key=self.turn_key, out_of=self.out_of or None,
                                     note="; ".join(x for x in (COMPACTED_IN_TURN if turn.compacted is not None else "", asked) if x)
                                     or None)     # the room card counts the first
            if turn.outcome != "ok":
                return "failed", turn
            self.cooldowns.clear(account.name, model=self.rp.spec.model)
            self.answered.add(self.rp.session_id)
            self._seed_taken(self.rp.session_id)  # a moved room's seed answered on its session: owed no more
            why = next((f[11:] for f in turn.flags if f.startswith("hook_error:")), "")   # Claude Code said a hook failed
            if why and not self.hooked and not self.hooks_warned:    # and none reached the daemon: the gates and the
                self.hooks_warned = True          # per-message context are off; said once per process, never per turn
                log.error("room %s: no hook call reached the daemon, turn %s: %s", self.name, self.turn_key, why)
                self.ledger.gate(room=self.name, session_id=self.rp.session_id, turn=self.turn_key, gate="hooks",
                                 decision="dead", tool="", rule="no-hook-call", detail=why[:300])
                self.channel.notice(self.name, f"{words.NOT_DONE} {words.HOOKS_DEAD}", [], key=f"{self.turn_key}:hooks")
            card = None
            if turn.fallback_model:                # which model: the turn's ledger row; the fresh start, failures.toml's action
                fresh = turn.failure is not None and turn.failure.action == "fresh_next_turn"
                card = f"{words.WORKING} {words.BACKUP[0]}" + (f"\n{words.SUB}{words.BACKUP[1]}" if fresh else "")
                if fresh:
                    self.fresh_next = REFUSAL_RECAP
            text = turn.text
            if covered and all(m.cap for m in covered):         # harness messages only: held to their cap
                text = fit(text, min(m.cap for m in covered), [m.must for m in covered])
            quiet = text.strip() == words.NO_REPLY            # read, nothing to add (a watched channel's message): no post
            how, said = self._no_card(ids, covered) if quiet else ("", [])
            self._rest(covered, quiet)            # asked to end: what goes on with it, on record before its reply is out
            try:
                if not said:                      # else its answer met its own comparison as it went out, and this end says no more
                    self._guard(self.turn_key, self._card_fits() if quiet and not how else None)   # a silent turn's post is its card
                if how:
                    self.channel.silent(self.name, ids, None, key=self.turn_key, how=how)
                    reply_ids = said
                elif quiet:
                    head = f"{words.NOT_DONE} {words.NO_VERDICT}" if self._owed_verdict(ids) else f"{words.DONE} {words.QUIET}"
                    reply_ids = self.channel.silent(self.name, ids, self.card.render(head=head), key=self.turn_key)
                else:
                    reply_ids = self.channel.reply(self.name, text, ids, card, key=self.turn_key)
                    self.last_reply, self.reply_for = text.strip().split("\n")[0][:160], self.rp.spec.audience
            except OtherAudience:                 # the room answers others now: nothing posted; its messages run fresh for them (D7)
                log.info("room %s: turn %s not posted, who the room answers changed since its session was made", self.name, self.turn_key)
                self._blank_card()                # the same turn on a card of theirs alone: with this session's audience left on it no
                                                  # later quiet end matches (_card_fits), and its message ran again without end
                self.ledger.refused(self.name, self.turn_key, self.rp.session_id)   # the key is kept: its reply's parts give it up
                self.channel.open_card(self.name, self.card.render())   # up while their run works, as each turn's start opens one:
                self._no_rest("who the room answers changed")
                with self.lock:                                         # its quiet end, a stop and an answer settle it as any card
                    self.pending.extendleft(reversed([m for m in covered if not asks(m)]))
                    self.inflight, self.to_open, self.reading = list(self.pending), {}, False
                return "fresh", turn
            rest, self.rest = self.rest, None
            if rest and self.ask_next:            # ahead of the pump that the turn's own end asks for (_then)
                self.ask_next(self.name, rest)
            now = time.time()
            for m in (m for m in covered if not asks(m)):
                self.ledger.inbound_set(m.id, state="answered", answered=now, turn_id=turn_id, reply_ids=",".join(reply_ids),
                                        **({"note": "silent"} if quiet else {}))
                self._then(m, "answered", reply_ids, len(text))
            with self.lock:
                self._said(covered, text, now)    # a copy compacting: the exchange rides to it (_tail)
                self.inflight = list(self.pending)
                self.own = all(m.sender == HARNESS for m in self.pending)     # who the next result, if one comes, is for
                self.to_open = {}
                if not self.pending or self.fresh_next:
                    self.reading = False          # from here a new message queues for the next turn
                    return ("fresh" if self.pending else "done"), turn
            started, hop, recapped = time.time(), None, False
            self._new_card()

    def _no_card(self, ids: list[str], covered: list[Inbound]) -> tuple[str, list[str]]:
        """Why a quiet end (a final of exactly NO_REPLY) leaves no card, and the posts that answered its messages: the turn had
        posted its answer, its own sends still standing in this room (Ledger.turn_posts; one the owner's command line made
        meanwhile has this turn's key and no session's words, OWN: not the turn's), or nobody typed for it: every message it
        covered came from Yerk AI itself (a note, a watch's finding, a worker's report, an answer that came back) and none of them
        asks for its card (Inbound.card). ("", []): the card is kept saying how it ended, so a message somebody typed never looks
        unread, and always where a verdict was owed."""
        if self._owed_verdict(ids):
            return "", []
        if said := [str(r["message_id"]) for r in self.ledger.turn_posts(self.name, self.turn_key) if r["audience"] != OWN]:
            return words.CARD_SPOKE, said
        return words.CARD_NONE if covered and all(m.sender == HARNESS and not m.card for m in covered) else "", []

    def _owed_verdict(self, ids: list[str]) -> bool:
        """A `watch_audit` room's turn on a message its inbound row places in the channel the room watches: a verdict was owed,
        so a final of NO_REPLY keeps its card as NO_VERDICT, never as QUIET. A relay's row or a note's is in neither channel."""
        watched = str(self.conf.get("watch") or "").partition(":")[2]
        return self.conf.get("watch_audit") is True and any((self.ledger.inbound_get(i) or {}).get("channel") == watched for i in ids)

    def _then(self, m: Inbound, state: str, ids: list[str], chars: int) -> None:
        if m.then:
            try:
                m.then(state, ids, chars)
            except Exception:                    # a harness callback never stops the room
                log.exception("room %s: the callback of %s failed", self.name, m.id)

    def _compact(self, account: Account) -> None:
        """/compact in the room's session (resumed when its process is gone), before the rerun."""
        with self.lock:
            alive = self.rp is not None and self.rp.alive()
        if not alive:
            self._start(account)
        self._note(words.COMPACTING)
        log.info("room %s: compact ended %s", self.name, self._slash_compact().outcome)

    def _slash_compact(self) -> Turn:
        """/compact, both paths' one call: no text comes back, so a row that compacted says so, never a failed turn."""
        assert self.rp
        t = self.rp.read_turn(self.rp.send(self.compact_line), self.turn_timeout, record=False)
        t.outcome = "compacted" if t.compacted is not None and t.outcome in ("ok", "empty") else t.outcome
        if t.outcome == "compacted":              # the whole prompt from here, the row's and _compact_held's
            t.context = self.rp.size() or t.context
        self.shrunk = self.shrunk or t.outcome == "compacted"   # a copy made before it is moot
        self.rp.record(t)                         # read by yerk status --json's failed turns
        return t
