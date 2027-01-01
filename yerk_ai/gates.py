"""The gates: rules in code that check each tool call a room or a worker makes before it runs, and hold, rewrite or refuse the risky ones. A
judge-model gate never blocks until it has proven itself in shadow. First answer wins, shell text read as what would really run (runs, unwrap):

- hardline: a command that never runs (a delete of the root, mkfs, a fork bomb, a shutdown; lifted/hardline.py): denied, and no approval releases it.
- trash: a plain delete of named paths is rewritten to a move into a trash (moved); one in any other shape is denied with the trash line, and so
  is one of what stands on the workers' disk, which that trash is not on (Yerkd.trash_refusal).
- restart: a write to a file yerkd reads at its start, or a restart of it, is refused while the memory index rebuilds or a person's turn runs.
- people files: a write into a room with people's own files (people_hit), refused to another such room, held as an approval from an owner room.
- approval: an action named external (EXTERNAL, yerkd.toml [gates.external]) is held, its exact call shown to the room, until an approver says the
  word in the room's running turn; then that same call runs once (Ledger.approve, and go_ahead for a plain "send it"). A text or an email the
  owner was just shown and said "send it" to runs once with no card (Yerkd.said_first: the words, who gets them and the go compared, offer.py).
Every hold, release, refusal and rewrite is a row in the ledger's `gates` table."""
from __future__ import annotations

import contextlib
import fnmatch
import functools
import itertools
import json
import os
import re
import secrets
import shlex
import shutil
import stat
import sys
import time
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, NamedTuple

from . import unwrap, words
from .lifted import shellguard
from .lifted.hardline import hardline

RESTART_FILES = ("yerkd.toml", "rooms.toml", "accounts.toml")     # read once, when yerkd starts
RESTART_BASH = re.compile(r"^(?:systemctl\s+--user\s+(?:restart|stop|kill|try-restart|reload-or-restart)\s+yerkd"
                          r"|(?:pkill|killall)\b.*\byerk"
                          r"|kill\b.*\$\(\s*(?:pgrep|pidof)\b[^)]*yerk)", re.I)
RESTART_VERBS = frozenset({"restart", "stop", "kill", "try-restart", "reload-or-restart", "try-reload-or-restart", "condrestart",
                           "force-reload"})     # systemctl's words that end or replace a unit's process
BIN = ".trash"          # a room's own trash, at the top of its work folder: the one folder every room's shell writes (moved)
KEPT = (f"Refused: that reaches the work folder's trash ({BIN}), which only the nightly sweep empties. Name what to delete "
        "outside it, or run the command from a folder below the work folder.")   # a room's: rm, git clean, rsync --delete...
WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
GATE_FILES = ("worker.json", "settings.json", "mcp.json")       # a worker's own gate, in its folder (workers.py): its spec, hook and tools
ALWAYS = ("problem",)          # the one Yerk AI tool every worker has: it writes to its own folder and needs no secret
WRITERS = frozenset({"mv", "tee", "truncate", "dd", "rm", "unlink", "touch", "chmod", "chown", "shred"})   # change what they name
COPIERS = frozenset({"cp", "install", "rsync", "ln", "mv"})         # write where they land (landed), read the rest
CHANGERS = COPIERS | WRITERS | {"mkdir", "rmdir", "sed", "perl"}    # those that can change a file by a word of theirs (Line.writes)
INTERPRETERS = ("python", "node", "perl", "ruby")                   # run the code among their words (-c, -e)
REDIRECT = re.compile(r"(?:&>>?|>>?|>\|)\s*([^\s'\"<>|;&=()]+)")     # a redirect's target, a nested shell's too
WRITES_IN_CODE = re.compile(r"""['"][wax]b?\+?['"]|['"]r\+b?['"]|\.write|write_text|write_bytes|writeFile|appendFile"""
                            r"""|\bos\.(?:replace|rename|remove|unlink|truncate)|\.unlink\(|\.rename\(|shutil\.|\btruncate\b""")
_SETS = re.compile(r"""(?:^|[\s;&|(])(\w+)=(["']?)([^\s;&|()"'`]{1,400})\2(?=[\s;&|)]|$)""")     # D=/x, set by the line itself (shown)
_LOOPS = re.compile(r"\bfor\s+(\w+)\s+in\s+([^;\n]{1,4000})")
_PARTS = re.compile(r"(?<!\$)\{([^{}]*,[^{}]*)\}|\$\{(\w+)\}|\$(\w+)|(\{\})")             # {a,b}, ${D}, $D, find's {}
# an add-on tool's own part made of reading words alone (list_messages, read_reply, browser_console_messages): it only reads. Any other
# word in it, and it is taken for one that acts, as a browser's `browser_send` is, so a name nobody thought of holds
_READ_OF = ("all|unread|new|recent|latest|my|by|for|from|in|id|ids|channel|thread|group|chat|direct|user|inbox|folder|labels?|messages?|mails?|emails?"
            "|posts|tweets|replies|comments|sent|forwarded|history|status|content|body|text|attachments?|details|info")
READS = (r"(?:(?:list|read|get|search|fetch|find|query|view|count|watch|download)(?:(?<!fetch)[_.-]post|[_.-](?:reply|tweet)|(?:[_.-](?:" + _READ_OF
         + r"))*)|browser[_.-]console[_.-]messages?)$")
