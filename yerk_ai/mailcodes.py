"""The `codes` tool (need 175): the codes and links a site mails a room's person, read without that person's inbox.

Before it, a person's room filling a job application met a site that mailed its person a security code before it would take
the form, and it had no way to read any mail of theirs: the room asked the person to read each code back, or the
application stopped there. Now the person sets one filter, once, in their own mail: it forwards only the sites' mail to an
address of the room's own, `<mailbox>+<tag>@<domain>`, where the mailbox is one kept for this alone, [codes] user and
password_file in yerkd.toml (a Gmail address of its own with an app password; never [gmail], the owner's own, so no read
for a person's room ever opens the owner's mail and no person learns the owner's address). The room's tag is twelve
characters of an HMAC over the room's name, its channel and the one person it answers, keyed by secrets/codes.key, which
is made once from the system's randomness: no one guesses another room's address, a room moved to a new channel or made
again under an old name gets a new one, and one whose person changed gets a new one too, so the forwards of the person it
answered before reach no room. A room that answers more than one person gets none, since each would read the other's.

Each look is one connection, read only as the mail watch's is (mailwatch.py): the login, LIST, INBOX and the spam box
opened with EXAMINE, a SINCE search, then for each mail its arrival and its Delivered-To alone (BODY.PEEK); only a mail
whose first Delivered-To, the one the mailbox's own server writes on top, is the room's address is read further: its
sender, subject and type, and its body's first BODY bytes (BODY.PEEK[TEXT]), its text as the mail import reads one
(sources.text_of: its plain part with words in it, else its HTML part stripped) and the links its HTML part shows. Nothing
is marked, moved, copied or deleted, and the mailbox's other mail, every other room's included, is never read past that
one header. A look that finds none waits
`EVERY` seconds and looks again, until the call's `wait` is spent.

The tell (need 182): a room is told the mail its person's address gets, with nothing booked. A person's room cannot book a
script job (one runs as the owner) and an owner's room books jobs for itself alone, so a watch on a person's mail had no room
that could set it. Now the daemon looks at the mailbox on a beat ([codes] tell_seconds) and tells each room whose own address
got new mail how many came and when (`fresh`: each new mail's arrival and its first Delivered-To, nothing else of any mail).
The room then reads them with the `codes` tool, so a sender's words reach it only as the tool's records."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import imaplib
import json
import os
import re
import secrets
import ssl
import time
from base64 import b32encode
from collections.abc import Awaitable, Callable, Iterator
from datetime import datetime, timezone
from email import message_from_bytes, policy
from email.message import Message
from email.parser import BytesHeaderParser
from email.utils import getaddresses, parseaddr
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from . import emails, sources, words
from .config import people, write_private
from .mailwatch import ARRIVED, DAY, DOWN, UID, Down, Refused, arrival

IMAP, NOW = imaplib.IMAP4_SSL, time.time     # the way in to the mailbox and the clock; the tests put stand-ins here
WAIT, EVERY, LONGEST = 30.0, 10.0, 120    # seconds a step waits on the server; between looks while none has come; the most a call waits
MINUTES, MOST_MINUTES = 15, 1440          # how far back a call reads unless it asks; the most it may ask (a day)
SHOWN, TEXT, LINKS, BODY = 5, 3000, 12, 200_000   # mails an answer gives, newest first; characters of a mail's text; its links; bytes read
URL = 800                                         # characters of a link; one longer is cut there and says so, since a cut one opens nothing
KEY, TAG, BATCH = "codes.key", 12, 200    # under secrets/: what every room's tag is drawn from; a tag's characters; UIDs a FETCH
TOLD, TELL, TELLS, HELD = "codes-told.json", 60, 12, 50   # the tell's file in the state folder; its beat in seconds; the turns
                                                          # it wakes a room in an hour; the arrivals a room's waiting tell keeps
HEAD = "(INTERNALDATE BODY.PEEK[HEADER.FIELDS (DELIVERED-TO)])"          # every mail's, to know whose it is
MORE = f"(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT CONTENT-TYPE CONTENT-TRANSFER-ENCODING)] BODY.PEEK[TEXT]<0.{BODY}>)"   # the room's own


def tag(key: bytes, room: str, channel: str, person: int | None) -> str:
    """The room's tag: its name, its channel and the one person it answers ("" for the owner alone), HMAC'd under the key."""
    mac = hmac.new(key, f"{room}\n{channel}\n{person or ''}".encode(), hashlib.sha256).digest()
    return b32encode(mac).decode().lower()[:TAG]


def key(priv: Path) -> bytes:
    """secrets/codes.key, made whole the first time (a file of its own linked into place, so a second call never reads half of
    it): 64 hex characters from the system's randomness, 0600. OSError when it cannot be made or read, or is not one."""
    (folder := priv / "secrets").mkdir(mode=0o700, exist_ok=True)
    if not (path := folder / KEY).exists() and not path.is_symlink():
        tmp = folder / f".{KEY}.{secrets.token_hex(4)}"
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w") as f:
            f.write(secrets.token_hex(32) + "\n")
        try:
            os.link(tmp, path)
        except FileExistsError:                   # another call made it first: its key is the one
            pass
        finally:
            tmp.unlink()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW)) as f:
        k = f.read().strip()
    if not re.fullmatch(r"[0-9a-f]{64}", k):
        raise OSError("secrets/codes.key is not one this wrote")
    return k.encode()


