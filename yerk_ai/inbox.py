"""The owner's recent texts, kept as a copy on the box so a room asked whether someone has texted answers even while the owner's Mac is asleep.

- The Mac sleeps on battery with the lid shut, by the owner's own rule, and nothing here keeps it awake or wakes it. A light check
  (daemon.refresh_inbox) reads the newest texts over ssh whenever the Mac answers and copies them to a private file (0600) under the state folder.
- The `texts` tool reads that copy: with the Mac awake it refreshes it first; asleep, it answers from the last copy and says that copy's time, so a
  stale answer is never passed off as a fresh one. ssh fails fast (exit 255 or a timeout) and nothing is retried.
- The read is a read-only sqlite of ~/Library/Messages/chat.db over plain ssh, bash on the Mac's stdin, fields split on US (0x1f) and rows on RS
  (0x1e), so a text carrying newlines or tabs survives. A row whose text column is blank brings its attributedBody, read as the import reads it
  (sources.body_of); one with no words there either says why in `blank`, so a room never takes a blank for what was said.
- One busy thread fills the list of everyone's newest, so a read narrowed to a person or a time is made on the Mac itself (where), never cut out of
  that list; with the Mac away it is cut out of the copy (kept), and stops then says where the copy ends.
- A picture, a voice message or another file in a text is named beside it (filed), and copied whole off the Mac when a room asks for it (save)."""
from __future__ import annotations

import contextlib
import json
import math
import mimetypes
import os
import re
import subprocess
import time
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any, Callable

from . import nolink, words
from .config import kept_json, write_private
from .sources import body_of
from .texts import same
from .watch import MOST_BYTES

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
# a file in a text, and a message's files, "" for none: its row, size, type (Apple's own name for it where Messages has no other, as for a voice
# message) and name, the last two as hex since whoever sent it picks them; one that Messages hides is left out, as by the import (sources.texts)
FILE_ROW = ("a.ROWID || ',' || COALESCE(a.total_bytes, 0) || ',' || hex(COALESCE(NULLIF(a.mime_type, ''), a.uti, '')) || ',' || "
            "hex(COALESCE(NULLIF(a.transfer_name, ''), a.filename, ''))")
FILES = (f"COALESCE((SELECT group_concat({FILE_ROW}, ';') FROM message_attachment_join j JOIN attachment a ON a.ROWID = j.attachment_id "
         "AND j.message_id = m.ROWID AND COALESCE(a.hide_attachment, 0) = 0), '')")
PAYLOAD = ".pluginPayloadAttachment"     # a link preview's own file, which nobody sent
HEIC = (".heic", ".heif", "/heic", "/heif")      # an iPhone's picture, by name or type: Read opens none, so it comes as a JPEG the Mac makes of it
COPY_TIMEOUT = 600.0                     # one file's copy, wall clock; a Mac gone quiet under it is given up after half a minute (QUIET)
QUIET = ("-o", "ServerAliveInterval=10")

# newest LIMIT messages: when (seconds, both the nanosecond and the older second form handled), from the owner or not, who
# (the other party's number or address, "" for the owner's own line), the text, the attributedBody as hex when the text is
# blank (its words are there), else "", and its files (FILES).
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
           "CASE WHEN COALESCE(m.text, '') = '' THEN COALESCE(hex(m.attributedBody), '') ELSE '' END, {files} "
           "FROM message m LEFT JOIN handle h ON m.handle_id = h.ROWID {where}"
           "ORDER BY m.date DESC LIMIT {limit};").format(when=WHEN, files=FILES, where=where(who, since, until), limit=int(limit))
    return sqlite(sql)


def sqlite(sql: str) -> str:
    """The bash line that reads `sql` off the Mac's Messages, read only."""
    return f"sqlite3 -readonly -separator $'\\x1f' -newline $'\\x1e' \"$HOME/{DB}\" \"{sql}\"\n"