EXTERNAL: dict[str, dict[str, str]] = {
    "send-elsewhere": {"tool": r"^mcp__yerk__send$", "room": "other", "what": "a send to another room"},
    # need 184: an owner room that is not sealed books jobs and starts workers for any room, and what they bring lands there (a
    # script's output, a note's or a watch's turn, a worker's card and result), so each waits for the word as a send there does
    "schedule-elsewhere": {"tool": r"^mcp__yerk__schedule$", "room": "other", "action": r"^add$", "what": "a job booked in another room"},
    "worker-elsewhere": {"tool": r"^mcp__yerk__worker$", "room": "other", "action": r"^start$", "what": "a worker started for another room"},
    # need 204: an owner room's note to the other assistant in another of its channels, one the owner names (`ask`'s `channel`):
    # others may read there, so it waits for the word as a send to another room does; an ask where the room watches does not
    "ask-elsewhere": {"tool": r"^mcp__yerk__ask$", "channel": r"\S", "what": "a note in another channel of the other assistant's"},
    "public-post": {"tool": r"^Bash$", "what": "a public post",
                    "command": r"^(?:git\s+(?:(?:-C|-c|--git-dir|--work-tree)\s+\S+\s+|--?[\w-]+(?:=\S+)?\s+)*push"
                               r"|gh\s+(?:-R\s+\S+\s+)?(?:issue|pr|release|gist|repo)\s+(?:create|comment|edit|delete"
                               r"|merge|close|fork)|npm\s+publish|twine\s+upload|cargo\s+publish|docker\s+push)\b"},
    "login": {"tool": r"^Bash$", "what": "a login",
              "command": r"^(?:gh\s+auth\s+login|docker\s+login|npm\s+(?:login|adduser)|ssh-copy-id|gcloud\s+auth"
                         r"\s+login|az\s+login|aws\s+configure|claude\s+(?:login|setup-token))\b"},
    "money": {"tool": r"(?i)(?:^|_)(?:pay|payment|purchase|checkout|buy|e?transfer|invoice|send_money|interac)(?:_|$)", "what": "money"},
    "money-cli": {"tool": r"^Bash$", "command": r"^stripe\b", "what": "money"},
    # need 140: an add-on's purchase is one action of its tool (the browser plug-in's pay), so its `action` is read as a name is; so is an
    # order whose page does not say how it is paid (its `order`), which nothing but this hold keeps: no room does without it (room_external)
    "money-action": {"tool": r"^mcp__(?!yerk__)", "action": r"(?i)^(?:pay|payment|purchase|checkout|buy|transfer|order)$", "what": "money"},
    # mail through an add-on's mail tool, by its own name or by its action, apart from the other messages (the first rule that hits
    # names the hold), and mail or a text by the shell's own roads (a mail program, SMTP code in a one-liner, Messages driven by a
    # script; on another machine by ssh too): these four hold in the owner's rooms too, never named in gates_off. No script file, heredoc
    # body or code built at run time is read
    "mail-out": {"tool": r"(?i)^mcp__(?!yerk__)(?=.*(?:mail|smtp|outlook))(?!(?:(?!__).)+__" + READS + r").*(?:send|reply|forward)", "what": "an email in your name"},
    "mail-action": {"tool": r"(?i)^mcp__(?!yerk__).*(?:mail|smtp|outlook)", "action": r"(?i)^(?:send|reply|forward)",
                    "what": "an email in your name"},
    "mail-cli": {"tool": r"^Bash$", "what": "an email in your name",
                 "command": r"(?s)^(?:ssh\b.*(?:[\s'\"|;&(]|/s?bin/))?(?:sendmail|msmtp|mutt|neomutt|swaks|mailx?|s-nail|ssmtp)(?:\s|$)"
                            r"|^(?:ssh\b.*[\s'\"|;&(/])?curl\b.*(?:\bsmtps?://|--mail-(?:from|rcpt)\b)"
                            r"|^(?:ssh\b.*[\s'\"|;&(/])?(?:python[\d.]*|node|perl|ruby)\b.*(?:\bsmtplib\b|\bnodemailer\b|Net::SMTP|\bnet/smtp\b)"},
    "text-tool": {"tool": r"(?i)^mcp__(?!yerk__)(?=.*(?:imessage|sms|mms|whatsapp|twilio|signal|phone|_texts?(?:_|$)|^mcp__messages?__))(?!(?:(?!__).)+__" + READS
                  + r").*(?:send|reply|forward|message|sms|text)", "what": "a text in your name"},
    "text-cli": {"tool": r"^Bash$", "what": "a text in your name", "command": r"(?s)^(?:ssh\b.*[\s'\"|;&(/])?osascript\b.*\bMessages\b"},
    # any other message: a tool that only reads (READS) passes; the rest is read by its nouns, not as a verb, so a send whose name has
    # none (create_message) still holds
    "message-out": {"tool": r"(?i)^mcp__(?!yerk__)(?!(?:(?!__).)+__" + READS + r").*(?:send|post|publish|tweet|email|message|reply)", "what": "a message to someone"},
    "text-out": {"tool": r"^mcp__yerk__text$", "what": "a text in your name"},     # the preview: off, no text goes (texts.py)
    "email-out": {"tool": r"^mcp__yerk__email$", "what": "an email in your name"},  # the same: off, no email goes (emails.py)
    # its paths shown; off in an owner room's list: each goes unasked (Yerkd.tool_delete), its refusals kept (deletes.why)
    "delete-outside": {"tool": r"^mcp__yerk__delete$", "what": "a delete for good"},
    # a write into a room with people's own files, known by its paths (people_hit; external_hit is handed whose), so no tool's name is
    # here; off in an owner room's list, that room and its workers write them unasked. A room with people is refused, never held
    "people-files": {"tool": r"^$", "what": "a change to the files of a room with people"},
}
# what acts on the page of a browser: each tool's whole name, with the actions of it that do where it is one tool of several ("" for a call that
# names none; () for any call of it). Once one fails, the later ones of its message on that server do not run (Yerkd.page_step). A look, a find, a
# script, a wait, a navigate, the tabs and a close are none of these: they run on, since they are how the room sees what happened
ACTING: dict[str, tuple[str, ...]] = {
    # a room's own browser, a Playwright MCP server; the last four are its pointer's, which it has with its vision tools on
    **{f"mcp__browser__browser_{x}": () for x in ("click", "type", "fill_form", "select_option", "press_key", "file_upload", "drag",
                                                  "mouse_click_xy", "mouse_drag_xy", "mouse_down", "mouse_up")},
    "mcp__browser__browser_mouse": ("", "click", "drag", "down", "up"),     # the web plug-in's pointer (pwhand.mjs): a click by default
    "mcp__hands__browser": ("click", "type", "set", "upload", "pay", "order"),       # the owner's browser plug-in
}
IN_YOUR_NAME = ("text-out", "email-out")     # one text or one email in the owner's name: what a plain go-ahead is enough for, unless [gates] says otherwise
STEP_RULE = "after-failed-step"        # the gates row's rule of a step refused for the one that failed before it in its message
SILENT_RULE = "after-time-limit"       # and of any call on a browser's page refused for one before it in its message that ran into its time limit there
TIME_LIMIT = re.compile(r'MCP server "[^"]+" tool "[^"]+" timed out after \d+s')     # Claude Code's own words for such a call
# need 192: the one rule the owner's standing word lifts, for a job an owner room books in a room it names (Yerkd.standing); a
# worker started there and a send there wait for the word as before
STANDING = "schedule-elsewhere"
# the one rule the owner's standing word on an order lifts (Yerkd.order_given), and how long after one went the same order waits for the word again. A
# call the browser plug-in turned down or could not run went nowhere, and its answer opens so; of any other failure nothing says that no button was pressed
ORDER, ORDER_EVERY = "money-action", 7 * 86400.0
NOT_ORDERED = re.compile(r"browser (?:ordered nothing|refused|could not run):")
# need 227: the one rule a look at who views the named channel lifts (Yerkd.ask_refusal, DiscordChannel.alone): a note in a channel
# the owner alone views goes as an ask where the room watches does; one others view, or one it could not tell, waits for the word
NOTE = "ask-elsewhere"
# need 60: a plain go-ahead, the whole message as its words: a go verb with only yes-words before it and only now, please or
# thanks after it, so a remark ("send it but fix the date"), a condition, a "don't" ("don't send'em yet") or another thing is none.
# It may say whom it is for, him, her, them or one word that is a name ("send it to dana", "text her that"): go() hands that on, to
# be compared with the call's own person (offer.py). A word that is nobody's name (NO_NAME: "send it to me", "send not that") makes it none
NO_NAME = (r"(?!(?:me|myself|us|you|yourself|it|that|this|not|no|never|nobody|none|nothing|anyone|anybody|everyone|everybody|someone|somebody"
           r"|all|both|whoever|now|later|soon|today|tonight|tomorrow|only|just|the|a|an|my|your|his|their|our|one|other|another)\b)")
GO_AHEAD = re.compile(r"(?:(?:yes|yeah|yea|yah|ya|ye|yep|yup|ok|okay|sure|alright|great|perfect|good|fine|cool|nice|thanks|thank you|just"
                      r"|please|then|lgtm|all good|looks (?:good|great|fine|right)|sounds good|go(?: ahead)?(?: and)?|man|dude|mate) )*"
                      r"(?:go(?: ahead| for it)?|send(?: it| that| this| the (?P<mail>e?mail))?(?: off| out| over)?|do it|ship it"
                      r"|(?P<way>send|text|e?mail) (?:(?:it|that|this)(?: off| out| over)? to " + NO_NAME + r"(?P<to>[\w']+)"
                      r"|" + NO_NAME + r"(?P<whom>[\w']+) (?:it|that|this)))"
                      r"(?: (?:now|please|pls|thanks|thank you|ty|thx|man|dude|mate))*")
HIM = ("him", "her", "them")           # whom a go is for and no name: who that is stands in what it answers, never in the go
# its only marks: . , ! … and an affirming emoji (👍 👌 ✅ ✔ ✓ 🙏 🚀, any skin tone); any other ("?" in any form, 🤔, 👎, ":(") is no go
GO_MARKS = re.compile(r"[\w'\s.,!…👍👌✅✔✓🙏🚀\U0001F3FB-\U0001F3FF︎️]*")


@dataclass
class Settings:
    approvers: tuple[str, ...] = ("owner",)      # senders whose word releases a hold
    word: str = "approve"
    window_s: float = 1800.0                    # a hold waits this long for a word (longer under late_word alone), a word for its call
    trash: tuple[str, ...] = ()                 # the trash command; () finds one
    external: dict[str, dict[str, str]] = field(default_factory=lambda: dict(EXTERNAL))
    retired: tuple[str, ...] = ()               # marks a final in a room without people may not hold (Room.retired_check)
    go_ahead: tuple[str, ...] = IN_YOUR_NAME    # the rules whose one held call a plain go-ahead releases (is_go)
    late_word: tuple[str, ...] = IN_YOUR_NAME   # the rules whose held call the word said next releases past window_s; () for none
    said_first: tuple[str, ...] = IN_YOUR_NAME  # the rules whose call needs no card where the go came first (offer.py); () for none
    fillers: tuple[str, ...] = ()               # the owner's own words that say nothing in a go-ahead, left out before it is read (go)


def settings(conf: dict[str, Any] | None) -> Settings:
    """yerkd.toml [gates]: approvers, word, approve_minutes, trash (a command line), [gates.external.NAME] tool, command, action and what, retired_marks
    (each without its emoji variation selector, so either way of writing a mark matches), go_ahead, late_word and said_first (rule names), go_fillers. `external`
    holds every rule: what a room does without is its own (room_external). The old `off` is read no more, so every rule it names holds."""
    c = dict(conf or {})
    if not isinstance(marks := c.get("retired_marks", []), list) or not all(isinstance(m, str) for m in marks):
        raise SystemExit('yerkd.toml: [gates] retired_marks must be a list of marks, like retired_marks = ["☐", "🟦"]')
    ext = dict(EXTERNAL)                                  # every rule: what a room does without is its own (room_external)
    for name, rule in dict(c.get("external", {})).items():
        ext[str(name)] = {k: str(v) for k, v in dict(rule).items()}
    trash = tuple(shlex.split(str(c["trash"]))) if c.get("trash") else find_trash()
    return Settings(approvers=tuple(c.get("approvers", ["owner"])), word=str(c.get("word", "approve")).lower(),
                    window_s=float(c.get("approve_minutes", 30)) * 60, trash=trash, external=ext,
                    retired=tuple(x for x in (m.replace("\ufe0f", "").strip() for m in marks) if x),
                    fillers=tuple(str(x).lower() for x in c.get("go_fillers", [])),
                    **{k: tuple(str(x) for x in c.get(k, IN_YOUR_NAME)) for k in ("go_ahead", "late_word", "said_first")})


