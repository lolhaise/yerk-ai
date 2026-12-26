"""Yerk AI in Discord, through the discord.py library: one connection that reads only the channels rooms.toml names and posts their cards and replies.

- Every other channel is ignored before anything is read: no reply, no reaction, no history.
- A room's `watch` channel is read as its own and written to only by an owner room's own `ask` (ask): what it sends,
  its card, its typing signal and its reactions go to its own channel only; a slash command there gets one ephemeral line.
  A message taken there waits (Hold) for the answer of the assistant there (`watch_assistant`), counted again from its
  progress card's newest edit while that card is up (CARD_PATIENCE waits at most), then reaches the room in one turn with
  it, under a line saying it was sent to that assistant; the room's ask, one post there under a mention of that assistant,
  waits the same way, ASK_WAIT at least, and its answer comes back as a turn of its own. Another assistant's message there (`[watch] assistants` in
  yerkd.toml) is filed under its own role once it has settled (SETTLE), its progress card never, and never answered;
  its files, there or in the room's own channel, are saved to the room's inbox as a person's are (_keep).
- One read past those channels: the message whose link `watch` or `attachments` is handed, in an owner's room anywhere
  in its own server, read once for the files attached to it (pull, files), which are saved as a person's files are.
- Only the owner, the people a room lists (`people` in rooms.toml, and those the owner had it answer by asking, the
  people tool), in test mode the listed webhooks, and in a person's room's own channel the webhooks of a site that posts
  its person's words (the people tool's `site`, answered as that person, never the owner), are answered; in a room that
  answers more than one person, a line above each one's message names who sent it (said). Webhook senders pass a loop
  guard (lifted/loopguard.py) so a runaway script cannot run the room.
- A message is ledgered by its Discord id before anything runs, then acked with a reaction. Its
  files are staged in the room's inbox under their own names, a ledger row each; a file that
  cannot be fetched gets a visible "could not fetch NAME" and the turn still runs. Every notice
  takes its words from words.py (STYLE.md): state first, no path, no status code.
- A turn owns one card: posted when the turn starts, edited from the stream (the first edit at
  once, then at most one a second, the latest text winning), replaced by the reply, or kept and
  edited to say what was owed when the turn ends with nothing to show. A worker owns one too
  (workers.py), on the same cadence, kept through a restart and settled when the worker ends.
- Every outbound part has an idempotency key (the turn's key and the part's index) and its row in
  the delivery ledger before it is posted; the key is also the post's nonce, so Discord itself
  returns the first message for a repeat within its window. On start, parts a crash left
  unconfirmed are posted once, labelled, unless the room already shows them (a file: from its
  outbox snapshot, found by name and size); then messages a crash left open run again once,
  marked, told which files are already in the room, and messages that arrived while the daemon
  was down are read from the room's own history, filed and run.
- A sender's edits and deletes of their own messages: one still waiting is revised or dropped before it runs;
  an edit of one already run comes in again, marked; a reply says which message it answers.
- Replies: the final text only, split under 2,000 characters, never inside a code block.
- Files: one path (`send_file`): a snapshot under a new name in the room's outbox, size and type
  checked against what the bot can send (measured, BOT_UPLOAD), the message id recorded, a
  visible notice on any miss that names the limit (in exact bytes only where MB would read the same).
  A script (SCRIPTS) goes to a room that answers the owner alone; a program (FORBIDDEN) to none.
- A saved card's or login's detail (the `saved` tool, on the owner's own word): one post in the room naming it, never a
  value, with one button; the owner's tap is answered where only the owner sees it, deleted after `[discord]
  reveal_seconds`; the offer's token only in the state's secrets until its tap or its end. Never a direct message.
- Slash commands (/model, /effort, /new, /stop, /status, /fast, /login, /card, /saved): on connect exactly this install's, on the
  guilds its rooms live in, never global; the owner's only (/login a person's too, in their own room, as its own login),
  in a room only, each the daemon method
  the room's tool or `yerk` command calls; every answer ephemeral, inside Discord's three seconds;
  /status's from what is on hand, the meters asked now edited into it once they come.
  `[discord] commands = false` in yerkd.toml: none registered, none answered.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import mimetypes
import os
import re
import secrets
import shutil
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Awaitable, Callable, Coroutine, TypeVar
from zoneinfo import ZoneInfo

import aiohttp
import discord
from discord.http import handle_message_parameters
from discord.utils import snowflake_time, time_snowflake

from .. import addons, cuts, files as extracted, nolink, pictures, status, transcribe, watch, words
from ..config import EFFORTS, audience, owner_alone, room_id, uncapped, write_private
from ..ledger import OPEN, Ledger
from ..lifted.loopguard import LoopGuard
from ..lifted.split import split_message
from ..memory import ASSISTANT, heard_then
from ..room import HARNESS, OWN, SEVERAL, TRUST, Inbound, OtherAudience, Room
from . import page

log = logging.getLogger("yerk.discord")
T = TypeVar("T")
LIMIT = 1950          # Discord's 2,000 less room for the redelivery label
MAX = 2000
ACK, DONE, FAILED = "\N{EYES}", "\N{WHITE HEAVY CHECK MARK}", "\N{WARNING SIGN}"
TAKEN, WAIT = words.TAKEN_MARK, words.WAIT_MARK    # taken into the running reply; queued behind it
REDELIVERED = words.SUB + words.SENT_AGAIN    # the line above a part posted again after a restart
MIN_EDIT = 1.0        # seconds between card edits after the first
TYPING_EVERY = 8.0    # the typing signal is refreshed this often while nothing is visible (Discord shows it ~10 s)
FORBIDDEN = {".exe", ".com", ".scr", ".msi", ".dll", ".jar", ".apk", ".lnk", ".reg", ".hta", ".cpl", ".pif"}   # no room takes one
SCRIPTS = {".ps1", ".bat", ".cmd", ".vbs"}   # text read before it runs: only a room that answers the owner alone takes one (need 205)
# What the bot can send, measured 2026-10-17 through discord.py's own send with the bot's token in
# the test room's guild (boost tier 1, which discord.py's table puts at 10,485,760): 20,971,520
# bytes sent, 20,971,521 refused with 413 / 40005 "Request entity too large". Discord's answer wins
# over the library's table; a guild the table puts higher (tier 2 and 3) keeps the table's number.
BOT_UPLOAD = 20 * 1024 * 1024
VOICE_FLAG = 1 << 13  # IS_VOICE_MESSAGE: one audio attachment, no content (Discord's Message Resource, read 2026-10-22)
REPLY_MAX = 300
SIDE_KEY = "btw-"      # the key of a side question's answer, before the command's own id (Yerkd.room_side)
QUICK = 1.0           # seconds a slash command may take before its answer is deferred (Discord gives three)
TOKEN_LIFE = 900.0    # seconds an interaction's token lives: its answer can be edited or deleted till then
OFFER_LIFE = 300.0    # seconds a saved secret's offer (its button in the room) answers the owner's tap; then it ends
RETRY = 60.0          # seconds before a channel is read again after a message the ledger could not take (disk-full drill b)
JUST_MADE = 3600.0    # seconds a channel with no ledgered message is read from its making on (catch_up)
SETTLE = 30.0         # seconds another assistant's message sits with no edit or delete before it is filed (its card never is)
ANSWER_SETTLE = 6.0   # seconds its message sits with no edit before it is the answer a held message waits for
WATCH_WAIT = 150.0    # rooms.toml `watch_wait` unset: the most seconds a held message waits for that answer
CARD_PATIENCE = 3     # while that assistant's progress card is up, a held message waits at most this many `watch_wait`s
CARD_GONE = 30.0      # seconds a held message still waits once that card is deleted with no answer: its turn has ended
CARD_ROWS = tuple(e.replace("\ufe0f", "") for e in words.OPENCLAW_ROWS.split())   # U+FE0F dropped: Discord may not keep it
CARD_STEPS = re.compile(re.escape(words.SUB + words.STEP_N.format(n="")) + r"\d+")   # Yerk AI's own card in a room with people
ANSWER_MAX = 2500     # characters of the answer the room reads, its whitespace folded
ASK_WAIT = 600.0      # the least seconds a room's own ask (`ask`) waits for the answer there, a step's while; its card's patience too
ASK_LOOK = 50         # messages read back for the assistant `ask` mentions, when [watch] assistants lists more than one
ASK_MENTION = re.compile(r"^<@!?\d+>\s*")   # the mention an ask's post opens with (words.ASK_POST)
# a channel an ask's `channel` names by its id (need 204): a channel's or a message's link, a mention as Discord writes one, the id
CHANNEL_BY_ID = re.compile(r"https://(?:(?:www|ptb|canary)\.)?discord(?:app)?\.com/channels/\d+/(\d{1,20})(?:/\d{1,20})?/?|<#(\d{1,20})>|(\d{1,20})")
SAID = (discord.MessageType.default, discord.MessageType.reply)   # what a person types; the rest are Discord's lines
LOST = (aiohttp.ClientError, OSError, asyncio.TimeoutError)        # a post that died on the connection, taken or not
CUT = (aiohttp.ClientError, asyncio.TimeoutError)                  # a file's download cut off or timed out: once more (stage)
CUT_MOST = 3          # restarts a room asked for itself that cut one message's reply, each taken up again; one more ends it (_reopen)
OFFERS = "offers.json"     # in the state's secrets: each live offer of a saved secret, its token, room, post and due; no value
OFFER_ID = "yerk-saved:"  # an offer's button: its custom_id is this and the offer's single-use token
SETUP_ID = "yerk-setup:"  # the setup card's buttons and form: this, an entry's name and on, off or ask; no token, no state
SETUP_ROW = 5             # buttons to a row of the setup card's post


def submitted(components: list[Any]) -> list[tuple[str, str]]:
    """A form's submitted fields, (custom_id, value) each, from its components as Discord sends them (labels or rows)."""
    out: list[tuple[str, str]] = []
    for c in (c for c in components if isinstance(c, dict)):
        if "custom_id" in c and "value" in c:
            out.append((str(c["custom_id"]), str(c["value"])))
        out += submitted([*(c.get("components") or []), *([c["component"]] if isinstance(c.get("component"), dict) else [])])
    return out


class DeliveryFailed(RuntimeError):
    """A part Discord did not take: its post lost on the connection, then the one retry under its nonce failed too."""


def commands() -> list[dict[str, Any]]:
    """Exactly this install's slash commands, in the shape Discord's bulk overwrite takes. /model's argument (an account, a
    model or both) is suggested as the owner types (autocomplete, DiscordChannel._suggest), never offered as choices: a
    command's choices show to everyone in its guild, a people room's people too, a suggestion only to the one typing."""
    def pick(name: str, values: list[str] | None) -> list[dict[str, Any]]:
        return [{"type": 3, "name": name, "description": words.CHOICE[name], "required": False,
                 **({"choices": [{"name": v, "value": v} for v in values][:25]} if values else {"autocomplete": True} if values is None else {})}]
    opts = {"model": pick("model", None) + pick("account", []), "effort": pick("effort", [*EFFORTS, "default"]), "fast": pick("fast", ["on", "off"]),
            "btw": [{"type": 3, "name": "question", "description": words.CHOICE["question"], "required": True}],
            "login": [{"type": 3, "name": n, "description": words.CHOICE[n], "required": True} for n in ("name", "site", "user", "password")],
            "card": [{"type": 3, "name": n, "description": words.CHOICE[n], "required": n in ("card", "number", "expiry", "cvc")}
                     for n in ("card", "number", "expiry", "cvc", "holder", "postal")],
            "saved": [{"type": 3, "name": n, "description": words.CHOICE["saved" if n == "name" else n], "required": n == "name"} for n in ("name", "part")]}
    return [{"type": 1, "name": n, "description": what, "options": opts.get(n, [])} for n, what in words.COMMANDS.items()]


def revealed(kind: str, name: str, parts: dict[str, str], wait: float) -> str:
    """A saved card's or login's parts as the owner reads them (the answer to the owner's tap on a `saved` offer, /saved's
    answer): its name and kind, a line per part with its value inside Discord's spoiler marks, shown once tapped, then when
    the message goes."""
    gone = words.REVEAL_GONE.format(n=f"{wait:g}") if wait else words.REVEAL_KEPT
    return "\n".join([f"{name} ({kind})", *(f"{p} ||{v}||" for p, v in parts.items()), gone])


def upload_limit(ch: Any) -> int:
    """The largest file this room takes, in bytes."""
    return max(BOT_UPLOAD, int(getattr(getattr(ch, "guild", None), "filesize_limit", 0) or 0))


def made_of(fits: Callable[[], bool] | None) -> str | None:
    """The audience a delivery's rows keep (its `audience` column): their post's comparison's (room.Fits), so a redelivery
    after a restart compares the same (redeliver); OWN for a post that meets none (Yerk's own line, the owner's command line);
    None, read as made for the owner alone, for a comparison that names no one audience."""
    return OWN if fits is None else getattr(fits, "made", None)


def nonce_for(key: str) -> str:
    """A delivery key as the post's nonce (Discord takes 25 characters)."""
    return key if len(key) <= 25 else hashlib.sha256(key.encode()).hexdigest()[:25]


def refusal(e: Any, limit: int) -> str:
    """Why Discord turned a file down, in plain words; its status and text go to the log."""
    log.warning("discord refused a file: %s %s", e.status, str(e.text or e)[:200])
    if e.status == 413 or getattr(e, "code", None) == 40005:
        return words.file_why("too large", limit=words.size(limit))
    return words.file_why("refused")


class VoiceFile(discord.File):
    """A voice message's one attachment with the duration_secs and waveform Discord reads beside it (its Message Resource,
    Voice Messages, read 2026-10-22); discord.py's File carries neither."""

    def __init__(self, path: str, name: str, meta: dict[str, Any]) -> None:
        super().__init__(path, filename=name)
        self.meta = meta

    def to_dict(self, index: int) -> dict[str, Any]:
        return {**super().to_dict(index), "duration_secs": self.meta["duration"], "waveform": self.meta["waveform"]}


def safe_name(name: str) -> str:
    """A file name that stays one path segment."""
    name = re.sub(r"[^\w.\- ]+", "_", Path(name).name).strip(" .") or "file"
    return name[:120]


def file_type(name: str, given: str | None = None) -> str:
    return (given or mimetypes.guess_type(name)[0] or "application/octet-stream").split(";")[0]


def message_text(m: Any, files: list[dict[str, Any]] | None = None, reply: str = "", reads: dict[str, str] | None = None) -> str:
    """The message body (mentions as names), with what it replies to and its files listed (staged path, or why it is missing)
    so none is dropped unseen, a voice note with the line that it is heard only through the transcribe tool, a video with the
    line that it is seen only through the watch tool, a type an installed add-on reads with the line naming its tool (`reads`,
    addons.reads). Without `files`, the attachments as Discord lists them."""
    lines = [reply, str(getattr(m, "clean_content", None) or m.content or "")]
    if files is None:
        files = [{"name": a.filename, "size": a.size, "type": file_type(a.filename, getattr(a, "content_type", None)),
                  "ok": False, "error": "not staged"} for a in getattr(m, "attachments", []) or []]
    for f in files:
        if f.get("ok"):
            lines.append(f"[attachment] {f['name']}, {f['type']}, {f['size']:,} bytes, saved at {f['path']}{shrunk(Path(f['path']))}")
            lines += [words.VOICE_NOTE.format(name=f["name"])] if transcribe.is_audio(f["name"], f["type"]) else []
            lines += [words.VIDEO_FILE.format(name=f["name"])] if watch.is_video(f["name"], f["type"]) else []
            lines += [words.ADDON_READS.format(name=f["name"], tool=t) for k, t in (reads or {}).items() if fnmatchcase(f["type"], k)][:1]
            lines += [words.FILE_TEXT.format(path=f["text"])] if f.get("text") else []
        else:
            lines.append(f"[attachment] {f['name']}: could not be fetched ({f.get('error', 'unknown')})")
    return "\n".join(x for x in lines if x).strip()


def shrunk(path: Path) -> str:
    """The [attachment] line's clause on a picture past what Read shows, pictures.EDGE pixels on its long side: its size
    off its header (pictures.size), and that zoom reads its small print; "" for any other file."""
    dims = pictures.size(path) if pictures.is_picture(path) else None
    return words.SHRUNK.format(w=dims[0], h=dims[1], edge=pictures.EDGE) if dims and max(dims) > pictures.EDGE else ""


def fault(e: BaseException) -> str:
    """An exception for a log line: its type, then its text where it has one (a timeout's is empty)."""
    return f"{type(e).__name__}: {e}" if str(e) else type(e).__name__


def asked_why(e: BaseException) -> str:
    """Why an ask was not posted or its channel not read: Discord's own words for a refusal (its text, else its status), else
    that it did not answer (a connection lost or timed out)."""
    return str(e.text or e.status)[:120] if isinstance(e, discord.HTTPException) else words.ASK_DOWN


def channel_named(given: str) -> int | None:
    """The channel an ask's `channel` names by its id (CHANNEL_BY_ID), None for one named by its name."""
    m = CHANNEL_BY_ID.fullmatch(given.strip())
    return int(next(g for g in m.groups() if g)) if m else None


def folded(name: str) -> str:
    """A channel's name as a person says it and as Discord shows it alike ("#Garden Club", "garden-club", "garden_club"): the #
    in front, the case and the spaces, hyphens and underscores between its words set aside."""
    return " ".join(w for w in re.split(r"[\s_-]+", name.strip().lstrip("#").casefold()) if w)


def unfetched(m: Any, e: BaseException) -> list[dict[str, Any]]:
    """Each file of message `m` as one not fetched, and why: what its turn is handed when the staging itself raised."""
    return [{"name": a.filename, "size": int(a.size or 0), "type": file_type(a.filename, getattr(a, "content_type", None)),
             "ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"} for a in getattr(m, "attachments", []) or []]


def shown(user: Any) -> str:
    """A person's name as the server shows it: their display name, else their handle."""
    return str(getattr(user, "display_name", None) or getattr(user, "name", None) or words.A_PERSON)


def stamp(m: Any, edit: bool = False) -> float:
    """A message's own time (with `edit`, its last edit's) in epoch seconds; now, for one that carries none."""
    at: Any = (getattr(m, "edited_at", None) if edit else None) or getattr(m, "created_at", None)
    return at.timestamp() if hasattr(at, "timestamp") else time.time()


def author_of(m: Any) -> str:
    """Who sent a message, as Inbound.by carries it (Room's key: one person's message never joins another's turn): a site's
    webhook id, else its author's Discord id."""
    return str(m.webhook_id) if getattr(m, "webhook_id", None) else str(m.author.id)


def replied(m: Any) -> str | None:
    """The id of the message a Discord reply answers, or None for a message that is no reply."""
    ref = getattr(m, "reference", None)
    return str(ref.message_id) if ref is not None and getattr(ref, "message_id", None) and getattr(m, "type", None) == discord.MessageType.reply else None


def is_card(text: str) -> bool:
    """A progress card, which says its sender is still at work: a line that starts as an OpenClaw tool row does (CARD_ROWS),
    or Yerk AI's own card in a room with people (card.py): a state mark and its holding line first, "-# step N" last."""
    lines = [x.strip() for x in str(text or "").splitlines() if x.strip()]
    if any(x.replace("\ufe0f", "").startswith(CARD_ROWS) for x in lines):
        return True
    mark = lines[0].startswith((words.WORKING, words.DONE, words.NOT_DONE)) if lines else False
    return mark and len(lines) > 1 and bool(CARD_STEPS.fullmatch(lines[-1]))


