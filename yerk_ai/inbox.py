"""The owner's recent texts, kept as a copy on the box so a room asked whether someone has texted answers even while the
owner's Mac is asleep.

The Mac sleeps on battery with the lid shut, by the owner's own rule, and ssh to it dies with it; a read of the owner's Messages
then times out, as it did the night a room was asked whether a text had come in and could not say. Nothing here keeps the
Mac awake or wakes it. A light check (daemon.refresh_inbox) reads the newest texts over ssh whenever the Mac answers, its
own short wakes included (a shut Mac still wakes itself for a minute or two to take an iMessage, and ssh answers while it
is up), and copies them to a private file under the state folder, kept 0600 like the rest of it. The `texts` tool reads
that copy: with the Mac awake it refreshes the copy first and answers live; with the Mac asleep it answers from the last
copy and says that copy's time, so a stale answer is never passed off as a fresh one.

The read is a read-only sqlite of ~/Library/Messages/chat.db over plain ssh (no Messages grant needed, unlike the send in
texts.py, only a Mac whose ssh login can read that file): the newest rows of `message` joined to `handle`, fields split on
US (0x1f) and rows on RS (0x1e), so a text carrying newlines or tabs survives the split. A row whose text column is
blank, as Messages leaves many the owner sent, brings its attributedBody as hex, the rich copy that holds its words, read
here as the import reads it (sources.body_of); one with no words there either says why in `blank`, so a room never takes
a blank for what was said. The command is bash on the Mac's stdin, as the mac tool runs one, so nothing of it rides the
ssh command line. ssh fails fast when the Mac is asleep (exit 255 or a timeout) and nothing here is retried, so the check
costs a shut Mac one refused connection and no more.

The newest texts of everyone together are one list, so one busy thread fills it and another person's text of an hour
before is out of it. A read narrowed to one person (person, by their number or address) and to a time (moment, `since`
and `until`) is therefore made on the Mac itself, the same query with its WHERE (where), never cut out of the list of
everyone's; only with the Mac away is it cut out of the copy (kept), and stops then says where the copy ends, so a
copy too short to hold a person's text is never read as that person not having written.
"""
from __future__ import annotations

import contextlib
import json
import math
import subprocess
import time
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any, Callable

from . import words
from .config import write_private
from .sources import body_of
from .texts import same

FOLDER = "texts"                 # <state>/texts/, 0700 like the rest of the state folder
FILE = "inbox.json"              # the copy: {"at": epoch copied, "host", "messages": newest first}
DB = "Library/Messages/chat.db"  # under the Mac's home
LIMIT = 40                       # messages copied, newest first
SHOW = 12                        # messages a read returns by default (the room asks for more up to LIMIT)
TEXT_MAX = 2000                  # characters kept per message, so one long text cannot bloat the copy
CONNECT = 8                      # ssh ConnectTimeout: a shut Mac refuses fast
READ_TIMEOUT = 25.0              # the whole read's wall clock, the connect included
POLL = 120.0                     # seconds between the daemon's light checks (CONF poll_seconds)
APPLE = 978307200                # seconds from the Unix epoch to Apple's (2001-01-01)
US, RS = "\x1f", "\x1e"          # the field and row separators sqlite writes between values and rows
FILE_MARK = "\ufffc"             # where a picture or a file sits in a message's words, the whole of one with no words
ENDS = 7                         # digits two spellings of one number share at their end (one with its country code, one without)
MARKS = "+- ()."                 # what a number is written with beside its digits, dropped before two are compared
# a message's time as an epoch in seconds: Messages keeps nanoseconds since 2001, its older rows seconds
WHEN = f"CASE WHEN m.date > 1000000000000 THEN m.date/1000000000 ELSE m.date END + {APPLE}"
# a text of the owner's own that Messages files under no handle, as it does some: found by its one-to-one chat, whose
# identifier is the other person's number or address (a group chat's style is 43, as sources.texts reads it)
MINE = ("(m.is_from_me = 1 AND m.ROWID IN (SELECT j.message_id FROM chat_message_join j JOIN chat c ON c.ROWID = j.chat_id "
        "WHERE c.style <> 43 AND {theirs}))")

# newest LIMIT messages: when (seconds, both the nanosecond and the older second form handled), from the owner or not, who
# (the other party's number or address, "" for the owner's own line), the text, and the attributedBody as hex when the
# text is blank (its words are there), else "".
Run = Callable[[list[str], bytes, float], "tuple[int | None, bytes, bool]"]


def person(who: str) -> str:
    """One person as a narrowed read looks them up (texts.same): a phone number by its digits, an email address
    lowercased; "" for anything else, a name or more than one person."""
    key = same(who)
    return key if "@" in key or key.isascii() else ""