def room_external(external: dict[str, dict[str, str]], conf: dict[str, Any]) -> dict[str, dict[str, str]]:
    """One room's approval rules, cut from the install's whole list (`external`) by its rooms.toml table (`conf`, [defaults] inherited). A room with
    people keeps every rule, whatever `conf` holds. An owner room does without the built-in rules its gates_off names, but for a send, a job or a worker
    toward a room with people or one it cannot name ("other", kept as "people") and an add-on's order; an install's own rule is never dropped."""
    if str(conf.get("privacy", "owner")) != "owner":
        return external
    off = set(conf.get("gates_off", ()))
    out: dict[str, dict[str, str]] = {}
    for name, rule in external.items():
        if name not in off or rule != EXTERNAL.get(name):
            out[name] = rule                                # not named, or the install's own: kept as it is
        elif rule.get("room") == "other":
            out[name] = {**rule, "room": "people"}          # dropped toward the owner's own rooms alone
        elif name == "money-action":
            out[name] = {**rule, "action": r"(?i)^order$"}  # a pay still asks its own yes in the plug-in; an order has this hold alone
    return out


def holds_order(s: Settings) -> bool:
    """Whether a room under `s` holds an add-on's order for the word. Its add-ons are told at each start (config.HOLDS_ORDER): the browser plug-in
    has no yes of its own for one, so under a Yerk AI, or an install's own rule, that holds none it presses none."""
    return external_hit("mcp__add-on__browser", {"action": "order"}, "", s) is not None


def looks(s: Settings) -> bool:
    """Whether a note's hold under `s` gives way to a look at who views its channel: only where the rule is the built-in one. A room that
    dropped it holds none, and an install's own (yerkd.toml [gates.external.ask-elsewhere]) is the owner's own word on which notes wait."""
    return s.external.get(NOTE) == EXTERNAL[NOTE]


def without(s: Settings, rule: str) -> Settings:
    """`s` less the one rule a standing word (STANDING, ORDER) or a look (NOTE) lifted: what external_hit finds under it still holds the call, since the
    word and the look each lift that rule's hold and no other's (an install's own `ask-out`, which holds every ask, is such a one)."""
    return replace(s, external={k: r for k, r in s.external.items() if k != rule})


def find_trash() -> tuple[str, ...]:
    if shutil.which("trash"):
        return ("trash",)
    if shutil.which("gio"):
        return ("gio", "trash")
    return ()


@dataclass
class Verdict:
    gate: str
    decision: str                      # rewrite, deny, hold, release, said-first
    reason: str = ""                   # what the model is told
    line: str = ""                     # what the room is told ("": nothing)
    detail: str = ""                   # the ledger's words
    new_input: dict[str, Any] | None = None
    rule: str = ""
    names: str = ""                    # a rewritten delete's paths by file name, for the room's line if it fails

    def output(self) -> dict[str, Any]:
        out: dict[str, Any] = {"hookEventName": "PreToolUse"}
        if self.decision == "rewrite":
            out["updatedInput"] = self.new_input     # no allow: the room's permission rules still decide
            out["additionalContext"] = self.reason
        elif self.decision in ("deny", "hold"):
            out["permissionDecision"] = "deny"
            out["permissionDecisionReason"] = self.reason
        else:
            return {}
        return {"hookSpecificOutput": out}


def mask(segment: str) -> str:
    """Quoted text blanked, quote marks kept: what is left is what the shell treats as syntax."""
    out, at = list[str](), 0
    for a, b in shellguard.quoted_spans(segment):
        out += [segment[at:a + 1], " " * (b - a - 2), segment[b - 1]]
        at = b
    return "".join([*out, segment[at:]])


class Line:
    """One shell line, each reading of it made once, for whichever gates ask (line_of): of its text alone, never of the disk or where it runs."""
    def __init__(self, text: str) -> None:
        self.text = text

    @functools.cached_property
    def bare(self) -> str:                                  # its heredoc bodies out
        return shellguard.strip_heredocs(self.text)

    @functools.cached_property
    def parts(self) -> list[tuple[str, list[str], str]]:    # as written (shell)
        return [(seg, argv := shellguard.argv_of(seg), shlex.join(argv) if argv else "") for seg in shellguard.parted(self.bare)]

    @functools.cached_property
    def read(self) -> unwrap.Read | None:                   # as a shell would run it (unwrap); None: it cannot be read for certain
        return unwrap.read(self.text)

    @functools.cached_property
    def real(self) -> list[list[str]]:                      # ... each command of it whole, none when it cannot be read
        return [argv for argv in self.read.argvs(whole=True) if argv] if self.read else []

    @functools.cached_property
    def runs(self) -> list[str]:                            # ... and as one line each (runs)
        return [shlex.join([os.path.basename(argv[0]), *argv[1:]]) for argv in self.real]

    @functools.cached_property
    def into(self) -> tuple[list[str], list[str]]:          # its redirects' targets: those of what runs, and any in the text, a quoted one's too
        return self.read.into if self.read else [], [m[1] for m in REDIRECT.finditer(self.bare)]

    @functools.cached_property
    def sets(self) -> tuple[dict[str, list[str]], dict[str, list[str]]]:      # its loops' names and its own, each with what it stands for
        loops = {m[1]: re.sub("[\"']", "", m[2]).split() or [""] for m in _LOOPS.finditer(self.text)}
        return loops, {m[1]: [m[3]] for m in _SETS.finditer(self.text)} | loops

    @functools.cached_property
    def writes(self) -> bool:
        """Whether it could write a file by anything the readers of a write go by (restart_hit, own_gate_hit, people_hit): a redirect, a program
        that can change what its words name, or one that runs code. False, and none of them has to look at the disk."""
        return any(self.into) or any((name := os.path.basename(argv[0])) in CHANGERS or name.startswith(INTERPRETERS) for argv in self.real)


@dataclass
class Call:
    """What the gates have read for the call being judged (one_call)."""
    lines: dict[str, Line] = field(default_factory=dict)    # its shell line, by its text
    ends: dict[str, str] = field(default_factory=dict)      # a path -> where it leads (leads)
    links: dict[str, bool] = field(default_factory=dict)    # a path, each folder on its way too -> whether it is a link itself


_CALL: ContextVar[Call | None] = ContextVar("yerk_gates_call", default=None)


@contextlib.contextmanager
def one_call() -> Iterator[None]:
    """One call judged in here: its line is read once and a path is looked up on disk once, however many gates ask (line_of, leads). Nothing of it is
    kept past its end: what a path leads to can change by the next call, and a line holds a person's words."""
    token = _CALL.set(Call())
    try:
        yield
    finally:
        _CALL.reset(token)


def line_of(command: str) -> Line:
    """`command` read: once a call (one_call), anew outside of one."""
    if (call := _CALL.get()) is None:
        return Line(command)
    return call.lines.get(command) or call.lines.setdefault(command, Line(command))


def leads(path: str) -> str:
    """os.path.realpath of `path`, once a call (one_call), and each folder on its way looked at once: a whole path with no link in it leads to itself."""
    if (call := _CALL.get()) is None:
        return os.path.realpath(path)
    if (end := call.ends.get(path)) is None:
        end = path if os.path.isabs(path) and path[:2] != "//" and os.path.normpath(path) == path else ""
        for at in itertools.accumulate(path.split(os.sep)[1:], lambda up, name: f"{up}{os.sep}{name}", initial="") if end else ():
            if at and at not in call.links:
                try:
                    call.links[at] = stat.S_ISLNK(os.lstat(at).st_mode)
                except OSError:                             # not there: no link, as realpath has it
                    call.links[at] = False
            if at and call.links[at]:
                end = ""
                break
        call.ends[path] = end = end or os.path.realpath(path)
    return end


def shell(command: str) -> list[tuple[str, list[str], str]]:
    """(segment, argv, normalized) for every simple command of a command line."""
    return line_of(command).parts


def runs(command: str) -> list[str]:
    """Every simple command the text would really run, one line each, read as the delete rules read it (unwrap): wrappers peeled, the strings
    a nested shell, eval, $(...) and backquotes run read again, and the program by its name alone (`/usr/bin/git` is `git`), so a held command
    is held in any of those shapes. [] when the text cannot be read for certain: check_shell has refused that command already."""
    return line_of(command).runs


def restarts(argv: list[str]) -> bool:
    """One command that would stop or restart yerkd: systemctl with one of RESTART_VERBS and a unit named yerkd after it,
    wherever its options sit (`systemctl --user --no-block restart yerkd-test`, `systemctl restart --user yerkd`); pkill or
    killall with a word naming yerk."""
    name, args = (os.path.basename(argv[0]), argv[1:]) if argv else ("", [])
    if name == "systemctl":
        said = [a.lower() for a in args if not a.startswith("-")]
        verb = next((k for k, a in enumerate(said) if a in RESTART_VERBS), None)
        return verb is not None and any(a.startswith("yerkd") for a in said[verb + 1:])
    return name in ("pkill", "killall") and any("yerk" in a.lower() for a in args)