def address(user: str, t: str) -> str:
    """The room's own address on the mailbox: its user with the tag after a plus (a plus the user has already is dropped)."""
    local, _, domain = user.strip().rpartition("@")
    return f"{local.partition('+')[0]}+{t}@{domain}"


def mine(user: str, k: bytes, room: str, conf: dict[str, Any]) -> str:
    """The room's own address on the mailbox `user`, under the key: "" for a room that answers more than one person."""
    ids = people(room, conf)
    return "" if len(ids) > 1 else address(user, tag(k, room, str(conf.get("channel") or ""), next(iter(ids), None)))


def plain(a: str) -> str:
    """An address as one mailbox: lower case, googlemail.com read as gmail.com (one mailbox, two spellings), a Gmail
    address's dots out of its user, and the user's tag after a plus kept."""
    local, _, domain = a.strip().lower().rpartition("@")
    domain = "gmail.com" if domain == "googlemail.com" else domain
    return f"{local.replace('.', '') if domain == 'gmail.com' else local}@{domain}"


def same(a: str, b: str) -> bool:
    """`a` and `b` are one mailbox, whatever tag either carries after a plus."""
    def box(x: str) -> str:
        local, _, domain = plain(x).rpartition("@")
        return f"{local.partition('+')[0]}@{domain}"
    return bool(a.strip() and b.strip()) and box(a) == box(b)


def first_to(h: Message) -> str:
    """The address the mail was delivered to, as one mailbox (plain): its first Delivered-To, the one the mailbox's own server
    writes on top; "" for none. One lower down, which any sender can write, is never read."""
    first = next(iter(h.get_all("Delivered-To", [])), None)
    got = (getaddresses([str(first)]) or [("", "")])[0][1] if first is not None else ""
    return plain(got) if got else ""


def delivered(h: Message, mine: str) -> bool:
    """The mail was delivered to `mine` (first_to; case and a Gmail address's dots aside)."""
    return bool(got := first_to(h)) and got == plain(mine)