def argv(host: str, *more: str) -> list[str]:
    """ssh to `host`, bash reading the script from stdin (MAC_SSH in channels/page.py, the mac tool's own way)."""
    return ["ssh", "-T", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={CONNECT}", *more, host, "/bin/bash", "-s"]


def _run(cmd: list[str], stdin: bytes, timeout: float) -> tuple[int | None, bytes, bool]:
    """(exit code, stdout, timed out): None for the code on a timeout, 255 on an OSError (ssh not found and the like)."""
    try:
        p = subprocess.run(cmd, input=stdin, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout, False
    except subprocess.TimeoutExpired:
        return None, b"", True
    except OSError:
        return 255, b"", False


def filed(col: str) -> list[dict[str, Any]]:
    """The files of a text off FILES, in the order Messages took them: each its `id` (what save takes), name, type and size in bytes."""
    out = list[dict[str, Any]]()
    for row in col.split(";"):
        with contextlib.suppress(ValueError):                    # no file, or a row that is not one: the text is read all the same
            n, size, kind, name = row.split(",")
            kind, name = (bytes.fromhex(x).decode("utf-8", "replace").strip() for x in (kind, name))
            if not (name := Path(name).name or "file").endswith(PAYLOAD):
                kind = kind if "/" in kind else mimetypes.guess_type(name)[0] or kind or "application/octet-stream"
                out.append({"id": int(n), "name": name, "type": kind, "size": int(size)})
    return sorted(out, key=lambda f: int(f["id"]))


def said(text: str, blob: str, files: bool = False) -> tuple[str, str]:
    """A message's words and, when it has none, why (words.TEXTS_BLANK): its text column; else, that column blank, the words
    its attributedBody holds (`blob`, as hex); else "" and the reason: a picture or a file alone (`files`: it carries one), a rich
    copy that could not be read, or no words stored at all."""
    body: str | None = None
    if text.replace(FILE_MARK, "").strip():
        return text, ""
    if blob := blob.strip():
        with contextlib.suppress(ValueError):
            body = body_of(bytes.fromhex(blob))
        if body is not None and body.replace(FILE_MARK, "").strip():
            return body, ""
    why = "file" if FILE_MARK in text + (body or "") else "unread" if blob and body is None else "file" if files else "none"
    return "", words.TEXTS_BLANK[why]


def parse(out: str) -> list[dict[str, Any]]:
    """The sqlite output as a list of messages, newest first: each row split on US into when, from_me, who, text, the
    attributedBody's hex and the files, the last two with no US in them, so a text carrying one keeps it; the words by said,
    `blank` with why on a message that has none, and `files` (filed) on one that carries any."""
    msgs: list[dict[str, Any]] = []
    for row in out.split(RS):
        if not row.strip("\n"):
            continue
        cols = row.split(US)
        if len(cols) < 6:
            continue
        when, from_me, who, files = cols[0], cols[1], cols[2], filed(cols[-1])
        text, blank = said(US.join(cols[3:-2]), cols[-2], bool(files))
        try:
            at = float(when)
        except ValueError:
            continue
        msgs.append({"at": at, "from_me": from_me.strip() == "1", "who": who.strip(),
                     "text": text.strip("\n")[:TEXT_MAX], **({"blank": blank} if blank else {}), **({"files": files} if files else {})})
    return msgs


def ask(host: str, line: str, run: Run | None = None) -> dict[str, Any]:
    """What `line` (sqlite) reads off the Mac: {"ok": True, "out"}, or the failure as read says it."""
    code, out, timed = (run or _run)(argv(host), line.encode(), READ_TIMEOUT)
    if timed or code is None or code == 255:
        return {"ok": False, "asleep": True}
    said = out.decode("utf-8", "replace")
    return {"ok": True, "out": said} if code == 0 else {"ok": False, "asleep": False, "error": (said.strip() or f"exit {code}")[:200]}


def read(host: str, *, limit: int = LIMIT, who: str = "", since: float = 0.0, until: float = 0.0,
         run: Run | None = None) -> dict[str, Any]:
    """The newest texts off the Mac now, narrowed to one person (`who`, person's key) or a time (`since`, `until`): {"ok": True,
    "messages": [...]}; {"ok": False, "asleep": True} when ssh could not reach it (asleep, away or refusing the key); {"ok": False,
    "asleep": False, "error"} when it answered but the read failed (the login cannot read the database, or it was locked)."""
    if not host:
        return {"ok": False, "asleep": True}
    got = ask(host, script(limit, who, since, until), run)
    return {"ok": True, "messages": parse(got["out"])} if got["ok"] else got


def copied(n: int, jpeg: bool) -> str:
    """The bash that writes the file `n` of a text whole to stdout, its size to stderr, with no name its sender picked in it: the path is read there,
    from Messages' own row. It exits by words.TEXTS_FILE: 3 outside Messages' own folder or a link, 4 not on the Mac, 5 no JPEG (`jpeg`) made of it, 6
    past MOST_BYTES. Nothing of Messages is written: the JPEG is made in a folder of its own, gone as the copy ends."""
    made = ("t=$(mktemp -d) || exit 5\ntrap 'rm -rf \"$t\"' EXIT\n"
            'sips -s format jpeg -s formatOptions 90 "$p" --out "$t/p.jpg" >/dev/null 2>&1 || exit 5\np="$t/p.jpg"\n') if jpeg else ""
    return (f'p=$(sqlite3 -readonly "$HOME/{DB}" "SELECT filename FROM attachment WHERE ROWID = {int(n)};") || exit 1\n'
            'case "$p" in "") exit 4;; "~/"*) p="$HOME/${p:2}";; esac\n'
            'case "$p" in */../*) exit 3;; "$HOME/Library/Messages/Attachments/"*) ;; *) exit 3;; esac\n'
            f'[ ! -L "$p" ] || exit 3\n[ -f "$p" ] || exit 4\n{made}'
            f'n=$(($(wc -c <"$p"))); [ "$n" -le {MOST_BYTES} ] || exit 6\necho "$n" >&2; cat "$p"\n')


def bring(host: str, f: dict[str, Any], root: Path) -> str:
    """The file `f` (filed) copied off the Mac into `root`'s work/inbox/text-<id>/, its path and what it is there then in `f`: "" once every byte of it
    is, else why not, and nothing of it kept."""
    from .channels.discord import safe_name                      # late: the adapter's own rule for a file's name
    jpeg, was = any(f[k].lower().endswith(HEIC) for k in ("name", "type")), Path(f["name"])
    name = safe_name(was.stem[:60] + (".jpg" if jpeg else was.suffix))           # a long name keeps its end, which says what opens it
    try:
        with nolink.Folder(root, "work", "inbox", f"text-{f['id']}") as box:     # held from the room's own folder: a link on the way is refused
            tmp, into = box.temp(name)
            try:
                with into:
                    p = subprocess.run(argv(host, *QUIET), input=copied(f["id"], jpeg).encode(), stdout=into, stderr=subprocess.PIPE, timeout=COPY_TIMEOUT)
                    size = os.fstat(into.fileno()).st_size
                if p.returncode:
                    return words.TEXTS_FILE.get(p.returncode, words.TEXTS_FILE[1])
                if (told := re.findall(rb"^\d+$", p.stderr, re.M)) and int(told[-1]) == size:
                    f.update(name=name, size=size, path=str(box.settle(tmp, name)), **({"type": "image/jpeg"} if jpeg else {}))
                return "" if "path" in f else words.TEXTS_FILE[0]
            finally:
                box.drop(tmp)
    except subprocess.TimeoutExpired:
        return words.TEXTS_FILE[124]
    except OSError as e:
        return e.strerror or type(e).__name__


def save(host: str, ids: list[int], root: Path, run: Run | None = None) -> dict[str, Any]:
    """The files `ids` (a text's `files`) copied off the Mac into the room's own folder `root` (bring), where a file sent to the room is kept too: {"ok":
    True, "files": each with its path, "missed": why each of the rest is not there}, or ask's failure. Once the Mac is away it is asked for no more."""
    got = ask(host, sqlite(f"SELECT group_concat({FILE_ROW}, ';') FROM attachment a WHERE a.ROWID IN ({', '.join(str(int(n)) for n in ids)});"), run)
    if not got["ok"]:
        return got
    there, files, missed, away = {f["id"]: f for f in filed(got["out"].strip(RS + "\n"))}, list[dict[str, Any]](), list[str](), ""
    for n in dict.fromkeys(ids):
        f = there.get(n)
        why = words.TEXTS_FILE_NONE if f is None else away or bring(host, f, root)
        away = why if why == words.TEXTS_FILE[255] else away
        if f is not None and not why:
            files.append(f)
        else:
            missed.append(words.TEXTS_FILE_MISSED.format(name=f["name"] if f else n, why=why))
    return {"ok": True, "files": files, "missed": missed}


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
    got = kept_json(path(state))
    return got if isinstance(got.get("messages"), list) else None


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