def is_delete(argv: list[str]) -> bool:
    return bool(argv) and os.path.basename(argv[0]) in ("rm", "unlink")


# Programs that run their argument as a command where the gate cannot see it (unwrap peels the plain
# wrappers; these are the rest that exist on a Linux box), the ones that move the working folder, and
# the ordinary tools whose delete, inside the work folder, runs as written.
_RUNNERS = {"taskset", "ionice", "stdbuf", "flock", "chrt", "systemd-run", "screen", "tmux", "script", "busybox",
            "watch", "unbuffer", "strace", "ltrace", "gdb", "valgrind", "chronic", "parallel", "at", "batch"}
_MOVERS = {"cd", "pushd", "popd"}
_PASS_INSIDE = {"git", "rmdir", "rsync", "zip"}


def check_shell(command: str, cwd: str, s: Settings, root: str = "", way: str = "", work_trash: bool = False,
                outside: Callable[[str], str] | None = None) -> Verdict | None:
    """hardline, on the text and on what would really run (runs), then the delete rules on what would really run (unwrap),
    for one Bash command: `cwd` is where it runs, `root` the room's work folder (default `cwd`) that a delete must stay under,
    `way` what the refusal of a delete outside it adds (an owner room's: the delete tool), `work_trash` a room's: its plain
    delete, and its own `trash`, moved into the work folder's trash (moved), never the trash command. `outside`, an owner room's
    without the delete-outside rule: why one path out there never goes ("" when it may: Yerkd.trash_refusal), asked of each before
    anything moves; a plain delete of those it lets go is moved into the same trash, and one in any other shape is refused."""
    line = line_of(command)
    parts, whole = line.parts, mask(line.bare)                 # a redirect or a fork bomb spans separators
    said = {norm for _, _, norm in parts}                      # as written, then what stands behind a wrapper or in a nested shell
    for seg, norm in [("", ""), *((seg, norm) for seg, _, norm in parts), *((command, x) for x in line.runs if x not in said)]:
        what = hardline(norm) if seg else hardline(whole, anchored=False)
        if what:
            return Verdict("hardline", "deny", f"Refused: this is {what}, which never runs here, with or without "
                                               "approval. Do not try another way.", detail=f"{what}: {(seg or command)[:200]}")
    cmds = line.read.argvs() if line.read else None
    if cmds is None:
        return Verdict("trash", "deny", "Refused: this command could not be read for certain (an open quote, a command "
                                        "built at run time, or nesting too deep). Run it plainly.",
                       detail=f"unreadable: {command[:200]}")
    runner = next((argv[0] for argv in cmds if argv and os.path.basename(argv[0]) in _RUNNERS), "")
    if runner:
        return Verdict("trash", "deny", f"Refused: `{runner}` runs its command where this gate cannot see it. "
                                        "Run the command without it.", detail=f"runner {runner}: {command[:200]}")
    deletes: list[tuple[list[str], list[str]]] = []
    for argv in cmds:
        targets = unwrap.delete_targets(argv, cwd)
        if targets is None:
            return Verdict("trash", "deny", "Refused: a delete here names a path this gate cannot resolve (a variable, "
                                            "a glob, a `~`, or no path at all). Run it on its own with named paths.",
                           detail=f"unresolved delete: {command[:200]}")
        if targets:
            deletes.append((argv, targets))
    if not deletes:
        return None
    if any(argv and os.path.basename(argv[0]) in _MOVERS for argv in cmds):
        return Verdict("trash", "deny", "Refused: a delete after a `cd` in the same command. Run the delete on its own, "
                                        "from the work folder.", detail=f"delete after cd: {command[:200]}")
    first = parts[0][1] if len(parts) == 1 and len(cmds) == 1 else []
    plain = bool(first) and (is_delete(first) or work_trash and os.path.basename(first[0]) in shellguard.TRASHERS)
    got = shellguard.delete_paths(command.strip(), cwd, shellguard.TRASHERS) if plain and work_trash else None
    out = [t for _, targets in deletes for t in targets if not unwrap.inside([t], root or cwd)]
    if out and outside is None:
        return Verdict("trash", "deny", f"Refused: it would delete outside the work folder ({', '.join(out)[:200]}). "
                                        "Deletes here stay under the work folder; anything else is the owner's to do." + way,
                       detail=f"outside {root or cwd}: {', '.join(out)[:200]}")
    asked: list[str] = []
    if out and outside is not None:         # a plain one's paths as each would move: a link by its own name, never what it names
        asked = [n for p in got["paths"] if not unwrap.inside([os.path.dirname(n := named_at(p, cwd))], root or cwd)] if got else out
        if why := next((w for t in asked if (w := outside(t))), ""):
            return Verdict("trash", "deny", f"Refused: {why}", detail=f"outside {root or cwd}: {', '.join(asked)[:200]}")
    bin_ = os.path.join(os.path.realpath(root or cwd), BIN)   # git clean's cwd and rsync's destination hold it: they reach it too
    if work_trash and any(os.path.commonpath([t, bin_]) in (t, bin_) for _, targets in deletes for t in targets):
        return Verdict("trash", "deny", KEPT, detail=f"the room's trash: {command[:200]}")
    passing = _PASS_INSIDE | ({os.path.basename(s.trash[0])} if s.trash and not work_trash else set())
    if not out and all(os.path.basename(argv[0]) in passing for argv, _ in deletes):     # as written inside the folder alone
        return None
    where, how = "the trash", " ".join(map(shlex.quote, s.trash)) if s.trash else "the trash command"
    if work_trash:
        cmd, why = moved(got["paths"], cwd, root or cwd, outside=bool(out)) if got else ("", "")
        if why:
            return Verdict("trash", "deny", why, detail=f"not moved: {command[:200]}")
        new: dict[str, object] | None = {**got, "command": cmd} if got else None
        where, how = "the work folder's own trash (.trash, until the nightly sweep empties that day's folder" + (
            "; what lay outside the work folder is at its whole path there, under outside/)" if asked else ")"), "rm -r"
    else:
        new = shellguard.delete_rewrite(command.strip(), cwd, list(s.trash)) if plain else None
    if new is None:
        return Verdict("trash", "deny", f"Deletes go to {where.partition(' (')[0]} here and this one could not be rewritten "
                                        f"safely. Run the delete on its own as `{how} -- PATH ...` with named paths.",
                       detail=f"not rewritable: {command[:200]}")
    cmd = str(new["command"])
    note = f"The delete was run as `{cmd}` (recoverable from {where}); the tool result is that command's. Do not repeat it." + way * bool(asked)
    dropped = [str(x) for x in new["dropped"]] if isinstance(new["dropped"], list) else []
    if dropped:
        note += f" Left out, not there: {', '.join(dropped)[:200]}."
    names = ", ".join(os.path.basename(str(p).rstrip("/")) or str(p) for p in new["paths"]) if isinstance(new["paths"], list) else ""
    return Verdict("trash", "rewrite", note, detail=f"{command[:160]} -> {cmd[:160]}", new_input={"command": cmd}, names=names)


def named_at(path: str, cwd: str) -> str:
    """A path as typed, as the name itself: the links on its way read, never its own. What a move of it moves."""
    p = path.rstrip("/") or path
    return os.path.join(os.path.realpath(os.path.join(cwd, os.path.dirname(p))), os.path.basename(p))


def moved(paths: list[str], cwd: str, root: str, outside: bool = False) -> tuple[str, str]:
    """A room's plain delete as Yerk's own trash: (the command, "") that moves each path to its place under <root>/.trash/<day>/<time>-<id>/, with
    mkdir and mv alone, so it runs in every room's shell and sandbox; none left is `true`. With `outside` (an owner room's) a path out of the work
    folder goes there too. ("", why) for one that cannot be moved. The nightly sweep empties a day's folder after the trash's days."""
    top = os.path.realpath(root)
    trash = os.path.join(top, BIN)
    for d in (trash, day := os.path.join(trash, time.strftime("%Y-%m-%d"))):    # a link here would lead the move out
        with contextlib.suppress(FileNotFoundError):
            if not stat.S_ISDIR(os.lstat(d).st_mode):
                return "", f"Refused: {os.path.relpath(d, top)} in the work folder is not a folder, so a delete has nowhere to go."
    srcs: list[str] = []
    for src in (named_at(p, cwd) for p in paths):
        if os.path.basename(src) in ("", ".", "..") or (top + os.sep).startswith(src + os.sep) or not outside and not src.startswith(top + os.sep):
            return "", "Refused: that is the work folder itself or a path out of it. Delete what is in it, by name."
        if src == trash or src.startswith(trash + os.sep):      # a link in it, by its own name (check_shell's reads through)
            return "", KEPT
        if not any(src == q or src.startswith(q + os.sep) for q in srcs):
            srcs = [q for q in srcs if not q.startswith(src + os.sep)] + [src]
    if not srcs:
        return "true", ""
    at = os.path.join(day, f"{time.strftime('%H%M%S')}-{secrets.token_hex(3)}")
    to = [os.path.join(at, os.path.relpath(q, top) if q.startswith(top + os.sep) else os.path.join("outside", q.lstrip("/"))) for q in srcs]
    if any(a == b or a.startswith(b + os.sep) for k, a in enumerate(to) for b in (*to[:k], *to[k + 1:])):   # the work folder's own outside/ beside one
        return "", "Refused: two of these would land on one place in the trash. Delete them in two commands."
    # never the owner's Trash: a room's sandbox mounts it read-only, and trash-cli's `trash` then retries without end
    return " && ".join([shlex.join(["mkdir", "-p", "--", *sorted({os.path.dirname(t) for t in to})]),
                        *(shlex.join(["mv", "-T", "--", q, t]) for q, t in zip(srcs, to))]), ""