class Links(HTMLParser):
    """Each <a href> of an HTML part, http and https only, in page order, with the words it shows."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[dict[str, str]] = []
        self.at: dict[str, str] | None = None

    def handle_starttag(self, name: str, attrs: list[tuple[str, str | None]]) -> None:
        if name == "a" and re.match(r"https?://", href := (dict(attrs).get("href") or "").strip(), re.I):
            self.at = {"words": "", "url": href[:URL]} | ({"cut": words.CODES_CUT.format(most=URL, n=len(href))} if len(href) > URL else {})

    def handle_data(self, data: str) -> None:
        if self.at is not None:
            self.at["words"] += data

    def handle_endtag(self, name: str) -> None:
        if name == "a" and self.at is not None:
            self.found.append(self.at | {"words": " ".join(sources.ZW.sub("", self.at["words"]).split())[:120]})
            self.at = None


def body(h: Message, partial: bytes) -> tuple[str, list[dict[str, str]]]:
    """A mail's text (sources.text_of, the import's reading) and its HTML part's links, from its body's first bytes."""
    ct, cte = (" ".join(str(h.get(k) or "").split()) for k in ("Content-Type", "Content-Transfer-Encoding"))
    text, links = sources.text_of(ct, cte, partial), Links()
    head = "MIME-Version: 1.0\r\n" + (f"Content-Type: {ct}\r\n" if ct else "") + (f"Content-Transfer-Encoding: {cte}\r\n" if cte else "")
    for part in message_from_bytes(head.encode("utf-8", "replace") + b"\r\n" + partial, policy=policy.compat32).walk():
        if part.get_content_type() == "text/html" and not str(part.get("Content-Disposition") or "").lower().startswith("attachment"):
            with contextlib.suppress(Exception):     # a page it cannot parse to the end keeps the links found before
                links.feed(sources.part_text(part))
            break
    return text[:TEXT], links.found[:LINKS]


@contextlib.contextmanager
def session(c: dict[str, Any], pw: str) -> Iterator[tuple[Any, str]]:
    """One connection to the mailbox, logged in, its boxes listed: (the connection, the spam box's name by its \\Junk flag, ""
    for none), logged out after; Refused when the login is refused, Down when it is not reached or a step fails."""
    try:
        conn = IMAP(str(c.get("host") or "imap.gmail.com"), 993, ssl_context=ssl.create_default_context(), timeout=WAIT)
    except TimeoutError:
        raise Down("time") from None
    except OSError:
        raise Down("away") from None
    try:
        try:
            conn.login(str(c["user"]), pw)
        except (imaplib.IMAP4.abort, OSError):
            raise
        except (imaplib.IMAP4.error, UnicodeError):    # its text is a server line, never said
            raise Refused from None
        if (r := conn.list())[0] != "OK":
            raise Down("step")
        flagged = [m for b in r[1] if isinstance(b, bytes) and (m := re.match(rb"\(([^)]*)\) \S+ (.+)", b))]
        yield conn, next((m.group(2).decode() for m in flagged if b"\\Junk" in m.group(1).split()), "")
    except (Down, Refused):
        raise
    except TimeoutError:
        raise Down("time") from None
    except Exception:            # imaplib's errors, a line that dropped, an answer it cannot read: its text is never said
        raise Down("step") from None
    finally:
        with contextlib.suppress(Exception):
            conn.logout()


def heads(conn: Any, uids: list[int]) -> Iterator[tuple[int, float | None, Message]]:
    """Each mail of `uids`, its UID, its arrival (None when the server gave none it can read) and its Delivered-To alone."""
    for i in range(0, len(uids), BATCH):
        typ, data = conn.uid("FETCH", ",".join(map(str, uids[i:i + BATCH])), HEAD)
        if typ != "OK":
            raise Down("step")
        for j, d in enumerate(data):
            near = d[0] + (data[j + 1] if j + 1 < len(data) and isinstance(data[j + 1], bytes) else b"") if isinstance(d, tuple) else b""
            if (u := UID.search(near)) and isinstance(d, tuple):
                t = arrival(m, 0.0) if (m := ARRIVED.search(near)) else None
                yield int(u.group(1)), t or None, BytesHeaderParser(policy=policy.compat32).parsebytes(d[1])


def look(c: dict[str, Any], pw: str, mine: str, since: float) -> list[dict[str, Any]]:
    """One connection, read only: the mail delivered to `mine` that arrived since `since`, in INBOX and the spam box (its \\Junk
    flag), newest first, SHOWN at most, each its arrival, sender, subject, text and links; Refused or Down when it could not."""
    found: list[dict[str, Any]] = []
    with session(c, pw) as (conn, spam):
        for box in ("INBOX", spam):
            if not box:
                continue
            if conn.select(box, readonly=True)[0] != "OK":
                raise Down("step")
            typ, hit = conn.uid("SEARCH", "SINCE", f"{datetime.fromtimestamp(since - DAY, timezone.utc):%d-%b-%Y}")
            if typ != "OK":
                raise Down("step")
            kept = [(t, uid) for uid, t, h in heads(conn, [int(u) for u in (hit[0] or b"").split()]) if (t or 0.0) >= since and delivered(h, mine)]
            for t, uid in sorted(kept, reverse=True)[:SHOWN]:
                typ, data = conn.uid("FETCH", str(uid), MORE)
                if typ != "OK":
                    raise Down("step")
                got = [d for d in data if isinstance(d, tuple)]
                h = BytesHeaderParser(policy=policy.compat32).parsebytes(next((d[1] for d in got if b"HEADER.FIELDS" in d[0]), b""))
                text, links = body(h, next((d[1] for d in got if b"BODY[TEXT]" in d[0]), b""))
                found.append({"t": t, "from": parseaddr(str(h.get("From") or ""))[1][:200], "subject": sources.dec(h.get("Subject"))[:300],
                              "text": text, "links": links, "box": "spam" if box == spam else "inbox"})
    return sorted(found, key=lambda m: m["t"], reverse=True)[:SHOWN]


def fresh(c: dict[str, Any], pw: str, rooms: dict[str, str], kept: dict[str, list[int]], since: float,
          now: float) -> tuple[dict[str, list[float]], dict[str, list[int]]]:
    """The tell's look, one connection read only as a look's is: in INBOX and the spam box, each mail above the highest UID
    `kept` for the box (a first look, or a box whose UIDVALIDITY changed: each arrived since `since`), its arrival and its
    first Delivered-To alone, nothing else of any mail. (the arrivals of the mail delivered to each room's own address of
    `rooms`, by room; each box's UIDVALIDITY and highest UID read); Refused or Down when it could not."""
    whose, got, boxes = {plain(a): r for r, a in rooms.items() if a}, dict[str, list[float]](), dict[str, list[int]]()
    with session(c, pw) as (conn, spam):
        for box, name in (("INBOX", "INBOX"), ("Spam", spam)):
            if not name:
                continue
            if conn.select(name, readonly=True)[0] != "OK":
                raise Down("step")
            v, nxt = (int(conn.response(k)[1][-1] or 0) for k in ("UIDVALIDITY", "UIDNEXT"))
            new = box not in kept or kept[box][0] != v
            high = 0 if new else kept[box][1]
            typ, hit = conn.uid("SEARCH", *(["SINCE", f"{datetime.fromtimestamp(since - DAY, timezone.utc):%d-%b-%Y}"] if new else ["UID", f"{high + 1}:*"]))
            if typ != "OK":
                raise Down("step")
            uids = [u for u in map(int, (hit[0] or b"").split()) if u > high]     # n:* names the last UID when none is above
            for _, t, h in heads(conn, uids):
                if (room := whose.get(first_to(h))) and (not new or (t or 0.0) >= since):   # a first look: since `since` alone
                    got.setdefault(room, []).append(t or now)
            boxes[box] = [v, max([high, *uids, nxt - 1])]
    return got, boxes


def told(path: Path) -> dict[str, Any]:
    """The tell's file: each box's UIDVALIDITY and highest UID read, and the mail waiting to be told, by address (its room
    and arrivals); an empty one when there is none or it is not one this wrote."""
    try:
        k = json.loads(path.read_text())
    except (OSError, ValueError):
        k = None
    if (isinstance(k, dict) and isinstance(k.get("boxes"), dict) and isinstance(k.get("waiting"), dict)
            and all(isinstance(b, list) and len(b) == 2 and all(type(x) is int for x in b) for b in k["boxes"].values())
            and all(isinstance(w, dict) and isinstance(w.get("room"), str) and isinstance(w.get("times"), list)
                    and all(isinstance(t, (int, float)) for t in w["times"]) for w in k["waiting"].values())):
        return k
    return {"boxes": {}, "waiting": {}}


def keep(path: Path, k: dict[str, Any]) -> None:
    write_private(path, json.dumps(k))


async def answer(c: dict[str, Any], priv: Path, mine: str, minutes: int, wait: int, clock: Callable[[], float] | None = None,
                 nap: Callable[[float], Awaitable[Any]] = asyncio.sleep) -> dict[str, Any]:
    """The tool's answer: the mail of the last `minutes` delivered to the room's address, looked for again every EVERY
    seconds while none has come, for `wait` seconds at most; or the one line that says why it could not be read."""
    if not (pw := emails.password(c, priv)):
        return {"ok": False, "line": words.CODES_NO_BOX}
    clock = clock or NOW
    start = clock()
    while True:
        try:
            got = await asyncio.to_thread(look, c, pw, mine, start - minutes * 60)
        except Refused:
            return {"ok": False, "line": words.CODES_REFUSED}
        except Down as e:
            return {"ok": False, "line": words.CODES_DOWN.format(why=DOWN[e.args[0]])}
        if got or clock() + EVERY > start + wait:
            break
        await nap(EVERY)
    now = clock()
    mail = [{"arrived": words.ago(now - m.pop("t")), **m} for m in got]
    if not mail:
        return {"ok": True, "address": mine, "mail": [], "line": words.CODES_NONE.format(minutes=minutes, address=mine)}
    return {"ok": True, "address": mine, "mail": mail, "note": words.CODES_NOTE}