class Hold:
    """The messages taken in a room's watched channel while one waits for the answer of the assistant there: one turn
    with that answer once it settles, or with the line that it had not come once `watch_wait` (rooms.toml) runs out
    after the newest of them. Outside the room's `order` chain until then, so its own channel never waits on it."""

    def __init__(self, room: Room) -> None:
        self.room, self.bar, self.at = room, 0, 0.0          # the newest message's id and its own time: the answer comes after
        self.msgs: dict[str, tuple[Any, str, str, int]] = {}  # message id -> (message, sender, what recover adds, attempts)
        self.cut: dict[str, tuple[tuple[str, str, str], ...]] = {}   # message id -> its Inbound.cut, one a restart cut the reply to
        self.answer: Any = None                               # the first of the assistant's messages after `bar` to settle
        wait = getattr(room, "conf", {}).get("watch_wait", WATCH_WAIT)
        self.wait = float(wait) if isinstance(wait, (int, float)) else WATCH_WAIT
        self.timer: asyncio.TimerHandle | None = None
        self.judging: dict[str, asyncio.TimerHandle] = {}    # the assistant's message id -> its ANSWER_SETTLE wait
        self.cards: dict[str, float] = {}                     # its progress card's id -> that card's newest edit, while up
        self.gone: float | None = None                        # the wait's end once its last card went with no answer

    def due(self) -> float:
        """When the wait runs out: `wait` after the newest message, or after the newest edit of the assistant's card while one
        is up, CARD_PATIENCE waits after that message at most; once the card has gone, `gone`."""
        if self.gone is not None:
            return self.gone
        return min(max([self.at, *self.cards.values()]) + self.wait, self.at + CARD_PATIENCE * self.wait)