def plain_path(word: str) -> str:
    return os.path.expanduser(os.path.expandvars(word))


def shown(command: str, cwd: str, names: Iterable[str], lost: str = "") -> tuple[list[tuple[str, list[str], list[str]]], list[str], list[str]]:
    """One shell line as the three readers of a write (restart_hit, own_gate_hit, people_hit) read it: (each command it would really run, as its
    program's name, its words and those as typed; each redirect's target; each folder it may stand in: `cwd`, where each cd goes, and `lost` once one
    goes where the text does not say). A word is as the shell writes it out, a pattern with each of `names`, the files a reader guards, there now."""
    line = line_of(command)
    loops, vals = line.sets[0], dict(line.sets[1])
    at, cmds = [cwd], list[tuple[str, list[str], list[str]]]()

    def out(w: str, deep: int = 0) -> Iterator[str]:
        for m in _PARTS.finditer(w) if deep < 9 and len(w) <= 400 else ():
            if each := m[1].split(",") if m[1] else vals.get(m[2] or m[3] or m[4]):
                for part in each:
                    yield from out(w[:m.start()] + part + w[m.end():], deep + 1)
                return
        d, n = os.path.split(w)                             # a guarded name written out is whole: read where it stands, never from `lost`
        yield from [os.path.join(a, w) for a in at] if deep and n in names and not os.path.isabs(plain_path(w)) else [w]
        yield from (q for g in names if re.search(r"[*?[]", n) and fnmatch.fnmatchcase(g, n) for a in at
                    if os.path.lexists(q := os.path.join(a, plain_path(d), g)))

    def said(given: Iterable[str]) -> list[str]:
        return [x for w in given for x in itertools.islice(out(w), 500)]
    for argv in line.real:
        name, used = os.path.basename(argv[0]), [n for n in loops if any(re.search(rf"\$\{{?{n}\b", a) for a in argv)]
        for turn in itertools.islice(itertools.product(*(sorted(said(loops[n]), key=lambda v: os.path.basename(v) not in names) for n in used)), 200):
            vals.update({n: [v] for n, v in zip(used, turn)})
            args = said(argv[1:])
            if name in _MOVERS:
                to = plain_path(next((a for a in args if a == "-" or not a.startswith("-")), "~"))
                at += [q for a in dict.fromkeys((cwd, at[-1])) if (q := os.path.join(a, to)) not in at]
            if lost and (name in _MOVERS and (to == "-" or re.search(r"[$`*?[]", to)) or "-execdir" in args):
                at.append(lost)
            if name == "find":                              # what its {} is: where it starts, and the name it asks for
                starts, asked = list(itertools.takewhile(lambda a: a[:1] not in "-(!", args)), dict(zip(args, args[1:]))
                vals["{}"] = [os.path.join(d, asked.get("-name", asked.get("-iname", "*"))) for d in starts or ["."]]
            elif hits := [w for w in args if os.path.basename(w) in names]:
                vals["{}"] = hits                           # what an xargs after it is handed: its sources, with a -t DIR
            if name in COPIERS and "xargs" in command and all(a.startswith("-") or a == folder_named(args) for a in args):
                args += said(["{}"])
            cmds.append((name, args, argv[1:]))
        vals.update(loops)
    into, code = map(said, line.into)
    return cmds, [*into, *(w for w in code if os.path.isabs(plain_path(w)) or os.path.basename(w) in names)], at


def landed(name: str, args: list[str], typed: list[str], at: list[str], mine: Callable[[str], str], names: Iterable[str], home: str = "") -> str:
    """What a cp, install, rsync, ln or mv writes of the files one reader guards (`mine`: what it says of a path, "" for one it does not guard;
    `names`, their own names): its target (the folder an option names, else the last word), read from each folder of `at`; each source by its name
    in that folder; and what a source that is a folder holds of them. An mv of the folder those files are in (`home`) moves them."""
    folder = folder_named(args) if name != "rsync" else ""
    words = left = [i for i, a in enumerate(args) if not a.startswith("-") and a != folder]
    ends = [(folder, words)] if folder else []
    while left and not folder:
        *froms, last = left
        ends.append((args[last], froms) if froms else (".", words))
        left = froms if args[last - 1].startswith("-") and "=" not in args[last - 1] else []
    flat = name != "rsync" and any(re.fullmatch(r"-[A-Za-z]*T[A-Za-z]*|--no-t\S*" + r"|-[A-Za-z]*n[A-Za-z]*|--no-d\S*" * (name == "ln"), a) for a in args)
    shut = [g for g in names if name == "rsync" and any(fnmatch.fnmatchcase(g, os.path.basename(a.partition("=")[2] or a)) for a in args)]   # --exclude
    holds = {i: [(g, h) for g in names for h in dict.fromkeys(os.path.join(a, plain_path(args[i]), g) for a in at) if os.path.lexists(h)] for i in words}
    for to, froms in ends:
        for q in dict.fromkeys(os.path.join(a, plain_path(to)) for a in at):
            if hit := mine(q):
                return hit
            for i in froms:
                if hit := mine(into := os.path.join(q, own := os.path.basename(args[i].rstrip("/")))):
                    return hit
                tree = q if flat or own in ("", ".", "..") or name == "rsync" and args[i].endswith("/") else into       # where what it holds goes
                for g, held in holds[i]:
                    if hit := "" if g in shut else mine(os.path.join(tree, g)) or (mine(held) if name == "mv" else ""):
                        return hit
    *sources, last_ = [a for a in typed if not a.startswith("-")] or [""]
    if not home or not sources or folder or name == "mv":
        return ""
    return mine(q := os.path.join(home, plain_path(last_))) or next((hit for a in sources if (hit := mine(os.path.join(q, os.path.basename(a))))), "")


def named_in(word: str, at: Iterable[str], files: set[str]) -> str:
    """The name of the one of `files` a word is, as written or where its links lead, read from each folder of `at`; "" for none."""
    word = plain_path(word)
    return next((q.name for a in ([""] if os.path.isabs(word) else at) if (said := str(q := Path(a, word))) in files
                 or os.path.normpath(said) in files or leads(said) in files), "")


def placed(folder: Path, names: Iterable[str]) -> set[str]:
    """Each file of `names` in `folder`, by its path as written and by where that leads (named_in's `files`)."""
    return {q for n in names for q in (str(folder / n), leads(str(folder / n)))}


def restart_hit(tool: str, ti: dict[str, Any], private: Path, cwd: str = "") -> str | None:
    """Would this call restart yerkd, or write a file it reads only at start? -> what, else None. A shell command's write is
    read as own_gate_hit reads one; a relative word it writes is read against the private folder too, wherever it stands."""
    if tool in WRITE_TOOLS:
        hit = named_in(str(ti.get("file_path") or ti.get("notebook_path") or ""), [cwd], placed(private, RESTART_FILES))
        return f"a write to {hit}" if hit else None
    if tool != "Bash":
        return None
    line = line_of(command := str(ti.get("command") or ""))
    if any(restarts(argv) for argv in line.real) or any(RESTART_BASH.search(x) for x in line.runs):
        return "a restart of yerkd"       # what would really run: behind a wrapper, in a nested shell, by its full path
    if any(RESTART_BASH.search(norm) for _, _, norm in line.parts):
        return "a restart of yerkd"
    if not line.writes:
        return None
    targets = placed(private, RESTART_FILES)
    cmds, into, at = shown(command, cwd, RESTART_FILES, str(private))

    def start_file(word: str) -> str:
        return named_in(word, (*at, str(private)), targets)
    if hit := next((n for w in into if (n := start_file(w))), ""):
        return f"a write to {hit}"
    for name, args, typed in cmds:
        words = [a for a in args if not a.startswith("-")]
        hit = landed(name, args, typed, at, start_file, RESTART_FILES, str(private)) if name in COPIERS else ""
        if name in WRITERS or name in ("sed", "perl") and any(re.match(r"-[A-Za-z]*i|--in-place", a) for a in args):
            hit = hit or next((n for a in words if (n := start_file(a.removeprefix("of=") if name == "dd" else a))), "")
        elif name.startswith(INTERPRETERS) and WRITES_IN_CODE.search(code := " ".join(args)):
            hit = next((n for w in re.findall(r"[^\s'\"<>|;&=(),]+", code) if (n := start_file(w))), "")
        if hit:
            return f"a write to {hit}"
    return None


