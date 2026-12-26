"""yerkd: the daemon.

Rooms come from the private folder's rooms.toml and accounts.toml; daemon settings (the Discord
token file, owner, test senders, port) from its yerkd.toml. One local HTTP server carries Yerk
AI's MCP tools (/mcp) and the Claude Code hooks (/hook). Rooms with a Discord channel run through
the Discord adapter.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import contextvars
import dataclasses
import difflib
import errno
import fcntl
import functools
import hashlib
import json
import logging
import os
import re
import secrets
import signal
import socket
import sqlite3
import stat
import sys
import threading
import time
import tomllib
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Coroutine
from zoneinfo import ZoneInfo

from . import (beat, cgroups, context, curate, deletes, deploy, docs, doctor, due, emails, evidence, gates, github, hooks, inbox, jobs, location, logins, mailcodes,
               handoff, hidden, mcp_server, memory, mentions, motion, move, needs, nolink, paycards, pictures, pipeline, render, science, shape, signin, status, taste, texts, transcribe, transcripts, usage, voice_note,
               walls, watch, workers)
from .walls import SANDBOX, WALL, around, site_packages  # noqa: F401  (moved: walls.py)
from .accounts import Account, Cooldowns, from_dir, load_accounts, pick
from .card import short
from .channels import page
from .channels.page import Page
from .config import (EFFORTS, REPO, SHELLS, STARTS, RoomTable, account_and_model, account_named, added, assistants, audience, budgets, change_override, clamped_window, discord_id, fast_on,
                     flag, joined, load_toml, models, override, owner_alone, people, pinned, private_dir, read_secret, room_id, room_settings, room_tools,
                     rooms, state_dir, table, trusted, uncapped, write_private, writes_own)
from .engine import FAST_MODELS, RoomProcess, RoomSpec, SessionTable, Side, answers, fast_probe, made_for
from .ledger import ASIDE, SIDE_CHANNEL, Ledger, problem_key
from .lifted.classify import FailureTable
from .lifted.clock import clock_line
from .lifted.loopguard import LoopGuard
from .lifted.systemd_notify import notify
from .meters import Meters
from .room import HARNESS, MIDTURN, CardText, Channel, Fits, Inbound, OtherAudience, Room, turn_role
from .texting import check as tcheck, hands as thands, holds as tholds, intake as tintake, link as tlink, people as tpeople, \
    sender as tsender, writer as twriter
from .texting import discord as tdiscord
from . import abilities, addons, setup, words   # STYLE.md: what a room reads

log = logging.getLogger("yerk.daemon")
YERK_TOOLS = ["mcp__yerk__send", "mcp__yerk__hold", "mcp__yerk__recall", "mcp__yerk__read_memory",
              "mcp__yerk__remember", "mcp__yerk__worker", "mcp__yerk__schedule", "mcp__yerk__settings", "mcp__yerk__transcribe",
              "mcp__yerk__voice_note", "mcp__yerk__seen", "mcp__yerk__render", "mcp__yerk__watch", "mcp__yerk__need", texts.TOOL, deletes.TOOL, emails.TOOL,
              "mcp__yerk__github_state", "mcp__yerk__page", "mcp__yerk__texts", "mcp__yerk__transcripts",
              "mcp__yerk__attachments", "mcp__yerk__zoom", "mcp__yerk__texting", "mcp__yerk__show", "mcp__yerk__people", "mcp__yerk__unsend",
              "mcp__yerk__saved", "mcp__yerk__logins", "mcp__yerk__setup", "mcp__yerk__new_room", "mcp__yerk__usage", "mcp__yerk__codes",
              "mcp__yerk__ask", "mcp__yerk__form_file", "mcp__yerk__config", "mcp__yerk__turn_down", "mcp__yerk__picture"]
SETUP_TOOL = "mcp__yerk__setup"      # the owner's rooms' alone: spec_for leaves it off every other room's allow
OWNER_TOOLS = (SETUP_TOOL, "mcp__yerk__new_room", "mcp__yerk__usage", "mcp__yerk__ask", "mcp__yerk__config",
               "mcp__yerk__turn_down")     # each the owner's rooms' alone, as setup is
NEED_TOOL = "mcp__yerk__need"         # off a room whose rooms.toml says needs = false (files_needs): not allowed, denied, refused
PICTURE_TOOL = "mcp__yerk__picture"   # off a room whose pictures switch is off (makes_pictures): not allowed, refused at the call
USAGE_DAYS = 31        # the most days back one `usage` call sums, a month's
FORM_MOST = 20 << 20   # bytes of a file form_file puts in a room's browser folder, as the web plug-in's upload takes
WHO_MOST = 300         # characters: the new_room tool's sentence on who the person is, written into the new room's persona
MAKES_A_DAY = 5        # rooms an owner room makes on the owner's standing word in a day (makes); past it, their words of the turn
CONFIG_KINDS = ("test-sender-add", "test-sender-remove", "test-sender-make", "key-put", "restart")     # the config tool's named changes
SENDER_MOST, KEY_MOST = 1024, 64 * 1024     # bytes: a file of a test sender's address, a key the config tool puts in the secrets folder
WEBHOOK = re.compile(r"https://(?:(?:canary|ptb)\.)?discord(?:app)?\.com/api(?:/v\d{1,2})?/webhooks/(\d{1,20})/[A-Za-z0-9_-]{1,200}")   # its id, then token
CONFIG_CAP = 5.0          # s: yerkd's stop waits so long for a config call in flight to end with its row (configs_end)
CUT: contextvars.ContextVar[tuple[bool | str, str, str]] = contextvars.ContextVar("config_cut")   # a config call's row, were it cut here
UNSEND_MOST = 20       # the messages one `unsend` call takes back, each read and then deleted or edited on its own
ASK_LOOK_WAIT = hooks.GATE_WAIT - 3.0   # s: the gate's look at the channel an ask names (ask_refusal); past it the note is refused, never held.
# It ends inside the gate curl's own wait, 3 s left for pre_tool and the answer: past that wait Claude Code refuses the call itself (GATE_DOWN)
# while the daemon goes on, and a look done then would still hold the call and post its card
SAVED_PARTS = {"card": paycards.PARTS, "login": logins.PARTS}   # what the `saved` tool's tap and /saved show of each kind, in order
PAST_HITS = 6          # a question about the past: the recall tool's own first six hits, cut to the prompt hook's part
PACK_HITS = 6          # the text writer's pack: those six, whatever the recall tool's own default is
CHECKS = ("lists", "read", "mcp", "also", "guard", "people", "wall")    # why a start refuses a room, in the order it asks (room_checks)
NO_KEY_LINE = words.needs("meaning search", "an OpenAI key", "embeddings", "recall matches words only")


def fill(fd: int, data: bytes) -> None:
    """All of `data` written into the open file `fd` and synced (the config tool's key and address); `fd` stays open."""
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]
    os.fsync(fd)


class WebhookNo(Exception):
    """Discord's answer to a make outside the 200s (Yerkd.webhook_make): its status alone, never its text."""

    def __init__(self, status: int) -> None:
        super().__init__(status)
        self.status = status


def unmade(fd: int | None, path: Path | None, folder: Path | None) -> bool:
    """A refused config call's own file taken back: `path` removed while it is still the file this call opened as `fd` (closed
    here), then `folder`, when this call made it, if empty. Nothing of another's is removed. False when the call's own file
    is there still (its removal failed): the call then leaves it, and says so (taken_back)."""
    gone = True
    if fd is not None:
        try:
            if path is not None and os.path.samestat(os.fstat(fd), os.lstat(path)):
                path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            gone = False
        with contextlib.suppress(OSError):
            os.close(fd)
    if folder is not None:
        with contextlib.suppress(OSError):
            folder.rmdir()
    return gone


def taken_back(gone: bool, line: str, what: str) -> tuple[bool | str, str]:
    """A refusal's decision and line once its own file was taken back (unmade): refused, or "left" with that file named when
    its removal failed (`what`: where it stays, no path)."""
    return (False, line) if gone else ("left", line + "\n" + words.CONFIG_STAYS.format(what=what))


async def written(fn: Callable[..., Any], *args: Any) -> Any:
    """`fn(*args)` on a thread, as asyncio.to_thread, for a write of Yerk's own files: awaited to its end even when the config
    call is cancelled meanwhile (yerkd's own stop past its cap), so the call goes on with what it wrote and ends with its row
    under the lock it holds; a write is never cut off from its row. Every step after one is on the event loop's own thread.
    The thread's future is no task, so even the loop's own end, which cancels every task, waits for it."""
    job = asyncio.get_running_loop().run_in_executor(None, functools.partial(contextvars.copy_context().run, fn, *args))
    while True:
        try:
            return await asyncio.shield(job)
        except asyncio.CancelledError:
            if job.cancelled():
                raise


async def to_end(step: Coroutine[Any, Any, Any]) -> Any:
    """`step` on a task of its own, awaited to its end even when its call is cancelled meanwhile (its turn stopped, its client gone),
    as `written` is, so the lock the call holds is held until then. Only the loop's own end cancels it. The scope is for a step of
    seconds: the MCP server cancels a call again at every turn of the loop, but never into a shielded scope."""
    from anyio import CancelScope                        # the MCP server's own library
    task = asyncio.get_running_loop().create_task(step)
    with CancelScope(shield=True):
        while True:
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                if task.cancelled():
                    raise


def refusal(why: str) -> bool | str:
    """senders_write's why not, as a config call's decision: "left" when its put back failed (yerkd.toml holds the call's text
    and its backup stays) or its backup could not be taken out again, each said; else refused (nothing of the call anywhere)."""
    return "left" if why == words.CONFIG_NOT_PUT_BACK or why.endswith(words.CONFIG_STAYS.format(what=words.CONFIG_COPY)) else False


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@dataclasses.dataclass
class Held:
    """A room `yerk room erase` holds (Yerkd.room_erase): the block it is served by again, the word that says which hold this is,
    whether this yerkd ran it before, and its Room while a process of it has not ended."""
    conf: dict[str, Any]
    token: str
    ran: bool
    room: Room | None = None


class Yerkd:
    def __init__(self, private: Path, state: Path, *, port: int = 0, idle_minutes: float = 30.0,
                 only_account: Account | None = None, log_dir: Path | None = None):
        self.private, self.state = private, state
        self.conf = load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {}
        words.configure(self.conf.get("presentation"))          # what every card and notice shows (STYLE.md)
        self.port = port or int(self.conf.get("http", {}).get("port", 0)) or free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.budgets, self.room_confs, self.models = addons.with_lines(budgets(self.conf), state), RoomTable(rooms(private)), models(self.conf)
        # what a start keeps of each room, filled by room_take in place: the jobs, the workers and the day's log read these same
        # tables, and a room made while yerkd runs joins them (serve_new). read_dirs: from the work folder, as Claude Code lands
        # one; scoped: a room's own `also`; listed: rooms.toml's people, tool_people's join them; room_gates: the approval rules
        # it does without (gates_off, an owner room's alone; a room with people keeps every rule, gates.room_external);
        # people_paths: a room with people's own files, which an owner room writes on the owner's word and no other room at
        # all (gates.people_hit)
        self.read_dirs: dict[str, list[Path]] = RoomTable()
        self.scoped: dict[str, memory.Settings] = RoomTable()
        self.listed: dict[str, frozenset[int]] = RoomTable()
        self.room_gates: dict[str, gates.Settings] = RoomTable()
        self.people_paths: dict[str, list[str]] = RoomTable()
        self.checked(self.room_confs, None, *CHECKS[:3])
        self.accounts =[only_account] if only_account else load_accounts(private / "accounts.toml")
        self.ledger, self.failures = Ledger(state / "ledger.sqlite"), FailureTable.load(table("failures.toml"))
        self.cooldowns = Cooldowns(state / "cooldowns.json")
        self.meters = Meters(state / "meters.json")
        style = self.conf.get("style", {})
        if not isinstance(style, dict) or not isinstance(style.get("dialect", []), list) or not all(isinstance(w, str) for w in style.get("dialect", [])):
            raise SystemExit('yerkd.toml: [style] dialect must be a list of words, like dialect = ["bruv", "innit"]')
        words.dialect(style.get("dialect", []))     # the owner's own filler words join the neutral lists; the package ships none
        self.memory = self.memory_of(self.room_confs)
        self.location = location.settings(self.conf.get("location"), private)     # None: no room gets a place part
        me = str(self.conf.get("import", {}).get("me") or "")       # the name the owner's own words go by (decision 22: never in code)
        self.owner_names = (me,) if me and me != "me" else ()
        self.checked(self.room_confs, self.memory, *CHECKS[3:6])
        for n, c in self.room_confs.items():
            self.room_take(n, c, "who")            # before the jobs are built, whose stamps read who each room answers
        self.checked(self.room_confs, self.memory, CHECKS[6])   # a trusted room's wall that cannot be built stops the start here
        self.daily = memory.DailyLog(self.memory.daily, self.memory.tz,     # its map, each room's id and class: room_take's
                                     heard=lambda n: memory.filed_under(n, self.room_confs.get(n)))   # the conf in place: the people tool's
        # crash repair before anything reads a day log, assembled log or bound transcript (doctor.py): a hard power-off
        # zeroes the line a file was writing; a room the crash left with a message waiting is left for the daily run
        log.info("%s", doctor.start(private, state, self.memory, {str(r["room"]) for r in self.ledger.inbound_open()}))
        for r in self.ledger.asides_lost():         # the last yerkd's: each said once here, never asked again and never a turn
            log.info(words.SIDE_LOST, r["room"], r["message_id"])
            self.ledger.inbound_set(str(r["message_id"]), note="lost: yerkd stopped while it was out")
        # the install's secrets for /hook, /control and /mcp (R3): under the state folder for every layer, so
        # no room's Read(/<layer>/**) rule or --add-dir reaches them (cold read F4); yerkd.json names the paths
        sdir = state / "secrets"
        self.secret_file, self.worker_secret_file = sdir / "yerk-http.secret", sdir / "yerk-worker.secret"
        self.secret = read_secret(self.secret_file, create=True)
        self.worker_secret = read_secret(self.worker_secret_file, create=True)
        self.sessions = SessionTable(state / "sessions.json")
        self.names = mentions.Index(self.memory.mentions)      # yerk-index writes it; reloaded when it changes
        self.owed = due.Index(self.memory.due)                 # and the list of what is due, the same way
        self.idle_seconds, self.log_dir = idle_minutes * 60, log_dir
        self.rooms: dict[str, Room] = RoomTable()
        self.channels: dict[str, Any] = RoomTable()       # room -> its channel adapter
        self.page = Page(state, self.ledger, capture=self.daily.capture)   # rooms with page = true: a live page each (channels/page.py)
        self.http: Any = None
        self.sends = 0
        self.pastes: dict[str, tuple[tuple[str, memory.Heard | None], dict[str, tuple[str, str]]]] = {}   # room -> ((today, who it answers), its blocks)
        self.paste_lock = threading.Lock()
        self.rooms_lock = asyncio.Lock()     # rooms.toml's writers here, new_room and setup: each reads what the last one wrote
        self.erasing: dict[str, Held] = {}   # a room `yerk room erase` holds, out of every table until it is served again (room_erase)
        # a worker's unit never sees the install's secret, any room's folder (each room's token, settings and override)
        # or the private layer's secrets/ (every provider key: money is the daemon's to spend, through its tools, their
        # gates and the ledger). The first two exist before the first unit, since a hidden path that is missing fails its
        # start; secrets/ may be missing (Systemd.sandbox: a "-", or the worker's own token bound back when it is there)
        (state / "rooms").mkdir(parents=True, exist_ok=True)
        (sdir / "pages").mkdir(mode=0o700, parents=True, exist_ok=True)     # each live page's key (channels/page.py), a worker's never
        self.hidden = (self.secret_file, state / "rooms", private / "secrets", sdir / "pages")
        self.workers = workers.Workers(self.ledger, workers.settings(state, dict(self.conf.get("workers", {})),
                                                                     self.budgets, dict(self.conf.get("needs", {}))),
                                       self.accounts, self.cooldowns, self.rooms, self.channels, self.room_confs,
                                       state=state, hidden=self.hidden, models=self.models, reach=self.worker_reach,
                                       hold=lambda: self.pipeline.hold(),     # its folder seen by a need's workers: hold.py
                                       private=private,                       # a worker's start waits while the PC is held
                                       window=lambda room: self.window(room) if room in self.room_confs else 0)   # a worker's, unless [workers] says
        self.jobs = jobs.Jobs(private, state, self.ledger, dict(self.conf.get("jobs", {})), self.rooms, self.channels,
                              self.room_confs, self.conf, self.workers, people=self.people)   # a room with people: its walls
        self.workers.say = lambda line: self.jobs.alert(None, line, 0)  # a refused worker hold, to the machine room once
        self.workers.week = lambda a, now: self.jobs.week(a, now)  # a worker moved off its full account: the week a job's line reads
        self.workers.problem = self.worker_problem               # a problem a worker filed: one post there, a repeat counted on it
        self.workers.hooks.insert(0, self.worker_limit)          # any worker's limit death rests its account: FIRST, before a job's
                                                                 # own hook (Jobs.worker_done) ends the telling of a job's worker
        self.workers.hooks.append(self.pictures_done)            # a pictures backfill batch: its line, then the next batch
        self.workers.hooks.append(self.need_built)               # a need's builder, cold read or fix: its state and its line
        self.pipeline = pipeline.Pipeline(self)                  # a need from filed to live with no person (pipeline.py)
        self.workers.most = self.pipeline.most                   # a need's workers' own line on an account ([needs] at_once)
        self.workers.launches.append(self.pipeline.launched)     # a need's worker launches on no account that rests, every road to it
        self.gates = gates.settings(self.conf.get("gates"))      # the rule-based gates (DESIGN 8)
        for n, c in self.room_confs.items():
            self.room_take(n, c, "rules")
        if "off" in dict(self.conf.get("gates") or {}):
            log.warning("yerkd.toml %s", words.GATES_OFF_OLD)
        self.workers.people_paths = self.people_paths
        self.workers.key_file = self.key_file                    # a start by the tool or the command line alike (Workers.start)
        self.keep = deletes.kept(dict(self.conf.get("deletes") or {}))       # what no delete takes; a wrong list stops the start
        self.workers.gate = {"trash": list(self.gates.trash), "private": str(self.private),   # workers pass them too: the whole
                             "external": self.gates.external}                                 # list, cut per room (Workers.room_gate)
        self.rebuild_running = gates.rebuild_running
        self.rewrites: dict[str, tuple[str, str, str]] = {}      # tool_use id -> (room, the trash command, its paths' names)
        self.worded: set[str] = set()                            # inbound ids whose approval word was used
        self.released: set[tuple[str, str]] = set()              # (room, call) a gate released for a tool the daemon runs (text, email, delete): once
        self.uses: set[str] = set()                              # tool_use ids of released calls not back yet (_hook writes each one's end)
        self.later: set[asyncio.Task[Any]] = set()               # a gate's notice, posted beside the hook's answer
        self.configs: set[asyncio.Task[Any]] = set()             # config calls in flight, each on its own task (config_run)
        self.made: set[str] = set()                              # rooms new_room made since the start that wait for a restart to serve them
        self.transcribing: dict[str, tuple[str, int, str]] = {}  # a room's transcripts run now: its profile's name, its videos, who started it
        self.handing: set[str] = set()                            # a room whose ask the box's hand command has now (handoff)
        self.hands, self.since = handoff.Units(), time.time()     # the hands' units; this start (an ask row older is rehand's)
        self.stopping = threading.Event()        # set at a stop: a transcripts run pulls and hears no more (transcripts.run)
        self.groups = cgroups.Groups(dict(self.conf.get("rooms") or {}))   # a memory group for each room, apart from this process's own
        self.timing: list[tuple[str, dict[str, Any]]] = []       # hook and tool timings, written in batches
        self.timing_lock = threading.Lock()
        self.flushing, self.flush_lock = False, threading.Lock()   # the second: held while a batch is written, so a hold can wait for it
        self.beat = beat.Beat(self.ledger, beat.folder(state, self.memory.root), pids=self.room_pids)
        self.started, self.commit = time.time(), deploy.head(REPO)   # what runs, for yerk deploy's proof
        self.link: Any = None                                         # the channel adapter: is it connected
        self.holds: tholds.Holds | None = None                         # texting's cards and the owner's word on them
        self.texting_link: tuple[tlink.Link, tintake.Intake] | None = None   # the running link and intake, told of a person added
        self.texting_to = ""                                           # the one room texting may show anything in (texting_room)
        self.discord_to = ""                                           # Discord's DRY cards' one room, [texting] report (discord_start)
        self.discord_reader: tdiscord.Reader | None = None             # dm.mjs, run on the owner's word alone
        self.discord_list = Path()                                     # the Discord list's file (texting/discord.py), never the reply list
        self.discord_asked: dict[str, tuple[str, str, str, str]] = {}  # an open naming card's id: (key, first, id, name), its row in the ledger's naming_cards
        self.folders_said: set[str] = set()                            # a person's room whose browser.env is a folder, said once

    # a room's start: the one road of every room at yerkd's start (__init__, run_discord) and of one made while it runs (serve_new)
    def memory_of(self, confs: dict[str, dict[str, Any]], keep: bool = True) -> memory.Settings:
        """The memory's settings with the rooms `confs` in them (memory.settings); `keep` False: a look that writes nothing."""
        return memory.settings(self.private, self.state, dict(self.conf.get("memory", {})), confs, keep)

    def reads(self, name: str, conf: dict[str, Any]) -> list[Path]:
        """The folders a room's `read` opens to it, from its work folder, as Claude Code lands one."""
        return [(self.state / "rooms" / name / "work" / Path(x).expanduser()).resolve() for x in conf.get("read", [])]

    def bots(self, confs: dict[str, dict[str, Any]]) -> frozenset[int]:
        """The other assistants' ids an adapter is given ([watch] assistants); one that is the owner or a person a room of `confs`
        answers stops the start (config.assistants)."""
        owner = discord_id(dict(self.conf.get("discord") or {}).get("owner"))
        return assistants(self.conf, frozenset({owner, *(i for n, c in confs.items() for i in people(n, c))}))

    def checked(self, confs: dict[str, dict[str, Any]], mem: memory.Settings | None, *parts: str) -> None:
        """Each of `parts` (CHECKS) asked of every room of `confs` before the next one is, so a file with two faults in it is
        refused with the same line by a start and by serve_new; `mem`, the memory's settings with those rooms in them."""
        for part in parts:
            for n, c in confs.items():
                self.room_checks(n, c, confs, part, mem)

    def room_checks(self, name: str, conf: dict[str, Any], confs: dict[str, dict[str, Any]], part: str = "",
                    mem: memory.Settings | None = None) -> None:
        """Why a start refuses room `name`, each a SystemExit of one line that names it: its block `conf` judged in the whole set
        `confs`, its own there too, since the people guard and a trusted room's wall read every room of it, and the folders each
        one reads are built from it, never off read_dirs. Nothing is written. `part`: that one of CHECKS alone, of this room alone,
        as `checked` asks them of each. None: all of them in their order, and with them what the room does to every other one's people
        and wall. `mem`: the memory's settings with `confs` in them, else looked up here."""
        private, state = self.private, self.state
        if part in ("", "lists"):                # one string would be read as one folder per letter
            for key in (k for k in ("read", "also") if not isinstance(conf.get(k, []), list)):
                raise SystemExit(f'room {name}: {key} must be a list of folders, like {key} = ["~/notes"], not {conf[key]!r}')
        if part in ("", "read"):
            for p in self.reads(name, conf):
                if any(q.is_relative_to(p) or p.is_relative_to(q) for q in (private.resolve(), state.resolve())):   # F4
                    raise SystemExit(f"room {name}: read {p} reaches Yerk's own folders; name one outside {private} and {state}")
        if part in ("", "mcp"):                  # never the values: an env may hold a key
            m = conf.get("mcp", {})
            if not isinstance(m, dict) or not all(isinstance(v, dict) for v in m.values()):
                raise SystemExit(f"room {name}: mcp must be a table of servers, like [rooms.{name}.mcp.web], each one a table")
            for s in (s for s in m if s.lower().startswith("yerk") or "__" in s):
                raise SystemExit(f"room {name}: mcp server {s} could pass for Yerk's own tools; name it without yerk at the start or __")
        if part in CHECKS[:3]:
            return
        mem = mem or self.memory_of(confs, keep=False)
        if part in ("", "also") and "also" in conf:
            mem.only(private, name, conf["also"])
        if part in ("", "guard"):
            context.walls(private, state, mem.scope.roots, confs, name if part else "")
        if part in ("", "people"):
            people(name, conf)
        for n in (n for n in ([name] if part else confs) if part in ("", "wall") and trusted(confs[n])):
            walls.walled(n, confs, private, state, mem.scope.roots, {m: self.reads(m, c) for m, c in confs.items()}, self.accounts,
                         build=confs is self.room_confs,     # whole at the start, as ever; a set looked at while yerkd runs, unlisted
                         scratch=workers.scratch(dict(self.conf.get("workers", {})), state))     # read here: the workers may not be there yet

    def room_set(self) -> None:
        """What a room's entries hold of the whole set of rooms, made again for each of them once the set gained or lost one: the
        memory's settings, every inbox a root of them and whose its files are on record (memory.INBOXES), a room's own `also`
        cut from those, and a room with people's own files, whose layer is no folder of its own once an owner room shares it."""
        self.memory = self.memory_of(self.room_confs)
        for n, c in self.room_confs.items():
            if "also" in c:
                self.scoped[n] = self.memory.only(self.private, n, c["also"])
            if not self.owner(n):
                self.people_paths[n] = self.own_files(n)

    def room_take(self, name: str, conf: dict[str, Any], part: str = "") -> None:
        """Every write a start makes for room `name`, in place, in the tables its jobs, its workers, its day's log, the gates and
        every other room's wall read. A start asks it in two goes (`part`): "who" before the jobs are built, whose stamps read who
        each room answers, and "rules" once the gates are read. None: a room made while yerkd runs, all of it at once, the set
        it joins first (room_set). What it raises, room_checks raised before it."""
        if not part:
            self.room_confs[name] = conf
            self.room_set()
        if part != "rules":
            self.read_dirs[name] = self.reads(name, conf)
            if "also" in conf:
                self.scoped[name] = self.memory.only(self.private, name, conf["also"])
            self.listed[name] = people(name, conf)
            if added(self.state, name):
                self.join_added(name, start=True)
            try:                                 # who it answers on record, its first sighting or a change made while down (D4)
                memory.heard_now(self.state, room_id(name, conf), audience(name, conf), alone=audience(name, {**conf, "people": []}))
            except OSError as e:                 # its record stays as it was; the start goes on
                log.warning("room %s: who it answers could not be put on record: %s", name, e)
        if part != "who":
            self.daily.rooms[name] = (room_id(name, conf), memory.room_class(conf))
            self.room_gates[name] = dataclasses.replace(self.gates, external=gates.room_external(self.gates.external, conf))
            if not self.owner(name):
                self.people_paths[name] = self.own_files(name)

    def room_serve(self, name: str, conf: dict[str, Any], dc: Any) -> None:
        """Room `name` on the Discord adapter `dc`: its own channel, the one it watches, the people and the sites it answers there.
        One with no discord:<channel id> runs nowhere."""
        kind, _, cid = str(conf.get("channel", "")).partition(":")
        wk, _, wid = str(conf.get("watch", "")).partition(":")     # read as the room's own, written to by an owner room's `ask` alone
        if kind == "discord" and cid.isdigit():
            dc.add_room(int(cid), self.add_room(name, dc), int(wid) if wk == "discord" and wid.isdigit() else None, people(name, conf),
                        self.sites_on(name))

    def judged(self, name: str) -> tuple[dict[str, Any], str]:
        """Room `name`'s block as rooms.toml has it now, and why a start would refuse it there, "" for nothing: every check a start
        makes, of every room this daemon runs with the new one among them, in a start's order and words (checked, bots), since a new
        room's layer can be what another room's wall or its people refuse. A room served already is judged by the block it runs on:
        what rooms.toml says of it now waits for a restart, as ever. Nothing is written."""
        try:
            if (conf := rooms(self.private).get(name)) is None:
                return {}, words.NEW_ROOM_NOT_THERE
            confs = {**self.room_confs, name: conf}
            self.checked(confs, self.memory_of(confs, keep=False), *CHECKS)
            self.bots(confs)
            return conf, ""
        except SystemExit as e:
            return {}, words.no_paths(str(e))
        except Exception:                        # a start ends on it too; its own words go to the log (STYLE.md rule 4)
            log.exception("new room %s: its block could not be read", name)
            return {}, words.NEW_ROOM_UNREAD

    async def rewall(self) -> str:
        """Every room with a wall given one that names each room there is now: its process, where one is up, closed, all of them at
        once and each on a thread of its own (a close takes 15 s while a shell still runs in it, and the shared threads answer every
        room's hooks), its session going on at its next message. "" once every process each of them had before is over, by the operating
        system's word: the one closed here, a copy being compacted, whatever another close had begun on (Room.respec, Room.gone). Else why
        a new room cannot be served (NEW_ROOM_NOT_YET): a room in the middle of a reply is never cut or waited for."""
        def anew(r: Room) -> bool | None:
            before: list[RoomProcess] = []
            return None if r.respec("a room was added: its wall names it", before) else r.gone(before)
        walled = [r for n, r in self.rooms.items() if trusted(self.room_confs[n])]
        if not walled:
            return ""
        pool, loop = ThreadPoolExecutor(len(walled), "rewall"), asyncio.get_running_loop()
        try:
            got = await asyncio.gather(*(loop.run_in_executor(pool, anew, r) for r in walled), return_exceptions=True)
        finally:
            pool.shutdown(wait=False)
        for e in (e for e in got if isinstance(e, BaseException)):
            log.error("new room: a room's process could not be closed for its new wall", exc_info=e)
        return "" if all(x is True for x in got) else "reply" if None in got else "close"

    async def serve_new(self, name: str) -> tuple[str, str]:
        """Room `name`, just written into rooms.toml, served while yerkd runs by the very steps a start takes for it, or not served:
        what came of it and its line. "refused": a start would refuse it too, in its words; nothing was written. "restart": every
        table is as it was, and only a restart serves it now, the line saying why ("" with no channel up to serve it on).
        "served": its walls, its settings and its tools are what a restart would give it, every other room's wall names it and no
        process from before that wall is left (rewall), all before its channel answers; no reply was cut. What its person typed there
        since the channel was made is read then, as a start reads it (DiscordChannel.catch_up); a read that fails leaves the room
        served. Under rooms_lock, which the caller holds, for a room this daemon does not run."""
        dc, why = self.link, words.NEW_ROOM_NOT_YET
        if getattr(dc, "add_room", None) is None:
            return "restart", ""
        if self.stopping.is_set():
            return "restart", why["stopping"]
        if name in self.room_confs or name in self.rooms:
            return "restart", why["there"]
        if setup.waits(self.state).get("changes"):     # that restart takes this room's block back too if yerkd will not start on it
            return "restart", why["waits"]
        conf, no = await asyncio.to_thread(self.judged, name)
        if no:
            return "refused", no
        at = [r.partition(":")[2] for r in (str(conf.get("channel", "")), str(conf.get("watch", ""))) if r.startswith("discord:")]
        if not str(conf.get("channel", "")).startswith("discord:") or not all(c.isdigit() and int(c) not in dc.rooms for c in at):
            return "restart", why["channel"]
        if any(r.busy for n, r in self.rooms.items() if trusted(self.room_confs[n])):
            return "restart", why["reply"]             # looked at first: no other room's process is closed for nothing
        folded = ""
        try:
            self.room_take(name, conf)                 # from here every process that starts has it in its wall
            no = await self.rewall()
            if not no:                                 # what a start does ahead of its first process: an older room of its name may
                await asyncio.to_thread(walls.tmp_emptied, self.state, name)     # have left a temp folder (main) or a person's
                if not self.owner(name) and logins.apart(name):                  # login, and its browser reads a file (browsers)
                    folded = await self.browsers([name])
                    await asyncio.to_thread(self.relogin, name)
            if no or self.stopping.is_set():
                self.room_drop(name)
                return "restart", why[no or "stopping"]
            # no await from here on: no message reaches it half served. The adapter's maps are made new first, so a loop over one
            # that waits half way (a reconnect's catch-up) ends on the map it began with
            dc.rooms, dc.names, dc.people, dc.sites = dict(dc.rooms), dict(dc.names), dict(dc.people), dict(dc.sites)
            self.room_serve(name, conf, dc)
            dc.assistants = self.bots(self.room_confs)
        except (SystemExit, Exception) as e:
            log.exception("new room %s: not served, so a restart serves it", name)
            self.room_drop(name)
            return "restart", words.no_paths(str(e)) if isinstance(e, SystemExit) else why["fault"]
        except BaseException:                          # the daemon's loop ends: the next start serves it
            self.room_drop(name)
            raise
        with contextlib.suppress(OSError, ValueError):     # yerkd.json's rooms, for `yerk status`; its start stays the start's
            write_private(f := self.state / "yerkd.json", json.dumps({**json.loads(f.read_text()), "rooms": sorted(self.rooms)}))
        log.info("new room %s: served with no restart", name)
        try:                                           # no await ahead of it: one typed since would be the place it reads from
            await dc.catch_up(dc.names[name], self.rooms[name])
        except Exception as e:
            log.warning("new room %s: what was typed there before it was served could not be read: %s", name, e)
        if folded:                                     # its browser's file is a folder, said as a start says it
            with contextlib.suppress(Exception):
                await self.jobs.alert(None, folded, 0)
        return "served", words.NEW_ROOM_SERVED

    async def room_erase(self, name: str, step: str, token: str = "") -> dict[str, Any]:
        """`yerk room erase ROOM --go ROOM` around its own work (erase.py), under rooms_lock. "hold" (erase_hold): the room out of
        every table with nothing of it running, while its person's files go. "serve" (erase_serve): a Room made for it again once they
        went, by the hold `token` names and no other."""
        if step not in ("hold", "serve"):
            return {"ok": False, "line": ""}
        async with self.rooms_lock:
            return await (self.erase_hold(name) if step == "hold" else self.erase_serve(name, token))

    async def erase_hold(self, name: str) -> dict[str, Any]:
        """A room that may be erased (erase.refusal), with no turn running or waiting, no transcripts being read and no worker running
        for it, held: it leaves every table on the loop (room_drop: no message reaches it and no process of it starts) with no await
        after the last look at whether it is turning, and what the daemon keeps of it in memory goes with it (forget). Its process
        ends on a thread, so no other room waits for that, and the answer comes once it is over: the hold's token and its time. Its
        block as rooms.toml has it now is judged first as a start judges it, so no room is held that could not be served again. One
        held already is held anew, under a token of its own: a run that died half way, or whose serve failed, is run again. One this
        yerkd does not run (made since, or a serve that failed) is held the same."""
        from . import erase
        if (no := await asyncio.to_thread(erase.refusal, self.private, name)):
            return {"ok": False, "line": no}
        if self.stopping.is_set() or getattr(self.link, "add_room", None) is None:
            return {"ok": False, "line": words.ERASE_NO_CHANNEL.format(room=name)}

        def moving() -> str:
            """What of the room still goes, "" for nothing. A message whose files are still being saved is in the ledger alone."""
            if (r := self.rooms.get(name)) is not None:
                with r.lock:
                    if r.busy or r.inflight or r.pending or r.queue:
                        return words.ERASE_BUSY
            if self.ledger.inbound_open(name):
                return words.ERASE_BUSY
            if name in self.transcribing:              # a run of the `transcripts` tool writes into its folder until it ends
                return words.ERASE_READING
            return words.ERASE_WORKER if name in self.workers.starting or any(str(w["room"]) == name for w in self.ledger.workers(running=True)) else ""
        if (why := moving()):
            return {"ok": False, "line": why.format(room=name)}
        conf, no = await asyncio.to_thread(self.judged, name)
        if no:
            return {"ok": False, "line": words.ERASE_UNFIT.format(room=name, why=no)}
        if (why := moving()):                          # one came while its block was judged: nothing was dropped
            return {"ok": False, "line": why.format(room=name)}
        was = self.erasing.get(name)                   # no await from the look to here: no turn began between them
        self.forget(name)
        room = self.room_drop(name, False) or (was.room if was else None)
        held = self.erasing[name] = Held(conf, secrets.token_hex(8), room is not None or bool(was and was.ran), room)
        if room is not None:
            if not await asyncio.to_thread(self.ended, room):
                return {"ok": False, "line": words.ERASE_ENDING.format(room=name)}
            held.room = None
        await asyncio.to_thread(self.untimed, name)
        log.info("erase: room %s held, out of every table until it is served again", name)
        return {"ok": True, "line": "", "token": held.token, "at": time.time()}

    async def erase_serve(self, name: str, token: str) -> dict[str, Any]:
        """The held room served again, by a start's own steps (room_take, room_serve), or by serve_new's where this yerkd had not run
        it: `served`, whether the room is in the daemon's table as this answers, never that nothing was held. `anew`: the hold `token`
        names is not here (yerkd started again since, or another run holds it), so nothing says when the Room there was made. A serve
        that fails keeps the hold, and the next run tries it again. No other room's wall is made again (rewall): a wall from before
        the hold names this room, and so does one a process was given meanwhile (walled reads the rooms held)."""
        if (held := self.erasing.get(name)) is None or held.token != token or name in self.rooms:
            return {"ok": False, "anew": True, "served": name in self.rooms, "line": ""}
        try:
            self.forget(name)                          # what came in for it meanwhile, a late hook's row among it
            await asyncio.to_thread(self.reread)
            if (dc := self.link) is None or not held.ran:
                what, why = await self.serve_new(name)
                if what != "served":
                    raise RuntimeError(why or "no channel up to serve it on")
            else:
                self.room_take(name, held.conf)
                await asyncio.to_thread(walls.tmp_emptied, self.state, name)
                if not self.owner(name) and logins.apart(name):            # its logins went: its browser reads a file made again
                    await self.browsers([name])
                    await asyncio.to_thread(self.relogin, name)
                dc.rooms, dc.names, dc.people, dc.sites = dict(dc.rooms), dict(dc.names), dict(dc.people), dict(dc.sites)
                self.room_serve(name, held.conf, dc)
                dc.assistants = self.bots(self.room_confs)
            if name not in self.rooms:
                raise RuntimeError("it is in no table of this yerkd")
        except (SystemExit, Exception):
            log.exception("erase: room %s could not be served again: held until the next run, or a restart, serves it", name)
            self.room_drop(name, False)
            return {"ok": False, "served": False, "line": words.ERASE_SERVE}
        del self.erasing[name]
        log.info("erase: room %s served again as a new room", name)
        return {"ok": True, "served": name in self.rooms, "line": ""}

    def ended(self, room: Room) -> bool:
        """Every process a dropped room made, its copies too, over, and what its shell left running with them (cgroups.Groups.end),
        waited for on the calling thread, never the loop's: False for one that has not ended a minute on."""
        room.shutdown()
        with room.lock:
            up = list(room.procs)
        return room.gone(up) and self.groups.end(room.name)

    def untimed(self, name: str) -> None:
        """No timing row of room `name` waits to be written, and a batch that was on its way is in the ledger (flush_times)."""
        with self.flush_lock, self.timing_lock:
            self.timing = [(t, r) for t, r in self.timing if r.get("room") != name]

    def reread(self) -> None:
        """What the daemon keeps of the shared day logs and of the lists made from them (memory, mentions, due), read again off the
        files as they are now."""
        memory.forget_days()
        with contextlib.suppress(OSError, ValueError, KeyError):   # a list that does not read is read again at the next message
            self.names.load()
        self.owed.load()

    def forget(self, name: str) -> None:
        """What the daemon keeps in memory of what was said in room `name`, out of every table keyed by the room or holding it, on the
        loop: the daemon's own, then those of its workers, its jobs, its adapter and its pages. What room_take and room_serve wrote
        is room_drop's."""
        for kept in (self.pastes, self.transcribing, self.workers.waiting, self.workers.asked, self.workers.starting, self.jobs.added, self.jobs.added_for):
            kept.pop(name, None)
        for said in (self.handing, self.folders_said):
            said.discard(name)
        with self.timing_lock:
            self.timing = [(t, r) for t, r in self.timing if r.get("room") != name]
        for i in [i for i, v in self.rewrites.items() if v[0] == name]:
            del self.rewrites[i]
        self.released -= {x for x in self.released if x[0] == name}
        w = self.workers
        for i in {*(i for i, r in w.unread.items() if r.get("room") == name), *(i for i, v in w.tokens.items() if v[1] == name)}:
            for of in (w.unread, w.tokens, w.heard_by, w.seen):
                of.pop(i, None)
        if (out := getattr(self.link, "forget", None)) is not None:
            out(name, frozenset().union(*(ids for n, ids in self.listed.items() if n != name)))
        self.page.forget(name)

    def room_drop(self, name: str, ends: bool = True) -> Room | None:
        """room_take and room_serve of room `name` undone, whatever they reached (serve_new, room_erase): no message reaches it, none
        of its processes starts after, and every table is as it was before it. Its process ends here (serve_new's room has none yet);
        with `ends` False that is the caller's, on a thread, for the Room given back, and what was typed on its page and not sent is
        dropped. Who it answers stays on record, where the start that serves it finds the same."""
        if (drop := getattr(self.channels.get(name), "drop_room", None)) is not None:
            drop(name)
        if (room := self.rooms.get(name)) is not None:
            (room.shutdown if ends else room.closes)()
        self.page.drop_room(name, ends)
        for kept in (self.rooms, self.channels, self.room_confs, self.read_dirs, self.scoped, self.listed, self.room_gates, self.people_paths,
                     self.daily.rooms):
            kept.pop(name, None)
        memory.INBOXES.pop((self.state / "rooms" / name / "work" / "inbox").resolve(), None)
        self.room_set()
        return room

    def worker_reach(self) -> list[tuple[Path, str]]:
        """What a worker's unit gets back of a hidden home ([workers] home), read at each start: Yerk's own checkout and each
        plug-in's repository (needs.plugins), the toolchains and the trash a delete becomes (workers.reach), the PR gate."""
        repos = [REPO, *(Path(p["repo"]) for p in needs.plugins(self.room_confs, REPO).values())]
        return workers.reach(repos, str(dict(self.conf.get("needs", {})).get("pr_check") or ""), list(self.gates.trash))

    # a room's Claude Code process, rebuilt at every process start
    def spec_for(self, name: str) -> RoomSpec:
        """A room's Claude Code process. A room whose privacy is not owner (a room with people, its shell trusted or no shell at
        all) is handed a temp folder of its own, <state>/rooms/<name>/tmp, made before its wall and its settings (walls.room_tmp;
        beside work/, which its shell writes), as TMPDIR and CLAUDE_CODE_TMPDIR both, never one alone: its Claude Code keeps its
        temp root and its shell's network bridge sockets there, never in the /tmp every session of the user shares, and its shell's
        sandbox, where it has one, re-opens the folder read only (walls.bridge_seen). A folder past walls.TMP_MAX bytes is said at
        each start, its shell then failing to start; an owner room is handed none."""
        conf = self.room_confs[name]
        rdir = self.state / "rooms" / name
        (work := rdir / "work").mkdir(parents=True, exist_ok=True)
        if self.people(name) and (found := walls.room_browser(work)):   # its browser's folder, profile and KEEP first: the wall's denies land on them
            raise NotADirectoryError(found)     # as the profile's mkdir under a file raised: no process on a browser folder that is none
        mine = not self.owner(name)       # a room with people, its shell trusted or none: a temp folder of its own (walls.room_tmp)
        if mine and not walls.room_tmp(rdir):                       # made before the wall and the settings
            raise NotADirectoryError(words.ROOM_TMP_NOT_FOLDER)     # a file at its name: no process on a temp folder that is none
        tmp = str((rdir / "tmp").resolve()) if mine else ""
        if len(os.fsencode(tmp)) > walls.TMP_MAX:     # its bridge's sockets would not fit: no shell, said at each start, never /tmp
            log.warning("%s", words.ROOM_TMP_LONG.format(room=name, n=len(os.fsencode(tmp)), most=walls.TMP_MAX))
        layer = context.layer_dir(self.private, conf)
        self.rules_news(name)          # first, the look a new session starts with: a rule filed meanwhile is told twice, never lost
        parts = context.session_start(self.private, conf, self.budgets, self.memory.root / memory.RULES, name)   # no pack: first_pack
        self.cut_said(name, parts)
        ctx = write_private(rdir / "context.md", context.appended_file(parts))      # the owner's lines: 0600, as every private file
        hooks.record(self.state, name, "session_start", "", {p.name: p.size for p in parts}, "", file=str(ctx))
        token = secrets.token_hex(16)                      # this process's credential, bound with its session
        header = write_private(rdir / "hook-header", f"{mcp_server.HEADER}: {token}\n")    # curl reads it: never in an argv
        focus = write_private(rdir / "compact-focus", self.focus(name))      # what a compaction Claude Code makes itself is told to keep (PreCompact)
        code = [*self.code_reads(), *self.plugin_reads(), *self.worker_reads(name), *self.docs_reads(name), *self.room_reads(name), *self.layer_reads(name), *self.memory_reads(name)] if self.owner(name) else []   # the checkouts that run, each worker's folder, Yerk's docs, the other rooms' work and own files, its own memory
        ours = [t for t in YERK_TOOLS if (t not in OWNER_TOOLS or self.owner(name)) and (t != NEED_TOOL or self.files_needs(name))
                and (t != PICTURE_TOOL or self.makes_pictures(name))]      # a picture is paid on the owner's keys: a room says yes
        browser = work.resolve() / "browser"
        shut = [] if self.owner(name) else [f"Edit(/{browser / 'profile'}/**)", f"Edit(/{browser / 'KEEP'})"]   # a room not the owner's, shell or none: its file tools get the denies the wall gives the shell on the profile and KEEP, since the sandbox covers shell commands only and the owner-run browser opens that profile by path
        settings: dict[str, Any] = {"permissions": {"allow": [f"Read(/{layer}/**)", *code, *ours, *conf.get("allow", [])],
                                                    "deny": [*self.never_read(), *self.sign_ins(name), *shut, *([] if self.files_needs(name) else [NEED_TOOL])]}, "hooks": hooks.settings_for(f"{self.url}/hook", header, focus)}
        shell = conf.get("sandbox", dict(SANDBOX) if SHELLS & set(conf.get("tools") or []) else None)   # Claude Code's own
        dirs, writes = [layer, *self.read_dirs.get(name, [])], [work.resolve()]      # `read`, as F4 judged it; where Write, Edit and a redirect land
        if trusted(conf):                    # the daemon's wall; its own Write, Edit or shell on its layer too; its outbox read only
            shell, writes = self.wall(name, Path(tmp) if tmp else None), [layer, *writes] if writes_own(conf) else writes
            (outbox := rdir / "outbox").mkdir(parents=True, exist_ok=True)
            dirs.append(outbox.resolve())
        shell = walls.bridge_seen(shell, tmp) if tmp and shell is not None else shell    # its bridge, beside the temp root the block binds back
        settings["permissions"]["allow"] += [f"Edit(/{p}/**)" for p in writes]   # every room's, else Claude Code asks with nobody at the keyboard (need 38)
        settings.update({"sandbox": shell} if shell is not None else {})    # shell sandbox: a shell room's is on unless its table says
        settings.update({"autoCompactWindow": w} if (w := self.window(name)) else {})
        settings["permissions"].update({} if self.owner(name) else {"blockReadsOutsideWorkingDirectories": True})   # file tools, every mode
        now = room_settings(conf, self.state, name, self.models)    # the room's override over rooms.toml
        extra = ["--effort", now["effort"][0]] if now["effort"][0] else []
        if flag(conf.get("thinking_panel")) and self.owner(name):
            extra += ["--thinking-display", "summarized"]      # the panel's text; off: the stream says the model's notes alone (card.py)
        env = {"PATH": science.path_for(self.state, os.environ.get("PATH", ""))} if SHELLS & set(conf.get("tools") or []) else {}
        env.update({"TMPDIR": tmp, "CLAUDE_CODE_TMPDIR": tmp} if tmp else {})     # Claude Code's temp root and bridge: the room's own
        return RoomSpec(room=name, model=now["model"][0], cwd=work, tools=room_tools(name, conf), settings=settings,
                        context_file=ctx, mcp_config=mcp_server.room_config(f"{self.url}/mcp", name, rdir / "mcp.json", token, conf.get("mcp"), self.private,
                                                                       self.told_cost(name)),     # its add-ons told it, at every start
                        extra_args=extra, token=token, add_dirs=dirs, fast=fast_on(self.state, name),   # engine.fast_reaches decides
                        sizes={p.name: p.size for p in parts}, audience=audience(name, conf),   # the conf its Room reads (join_added)
                        env=env)     # its shell's python3 the data-science one (science.py)

    def cut_said(self, name: str, parts: list[context.Part]) -> None:
        """Each part a session start sent with lines of its own dropped to fit its key (whole lines, never a blank, a `[from`
        line or the pack's own oldest items, which it leaves out by construction): one machine-room notice, the part and how many,
        then the key and the room, once a day per part and its file, said by the first room to start (cut-said.json in the state
        folder), so no budget cuts in silence (claim 8); `yerk doctor` names every room, red until the part fits. Never stops
        the start."""
        mark, today = self.state / "cut-said.json", time.strftime("%Y-%m-%d")
        try:
            said = dict(json.loads(mark.read_text()))
        except (OSError, ValueError, TypeError):
            said = {}
        if not (new := [p for p in parts if p.cut and said.get(f"{p.name} {p.source}") != today]):
            return
        write_private(mark, json.dumps({**said, **{f"{p.name} {p.source}": today for p in new}}))
        for p in new:
            self.to_machine(f"{words.WORKING} " + words.PART_CUT.format(n=len(p.cut), s="s" * (len(p.cut) != 1), part=p.name, room=name,
                                                                       cap=p.budget))

    async def worker_problem(self, same: list[dict[str, Any]]) -> str:
        """A problem a worker filed (Workers._problems), told in the machine room as a need's line is: Jobs.alert, the owner's alone
        (`owners`); with no machine room and no ops room the worker's own room, while that answers the owner alone; else the log
        and `yerk doctor` have it. `same`: the ledger's rows of its kind and words this day, itself last. The first of them is one
        post; one after it is no post but the count on that one (Jobs.edit), or a post of its own where that one cannot be
        edited, as a failing job's is (Jobs.failed). A post goes out under its row's own key (ledger.problem_key): asked again,
        the post there is, or the one its room refused tried again. Where the post that shows it is, its room and its ids; ""
        when there is no room to say it in; an error is the room's refusal."""
        new, shown = same[-1], next((str(r["post"]) for r in reversed(same[:-1]) if r["post"]), "")
        key, there = problem_key(new), self.jobs.alert_room(str(new["room"]))
        tried = self.ledger.deliveries_of(there, key)
        if shown and all(r["state"] == "failed" for r in tried):                 # no post of its own under way
            room, _, ids = shown.rpartition(" ")
            line = words.problem(next(r for r in same if r["post"] == shown), jobs.ALERT_MAX)      # the one that post was made for
            again = words.JOB_AGAIN.format(n=len(same), since=self.jobs.hhmm(same[0]["at"], room), last=self.jobs.hhmm(new["at"], room))
            if await self.jobs.edit(0, [{"job": "", "message_ids": ids}], f"{line}\n{again}", "problem edit", room):
                return shown
        if tried and (confirm := getattr(self.channels.get(there), "confirm", None)) is not None:
            await confirm(there, key)                          # an earlier try of it: it may stand in the room, its answer lost
        self.ledger.delivery_again(key, there)
        posted = await self.jobs.alert(None, words.problem(new, jobs.ALERT_MAX), 0, str(new["room"]), owners=True, key=key)
        return f"{there} {','.join(posted)}" if posted else ""

    def to_machine(self, text: str) -> None:
        """One line to the machine room (rooms.toml role = "machine") from a room's thread, where a process start runs: on the
        daemon's loop while it runs, else here (a test); logged, never raised, when it cannot go."""
        machine = next((n for n, c in self.room_confs.items() if c.get("role") == "machine" and n in self.channels), None)
        if machine is None:
            log.warning("no machine room runs here; not said there: %s", text)
            return

        async def post(to: str) -> None:
            try:
                await self.channels[to].notify(to, text)
            except Exception:
                log.exception("not said in %s: %s", to, text)
        if (loop := self.workers.loop) is not None and loop.is_running():
            loop.call_soon_threadsafe(self.workers._spawn, post(machine))     # held there until it is done
        else:
            asyncio.run(post(machine))

    def alerted(self, room: str, text: str) -> None:
        """One line by the jobs' alert route (Jobs.alert: the machine room, else [jobs] ops_room, else `room`), the owner's
        alone, never a room with people, from a room's thread where its turn is recorded: on the daemon's loop while it runs,
        else here (a test). Each call is one line, none folded into another; Jobs.alert logs one that cannot go."""
        said = self.jobs.alert(None, text, 0, room, owners=True)
        if (loop := self.workers.loop) is not None and loop.is_running():
            loop.call_soon_threadsafe(self.workers._spawn, said)
        else:
            asyncio.run(said)

    async def science_start(self) -> None:
        """The rooms' data-science Python (science.py) built in a thread of its own unless [science] build = false, after the
        connect, so a failure is said in the machine room; a shell finds it at its next command, a trusted wall as science_build says."""
        if flag(dict(self.conf.get("science") or {}).get("build"), True):
            threading.Thread(target=self.science_build, name="science", daemon=True).start()

    def science_build(self) -> None:
        """Built where none was, each trusted room's process closes now or at its turn's end (Room.respec): its wall re-opens
        the environment only once it is there, so the room's next message runs on a wall that does."""
        was, (ok, why) = science.reads(self.state), science.build(self.state)
        if not ok:
            log.warning("science: the rooms' Python libraries were not built: %s", why or "no uv or no python3 on the PATH")
        if why:
            self.to_machine(f"{words.NOT_DONE} {words.SCIENCE_NOT_BUILT}\n{words.no_paths(why)}")
        for n, r in (x for x in list(self.rooms.items()) if ok and not was and trusted(self.room_confs[x[0]])):
            r.respec("the rooms' data-science Python was built")

    def walled(self, name: str) -> list[Path]:
        """What a trusted room's shell never reads or writes, at each process start (walls.walled), a room held for its erase
        among the others: it is in no table then and is served again with no wall made anew (erase_serve)."""
        held = {n: h.conf for n, h in self.erasing.items()}
        return walls.walled(name, {**self.room_confs, **held}, self.private, self.state, self.memory.scope.roots,
                            {**self.read_dirs, **{n: self.reads(n, c) for n, c in held.items()}}, self.accounts, scratch=self.workers.conf.scratch)

    def wall(self, name: str, tmp: Path | None = None) -> dict[str, Any]:
        """A trusted room's sandbox (walls.wall), from what this daemon reads of the room; `tmp`, the temp folder spec_for made it."""
        return walls.wall(name, self.room_confs, self.state, self.walled(name), self.people(name), walls.owned(name, self.room_confs, self.private, self.state), tmp)

    def focus(self, name: str) -> str:
        """What every compaction of the room's session is told to keep and to let go, on one line as /compact takes it: its compact_focus,
        else Yerk AI's own; "" where it is no text."""
        text = self.room_confs[name].get("compact_focus", words.COMPACT_FOCUS)
        return " ".join(text.split()) if isinstance(text, str) else ""

    def window(self, name: str) -> int:
        """The tokens a room's session keeps before Claude Code compacts it: rooms.toml `compact_window`, else budgets.toml
        [session]'s; 0 leaves it to the model. Clamped to 100,000 to 1,000,000: Claude Code drops a value outside, silently."""
        return clamped_window(self.room_confs[name].get("compact_window", self.budgets.get("session", {}).get("compact_window", 0)))

    def alone(self, room: str) -> int | None:
        """The one person a room answers besides the owner, None for none or several: whose own /login its browser types.
        logins reads it through a reader (functools.partial) under the room's lock, as it writes browser.env, never a value
        read here before, which the people tool may change meanwhile."""
        return next(iter(ids)) if len(ids := people(room, self.room_confs[room])) == 1 else None

    def relogin(self, room: str) -> str:
        """A person's room's people changed: its browser.env's lines of the logins a person saved there made right for them,
        every other line as it was (logins.again), and its process closed when that changed it, now or at its turn's end, so
        its browser reads it again; the people tool's line on the logins a person saved that it now holds back ("" for none)."""
        if self.owner(room) or not logins.apart(room):
            return ""
        try:
            changed, held = logins.again(self.private, room, functools.partial(self.alone, room))
        except OSError as e:
            log.warning("logins: room %s: its browser.env was not written again: %s", room, e)
            return words.PEOPLE_LOGINS_UNWRITTEN
        if changed and room in self.rooms:
            self.rooms[room].respec("its people changed, and its browser.env with them")
        return words.PEOPLE_LOGINS_HELD.format(names=", ".join(held)) if held else ""

    async def login_save(self, room: str, name: str, site: str, user: str, password: str, person: int | None = None) -> dict[str, Any]:
        """/login (need 127): the owner's own login saved as NAME.login in the private folder's secrets, which no room
        reads; the log line names the login and its site, never the user's password. `person` (need 166): the id of the one
        the room answers who typed it, in its own channel (DiscordChannel.on_interaction), saving one they already have as
        the room's own (logins.save with the room, stamped with that id), in a person's room only, never an owner's, whose
        logins are the owner's, nor one that answers more than one person or anyone but them, whose browser would type it
        for someone else, unsaid: the count here is a first answer, the rule is save's, under the room's lock; its
        browser.env made first where none is (browsers). Once saved, its browser, which reads that file at its own start alone,
        starts again on it as a make's does (browser_again, need 196), so the room signs in with it in the same sitting; when
        it cannot, the room's process closes, now or at its turn's end (Room.respec), and it signs in from the next turn."""
        if person is not None and (room not in self.rooms or self.owner(room) or not logins.apart(room)):
            log.warning("room %s: a person's /login refused: the room keeps no logins of its own", room)
            return {"ok": False, "line": words.LOGIN_OWN_ROOM}
        if person is not None and len(people(room, self.room_confs[room])) > 1:     # a first answer: save's is the rule
            log.warning("room %s: a person's /login refused: the room answers more than one person", room)
            return {"ok": False, "line": words.LOGIN_OWN_SHARED}
        if person is not None and (said := await self.browsers([room])):
            await self.jobs.alert(None, said, 0)
        r = await asyncio.to_thread(logins.save, self.private, name, site, user, password, room if person is not None else "",
                                    person, functools.partial(self.alone, room))
        log.info("room %s: /login%s %s %s", room, " by a person" if person is not None else "", "saved" if r["ok"] else "refused",
                 f"{r['name']} for {r['site']}" if r["ok"] else "")
        if person is not None and r["ok"]:              # its browser started again on the file, as a make's (need 196)
            why = await asyncio.to_thread(logins.restarted, functools.partial(self.browser_again, room, "a person saved a login with /login"), room)
            r["restarted"], later = not why, bool(why) and self.rooms[room].stale     # not back: closed now, or at its turn's end
            r["line"] += "\n" + (words.LOGIN_OWN_NOW if not why else words.LOGIN_OWN_AFTER if later else words.LOGIN_OWN_NEXT)
        return r

    def setup_card(self) -> tuple[list[str], list[tuple[str, list[tuple[str, str, str]]]]]:
        """/setup's card from the install as it is now (setup.py): the check's lines, collected, each path its last name as a
        room reads one, then each group's entries."""
        lines: list[str] = []
        setup.check(self.private, self.state, say=lambda x: lines.append(words.no_paths(x)))
        return lines, setup.groups(self.private, self.state)

    def setup_groups(self) -> list[tuple[str, list[tuple[str, str, str]]]]:
        """The card's groups as the install is now (setup.groups): a tap edits its post from them."""
        return setup.groups(self.private, self.state)

    def setup_asks(self, name: str) -> list[dict[str, Any]]:
        """What turning `name` on would ask now (setup.wants); [] for a name of no entry."""
        tab = setup.menu()
        return setup.wants(tab[name], self.private, setup.settings(self.private, self.state), name) if name in setup.entries(tab) else []

    async def setup_switch(self, room: str, name: str, on: bool, values: dict[str, str] | None = None) -> dict[str, Any]:
        """/setup's tap and its form, and the setup tool: `yerk setup on NAME` or `off NAME` off the loop, `room` its --room.
        A form's `values` are handed in memory to the ask alone, each straight to its file (0600), and never kept, logged
        or answered: the log line names the entry and the room only."""
        given = dict(values or {})
        lines: list[str] = []
        async with self.rooms_lock:
            code = await asyncio.to_thread(setup.switch, name, on, self.private, self.state, room=room,
                                           ask=lambda a: given.pop(str(a["field"]), ""), say=lines.append, how=words.SETUP_SAYS["how_form"])
        given.clear()
        log.info("setup: room %s turned %s %s: %s", room, name, "on" if on else "off", {0: "done", 2: "refused"}.get(code, "failed"))
        return {"ok": code == 0, "lines": lines}

    async def tool_setup(self, room: str, op: str = "list", name: str = "") -> dict[str, Any]:
        """The `setup` tool (D9): the menu's list, or one entry on or off as `yerk setup` does with this room as its --room;
        the owner's rooms only (spec_for leaves it off every other room's allow too), and never an on that would ask for a
        key: a key is never typed in a room, /setup's card asks it. op own-browser (need 207): the sites on the web plug-in's
        own-browser list by name alone (setup.own_browser), since a room reads no file of the private folder."""
        if not self.owner(room):
            log.warning("setup: room %s is not an owner room; its setup call was refused", room)
            return {"ok": False, "error": words.SETUP_OWNER_ONLY}
        if (op := (op or "list").strip().lower()) == "list":
            lines: list[str] = []
            await asyncio.to_thread(setup.listing, self.private, self.state, lines.append)
            return {"ok": True, "lines": lines}
        if op == setup.OWN:                     # the list's names alone, read here, so the room opens no file of the private folder
            own = await asyncio.to_thread(setup.own_browser, self.private)
            return {"ok": True, "sites": own.names, "lines": [setup.own_line(own)]}
        if op not in ("on", "off") or not name:
            return {"ok": False, "error": words.SETUP_OPS}
        if op == "on" and self.setup_asks(name):
            return {"ok": False, "error": words.SETUP_TOOL_ASKS.format(name=name)}
        return await self.setup_switch(room, name, op == "on")

    async def tool_usage(self, room: str, of: str = "", days: int | None = 7) -> dict[str, Any]:
        """The `usage` tool: how much of the Claude accounts room `of` (default the caller) used over the last `days` days (7
        when not given; 1 to USAGE_DAYS, else refused in one line), its turns' and its workers' own tokens as the ledger
        recorded them (Ledger.use), and on each account its share of the use recorded there and its part of that account's
        weekly meter as last read (no new reading, usage.room_use). The owner's rooms only (spec_for leaves it off every
        other room's allow too), since it shows every room and every account; figures only, no message, brief or reply."""
        if not self.owner(room):
            log.warning("usage: room %s is not an owner room; its usage call was refused", room)
            return {"ok": False, "error": words.USAGE_OWNER_ONLY}
        if (name := (of or room).strip()) not in self.room_confs:
            return {"ok": False, "error": words.USAGE_NO_ROOM.format(name=name, rooms=", ".join(sorted(self.room_confs)))}
        span = 7 if days is None else days
        if isinstance(span, bool) or not isinstance(span, int) or not 1 <= span <= USAGE_DAYS:
            return {"ok": False, "error": words.USAGE_DAYS_OUT.format(most=USAGE_DAYS)}
        now = time.time()
        rows = await asyncio.to_thread(self.ledger.use, now - span * 86400.0, now)
        first = await asyncio.to_thread(self.ledger.use_from)
        kept = usage.last(self.state)
        weeks = {a.name: status.reading(self.meters.reading(a), None, kept.get(a.name), now) for a in self.accounts}
        r = usage.room_use(rows, name, span, now - span * 86400.0, now, first, weeks, now)
        log.info("usage: %s asked %s's %d day(s): %d turn(s), %d worker(s)", room, name, span, r["turns"], r["workers"])
        return r

    async def tool_logins(self, room: str, op: str = "", name: str = "", site: str = "", user: str = "", length: int = logins.SIZE,
                          symbols: bool = True) -> dict[str, Any]:
        """The `logins` tool (need 151): the saved logins by name and site (logins.listed), or op make, a new one whose
        password the daemon draws and writes (logins.make), so the room signs up for a site account through the browser by
        the login's name and no one sees the password. An owner's room's are the owner's; a person's room's are its own (need
        160: logins.own, never the owner's nor another room's), typed by its own browser from its browser.env. The log line
        names the login and its site."""
        if room not in self.rooms:
            return {"ok": False, "line": words.LOGINS_NO_ROOM}
        if op not in ("", "list", "make"):
            return {"ok": False, "line": words.LOGINS_OPS}
        owner = self.owner(room)
        if not owner and not logins.apart(room):       # its logins would sit beside the owner's or where no check looks
            return {"ok": False, "line": words.LOGINS_ROOM_NAME}
        mine = "" if owner else room
        if mine and (said := await self.browsers([room])):     # its browser.env made before its browser starts, a later room's too
            await self.jobs.alert(None, said, 0)
        if op != "make":
            return await asyncio.to_thread(logins.listed, self.private, site, mine)
        r = await asyncio.to_thread(logins.make, self.private, name, site, user, room, length, symbols, mine,
                                    functools.partial(self.alone, room), functools.partial(self.browser_again, room) if mine else None)
        log.info("logins: %s, make %s%s", room, f"{r['name']} for {r['site']}" if r["ok"] else "refused",
                 "" if "restarted" not in r else ", its browser started again" if r["restarted"] else ", its browser from the next turn")
        return r

    def browser_again(self, room: str, why: str = "a login was made") -> str:
        """A person's room's browser started again on the browser.env a make or a person's /login just wrote (need 196): each
        of its add-ons that reads the file (logins.readers: its table's mark, or the file named) restarted in its live process
        (Room.reconnect), so the room types the login in the same sitting; "" once each is back, else why not, its process
        then closing as its turn ends (respec), a fault on the way too (RESTART_FAILED), so the line's next turn is true."""
        try:
            if names := logins.readers(room, self.room_confs[room].get("mcp")):
                return self.rooms[room].reconnect(names, f"{why}, and its browser starts again with it")
            self.rooms[room].respec(f"{why}, and none of its add-ons reads its browser.env")
            return words.LOGIN_NO_READER
        except Exception as e:                           # never the make's error: the login is written
            log.warning("logins: room %s: its browser was not started again: %r", room, e)
            with contextlib.suppress(Exception):
                self.rooms[room].respec(f"{why}, and its browser could not start again")
            return words.RESTART_FAILED

    async def tool_codes(self, room: str, minutes: int = mailcodes.MINUTES, wait: int = 0) -> dict[str, Any]:
        """The `codes` tool (need 175): the mail a site sent the room's person, forwarded by their own filter to the room's own
        address on the [codes] mailbox (mailcodes.answer), never [gmail], the owner's, refused to a room whose privacy is not
        owner even when [codes] names it. The address is drawn from the room's name, its channel and the one person it answers,
        so a room that answers more than one has none. The log line counts the mail, never a word of it."""
        if room not in self.rooms:
            return {"ok": False, "line": words.CODES_NO_ROOM}
        if len(ids := people(room, self.room_confs[room])) > 1:
            return {"ok": False, "line": words.CODES_SHARED}
        if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= mailcodes.MOST_MINUTES:
            return {"ok": False, "line": words.CODES_MINUTES.format(most=mailcodes.MOST_MINUTES)}
        if isinstance(wait, bool) or not isinstance(wait, int) or not 0 <= wait <= mailcodes.LONGEST:
            return {"ok": False, "line": words.CODES_WAIT.format(most=mailcodes.LONGEST)}
        if not emails.ADDRESS.fullmatch(user := str(dict(self.conf.get("codes") or {}).get("user") or "").strip()):
            return {"ok": False, "line": words.CODES_NO_BOX}
        if not self.owner(room) and mailcodes.same(user, str(dict(self.conf.get("gmail") or {}).get("user") or "")):
            return {"ok": False, "line": words.CODES_OWN_BOX}          # the owner's own mailbox: never read for a person's room
        try:
            k = await asyncio.to_thread(mailcodes.key, self.private)
        except OSError:
            return {"ok": False, "line": words.CODES_NO_KEY}
        mine = mailcodes.address(user, mailcodes.tag(k, room, str(self.room_confs[room].get("channel") or ""), next(iter(ids), None)))
        r = await mailcodes.answer(dict(self.conf["codes"]), self.private, mine, minutes, wait)
        log.info("codes: %s, %s mail(s) of the last %d min", room, len(r["mail"]) if r["ok"] else "no", minutes)
        return r

    async def card_save(self, room: str, name: str, number: str, expiry: str, cvc: str, holder: str = "", postal: str = "") -> dict[str, Any]:
        """/card (need 140): a card the owner approves for buying, saved as NAME.card in the private folder's secrets, which no
        room reads; the browser plug-in's pay types it, on the owner's word for one total. The log line names the card and its
        last four digits, never the number."""
        r = await asyncio.to_thread(paycards.save, self.private, name, number, expiry, cvc, holder, postal)
        log.info("room %s: /card %s %s", room, "saved" if r["ok"] else "refused", f"{r['name']} ending {r['last4']}" if r["ok"] else "")
        return r

    def saved_parts(self, name: str, part: str) -> tuple[str, str, dict[str, str]] | str:
        """(kind, name, the parts asked) of the card or login the owner saved as `name` (the `saved` tool and /saved), or the
        words of why not: only the private folder's secrets/NAME.card and NAME.login, by the plug-in's name rule (trimmed, lower
        case, a .card or .login suffix off, which picks the kind), each read as paycards.said reads one. `part` empty: every
        part of the kind in the file's order, an empty one left out. A name saved as both kinds needs its part or its suffix."""
        n, part = name.strip().lower(), part.strip().lower()
        kind = next((k for k in SAVED_PARTS if n.endswith(f".{k}")), "")
        n = n.removesuffix(f".{kind}") if kind else n
        if not logins.NAME.fullmatch(n):
            return words.SAVED_NONE
        found = {k: v for k in ([kind] if kind else SAVED_PARTS) if (v := (paycards.parts if k == "card" else logins.parts)(self.private, n)) is not None}
        if not found:
            return words.SAVED_NONE
        if len(found) > 1 and len(found := {k: v for k, v in found.items() if part in SAVED_PARTS[k]}) != 1:   # both: the part picks
            return words.SAVED_BOTH.format(name=n)
        (k, kept), = found.items()
        if part and part not in SAVED_PARTS[k]:
            return words.SAVED_PART.format(kind=k, part=part[:40], parts=", ".join(SAVED_PARTS[k]))
        if not (asked := {p: v for p, v in kept.items() if v.strip() and (not part or p == part)}):
            return words.SAVED_BLANK.format(kind=k, name=n, part=part)
        return k, n, asked

    def saved_refusal(self, room: str) -> str:
        """Why the `saved` tool offers nothing for `room` now, or "": the daemon's own call, never the tool's arguments or a
        message's words. The room is one of the daemon's (the install's secret calls as room ""), the owner's alone, on
        Discord (its adapter has offer), and its running turn holds a message, every one the owner's own typed in Discord:
        the sender Discord's author id set (owner) on a Discord id, digits only (a page's is page-ROOM-N), read under the
        room's lock as said_in_turn reads it. A person's, a test webhook's or Yerk's own message anywhere in it refuses it."""
        if room not in self.rooms:
            return words.SAVED_NOT_ROOM
        if not self.owner(room):
            return words.SAVED_SHARED
        if getattr(self.channels.get(room), "offer", None) is None:
            return words.SAVED_NO_DISCORD
        with self.rooms[room].lock:
            turn = list(self.rooms[room].inflight)
        bad = next((m for m in turn if m.sender != "owner" or not paycards.digits(m.id)), None) if turn else Inbound("", "", "")
        return words.SAVED_TURN.format(why=words.SAVED_WHY.get(bad.sender, words.SAVED_WHY["person"])) if bad else ""

    async def tool_saved(self, room: str, name: str = "", part: str = "") -> dict[str, Any]:
        """The `saved` tool: a card or a login the owner saved, offered to the owner alone by a button in the room (the room's
        adapter's offer), only once saved_refusal finds nothing and saved_parts has found it; the values read for that check
        are dropped here, and the owner's tap reads them again (DiscordChannel._tap). The answer names what was offered by
        kind, name and part, never a value, nor the offer's token."""
        asked = f"{name.strip()[:60]} ({part.strip()[:20] or 'every part'})"
        if why := self.saved_refusal(room):
            return self.saved_count(room, "refused", asked, why)
        if not name.strip():
            return self.saved_list(room)
        got = self.saved_parts(name, part)
        if isinstance(got, str):
            return self.saved_count(room, "refused", asked, got)
        from .channels.discord import OFFER_LIFE                # how long the owner's tap is answered
        kind, n, parts = got[0], got[1], list(got[2])
        del got                                            # the values: read for the check alone, never kept or sent
        what = f"{kind} {n} ({', '.join(parts)})"
        try:
            await self.channels[room].offer(room, kind, n, part.strip().lower(), parts)
        except watch.Failed as e:
            return self.saved_count(room, "failed", what, words.SAVED_FAILED.format(why=e))
        self.saved_count(room, "offered", what)
        return {"ok": True, "offered": words.SAVED_OFFERED.format(kind=kind, name=n, parts=", ".join(parts), n=f"{OFFER_LIFE:g}")}

    def saved_list(self, room: str) -> dict[str, Any]:
        """The `saved` tool with no name, behind saved_refusal as an offer is: what the owner saved, by name, never a value, each
        card with its brand and last four (paycards.said), each login with its site, off the plain NAME.card and NAME.login
        files of the shapes save writes and nothing else in secrets/; or that nothing is saved yet and how to save one."""
        folder = self.private / "secrets"
        got = [f"card {p.stem}: {s}" for p in sorted(folder.glob("*.card")) if (s := paycards.said(self.private, p.stem))]
        got += [f"login {p.stem}: {v['site']}" for p in sorted(folder.glob("*.login")) if (v := logins.parts(self.private, p.stem))]
        self.saved_count(room, "listed", f"{len(got)} saved")
        return {"ok": True, "saved": got} if got else {"ok": True, "saved": [], "line": words.SAVED_NOTHING}

    def saved_shown(self, room: str, name: str, part: str) -> tuple[str, str, dict[str, str]] | str:
        """/saved (DiscordChannel._command): saved_parts for the owner's eyes alone, the interaction's own check (the owner, in
        a room's own channel) standing for saved_refusal's, which the tool's call never skips; counted as that call is."""
        got = self.saved_parts(name, part)
        if isinstance(got, str):
            self.saved_count(room, "refused", f"{name.strip()[:60]} ({part.strip()[:20] or 'every part'})", got, tool="/saved")
        else:
            self.saved_count(room, "sent", f"{got[0]} {got[1]} ({', '.join(got[2])})", tool="/saved")
        return got

    def saved_count(self, room: str, decision: str, what: str, why: str = "", tool: str = "mcp__yerk__saved") -> dict[str, Any]:
        """One call of `saved` or /saved, or a tap on an offer, counted with no model (the first week is counted off it): a
        gates row, gate saved, its decision offered, shown (a tap), lapsed (an offer no one tapped), sent (/saved), listed,
        refused or failed, the detail the kind, name and part only, the rule why not; and one journal line. Never a value,
        never an offer's token. Returns the refusal the room is answered with."""
        r = self.rooms.get(room)
        self.ledger.gate(room=room, session_id=r.rp.session_id if r and r.rp else "", turn=r.turn_key if r else "", gate="saved",
                         decision=decision, tool=tool, rule=why, detail=what)
        said = {"sent": f"{what}, shown to the owner by /saved", "offered": f"{what}, offered to the owner", "listed": "the list",
                "shown": f"{what}, shown to the owner by a tap", "lapsed": f"{what}, the offer ended untapped",
                "refused": f"{what}, a tap refused: {why}" if tool == "button" else f"refused: {why}"}.get(decision, f"{what}, {why}")
        log.info("saved: %s, %s", room or "no room", said)
        return {"ok": False, "error": why}

    def secrets_at(self) -> tuple[list[Path], list[Path]]:
        """(folders, files) no room reads or sends (walls.secrets_at)."""
        return walls.secrets_at(self.private, self.state, self.conf, self.room_confs, self.accounts)

    def never_read(self) -> list[str]:
        """What no room reads, by its Read tool or its shell (Claude Code puts a Read deny in the sandbox too; deny beats the
        layer's allow): the secrets, and each account config folder's own dot files (its login). Proven on Claude Code
        2.1.304 (scratch probe, 2026-10-21)."""
        folders, files = self.secrets_at()
        return ([f"Read(/{d}/**)" for d in folders] + [f"Read(/{f})" for f in files]
                + [f"Read(/{a.config_dir.expanduser().resolve()}/.*)" for a in self.accounts])

    def code_reads(self) -> list[str]:
        """Read rules opening Yerk's own code, the checkout that runs (REPO), to an owner room's Read, Grep and Glob (2026-10-25:
        a room's Grep there was refused, and it relayed a worker's claim about Yerk unchecked): the checkout whole, else its
        entries around the private and state folders when it holds one (a clone's example layer). Rules, never an --add-dir,
        which Claude Code's sandbox opens to the room's shell for writing; never_read's denies still beat them."""
        return [f"Read(/{p}/**)" if p.is_dir() else f"Read(/{p})" for p in around(REPO.resolve(), [self.private.resolve(), self.state.resolve()])]

    def plugin_reads(self) -> list[str]:
        """Read rules opening each plug-in's code, the checkout its rooms run (needs.plugins: an add-on whose code is a local git
        repository of its own), to an owner room's Read, Grep and Glob as code_reads opens Yerk's (need 152: a room asked to check
        a plug-in worker's claim about the code its rooms run had its Grep of that checkout refused, the worker's own worktree
        the one copy open): each checkout whole, or its entries around the private and state folders when it holds one; none
        inside them but one `yerk add` keeps in the state folder's addons/, whole, and none that is or holds the home folder.
        Rules, never an --add-dir; never_read's denies still beat them."""
        own, home, kept = [self.private.resolve(), self.state.resolve()], Path.home().resolve(), (self.state / addons.DIR).resolve()
        tops = [t for t in (Path(p["repo"]) for p in needs.plugins(self.room_confs, REPO).values()) if not home.is_relative_to(t)]
        return [f"Read(/{p}/**)" if p.is_dir() else f"Read(/{p})" for t in tops for p in ([t] if t.parent == kept else around(t, own))]

    def worker_tops(self) -> list[Path]:
        """The folders a rule may name every worker's own folder under: the workers' root and, with [workers] scratch, the one on
        the workers' disk. None that is, holds or sits inside the private folder, holds the state folder or sits inside it anywhere
        but its workers folder, where a pattern could reach a layer, a room's folder or the trash."""
        private, state, conf = self.private.resolve(), self.state.resolve(), self.workers.conf
        return [r for r in (p.resolve() for p in (conf.root, conf.scratch) if p) if not (
            r.is_relative_to(private) or private.is_relative_to(r) or state.is_relative_to(r)
            or (r.is_relative_to(state) and not r.is_relative_to(state / "workers")))]

    def worktree_reads(self) -> list[str]:
        """Read rules opening each worker's git worktrees (workers.WORKTREES in its folder, under worker_tops) to an owner
        room's Read, Grep and Glob (need 110 of 2026-11-18: a room relaying a worker's result Grepped the worker's worktree for
        the change it claimed, the read was refused, and the claim went out on the report's word): a pattern each, so a worker
        started after the room's process is reached too, never the worker's own files (its report, brief and stream): a
        sealed room's whole reach of the workers (worker_reads). Rules, never an --add-dir; never_read's denies still beat them."""
        return [f"Read(/{r}/*/{w}/**)" for r in self.worker_tops() for w in workers.WORKTREES]

    def worker_reads(self, room: str) -> list[str]:
        """Read rules opening each worker's own folder whole to an owner room's Read, Grep and Glob, beyond its worktrees (need
        123 of 2026-11-19: a room relaying a worker's result had its Glob of the worker's folder and its Read of the patch the
        worker left there refused, since that worker made no worktree, and gave the patch on the report's word): one pattern
        over each of worker_tops, which Claude Code reads as each worker's folder and all under it (its report, brief, tasks,
        stream, a patch, its worktrees), so a worker started after the room's process is reached too. A sealed room keeps to
        the worktrees, since a worker's brief and stream carry the lines of the room that started it. A rule, never an
        --add-dir; never_read's denies still beat it."""
        return self.worktree_reads() if self.reader(room).sealed else [f"Read(/{r}/*/**)" for r in self.worker_tops()]

    def docs_reads(self, room: str) -> list[str]:
        """Read rules opening what Yerk keeps on its harness to an owner room's Read, Grep and Glob (need 124 of 2026-11-19: a
        room asked to check a worker's re-pinned docs sentences against the fetched page, today's doctor findings read first,
        had its Grep of both refused): the docs root (the Claude docs `yerk docs` fetches, the doctor's reports on the rules)
        and the doctor's last run, doctor.json. A sealed room gets the fetched pages and Yerk's own docs alone (docs.own), of
        class shared, since a shape report or a finding names other rooms' rules and files. Rules, never an --add-dir;
        never_read's denies still beat them."""
        if self.reader(room).sealed:
            return [f"Read(/{self.memory.docs}/claude/**)", f"Read(/{self.memory.docs}/{docs.YERK}/**)"]
        return [f"Read(/{self.memory.docs}/**)", f"Read(/{(self.state / doctor.LAST).resolve()})"]

    def room_reads(self, room: str) -> list[str]:
        """Read rules opening each other room's work folder whole to an owner room's Read, Grep and Glob, read only (need 165: a
        room asked to put a figure another room had counted on a document had its Read of that room's file refused, and gave
        the figure on the other room's word): each room rooms.toml names, so a file one writes after this room's process
        starts is reached too, but one whose work folder a link takes out of its room's folder. A sealed room reads only its
        own room's lines and gets none, nor does a room whose privacy is not owner. Rules, never a `read` folder: that is an
        --add-dir, which Claude Code's sandbox opens to the room's shell for writing, refused inside the state folder (F4).
        never_read's denies and sign_ins' still beat them."""
        if not self.admin(room):
            return []
        rooms = (self.state / "rooms").resolve()
        return [f"Read(/{w}/**)" for n in self.room_confs if n != room and (w := (rooms / n / "work").resolve()) == rooms / n / "work"]

    def layer_reads(self, room: str) -> list[str]:
        """Read rules opening each other room's own files to an admin room's Read, Grep and Glob, read only, beside its work folder
        (room_reads; need 184: a room asked to run every room of the install had a person's room's files refused, its layer
        outside the asker's): that room's layer whole when it is a folder of its own, else (the private folder itself, or one
        that is, holds or sits in the state or home folder) only the persona, rulebook and voice files rooms.toml names for it.
        None already inside the asker's own layer and none in the state folder. Rules, never an --add-dir; never_read's denies
        still beat them."""
        if not self.admin(room):
            return []
        own, state = context.layer_dir(self.private, self.room_confs[room]), self.state.resolve()
        out: dict[Path, bool] = {}
        for c in (c for n, c in self.room_confs.items() if n != room):
            if self.apart(t := context.layer_dir(self.private, c)):
                out[t] = True                   # a folder of its own: whole
            else:
                out |= {p: False for k in ("persona", "rulebook", "voice") if c.get(k) and not (p := (t / str(c[k])).resolve()).is_relative_to(state)}
        return [f"Read(/{p}/**)" if whole else f"Read(/{p})" for p, whole in out.items() if not p.is_relative_to(own)]

    def apart(self, folder: Path) -> bool:
        """`folder` (resolved) is a folder of a room's own: not in the state folder, and neither is nor holds it, the private folder
        or the home."""
        state = self.state.resolve()
        return not folder.is_relative_to(state) and not any(h.is_relative_to(folder) for h in (self.private.resolve(), Path.home().resolve(), state))

    def own_files(self, room: str) -> list[str]:
        """A room's own files (people_paths): its state folder and its layer whole, or, where that layer is no folder of its own
        (apart) or an owner room's too, only the persona, rulebook and voice files rooms.toml names in it."""
        conf, layer = self.room_confs[room], context.layer_dir(self.private, self.room_confs[room])
        alone = self.apart(layer) and not any(context.layer_dir(self.private, c) == layer for n, c in self.room_confs.items() if self.owner(n))
        return [str(self.state / "rooms" / room), *([str(layer)] if alone else [str(layer / str(conf[k])) for k in ("persona", "rulebook", "voice") if conf.get(k)])]

    def memory_reads(self, room: str) -> list[str]:
        """The Read rule opening the install's memory folder (its days, facts and rules), at the place its links lead to, to an admin
        room's Read, Grep and Glob (2026-12-16: a room whose layer is another folder had each read of it refused, a red line on its
        card, while its shell and read_memory read the same files: an owner room reads all of the memory, memory.reader_of). None
        where that folder is, or holds, the private, home or state folder. A rule, never a `read` folder: that is an --add-dir,
        which Claude Code's sandbox opens to the room's shell for writing (F4). never_read's denies still beat it."""
        if not self.admin(room) or not (m := self.memory.root.resolve()).is_dir():
            return []
        return [] if any(h.is_relative_to(m) for h in (self.private.resolve(), Path.home().resolve(), self.state.resolve())) else [f"Read(/{m}/**)"]

    def sign_ins(self, room: str) -> list[str]:
        """Read denies on the browser profile of each room room_reads opens, its Read tool's and its shell's: the web plug-in's
        form browser keeps a room's sign-ins in work/browser/profile, which no other room reads. What else is in `browser`
        (a file put there for a form, one its browser saved) stays open."""
        return [r.removesuffix("/**)") + "/browser/profile/**)" for r in self.room_reads(room)]

    def owner(self, room: str) -> bool:
        """An owner room (rooms.toml privacy, "owner" when unset); a name that is no room is not one."""
        return room in self.room_confs and str(self.room_confs[room].get("privacy", "owner")) == "owner"

    def told_cost(self, room: str) -> bool:
        """Whether `room` is told what a paid call cost: a room that answers the owner alone (config.owner_alone, read now from
        its conf, people joined), so its paid tools' answers carry their `usd` and their gates' figures; a room with people's
        carry neither, and say nothing of money in their place. The ledger books each call the same either way."""
        return room in self.room_confs and owner_alone(room, self.room_confs[room])

    def admin(self, room: str) -> bool:
        """An owner room that is not sealed: it administers every room of the install with its own tools (need 184), booking
        jobs and starting workers for any room (owner_only) and reading every room's work folder and own files (room_reads,
        layer_reads). The gates hold its calls as any owner room's: a job or a worker for another room waits for the word as a send does,
        but a job in a room the owner gave it their standing word for (standing)."""
        return self.owner(room) and not self.reader(room).sealed

    def standing(self, room: str) -> dict[str, dict[str, str]]:
        """The rooms `room` books jobs in with no hold for the owner's word each time, each with its entry (its room, the day and
        the owner's message that gave it): the owner's standing word (schedule_standing, need 192), kept in its override and
        read at each call. None while `room` is no admin room, and none for a room rooms.toml no longer names; a room new_room
        made since the start (made) is one, served from the restart."""
        raw = override(self.state, room).get("standing") if self.admin(room) else None
        return {s["room"]: {k: str(v) for k, v in s.items()} for s in raw if isinstance(s, dict) and isinstance(s.get("room"), str)
                and (s["room"] in self.room_confs or s["room"] in self.made) and s["room"] != room} if isinstance(raw, list) else {}

    def makes(self, room: str) -> dict[str, dict[str, str]]:
        """The person rooms `room` makes rooms like with no words of the owner's each time, each with its entry (its `like`, the
        day and the owner's message that gave it): the owner's standing word (new_room's `standing`, need 195), kept in its
        override and read at each call. None while `room` is no owner room, and none for a room rooms.toml no longer names."""
        raw = override(self.state, room).get("makes") if self.owner(room) else None
        return {s["like"]: {k: str(v) for k, v in s.items()} for s in raw if isinstance(s, dict) and isinstance(s.get("like"), str)
                and (s["like"] in self.room_confs or s["like"] in self.made)} if isinstance(raw, list) else {}

    def unserved(self, given: str) -> str:
        """The room new_room made since the start that `given` names, while this daemon does not serve it yet, else "": a job
        booked there is refused, by the gate before any hold and by the tool, never held for a word it would then fail on."""
        there = gates.room_named(given.strip().lstrip("#"), dict.fromkeys(self.made, {}))
        return there if there and there not in self.room_confs else ""

    def people(self, room: str) -> bool:
        """A room with people whose shell runs inside the daemon's wall (shell = "trusted") and whose layer is its own, as a room
        with a `people` list's must be (unpeopled: no memory root, secrets/ or state in it, no other room's): its workers run
        behind a wall of their own, its layer, its work folder and its own memory alone (workers.py), and it reaches its own
        workers only."""
        return room in self.room_confs and not self.owner(room) and trusted(self.room_confs[room]) and not self.unpeopled(room)

    def taste_heard(self, room: str, text: str) -> None:
        """The owner's message in a room's own channel: a verdict on the room's last reply joins the layer's taste.jsonl
        when the room is an owner room whose layer keeps one (taste.py)."""
        if (conf := self.room_confs.get(room)) is not None and (path := taste.kept(self.private, conf)) is not None:
            taste.record(path, room, str(conf.get("channel", "")).partition(":")[2], text, self.ledger.last_reply(room),
                         ZoneInfo(str(conf.get("timezone", "UTC"))))

    def taste_for(self, room: str) -> str:
        """The taste part of an owner room whose layer keeps taste.jsonl, else ""."""
        if (conf := self.room_confs.get(room)) is None or (path := taste.kept(self.private, conf)) is None:
            return ""
        try:
            return taste.render(taste.load(path), room, int(self.budgets["per_message"]["on_hit"]["taste"]), whole=uncapped(self.budgets))
        except OSError as e:                      # the message goes on without it
            log.warning("room %s: no taste part, %s could not be read: %s", room, path, e)
            return ""

    def place_for(self, room: str, now: datetime) -> str:
        """The place part of an owner room's message (location.py), else ""; a name that is no room gets none."""
        return location.part(self.location, conf, now) if (conf := self.room_confs.get(room)) is not None else ""

    def reader(self, room: str) -> memory.Reader:
        """Who a read from `room` is for (memory.reader_of), its own lines admitted by who the read answers (memory.hearing):
        the room's audience now, or who the caller was made for (memory.HEARD_BY): a people worker's in its /control call, a room
        session's in its hook call and its recall and read_memory (mcp_server.read_as)."""
        return memory.reader_of(room, conf := self.room_confs.get(room), memory.hearing(self.state, room, conf, memory.HEARD_BY.get()))

    def check(self) -> mcp_server.Check:
        return mcp_server.checker(self.secret, self.worker_secret, self.sessions.session_of_token, self.page.room_of,
                                  self.workers.token_room)

    def add_room(self, name: str, channel: Channel) -> Room:
        conf = self.room_confs[name]
        if isinstance(back := getattr(channel, "room_back", None), list) and self.rehand not in back:
            back.append(self.rehand)                             # its asks a restart left, once its channel is recovered
        # the room's list orders the accounts it names; every other account follows in
        # accounts.toml order, so adding or removing an account is one line in accounts.toml
        named = [a for n in conf.get("accounts") or [] for a in self.accounts if a.name == n]
        accts = named + [a for a in self.accounts if a not in named]
        s = {**self.budgets.get("session", {}), **conf}          # the room's idle compaction keys over the budget's
        paged = flag(override(self.state, name).get("page", conf.get("page")))   # the page tool's switch over rooms.toml
        if paged and not self.owner(name):                       # it runs code the room draws, as the owner's user
            log.warning("page: room %s is not an owner room; its page = true is refused", name)
            paged = False
        if paged:                                                # its replies render on its page too
            channel = self.page.mirror(channel)
        if (midturn := str(s.get("precompact_midturn", "off"))) not in MIDTURN:   # off, as unset, and said once
            log.warning("room %s: precompact_midturn = %r is none of off, log and on, so it is off", name, s["precompact_midturn"])
        first, over = float(s.get("copy_first_at", 0)), float(s.get("handover_at", 0))
        if over and not 0 < first <= over:
            log.warning("room %s: handover_at = %g and no copy_first_at at or under it, so what a long turn leaves goes on in the same "
                        "big session", name, over)
        room = Room(name, conf, lambda: self.spec_for(name), accts, channel, self.state, self.ledger,
                    self.failures, self.cooldowns, idle_seconds=self.idle_seconds, log_dir=self.log_dir, meters=self.meters,
                    compact=(self.window(name), float(s.get("idle_compact_at", 0)), 60 * float(s.get("idle_compact_after", 0)),
                             float(s.get("idle_compact_within", 0))), precompact=float(s.get("precompact_within", 0)),
                    copy=(int(s.get("copy_tail", 12000)), int(s.get("copy_room", 30000))), midturn=midturn,
                    focus=self.focus(name), pack=lambda: self.first_pack(name),   # built at its write
                    copy_first=first, handover=over, owes=lambda sid: self.owes(name, sid), carries=context.carries(self.budgets))
        room.cite = self.day_cite                                # a long tail names its oldest exchanges by their lines
        room.told = self.alerted                                 # a restore Claude Code said on a turn's stderr, to the machine room
        room.stopping = self.stopping                            # a turn its own stop ends is a cut, never a failure
        room.groups = self.groups                                # its processes start in the room's memory group
        room.ask_next = self.workers.ask_next                    # what goes on with a long turn that was asked to end
        self.rooms[name], self.channels[name] = room, channel
        if paged:
            self.page.add_room(room)
            if not page.sandbox_starts():
                log.warning("page: room %s: %s", name, words.PAGE_NO_SANDBOX)
        return room

    # the MCP tools
    def may_send(self, room: str, path: Path) -> bool:
        """A file goes out only from the sending room's own folders (its layer, its work folder), never a secret
        (secrets_at: a token file kept in the layer too), whatever the daemon itself can read."""
        p, (folders, files) = path.expanduser().resolve(), self.secrets_at()
        roots = [context.layer_dir(self.private, self.room_confs[room]), (self.state / "rooms" / room / "work").resolve()]
        return any(p.is_relative_to(r) for r in roots) and not any(p.is_relative_to(d) for d in folders) and p not in files

    def key_file(self, path: Path) -> bool:
        """Is `path`, or what its links lead to, one of secrets_at's, by any name its disk has here (workers.twins)?"""
        p, (folders, files) = path.expanduser().resolve(), self.secrets_at()
        p = next((Path("/") / p.relative_to(t) for t in workers.twins() if p.is_relative_to(t)), p)
        return any(p.is_relative_to(d) for d in folders) or p in files

    def held_file(self, room: str, p: Path) -> nolink.Folder | None:
        """The folder of `p`, a file of the room's own folders (may_send's), held part by part with O_NOFOLLOW from the room's
        own folder (its work folder's) or its layer (nolink), when `p` is a plain file there, never a link; else None. The
        caller closes it, and reads `p` and writes beside it through it alone for the whole of its use."""
        rdir, layer = self.state / "rooms" / room, context.layer_dir(self.private, self.room_confs[room])
        tops = [*((rdir, w, ("work",)) for w in dict.fromkeys((rdir / "work", (rdir / "work").resolve()))), (layer, layer, ())]
        try:
            at = next(nolink.Folder(b, *first, *p.parent.relative_to(t).parts, make=False) for b, t, first in tops if p.is_relative_to(t))
        except (StopIteration, OSError):
            return None
        with contextlib.suppress(OSError):
            if (k := at.kind(p.name)) is not None and stat.S_ISREG(k.st_mode):
                return at
        at.close()
        return None

    def earlier_blocks(self, room: str) -> dict[str, tuple[str, str]]:
        """The paste rule's view of `room` (memory.earlier_blocks, read as the room's own lines are for its recall pack): built on
        the first fenced text that asks for it each day and kept until the date changes, since a block posted today never
        enters it; a restart builds it again from the day logs. Called off the loop."""
        today, heard = memory.window(self.memory, days=1)[0], memory.hearing(self.state, room, self.room_confs.get(room))
        with self.paste_lock:
            if (kept := self.pastes.get(room)) and kept[0] == (today, heard):
                return kept[1]
        view = memory.earlier_blocks(self.memory, room, rid=room_id(room, self.room_confs.get(room, {})), owner=self.owner(room), audience=heard)
        with self.paste_lock:
            self.pastes[room] = ((today, heard), view)
        return view

    async def paste(self, room: Room, text: str, active: bool, at: str) -> tuple[str, str] | None:
        """The paste rule for a room's text bound for `at` (Room.paste_check), off the loop since its first call of the day reads
        the day logs; a text with no three backticks never leaves this line."""
        if memory.FENCE not in text:
            return None
        return await asyncio.to_thread(room.paste_check, active, text, lambda: self.earlier_blocks(at))

    async def tool_send(self, room: str, text: str, file: str, caller: str, made: str | None = None) -> dict[str, Any]:
        """The `send` tool. `made`: who the session whose token made the call was made for, as its row gave it at the token
        check (mcp_server.caller_made), None for a call no session made (the owner's command line, `caller` ""). A send to the
        room's own channel is compared with THAT audience, never with whatever process the room runs at the read; a room's call
        with no session row is refused and posts nothing."""
        room = gates.room_named(room, self.room_confs) or room       # a room's name, or its channel id (the gate reads it so)
        if caller in self.rooms and made is None:     # a room's call whose token named no session: whose words, none can say
            return {"ok": False, "error": words.SEND_NO_SESSION}
        if caller in self.rooms and not self.owner(caller) and room != caller:     # a room that is not the owner's posts to itself only
            return {"ok": False, "error": f"room {caller} posts to itself only; it is not one of the owner's rooms"}
        if room not in self.rooms:
            return {"ok": False, "error": self.no_room(caller, room)}
        if not text and not file:
            return {"ok": False, "error": "nothing to send: give text, a file, or both"}
        ch, src = self.channels[room], self.rooms.get(caller) or self.rooms[room]
        fits = src.fits_kept(made) if caller == room and made is not None else None   # made for whom: the calling session's row
        check = getattr(ch, "post_check", None) if fits is not None else None

        def compared(k: str) -> str:                          # each post to its own channel (the text, a voice note, the words
            if check is not None and fits is not None:        # after it, a file with its caption, a refusal's notice) under
                check(room, k, fits)                          # its own key: compared on the loop inside that post's coroutine
            return k                                          # right before its send
        if file and not self.may_send(caller if caller in self.rooms else room, Path(file)):   # said under the comparison: a
            said = f"{words.NOT_DONE} {words.NOT_SENT.format(name=Path(file).name, why=words.file_why('outside'))}"   # difference
            await (ch.notify(room, said, key=compared(f"x{uuid.uuid4().hex[:11]}-notice")) if check is not None else  # says Yerk's
                   ch.notify(room, said))                                                                           # own line
            return {"ok": False, "error": f"{file} is outside this room's folders; only files from them can be sent; " "the room was told"}
        if bounce := await self.turned_back(caller, room, text, file):
            return {"ok": False, "error": bounce}
        self.sends += 1
        with src.lock:                        # in a turn: its key and the messages it answers
            turn = src.turn_key if src.busy and src.turn_key else f"x{uuid.uuid4().hex[:11]}"
            inbound = ",".join(m.id for m in src.inflight) if src.busy else ""
        key = f"{turn}-s{self.sends}"                         # and this send's number: unique across restarts
        voice, why = voice_note.meta(Path(file)) if file else None, ""     # a note voice_note made goes as a voice message
        from .channels.discord import DeliveryFailed          # a post lost twice is the tool's error, as a lost one was
        try:
            if voice:                                         # Discord takes no words beside one, so they follow it
                ids, why = await ch.send_voice(room, Path(file), voice, key=compared(key), inbound=inbound)
                ids += await ch.send_text(room, text, key=compared(f"{key}-t"), inbound=inbound) if text else []
            else:                                             # a page's room writes the words in its program when they answer it
                ids = await (ch.send_file(room, Path(file), text, key=compared(key), inbound=inbound) if file else
                             ch.send_text(room, text, key=compared(key), inbound=inbound))
        except (OSError, ValueError, DeliveryFailed) as e:
            return {"ok": False, "error": str(e)}
        except OtherAudience:
            return {"ok": False, "error": words.POST_OTHERS}
        log.info("send: %s -> %s, %d message(s)%s", caller or "?", room, len(ids), f", the voice note as a plain file: {why}" if why else "")
        return {"ok": True, "message_ids": ids, **({"voice_message": not why} if voice else {}),
                **({"note": words.VOICE_AS_FILE.format(why=why)} if why else {})}

    def no_room(self, caller: str, room: str) -> str:
        """Why a send to `room` cannot go when it names no room: the rooms there are, and in an owner room on an install with
        another assistant named ([watch] assistants), the way to post in one of that assistant's own channels, `ask` with its
        `channel` (need 204: a send to a channel no room has was held, approved, then refused as no room). Said by the tool,
        and by the gate before any hold where no room of rooms.toml's has that name or channel (pre_tool)."""
        hint = dict(self.conf.get("watch") or {}).get("assistants") and self.owner(caller)
        return words.SEND_NO_ROOM.format(room=room, rooms=", ".join(self.rooms)) + (words.SEND_NO_ROOM_ASK if hint else "")

    async def turned_back(self, caller: str, room: str, text: str, file: str = "", tool: str = "send") -> str:
        """The rules a room's own words meet before they post, in `send` and in an `unsend` edit alike, so an edit is no way
        around them: the paste rule (filed under `room`), then in a turn the sheet rule and the said rules, each the Stop
        rule's words, flag and shadow row, turning the words back once (Room.paste_check, sheet_check, said_check). The
        bounce's words, "" when they go; none for a caller that is no room (the CLI)."""
        if (src := self.rooms.get(caller)) is None:
            return ""
        sid, hit = src.rp.session_id if src.rp else "", None
        if text and (stale := await self.paste(src, text, False, room)):
            hit = (stale[0], "paste", stale[1])
        elif src.busy and (sheet := src.sheet_check(False, text, file)):
            hit = (sheet[0], "sheet", sheet[1])
        elif src.busy:
            hit = src.said_check(False, text, lambda: self.ledger.said(caller, sid, src.evidence.started), self.owner_names)
        if hit is None:
            return ""
        bounce, rule, found = hit
        self.ledger.shadow(t=round(time.time(), 3), room=caller, session_id=sid, turn=src.turn_key, rule=rule, detail=found,
                           reply_chars=len(text))
        log.info("%s: %s -> %s turned back once: %s", tool, caller, room,
                 f"a fenced block posted on an earlier day ({found})" if rule == "paste" else found)
        return bounce

    async def tool_unsend(self, room: str, messages: list[str], text: str = "", made: str | None = None) -> dict[str, Any]:
        """The `unsend` tool: posts of Yerk's own in the calling room's own channel taken back by its adapter (take_back),
        deleted, or with `text` edited to read it once those words meet the rules a send's do (turned_back). Each message by
        its id (its day-log [m:] too) or its link; one that is not the room's own post there is said by itself, and the
        rest still go. Free: no spend row. `made`, as tool_send's: an edit is compared with who the calling session was made
        for, its row's at the token check; a call with no session row is refused."""
        from .channels.discord import MAX                     # what one Discord message holds
        if room not in self.rooms:
            return {"ok": False, "error": words.UNSEND_NO_ROOM.format(room=room)}
        if made is None:                                      # a room's call whose token named no session: refused, none taken
            return {"ok": False, "error": words.SEND_NO_SESSION}
        given, text = list(dict.fromkeys(str(m).strip() for m in messages or [] if str(m).strip())), text.strip()
        at = {g: watch.message(g) or ((None, int(d[1])) if (d := re.fullmatch(r"\[?(?:m:)?(\d{1,20})(?:\.e[0-9a-f]{8})?\]?", g)) else None)
              for g in given}
        if not given or len(given) > UNSEND_MOST:
            return {"ok": False, "error": words.UNSEND_MANY.format(n=UNSEND_MOST) if given else words.UNSEND_NOTHING}
        if bad := [g for g, a in at.items() if a is None]:
            return {"ok": False, "error": words.UNSEND_NOT_MESSAGE.format(given=words.no_paths(bad[0])[:120])}
        if len(text) > MAX:
            return {"ok": False, "error": words.UNSEND_TOO_LONG.format(n=len(text))}
        if (take_back := getattr(self.channels.get(room), "take_back", None)) is None:
            return {"ok": False, "error": words.WATCH_NO_DISCORD}
        src = self.rooms[room]                                # the edit's words, with who the calling session was made for,
        said = CardText.of(text, src.fits_kept(made)) if text else text   # its row's at the token check, never the room's process
        if text and (bounce := await self.turned_back(room, room, text, tool="unsend")):
            return {"ok": False, "error": bounce}
        done, missed = [], []
        for g, a in at.items():
            try:
                done.append(await take_back(room, a, said))
            except watch.Failed as e:
                missed.append({"message": g, "why": str(e)})
        log.info("unsend: %s, %d %s, %d not", room, len(done), "edited" if text else "deleted", len(missed))
        if not done and len(missed) == 1:
            return {"ok": False, "error": missed[0]["why"]}
        return {"ok": bool(done), "edited" if text else "deleted": done, "not_taken_back": missed,
                **({"next": words.UNSEND_NEXT} if done else {})}

    def page_switch(self, name: str, on: bool) -> bool:
        """The room's live page on or off now, with no restart, so no turn is cut: what add_room does at a start (its key,
        its channel mirrored to it) or its undoing, and `page` in the room's override, the daemon's own file over rooms.toml
        (which is never written), only while it differs from rooms.toml's, so the next start keeps it. True when it changed."""
        own = on != flag(self.room_confs[name].get("page"))
        change_override(self.state, name, lambda over: over.update(page=on) if own else over.pop("page", None))
        if (name in self.page.sheets) == on or name not in self.rooms:
            return False
        room, ch = self.rooms[name], self.channels[name]
        if on:
            room.channel = self.channels[name] = self.page.mirror(ch)
            self.page.add_room(room)
        else:
            self.page.drop_room(name)
            room.channel = self.channels[name] = ch.inner if isinstance(ch, page.Mirror) else ch
        log.info("page: room %s switched %s by its page tool, no restart", name, "on" if on else "off")
        return True

    async def page_open(self, room: str, where: str = "pc", screen: str = "") -> dict[str, Any]:
        """The `page` tool's open: the room's page on (page_switch), then opened at a one-time address (Page.ticket), never
        the key, which no room holds and no command line carries: on the owner's screen by the box's opener, or, `where`
        mac, on the Mac by ssh to it ([page] mac and address, else an owner room's add-on's Mac and the box's tailnet,
        page.mac), the address on ssh's stdin. A screen the owner names (`screen`, else [page] screen) takes the PC's open:
        maximized on that monitor, the display woken (page.place), then said painted only once the tab says so (painted)."""
        lines = [words.PAGE_ON if self.page_switch(room, True) else words.PAGE_WAS_ON]
        if not await asyncio.to_thread(page.sandbox_starts):
            lines.append(words.PAGE_NO_SANDBOX)
        if where == "mac":                    # its address is the Mac's way to yerkd: 127.0.0.1 there is the Mac itself
            way = page.mac(self.conf, self.port, [s for n, c in self.room_confs.items() if self.owner(n) for s in dict(c.get("mcp") or {}).values()],
                           self.state)
            why = way if isinstance(way, str) else await asyncio.to_thread(page.open_on_screen, way[0], self.page.ticket(room, self.port, way[1]),
                                                                           script=page.MAC_OPEN)
            done, failed = words.PAGE_OPENED_MAC, words.PAGE_NOT_OPENED_MAC.format(why=why)
        elif screen := screen or self.screen_named(lines):
            return await self.page_placed(room, screen, lines)
        else:
            why = await asyncio.to_thread(page.open_on_screen, page.opener(self.conf), self.page.ticket(room, self.port))
            done, failed = words.PAGE_OPENED, words.PAGE_NOT_OPENED.format(why=why, room=room)
        log.info("page: room %s, %s", room, why or f"opened on the owner's {'Mac' if where == 'mac' else 'screen'}")
        return {"ok": True, "opened": not why, "line": "; ".join([*lines, failed if why else done])}

    def screen_named(self, lines: list[str]) -> str:
        """[page] screen, the owner's monitor for the page on the PC; one that is no screen's name is said in `lines`."""
        try:
            return page.screen_name(dict(self.conf.get("page") or {}).get("screen"))
        except ValueError as e:
            lines.append(f"[page] {e}")
            return ""

    async def page_placed(self, room: str, screen: str, lines: list[str]) -> dict[str, Any]:
        """The open on the owner's named screen (page_open): placed there under WSL (page.place), else by the box's opener with
        why not; then whether its tab painted, which the room is told before it looks (a screenshot of a screen that sleeps
        shows an old frame), with the screen's rectangle to shoot when it did."""
        url = self.page.ticket(room, self.port)
        got = await asyncio.to_thread(page.place, url, screen, room) if page.wsl() else {
            "ok": False, "opened": False, "again": True, "why": words.PAGE_SCREEN_NOT_HERE}
        lines.append(words.PAGE_OPENED_SCREEN.format(screen=screen, n=got["n"], of=got["of"]) if got["ok"] else
                     words.PAGE_NOT_PLACED.format(screen=screen, why=got["why"]))
        if got.get("again"):                  # nothing opened, the screen there: the box's opener, where the browser puts it
            why = await asyncio.to_thread(page.open_on_screen, page.opener(self.conf), url)
            lines.append(words.PAGE_NOT_OPENED.format(why=why, room=room) if why else words.PAGE_OPENED)
            got["opened"] = not why
        if opened := got["ok"] or got["opened"]:
            painted = await self.page.painted(url.rpartition("open=")[2], page.PAINT_SECONDS)
            lines.append((words.PAGE_PAINTED.format(**{k: got[k] for k in "xywh"}) if got["ok"] else words.PAGE_PAINTED_THERE)
                         if painted else words.PAGE_LOCKED if got.get("locked") else words.PAGE_NOT_PAINTED.format(n=page.PAINT_SECONDS))
            log.info("page: room %s, the %s screen%s, %s", room, screen, "" if got["ok"] else " not placed", "painted" if painted else "not painted")
        return {"ok": True, "opened": opened, "line": "; ".join(lines)}

    async def tool_page(self, room: str, req: dict[str, Any]) -> dict[str, Any]:
        """The `page` tool: `open` turns the calling room's live page on and opens it on the owner's screen (page_open), or
        on the Mac with `where` mac, on a named monitor of the PC with `screen` (a `where` or a `screen` alone opens too),
        `off` turns it off; what it draws goes on the page
        (channels/page.py), shown on every open tab now; a new program or tests run at once, their result in the answer, so
        the page's own run of them wakes no turn; the owner's rooms only (add_room and page_switch give no other room a page)."""
        if not self.owner(room):
            return {"ok": False, "error": words.PAGE_OWNER_ONLY}
        if req.pop("off", False):
            self.page_switch(room, False)
            return {"ok": True, "line": words.PAGE_OFF}
        if (where := str(req.pop("where", "") or "").strip().lower()) not in ("", "pc", "mac"):
            return {"ok": False, "error": words.PAGE_WHERE.format(where=words.no_paths(where)[:40])}
        try:
            screen = page.screen_name(req.pop("screen", ""))
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if screen and where == "mac":
            return {"ok": False, "error": words.PAGE_SCREEN_MAC}
        opened = await self.page_open(room, where or "pc", screen) if req.pop("open", False) or where or screen else None
        if opened is not None and not req:
            return opened
        r = self.page.draw(room, req)
        if r["ok"] and ("code" in req or "tests" in req):
            r["tests"] = page.run_line(await self.page.run(room, {}, heard=True))
        log.info("page: %s, %s", room or "?", f"{', '.join(sorted(req))} to {r['tabs']} tab(s)" if r["ok"] else r["error"][:160])
        return {**r, "opened": opened} if opened is not None else r

    async def tool_show(self, room: str, path: str, screen: str = "") -> dict[str, Any]:
        """The `show` tool: a file of the calling room's own folders (may_send's rule, as render's) opened on the owner's
        screen, in the owner's rooms only, since a room's shell reaches no screen: a type a browser shows itself (page.SHOWN),
        never one the PC would run. On a named screen (`screen`, else [page] screen) of a Windows PC under WSL, a window of its
        own of the default browser, maximized there and raised, the display woken, as the page's (page.place) by the file's
        Windows path (page.windows_path); else, or when nothing opened, by the box's opener, where it puts it."""
        if not self.owner(room):
            return {"ok": False, "error": words.SHOW_OWNER_ONLY}
        p = Path(path).expanduser().resolve()
        if room not in self.rooms or not self.may_send(room, p):
            return {"ok": False, "error": words.SHOW_NOT_HERE.format(name=p.name)}
        if not p.is_file():
            return {"ok": False, "error": words.SHOW_NO_FILE.format(name=p.name)}
        if p.suffix.lower() not in page.SHOWN:
            return {"ok": False, "error": words.SHOW_TYPE.format(name=p.name)}
        lines: list[str] = []
        try:
            screen = page.screen_name(screen) or self.screen_named(lines)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if not (target := await asyncio.to_thread(page.windows_path, p) if (here := page.wsl()) else str(p)):
            return {"ok": False, "error": words.SHOW_NO_PATH.format(name=p.name)}
        if not page.PLAIN.fullmatch(target):  # a name the room chose, run as a command on the PC by wslview's PowerShell
            return {"ok": False, "error": words.SHOW_NAME.format(name=p.name)}
        got = await asyncio.to_thread(page.place, target, screen, room, file=True) if screen and here else {
            "ok": False, "opened": False, "again": True, "why": words.SHOW_SCREEN_NOT_HERE}
        if got["ok"]:
            lines += [words.SHOW_OPENED_SCREEN.format(name=p.name, screen=screen, n=got["n"], of=got["of"]),
                      words.SHOW_LOCKED if got["locked"] else words.SHOW_AT.format(**{k: got[k] for k in "xywh"})]
        elif screen:
            lines.append(words.PAGE_NOT_PLACED.format(screen=screen, why=got["why"]))
        if got.get("again"):                  # nothing opened, the screen there or none named: the box's opener
            why = await asyncio.to_thread(page.open_on_screen, page.opener(self.conf), target)
            lines.append(words.SHOW_NOT_OPENED.format(name=p.name, why=why) if why else words.SHOW_OPENED.format(name=p.name))
            got["opened"] = not why
        log.info("show: room %s, %s, %s", room, p.name, "; ".join(lines)[:200])
        if p.suffix.lower() in render.PAGE and (got["ok"] or got["opened"]):     # a page on a screen: was a picture of it made?
            png = p.with_name(f"{p.stem}.png")
            fresh = png.is_file() and png.stat().st_mtime >= p.stat().st_mtime
            log.info("show page: room %s, %s, picture beside it: %s", room, p.name, "yes" if fresh else "no")
        return {"ok": True, "line": "; ".join(lines)} if got["ok"] or got["opened"] else {"ok": False, "error": "; ".join(lines)}

    async def tool_transcribe(self, room: str, path: str, owner_yes: bool = False, said: str = "") -> dict[str, Any]:
        """The `transcribe` tool: an audio file from the calling room's own folders (may_send's rule; its inbox holds what
        was sent) made text off the loop (transcribe.run) on the install's one OpenAI key, with who talks when on the Meta
        key and how each line was said on the Gemini key when they are there, each paid call a spend row."""
        p = Path(path).expanduser().resolve()
        if room not in self.rooms or not self.may_send(room, p):
            return {"ok": False, "error": f"{p.name} is outside this room's folders; transcribe reads the files sent to it"}
        owner_yes = await asyncio.to_thread(self.said_yes, room, owner_yes, said)
        if (at := self.held_file(room, p)) is None:   # not audio: ffmpeg says so before anything is paid
            return {"ok": False, "error": f"there is no file {p.name} in this room's folders"}
        whole, paid = uncapped(self.budgets), list[float]()     # [limits] uncapped: no money gate, the cost in the result instead
        told = self.told_cost(room)                   # a room with people: no `usd` in the result, no figure in the gate's words
        with at:                                      # its folder held for the whole run: the read and the transcript's write
            r = await asyncio.to_thread(transcribe.run, at.path / p.name, self.memory.embeddings_key, self.private / transcribe.GROQ_KEY,
                                        self.booker(room, "transcribe", paid), owner_yes or whole, self.private / transcribe.META_KEY,
                                        self.private / transcribe.GEMINI_KEY, scratch=self.state / "rooms" / room, into=at, figures=told)
        r = {**r, "usd": round(sum(paid), 4)} if whole and told else r
        log.info("transcribe: %s, %s", room, f"{r['segments']} segments, {r['uncertain']} uncertain" if r["ok"] else r["error"][:160])
        return r

    async def tool_picture(self, room: str, prompt: str, file: str = "", model: str = "", made: str | None = None) -> dict[str, Any]:
        """The `picture` tool: a picture made from `prompt`, or `file` edited (a picture of the calling room's work folder, one
        sent to it among them), by the box's own image tool, run here off the loop and never in the room's shell
        (pictures.lend: OpenClaw, on the providers and keys it holds), into the room's work/pictures/, then posted in the room
        by the send tool's own path under the calling session's comparison (`made`). A room whose switch is off
        (makes_pictures) is refused. Each run's spend row is written before it starts, and a row not written stops it there
        (no row, no call); the row is set to what came back after. A run that made none is said in the room in one line."""
        if not self.makes_pictures(room):                     # pictures = false, or a room with people whose table says no true
            return {"ok": False, "error": words.PICTURE_OFF}
        if room not in self.rooms:
            return {"ok": False, "error": words.PICTURE_NO_ROOM}
        if not prompt.strip():
            return {"ok": False, "error": words.PICTURE_NO_PROMPT}
        want, own = model.strip() or pictures.MODEL, self.state / "rooms" / room
        if not pictures.MODEL_NAME.fullmatch(want) or prompt.startswith("-"):    # no value of the room's is read as the tool's own flag
            return {"ok": False, "error": words.PICTURE_BAD_VALUE}
        p = Path(file).expanduser().resolve() if file.strip() else None
        if p is not None and not (p.is_relative_to((own / "work").resolve()) and self.may_send(room, p)):
            return {"ok": False, "error": words.PICTURE_NOT_HERE.format(name=p.name)}      # its work folder alone: never its layer
        if (at := self.held_file(room, p) if p is not None else None) is None and p is not None:
            return {"ok": False, "error": words.PICTURE_NO_FILE.format(name=p.name)}
        how, unpriced = "edit" if p else "generate", words.PICTURE_NO_PRICE
        with at or contextlib.nullcontext():
            try:                                              # no row, no call: nothing spends unseen
                row = self.ledger.spend(room=room, tool="picture", engine=want, note=words.PICTURE_ROW.format(
                    how=how, size=0, what=words.PICTURE_ASKED, price=unpriced))
            except Exception as e:
                log.warning("picture: %s, no spend row could be written, so no run: %s", room, e)
                return await self.picture_not_made(room, made, want, words.PICTURE_NO_ROW)
            try:                   # made and held from the room's own folder (nolink): a link on the way refused, never followed
                with nolink.Folder(own, "work", pictures.MADE) as into:
                    r = await asyncio.to_thread(pictures.lend, prompt, want, own, into, at, p.name if p else "")
            except OSError as e:
                r = {"ok": False, "how": how, "model": want, "name": "", "size": 0, "usd": None, "error": e.strerror or str(e)}
        note = words.PICTURE_ROW.format(how=how, size=r["size"], what="ok" if r["ok"] else words.line(r["error"], 80),
                                        price=unpriced if r["usd"] is None else words.PICTURE_PRICE.format(usd=r["usd"]))
        try:
            self.ledger.spend(row, engine=r["model"], usd=r["usd"], note=note)
        except Exception as e:                                # its row from before the run stays: the call is on file
            log.warning("picture: %s, its spend row %d was not set (%s): %s", room, row, note, e)
        log.info("picture: %s, %s on %s, %s", room, how, r["model"], f"{r['name']}, {r['size']} bytes" if r["ok"] else r["error"][:160])
        if not r["ok"]:
            return await self.picture_not_made(room, made, r["model"], r["error"])
        path = own / "work" / pictures.MADE / r["name"]
        sent = await self.tool_send(room, "", str(path), room, made)     # the room's own send path, its comparison with it
        return ({"ok": True, "file": str(path), "model": r["model"], "message_ids": sent["message_ids"],
                 "next": words.PICTURE_POSTED.format(model=r["model"])} if sent["ok"] else {**sent, "file": str(path)})

    async def picture_not_made(self, room: str, made: str | None, model: str, why: str) -> dict[str, Any]:
        """A `picture` call that made none, said in its room in one line of Yerk's own, under the calling session's comparison
        as the send tool's refusal is (none posted where who it was made for cannot be known), and in the tool's answer."""
        said = f"{words.NOT_DONE} {words.PICTURE_NOT_MADE.format(model=model, why=why)}"
        if made is not None:
            ch = self.channels[room]
            if (check := getattr(ch, "post_check", None)) is not None:
                check(room, key := f"x{uuid.uuid4().hex[:11]}-notice", self.rooms[room].fits_kept(made))
                await ch.notify(room, said, key=key)
            else:
                await ch.notify(room, said)
        return {"ok": False, "error": said, "told": made is not None}

    async def tool_render(self, room: str, path: str, width: int = render.WIDTH[2], scale: int = render.SCALE[2]) -> dict[str, Any]:
        """The `render` tool: a document from the calling room's own folders (may_send's rule, as transcribe's) made a PDF
        beside it by LibreOffice off the loop (render.run), one at a time across rooms, and its pages counted; a PDF's
        pages counted alone; a .tex compiled by LaTeX in its sandbox, from the room's work folder only, since its folder is
        what the sandbox shows and the layer can be the private folder itself; a page (.html, .htm) drawn as a picture
        `width` CSS pixels wide at `scale`, by the [render] chromium in its sandbox, from the work folder only for the
        same reason. Free: no spend row."""
        p = Path(path).expanduser().resolve()
        if room not in self.rooms or not self.may_send(room, p):
            return {"ok": False, "error": words.RENDER_NOT_HERE.format(name=p.name)}
        if not p.is_file():
            return {"ok": False, "error": words.RENDER_NO_FILE.format(name=p.name)}
        if (kind := p.suffix.lower()) in (".tex", *render.PAGE) and not p.is_relative_to((self.state / "rooms" / room / "work").resolve()):
            return {"ok": False, "error": (words.RENDER_TEX_NOT_WORK if kind == ".tex" else words.RENDER_PAGE_NOT_WORK).format(name=p.name)}
        conf = self.conf.get("render")                    # [render] chromium: the browser a page is drawn by, else found
        setting = str(conf.get("chromium") or "") if isinstance(conf, dict) else ""
        r = await asyncio.to_thread(render.run, p, self.state, width, scale, setting)
        said = (r["error"][:160] if not r["ok"] else f"{p.name}, picture {r['width']}x{r['height']} px in {r['seconds']} s" if "png" in r
                else f"{p.name}, {r['pages']} page(s)" + (f" in {r['seconds']} s" if "seconds" in r else ""))
        log.info("render: %s, %s", room, said)
        return r

    async def tool_watch(self, room: str, url: str, frames: int = watch.FRAMES, owner_yes: bool = False, path: str = "",
                         said: str = "") -> dict[str, Any]:
        """The `watch` tool: a video in a post pulled from its link by yt-dlp into the calling room's work folder off the loop
        (watch.run), one download at a time across rooms, its frames taken and its transcript the page's own captions, else
        its sound transcribed as transcribe's is, on the same keys and gate, each paid call a spend row under `watch`; a post
        pulled before is neither pulled nor paid again. With `path`, a video file from the room's own folders (may_send's
        rule, as transcribe's) watched where it is (watch.run_file): nothing pulled, its frames and transcript the same way. A
        Discord message's link (watch.message): its first video saved to the inbox by the room's adapter (pull), then as `path`.
        Where the owner's switch is on (moves), the video is also read for what moves in it (motion.read), a spend row under `watch`."""
        if room not in self.rooms:
            return {"ok": False, "error": words.WATCH_NO_ROOM.format(room=room)}
        owner_yes = await asyncio.to_thread(self.said_yes, room, owner_yes, said)
        p = Path(path).expanduser().resolve() if path.strip() else None
        if p and url.strip():
            return {"ok": False, "error": words.WATCH_BOTH}
        if p and not self.may_send(room, p):
            return {"ok": False, "error": words.WATCH_NOT_HERE.format(name=p.name)}
        if not p and not watch.is_link(url):
            return {"ok": False, "error": words.WATCH_NOT_LINK.format(given=words.no_paths(url.strip())[:120])}
        more, at = "", None if p else watch.message(url)
        if at:
            if (pull := getattr(self.channels.get(room), "pull", None)) is None:
                return {"ok": False, "error": words.WATCH_NO_DISCORD}
            try:
                p, more = await pull(room, *at, self.owner(room))
            except watch.Failed as e:
                return {"ok": False, "error": str(e)}

        told = self.told_cost(room)                        # a room with people: no figure in the gate's words, as transcribe's

        def hear(video: Path, at: nolink.Folder) -> dict[str, Any]:
            return transcribe.run(video, self.memory.embeddings_key, self.private / transcribe.GROQ_KEY, self.booker(room, "watch"),
                                  owner_yes, self.private / transcribe.META_KEY, self.private / transcribe.GEMINI_KEY, scratch=home, into=at,
                                  figures=told)
        home = self.state / "rooms" / room                 # its folders held from here, the room's own (nolink)
        see = functools.partial(motion.read, key=self.private / transcribe.GEMINI_KEY, book=self.booker(room, "watch")) if self.moves(room) else None
        root = home / "work" / watch.FOLDER
        own = self.held_file(room, p) if p else None         # the file's folder held for the whole call, its kind read through it
        if p and own is None:
            return {"ok": False, "error": words.WATCH_NO_FILE.format(name=p.name)}
        with own or contextlib.nullcontext():
            r, took = await (asyncio.to_thread(watch.run_file, p, frames, root, hear, home, own, see) if p else
                             asyncio.to_thread(watch.run, url, frames, root, hear, home, see))
        r = {**r, "note": "; ".join(x for x in (r["note"], more) if x)} if more and r["ok"] else r
        if r.pop("shut", False):              # an Instagram post shut to a logged-out reader: the way, by the room's own tools
            r["error"] = words.WATCH_SHUT.format(why=r["error"], way=words.WATCH_SHUT_BROWSER if watch.browses(self.room_confs[room])
                                                 else words.WATCH_SHUT_NO_BROWSER)
        how = "a file of the room's" if p else "pulled before" if r.get("reused") else f"pulled in {took:.1f} s" if r.get("video") else "not pulled"
        said = (f"{r['slug']}, {r['seconds']} s, {len(r['frames'])} frame(s), {r['source'] or 'no'} transcript, {how}"
                + (", its movement read" if r.get("motion") else "") if r["ok"] else r["error"][:160])
        log.info("watch: %s, %s", room, said)
        return r

    async def tool_transcripts(self, room: str, url: str, links: list[str], owner_yes: bool = False, most: int = 0,
                               path: str = "", said: str = "") -> dict[str, Any]:
        """The `transcripts` tool: a profile's videos listed off the loop now (transcripts.listing; `links` in its place, a
        list of video links, or `path`, a file of them in the room's own folders by may_send's rule, transcripts.from_file),
        the most the run can cost said and held past transcribe's US$1 gate for the owner's yes, and the run started on the
        loop as a task (transcripts.run off it): one run a room at a time, each paid chunk a spend row under transcripts, and
        at its end one harness turn in the room, alone, with what it made (words.TRANSCRIPTS_DONE). An Instagram profile,
        listed to a signed-in reader only, is said with the way past it: the room's browser add-on's reels action when it
        has one (watch.browses), which saves the profile's reel links for `path`, else `links`. The owner's saved accounts
        (signin.accounts) list and read in an owner's room alone, as logins are its alone: a person's room reads logged out.
        Its turn goes only to a session made for who the calling session was made for (Workers.calling, read here, once), and a
        call while it runs is told its name and count only so (TRANSCRIPTS_BUSY_HELD otherwise, the room still busy)."""
        if room not in self.rooms:
            return {"ok": False, "error": words.WATCH_NO_ROOM.format(room=room)}
        owner_yes = await asyncio.to_thread(self.said_yes, room, owner_yes, said)
        made = self.workers.calling(room)
        p = Path(path).expanduser().resolve() if path.strip() else None
        if sum(map(bool, (url.strip(), links, p))) > 1:
            return {"ok": False, "error": words.TRANSCRIPTS_BOTH}
        if p and not self.may_send(room, p):
            return {"ok": False, "error": words.TRANSCRIPTS_NOT_HERE.format(name=p.name)}
        if p and not p.is_file():
            return {"ok": False, "error": words.TRANSCRIPTS_NO_FILE.format(name=p.name)}
        if (busy := self.transcribing.get(room)) is not None:      # one run a room; its name and count only to who started it
            had = busy[2] if len(busy) > 2 else ""                 # none kept: the owner's, as an unstamped session is read
            if not (answers(had, made) and answers(had, self.workers.answering(room))):
                return {"ok": False, "error": words.TRANSCRIPTS_BUSY_HELD}
            return {"ok": False, "error": (words.TRANSCRIPTS_LISTING if busy[1] < 0 else words.TRANSCRIPTS_RUNNING).format(name=busy[0], n=busy[1])}
        most = max(1, min(transcripts.MOST, int(most) or transcripts.MOST))
        if p:
            if (at := self.held_file(room, p)) is None:       # its folder held from the room's own: the list read through it alone
                return {"ok": False, "error": words.TRANSCRIPTS_NO_FILE.format(name=p.name)}
            self.transcribing[room] = (p.name, -1, made)       # claimed before the read's await, as a listing below is
            try:
                with at:
                    got: dict[str, Any] = await asyncio.to_thread(transcripts.from_file, p, most, at)
            except OSError as e:
                return {"ok": False, "error": words.TRANSCRIPTS_NOT_LISTED.format(why=words.no_paths(str(e))[:160] or words.WATCH_NO_WHY)}
            finally:
                self.transcribing.pop(room, None)
        elif links:
            given = [x.strip() for x in links if watch.is_link(str(x))]
            if not given:
                return {"ok": False, "error": words.TRANSCRIPTS_NO_LINKS}
            got = {"ok": True, "name": f"links-{hashlib.sha1(' '.join(given).encode()).hexdigest()[:10]}", "videos": [
                {"id": watch.slug(x), "url": x, "title": "", "seconds": None} for x in dict.fromkeys(given)][:most]}
        elif not watch.is_link(url):
            return {"ok": False, "error": words.WATCH_NOT_LINK.format(given=words.no_paths(url.strip())[:120])}
        else:
            self.transcribing[room] = (url.strip()[:200], -1, made)    # claimed before the listing's await (-1: listing): a second call is refused
            try:
                got = await asyncio.to_thread(transcripts.listing, url.strip(), most, signin.accounts(self.private) if self.owner(room) else {})
            finally:
                self.transcribing.pop(room, None)
        if got.pop("shut", False):                     # an Instagram profile: the way past it, by the room's own tools
            got["error"] = words.TRANSCRIPTS_INSTAGRAM.format(way=words.TRANSCRIPTS_INSTAGRAM_BROWSER if watch.browses(self.room_confs[room])
                                                              else words.TRANSCRIPTS_INSTAGRAM_NO_BROWSER)
        if not got["ok"]:
            log.info("transcripts: %s, %s", room, got["error"][:160])
            return got
        try:                                           # held from the room's own folder until its run ends (transcripts_run)
            into = watch.held(self.state / "rooms" / room / "work" / transcripts.FOLDER, got["name"], self.state / "rooms" / room)
        except watch.Failed as e:
            return {"ok": False, "error": str(e)}
        folder = into.real
        groq, openai, deep = self.private / transcribe.GROQ_KEY, self.memory.embeddings_key, self.private / transcribe.DEEPINFRA_KEY
        name = transcripts.engine(groq, openai, deep)[0]
        todo = [v for v in got["videos"] if not watch.regular(into, f"{v['id']}.txt")]
        usd, minutes = transcripts.estimate(todo, name), round(sum(v["seconds"] or transcripts.GUESS for v in todo) / 60)
        engine = f"{name}/{transcribe.PASSES[name][1]}" if name else words.TRANSCRIPTS_NO_ENGINE    # its host too, as its spend rows say
        told = self.told_cost(room)                    # a room with people: no figure in the gate's words or the started answer
        if usd > transcribe.GATE_USD and not (owner_yes or uncapped(self.budgets)):
            into.close()
            return {"ok": False, "error": (words.TRANSCRIPTS_OVER_GATE if told else words.TRANSCRIPTS_OVER_GATE_PEOPLE).format(
                n=len(todo), minutes=minutes, usd=usd, engine=engine)}
        self.transcribing[room] = (got["name"], len(todo), made)
        line = float("inf") if owner_yes or uncapped(self.budgets) else transcribe.GATE_USD     # the run books no more than it was let
        said = words.TRANSCRIPTS_FILE.format(n=len(got["videos"]), name=p.name) if p else words.TRANSCRIPTS_LINKS.format(n=len(got["videos"]))
        task = asyncio.get_running_loop().create_task(self.transcripts_run(room, url.strip() or said, got, into, line, made))
        self.later.add(task)
        task.add_done_callback(self.later.discard)
        log.info("transcripts: %s, %s, %d videos (%d to do), up to US$%.2f", room, got["name"], len(got["videos"]), len(todo), usd)
        held = signin.accounts(self.private) if self.owner(room) else {}     # read signed in: one at a time, its least time said
        paced = {s: sum(signin.site(v["url"]) == s for v in todo) for s in sorted({signin.site(v["url"]) for v in todo} & set(held))}
        signed = words.TRANSCRIPTS_SIGNED.format(sites=", ".join(paced), low=signin.APART[0], high=signin.APART[1], took=words.span(
            signin.APART[0] * max(0, max(paced.values()) - 1))) if paced else ""
        took = transcripts.paced([v for v in todo if signin.site(v["url"]) not in held])    # a paced site's least, read signed out
        return {"ok": True, "videos": len(got["videos"]), "to_do": len(todo), **({"most_usd": round(usd, 2)} if told else {}), "folder": str(folder),
                "line": (words.TRANSCRIPTS_STARTED if told else words.TRANSCRIPTS_STARTED_PEOPLE).format(
                    n=len(got["videos"]), name=got["name"], before=len(got["videos"]) - len(todo), usd=usd, engine=engine, signed=signed,
                    folder=folder, paced=words.TRANSCRIPTS_PACED.format(took=words.span(took)) if took else "")}

    async def transcripts_run(self, room: str, url: str, got: dict[str, Any], into: nolink.Folder, line: float, made: str) -> None:
        """The run off the loop, then its one turn in the room (a run that broke says why in its turn); the room is free
        for its next run either way. The turn carries `made` (who the calling session was made for) and goes only to a session
        made for it; when the room answers others by then, its own held line alone (TRANSCRIPTS_HELD). The profile's folder
        `into`, held from the room's own folder by the tool: the run writes in it by its /proc path, the answer names the real one."""
        try:
            r = into.named(await asyncio.to_thread(transcripts.run, url, got["videos"], into.proc(), self.private / transcribe.GROQ_KEY,
                                                   self.memory.embeddings_key, self.booker(room, "transcripts"), self.stopping, line,
                                                   signin.accounts(self.private) if self.owner(room) else {},     # an owner's room's alone
                                                   deepinfra_key=self.private / transcribe.DEEPINFRA_KEY))
        except Exception as e:                           # the room hears of it, never a run that ends unsaid
            log.exception("transcripts: %s, %s broke", room, got["name"])
            r = {"ok": False, "error": words.line(str(e) or type(e).__name__, 160)}
        finally:
            self.transcribing.pop(room, None)
            into.close()
        told = self.told_cost(room)                      # its turn, as the room answers when it ends: a room with people's, no figure
        if r["ok"]:
            fails, (why, most) = r["failed"], transcripts.most_failed(r["failed"])
            why = (words.TRANSCRIPTS_MOST if len(fails) > 1 else words.TRANSCRIPTS_ONLY).format(n=most, why=why) if fails else ""
            text = (words.TRANSCRIPTS_DONE if told else words.TRANSCRIPTS_DONE_PEOPLE).format(
                name=got["name"], got=r["captions"] + r["heard"] + r["before"], n=r["videos"], captions=r["captions"], heard=r["heard"],
                before=r["before"], failed=len(fails), why=why, speed=f"{r['speed']:g}",
                wall=words.TRANSCRIPTS_WALL.format(why=r["wall"], left=r["left"], s="" if r["left"] == 1 else "s") if r["wall"] else "",
                check=words.TRANSCRIPTS_SINCE.format(check=r["check"]) if r["check"] else "", usd=r["usd"], engine=r["engine"] or words.TRANSCRIPTS_NO_ENGINE,
                all=transcripts.ALL, folder=r["folder"])
        else:
            text = words.TRANSCRIPTS_BROKE.format(name=got["name"], why=r["error"])
        text = text if told else text.replace(words.TRANSCRIPTS_AT_LINE, words.TRANSCRIPTS_AT_LINE_PEOPLE)
        log.info("transcripts: %s, %s", room, text[:200])
        if held := made != self.workers.answering(room):
            text = words.TRANSCRIPTS_HELD
        mid = f"transcripts-{int(time.time() * 1000)}"
        self.ledger.inbound_add(mid, room, "transcripts", HARNESS, len(text))
        self.workers.ask(room, Inbound(mid, HARNESS, text, cap=self.workers.conf.relay_reply, alone=True, made="" if held else made,
                                       held=words.TRANSCRIPTS_HELD, card=held))

    async def tool_ask(self, room: str, text: str, channel: str = "") -> dict[str, Any]:
        """The `ask` tool (need 179): the calling room's ask posted to the other assistant in the channel it watches by its
        adapter (DiscordChannel.ask), whose hold there brings the answer back as a turn of its own; a room that watches none
        hands it over by the box's own command (need 194, hand). The owner's rooms only (spec_for leaves it off every other
        room's allow too), since that assistant acts as the owner; the words meet the rules a send's do first (turned_back).
        With `channel` (need 204), a note in another of that assistant's own channels, the one the owner names (ask_there).
        Free: no spend row."""
        if room not in self.rooms:
            return {"ok": False, "error": words.ASK_NO_ROOM}
        if not self.owner(room):
            log.warning("ask: room %s is not an owner room; its ask was refused", room)
            return {"ok": False, "error": words.ASK_OWNER_ONLY}
        if channel.strip():
            return await self.ask_there(room, text.strip(), channel.strip())
        if not self.room_confs[room].get("watch"):
            return await self.hand(room, text.strip())
        if not (text := text.strip()):
            return {"ok": False, "error": words.ASK_NOTHING}
        if (ask := getattr(self.channels.get(room), "ask", None)) is None:
            return {"ok": False, "error": words.WATCH_NO_DISCORD}
        if bounce := await self.turned_back(room, room, text, tool="ask"):
            return {"ok": False, "error": bounce}
        try:
            r = await ask(room, text)
        except watch.Failed as e:
            log.info("ask: %s, %s", room, str(e)[:160])
            return {"ok": False, "error": str(e)}
        log.info("ask: %s asked %s in #%s, message %s", room, r["asked"], r["channel"], r["message"])
        return {"ok": True, **r, "next": words.ASK_NEXT.format(who=r["asked"])}

    async def ask_there(self, room: str, text: str, channel: str) -> dict[str, Any]:
        """`ask` with a `channel` (need 204): the room's note posted in another of the other assistant's own channels, the one
        the owner names, by its adapter (DiscordChannel.note), the words meeting the rules a send's do first (turned_back); held
        for the owner's word by default as a send to another room is (gates' ask-elsewhere), since others may read that
        channel, and refused at the gate before any hold where it could not go (ask_refusal). Its answer stays there, where the
        owner reads it, so the turn goes on. Free: no spend row."""
        if not text:
            return {"ok": False, "error": words.ASK_NOTHING}
        if (note := getattr(self.channels.get(room), "note", None)) is None:
            return {"ok": False, "error": words.WATCH_NO_DISCORD}
        if bounce := await self.turned_back(room, room, text, tool="ask"):
            return {"ok": False, "error": bounce}
        try:
            r = await note(room, text, channel)
        except watch.Failed as e:
            log.info("ask: %s, its note not posted: %s", room, str(e)[:160])
            return {"ok": False, "error": str(e)}
        log.info("ask: %s left %s a note in #%s, message %s", room, r["asked"], r["channel"], r["message"])
        return {"ok": True, **r, "next": words.ASK_THERE_NEXT.format(who=r["asked"], channel=r["channel"])}

    async def ask_refusal(self, room: str, payload: dict[str, Any]) -> str:
        """Why an `ask` call that names a `channel` cannot go, "" when it can or is no such call: asked at the gate before any
        hold (the adapter's own look, DiscordChannel.elsewhere, on the loop: the hook's pre_tool runs in a thread), so the owner
        is never asked to approve a note that would not go, and again by the tool when it runs. The look waits ASK_LOOK_WAIT at
        most, inside the wait of the gate's curl (hooks.GATE_WAIT): a slow one is refused here in words before Claude Code gives
        up on the call, never held after it has."""
        ti = dict(payload.get("tool_input") or {})
        if str(payload.get("tool_name") or "") != "mcp__yerk__ask" or not (given := str(ti.get("channel") or "").strip()):
            return ""
        if not self.owner(room):
            return words.ASK_OWNER_ONLY
        if not str(ti.get("text") or "").strip():
            return words.ASK_NOTHING
        if (look := getattr(self.channels.get(room), "elsewhere", None)) is None:
            return words.WATCH_NO_DISCORD
        try:
            await asyncio.wait_for(look(room, given), ASK_LOOK_WAIT)
        except watch.Failed as e:
            return str(e)
        except Exception as e:                           # a look that broke or took too long: refused, never held, the hook alive
            log.warning("ask: room %s, the look at the channel its ask names failed: %s", room, type(e).__name__)
            return words.ASK_DOWN
        return ""

    async def hand(self, room: str, text: str) -> dict[str, Any]:
        """`ask` from an owner room that watches no channel: the box's hand command (handoff.command, [watch] hand else an
        owner room's add-on's assistant.json) is given the ask, with the room it came from, in a unit of its own (handed); one
        ask a room at a time, across a restart too (hand_busy), its slot read before the words' check and again after it, then
        taken. Its row (<mid>.t, channel ask) is written as it is handed, open, made for who the calling session was made for,
        its note naming who has it, and what is kept of it goes in state/asks (handoff.begin): a restart in its wait loses
        nothing (rehand). Refused in words with no command named."""
        cmd = handoff.command(dict(self.conf.get("watch") or {}).get("hand"), self.owner_servers(), self.state)
        who = str(self.room_confs[room].get("watch_assistant") or words.OTHER_ASSISTANT)
        if not cmd:
            return {"ok": False, "error": words.ASK_NO_WATCH}
        if not text:
            return {"ok": False, "error": words.ASK_NOTHING}
        if self.hand_busy(room):
            return {"ok": False, "error": words.HAND_WAITING.format(who=who)}
        if bounce := await self.turned_back(room, room, text, tool="ask"):
            return {"ok": False, "error": bounce}
        if self.hand_busy(room):                         # a call made at once, which took the slot while this one's check ran
            return {"ok": False, "error": words.HAND_WAITING.format(who=who)}
        self.handing.add(room)
        at = datetime.now(ZoneInfo(str(self.room_confs[room].get("timezone") or "UTC")))
        mid, made = f"ask-{int(time.time() * 1000)}", self.workers.calling(room)
        self.daily.capture(room, mid, HARNESS, text)
        try:
            argv = handoff.begin(cmd, self.state / "asks", mid, words.HAND_NOTE.format(text=text, room=room),
                                 {"who": who, "at": at.isoformat(), "text": text, "made": made, "started": time.time()}, handoff.WAIT)
            self.ledger.inbound_add(f"{mid}.t", room, "ask", HARNESS, len(text), audience=made)
            self.ledger.inbound_set(f"{mid}.t", note=f"{handoff.OUT}{who}")
        except Exception:
            self.handing.discard(room)
            raise
        task = asyncio.get_running_loop().create_task(self.handed(room, mid, argv))
        self.later.add(task)
        task.add_done_callback(self.later.discard)
        log.info("ask: %s handed its ask to %s by the box's command (%s)", room, who, Path(cmd[0]).name)
        return {"ok": True, "asked": who, "message": mid, "waits": words.span(handoff.WAIT), "next": words.ASK_NEXT.format(who=who)}

    def hand_busy(self, room: str) -> bool:
        """Whether `room` has an ask whose answer is still out: its slot here, or an open ask row whose note still names who has
        it (one a restart left, watched again or not yet read back, counts as well: one ask a room at a time holds across it)."""
        return room in self.handing or any(r["channel"] == "ask" and str(r.get("note") or "").startswith(handoff.OUT)
                                           for r in self.ledger.inbound_open(room))

    async def handed(self, room: str, mid: str, argv: list[str] | None = None) -> None:
        """A hand in flight, watched on the loop with no thread, so a stop never waits on it: its unit started when `argv` is
        given (yerk-hand-<mid>, which a restart of yerkd never ends), then its answer file looked for every handoff.EVERY s
        until it is there or handoff.WAIT from the ask has passed, and its unit every handoff.LOOK s: one that no longer runs wrote
        its answer before it ended, so the file is read once more and, with none, the hand is gone ("gone"); a list that cannot be
        read says nothing. Then its one turn in the room (hand_tell). A stop leaves it as it stands, for the next start (rehand)."""
        folder, r = self.state / "asks", None
        try:
            if argv is not None and (err := await self.hands.start(f"{handoff.UNIT}{mid}", argv, handoff.WAIT + 60)):
                r = {"ok": False, "error": words.line(words.no_paths(err), 160)}
            since, looked = float(handoff.kept(folder, mid).get("started") or time.time()), time.monotonic()
            while r is None and (r := handoff.read(folder, mid)) is None:
                if time.time() > since + handoff.WAIT + 30:
                    r = {"ok": False, "late": True, "error": ""}
                elif time.monotonic() - looked >= handoff.LOOK:
                    units, looked = await self.hands.running(), time.monotonic()
                    if units is not None and f"{handoff.UNIT}{mid}" not in units:
                        r = handoff.read(folder, mid) or {"ok": False, "gone": True, "error": ""}
                else:
                    await asyncio.sleep(handoff.EVERY)
        except Exception as e:                           # the room hears of it, never an ask that ends unsaid
            log.exception("ask: %s, the hand command broke", room)
            r = {"ok": False, "error": words.line(str(e) or type(e).__name__, 160)}
        finally:
            self.handing.discard(room)
        self.hand_tell(room, mid, r)

    def hand_tell(self, room: str, mid: str, r: dict[str, Any] | None) -> None:
        """The hand's one turn in its room, alone: the ask's own line (HANDED) and the answer, or that none came within
        handoff.WAIT, that it ended with none (HAND_GONE), or why it did not reach that assistant (`r`); with `r` None, that a
        restart cut it before its answer came back (HAND_CUT), its row ended as it is asked, so it is told once. A line told
        already (kept, a restart before its turn answered) is told as it was. The line is kept with the ask until that turn
        ends, its files removed then; the answer filed in the day log as another assistant's is. Only to a session made for who
        the calling session was made for: else HAND_CUT_HELD for one a restart cut, HAND_HELD for any other."""
        folder, row = self.state / "asks", self.ledger.inbound_get(f"{mid}.t") or {}
        kept = handoff.kept(folder, mid)
        who, made = str(kept.get("who") or words.OTHER_ASSISTANT), str(kept.get("made") or row.get("audience") or "")
        tz = ZoneInfo(str(self.room_confs.get(room, {}).get("timezone") or "UTC"))
        at = datetime.fromisoformat(kept["at"]) if kept.get("at") else datetime.fromtimestamp(float(row.get("received") or 0), tz)
        cut = r is None and not kept.get("told")
        if kept.get("told"):
            line = str(kept["told"])
        elif r is None:
            line = words.HAND_CUT.format(who=who, at=at.strftime("%H:%M"))
        else:
            if r["ok"]:
                said = words.HAND_ANSWERED.format(who=who, text=r["answer"]) if r["answer"] else words.HAND_SILENT.format(who=who)
                if r["answer"]:
                    self.daily.capture(room, f"{mid}.a", memory.ASSISTANT, r["answer"])
            elif r.get("late"):
                said = words.HAND_UNANSWERED.format(who=who, wait=words.span(handoff.WAIT))
            elif r.get("gone"):
                said = words.HAND_GONE.format(who=who)
            else:
                said = words.HAND_FAILED.format(who=who, why=r["error"])
            line = f"{words.HANDED.format(who=who, at=at.strftime('%H:%M'), text=kept.get('text') or '')}\n{said}"
        log.info("ask: %s, %s", room, line.split("\n")[-1][:200])
        handoff.write(handoff.files(folder, mid)[2], json.dumps({**kept, "told": line}))
        with contextlib.suppress(OSError):
            handoff.files(folder, mid)[0].unlink()       # its note: the command has it no more
        self.ledger.inbound_set(f"{mid}.t", **({"state": "abandoned", "note": "cut by a restart before its answer came back; told so"}
                                               if cut else {"note": f"told in its room ({who})"}))
        held, instead = made != self.workers.answering(room), words.HAND_CUT_HELD if cut else words.HAND_HELD
        self.workers.ask(room, Inbound(f"{mid}.t", HARNESS, instead if held else line, cap=self.workers.conf.relay_reply,
                                       alone=True, made="" if held else made, held=instead, card=held,
                                       then=lambda *_: handoff.end(folder, mid)))

    async def rehand(self, room: str) -> None:
        """Each ask of `room` a restart left open (an ask row from before this start), once, when the room's channel has been
        recovered (the channel's room_back): one whose line its room was told and whose turn never answered: its reply in the
        room, answered; asked twice already, abandoned; else told again. One whose answer its unit wrote meanwhile: told as it
        would have been. One whose unit still runs (or with the list unreadable): watched again, its slot held, told when it
        ends or once handoff.WAIT from the ask has passed. Else HAND_CUT, once. A file of state/asks no open row names goes."""
        folder, looked = self.state / "asks", False
        units: set[str] | None = set()
        for r in self.ledger.inbound_open(room):
            mid = str(r["message_id"]).removesuffix(".t")
            if r["channel"] != "ask" or float(r["received"] or 0) >= self.since:
                continue
            if handoff.kept(folder, mid).get("told"):
                if posted := self.ledger.delivered_for(str(r["message_id"])):
                    self.ledger.inbound_set(str(r["message_id"]), state="answered", answered=time.time(), reply_ids=",".join(posted),
                                            note="its reply was found delivered after a restart")
                elif int(r["attempts"] or 0) >= 2:
                    self.ledger.inbound_set(str(r["message_id"]), state="abandoned", note="redelivered once already")
                else:
                    self.hand_tell(room, mid, None)
                continue
            if (got := handoff.read(folder, mid)) is not None:
                self.hand_tell(room, mid, got)
                continue
            if not looked:
                units, looked = await self.hands.running(), True
            if units is None or f"{handoff.UNIT}{mid}" in units:
                self.handing.add(room)
                task = asyncio.get_running_loop().create_task(self.handed(room, mid))
                self.later.add(task)
                task.add_done_callback(self.later.discard)
                log.info("ask: %s, its ask %s watched again after a restart", room, mid)
            else:
                self.hand_tell(room, mid, None)
        names = {str(r["message_id"]).removesuffix(".t") for r in self.ledger.inbound_open() if r["channel"] == "ask"}
        for f in folder.glob("ask-*") if folder.is_dir() else ():
            if f.name.split(".")[0] not in names:
                with contextlib.suppress(OSError):
                    f.unlink()

    async def tool_attachments(self, room: str, message: str, name: str) -> dict[str, Any]:
        """The `attachments` tool: the files an earlier Discord message carries saved again to the calling room's inbox by its
        adapter's bot (files), so a room posts again, reads or attaches a file whose copy is gone (its outbox copy swept): the
        message by its id (the room's own channel, then the one it watches) or its link (watch.message), or with `name` alone
        the newest message this room posted a file of that name in (Ledger.posted). Free: no spend row."""
        if room not in self.rooms:
            return {"ok": False, "error": words.ATTACH_NO_ROOM.format(room=room)}
        given, name = message.strip(), name.strip()
        at = watch.message(given) or ((None, int(given)) if re.fullmatch(r"\d{1,20}", given) else None)
        if not given and not name:
            return {"ok": False, "error": words.ATTACH_NOTHING}
        if given and at is None:
            return {"ok": False, "error": words.ATTACH_NOT_MESSAGE.format(given=words.no_paths(given)[:120])}
        if (files := getattr(self.channels.get(room), "files", None)) is None:
            return {"ok": False, "error": words.WATCH_NO_DISCORD}
        try:
            mid, kept, big = await files(room, at, name, self.owner(room))
        except watch.Failed as e:
            log.info("attachments: %s, %s", room, str(e)[:160])
            return {"ok": False, "error": str(e)}
        saved = [{k: f[k] for k in ("name", "path", "size", "type")} for f in kept if f.get("ok")]
        missed = [words.ATTACH_NOT_SAVED.format(name=f["name"], why=f.get("error")) for f in kept if not f.get("ok")]
        note = "; ".join([*missed, *([words.ATTACH_TOO_BIG.format(names=big)] if big else [])])
        log.info("attachments: %s, message %s, %d file(s) saved%s", room, mid, len(saved), f"; {note[:160]}" if note else "")
        if not saved:
            return {"ok": False, "error": note}
        return {"ok": True, "message": mid, "files": saved, "note": note, "next": words.ATTACH_NEXT}

    async def tool_github_state(self, room: str, branch_or_pr: str) -> dict[str, Any]:
        """The `github_state` tool: a branch or a pull request of Yerk's own repository ([needs] repo, else the checkout's
        origin) as GitHub has it now, read off the loop on the pipeline's token (github.look), from an owner's room only,
        since the repository is the owner's and private; the token never in the result. A red head is read in the box CI's
        records too, the folder [needs] ci_log names, and commits GitHub lacks in the box sync's log, [needs] sync_log.
        Free: no spend row."""
        if room not in self.rooms or not self.owner(room):
            return {"ok": False, "error": words.GITHUB_OWNER_ROOMS}
        if not (tok := await asyncio.to_thread(github.token, self.private)):
            return {"ok": False, "error": words.GITHUB_NO_TOKEN}
        conf = dict(self.conf.get("needs", {}))
        repo = await asyncio.to_thread(github.slug, REPO, str(conf.get("repo") or ""))
        ci, sync = (Path(str(conf[k])).expanduser() if conf.get(k) else None for k in ("ci_log", "sync_log"))
        r = await asyncio.to_thread(github.look, REPO, repo, branch_or_pr, tok, ci=ci, sync=sync)
        log.info("github_state: %s, %s", room, f"{r['branch']}, {len(r['pull_requests'])} pull request(s)" if r["ok"] else r["error"][:160])
        return r

    async def tool_seen(self, room: str, path: str, text: str, shows: str) -> dict[str, Any]:
        """The `seen` tool: what a room read on a picture it was sent, filed beside it (pictures.file) for its recall, in any
        room (a person's: class room, memory.INBOXES). Only a picture in the calling room's own inbox, the header by code.
        Nothing is written when a line of `text` or `shows` holds a key, a password or token line (doctor.SECRETS) or a saved
        login's password or a saved card's number (doctor.kept): the answer names the line and its kind, never the value or the line."""
        p, inbox = Path(path).expanduser().resolve(), (self.state / "rooms" / room / "work" / "inbox").resolve()
        if (room not in self.rooms or p.parent.parent != inbox or not pictures.is_picture(p) or not p.is_file()
                or nolink.linked(self.state / "rooms" / room, "work", "inbox")):     # an inbox through a link is none of the room's
            return {"ok": False, "error": words.SEEN_NOT_HERE.format(name=p.name)}
        if not shows.strip():
            return {"ok": False, "error": words.SEEN_NO_SHOWS}
        if hit := await asyncio.to_thread(lambda: doctor.first_secret({"text": text, "shows": shows},
                                                                         doctor.kept(self.private, "" if self.owner(room) else room))):
            log.info("seen: %s, %s refused, line %d of %s (%s)", room, p.name, hit[1], hit[0], hit[2])
            return {"ok": False, "error": words.SEEN_SECRET.format(n=hit[1], part=hit[0], kind=hit[2])}
        out = await asyncio.to_thread(pictures.file, room, p, text, shows, self.memory.tz, (self.state / "rooms" / room).resolve())
        log.info("seen: %s, %s, %d characters of its words", room, p.name, len(text))
        return {"ok": True, "file": str(out), "next": words.FILED_NEXT.format(clause=words.FILED_AT_MOST)}

    async def tool_zoom(self, room: str, path: str, x0: float, y0: float, x1: float, y1: float) -> dict[str, Any]:
        """The `zoom` tool: a part of a picture in the calling room's own folders (may_send's rule, as render's), as fractions
        of its width and height, made a PNG pictures.EDGE pixels on its long side by ffmpeg off the loop (pictures.zoom), in the room's
        work/zoom/<the picture's folder's name: a message id for one sent>/, where no scan of the pictures sent looks and the
        scratch sweep takes it. Free: no spend row."""
        p = Path(path).expanduser().resolve()
        if room not in self.rooms or not self.may_send(room, p):
            return {"ok": False, "error": words.ZOOM_NOT_HERE.format(name=p.name)}
        if (at := self.held_file(room, p)) is None:      # its folder held from the room's own: the read through it alone
            return {"ok": False, "error": words.REVERSE_NO_FILE.format(name=p.name)}
        with at:
            if not pictures.is_picture(p):
                return {"ok": False, "error": words.ZOOM_NOT_PICTURE.format(name=p.name)}
            into = self.state / "rooms" / room / "work" / pictures.ZOOM / p.parent.name
            try:                   # made and held from the room's own folder (nolink): a link on the way refused, never followed
                r = await asyncio.to_thread(pictures.zoom, p, (x0, y0, x1, y1), into, self.state / "rooms" / room, at)
            except OSError as e:
                r = {"ok": False, "error": e.strerror or str(e)}
        log.info("zoom: %s, %s", room, f"{p.name}, box {r['box_px']} at {r['scale']}x" if r["ok"] else r["error"][:160])
        return r

    async def tool_form_file(self, room: str, path: str) -> dict[str, Any]:
        """The `form_file` tool: a file of the calling room's work folder put, 0600, in its browser folder's uploads/ and
        named as the room's own browser sees it (rooms.toml `browser_folder`), since a browser that sees that folder alone (a
        container's) takes a form's file only from there and a room without a shell put none there (need 188). Read and
        written part by part from the room's own folder (nolink): a link on the way refused, never followed. One already in
        the browser folder is named, not copied; FORM_MOST at most."""
        seen, own = str(self.room_confs.get(room, {}).get("browser_folder") or "").rstrip("/"), self.state / "rooms" / room
        if room not in self.rooms or not seen:
            return {"ok": False, "error": words.FORM_FILE_NO_BROWSER}
        p = Path(os.path.normpath(own / "work" / Path(path).expanduser()))
        base = next((b for b in (own, own.resolve()) if p.is_relative_to(b / "work") and p != b / "work"), None)
        if base is None:
            return {"ok": False, "error": words.FORM_FILE_NOT_HERE.format(name=p.name)}
        parts = p.relative_to(base).parts

        def put() -> str:
            with nolink.Folder(base, *parts[:-1], make=False) as d:
                flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK   # opened by open() itself, which closes it when a folder's
                with open(nolink.plain(p.name), "rb", opener=lambda n, _: os.open(n, flags, dir_fd=d.fd)) as f:   # fd is refused
                    if not stat.S_ISREG((st := os.fstat(fd := f.fileno())).st_mode):
                        raise OSError(errno.EINVAL, words.REVERSE_NO_FILE.format(name=p.name))
                    data = f.read(FORM_MOST + 1)      # its bytes measured too: one grown since its stat is never copied cut short
                    if (size := max(st.st_size, os.fstat(fd).st_size, len(data))) > FORM_MOST:
                        raise OSError(errno.EFBIG, words.FORM_FILE_BIG.format(name=p.name, mb=round(size / 2**20, 1), most=FORM_MOST >> 20))
            if len(parts) > 2 and parts[1] == "browser":     # already where the browser reads: its own name there
                return "/".join([seen, *parts[2:]])
            with nolink.Folder(base, "work", "browser", "uploads") as d:
                d.write(p.name, data)
            return f"{seen}/uploads/{p.name}"
        try:
            there = await asyncio.to_thread(put)
        except (FileNotFoundError, IsADirectoryError):
            return {"ok": False, "error": words.REVERSE_NO_FILE.format(name=p.name)}
        except OSError as e:
            return {"ok": False, "error": nolink.LINKED if e.errno == errno.ELOOP else e.strerror or str(e)}
        log.info("form_file: %s, %s as %s", room, p.name, there)
        return {"ok": True, "path": there, "line": words.FORM_FILE_PUT.format(name=p.name, path=there)}

    async def tool_need(self, room: str, asked: str, tried: str, needed: str, shadow: str = "") -> dict[str, Any]:
        """The `need` tool: what a room could not do, filed as one line (needs.file), folded into its own side's open need of
        the same ability or riding one across the wall, and one line in the machine room while it is the owner's; a person's
        room names only its own files (needs.foreign) and reads no path in a refusal (words.no_paths). An ask a built
        ability or the box's lend list already meets (abilities.met, need 202's lesson) is filed nowhere: the room is told
        what is there and how to use it, and one ledger line counts it."""
        if not self.files_needs(room):                   # rooms.toml needs = false: nothing filed, nothing built
            return {"ok": False, "error": words.NEED_OFF}
        if room not in self.rooms:
            return {"ok": False, "error": "need is for a room's own session"}
        others = [r for r in self.room_confs if r != room]
        if not self.owner(room) and (bad := needs.foreign([asked, tried, needed, shadow], self.state / "rooms" / room, others)):
            return {"ok": False, "line": words.NEED_NOT_YOURS.format(path=words.no_paths(bad))}
        if (met := await asyncio.to_thread(abilities.met, [asked, needed], self.memory)) is not None:   # built or lent: no build
            rp = self.rooms[room].rp
            self.ledger.gate(room=room, session_id=rp.session_id if rp else "", turn=self.rooms[room].turn_key, gate="need",
                             decision="met, not filed", tool=NEED_TOOL, rule=met["name"], detail=f"{met['kind']}: {words.line(needed, 200)}")
            log.info("need: %s, met by the %s %s, not filed", room, met["kind"], met["name"])
            return {"ok": True, "filed": False, "line": words.NEED_MET.format(name=met["name"], use=met["use"])}
        with self.rooms[room].lock:                      # the turn's messages and their role in one read, as the channel set it
            mid = ",".join(m.id for m in self.rooms[room].inflight) or f"x{self.rooms[room].turn_key}"
            role = turn_role(self.rooms[room].inflight)
        r = await asyncio.to_thread(needs.file, self.memory, self.state, room, mid, asked, tried, needed, shadow, mine=self.owner,
                                    sender=role)
        if not r["ok"]:                                  # a room with people reads no path of the box
            return r if self.owner(room) else {**r, "error": words.no_paths(str(r["error"]))}
        if r["rides"] and not r["again"] and not r["folded"]:   # across the wall: never built by itself, live with the one it rides
            await self.jobs.alert(None, words.NEED_RIDES.format(n=r["n"], room=room, ability=words.line(r["ability"], 80),
                                                                m=needs.called(self.state, r["rides"])), 0, owners=True)
        elif r["test_held"] and not r["again"] and not r["folded"]:   # a test sender's message filed it: held, never started
            await self.jobs.alert(None, words.NEED_TEST_HELD.format(n=r["n"], room=room, ability=words.line(r["ability"], 80), day=r["day"]),
                                  0, owners=True)
        elif not r["again"] and not r["folded"] and self.pipeline.auto():   # [needs] auto: built now, or queued
            await self.pipeline.filed(r, room)
        elif not r["again"]:                              # a retried call is said once; NEED_FILED's {n} is in its command too
            await self.jobs.alert(None, (words.NEED_AGAIN if r["folded"] else words.NEED_FILED).format(
                n=needs.called(self.state, r) if r["folded"] else r["n"], room=room, ability=words.line(r["ability"], 80),
                day=r["day"], count=r["count"]), 0, owners=True)
        log.info("need: %s, %s %s, %s", room, r["day"], r["n"], "folded" if r["folded"] else "rides" if r["rides"] else "filed")
        return {**{k: r[k] for k in needs.ANSWER}, "next": words.FILED_NEXT.format(clause=words.NEED_DOWN_CLAUSE if r["down"] else words.NEED_CLAUSE)}

    async def tool_turn_down(self, room: str, need: str, said: str, why: str = "", back: bool = False) -> dict[str, Any]:
        """The `turn_down` tool (need 201): a need the rooms filed declined on the owner's own words of this turn (`said`,
        owner_said), so it is never built (need_down), or with `back` a turn-down taken back (need_back). The owner's rooms
        alone, as spec_for leaves it off every other room's allow."""
        if room not in self.rooms or not self.owner(room):
            return {"ok": False, "line": words.NEED_DOWN_OWNER_ONLY}
        if (m := self.owner_said(room, said)) is None:
            return {"ok": False, "line": words.PEOPLE_NOT_SAID}
        try:
            r = needs.named(await asyncio.to_thread(needs.load, self.state), need)
        except needs.Unreadable as e:
            return {"ok": False, "error": str(e)}
        if r is None:
            return {"ok": False, "line": words.NEED_DOWN_WHICH.format(need=words.line(need, 40))}
        day, n = str(r["day"]), int(r["n"])
        return await (self.need_back(day, n, f"m:{m.id}") if back else self.need_down(day, n, why, f"m:{m.id}"))

    def files_needs(self, name: str) -> bool:
        """Whether a room may file a need: rooms.toml's `needs`, true when unset. False keeps the need tool off the room's allow,
        puts it in its deny and refuses it at the call (a room whose people should never start a build);
        read from room_confs at each call."""
        return flag(self.room_confs.get(name, {}).get("needs"), True)

    def makes_pictures(self, name: str) -> bool:
        """Whether a room may make pictures with the box's image tool (the `picture` tool, each picture paid on the owner's
        keys): rooms.toml's `pictures`, true when unset for an owner room and false for a room with people. False keeps the
        tool off the room's allow and refuses it at the call; read from room_confs at each call."""
        return flag(self.room_confs.get(name, {}).get("pictures"), self.owner(name))

    def moves(self, room: str) -> bool:
        """Whether a watch call in `room` has Gemini read what moves in the video (motion.read: the video sent to Google, a
        paid call on the owner's key): yerkd.toml's [video] motion, false when unset (`yerk setup on motion` writes it), and
        then in an owner's room alone, never a room with people; read at each call."""
        conf = self.conf.get("video")
        return self.owner(room) and flag(conf.get("motion") if isinstance(conf, dict) else None)

    def text_refusal(self, room: str, ti: dict[str, Any]) -> str:
        """Why the text call `ti` from `room` cannot go, "" when it can: asked at the gate, so the owner is never asked to
        approve one that would not go, and again by the tool."""
        if not self.owner(room):
            return words.TEXT_OWNER_ROOMS
        if not texts.transport(self.imessage()):
            return words.TEXT_NO_SETUP
        return texts.unfit(ti)                                # a number or an address each, a group two; a list's every text

    async def tool_text(self, room: str, to: str, text: str, many: list[dict[str, str]] | None = None) -> dict[str, Any]:
        """The `text` tool: one text in the owner's name from the Mac (texts.send), from an owner's room only, and only
        as the exact call the text-out gate showed the owner and released on their word, once (a hook that failed open sends
        nothing); its outcome a gate row, the receipt after the hold, the word and the release. A list (`many`) is one such
        call, shown whole and released by one word: each of its texts goes in its order with a receipt of its own, and the
        first that does not go stops it, so nothing follows a text that failed or may have gone (texts.result). /stop, or yerkd's
        own stop, ends a list after the text on its way."""
        ti = {"to": to, "text": text, "many": many}
        if why := self.text_refusal(room, ti) if room in self.rooms else words.TEXT_OWNER_ROOMS:
            return {"ok": False, "maybe_sent": False, "error": words.TEXT_NOT_SENT.format(why=why)}
        if (room, key := gates.call_key(texts.TOOL, texts.normal(ti))) not in self.released:
            return {"ok": False, "maybe_sent": False, "error": words.TEXT_NOT_RELEASED}
        self.released.discard((room, key))
        rows, got, here = texts.listed(ti), list[dict[str, Any]](), self.rooms[room]
        rp, turn, stops = here.rp, here.turn_key, here.stops
        for t in rows or [{"to": to, "text": text}]:
            if got and (here.closing or here.stops != stops):    # stopped since the last one went: the rest stay
                break
            got.append(r := await texts.send(self.imessage(), t["to"], t["text"]))
            how = "sent" if r["ok"] else "maybe sent" if r["maybe_sent"] else "failed"
            self.ledger.gate(room=room, session_id=rp.session_id if rp else "", turn=turn, gate="text", decision=how, tool=texts.TOOL,
                             rule="text-out", detail=f"to {texts.who(t['to'])}, {len(t['text'])} characters, {r.get('guid') or r.get('error')}"[:300])
            log.info("text: %s, %s, %d characters", room, how, len(t["text"]))
            if not r["ok"]:
                break
        return texts.result(rows, got) if rows else got[0]

    def email_check(self, room: str, ti: dict[str, Any]) -> tuple[dict[str, Any], list[emails.Part], str]:
        """The email `ti` from `room` as the gate holds it and the tool sends it (emails.checked: its call with each file's
        sha256, its files read once) and why it cannot go, "" when it can: asked at the gate, so the owner is never asked to
        approve one that would not go, and again by the tool, whose read is the one that goes."""
        if not self.owner(room) or room not in self.rooms:
            return emails.normal(ti), [], words.EMAIL_OWNER_ROOMS
        if not emails.password(dict(self.conf.get("gmail") or {}), self.private):
            return emails.normal(ti), [], words.EMAIL_NO_SETUP
        return emails.checked(emails.normal(ti), lambda p: self.may_send(room, p))

    async def tool_email(self, room: str, ti: dict[str, Any]) -> dict[str, Any]:
        """The `email` tool: one email in the owner's name from the owner's Gmail (emails.send), from an owner's room only, and only
        as the exact call the email-out gate showed the owner and released on their word, its files' bytes too (read here once,
        and those bytes sent: a file rewritten or swapped since is no released call), once (a hook that failed open sends
        nothing); its outcome a gate row, the receipt after the hold, the word and the release."""
        c, parts, why = await asyncio.to_thread(self.email_check, room, ti)
        if why:
            return {"ok": False, "maybe_sent": False, "error": words.EMAIL_NOT_SENT.format(why=why)}
        if (room, key := gates.call_key(emails.TOOL, c)) not in self.released:
            return {"ok": False, "maybe_sent": False, "error": words.EMAIL_NOT_RELEASED}
        self.released.discard((room, key))
        r = await asyncio.to_thread(emails.send, dict(self.conf.get("gmail") or {}), self.private, c, parts)
        how, rp = "sent" if r["ok"] else "maybe sent" if r["maybe_sent"] else "failed", self.rooms[room].rp
        self.ledger.gate(room=room, session_id=rp.session_id if rp else "", turn=self.rooms[room].turn_key, gate="email", decision=how,
                         tool=emails.TOOL, rule="email-out", detail=emails.receipt(c, r))
        log.info("email: %s, %s, %d address(es), %d file(s)", room, how, len(c["to"]), len(c["files"]))
        return r

    def mac_host(self) -> str:
        """The Mac for reading the owner's texts, the one the `text` tool and the mac tool reach: [imessage] host, else the
        Mac an owner room's add-on reaches by ssh (page.addon_mac, the hands plug-in's mac.json); "" when none is named."""
        if host := str(dict(self.conf.get("imessage") or {}).get("host") or "").strip():
            return host
        return page.addon_mac(self.owner_servers(), self.state)

    def owner_servers(self) -> list[Any]:
        """The MCP tables of the owner's rooms, where an add-on's mac.json is looked for (page.addon_file); never a person's."""
        return texts.owner_servers(self.room_confs)

    def imessage(self) -> dict[str, Any]:
        """[imessage] as the `text` tool reaches the Mac's bridge: yerkd.toml's own way, else the Mac and its bridge's socket
        an owner room's add-on names in its mac.json (texts.reach), as `texts` and the page reach that Mac."""
        return texts.way(self.conf, self.room_confs, self.state)

    def texting(self) -> list[Any]:
        """[texting] mode dry or live: the read-only link to the Mac's bridge, the intake and, with a report room, the writer,
        the check, the holds and the sender with its hands (texting/), to run as tasks. No table, mode off, a reply list that
        does not load or no way to the bridge: none, so nothing connects or is written; a table set off drops, with a log line,
        what a live run left to send."""
        conf = dict(self.conf.get("texting") or {})
        if str(conf.get("mode") or "off") not in ("dry", "live"):
            if "texting" in self.conf and (left := tsender.switched_off(self.ledger)):
                log.warning("texting is off: %d text(s) a live run left to send dropped, none sent", len(left))
            return []
        self.texting_to = self.texting_room(conf)
        try:
            who = tpeople.load(tpeople.path(self.private, conf))
            took = tintake.Intake(conf, who, self.ledger, self.daily.capture, self.texting_post, file=tpeople.path(self.private, conf))
        except (OSError, ValueError, TypeError) as e:          # `yerk doctor` names it
            log.error("texting is off: %s", e)
            return []
        if not (argv := texts.transport(self.imessage())):
            log.error("texting is off: no way to the Mac's bridge ([imessage] host and socket, or a mac.json)")
            return []
        link = tlink.Link(who, self.state, took.take, self.to_machine, argv=argv, mode=str(conf["mode"]))
        self.texting_link, link.unheard, link.heard = (link, took), took.unheard, took.heard
        if (report := str(conf.get("report") or "")) not in self.room_confs:
            return [link.start(), took.run()]
        named = [a for n in self.room_confs[report].get("accounts") or [] for a in self.accounts if a.name == n]    # its order
        wrote = twriter.Writer(conf, tpeople.path(self.private, conf), self.state, self.ledger, report, link.thread,
                               lambda text: self.texting_recall(report, text), lambda now: self.place_for(report, now),
                               named + [a for a in self.accounts if a not in named], self.cooldowns, self.failures,
                               room_settings(self.room_confs[report], self.state, report, self.models)["model"][0],
                               head=texts.head(self.imessage()))       # a photo in their texts is looked at over the hands' ssh
        out = "text-out" in self.room_gates[report].external    # its report room's gates_off names text-out: no text goes, one left waiting included
        self.holds = tholds.Holds(conf, tpeople.path(self.private, conf), self.state, self.ledger, self.texting_to, wrote.last,
                                  self.texting_show, out=out, window_s=self.gates.window_s, word=self.gates.word)
        file = tpeople.path(self.private, conf)
        hands = thands.Live(file, str(conf.get("outbox") or ""), texts.head(self.imessage()) if out else []) \
            if conf["mode"] == "live" else thands.Dry(file, self.state)          # the hands, chosen once: nothing shared
        try:
            send = tsender.Sender(conf, file, self.ledger, link.thread, hands, self.holds.edits, self.texting_post, self.texting_to,
                                  status=link.more, out=out, machine=self.to_machine,
                                  day_file=self.state / "texting" / "daily.json")
        except ValueError as e:                               # `yerk doctor` names it
            log.error("texting is off: %s", e)
            self.holds = self.texting_link = None
            return []
        took.withdraw, took.claim, took.stop = self.holds.withdraw, send.claim, send.cancel
        return [link.start(), took.run(), wrote.run(), tcheck.Check(conf, wrote).run(), self.holds.run(), send.run()]

    def killed_told(self, room: str, sid: str) -> str:
        """The one line that tells a room the kernel stopped processes of its own for memory: beside the next tool call of its bound
        session to come back, so in the turn that ran them, or on its next message when no call came after, and never twice
        (Groups.killed); "" with none, and for a copy's own call or prompt, which must not take it. Its shell saw only `Killed`, and a
        room told nothing more starts the same run again. It names the line that was met: the room's own, or the one over all rooms."""
        n, own = self.groups.killed(room) if self.sessions.by_session(sid) == room else (0, False)
        if not n:
            return ""
        log.info("room %s: the kernel stopped %d of its processes for memory, %s, told now", room, n, "at its own line" if own else "at a line over all rooms")
        if own:
            return words.ROOM_KILLED.format(n=n, most=words.size(self.groups.limits["memory.max"]))
        most = self.groups.together()
        return words.ROOMS_KILLED.format(n=n, most=words.ROOMS_HAVE.format(most=words.size(most)) if most else "")

    def texting_told(self, room: str) -> str:
        """The block in the `report` room's context every turn while [texting] is dry or live (J29): what texting is, that a
        card is the code's and the owner's word on one is taken before the turn, and what is the room's to answer; "" anywhere else."""
        conf = dict(self.conf.get("texting") or {})
        if (mode := str(conf.get("mode") or "off")) not in ("dry", "live") or room != conf.get("report") or not self.owner(room) \
                or self.room_confs[room].get("people"):
            return ""
        return words.TEXTING_TOLD.format(mode=words.TEXTING_MODE_SAID[mode])

    def texting_room(self, conf: dict[str, Any]) -> str:
        """The one room texting may show anything in (J25): live, `report`; dry, `dry_report`, none when it is empty. Only an
        owner room with no people: another is refused here, once at the start, and is shown no card, line or notice."""
        name = str(conf.get("report" if conf.get("mode") == "live" else "dry_report") or "")
        if name and (not self.owner(name) or self.room_confs[name].get("people")):
            log.error(words.TEXTING_NO_CARD_ROOM.format(room=name))
            return ""
        return name

    async def texting_show(self, room: str, text: str, mid: str = "") -> str:
        """A card (no `mid`), an edit of one, or a word's answer, in texting_room's room and nowhere else (Discord's DRY cards:
        discord_to, [texting] report, too): its message id, or "" when it did not go."""
        if not room or room not in (self.texting_to, self.discord_to) or room not in self.channels:
            return ""
        try:
            if mid:
                await self.channels[room].edit_post(room, mid, text)
                return mid
            return str((await self.channels[room].send_text(room, text) or [""])[0])
        except Exception as e:                                # a card not shown is never sendable; the next pass tries again
            log.warning("texting: %s in %s did not go: %s", "an edit" if mid else "a card", room, e)
            return ""

    async def texting_word(self, room: str, sender: str, text: str, ref: str | None, quoted: str = "", made: float | None = None) -> bool:
        """Asked by the channel before a message in a room's own channel starts a turn: True, it was the owner's word on a
        text card, or their yes or no to a Discord naming card (discord_answer), and is answered there. `quoted`: the words of
        the card replied to, when it is Yerk's own post; a naming card no longer open (asked more than tdiscord.CARD_DAYS days
        before this start, or before naming cards were kept in the ledger) is answered with one fixed line and starts no turn.
        `made`: the message's own time on its channel (his said send counts only after the card showed). A word on a text card
        is read only in an owner room with no people, as it stands now, whatever the card room was at the start."""
        if ref is not None and ref in self.discord_asked and room == self.discord_to and sender == "owner" and \
                await self.discord_answer(ref, text):
            return True
        if ref is not None and ref not in self.discord_asked and room == self.discord_to and sender == "owner" and \
                tdiscord.naming(quoted, words.TEXTING_CARD_MARK["dry"]):
            await self.texting_show(self.discord_to, words.DISCORD_GONE.format(days=tdiscord.CARD_DAYS))
            return True
        return self.holds is not None and self.owner(room) and not self.room_confs[room].get("people") and \
            await self.holds.word(room, sender, text, ref, made)

    def discord_start(self) -> None:
        """[texting.discord] (texting/discord.py): mode dry with a dm, a [texting] report room that is an owner room with no
        people, and a Discord list that loads, makes the reader and names that room as the one its cards go to; else nothing of
        Discord runs (live, a mode no one knows, no such room or a list that does not load: one log line). Texting's own start
        never reads the Discord list."""
        conf = dict(self.conf.get("texting") or {})
        dm, line = tdiscord.settings(conf)
        report = str(conf.get("report") or "")
        self.discord_list = tdiscord.list_path(self.private, conf)
        if dm is not None and (not self.owner(report) or self.room_confs[report].get("people")):
            dm, line = None, words.DISCORD_OFF
        if dm is not None:
            try:
                tdiscord.load(self.discord_list)
            except (OSError, ValueError) as e:
                dm, line = None, words.DISCORD_LIST_BAD.format(why=e)
        if line:
            log.error("texting: %s", line)
        self.discord_reader, self.discord_to = (tdiscord.Reader(dm), report) if dm is not None else (None, "")
        if dm is not None:                               # the naming cards asked before this start, past CARD_DAYS ended first
            ended = self.ledger.naming_expire(time.time() - tdiscord.CARD_DAYS * 86400)
            self.discord_asked = {r["card"]: (r["key"], r["first"], r["conv"], r["name"]) for r in self.ledger.naming_open()}
            if self.discord_asked or ended:
                log.info("texting discord: %d naming card(s) kept from before this start, %d ended past %d days",
                         len(self.discord_asked), ended, tdiscord.CARD_DAYS)

    async def discord_read(self, key: str, conv: str) -> str:
        """One read of `key`'s conversation into its DRY card in discord_to, or the line saying why not: read, unshown or the
        refusal's word. One journal line: the key, a count and the outcome, never the id, a name or a word."""
        got = await self.discord_reader.read(conv) if self.discord_reader is not None else {"refused": "args"}
        if "refused" in got:
            out = str(got["refused"])
            await self.texting_show(self.discord_to, words.DISCORD_NOT_READ.format(why=words.DISCORD_WHY.get(out, out)))
        else:
            out = "read" if await self.texting_show(self.discord_to, tdiscord.card(got, self.memory.tz)) else "unshown"
        log.info("texting discord: %s, %d message(s), %s", key, len(got.get("messages") or ()), out)
        return out

    async def discord_add(self, req: dict[str, Any]) -> dict[str, Any]:
        """`yerk texting discord-add KEY --first NAME`, the id on its stdin (/control's `discord`): the conversation's name read
        alone (--name-only) and ONE card in discord_to asking the owner whether it is NAME's (the Discord list's first for a key
        on it, else the reply list's, which is read for that alone and never written), kept in memory and in the ledger
        (naming_cards) until their reply to that card (discord_answer) or tdiscord.CARD_DAYS. Nothing is written to the Discord
        list here."""
        key, first, conv = str(req.get("key") or ""), " ".join(str(req.get("first") or "").split()), str(req.get("id") or "")
        if self.discord_reader is None:
            return {"ok": False, "line": words.DISCORD_OFF}
        if not re.fullmatch(r"[a-z0-9_-]{1,40}", key) or not 0 < len(first) <= 40 or not tdiscord.DIGITS.fullmatch(conv):
            return {"ok": False, "line": words.DISCORD_BAD_ADD}
        try:
            convs = await asyncio.to_thread(tdiscord.load, self.discord_list)
        except (OSError, ValueError) as e:
            return {"ok": False, "line": words.DISCORD_LIST_BAD.format(why=e)}
        if (other := tdiscord.by_id(convs, conv)) is not None:
            return {"ok": False, "line": words.DISCORD_SAME.format(first=other.first) if other.key == key
                    else words.DISCORD_TAKEN.format(key=other.key)}
        try:
            who = await asyncio.to_thread(tpeople.load, tpeople.path(self.private, dict(self.conf.get("texting") or {})), False)
        except (OSError, ValueError):
            who = None
        first = convs[key].first if key in convs else who.people[key].first if who is not None and key in who.people else first
        got = await self.discord_reader.read(conv, name_only=True)
        log.info("texting discord: %s, naming, %s", key, got.get("refused") or "read")
        if "refused" in got:
            return {"ok": False, "line": words.DISCORD_NOT_READ.format(why=words.DISCORD_WHY.get(got["refused"], got["refused"]))}
        mark = words.TEXTING_CARD_MARK["dry"]
        if not (mid := await self.texting_show(self.discord_to, words.DISCORD_CONFIRM.format(mark=mark, name=got["name"], first=first))):
            return {"ok": False, "line": words.DISCORD_UNSHOWN}
        self.discord_asked[mid] = (key, first, conv, got["name"])
        self.ledger.naming_add(mid, key, first, conv, got["name"])
        return {"ok": True, "line": words.DISCORD_ASKED.format(room=self.discord_to)}

    async def discord_answer(self, ref: str, text: str) -> bool:
        """The owner's reply to a naming card: first word yes (or the approval word), the conversation put on the Discord list
        (texting/discord.py add; the reply list is never written), read and shown as its card; no or skip, nothing written. Any
        other word is no answer (False), and so is an empty one, even where the approval word is empty."""
        said = text.strip().split(None, 1)
        first = said[0].casefold().strip(".,!:;") if said else ""
        if not first or first not in ("yes", "no", "skip", self.gates.word.casefold()):
            return False
        key, name_first, conv, name = self.discord_asked.pop(ref)
        self.ledger.naming_end(ref, "no" if first in ("no", "skip") else "yes")
        mark = words.TEXTING_CARD_MARK["dry"]
        if first in ("no", "skip"):
            await self.texting_show(self.discord_to, words.DISCORD_DECLINED.format(mark=mark, name=name), ref)
            return True
        ok, line = await asyncio.to_thread(tdiscord.add, self.discord_list, key, name_first, conv,
                                           f"{self.discord_to} card:{ref} {datetime.now(self.memory.tz):%Y-%m-%d}")
        if not ok:
            await self.texting_show(self.discord_to, line)
            return True
        await self.texting_show(self.discord_to, words.DISCORD_CONFIRMED.format(mark=mark, name=name, first=name_first), ref)
        await self.discord_read(key, conv)
        return True

    def texting_recall(self, room: str, text: str) -> str:
        """What `room` is handed for `text`, for the writer's pack: its recall part as its hook renders it and its recall
        tool's search. Off the loop."""
        names, topics, past, absent = self.recall_for(room, text)
        cap = context.NONE if context.uncapped(self.budgets) else int(self.budgets["per_message"]["on_hit"]["recall"])
        hits = self.search(room, text, k=PACK_HITS, docs=False).get("hits") or []
        return "\n".join([hooks.render_recall(names, topics, cap, past, absent), *(f"{h['cite']} {h['text']}" for h in hits)])

    async def texting_post(self, room: str, line: str) -> None:
        if room and room == self.texting_to:                   # texting_room's room alone (J25)
            log.info("texting: %s", await self.posted(room, line, "texting"))

    async def tool_texting(self, room: str, op: str, person: str = "", value: str = "", said: str = "") -> dict[str, Any]:
        """The `texting` tool, in the [texting] report room only (another owner room is told which room; a person's room one
        fixed line that names no room and is the same with texting on or off): `help`; a person's sheet, day or newest decision,
        read (texting_read); or one change to their sheet or standing release (people.change), or a new person on the list
        (people.add, then told to the running link and intake), only on the owner's own words of this turn (`said`, owner_said)."""
        conf = dict(self.conf.get("texting") or {})
        if room not in self.rooms or not self.owner(room):         # a person's room: one line, the same whatever the mode
            return {"ok": False, "line": words.TEXTING_ONLY}
        if str(conf.get("mode") or "off") not in ("dry", "live"):
            return {"ok": False, "line": words.TEXTING_OFF}
        if room != (report := str(conf.get("report") or "")):
            return {"ok": False, "line": words.TEXTING_WHERE.format(room=report)}
        if op == "help":
            return {"ok": True, "line": words.TEXTING_HELP}
        file = tpeople.path(self.private, conf)
        if op in ("sheet", "log", "why"):
            return await asyncio.to_thread(self.texting_read, file, op, person, value)
        if op == "discord":                                   # BUILD 29: their conversation into a DRY card here, a fixed line back
            if self.owner_said(room, said) is None:
                return {"ok": False, "line": words.TEXTING_NOT_SAID}
            out = await self.discord_on_word(person)
            return {"ok": out == "read", "line": words.DISCORD_TOOL[out if out in ("read", "unshown", "none") else "refused"]}
        if op not in (*tpeople.OPS, "add"):
            return {"ok": False, "line": words.TEXTING_OPS}
        if (m := self.owner_said(room, said)) is None:
            return {"ok": False, "line": words.TEXTING_NOT_SAID}
        if op == "add":                                       # a new person, each handle in the owner's message; never logged
            ok, line = await asyncio.to_thread(tpeople.add, file, person, value, f"{room} m:{m.id} {datetime.now(self.memory.tz):%Y-%m-%d}", m.text)
            log.info("texting: add %s: %s", person, "added" if ok else "not added")
            if ok and self.texting_link is not None:          # the running link and intake read the list now, not at the next start
                try:
                    who = await asyncio.to_thread(tpeople.load, file, False)
                    self.texting_link[1].people = who
                    self.texting_link[0].relist(who)
                except (OSError, ValueError) as e:
                    log.warning("texting: the reply list did not load after an add: %s", e)
            return {"ok": ok, "line": line}
        ok, line = await asyncio.to_thread(tpeople.change, file, person, op, value, f"{room} m:{m.id} {datetime.now(self.memory.tz):%Y-%m-%d}")
        log.info("texting: %s %s %s: %s", op, person, value[:40], "changed" if ok else "not changed")
        return {"ok": ok, "line": line}

    async def discord_on_word(self, key: str) -> str:
        """The texting tool's `discord`: `key`'s first conversation on the Discord list read into its card (discord_read); none
        (nothing opened) when Discord is off or `key` is not on that list."""
        try:
            c = (await asyncio.to_thread(tdiscord.load, self.discord_list)).get(key) if self.discord_reader is not None else None
        except (OSError, ValueError):
            c = None
        return await self.discord_read(c.key, c.ids[0]) if c is not None else "none"

    def said_yes(self, room: str, claimed: bool, said: str = "") -> bool:
        """Whether a paid call past its limit has the owner's yes, the model's `owner_yes` (`claimed`) alone never being one: in a
        turn of the owner's own (Room.owner_turn) that holds a message of theirs it is taken as given there. A turn that only Yerk
        opened in their room (a job's result, a watch's finding, a note) holds none, so there the yes is tied to one on file: `said`,
        three words or more, stands in a message the owner wrote in this room in the last 14 days (the day logs, role owner; spacing,
        line breaks and case aside; of one edited since, as it reads now), and the log names that message. Else no: the tool answers
        with its own line, the room asks, and the owner's answer opens a turn of theirs."""
        if not claimed or not (turn := self.rooms[room].owner_turn()):
            return False
        if any(m.sender == "owner" for m in turn):
            return True

        def plain(text: str) -> str:                         # a day-log line has " / " where the message broke a line
            return " ".join(w for w in text.split() if w != "/").casefold()
        theirs: dict[str, tuple[str, int, str]] = {}          # a message of theirs -> the last line of it: an edit's, once it has one
        for day, n, ln, _ in memory.room_lines(self.memory, room, rid=room_id(room, self.room_confs.get(room, {}))):
            if ln.role == "owner":
                mid = ln.mid.split(".e")[0]
                theirs[mid] = max(theirs.get(mid, ("", 0, "")), (day, n, plain(ln.body)))
        want = plain(said)
        by = next((m for m, (_, _, body) in theirs.items() if want in body), "") if len(want.split()) >= 3 else ""
        log.info("room %s: an owner_yes in a turn only Yerk opened: %s", room, f"by the owner's message {by}" if by else "not taken, no message of theirs says it")
        return bool(by)

    def owner_said(self, room: str, said: str) -> Inbound | None:
        """The owner's own message in `room`'s running turn holding `said` (spacing and case aside), read where said_in_turn
        reads the turn: what a change the owner ordered carries. A person's message, one of an earlier turn, or under three words
        (a scrap any message holds would carry any change): None. So is any message of a turn that is not the owner's own
        (Room.owner_turn): the owner's message folded into a turn answering a person orders nothing in it."""
        want = " ".join(said.split()).casefold()
        return next((m for m in self.rooms[room].owner_turn()
                     if len(want.split()) >= 3 and m.sender == "owner" and want in " ".join(m.text.split()).casefold()), None)

    async def tool_people(self, room: str, op: str, person: str = "", said: str = "", of: str = "") -> dict[str, Any]:
        """The `people` tool: who `room` answers besides the owner, with no op; on the owner's own words of this turn (`said`,
        owner_said), one more from their next message on, a person who wrote in its own channel, by that message (`add`, the
        adapter's author), a site that posts the room's person's words through a webhook on that channel, by a message the
        webhook sent there (`site`, the adapter's site: answered as that person, never the owner, in a room that answers one),
        or one so added no more (`drop`, by handle or id). `of`, another room by its name, from an owner's room alone
        (elsewhere): that room's in place of `room`'s, its lines saying its name. Kept in the daemon's override over
        rooms.toml, which is never written, and joined at each start (join_added, sites_on); never where rooms.toml's
        `people` would be refused (unpeopled)."""
        there, op, given = of.strip().lstrip("#") or room, op.strip().lower(), person.strip()
        if there != room and (why := self.elsewhere(room, there)):
            return {"ok": False, "line": why}
        kept, hooks = added(self.state, there), added(self.state, there, "sites")
        def who(p: dict[str, str]) -> str:
            return f"@{p['name']}" if p.get("name") else p["id"]
        def line(text: str, **kw: str) -> str:              # `there`'s line, said by its name from another room
            text = text if there == room else words.in_room(text, there)
            return text.format(**kw) if kw else text
        if there not in self.rooms or not op:
            ids, on = people(there, self.room_confs.get(there, {})), self.sites_on(there) if there in self.rooms else frozenset()
            also = "".join(words.PEOPLE_ONE.format(who=who(p), day=p.get("day", "")) for p in kept if int(p["id"]) in ids)
            also += "".join(words.SITE_ONE.format(who=who(s), day=s.get("day", "")) for s in hooks if int(s["id"]) in on)
            n = len(ids - {int(p["id"]) for p in kept})
            return {"ok": True, "line": line(words.PEOPLE_NOW, also=also + (words.PEOPLE_LISTED.format(n=n) if n else ""))}
        if op not in ("add", "drop", "site"):
            return {"ok": False, "line": words.PEOPLE_OPS}
        if op in ("add", "site") and (why := self.unpeopled(there)):
            return {"ok": False, "line": line(why)}
        if op == "site" and not people(there, self.room_confs[there]):
            return {"ok": False, "line": line(words.SITE_NO_PERSON)}
        if (m := self.owner_said(room, said)) is None:
            return {"ok": False, "line": words.PEOPLE_NOT_SAID}
        if op == "drop":
            listed, low = self.listed[there], given.lstrip("@").casefold()
            hit = next((p for p in kept if low in (p["id"], p.get("name", "").casefold())), None)
            if hit is None and (gone := next((s for s in hooks if low in (s["id"], s.get("name", "").casefold())), None)):
                self.joined(there, [s for s in hooks if s is not gone], "sites")
                log.info("people: room %s answers the site's webhook %s no more, on the owner's m:%s in %s", there, gone["id"], m.id, room)
                return {"ok": True, "line": line(words.SITE_DROPPED, who=who(gone))}
            if (int(hit["id"]) if hit else discord_id(given)) in listed:       # in rooms.toml too: the owner's file to edit
                return {"ok": False, "line": line(words.PEOPLE_IN_TOML, who=who(hit) if hit else given)}
            if hit is None:
                return {"ok": False, "line": line(words.PEOPLE_NO_ONE, given=given, who=", ".join(map(who, [*kept, *hooks])) or words.PEOPLE_NONE)}
            self.joined(there, [p for p in kept if p is not hit])
            log.info("people: room %s answers %s no more, on the owner's m:%s in %s", there, hit["id"], m.id, room)
            return {"ok": True, "line": line(words.PEOPLE_DROPPED, who=who(hit)) + await asyncio.to_thread(self.relogin, there)}
        at = watch.message(given) or ((None, int(given)) if re.fullmatch(r"\d{1,20}", given) else None)
        if at is None:
            return {"ok": False, "line": line(words.SITE_NOT_MESSAGE if op == "site" else words.PEOPLE_NOT_MESSAGE,
                                              given=words.no_paths(given)[:120])}
        if (read := getattr(self.channels.get(there), "site" if op == "site" else "author", None)) is None:
            return {"ok": False, "line": line(words.WATCH_NO_DISCORD)}
        try:
            uid, handle = await read(there, *at)
        except watch.Failed as e:
            return {"ok": False, "line": line(str(e))}
        kept, hooks = added(self.state, there), added(self.state, there, "sites")     # as they are now: one may be gone since Discord was asked
        p = {"id": str(uid), "name": handle, "day": f"{(now := datetime.now(self.memory.tz)):%b} {now.day}", "by": f"m:{m.id}"}
        if op == "site":
            if p["id"] in {s["id"] for s in hooks}:
                return {"ok": True, "line": line(words.SITE_ALREADY, who=who(p))}
            self.joined(there, [*hooks, {**p, "by": f"{room} m:{m.id}"}], "sites")
            log.info("people: room %s answers the site's webhook %s as its person, on the owner's m:%s in %s", there, uid, m.id, room)
            return {"ok": True, "line": line(words.SITE_ADDED, who=who(p))}
        if not uid:
            return {"ok": False, "line": words.PEOPLE_THE_OWNER}
        if uid in people(there, self.room_confs[there]):
            return {"ok": True, "line": line(words.PEOPLE_ALREADY, who=who(p))}
        self.joined(there, [*kept, p])
        log.info("people: room %s answers %s too, on the owner's m:%s in %s", there, uid, m.id, room)
        return {"ok": True, "line": line(words.PEOPLE_ADDED, who=who(p)) + await asyncio.to_thread(self.relogin, there)}

    def elsewhere(self, room: str, there: str) -> str:
        """Why `room` may not read or change who room `there` answers (the people tool's `room`), "" when it may: an owner's
        room alone, of a room this daemon runs."""
        if not self.owner(room) or room not in self.rooms:
            return words.PEOPLE_ELSEWHERE
        return "" if there in self.rooms else words.PEOPLE_NO_ROOM.format(room=words.no_paths(there)[:60])

    def sites_on(self, room: str) -> frozenset[int]:
        """The webhooks `room` answers in its own channel as its person (tool_people's `site`), as its override keeps them:
        none in a room that can answer no one but the owner now (unpeopled) or answers no person (rooms.toml changed since),
        said in the log; the file keeps them for the owner's next word."""
        ids = frozenset(int(s["id"]) for s in added(self.state, room, "sites"))
        if ids and (why := self.unpeopled(room) or ("" if people(room, self.room_confs[room]) else words.SITE_NO_PERSON)):
            log.warning("people: room %s answers none of the %d sites' webhooks the owner added: %s", room, len(ids), why.splitlines()[0])
            return frozenset()
        return ids


    def unpeopled(self, room: str) -> str:
        """Why `room` can answer no one but the owner, as the start refuses rooms.toml's `people` (config.people, context.walls),
        in the people tool's words; "" when it can."""
        return context.unpeopled(self.private, self.state, self.memory.scope.roots, self.room_confs, room, self.listed.get(room, frozenset()))

    def joined(self, room: str, kept: list[dict[str, str]], key: str = "people") -> None:
        """`kept`, the people the owner had `room` answer by asking (`key` "sites": the sites' webhooks it answers as its
        person), into its override, and with rooms.toml's (`listed`) its `people` from the next message on: its conf, which
        its Room reads, and the adapter's (answer), its sites' webhooks with them (hear: none once it answers no person)."""
        change_override(self.state, room, lambda over: over.update({key: kept}))
        self.join_added(room)
        if (answer := getattr(self.channels.get(room), "answer", None)) is not None:
            answer(room, people(room, self.room_confs[room]))
        if (hear := getattr(self.channels.get(room), "hear", None)) is not None:
            hear(room, self.sites_on(room))

    def join_added(self, room: str, start: bool = False) -> None:
        """The people the owner had `room` answer by asking (tool_people), joined to rooms.toml's in its conf: at the start, and
        after each change. None on a room that can answer no one but the owner now (unpeopled: rooms.toml changed since) and no
        [watch] assistant, each said in the log; the file keeps them for the owner's next word. A change goes on record before
        the conf answers it (memory.heard_now, D4); at the `start` the start's own comparison, after its joins, puts it there."""
        ids, conf, why = [int(p["id"]) for p in added(self.state, room)], self.room_confs[room], self.unpeopled(room)
        new = joined(room, self.listed[room], self.state, self.conf, why)
        try:
            if not start:
                memory.heard_now(self.state, room_id(room, conf), audience(room, {**conf, "people": new}))
        except OSError as e:                      # its record stays as it was; the change goes on
            log.warning("room %s: who it answers could not be put on record: %s", room, e)
        conf["people"] = new                      # the one rule, every job's stamp's too
        if ids and why:
            log.warning("people: room %s answers none of the %d the owner added: %s", room, len(ids), why.splitlines()[0])
        elif gone := sorted(set(ids) - set(conf["people"])):      # not joined, the room answering others: an assistant's
            log.warning("people: room %s answers %s no more: [watch] assistants lists them", room, ", ".join(map(str, gone)))

    def voice_of(self, room: str, path: str) -> tuple[str, str]:
        """A new room's voice (tool_new_room): (the text of the file at `path`, read once through no link, ""), or ("", why not):
        a path holding a `..` part as written (read lexically it names another file than the room's shell reads there);
        outside the folders the calling room writes itself, its work folder and its shell sandbox's allowWrite folders (each
        of those only when it neither holds nor sits in a Yerk folder or an account's: the owner's memory and other rooms'
        files never reach a room another person reads; its layer and its `read` folders it reads and never writes, so no
        voice comes from them), a hidden name below that folder (a tool's login: .ssh, .env), a secret (secrets_at) or a text
        of a secret's shape (doctor.first_secret), not a file of text, or past the room_voice budget. Each of those folders
        is resolved once (the owner's own setting may pass through a link above it), and the path is matched to it as written
        or as resolved; the file is then opened from the root of the disk, part by part with no link anywhere on the way, that
        folder's own parts included (nolink.pinned from "/"): a link, or a folder swapped for one after the resolve, is
        refused even when it points inside the room's own folders. A relative path is from the work folder, as the room's own
        shell has it."""
        conf, written, (folders, files) = self.room_confs[room], self.state / "rooms" / room / "work", self.secrets_at()
        work, yerk = written.resolve(), [self.private.resolve(), self.state.resolve(), *(a.config_dir.expanduser().resolve() for a in self.accounts)]
        box = s if isinstance(s := conf.get("sandbox"), dict) else {}     # a shell room's sandbox table, as Claude Code takes it
        fs = got if isinstance(got := box.get("filesystem"), dict) else {}
        given = [written / Path(w[1:] if w.startswith("//") else w).expanduser() for w in fs.get("allowWrite") or [] if isinstance(w, str)]
        roots = [(written, work), *((g, r) for g, r in ((g, g.resolve()) for g in given)      # each resolved once, as written beside it
                                    if not any(y.is_relative_to(r) or r.is_relative_to(y) for y in yerk))]
        p = written / Path(path).expanduser()     # as written: no `..` read lexically, no link resolved
        if ".." in Path(path).parts:
            return "", words.NEW_ROOM_VOICE_BACK.format(name=p.name)
        under, parts = next(((r, p.relative_to(x).parts) for g, r in roots for x in (g, r) if p.is_relative_to(x)), (None, ()))
        real = under.joinpath(*parts) if under else p
        if under is None or real in files or any(real.is_relative_to(d) for d in folders) or any(x.startswith(".") for x in parts):
            return "", words.NEW_ROOM_VOICE_WHERE.format(name=p.name)
        most = int(self.budgets["session_start"]["appended"]["room_voice"])
        try:                                      # from "/": no link followed on the way, the root's own parts too, a pipe never waited on
            at = nolink.pinned(Path("/"), *under.parts[1:], *parts[:-1], make=False)
            try:
                fd = os.open(nolink.plain(parts[-1] if parts else ""), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=at)
            finally:
                os.close(at)
            with open(fd, encoding="utf-8") as f:
                text = f.read(most + 1) if stat.S_ISREG(os.fstat(f.fileno()).st_mode) else ""
        except nolink.Linked:
            return "", words.NEW_ROOM_VOICE_LINK.format(name=p.name)
        except OSError as e:
            if e.errno == errno.ELOOP:
                return "", words.NEW_ROOM_VOICE_LINK.format(name=p.name)
            text = ""
        except UnicodeDecodeError:
            text = ""
        if not text.strip():
            return "", words.NEW_ROOM_VOICE_FILE.format(name=p.name)
        if len(text) > most:
            return "", words.NEW_ROOM_VOICE_SIZE.format(name=p.name, most=most)
        return ("", words.NEW_ROOM_VOICE_WHERE.format(name=p.name)) if doctor.first_secret({"voice": text}, ()) else (text, "")

    async def tool_new_room(self, room: str, name: str, person: str, voice: str, who: str, said: str, like: str = "",
                            standing: str = "") -> dict[str, Any]:
        """The `new_room` tool (need 170): a person's room made from an owner room, on the owner's own words of this turn
        (owner_said), by `yerk room add`'s own road with no chat moved in (move.add: a channel of its own with the person let
        in, the layer written from the person template with the voice, never copied from the room it is made like, the block
        loaded and through the people guard before anything is written; no test webhook; like a room whose shell is trusted,
        with that room's tools and its own sandbox table, need 214: move.as_like), then served at once with nothing
        restarted, or left to setup's restart where only one serves it (serve_made). A name already a room or a layer, or one a
        room had before, a person not a Discord user id, a voice voice_of refuses, a `who` not one sentence of three words or
        more, or a `like` that is no person room on Discord: refused, and nothing made. One call at a time, setup's switch
        waiting too (rooms_lock), so a second reads the first one's block. With no words of the owner's this turn, made on their
        standing word for `like` alone (need 195: each room made ahead of its person took their words, and its jobs' word one
        more line once it was served), for the owner alone, MAKES_A_DAY a day (on_word); `standing` on or off keeps or takes
        back that word (makes_word)."""
        if not self.owner(room) or room not in self.rooms:
            return {"ok": False, "line": words.NEW_ROOM_OWNER_ONLY}
        if standing.strip():
            return self.makes_word(room, standing, like, said)
        if (word := self.owner_said(room, said) is None) and like.strip() not in self.makes(room):
            return {"ok": False, "line": words.PEOPLE_NOT_SAID}
        async with self.rooms_lock:          # from the name check until it is served or handed to a restart, the day's count too
            if word and (why := self.on_word(room, person)):
                return {"ok": False, "line": why}
            return await self.new_room(room, name, person, voice, who, like, word)

    def makes_word(self, room: str, want: str, like: str, said: str) -> dict[str, Any]:
        """new_room's `standing`: with `like`, the owner's standing word that a room made from `room` like it needs no words of
        theirs each time (on), or needs them again (off), on their own words of this turn (owner_said); with no `like`, the
        rooms it holds one for. Kept in its override, the daemon's own file (rooms.toml is never written)."""
        kept, like, rs = self.makes(room), like.strip().lstrip("#"), rooms(self.private, own=True)
        if not like:
            listed = ", ".join(words.STANDING_ONE.format(room=r, day=s.get("day", "")) for r, s in kept.items())
            return {"ok": True, "line": words.MAKES_NOW.format(rooms=listed or words.PEOPLE_NONE)}
        if (want := want.strip().lower()) not in words.MAKES_NEEDS:
            return {"ok": False, "line": words.MAKES_ON_OFF}
        if like not in (kinds := [x for x in rs if move.made_like(rs[x], True, move.answering(self.state, x, rs[x]))]):
            return {"ok": False, "line": words.NEW_ROOM_LIKE.format(like=words.no_paths(like)[:60], rooms=", ".join(kinds) or "none")}
        if (m := self.owner_said(room, said)) is None:
            return {"ok": False, "line": words.PEOPLE_NOT_SAID}
        if (like in kept) == (want == "on"):
            return {"ok": True, "line": words.MAKES_SAME.format(like=like, needs=words.MAKES_NEEDS[want])}
        now = datetime.now(self.memory.tz)
        kept.pop(like, None)
        new = [*kept.values(), *([{"like": like, "day": f"{now:%b} {now.day}", "by": f"m:{m.id}"}] if want == "on" else [])]
        change_override(self.state, room, lambda over: over.update(makes=new))
        log.info("new_room: room %s makes rooms like %s with%s the owner's words each time, on m:%s", room, like, " no" * (want == "on"), m.id)
        return {"ok": True, "line": (words.MAKES_ON if want == "on" else words.MAKES_OFF).format(like=like, most=MAKES_A_DAY)}

    def made_today(self, room: str) -> int:
        """The rooms `room` made on the owner's standing word today, by the count its override keeps (made_on)."""
        got, today = override(self.state, room).get("made"), datetime.now(self.memory.tz).date().isoformat()
        return got[1] if isinstance(got, list) and len(got) == 2 and got[0] == today and isinstance(got[1], int) else 0

    def on_word(self, room: str, person: str) -> str:
        """Why a room is not made on the owner's standing word, else "": a person other than the owner (an install with no
        owner's id set has none), or MAKES_A_DAY made on it today already."""
        me = discord_id(self.conf.get("discord", {}).get("owner"))
        if me is None or discord_id(person.strip().strip("<@!>")) != me:
            return words.MAKES_OWNER
        return words.MAKES_MOST.format(most=MAKES_A_DAY) if self.made_today(room) >= MAKES_A_DAY else ""

    def made_on(self, room: str, like: str, made: str) -> str:
        """A room made on the owner's standing word: counted for the day in `room`'s override, its one test sender given the
        word (senders), and the standing word for jobs `room` holds for `like` (standing) given to `made` too, by the same
        message; the line's end that says so."""
        now, kept = datetime.now(self.memory.tz), self.standing(room)
        jobs = {"standing": [*kept.values(), {"room": made, "day": f"{now:%b} {now.day}", "by": kept[like].get("by", "")}]} if like in kept else {}
        chat = {"room": made, "like": like, "day": f"{now:%b} {now.day}", "by": self.makes(room).get(like, {}).get("by", "")}
        count, senders = self.made_today(room) + 1, [*self.senders(room).values(), chat]
        change_override(self.state, room, lambda over: over.update(made=[now.date().isoformat(), count], senders=senders, **jobs))
        return words.MAKES_SENDER + (words.MAKES_JOBS.format(word=self.gates.word, like=like) if jobs else "")

    def senders(self, room: str) -> dict[str, dict[str, str]]:
        """The rooms `room` made on the owner's standing word whose one test sender (config's test-sender-make on its channel)
        it makes with no words of theirs, each with its entry (its room, its like, the day and the message that gave the
        word), while that word for its like stands (makes): kept in its override at the make (made_on), taken at its sender."""
        raw, word = override(self.state, room).get("senders"), self.makes(room)
        return {s["room"]: {k: str(v) for k, v in s.items()} for s in raw if isinstance(s, dict) and isinstance(s.get("room"), str)
                and (s["room"] in self.room_confs or s["room"] in self.made) and s.get("like") in word} if isinstance(raw, list) else {}

    def sender_word(self, room: str, to: str, back: dict[str, str] | None = None) -> dict[str, str] | None:
        """`to`'s entry in `room`'s senders taken out of its override before its one test sender is made, and returned (None:
        not there, so no word); with `back`, that entry put back, the make refused with nothing made."""
        kept = self.senders(room)
        got = kept.pop(to, None) if back is None else None
        change_override(self.state, room, lambda over: over.update(senders=[*kept.values(), *([back] if back else [])]))
        return got

    async def new_room(self, room: str, name: str, person: str, voice: str, who: str, like: str, word: bool = False) -> dict[str, Any]:
        """tool_new_room's own steps, under rooms_lock; a name Yerk writes a folder of in the private folder is never taken, nor one a
        room had before: its folder, with that person's uploads, sign-ins and added people, or its session, would be the new person's.
        `word`: made on the owner's standing word (made_on). Made, the room is served at once, with nothing restarted (serve_made):
        setup's restart serves it only where a room with a wall is in a reply or its serving failed, its line saying which, and a
        block a start would refuse is put back with nothing restarted."""
        n, pid, who = name.strip().lower().removesuffix("-on-yerk"), discord_id(person.strip().strip("<@!>")), " ".join(who.split())
        rs = rooms(self.private, own=True)
        if not logins.NAME.fullmatch(n) or f"{n}-on-yerk" in rs or n in move.OWN_NAMES or (self.private / n).exists():
            return {"ok": False, "line": words.NEW_ROOM_NAME.format(name=words.no_paths(name.strip())[:60])}
        if (self.state / "rooms" / f"{n}-on-yerk").exists() or f"{n}-on-yerk" in SessionTable(self.state / "sessions.json").load():
            return {"ok": False, "line": words.NEW_ROOM_BEFORE.format(name=f"{n}-on-yerk")}     # what it kept would be this person's
        if (most := walls.tmp_name_max(self.state)) >= len("a-on-yerk") and len(f"{n}-on-yerk") > most:   # its shell's sockets fit
            return {"ok": False, "line": words.NEW_ROOM_LONG.format(name=f"{n}-on-yerk", most=most - len("-on-yerk"))}
        if not pid:
            return {"ok": False, "line": words.NEW_ROOM_PERSON}
        text, why = self.voice_of(room, voice)
        if why:
            return {"ok": False, "line": why}
        if len(who.split()) < 3 or len(who) > WHO_MOST:
            return {"ok": False, "line": words.NEW_ROOM_WHO.format(most=WHO_MOST)}
        kinds = [x for x in rs if move.made_like(rs[x], True, move.answering(self.state, x, rs[x]))]   # those added by asking count
        if (like := like.strip() or (kinds[-1] if kinds else "")) not in kinds:
            return {"ok": False, "line": words.NEW_ROOM_LIKE.format(like=like or "none", rooms=", ".join(kinds) or "none")}
        before, said_lines, fault = setup.texts(self.private), list[str](), ""
        a = argparse.Namespace(room=n, source="", person=pid, voice="", voice_text=text, since=None, like=like, fresh=True,
                               dry_run=False, private=str(self.private), state=str(self.state), hook=False, who=who,
                               owner=self.owner_names[0] if self.owner_names else "the owner")
        try:
            code, no = await move.add(a, said_lines.append), ""
        except (SystemExit, Exception) as e:      # move.add's refusal in its own words, or a fault (Discord's): never the daemon's
            code, said_lines = 2, [*said_lines, str(e) or type(e).__name__]
            fault = "" if isinstance(e, SystemExit) else words.NEW_ROOM_FAILED[getattr(a, "step", "discord")]   # its words: the log's
            no = (words.NEW_ROOM_LIKE_UNREAD.format(like=like) if isinstance(e, move.Unread) else words.NEW_ROOM_DISCORD_DOWN
                  if move.down(e) else words.NEW_ROOM_DISCORD_NO if not isinstance(e, SystemExit) and type(e).__module__.startswith(
                      "discord") or str(e).startswith("Discord said no") else "")
        log.info("new_room: room %s made %s-on-yerk like %s for %s: exit %s; %s", room, n, like, pid, code, " | ".join(said_lines)[-600:])
        why, undone = fault or words.no_paths(said_lines[-1] if said_lines else str(code))[:300], getattr(a, "undone", "")
        if undone or code == 2 or (made := rooms(self.private, own=True).get(f"{n}-on-yerk")) is None:   # a fault is never said as made
            gone = words.NEW_ROOM_GONE if undone == "deleted" else words.NEW_ROOM_KEPT.format(room=f"{n}-on-yerk")
            return {"ok": False, "line": words.NEW_ROOM_STAYS.format(why=why, channel=gone, room=f"{n}-on-yerk") if undone and not getattr(
                a, "cut", True) else words.NEW_ROOM_UNDONE.format(why=why) if undone == "deleted" else words.NEW_ROOM_STRANDED.format(
                why=why, room=f"{n}-on-yerk") if undone else no or words.NEW_ROOM_NOT_MADE.format(why=why)}
        cid = str(made["channel"]).partition(":")[2]           # its channel, which a put-back deletes while nobody wrote in it
        change = {"name": f"{n}-on-yerk", "op": "added", "texts": before, "journal": None, "written": [n], "moved": [], "channel": cid}
        return await to_end(self.serve_made(room, like, change, cid, word, trusted(rs[like])))

    async def serve_made(self, room: str, like: str, change: dict[str, Any], channel: str, word: bool, tools: bool = False) -> dict[str, Any]:
        """new_room's last step, on a task of its own that no cancel of the call reaches (to_end): the room `change` added served at
        once (serve_new), or, where only a restart serves it, setup's restart as any change takes, its reason said first. One a
        start would refuse is put back with nothing restarted: its own block and folder, never a reminder or a setting another call
        wrote meanwhile, and its channel while nobody has written in it (setup.put_back); the line says what became of it.
        `tools`: made like a room whose shell is trusted, so with that room's tools and sandbox table, which its line says."""
        name = str(change["name"])
        self.made.add(name)
        what, why = await self.serve_new(name)
        if what == "refused":
            self.made.discard(name)
            back, line = {**change, "texts": {"rooms.toml": change["texts"]["rooms.toml"]}}, words.NEW_ROOM_REFUSED
            log.warning("new room %s: put back, a start would refuse it: %s", name, why)
            gone: dict[str, str] = {}
            try:
                gone = await asyncio.to_thread(setup.put_back, self.private, self.state, [back])
            except OSError:                              # what is left of it keeps yerkd from its next start: said, never a fault alone
                log.exception("new room %s: what it wrote could not be put back", name)
                line = words.NEW_ROOM_LEFT
            return {"ok": False, "line": line.format(why=why, room=name, channel=setup.channel_line(gone or {name: "kept"}))}
        jobs = self.made_on(room, like, name) if word else ""
        line = words.NEW_ROOM_MADE.format(room=name, like=like, channel=channel) + (words.NEW_ROOM_TOOLS.format(like=like) if tools else "")
        if what == "served":
            self.made.discard(name)                      # served: no restart is waited for
            said = {"word": self.gates.word, "like": like}
            return {"ok": True, "line": line + jobs.replace(words.MAKES_JOBS.format(**said), words.NEW_ROOM_JOBS.format(**said)) + "\n" + why}
        later = await asyncio.to_thread(setup.restarting, self.private, self.state, change, words.NEW_ROOM_BY_HAND)
        return {"ok": True, "line": "\n".join(x for x in (line + jobs, why, later) if x)}

    async def tool_config(self, room: str, kind: str, to: str = "", name: str = "", file: str = "", hook: str = "", said: str = "") -> dict[str, Any]:
        """The `config` tool: an owner room changes Yerk's own settings on the owner's own words of this turn (owner_said), one
        named change at a time under rooms_lock: a test sender added to yerkd.toml's [discord] test_senders and to the running
        channel's set at once, from a file of the room's work folder or a key the secrets folder keeps (test-sender-add),
        taken out (test-sender-remove), or made on a room's channel first (test-sender-make); a key moved from the work
        folder into the secrets folder (key-put); setup's restart, its outcome said in this room after it (restart). A
        refusal writes nothing anywhere, a write that fails among them. The answer, the log line and the ledger row (gate config)
        hold no address, token or key; the row's decision is done, refused, made (a webhook made and kept whose add was refused)
        or left (what the call could not take back, said in its line with the one way to take it back), and the answer's ok is
        true for done and made alone. Past the caller's checks the call runs on a task of its own that the call's cancel never
        reaches (config_run): a cancelled call still ends in its row."""
        kind = kind.strip().lower()
        ok: bool | str                       # True done, False refused, "made": a webhook made and kept, its add refused; "left"
        rule, word = kind if kind in CONFIG_KINDS else "unknown", False     # word: no words, a room made on the standing word's sender
        if not self.owner(room) or room not in self.rooms:
            ok, line, what = False, words.CONFIG_OWNER_ONLY, ""
        elif self.owner_said(room, said) is None and not (word := kind == "test-sender-make" and to.strip() in self.senders(room)):
            ok, line, what = False, words.PEOPLE_NOT_SAID, ""
        elif rule == "unknown":
            ok, line, what = False, words.CONFIG_KINDS, ""
        else:                                # the rest on its own task, shielded from this call's cancel: it ends in its row
            task = asyncio.get_running_loop().create_task(self.config_run(room, kind, to.strip(), name.strip(), file.strip(), hook.strip(), word))
            self.configs.add(task)
            task.add_done_callback(self.config_ended)
            return await asyncio.shield(task)
        return self.config_said(room, rule, ok, line, what)

    async def config_run(self, room: str, kind: str, to: str, name: str, file: str, hook: str, word: bool = False) -> dict[str, Any]:
        """tool_config past the caller's checks, on a task of its own that the call's cancel (the MCP client's
        notifications/cancelled) never reaches: rooms_lock, configure, the row and the log line, so a cancelled call ends as it
        would have, holding the lock until its last write ends and a second call waiting for it. Only yerkd's own stop past
        its cap cancels it (configs_end): its row then says what it reached (CUT), a write in flight run to its end first.
        `word`: the one test sender of a room made on the owner's standing word, its entry taken first (sender_word)."""
        CUT.set((False, words.CONFIG_STOPPED, ""))
        try:
            async with self.rooms_lock:          # new_room's and setup's lock: one change of Yerk's own files at a time
                ok: bool | str
                if (taken := self.sender_word(room, to) if word else None) is None and word:   # taken meanwhile, or the word
                    ok, line, what = False, words.PEOPLE_NOT_SAID, ""
                else:
                    ok, line, what = await self.configure(room, kind, to, name, file, hook)
                if taken:                        # its row names the word; a refusal made nothing, so its entry is put back
                    if ok is False:
                        self.sender_word(room, to, taken)
                    else:
                        line += "\n" + words.CONFIG_ON_WORD.format(like=taken.get("like", ""))
                    what = ", ".join([*([what] if what else []), f"on the standing word {taken.get('by', '')}"])
        except asyncio.CancelledError:
            self.config_said(room, kind, *CUT.get())
            raise
        return self.config_said(room, kind, ok, line, what)

    def config_said(self, room: str, rule: str, ok: bool | str, line: str, what: str) -> dict[str, Any]:
        """A config call's ledger row (gate config) and log line, and its answer: ok for done and made alone."""
        detail, r = ", ".join([rule, f"room {room}", *([what] if what else [])]), self.rooms.get(room)
        decision = ok if isinstance(ok, str) else "done" if ok else "refused"
        self.ledger.gate(room=room, session_id=r.rp.session_id if r and r.rp else "", turn=r.turn_key if r else "", gate="config",
                         decision=decision, tool="mcp__yerk__config", rule=rule, detail=detail)
        log.info("config: %s %s: %s", decision, detail, line)
        return {"ok": decision in ("done", "made"), "line": line}

    def config_ended(self, task: asyncio.Task[Any]) -> None:
        """A config call's task out of the set in flight; an error it ended in is named by its kind alone, never its text."""
        self.configs.discard(task)
        if not task.cancelled() and (e := task.exception()) is not None:
            log.warning("config: a call ended in an error, %s", type(e).__name__)

    async def configs_end(self, cap: float = CONFIG_CAP) -> None:
        """yerkd's stop, before the channel closes: each config call in flight ends with its row, `cap` seconds at most; one
        still running then is cancelled, and its row says what it reached (config_run), a write in flight run to its end."""
        if not (live := set(self.configs)):
            return
        _, late = await asyncio.wait(live, timeout=cap)
        for t in late:
            t.cancel()
        if late:
            await asyncio.wait(late, timeout=cap)

    async def configure(self, room: str, kind: str, to: str, name: str, file: str, hook: str) -> tuple[bool | str, str, str]:
        """tool_config's own steps, under rooms_lock: (done, or "made", its line, what the log and the ledger say of it: an id,
        the room whose channel it is, a key's name and length). A test sender's change never restarts."""
        if kind == "restart":                # no file changed: setup's restart, its lines kept for this room (setup.told)
            change: dict[str, Any] = {"name": "config restart", "op": "restart", "texts": setup.texts(self.private), "journal": None,
                                      "written": [], "moved": [], "room": room}
            try:
                line = await written(setup.restarting, self.private, self.state, change, words.CONFIG_BY_HAND)
            except OSError:                  # its waiting record not written, so nothing started; or one not taken out again
                if change in setup.waits(self.state).get("changes", []):
                    return "left", words.CONFIG_WAIT_LEFT, ""
                return False, words.CONFIG_NOT_WRITTEN, ""
            return not line.startswith(words.NOT_DONE), line, ""
        if kind == "key-put":
            return await written(self.key_put, room, name, file)
        if not isinstance(getattr(self.link, "test_senders", None), set):
            return False, words.CONFIG_NO_DISCORD, ""
        if kind == "test-sender-make":
            return await self.sender_make(to, name)
        if kind == "test-sender-remove":
            if not re.fullmatch(r"[0-9]{1,20}", hook):
                return False, words.CONFIG_ID, ""
            if why := await written(self.senders_write, hook := str(int(hook)), False):
                return refusal(why), why, f"id {hook}"
            self.link.test_senders.discard(int(hook))
            return True, words.CONFIG_REMOVED.format(id=hook), f"id {hook}"
        if file:
            got, _, why = await asyncio.to_thread(self.work_file, room, file, SENDER_MOST)
        elif logins.NAME.fullmatch(name):    # a key test-sender-make keeps: no link followed to it
            found = await asyncio.to_thread(workers.own_file, self.private / "secrets", f"{name}.webhook", most=SENDER_MOST + 1)
            got, why = found or b"", "" if found else words.CONFIG_NO_KEY.format(name=name)
        else:
            got, why = b"", words.CONFIG_FROM
        address = got.decode("utf-8", "replace").strip()
        if why or len(got) > SENDER_MOST or not WEBHOOK.fullmatch(address):
            return False, why or words.CONFIG_NOT_HOOK, ""
        return await self.sender_add(address)

    async def sender_add(self, address: str) -> tuple[bool | str, str, str]:
        """test-sender-add from a webhook's address (WEBHOOK): Discord asked for the webhook (webhook_get) for its channel, which
        must be a room's in rooms.toml; then yerkd.toml (senders_write) and the running channel's set. The address, and an
        error's text that could hold it, are said nowhere."""
        wid = str(int(address.split("/webhooks/")[1].split("/")[0]))
        try:
            got = await self.webhook_get(address)
        except Exception as e:
            return False, words.CONFIG_HOOK_UNKNOWN if getattr(e, "status", 0) in (401, 404) else words.CONFIG_HOOK_DOWN, f"id {wid}"
        try:
            rs = dict(load_toml(self.private / "rooms.toml").get("rooms") or {})
        except (OSError, ValueError):
            rs = {}
        cid = str(got.get("channel_id") or "")
        to = next((n for n, c in rs.items() if isinstance(c, dict) and str(c.get("channel", "")) == f"discord:{cid}"), "") \
            if str(got.get("id", "")) == wid and cid.isdigit() else ""
        if not to:
            return False, words.CONFIG_NO_ROOM, f"id {wid}"
        if why := await written(self.senders_write, wid, True):
            return refusal(why), why, f"id {wid}"
        self.link.test_senders.add(int(wid))
        said = to if str(rs[to].get("privacy", "owner")) == "owner" else words.CONFIG_PERSON.format(room=to)
        return True, words.CONFIG_ADDED.format(id=wid, room=said), f"id {wid}, {to}'s channel"

    async def webhook_get(self, address: str) -> dict[str, Any]:
        """Discord's record of a webhook, by a GET on its own address (the address carries its token; no bot token is sent),
        10 s, no redirect followed. Its error's text is never said: an HTTP error's names the address."""
        import aiohttp
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s, s.get(address, allow_redirects=False) as r:
            r.raise_for_status()
            return dict(await r.json())

    async def webhook_drop(self, address: str) -> None:
        """A webhook this install made taken back, by a DELETE on its own address (its token; no bot token sent), 10 s, no
        redirect followed: test-sender-make's, when its address could not be kept. Its error's text is never said."""
        import aiohttp
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s, s.delete(address, allow_redirects=False) as r:
            r.raise_for_status()

    async def webhook_unmake(self, wid: int) -> None:
        """A webhook this install made taken back by its id, through the bot's own client (a DELETE on /webhooks/{id}, the bot's
        token, as it made it): test-sender-make's, when Discord's answer to the make held no address. Its error's text is
        never said."""
        import discord
        await self.link.client.http.request(discord.http.Route("DELETE", "/webhooks/{webhook_id}", webhook_id=wid))

    async def webhook_make(self, cid: int, *, name: str) -> dict[str, Any]:
        """A webhook named `name` made by the bot on channel `cid` with ONE request, never sent again: a POST on the channel's
        webhooks with the bot's own token, 10 s, no redirect followed. The bot's own client sends a POST again after a 5xx or
        a dropped link, so a try Discord made one on whose answer was lost would sit beside the next try's answer, a no after
        it read as nothing made. An answer outside the 200s raises WebhookNo with its status alone: no text, no token."""
        import aiohttp
        import discord
        http = self.link.client.http
        head = {"Authorization": f"Bot {http.token}", "User-Agent": http.user_agent}
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s, \
                s.post(f"{discord.http.Route.BASE}/channels/{cid}/webhooks", json={"name": name}, headers=head, allow_redirects=False) as r:
            if not 200 <= r.status < 300:
                raise WebhookNo(r.status)
            return dict(await r.json())

    def senders_write(self, wid: str, add: bool) -> str:
        """yerkd.toml's [discord] test_senders with id `wid` added or taken out by its own one line (setup.senders): a 0600 copy
        of the file as it was in the private folder's backups/ first, then the file written through write_private with its own
        mode, read back, and put back as it was, refused, when it does not read or anything in it but that array moved. Its
        bytes as they are, read and written with no line ending changed. A refusal leaves nothing of the call: a put back, or a
        write that fails, takes the call's backup out, and backups/ when the call made it; a put back that fails keeps it. ""
        when written, else why not; an id there already to add, or not there to take out, is refused."""
        p, folder = self.private / "yerkd.toml", self.private / "backups"
        try:
            raw = p.read_bytes()
            text = raw.decode()
            old = tomllib.loads(text)
        except (OSError, ValueError):
            return words.CONFIG_NO_TABLE
        if not isinstance(d := old.get("discord"), dict):
            return words.CONFIG_NO_TABLE
        ids = list(d.get("test_senders") or [])
        if (wid in [str(x) for x in ids]) == add:
            return (words.CONFIG_SENDER_THERE if add else words.CONFIG_NOT_SENDER).format(id=wid)
        ids = [*ids, int(wid)] if add else [x for x in ids if str(x) != wid]
        try:
            new = setup.senders(text, ids)
        except ValueError:
            return words.CONFIG_NO_TABLE
        made, wrote, mode = not folder.is_dir(), False, 0o600
        bk = folder / f"yerkd.toml.pre-config-{datetime.now():%Y-%m-%d-%H%M%S-%f}"
        try:
            folder.mkdir(mode=0o700, exist_ok=True)
            write_private(bk, raw)
            write_private(p, new.encode(), mode := stat.S_IMODE(p.stat().st_mode))
            wrote = True
            try:
                moved = tomllib.loads(p.read_bytes().decode()) != {**old, "discord": {**d, "test_senders": ids}}
            except ValueError:
                moved = True
            if not moved:
                return ""
            why = words.CONFIG_PUT_BACK
        except OSError:
            why = words.CONFIG_NOT_WRITTEN
        if wrote:
            try:
                write_private(p, raw, mode)  # put back: the file's own bytes
            except OSError:
                return words.CONFIG_NOT_PUT_BACK
        try:
            bk.unlink(missing_ok=True)
        except OSError:                      # the call's own backup there still: said, so the call is left
            return why + "\n" + words.CONFIG_STAYS.format(what=words.CONFIG_COPY)
        unmade(None, bk, folder if made else None)
        return why

    async def sender_make(self, to: str, name: str) -> tuple[bool | str, str, str]:
        """test-sender-make, each step its own: the secrets folder's `name`.webhook reserved first (O_EXCL, O_NOFOLLOW, 0600,
        empty: one there already, or any error, refuses with nothing made); then a webhook named `name` made by the bot in one
        request (webhook_make) on room `to`'s Discord channel (a make that fails takes the reservation back; one whose answer holds no id or
        token is taken back by its id); then its address written into the reservation, the one open of that file in the call,
        while it is still that file, empty, 0600 and its one link (a write that fails takes the reservation back, a name
        another took or changed meanwhile is left as it is, and either takes the webhook back on its own address); then added
        as test-sender-add adds one. An add refused after the make is no refused call: "made", the webhook and its key kept
        and said. A webhook that could not be taken back is "left", never refused: said, with the one way to remove it.
        Discord's refusal for want of Manage Webhooks names that permission."""
        try:
            conf = (load_toml(self.private / "rooms.toml").get("rooms") or {}).get(to)
        except (OSError, ValueError):
            conf = None
        kind, _, cid = str(conf.get("channel", "") if isinstance(conf, dict) else "").partition(":")
        if kind != "discord" or not cid.isdigit():
            return False, words.CONFIG_NO_CHANNEL, ""
        if not logins.NAME.fullmatch(name):
            return False, words.CONFIG_NAME, ""
        kept, key = self.private / "secrets" / f"{name}.webhook", f"key {name}.webhook"
        made = None if kept.parent.is_dir() else kept.parent
        try:
            kept.parent.mkdir(mode=0o700, exist_ok=True)
        except OSError:
            return False, words.CONFIG_NOT_WRITTEN, key
        try:                                 # the reservation, before anything is made
            fd = os.open(kept, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except OSError as e:
            unmade(None, kept, made)
            return False, words.CONFIG_HOOK_THERE.format(name=name) if e.errno in (errno.EEXIST, errno.ELOOP) else words.CONFIG_NOT_WRITTEN, key
        CUT.set(("left", words.CONFIG_STOPPED_MAKE.format(name=name, room=to), f"{to}'s channel"))     # cut from here: one may be made
        try:
            hook = await self.webhook_make(int(cid), name=name)
        except Exception as e:               # its text never said
            gone, status = unmade(fd, kept, made), getattr(e, "status", 0)
            if isinstance(status, int) and 400 <= status < 500:      # Discord's own no: nothing was made
                no = words.CONFIG_NO_WEBHOOKS.format(room=to) if status == 403 else words.CONFIG_DISCORD_NO
                return *taken_back(gone, no, f"{name}.webhook in the secrets folder"), f"{to}'s channel"
            maybe = words.CONFIG_HOOK_MAYBE.format(name=name, room=to)  # a 5xx, a dropped link, a timeout: one may be made
            return "left", taken_back(gone, maybe, f"{name}.webhook in the secrets folder")[1], f"{to}'s channel"
        except BaseException:                # the call cancelled while Discord makes it: the reservation taken back too
            unmade(fd, kept, made)
            raise
        wid = str(hook.get("id", "")) if isinstance(hook, dict) else ""
        address = f"https://discord.com/api/webhooks/{wid}/{hook.get('token', '')}" if isinstance(hook, dict) else ""
        if not WEBHOOK.fullmatch(address):   # made, its answer without its id or its token: taken back by its id, else said
            gone = unmade(fd, kept, made)
            what = f"{to}'s channel" + (f", id {wid}" if (by := re.fullmatch(r"[0-9]{1,20}", wid)) else "")
            try:
                if not by:
                    raise LookupError("no id")
                await self.webhook_unmake(int(wid))
            except Exception:                # its text never said
                return "left", taken_back(gone, words.CONFIG_HOOK_UNSAID.format(name=name, room=to), f"{name}.webhook in the secrets folder")[1], what
            return *taken_back(gone, words.CONFIG_HOOK_HALF.format(name=name), f"{name}.webhook in the secrets folder"), what
        try:                                 # into the reservation alone, while it is that file, empty, 0600 and its one link
            st, at = os.fstat(fd), os.lstat(kept)                         # the name first: one removed meanwhile is no other's
            if st.st_size or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) != 0o600 or not os.path.samestat(st, at):
                raise FileExistsError(errno.EEXIST, "taken")                  # another's took it, linked it or opened it meanwhile
            fill(fd, (address + "\n").encode())
        except OSError as e:
            gone = unmade(fd, None if isinstance(e, FileExistsError) else kept, made)     # another's bytes are never removed
            try:                             # its address kept nowhere: the webhook taken back on that address
                await self.webhook_drop(address)
            except Exception:                # its text never said
                return "left", taken_back(gone, words.CONFIG_HOOK_LEFT.format(name=name, room=to), f"{name}.webhook in the secrets folder")[1], key
            no = words.CONFIG_HOOK_THERE.format(name=name) if isinstance(e, FileExistsError) else words.CONFIG_NOT_WRITTEN
            return *taken_back(gone, no, f"{name}.webhook in the secrets folder"), key
        with contextlib.suppress(OSError):
            os.close(fd)
        CUT.set(("made", "\n".join([words.CONFIG_MADE.format(name=name, room=to), words.CONFIG_STOPPED, words.CONFIG_ADD_LATER.format(name=name)]), key))
        ok, line, what = await self.sender_add(address)
        line = words.CONFIG_MADE.format(name=name, room=to) + "\n" + line
        if ok is True:
            return True, line, f"{key}, {what}"
        return "left" if ok == "left" else "made", line + "\n" + words.CONFIG_ADD_LATER.format(name=name), f"{key}, {what}"

    def work_file(self, room: str, file: str, most: int) -> tuple[bytes, tuple[str, ...], str]:
        """A file of `room`'s own work folder for the config tool: (its bytes, its parts below the folder, ""), the path matched
        to the folder as written or resolved, then read through no link anywhere below it (workers.own_file); or (b"", (), why
        not): outside the folder or holding `..`; no regular file of bytes reached so (a link that leads out, or any link);
        past `most` bytes."""
        written = self.state / "rooms" / room / "work"
        work, p = written.resolve(), written / Path(file).expanduser()       # an absolute path stands as it is
        parts = next((p.relative_to(x).parts for x in (written, work) if p.is_relative_to(x)), ())
        if not parts or ".." in parts:
            return b"", (), words.CONFIG_FILE_WHERE
        if not (got := workers.own_file(work, *parts, most=most + 1)):
            return b"", (), words.CONFIG_FILE_NONE
        return (b"", (), words.CONFIG_FILE_SIZE.format(most=most)) if len(got) > most else (got, parts, "")

    def key_put(self, room: str, name: str, file: str) -> tuple[bool | str, str, str]:
        """key-put: the file at `file` in `room`'s work folder (work_file, KEY_MOST bytes at most) moved into the private secrets
        folder as key `name` (O_EXCL, 0600), read back equal by SHA-256, then the work folder's file removed through no link.
        A name there already is refused, and so is the name of any of the install's own key files (secrets_at), whatever its
        spelling (case, dots, hyphens and underscores aside). Its next call reads it."""
        if not logins.NAME.fullmatch(name):
            return False, words.CONFIG_NAME, ""
        if re.sub(r"[^0-9a-z]", "", name) in {re.sub(r"[^0-9a-z]", "", f.name.casefold()) for f in self.secrets_at()[1]}:
            return False, words.CONFIG_KEY_OWN.format(name=name), f"key {name}"
        if os.path.lexists(key := self.private / "secrets" / name):
            return False, words.CONFIG_KEY_THERE.format(name=name), f"key {name}"
        got, parts, why = self.work_file(room, file, KEY_MOST)
        if why:
            return False, why, f"key {name}"
        made = None if key.parent.is_dir() else key.parent
        try:
            key.parent.mkdir(mode=0o700, exist_ok=True)
        except OSError:
            return False, words.CONFIG_NOT_WRITTEN, f"key {name}"
        try:
            fd = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except OSError as e:
            unmade(None, key, made)
            return False, words.CONFIG_KEY_THERE.format(name=name) if e.errno in (errno.EEXIST, errno.ELOOP) else words.CONFIG_NOT_WRITTEN, f"key {name}"
        try:                                 # a write that fails, or a key read back unequal: the key taken out, the source kept
            fill(fd, got)
            equal = hashlib.sha256(key.read_bytes()).digest() == hashlib.sha256(got).digest()
        except OSError:
            equal = None
        if not equal:
            no = words.CONFIG_KEY_UNEQUAL if equal is False else words.CONFIG_NOT_WRITTEN
            return *taken_back(unmade(fd, key, made), no, f"key {name} in the secrets folder"), f"key {name}"
        with contextlib.suppress(OSError):
            os.close(fd)
        try:                                 # the source, removed at the folder it was read from: no link on the way
            at = nolink.pinned((self.state / "rooms" / room / "work").resolve(), *parts[:-1], make=False)
            try:
                os.unlink(parts[-1], dir_fd=at)
            finally:
                os.close(at)
            line = words.CONFIG_KEY_PUT
        except OSError:
            line = words.CONFIG_KEY_LEFT
        return True, line.format(name=name, n=len(got)), f"key {name}, {len(got)} bytes"

    async def told_soon(self) -> None:
        """say_told on a task of its own, a start-up step after recovery: the steps after it never wait on a restart."""
        task = asyncio.get_running_loop().create_task(self.say_told())
        self.later.add(task)
        task.add_done_callback(self.later.discard)

    async def say_told(self, wait: float = 120.0, every: float = 2.0) -> None:
        """setup.restart's lines for a change the config tool asked (setup.told), each said in the room that asked when that room
        is the owner's at this start, else in the machine room when it is the owner's, else in the log alone: never in a room
        with people, whatever the room was when the change was asked. Then the file removed: once no change waits for the
        restart that started this yerkd, which keeps its line before that change leaves the list, `wait` s at most."""
        end = time.monotonic() + wait
        while setup.waits(self.state).get("changes") and time.monotonic() < end:
            await asyncio.sleep(every)
        machine = next((n for n, c in self.room_confs.items() if c.get("role") == "machine" and n in self.channels), "")
        home = machine if self.owner(machine) else ""          # the machine room only when it is the owner's
        for t in setup.told_lines(self.state):
            if not (to := t["room"] if t["room"] in self.channels and self.owner(t["room"]) else home):
                log.warning("config: no room of the owner's to say it in: %s", t["line"])
                continue
            try:
                await self.channels[to].notify(to, t["line"])
            except Exception:
                log.exception("config: not said in %s: %s", to, t["line"])
        (self.state / setup.TOLD).unlink(missing_ok=True)

    def texting_read(self, file: Path, op: str, key: str, day: str) -> dict[str, Any]:
        """`sheet`: a person's sheet and standing release; `log`: their texts and decisions on `day` (YYYY-MM-DD, default
        today), a dry one marked; `why`: the newest decision and the writer's whole reason, kept past a close. Nothing is written."""
        try:
            who = tpeople.load(file)
            on = datetime.strptime(day, "%Y-%m-%d").date() if op == "log" and day else datetime.now(self.memory.tz).date()
        except (OSError, ValueError) as e:
            return {"ok": False, "line": str(getattr(e, "strerror", None) or e)}
        if (p := who.people.get(key)) is None:
            return {"ok": False, "line": words.TEXTING_NO_ONE.format(key=key, keys=", ".join(who.people))}
        if op == "sheet":
            s = who.sheets[key]
            return {"ok": True, "person": key, "first": p.first, "release": p.release, "on_file": tpeople.sheet_file(file, p).is_file(),
                    "open": list(s.open), "knows": [{"fact": f, "source": src} for f, src in s.knows], "night": s.night,
                    "reacts": list(s.reacts), "unanswered_share": s.unanswered_share, "pacing": s.pacing, "card": s.card}
        def at(t: float, form: str = "%H:%M") -> str:
            return datetime.fromtimestamp(t, self.memory.tz).strftime(form)
        def said(r: dict[str, Any]) -> str:
            return (words.TEXTING_LOG if "person" in r else words.TEXTING_LOG_IN).format(
                at=at(r["t"]), who="the owner" if r.get("sender") == "owner" else p.first, chars=r.get("chars"), state=r["state"],
                dry=" (dry)" if r.get("mode") == "dry" else "", reason=r.get("reason") or r.get("decision") or "no reason yet")
        if op == "why":
            row = (r := self.ledger.texting_last(key)) and {      # the check's reason when it held it, else the writer's whole: both kept past a close
                **r, "reason": json.loads(r["verdict"] or "{}").get("reason") or r["why"] or r["reason"]}
            return {"ok": True, "line": f"{at(row['t'], '%Y-%m-%d')} {said(row)}" if row else words.TEXTING_NO_WHY.format(first=p.first)}
        start = datetime.combine(on, datetime.min.time(), self.memory.tz)
        return {"ok": True, "day": str(on), "lines": [said(r) for r in self.ledger.texting_day(key, start.timestamp(),
                                                                                            (start + timedelta(days=1)).timestamp())]}

    async def tool_texts(self, room: str, limit: int = 0, who: str = "", since: Any = "", until: Any = "") -> dict[str, Any]:
        """The `texts` tool: the owner's recent texts, read from the Mac's Messages database (inbox.read), from an owner's
        room only. With the Mac awake the copy on the box is refreshed first and the answer is live; with it asleep the
        answer is the last copy and says that copy's time, so a stale answer is never passed off as a fresh one. Narrowed
        to one person (`who`) or to a time (`since`, `until`), it is texts_of's."""
        if not self.owner(room) or room not in self.rooms:
            return {"ok": False, "error": words.TEXTS_OWNER_ROOMS}
        if not (host := self.mac_host()):
            return {"ok": False, "error": words.TEXTS_NO_SETUP}
        n = max(1, min(limit or inbox.SHOW, inbox.LIMIT))
        if str(who).strip() or since or until:
            return await self.texts_of(room, host, n, str(who), since, until)
        fresh = await asyncio.to_thread(inbox.refresh, self.state, host)    # try the Mac now; it copies when awake
        copy = fresh or await asyncio.to_thread(inbox.read_copy, self.state)
        if copy is None:
            return {"ok": False, "awake": fresh is not None, "error": words.TEXTS_NONE}
        awake, at = fresh is not None, float(copy.get("at") or 0.0)
        note = words.TEXTS_LIVE if awake else words.TEXTS_FROM_COPY.format(when=words.since(max(0.0, time.time() - at)))
        log.info("texts: %s, %s, %d message(s)", room, "live" if awake else "from the copy", len(copy["messages"]))
        return {"ok": True, "awake": awake, "at": at, "as_of": note, "messages": copy["messages"][:n]}

    async def texts_of(self, room: str, host: str, n: int, who: str, since: Any, until: Any) -> dict[str, Any]:
        """tool_texts narrowed to one person (`who`, a number or an address: inbox.person) or to a time (`since` and
        `until`, in the owner's zone: inbox.moment): the newest `n` of those, read on the Mac for them alone (inbox.where),
        since the newest of everyone together is a list one busy thread fills; one more is asked for, so `more` says an
        older one matches too. With the Mac away they are cut out of the last copy (inbox.kept), and `as_of` says where
        that copy ends when it may be too short to hold them (inbox.stops), so none found there is never told as none
        sent. A `who` that is no number or address, or a time that is none, is refused before anything is read."""
        key, span = inbox.person(who), list[float]()          # "" with no person named: a time alone narrows it
        if who.strip() and not key:
            return {"ok": False, "error": words.TEXT_NO_HANDLE.format(given=words.line(words.no_paths(who), 60))}
        for given in (since, until):
            try:
                span.append(inbox.moment(given, self.memory.tz))
            except (ValueError, OverflowError):
                return {"ok": False, "error": words.TEXTS_NO_TIME.format(given=words.line(words.no_paths(str(given)), 40))}
        start, end = span
        got = await asyncio.to_thread(inbox.read, host, limit=n + 1, who=key, since=start, until=end)
        if awake := bool(got.get("ok")):
            found, at, note = got["messages"], time.time(), words.TEXTS_LIVE
        elif (copy := await asyncio.to_thread(inbox.read_copy, self.state)) is None:
            return {"ok": False, "awake": False, "error": words.TEXTS_NONE}
        else:
            found, at = inbox.kept(copy["messages"], key, start, end), float(copy.get("at") or 0.0)
            note = words.TEXTS_FROM_COPY.format(when=words.since(max(0.0, time.time() - at)))
            if oldest := inbox.stops(copy["messages"], start):
                note += words.TEXTS_COPY_STOPS.format(n=inbox.LIMIT, when=words.since(max(0.0, time.time() - oldest)))
        log.info("texts: %s, %s, narrowed, %d message(s)", room, "live" if awake else "from the copy", len(found[:n]))
        return {"ok": True, "awake": awake, "at": at, "as_of": note, "messages": found[:n], **({"more": True} if len(found) > n else {})}

    def own_paths(self) -> list[Path]:
        """Yerk AI's own, which no delete touches: its code, its state and private folders, the memory, its backups, each account's folder and the files of
        each room with people (people_paths), a layer of its own outside the private folder too. The workers' folders on a disk of their own are
        asked apart (workers_disk): of what stands there they alone are Yerk AI's."""
        from . import backup                # not at the top: backup reads this module's neighbours
        return [REPO, self.private, self.state, self.memory.root, backup.settings(self.private, self.state)[0], *(a.config_dir for a in self.accounts),
                *(Path(p) for ps in self.people_paths.values() for p in ps)]

    def workers_disk(self) -> Path | None:
        """The folder workers' grounds are in ([workers] scratch), None without one: no delete takes that folder, a worker's folder in it (a
        worker may stand there now, and the sweep empties it) or what is in one (deletes.ground). What else stands there is no worker's: an
        owner room's shell writes that disk too, and the copies its own trials left there go by the delete tool, on the same hold."""
        return workers.scratch(dict(self.conf.get("workers", {})), self.state)

    def delete_refusal(self, room: str, paths: list[str]) -> str:
        """Why a delete of `paths` from `room` cannot go, "" when it can: asked at the gate, so the owner is never asked to
        approve one that would not run, and again by the tool."""
        if not self.owner(room):
            return words.DELETE_OWNER_ROOMS
        mounted, own, disk = deletes.mounts(), self.own_paths(), self.workers_disk()
        return next((w for p in paths if (w := deletes.why(p, own, Path.home(), mounted, self.keep, disk))), "" if paths else words.DELETE_NO_PATHS)

    def trash_refusal(self, path: str) -> str:
        """Why a plain delete of `path`, outside the work folder, is never moved into the trash of an owner room without the delete-outside
        rule, "" when it may be (pre_tool): what no delete takes (deletes.why), and whatever else stands in the folder workers' grounds are
        in. That trash is on the work folder's disk, so a move from the workers' disk would copy onto it what was put there to spare it,
        and keep it the trash's days: the line names the delete tool, which frees it where it stands."""
        disk = self.workers_disk()
        if why := deletes.why(path, self.own_paths(), Path.home(), deletes.mounts(), self.keep, disk):
            return why
        return words.DELETE_DISK.format(path=path) if disk is not None and disk in Path(path).parents else ""

    async def tool_delete(self, room: str, paths: list[str]) -> dict[str, Any]:
        """The `delete` tool: whole paths outside the room's work folder deleted for good by the daemon (deletes.run), whose
        shell is not the room's sandbox, from an owner's room only: at once in a room whose list drops the delete-outside rule
        (its gates_off), what delete_refusal names still refused; else only as the exact call that gate showed the owner and
        released on their word, once (a hook that failed open deletes nothing); its outcome a gate row."""
        if why := self.delete_refusal(room, paths) if room in self.rooms else words.DELETE_OWNER_ROOMS:
            return {"ok": False, "error": words.NOT_DELETED.format(why=why)}
        if "delete-outside" in self.room_gates.get(room, self.gates).external:        # kept: the call the gate released, once
            if (room, key := gates.call_key(deletes.TOOL, {"paths": paths})) not in self.released:
                return {"ok": False, "error": words.DELETE_NOT_RELEASED}
            self.released.discard((room, key))
        r = await asyncio.to_thread(deletes.run, paths, self.own_paths(), Path.home(), self.keep, self.workers_disk())
        how, rp = "deleted" if r["ok"] else "partly" if r["deleted"] else "failed", self.rooms[room].rp
        self.ledger.gate(room=room, session_id=rp.session_id if rp else "", turn=self.rooms[room].turn_key, gate="delete", decision=how,
                         tool=deletes.TOOL, rule="delete-outside", detail=f"{len(r['deleted'])} of {len(paths)}, {r['freed']} freed: "
                         f"{', '.join(paths)}"[:300])
        log.info("delete: %s, %s, %d of %d path(s), %s freed", room, how, len(r["deleted"]), len(paths), r["freed"])
        return r

    async def pictures(self, req: dict[str, Any]) -> dict[str, Any]:
        """`yerk pictures backfill ROOM`: the owner room's pictures with no sidecar (at most `limit`), BATCH to a Yerk worker on the
        room's own account and model unless the command names others (pictures.RUNS_ON), one batch at a time (pictures_done
        starts the next), so the account's other workers wait for one batch at most. A model off the install's list is refused
        here, an alias made its full id as a booked job's is; an account or a level Workers.start refuses; either way nothing
        starts and the room holds no chain. The card is in the machine room, the worker's folder bound to the room's work
        folder. `root`: the pictures under a folder the room lists (`read` or `also`, pictures.root_of), each sidecar beside its
        picture; no bind."""
        room = str(req.get("room") or "")
        if room not in self.rooms or not self.owner(room):
            return {"ok": False, "error": words.PICTURES_PERSON.format(room=room)}
        root: Path | None = None
        if req.get("root") and (root := pictures.root_of(self.private, self.state, room, self.room_confs[room], str(req["root"]))) is None:
            return {"ok": False, "error": words.PICTURES_NOT_LISTED.format(room=room, folder=req["root"])}
        on = {k: v for k in pictures.RUNS_ON if (v := str(req.get(k) or "").strip())}
        if want := on.get("model", ""):
            if (full := self.models.get(want.lower()) or want) not in self.models.values():
                listed = ", ".join(f"{a} ({words.model_name(m)})" for a, m in self.models.items())     # as the model command lists it
                return {"ok": False, "error": words.NOT_LISTED.format(model=want, models=listed)}
            on["model"] = full
        if any(self.backfill_of(row) == room for row in self.workers.live.values()):       # running or in line: one chain a room
            return {"ok": False, "error": words.PICTURES_RUNNING.format(room=room)}
        todo = pictures.pending(root or self.state / "rooms" / room / "work" / "inbox", root is not None)[:int(req.get("limit") or 0) or None]
        if not todo:
            return {"ok": True, "room": room, "pictures": 0, "line": words.PICTURES_NONE.format(room=room, where=root or "its inbox")}
        out = await self.picture_batch(room, pictures.batches(todo), 1, str(root or ""), **on)
        return {**out, "pictures": len(todo), "batches": -(-len(todo) // pictures.BATCH)}

    async def picture_batch(self, room: str, rest: list[list[str]], n: int, root: str = "", account: str = "", model: str = "",
                            effort: str = "") -> dict[str, Any]:
        """One batch's worker. `account`, `model` (a full id) and `effort`, each one the command named, go in the job too, so the
        next batch runs on the same; one not named is the room's own model, the account the room would use for the model, and
        the level any worker gets (Workers.start)."""
        runs = model or room_settings(self.room_confs[room], self.state, room, self.models)["model"][0]
        acct = account or self.rooms[room]._account(runs).name
        card = next((r for r, c in self.room_confs.items() if c.get("role") == "machine" and r in self.channels), room)
        pics, of = [Path(p) for p in rest[0]], n - 1 + len(rest)
        job = {"room": room, "n": n, "of": of, "rest": rest, **({"root": root} if root else {}),
               **{k: v for k, v in (("account", account), ("model", model), ("effort", effort)) if v}}
        return await self.workers.start(card, pictures.brief(room, pics, self.memory.tz, n, of, Path(root) if root else None),
                                        account=acct, model=runs, effort=effort, tasks=[f"{p.parent.name}/{p.name}" for p in pics],
                                        more={"pictures": job, **({} if root else {"bind": room})})

    @staticmethod
    def backfill(row: dict[str, Any]) -> dict[str, Any] | None:
        """A worker's pictures backfill batch, from the worker.json the daemon wrote; None for any other worker."""
        try:
            job = json.loads((Path(row["staging"]) / "worker.json").read_text()).get("pictures")
        except (OSError, ValueError):
            return None
        return job if isinstance(job, dict) else None

    def backfill_of(self, row: dict[str, Any]) -> str:
        return str((self.backfill(row) or {}).get("room") or "")

    async def pictures_done(self, row: dict[str, Any], end: dict[str, Any]) -> bool:
        """A backfill batch's end (workers.hooks): one line to the machine room, then the next batch when this one finished
        clean; never a relay turn. False for any other worker."""
        if (job := self.backfill(row)) is None:
            return False
        room, n, of, rest = str(job["room"]), int(job["n"]), int(job["of"]), list(job["rest"])
        mine, top = [Path(p) for p in rest[0]], Path(str(job["root"])) if job.get("root") else self.state / "rooms" / room
        filed, left = sum(pictures.kept_private(top, p) for p in mine), rest[1:]   # 0600, never through a link
        then = words.PICTURES_DONE
        if left and end["exit"] == "done" and room in self.rooms:
            started = await self.picture_batch(room, left, n + 1, str(job.get("root") or ""),     # what its first batch was given
                                               **{k: str(job[k]) for k in pictures.RUNS_ON if job.get(k)})
            then = words.PICTURES_NEXT.format(n=n + 1) if started.get("ok") else words.PICTURES_STOP.format(left=sum(map(len, left)))
        elif left:
            then = words.PICTURES_STOP.format(left=sum(map(len, left)))
        how = workers.settled_state(row, workers.tasks_of(Path(row["tasks"])), end)[1]
        line = words.PICTURES_BATCH.format(room=room, n=n, of=of, how=how, filed=filed, count=len(mine), then=then)
        self.ledger.worker_set(str(row["id"]), relay="skipped", relay_note=await self.posted(str(row["room"]), line, "pictures backfill"))
        log.info("%s", line)
        return True

    async def posted(self, to: str, line: str, what: str, where: str = words.LINE_MACHINE) -> str:
        """A worker's end in one line in its room, never a relay turn; an error posting it is swallowed. The worker row's note
        from what happened: the line went (to `where`, as the note names the room), or it could not be posted and why."""
        why = words.NO_CHANNEL_HERE.format(room=to)
        if to in self.channels:
            try:
                await self.channels[to].notify(to, line)
                return words.LINE_WENT.format(what=what, where=where)
            except Exception as e:
                why = words.line(str(e) or type(e).__name__, 160)
        return words.LINE_NOT_POSTED.format(what=what, why=why)

    async def need_build(self, req: dict[str, Any], hand: bool = False) -> dict[str, Any]:
        """`yerk needs build DAY N`: the need's brief (needs.brief) to a builder worker on [needs] account, else [curate]
        account, else the workers' own pick, its card in the machine room. One builder a need: the need is claimed under the
        lock, so only one filed, queued, held or stuck starts one (the pipeline's road from there, pipeline.py); one held as a test
        sender's message filed it (needs.HELD) only on the hand road, so no road of the pipeline's ever starts it. A builder that
        cannot start holds the need with why under [needs] auto, as a fix's or a read's does; on the hand road it is filed. The
        hand road (`hand`) is never held, so its builder starts past the machine's hold as a start given `now` does. Its claim of
        a turned-down rider whose need is on file takes it back to riding it instead (needs.back, need_back's rule): no builder.
        A builder whose launch was held as its account rests by then (Pipeline.launched, which put the need back) waits, as one
        with no account; the hand road's is never held so (its spec says `hand`)."""
        day, n = str(req.get("day") or ""), int(req.get("n") or 0)
        if (acct := self.pipeline.account() if hand else await self.pipeline.spare("build")) is None:
            return {"ok": False, "waits": True, "error": words.NEED_NO_ACCOUNT, "day": day, "n": n}   # nothing claimed: it waits
        if needs.refused(got := await asyncio.to_thread(needs.update, self.memory, self.state, day, n, lambda r, rows: (
                         r.get("state") == needs.DOWN and needs.back(r, rows)) or {"state": "building", "worker": "", "fixes": 0},
                         lambda r: r.get("state", "filed") in ("filed", "queued", "held", "stuck", *(needs.DOWN,) * hand)
                         and (hand or not (r.get("state") == "held" and r.get("held_by"))))):   # a test sender's: by hand alone
            return got                                   # the store cannot be read: nothing claimed, nothing started
        if got is None:
            row = needs.find(needs.load(self.state), day, n)
            return {"ok": False, "error": words.NEED_NONE.format(day=day, n=n) if row is None else
                    words.NEED_BUSY.format(n=needs.called(self.state, row), state=needs.said(row))}
        if got["state"] == "riding":                     # taken back by hand (needs.back): it rides its need, so nothing started
            return {"ok": False, "error": words.NEED_BUSY.format(n=needs.called(self.state, got), state=needs.said(got)),
                    "line": await self.took_back(got), "day": day, "n": n}
        row, conf = needs.find(needs.load(self.state), day, n) or {}, self.pipeline.conf()
        found = await asyncio.to_thread(needs.plugins, self.room_confs, REPO)      # the plug-in repositories a fix may live in
        there = await asyncio.to_thread(needs.ahead, found, f"need-{day}-{n}")
        with pipeline.hold.once():                       # the brief's waiter and its unit's bind from one listing of the hold
            out = await self.workers.start(self.pipeline.room(), needs.brief(row, REPO, str(conf.get("pr_check") or ""), found, there,
                                                                             self.pipeline.waiter(), self.pipeline.rehearses()),
                                           account=acct, cap_minutes=float(conf.get("cap_minutes") or needs.CAP),
                                           tasks=list(needs.TASKS), more={"need": {"day": day, "n": n}, **({"hand": True} if hand else {})}, now=hand)
        if out.get("held") and not hand:                 # its account rests now (Pipeline.launched put the need back): it waits
            return {"ok": False, "waits": True, "error": out["held"], "day": day, "n": n}
        if out.get("ok") or not self.pipeline.auto():
            kept = await asyncio.to_thread(needs.update, self.memory, self.state, day, n, {"worker": out["id"]} if out.get("ok") else {"state": "filed"})
            if out.get("ok") and kept is None:           # turned down while its builder started (needs.DOWN): that builder stops
                await self.workers.stop(str(out["id"]))
        else:                                            # said in the machine room, and the next queued need starts
            await self.pipeline.stop({**row, "day": day, "n": n}, "held", words.NEED_NO_BUILDER.format(error=out.get("error")))
        log.info("needs: build %s %s: %s", day, n, out.get("id") or out.get("error"))
        return {**out, "day": day, "n": n}

    async def need_down(self, day: str, n: int, why: str = "", by: str = "") -> dict[str, Any]:
        """A need turned down on the owner's word (turn_down, `yerk needs decline`; need 201: a builder the owner stopped was
        read as a failed build and started again): declined first (needs.turn_down), so the end of the worker it had acts for
        nothing, then that worker, or its rehearsal, stopped, one line in the machine room, and the next queued need starts. A need merged,
        deploying or live is a revert's to take out, never a turn-down's."""
        got, was = await asyncio.to_thread(needs.turn_down, self.memory, self.state, day, n,
                                           {"why": words.line(why, 160), "by": by, "down_at": round(time.time(), 3)})
        if needs.refused(got):
            return got
        if not was:
            return {"ok": False, "line": words.NEED_NONE.format(day=day, n=n)}
        num, ab = needs.called(self.state, was), words.line(str(was["ability"]), 80)
        if got is None:
            return ({"ok": True, "line": words.NEED_DOWN_ALREADY.format(n=num, ability=ab)} if was.get("state") == needs.DOWN
                    else {"ok": False, "line": words.NEED_DOWN_LATE.format(n=num, state=needs.said(was))})
        line = words.NEED_DOWN.format(n=num, ability=ab)
        if (wid := str(was.get("worker") or "")) and (await self.workers.stop(wid)).get("ok"):
            line += words.NEED_DOWN_STOPPED.format(what=words.NEED_DOWN_WHAT.get(str(was.get("state")), "worker"))
        elif was.get("state") == "rehearsing" and (unit := (was.get("rehearsal") or {}).get("unit")) and await asyncio.to_thread(self.pipeline.units.stop, unit):
            line += words.NEED_DOWN_STOPPED.format(what=words.NEED_DOWN_WHAT["rehearsing"])
        line += words.NEED_DOWN_PR.format(pr=was["pr"]) if was.get("pr") else ""
        await self.jobs.alert(None, line, 0)
        log.info("needs: need %s of %s turned down", n, day)
        await self.pipeline.next()                       # it left the road, if it was on it: the next queued need starts
        return {"ok": True, "line": line}

    async def need_back(self, day: str, n: int, by: str = "") -> dict[str, Any]:
        """A turn-down taken back on the owner's word: queued under [needs] auto, so the queue starts its builder in its turn,
        else filed for `yerk needs build`, its failed builds counted from none again; one line in the machine room. A rider
        (`rides`) whose need is on file, which can still go live in any state, rides it again in the same step: never built
        by itself, live with it (Pipeline.riders); one whose need left the store, which never goes live, is a need of its own."""
        auto = self.pipeline.auto()

        def back(r: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:   # a rider whose need is on file: needs.back
            return needs.back(r, rows, by) or {"state": "queued" if auto else "filed", "why": "", "back": by, "fails": 0}
        got = await asyncio.to_thread(needs.update, self.memory, self.state, day, n, back, lambda r: r.get("state") == needs.DOWN)
        if needs.refused(got):
            return got
        if got is None:
            r = needs.find(await asyncio.to_thread(needs.load, self.state), day, n)
            return {"ok": False, "line": words.NEED_NONE.format(day=day, n=n) if r is None else
                    words.NEED_DOWN_NOT.format(n=needs.called(self.state, r), state=needs.said(r))}
        line = await self.took_back(got, auto)
        if auto:
            await self.pipeline.next()
        return {"ok": True, "line": line}

    async def took_back(self, got: dict[str, Any], auto: bool = False) -> str:
        """A turn-down taken back (need_back, and need_build's hand claim of a rider): its one line in the machine room."""
        line = words.NEED_BACK.format(n=needs.called(self.state, got), ability=words.line(str(got["ability"]), 80),
                                      then=words.NEED_BACK_RIDES.format(m=needs.called(self.state, got["rides"])) if got["state"] == "riding"
                                      else words.NEED_BACK_THEN[not auto].format(day=got["day"], n=got["n"]))
        await self.jobs.alert(None, line, 0)
        return line

    async def worker_limit(self, row: dict[str, Any], end: dict[str, Any]) -> bool:
        """Any worker but a need's (need_built rests that, Pipeline.rested) that died on its account's limit (workers.limit): the
        account rests for the model as a need's does (workers.rested), and for every model too on a week's limit (`seven_day`: the
        account's whole week). A room's own worker (or a room with people's) dead within workers.EARLY of its launch with no tool
        call, on no account its caller named ([workers] account, the start's own `asked`), not started by hand (`hand`) and no
        retry itself (`again`) and with a card (one started with none, workers.uncarded, ends there: its room waits on its id and
        reads how it ended), starts once more where a start goes now: another account free for its model, else its room's
        rooms.toml model when another and free (room.py's _fall_back), a room with people its own model alone. Its room hears one
        line (an owner room the model, the account and the reset; any other room neither, as MOVED_ON) and the start answered,
        True: no relay. Every other end goes on to the next hook and the relay as before (False), with that line first when no
        account was free or the start failed."""
        if self.workers.needy(row):
            return False
        c, f, now, wid = self.workers.cooldowns, self.failures, self.workers.clock(), str(row["id"])

        def kept() -> dict[str, Any] | None:
            if (hit := workers.rested(row, end, c, f, now)) is not None and hit["type"] == "seven_day":   # the week is every
                kind = str(hit["kind"])                                                               # model's: no start lands
                c.fail(hit["account"], kind, lambda k: f.cooldown_seconds(kind, k), now, model="", until=hit["until"])   # there
            return hit
        try:
            if (hit := await asyncio.to_thread(kept)) is None:
                return False
            log.info("workers: worker %s died on account %s's limit, resting it until %s", wid, hit["account"], words.day_clock(hit["until"], now))
            spec, room, model = self.workers.launcher._spec(Path(row["staging"])), str(row["room"]), str(row.get("model") or "")
            asked = spec.get("asked")                    # the start's own arguments; none: started before this was kept
            if (workers.kind_of(row) not in ("room", "people room") or hit["tools"] or self.workers.conf.account or spec.get("again")
                    or spec.get("hand") or spec.get("card") is False or not isinstance(asked, dict) or asked.get("account")
                    or float(end["finished"]) - float(row["started"]) > workers.EARLY):
                return False
            people, usual = bool(spec.get("people")), "" if spec.get("people") else str(self.room_confs.get(room, {}).get("model") or "")
            free = [m for m in (model, usual) if m and any(c.until(a.name, now, m) is None for a in self.workers.accounts)]
            back = min(filter(None, (c.until(a.name, now, model) for a in self.workers.accounts)), default=hit["until"])
        except (OSError, ValueError):                    # its rest cannot be read or kept: its end is told as before
            log.exception("workers: worker %s: its account's rest could not be kept", wid)
            return False
        to = model if model in free else free[0] if free else ""
        out: dict[str, Any] = {}
        if to:
            mark = lambda new: self.ledger.worker_set(wid, relay="skipped", relay_note=words.WORKER_AGAIN.format(id=new))  # noqa: E731
            try:
                brief = (Path(row["staging"]) / "BRIEF.md").read_text()
                out = await self.workers.start(room, brief, model=to, cap_minutes=float(spec.get("cap") or 0) / 60,
                                               tasks=[str(t) for t in asked.get("tasks") or []], effort=str(spec.get("effort") or ""),
                                               addons=[str(a) for a in asked.get("addons") or []], now=asked.get("now") is True,
                                               people=people, more={"again": wid}, made=mark)
            except Exception as e:                       # a start that failed is never tried again: its line says why
                log.exception("workers: worker %s: its start again failed", wid)
                out = {"ok": False, "error": str(e) or type(e).__name__}
        started, why = bool(out.get("ok")), words.line(str(out.get("held") or out.get("error") or out.get("line") or ""), 120)
        waits, back_at = (f", {out['waiting']}" if out.get("waiting") else ""), words.short_when(back, now)
        if not self.owner(room):                         # a room not the owner's hears no account and no model (as MOVED_ON)
            goes = (words.WORKER_LIMIT_THERE_ON.format(again=out["id"]) + waits if started else
                    words.WORKER_LIMIT_THERE_NONE.format(back=back_at) if not to else words.WORKER_LIMIT_NOT.format(why=why))
            line = words.WORKER_LIMIT_THERE.format(id=wid, goes=goes)
        else:
            goes = (words.WORKER_LIMIT_ON.format(again=out["id"], to=out["account"]) + waits if started and to == model else
                    words.WORKER_LIMIT_FELL.format(back=back_at, again=out["id"], fell=words.model_name(to), to=out["account"]) if started
                    else words.WORKER_LIMIT_NONE.format(back=back_at) if not to else words.WORKER_LIMIT_NOT.format(why=why))
            line = words.WORKER_LIMIT.format(id=wid, model=words.model_name(model), account=hit["account"],
                                             at=words.short_when(hit["until"], now), goes=goes)
        note = await self.posted(room, line, "worker limit", where=words.LINE_ITS_ROOM)
        log.info("%s", line)
        if not out.get("ok"):                            # no start: its relay as before, after its line
            return False
        self.ledger.worker_set(wid, relay="skipped", relay_note=f"{words.WORKER_AGAIN.format(id=out['id'])}; {note}")
        return True

    async def need_built(self, row: dict[str, Any], end: dict[str, Any]) -> bool:
        """A need's builder ended (workers.hooks): the need's state from its report's first line (needs.ended) and one line to
        the machine room, never a relay turn; under [needs] auto a failed build starts once more, then the need is stuck (one
        cut off by a stop nobody asked for, workers.cut_off, is queued with no worker and nothing counted, and the queue starts
        it on the first tick after the restart, since on a box shutdown the daemon is stopping too; one that died for memory,
        workers.for_memory, is held with that, since it would only run out again; one that died on its account's limit rests
        that account, Pipeline.rested, and is queued as one cut off is, said with the account, its reset and where it goes). A cold read or a fix
        worker goes to the pipeline (Pipeline.ended); False for any other worker. First, any need worker's clean worktrees go (needs.tidy), so
        the next worker can take the branch, and its note names each that stays."""
        try:
            job = json.loads((Path(row["staging"]) / "worker.json").read_text()).get("need")
        except (OSError, ValueError):
            return False
        if not isinstance(job, dict):
            return False
        day, n = str(job.get("day")), int(job.get("n") or 0)
        kept, hit = await asyncio.to_thread(needs.tidy, Path(row["staging"])), await self.pipeline.rested(row, end)
        if job.get("role") in ("read", "fix", "fold"):
            done = await self.pipeline.ended(row, end, str(job["role"]), day, n, hit)
            if kept:                                     # after the note ended wrote
                said = str((self.ledger.worker_get(str(row["id"])) or {}).get("relay_note") or "")
                self.ledger.worker_set(str(row["id"]), relay_note="; ".join([said, *kept]))
            return done
        how = workers.settled_state(row, workers.tasks_of(Path(row["tasks"])), end)[1]
        plugs = await self.pipeline.heads({"day": day, "n": n})                   # a plug-in branch the builder left
        r = await asyncio.to_thread(needs.ended, self.memory, self.state, day, n, str(row["id"]), how,
                                    workers.first_line(Path(row["report"])), end["exit"] == "done", plugs)
        if needs.refused(r):                             # the store cannot be read: its end is not written, the note says why
            kept, r = [*kept, str(r["error"])], None
        if r is not None and r.get("state") == "filed" and self.pipeline.auto() and (workers.cut_off(end) or hit):   # no verdict: the next tick's
            r = await asyncio.to_thread(needs.update, self.memory, self.state, day, n, {"state": "queued", "worker": ""},
                                        lambda x: x.get("state") == "filed")
        note = words.LINE_NONE.format(what="need build")
        if r is not None:
            ab, st, num = words.line(str(r["ability"]), 80), r.get("state"), needs.called(self.state, r)
            line = (words.NEED_PR.format(n=num, pr=r.get("pr"), ability=ab) if st == "pr" else words.NEED_BRANCH.format(
                n=num, branch=r.get("branch"), ability=ab) if st == "built" else (self.pipeline.hit(hit, "build", n=num, ability=ab)
                if hit else words.NEED_CUT_BUILD.format(n=num, ability=ab)) if st == "queued" else words.NEED_FAILED.format(n=num, how=how, ability=ab))
            line += words.NEED_PLUGIN.format(names=", ".join(r.get("plugins") or ())) * bool(st in ("pr", "built") and r.get("plugins"))
            to = str(row["room"])                        # read right before the post: a build runs up to an hour
            note = (await self.posted(to, line, "need build") if self.owner(to) else
                    words.LINE_NOT_POSTED.format(what="need build", why=words.NEED_LINE_OWNERS))
            log.info("%s", line)
        self.ledger.worker_set(str(row["id"]), relay="skipped", relay_note="; ".join([note, *kept]))
        if r is not None and r.get("state") == "filed" and self.pipeline.auto():     # failed: once more, then stuck
            if workers.for_memory(end):                  # never built again by itself: it would run out of memory again
                await self.pipeline.stop(r, "held", f"its builder {how}")
            elif (fails := int(r.get("fails") or 0) + 1) >= 2:
                await self.pipeline.stop({**r, "fails": fails}, "stuck", f"its builder failed twice, last: {how}")
            elif await asyncio.to_thread(needs.update, self.memory, self.state, day, n, {"fails": fails}):
                await self.pipeline.again(day, n)        # queued instead while the machine is held ([needs] hold)
        return True

    async def tool_voice_note(self, room: str, script: str, name: str = "", owner_yes: bool = False, said: str = "") -> dict[str, Any]:
        """The `voice_note` tool: a script made a voice note off the loop (voice_note.run) in the calling room's own work
        folder, where `send` takes it from, each paid call a spend row, as transcribe's are."""
        if room not in self.rooms:
            return {"ok": False, "error": f"no room {room!r}; rooms: {', '.join(self.rooms)}"}
        owner_yes = await asyncio.to_thread(self.said_yes, room, owner_yes, said)
        told = self.told_cost(room)                   # a room with people: no `usd` in the result, no figure in the gate's words
        try:                       # held from the room's own folder (nolink): a link on the way refused, never followed
            with nolink.Folder(self.state / "rooms" / room, "work", voice_note.FOLDER) as into:
                r = into.named(await asyncio.to_thread(voice_note.run, script, name, into.proc(), self.private, self.memory.embeddings_key,
                                                       self.booker(room, "voice_note"), owner_yes or uncapped(self.budgets), figures=told))
        except OSError as e:
            r = {"ok": False, "error": e.strerror or str(e)}
        log.info("voice_note: %s, %s", room, f"{r['engine']}, {r['duration_s']} s, US${r['usd']:.4f}" if r["ok"] else r["error"][:160])
        return r if told else {k: v for k, v in r.items() if k != "usd"}

    def booker(self, room: str, tool: str, paid: list[float] | None = None) -> transcribe.Book:
        """A paid tool's spend writer: one ledger row per paid call (decision 32), the morning diff's day total; each call's
        dollars also into `paid`, the tool result's receipt."""
        def book(engine: str, usd: float, note: str) -> None:
            if paid is not None:
                paid.append(usd)
            try:
                self.ledger.spend(room=room, tool=tool, engine=engine, usd=round(usd, 6), note=note)
            except Exception as e:                    # the ledger never stops a paid call's answer reaching the room
                log.warning("%s: a spend row was not written (%s, US$%.4f): %s", tool, engine, usd, e)
        return book

    async def tool_recall(self, room: str, query: str, k: int, since: str = "", until: str = "") -> dict[str, Any]:
        """Off the loop: the index is yerk-index's file, read here, never built here (L47). The first
        recall in a room while yerk-index runs without a provider key tells the room so, once. A superseded
        line never comes above its replacement (memory.live_first). `since` and `until`: a range of days (memory.recall); one that
        reaches past today (due.ahead) also returns what is due in it, `due_line` and `due` before the hits, the hits as they were."""
        def find() -> tuple[dict[str, Any], list[dict[str, Any]] | None]:
            r, s, now = self.search(room, query, k, since=since, until=until), self.scoped.get(room, self.memory), datetime.now(self.memory.tz)
            if not (r["ok"] and due.ahead(since, until, memory.local_day(s, now))):
                return r, None
            every = due.ranged(s, self.owed.load(), self.reader(room), since, until, now)
            return {**{x: r[x] for x in r if x != "hits"}, **due.asked(every, since, until, self.gates.retired), "hits": r["hits"]}, every
        r, every = await asyncio.to_thread(find)
        log.info("recall: %s, %d hit(s)%s%s%s", room or "?", len(r.get("hits", [])), "" if r["ok"] else f", {r['status']}",
                 ", widened" if r.get("widened") else "", "" if every is None else f", {len(every)} due")
        if r["ok"] and room in self.rooms and memory.meaning_state(self.memory) == "no-key":
            await self.tell_once(room, "embeddings", NO_KEY_LINE)
        return r

    def search(self, room: str, query: str, k: int, chars: int = 0, wait: float = memory.MEANING_WAIT, deadline: float = 5.0,
               docs: bool = True, since: str = "", until: str = "") -> dict[str, Any]:
        """The recall tool's search, for the tool and the prompt hook alike (which waits less, inside its 10 s): the room's reader in its own
        scope; the hook's without the docs root (`docs`), which a room reaches by its own recall and read_memory, and never with a range.
        `k` has no default: every caller says its own, so the tool's (memory.RECALL_K) never reaches what a message or the text pack is handed."""
        rd, s = self.reader(room), self.scoped.get(room, self.memory)
        return memory.live_first(s, memory.recall(s, query, k, deadline, rd, chars, wait, docs, since, until), rd)

    async def tell_once(self, room: str, what: str, text: str) -> bool:
        """One plain line to the room about `what`, the first time only (a marker file remembers it)."""
        mark = self.state / "rooms" / room / f"told-{what}"
        if mark.exists():
            return False
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.touch()
        await self.channels[room].notify(room, text)
        return True

    async def tool_read_memory(self, room: str, path: str, start: int, lines: int) -> dict[str, Any]:
        return await asyncio.to_thread(memory.read, self.scoped.get(room, self.memory), path, start, lines, self.reader(room))

    async def tool_remember(self, room: str, text: str, about: str, replaces: list[str], said: str = "", source: str = "",
                            due: str = "", owes: str = "", until: str = "", event: bool = False) -> dict[str, Any]:
        """The `remember` tool: a room's own note into Yerk's own tree (memory.remember), stamped with the ids of the messages its turn
        answers, or with `said` and `source` a person's words, its date with `due` (`event`: it takes place on that day), its last day
        with `until`; a filed one ends with `next`."""
        if room not in self.rooms:
            return {"ok": False, "error": "remember is for a room's own session"}
        with self.rooms[room].lock:
            mid = ",".join(m.id for m in self.rooms[room].inflight) or f"x{self.rooms[room].turn_key}"
        r = await asyncio.to_thread(memory.remember, self.scoped.get(room, self.memory), self.daily, room, mid, text, about,
                                    tuple(replaces), self.reader(room), said, source, due, owes, until, event, tally=(tally := dict[str, int]()))
        if r.get("day"):                    # the room and the count only, never a day or a word: whether the notes lead to dated lines
            log.info("remember: a filing in %s named %d coming day(s) with no due", room, len(re.findall(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", r["day"])))
        if r.get("older"):                  # the room and the count only, never a word or a cite: whether summary lines get settled
            log.info("remember: a filing in %s came back with %d older summary line(s)", room, len(r["older"]))
        if tally.get("again"):
            log.info("remember: a filing made again in %s marked %d line(s) superseded", room, tally["again"])
        if r["ok"] and "T" not in r.get("due", "T") and "owes" not in r and "again" not in tally:    # the room and the kind only, never a day or a word
            log.info("remember: a line by its day alone with no owes filed in %s, %s", room, "an event" if r.get("event") else "not an event")
        return {**r, "next": words.FILED_NEXT.format(clause=words.FILED_AT_MOST)} if r["ok"] else r

    def owner_only(self, room: str, named: str, action: str = "") -> dict[str, Any] | None:
        """A room's own call that would start or read a worker: the owner's rooms (a worker runs as the owner's user) and a
        people room's `worker` start, list, report, wait and stop of its own (`action`; people), for the calling room only, but an
        admin room's for any room (need 184). None means go on; else the one line."""
        if not room:                                   # the install's own callers keep every form
            return None
        if not self.owner(room) and not (action in ("start", "list", "report", "wait", "stop") and self.people(room)):
            log.warning("workers: room %s is not an owner room; its worker call was refused", room)
            return {"ok": False, "line": words.WORKERS_OWNER_ONLY}
        if named and named != room and not self.admin(room):
            return {"ok": False, "line": words.WORKER_OWN_ROOM.format(room=named)}
        return None

    async def worker_there(self, room: str, req: dict[str, Any]) -> dict[str, Any]:
        """An admin room's worker for `room`, whose privacy is not the owner's: that room's own people worker behind its walls,
        one at a time on its own model and add-ons, as an agent job's run for it starts (Jobs.fire); none where it has
        no walls of its own. Each refusal one line naming the room."""
        if not self.people(room):
            return {"ok": False, "line": words.WORKER_THERE_NO_WALLS.format(room=room)}
        if line := self.there_asks(room, req):
            return {"ok": False, "line": line}
        if busy := next((r["id"] for r in self.ledger.workers(running=True) if r["room"] == room), ""):
            return {"ok": False, "line": words.WORKER_THERE_ONE.format(room=room, id=busy)}
        out = await self.workers.start(room, str(req.get("brief") or ""), cap_minutes=float(req.get("cap_minutes") or 0),
                                       tasks=list(req.get("tasks") or []), effort=str(req.get("effort") or ""),
                                       addons=[str(a) for a in req.get("addons") or []], people=True, card=req.get("card") is not False)
        return {**out, "line": words.WORKER_THERE_BROWSER.format(room=room)} if out.get("line") == words.WORKER_HERE_BROWSER else out

    def there_asks(self, room: str, req: dict[str, Any], job: bool = False) -> str:
        """What that room's own start may not take, asked of an admin room's worker (worker_there) or agent job (tool_schedule)
        for a room whose privacy is not the owner's, refused at the start or the booking, never first at a fire: an account, a
        model, a worker's brief file, an add-on outside that room's own (Workers.start's people pick). The one line naming the room, or ""."""
        if any(req.get(k) for k in ("account", "model", *(() if job else ("brief_file",)))):
            return (words.JOB_THERE_ASKS if job else words.WORKER_THERE_ASKS).format(room=room)
        if not (want := [str(a) for a in req.get("addons") or []]):
            return ""
        own = workers.served(workers.with_defaults(conf := self.room_confs[room], ({}, []), "", Path(), room))
        bad = workers.picked(conf, want, own, "", Path())
        return words.WORKER_THERE_ADDON.format(room=room, addons=", ".join(own[1]) or "none", name=bad) if bad else ""

    async def tool_retire(self, room: str, at: str, why: str) -> dict[str, Any]:
        """`remember` with `retire`: an owner's room deletes a rule that turned out wrong (memory.retire), its words to the day log."""
        if room not in self.rooms or not self.owner(room) or self.reader(room).sealed:
            return {"ok": False, "line": words.RULES_OWNER_ONLY}
        with self.rooms[room].lock:
            mid = ",".join(m.id for m in self.rooms[room].inflight) or f"x{self.rooms[room].turn_key}"
        r = await asyncio.to_thread(memory.retire, self.memory, self.daily, room, mid, at, why)
        return {**r, "next": words.FILED_NEXT.format(clause=words.FILED_AT_MOST)} if r["ok"] else r

    async def tool_rule(self, room: str, text: str, job: str, triggers: list[str] | None = None, older: list[str] | None = None) -> dict[str, Any]:
        """`remember` with a `job`: an owner's room files how it is done from now on (memory.rule) for every room, fitted under
        the rules part's budget; one with no room even with no examples is filed as a topic rule in rules-topics.md and said
        (`topic`: the reply's clause and one machine-room notice, each naming the words it loads on: `triggers`, when given).
        Turned back first, nothing written: a line out of the prompting guide's shape or missing one of the six parts (memory.unshaped,
        shape.parts: a line of another job it clashes with stays open settled kept), then one with live lines of other jobs on the
        same thing (curate.same) until `older` settles each (curate.settled); `older` also names an old example dropped
        (curate.dropped). Each verdict is a line in the room's day log; a line superseded in the rules file or the topic rules is
        marked by the new one, and one in a rulebook, persona or voice file, which no room changes, is one notice in the machine
        room for whoever keeps that file. The store as same() and the try read it (memory.looked) goes to the writers' lock, where a
        filing of the same store meanwhile turns this one back (words.RULE_MOVED) to be called again."""
        if room not in self.rooms or not self.owner(room):
            return {"ok": False, "line": words.RULES_OWNER_ONLY}
        if self.reader(room).sealed:        # its teaching stays its own day-log note, the job its label, never the shared rules
            return await self.tool_remember(room, text, job.strip(" :"), [])
        topics, acronyms = shape.install(dict(self.conf.get("docs") or {}))
        read = shape.pages(shape.run_by(self.room_confs, self.state, self.models))    # every model a room runs: all load the rule
        saw = await asyncio.to_thread(memory.looked, self.memory.root)          # the store as same() and the try read it, for the lock
        listed, said = await asyncio.to_thread(curate.same, self.private, self.memory, self.room_confs, job, text, topics), curate.settled(older)
        held, gone = [{**x, "verdict": "kept"} for x in listed if said.get(x["cite"], ("",))[0] == "kept"], curate.dropped(older)
        if refused := memory.unshaped(job, text, acronyms, self.memory, read, hits=held, on=tuple(triggers or ()), confs=self.room_confs,
                                      dropped=gone):        # a clash settled kept stays open: kept does not settle a clash
            return refused
        if open_ := [x for x in listed if x["cite"] not in said]:
            return {"ok": False, "error": words.RULE_SAME, "older": [{k: x[k] for k in ("cite", "text", "shares")} for x in open_]}
        with self.rooms[room].lock:
            mid = ",".join(m.id for m in self.rooms[room].inflight) or f"x{self.rooms[room].turn_key}"
        cap = 0 if uncapped(self.budgets) else int(self.budgets["session_start"]["appended"]["rules"])     # 0: no strip, no topic filing
        also = tuple((x["path"], x["line"], x["text"]) for x in listed if x["kind"] in ("rules", "topics") and said[x["cite"]][0] == "superseded")
        r = await asyncio.to_thread(memory.rule, self.memory, room, mid, job, text, cap, self.daily, context.books(self.private, self.room_confs),
                                    tuple(triggers or ()), also, acronyms, read, gone, saw)
        if not r["ok"]:
            return r
        for x in listed:                    # each verdict where a person can read it; a hand-kept file's line to its keeper, once
            verdict, why = said[x["cite"]]
            key = f"{mid}.o{hashlib.sha1(' '.join([r['cite'], x['cite'], verdict]).encode()).hexdigest()[:8]}"
            if self.daily.capture(room, key, "yerk", words.RULE_SETTLED.format(job=r["job"], cite=r["cite"], old=x["cite"], verdict=verdict,
                                  why=why)) and verdict == "superseded" and x["kind"] not in ("rules", "topics"):
                await self.jobs.alert(None, f"{words.WORKING} " + words.RULE_TELL.format(old=x["cite"], line=words.line(x["text"], 200),
                                      job=r["job"], cite=r["cite"], room=room, file=x["cite"].rpartition(":")[0]), 0)
        r |= {k: v for k, v in (("kept", [x["cite"] for x in listed if said[x["cite"]][0] == "kept"]), ("told", [
            x["cite"] for x in listed if said[x["cite"]][0] == "superseded" and x["kind"] not in ("rules", "topics")])) if v}
        on = words.either(r.get("triggers", []))
        if r.get("topic") and not r.pop("again", False):       # a retried call: filed and said already
            where = words.TOPIC_WHERE[1].format(rooms=", ".join(r["rooms"])) if r["rooms"] else words.TOPIC_WHERE[0]
            await self.jobs.alert(None, f"{words.DONE} " + words.RULE_TOPIC.format(triggers=words.line(on, words.PHONE - 8), job=words.line(
                r["job"], words.PHONE - 2), room=room, where=words.line(where), cap=cap), 0)
        return {**r, "next": words.FILED_NEXT.format(clause=words.TOPIC_CLAUSE.format(triggers=on) if r.get("topic") else words.RULE_CLAUSE.format(job=r["job"]))}

    async def tool_worker(self, room: str, req: dict[str, Any]) -> dict[str, Any]:
        """The `worker` tool (rooms only: no server a worker is given holds it). `yerk worker` comes through
        /control, which keeps every form, for any room. A people room's call is its own workers' only (Workers.handle); an
        admin room's start for a room whose privacy is not the owner's is that room's own worker (worker_there)."""
        action = str(req.get("action") or "")
        named = str(req.get("room") or "") if action == "start" else ""
        if refused := self.owner_only(room, named, action):
            return refused
        if named and named != room and named in self.room_confs and not self.owner(named):
            return await self.worker_there(named, req)
        return await self.workers.handle(room, req, people=self.people(room))

    async def tool_schedule(self, room: str, req: dict[str, Any]) -> dict[str, Any]:
        """The `schedule` tool (add, remove, list); the job runner's hand-offs come through /control. An agent,
        script job runs as the owner's user (a worker; a shell command with no sandbox at all), so an
        owner's room adds one by the worker rule (for itself; an admin room's for any room, a room with people's agent job then
        run behind that room's walls, Jobs.fire) and lists or removes any. A note runs nothing (its room
        is told its text when due), so a room that is not the owner's keeps its own notes and nothing else. An agent job for a
        room whose privacy is not the owner's takes what that room's own start takes, the rest refused before it is written (there_asks).
        `standing`: the owner's standing word on jobs booked in another room (schedule_standing)."""
        if req.get("action") == "standing":
            return self.schedule_standing(room, req)
        if room and not self.owner(room):
            return await self.jobs.notes(room, req)
        if refused := self.owner_only(room, named := str(req.get("room") or "") if req.get("action") == "add" else ""):
            return refused
        if named and (later := self.unserved(named)):        # made since the start: booked once the restart serves it
            return {"ok": False, "line": words.JOB_NOT_SERVED.format(room=later)}
        if named and room and named in self.room_confs and not self.owner(named) and str(req.get("kind") or "agent") == "agent" and (
                line := self.there_asks(named, req, job=True)):
            return {"ok": False, "line": line}
        return await self.jobs.handle(room, req)

    def schedule_standing(self, room: str, req: dict[str, Any]) -> dict[str, Any]:
        """`schedule`'s `standing` (need 192: a room booking one job in each of the rooms it runs waited for the owner's word
        once a room, and the tool took no standing word): with `room`, the owner's standing word that a job `room` books there
        waits for no word each time (the gates' STANDING rule), on their own words of this turn (`said`, owner_said), or with
        `what` "off" taken back the same way; with no `room`, the rooms it holds one for. An admin room's alone, the one kind
        that books in another room; kept in its override, the daemon's own file (rooms.toml is never written). A room new_room
        made since the start is named too (need 195), so the word for it is given in the turn that made it."""
        if not self.admin(room):
            return {"ok": False, "line": words.STANDING_ADMIN}
        kept, word = self.standing(room), self.gates.word
        if not (given := str(req.get("room") or "").strip().lstrip("#")):
            listed = ", ".join(words.STANDING_ONE.format(room=r, day=s.get("day", "")) for r, s in kept.items())
            return {"ok": True, "line": words.STANDING_NOW.format(word=word, rooms=listed or words.PEOPLE_NONE)}
        if (there := gates.room_named(given, {**dict.fromkeys(self.made, {}), **self.room_confs})) is None:   # made: served from the restart
            return {"ok": False, "line": words.PEOPLE_NO_ROOM.format(room=words.no_paths(given)[:60])}
        if there == room:
            return {"ok": False, "line": words.STANDING_OWN.format(word=word)}
        if (want := str(req.get("what") or "on").strip().lower()) not in words.STANDING_NEEDS:
            return {"ok": False, "line": words.STANDING_ON_OFF}
        if (m := self.owner_said(room, str(req.get("said") or ""))) is None:
            return {"ok": False, "line": words.PEOPLE_NOT_SAID}
        if (there in kept) == (want == "on"):
            return {"ok": True, "line": words.STANDING_SAME.format(room=there, needs=words.STANDING_NEEDS[want].format(word=word))}
        now = datetime.now(self.memory.tz)
        kept.pop(there, None)
        new = [*kept.values(), *([{"room": there, "day": f"{now:%b} {now.day}", "by": f"m:{m.id}"}] if want == "on" else [])]
        change_override(self.state, room, lambda over: over.update(standing=new))
        log.info("schedule: room %s books jobs in %s with %s, on the owner's m:%s", room, there,
                 "no word each time" if want == "on" else "the word each time again", m.id)
        return {"ok": True, "line": (words.STANDING_ON if want == "on" else words.STANDING_OFF).format(room=there, word=word)}

    async def tool_hold(self, room: str, wait_for: str, reason: str) -> dict[str, Any]:
        if room not in self.rooms:
            return {"ok": False, "error": "hold is for a room's own session"}
        hid = self.ledger.hold(room, wait_for, reason)
        return {"ok": True, "hold": hid, "next": "End your turn now with one short line; no more tool calls."}

    async def tool_settings(self, room: str, model: str, effort: str, account: str = "", by_owner: bool = False) -> dict[str, Any]:
        """The `settings` tool: an owner room's model, thinking level and account (tried first, the room's order behind
        it), the daemon's override over rooms.toml (which is never written). The running turn ends as it began; then the
        room's process closes and the next message resumes the same session on the new ones (Room.respec), on another
        account as a hop does; after an account change the line's second line says which (`carried`)."""
        if not (self.owner(room) or by_owner):      # by_owner: the owner's own slash command, any of their rooms
            return {"ok": False, "line": words.OWNER_ONLY}
        conf, names = self.room_confs[room], {a.name.lower(): a.name for a in self.accounts}
        want, level, acct = model.strip(), effort.strip().lower(), account.strip()
        full = self.models.get(want.lower()) or (want if want in self.models.values() else want.lower())
        put = "default" if acct.lower() == "default" else account_named(acct, [*names.values()])
        if want and full != "default" and full not in self.models.values():
            listed = ", ".join(f"{a} ({words.model_name(m)})" for a, m in self.models.items())
            return {"ok": False, "line": words.NOT_LISTED.format(model=want, models=listed)}
        if level and level != "default" and level not in EFFORTS:
            return {"ok": False, "line": words.NOT_A_LEVEL.format(effort=level, levels=", ".join([*EFFORTS, "default"]))}
        if acct and not put:
            return {"ok": False, "line": words.NOT_AN_ACCOUNT.format(account=acct, accounts=", ".join([*names.values(), "default"]))}
        before, pin = room_settings(conf, self.state, room, self.models), pinned(self.state, room, [*names.values()])
        asked = {k: v for k, v in (("model", full if want else ""), ("effort", level), ("account", put)) if v}
        change_override(self.state, room, lambda over: [over.pop(k, None) if v == "default" else over.update({k: v}) for k, v in asked.items()])
        now, on = room_settings(conf, self.state, room, self.models), pinned(self.state, room, [*names.values()])
        if (dropped := fast_on(self.state, room) and now["model"][0] not in FAST_MODELS):   # off Fable 5.2: fast mode goes with it
            change_override(self.state, room, lambda over: over.pop("fast", None))
        if ([v for v, _ in now.values()], on) != ([v for v, _ in before.values()], pin) and room in self.rooms:
            await asyncio.to_thread(self.rooms[room].respec)        # an idle process's close, off the loop
        log.info("settings: room %s on %s, effort %s, account %s", room, now["model"][0], now["effort"][0] or "default", on or "by order")
        line = (words.NEXT_REPLY if want or level or acct else words.THIS_ROOM).format(
            model=words.model_name(now["model"][0]), effort=now["effort"][0] or "default", on=words.ON.format(account=on) if on else "")
        return {"ok": True, "line": line + (self.carried(room, on) if on != pin else "") + (f"\n{words.FAST_OFF}" if dropped else "")}

    async def fast_command(self, room: str, choice: str) -> dict[str, Any]:
        """/fast: on, off, or nothing for the room's state. On is kept only in a room on Fable 5.2 and only when Claude Code
        itself, asked on the account the room is on now (engine.fast_probe, a local command), turns it on; the next reply's
        process then launches with it (Room.respec, as a changed effort does); off drops it the same way. Never "on" when
        Claude Code refused it: the line is its refusal, in plain words, and nothing is kept."""
        def on_now() -> str:
            return room_settings(self.room_confs[room], self.state, room, self.models)["model"][0]
        want, model, r = choice.strip().lower(), on_now(), self.rooms.get(room)
        if want not in ("", "on", "off"):
            return {"ok": False, "line": words.FAST_CHOICES.format(choice=words.line(want, 20))}
        if not want:
            reported = [words.FAST_SAID.format(state=r.fast_state)] if r and r.fast_state else []
            return {"ok": True, "line": "\n".join([words.FAST_NOW.format(setting="on" if fast_on(self.state, room) else "off"), *reported])}
        if want == "on" and model in FAST_MODELS:
            acct = r.account_now() if r else self._account_for(room, model)
            state, said = await asyncio.to_thread(fast_probe, acct, model)
            log.info("fast: room %s asked on account %s: %s", room, acct.name, state or "no answer")
            if state != "on":
                return {"ok": False, "line": words.FAST_NOT_ON.format(why=words.fast_why(said, acct.name))}
        if want == "on" and (model := on_now()) not in FAST_MODELS:       # read after the wait: the room may be off it by now
            return {"ok": False, "line": words.FAST_ONLY.format(model=words.model_name(model) if model else words.USUAL)}
        if fast_on(self.state, room) != (want == "on"):
            change_override(self.state, room, lambda over: over.update(fast=True) if want == "on" else over.pop("fast", None))
            if r:
                await asyncio.to_thread(r.respec)          # an idle process's close, off the loop; a running turn ends as it began
        return {"ok": True, "line": words.FAST_ON_NEXT if want == "on" else words.FAST_OFF}

    def _account_for(self, room: str, model: str) -> Account:
        """The account a room with no runner would start on: the one it is put on, else the first free for `model`."""
        return pick(self.accounts, self.cooldowns, first=pinned(self.state, room, [a.name for a in self.accounts]), model=model)

    async def model_command(self, room: str, choice: str, account: str = "") -> dict[str, Any]:
        """/model: its one argument an account, a model or both (config.account_and_model), default clearing both, through the
        settings tool (a typed `account` option keeps the argument a model alone, as before); nothing, the room's line, then
        its accounts in the order tried and the models (model_menu)."""
        acct, model = ("", choice) if account.strip() else account_and_model(choice, self.models, [a.name for a in self.accounts])
        r = await self.tool_settings(room, model, "", account.strip() or acct or ("default" if model.strip().lower() == "default" else ""), by_owner=True)
        return {**r, "line": "\n".join([r["line"], *self.model_menu(room)])} if r["ok"] and not (choice.strip() or account.strip()) else r

    def tried(self, room: str, model: str) -> list[tuple[str, str]]:
        """The room's accounts in the order a turn tries them (Room._account: the room's own list, rooms.toml's `accounts` first),
        the one it is put on first, as (line, name): its order and its rest for `model`, the one it is put on marked."""
        pin, order = pinned(self.state, room, [a.name for a in self.accounts]), (self.rooms[room].accounts if room in self.rooms else self.accounts)
        return [(words.MENU_ACCOUNT.format(name=a.name, order=a.order, state=words.rest(self.cooldowns.until(a.name, model=model)))
                 + (words.PINNED_MARK if a.name == pin else ""), a.name) for a in sorted(order, key=lambda a: a.name != pin)]

    def model_menu(self, room: str) -> list[str]:
        """Bare /model's lines under the room's own: the accounts in the order tried (when there is more than one), the models."""
        model = room_settings(self.room_confs[room], self.state, room, self.models)["model"][0]
        head = [words.MENU_ACCOUNTS.format(model=words.model_name(model) if model else words.USUAL), *(line for line, _ in self.tried(room, model))]
        return (head if len(self.accounts) > 1 else []) + [words.MENU_MODELS.format(models=", ".join(f"{k} ({words.model_name(v)})" for k, v in self.models.items()))]

    def model_picks(self, room: str, typed: str) -> list[tuple[str, str]]:
        """/model's suggestions as the owner types, (label, value), at most Discord's 25: the accounts in the order tried, the
        models and default, then each account with each model and its rest for it; once they type, the ones that match."""
        tried = self.tried(room, room_settings(self.room_confs[room], self.state, room, self.models)["model"][0])
        picks = [*tried, *((f"{k}: {words.model_name(v)}", k) for k, v in self.models.items()), (words.PICK_DEFAULT, "default")]
        both = [(f"{n} {k}: " + words.PICK_ON.format(model=words.model_name(v), name=n, state=words.rest(self.cooldowns.until(n, model=v))), f"{n} {k}")
                for _, n in tried for k, v in self.models.items()]
        t = " ".join(filter(None, account_and_model(typed, self.models, [n for _, n in tried]))).lower()
        return [p for p in picks + both if t in p[1] or t in p[0].lower()][:25] if t else picks[:25]

    def carried(self, room: str, pin: str) -> str:
        """After an account change, the line's second line: what the next message does where it starts (RoomProcess.start).
        The session goes on, by id on its own account, by the transcript's path on another; with no path on file there is
        none to find, so the turn starts fresh with a recap (session_missing). Nothing if no session or a fresh start is due
        (/new's, a refusal's, or who the room answers changed since its session was made)."""
        row, r = self.sessions.get(room) or {}, self.rooms.get(room)
        if not row or r is None or r.fresh_next or (self.state / "rooms" / room / "fresh-next").is_file() \
                or not answers(made_for(row), audience(room, r.conf)):
            return ""
        model = room_settings(r.conf, self.state, room, self.models)["model"][0]      # a rest keyed to another model does not count
        same = row.get("account") == pick(r.accounts, self.cooldowns, first=pin, model=model).name
        return "\n" + (words.CARRIED if same or os.path.isfile(str(row.get("transcript") or "")) else words.RECAPPED)

    async def room_new(self, room: str) -> dict[str, Any]:
        """/new: the room's next message starts a fresh session with its recap line (Room.renew). The
        "could not go on" notice is for a session lost, not one asked for, so its mark goes too."""
        if room not in self.rooms:
            return {"ok": False, "line": words.NOT_A_ROOM}
        self.rooms[room].renew()
        (self.state / "rooms" / room / "last-session").unlink(missing_ok=True)
        return {"ok": True, "line": words.NEW_NEXT}

    async def room_freshen(self, room: str, back: bool = False, if_unanswered: bool = False) -> dict[str, Any]:
        """`yerk room freshen ROOM`: the room's next compacted copy goes on, on today's start, and the line says how many changed
        lessons it was owed (Room.freshen); `back`: a moved room goes back to the session it was moved from (Room.back), with `if_unanswered`
        only while it has answered no turn since the move. One plain line."""
        if room not in self.rooms:
            return {"ok": False, "line": words.FRESHEN_NO_ROOM.format(room=room)}
        r = self.rooms[room]
        ok, line = await (asyncio.to_thread(r.back, if_unanswered=if_unanswered) if back else asyncio.to_thread(r.freshen))
        return {"ok": ok, "room": room, "line": line}

    async def room_stop(self, room: str) -> dict[str, Any]:
        """/stop: the running turn ends now and for good (Room.stop, L82), and what a long turn left, waiting to go on by itself,
        does not start (Workers.stop_rest); ok is False when there is neither."""
        if room not in self.rooms:
            return {"ok": False, "line": words.NOT_A_ROOM}
        stopped = await asyncio.to_thread(self.rooms[room].stop)
        rest = self.workers.stop_rest(room)
        said = [w for w, hit in ((words.STOP_DONE, stopped), (words.STOP_REST, rest)) if hit]
        return {"ok": bool(said), "line": "\n".join(said) or words.NOTHING_TO_STOP}

    async def room_side(self, room: str, question: str, mid: str) -> dict[str, Any]:
        """/btw: the owner's side question (`mid`, the command's own id), asked of the room's session as it stands (Room.aside),
        its answer posted in the room as a message of its own under the question quoted; a turn that runs meanwhile, its card
        and its result never know of it. In an owner room alone: any other gets one line, and nothing is asked or written. Its
        inbound row is ASIDE from its first write, so no restart takes it up as a turn, and both rows' words are in the room's
        day log, said to be a side question's. The answer goes out as a room's send does (send_text), compared with who its
        session was made for right before each post. `ok` when it is posted; else one line that says why, and nothing is asked
        again by itself."""
        if room not in self.rooms:
            return {"ok": False, "line": words.NOT_A_ROOM}
        if not self.owner(room):
            return {"ok": False, "line": words.SIDE_NOT_HERE}
        if not (question := hidden.out(question).strip()):
            return {"ok": False, "line": words.SIDE_NOTHING}
        r = self.rooms[room]
        try:
            if not self.ledger.inbound_add(mid, room, SIDE_CHANNEL, "owner", len(question), audience=audience(room, r.conf), state=ASIDE):
                return {"ok": False, "line": words.SIDE_TWICE}
        except sqlite3.OperationalError as e:     # the ledger cannot be written (the disk full): asked all the same
            log.error("room %s: side question %s not ledgered (%s)", room, mid, e)
        try:
            self.daily.capture(room, mid, "owner", f"{words.SIDE_ASKED}{question}")
        except Exception as e:                    # a record, never a reason not to answer
            log.warning("room %s: side question %s not filed in the day's log: %s", room, mid, e)
        side = await self._aside(r, question)
        why, ids = side.why, list[str]()
        if side.answer:
            from .channels.discord import SIDE_KEY          # late: discord.py's own names, as tool_send's
            ch, key = self.channels[room], f"{SIDE_KEY}{mid}"
            if (check := getattr(ch, "post_check", None)) is not None:
                check(room, key, r.fits(side.audience))
            try:
                ids = await ch.send_text(room, f"> {short(question, words.SIDE_CUT)}\n{side.answer}", key=key, inbound=mid)
            except OtherAudience:
                why = "others"
            except Exception:                     # Discord did not take it: its row says why, and the owner hears it here
                log.exception("room %s: the answer to side question %s was not posted", room, mid)
                why = "undelivered"
        if why == "refused" and self.failures.classify(None, side.said).cls == "quota":
            why = "quota"
        with contextlib.suppress(sqlite3.OperationalError):
            self.ledger.inbound_set(mid, answered=time.time() if ids else None, reply_ids=",".join(ids), note=f"no answer: {why}" if why else None)
        log.info("room %s: side question %s %s", room, mid, f"answered in {ids[0]}" if ids else f"not answered: {why}")
        return {"ok": not why, "message_ids": ids, "line": words.SIDE_WHYS[why].format(said=short(side.said, 120)) if why else ""}

    async def _aside(self, room: Room, question: str) -> Side:
        """Room.aside off the loop, on a thread of its own: it may wait minutes, and the loop's shared threads, which /stop runs
        on, are not its to hold; nor is yerkd's stop, which never waits for it."""
        loop = asyncio.get_running_loop()
        got: asyncio.Future[Side] = loop.create_future()

        def told(side: Side) -> None:
            if not got.done():                    # its asker gone meanwhile (yerkd stopping)
                got.set_result(side)

        def ask() -> None:
            try:
                side = room.aside(question)
            except Exception as e:
                log.exception("room %s: a side question failed", room.name)
                side = Side(why="unasked", said=str(e))
            with contextlib.suppress(RuntimeError):              # the loop closed meanwhile: yerkd stopped
                loop.call_soon_threadsafe(told, side)
        threading.Thread(target=ask, name=f"side-{room.name}", daemon=True).start()
        return await got

    # recall before the first word (DESIGN 5)
    def room_pack(self, room: str, left: int = 6000) -> tuple[str, str]:
        return self.packs(room)[0](left)

    def due_pack(self, room: str, left: int = 6000) -> str:
        """The recall pack's due part (due.part): the open dated items this room's reader may recall, in `left` characters and its own
        key at most (the key lifted on an uncapped install, its lines never)."""
        return self.packs(room)[1](left)

    def packs(self, room: str) -> tuple[context.Pack, context.Due]:
        """The pack's two parts (context.packs, which `yerk map` and the morning diff build too) from this daemon's own inputs,
        the ids of the turn in flight among them."""
        return context.packs(self.private, self.state, room, conf=self.room_confs.get(room), s=self.memory,
                             scoped=self.scoped.get(room, self.memory), owed=self.owed.load, retired=self.gates.retired,
                             budgets=self.budgets, exclude=lambda: r.current_ids() if (r := self.rooms.get(room)) else set(), known=True)

    def first_pack(self, room: str) -> str:
        """A first message's recall pack (context.first_pack) from this daemon's own inputs, the ids of the turn in flight left
        out; a line of it dropped to fit its key said in the machine room as a session start's part is (cut_said)."""
        part = context.first_pack(self.private, self.room_confs[room], self.budgets, lambda left: self.room_pack(room, left),
                                  lambda left: self.due_pack(room, left))
        self.cut_said(room, [part])
        return part.text

    def compact_pack(self, room: str, sid: str = "") -> str:
        """The re-add after a compaction: the recall pack as a first message's (context.first_pack), an uncapped install's whole,
        then the topic rules its session start did not carry (context.topics), under Claude Code's hook ceiling (context.ceiling);
        a room whose start is the lessons' index (`lessons_index`) gets the pack alone, as a capped install's: each lesson rides again
        on a message that names its words, where all of them here would fill the ceiling and mark every one told.
        A copy off to the side of a session on a start without a pack (context.packless) gets no pack: its first message after
        its adoption carries it whole (Room). The bound session's, and an old session's copy's, as before. Only the topic rules
        that fit go in, whole, so none is marked as told that the ceiling cut."""
        conf, copy = self.room_confs[room], bool(sid) and self.sessions.by_session(sid) != room and \
            context.packless(self.state / "rooms" / room / STARTS / f"{sid}.md")
        text = "" if copy else context.first_pack(self.private, conf, self.budgets, lambda left: self.room_pack(room, left),
                                                    lambda left: self.due_pack(room, left)).text
        if uncapped(self.budgets):
            top = int(self.budgets["hook"]["output_cap"])
            rest = "" if flag(conf.get("lessons_index")) else self.rules_topic(room, sid, None, top - context.chars(text) - 3)[0]
            text = "\n\n".join(x for x in (text, rest) if x)
            return context.ceiling(text, top, self.state / "rooms" / room / "work" / "compact-whole.md")
        return text

    def recall_for(self, room: str, prompt: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
        """(names, topics, past, absent), each search decided by code (decision 42), read as the room's reader in its scope: names
        on file (every one for an owner room; for any other, those in files it may read now, R2), each with its best lines from
        the room's whole scope (memory.lines_on), as each name or topic the message asks about gets (words.asked), or the absence
        line when it has none; the room's own lines on the topic; a question about the past (words.PAST): the recall tool's own search.
        None of them reads the docs root: a room reaches the docs by its own recall and read_memory. Off the loop."""
        conf, s, rd = self.room_confs.get(room, {}), self.scoped.get(room, self.memory), self.reader(room)
        names: list[dict[str, Any]] = []
        deep: list[dict[str, Any]] = []
        absent: list[str] = []
        r = self.rooms.get(room)
        mine = r.current_ids() if r else set()            # the messages this turn answers: filed already, never their own answer
        back = conf.get("topic_recall", True) and words.PAST.search(prompt)     # beside it a card shows its first line: no deep search
        if conf.get("mention_recall", True):
            try:            # a room's own `also`: the entries from its roots only (a cite is relative in Yerk's own tree, which sealed skips)
                names = self.names.load().match(prompt, keep=lambda e: (rd.owner or memory.may_read(rd, *memory.file_class(s.root / e["cite"].rpartition(":")[0])))
                                                and (not (s.scoped or rd.sealed) or s.scope.contains(s.root / e["cite"].rpartition(":")[0])
                                                     and (Path(e["cite"].rpartition(":")[0]).is_absolute() or not rd.sealed)), strict=not rd.owner)
            except (OSError, ValueError, KeyError) as e:
                log.warning("mention recall skipped: %s", e)
            keyed, cards = list(dict.fromkeys(e["named"] for e in names)), {e["cite"] if e["cite"].startswith("/") else f"{s.root}/{e['cite']}" for e in names}
            for what in ([] if back else keyed) + [a for a in words.asked(prompt) if " ".join(mentions.tokens(a, True)) not in keyed]:
                try:            # a read that did not finish proves no absence; when eight chunks hold none, twenty are read once
                    got = memory.lines_on(s, what, rd, exclude=mine) or memory.lines_on(s, what, rd, 20, exclude=mine)
                except LookupError:
                    continue
                deep += [{"key": "", "text": x["text"], "cite": x["cite"], "named": what} for x in got if x["at"] not in cards]
                absent += [] if got or what in keyed else [what]
        topics = memory.topic_hits(self.memory, room, prompt, mine, rid=room_id(room, conf),
                                   owner=self.owner(room), audience=rd.heard) if conf.get("topic_recall", True) else []
        hits = context.NONE if uncapped(self.budgets) else int(self.budgets["per_message"]["on_hit"]["recall"])
        past = [h for h in self.search(room, prompt, PAST_HITS, hits, 2.0, 3.0, docs=False)
                .get("hits", []) if not any(f"[m:{m}" in h["text"] for m in mine)] if back else []
        known = abilities.asked(prompt, self.memory, told_cost=self.told_cost(room))     # "can you do voice": the manifest's answer
        return known + names + deep, topics, past, absent

    def day_cite(self, mid: str, when: float) -> str:
        """The day-log cite (file:line) of message `mid`, sent at `when`, "" when its line is not there (Room._tail)."""
        day = self.memory.daily / f"{datetime.fromtimestamp(when, self.memory.tz):%Y-%m-%d}.md"
        with contextlib.suppress(OSError):
            for n, line in enumerate(day.read_text(errors="replace").splitlines(), 1):
                if line.endswith(f"[m:{mid}]"):
                    return f"{memory.cite(self.memory, day)}:{n}"
        return ""

    def rules_news(self, room: str, sid: str = "", most: int = 0) -> str:
        """The rules block for session `sid` (context.news), under budgets.toml's `rules`, past it in the work folder; "" records a process start.
        An uncapped install's is `most` characters at most, what its message has left (hooks.py), the rest told by the next ones.
        A sealed room's tells the mechanics and its own persona, rulebook and voice file alone, and keeps no shared rule's text in its folder."""
        rdir, pages = self.state / "rooms" / room, uncapped(self.budgets)
        return context.news(rdir / "rules-seen.json", sid, self.private, self.room_confs[room], self.memory.root / memory.RULES,
                            most or context.NONE if pages else int(self.budgets["per_message"]["on_hit"]["rules"]), rdir / "work" / context.CHANGED, room,
                            self.state, pages)

    def owes(self, room: str, sid: str) -> tuple[int, int]:
        """What the room's session `sid` is owed since the start it began with (context.owed): how many lessons, how many characters."""
        return context.owed(self.state / "rooms" / room, sid, self.private, self.room_confs[room], self.memory.root / memory.RULES, room)

    def rules_topic(self, room: str, sid: str, prompt: str | None, budget: int) -> tuple[str, list[str]]:
        """The topic rules this message names, the room's own and every room's, each once per session (context.topics); none in a sealed room.
        Uncapped, none its session start file carries (the room's context.md, this process's)."""
        if self.reader(room).sealed:
            return "", []
        start = (f.read_text() if (f := self.state / "rooms" / room / "context.md").is_file() else "") if uncapped(self.budgets) else None
        return context.topics(self.state / "rooms" / room / context.TOLD, sid, room, self.memory.root / memory.RULES, prompt, budget, start)

    async def browsers(self, names: list[str] | None = None) -> str:
        """Each person's room's browser.env made empty where none is (logins.ready), never written over one: at the start for
        every person's room before any room's process (its browser add-on reads the file at its own start and stops on one
        missing), its lines of the logins a person saved there alone made right for the people it answers now, every other
        line as it was and the file untouched when none changes (logins.again), and at a person's room's logins call
        (`names`). The machine room's line for each folder found at that path, once a room ("" for none: its browser takes
        no login from it, and make refuses); folders that cannot be made are logged (need 160)."""
        folded = []
        for name in names if names is not None else [n for n in self.rooms if not self.owner(n) and logins.apart(n)]:
            try:
                if not await asyncio.to_thread(logins.ready, self.private, name):
                    folded.append(name)
                elif names is None:                      # at the start: a person's logins for the people it answers now
                    await asyncio.to_thread(logins.again, self.private, name, functools.partial(self.alone, name))
            except OSError as e:
                log.warning("logins: room %s: its browser.env was not made: %s", name, e)
        if not (new := [n for n in folded if n not in self.folders_said]):
            return ""
        self.folders_said.update(new)
        return f"{words.WORKING} " + words.BROWSER_FOLDER.format(rooms=", ".join(new))

    def move_held(self) -> str:
        """At a start: rules-overflow.md's rules into rules-topics.md, once (memory.move_held), and the machine-room line saying so."""
        try:
            n, why = memory.move_held(self.memory, context.books(self.private, self.room_confs))
        except OSError:
            log.exception("rules: %s did not move to %s; it stays as it was", memory.OVERFLOW, memory.TOPIC_RULES)
            return ""
        if why:                                          # a converted store: logged, never a machine-room line at every start
            log.info("rules: %s", why)
        return f"{words.DONE} " + words.TOPICS_MOVED.format(n=n, s="s" * (n != 1)) if n else ""

    def shadow_stop(self, name: str, room: Room, reply: str, sid: str, refused: bool = False, went: bool = False) -> list[tuple[str, str]]:
        """The evidence rules after a reply: ledgered and logged, never a block (shadow, DESIGN 8). `refused`: the said check
        turned this reply back, its own row written, so its person and quote rows are not written twice. `went`: no Stop rule
        turned it back, so each call it makes is a `calls` row with the cites its turn read (claim 19), a person's room's
        for its people, never the owner."""
        figure = memory.on_file(self.memory)
        said = self.ledger.said(name, sid, room.evidence.started)     # its replies posted earlier in this session
        found = evidence.check(reply, room.evidence, figure, said)
        found += evidence.check_claims(reply, room.evidence, self.memory.scope.roots)     # decision 25
        found += [] if room.in_owner_name() else evidence.check_sheet(reply, room.evidence)   # an owner's room refuses instead
        if not refused:                                   # a claim about a person needs a read, a quote its source
            found += evidence.check_person(reply, room.evidence, self.owner_names)
            found += evidence.check_quote(reply, room.evidence, said, self.owner_names)
        with room.lock:                                   # claim 3: the owner pushing back on a reply posted earlier
            pushed = [m.received for m in room.inflight if m.sender == "owner" and words.PUSHBACK.search(m.text)]
        found += evidence.stance(reply, pushed, room.evidence) if pushed and said and reply.strip() else []
        new = [f for f in found if f not in room.evidence.logged]
        for rule, detail in new:
            room.evidence.logged.add((rule, detail))
            self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule=rule,
                               detail=detail, reply_chars=len(reply))
            log.info("room %s: shadow %s: %s (not blocked)", name, rule, detail)
        if went:
            s = self.scoped.get(name, self.memory)
            for row in evidence.receipt_rows(reply, room.evidence, lambda p: memory.cite(s, Path(p).expanduser()) if p.startswith(("/", "~")) else p):
                if ("call", row["call"]) not in room.evidence.logged:
                    room.evidence.logged.add(("call", row["call"]))
                    self.ledger.call(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key,
                                     whom="owner" if room.in_owner_name() else name, **row)
        return new

    # the hooks
    def room_of(self, payload: dict[str, Any], auth: dict[str, str] | None = None) -> str | None:
        """The room a hook call belongs to: the binding that holds the call's token; for the install's
        own callers, by the payload's session id, else by its cwd (a room's work folder)."""
        if auth and auth.get("kind") == "room" and auth.get("room") in self.rooms:
            return str(auth["room"])
        name = self.sessions.by_session(str(payload.get("session_id", "")))
        if name in self.rooms:
            return name
        cwd = Path(str(payload.get("cwd") or "/nonexistent"))
        for n in self.rooms:
            work = self.state / "rooms" / n / "work"
            if cwd == work or work in cwd.parents:
                return n
        return None

    def notify_later(self, room: str, text: str, file: Path | None = None, fits: Fits | None = None, in_place: str = "",
                     hold: int = 0) -> None:
        """A gate's one line to the room, posted beside the hook's answer so the hook never waits on it;
        a held call's exact text too long to show goes right after it as a file. With `fits`, the comparison of the session
        whose call it is (hook_made), both are compared right before their sends (_notice); `in_place`, the line posted
        instead on a difference, and `hold`, the hold that line closes."""
        task = asyncio.get_running_loop().create_task(self._notice(room, text, file, fits, in_place, hold))
        self.later.add(task)
        task.add_done_callback(self.later.discard)

    async def _notice(self, room: str, text: str, file: Path | None, fits: Fits | None = None, in_place: str = "",
                      hold: int = 0) -> None:
        """The line, and the held file after it, each under its own key with the session's comparison, made on the channel's
        loop right before each send: a difference posts `in_place` (the adapter's own line when "") and none of the session's
        words, and closes the hold whose line it was (Ledger.hold_withheld). A gate's hold is made waiting (pre_tool) and is
        opened to the word here alone, once its line and its file went out (Ledger.hold_shown), so no word takes a hold whose
        call the room was not shown. A file withheld after its line went out closes the hold too, and Yerk's own line in its
        place says so (HELD_FILE_OTHERS); a file that could not go out leaves it waiting. A channel with no post_check (a
        stand-in) or no comparison: posted as any notice."""
        ch = self.channels[room]
        check = getattr(ch, "post_check", None) if fits is not None else None
        key = f"g{uuid.uuid4().hex[:12]}" if check is not None else None
        closed: list[int] = []                         # the line's comparison failed: the adapter calls close, once

        def close() -> None:
            closed.append(1)
            if hold:
                self.ledger.hold_withheld(hold)
        if check is None or key is None:
            await ch.notify(room, text)
        else:
            check(room, key, fits)
            await ch.notify(room, text, key=key, in_place=in_place, withheld=close)
        shown = not closed
        if file is not None:
            try:
                if check is None or key is None:
                    await ch.send_file(room, file, caption=words.HELD_FILE)
                else:
                    check(room, f"{key}-f", fits)
                    await ch.send_file(room, file, caption=words.HELD_FILE, key=f"{key}-f")
            except (OSError, ValueError) as e:            # send_file has already posted a visible notice
                log.warning("room %s: the held call's text file did not go out: %s", room, e)
                shown = False                              # its text was not shown: the hold stays waiting
            except OtherAudience:                          # its row failed POST_OTHERS (send_file); nothing of it posted
                log.info("room %s: the held call's text file not sent: %s", room, words.POST_OTHERS)
                if shown:                                  # its line went out saying the file follows
                    if hold:
                        self.ledger.hold_withheld(hold)    # closed first: a refused line below leaves it closed
                    await ch.notify(room, f"{words.WORKING} {words.HELD_FILE_OTHERS}")
                shown = False
        if shown and hold:
            self.ledger.hold_shown(hold)

    def time_row(self, table: str, row: dict[str, Any]) -> None:
        """Queue a timing row; one flush per batch runs on a thread, beside the hook's answer. None of a room held for its erase."""
        if row.get("room") in self.erasing:
            return
        with self.timing_lock:
            self.timing.append((table, row))
            if self.flushing:
                return
            self.flushing = True
        task = asyncio.get_running_loop().create_task(asyncio.to_thread(self.flush_times))
        self.later.add(task)
        task.add_done_callback(self.later.discard)

    def flush_times(self) -> None:
        with self.flush_lock:
            with self.timing_lock:
                rows, self.timing, self.flushing = self.timing, [], False
            try:
                self.ledger.many(rows)
            except Exception:
                log.exception("hook: %d timing rows were not written", len(rows))

    async def hook(self, payload: dict[str, Any], auth: dict[str, str] | None = None) -> dict[str, Any]:
        """Every hook event, timed: the daemon's own time per call goes to the hook_calls ledger, so
        the overhead per turn is a query on that table, never a guess. A call no binding
        explains is answered with the unbound marker and logged, never with a silent {}. A room's token's call reads as who its
        session was made for (hook_made into memory.HEARD_BY, "" as NOBODY: its per-message recall), whoever the room answers now;
        a call with no token reads the room as it answers now (the row its payload names is a gate line's comparison alone)."""
        t0 = time.monotonic()
        event = str(payload.get("hook_event_name") or "")
        name = self.room_of(payload, auth)
        out: dict[str, Any] = {}
        try:
            if name is None:
                log.warning("hook: %s from session %s (%s caller) matches no room binding; answered unbound",
                            event or "?", str(payload.get("session_id", ""))[:8] or "?", (auth or {}).get("kind") or "no")
                return (out := dict(hooks.UNBOUND))
            self.learn_transcript(name, payload)
            made = self.hook_made(name, payload, auth)
            heard = memory.HEARD_BY.set(made or memory.NOBODY) if auth and auth.get("kind") == "room" else None
            try:                                        # to_thread copies it into the prompt hook's thread (recall_for's reader)
                return (out := await self._hook(event, name, payload, made))
            finally:
                if heard is not None:
                    memory.HEARD_BY.reset(heard)
        finally:
            if (room := self.rooms.get(name or "")) and event != "SessionStart":   # SessionStart alone proved nothing
                room.hooked = True        # the process's hooks are alive (room._results says so when none came)
            hso = out.get("hookSpecificOutput") or {}
            outcome = (out.get("decision") or hso.get("permissionDecision")
                       or ("rewrite" if "updatedInput" in hso or "updatedToolOutput" in hso else "context" if hso else "pass"))
            self.time_row("hook_calls", {"t": round(time.time(), 3), "room": name or "",
                                         "session_id": str(payload.get("session_id", "")),
                                         "turn": room.turn_key if room else "", "event": event,
                                         "ms": round((time.monotonic() - t0) * 1000, 2), "outcome": str(outcome)})

    def learn_transcript(self, name: str, payload: dict[str, Any]) -> None:
        """The session's transcript path, from the first hook call that carries it, into the room's
        binding: an account hop then resumes by that path (R1), which Claude Code's docs promise.
        Only a path Claude Code would name is taken, an absolute `<session id>.jsonl`, so a room's own
        hook call cannot point its binding at another file (cold read F5); anything else is logged
        and ignored."""
        path = str(payload.get("transcript_path") or "")
        sid = str(payload.get("session_id", ""))
        if not path:
            return
        if not (sid and Path(path).is_absolute() and Path(path).name == f"{sid}.jsonl"):
            log.warning("hook: room %s named a transcript that is not its session's own file; ignored", name)
            return
        row = self.sessions.get(name) or {}
        if row.get("session_id") == sid and row.get("transcript") != path:
            self.sessions.update(name, transcript=path)

    def hook_made(self, name: str, payload: dict[str, Any], auth: dict[str, str] | None) -> str | None:
        """Who the session whose hook call it is was made for: a room's token's, as its row gave it at the token check
        (session_of_token), else the row whose session the payload names, taken only when that row's room is the call's own;
        None when no row has it, which Room.fits_kept reads as the owner's alone."""
        if auth and auth.get("kind") == "room":
            return str(auth.get("audience") or "")
        row = self.sessions.session_of_id(str(payload.get("session_id", "")))
        return row["audience"] if row and row["room"] == name else None

    async def _hook(self, event: str, name: str | None, payload: dict[str, Any], made: str | None = None) -> dict[str, Any]:
        sid = str(payload.get("session_id", ""))
        room = self.rooms.get(name or "")
        if event == "PreToolUse":
            if not room or not name:
                return {}
            looked = await self.ask_refusal(name, payload)      # an ask in a channel it could not post in: refused, never held
            out, line, in_place, hold, held = await asyncio.to_thread(self.pre_tool, name, room, sid, payload, looked)
            if line:                          # compared as the session that made the call, right before its send (hook_made)
                self.notify_later(name, line, held, room.fits_kept(made), in_place, hold)
            return out
        if event in ("PostToolUse", "PostToolUseFailure"):
            if room and name:
                failed = event == "PostToolUseFailure"
                err = str(payload.get("error") or "") if failed else ""
                ms = payload.get("duration_ms")
                self.time_row("tool_times", {"tool_use_id": str(payload.get("tool_use_id") or ""), "t": round(time.time(), 3),
                                             "room": name, "session_id": sid, "turn": room.turn_key,
                                             "tool": str(payload.get("tool_name") or ""),
                                             "ms": int(ms) if isinstance(ms, (int, float)) else None,
                                             "failed": int(failed), "error": err[:500] or None})
                if failed and str(payload.get("tool_use_id") or "") in self.rewrites:
                    line = await asyncio.to_thread(self.trash_failed, name, room, sid, payload)
                    self.notify_later(name, line, fits=room.fits_kept(made))    # it names the session's files
                else:
                    self.rewrites.pop(str(payload.get("tool_use_id") or ""), None)
                if (use := str(payload.get("tool_use_id") or "")) in self.uses and not (failed and room.closing):   # a call let
                    self.uses.discard(use)        # through on a word is back; one the stop itself cut off is not, and may have run
                    await asyncio.to_thread(self.ledger.released_ended, use)
            out = hidden.answer(payload)      # a result with a character a screen does not show, in its own shape without it; a failure's: {}
            if name and (line := await asyncio.to_thread(self.killed_told, name, sid)):     # off the loop: it waits for the groups' lock
                out = {"hookSpecificOutput": {"hookEventName": event, **out.get("hookSpecificOutput", {}), "additionalContext": line}}
            return out
        if event == "Stop":
            active, refused = bool(payload.get("stop_hook_active")), False
            reason = room.stop_check(active) if room else None
            if reason:
                log.info("room %s: Stop bounced once: an image was never read, or a picture never filed", name)
            elif room and name:
                said = payload["last_assistant_message"] if "last_assistant_message" in payload else None
                reason = room.silent_check(active, None if said is None else str(said or ""), self.ledger.landed(room.turn_key))
                if reason:
                    self.ledger.gate(room=name, session_id=sid, turn=room.turn_key, gate="silent", decision="bounce",
                                     tool="", rule="silent-ending", detail=reason[:300])
                    log.info("room %s: Stop bounced once: the turn ended with nothing visible", name)
                elif (stub := room.stub_check(active, None if said is None else str(said))):
                    reason, found = stub              # a shadow row so the morning diff counts every bounce
                    self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule="stub",
                                       detail=found, reply_chars=len(str(said)))
                    log.info("room %s: Stop bounced once: the final text only reports a filing (%s)", name, found)
                elif (told := room.filing_check(active, None if said is None else str(said), self.memory.docs)):
                    reason, found = told              # counted the same way as a stub
                    self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule="filing",
                                       detail=found, reply_chars=len(str(said)))
                    log.info("room %s: Stop bounced once: the final reports a filing (%s)", name, found)
                elif (note := room.note_check(active, None if said is None else str(said))):
                    reason, found = note              # counted the same way as a stub
                    self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule="note",
                                       detail=found, reply_chars=len(str(said)))
                    log.info("room %s: Stop bounced once: a note to yourself before the answer (%s)", name, found)
                elif (board := room.board_check(active, None if said is None else str(said))):
                    reason, found = board             # counted the same way as a stub
                    self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule="board",
                                       detail=found, reply_chars=len(str(said)))
                    log.info("room %s: Stop bounced once: a status board in a room with people (%s)", name, found)
                elif (retired := room.retired_check(active, None if said is None else str(said), self.gates.retired)):
                    reason, found = retired           # counted the same way as the board
                    self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule="retired",
                                       detail=found, reply_chars=len(str(said)))
                    log.info("room %s: Stop bounced once: a retired mark in a room without people (%s)", name, found)
                elif said and (paste := await self.paste(room, str(said), active, name)):
                    reason, found = paste             # the send tool's words and flag: one bounce per result in either place
                    self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule="paste",
                                       detail=found, reply_chars=len(str(said)))
                    log.info("room %s: Stop bounced once: a fenced block posted on an earlier day (%s)", name, found)
                elif said and (sheet := room.sheet_check(active, str(said), stop=True)):
                    reason, found = sheet             # the send tool's words and flag: one ask per result in either place
                    self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule="sheet",
                                       detail=found, reply_chars=len(str(said)))
                    log.info("room %s: Stop bounced once: %s", name, found)
                elif said and (hit := room.said_check(active, str(said), lambda: self.ledger.said(name, sid, room.evidence.started), self.owner_names)):
                    reason, rule, found = hit         # the send tool's words and flag: one refusal per result in either place
                    self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule=rule,
                                       detail=found, reply_chars=len(str(said)))
                    log.info("room %s: Stop bounced once: %s", name, found)
                    refused = True
                elif (fold := room.fold_check(active, None if said is None else str(said))):
                    reason, found = fold              # counted the same way as a stub
                    self.ledger.shadow(t=round(time.time(), 3), room=name, session_id=sid, turn=room.turn_key, rule="fold",
                                       detail=found, reply_chars=len(str(said)))
                    log.info("room %s: Stop bounced once: a folded message the reply never names (%s)", name, found)
            if room and name:
                try:
                    await asyncio.to_thread(self.shadow_stop, name, room, str(payload.get("last_assistant_message") or ""), sid, refused, not reason)
                except Exception:
                    log.exception("room %s: the shadow Stop check failed (nothing blocked)", name)
            return {"decision": "block", "reason": reason} if reason else {}
        if event == "SessionStart":
            if payload.get("source") == "compact":
                if name and self.sessions.by_session(sid) == name:    # the bound session's: its topic rules ride again after it, each once
                    (self.state / "rooms" / name / context.TOLD).unlink(missing_ok=True)    # (context.topics), and what changed since its start
                    context.forget(self.state / "rooms" / name / "rules-seen.json")         # is told again; a copy's leaves both records
                return await asyncio.to_thread(hooks.session_start, payload, self.state, lambda r: self.compact_pack(r, sid), name)
            prev = self.was_reset(name, sid) if name and payload.get("source") in ("startup", "clear") else ""
            if name and prev:                 # told only when the replaced session had answered something
                lost = self.ledger.answered_in(prev)
                self.ledger.gate(room=name, session_id=sid, turn="", gate="session", decision="reset" if lost else "reset-quiet", tool="",
                                 rule=str(payload.get("source")), detail=f"a new session {sid[:8]} replaced {prev[:8]} ({lost} answered turn(s) in it)")
                if lost:
                    self.notify_later(name, f"{words.NOTHING} {words.RESET}")
            return {}
        if event == "ConfigChange":
            await asyncio.to_thread(self.tamper, name, sid, payload)
            return {}                                     # ledgered, never blocked
        if event != "UserPromptSubmit":
            return {}
        out = await asyncio.to_thread(hooks.user_prompt_submit, payload, self.state, self.room_confs,
                                      lambda r, p: self.rooms[r].meta_for(p), self.budgets, None, self.recall_for, name, self.rules_news,
                                      self.taste_for, self.place_for, self.rules_topic, self.texting_told, self.killed_told)
        if out and "hookSpecificOutput" in out and name in self.rooms:
            prompt = str(payload.get("prompt", ""))
            said = self.said_in_turn(name, sid, prompt)
            if said and said.id not in self.worded and not self.ledger.word_used(said.id) and gates.is_word(
                    said.text, said.sender, self.gates):  # its words, no line ahead; never a word used before a restart (word_id)
                self.worded.add(said.id)                  # one message, one approval
                sender = said.sender
                row = self.ledger.approve(name, sender, self.gates.window_s, before=said.received,   # never a hold made after
                                          word=said.id, prev=said.prev_human,   # the word, nor a second hold by one word run again
                                          late=self.gates.late_word)            # past the window: said next, under a rule named there
                if row:
                    self.ledger.gate(room=name, session_id=sid, turn=self.rooms[name].turn_key, gate="approval",
                                     decision="approved", tool="", rule=row["rule"], detail=f"{row['what']}; by {sender}")
                    out["hookSpecificOutput"]["additionalContext"] += (
                        f"\n[approval] {sender} said {self.gates.word}: the held {row['what']} may run once now; "
                        "run the same action again.")
                elif old := self.ledger.lapsed(name, said.received, self.gates.window_s):   # need 217: too late for it, and told so
                    ago = words.since(time.time() - float(old["held"]))
                    self.ledger.gate(room=name, session_id=sid, turn=self.rooms[name].turn_key, gate="approval", decision="late",
                                     tool="", rule=old["rule"], detail=f"{old['what']}; by {sender}, shown {ago}")
                    out["hookSpecificOutput"]["additionalContext"] += words.WORD_LATE.format(
                        who=sender, word=self.gates.word, what=words.line(str(old["what"]), 80), ago=ago,
                        minutes=f"{self.gates.window_s / 60:g}", rest=words.WORD_LATE_NEXT if old["rule"] in self.gates.late_word else "")
            elif said and said.id not in self.worded and not self.ledger.word_used(said.id) and not said.files and self.owner(
                    name) and not self.room_confs[name].get("people") and gates.is_go(said.text, said.sender, self.gates):   # need 60:
                self.worded.add(said.id)                  # an owner room's, never a person's; the same: one message, one approval
                go, word = self.gates.go_ahead, self.gates.word
                row, waiting = self.ledger.go_ahead(name, said.sender, self.gates.window_s, go, said.id, said.received, said.prev_human,
                                                    self.gates.late_word)
                if row:
                    self.ledger.gate(room=name, session_id=sid, turn=self.rooms[name].turn_key, gate="approval", decision="approved",
                                     tool="", rule=row["rule"], detail=f"{row['what']}; by {said.sender}, a go-ahead")
                    out["hookSpecificOutput"]["additionalContext"] += (
                        f"\n[approval] {said.sender}'s go-ahead stands for {word}: {row['what']}, the one held action, may run once "
                        "now; run the same action again.")
                elif waiting and (kinds := " or ".join(self.gates.external[r]["what"] for r in go if r in self.gates.external)):
                    out["hookSpecificOutput"]["additionalContext"] += (     # told, so the room asks for the word, never tries again
                        f"\n[approval] {said.sender}'s go-ahead released nothing: it stands for {word} only from a new message sent "
                        f"after the one held action, {kinds}, was shown, with nothing between; ask for {word}.")
            added = str(out["hookSpecificOutput"]["additionalContext"])
            self.rooms[name].evidence.give(f"{prompt}\n{added}", recall=any(h in added for h in hooks.HEADS))
        return out

    def room_now(self, name: str) -> datetime:
        """The time now in the room's own zone: the clock note's reading (pre_tool), replaced in tests."""
        return datetime.now(ZoneInfo(str(self.room_confs.get(name, {}).get("timezone") or "UTC")))

    def pre_tool(self, name: str, room: Room, sid: str, payload: dict[str, Any],
                 looked: str = "") -> tuple[dict[str, Any], str, str, int, Path | None]:
        """The PreToolUse gates in order: hardline, trash, restart, people-files, approval. (answer, line for the room, the line in its place
        where the room's comparison fails: HELD_OTHERS for a hold, "" for the channel's own, the hold's id, 0 for none, and the
        held call's exact text as a file when too long to show, None for none: it rides with its own hold, never by the room's
        name). `looked`: why an ask in another channel could not go, read on the loop before (ask_refusal), "" for none."""
        tool, ti = str(payload.get("tool_name") or ""), dict(payload.get("tool_input") or {})
        tool = "Bash" if tool in ("Monitor", "PowerShell") else tool             # each runs its `command` in a shell
        v, work = None, str(self.state / "rooms" / name / "work")
        s, cwd = self.room_gates.get(name, self.gates), str(payload.get("cwd") or work)     # the room's own approval rules (gates.room_external)
        if tool == "Bash":
            free = self.owner(name) and "delete-outside" not in s.external       # his list drops it: a delete out there goes unasked
            v = gates.check_shell(str(ti.get("command") or ""), cwd, s, root=work, work_trash=True,      # its own trash (gates.moved)
                                  way="" if not self.owner(name) else words.DELETE_WAY_FREE if free else words.DELETE_WAY,
                                  outside=self.trash_refusal if free else None)
            if v and v.new_input is not None:
                v.new_input = {**ti, **v.new_input}
        if v is None and (what := gates.restart_hit(tool, ti, self.private, cwd)):
            why = (words.REBUILDING if self.rebuild_running()
                   else words.IN_PROGRESS if any(r.human_turn() for r in self.rooms.values()) else "")
            if why:
                model, line = gates.refused(what, why)
                v = gates.Verdict("restart", "deny", model, line, f"{what}; {why}")
        theirs = gates.people_hit(*gates.as_shell(tool, ti), self.people_paths, cwd, self.people_paths.get(name, [])) if v is None else None    # its own excepted
        if theirs and not self.owner(name):                   # an owner room's is held below (the people-files rule)
            v = gates.Verdict("people-files", "deny", words.PEOPLE_FILES_HERE,
                              detail=f"{theirs}: {str(ti.get('command') or ti.get('file_path') or ti.get('notebook_path') or '')[:200]}")
        if v is None and tool == texts.TOOL and (why := self.text_refusal(name, ti)):
            v = gates.Verdict("text", "deny", words.TEXT_NOT_SENT.format(why=why), detail=why)    # it could not go: nothing to approve
        if v is None and tool == deletes.TOOL and (why := self.delete_refusal(name, deletes.paths_of(ti))):
            v = gates.Verdict("delete", "deny", words.NOT_DELETED.format(why=why), detail=why)    # the same: nothing to approve
        if v is None and tool == "mcp__yerk__send" and gates.room_named(named := str(ti.get("room") or name), self.room_confs) is None:
            v = gates.Verdict("send", "deny", words.SEND_NOT_SENT.format(why=self.no_room(name, named)), detail=f"no room {named!r}")   # the same
        if v is None and looked:
            v = gates.Verdict("ask", "deny", words.ASK_NOT_THERE.format(why=looked), detail=looked)   # the same: nothing to approve
        mail = self.email_check(name, ti) if v is None and tool == emails.TOOL else None    # its files read once: key and preview
        if mail and (why := mail[2]):
            v = gates.Verdict("email", "deny", words.EMAIL_NOT_SENT.format(why=why), detail=why)  # the same: nothing to approve
        if v is None and tool == "mcp__yerk__schedule" and ti.get("action") == "add" and (later := self.unserved(str(ti.get("room") or ""))):
            v = gates.Verdict("schedule", "deny", words.JOB_NOT_SERVED.format(room=later), detail=f"{later}: served from the restart")
        key, shown = "", ""
        hit = gates.external_hit(tool, ti, name, s, self.room_confs, theirs or "") if v is None else None
        to = gates.room_named(str(ti.get("room") or ""), self.room_confs) if hit and hit[0] == gates.STANDING else None
        if hit and to and (given := self.standing(name).get(to)):        # the owner's standing word for that room: no hold
            v = gates.Verdict("approval", "standing", detail=f"{hit[1]}: {hit[2]}; on the owner's standing word, {given.get('by')}", rule=hit[0])
        elif hit:
            rule, what, call = hit
            if tool == texts.TOOL and len(many := texts.listed(ti)) > 1:
                what = words.TEXT_MANY.format(n=len(many))         # a list is one call: its card says how many texts the word sends
            # an email with every field and its files' sha256, a text with its list or its one person, each as its tool sends it
            key = gates.call_key(tool, mail[0] if mail else texts.normal(ti) if tool == texts.TOOL else ti)
            buy = paycards.preview(self.private, tool, ti)                 # a purchase in plain words, its total first
            shown = (texts.preview(ti) if tool == texts.TOOL               # no JSON: a text as it reads, to whom it goes
                     else emails.preview(mail[0], mail[1], dict(self.conf.get("gmail") or {})) if mail
                     else deletes.preview(ti) if tool == deletes.TOOL else buy or (gates.plain(tool, ti) if self.room_confs[name].get("people") else key))
            use, bound = str(payload.get("tool_use_id") or ""), gates.bound_to(tool, cwd)
            rel = self.ledger.release(name, rule, key, bound, self.gates.window_s, use)
            if rel:
                if use:
                    self.uses.add(use)
                v = gates.Verdict("approval", "release", detail=f"{what}: {call}; approved by {rel['approved_by']}", rule=rule)
                if tool in (texts.TOOL, deletes.TOOL, emails.TOOL):
                    self.released.add((name, key))
            else:
                go = rule in self.gates.go_ahead and self.owner(name) and not self.room_confs[name].get("people")
                was = self.ledger.shown_late(name, rule, key, bound, self.gates.window_s)   # need 217: shown before, never released
                late = "" if was is None else words.HELD_LATE.format(
                    ago=words.since(time.time() - was), word=self.gates.word, minutes=f"{self.gates.window_s / 60:g}",
                    rest=words.HELD_LATE_NEXT if rule in self.gates.late_word else "")
                model, line = gates.held(what, call, self.gates.word, exact=shown, go=go,
                                         cut=self.ledger.released_cut(name, rule, key, bound, self.started), late=late)
                model += words.STANDING_HINT.format(word=self.gates.word) if rule == gates.STANDING and to and self.admin(name) else ""
                v = gates.Verdict("approval", "hold", model, line, f"{what}: {call}", rule=rule)
        if v is None:                 # no gate has a word on it: a bare command is asked for a description, a time written ahead told the time now
            bare = tool == "Bash" and not str(ti.get("description") or "").replace("`", "").split()
            ahead = gates.ahead(tool, ti, now := self.room_now(name))     # its minutes (`later` is the schedule gate's above)
            if ahead:
                log.info("room %s: a time %d min ahead of the clock, told the time now", name, max(ahead))
            said = "\n".join(([words.STEP_UNSAID] if bare else []) + ([words.CLOCK_AHEAD.format(clock=clock_line(now))] if ahead else []))
            return ({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": said}} if said else {}), "", "", 0, None
        gid = self.ledger.gate(room=name, session_id=sid, turn=room.turn_key, gate=v.gate, decision=v.decision,
                               tool=tool, rule=v.rule, detail=v.detail, tool_use_id=str(payload.get("tool_use_id") or "") or None)
        hold, in_place, held = 0, "", None
        if v.decision == "hold":
            hold = self.ledger.hold_add(name, v.rule, v.detail.split(":")[0], gid, key, cwd,
                                        waits=True)       # the exact call: the receipt; waiting until its line and file went out (_notice)
            in_place = f"{words.WORKING} {words.HELD_OTHERS}"     # names nothing of the call and does not say the word
            if len(shown) > gates.SHOW:                   # too long for one message: the text shown, as a file
                path = self.state / "rooms" / name / "held" / f"{gid}.txt"
                path.parent.mkdir(parents=True, exist_ok=True)
                write_private(path, shown + "\n")
                held = path
        if v.decision == "rewrite" and v.new_input:
            self.rewrites[str(payload.get("tool_use_id") or "")] = (name, str(v.new_input.get("command")), v.names)
        log.info("room %s: gate %s %s: %s", name, v.gate, v.decision, v.detail[:160])
        return v.output(), v.line, in_place, hold, held

    def said_in_turn(self, name: str, sid: str, prompt: str) -> Inbound | None:
        """The message behind a prompt, for the approval word: the hook call must carry the room's bound
        session id (the cwd fallback is not enough), and the prompt must be a message the room itself
        wrote into its running turn, as it wrote it (a recap or the fold's line ahead of it too). /hook has
        no secret yet (restart test R3), so this binding is what keeps a posted "approve" from counting."""
        if self.sessions.by_session(sid) != name:
            return None
        room = self.rooms[name]
        with room.lock:
            return next((m for m in room.inflight if prompt.strip() in (m.text.strip(), m.sent.strip() or m.text.strip())), None)

    def trash_failed(self, name: str, room: Room, sid: str, payload: dict[str, Any]) -> str:
        """A rewritten delete whose trash command failed: ledgered, and one line for the room."""
        _, cmd, names = self.rewrites.pop(str(payload.get("tool_use_id") or ""))
        err = str(payload.get("error") or "")
        first = next((x for x in err.splitlines()[1:] if x.strip()), err.splitlines()[0] if err else "it failed")
        self.ledger.gate(room=name, session_id=sid, turn=room.turn_key, gate="trash", decision="failed", tool="Bash",
                         rule="", detail=f"{cmd[:160]}: {err[:200]}")
        why = first.strip().rsplit(": ", 1)[-1] if first.count(": ") > 1 else first.strip()     # mv's reason, never its paths
        return f"{words.NOT_DONE} {words.TRASH_FAILED.format(name=names[:24], why=why[:22])}"

    def was_reset(self, name: str, sid: str) -> str:
        """The session a new one replaced in this room ("" if none: a resume keeps its id and is not one)."""
        mark = self.state / "rooms" / name / "last-session"
        prev = mark.read_text().strip() if mark.is_file() else ""
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(sid)
        return prev if prev and prev != sid else ""

    def tamper(self, name: str | None, sid: str, payload: dict[str, Any]) -> None:
        """ConfigChange: who (room and account), what (source and file), when, the hashes before and after
        and the diff's hash. Line hashes are kept between calls, never the file's text."""
        f = Path(str(payload.get("file_path") or ""))
        try:
            data = f.read_bytes() if f.is_file() and f.stat().st_size < 4_000_000 else b""
        except OSError:
            data = b""
        lines = [hashlib.sha1(x).hexdigest() for x in data.splitlines()]
        keep = self.state / "tamper" / (hashlib.sha1(str(f).encode()).hexdigest()[:16] + ".lines")
        before = keep.read_text().split() if keep.is_file() else []
        diff = "\n".join(difflib.unified_diff(before, lines, lineterm="", n=0))
        keep.parent.mkdir(parents=True, exist_ok=True)
        write_private(keep, "\n".join(lines))
        room = self.rooms.get(name or "")
        acct = room.rp.account.name if room and room.rp else ""
        self.ledger.tamper(t=round(time.time(), 3), who=f"{name or '?'}:{acct or '?'}", room=name or "", session_id=sid,
                           source=str(payload.get("source") or ""), file=str(f),
                           sha_before=hashlib.sha256("\n".join(before).encode()).hexdigest() if before else None,
                           sha_after=hashlib.sha256(data).hexdigest() if data else None,
                           diff_sha=hashlib.sha256(diff.encode()).hexdigest(),
                           diff_lines=sum(1 for x in diff.splitlines() if x[:1] in "+-" and x[:3] not in ("+++", "---")))

    async def control(self, payload: dict[str, Any], auth: dict[str, str] | None = None) -> dict[str, Any]:
        """`yerk room close ROOM`: close the room's process now unless a turn runs; the session stays.
        `yerk room compact ROOM`: the overflow path's /compact, asked for, when no turn runs.
        `yerk room stop ROOM`: the running turn ends as /stop ends one (room_stop); `ok` and `running` say whether one ran.
        `yerk worker ...`: start, list, stop, report. `{"job": ...}`: the job runner's fire and result.
        Under the worker secret only `recall` and `read_memory` answer, each alone in its call: a worker starts nothing, and
        another key beside one of the two would be served before it (2026-11-24: `worker` beside an empty `recall` was). Under
        a people room's worker's own token (its auth names its room) the two answer for that room, whatever room the call names."""
        if auth and auth.get("kind") == "worker" and not (len(payload) == 1 and (isinstance(payload.get("recall"), dict)
                                                                                 or isinstance(payload.get("read_memory"), dict))):
            log.warning("control: a worker-secret call asked for %s; refused", ", ".join(sorted(payload)) or "nothing")
            return {"ok": False, "error": "the worker secret reads memory only (recall, read_memory)"}
        if isinstance(payload.get("worker"), dict):
            req = dict(payload["worker"])
            return await self.workers.handle(str(req.get("room") or ""), req, hand=True)   # by hand: never moved (worker_limit)
        if isinstance(payload.get("job"), dict):
            req = dict(payload["job"])
            return await self.jobs.handle(str(req.get("room") or ""), req)
        if isinstance(payload.get("pictures"), dict):   # `yerk pictures backfill ROOM`
            return await self.pictures(dict(payload["pictures"]))
        if isinstance(payload.get("needs"), dict):      # `yerk needs build DAY N`, `yerk needs decline DAY N`
            req = dict(payload["needs"])
            if req.get("action") == "decline":
                return await self.need_down(str(req.get("day") or ""), int(req.get("n") or 0), str(req.get("why") or ""))
            return await self.need_build(req, hand=True)
        if isinstance(payload.get("discord"), dict):    # `yerk texting discord-add KEY --first NAME`, the id on its stdin
            return await self.discord_add(dict(payload["discord"]))
        mine = str(auth.get("room") or "") if auth and auth.get("kind") == "worker" else ""   # a people room's worker: its room's
        heard = memory.HEARD_BY.set(self.workers.heard_in(mine) if mine else "")    # read as who its spec was started for (D4)
        try:
            if isinstance(payload.get("recall"), dict):     # a worker's read-only tools, from its own stdio server
                req = dict(payload["recall"])
                return await self.tool_recall(mine or str(req.get("room", "")), str(req.get("query", "")), int(req.get("k") or memory.RECALL_K),
                                              str(req.get("since") or ""), str(req.get("until") or ""))
            if isinstance(payload.get("read_memory"), dict):
                req = dict(payload["read_memory"])
                return await self.tool_read_memory(mine or str(req.get("room", "")), str(req.get("path", "")),
                                                   int(req.get("start") or 1), int(req.get("lines") or memory.READ_LINES))
        finally:
            memory.HEARD_BY.reset(heard)
        if isinstance(payload.get("morning") or payload.get("machine"), dict):   # the morning diff, a deploy card:
            req = dict(payload.get("morning") or payload["machine"])                # the machine room only (L197)
            name = str(req.get("room", ""))
            if self.room_confs.get(name, {}).get("role") != "machine" or name not in self.channels:
                return {"ok": False, "error": f"no machine room {name!r} runs here"}
            ids = await self.channels[name].send_text(name, str(req.get("text", "")), key=str(req.get("key") or "") or None)
            return {"ok": bool(ids), "message_ids": ids}
        if isinstance(payload.get("erase"), dict):      # `yerk room erase ROOM --go ROOM`: the room held, then served again (room_erase)
            return await self.room_erase(*(str(payload["erase"].get(k) or "") for k in ("room", "step", "token")))
        if "new" in payload:                            # `yerk room new ROOM`: /new's own (room_new)
            return await self.room_new(str(payload["new"]))
        if "stop" in payload:                           # `yerk room stop ROOM`: /stop's own (room_stop), from the box
            if (name := str(payload["stop"])) not in self.rooms:
                return {"ok": False, "line": words.FRESHEN_NO_ROOM.format(room=name)}
            out = await self.room_stop(name)            # its ok, read in Room.stop's one hold of the lock: a turn ran, and is stopped
            return {"ok": out["ok"], "room": name, "running": out["ok"], "line": out["line"]}
        if "freshen" in payload:                        # `yerk room freshen ROOM [--back [--if-unanswered]]`: a move to a fresh session, or back
            return await self.room_freshen(str(payload["freshen"]), bool(payload.get("back")), bool(payload.get("if_unanswered")))
        if payload.get("compact"):
            target = self.rooms.get(str(payload["compact"]))
            if target is None:
                return {"ok": False, "error": f"no room {payload['compact']!r}; rooms: {', '.join(self.rooms)}"}
            outcome = await asyncio.to_thread(target.compact_now)
            return {"ok": outcome == "ok", "room": target.name, "compact": outcome}
        room = self.rooms.get(str(payload.get("close", "")))
        if room is None:
            return {"ok": False, "error": f"no room {payload.get('close')!r}; rooms: {', '.join(self.rooms)}"}
        closed = await asyncio.to_thread(room.reap_idle, None, True)
        return {"ok": True, "room": room.name, "closed": closed, "busy": room.busy}

    def room_pids(self) -> dict[str, int]:
        """Each open room's Claude Code pid (the stall dump's /proc lines)."""
        return {n: r.rp.proc.pid for n, r in list(self.rooms.items()) if r.rp is not None and r.rp.proc is not None}

    async def status_now(self, payload: dict[str, Any], auth: dict[str, str] | None = None) -> dict[str, Any]:
        """/status: what runs now, for `yerk status` and any program that asks (status.py); {"live": true} asks
        each account's meters now (the card's), else only a reading under a minute old is used."""
        out = await asyncio.to_thread(status.collect, self.private, self.state, self.accounts, self.cooldowns, self.ledger,
                                      self.rooms, live=bool((payload or {}).get("live")))
        named = getattr(self.link, "channel_name", None)      # a watched channel by its name where the adapter knows it
        for r in out["rooms"]:
            if named and r.get("watch") and (name := named(r["watch"])):
                r["watch_name"] = name
        return {**out, "started": self.started, "commit": self.commit,
                "connected": bool(getattr(self.link, "connected", False)),
                "rebuilding": await asyncio.to_thread(self.rebuild_running)}   # deploy waits it out, as the gate does

    def write_status(self, mode: str) -> None:
        """state/yerkd.json: what is running, for `yerk room close` and the probes, and the page as other screens reach it
        (page.reach), the host `yerk room page` prints."""
        try:
            far = page.reach(self.conf, self.port)
        except ValueError:                        # not an address: the Mac's open says why
            far = ""
        write_private(self.state / "yerkd.json", json.dumps({
            "pid": os.getpid(), "port": self.port, "mode": mode, "started": round(time.time(), 3),
            "rooms": sorted(self.rooms), "secret_file": str(self.secret_file),      # paths, never values
            "worker_secret_file": str(self.worker_secret_file), **({"page": far} if far else {})}))

    async def serve_http(self) -> None:
        """/mcp, /hook, /control and the pages on loopback, and with [page] listen the page's routes alone on the box's
        tailnet or LAN address too, on the same port (page.sockets), so the Mac and phone open the page."""
        import uvicorn
        socks = page.sockets(self.conf, self.port)
        app = mcp_server.app(mcp_server.build(self, self.port, self.hook, self.control, self.status_now, self.page), self.check(),
                             frozenset(str(s.getsockname()[0]) for s in socks[1:]))
        self.http = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning"))
        await self.http.serve(sockets=socks or None)

    def listening(self) -> bool:
        """The HTTP port is bound: READY=1 may go out (a start counts only when it can answer)."""
        return self.http is not None and bool(self.http.started)

    async def until_stopped(self, tasks: list[asyncio.Task[Any]], close: Callable[[], Awaitable[Any]]) -> None:
        """The daemon runs until one of its tasks ends (the channel's start raising at boot ends it as before: that error
        is the exit) or SIGTERM or SIGINT comes. On a signal: STOPPING=1 to systemd, every room's process ended (a turn
        mid-run is cut and its messages stay open in the ledger, marked, so the next start takes it up again), each config
        call in flight let end in its row (configs_end, CONFIG_CAP at most), the channel closed clean, the HTTP server ended,
        exit 0; measured 1 to 2 s with a turn running (signal drill)."""
        asked = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, asked.set)
        waiter = asyncio.create_task(asked.wait())
        done, _ = await asyncio.wait([waiter, *tasks], return_when=asyncio.FIRST_COMPLETED)
        if waiter not in done:
            waiter.cancel()
            for t in done:
                t.result()                                # a task that raised: its error ends the daemon
            return
        notify("STOPPING=1")
        self.stopping.set()
        asked_it = setup.asked_by(setup.waits(self.state))       # the rooms whose own ask this stop is
        cut = await asyncio.gather(*(asyncio.to_thread(r.shutdown, n in asked_it) for n, r in self.rooms.items()))
        self.page.close()                         # every live page's feed ends, so an open tab never holds the stop
        log.info("stopping: %d room(s) closed, %d turn(s) cut; a cut turn is taken up again at the next start", len(cut), sum(cut))
        await self.configs_end()                  # a config call in flight ends in its row while the channel it may need is up
        with contextlib.suppress(Exception):
            await close()
        if self.http is not None:                 # and its own end awaited (tasks[0] is serve_http): a cancel mid-serve
            self.http.should_exit = True          # cut uvicorn's lifespan and logged a CancelledError traceback per stop
            await asyncio.wait(tasks[:1], timeout=5)
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def reap(self, every: float = 60.0) -> None:
        while True:
            await asyncio.sleep(every)
            for room in self.rooms.values():
                await asyncio.to_thread(room.idle_compact)     # first: a room it holds is busy, so the reap leaves it open (a copy holds nothing)
                await asyncio.to_thread(room.reap_idle)
                await asyncio.to_thread(room.moved_sweep)      # a move past its days, or gone back: its record and copy go
            await asyncio.to_thread(self.groups.sweep)         # a room's memory group that something it started outlived it in
            try:
                await self.workers.reconcile()         # the backstop for a missed watch event
            except Exception:
                log.exception("workers: the reconcile pass failed")

    async def keep_meters(self, every: float = 30.0) -> None:
        """Each account's live reading kept under usage.EVERY old for /status's first answer: one step of usage.keep (one
        account read at most, through nice) in a thread, then `every` seconds' sleep, forever; none with no account. A step
        that raises is a warning, once for each distinct message, and the next step runs: a keeper that died unseen would
        bring the stale card back. A reading it files ends a rate limit's rest it shows over (usage.back)."""
        tried: dict[str, float] = {}
        said: set[str] = set()
        while True:
            if self.accounts:
                try:
                    await asyncio.to_thread(usage.keep, self.accounts, self.state, tried, cooldowns=self.cooldowns)
                except Exception as e:
                    if (why := f"{type(e).__name__}: {e}") not in said:
                        said.add(why)
                        log.warning("usage: a step of the meters' keeper failed, the next runs in %g s: %s", every, why)
            await asyncio.sleep(every)

    async def refresh_inbox(self, every: float) -> None:
        """The light check behind the `texts` tool: every `every` seconds, read the owner's newest texts off the Mac if it
        answers and copy them to the box, its own short wakes included, so a room asked while the Mac sleeps answers from a
        copy no older than the Mac's last wake. Never a busy loop (it sleeps between checks) and never a keep-awake or a
        wake: ssh fails fast on a shut Mac and nothing is retried. [imessage] poll_seconds = 0 turns it off (not started)."""
        while True:
            await asyncio.sleep(every)
            if host := self.mac_host():
                try:
                    await asyncio.to_thread(inbox.refresh, self.state, host)
                except Exception:
                    log.exception("inbox: the light check failed")

    async def run_discord(self) -> None:
        from .channels.discord import DiscordChannel
        d = self.conf.get("discord", {})
        if not isinstance(d, dict) or not d.get("token_file"):   # the first yerkd.toml is the README's three-line [discord] table
            raise SystemExit("yerkd.toml: no [discord] token_file; write the [discord] table from README.md, Install, with the "
                             "bot's token in a 0600 file under the private folder's secrets/")
        token_path = self.private / str(d["token_file"])
        if not token_path.is_file():
            raise SystemExit(f"yerkd.toml: [discord] token_file {d['token_file']} is not a file under the private folder")
        token = token_path.read_text().strip()
        if not token:
            raise SystemExit(f"yerkd.toml: [discord] token_file {d['token_file']} is empty; put the bot's token in it")
        guard = LoopGuard(max_events=int(d.get("webhook_burst", 100)))   # per 5 minutes, then 10 off
        owner = discord_id(d.get("owner"))
        if owner is None:                        # the rooms still start; every command names the setting
            log.warning("discord: [discord] owner in yerkd.toml is %s, so no person's message is answered and every "
                        "slash command says to set it", "missing" if "owner" not in d
                        else f"a {type(d['owner']).__name__}, not a Discord user id")
        dc = DiscordChannel(token, owner, [int(x) for x in d.get("test_senders", [])], self.ledger,
                            guard=guard, state=self.state, capture=self.daily.capture,
                            daemon=self if flag(d.get("commands"), True) else None, taste=self.taste_heard, word=self.texting_word,
                            assistants=self.bots(self.room_confs), reveal=max(float(d.get("reveal_seconds", 300)), 0.0))
        for name, conf in self.room_confs.items():
            self.room_serve(name, conf, dc)
        if not dc.rooms:
            raise SystemExit("no room has a discord:<channel id> in rooms.toml")
        self.workers.begin(asyncio.get_running_loop())
        self.page.begin(asyncio.get_running_loop())
        self.pipeline.begin()                            # before any task: a need's claim whose builder never started, queued
        moved = self.move_held()                         # before any room starts; said after the connect

        async def say_moved() -> None:
            if moved:
                await self.jobs.alert(None, moved, 0)
        dc.after_recover.append(say_moved)
        folded = await self.browsers()                   # before any room's process, so before its browser; said after the connect

        async def say_folded() -> None:
            if folded:
                await self.jobs.alert(None, folded, 0)
        dc.after_recover.append(say_folded)
        dc.after_recover.append(self.workers.reattach)   # their cards are edited, so after the connect
        dc.after_recover.append(self.jobs.reattach)      # a script run that ended with no daemon up: delivered late
        dc.after_recover.append(self.workers.go_on_left)   # behind all of those: what a turn that itself went on left
        dc.after_recover.append(self.pipeline.tick)      # the needs pipeline at start: a deploy proven meanwhile is live
        dc.after_recover.append(self.science_start)      # the rooms' data-science Python, built when its pins changed
        dc.after_recover.append(self.told_soon)          # a config restart's lines, said in the rooms that asked it
        self.write_status("discord")
        self.link = dc
        poll = float(dict(self.conf.get("imessage") or {}).get("poll_seconds", inbox.POLL))
        checks = [self.refresh_inbox(poll)] if poll > 0 else []      # [imessage] poll_seconds = 0: the texts copy is off
        self.discord_start()                             # [texting.discord]: a reader run on the owner's word, never a task
        tasks = [asyncio.create_task(c) for c in (self.serve_http(), self.reap(min(60.0, self.idle_seconds / 2)),
                                                   self.beat.tick(self.listening), self.keep_meters(), self.pipeline.watch(), *checks,
                                                   *self.texting(), dc.start())]
        await self.until_stopped(tasks, dc.close)


def claim(state: Path) -> int:
    """One daemon per state folder: an exclusive flock on <state>/yerkd.lock, held for the process's life (the kernel
    drops it with the process, so a kill -9 leaves nothing to clear) and taken before the ledger opens, so a second
    yerkd on the same folder stops with one line before any migration, crash repair or day-log rewrite."""
    state.mkdir(parents=True, exist_ok=True)
    fd = os.open(state / "yerkd.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise SystemExit(f"another yerkd runs on {state} (yerkd.json names its pid); stop it first") from None
    return fd


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="yerkd", description="The Yerk AI daemon.")
    p.add_argument("--private", help="private folder (default: $YERK_PRIVATE, else the fake example layer)")
    p.add_argument("--state", help="state folder (default: $YERK_STATE, else ~/.local/state/yerk)")
    p.add_argument("--port", type=int, default=0, help="local port for /mcp and /hook (default: yerkd.toml, else free)")
    p.add_argument("--idle-minutes", type=float, default=30.0, help="close a room's process after this long idle")
    p.add_argument("--config-dir", help="use only this account's Claude Code config folder (the contract probes' smoke)")
    return p


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("mcp").setLevel(logging.WARNING)   # the MCP library logs every request at INFO: two thirds of the journal
    priv, state = private_dir(a.private), state_dir(a.state)
    claim(state)                                 # before the ledger opens: a second daemon writes nothing
    walls.tmp_emptied(state)                     # no room's process is alive: each room's temp folder emptied, here alone
    y = Yerkd(priv, state, port=a.port, idle_minutes=a.idle_minutes,
              only_account=from_dir(a.config_dir) if a.config_dir else None, log_dir=state / "logs")
    log.info("%s", docs.start(state, priv))     # Yerk's own docs for every room, as this checkout has them (docs.own)
    (state / "logs").mkdir(exist_ok=True)
    asyncio.run(y.run_discord())
    return 0


if __name__ == "__main__":
    sys.exit(main())
