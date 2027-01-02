"""Where Yerk AI keeps things and how it reads them: its own tables such as budgets.toml, the private folder, the state folder."""
from __future__ import annotations

import contextlib
import copy
import functools
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("yerk.config")
_parsed = functools.lru_cache(maxsize=16)(tomllib.loads)         # load_toml's, by a file's whole text, so one that changed is read anew
PACKAGE = Path(__file__).resolve().parent
REPO = PACKAGE.parent
EXAMPLE_PRIVATE = REPO / "examples" / "private"
EFFORTS = ("low", "medium", "high", "xhigh", "max")      # Claude Code 2.1.301's --effort levels (its --help)
INDEX_HEADER = "x-yerk-index"       # the header a meaning search carries yerk-index's token in (embeddings.Server, memory.meaning)
SECRET_HEADER = "x-yerk-secret"     # the header a call to the daemon carries its token in (mcp_server's guard, jobs.post_control): here, so a job loads no tool server for it
_IGNORED: set[tuple[str, str, str]] = set()             # (room, key, value) of an override already logged
_EXAMPLE_SAID = False                                    # private_dir has said the example layer on stderr
# <state>/rooms/<room>/starts/, beside assembled.jsonl: each session's start file as it began (<id>.md) and the texts news tells
# it was built from (<id>.json), so a resumed session keeps the system prompt it started with (engine.kept_start, context.news);
# the .json keeps too when the text was built and each appended part's characters in it (`yerk map` reads them), news never
STARTS, BUILT, SIZES = "starts", "built", "sizes"
# The pages `yerk docs` keeps (docs.py), slug = URL, [docs] pages in yerkd.toml replacing them whole: the prompting guide,
# the prompting page of each model in models.toml, and the Claude Code pages a room's harness leans on (the system prompt
# flags are on cli-reference and the Agent SDK's page). Each answered `Accept: text/markdown` with Markdown on 2026-10-21.
# 2026-11-09: prompting-fable-5-2 added the day Claude Fable 5.2 shipped, since a room's checks read its own model's page (shape.page_of); 2026-12-21: both 5.6 pages.
_PE, _CC = "https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/", "https://code.claude.com/docs/en/"
DOCS_PAGES = {"prompting-guide": _PE + "claude-prompting-best-practices",
              **{f"prompting-{m}": f"{_PE}prompting-claude-{m}" for m in ("opus-5-6", "sonnet-5-6", "opus-5-5", "sonnet-5-5", "haiku-5-5", "fable-5-2", "fable-5-1", "fable-5")},
              **{f"code-{p.rsplit('/', 1)[-1].removeprefix('modifying-')}": _CC + p for p in
                 ("settings", "hooks", "memory", "sandboxing", "mcp", "cli-reference", "agent-sdk/modifying-system-prompts")}}


def table(name: str) -> Path:
    """budgets.toml or failures.toml: inside the installed package, else at the repo root."""
    for base in (PACKAGE, REPO):
        if (base / name).is_file():
            return base / name
    raise FileNotFoundError(name)


def head(tree: Path) -> str:
    """The commit checked out in `tree`; "" outside a git checkout. yerkd and yerk-index each keep the one they started on."""
    try:
        return subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


SETTINGS = ("yerkd.toml", "rooms.toml", "accounts.toml", "jobs.toml")      # the private folder's, written by hand: how a command ends on a bad one (cli.main)


class Unread(tomllib.TOMLDecodeError):
    """A TOML file that is there and does not read. Its words are the file's name and the line, never a word of the file; `path`, the file."""
    def __init__(self, why: str, path: Path):
        ValueError.__init__(self, why)
        self.strerror, self.path = why, path


def load_toml(path: Path) -> dict[str, Any]:
    """The table a TOML file holds as it stands now, the caller's own to write; Unread for one that does not read. The same text is parsed once: budgets.toml
    takes 11 ms each time."""
    try:
        return copy.deepcopy(_parsed(path.read_text()))
    except ValueError as e:                        # tomllib's own words may quote the file; at the end of it they name no line
        from . import words                        # late: only here
        n = (e.object[:e.start].count(b"\n") + 1 if isinstance(e, UnicodeDecodeError) else
             int(m[1]) if (m := re.search(r"\(at line (\d+), column \d+\)$", str(e))) else path.read_text().rstrip("\n").count("\n") + 1)
        raise Unread(words.FILE_UNREAD.format(file=path.name, line=n), path) from e


def kept_json(path: Path, kind: type = dict) -> Any:
    """What a JSON file Yerk AI keeps for itself holds: its table, or its rows with `kind` list; an empty one when there is no
    file, it does not read, or it holds something else. Never for a file that is then written back (json_to_change) or whose loss has to be told."""
    try:
        got = json.loads(path.read_text())
    except (OSError, ValueError):
        return kind()
    return got if isinstance(got, kind) else kind()


def set_aside(path: Path) -> bool:
    """A file Yerk AI keeps for itself that is there and is not what it should be: kept beside itself as NAME.unread-TIME and said in the
    log, so nothing it held is lost when a new one is written. False when there is none; one that cannot be moved raises (OSError)."""
    to = path.with_name(f"{path.name}.unread-{time.time_ns()}")
    try:
        os.rename(path, to)
    except FileNotFoundError:
        return False
    log.error("%s does not read as what it holds: kept as %s, and a new one is begun", path, to.name)
    return True


def rolled(path: Path) -> list[Path]:
    """The parts a log at `path` was rolled to (roll), oldest first (<name>.1, .2, ...), until the nightly sweep cuts each into its day's
    archive in that order (retention.py)."""
    return sorted((p for p in path.parent.glob(f"{path.name}.*") if p.suffix[1:].isdigit()), key=lambda p: int(p.suffix[1:]))


def roll(path: Path) -> None:
    """The log at `path` made its next part, never over one. A process that has it open writes on in the part."""
    os.replace(path, path.with_name(f"{path.name}.{int(done[-1].suffix[1:]) + 1 if (done := rolled(path)) else 1}"))


def json_to_change(path: Path, kind: type = dict) -> Any:
    """`kept_json` for a file that is then written back: an empty one only where there is no file, since the write loses whatever a bad one held.
    One there that is not what it should be is set aside first; one that cannot be opened raises (OSError), so nothing is written over it."""
    try:
        got = json.loads(path.read_text())
    except FileNotFoundError:
        return kind()
    except ValueError:
        got = None
    if not isinstance(got, kind):
        set_aside(path)
        return kind()
    return got