AHEAD_GRACE, AHEAD_MOST = 1, 60    # minutes after now's minute: one is a second rounded up, past an hour a plan (ahead)
AHEAD_READS = {"Bash": "command", "Write": "content", "Edit": "new_string", "mcp__yerk__remember": "text", "mcp__yerk__schedule": "what"}
CODE_FILES = (".py", ".js", ".ts", ".sh", ".json", ".toml", ".yaml", ".yml", ".css", ".html", ".sql", ".jsonl", ".csv")
_LINK = r"(?<!\S)\S+?://\S+"                          # \S+://\S+, read from a word's start in one step (a long word, no backtracking)
NOT_TEXT = re.compile(_LINK + r"|`[^`\n]*`")          # a link, an inline code span: blanked before a time is read
NOT_SHELL = re.compile(_LINK + r"|(?:^|(?<=[;&|(\s]))date[^\S\n][^\n]*", re.M)     # a link, and a shell line's words after `date `
_AP = r"(am|pm|a\.m\.|p\.m\.)(?![a-z])"
CLOCK_TIME = re.compile(r"(?:(?<=\d{4}-\d\d-\d\dT)|(?<![a-z0-9:./+-]))(\d{1,2})(?::([0-5]\d)(:[0-5]\d)?(?!\d|:\d|\.\d)(?: ?"
                        + _AP + r")?| ?" + _AP + ")", re.I)          # 11:40, 11:40:05, 11:40 AM, 11 AM; an ISO date's T reads as a space
SPAN = re.compile(r"\b(?:took|lasted|elapsed|duration|runtime|for|in)\b.{0,15}$", re.I)          # a length of time follows
ZONE = re.compile(r"[^\S\n]?(utc|gmt|z|pt|pst|pdt|mt|mst|mdt|ct|cst|cdt|bst|cet|cest|ist|jst|aest|[+-]\d\d:?\d\d)(?![a-z0-9])", re.I)
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
DAY = re.compile(r"(\d{4})-(\d\d)-(\d\d)|\b(" + "|".join(f"{m[:3]}(?:{m[3:]})?" for m in MONTHS) + r")\.?\s+(\d{1,2})\b", re.I)


def clock_minutes(text: str, now: datetime, shell: bool = False) -> list[int]:
    """Each clock time `text` writes for now's day, in order, as its minutes after now's minute (0 to 1439: one the clock has passed comes
    round). A time is H:MM or HH:MM, with :SS, with AM or PM, or H AM alone; an hour with no AM or PM is the nearer of h and h+12 to now. Left
    out: a link, a code span, a shell line's words after `date `, a length of time, one another zone or another day's date stands beside."""
    t = (NOT_SHELL if shell else NOT_TEXT).sub(lambda m: " " * len(m[0]), text)
    nowm, off, today = now.hour * 60 + now.minute, now.strftime("%z"), (now.year, now.month, now.day)
    own = {now.strftime("%Z").lower(), off, off[:3] + ":" + off[3:]}         # the room's own zone: its letters, its offset
    out: list[int] = []
    for m in CLOCK_TIME.finditer(t):
        h, mi, ap = int(m[1]), int(m[2] or 0), (m[4] or m[5] or "").lower().replace(".", "")
        if not (1 <= h <= 12 if ap else h <= 23) or m[3] and not h:
            continue                                                         # no clock's hour; 0:12:30 is a length of time
        before, after = t[max(0, m.start() - 25):m.start()].rsplit("\n", 1)[-1], t[m.end():m.end() + 15].split("\n", 1)[0]
        if SPAN.search(before[-23:]) or (z := ZONE.match(after)) and z[1].lower() not in own:
            continue
        if (d := next(reversed([*DAY.finditer(before)]), None) or next(DAY.finditer(after), None)) and today != (     # the nearest
                (int(d[1]), int(d[2]), int(d[3])) if d[1] else (now.year, [x[:3] for x in MONTHS].index(d[4][:3].lower()) + 1, int(d[5]))):
            continue                                                         # another day's: a plan, or the past
        hour = h % 12 + 12 * (ap == "pm") if ap else min(h, h + 12, key=lambda x: abs(x * 60 + mi - nowm)) if 1 <= h <= 11 else h
        out.append((hour * 60 + mi - nowm) % 1440)
    return out


def ahead(tool: str, ti: dict[str, Any], now: datetime) -> list[int]:
    """The minutes after now's minute of each clock time this call writes more than AHEAD_GRACE and at most AHEAD_MOST after it,
    [] for none: the clock note's check (daemon.pre_tool), never a refusal. A turn runs on past the `[clock]` line its message
    came with, so a time set down then as passed was guessed. `now`: the time in the room's own zone."""
    key = AHEAD_READS.get(tool)
    # only what the call writes, never a code file's: its times are literals
    if not key or tool in ("Write", "Edit") and str(ti.get("file_path") or "").lower().endswith(CODE_FILES):
        return []
    kept = set(clock_minutes(str(ti.get("old_string") or ""), now)) if tool == "Edit" else set()
    return [g for g in clock_minutes(str(ti.get(key) or ""), now, tool == "Bash") if AHEAD_GRACE < g <= AHEAD_MOST and g not in kept]


def own_gate_hit(tool: str, ti: dict[str, Any], folder: Path, cwd: str) -> str | None:
    """Would this call of a worker's write one of its own gate files (GATE_FILES in its folder)? -> the file's name, else None. The worker gate
    reads worker.json on every call, so a worker that rewrote it would set its own rules. A shell command counts when a write to the file is evident
    in its text (shown, landed); reading or naming it is free. The unit binds the same files read-only: that is the wall, this its plain line."""
    command = str(ti.get("command") or "")
    if tool not in WRITE_TOOLS and (tool != "Bash" or not line_of(command).writes):
        return None
    mine, at = placed(folder, GATE_FILES), [cwd]

    def gate_file(word: str) -> str:
        return named_in(word, (*at, str(folder)), mine)
    if tool in WRITE_TOOLS:
        return gate_file(str(ti.get("file_path") or ti.get("notebook_path") or "")) or None
    cmds, into, at = shown(command, cwd, GATE_FILES, str(folder))
    if hit := next((n for w in into if (n := gate_file(w))), ""):
        return hit
    for name, args, typed in cmds:
        words = [a for a in args if not a.startswith("-")]
        hit = landed(name, args, typed, at, gate_file, GATE_FILES, str(folder)) if name in COPIERS else ""
        if name in WRITERS or name in ("sed", "perl") and any(re.match(r"-[A-Za-z]*i|--in-place", a) for a in args):
            hit = hit or next((n for a in words if (n := gate_file(a.removeprefix("of=") if name == "dd" else a))), "")
        elif name.startswith(INTERPRETERS) and WRITES_IN_CODE.search(code := " ".join(args)):
            hit = next((n for w in re.findall(r"[^\s'\"<>|;&=(),]+", code) if (n := gate_file(w))), "")
        if hit:
            return hit
    return None


def people_hit(tool: str, ti: dict[str, Any], protected: dict[str, list[str]], cwd: str, own: Iterable[str] = ()) -> str | None:
    """Would this call write a room with people's own files (`protected`: each such room's paths by its name), which only Yerk's own tools
    change? -> that room's name, else None. Read as own_gate_hit reads a worker's gate file. A word is theirs when it is one of the paths or
    lies under one, as written or where its links lead. One of `own`, the calling room's, is never a hit. Reading any of it is free."""
    command = str(ti.get("command") or "")
    if tool not in WRITE_TOOLS and (tool != "Bash" or not line_of(command).writes):
        return None

    def forms(path: str) -> tuple[str, str]:
        return os.path.normpath(path), leads(path)
    theirs = dict[str, tuple[int, str]]()                   # each path of theirs in both forms: its place in the order, and its room
    for room, q in ((room, q) for room, paths in protected.items() for p in paths for q in forms(p)):
        theirs.setdefault(q, (len(theirs), room))           # one two rooms share is the first's
    mine, at = {q for p in own for q in forms(p)}, [cwd]
    most = max(map(len, (*theirs, *mine)), default=0)

    def whose(word: str) -> str:
        word = plain_path(word)
        for q in (q for a in (at[:1] if os.path.isabs(word) else at) for q in forms(os.path.join(a, word))) if word else ():
            over = [q, *(q[:m.start()] for m in re.finditer(os.sep, q[:most + 1]))]        # itself, and each folder over it no longer than theirs
            if mine.isdisjoint(over) and (room := min((theirs[x] for x in over if x in theirs), default=(0, ""))[1]):
                return room
        return ""
    if tool in WRITE_TOOLS:
        return whose(str(ti.get("file_path") or ti.get("notebook_path") or "")) or None
    names = {os.path.basename(q) for q in theirs}
    cmds, into, at = shown(command, cwd, names)
    for name, args, typed in cmds:
        words = [a for a in args if not a.startswith("-")]
        if name in COPIERS and (room := landed(name, args, typed, at, whose, names)):
            return room
        if name in (*WRITERS, "mkdir", "rmdir") or name in ("sed", "perl") and any(re.match(r"-[A-Za-z]*i|--in-place", a) for a in args):
            into += [a.removeprefix("of=") for a in words if name != "dd" or a.startswith("of=")]
        elif name.startswith(INTERPRETERS) and WRITES_IN_CODE.search(code := " ".join(args)):
            into += re.findall(r"[^\s'\"<>|;&=(),]+", code)
    return next((room for w in dict.fromkeys(into) if (room := whose(w))), None)