def moment(value: Any, tz: tzinfo) -> float:
    """A time a room names, as an epoch: a message's own `at`, or a date and time ("2026-03-09 14:30", any ISO form),
    read in `tz` when it carries no offset of its own; 0.0 for none given, a 0 too. ValueError for anything else."""
    v = str(value if value is not None else "").strip()
    if not v:
        return 0.0
    with contextlib.suppress(ValueError):
        if (t := float(v)) == 0 or (math.isfinite(t) and t >= APPLE):   # an epoch: no text is older than Messages' own year
            return abs(t)
    dt = datetime.fromisoformat(v if "T" in v else v.replace(" ", "T", 1))
    return (dt if dt.tzinfo else dt.replace(tzinfo=tz)).timestamp()


def is_from(key: str, who: str) -> bool:
    """Whether a text's `who` is the person `key` (person) names, as where says it in SQL: an address the same whatever
    its case; a number by its digits, the same or, both ENDS digits or longer, one the end of the other, so a number
    written without its country code finds the thread Messages keeps under the whole one."""
    if "@" in key:
        return who.strip().lower() == key
    h = who.translate(str.maketrans("", "", MARKS))
    return h == key or (min(len(h), len(key)) >= ENDS and (h.endswith(key) or key.endswith(h)))


def theirs(col: str, who: str) -> str:
    """SQL for whether `col`, a handle's id or a one-to-one chat's identifier, is the person `who` (person's key), as
    is_from compares the two. Nothing a room wrote rides the line as it wrote it: a number is its digits, an address
    its bytes as a hex literal, so no quote reaches sqlite or the Mac's shell. ValueError for a key that is neither."""
    if "@" in who:
        return f"lower({col}) = CAST(X'{who.encode().hex()}' AS TEXT)"
    if not who.isascii() or not who.isdigit():
        raise ValueError(who)
    h, n = col, len(who)
    for mark in MARKS:
        h = f"replace({h}, '{mark}', '')"
    ends = f" OR (length({h}) >= {ENDS} AND (substr({h}, -{n}) = '{who}' OR substr('{who}', -length({h})) = {h}))"
    return f"({h} = '{who}'{ends if n >= ENDS else ''})"


def where(who: str = "", since: float = 0.0, until: float = 0.0) -> str:
    """The query's WHERE for a narrowed read, "" for none: `who` (person's key) by the text's handle (theirs), or, for
    one of the owner's own with no handle, by its one-to-one chat (MINE); `since` and `until` (epochs, 0 for none) both
    ends in, each a whole number."""
    conds = [f"({theirs('h.id', who)} OR {MINE.format(theirs=theirs('c.chat_identifier', who))})"] if who else []
    conds += [f"{WHEN} >= {math.floor(since)}"] if since else []
    conds += [f"{WHEN} <= {math.floor(until)}"] if until else []
    return "WHERE " + " AND ".join(conds) + " " if conds else ""


def script(limit: int = LIMIT, who: str = "", since: float = 0.0, until: float = 0.0) -> str:
    """The bash line run on the Mac's stdin: a read-only sqlite of the newest `limit` messages, of those where names
    when the read is narrowed, fields on US and rows on RS. bash, so $'\\x1f', $'\\x1e' and $HOME all hold whatever the
    login shell is."""
    sql = ("SELECT {when}, "
           "m.is_from_me, COALESCE(h.id, ''), COALESCE(m.text, ''), "
           "CASE WHEN COALESCE(m.text, '') = '' THEN COALESCE(hex(m.attributedBody), '') ELSE '' END "
           "FROM message m LEFT JOIN handle h ON m.handle_id = h.ROWID {where}"
           "ORDER BY m.date DESC LIMIT {limit};").format(when=WHEN, where=where(who, since, until), limit=int(limit))
    return f"sqlite3 -readonly -separator $'\\x1f' -newline $'\\x1e' \"$HOME/{DB}\" \"{sql}\"\n"