def toml_value(v: Any) -> str:
    """One value as TOML writes it, which reads back the same: true or false, a number, a string (a DEL escaped, a lone surrogate as ?), a list or a
    table, on its one line."""
    if isinstance(v, dict):
        return "{" + ", ".join(f"{toml_value(str(k))} = {toml_value(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return f"[{', '.join(toml_value(x) for x in v)}]"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return short if isinstance(v, float) and float(short := f"{v:g}") == v else repr(v)
    return json.dumps(str(v).encode("utf-8", "replace").decode(), ensure_ascii=False).replace("\x7f", "\\u007f")


def flag(value: Any, default: bool = False) -> bool:
    """A yes-or-no setting, read strictly: a TOML true or false, or the word "true" or "false" in
    quotes (any case); any other value is the default, so a quoted "false" turns nothing on."""
    if isinstance(value, bool):
        return value
    word = value.strip().lower() if isinstance(value, str) else ""
    return word == "true" if word in ("true", "false") else default


def discord_id(value: Any) -> int | None:
    """A Discord id setting, read strictly: a TOML integer or digits in quotes; None for anything else
    (missing, a bool, a float, which cannot hold an id exactly, other text, zero)."""
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdigit():
        value = int(value.strip())
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def budgets(conf: dict[str, Any] | None = None) -> dict[str, Any]:
    """budgets.toml, its `total` and `cap` each the sum of the lines below it where the file leaves it out (a file that writes
    one keeps its own number); with the private yerkd.toml's `conf` and its [limits] uncapped true, `limits` beside its tables (uncapped)."""
    b = load_toml(table("budgets.toml"))
    for t, key, under in ((b["session_start"], "total", ("claude_code", "appended")), (b["per_message"], "cap", ("parts", "on_hit"))):
        t.setdefault(key, sum(sum(t[u].values()) for u in under))
    return {**b, "limits": {"uncapped": True}} if flag(dict((conf or {}).get("limits") or {}).get("uncapped")) else b


def uncapped(b: dict[str, Any]) -> bool:
    """budgets `b` of an uncapped install: every character budget reads as unlimited for what is sent, its number a measurement."""
    return bool(b.get("limits", {}).get("uncapped"))


def clamped_window(tokens: Any) -> int:
    """An autoCompactWindow as Claude Code keeps one, a room's (Yerkd.window) and a worker's ([workers] compact_window) alike:
    0 leaves it to the model; any other number is clamped to 100,000 to 1,000,000, since Claude Code drops a value outside
    that silently and compacts at its own default."""
    w = int(tokens or 0)
    return min(max(w, 100000), 1000000) if w else 0


def private_dir(arg: str | None = None, *, quiet: bool = False) -> Path:
    """--private, then $YERK_PRIVATE, then the fake example layer shipped with the repo, said on stderr the first time a
    process falls back to it, so a command never answers about the example rooms against the real state folder unsaid.
    `quiet`: a caller that never answers on that layer (`yerk deploy` takes the daemon's own, `yerk add` refuses there)."""
    global _EXAMPLE_SAID
    p = arg or os.environ.get("YERK_PRIVATE")
    if p:
        return Path(p).expanduser()
    if not (quiet or _EXAMPLE_SAID):
        from . import words
        _EXAMPLE_SAID = True
        print(f"{words.WORKING} {words.EXAMPLE_LAYER}", file=sys.stderr)
    return EXAMPLE_PRIVATE


def state_dir(arg: str | None = None) -> Path:
    """--state, then $YERK_STATE, then $XDG_STATE_HOME/yerk (~/.local/state/yerk); made 0700, so nothing in it
    (the conversation logs, the ledger, a room's context) is another local user's to read."""
    p = arg or os.environ.get("YERK_STATE")
    d = Path(p).expanduser() if p else Path(os.environ.get("XDG_STATE_HOME", "~/.local/state")).expanduser() / "yerk"
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    if d.stat().st_mode & 0o077:                            # an install from before 0700: the next start, yerkd, yerk or a deploy, closes it
        d.chmod(0o700)
    return d


# Every key a loader reads from a room in rooms.toml, in plain words; `yerk doctor` names any other as a typo (test_doctor fails on
# a read past it), and docs/settings.md is written from it (decision 16). A file's path is relative to the room's layer.
ROOM_WORDS = {
    "accounts": "the accounts the room is tried on, in this order, then the rest of accounts.toml; the settings tool or /model can put it on one first",
    "allow": "permission rules beyond Read (the tool goes in `tools` too); the gates run first. An owner room carries [defaults] allow unless it sets its own",
    "allow_remove": "tools an owner room does without, out of the allow it inherits from [defaults]",
    "also": "which of yerkd.toml's [memory] also roots reach the room's recall, read_memory and names (unset: all of them)",
    "browser_folder": "where the room's own browser add-on sees the room's work/browser folder when it sees that folder alone (a "
    "container's, such as /data): form_file puts a file there and names it by this path (unset: the room's browser reads its work folder)",
    "card": "count: a room with people shows its newest holding line and a step count, never a step's words "
    "(unset, steps or any other value: the owner rooms' card, the model's newest line and one row per step, done or not done, "
    "without the notes the model writes in a thinking block)",
    "channel": "the chat the room is, discord:<channel id>",
    "class": "the class the room's day-log lines carry: private, room or shared (default: private in an owner room, room in any other)",
    "compact_focus": "what the room's compactions are told to keep and to let go, the text after /compact (unset: Yerk AI's own, which lists "
    "only the messages since the last summary, so a summary does not grow each time; a text here replaces all of it; empty or false: none)",
    "compact_window": "tokens the session keeps before Claude Code compacts (unset: budgets.toml [session]; 0: the model's own)",
    "copy_first_at": "the share of compact_window from which a turn of Yerk AI's own (a note, a watch's finding, a worker's report) waits, "
    "five minutes at most, until a copy of the session is compacted and taken, so it runs on the small session; a person's message never "
    "waits for it (unset: budgets.toml [session]; 0, the default there: never)",
    "daily_notes": "the room's day-log folder (default memory/daily)",
    "effort": "passed as --effort: low, medium, high, xhigh or max (unset: the model's own default)",
    "freshen": "false: a compaction never puts the room on today's start by itself, however many changed lessons it is owed; `yerk room "
    "freshen ROOM` does when you say so (default true: one that is owed more than a message carries goes on, on the start built that day)",
    "gates_off": "the approval rules this owner room does without, by name (gates.py EXTERNAL); an owner room carries [defaults] "
    "gates_off unless it sets its own; an add-on's order is held whatever it names; a room with people refuses the key and keeps every rule",
    "handover_at": "the share of compact_window past which a turn that Yerk AI's own messages started is asked once, at its next tool step, to "
    "finish that step and end (one that starts past it, since no copy came, once it has grown by a tenth of the window); what it left goes on "
    "by itself as the room's next turn, or, where that turn itself went on so, after those that waited by then, on a small session where "
    "copy_first_at is set under it; a turn a person's message started is never asked, except the owner's own with handover_owner and anybody "
    "else's with handover_people (unset: budgets.toml [session]; 0, the default there: never)",
    "handover_owner": "true: a long turn the owner's own message began is asked to hand over too, at its first tool step past handover_at with a tenth "
    "of compact_window worked on since their last message in it (sooner near the size where a turn's end compacts the session with the room held); it "
    "ends with its reply to them, and what it left goes on by itself; it does nothing without handover_at, and a turn anybody else's message began is "
    "never asked by this key (unset: budgets.toml [session]; false, the default there: never)",
    "handover_people": "true: a long turn a person's own message began, or a test sender's, is asked to hand over too, as handover_owner has the owner's "
    "asked, whoever's message joins it; it ends with its reply to them, and what it left goes on by itself as a turn with that person's rights and no "
    "more: nothing that needs the owner's own turn, a need filed as theirs, no place line; it does nothing without handover_at (unset: budgets.toml "
    "[session]; false, the default there: never)",
    "id": "the room's id in the day logs and the ledgers (default: its channel, else its name)",
    "idle_compact_after": "minutes with no turn before a session at idle_compact_at or more is compacted (unset: budgets.toml [session])",
    "idle_compact_at": "the share of compact_window past which an idle session is compacted between turns (unset: budgets.toml [session]; 0: never)",
    "idle_compact_within": "the share of compact_window under Claude Code's own line (the window less 33,000) within which a session is "
    "compacted as soon as a turn ends with nothing waiting, not idle_compact_after later (unset: budgets.toml [session]; 0: never)",
    "layer": "the folder the room's files come from, in the private folder (default: the private folder itself)",
    "lessons_index": "true: the session start carries each shared lesson as its index line (its summary and its file) even on an "
    "uncapped install, and the room opens a lesson's file when it applies (default false: whole on an uncapped install, the index on "
    "a capped one)",
    "mcp": "the room's own MCP servers, one [rooms.NAME.mcp.SERVER] table each; an owner room carries each [defaults] server it does not set; "
    "tick = true in a stdio Playwright MCP server's table runs it behind the web plug-in's hand proxy, which clicks a robot check's box on a "
    "page the server answers from once itself and puts how that went first in the answer; hand = true in such a table does the same and "
    "adds browser_hand (browser-hand); behind that proxy the room has browser_mouse, the pointer at a point of the page (browser-mouse), "
    "and its tab comes to the front before a press (browser-front); settle = \"log\" beside either writes, for each wait of a number of "
    "seconds the room asks of that browser, when one that ended as the page came to rest would have ended (numbers alone, "
    "<state>/waits, which `yerk waits` adds up), and ends none; unset is off; "
    "reads_logins = true in a person's room's stdio server table says it reads the room's browser.env when it starts (a launcher that works "
    "that file out from the room's name), so a login made or saved there starts it again in the same sitting (logins-now)",
    "mention_recall": "the people and things a message names, with their best lines, in its recall part (default true)",
    "model": "the model the room runs on, an alias or id from the install's model list; also what a turn runs on while every account is "
    "out of the one the settings tool put it on",
    "needs": "false: the room files no needs: the need tool is off its allow, in its deny and refused at the call (default true)",
    "open_loops": "the open commitments file, kept whole in the recall pack a session's first message carries",
    "page": "true: a live page for the room, a browser tab at the address `yerk room page NAME` prints, where the owner's typing, drawing and "
    "test runs reach the room as the owner's messages and its replies and the page tool render (default false; the page tool's open and "
    "off switch it with no restart, kept in the room's override over this)",
    "people": "Discord user ids answered in the room besides the owner, as sender person (unset: the owner only); needs privacy family or shared",
    "persona": "the persona file, the session start's persona part",
    "pictures": "true or false: the room makes and edits pictures with the box's image tool, each paid on the owner's keys (the picture tool: off "
    "its allow and refused at the call when false); unset: true in an owner room, false in a room with people",
    "pinned_memory": "the pinned memory file, the session start's pinned_memory part",
    "precompact_midturn": "on: a turn that reaches precompact_within's band mid-turn starts that copy at the call that reached it, once a "
    "turn, its exchange given to the copy as one request already answered; log: one line saying it would have, nothing started; off, the "
    "default, also for any other value (said once at the start)",
    "precompact_within": "the share of compact_window under Claude Code's own line within which a turn's end compacts a copy of the "
    "session, the room left free, and the copy becomes its session once compacted, at a turn's end (unset: budgets.toml [session]; 0: never)",
    "privacy": "owner (the default): the owner's room, which reads the whole memory; any other value walls the room: its own lines and the shared files only",
    "read": "folders the room may read besides its own, from its work folder; a room with people takes none, trusted or not",
    "recall_days": "how many of the newest day logs the recall pack reads at a session's first message (default 2)",
    "role": "machine: the machine room, where the morning diff, the deploy card and the ops lines land",
    "rulebook": "the rulebook file, the session start's rulebook part",
    "sandbox": "[rooms.NAME.sandbox]: Claude Code's sandbox for the room's shell (default: Yerk AI's own when a shell tool is listed); a trusted "
    "room may add filesystem.denyRead, filesystem.denyWrite and the network allowlist, no other key",
    "sealed": "true: in Yerk's own tree, the room's own lines only, no other room's lines, notes, facts or rules",
    "shell": "trusted: a room with people that runs the owner rooms' tools, its shell inside the daemon's wall (`yerk explain trusted`), Write "
    "and Edit on its layer and work folder only. Its workers are its own (start, list, report, stop): one at a time, 45 minutes at most, each "
    "in a unit hiding the home but its folder, the room's work folder and layer and Yerk's code, its shell in the room's wall and network "
    "allowlist, its memory tools reading this room's lines alone",
    "thinking_panel": "owner-only rooms: a thinking line on the card, about 5 s a reply (default false: the notes the model writes in a "
    "thinking block between steps are the card's first line instead)",
    "timezone": "the room's IANA zone: its clock line (default UTC) and its jobs (else [memory] timezone)",
    "tools": "the built-in tools the room's Claude Code gets (--tools); a shell tool brings the sandbox; a room with people that lists "
    "Read gets Write and Edit too, which, added so, land in its own work folder alone",
    "topic_recall": "the room's own lines on the message's topic, and the search of a question about the past, in its recall part (default true)",
    "voice": "the room's voice file, the session start's room_voice part",
    "watch": "discord:<channel id> of a channel the room watches: [watch] assistants' messages there go in its day log, never answered",
    "watch_audit": "true: the room grades the watched assistant's answer to every watched message, a verdict line (🟢 looks good, 🟠 only "
    "when something is actually wrong and it changes what the person would say or do, 🔴 wrong) then the fix, never silent (default false: read along, answer only when asked)",
    "watch_assistant": "the assistant the owner talks to in the watched channel, by name: a message read from there comes in marked as sent to it, "
    "not to this room (default: the other assistant)",
    "worker_addons": "the room's own add-on tools every worker started from it gets, each named as a worker start's addons names one (a "
    "tool as allow has it, or a server's name for each of its tools allow names); one allow has not, or on a server whose table passes a "
    "credential, is skipped and the worker starts. An owner room carries [defaults] worker_addons unless it sets its own; [] gives none. "
    "A room with people and shell = \"trusted\": its own worker_addons alone (a start picks among them), each served outside the worker's unit",
    "watch_wait": "seconds the room waits for the watched assistant's answer after a watched message, counted again from that assistant's "
    "progress card's last edit while the card is up, at most three times this (default 150)",
    "yerk_tools": "the only tools of Yerk AI's own the room's session is given, each by its name in docs/tools.md, like yerk_tools = [\"send\", "
    "\"recall\"]: no other is described to its model, allowed or answered when called, and a worker started from the room gets of [workers] "
    "yerk_tools those named here; it never adds one the room has not without the key (the owner's rooms' own, need under needs = false, "
    "picture where pictures are off); a name that is no such tool stops the start (unset: every one the room has; [] gives none)",
}
ROOM_KEYS = frozenset(ROOM_WORDS)
# The private yerkd.toml's keys by section, in plain words, beside those described where they are read (words.SETTINGS for
# [presentation], memory.described for the embedding and recall keys of [memory], jobs.CONF for [jobs]); every key optional
# but [discord]'s first two. docs/settings.md is written from them; a test fails on a key here the package never names.
YERKD_WORDS = {
    "discord": {"token_file": "the bot's token, a file in the private folder only you can read (0600)",
                "owner": "the owner's Discord user id, answered in every room",
                "test_senders": "webhook ids accepted as senders in test mode (`yerk setup-room` makes one a room)",
                "guild": "the Discord server's id, where `yerk setup-room` finds or makes a room's channel and its test webhook (that command only)",
                "webhook_burst": "webhook events per 5 minutes before 10 minutes off, the loop guard (default 100)",
                "commands": "the slash commands (default true): /model, /effort, /fast, /new, /stop, /status, /login, /card, /saved, "
                            "/setup, and /btw, which answers a side question beside the running turn",
                "reveal_seconds": "seconds before a saved card's or login's detail shown to the owner alone (the answer to the owner's "
                                  "tap on the `saved` tool's button, /saved's answer) is deleted (default 300; 0 keeps it)"},
    "http": {"port": "the local port of /mcp, /hook and /control (default: a free one; yerkd --port wins)"},
    "page": {"open": "the command that opens a room's live page on the owner's screen, a list, the address added last (default: the "
                     "box's own: wslview or Windows' url.dll under WSL, open on a Mac, xdg-open with a display)",
             "screen": "the PC's monitor the page tool's open puts the page on under WSL, maximized, the screen woken with no click: "
                       "left, middle, right, primary or its number from the left (default: none, where the browser puts it; the "
                       "tool's `screen` wins)",
             "mac": "the ssh host of the owner's Mac, where the page tool's open with where mac runs `open` on the page's one-time "
                    "address, handed on ssh's stdin (default: [imessage] host, else `ssh` in a mac.json beside an owner room's "
                    "add-on's server, the hands plug-in's, a file of the owner's no one else writes)",
             "address": "yerkd as the owner's Mac reaches it, the box's tailnet or LAN host and its port (http://box.example.ts.net:8787; "
                        "no port: yerkd's), the address an open on the Mac carries and `yerk room page` prints (none: listen's, else "
                        "no page opens on the Mac)",
             "listen": "the box's tailnet or LAN address (100.64.0.1; `tailscale ip -4` prints the tailnet's) where yerkd also serves "
                       "the page's routes, and nothing else, on its port, so the owner's Mac and phone open the page (default: the "
                       "box's own tailnet address, as `tailscale ip -4` prints it at yerkd's start, else loopback alone; 127.0.0.1 "
                       "keeps it on loopback alone); a wildcard, a public address or a host name is refused"},
    "style": {"dialect": "the owner's own filler words (their slang), joined after the neutral ones to the pushback, lead, trailing and name-cut word lists; the package ships none"},
    "watch": {"assistants": "other assistants' Discord user ids: in a channel a room watches, their messages go in its day log under their "
              "own label once they stop changing, never answered and never an instruction; their files, there or in the room's own "
              "channel, are saved in its work/inbox as a person's are",
              "hand": "the box's command that hands an owner room's ask to the other assistant when the room watches no channel: "
              "a list, the ask's file added last, what it prints that assistant's answer (default: `hand` in an assistant.json "
              "beside an owner room's add-on's server, the hands plug-in's, a file of the owner's no one else writes)"},
    "render": {"chromium": "the browser the render tool draws a page (.html, .htm) with, its whole path (default: the first of "
                           "chrome-headless-shell, chromium, chromium-browser, google-chrome and chrome on the daemon's PATH, else the "
                           "newest headless shell and then the newest full Chromium Playwright keeps in its cache folder); a path that "
                           "is no program is said, never passed over"},
    "video": {"motion": "true: the watch tool also has Gemini read what moves in a video, its picture and sound together with its "
                        "transcript, in the owner's rooms alone: a small copy of the video goes to Google on secrets/gemini.key, a "
                        "spend row a read (default false; `yerk setup on motion` writes it and `off motion` takes it out)"},
    "memory": {"root": "the memory tree, in the private folder (default: its memory/)",
               "also": "more roots the owner's rooms recall, each in the private folder or absolute (a room's own `also` narrows them)",
               "exclude": "paths the index leaves out", "interval": "the least seconds between the index's passes (default 2)",
               "timezone": "the install's IANA zone: the day logs' days, `yerk location day`, a job's default zone (default: the system's)",
               "bench": "the recall bench's question file (default evals/recall-questions.json)",
               "curated": "the curated files, as the recall reads them (default MEMORY.md)",
               "mentions_exclude": "files kept out of mention recall whole",
               "embeddings_key": "the provider key file for meaning search (default secrets/openai.key; none there: keywords only)"},
    "location": {"file": "the phone's fixes, one JSON fix a line (ts_iso, lat, lon, speed_mps), only read",
                 "places": "the named places, {\"places\": [{\"label\", \"lat\", \"lon\", \"radius_m\"}]}, only read",
                 "stale_after": "the place part says not known when the newest fix is older than this (default 3h)"},
    "workers": {"root": "where workers' folders go (default <state>/workers)", "cap_minutes": "minutes before a worker is stopped (default 65)",
                "memory_max": "a worker's memory ceiling, bytes or a whole number with K, M, G or T after it, with no swap past it: "
                              "the kernel kills the process inside the worker using the most memory and the worker goes on; anything "
                              "else is not a size and the default is used (default 4G)",
                "tasks_max": "how many processes and threads a worker's unit may hold at a time, a whole number: past it a start in there is "
                             "refused, and the worker goes on (default 1500)",
                "model": "a worker's model (default: the room's)", "account": "the account workers run on (default: the first not resting)",
                "effort": "a worker's thinking level, one of low, medium, high, xhigh, max (default: the room's live level)",
                "tools": "a worker's built-in tools (default Bash, Read, Write, Edit, Glob, Grep, WebFetch, WebSearch, TodoWrite)",
                "permission_mode": "a worker's --permission-mode (default bypassPermissions)",
                "idle_seconds": "seconds a room goes without a human message before a worker's end is told there (default 60)",
                "per_account": "workers at once on one account (default 1)",
                "yerk_tools": "read-only Yerk AI tools a worker gets on its own server beside problem, which every worker has: recall and "
                              "read_memory only, and from a room whose block sets yerk_tools those of them it names (default none)",
                "home": "the owner's home as a worker's unit sees it: open (all of it but the hidden secrets, with the private folder and the "
                        "code that runs, Yerk's checkout and each plug-in's, read-only), hidden (empty but its own folder, its account's "
                        "token, Yerk's checkout and each plug-in's, the toolchains and the PR gate) or needs (hidden for a need's builder, "
                        "cold read and fix, open for the rest; default open)",
                "git": "whose git a hidden worker has: own (a .git of its own over that of each checkout it is shown, so nothing it does with git "
                       "reaches yours while it runs; as it ends its one branch is checked and fetched in, and one that is not what its job is to "
                       "hand back, or is no fast-forward, stays out, with a line that says why) or shared (it commits straight into yours, whose "
                       "objects, refs and logs it can write). A worker whose home is open, and one of a room with people, are as they are "
                       "(default own)",
                "hold": "the machine's hold file a worker's start waits on: while its first line is a time no older than [needs] "
                        "hold_minutes, a new worker waits in its account's line, its card saying it waits for room on the PC, and "
                        "starts by itself once the PC has room; a running worker is never touched, and a start given now (the "
                        "worker tool's now, yerk worker start --now) starts at once. Unset: [needs] hold's file; empty: no hold "
                        "(default unset)",
                "hold_most": "minutes a worker waits in line while the PC is held; past them it starts anyway once its account "
                             "has room, its card saying so; 0 lets it wait with no limit (default 60)",
                "compact_window": "tokens a worker's session keeps before Claude Code compacts it, kept within 100,000 to "
                                  "1,000,000 as a room's is; 0 leaves it to the model (default: the window of the room it starts for)",
                "scratch": "a folder on a disk of its own for the work workers throw away, this install's alone: each new worker "
                           "stands and writes in a folder of its own there, while its report, its tasks, its card and its record "
                           "stay under root; an absolute path outside the state folder, or yerkd does not start. While that disk is "
                           "not mounted or under 15 percent of it is free, a new worker works under root, and a problem says so. "
                           "Under 25 percent, whatever else fills it, `yerk retention`, which a worker's start then runs by day too, deletes "
                           "what ended workers left there before its days until 40 percent is free: caches and .trash first, then the big "
                           "folders of those that ended clean, their whole folders, and last those of workers that were cut. "
                           "Taken out again, the workers there are still followed, read and swept (default none)"},
    "rooms": {"memory_high": "a line below memory_max, a size as it is, past which the kernel slows that room's processes: for an "
                             "install that would rather have a heavy run end late than lose a process of it. What it costs: past it "
                             "the room all but stands still, its Claude Code too, so its tests fail on their own clocks, a call whose "
                             "gate takes over 8 s is refused, and nothing tells the room why (default none: no room is slowed)",
              "memory_max": "the memory the processes of one room share at most (its Claude Code, its add-ons, all its shell starts): "
                            "bytes or a whole number with K, M, G or T after it; anything else is not a size and the default is used. "
                            "Past it and swap_max the kernel kills a process of that room, the largest its shell commands started, "
                            "and its Claude Code or an add-on only where that is larger still by a tenth of the two together; never "
                            "another room's or yerkd's, and the room is told so once, beside its next tool call's result, else at its "
                            "next message (default 4G)",
              "swap_max": "the swap they share beside memory_max, a size too, 0 for none (default 1G). All four hold where yerkd's unit "
                          "gives it a memory group of its own, as units/yerkd.service does; `yerk doctor` says where it does not",
              "tasks_max": "how many processes and threads one room may have at a time, a whole number: past it a start is refused, which a "
                           "program says as \"Resource temporarily unavailable\", and the room is told so once, as of memory_max (default "
                           "1500). A command that keeps starting copies of itself is ended whole, in a room, a worker or a job"},
    "sites": {"room": "the room that owns the outside site families (yerk_ai/sites.py, `yerk sites`): their largest asks and each "
                      "pause reach it as the lines `yerk sites pending` prints, and it or the owner alone lifts a pause or seeds a "
                      "standing grant. No [sites] table: the keeper is off and every caller runs on its own rules alone (default none)",
              "FAMILY": "a [sites.FAMILY] table, FAMILY a name of sites.FAMILIES, with per_night, pace_s and large (default none: "
                        "the family is watched, its asks counted and answered go, a 429 or a challenge told pausing it)",
              "per_night": "in [sites.FAMILY]: the batches' requests a night (04:00 to 04:00, local) across every caller; a family "
                           "with it is kept: an ask past what is left is answered no, and the web add-on never reads its hosts "
                           "from this machine's own rungs (default none)",
              "pace_s": "in [sites.FAMILY]: the seconds between two batch requests, said in each go (default none)",
              "large": "in [sites.FAMILY]: an ask over it, with no standing grant in its window, waits for the owning room's "
                       "grant or refusal (default 3000)"},
    "erase": {"rooms": "the rooms `yerk room erase` may erase, a list of names or patterns (guest-*), each matched whole; it never "
                       "widens which rooms can be: a sealed room with people, never an owner's (default: none, so no room is ever erased)"},
    "deletes": {"keep": "whole paths no delete takes from any room, asked for or approved, by the delete tool or a plain rm: each path itself "
                        "and any folder holding it, and all that lies in it where /** follows it, like [\"~/Documents/**\", \"~/projects\"]; the "
                        "home's .ssh and .gnupg are kept with no entry"},
    "gates": {"approvers": "the senders whose word releases a held action (default owner)", "word": "the word that does (default approve)",
              "approve_minutes": "how long a held action waits for the word, and how long the word waits for the action; an action "
                                 "under a late_word rule is released however late by a word said as the next thing its room hears "
                                 "after it was shown (default 30)",
              "trash": "the trash command a worker's delete is rewritten into (default: one found on the machine); a room's goes to its work folder's .trash",
              "off": "read no more: every rule it names holds. The approval rules the owner's rooms do without are rooms.toml's "
                     "[defaults] gates_off; put its names there and delete it",
              "go_ahead": "the rules whose one held action an owner room's plain go-ahead (\"send it\", \"yes send\", \"go\", \"send it to him\") "
                          "releases as the word does, from a new message sent next after it was shown (default [\"text-out\", \"email-out\"]; "
                          "[] turns it off)",
              "said_first": "the rules whose action needs no card where an owner room's plain go-ahead came first: one text or one email, its exact "
                            "words and who gets them shown in the room's last reply and the go-ahead said next (default [\"text-out\", "
                            "\"email-out\"], the two it can be, any other keeps its card; [] turns it off: every one is then shown on a card first)",
              "go_fillers": "words of your own that say nothing in a go-ahead, left out before it is read, like [\"pal\"] for \"ok pal send it\" "
                            "(default [])",
              "late_word": "the rules whose held action the word releases past approve_minutes, however late, when it is the next "
                           "thing the room hears after the action was shown, as a go-ahead does where go_ahead names the rule too "
                           "and nothing else was posted there since "
                           "(default [\"text-out\", \"email-out\"]; [] turns it off: every held action then waits approve_minutes and no longer)",
              "external": "[gates.external.NAME] tables, outward-action rules of your own: tool, command, action and what",
              "retired_marks": "marks a reply may not hold in a room without people (an owner room, the machine room), like "
                               "[\"☐\", \"🟦\"]: a final message holding one anywhere in a line outside a fenced block is "
                               "turned back once at Stop, asked for a plain numbered list instead, and the session start's "
                               "room pack quotes the room's earlier lines without them, a colour key line left out whole "
                               "(default none: nothing is turned back or changed; a room with people keeps its own board rule)"},
    "import": {"me": "the name your own texts and mail are filed under",
               "classes": "a chat id's class or room, \"shared\" or \"room:<a room's id>\" (default private)",
               "skip": "chat ids a server import leaves out"},
    "gmail": {"user": "the Gmail address `yerk import gmail` reads and the `email` tool sends from (none: no room emails)",
              "password_file": "a file holding its app password, never printed",
              "name": "the name an email goes out under beside the address, as your own Gmail sends mail (default none: the bare "
                      "address, which `yerk doctor` names each day)",
              "smtp_host": "the mail server the `email` tool sends through (default smtp.gmail.com)", "smtp_port": "that server's port (default 465)",
              "host": "the mail server `yerk import gmail` and `yerk mail-watch` read from (default imap.gmail.com)"},
    "codes": {"user": "a Gmail address kept for the codes sites mail a room's person alone, never your own: each room's own address "
                      "is it with a tag after a plus, its person's filter forwards only the sites' mail there, and the `codes` tool "
                      "reads it (none: no room reads codes)",
              "password_file": "a file holding its app password, never printed",
              "host": "the mail server the `codes` tool reads from (default imap.gmail.com)"},
    "science": {"build": "false keeps yerkd from building the rooms' data-science Python (numpy, pandas, SciPy, scikit-learn, "
                         "matplotlib) after its start (default true)"},
    "imessage": {"host": "the ssh host of the owner's Mac, the `text` tool's way to it (none, with socket: `ssh` and "
                         "`imessage_socket` in a mac.json beside an owner room's add-on's server, the hands plug-in's, else no room texts)",
                 "socket": "the Mac's bridge socket there, serving imsg's JSON-RPC", "socat": "socat on the Mac (default /opt/homebrew/bin/socat)",
                 "command": "a whole command whose stdin and stdout are the bridge, in place of host and socket",
                 "service": "imessage, sms or auto (default auto: iMessage where the person has it, else SMS)",
                 "send_transport": "imsg's own way to drive Messages, auto, bridge or applescript (default: imsg's)",
                 "send_timeout": "seconds a text waits on Messages before it may have gone out (default 60)",
                 "poll_seconds": "seconds between the light checks that copy the owner's newest texts to the box whenever the "
                                 "Mac answers, so the `texts` tool can read them while the Mac sleeps (default 120; 0 turns the "
                                 "copy off and the tool answers only when the Mac is awake)"},
    "texting": {"mode": "off, dry or live (default off, as with no table: nothing connects); dry reads the reply list's 1:1 "
                        "threads on the Mac's bridge, reached as [imessage] reaches it, and does all live does but send: each text "
                        "that would go waits its time, is checked against the thread again and is written as a job file; live "
                        "hands it to the Mac's runner over ssh to that Mac, once",
                "report": "the owner room (no people) that is told what texting must tell the owner, the missed texts and a card "
                          "for each text that waits for the owner's word, which is read there; never while dry",
                "dry_report": "dry only: an owner room (no people) that is told it in report's place, the cards marked DRY, "
                              "where send only says it would (default none: nothing is posted while dry)",
                "people": "the reply list, a file under the private folder only the owner can read (default texting/people.toml)",
                "discord": "the [texting.discord] table, one of the owner's Discord conversations read on their word into a DRY card in "
                           "report, nothing sent: `mode` off or dry (default off: nothing of Discord runs; live is refused), `dm` the "
                           "path of the hands plug-in's dm.mjs (none: nothing runs), `list` the Discord list, a file under the private "
                           "folder only the owner can read (default texting/discord.toml), apart from the reply list, never written by it",
                "burst_quiet": "seconds of quiet that close a burst of one person's texts into one decision (default 20)",
                "burst_cap": "seconds after a burst's first text that it is closed anyway (default 120)",
                "catch_up_hours": "a text older than this when its burst closes is missed: listed once, not answered (default 6)",
                "model": "the model that decides what to answer as the owner (default: the report room's model)",
                "effort": "its thinking effort (default high)",
                "parallel": "decisions that run at once, one person each (default 2)",
                "decide_seconds": "seconds one decision may take; past it the text is held with no clean answer (default 240)",
                "check_model": "the model of the check, which reads only the thread, the person's sheet, their texts and the "
                               "draft before a reply or tapback may go (default: the writer's model)",
                "check_seconds": "seconds one check may take; past it the draft is held with no clean answer (default 120)",
                "fallback": "a second model the writer and the check run on when every account refuses theirs, the row then "
                            "naming it beside the account (default none: the text is held)",
                "outbox": "live only: the Mac runner's outbox, a whole path on the Mac each text's job is written into "
                          "(default none: live sends nothing)",
                "first_shot": "[low, high] seconds a text waits when the owner's own text is their side's newest and younger "
                              "than first_shot_window (default [150, 240])",
                "first_shot_window": "seconds the owner's own text counts as just sent (default 300)",
                "send_delay": "[low, high] seconds after the owner's send on a card before its text goes, any hour (default [0, 30])",
                "quiet": "[start, end] quiet hours, local HH:MM: a text due inside them to a person whose sheet holds at night "
                         "waits for their end and a morning draw (default [\"23:30\", \"07:30\"])",
                "morning": "[low, high] minutes after quiet hours end that such a text goes (default [10, 90])",
                "claim_seconds": "seconds after a job is handed in which a text of the owner's side on the thread is taken "
                                 "as that job sent; none by then, unseen and never sent again (default 180)",
                "stale_minutes": "minutes past its time a text that could not be handed is dropped and listed once, never "
                                 "sent late (default 30)",
                "never_say": "names an assistant goes by on this install: a draft that holds one, as whole words in any case, is "
                             "held before any model reads it (default none)",
                "hold_hours": "hours a held text's card waits for the owner's word; past it the card says expired, not sent, "
                              "and nothing can send it (default 6)"},
    "needs": {"account": "the account `yerk needs build` runs on (default [curate] account, else the workers' pick); the pipeline's "
                         "need workers run on it alone too (at at_once 1 on [curate] account while this is unset) and wait while "
                         "it rests (default unset: the accounts key)",
              "at_once": "how many needs may be on the road at once, each built, checked, fixed and read cold as soon as it can be, "
                         "then merged and deployed one at a time in order, each caught up with main at its turn by a fold worker "
                         "(default 1: one need at a time, the rest queued)",
              "accounts": "the accounts a need's worker may run on, a list: each one not resting and under week_stop, the "
                          "lowest week first, above at_once 1 the fewest need workers before that; none fits: the start waits "
                          "(default every account in accounts.toml)",
              "week_stop": "the percent of its week past which an account takes no need worker (default 90)",
              "second_under": "with at_once above 1, the percent of its week under which an account takes a second need worker; "
                              "never a third (default 50)",
              "first": "rooms whose needs go first, a list: they start, land and are tested before any other's (default none)",
              "test_slots": "how many need workers' test commands run at once, 2 or more, slot 0 kept for the need landing now; "
                            "one past them waits, up to hold_wait_minutes, then exits 75 with nothing run (default none: no slots)",
              "cap_minutes": "a builder's minutes before it is stopped (default 60)",
              "auto": "the pipeline: a filed need is built, checked, read cold, merged, deployed and live with no person, one at a "
                      "time, and one filed before it and never built is queued on its next tick; one a test sender's message filed is "
                      "held for `yerk needs build` (default true when the private "
                      "folder holds a GitHub login, secrets/github.token, else false; false: `yerk needs build` by hand, as before)",
              "fix_cap": "fix workers a need's PR gets for red checks or a cold read's fix first before it is held (default 2)",
              "checks_minutes": "minutes a PR's head waits, from the first status of its checks, for all of them before the need is "
                                "stuck, time the machine was held not counted (default 40)",
              "reach_minutes": "minutes a PR's head waits for the first status of its checks (the CI has not reached it yet) before "
                               "the need is stuck, and at most how long a need stuck on its checks keeps the queue shut after, "
                               "time the machine was held not counted (default 240)",
              "rehearse_minutes": "minutes a rehearsal may run: a change on the sensitive list, once its cold read says merge, has the one "
                                  "command that read names run for real over this install by the change's own code, every write thrown "
                                  "away (`yerk rehearse`), before a person reads it; ended there, or with any exit but 0, main's own "
                                  "code runs the command too, as long at most, and it is a fix only when that ends otherwise (default "
                                  "15; 0: none is rehearsed)",
              "hold": "a file the machine's own program keeps fresh while the machine is in use: its first line the whole seconds "
                      "since the epoch it was last written (UTF-8, or UTF-16 with its BOM), a second line why. While it holds, the "
                      "pipeline starts no builder, fix, cold read, rehearsal or deploy of its own, and a need worker's tests wait; keep it in a "
                      "folder of its own, holding nothing but the hold file and its writer's temporary files (its name and a dot), "
                      "which a need's own workers' units see read-only: while it holds anything else or cannot be listed, the "
                      "pipeline still reads the file, but a need worker started then is not shown it and does not wait, said once. A path "
                      "that is not absolute, holds a space, a quote, a backslash, a colon or a comma, is under /tmp or /var/tmp (the "
                      "daemon's own), is there and not a regular file, or whose folder is /, the home, the state or private folder "
                      "or a hidden one, holds or lies inside one, is not used, said once (default none: never held)",
              "hold_minutes": "how old the hold file's own time may be and still hold; older, missing or unreadable holds nothing (default 10)",
              "hold_wait_minutes": "minutes a need worker's test command waits for the hold to end before it gives up with exit 75 (default 15)",
              "contexts": "how many CI checks a head gets before they count as all in (default 7)",
              "repo": "the GitHub OWNER/NAME of the pipeline's PRs (default: from the daemon tree's origin)",
              "pr_check": "the install's PR checker every need worker runs before its last commit (default: the suite, ruff, mypy)",
              "ci_log": "the folder the box's CI keeps its record of each commit it tests in, <full sha>.txt: github_state reads a red "
                        "head's failing tests and the lines that say what failed there (default none: GitHub's words for each check)",
              "sync_log": "the file the box's GitHub sync logs each run to, a JSON line a repository: github_state reads why a branch "
                          "the checkout holds commits of has not reached GitHub there (default none: its counts alone)",
              "sensitive": "what a need's change may not touch and still merge on the cold read alone: a path, a folder/ or plugin:NAME; "
                           "one touched holds the need for a deeper check, a person merges (default pipeline.SENSITIVE, replaced "
                           "whole; [] none, the pipeline's road as before)"},
    "curate": {"account": "the one account the night's curation runs on", "logs": "more files in the private folder read as the owner's own stream",
               "model": "the model its worker calls run on, the conversion's too (default opus)",
               "cap_minutes": "the minutes one worker call may run (default 45)",
               "wait_minutes": "the minutes a run waits, in all, for an account a worker is running on, a look a minute, before it gives up "
                               "(default 60; 0: it gives up at once); the next night makes up the day of a run that gave up",
               "owner_words": "the pronouns the owner's rules use for them, a list: with the owner, owner_names and \"in reply to\", the "
                              "words that give a quote of a rule as theirs to the conversion's picker (default [\"he\", \"him\", \"his\"]; rules that say she or they set theirs)",
               "owner_names": "the names the owner goes by in their rules, a list, read beside owner_words (default none)"},
    "docs": {"fetch": "the doctor's daily fetch of the Claude docs (default true)", "refresh_days": "days between fetches (default 1)",
             "pages": "the pages kept, slug = URL (default config.DOCS_PAGES)",
             "topics": "the install's own topics the rule-shape check reads, name = \"regex\", beside shape.TOPICS",
             "acronyms": "words in capitals the rule-shape check and a rule's filing read as names, not shouting"},
    "deploy": {"unit": "the systemd unit `yerk deploy` restarts (default: the one the running yerkd is in)",
               "tree": "the daemon's checkout (default: the unit's working folder)",
               "tests": "the fast tests run before a restart (default test_scrub, test_budget, test_card and test_style)",
               "wall": "the fast tests, each add-on's (at `yerk add` too) and the recall controls run behind a hidden worker's wall, the "
                       "tree, the layer and the state read-only, the network open, the network slice's to close (not built; default "
                       "true); a check whose folder or test path the wall would hide never starts, and one ended at its time limit "
                       "says so; false runs them as plain children of the deploy (or of `yerk add`), with its rights and environment, "
                       "and the card says so",
               "replay": "a deploy that changes Yerk AI's own code asks the version that runs and the new one what each would answer on "
                         "the last week's real tool calls, and its card says how many are answered differently, or that 15 minutes ran out "
                         "and how far it came; it never stops a deploy (default true; `yerk replay` runs it by hand and lists them)",
               "cap_minutes": "the longest a deploy, or setup's restart, waits for a full memory index rebuild to end, the one thing it waits "
                              "for with neither wait_rooms nor not_between set (default 60)",
               "proof_seconds": "how long the proof may take (default 60)",
               "wait_rooms": "the rooms whose running turn a restart waits for, a deploy's or a setting's (`yerk setup`, a room's `config` "
                             "restart), a list of names or patterns (guest-*), each matched whole; a rollback waits for none (default: none, "
                             "so a restart comes whatever any room is in the middle of)",
               "wait_most": "the longest, in seconds, such a restart waits for the turns of wait_rooms, on a count of its own beside "
                            "cap_minutes; past it the restart goes, and a deploy's card names each room whose turn it cut (default 7200)",
               "not_between": "spans of the clock in which no such restart starts, a list like [\"08:00-10:00\"] in [memory] timezone, "
                              "one over midnight as \"22:00-06:00\": it waits to the span's end, then for wait_rooms; a rollback waits for "
                              "none (default: none)"},
    "retention": {"logs": "days the daemon's logs keep", "assembled": "days the rooms' assembled.jsonl keep",
                  "transcripts": "days Claude Code's transcripts keep", "ledger": "days of the ledger's timing rows",
                  "jobs": "days a job run's folder keeps after the run ended; a run still undelivered, or a watch's finding held, keeps "
                          "it, and a script's run that ended well and said nothing leaves none, its row alone",
                  "workers": "days a finished worker's folder keeps",
                  "pytest": "days a finished worker's pytest temp folders (pytest-of-*) keep, then deleted where they stand, never through "
                            "the trash; the rest of its folder keeps `workers` days",
                  "built": "days what a finished worker's run built keeps in its folder: each virtual environment (a folder holding "
                           "pyvenv.cfg) and each folder named __pycache__, .mypy_cache, .ruff_cache, .pytest_cache or node_modules, "
                           "then deleted where it stands, never through the trash; the rest of its folder keeps `workers` days",
                  "scratch_workers": "days a finished worker of the machine room (the room with `role = \"machine\"` in rooms.toml) that ended "
                                     "clean keeps each folder of 1 MiB of disk or more at the top of its own, then deleted where it stands, "
                                     "never through the trash; never one with a file named KEEP at its top or a .git anywhere in it, and a "
                                     "worker of another room, or one that was cut, keeps all such folders `workers` days",
                  "scratch": "days a room's scratch, its work folder but inbox/ and any top folder holding a file named KEEP, keeps",
                  "scratch_mb": "megabytes a room's scratch keeps, its oldest files out first", "trash": "days the trash keeps what left",
                  "scratch_trash": "days the trash keeps a room's scratch"},
    "doctor": {"growth_mb": "the disk growth a day past which the doctor says so (default 500)"},
    "limits": {"uncapped": "true: every character budget in budgets.toml reads as unlimited for what is sent, its number kept as a "
               "measurement `yerk map` reports (docs/budgets.md, Uncapped); compact_window and idle_compact_at are not touched by it (default false)"},
    "backup": {"path": "the folder `yerk backup` writes to, in the private folder or absolute (default yerk-backups beside the private folder)",
               "keep": "how many archives stay, the newest (default 7)", "units": "the systemd units folder backed up and restored (default ~/.config/systemd/user)"},
    "models": {"ALIAS": "one line a model, alias = full id (default: the package's models.toml)"},
}


# [defaults] in rooms.toml: the one tool set every owner room carries (one best way for every
# room, with no hand edit per room), allow, the mcp servers, the add-ons a worker gets (worker_addons) and the approval rules the
# owner's rooms do without (gates_off; a room with people refuses it); each room keeps its own sandbox. An inherited key sits in a
# room's table before the first of the room's own keys named here for it, where rooms.toml.example writes it, else last.
DEFAULT_KEYS = ("allow", "mcp", "worker_addons", "gates_off")
BEFORE = {"allow": ("also", "sealed", "thinking_panel", "mcp", "sandbox"), "mcp": ("sandbox",), "worker_addons": ("mcp", "sandbox"),
          "gates_off": ("sealed", "mcp", "sandbox")}
ADDON_NAME = re.compile(r"^(?:mcp__)?[A-Za-z0-9_-]+$")     # a worker add-on's shape: a server's name, or one of its tools


def room_defaults(doc: dict[str, Any]) -> dict[str, Any]:
    """rooms.toml's [defaults], {} for none: allow, worker_addons, gates_off and mcp.<name> tables only; any other key, or one
    of another shape, stops the start with one line naming it."""
    base = doc.get("defaults", {})
    if not isinstance(base, dict):
        raise SystemExit("rooms.toml: defaults must be a table, [defaults], holding allow and mcp tables")
    for k in (k for k in base if k not in DEFAULT_KEYS):
        raise SystemExit(f"rooms.toml: [defaults] {k}: a default carries allow, worker_addons, gates_off and mcp tables only; set {k} in each room")
    if not isinstance(base.get("allow", []), list) or not all(isinstance(x, str) for x in base.get("allow", [])):
        raise SystemExit(f'rooms.toml: [defaults] allow must be a list of tool names, like allow = ["mcp__web__web_fetch"], not {base["allow"]!r}')
    if not isinstance(m := base.get("mcp", {}), dict) or not all(isinstance(v, dict) for v in m.values()):
        raise SystemExit("rooms.toml: [defaults] mcp must be a table of servers, like [defaults.mcp.web], each one a table")
    worker_addons("[defaults]", base)
    gates_off("[defaults]", base)
    settles("[defaults]", base)
    return base


def settles(where: str, conf: dict[str, Any]) -> None:
    """Each mcp server table of a room's (or [defaults]', `where` naming it) that has a `settle`: "log", the waits' shadow behind the hand
    proxy (mcp_server.handed), or the start stops with one line, so a word that is none is never read as off."""
    for s, t in (m.items() if isinstance(m := conf.get("mcp"), dict) else ()):
        if isinstance(t, dict) and "settle" in t and t["settle"] != "log":
            raise SystemExit(f'rooms.toml: {where} mcp.{s} settle must be "log", like settle = "log" (with no such line it is off), not {t["settle"]!r}')


def gates_off(where: str, conf: dict[str, Any]) -> list[str]:
    """An owner room's gates_off (or [defaults]', `where` naming it), [] unset: the built-in approval rules it does without, by
    name; one that is not a list of strings stops the start with one line. A name that is no rule is not checked here (this
    module reads nothing of the package's): it drops nothing, so a typo keeps a hold, and the doctor names it."""
    names = conf.get("gates_off", [])
    if not isinstance(names, list) or not all(isinstance(x, str) for x in names):
        raise SystemExit(f'rooms.toml: {where} gates_off must be a list of rule names, like gates_off = ["public-post"], not {names!r}')
    return names


def worker_addons(where: str, conf: dict[str, Any]) -> list[str]:
    """A room's worker_addons (or [defaults]', `where` naming it), [] unset; one that is not a list of add-on names (a server's
    name or one of its tools, ADDON_NAME) stops the start with one line, as a [defaults] allow of another shape does."""
    want = conf.get("worker_addons", [])
    if not isinstance(want, list) or not all(isinstance(x, str) and ADDON_NAME.match(x) for x in want):
        raise SystemExit(f'rooms.toml: {where} worker_addons must be a list of add-on tools or servers, like worker_addons = '
                         f'["mcp__web__web_fetch"] or ["web"], not {want!r}')
    return want


def filled(server: dict[str, Any], name: str) -> dict[str, Any]:
    """A default mcp server as one room runs it: {room} in its args and env values is the room's name."""
    out, put = copy.deepcopy(server), (lambda v: v.replace("{room}", name) if isinstance(v, str) else v)
    if isinstance(out.get("args"), list):
        out["args"] = [put(x) for x in out["args"]]
    if isinstance(out.get("env"), dict):
        out["env"] = {k: put(v) for k, v in out["env"].items()}
    return out


def inherit(name: str, conf: dict[str, Any], base: dict[str, Any]) -> None:
    """An owner room under [defaults] (`base`), in place: the default allow less the room's allow_remove, unless the room
    has its own allow, the default worker_addons and gates_off unless the room has its own ([] for none: a room's own
    gates_off replaces the default whole, never merged with it), and each default mcp server,
    filled, unless the room has its own mcp.<name> table of that name; a key of the room's own replaces the default whole,
    its other servers kept after the defaults'."""
    drop = conf.get("allow_remove", [])
    if not isinstance(drop, list):
        raise SystemExit(f'rooms.toml: {name}: allow_remove must be a list of tool names, like allow_remove = ["mcp__web__web_fetch"], not {drop!r}')
    add: dict[str, Any] = {} if "allow" in conf or "allow" not in base else {"allow": [t for t in base["allow"] if t not in drop]}
    if "worker_addons" in base and "worker_addons" not in conf:
        add["worker_addons"] = list(base["worker_addons"])
    if "gates_off" in base and "gates_off" not in conf:
        add["gates_off"] = list(base["gates_off"])
    if base.get("mcp") and isinstance(own := conf.get("mcp", {}), dict):        # an mcp of another shape: the daemon names it
        add["mcp"] = {s: own[s] if s in own else filled(v, name) for s, v in base["mcp"].items()}
        add["mcp"] |= {s: v for s, v in own.items() if s not in base["mcp"]}
    items = list(conf.items())
    for k, v in add.items():
        at = next((i for i, (x, _) in enumerate(items) if x in BEFORE[k]), len(items))
        items = [(x, v if x == k else y) for x, y in items] if k in conf else [*items[:at], (k, v), *items[at:]]
    conf.clear()
    conf.update(items)


class RoomTable(dict[Any, Any]):
    """A table of the rooms that gains one while yerkd runs (Yerkd.serve_new): a loop over it reads what it held as the loop began,
    so one that waits half way (the reaper's) or runs in another thread (a wall being built, a gate's look, a recall) is never
    ended by the room added meanwhile."""

    def __iter__(self) -> Any:
        return iter(self.keys())

    def keys(self) -> Any:
        return list(super().keys())

    def values(self) -> Any:
        return list(super().values())

    def items(self) -> Any:
        return list(super().items())


def rooms(private: Path, text: str | None = None, own: bool = False) -> dict[str, dict[str, Any]]:
    """rooms.toml's rooms, or those of `text` not yet written, each owner room with [defaults] under it (`own`: each as
    written, nothing inherited); a `watch` that a room owns or watches is refused, naming both."""
    doc = tomllib.loads(text) if text is not None else load_toml(private / "rooms.toml")
    rs, base = dict(doc.get("rooms", {})), room_defaults(doc)
    for n, c in rs.items():
        if base and not own and str(c.get("privacy", "owner")) == "owner":
            inherit(n, c, base)
    taken = {str(c.get("channel")): f"which is {n}'s own channel" for n, c in rs.items()}
    for n, w in ((n, str(c["watch"])) for n, c in rs.items() if c.get("watch")):
        if w in taken:
            raise SystemExit(f"rooms.toml: {n} watches {w}, {taken[w]}")
        taken[w] = f"which {n} watches too"
    for n, c in rs.items():
        if people(n, c) and (s := elsewhere(n, c)):    # a `people` not a list of ids stops the start here, so does an add-on of another room
            raise SystemExit(f'rooms.toml: {n}: mcp.{s} names another room in its --room or YERK_ROOM, and a room with people keeps '
                             'its add-ons\' files in its own folder; write "{room}" there, or the room\'s own name')
        if not isinstance(c.get("watch_audit", False), bool):   # so does a `watch_audit` that is not true or false
            raise SystemExit(f"rooms.toml: {n}: watch_audit must be true or false, like watch_audit = true, not {c['watch_audit']!r}")
        worker_addons(f"{n}:", c)                       # and a `worker_addons` that is not a list of add-on names
        settles(f"{n}:", c)                             # and a browser's `settle` that is no "log"
        if "gates_off" in c and str(c.get("privacy", "owner")) != "owner":   # and a `gates_off` on a room with people, whatever it holds
            raise SystemExit(f"rooms.toml: {n}: gates_off is for the owner's rooms; a room with people keeps every gate: delete the line")
        gates_off(f"{n}:", c)                           # and an owner room's that is not a list of rule names
    return rs


def elsewhere(name: str, conf: dict[str, Any]) -> str:
    """The first of a room's add-on servers (its `mcp` tables, each filled as a default's is: {room} is its name) that names
    a room not its own, by an arg after --room or a YERK_ROOM env value; "" for none. The start refuses it on a room with
    people (rooms), whose add-ons keep their files, a browser's profile among them, in the folder of the room they name."""
    tables: dict[str, Any] = m if isinstance(m := conf.get("mcp"), dict) else {}
    for s, t in ((str(k), filled(v, name)) for k, v in tables.items() if isinstance(v, dict)):
        args = [str(a) for a in t["args"]] if isinstance(t.get("args"), list) else []
        env = t["env"] if isinstance(t.get("env"), dict) else {}
        named = [args[i + 1] for i, a in enumerate(args[:-1]) if a == "--room"] + ([str(env["YERK_ROOM"])] if "YERK_ROOM" in env else [])
        if any(x and x != name for x in named):
            return s
    return ""


SHELLS = frozenset({"Bash", "Monitor", "PowerShell", "default"})   # the tools that run a shell ("default" brings Bash)
EDITS = ("Edit", "Write", "MultiEdit", "NotebookEdit")             # the file tools' permission rules (Claude Code consults Edit's)
# What a trusted room's own [rooms.NAME.sandbox] table may add; the rest of its sandbox is the daemon's (Yerkd.wall)
OWN_SANDBOX = {"filesystem": ("denyRead", "denyWrite"), "network": ("strictAllowlist", "allowedDomains", "deniedDomains")}


def trusted(conf: dict[str, Any]) -> bool:
    """`shell = "trusted"`: the room runs the owner rooms' tools, its shell inside the wall the daemon builds (Yerkd.wall)."""
    return conf.get("shell") == "trusted"


def room_tools(name: str, conf: dict[str, Any]) -> list[str]:
    """The built-in tools a room's Claude Code gets (--tools): rooms.toml's, and Write and Edit after them for a room with people that reads
    files (Read) where its list leaves them out, so it keeps files of its own: they land in its work folder alone, the one folder the daemon's
    Edit rule covers when its own list writes nothing (writes_own). An owner room and a room with no Read get their list as written."""
    tools = [str(t) for t in conf.get("tools") or []]
    if "Read" not in tools or not people(name, conf):
        return tools
    return tools + [t for t in ("Write", "Edit") if t not in tools]


def writes_own(conf: dict[str, Any]) -> bool:
    """Whether a room's own tools (rooms.toml's) write a file: a file tool that writes or a shell. A trusted room's Edit
    rule on its layer comes with them alone, so Write and Edit that room_tools adds reach its work folder and no further."""
    return bool(set(conf.get("tools") or []) & {*EDITS, *SHELLS})


def unwalled(conf: dict[str, Any]) -> str:
    """What in a trusted room's rooms.toml would undo the daemon's wall, "" for nothing: a sandbox key past the denies and
    the network allowlist (turning it off, a command run outside it, a folder re-opened or made writable), or an `allow`
    rule for the file tools, which the daemon gives the room's own folders only."""
    box = conf.get("sandbox", {})
    if not isinstance(box, dict):
        return "its sandbox must be a table"
    for k, v in box.items():
        if k in OWN_SANDBOX and isinstance(v, dict):
            bad = [f"{k}.{x}" for x in v if x not in OWN_SANDBOX[k]]
        else:
            bad = [] if k == "autoAllowBashIfSandboxed" or (k == "enabled" and v is True) else [k]
        if bad:
            return f"its sandbox sets {bad[0]}, and only denyRead, denyWrite and the network allowlist are the room's to add"
    rules = [str(r) for r in conf.get("allow") or [] if str(r).split("(")[0] in EDITS]
    return f"allow names {rules[0]}, and the daemon gives the file tools the room's own folders only" if rules else ""


def people(name: str, conf: dict[str, Any]) -> frozenset[int]:
    """The Discord user ids a room answers besides the owner (`people` in rooms.toml); unset or empty, the owner only. What is no list of ids, or a
    list on a room whose privacy is owner or that has a `read` folder or Bash without shell = "trusted" (each reads past the classes), stops the
    start with one line; so does a `shell` other than "trusted", and a trusted room whose rooms.toml would undo the daemon's wall (unwalled)."""
    raw = conf.get("people") or []
    ids = [discord_id(x) for x in raw] if isinstance(raw, list) else []
    if not isinstance(raw, list) or None in ids:
        raise SystemExit(f"rooms.toml: {name}: people must be a list of Discord user ids, like people = [<user id>, <user id>], not {raw!r}")
    if conf.get("shell", "trusted") != "trusted":
        raise SystemExit(f'rooms.toml: {name}: shell must be "trusted" or unset, not {conf["shell"]!r}')
    if ids and str(conf.get("privacy", "owner")) == "owner":
        raise SystemExit(f'rooms.toml: {name}: people needs privacy = "family" or "shared"; a room whose privacy is owner reads the owner\'s whole memory')
    if ids and (SHELLS & set(conf.get("tools") or []) and not trusted(conf) or conf.get("read")):
        raise SystemExit(f'rooms.toml: {name}: people needs tools without "Bash" and no `read`: a shell or a read folder reads past the memory classes; '
                         'shell = "trusted" runs the shell inside the daemon\'s wall')
    if trusted(conf) and (why := unwalled(conf)):
        raise SystemExit(f'rooms.toml: {name}: shell = "trusted" needs the daemon\'s wall whole: {why}')
    return frozenset(i for i in ids if i)


def audience(name: str, conf: dict[str, Any]) -> str:
    """Who a room answers, as one value its session is bound with (engine.SessionTable.bind): the first 16 hex of the SHA-256 of its privacy
    (owner when unset) and the sorted ids `people` gives. A session made for one audience is never resumed, copied or carried into the room
    once it answers another (engine.RoomProcess.start, room.Room); a `people` the start would refuse gives a value of its own."""
    try:
        ids = ",".join(map(str, sorted(people(name, conf))))
    except SystemExit:
        ids = f"refused {conf.get('people')!r}"
    return hashlib.sha256(f"privacy={conf.get('privacy', 'owner')!s}\npeople={ids}\n".encode()).hexdigest()[:16]


OWNER_AUDIENCE = audience("", {})       # an owner room's: privacy owner, no people; a row from before audiences goes on there alone


def owner_alone(name: str, conf: dict[str, Any]) -> bool:
    """A room that answers the owner alone (its audience OWNER_AUDIENCE): the one test of who is told what a call cost. Such a
    room's start carries PAID (context.session_start) and its paid tools' answers their `usd` and their gates' figures (the
    daemon's); a room with people is told neither, and the ledger books every call the same either way."""
    return audience(name, conf) == OWNER_AUDIENCE


TOLD_COST = "YERK_TOLD_COST"      # owner_alone's answer, 1 or 0, in each stdio add-on's env (mcp_server.room_servers, workers.room_addons)
HOLDS_ORDER = "YERK_HOLDS_ORDER"  # gates.holds_order's, the same way, in an owner room's alone: on anything but 1 the browser plug-in presses no order


def assistants(conf: dict[str, Any], humans: frozenset[int | None] = frozenset()) -> frozenset[int]:
    """Other assistants' Discord user ids (`[watch] assistants` in yerkd.toml): in a channel a room watches, their messages
    are filed as theirs and never answered; unset, none. Anything but a list of ids, or one of `humans`, stops the start."""
    raw = dict(conf.get("watch") or {}).get("assistants", [])
    ids = [discord_id(x) for x in raw] if isinstance(raw, list) else [None]
    if None in ids:
        raise SystemExit(f'yerkd.toml: [watch] assistants must be a list of Discord user ids, like assistants = ["<user id>"], not {raw!r}')
    if both := humans.intersection(ids):
        raise SystemExit(f"yerkd.toml: [watch] assistants lists {min(i for i in both if i)}, the owner or a person a room answers, who would never be answered")
    return frozenset(i for i in ids if i is not None)


def room_id(name: str, conf: dict[str, Any]) -> str:
    """A room's stable id in the day log: `id` in rooms.toml, else its channel (a Discord channel id
    survives a rename), else its name. The name stays on every line as a label."""
    return str(conf.get("id") or conf.get("channel") or name)


def models(conf: dict[str, Any]) -> dict[str, str]:
    """The models a room may be switched to (alias = full id): [models] in yerkd.toml, which replaces
    the list shipped in the package (models.toml) whole."""
    listed = conf.get("models") or load_toml(table("models.toml")).get("models", {})
    return {str(k).lower(): str(v) for k, v in listed.items()}


class OverrideUnread(ValueError):
    """A room's override that is there and does not read, or holds no table: what would change it is refused with these words, for whoever asked."""


def override_kept(state: Path, name: str) -> dict[str, Any]:
    """What a room's override holds, {} when there is none: the reading before a change to it (change_override), and before a look for what
    to take out of it. One that is there and does not read raises OverrideUnread: taken for empty, the change would write over the rest."""
    try:
        if isinstance(got := json.loads((state / "rooms" / name / "override.json").read_text()), dict):
            return got
        why = "no table"
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        why = type(e).__name__
    if (name, "unread", why) not in _IGNORED:            # read several times a turn: said once
        _IGNORED.add((name, "unread", why))
        log.warning("room %s: its override.json is there and does not read (%s): rooms.toml alone holds, and no change is written over it", name, why)
    from . import words
    raise OverrideUnread(words.OVERRIDE_UNREAD.format(room=name))


def override(state: Path, name: str) -> dict[str, Any]:
    """A room's override: the settings tool's file under the state folder (the daemon's own, never the room's; `settings.json` beside it is
    Claude Code's), {} when there is none. One that does not read gives nothing rooms.toml does not, so no one the owner took out comes back."""
    try:
        return override_kept(state, name)
    except OverrideUnread:                               # no person, site or standing word: fewer than the file could say, never more, and never an
        return {"page": False}                           # older copy of it. The live page is the one thing it can take away: off


_OVERRIDES = threading.Lock()


def change_override(state: Path, name: str, change: Callable[[dict[str, Any]], Any]) -> None:
    """The one writer of a room's override: read here, changed in place by `change` and written, one change at a time (a room's own
    thread makes them too) and nothing waited for between, so none writes back a copy read before another's. No change, no write; a
    file that does not read is never written over (OverrideUnread)."""
    with _OVERRIDES:
        was = json.dumps(over := override_kept(state, name))
        change(over)
        if (now := json.dumps(over)) != was:
            (at := state / "rooms" / name).mkdir(parents=True, exist_ok=True)
            write_private(at / "override.json", now)


def added(state: Path, name: str, key: str = "people") -> list[dict[str, str]]:
    """The people the owner had a room answer by asking (the people tool), from its override: each {"id", "name", "day",
    "by"} whose id is a Discord user id; [] when none. `key` "sites": the webhooks it answers as its person (`site`)."""
    raw = override(state, name).get(key)
    return [{k: str(v) for k, v in p.items()} for p in raw if isinstance(p, dict) and discord_id(p.get("id"))] if isinstance(raw, list) else []


def joined(name: str, listed: frozenset[int], state: Path, conf: dict[str, Any], why: str = "") -> list[int]:
    """The people room `name` answers: rooms.toml's (`listed`, people) joined to those the owner had it answer by asking (added),
    none of those while it can answer no one but the owner (`why`, context.unpeopled) and no [watch] assistant of yerkd.toml's
    `conf`. The one rule for the daemon's conf (Yerkd.join_added) and every job's stamp, set from the command line too."""
    try:
        bots = assistants(conf)
    except SystemExit:                       # not a list of ids: the Discord start stops on it in its own words
        bots = frozenset()
    return [*sorted(listed), *(i for i in dict.fromkeys(int(p["id"]) for p in added(state, name)) if i not in listed | bots and not why)]


def room_settings(conf: dict[str, Any], state: Path, name: str, listed: dict[str, str]) -> dict[str, tuple[str, str]]:
    """A room's model and effort, each with where it comes from: the room's override over rooms.toml. A value
    off the models list (`listed`) or the levels is ignored, logged once: a stale or planted file never runs."""
    over, out = override(state, name), dict[str, tuple[str, str]]()
    for k, ok, why in (("model", set(listed.values()), "not on the list"), ("effort", set(EFFORTS), "not a level")):
        v = str(over.get(k) or "")
        base = (str(conf[k]), "rooms.toml") if conf.get(k) else ("", "the model's own default")
        if v and v not in ok:
            if (name, k, v) not in _IGNORED:
                _IGNORED.add((name, k, v))
                log.warning("room %s: the override's %s %r is %s; rooms.toml's is used", name, k, v[:80], why)
            base = (base[0], f"{base[1]}; the room's override {v[:80]!r}, {why}: ignored")
        out[k] = (v, "the room's override") if v and v in ok else base
    return out


def pinned(state: Path, name: str, names: list[str]) -> str:
    """The account a room is put on first (the settings tool's `account`, in its override), "" for none. A name off
    accounts.toml's `names` is ignored, logged once, as room_settings does: a stale or planted file never runs."""
    v = str(override(state, name).get("account") or "")
    if v and v not in names and (name, "account", v) not in _IGNORED:
        _IGNORED.add((name, "account", v))
        log.warning("room %s: the override's account %r is not in accounts.toml; the room's order is used", name, v[:80])
    return v if v in names else ""


def fast_on(state: Path, name: str) -> bool:
    """The room's own /fast on, in its override (the only writer is /fast; rooms.toml has no such key). It reaches Claude Code
    only through engine.fast_reaches."""
    return override(state, name).get("fast") is True


DIGITS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")


def account_named(text: str, names: list[str]) -> str:
    """The account `text` names: its name in any case, else its one digit (5 for five, as the box says cli 5); "" for none."""
    t, by = text.strip().lower(), {n.lower(): n for n in names}
    digit = DIGITS[int(t)] if len(t) == 1 and t in "0123456789" else ""     # "²".isdigit() holds and int() refuses it
    return by.get(t) or by.get(digit, "")


def account_and_model(text: str, listed: dict[str, str], names: list[str]) -> tuple[str, str]:
    """/model's one argument as (account, model): an account by name or digit, then a model or nothing ("five", "5 fable",
    "five/claude-fable-5-1"). What reads as a model today (an alias, a full id, default) stays one: ("", text)."""
    t = text.strip()
    if t.lower() in listed or t in listed.values() or t.lower() == "default":
        return "", t
    head, _, rest = t.replace("/", " ", 1).partition(" ")
    return (acct, rest.strip()) if (acct := account_named(head, names)) else ("", t)


# Private files are created WITH their mode, never created then chmod-ed (after the owner's
# tools/safe_write.py): between a create and a chmod the file sits at the umask's mode, and on a box
# with umask 0002 that is a group-writable session table or token file for a moment that only has to
# be short, not zero. O_NOFOLLOW refuses a symlink planted where the file should be. The temp file is
# unique per writer (pid and a counter), so two writers never share one and os.replace is atomic.
_COUNT = 0


def write_private(path: Path, text: str | bytes, mode: int = 0o600) -> Path:
    """Write `text` (or bytes) to `path` through a private temp file of this writer's own, then rename."""
    global _COUNT
    _COUNT += 1
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{_COUNT}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), mode)
    try:
        with os.fdopen(fd, "wb" if isinstance(text, bytes) else "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return path


def read_secret(path: Path, create: bool = False) -> str:
    """The install's secret for /hook, /control and /mcp (one line, 0600, in the private layer's
    secrets folder); minted once when `create` and the file is missing. Never logged."""
    import secrets as _secrets
    try:
        return path.read_text().strip()
    except OSError:
        if not create:
            return ""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    value = _secrets.token_hex(24)
    write_private(path, value + "\n")
    return value