def folder_named(args: list[str]) -> str:
    """The folder a cp, mv, ln or install names before its sources (-t DIR, -vtDIR, --target-directory=DIR or a short form of
    that), "" when it names none."""
    for k, a in enumerate(args):
        if m := re.fullmatch(r"-[^-gmoSt]*t(.*)|--t[a-z-]*(?:=(.*))?", a):         # -g, -m, -o and -S take a value: a t in it is none
            return m[1] or m[2] or (args[k + 1] if k + 1 < len(args) else "")
    return ""


def room_named(value: str, rooms: dict[str, dict[str, Any]]) -> str | None:
    """The room a send's `room` names, else None: a room's name, or its channel in rooms.toml (`discord:<id>`), whole or
    the id alone (the day log's room id when rooms.toml sets no `id`). The gate's "other" and the send tool both read it."""
    if value in rooms:
        return value
    for name, conf in rooms.items():
        channel = str(conf.get("channel") or "")
        if value and value in (channel, channel.partition(":")[2]):
            return name
    return None


def machine_room(frm: str, to: str, rooms: dict[str, dict[str, Any]]) -> bool:
    """An owner room's send to the machine room (rooms.toml role = "machine") stays in the in-group: the owner, their
    agents and the daemon's own cards read it, and the `need` tool already reaches it with no word; so does its job booked
    or worker started there. A family room's send there, and any send, job or worker for any other room, still hold for the word."""
    return (str(rooms.get(to, {}).get("role") or "") == "machine"
            and str(rooms.get(frm, {}).get("privacy", "owner")) == "owner")


def acting(tool: str, ti: dict[str, Any]) -> str:
    """The short name of a call that acts on a browser's page (ACTING): its tool's own, with the action where the tool has several; "" for any other."""
    if (does := ACTING.get(tool)) is None:
        return ""
    action, own = str(ti.get("action") or ""), tool.rsplit("__", 1)[-1]
    return own if not does else f"{own} {action}".strip() if action in does else ""


def paged(tool: str, ti: dict[str, Any]) -> str:
    """The short name of any call of a browser that acting knows, a look, a script, a wait and the tabs too: each asks a page of it. "" for any other."""
    if tool.startswith("mcp__browser__browser_"):
        return acting(tool, ti) or tool.rsplit("__", 1)[-1]
    return f"browser {a}" if tool == "mcp__hands__browser" and re.fullmatch(r"[a-z]{1,20}", a := str(ti.get("action") or "")) else ""


def as_shell(tool: str, ti: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """A script job being booked (`schedule` add, kind "script") as the shell line it will run on its timer, with nobody there to ask:
    ("Bash", its `what` as the command), so what reads a command reads it before it is booked. Any other call as it came."""
    if tool == "mcp__yerk__schedule" and ti.get("action") == "add" and ti.get("kind") == "script":
        return "Bash", {"command": str(ti.get("what") or "")}
    return tool, ti


def external_hit(tool: str, ti: dict[str, Any], room: str, s: Settings,
                 rooms: dict[str, dict[str, Any]] | None = None, theirs: str = "") -> tuple[str, str, str] | None:
    """(rule, what in plain words, the call in one line) for an action named external, else None. With `rooms` a send names a room by its channel too. A
    rule for another room ("other") holds a call that names any room but its own; one an owner room dropped ("people") holds it toward a room with
    people or one it cannot name. `theirs`: the room with people whose own files the call writes, held as people-files when no other rule holds it."""
    # read by the shell's rules first: the standing word on jobs booked in another room covers no mail, text or payment in one
    if (line := as_shell(tool, ti))[0] != tool and (timed := external_hit(*line, room, s, rooms, theirs)):
        return timed[0], f"{timed[1]}, on a timer", timed[2]
    parts = shell(str(ti.get("command") or "")) if tool == "Bash" else []
    read = list(dict.fromkeys([norm for _, _, norm in parts] + (runs(str(ti.get("command") or "")) if tool == "Bash" else [])))   # as written, then as it would run
    for name, rule in s.external.items():
        if not re.search(rule.get("tool", r"^$"), tool):
            continue
        other = rule.get("room") in ("other", "people")
        to = room_named(str(ti.get("room") or room), rooms or {room: {}}) if other else None
        if other and to == room:                            # its own name or channel: never another room
            continue
        if other and to and machine_room(room, to, rooms or {}):   # the owner's own line to the machine room
            continue
        if rule.get("room") == "people" and to and str((rooms or {}).get(to, {}).get("privacy", "owner")) == "owner":
            continue                                       # another owner room: a room with people, or none named, still holds
        if rule.get("action") and not re.search(rule["action"], str(ti.get("action") or "")):
            continue                                       # an action rule holds only the action it names
        if rule.get("channel") and not re.search(rule["channel"], str(ti.get("channel") or "")):
            continue                                       # a channel rule only a call that names a channel it matches
        what = rule.get("what", name)
        if rule.get("command"):
            hit = next((norm for norm in read if re.search(rule["command"], norm)), None)
            if hit is None:
                continue
            return name, what, hit[:160]
        if ti.get("room"):
            what = f"{what} ({to or ti['room']})"
        elif rule.get("channel"):
            what = f"{what} (#{str(ti['channel']).strip().lstrip('#')})"
        return name, what, f"{tool} {str(ti)[:140]}"
    if theirs and "people-files" in s.external:
        what = s.external["people-files"].get("what", "people-files")
        return "people-files", f"{what} ({theirs})", str(ti.get("command") if tool == "Bash" else f"{tool} {ti}")[:160]
    return None


def call_key(tool: str, ti: dict[str, Any]) -> str:
    """A call as an approval matches it: a shell command as parsed (spacing and quoting normalised, its
    description left out), else the tool and its whole input."""
    if tool == "Bash":
        return " ; ".join(norm or seg for seg, _, norm in shell(str(ti.get("command") or "")))
    return f"{tool} {json.dumps(ti, sort_keys=True, ensure_ascii=False)}"


def bound_to(tool: str, cwd: str) -> str | None:
    """The folder an approval of this call holds in: a shell command's working folder (the same words push another repository
    from another), else None, any: a tool's input is its whole call (a text, an email with its files' whole paths and sha256,
    a delete of whole paths), so a session a /compact put back in its work folder is released (need 78 of 2026-11-09)."""
    return cwd if tool == "Bash" else None


def plain(tool: str, ti: dict[str, Any]) -> str:
    """A held call as a person reads it, for the card in a room with people: a shell command as call_key has it
    (the command is the content), a send's text (the card's first line names its room), any other input one per
    line with paths as their names; never the call's JSON, which stays in the ledger as the receipt."""
    if tool == "Bash":
        return call_key(tool, ti)
    return "\n".join(str(v) if k == "text" else f"{k}: {words.no_paths(str(v))}" for k, v in ti.items()
                     if k != "room" and v not in ("", None))


SHOW = 1500        # the most of a held call's exact text one message shows; longer goes as a file (the daemon)


def held(what: str, call: str, word: str, exact: str = "", go: bool = False, cut: float | None = None,
         late: str = "") -> tuple[str, str]:
    """(for the model, for the room). The room sees the exact text the word would release, the call as the approval matches it (call_key), so nobody
    is asked for a yes on words they have not read: inline when it fits one message, else as a file; a room with people sees its content in plain
    words. `go`: a go-ahead may release it. `cut`: a restart cut this same call. `late`: one shown before, past the window."""
    first = [x for x in (words.HELD_AGAIN.format(time=words.day_clock(cut)) if cut is not None else "", late) if x]
    line = f"{words.WORKING} {''.join(x + chr(10) for x in first)}{words.HELD.format(what=what, word=word)}"
    if exact:
        shown = exact.replace("```", "``​`")            # a fence inside the text cannot close the block
        line += f"\n```\n{shown}\n```" if len(exact) <= SHOW else f"\n{words.HELD_ATTACHED}"
    also = ' (or, as the next new message the owner sends, a plain go-ahead: "send it", "go")' if go else ""
    return (f"{''.join(x + '. ' for x in first)}Held: {what} (`{call}`) is an external action and runs only after the owner says `{word}`{also} in this "
            "room. The room has been shown its exact text; do not repeat it. Finish what needs no such word and try no second external action "
            "yet, then end the turn with one short line that says what waits, and try the same action again once the word is said.", line)


def refused(what: str, why: str) -> tuple[str, str]:
    return (f"Refused: {what} would restart Yerk AI, and {why}. The room has been told; do not repeat it, and "
            "do not try another way to change or restart it in this turn.",
            f"{words.NOT_DONE} {words.REFUSED.format(what=what, why=why)}")


# need 224: what a slipped key leaves at a word's end, no space before it: every mark a keyboard types (the keys round Enter: a
# backslash, a bracket, a quote) and the three a phone writes its own way. Never a question mark: it asks, so its word waits
SLIPPED = "!\"#$%&'()*+,-./:;<=>@[\\]^_`{|}~…’”"


def opens(text: str, *wanted: str) -> str:
    """Which of `wanted` a message opens with, else "": its first word, case aside, a sentence's marks before it dropped as they were, and
    after it nothing or only the marks a slipped key leaves (SLIPPED: "approve\\", "approve]'"). One whose end asks ("approve?", "approve?\\")
    is none, no other mark before it is dropped (a quoted "approve" is talk about the word), and an empty word is said by no message."""
    head = text.strip().casefold().split(None, 1)
    first = head[0].lstrip(".,!:;") if head else ""
    return next((w for w in wanted if w and first.startswith(k := w.casefold()) and not first[len(k):].strip(SLIPPED)), "")


def is_word(prompt: str, sender: str, s: Settings) -> bool:
    """The owner's word alone or as the first word ("approve", "Approve.", "approve the post, go"), never inside
    a sentence ("I approve", "don't approve"): a reply that leads with the word and carries a remark counts, and so does
    the word with a slipped key at its end (opens)."""
    return sender in s.approvers and bool(opens(prompt, s.word))


class Go(NamedTuple):
    """What a plain go-ahead says beside its yes: the `kind` it names ("text", "email", "" for neither) and whom it is for, one of HIM, a word
    that is to be the name of the call's own person, or "" for nobody named."""
    kind: str
    whom: str


def go(prompt: str, s: Settings | None = None) -> Go | None:
    """A plain go-ahead, the whole message ("Yes, send.", "send it 👍", "send it to dana"), no mark but GO_MARKS': never a question, a doubt, a remark, a
    condition or a no in any spelling ("don’t send'em yet": an apostrophe stays inside its word). With `s` the owner's own fillers are left out first, and
    the approval word alone is one too: it approves what was just shown."""
    text = prompt.strip().lower().replace("’", "'")
    said = [w for w in re.findall(r"[\w']+", text) if not s or w not in s.fillers] if GO_MARKS.fullmatch(text) else []
    if s and said == [s.word]:
        return Go("", "")
    if (m := GO_AHEAD.fullmatch(" ".join(said))) is None:
        return None
    way = m["mail"] or m["way"] or ""
    return Go("email" if way.endswith("mail") else "text" if way == "text" else "", m["to"] or m["whom"] or "")


def is_go(prompt: str, sender: str, s: Settings) -> bool:
    """An approver's plain go-ahead (go) where [gates] go_ahead names a rule it may release."""
    return sender in s.approvers and bool(s.go_ahead) and go(prompt, s) is not None


@one_call()
def worker_check(payload: dict[str, Any], folder: Path, spec: dict[str, Any]) -> dict[str, Any]:
    """A worker's PreToolUse (workers.py writes the hook): the room's gates on what it would run, with deletes held to the worker's own folder or
    its ground. A worker has nobody to say the word, so what a room's gate holds is refused here: an external action, a write to Yerk AI's config,
    its own gate files or a room with people's files, a tool it was not given and a call that carries the owner's word (`confirmed`)."""
    g = dict(spec.get("gate") or {})
    s = Settings(trash=tuple(g.get("trash") or find_trash()),
                 external={str(k): dict(v) for k, v in dict(g.get("external") or EXTERNAL).items()})
    tool, ti = str(payload.get("tool_name") or ""), dict(payload.get("tool_input") or {})
    stands = str(spec.get("ground") or folder)
    v, cwd = None, str(payload.get("cwd") or stands)
    if (name := own_gate_hit(tool, ti, folder, cwd)):
        v = Verdict("worker", "deny", f"Refused: {name} is this worker's own gate file, written by the daemon, and a worker never "
                                      "changes it. Read it if you need it; write your own files beside it.")
    if v is None and "people-files" in s.external and (
            theirs := people_hit(tool, ti, dict(g.get("people_paths") or {}), cwd)):
        v = Verdict("people-files", "deny", words.PEOPLE_FILES.format(room=theirs))
    if v is None and (seen := walled_hit(tool, ti, spec, cwd)):
        v = Verdict("worker", "deny", f"Refused: {seen} holds this worker's login or its processes' environment, and a worker "
                                      "from a room with people never reads it. Go on with the brief without it.")
    if v is None and tool == "Bash":
        # on the workers' disk a plain delete goes to its ground's own .trash, never the owner's: it stays on that disk
        v = check_shell(str(ti.get("command") or ""), cwd, s, root=stands, work_trash=bool(spec.get("ground")))
        if v and v.new_input is not None:
            v.new_input = {**ti, **v.new_input}
    if v is None and (what := restart_hit(tool, ti, Path(str(g.get("private") or "/nonexistent")), cwd)):
        v = Verdict("restart", "deny", f"Refused: {what} would change or restart Yerk AI, and a worker never does "
                                       "that. Say in your report what should change; the owner does it.")
    if v is None and (hit := external_hit(tool, ti, str(spec.get("room") or ""), s)):
        _, what, call = hit
        v = Verdict("approval", "deny", f"Refused: {what} (`{call}`) is an external action, and a worker never "
                                        "takes one. Put it in your report as a draft; the owner decides.")
    if v is None and tool.startswith("mcp__") and not given(tool, spec):
        v = Verdict("worker", "deny", f"Refused: {tool} is not one of this worker's tools. Say in your report what it would "
                                      "have done; the room has its own tools.")
    if v is None and tool.startswith("mcp__") and str(ti.get("confirmed", "")).lower() not in ("", "false", "none", "0"):
        v = Verdict("approval", "deny", f"Refused: {tool} with confirmed acts on the owner's word, and a worker has nobody to "
                                        "give it. Leave that step ready and say in your report what waits for the word; the "
                                        "room does it once the owner says it.")
    return v.output() if v else {}


FILE_TOOLS = ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "Glob", "Grep")   # each names its path in one of PATH_KEYS
PATH_KEYS = ("file_path", "notebook_path", "path")