def argv(host: str) -> list[str]:
    """ssh to `host`, bash reading the script from stdin (MAC_SSH in channels/page.py, the mac tool's own way)."""
    return ["ssh", "-T", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={CONNECT}", host, "/bin/bash", "-s"]


def _run(cmd: list[str], stdin: bytes, timeout: float) -> tuple[int | None, bytes, bool]:
    """(exit code, stdout, timed out): None for the code on a timeout, 255 on an OSError (ssh not found and the like)."""
    try:
        p = subprocess.run(cmd, input=stdin, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout, False
    except subprocess.TimeoutExpired:
        return None, b"", True
    except OSError:
        return 255, b"", False


def said(text: str, blob: str) -> tuple[str, str]:
    """A message's words and, when it has none, why (words.TEXTS_BLANK): its text column; else, that column blank, the words
    its attributedBody holds (`blob`, as hex); else "" and the reason: a picture or a file alone, a rich copy that could not
    be read, or no words stored at all."""
    body: str | None = None
    if text.replace(FILE_MARK, "").strip():
        return text, ""
    if blob := blob.strip():
        with contextlib.suppress(ValueError):
            body = body_of(bytes.fromhex(blob))
        if body is not None and body.replace(FILE_MARK, "").strip():
            return body, ""
    why = "file" if FILE_MARK in text + (body or "") else "unread" if blob and body is None else "none"
    return "", words.TEXTS_BLANK[why]


def parse(out: str) -> list[dict[str, Any]]:
    """The sqlite output as a list of messages, newest first: each row split on US into when, from_me, who, text and the
    attributedBody's hex, the last (hex has no US), so a text carrying one keeps it; the words by said, and `blank` with
    why on a message that has none."""
    msgs: list[dict[str, Any]] = []
    for row in out.split(RS):
        if not row.strip("\n"):
            continue
        cols = row.split(US)
        if len(cols) < 5:
            continue
        when, from_me, who, (text, blank) = cols[0], cols[1], cols[2], said(US.join(cols[3:-1]), cols[-1])
        try:
            at = float(when)
        except ValueError:
            continue
        msgs.append({"at": at, "from_me": from_me.strip() == "1", "who": who.strip(),
                     "text": text.strip("\n")[:TEXT_MAX], **({"blank": blank} if blank else {})})
    return msgs


def read(host: str, *, limit: int = LIMIT, who: str = "", since: float = 0.0, until: float = 0.0,
         run: Run | None = None) -> dict[str, Any]:
    """The newest texts off the Mac now, of one person (`who`, person's key) or of a time (`since`, `until`) when the
    read is narrowed: {"ok": True, "messages": [...]}; else {"ok": False, "asleep": True} when ssh could not reach it
    (asleep, away or refusing the key), or {"ok": False, "asleep": False, "error"} when it answered but the read failed
    (the login cannot read the database, or it was locked)."""
    if not host:
        return {"ok": False, "asleep": True}
    code, out, timed = (run or _run)(argv(host), script(limit, who, since, until).encode(), READ_TIMEOUT)
    if timed or code is None or code == 255:
        return {"ok": False, "asleep": True}
    if code != 0:
        return {"ok": False, "asleep": False, "error": (out.decode("utf-8", "replace").strip() or f"exit {code}")[:200]}
    return {"ok": True, "messages": parse(out.decode("utf-8", "replace"))}


def path(state: Path) -> Path:
    return state / FOLDER / FILE


def write_copy(state: Path, host: str, messages: list[dict[str, Any]], at: float | None = None) -> dict[str, Any]:
    """The copy written 0600 under <state>/texts/, its parent 0700; returns what was written."""
    data = {"at": at if at is not None else time.time(), "host": host, "messages": messages}
    p = path(state)
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_private(p, json.dumps(data))
    return data


def read_copy(state: Path) -> dict[str, Any] | None:
    """The last copy, or None when there is none yet or it cannot be read."""
    try:
        got = json.loads(path(state).read_text())
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and isinstance(got.get("messages"), list) else None


def kept(messages: list[dict[str, Any]], who: str = "", since: float = 0.0, until: float = 0.0) -> list[dict[str, Any]]:
    """The copy's messages a narrowed read keeps, as where keeps them on the Mac: `who`'s, from `since` on, up to
    `until`. The copy holds no chat, so one of the owner's own that carries no `who` is in no person's cut of it."""
    return [m for m in messages if (not who or is_from(who, str(m.get("who") or "")))
            and (not since or float(m.get("at") or 0.0) >= math.floor(since))
            and (not until or float(m.get("at") or 0.0) <= math.floor(until))]


def stops(messages: list[dict[str, Any]], since: float = 0.0) -> float:
    """When the copy's oldest text is from, where the copy may end short of a narrowed read; 0.0 where it cannot: a
    copy under LIMIT is every text the Mac had, and one whose oldest is no later than `since` holds all from then on."""
    oldest = float(messages[-1].get("at") or 0.0) if len(messages) >= LIMIT else 0.0
    return oldest if oldest and (not since or math.floor(since) < oldest) else 0.0


def refresh(state: Path, host: str, *, run: Run | None = None) -> dict[str, Any] | None:
    """Read the Mac if it answers and copy the newest texts to the box; returns the copy, or None when the Mac did not
    answer or the read failed, so the last copy stands. Nothing is written on a failed read."""
    if not host:
        return None
    r = read(host, run=run)
    return write_copy(state, host, r["messages"]) if r.get("ok") else None