class DiscordChannel:
    def __init__(self, token: str, owner: int | None, test_senders: list[int], ledger: Ledger,
                 client: Any = None, guard: LoopGuard | None = None, state: Path | None = None,
                 capture: Callable[..., bool] | None = None, daemon: Any = None, taste: Callable[[str, str], Any] | None = None,
                 assistants: frozenset[int] = frozenset(), word: Callable[[str, str, str, str | None], Awaitable[bool]] | None = None,
                 reveal: float = 300.0):
        self.token, self.owner, self.test_senders, self.ledger = token, owner, set(test_senders), ledger
        self.reveal_s, self.clock = reveal, time.time   # [discord] reveal_seconds: a saved secret's shown answer stays this long
        self.assistants = assistants              # other assistants' user ids: filed where a room watches, never answered
        self.settling: dict[str, asyncio.TimerHandle] = {}   # message id -> an assistant's message waiting to settle
        self.kept: dict[str, asyncio.Future[list[dict[str, Any]]]] = {}   # an assistant's message id -> its files saved (_keep)
        self.held: dict[str, Hold] = {}           # room name -> what its watched channel's messages wait on
        self.asking: set[str] = set()             # rooms whose ask (`ask`) is on its way there, not yet in its hold
        self.state = state
        self.daemon = daemon                      # the slash commands' methods (daemon.Yerkd), or None: off
        self.capture = capture                    # the day's log (memory.DailyLog.capture), or None
        self.taste = taste                        # the owner's verdict on a room's last reply (daemon.Yerkd.taste_heard), or None
        self.word = word                          # the owner's word on a text card, read before a turn (daemon.Yerkd.texting_word)
        self.rooms: dict[int, Room] = {}          # channel id -> room: its own, and the one it watches
        self.names: dict[str, int] = {}           # room name -> its own channel id, where everything goes
        self.cards: dict[str, Any] = {}           # room name -> its open card
        self.closed: set[str] = set()             # a worker's card closed POST_OTHERS: never posted or edited again (worker_card)
        self.want: dict[str, str] = {}            # a card's key -> the text waiting (a CardText: its comparison with it)
        self.checks: dict[tuple[str, str], Callable[[], bool]] = {}   # (room, a post's key) -> Room.fits
        self.shown: dict[str, str] = {}
        self.edited: dict[str, float] = {}        # room name -> when its card was last edited
        self.locks: dict[str, asyncio.Lock] = {}
        self.marking: dict[str, asyncio.Lock] = {}    # a room's marks on messages, in the order asked (_mark)
        self.order: dict[str, asyncio.Future[None]] = {}   # room name -> the last message taken, until it is in the room
        self.guard = guard or LoopGuard()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.connected = False                   # /status: the gateway said ready (yerk deploy's proof)
        self.recovered = False
        self.began = datetime.now(timezone.utc)   # a post older than this is an earlier process's (_unrecorded)
        self.edits: dict[str, str] = {}           # message id -> the edit already taken (its edited_at)
        self.people: dict[int, frozenset[int]] = {}   # channel id -> the user ids answered there besides the owner
        self.sites: dict[int, frozenset[int]] = {}    # a room's own channel id -> the webhooks answered there as its person
        self.known: dict[int, str] = {}           # user id -> the name the server shows them by (_meet), once fetched
        self.after_recover: list[Callable[[], Awaitable[None]]] = [self.resume_offers]   # once, after the rooms recovered
        self.room_back: list[Callable[[str], Awaitable[None]]] = []   # each room's own, once its channel is recovered (daemon.rehand)
        self.typing: dict[str, asyncio.Task[None]] = {}   # room name -> its typing refresh, while nothing is visible
        self.later: set[asyncio.Future[Any]] = set()      # what runs with nobody waiting for it, held until it is done (_apart)
        self.retry: set[int] = set()              # channels read again in RETRY s: a message the ledger could not take
        self.told: set[int] = set()               # threads told in this process that no thread is read (in_thread)
        if client is None:
            intents = discord.Intents.none()
            intents.guilds = intents.guild_messages = intents.message_content = True
            client = discord.Client(intents=intents, max_messages=None, chunk_guilds_at_startup=False,
                                    member_cache_flags=discord.MemberCacheFlags.none())
        self.client = client
        client.event(self.on_ready)
        client.event(self.on_message)
        client.event(self.on_raw_message_edit)    # raw: with no message cache these are the only ones
        client.event(self.on_raw_message_delete)
        client.event(self.on_interaction)

    def add_room(self, channel_id: int, room: Room, watch: int | None = None, people: frozenset[int] = frozenset(),
                 sites: frozenset[int] = frozenset()) -> None:
        """The room's own channel, the one it watches (read as its own), the people it answers there besides the owner, and
        the webhooks it answers in its own channel alone as its person (`sites`, Yerkd.sites_on)."""
        self.names[room.name] = channel_id
        for cid in (channel_id, watch) if watch else (channel_id,):
            self.rooms[cid], self.people[cid] = room, people
        self.sites[channel_id] = sites

    def drop_room(self, name: str) -> None:
        """add_room undone (Yerkd.room_drop): no message of its channels is room `name`'s from now on. Each map is made new, never
        cut in place, so a loop over one that waits half way (on_ready's) ends on the map it began with."""
        mine = {c for c, r in self.rooms.items() if r.name == name}
        self.rooms = {c: r for c, r in self.rooms.items() if c not in mine}
        self.people = {c: ids for c, ids in self.people.items() if c not in mine}
        self.sites = {c: ids for c, ids in self.sites.items() if c not in mine}
        self.names = {n: c for n, c in self.names.items() if n != name}

    def forget(self, name: str, others: frozenset[int] = frozenset()) -> None:
        """What the adapter keeps of room `name` in memory beside add_room's maps, which drop_room cuts (Yerkd.forget): its card and
        the texts shown on it or waiting for it, its posts' comparisons (each holds the Room), its line of messages, its locks and its
        typing, what its watched channel waits on, an assistant's files saved for it, and the server's names of its people who
        are in no other room (`others`, the ids those answer)."""
        for kept in (self.cards, self.want, self.shown, self.edited, self.locks, self.marking, self.order):
            kept.pop(name, None)
        for k in [k for k in self.checks if k[0] == name]:
            del self.checks[k]
        self.asking.discard(name)
        if (typing := self.typing.pop(name, None)) is not None:
            typing.cancel()
        if (h := self.held.pop(name, None)) is not None:
            for t in (h.timer, *h.judging.values()):
                if t is not None:
                    t.cancel()
        for mid, t in [(m, t) for m, t in self.settling.items() if any(getattr(a, "name", None) == name for a in t._args or ())]:
            t.cancel()
            del self.settling[mid]
        for mid, f in [(m, f) for m, f in self.kept.items() if f.done() and not f.cancelled() and f.exception() is None]:
            if any(f"/rooms/{name}/" in str(x.get("path")) for x in f.result()):
                del self.kept[mid]
        for i in {i for c, r in self.rooms.items() if r.name == name for i in self.people.get(c, ())} - others:
            if i != self.owner:
                self.known.pop(i, None)

    def answer(self, room: str, people: frozenset[int]) -> None:
        """The people `room` answers besides the owner from its next message on, in both channels add_room gave it (the
        people tool's change, Yerkd.tool_people)."""
        for cid in (c for c, r in self.rooms.items() if r.name == room):
            self.people[cid] = people

    def hear(self, room: str, sites: frozenset[int]) -> None:
        """The webhooks `room` answers as its person from their next message on, in its own channel alone (the people tool's
        `site` and `drop`, Yerkd.tool_people)."""
        self.sites[self.names[room]] = sites

    async def site(self, room: str, cid: int | None, mid: int) -> tuple[int, str]:
        """Which webhook sent message `mid` in `room`'s own channel (`cid`, from a link, must be it), for the people tool's
        `site`: its id and the name it posted under; watch.Failed in words for a message elsewhere, not there or unread, one
        no webhook sent (a person's, a bot's, Yerk's own answer to a slash command, another assistant's), or a test sender's,
        which yerkd.toml has answered as the owner."""
        if cid not in (None, self.names[room]):
            raise watch.Failed(words.SITE_NOT_THERE)
        m = await self._read(room, self.names[room], mid, False, words.SITE_NOT_THERE)
        a, hook = m.author, getattr(m, "webhook_id", None)
        if not hook or a.id == self._me() or a.id in self.assistants or getattr(m, "interaction_metadata", None) is not None:
            raise watch.Failed(words.SITE_NOT_WEBHOOK)
        if hook in self.test_senders:
            raise watch.Failed(words.SITE_TEST_SENDER)
        return int(hook), str(getattr(a, "name", "") or "")

    async def author(self, room: str, cid: int | None, mid: int) -> tuple[int, str]:
        """Who wrote message `mid` in `room`'s own channel (`cid`, from a link, must be it), for the people tool: their user
        id and handle, (0, "") for the owner; watch.Failed in words for a message elsewhere, not there, unread, or by a bot,
        a webhook or another assistant."""
        if cid not in (None, self.names[room]):
            raise watch.Failed(words.PEOPLE_NOT_HERE)
        m = await self._read(room, self.names[room], mid, False, words.PEOPLE_NOT_HERE)
        a, me = m.author, self.client.user
        if getattr(m, "webhook_id", None) or getattr(a, "bot", False) or a.id in self.assistants or me is not None and a.id == me.id:
            raise watch.Failed(words.PEOPLE_BOT)
        return (0, "") if a.id == self.owner else (int(a.id), str(getattr(a, "name", "") or ""))

    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        await self.client.start(self.token)

    async def close(self) -> None:
        """A stop: the gateway told and the session closed clean, so the next start identifies fresh."""
        await self.client.close()

    # inbound
    def sender_of(self, m: Any) -> str | None:
        """owner, person (a user id in this room's `people`, or a webhook its own channel answers as its person: `sites`) or
        test-webhook; None: not answered, whoever it is."""
        if getattr(m, "type", discord.MessageType.default) not in SAID and m.channel.id not in self.names.values():
            return None                           # watched: a system line (a thread's name) is not the owner's words
        if getattr(m, "webhook_id", None):
            if m.webhook_id in self.test_senders:
                return "test-webhook"
            return "person" if m.webhook_id in self.sites.get(m.channel.id, ()) and m.author.id != self._me() else None
        if self.client.user is not None and m.author.id == self.client.user.id or m.author.id in self.assistants:
            return None
        if self.owner is not None and m.author.id == self.owner:
            return "owner"
        return "person" if m.author.id in self.people.get(m.channel.id, ()) else None

    def reply_line(self, room: str, m: Any) -> str:
        """Which message a reply answers, so the model knows what "this" means. In a watched channel a reply to anyone
        but the owner or a test sender only says it is one, so the room never reads the other side's words there."""
        ref = getattr(m, "reference", None)
        if ref is None or getattr(m, "type", None) != discord.MessageType.reply:
            return ""
        got = getattr(ref, "resolved", None)
        if got is None or not hasattr(got, "content"):
            return f"[a reply to an earlier message ({ref.message_id}) that is no longer there]"
        if m.channel.id != self.names[room] and self.sender_of(got) is None:
            return "[a reply to an earlier message]"
        who = "your message" if got.author.id == self._me() else f"{got.author.display_name}'s message"
        said = " ".join(str(getattr(got, "clean_content", got.content) or "").split())
        said = said or ", ".join(f"file {a.filename}" for a in getattr(got, "attachments", []) or []) or "(no text)"
        return f'[a reply to {who}: "{said if len(said) <= REPLY_MAX else said[:REPLY_MAX - 3] + "..."}"]'

    def own_text(self, m: Any) -> str:
        """The words of the message a reply answers when that message is this channel's own post (a card it put up), else "":
        what the owner's word on a card is read against once the card is no longer kept (daemon.Yerkd.texting_word)."""
        ref = getattr(m, "reference", None)
        got = getattr(ref, "resolved", None) if ref is not None and getattr(m, "type", None) == discord.MessageType.reply else None
        return str(got.content or "") if got is not None and hasattr(got, "content") and got.author.id == self._me() else ""

    def inbound_text(self, room: Room, m: Any, files: list[dict[str, Any]]) -> str:
        """What the room reads of a message it takes: said, and from the channel it watches, a line above it naming who
        the message was sent to there (`watch_assistant`, the channel's name as the client sees it, else its id), so the room
        reads along and answers NO_REPLY unless the sender's words ask it something; with `watch_audit` true, so it grades that
        assistant's answer, never NO_REPLY, naming the sender and who reads the room (_readers). Never in its own channel."""
        text = self.said(room.name, m, files)
        if m.channel.id == self.names[room.name]:
            return text
        (who, where), audit = self._there(room, m.channel), getattr(room, "conf", {}).get("watch_audit") is True
        line = (words.SENT_THERE_AUDIT if audit else words.SENT_THERE).format(who=who, channel=where, quiet=words.NO_REPLY,
                                                                             sender=shown(m.author), readers=self._readers(m.channel))
        return f"{line}\n{text}"

    def said(self, room: str, m: Any, files: list[dict[str, Any]]) -> str:
        """message_text, under a line naming who sent it when a person did in a room that answers more than one (the people
        tool adds one), so the room never takes one's words for another's: the name the server shows them by, and their handle."""
        text, ids = message_text(m, files, self.reply_line(room, m), addons.reads(self.state)), self.people.get(m.channel.id, ())
        if len(ids) < 2 or self.sender_of(m) != "person":
            return text
        handle, name = str(getattr(m.author, "name", "") or m.author.id), " ".join(shown(m.author).split())
        return f"{words.PERSON_BY.format(who=f'{name} (@{handle})' if name != handle else f'@{handle}', n=len(ids))}\n{text}"

    def _readers(self, ch: Any) -> str:
        """Who reads the room that watches `ch`: the owner alone, else the owner and its people, each by the name the server
        shows them by once fetched (`known`, _meet), else in words."""
        if not (ids := sorted(self.people.get(ch.id, ()))):
            return words.OWNER
        names = [self.known.get(self.owner or 0, words.OWNER), *(self.known.get(i, words.A_PERSON) for i in ids)]
        return f"{', '.join(names[:-1])} and {names[-1]}"

    async def _meet(self, room: Room, ch: Any) -> None:
        """In a `watch_audit` room with people, the owner's and their names as the server shows them, each fetched once (there
        is no member cache), so its audit line says who reads the verdict; one that cannot be fetched is tried again next turn."""
        if getattr(room, "conf", {}).get("watch_audit") is not True or not self.people.get(ch.id):
            return
        for i in (x for x in (self.owner, *sorted(self.people[ch.id])) if x is not None and x not in self.known):
            try:
                self.known[i] = shown(await asyncio.wait_for(ch.guild.fetch_member(i), 5))
            except Exception as e:                # a name, never a reason to hold the turn: said in words until fetched
                log.debug("room %s: no name for %s yet: %s", room.name, i, e)

    def channel_name(self, ref: str) -> str:
        """A `watch` ref's channel ("discord:<id>") by the name the client's cache holds, for the status card; "" when it holds
        none or the ref is another service's, so the card says the id. Never fetched: the card is read on the loop."""
        kind, _, cid = str(ref).partition(":")
        ch = self.client.get_channel(int(cid)) if kind == "discord" and cid.isdigit() else None
        return str(getattr(ch, "name", "") or "")

    def _there(self, room: Room, ch: Any) -> tuple[str, Any]:
        """Who the owner talks to in the channel `room` watches (`watch_assistant`), and that channel's name, else its id."""
        return (str(getattr(room, "conf", {}).get("watch_assistant") or words.OTHER_ASSISTANT),
                getattr(self.client.get_channel(ch.id) or ch, "name", None) or ch.id)

    async def on_message(self, m: Any) -> None:
        if (room := self.rooms.get(m.channel.id)) is not None:
            self.file(room.name, m)
            await self.take(room, m)
        elif (room := self.rooms.get(parent := getattr(m.channel, "parent_id", 0))) is not None and parent == self.names.get(room.name):
            await self.in_thread(room, m)         # a thread under a room's OWN channel; under one it watches, nothing: never written to

    async def in_thread(self, room: Room, m: Any) -> None:
        """A message in a thread under `room`'s own channel, which reads no thread yet, is never lost in silence: the owner's or
        one of that channel's people's gets its inbound row in the room's name, filed and never run, and its line in the day's
        log as one in the room's own channel gets (never file's watched-channel road), and the thread is told so once in this
        process (THREAD_UNREAD, `told`; after a restart once more). No turn starts. A bot's, a webhook's, another assistant's
        and Yerk AI's own, listed or not, and anyone else's: nothing, so no thread of theirs starts a loop."""
        a, mid = m.author, str(m.id)
        if getattr(m, "webhook_id", None) or getattr(a, "bot", False) or a.id in self.assistants or a.id == self._me():
            return
        sender = "owner" if self.owner is not None and a.id == self.owner else "person" if a.id in self.people.get(m.channel.parent_id, ()) else None
        if sender is None or getattr(m, "type", discord.MessageType.default) not in SAID or not (m.content or getattr(m, "attachments", None)):
            return                                # nobody the room answers, or no words typed (a rename, a pin: Discord's lines)
        made = getattr(m, "created_at", None)
        text = "\n".join(x for x in (self.reply_line(room.name, m), str(getattr(m, "clean_content", None) or m.content or "")) if x)
        files = [(f.filename, file_type(f.filename, getattr(f, "content_type", None)), int(f.size or 0)) for f in getattr(m, "attachments", []) or []]
        self._file(room.name, mid, sender, text, files, made, False, str(getattr(a, "name", "") or ""))
        try:
            if not self.ledger.inbound_add(mid, room.name, str(m.channel.id), sender, len(m.content or ""),
                                           created=made.timestamp() if made is not None and hasattr(made, "timestamp") else None,
                                           audience=audience(room.name, room.conf)):
                return                            # delivered twice: ledgered and told the first time
            self.ledger.inbound_set(mid, state="filed", note="came in a thread, not run: threads are not read yet")
        except sqlite3.OperationalError as e:     # the ledger cannot be written: in the day's log already, and still told
            log.error("room %s: message %s in thread %s not ledgered (%s)", room.name, mid, m.channel.id, e)
        if m.channel.id in self.told:
            return
        self.told.add(m.channel.id)               # before the send: a message while it is on its way is not told again
        try:
            post = await m.channel.send(words.THREAD_UNREAD)
        except Exception as e:                    # not told: the next message there tries again
            self.told.discard(m.channel.id)
            log.warning("room %s: thread %s not told it is not read: %s", room.name, m.channel.id, fault(e))
            self.ledger.outbound(room=room.name, channel=str(m.channel.id), kind="thread", chars=len(words.THREAD_UNREAD), inbound=mid,
                                 error=fault(e)[:300])
            return
        self.ledger.outbound(room=room.name, channel=str(m.channel.id), kind="thread", message_id=str(post.id),
                             chars=len(words.THREAD_UNREAD), body=words.THREAD_UNREAD, inbound=mid)

    def file(self, room: str, m: Any, edited: bool = False) -> None:
        """Every message in a room's own channel into the day's log as it lands (L55), whoever sent it, taken or not;
        in a watched one, the owner's and its people's, and another assistant's once settled. Yerk AI's own posts are filed
        where they are sent; cards never."""
        if m.author.id in self.assistants and m.channel.id != self.names[room]:
            self._offer(room, m)                  # the answer a held message waits for, once it settles
            return self._assistant(room, m)
        if m.author.id in self.assistants:        # in the room's own channel: its files saved as it lands
            self._keep(m)
        role = self.sender_of(m)              # watched: blind to anyone else there, so recall never shows their words
        if self.capture is None or m.author.id == self._me() or (role is None and m.channel.id != self.names[room]):
            return
        role = role or ("webhook" if getattr(m, "webhook_id", None) else "other")
        text = "\n".join(x for x in (self.reply_line(room, m), str(getattr(m, "clean_content", None) or m.content or "")) if x)
        files = [(a.filename, file_type(a.filename, getattr(a, "content_type", None)), int(a.size or 0))
                 for a in getattr(m, "attachments", []) or []]
        who = str(getattr(getattr(m, "author", None), "name", "") or "")      # the handle, beside the role
        self._file(room, str(m.id), role, text, files, getattr(m, "created_at", None), edited, who)

    def _assistant(self, room: str, m: Any, settled: bool = False) -> None:
        """Another assistant's message where `room` watches, filed under ASSISTANT with its handle once it has gone SETTLE
        seconds with no edit and no delete: an edit starts the wait again, a delete ends it (on_raw_message_delete). Its
        progress card (is_card) never is, settled or not, live or read from history; one edited into a plain message is, once
        that settles. Filed once by its id, an edit after that is not; read from history, at once. Its files are saved as it is
        filed (_keep)."""
        mid, at = str(m.id), getattr(m, "edited_at", None) or getattr(m, "created_at", None)
        if (old := self.settling.pop(mid, None)) is not None:
            old.cancel()
        if is_card(str(getattr(m, "content", None) or "")):
            return
        left = SETTLE - (time.time() - at.timestamp()) if at is not None and hasattr(at, "timestamp") else 0.0
        if not settled and left > 0 and self.loop is not None:
            self.settling[mid] = self.loop.call_later(left, self._assistant, room, m, True)
            return
        text = "\n".join(x for x in (self.reply_line(room, m), str(getattr(m, "clean_content", None) or m.content or "")) if x)
        files = [(a.filename, file_type(a.filename, getattr(a, "content_type", None)), int(a.size or 0))
                 for a in getattr(m, "attachments", []) or []]
        self._keep(m)
        self._file(room, mid, ASSISTANT, text, files, getattr(m, "created_at", None), False, str(getattr(m.author, "name", "") or ""))

    def _keep(self, m: Any) -> asyncio.Future[list[dict[str, Any]]] | None:
        """Another assistant's files where a room reads, saved to its inbox as a person's are (stage), once a message: a held
        group's answer before its turn reads them (_release), any other as it is filed. A miss is its ledger row and a line in
        that turn, never a notice in the room, and none is a file the room must open (Inbound.files). None: it has no files."""
        if not getattr(m, "attachments", None) or (room := self.rooms.get(m.channel.id)) is None:
            return None
        if (got := self.kept.get(mid := str(m.id))) is None:
            async def keep() -> list[dict[str, Any]]:
                try:
                    return await self.stage(room, m, say=False)
                except Exception as e:            # a record, never a reason to hold the turn it answers; the turn
                    log.exception("room %s: the files of %s's message %s not saved", room.name, getattr(m.author, "name", "?"), mid)
                    return unfetched(m, e)        # still gets each file by name, and why
            got = self.kept[mid] = asyncio.ensure_future(keep())
            while len(self.kept) > 200:
                self.kept.pop(next(iter(self.kept)))
        return got

    def _file(self, room: str, mid: str, role: str, text: str, files: list[tuple[str, str, int]] | None = None,
              when: Any = None, edited: bool = False, who: str = "") -> None:
        if self.capture is None:
            return
        try:
            self.capture(room, mid, role, text, files or [], when=when, edited=edited, who=who)
        except Exception as e:                    # a record, never a reason to lose the message it files (on_message)
            log.warning("room %s: message %s not filed in the day's log: %s", room, mid, fault(e))

    async def take(self, room: Room, m: Any, live: bool = True) -> None:
        """`live` False: read from history (catch_up), whose reader starts a held message's wait once it has read on."""
        if (sender := self.sender_of(m)) is None:
            return
        if getattr(m, "webhook_id", None) and not self.guard.admit(m.channel.id)[0]:   # a test sender's or a site's
            log.warning("room %s: loop guard holding webhook messages", room.name)
            return
        if not (m.content or getattr(m, "attachments", None)):
            return
        made = getattr(m, "created_at", None)
        try:
            if not self.ledger.inbound_add(str(m.id), room.name, str(m.channel.id), sender, len(m.content or ""),
                                           created=made.timestamp() if made is not None and hasattr(made, "timestamp") else None,
                                           audience=audience(room.name, room.conf)):   # whom it was written to: _reopen's
                return
        except sqlite3.OperationalError as e:     # the ledger cannot be written (the disk full): not lost, the channel is
            log.error("room %s: message %s not taken, the ledger cannot be written (%s); read again in %.0f s", room.name, m.id, e, RETRY)
            if m.channel.id not in self.retry:    # read again once it can (disk-full drill b), one retry per channel at a time
                self.retry.add(m.channel.id)
                self._apart(self._retry(m.channel.id, room))
            return
        if getattr(m, "edited_at", None) is not None:     # read late, already edited: never a go-ahead (Ledger.go_ahead)
            self.ledger.inbound_set(str(m.id), note="edited before it was read")
        if self.word is not None and m.channel.id == self.names[room.name]:
            try:                                  # a word that cannot be read is an ordinary message, never a lost one
                his = await self.word(room.name, sender, str(m.content or ""), replied(m),
                                      **({"quoted": q} if (q := self.own_text(m)) else {}),   # its own card's words, when it is
                                      **({"made": made.timestamp()} if made is not None and hasattr(made, "timestamp") else {}))   # its own time
            except Exception:
                log.exception("room %s: message %s was not read as a word on a text card", room.name, m.id)
                his = False
            if his:
                self.ledger.inbound_set(str(m.id), state="filed", note="a word on a text card")   # in the day's log already; no turn
                return
        if sender == "owner" and self.taste is not None and m.content and m.channel.id == self.names[room.name]:
            try:                                  # rated before the turn runs: the room's last reply is the one the owner saw
                self.taste(room.name, m.content)
            except Exception:                     # a record, never a reason to hold the message
                log.exception("room %s: the owner's verdict on message %s was not kept", room.name, m.id)
        if m.channel.id != self.names[room.name] and self.assistants:   # watched, an assistant there to wait for
            return self._hold(room, m, sender, live=live)
        ahead, mine = self.order.get(room.name), asyncio.get_running_loop().create_future()
        self.order[room.name] = mine              # in the room in the order taken: staging waits on a file's text, and the
        try:                                      # message sent after it must not overtake it
            try:                                  # "heard you" is a signal, never a reason to hold the message
                await self._typing_begin(room.name, await self._channel(room.name))   # its own channel, never the watched one
                await self._react(m.channel.id, m.id, ACK)
            except Exception as e:
                log.warning("room %s: message %s taken with no typing signal or reaction: %s", room.name, m.id, fault(e))
            try:
                files = await self.stage(room, m)
            except Exception as e:                # the staging's own fault, no file's: it runs, each file named as not fetched
                log.warning("room %s: the files of message %s not staged, it runs without them: %s", room.name, m.id, fault(e))
                files = unfetched(m, e)
            if ahead is not None:
                await asyncio.shield(ahead)
            room.submit(Inbound(str(m.id), sender, self.inbound_text(room, m, files), files=files, by=author_of(m)))
        except Exception as e:                    # never unrun in silence: said under it, then ended, as _again ends one
            log.warning("room %s: message %s not taken: %s", room.name, m.id, fault(e))
            with contextlib.suppress(Exception):  # its notice not posted: open for the next start (recover), never ended unsaid
                await self._post(room.name, f"{words.NOT_DONE} {words.NOT_TAKEN}", "notice", [str(m.id)])
                self.ledger.inbound_set(str(m.id), state="abandoned", note=f"not taken ({type(e).__name__})")
        finally:
            mine.set_result(None)
            if self.order.get(room.name) is mine:
                del self.order[room.name]

    # a watched message waits for the answer of the assistant there (Hold)
    def _hold(self, room: Room, m: Any, sender: str, extra: str = "", attempt: int = 0, live: bool = True,
              cut: tuple[tuple[str, str, str], ...] = ()) -> None:
        """A message taken in the watched channel joins the room's open group, else opens one. The newest moves the bar the
        answer must come after, and the wait starts again from it: now when live, once history is read when not."""
        h = self.held.setdefault(room.name, Hold(room))
        h.msgs[str(m.id)], h.cut[str(m.id)] = (m, sender, extra, attempt), cut
        if sender == HARNESS:                     # the room's own ask (ask): a step the assistant does may take it a while
            h.wait = max(h.wait, ASK_WAIT)
        if int(m.id) > h.bar:
            h.bar, h.at, h.gone = int(m.id), stamp(m), None
            for mid in [x for x in h.judging if int(x) < h.bar]:   # said before this message: not the answer to it
                h.judging.pop(mid).cancel()
        if live:
            self._arm(room)

    def _arm(self, room: Room) -> None:
        """The open group's wait, to its end (Hold.due): one read from history after a restart waits what is left of it,
        none once it has passed."""
        if (h := self.held.get(room.name)) is not None:
            if h.timer is not None:
                h.timer.cancel()
            h.timer = asyncio.get_running_loop().call_later(max(0.0, h.due() - time.time()), self._close, h)

    def _offer(self, room: str, m: Any) -> None:
        """The watched assistant's message, new or edited, made after the open group's newest: its answer once it has gone
        ANSWER_SETTLE seconds with no edit and no delete (on_raw_message_delete), whichever settles first. Its progress card
        (is_card), however long it sits still, never is: while it is up the wait runs from its newest edit, an edit that makes
        a message one ends its judging, and one edited into a plain message is judged from that edit. Nor is a line of
        Discord's in its name (SAID); read from history, it has settled already."""
        if (h := self.held.get(room)) is None or getattr(m, "type", discord.MessageType.default) not in SAID:
            return
        if (old := h.judging.pop(mid := str(m.id), None)) is not None:
            old.cancel()
        if is_card(str(getattr(m, "content", None) or "")):
            if int(m.id) > h.bar or mid in h.cards:    # after the newest message, or up before it came: at work on the group
                h.cards[mid], h.gone = stamp(m, edit=True), None
                if h.timer is not None:                # unarmed while history is read: catch_up arms it after
                    self._arm(h.room)
            return
        self._card_gone(h, mid)
        if int(m.id) <= h.bar:
            return
        if (left := ANSWER_SETTLE - (time.time() - stamp(m, edit=True))) > 0:
            h.judging[mid] = asyncio.get_running_loop().call_later(left, self._close, h, m)
        else:
            self._close(h, m)

    def _card_gone(self, h: Hold, mid: str) -> None:
        """The assistant's card `mid` deleted, or edited into a plain message: with no other card up its turn has ended, so
        the wait is what is left of it, CARD_GONE at most, in which a reply posted around then is still judged."""
        if mid not in h.cards:
            return
        left = h.due() - time.time()
        del h.cards[mid]
        if not h.cards:
            h.gone = time.time() + max(0.0, min(left, CARD_GONE))
        if h.timer is not None:
            self._arm(h.room)

    def _close(self, h: Hold, answer: Any = None) -> None:
        """The answer settled (`answer`), the wait ran out, or the group was left empty: it leaves the hold, and one with a
        message in it joins the room's order chain as one turn."""
        if self.held.get(name := h.room.name) is not h:
            return
        del self.held[name]
        h.answer = answer
        for t in (h.timer, *h.judging.values()):
            if t is not None:
                t.cancel()
        if h.msgs:
            ahead, mine = self.order.get(name), asyncio.get_running_loop().create_future()
            self.order[name] = mine
            self._apart(self._release(h, ahead, mine))

    async def _release(self, h: Hold, ahead: asyncio.Future[None] | None, mine: asyncio.Future[None]) -> None:
        """The group as one turn, in its place in the order chain: the sent-to line once, each message as said
        renders it, the room's own ask as its asked line, then the answer line. The turn's id is its first message's; the
        rest follow that row (`then`). An ask alone is a harness turn of its own (Inbound.alone), never folded into another."""
        room = h.room
        try:
            await self._typing_begin(room.name, await self._channel(room.name))
            group = sorted(h.msgs.values(), key=lambda x: int(x[0].id))
            staged = [[] if s == HARNESS else await self.stage(room, m) for m, s, *_ in group]
            kept = await got if h.answer is not None and (got := self._keep(h.answer)) is not None else []   # the answer's files
            if ahead is not None:
                await asyncio.shield(ahead)
            first, ids = group[0][0], [str(m.id) for m, *_ in group]
            await self._meet(room, first.channel)            # a watch_audit room's readers, by name, before its line is written
            lines: list[str] = []
            there = False
            for (m, s, x, _), f in zip(group, staged):       # the sent-to line on the first of the owner's or a person's
                lines.append((self._asked_line(room, m) if s == HARNESS else self.said(room.name, m, f) if there
                              else self.inbound_text(room, m, f)) + x)
                there = there or s != HARNESS
            text = "\n".join([*lines, self._answer_line(h, first.channel, kept)])
            note = f"one turn with {', '.join(ids)}" if len(ids) > 1 else ""

            def then(state: str, reply: list[str], chars: int) -> None:   # the room's thread, as the turn ends: the rest as its first
                row = self.ledger.inbound_get(ids[0]) or {}
                for mid in ids[1:]:
                    self.ledger.inbound_set(mid, state=row.get("state") or state, answered=row.get("answered"),
                                            turn_id=row.get("turn_id"), reply_ids=",".join(reply))
                self.ledger.inbound_set(ids[0], note="; ".join(dict.fromkeys(x for x in (row.get("note"), note) if x)))   # and the room's
            for mid in ids if note else []:
                self.ledger.inbound_set(mid, note=note)
            senders = {s for _, s, _, _ in group}               # mixed: the least trusted, so no one's words ride as the owner's
            by = {author_of(m) for m, s, *_ in group if s != HARNESS}   # and from several people, no one person's (SEVERAL)
            room.submit(Inbound(ids[0], next(s for s in TRUST if s in senders), text,
                                attempt=max(a for *_, a in group), files=[f for fs in staged for f in fs], then=then if note else None,
                                cut=tuple(c for mid in ids for c in h.cut.get(mid, ())),
                                alone=senders == {HARNESS}, by=by.pop() if len(by) == 1 else SEVERAL if by else ""))
        except Exception:
            log.exception("room %s: a held message from the watched channel did not reach it", room.name)
        finally:
            mine.set_result(None)
            if self.order.get(room.name) is mine:
                del self.order[room.name]

    def _answer_line(self, h: Hold, ch: Any, kept: list[dict[str, Any]] | None = None) -> str:
        """What the assistant there answered, its whitespace folded and cut at ANSWER_MAX, at its own time in the room's zone,
        with a line per file it attached (`kept`, _keep: where it was saved and its text beside it, or why it could not be
        fetched); else that it had not answered within the wait."""
        who, where = self._there(h.room, ch)
        if (a := h.answer) is None and max(h.msgs.values(), key=lambda x: int(x[0].id))[1] == HARNESS:   # the newest, its ask
            return words.ASK_UNANSWERED.format(who=who, channel=where, wait=words.span(h.wait))
        if a is None:
            return words.WATCH_UNANSWERED.format(who=who, channel=where, wait=f"{h.wait:g}")
        said = " ".join(str(getattr(a, "clean_content", None) or a.content or "").split()) or "(no text)"
        at = datetime.fromtimestamp(stamp(a), ZoneInfo(str(getattr(h.room, "conf", {}).get("timezone") or "UTC")))
        return "\n".join([words.WATCH_ANSWERED.format(who=who, at=at.strftime("%H:%M"), channel=where, text=said if len(said) <= ANSWER_MAX
                                                      else said[:ANSWER_MAX - 3] + "..."),
                          *(words.WATCH_ATTACHED.format(who=who, **f) + (f"\n{words.FILE_TEXT.format(path=f['text'])}" if f.get("text") else "")
                            if f.get("ok") else words.WATCH_NOT_KEPT.format(who=who, name=f["name"], why=f.get("error", "unknown"))
                            for f in kept or [])])

    # the typing signal: "heard you", from the moment a message is taken until something is visible
    async def _typing_begin(self, room: str, ch: Any) -> None:
        """The first typing event at once, then a refresh every TYPING_EVERY seconds, unless a card is
        up (the card is what says what is happening) or one already runs. Ledgered as nothing: it is
        not a delivery."""
        if room in self.cards or room in self.typing or not hasattr(ch, "typing"):
            return
        try:
            await ch.typing()
        except Exception as e:                    # cosmetic: a failed typing event never holds the message
            log.debug("typing in %s failed: %s", room, e)
            return
        if room not in self.typing:               # nor since: a second message's, begun while Discord was asked, would never end
            self.typing[room] = asyncio.ensure_future(self._typing(room, ch))

    async def _typing(self, room: str, ch: Any) -> None:
        try:
            while True:
                await asyncio.sleep(TYPING_EVERY)
                if room in self.cards:
                    return
                await ch.typing()
        except Exception as e:
            log.debug("typing in %s failed: %s", room, e)
        finally:
            if self.typing.get(room) is asyncio.current_task():
                self.typing.pop(room, None)

    def _typing_end(self, room: str) -> None:
        """The card is posted, or the reply is: nothing more to signal."""
        if (t := self.typing.pop(room, None)) is not None:
            t.cancel()

    def _me(self) -> int | None:
        return self.client.user.id if self.client.user is not None else None

    async def on_raw_message_edit(self, p: Any) -> None:
        """An edit of a message the room took, by its own sender: still waiting, it runs as edited; already run (or
        running), the new text comes in again, marked. Not an edit (an embed unfurl), or another sender's: nothing."""
        m, room = getattr(p, "message", None), self.rooms.get(int(p.channel_id))
        if room is None or m is None or getattr(m, "edited_at", None) is None:
            return
        self.file(room.name, m, edited=True)
        sender, mid = self.sender_of(m), str(m.id)
        row = self.ledger.inbound_get(mid)
        if sender is None or row is None or row["sender"] != sender or self.edits.get(mid) == str(m.edited_at):
            return
        self.edits[mid] = str(m.edited_at)
        if (h := self.held.get(room.name)) is not None and mid in h.msgs:     # held: its group reads it as edited
            h.msgs[mid] = (m, *h.msgs[mid][1:])
            return self.ledger.inbound_set(mid, note="edited before it ran")
        files = await self.stage(room, m)
        text = self.inbound_text(room, m, files)
        if room.revise(mid, text):
            self.ledger.inbound_set(mid, note="edited before it ran")
            return
        self.ledger.inbound_set(mid, state="received", attempts=0, cuts=0, note=f"edited after it ran ({row['state']})")
        await self._react(m.channel.id, m.id, ACK)
        room.submit(Inbound(mid, sender, f"[an earlier message was edited; it now reads:]\n{text}", files=files, by=author_of(m)))

    async def on_raw_message_delete(self, p: Any) -> None:
        """A message deleted while it still waits (held too) never runs; one already run keeps its answer. Another assistant's,
        still settling, is never filed, nor the answer a held message waits for; once its card goes, CARD_GONE more at most."""
        room, mid = self.rooms.get(int(p.channel_id)), str(p.message_id)
        if (wait := self.settling.pop(mid, None)) is not None:
            wait.cancel()
        if (h := self.held.get(room.name) if room else None) is not None and (judged := h.judging.pop(mid, None)) is not None:
            judged.cancel()
        if h is not None:                         # its card: the wait CARD_GONE at most from now
            self._card_gone(h, mid)
        row = self.ledger.inbound_get(mid) if room else None
        if room is None or row is None:
            return
        if (h is not None and h.msgs.pop(mid, None) is not None) or room.withdraw(mid):
            self.ledger.inbound_set(mid, state="ignored", note="deleted by its sender before it ran")
            if h is not None and not h.msgs:      # held, its group left empty: no turn
                self._close(h)
        else:
            self.ledger.inbound_set(mid, note=f"deleted by its sender after it ran ({row['state']})")

    async def stage(self, room: Room, m: Any, say: bool = True) -> list[dict[str, Any]]:
        """Each attachment saved under the room's inbox with its own name, a ledger row each; a
        visible notice for any that cannot be fetched (`say` False, another assistant's: none, _keep). A download cut off or
        timed out (CUT) is fetched once more before it is one of those."""
        files: list[dict[str, Any]] = []
        texts: list[tuple[dict[str, Any], asyncio.Task[Path | None]]] = []    # each workbook's or PDF's text, read side by side
        for a in getattr(m, "attachments", []) or []:
            f, name = {"name": a.filename, "size": int(a.size or 0), "type": file_type(a.filename, a.content_type)}, safe_name(a.filename)
            try:
                with nolink.held(room.inbox(str(m.id))) as box:    # held from the room's own folder: a link on the way refused
                    named = name if all(safe_name(x["name"]) != name for x in files) else f"{len(files)}-{name}"   # a name twice: 1-image.png
                    if not (st := box.kind(named)) or st.st_size != f["size"]:     # a link at the name: refused, never followed
                        tmp, into = box.temp(named)     # the file object save writes to, never a path
                        try:
                            with into:
                                try:
                                    await a.save(into)
                                except CUT as e:        # cut off or timed out on the way down: once more, then a miss as below
                                    log.warning("room %s: a file of message %s not fetched, tried once more: %s", room.name, m.id, fault(e))
                                    into.seek(0)
                                    into.truncate()
                                    await a.save(into)
                            box.settle(tmp, named)
                        except BaseException:
                            box.drop(tmp)
                            raise
                    dest, size = box.real / named, os.stat(named, dir_fd=box.fd, follow_symlinks=False).st_size
                f.update(ok=True, path=str(dest), size=size)
                self.ledger.attachment(message_id=str(m.id), room=room.name, name=a.filename, size=f["size"],
                                       type=f["type"], path=str(dest), state="staged")
                if extracted.kind(dest) and str(getattr(room, "conf", {}).get("privacy", "owner")) == "owner":   # a person's: never
                    texts.append((f, asyncio.ensure_future(extracted.beside(room.name, dest, self.daemon.memory.tz if self.daemon else None,
                                                                            bool(self.daemon) and uncapped(self.daemon.budgets), box.root))))
            except (discord.HTTPException, OSError, *CUT) as e:
                f.update(ok=False, error=f"{type(e).__name__}: {str(e)[:120]}")
                self.ledger.attachment(message_id=str(m.id), room=room.name, name=a.filename, size=f["size"],
                                       type=f["type"], state="missing", error=f["error"])
                if say:
                    await self._post(room.name, f"{words.NOT_DONE} {words.NOT_FETCHED.format(name=a.filename)}", "notice", [str(m.id)])
            files.append(f)
        for f, job in texts:                      # so the message waits files.WAIT once, never once a file
            if side := await job:
                f["text"] = str(side)
        return files

    async def _read(self, room: str, cid: int, mid: int, wide: bool, outside: str, gone: bool = True) -> Any:
        """Message `mid` in channel `cid`, read only where `room` reads (its own channel, the one it watches) or, `wide` (an
        owner's room), in its own server; else watch.Failed in `outside`'s words. A message not there is watch.Failed too, or
        None with `gone` False."""
        m, mine = None, getattr(self.rooms.get(cid), "name", None) == room
        try:
            if mine or wide:
                ch = self.client.get_channel(cid) or await self.client.fetch_channel(cid)
                if mine or getattr(getattr(ch, "guild", None), "id", None) == getattr((await self._channel(room)).guild, "id", 0):
                    m = await ch.fetch_message(mid)
        except discord.NotFound:
            if not gone:
                return None
            raise watch.Failed(words.WATCH_NO_MESSAGE) from None
        except discord.Forbidden:
            raise watch.Failed(words.WATCH_NOT_READABLE) from None
        except (discord.HTTPException, aiohttp.ClientError, asyncio.TimeoutError):
            raise watch.Failed(words.WATCH_DISCORD_DOWN) from None
        if m is None:
            raise watch.Failed(outside)
        return m

    async def files(self, room: str, at: tuple[int | None, int] | None, name: str, wide: bool) -> tuple[str, list[dict[str, Any]], str]:
        """The files an earlier message carries, for `attachments`: message `at` (its channel and id; no channel, the room's own
        channel, then the one it watches), or with none the newest message `room` posted file `name` in (the ledger's outbound
        rows); `name` keeps the one of that name. Read where _read lets the room read, each saved to the room's inbox as a
        person's files are (stage), but one past watch.MOST_BYTES. Returns the message's id, what stage gave and the names too big."""
        if at is None:
            if (row := self.ledger.posted(room, safe_name(name))) is None:
                raise watch.Failed(words.ATTACH_NOT_POSTED.format(name=name))
            at = (int(row["channel"]), int(row["message_id"]))
        cid, mid = at
        if cid is not None:
            m = await self._read(room, cid, mid, wide, words.ATTACH_NOT_ITS_CHANNEL)
        else:
            for c in sorted((c for c, r in self.rooms.items() if r.name == room), key=lambda c: c != self.names[room]):
                if (m := await self._read(room, c, mid, wide, words.ATTACH_NOT_ITS_CHANNEL, gone=False)) is not None:
                    break
            else:
                raise watch.Failed(words.ATTACH_NOT_FOUND)
        if not (given := list(getattr(m, "attachments", None) or [])):
            raise watch.Failed(words.ATTACH_NO_FILES)
        want = [a for a in given if not name or a.filename.casefold() in (name.casefold(), safe_name(name).casefold())]
        if not want:
            raise watch.Failed(words.ATTACH_NO_NAME.format(name=name, files=", ".join(a.filename for a in given)))
        big = ", ".join(a.filename for a in want if int(a.size or 0) > watch.MOST_BYTES)
        fit = [a for a in want if int(a.size or 0) <= watch.MOST_BYTES]
        kept = await self.stage(self.rooms[self.names[room]], SimpleNamespace(id=m.id, attachments=fit), say=False) if fit else []
        return str(m.id), kept, big

    async def pull(self, room: str, cid: int, mid: int, wide: bool) -> tuple[Path, str]:
        """The first video attached to message `mid` in channel `cid`, for `watch` handed its link, and the note on the rest:
        each saved to `room`'s inbox as a person's files are (stage), but one past watch.MOST_BYTES. Read only where the room
        reads (its own channel, the one it watches) or, `wide` (an owner's room), in its own server; else watch.Failed."""
        m = await self._read(room, cid, mid, wide, words.WATCH_NOT_ITS_CHANNEL)
        given = list(getattr(m, "attachments", None) or [])
        if not (videos := [a for a in given if watch.is_video(a.filename, getattr(a, "content_type", None) or "")]):
            raise watch.Failed(words.WATCH_NO_VIDEO.format(files=", ".join(a.filename for a in given)) if given else words.WATCH_NO_FILES)
        big = ", ".join(a.filename for a in videos if int(a.size or 0) > watch.MOST_BYTES)
        fit = [a for a in videos if int(a.size or 0) <= watch.MOST_BYTES]      # a save cut off is stage's miss, as a person's
        kept = await self.stage(self.rooms[self.names[room]], SimpleNamespace(id=m.id, attachments=fit), say=False) if fit else []
        if not (got := [str(f["path"]) for f in kept if f.get("ok")]):
            raise watch.Failed(words.WATCH_NOT_SAVED.format(name=kept[0]["name"], why=kept[0].get("error")) if kept else words.WATCH_TOO_BIG.format(names=big))
        more = (words.WATCH_MORE.format(n=len(got) - 1, paths=", ".join(got[1:])) if got[1:] else "", words.WATCH_TOO_BIG.format(names=big) if big else "")
        return Path(got[0]), "; ".join(x for x in more if x)

    async def on_ready(self) -> None:
        self.loop = asyncio.get_running_loop()
        log.info("discord: connected as %s, serving %d room(s)", self.client.user, len(self.names))
        self.connected = True
        first, self.recovered = not self.recovered, True   # the recovery once per process: a reconnect must not re-run
        for cid, room in self.rooms.items():               # live turns; the catch-up on every ready (network drill 3)
            try:
                await (self.recover if first else self.catch_up)(cid, room)
            except Exception as e:    # a channel not reached (a 403, a 404, the network) or its catch-up failed: the rest go
                log.warning("room %s: channel %s not recovered after the restart: %s", room.name, cid, fault(e))   # on; a
                # message that fails never reaches here: recover tries it twice, then says it in the room (_again)
        if not first:
            return
        for hook in self.after_recover:
            try:
                await hook()
            except Exception:
                log.exception("discord: a start-up step after recovery failed")
        await self.register()

    async def catch_up(self, cid: int, room: Room) -> None:
        """The owner's messages the channel got since the last one ledgered: 50 at most, however many others wrote
        between them, which never count; each filed and taken as on_message does. After every ready, since a gateway
        session Discord let go replays nothing (network drill 3), and again RETRY s after a message the ledger could
        not take (disk-full drill b). A channel with no ledgered message yet is read from its own making when that was less than
        JUST_MADE s ago, by its id: a room made for someone who types at once, before it is served. An older one has no place to read from."""
        self.retry.discard(cid)
        last, left = self.ledger.last_inbound(str(cid)), 50
        if not last and time.time() - snowflake_time(cid).timestamp() < JUST_MADE:
            last = str(cid)
        if not last:
            return
        ch = self.client.get_channel(cid) or await self.client.fetch_channel(cid)
        try:
            async for m in ch.history(after=discord.Object(int(last)), limit=None, oldest_first=True):
                if (left := left - (self.sender_of(m) is not None)) < 0:
                    break
                self.file(room.name, m)                # as on_message: into the day's log, then taken
                await self.take(room, m, live=False)
        finally:                                       # a group read here, its answer not in what came after it: what is
            self._arm(room)                            # left of its wait

    async def _retry(self, cid: int, room: Room) -> None:
        await asyncio.sleep(RETRY)
        try:
            await self.catch_up(cid, room)             # a take that fails again schedules the next read itself
        except Exception as e:
            log.warning("room %s: the channel could not be read again: %s", room.name, e)

    # slash commands
    async def register(self) -> None:
        """This install's commands, exactly, on each guild its rooms live in (guild commands show at once;
        never global): Discord's bulk overwrite replaces whatever the application had there."""
        if self.daemon is None:
            return
        guilds = set()
        for cid in self.names.values():
            try:
                guilds.add(int((self.client.get_channel(cid) or await self.client.fetch_channel(cid)).guild.id))
            except (discord.HTTPException, AttributeError) as e:
                log.warning("discord: no guild for channel %s, no commands there: %s", cid, e)
        for g in sorted(guilds):
            try:
                await self.client.http.bulk_upsert_guild_commands(self.client.application_id, g, commands())
                log.info("discord: %d slash command(s) registered in guild %s", len(words.COMMANDS), g)
            except discord.HTTPException as e:
                log.warning("discord: slash commands not registered in guild %s: %s", g, e)

    async def on_interaction(self, it: Any) -> None:
        """A slash command: the owner's only, in a room only; anyone else, or any other channel, gets one
        ephemeral line. /login is a person's too (need 166): one the room answers (people), in a person's room's own
        channel, saving a login of their own as the room's (Yerkd.login_save), never the owner's. A tap on a saved secret's
        offer or on the setup card: _tap; the setup card's form submitted: _setup_submit. Off (`daemon` None): left to
        whatever else answers."""
        if self.daemon is not None and it.type == discord.InteractionType.autocomplete:
            return await self._suggest(it)
        if self.daemon is not None and it.type == discord.InteractionType.component:
            return await self._tap(it)
        if self.daemon is not None and it.type == discord.InteractionType.modal_submit:
            return await self._setup_submit(it)
        if self.daemon is None or it.type != discord.InteractionType.application_command:
            return
        data = it.data or {}
        args = {str(o["name"]): str(o.get("value", "")) for o in data.get("options") or []}
        room, uid = self.rooms.get(int(it.channel_id or 0)), getattr(it.user, "id", None)
        person = (data.get("name") == "login" and room is not None and uid != self.owner          # need 166: their own login,
                  and uid in self.people.get(int(it.channel_id or 0), ()) and not self.daemon.owner(room.name))   # their room's
        if self.owner is None:                    # yerkd.toml names no owner: no one is, and the line says so
            await it.response.send_message(f"{words.NOT_DONE} {words.NO_OWNER}", ephemeral=True)
        elif uid != self.owner and not person:
            await it.response.send_message(f"{words.NOT_DONE} {words.NOT_OWNER}", ephemeral=True)
        elif room is None:
            await it.response.send_message(f"{words.NOT_DONE} {words.NOT_A_ROOM}", ephemeral=True)
        elif (own := self.names[room.name]) != int(it.channel_id):     # a watched channel: the room answers elsewhere
            await it.response.send_message(f"{words.NOT_DONE} {words.WATCHED.format(room=room.name, own=own)}", ephemeral=True)
        elif data.get("name") == "setup":             # the card: in the owner's own room alone (_setup_card)
            await self._setup_card(it, room)
        elif data.get("name") == "btw":               # its answer is a message of the room's, never this command's own
            await self._btw(it, room.name, args.get("question", ""))
        else:
            await self._answer(it, self._command(str(data.get("name", "")), room.name, args, uid if person else None))
            if data.get("name") == "saved":           # the owner's eyes alone, and only for a while
                self._forget(it)

    def _forget(self, it: Any, what: str = "/saved's answer") -> None:
        """/saved's answer (or a tap's on an offer, _tap) deleted after `reveal_s` seconds while its token lives (TOKEN_LIFE):
        0 keeps it, and a wait past the token's life deletes nothing, said in the journal."""
        if 0 < self.reveal_s <= TOKEN_LIFE:
            asyncio.get_running_loop().call_later(self.reveal_s, lambda: self._apart(self._unsay(it, what)))
        elif self.reveal_s:
            log.warning("saved: %s stays: [discord] reveal_seconds %g is past its token's %g s", what, self.reveal_s, TOKEN_LIFE)

    async def _unsay(self, it: Any, what: str = "/saved's answer") -> None:
        try:
            await it.delete_original_response()
            log.info("saved: %s, taken back", what)
        except (discord.HTTPException, *LOST) as e:
            log.warning("saved: %s not taken back: %s", what, type(e).__name__)

    async def _suggest(self, it: Any) -> None:
        """/model's picker as the owner types in a room's own channel (Yerkd.model_picks); anyone else, anywhere else, is offered nothing."""
        data, room = it.data or {}, self.rooms.get(int(it.channel_id or 0))
        typed = next((str(o.get("value", "")) for o in data.get("options") or [] if o.get("focused")), "")
        mine = self.owner is not None and getattr(it.user, "id", None) == self.owner and data.get("name") == "model"
        try:
            picks = self.daemon.model_picks(room.name, typed) if room and mine and self.names[room.name] == int(it.channel_id) else []
        except Exception:
            log.exception("discord: the /model suggestions failed")
            picks = []
        await it.response.autocomplete([discord.app_commands.Choice(name=n[:100], value=v[:100]) for n, v in picks])

    async def _command(self, name: str, room: str, args: dict[str, str], person: int | None = None) -> str | tuple[str, Callable[[], Awaitable[str]]]:
        """Each command is the daemon method the room's tool or `yerk` command calls; no second path. /status: the room's own
        card (not yerk status') from what is on hand; while an account on it has no reading under a minute old, a line
        saying its meters are being asked, and the call that asks them now (usage.py), whose card _answer edits in.
        `person`: the id of a person of a person's room who typed /login there (on_interaction), the room's own login stamped
        with it (need 166); None, the owner's."""
        d = self.daemon
        if name == "status":
            card = status.room_card(s := await d.status_now({}), room)       # no Claude Code started
            if all(a["meter"].get("source") == "live" and "error" not in a["meter"] for a in s["accounts"]):
                return "\n".join(card)                                        # the live card already: nothing to ask
            async def live() -> str:
                return "\n".join(status.room_card(await d.status_now({"live": True}), room))
            card.insert(card.index(words.TANK) + 1, words.METERS_ASKED)
            return "\n".join(card), live
        if name in ("model", "effort", "fast"):
            r = await (d.model_command(room, args.get("model", ""), args.get("account", "")) if name == "model"
                       else d.fast_command(room, args.get("fast", "")) if name == "fast"
                       else d.tool_settings(room, "", args.get("effort", ""), by_owner=True))
            return f"{words.DONE if r['ok'] and args else words.PLAIN if r['ok'] else words.NOT_DONE} {r['line']}"
        if name == "login":      # need 127: an interaction, never a message, so no room's session sees the password
            r = await d.login_save(room, args.get("name", ""), args.get("site", ""), args.get("user", ""), args.get("password", ""), person)
            return f"{words.DONE if r['ok'] else words.NOT_DONE} {r['line']}"
        if name == "card":       # need 140: the same, so no room's session sees the card it may pay with
            r = await d.card_save(room, args.get("card", ""), args.get("number", ""), args.get("expiry", ""), args.get("cvc", ""),
                                  args.get("holder", ""), args.get("postal", ""))
            return f"{words.DONE if r['ok'] else words.NOT_DONE} {r['line']}"
        if name == "saved":      # the owner's eyes alone: never a room's turn, never a direct message; on_interaction deletes it
            got = d.saved_shown(room, args.get("name", ""), args.get("part", ""))
            return f"{words.NOT_DONE} {got}" if isinstance(got, str) else revealed(got[0], got[1], got[2], self.reveal_s if self.reveal_s <= TOKEN_LIFE else 0)
        if name in ("new", "stop"):
            r = await (d.room_new(room) if name == "new" else d.room_stop(room))
            return f"{words.DONE if r['ok'] else words.PLAIN} {r['line']}"
        return f"{words.NOT_DONE} {words.NOT_RUN}"

    async def _answer(self, it: Any, call: Awaitable[str | tuple[str, Callable[[], Awaitable[str]]]]) -> None:
        """Ephemeral, inside Discord's three seconds: a call still running after QUICK is deferred first
        (Discord shows it thinking) and answered when it ends. A call that hands back a second one (/status's meters)
        has that one's answer edited into the same message once, as an ephemeral one is while its token lives (15 minutes);
        an edit that fails is one log line, and the first answer stays."""
        task = asyncio.ensure_future(call)
        if (slow := not (await asyncio.wait({task}, timeout=QUICK))[0]):
            await it.response.defer(ephemeral=True, thinking=True)
        try:
            text = await task
        except Exception:
            log.exception("discord: a slash command failed")
            text = f"{words.NOT_DONE} {words.NOT_RUN}"
        text, then = text if isinstance(text, tuple) else (text, None)
        await (it.followup.send if slow else it.response.send_message)(text[:MAX], ephemeral=True)
        if then is None:
            return
        try:
            text = await then()
        except Exception:
            log.exception("discord: a slash command failed")
            text = f"{words.NOT_DONE} {words.NOT_RUN}"
        try:                                            # after a defer the followup above filled the deferred message: the same one
            await it.edit_original_response(content=text[:MAX])
        except (discord.HTTPException, *LOST) as e:     # its token gone, or Discord refused the edit
            log.warning("discord: a slash command's second answer was not edited in, its first stays: %s", e)

    async def _btw(self, it: Any, room: str, question: str) -> None:
        """/btw: the side question asked (Yerkd.room_side), which posts its answer in the room as a message of its own, since a
        slash command is no message to reply to, an edit of the command's own answer notifies nobody and an ephemeral one is
        gone once the app is opened again. The command's own answer is deferred inside Discord's three seconds as _answer's is,
        and taken back once the post is up; with no answer posted it says why, in one line only its sender sees."""
        task = asyncio.ensure_future(self.daemon.room_side(room, question, str(it.id)))
        if slow := not (await asyncio.wait({task}, timeout=QUICK))[0]:
            await it.response.defer(ephemeral=True, thinking=True)
        try:
            r = await task
        except Exception:
            log.exception("discord: a slash command failed")
            r = {"ok": False, "line": words.NOT_RUN}
        if not r["ok"]:
            await (it.followup.send if slow else it.response.send_message)(f"{words.NOT_DONE} {r['line']}"[:MAX], ephemeral=True)
            return
        if not slow:                                  # posted inside QUICK: Discord still wants an answer to the command itself
            await it.response.defer(ephemeral=True, thinking=True)
        try:
            await it.delete_original_response()
        except (discord.HTTPException, *LOST) as e:   # the answer is in the room; Discord drops this one when its token goes
            log.warning("discord: /btw's own answer was not taken back, its post is up: %s", fault(e))

    async def recover(self, cid: int, room: Room) -> None:
        """What a restart left in channel `cid` of `room`, once per process (on_ready). In its own channel the old process's
        cards are removed, then the replies a crash left unconfirmed redelivered: either failing is one log line, and the
        rest still runs. Then each open message of the channel, and in the room's own one each typed on its live page, is its own
        step (_reopen): one deleted, or run twice already, ends as it always has; one whose step raises anything else (a 5xx, a
        timeout, a save cut off) is tried once more after the channel's catch-up, in the order it was met, and one that fails
        that too is said in the room and only then ended, or left open for the next start when that notice cannot be posted
        (_again). The catch-up runs whatever a message did. A channel not reached, a catch-up that failed (once the second tries
        ran) and a cancellation reach the caller."""
        ch = self.client.get_channel(cid) or await self.client.fetch_channel(cid)
        if cid == self.names[room.name]:                   # its own: what a restart left there; a watched one is only read
            try:
                mine = {str(m.id) for m in self.cards.values()}    # posted by this process: a turn begun before this ran
                for c in self.ledger.cards_open(room.name):        # their turns ended with the old process
                    if c["kind"] == "worker" or c["message_id"] in mine:   # a worker outlives the daemon: its card stays
                        continue
                    with contextlib.suppress(discord.HTTPException):
                        await ch.get_partial_message(int(c["message_id"])).delete()
                    self.ledger.card_close(c["message_id"], "removed after a restart")
                await self._unrecorded(ch, room.name)
            except Exception as e:                         # the messages are still walked
                log.warning("room %s: channel %s: old cards not removed after the restart: %s", room.name, cid, fault(e))
            try:
                await self.redeliver(ch, room)
            except Exception as e:
                log.warning("room %s: channel %s: replies a crash left not redelivered: %s", room.name, cid, fault(e))
        again: list[str] = []
        own, began = cid == self.names[room.name], self.began.timestamp()
        for row in self.ledger.inbound_open(room.name):
            # its own channel takes up what was typed on its page too, before this start: the page is up ahead of Discord, so
            # one typed since is in hand already
            typed = own and row["channel"] == page.CHANNEL and float(row["received"] or 0) < began
            if row["channel"] != str(cid) and not typed:   # the other channel's, or a relay (workers.py's to redo)
                continue
            try:
                await self._reopen(ch, cid, room, row)
            except Exception as e:                         # never the rest's end: one more try after the catch-up
                log.warning("room %s: message %s in channel %s not recovered, tried again after the catch-up: %s",
                            room.name, row["message_id"], cid, fault(e))
                again.append(str(row["message_id"]))
        caught = None
        try:
            await self.catch_up(cid, room)                 # then what arrived while the daemon was down
        except Exception as e:                             # the caller's to say, once the second tries have run
            caught = e
        for mid in again:                                  # in the order met: a short fault at the start heals unsaid
            try:
                await self._again(ch, cid, room, mid)
            except Exception as e:
                log.warning("room %s: message %s in channel %s left as it was: %s", room.name, mid, cid, fault(e))
        for step in self.room_back if cid == self.names[room.name] else ():
            try:
                await step(room.name)
            except Exception:
                log.exception("room %s: a step after its recovery failed", room.name)
        if caught is not None:
            raise caught

    async def _unrecorded(self, ch: Any, room: str) -> None:
        """A card the old process posted and never wrote down, its end coming between the post and the row: no row names it, so
        nothing would edit or remove it, and it would stand over the answer saying "working on it" for good (seen 2026-12-15).
        Looked for only where a message was left open, since a card is posted for one: among the channel's newest posts, Yerk
        AI's own from before this process, a card's first line and nothing more, that the ledger does not know."""
        if not self.ledger.inbound_open(room):
            return
        ours = {words.line(f"{words.WORKING} {x}") for x in (words.START, words.COMPACTING, words.AFTER_FAILED, words.PICKED_UP)}
        now = time_snowflake(self.began)
        async for m in ch.history(limit=20):
            if m.author.id == self._me() and m.id < now and m.content in ours and not self.ledger.is_posted(room, str(m.id)):
                with contextlib.suppress(discord.HTTPException):
                    await m.delete()
                    log.info("room %s: a card no row named was removed after the restart", room)

    async def _reopen(self, ch: Any, cid: int, room: Room, row: dict[str, Any]) -> None:
        """One open message of recover's: read back and handed to the room, or held when the channel is a watched one; ended
        as abandoned when run twice already or cut by more than CUT_MOST restarts its own room asked for (a turn that asks for
        the restart that cuts it, taken up again, may ask again; one cut by others' restarts is taken up every time) or when
        deleted. One written to others than the room answers now (_written_to: its row's audience, else its record's at its
        time; none read is never the room's) is never run, held or read back: NOT_RUN_OTHERS, Yerk's own line that names nothing
        of it. Either line is posted first and its row ended after, so a post that fails leaves it open for _again and the next
        start, never ended unsaid. These looks read the row and the record alone, ahead of the fetch: a watched channel's row and
        _again's second try meet them too. One whose reply a planned stop cut (its row's `cut_turn`) carries what was cut and
        what of it is done (_cut), told to the session that was cut alone (Room._write). What runs keeps its row's time of
        receipt (Inbound.received), never the re-submit's: the approval word reads it (Ledger.approve's `before`). Whatever else
        it hits is raised, for recover. One whose cut turn ended ok and put every part of its reply in the room (the stop came
        between the last post and `answered`) is ended answered: nothing run, nothing posted, its session never written again.
        One typed on the room's live page is taken up here too, its words from the file they are kept in (page.said_file) where a
        Discord message is fetched: no file, edit or mark of Discord's is its, and the words go once its turn ends, or as its row
        does here. With none to be read, its row ends as it did before they were kept."""
        typed = page.said_file(self.state, str(row["message_id"])) if row["channel"] == page.CHANNEL and self.state else None

        def gone(*_: Any) -> None:                # a page message's kept words, as its turn ends or its row does here
            if typed is not None:
                typed.unlink(missing_ok=True)
        if (turn := str(row.get("cut_turn") or "")) and (turn_id := self.ledger.turn_ok(turn)) is not None and \
                (parts := self.ledger.deliveries_of(room.name, turn)) and all(p["state"] == "sent" for p in parts):
            self.ledger.inbound_set(row["message_id"], state="answered", answered=time.time(), turn_id=turn_id,
                                    reply_ids=",".join(str(p["message_id"]) for p in parts), note="its reply was in the room before the restart")
            await self._react(cid, row["message_id"], DONE, remove=ACK)
            return gone()
        if (attempts := int(row["attempts"] or 0)) >= 2 or int(row.get("cuts") or 0) > CUT_MOST:
            await self._post(room.name, f"{words.NOT_DONE} {words.NOT_RUN_AGAIN}", "notice", [row["message_id"]])
            self.ledger.inbound_set(row["message_id"], state="abandoned", note="redelivered once already" if attempts >= 2 else
                                    f"cut by {int(row['cuts'])} restarts its own room asked for")
            return gone()
        if self._written_to(room, row) != audience(room.name, room.conf):   # never a session made for others: nothing read
            await self._post(room.name, f"{words.NOT_DONE} {words.NOT_RUN_OTHERS}", "notice", [row["message_id"]])
            self.ledger.inbound_set(row["message_id"], state="abandoned", note="who the room answers changed")
            return gone()
        if typed is not None:
            try:
                said = typed.read_bytes().decode("utf-8", "surrogatepass")
            except (OSError, ValueError):
                self.ledger.inbound_set(row["message_id"], state="abandoned", note="a page message cut by a restart; its words could not "
                                        "be read back, its keystrokes are in the room's file")
                return
        else:
            try:
                m = await ch.fetch_message(int(row["message_id"]))
            except discord.NotFound:
                self.ledger.inbound_set(row["message_id"], state="abandoned", note="message deleted")
                return
        sent = self.ledger.files_sent_for([str(row["message_id"])])    # the cut-short turn's files: in the room already
        extra = "\n[redelivered after a restart]" if attempts or row.get("cut_turn") else ""
        if sent:
            extra += ("\n[already in the room from before the restart, not to be sent again: "
                      + "; ".join(f"file {r['file']} (message {r['message_id']})" for r in sent) + "]")
        cut = self._cut(room.name, str(row["cut_turn"]), extra, sent) if row.get("cut_turn") else ()
        extra = cut[0][1] if cut else extra       # what Room._write puts back for any session but the one that was cut
        if cid != self.names[room.name] and self.assistants:   # watched: held, its answer read from what came after it
            answers = []                                   # read whole first: a read cut off holds nothing
            async for x in ch.history(after=m, limit=50, oldest_first=True):
                if self.sender_of(x) is not None:      # the sender's next message: its own row, or no part of this group
                    break
                if x.author.id in self.assistants:
                    answers.append(x)
            self._hold(room, m, str(row["sender"]), extra, attempts, live=False, cut=cut)
            for x in answers:
                self._offer(room.name, x)
            return
        if typed is not None:
            room.submit(Inbound(str(row["message_id"]), str(row["sender"]), said + extra, attempt=attempts, cut=cut, then=gone,
                                received=float(row["received"] or 0)))
            return
        if getattr(m, "edited_at", None) is not None:     # edited while Yerk was away: never a go-ahead (Ledger.go_ahead)
            self.ledger.inbound_set(str(m.id), note="; ".join(x for x in (row.get("note"), "edited before it was read") if x))
        files = await self.stage(room, m)
        if any(str(getattr(r, "emoji", "")) == WAIT and getattr(r, "me", False) for r in getattr(m, "reactions", None) or []):
            await self._react(cid, m.id, "", remove=WAIT)   # it waited behind a turn when the restart came; marked again if it does again
        room.submit(Inbound(str(m.id), str(row["sender"]), self.inbound_text(room, m, files) + extra, attempt=attempts, files=files, cut=cut,
                            by=author_of(m), received=float(row["received"] or 0)))   # its first time: no later hold is its word's

    def _cut(self, room: str, turn: str, plain: str, sent: list[dict[str, Any]]) -> tuple[tuple[str, str, str], ...]:
        """The line a message goes with when a planned stop cut the reply to it in turn `turn`, and the session it is for (cuts.of)."""
        return cuts.of(self.ledger, room, turn, plain, sent)

    def _written_to(self, room: Room, row: dict[str, Any]) -> str:
        """Who the message of open row `row` was written to: its `audience` (take's: who the room answered as it came in), else
        (a row from before that column, or the harness's own: the room's ask) who the room answered at its `received` time
        by its record (memory.heard_then); "" when that cannot be read, which is no room's audience."""
        if had := str(row.get("audience") or ""):
            return had
        if self.state is None:
            return ""
        return heard_then(self.state, room_id(room.name, room.conf), float(row.get("received") or 0))

    async def _again(self, ch: Any, cid: int, room: Room, mid: str) -> None:
        """recover's second try at a message whose first raised, unless it was ended meanwhile. One that raises again is said
        in the room (words.NOT_READ_BACK, posted for it as the two-attempt notice is), then ended; when that notice cannot be
        posted it stays open as it was, for the next start: never ended unsaid. Its attempts stay: they count turns started."""
        if (row := self.ledger.inbound_get(mid)) is None or row["state"] not in OPEN:
            return
        try:
            await self._reopen(ch, cid, room, row)
            return
        except Exception as e:
            failed = e
        try:
            await self._post(room.name, f"{words.NOT_DONE} {words.NOT_READ_BACK}", "notice", [mid])
        except Exception as e:
            log.warning("room %s: message %s in channel %s left open for the next start, its notice not posted: %s (read: %s)",
                        room.name, mid, cid, fault(e), fault(failed))
            return
        self.ledger.inbound_set(mid, state="abandoned", note=f"not read back after a restart ({type(failed).__name__})")
        log.warning("room %s: message %s in channel %s not read back after the restart, said in the room and ended: %s",
                    room.name, mid, cid, fault(failed))

    async def redeliver(self, ch: Any, room: Room) -> None:
        """Parts a crash left unconfirmed: posted once, labelled, unless the room already shows
        them (posted before the crash, never confirmed); their messages are then answered. Each post meets the comparison of
        who its rows' session was made for, as the rows keep it, with who the room answers now (_kept), right before its send:
        a difference posts none of that key's words, its rows failed POST_OTHERS, and its messages are left for the start."""
        pending = self.ledger.deliveries(room.name, "pending")
        if not (keys := list(dict.fromkeys(r["key"].rsplit(":", 1)[0] for r in pending))):
            return
        mine: dict[str, str] = {}
        files: list[tuple[str, str, int]] = []    # (message id, file name, size) of the bot's own posts
        oldest = min(r["created"] for r in pending) - 5
        after = discord.Object(int((oldest * 1000 - 1420070400000)) << 22)
        async for m in ch.history(after=after, limit=100, oldest_first=True):
            if self.client.user is not None and m.author.id == self.client.user.id:
                mine.setdefault((m.content or "").strip(), str(m.id))
                files += [(str(m.id), a.filename, int(a.size or 0)) for a in getattr(m, "attachments", []) or []]
        claimed = {str(r["message_id"]) for r in self.ledger.deliveries(room.name) if r["message_id"]}
        for key in keys:
            rows = sorted(self.ledger.deliveries_of(room.name, key),
                          key=lambda r: int(r["key"].rsplit(":", 1)[1]) if r["key"].rsplit(":", 1)[1].isdigit() else 0)
            if rows[0]["kind"] == "file":
                await self._redeliver_file(ch, room.name, rows[0], files, claimed, self._kept(room, rows[:1]))
                continue
            for r in rows:
                found = mine.get((r["body"] or "").strip())
                if r["state"] == "pending" and found:
                    self.ledger.delivery_set(r["key"], state="sent", message_id=found, sent=time.time(),
                                             note="found in the room after a restart")
            try:
                async with self._lock(room.name):
                    ids = await self._deliver(room.name, key, label=True, fits=self._kept(room, self.ledger.deliveries_of(room.name, key)))
            except OtherAudience:                 # its rows failed POST_OTHERS (_deliver); nothing of it posted
                log.info("room %s: %s not redelivered after a restart: %s", room.name, key, words.POST_OTHERS)
                continue
            inbound = [x for x in str(rows[0]["inbound"] or "").split(",") if x]
            turn_id = self.ledger.turn_for_key(key.split("-")[0])
            for mid in inbound:
                self.ledger.inbound_set(mid, state="answered", answered=time.time(), reply_ids=",".join(ids),
                                        turn_id=turn_id, note="reply redelivered after a restart")
                await self._react(ch.id, mid, DONE, remove=ACK)
            log.info("room %s: %s redelivered after a restart (%d part(s))", room.name, key, len(ids))

    def _kept(self, room: Room, rows: list[dict[str, Any]]) -> Callable[[], bool] | None:
        """The comparison a redelivery's posts meet right before each send: each pending row's words with who its session was
        made for, as the row keeps it (Room.fits_kept: a row from before the column as made for the owner alone, since where
        no audience is known none of the words is posted); None when every one holds no session's words (OWN). A job's output
        planned as OWN, as main's code planned it before a run's stamp reached its rows, holds a run's words all the same:
        compared as made for the owner alone, since its row keeps no audience."""
        def made(r: dict[str, Any]) -> str | None:
            a = r.get("audience")
            return ("" if str(r["key"]).startswith("job-") else None) if a == OWN else str(a or "")
        each = [room.fits_kept(m) for m in dict.fromkeys(made(r) for r in rows if r["state"] == "pending") if m is not None]
        return each[0] if len(each) == 1 else (lambda: all(f() for f in each)) if each else None   # one: its audience kept

    async def _redeliver_file(self, ch: Any, room: str, r: dict[str, Any], seen: list[tuple[str, str, int]], claimed: set[str],
                              fits: Callable[[], bool] | None = None) -> None:
        """A file a crash left unconfirmed: in the room already (a bot post since it was planned with
        an attachment of its name and size that no other delivery holds), it is recorded; absent, it
        is sent once from its outbox snapshot, labelled; with no snapshot, the room is told. `fits`, its row's comparison
        (_kept), is made before it is sent or said and again right before each send: a difference posts none of it, its
        caption, its name or its notice, the row failed POST_OTHERS."""
        key, name, size = str(r["key"]), str(r["file"] or ""), r["size"]
        hit = next((mid for mid, n, s in seen if n == name and (size is None or s == int(size)) and mid not in claimed), None)
        if hit:
            claimed.add(hit)
            self.ledger.delivery_set(key, state="sent", message_id=hit, sent=time.time(), note="found in the room after a restart")
            log.info("room %s: file %s (%s) found in the room after a restart", room, name, key)
            return
        if fits is not None and not fits():       # who the room answers changed since its session made it
            self.ledger.delivery_set(key, state="failed", error=words.POST_OTHERS)
            log.info("room %s: file %s not redelivered after a restart: %s", room, key, words.POST_OTHERS)
            return
        base = key.rsplit(":", 1)[0]
        snaps = sorted((self.state / "rooms" / room / "outbox").glob(f"*-{base}-{name}")) if self.state else []
        snap = snaps[-1] if snaps else None
        why = words.file_why("gone") if snap is None else self.file_problem(ch, snap, room)
        caption = f"{REDELIVERED}\n{r['body'] or ''}".strip()
        m = None
        if why is None and snap is not None:
            try:
                async with self._lock(room):
                    await self._debug_pause("before-post")
                    if fits is not None and not fits():   # on the loop, no await before the send
                        self.ledger.delivery_set(key, state="failed", error=words.POST_OTHERS)
                        return
                    m = await ch.send(content=caption[:MAX], file=discord.File(str(snap), filename=name), nonce=nonce_for(key))
            except discord.HTTPException as e:
                why = refusal(e, upload_limit(ch))
        if m is None:
            self.ledger.delivery_set(key, state="failed", error=f"not confirmed before a restart; {why}")
            if fits is not None:                  # its notice names the file: the row's comparison, under the notice's key
                self.checks[(room, f"{base}-notice")] = fits
            await self._notice(room, f"{words.NOT_DONE} {words.NOT_SENT_AGAIN.format(name=name, why=why)}", f"{base}-notice")
            return
        self.ledger.delivery_set(key, state="sent", message_id=str(m.id), sent=time.time(),
                                 attempts=int(r["attempts"] or 0) + 1, note=REDELIVERED)
        self.ledger.outbound(room=room, channel=str(ch.id), kind="file", message_id=str(m.id), chars=len(caption),
                             file=name, inbound=r["inbound"])
        log.info("room %s: file %s (%s) sent again from its snapshot after a restart", room, name, key)

    def _apart(self, step: Coroutine[Any, Any, Any]) -> None:
        """`step` run with nobody waiting for it, its task held until it is done: Python may drop one only the loop knows."""
        self.later.add(task := asyncio.ensure_future(step))
        task.add_done_callback(self.later.discard)

    # outbound: called from room threads
    def _call(self, coro: Coroutine[Any, Any, T], wait: bool = True) -> T | None:
        assert self.loop
        if wait:
            return asyncio.run_coroutine_threadsafe(coro, self.loop).result(180)
        self.loop.call_soon_threadsafe(self._apart, coro)
        return None

    def post_check(self, room: str, key: str, fits: Callable[[], bool]) -> None:
        """The room's comparison for its next post under `key`: whether who the session that made the words was made for is
        who the room answers now (Room.fits). Read on the loop inside the post's own coroutine, right before each send, where
        join_added changes who the room answers too, so the two never interleave: OtherAudience."""
        self.checks[(room, key)] = fits

    def open_card(self, room: str, text: str) -> None:
        self._call(self._open(room, text, "turn"), wait=False)

    def progress(self, room: str, text: str) -> None:
        """The card's newest text: a CardText carries its own comparison (Room._card_fits), so the edit made later shows it
        only when the comparison it came with holds; a plain text (a new card's harness line) has none."""
        self.want[room] = text
        self._call(self._edit(room), wait=False)

    def reply(self, room: str, text: str, inbound: list[str], card: str | None = None, key: str | None = None) -> list[str]:
        """The reply; the card goes, unless `card` is given: then the card keeps that line."""
        return self._call(self._finish(room, text, inbound, DONE, card=card, key=key)) or []

    def notice(self, room: str, text: str, inbound: list[str], card: str | None = None, key: str | None = None) -> list[str]:
        """A visible failure: the turn's card kept and edited to `card` (what was owed), else `text` posted."""
        return self._call(self._finish(room, text, inbound, FAILED, kind="notice", card=card, key=key, instead=card is not None)) or []

    def silent(self, room: str, inbound: list[str], card: str | None, key: str | None = None, how: str = "") -> list[str]:
        """A final of exactly NO_REPLY: nothing posted; the turn's card kept and edited to `card`, its row kind `silent`. `card`
        None: the card goes, its own row closed `how` (Room._no_card), and nothing of this end is in the room."""
        return self._call(self._finish(room, "", inbound, DONE, kind="silent", card=card, key=key, instead=True, how=how)) or []

    def taken(self, room: str, message_id: str) -> None:
        """A message folded into the running reply, taken in by Claude Code (Room._taken): TAKEN beside ACK, which the
        reply's swap takes off as before."""
        self._mark(room, message_id, TAKEN)

    def waiting(self, room: str, message_id: str) -> None:
        """A message queued behind the running turn (Room.submit): WAIT, until unwait."""
        self._mark(room, message_id, WAIT)

    def unwait(self, room: str, message_id: str) -> None:
        """The message queued behind a turn is written now (its own turn, or the drain): WAIT off."""
        self._mark(room, message_id, "", remove=WAIT)

    def _mark(self, room: str, mid: str, emoji: str, remove: str | None = None) -> None:
        """A mark on a Discord message alone (a relay's or a page's id has none, as at the reply), never waited for: each
        room's marks run in the order asked, so a WAIT is never taken off before it is put on. Only a message of the room's own
        channel, by its row: the mark is asked there, and a watched channel's message has none (that channel is only read)."""
        if mid.isdigit() and room in self.names and (row := self.ledger.inbound_get(mid)) is not None and row["channel"] == str(
                self.names[room]):
            self._call(self._marked(room, int(mid), emoji, remove), wait=False)

    async def _marked(self, room: str, mid: int, emoji: str, remove: str | None) -> None:
        async with self.marking.setdefault(room, asyncio.Lock()):
            await self._react(self.names[room], mid, emoji, remove=remove)

    # outbound: on the loop
    def _lock(self, room: str) -> asyncio.Lock:
        return self.locks.setdefault(room, asyncio.Lock())

    async def _channel(self, room: str) -> Any:
        cid = self.names[room]
        return self.client.get_channel(cid) or await self.client.fetch_channel(cid)

    async def _react(self, cid: int, mid: int | str, emoji: str, remove: str | None = None) -> None:
        """Only in a room's own channel, on a message the ledger does not place elsewhere (watched, a relay)."""
        row = self.ledger.inbound_get(str(mid))
        if cid not in self.names.values() or (row is not None and row["channel"] != str(cid)):
            return
        ch = self.client.get_channel(cid) or await self.client.fetch_channel(cid)
        pm = ch.get_partial_message(int(mid))
        try:
            if remove:
                await pm.remove_reaction(remove, self.client.user)
            if emoji:                             # "": a mark taken off alone (unwait)
                await pm.add_reaction(emoji)
        except discord.HTTPException as e:
            log.warning("reaction on %s failed: %s", mid, e)

    async def _open(self, room: str, text: str, kind: str) -> None:
        async with self._lock(room):              # a stream edit already waiting stays, shown only as its own comparison holds
            self.edited.pop(room, None)
            try:
                card = await (await self._channel(room)).send(text[:MAX])
            except discord.HTTPException as e:
                log.warning("card in %s failed: %s", room, e)
                return
            self.cards[room], self.shown[room] = card, text
            self._typing_end(room)                # the card exists: the typing signal stops here
            self.ledger.outbound(room=room, channel=str(card.channel.id), kind="progress", message_id=str(card.id),
                                 chars=len(text), body=text[:MAX])
            self.ledger.card_open(str(card.id), room, kind)
        if room in self.want:                     # it arrived before the card did: show it now
            await self._edit(room)

    def _wait(self, key: str) -> float:
        last = self.edited.get(key)
        return 0.0 if last is None else MIN_EDIT - (time.monotonic() - last)

    async def _edit(self, room: str, key: str | None = None) -> None:
        """Show the card's newest wanted text: at most one edit a second per card, the comparison that came with that text made
        on the loop right before the edit, never the room's newest. `key` is the card's own (a worker's); a turn's card is
        keyed by its room."""
        key = key or room
        while True:
            while (wait := self._wait(key)) > 0:
                await asyncio.sleep(wait)
            async with self._lock(key):
                if self._wait(key) > 0:           # another edit went out while this one waited for the lock
                    continue
                text, card = self.want.pop(key, None), self.cards.get(key)
                if text is None or card is None or text == self.shown.get(key):
                    return
                if (fits := getattr(text, "fits", None)) is not None and not fits():   # the comparison that came with it:
                    if key != room:               # the room answers others now, so not shown; a worker's card is closed
                        self._close_worker(room, key, card)   # for good, nothing more of it shown
                    return
                try:
                    await card.edit(content=text[:MAX])
                except discord.HTTPException as e:
                    log.warning("progress in %s failed: %s", room, e)
                    if isinstance(e, discord.NotFound):   # deleted by anyone: forgotten, never edited again (2026-11-07)
                        self.cards.pop(key, None)
                        for d in (self.shown, self.edited, self.want):
                            d.pop(key, None)
                        self.ledger.card_close(str(card.id), "found deleted at an edit")
                    return
                self.edited[key], self.shown[key] = time.monotonic(), text
                self.ledger.outbound(room=room, channel=str(self.names[room]), kind="progress-edit",
                                     message_id=str(card.id), chars=len(text), body=text[:MAX])
                return

    async def take_back(self, room: str, at: tuple[int | None, int], text: str = "") -> str:
        """A post of Yerk's own in `room`'s own channel taken back for `unsend`: deleted, or with `text` edited to read it.
        Discord's word decides whose it is (the message read there first): the bot's own post in that channel and no other,
        never a person's or another channel's, and never a card still open (its turn or worker settles it); the ledger's then
        decides it is the room's own words, a part of its reply or its send (Ledger.room_said), never the code's in its name,
        a gate's hold notice the owner's word answers, a texting card or a held call's file among them, nor a send another
        room made here (its turn's key says whose). Its outbound row says what became of it, and the day log files that
        under its id as an edit is filed. Returns its id; a miss is watch.Failed in words."""
        cid, mid = at
        if cid not in (None, own := self.names[room]):
            raise watch.Failed(words.UNSEND_NOT_HERE)
        if str(mid) in {str(r["message_id"]) for r in self.ledger.cards_open(room)}:
            raise watch.Failed(words.UNSEND_CARD)
        if (m := await self._read(room, own, mid, False, words.UNSEND_NOT_HERE, gone=False)) is None:
            raise watch.Failed(words.UNSEND_NOT_FOUND)
        if getattr(m.author, "id", None) != self._me():
            raise watch.Failed(words.UNSEND_NOT_OURS)
        running = frozenset(r.turn_key for r in self.rooms.values() if r.name != room)   # each other room's turn: the one it is in, or its last
        if not self.ledger.room_said(room, str(mid), running):   # the bot's, but the code's words (a hold, a notice, a card) or another room's
            raise watch.Failed(words.UNSEND_NOT_SAID)
        if text and (fits := getattr(text, "fits", None)) is not None and not fits():   # the calling session's comparison
            raise watch.Failed(words.POST_OTHERS)          # (a CardText, Yerkd.tool_unsend), on the loop right before the edit
        try:
            await (m.edit(content=text) if text else m.delete())
        except discord.NotFound:
            raise watch.Failed(words.UNSEND_NOT_FOUND) from None
        except discord.HTTPException as e:
            raise watch.Failed(words.UNSEND_REFUSED.format(why=str(e.text or e.status)[:120])) from None
        except LOST:
            raise watch.Failed(words.WATCH_DISCORD_DOWN) from None
        self.ledger.outbound(room=room, channel=str(own), kind="unsend-edit" if text else "unsend", message_id=str(mid),
                             chars=len(text), body=text or None)
        if not text:                              # deleted: no answer of its turn's any more (Ledger.turn_posts)
            self.ledger.taken_back(room, str(mid))
        self._file(room, str(mid), "yerk", text or words.UNSENT, edited=True)
        return str(mid)

    async def ask(self, room: str, text: str, channel: str = "") -> dict[str, str]:
        """The `ask` tool's post (Yerkd.tool_ask): `text` in the channel `room` watches, under a mention of the assistant
        there (_whom), that one mention let through and nothing else pinged, so an assistant that takes a bot's message only
        when it is mentioned takes it. One post a call, sent once more under its nonce when the connection drops it; its
        row is the room's own message there (its sender HARNESS), so it opens the room's hold on that channel as the
        owner's message there does and a restart reads it back as recover reads any open row there: the assistant's first
        answer after it to settle comes back as a turn of its own (_release), else the line that it had not come within
        ASK_WAIT. One ask at a time, its slot (asking) taken before the first await after the check, so a second call made
        at once is refused too. Returns who was asked, the channel and the post's id; a miss is watch.Failed in words, a
        Discord fault on the way too (the channel's fetch, the read for whom to mention, the post). With `channel`, a note in
        another of that assistant's own channels instead (note)."""
        if channel.strip():
            return await self.note(room, text, channel.strip())
        r, cid = next((x for x in self.rooms.values() if x.name == room), None), self._watched(room)
        if r is None or cid is None:
            raise watch.Failed(words.ASK_NO_WATCH)
        if not self.assistants:
            raise watch.Failed(words.ASK_NO_ASSISTANT)
        where: Any = cid
        try:
            ch = self.client.get_channel(cid) or await self.client.fetch_channel(cid)
            who, where = self._there(r, ch)
            if room in self.asking or (h := self.held.get(room)) is not None and any(s == HARNESS for _, s, _, _ in h.msgs.values()):
                raise watch.Failed(words.ASK_WAITING.format(channel=where, who=who))
            self.asking.add(room)
            try:
                if (bot := await self._whom(ch)) is None:
                    raise watch.Failed(words.ASK_WHOM.format(channel=where))
                own = self.client.get_channel(self.names[room])
                body = words.ASK_POST.format(mention=f"<@{bot}>", text=text.strip(), channel=getattr(own, "name", None) or self.names[room])
                if len(body) > MAX:
                    raise watch.Failed(words.ASK_TOO_LONG.format(n=len(text.strip()), most=MAX - len(body) + len(text.strip())))
                m = await self._mentioning(ch, body, bot)
                mid = str(m.id)
                self.ledger.outbound(room=room, channel=str(cid), kind="ask", message_id=mid, chars=len(body), body=body)
                self.ledger.inbound_add(mid, room, str(cid), HARNESS, len(text), created=stamp(m))
                self._file(room, mid, "yerk", body, when=getattr(m, "created_at", None))
                self._hold(r, m, HARNESS)
            finally:
                self.asking.discard(room)
        except (discord.HTTPException, *LOST) as e:
            log.warning("room %s: its ask in %s not posted: %s", room, cid, fault(e))
            raise watch.Failed(words.ASK_NOT_POSTED.format(channel=where, why=asked_why(e))) from None
        return {"asked": who, "channel": str(where), "message": mid, "waits": words.span(self.held[room].wait)}

    def _watched(self, room: str) -> int | None:
        """The channel `room` watches (add_room's `watch`), None when it watches none."""
        return next((c for c, r in self.rooms.items() if r.name == room and c != self.names.get(room)), None)

    async def _whom(self, ch: Any) -> int | None:
        """The assistant an ask in the watched channel `ch` mentions: the one `[watch] assistants` lists, else the newest of
        them to speak in its last ASK_LOOK messages; None when none of several has."""
        if len(self.assistants) == 1:
            return next(iter(self.assistants))
        async for m in ch.history(limit=ASK_LOOK):
            if m.author.id in self.assistants:
                return int(m.author.id)
        return None

    async def _mentioning(self, ch: Any, body: str, bot: int) -> Any:
        """One post of an ask in `ch` that lets only the mention of `bot` ping, never everyone or a role, so an assistant that
        takes a bot's message only when it is mentioned takes it; sent once more under its nonce when the connection drops it,
        so Discord returns the first post for the second."""
        key, let = nonce_for(f"a{uuid.uuid4().hex[:12]}"), discord.AllowedMentions(
            everyone=False, roles=False, replied_user=False, users=[discord.Object(id=bot)])
        try:
            return await ch.send(body, nonce=key, allowed_mentions=let)
        except LOST:
            return await ch.send(body, nonce=key, allowed_mentions=let)

    def _who(self, room: str) -> str:
        """Who the owner talks to where `room` watches (`watch_assistant`), else the other assistant: an ask's `asked`."""
        r = next((x for x in self.rooms.values() if x.name == room), None)
        return str(getattr(r, "conf", {}).get("watch_assistant") or words.OTHER_ASSISTANT)

    async def elsewhere(self, room: str, given: str) -> tuple[Any, int, str]:
        """The channel an ask's `channel` names (need 204), one of the other assistant's own in the room's own server: (the
        channel, whom to mention, its name). By its link, its mention or its id (channel_named; fetched when the cache lacks
        it, an archived thread too), else by its name as Discord shows it (folded) among the text channels and active threads
        of the server the room's own channel and the one it watches are in. That assistant's own: one of `[watch] assistants`
        has spoken in its last ASK_LOOK messages, the newest of them there the one mentioned. watch.Failed in words for no
        assistant named, none found or several, one outside that server, the channel the room watches (an ask there comes
        back: no `channel`), a room's own channel (`send` posts there), one none of them has spoken in, and a Discord fault on
        the way (the fetch, the read). The gate asks it before any hold (Yerkd.ask_refusal), and the post again (note)."""
        if not self.assistants:
            raise watch.Failed(words.ASK_NO_ASSISTANT)
        watched, cid, name = self._watched(room), channel_named(given), given.strip().lstrip("#")
        homes = (self.client.get_channel(c) for c in (self.names.get(room), watched) if c is not None)
        servers = {at: g for g in (getattr(c, "guild", None) for c in homes) if (at := getattr(g, "id", None)) is not None}
        try:
            if cid is not None:
                ch = self.client.get_channel(cid) or await self.client.fetch_channel(cid)
                if getattr(getattr(ch, "guild", None), "id", None) not in servers:
                    raise watch.Failed(words.ASK_THERE_OUTSIDE)
            else:
                found = [c for g in servers.values() for c in (*getattr(g, "text_channels", ()), *getattr(g, "threads", ()))
                         if folded(given) and folded(str(getattr(c, "name", "") or "")) == folded(given)]
                if len(found) != 1:
                    raise watch.Failed((words.ASK_THERE_MANY if found else words.ASK_THERE_NONE).format(channel=name, n=len(found)))
                ch = found[0]
            name = str(getattr(ch, "name", None) or ch.id)
            if not callable(getattr(ch, "history", None)) or not callable(getattr(ch, "send", None)):   # a category, a forum
                raise watch.Failed(words.ASK_THERE_NONE.format(channel=name))
            if ch.id == watched:
                raise watch.Failed(words.ASK_THERE_WATCHED.format(channel=name))
            if (own := next((n for n, c in self.names.items() if c == ch.id), None)) is not None:
                raise watch.Failed(words.ASK_THERE_ROOM.format(channel=name, room=own))
            async for m in ch.history(limit=ASK_LOOK):
                if m.author.id in self.assistants:
                    return ch, int(m.author.id), name
        except (discord.HTTPException, *LOST) as e:
            log.warning("room %s: the channel its ask names not read: %s", room, fault(e))
            raise watch.Failed(words.ASK_NOT_POSTED.format(channel=name, why=asked_why(e))) from None
        raise watch.Failed(words.ASK_THERE_NOT_THEIRS.format(channel=name, who=self._who(room), n=ASK_LOOK))

    async def note(self, room: str, text: str, given: str) -> dict[str, str]:
        """`ask` with a `channel` (need 204): `text` as a note in another of the other assistant's own channels, the one the
        owner names (elsewhere), under a mention of that assistant alone (_mentioning), a line under it naming the room it came
        from and that the answer stays there. Nothing is held and no turn waits on it: the owner reads the answer there. Its
        row is an outbound ask's and the room's day log files it as its own post. Returns whom it mentioned, the channel's
        name, the post's id and its link; a miss is watch.Failed in words, a Discord fault on the way too."""
        ch, bot, where = await self.elsewhere(room, given)
        own = self.client.get_channel(self.names[room])
        body = words.ASK_THERE_POST.format(mention=f"<@{bot}>", text=text.strip(), channel=getattr(own, "name", None) or self.names[room])
        if len(body) > MAX:
            raise watch.Failed(words.ASK_TOO_LONG.format(n=len(text.strip()), most=MAX - len(body) + len(text.strip())))
        try:
            m = await self._mentioning(ch, body, bot)
        except (discord.HTTPException, *LOST) as e:
            log.warning("room %s: its note in %s not posted: %s", room, ch.id, fault(e))
            raise watch.Failed(words.ASK_NOT_POSTED.format(channel=where, why=asked_why(e))) from None
        mid = str(m.id)
        self.ledger.outbound(room=room, channel=str(ch.id), kind="ask", message_id=mid, chars=len(body), body=body)
        self._file(room, mid, "yerk", body, when=getattr(m, "created_at", None))
        return {"asked": self._who(room), "channel": where, "message": mid,
                "link": f"https://discord.com/channels/{getattr(ch.guild, 'id', '@me')}/{ch.id}/{mid}"}

    def _asked_line(self, room: Room, m: Any) -> str:
        """The room's own ask in a held group, as its answer's turn reads it: whom it asked, where, at its own time in the
        room's zone, and its words, the mention and the footer of words.ASK_POST off, whitespace folded, cut at ANSWER_MAX."""
        who, where = self._there(room, m.channel)
        said = " ".join(ASK_MENTION.sub("", str(m.content or "").rsplit("\n" + words.SUB, 1)[0], count=1).split())
        at = datetime.fromtimestamp(stamp(m), ZoneInfo(str(getattr(room, "conf", {}).get("timezone") or "UTC")))
        return words.ASKED_THERE.format(who=who, channel=where, at=at.strftime("%H:%M"),
                                        text=said if len(said) <= ANSWER_MAX else said[:ANSWER_MAX - 3] + "...")

    async def offer(self, room: str, kind: str, name: str, part: str, parts: list[str]) -> None:
        """A saved card's or login's offer to the owner (Yerkd.tool_saved): one post in `room`'s own channel naming it by kind,
        name and part, never a value, with one button whose custom_id is OFFER_ID and a single-use token. The button goes as
        the post's components alone, no view kept in the library's store, so the tap is on_interaction's to answer, after a
        restart as before. Its row (token, room, kind, name, the part asked, the post's id, due) is kept in OFFERS until the
        owner's tap (_tap) or OFFER_LIFE's end (lapse: a timer on this loop, or the next start's pass). A post Discord refuses
        or a lost connection raises watch.Failed in words, and no row is kept; so does a channel with no tap to answer it."""
        if self.daemon is None:                            # [discord] commands off: no interaction is answered here
            raise watch.Failed(words.SAVED_NO_TAP)
        token, what = secrets.token_urlsafe(16), {"kind": kind, "name": name, "parts": ", ".join(parts)}
        view = discord.ui.View(timeout=None)
        view.add_item(discord.ui.Button(label=words.SAVED_BUTTON, custom_id=OFFER_ID + token, style=discord.ButtonStyle.primary))
        text = words.SAVED_OFFER.format(**what, n=f"{OFFER_LIFE:g}")
        try:
            ch = await self._channel(room)
            with handle_message_parameters(content=text, view=view, allowed_mentions=discord.AllowedMentions.none()) as params:
                post = (await self.client.http.send_message(ch.id, params=params))["id"]
        except discord.HTTPException as e:
            raise watch.Failed(words.SAVED_POST_REFUSED.format(status=e.status)) from None
        except LOST:
            raise watch.Failed(words.SAVED_POST_LOST) from None
        self.ledger.outbound(room=room, channel=str(ch.id), kind="saved-offer", message_id=str(post), chars=len(text), body=text)
        row = {"token": token, "room": room, "kind": kind, "name": name, "part": part, "parts": parts, "post": str(post),
               "due": self.clock() + OFFER_LIFE}
        try:
            self.keep_offers([*self.offers(), row])
        except OSError as e:                               # an offer not kept is no offer: its button goes at once
            await self._end(row, words.SAVED_ENDED)
            raise watch.Failed(words.SAVED_UNKEPT.format(why=type(e).__name__)) from None
        asyncio.get_running_loop().call_later(OFFER_LIFE, lambda: self._apart(self.lapse(1.0)))

    def offers(self) -> list[dict[str, Any]]:
        """The rows of OFFERS: each live offer of a saved secret, by its token; none with no state folder."""
        try:
            rows = json.loads((self.state / "secrets" / OFFERS).read_text()) if self.state else []
        except (OSError, ValueError):
            return []
        return [r for r in rows if isinstance(r, dict) and isinstance(r.get("token"), str) and isinstance(r.get("due"), (int, float))] \
            if isinstance(rows, list) else []

    def keep_offers(self, rows: list[dict[str, Any]]) -> None:
        """OFFERS written whole or not at all, 0600 in the state's secrets, which no room reads; gone with its last row."""
        if self.state is None:
            return
        (folder := self.state / "secrets").mkdir(mode=0o700, parents=True, exist_ok=True)
        if rows:
            write_private(folder / OFFERS, json.dumps(rows) + "\n")
        else:
            (folder / OFFERS).unlink(missing_ok=True)

    async def _tap(self, it: Any) -> None:
        """A tap on a saved secret's offer (offer's button), in this order, each refusal one ephemeral line and nothing read
        from the private folder: no owner set; not the owner (the offer stays his); not the offer's room's own channel (as a
        command is refused there); a token not in OFFERS, spent or past its due. The owner's first tap in time marks the row
        spent in OFFERS first, so a failure after it still leaves it spent; then the parts are read again (Yerkd.saved_parts)
        and answered as a NEW ephemeral message through _answer, never an edit of the post the channel sees, deleted after
        `reveal_s` as /saved's is; then the post loses its button. A custom_id of SETUP_ID is the setup card's (_setup_tap);
        any other not of OFFER_ID is not this code's: no answer."""
        if (cid := str((it.data or {}).get("custom_id", ""))).startswith(SETUP_ID):
            return await self._setup_tap(it)
        if not cid.startswith(OFFER_ID):
            return
        room, token = self.rooms.get(int(it.channel_id or 0)), cid.removeprefix(OFFER_ID)
        rows = self.offers()
        row = next((r for r in rows if r["token"] == token), None)
        if self.owner is None:
            why = words.NO_OWNER
        elif getattr(it.user, "id", None) != self.owner:
            why = words.NOT_OWNER
        elif room is None:
            why = words.NOT_A_ROOM
        elif (own := self.names[room.name]) != int(it.channel_id):
            why = words.WATCHED.format(room=room.name, own=own)
        elif row is not None and row.get("room") != room.name and row.get("room") in self.names:
            why = words.WATCHED.format(room=row["room"], own=self.names[str(row["room"])])
        elif row is None or row.get("room") != room.name or row.get("spent") or float(row["due"]) <= self.clock():
            why = words.SAVED_SPENT
        else:
            why = ""
        if why:
            self._count(room.name if room else "", "refused", row, why)
            return await it.response.send_message(f"{words.NOT_DONE} {why}", ephemeral=True)
        assert row is not None and room is not None
        row["spent"] = True
        try:
            self.keep_offers(rows)                         # spent in the file before any file of the private folder opens
        except OSError as e:
            log.warning("saved: an offer's tap not taken, its spent mark not written: %s", type(e).__name__)
            return await it.response.send_message(f"{words.NOT_DONE} {words.NOT_RUN}", ephemeral=True)
        shown: list[str] = []

        async def read() -> str:
            got = self.daemon.saved_parts(f"{row['name']}.{row['kind']}", str(row.get("part", "")))
            if isinstance(got, str):
                shown.append(got)
                return f"{words.NOT_DONE} {got}"
            shown.append("")
            return revealed(got[0], got[1], got[2], self.reveal_s if self.reveal_s <= TOKEN_LIFE else 0)
        await self._answer(it, read())
        self._forget(it, "the tap's answer")
        if shown == [""]:
            self._count(room.name, "shown", row)
        else:                                              # nothing there to show, or the reader failed
            self._count(room.name, "refused", row, shown[0] if shown else words.NOT_RUN.replace("\n", "; "))
        await self._end(row, words.SAVED_SHOWN if shown == [""] else words.SAVED_ENDED)

    def _setup_refused(self, it: Any, room: Room | None) -> str:
        """Why /setup, a tap on its card or its form is refused here, "" for none: a command's refusals in their order (no
        owner, not the owner, not a room, a watched channel), then a room with people or any room not the owner's alone."""
        if self.owner is None:
            return words.NO_OWNER
        if getattr(it.user, "id", None) != self.owner:
            return words.NOT_OWNER
        if room is None:
            return words.NOT_A_ROOM
        if (own := self.names[room.name]) != int(it.channel_id):
            return words.WATCHED.format(room=room.name, own=own)
        if self.people.get(int(it.channel_id)) or not self.daemon.owner(room.name):
            return words.SETUP_PEOPLE
        return ""

    def _setup_view(self, buttons: list[tuple[str, str]]) -> discord.ui.View:
        """The card's buttons, SETUP_ROW to a row; stopped before it is sent, so the library keeps none of it in its store
        and every tap is on_interaction's to answer, after a restart as before."""
        view = discord.ui.View(timeout=None)
        for i, (act, name) in enumerate(buttons):
            view.add_item(discord.ui.Button(label=words.SETUP_TURN[act].format(name=name), custom_id=f"{SETUP_ID}{name}:{act}",
                                            style=discord.ButtonStyle.primary if act == "on" else discord.ButtonStyle.secondary,
                                            row=i // SETUP_ROW))
        view.stop()
        return view

    @staticmethod
    def _setup_group(group: str, rows: list[tuple[str, str, str]]) -> tuple[str, list[tuple[str, str]]]:
        """A group's post: its name small and grey, a line an entry, state first; a button for each entry with a switch."""
        return "\n".join([words.SUB + group, *[line for line, _, _ in rows]]), [(act, name) for _, name, act in rows if act]

    async def _setup_post(self, room: str, text: str, buttons: list[tuple[str, str]]) -> None:
        """One post of the card in `room`'s own channel, its buttons as the post's components alone, as offer posts its own."""
        ch = await self._channel(room)
        with handle_message_parameters(content=text[:MAX], view=self._setup_view(buttons), allowed_mentions=discord.AllowedMentions.none()) as params:
            post = (await self.client.http.send_message(ch.id, params=params))["id"]
        self.ledger.outbound(room=room, channel=str(ch.id), kind="setup-card", message_id=str(post), chars=len(text), body=text[:MAX])

    async def _setup_card(self, it: Any, room: Room) -> None:
        """/setup (D7): refused in a room with people; else answered, for the owner alone, that the card is posted, then posted
        in the room's own channel: the check's lines and how to bring the card back, then a post a group (reach, mail, media,
        self), a line an entry and a button for each switch, Turn on or Turn off by its state, read from the install now."""
        if why := self._setup_refused(it, room):
            return await it.response.send_message(f"{words.NOT_DONE} {why}", ephemeral=True)
        await it.response.send_message(f"{words.DONE} {words.SETUP_POSTED}", ephemeral=True)
        try:
            lines, groups = await asyncio.to_thread(self.daemon.setup_card)
            await self._setup_post(room.name, "\n".join([*lines, words.SUB + words.SETUP_AGAIN]), [])
            for group, rows in groups:
                await self._setup_post(room.name, *self._setup_group(group, rows))
        except (discord.HTTPException, *LOST) as e:
            log.warning("setup: the card was not posted in room %s: %s", room.name, type(e).__name__)
            await it.followup.send(f"{words.NOT_DONE} " + words.SETUP_NOT_POSTED.format(why=type(e).__name__), ephemeral=True)

    async def _setup_run(self, room: str, name: str, on: bool, values: dict[str, str] | None = None) -> str:
        r = await self.daemon.setup_switch(room, name, on, values)
        return "\n".join(r["lines"]) or f"{words.NOT_DONE} {words.NOT_RUN}"

    async def _setup_tap(self, it: Any) -> None:
        """A tap on the card's Turn on or Turn off (D8), refused in _setup_refused's order, one ephemeral line each and nothing
        written. Turn on for an entry that asks something not there yet: answered with a form (_setup_form). Else on or off
        at once through _answer (a slow one, npm and a Chromium download, answered in two), then the post's lines and
        buttons edited to the install's new state; the answer's last line says when the rooms get it."""
        name, _, act = str((it.data or {}).get("custom_id", "")).removeprefix(SETUP_ID).rpartition(":")
        room = self.rooms.get(int(it.channel_id or 0))
        if why := self._setup_refused(it, room):
            return await it.response.send_message(f"{words.NOT_DONE} {why}", ephemeral=True)
        assert room is not None
        if act not in ("on", "off"):
            return await it.response.send_message(f"{words.NOT_DONE} {words.NOT_RUN}", ephemeral=True)
        if act == "on" and (fields := self.daemon.setup_asks(name)):
            return await self._setup_form(it, name, fields)
        await self._answer(it, self._setup_run(room.name, name, act == "on"))
        await self._setup_edit(room.name, name, it)

    async def _setup_form(self, it: Any, name: str, fields: list[dict[str, Any]]) -> None:
        """The form a Turn on is answered with (D8): its title names the entry and that what is typed goes through Discord to
        this install's bot, as /login's password does; one short text field an ask, its words the field's label (45 characters
        at most, Discord's limit: a longer one cut at a word, the whole of it the label's description). Stopped before it is
        sent, so discord.py keeps it in no store and its submit comes to on_interaction as a new interaction by its id."""
        modal = discord.ui.Modal(title=words.SETUP_MODAL.format(name=name)[:45], custom_id=f"{SETUP_ID}{name}:ask", timeout=None)
        for a in fields:
            what = str(a["what"])
            modal.add_item(discord.ui.Label(text=what if len(what) <= 45 else what[:42].rsplit(" ", 1)[0] + "...",
                                            description=what[:100] if len(what) > 45 else None, component=discord.ui.TextInput(
                                                custom_id=str(a["field"]), required=True, style=discord.TextStyle.short)))
        modal.stop()
        await it.response.send_modal(modal)

    async def _setup_submit(self, it: Any) -> None:
        """The form's submit, refused in _setup_refused's order, nothing written; else on through the daemon off the loop, each
        value in memory alone and straight to its file. The log line names the entry and its fields, never a value; the
        answer says what was written and that the terminal's prompt is the road that sends nothing through Discord."""
        cid = str((it.data or {}).get("custom_id", ""))
        if not (cid.startswith(SETUP_ID) and cid.endswith(":ask")):
            return
        name, room = cid.removeprefix(SETUP_ID).removesuffix(":ask"), self.rooms.get(int(it.channel_id or 0))
        if why := self._setup_refused(it, room):
            return await it.response.send_message(f"{words.NOT_DONE} {why}", ephemeral=True)
        assert room is not None
        values = dict(submitted((it.data or {}).get("components") or []))
        log.info("setup: the owner's form for %s in room %s, its fields %s", name, room.name, ", ".join(sorted(values)))

        async def run() -> str:
            return await self._setup_run(room.name, name, True, values) + "\n" + words.SETUP_VIA.format(name=name)
        await self._answer(it, run())
        values.clear()
        await self._setup_edit(room.name, name, it)

    async def _setup_edit(self, room: str, name: str, it: Any) -> None:
        """The card's post the tap or the form came from, its lines and buttons edited to the install's state now; a post
        that cannot be edited is one log line."""
        if (mid := getattr(getattr(it, "message", None), "id", None)) is None:
            return
        try:
            group, rows = next((g, r) for g, r in await asyncio.to_thread(self.daemon.setup_groups) if any(n == name for _, n, _ in r))
            text, buttons = self._setup_group(group, rows)
            ch = await self._channel(room)
            await ch.get_partial_message(int(mid)).edit(content=text[:MAX], view=self._setup_view(buttons))
            self.ledger.outbound(room=room, channel=str(ch.id), kind="setup-card-edit", message_id=str(mid), chars=len(text), body=text[:MAX])
        except (StopIteration, discord.HTTPException, *LOST, TypeError, ValueError) as e:
            log.warning("setup: the card's post for %s was not edited: %s", name, type(e).__name__)

    async def lapse(self, late: float = 0.0) -> None:
        """Each offer past its due by `clock` (and `late` seconds, so its own timer never fires a hair early) ended: its post
        edited by its id, its button gone, a line that the offer ended, and its row out of OFFERS (_end)."""
        for r in [r for r in self.offers() if float(r["due"]) <= self.clock() + late]:
            if await self._end(r, words.SAVED_ENDED) and not r.get("spent"):
                self._count(str(r.get("room", "")), "lapsed", r, tool="mcp__yerk__saved")

    async def resume_offers(self) -> None:
        """At the first on_ready: each offer the last process left past its due ended, and each still live on a timer of its own."""
        await self.lapse()
        for r in self.offers():
            asyncio.get_running_loop().call_later(max(float(r["due"]) - self.clock(), 0.0), lambda: self._apart(self.lapse(1.0)))

    def _count(self, room: str, decision: str, row: dict[str, Any] | None, why: str = "", tool: str = "button") -> None:
        """A tap or an offer's end counted as the tool's call is (Yerkd.saved_count): one journal line and one gates row, its
        detail the offer's kind, name and part only, never a value nor its token."""
        if self.daemon is not None:
            what = f"{row.get('kind')} {row.get('name')} ({', '.join(map(str, row.get('parts') or []))})" if row else words.SAVED_UNKNOWN
            self.daemon.saved_count(room, decision, what, why, tool=tool)

    async def _end(self, row: dict[str, Any], line: str) -> bool:
        """An offer's post edited by its id, after a restart too: `line` in place of the offer and no button; then its row out
        of OFFERS. A post already gone, or a room no longer this install's, counts as ended; an edit Discord did not take
        keeps the row for the next pass (its timer's, another offer's, or the next start's)."""
        text = line.format(kind=row.get("kind"), name=row.get("name"), parts=", ".join(map(str, row.get("parts") or [])))
        try:
            ch = await self._channel(str(row["room"]))
            await ch.get_partial_message(int(row["post"])).edit(content=text[:MAX], view=None)
            self.ledger.outbound(room=str(row["room"]), channel=str(ch.id), kind="saved-offer-edit", message_id=str(row["post"]),
                                 chars=len(text), body=text[:MAX])
        except (discord.NotFound, KeyError):
            pass
        except (discord.HTTPException, *LOST, TypeError, ValueError) as e:
            log.warning("saved: %s %s's offer not ended yet: %s", row.get("kind"), row.get("name"), type(e).__name__)
            return False
        rows = self.offers()
        self.keep_offers(left := [r for r in rows if r.get("token") != row.get("token")])
        return len(left) < len(rows)                       # else a pass at the same moment ended it, and counted it

    async def edit_post(self, room: str, message_id: str, text: str, fits: Callable[[], bool] | None = None) -> None:
        """A post of its own in `room`'s channel edited by its id, after a restart too (a text card, texting/holds.py). With
        `fits` (a job's alert post, Jobs.edit), the comparison is made on the loop right before the edit, with no await
        between: a difference edits nothing and raises OtherAudience."""
        ch = await self._channel(room)
        if fits is not None and not fits():
            raise OtherAudience()
        await ch.get_partial_message(int(message_id)).edit(content=text[:MAX])
        self.ledger.outbound(room=room, channel=str(self.names[room]), kind="card-edit", message_id=str(message_id), chars=len(text), body=text[:MAX])

    # worker cards (workers.py), on the event loop
    def _close_worker(self, room: str, key: str, card: Any) -> None:
        """A worker's card whose comparison failed: forgotten and closed POST_OTHERS, never posted or edited again here."""
        self.cards.pop(key, None)
        for d in (self.shown, self.edited, self.want):
            d.pop(key, None)
        self.closed.add(key)
        if card is not None:
            self.ledger.card_close(str(card.id), words.POST_OTHERS)
        log.info("room %s: %s closed, its room answers others than its worker was started for", room, key)

    async def worker_card(self, room: str, key: str, text: str, message_id: str | None = None) -> str | None:
        """A worker's card: posted the first time, or taken back by its message id after a restart,
        then edited on the turn cards' cadence, the latest text winning. Returns its message id. A CardText's comparison
        (Workers._show: who the worker was started for is who its room answers now) is made on the loop right before the
        first post and each edit (_edit): a difference shows nothing more of it, the card closed POST_OTHERS for good."""
        async with self._lock(key):
            if key in self.closed:
                return None
            if key not in self.cards:
                ch = await self._channel(room)
                if message_id:
                    self.cards[key] = ch.get_partial_message(int(message_id))
                elif (fits := getattr(text, "fits", None)) is not None and not fits():
                    self._close_worker(room, key, None)
                    return None
                else:
                    try:
                        card = await ch.send(text[:MAX])
                    except discord.HTTPException as e:
                        log.warning("worker card in %s failed: %s", room, e)
                        return None
                    self.cards[key], self.shown[key] = card, text
                    self.ledger.outbound(room=room, channel=str(ch.id), kind="worker-card", message_id=str(card.id),
                                         chars=len(text), body=text[:MAX])
                    self.ledger.card_open(str(card.id), room, "worker")
                    return str(card.id)
            self.want[key] = text
        await self._edit(room, key)
        card = self.cards.get(key)
        return str(card.id) if card is not None else message_id

    async def worker_settle(self, room: str, key: str, text: str, how: str, message_id: str | None = None) -> str | None:
        """The worker's last card text, shown on the same cadence; the card then closes in the
        ledger and is never edited again."""
        mid = await self.worker_card(room, key, text, message_id)
        async with self._lock(key):
            card = self.cards.pop(key, None)
            for d in (self.want, self.shown, self.edited):
                d.pop(key, None)
        if card is not None:
            self.ledger.card_close(str(card.id), how)
        return mid

    async def _finish(self, room: str, text: str, inbound: list[str], mark: str, kind: str = "reply",
                      card: str | None = None, key: str | None = None, instead: bool = False, how: str = "") -> list[str]:
        fits = self.checks.pop((room, key), None) if key else None    # the room's comparison, run here right before each send
        key = key or f"x{uuid.uuid4().hex[:12]}"
        self._typing_end(room)                    # the reply (or the notice) is what becomes visible now
        made = made_of(None if kind == "notice" else fits)   # what its rows keep: the comparison their post meets (_deliver)
        if not instead:                           # every part on the ledger before the first post
            for i, part in enumerate(split_message(text.strip() or "(empty reply)", LIMIT)):
                self.ledger.delivery_plan(f"{key}:{i}", room, kind, part, ",".join(inbound), audience=made)
        async with self._lock(room):
            self.want.pop(room, None)
            msg = self.cards.pop(room, None)
            ids: list[str] = []
            if instead and msg is None and kind == "notice":   # no card to keep: the notice is posted (a silent turn's
                instead = False                                 # line is posted as its card)
                for i, part in enumerate(split_message(text.strip(), LIMIT)):
                    self.ledger.delivery_plan(f"{key}:{i}", room, kind, part, ",".join(inbound), audience=OWN)
            if not instead:                       # a notice's text is the harness's own line (Room._end): its card is compared
                try:
                    ids = await self._deliver(room, key, fits=None if kind == "notice" else fits)
                except Exception:                 # no reply: the card goes all the same, never left at its working line
                    if msg is not None:           # (seen live); a delete that fails leaves it open for the next start
                        with contextlib.suppress(discord.HTTPException, *LOST):
                            await msg.delete()
                            self.ledger.card_close(str(msg.id), "delivery failed")
                    raise
            if (instead or kind == "notice" and card is not None) and fits is not None and not fits():   # the card is the post
                if msg is not None:               # (or goes): right before it; its card goes, as when a delivery fails, nothing of the
                    with contextlib.suppress(discord.HTTPException, *LOST):   # session's shown
                        await msg.delete()
                        self.ledger.card_close(str(msg.id), words.POST_OTHERS)
                if kind != "notice":
                    raise OtherAudience()
                if instead:                       # a turn that ends unanswered: the harness's own line alone in its place
                    for i, part in enumerate(split_message(text.strip(), LIMIT)):
                        self.ledger.delivery_plan(f"{key}:{i}", room, kind, part, ",".join(inbound), audience=OWN)
                    ids = await self._deliver(room, key)
                card = msg = None
            try:
                if card is not None:
                    msg = msg or await (await self._channel(room)).send(card[:MAX])
                    await msg.edit(content=card[:MAX])
                    self.ledger.outbound(room=room, channel=str(msg.channel.id), kind="card-note",
                                         message_id=str(msg.id), chars=len(card), inbound=",".join(inbound),
                                         body=card[:MAX])
                    self.ledger.card_close(str(msg.id), "kept: " + card.split("\n")[0][:80])
                    if instead:
                        self.ledger.delivery_plan(f"{key}:0", room, kind, card, ",".join(inbound), audience=made_of(fits))
                        self.ledger.delivery_set(f"{key}:0", state="sent", message_id=str(msg.id), sent=time.time(),
                                                 note="the turn's card, kept")
                        ids = [str(msg.id)]
                    if kind == "silent" and card.split("\n")[0] == f"{words.DONE} {words.QUIET}":   # kept first, then the quiet
                        await self._supersede(room, str(msg.id))   # line before it goes: one stands; a NO_VERDICT card never
                else:
                    if instead:                   # a silent end that leaves no card: its row all the same, sent as it is written, so
                        self.ledger.delivery_plan(f"{key}:0", room, kind, "", ",".join(inbound), "sent", message_id="", sent=time.time(),
                                                  note=how, audience=OWN)   # a start after a crash right here reads its turn as over
                    if msg is not None:           # (Ledger.delivered_for): its message is told no second time, nothing is redelivered
                        await msg.delete()
                        self.ledger.card_close(str(msg.id), how or "replaced by the reply")
            except discord.HTTPException as e:
                log.warning("card in %s failed: %s", room, e)
        cid = self.names[room]
        for mid in inbound:
            if mid.isdigit():                     # a Discord message; the harness's own (a relay) has no reaction
                await self._react(cid, mid, mark, remove=ACK)
        return ids

    async def _supersede(self, room: str, kept: str) -> None:
        """The room's quiet card before `kept`, found in the ledger (so a restart changes nothing), is deleted when the room
        said nothing after it; once anything else was said, it stays as history. The caller holds the room's lock."""
        row = self.ledger.last_outbound(room, besides=kept)
        if row is None or row["kind"] != "card-note" or str(row["body"] or "").split("\n")[0] != f"{words.DONE} {words.QUIET}":
            return
        mid = str(row["message_id"])
        try:
            await (await self._channel(room)).get_partial_message(int(mid)).delete()
        except discord.NotFound:
            pass                                  # gone already
        except discord.HTTPException as e:
            log.warning("quiet card %s in %s not removed: %s", mid, room, e)
            return                                # it still stands: its row stays kept
        self.ledger.card_close(mid, "superseded by the next quiet card")

    async def _debug_pause(self, point: str) -> None:
        """A test hook for the crash drill: <state>/debug/pause-delivery holding "before-post 60"
        or "after-post 60" holds every delivery there for that many seconds. Absent: nothing."""
        f = self.state / "debug" / "pause-delivery" if self.state else None
        if f is None or not f.is_file():
            return
        if (words := f.read_text().split()) and words[0] == point:
            secs = float(words[1]) if len(words) > 1 else 60.0
            log.warning("debug pause at %s for %.0f s", point, secs)
            await asyncio.sleep(secs)

    async def _deliver(self, room: str, key: str, label: bool = False, fits: Callable[[], bool] | None = None) -> list[str]:
        """Post every part of `key` not yet in the room, in order; the caller holds the room's lock. A post that dies on the
        connection is sent once more under the same nonce: Discord answers a nonce it already took with that message, never
        a second one (discord.py sends enforce_nonce). A part that failed, and the parts after it, are never posted again. An
        answer of a turn whose earlier answer was refused (Ledger.gave_up) posts under its parts' keys with +N after them: those
        nonces are the refused parts' own, and Discord would give their messages back for this answer's."""
        ch, ids = await self._channel(room), []
        rows = sorted(self.ledger.deliveries_of(room, key), key=lambda r: int(r["key"].rsplit(":", 1)[1]))   # this reply's parts, never the room's history
        again = f"+{n}" if (n := self.ledger.gave_up(room, key)) else ""
        for i, r in enumerate(rows):
            if r["state"] == "sent":
                ids.append(str(r["message_id"]))
                continue
            if r["state"] == "failed":            # the turn's notice on this key posts its card, never this under it
                continue
            body = f"{REDELIVERED}\n{r['body']}" if label else str(r["body"])
            await self._debug_pause("before-post")
            for tries in (1, 2):
                if fits is not None and not fits():  # on the loop, no await before the send (its retry's too): who the room
                    for x in rows[i:]:                # answers changed since the session made it, so none of it is posted, now
                        if x["state"] == "pending":   # or after a restart
                            self.ledger.delivery_set(x["key"], state="failed", error=words.POST_OTHERS)
                    raise OtherAudience()
                try:
                    m = await ch.send(body[:MAX], nonce=nonce_for(f"{r['key']}{again}"))
                    break
                except (discord.HTTPException, *LOST) as e:
                    if tries == 1 and not isinstance(e, discord.HTTPException):
                        log.warning("room %s: %s lost on the connection (%s), posting it once more under its nonce", room, r["key"], e)
                        continue
                    err = (str(e) if isinstance(e, discord.HTTPException) else f"{type(e).__name__}: {e}")[:300]
                    self.ledger.delivery_set(r["key"], state="failed", error=err, attempts=int(r["attempts"] or 0) + tries)
                    self.ledger.outbound(room=room, channel=str(ch.id), kind=r["kind"], chars=len(body), error=err, inbound=r["inbound"])
                    for x in rows[i + 1:]:        # a later call never posts the rest of a reply without this part
                        if x["state"] == "pending":
                            self.ledger.delivery_set(x["key"], state="failed", error=f"{r['key']} before it failed")
                    if tries == 1:
                        raise                     # Discord's own answer: not asked again
                    raise DeliveryFailed(f"{r['key']}: {err}") from e
            await self._debug_pause("after-post")
            self.ledger.delivery_set(r["key"], state="sent", message_id=str(m.id), sent=time.time(),
                                     attempts=int(r["attempts"] or 0) + tries, note=REDELIVERED if label else None)
            self.ledger.outbound(room=room, channel=str(ch.id), kind=r["kind"], message_id=str(m.id), chars=len(body), inbound=r["inbound"])
            self._file(room, str(m.id), "yerk", self._logged(str(r["key"]), body))
            ids.append(str(m.id))
        return ids

    async def confirm(self, room: str, key: str) -> None:
        """Before `key` is tried again (a worker's problem's, Yerkd.worker_problem): a part of it Discord took though its answer never
        came, found in the room by its words since it was planned, as redeliver finds one after a restart, is recorded as sent, so
        the next try posts nothing. Its nonce alone would not do: Discord knows one for a few minutes only."""
        if not (rows := [r for r in self.ledger.deliveries_of(room, key) if r["state"] != "sent"]):
            return
        after = discord.Object(int((min(r["created"] for r in rows) - 5) * 1000 - 1420070400000) << 22)
        async for m in (await self._channel(room)).history(after=after, limit=100, oldest_first=True):
            for r in rows:
                if m.author.id == self._me() and (m.content or "").strip().endswith(str(r["body"]).strip()):
                    self.ledger.delivery_set(r["key"], state="sent", message_id=str(m.id), sent=time.time(), note="found in the room")

    def _logged(self, key: str, body: str) -> str:
        """What the day's log keeps of a post: its words, a side question's answer (Yerkd.room_side's key) said to be one; of a
        worker's problem (its key, ledger.problem_key), sent again after a restart too, its room, its kind and the worker's id
        alone, since every owner room would recall a worker's words as Yerk's."""
        if key.startswith(SIDE_KEY):
            return f"{words.SIDE_ANSWERED}{body}"
        if not key.startswith("problem-"):
            return body
        try:
            return words.problem_logged(self.ledger.problem_by_key(key))
        except Exception:                         # a record, never a reason to lose the post it files
            return words.problem_logged(None)

    async def _post(self, room: str, text: str, kind: str, inbound: list[str], key: str | None = None) -> list[str]:
        fits = self.checks.pop((room, key), None) if key else None    # a room's send to its own channel: its comparison
        key = key or f"{kind[0]}{uuid.uuid4().hex[:12]}"
        for i, part in enumerate(split_message(text.strip() or "(empty)", LIMIT)):
            self.ledger.delivery_plan(f"{key}:{i}", room, kind, part, ",".join(inbound), audience=made_of(fits))
        async with self._lock(room):
            return await self._deliver(room, key, fits=fits)

    async def send_text(self, room: str, text: str, key: str | None = None, inbound: str = "") -> list[str]:
        """A send's rows answer no message (a redelivery marks none answered); `inbound`, its turn's, is for the page (page.Mirror)."""
        return await self._post(room, text, "send", [], key)

    async def notify(self, room: str, text: str, key: str | None = None, in_place: str = "",
                     withheld: Callable[[], None] | None = None) -> list[str]:
        """A visible notice that answers no message (a refused send); under `key`, one that carries a session's words with the
        comparison its caller handed for that key (post_check): a difference posts Yerk's own line in its place (_notice),
        `in_place` when given (a gate's hold line's: words.HELD_OTHERS), and calls `withheld` first."""
        return await (self._notice(room, text, key, in_place, withheld) if key else self._post(room, text, "notice", []))

    async def _notice(self, room: str, text: str, key: str, in_place: str = "",
                      withheld: Callable[[], None] | None = None) -> list[str]:
        """A notice that carries a session's words (the name of a file it chose: NOT_SENT, NOT_SENT_AGAIN; a gate's line that
        quotes its call) under `key`, whose comparison (the post it speaks of, registered where the key is made) is made on the
        loop right before its send (_deliver): a difference posts Yerk's own line in its place (`in_place`, else NOT_DONE
        POST_OTHERS), which names nothing of the session's, and tells the caller so by `withheld`, called once before that line
        (Yerkd._notice closes the hold whose line it was), never by a second read of the comparison. With none registered
        it posts as any notice."""
        try:
            return await self._post(room, text, "notice", [], key=key)
        except OtherAudience:
            if withheld is not None:
                withheld()
            return await self._post(room, in_place or f"{words.NOT_DONE} {words.POST_OTHERS}", "notice", [])

    def file_problem(self, ch: Any, path: Path, room: str = "") -> str | None:
        """Why a file cannot go to `room`, or None. A script (SCRIPTS) goes there only when it answers the owner alone,
        read at this check (config.owner_alone of its conf, people joined); a program (FORBIDDEN) goes to no room."""
        limit = upload_limit(ch)
        if not path.is_file():
            return words.file_why("missing")
        if (ext := path.suffix.lower()) in FORBIDDEN:
            return words.file_why("type", ext=ext)
        if ext in SCRIPTS and not ((r := self.rooms.get(self.names.get(room, 0))) and owner_alone(r.name, r.conf)):
            return words.file_why("script")
        if (size := path.stat().st_size) > limit:
            said, cap = words.sizes(size, limit)
            return words.file_why("size", size=said, limit=cap)
        return words.file_why("empty") if size == 0 else None

    async def send_voice(self, room: str, path: Path, meta: dict[str, Any], key: str | None = None,
                         inbound: str = "") -> tuple[list[str], str]:
        """A note voice_note.py made, as one Discord voice message: send_file's path with the voice form, and why it went as
        the plain audio file instead when Discord refused that form or dropped its flag ("" when it went as voice)."""
        plain: list[str] = []
        ids = await self.send_file(room, path, key=key or f"v{uuid.uuid4().hex[:12]}", inbound=inbound, voice=(meta, plain))
        return ids, "; ".join(plain)

    async def _voice(self, ch: Any, path: Path, name: str, meta: dict[str, Any], nonce: str, plain: list[str],
                     fits: Callable[[], bool] | None = None) -> Any:
        """One voice message: flag 8192, no content, the file as audio/ogg with its duration and waveform, through the bot's
        own HTTP client, since discord.py's send posts a file as application/octet-stream and Discord reads the voice fields
        only beside an audio/ type. Refused (but for size), it goes as the plain file and `plain` says why, its send_file's
        comparison made again right before it."""
        try:
            with handle_message_parameters(file=VoiceFile(str(path), name, meta), flags=discord.MessageFlags(voice=True),
                                           nonce=nonce) as params:
                for part in params.multipart or []:
                    if str(part.get("name", "")).startswith("files["):
                        part["content_type"] = "audio/ogg"
                data = await self.client.http.send_message(ch.id, params=params)
        except discord.HTTPException as e:
            if e.status == 413 or getattr(e, "code", None) == 40005:
                raise                                 # too large as voice is too large as a file: send_file says so
            plain.append(refusal(e, upload_limit(ch)))
            if fits is not None and not fits():
                raise OtherAudience() from None
            return await ch.send(file=discord.File(str(path), filename=name), nonce=nonce)
        if not int(data.get("flags") or 0) & VOICE_FLAG:
            plain.append(words.VOICE_PLAIN)
        return SimpleNamespace(id=int(data["id"]))

    async def send_file(self, room: str, path: Path, caption: str = "", key: str | None = None, inbound: str = "",
                        voice: tuple[dict[str, Any], list[str]] | None = None) -> list[str]:
        """The one file path: checked, sent from a snapshot under a new name, its message id
        recorded; any miss is a visible notice in the room and a ValueError for the caller. A file
        the same message already had in the room (a turn a crash cut short, run again) is not sent
        twice: its message id comes back. With `voice` (send_voice's), it is posted as a voice message. A room's send to its own
        channel carries its comparison (post_check, under `key`), made on the loop right before each send: a difference sends
        nothing of it, the caption or the note either, and raises OtherAudience."""
        fits = self.checks.pop((room, key), None) if key else None    # popped first: no road below leaves it behind
        key = key or f"f{uuid.uuid4().hex[:12]}"
        ch, name = await self._channel(room), safe_name(path.name)
        size = path.stat().st_size if path.is_file() else None
        if inbound and size is not None:
            for r in self.ledger.files_sent_for(inbound.split(",")):
                if r["file"] == name and r["size"] == size:
                    log.info("room %s: %s is in the room already for this message (%s); not sent again", room, name, r["message_id"])
                    return [str(r["message_id"])]
        row = self.ledger.delivery_plan(f"{key}:0", room, "file", caption, inbound, file=name, size=size, type=file_type(name),
                                        audience=made_of(fits))
        if row["state"] == "sent":                # this key went out already
            return [str(row["message_id"])]
        why = self.file_problem(ch, path, room)
        snap = None
        if why is None and self.state:
            outbox = self.state / "rooms" / room / "outbox"
            outbox.mkdir(parents=True, exist_ok=True)
            snap = outbox / f"{time.strftime('%Y%m%d-%H%M%S')}-{key}-{name}"
            shutil.copyfile(path, snap)           # a later rewrite of the source cannot change what goes out
        m = None
        if why is None:
            try:
                async with self._lock(room):
                    await self._debug_pause("before-post")
                    if fits is not None and not fits():   # on the loop, no await before the send: who the room answers changed
                        raise OtherAudience()
                    m = await (self._voice(ch, snap or path, name, voice[0], nonce_for(f"{key}:0"), voice[1], fits) if voice else
                               ch.send(content=caption[:MAX] or None, file=discord.File(str(snap or path), filename=name),
                                       nonce=nonce_for(f"{key}:0")))
                    await self._debug_pause("after-post")
            except discord.HTTPException as e:
                why = refusal(e, upload_limit(ch))
            except OtherAudience:                         # since the session made it: none of it posted, now or after a restart
                self.ledger.delivery_set(f"{key}:0", state="failed", error=words.POST_OTHERS)
                raise
        if m is None:
            self.ledger.delivery_set(f"{key}:0", state="failed", error=why)
            self.ledger.outbound(room=room, channel=str(ch.id), kind="file", chars=len(caption), file=name, error=str(why)[:300])
            if fits is not None:                  # its notice names the file: the file's own comparison, under the notice's key
                self.checks[(room, f"{key}-notice")] = fits
            await self._notice(room, f"{words.NOT_DONE} {words.NOT_SENT.format(name=name, why=why)}", f"{key}-notice")
            raise ValueError(f"{name} did not go out: {why}; the room was told")
        self.ledger.delivery_set(f"{key}:0", state="sent", message_id=str(m.id), sent=time.time(), attempts=1)
        self.ledger.outbound(room=room, channel=str(ch.id), kind="file", message_id=str(m.id), chars=len(caption),
                             file=name, inbound=inbound)
        self._file(room, str(m.id), "yerk", caption, [(name, file_type(name, None), path.stat().st_size)])
        return [str(m.id)]


async def setup_room(token: str, guild_id: int, name: str, webhook_name: str, channel_id: int | None = None) -> dict[str, Any]:
    """Find the text channel (by `channel_id` when given, which never creates one; else by `name`,
    created when absent) and its webhook `webhook_name` (created when absent). REST only."""
    client = discord.Client(intents=discord.Intents.none())
    await client.login(token)
    try:
        guild = await client.fetch_guild(guild_id)
        ch: discord.TextChannel | None
        if channel_id:
            got = await client.fetch_channel(channel_id)
            if not isinstance(got, discord.TextChannel) or got.guild.id != guild_id or got.name != name:
                raise ValueError(f"channel {channel_id} is not the text channel {name!r} in guild {guild_id}")
            ch = got
        else:
            ch = next((c for c in await guild.fetch_channels() if c.name == name and isinstance(c, discord.TextChannel)), None)
        created = ch is None
        if ch is None:
            ch = await guild.create_text_channel(name, reason="Yerk AI test room")
        hook = next((w for w in await ch.webhooks() if w.name == webhook_name), None)
        made_hook = hook is None
        if hook is None:
            hook = await ch.create_webhook(name=webhook_name, reason="Yerk AI scripted test sender")
        return {"channel_id": ch.id, "channel_created": created, "webhook_id": hook.id,
                "webhook_created": made_hook, "webhook_url": hook.url}
    finally:
        await client.close()