def walled_hit(tool: str, ti: dict[str, Any], spec: dict[str, Any], cwd: str) -> str:
    """A people room's worker's file tool call (its spec says `people`) on its account's token file, a search over a folder
    holding it, or anything under /proc or /sys, where its own process's environment holds the token: the path as given, else
    "". Its shell is the sandbox's to fence (workers.walled_shell)."""
    if not spec.get("people") or tool not in FILE_TOOLS:
        return ""
    token = os.path.realpath(str(spec["token_file"])) if spec.get("token_file") else ""
    for raw in (str(ti.get(k) or "") for k in PATH_KEYS):
        at = os.path.join(cwd, os.path.expanduser(raw)) if raw else ""
        for p in (os.path.abspath(at), os.path.realpath(at)) if at else ():
            if p == token or p in ("/proc", "/sys") or p.startswith(("/proc/", "/sys/")) or token and tool == "Grep" and token.startswith(p.rstrip("/") + "/"):
                return raw
    return ""


def given(tool: str, spec: dict[str, Any]) -> bool:
    """Is this MCP tool one the daemon gave the worker (workers.py): the Yerk AI tool every worker has (ALWAYS), a read-only
    one from [workers] yerk_tools, or an add-on tool of its room's from the start's `addons` (a server's whole name gives
    each of its tools)?"""
    if tool.startswith("mcp__yerk__"):
        return tool.removeprefix("mcp__yerk__") in (*ALWAYS, *(spec.get("yerk_tools") or []))
    return any(tool == g or tool.startswith(f"{g}__") for g in (spec.get("addon_tools") or []))


def worker_hook(folder: Path) -> int:
    """`python -m yerk_ai.gates worker-hook FOLDER`: the hook's payload on stdin, the answer on stdout.
    A call it cannot read is refused: a gate that fails open is no gate."""
    try:
        out = worker_check(json.loads(sys.stdin.read() or "{}"), folder, json.loads((folder / "worker.json").read_text()))
    except Exception as e:  # noqa: BLE001  fail closed on anything
        out = Verdict("worker", "deny", f"Refused: the worker gate could not read this call ({type(e).__name__}). "
                                        "Try it again in a plainer form.").output()
    if out:
        print(json.dumps(out))
    return 0


def rebuild_running(proc: Path = Path("/proc")) -> bool:
    """A full memory index rebuild (`yerk_ai.memindex --rebuild`, `yerk-index --rebuild`) is running."""
    try:
        for d in proc.iterdir():
            if not d.name.isdigit():
                continue
            try:
                argv = (d / "cmdline").read_bytes().split(b"\0")
            except OSError:
                continue
            if b"--rebuild" in argv and any(b"memindex" in a or b"yerk-index" in a for a in argv):
                return True
    except OSError:
        return False
    return False


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "worker-hook":
        sys.exit(worker_hook(Path(sys.argv[2])))
    print("usage: python -m yerk_ai.gates worker-hook FOLDER (a worker's PreToolUse hook)", file=sys.stderr)
    sys.exit(2)
