"""Saves a website login you hand over with the /login slash command as a secret file only yerkd writes, unseen by any room.

Before it (need 127, 2026-11-20), a room asked to keep a new site's login had no way: its shell cannot write the secrets
folder, the browser's keep saves only a key a page shows, and a password typed through a tool call lands in the room's kept
transcript. /login, the owner's own slash command, comes to the daemon as an interaction, never as a message, so no room's
session sees it: the login is written as NAME.login in the private folder's secrets/ (JSON site, user and password, 0600 in
a 0700 folder), and the browser plug-in types its user or its password by that name, on its own site only (hands, type with
login). passwords() reads them back for the two places that look for one by value: the `seen` tool, which refuses a
picture's words that hold one, and the doctor's secrets check, which names a line that does (logins-notes-doctor). parts()
reads one login's parts by name for the owner's own tap on a saved secret's offer or his /saved, to him alone
(Yerkd.saved_parts), and its site alone for the `saved` tool's list of what is saved (Yerkd.saved_list).

Need 151: a room asked to open a site account for the owner met a sign-up that wanted a new password, and a sign-in it could
not tell had a saved login; it may not choose, type or see a password, and only the owner's /login wrote one. So the
`logins` tool lists the saved ones by name and site, never a user, the owner's alone as a password is (listed), and makes a
new one whose password is drawn here, from the system's randomness, and written as save writes one (make), never over a
name already saved: the room types it into the sign-up's fields through the browser by the login's name, and no one sees it.

Need 160: a person's room, asked to open or sign in to job-site accounts for its own person, met `logins` refusing every room
but the owner's, so the password would have landed in chat. Now a room whose privacy is not owner has logins of its own,
secrets/rooms/ROOM/NAME.login (own): it lists and makes those alone, never the owner's and never another room's, and each make
writes the room's browser.env beside them (browser), every login of the room's as NAME_USER and NAME_PASSWORD in the dotenv
shape a browser add-on reads its secrets from (Playwright MCP's --secrets), so the room's own browser types one by that name,
its text replies naming the secret in place of the value's exact text. No list, card or file of Yerk's holds the password;
the browser blanks only its exact text, never a page's own copies (a field that shows it, a screenshot, a script's result,
a request's details), and types it wherever the room asks, checking no site as hands does, so the words have the room type
a login only into its own site's password fields and read such a page by its text. Its browser reads browser.env when it
starts, never after: so the file is there, empty, before it starts (ready, at the daemon's start and at a room's logins
call), a make is the login and its browser.env together or neither, under one lock a room (lock), and a login made in a
session types from that browser's next start.

Need 166: a person offered their room a login they already had, for a site whose sign-in takes a password alone, and the
room had no way to take it: make draws a new password, and one sent in a message stays in the chat. So the person saves it
as the owner saves theirs, with /login in their own room, an interaction no room's session sees (save, with `room`): the
room's own login, written with its browser.env as a make's is, the same name again their own new password. The daemon then
closes the room's process, at once or at its turn's end, so its browser reads the file at the room's next turn.

Need 196: a person's room made logins for sign-ups and could finish none in the conversation that made them, as its browser
reads browser.env at its own start alone, so each sign-up waited hours for the room's process to start again. Now a make
starts that browser again (restart): each of the room's add-ons that names the file (readers) is restarted in the room's
live process by Claude Code's own control request, mid-turn, so the room types the login in the same sitting, on pages it
opens again, as the restart closed those it had. When one cannot be, the process closes as its turn ends, and the login
types from the room's next turn. A launcher that works the file's path out from the room's name names none, so its table
says it reads the file (MARK); a person's /login takes the same restart (Yerkd.login_save), and why one did not come is
Yerk's own words, never an exception's (restarted)."""
from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import secrets
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

from yerk_ai import words

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")      # the browser plug-in's name rule for a kept file (hands' LOGIN_NAME)
HOST = re.compile(r"(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
MOST = 512                                          # characters of a user or a password; a longer one is a paste gone wrong
LOOKED, LONG = 8, 16                                # a password looked for by value: this long with a digit or a symbol, or this long
PARTS = ("site", "user", "password")                # a login's parts, in the order save writes them
SIZE, FEWEST, LONGEST = 16, 8, 64                   # a drawn password's characters: unless a site's rule asks other, and the range
# a drawn password's kinds, l, o, 0, 1, I and O left out so the owner reads one off the file unmistaken; symbols most sites take
KINDS = ("abcdefghijkmnpqrstuvwxyz", "ABCDEFGHJKLMNPQRSTUVWXYZ", "23456789", "!@#$%*")
ROOMS, ENV = "rooms", "browser.env"                 # under secrets/: a person's room's own logins; its browser's secrets file
LOCKS: dict[Path, threading.Lock] = {}              # a person's room's folder: the one lock its makes take turns under (lock)
LOCKED = threading.Lock()                           # over LOCKS, so two first makes in one room never get a lock each
LINE = re.compile(rb"[ \t]*(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*=")    # a browser.env line's name (again)
MARK = "reads_logins"           # a room's [rooms.NAME.mcp.SERVER] table: this add-on reads the room's browser.env at its start
log = logging.getLogger("yerk.logins")


def site(raw: str) -> str:
    """The host a login is for, from what the owner typed: an address or a bare host, its scheme, path, port and a leading
    www. dropped, so a sign-in page on the site or a subdomain of it matches; "" when it is no public host name."""
    s = raw.strip().lower()
    s = re.sub(r"^[a-z][a-z0-9+.-]*://", "", s).split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    s = s.rsplit("@", 1)[-1].split(":", 1)[0].rstrip(".")
    s = s[4:] if s.startswith("www.") else s
    return s if HOST.fullmatch(s) else ""


def apart(room: str) -> bool:
    """A person's room's name is one folder of its own directly under secrets/rooms, whatever else it holds (a room's name is
    rooms.toml's, never held to NAME): not "", "." or "..", no slash and no NUL, which would land its logins beside the
    owner's, in no room's folder or in one inside another's, where passwords never looks."""
    return room not in ("", ".", "..") and "/" not in room and "\0" not in room


def own(private: Path, room: str = "") -> Path:
    """Where a room's logins are kept: the owner's in secrets/ ("", an owner's room), a person's room's in secrets/rooms/ROOM,
    a folder of its own that no other room lists, makes in or types from; every one inside the secrets no room reads. A
    person's room's name that is no folder of its own (apart) is a ValueError, never a path."""
    if room and not apart(room):
        raise ValueError(f"no folder of its own for room {room!r}")
    return private / "secrets" / ROOMS / room if room else private / "secrets"


def path(private: Path, name: str, room: str = "") -> Path:
    return own(private, room) / f"{name}.login"


def env(name: str, part: str) -> str:
    """A login's part as its room's browser names it in browser.env: example-jobs's password is EXAMPLE_JOBS_PASSWORD (NAME
    holds no underscore, so two logins never share one)."""
    return f"{name.upper().replace('-', '_')}_{part.upper()}"


def read(p: Path) -> dict[str, Any] | None:
    """What one saved login's file holds: only a plain NAME.login of the shape save writes, so a link, a file that cannot be
    read or one of another shape is None, as the browser plug-in skips it (hands' savedLogin)."""
    try:
        if not NAME.fullmatch(p.stem) or p.is_symlink() or not p.is_file():
            return None
        with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW), encoding="utf-8") as f:
            login = json.load(f)
    except (OSError, ValueError):                      # gone, unreadable, not UTF-8 or not JSON
        return None
    return login if isinstance(login, dict) and all(isinstance(login.get(k), str) for k in PARTS) else None


def kept(private: Path, room: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    """Each saved login of a room's (own), its name and what its file holds (read), the one reader passwords, listed and parts
    share."""
    for p in sorted(own(private, room).glob("*.login"), key=lambda p: p.stem):     # by name, as the plug-in lists them
        if (login := read(p)) is not None:
            yield p.stem, login


def rooms(private: Path) -> list[str]:
    """The person's rooms that keep logins of their own: each plain folder under secrets/rooms, whatever its name, since a
    room's name need not keep the login-name rule (NAME) and a folder left out is one whose passwords nothing looks for."""
    top = private / "secrets" / ROOMS
    return sorted(p.name for p in top.iterdir() if p.is_dir() and not p.is_symlink()) if top.is_dir() else []


def passwords(private: Path, room: str = "") -> tuple[str, ...]:
    """The saved logins' passwords that can be looked for by value (the `seen` tool's refusal, the doctor's secrets check):
    the owner's, each drawn one (make) and, with `room`, the ones that room's person saved with /login (save's `by`), a
    value of their own choosing that may be any text, so never looked for in another room's words nor the owner's memory;
    one of LOOKED characters or more with a digit or a symbol in it, or of LONG or more of any kind, since a short or plain
    word would be found in ordinary text; its end spaces off, as text holds what shows. The longest first, so one inside
    another is swapped after it. Never logged, never in an answer."""
    out = set[str]()
    for r, (_, login) in ((r, x) for r in ("", *rooms(private)) for x in kept(private, r)):     # the owner's and each person's
        if "by" in login and r != room:                # a person's own pick (save's by): looked for in their room alone
            continue
        pw = login["password"].strip()
        if len(pw) >= LONG or len(pw) >= LOOKED and any(not c.isalpha() and not c.isspace() for c in pw):   # a digit or a symbol
            out.add(pw)
    return tuple(sorted(out, key=lambda v: (-len(v), v)))


def parts(private: Path, name: str) -> dict[str, str] | None:
    """A saved login's parts in the order save writes them, for the owner's eyes alone (Yerkd.saved_parts: the owner's tap
    on a `saved` offer or /saved, never a room), by its name as paycards.said reads a card's (trimmed, lower case, .login off),
    read as kept() reads each one (read); None for any other."""
    n = name.strip().lower().removesuffix(".login")
    login = read(path(private, n)) if NAME.fullmatch(n) else None
    return {k: login[k] for k in PARTS} if login else None


def on(host: str, login_site: str) -> bool:
    """A page's host the browser types a login for: the login's site or a subdomain of it (hands' onSite)."""
    return host == login_site or host.endswith("." + login_site)


def listed(private: Path, where: str = "", room: str = "") -> dict[str, Any]:
    """The `logins` tool with no op: each saved login of the room's (own) by name and site, the day it was saved and the room
    that made it ("" for one saved with /login, the owner's or a person's in their room), never its user, shown to the owner
    alone (parts), nor its password nor its length; with `where`, a page's address or host, only those the browser types on
    that page. A person's room's line names each login's two names in its browser.env, which its own browser types."""
    host = site(where) if where.strip() else ""
    if where.strip() and not host:
        return {"ok": False, "line": words.LOGIN_SITE}
    out = [{"name": n, "site": k["site"], "saved": str(k.get("saved", "")), "made": str(k.get("made", ""))}
           for n, k in kept(private, room) if not host or on(host, k["site"].lower())]
    if room:
        line = words.LOGINS_LISTED_OWN.format(n=len(out), names=", ".join(
            f"{x['name']} ({x['site']}: {env(x['name'], 'user')}, {env(x['name'], 'password')})" for x in out)) if out else (
            words.LOGINS_NONE_THERE_OWN.format(site=host) if host else words.LOGINS_NONE_OWN)
    else:
        line = words.LOGINS_LISTED.format(n=len(out), names=", ".join(f"{x['name']} ({x['site']})" for x in out)) if out else (
            words.LOGINS_NONE_THERE.format(site=host) if host else words.LOGINS_NONE)
    return {"ok": True, "logins": out, "line": line}


def drawn(size: int = SIZE, symbols: bool = True) -> str:
    """A password no one has seen, `size` characters from the system's randomness (secrets): a lower and an upper case
    letter, a digit and, with `symbols`, a symbol at least, a letter first and a letter or digit last, as some sites ask, and
    no character three times running, which some refuse."""
    kinds = KINDS if symbols else KINDS[:3]
    while True:
        pw = [secrets.choice(k) for k in kinds] + [secrets.choice("".join(kinds)) for _ in range(size - len(kinds))]
        secrets.SystemRandom().shuffle(pw)
        if pw[0].isalpha() and pw[-1].isalnum() and not re.search(r"(.)\1\1", s := "".join(pw)):
            return s


def write(private: Path, name: str, login: dict[str, Any], new: bool, room: str = "") -> None:
    """The file whole or not at all: written beside it at 0600 in a 0700 folder, under a temporary name of this call's own
    that no other writer can name (mkstemp: O_CREAT, O_EXCL and O_NOFOLLOW), so two writers of one name never swap files,
    then moved over the one there (save's), or linked in where none is (make's: FileExistsError when a file, a link or a
    folder took the name meanwhile). It removes its own temporary file alone, never another's. `room`: a person's room's own
    folder (folders)."""
    folder = folders(private, room)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=f".{name}.", suffix=".login.tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(login) + "\n")
        (os.link if new else os.replace)(tmp, path(private, name, room))
    except BaseException:
        os.unlink(tmp)
        raise
    if new:                                              # the login linked in, make removes its own name (save moved it)
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def folders(private: Path, room: str = "") -> Path:
    """A room's logins folder (own), made where it is not: secrets/ and, for a person's room, rooms/ and ROOM/ under it, each
    0700 as it is made, so secrets/rooms is never left at the umask's mode; a link or a file in their place is refused
    (NotADirectoryError), as no login is written through one."""
    folder = private / "secrets"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for part in (ROOMS, room) if room else ():
        folder = folder / part
        with contextlib.suppress(FileExistsError):
            folder.mkdir(mode=0o700)
        if folder.is_symlink() or not folder.is_dir():
            raise NotADirectoryError(part)
    return folder


def dotenv(value: str) -> str | None:
    """A value as a dotenv line carries it unchanged: between the first of ' " ` it holds none of (a value is one line, MOST
    at most; a double-quoted one with no backslash, which dotenv reads as an escape there); None when no quote can."""
    q = next((c for c in "'\"`" if c not in value and not (c == '"' and "\\" in value)), None)
    return None if q is None else f"{q}{value}{q}"


def ready(private: Path, room: str) -> bool:
    """A person's room's browser.env before its browser starts: an empty 0600 file in its 0700 folder (folders) made where
    none is, never written over one there (O_EXCL). Its browser add-on reads the file at its own start and stops on one
    missing (Playwright MCP's --secrets), and a container's bind of a missing file makes a folder in its place, so the daemon
    makes it at its start (Yerkd.browsers) and at the room's logins call. False when a folder stands at that path: the
    browser can take no login from it, the owner is told and make writes none beside it. An OSError when the folders cannot
    be made."""
    file = folders(private, room) / ENV
    try:
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:                              # a file, a link or a folder there: never written over
        return file.is_symlink() or not file.is_dir()
    try:
        os.fchmod(fd, 0o600)                             # whatever the umask
    finally:
        os.close(fd)
    return True


def folded(private: Path, names: Iterable[str]) -> list[str]:
    """The rooms of `names` whose browser.env is a folder, not a file (ready): the doctor's line and the machine room's."""
    return [n for n in names if apart(n) and (f := own(private, n) / ENV).is_dir() and not f.is_symlink()]


def readers(room: str, servers: Any) -> list[str]:
    """The add-ons of a person's room's `mcp` tables, rooms.toml's as its --mcp-config names them, that read its browser.env
    at their start: each stdio one whose table says so (MARK, a TOML true alone, as `hand`: a launcher that works the path
    out from the room's name names no file), or whose command, an arg or an env value names that file,
    secrets/rooms/ROOM/browser.env under any private folder (a --secrets path, a container's bind of it), so a make starts
    those again (need 196). An http one is no process Claude Code starts, so never one, marked or not."""
    file = re.compile(rf"(?<![\w.-])secrets/{ROOMS}/{re.escape(room)}/{re.escape(ENV)}(?![\w.-])")
    tables = [(str(s), t) for s, t in (servers.items() if isinstance(servers, dict) else ()) if isinstance(t, dict)]
    return [s for s, t in tables if t.get("type", "stdio") == "stdio" and (t.get(MARK) is True or any(isinstance(x, str) and file.search(x) for x in (
        t.get("command"), *(t["args"] if isinstance(t.get("args"), list) else ()), *(t["env"].values() if isinstance(t.get("env"), dict) else ()))))]


def restarted(restart: Callable[[], str], room: str) -> str:
    """A person's room's browser started again on its browser.env (make's and a person's /login's `restart`): "" when it did,
    else why not, a line of words.RESTART_WHYS alone, never an exception's text nor Claude Code's own words, which the log
    has; a restart that raises is one that failed (RESTART_FAILED), the login kept, so a retry is never told it is taken."""
    try:
        why = restart()
    except Exception as e:                               # the login and its browser.env are written: never an error now
        log.warning("logins: room %s: its browser was not started again: %r", room, e)
        return words.RESTART_FAILED
    return why if not why or why in words.RESTART_WHYS else words.RESTART_FAILED


def lock(private: Path, room: str) -> threading.Lock:
    """A person's room's one lock (its folder's, own): two makes in it take turns, so each rewrites browser.env from every
    login of the room read under it and neither is left out (browser)."""
    with LOCKED:
        return LOCKS.setdefault(own(private, room), threading.Lock())


def typed(login: dict[str, Any], alone: int | None) -> bool:
    """A login a person's room's browser types for the people it answers now: one it made (make), or one a person saved with
    /login (save's `by`) while the room answers that person alone (`alone`), never once it answers anyone else too or instead,
    whom its browser would type that person's own password for, unsaid."""
    return "by" not in login or alone is not None and login["by"] == alone


def again(private: Path, room: str, alone: Callable[[], int | None]) -> tuple[bool, list[str]]:
    """A person's room's browser.env made right for the people it answers now (typed), under its lock, where it is a file,
    never written over whole: only the lines of the logins a person saved there (save's `by`), by their own names (env),
    change, each taken out while the room must not type it and put back while it may (in its place, else at the end);
    every other line, a hand-written one or a made login's, kept byte for byte and in its order, and the file not written
    at all when nothing changes. `alone` reads the one person the room answers, called once the lock is taken, never a
    value read before it, which the people tool may have changed since. Its folder is folders()'s: a link or a file in a
    folder's place is refused (NotADirectoryError), never followed. Whether it changed, so its browser reads it again
    (Room.respec), and the logins it holds back, by name."""
    with lock(private, room):
        if not (file := folders(private, room) / ENV).is_file() or file.is_symlink():
            return False, []
        now = alone()                                    # who the room answers, read under the lock that writes the file
        theirs = [(n, login) for n, login in kept(private, room) if "by" in login]
        names = {env(n, k).encode() for n, _ in theirs for k in PARTS[1:]}
        want = {env(n, k).encode(): f"{env(n, k)}={dotenv(login[k])}".encode() for n, login in theirs
                if typed(login, now) and all(dotenv(login[x]) for x in PARTS[1:]) for k in PARTS[1:]}
        before, out, put = file.read_bytes(), list[bytes](), set[bytes]()
        for line in before.splitlines(keepends=True):
            if (k := m.group(1) if (m := LINE.match(line)) else b"") not in names:
                out.append(line)                         # a hand-written line or a made login's: as it was
            elif k in want and k not in put:             # a person's login typed now: its line, in its place
                out.append(line if line.rstrip(b"\r\n") == want[k] else want[k] + b"\n")
                put.add(k)
        rest = [want[k] + b"\n" for k in want if k not in put]
        if rest and out and not out[-1].endswith((b"\n", b"\r")):
            out[-1] += b"\n"                             # a last line with no end gets one before a login's line after it
        if (after := b"".join(out + rest)) != before:
            swap(file.parent, after)
        return after != before, [n for n, login in theirs if not typed(login, now)]


def swap(folder: Path, data: bytes) -> None:
    """The browser.env in `folder` written whole, 0600, under a temporary name of its own moved over the one there."""
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".browser.", suffix=".env.tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, folder / ENV)
    except BaseException:
        os.unlink(tmp)
        raise


def browser(private: Path, room: str, alone: Callable[[], int | None] | None = None) -> int:
    """A person's room's browser.env beside its logins (own), written whole as write writes a login (0600, under a temporary
    name of its own, moved over the one there): each of the room's logins as NAME_USER and NAME_PASSWORD (env), so a browser
    add-on that reads its secrets from it types a login's part by that name and its replies name the secret, never the value.
    How many logins it holds; one with a value no line can carry (dotenv) is left out whole, and so is a person's own one
    while the room answers anyone but that person alone (typed): `alone` reads the one person it answers, called here, under
    the lock, never a value read before it (None: no one alone). Its caller holds the room's lock (lock), so the logins it
    reads are every one of the room's when it writes, never a make's left out."""
    keys, now = PARTS[1:], alone() if alone is not None else None
    lines = [f"{env(n, k)}={dotenv(login[k])}" for n, login in kept(private, room)
             if typed(login, now) and all(dotenv(login[x]) for x in keys) for k in keys]
    swap(folders(private, room), "".join(x + "\n" for x in lines).encode())
    return len(lines) // len(keys)


def make(private: Path, name: str, where: str, user: str, room: str, size: int = SIZE, symbols: bool = True,
         mine: str = "", alone: Callable[[], int | None] | None = None, restart: Callable[[], str] | None = None) -> dict[str, Any]:
    """The `logins` tool's make: a new login for a site account a room opens for the owner, its password drawn here and
    written as save writes one, with the room that made it, so the browser types it by name and no one sees it. A new name
    only, never over a login saved or made before: the owner's own is replaced by /login alone. The line back names the
    login, its site and its user, never the password. `mine`, a person's room's name: the login is that room's own (own) and
    its browser.env is written again with it (browser), the line naming the two names that room's browser types. The two
    are one (need 160): a browser.env that cannot be written takes the login back out, so the line's not saved is true and
    a retry makes it; under the room's lock (lock), so two makes at once each end in the file. `alone` reads the one person
    the room answers, called under that lock as browser writes the file (typed), never a value read before it. `restart`
    (need 196), called once both are written and the lock let go, starts that room's browser again on the file and says
    why not ("" when it did; restarted), its caller closing the room's process as its turn ends when it did not: the line
    has the room type the login now, in the same sitting, or from its next turn. With none handed over, nothing starts it
    or closes the process, so the line promises neither (LOGIN_MADE_LATER)."""
    name, host = name.strip().lower().removesuffix(".login"), site(where)
    if not NAME.fullmatch(name):
        return {"ok": False, "line": words.LOGIN_NAME}
    if not host:
        return {"ok": False, "line": words.LOGIN_SITE}
    if not user.strip() or len(user) > MOST or "\n" in user or "\r" in user:
        return {"ok": False, "line": words.LOGIN_MAKE_USER}
    if isinstance(size, bool) or not isinstance(size, int) or not FEWEST <= size <= LONGEST:
        return {"ok": False, "line": words.LOGIN_MAKE_SIZE.format(fewest=FEWEST, longest=LONGEST)}
    login = {"site": host, "user": user.strip(), "password": drawn(size, symbols), "saved": date.today().isoformat(), "made": room}
    with lock(private, mine) if mine else contextlib.nullcontext():
        try:
            if mine and not ready(private, mine):        # a folder where its browser.env goes: no login written beside it
                return {"ok": False, "line": words.LOGIN_BROWSER_FOLDER}
            if os.path.lexists(path(private, name, mine)):
                raise FileExistsError
            write(private, name, login, new=True, room=mine)
        except OSError as e:                             # the name taken (the link refused), or the folder refused the file
            taken = isinstance(e, FileExistsError) and os.path.lexists(path(private, name, mine))
            return {"ok": False, "line": words.LOGIN_TAKEN.format(name=name) if taken else words.LOGIN_UNWRITTEN}
        try:
            if mine:
                browser(private, mine, alone)
        except OSError:                                  # all or nothing: the login just written is taken back out
            try:
                os.unlink(path(private, name, mine))
            except OSError:                              # kept, and said so: its browser file is what is missing
                return {"ok": False, "name": name, "line": words.LOGIN_HALF.format(name=name)}
            return {"ok": False, "line": words.LOGIN_BROWSER_UNWRITTEN}
    said, why = words.LOGIN_MADE.format(name=name, site=host, user=login["user"]), ""
    if mine:                                             # its browser started again on the file, else from the room's next turn
        why = restarted(restart, mine) if restart is not None else ""
        said = (words.LOGIN_MADE_LATER if restart is None else words.LOGIN_MADE_NEXT if why else words.LOGIN_MADE_NOW).format(
            name=name, site=host, user=login["user"], user_env=env(name, "user"), password_env=env(name, "password"), why=why)
    return {"ok": True, "name": name, "site": host, "user": login["user"], "line": said,
            **({"restarted": restart is not None and not why} if mine else {})}


def save(private: Path, name: str, where: str, user: str, password: str, room: str = "", by: int | None = None,
         alone: Callable[[], int | None] | None = None) -> dict[str, Any]:
    """Write the login, the owner's own word, so replacing one of the same name is theirs to do (a changed password). The
    line back names the login, its site and its user, never the password, nor its length. `room`, a person's room's name
    (need 166): its person's own word, from /login in that room, so the login is the room's own (own) and its browser.env
    is written again with it (browser), the two together or neither, as make's are, under the room's lock: when the file
    cannot be written, a new login is taken back out and a replaced one put back as it was. A user or a password no dotenv
    line carries (dotenv: ' ` and " in it, or ' ` and a backslash) is refused before anything is written, as browser would
    leave it out and the room's browser would type its name, never its value, into the person's account. `by`, the person
    who typed /login: kept in the login, so its browser types it only while the room answers them alone (typed). `alone`
    reads the one person the room answers, called under the room's lock before anything is written: a login is saved only
    while it answers `by` alone, else refused (LOGIN_OWN_SHARED), never one kept with no `by` or typed for someone else."""
    name, host = name.strip().lower().removesuffix(".login"), site(where)
    if not NAME.fullmatch(name):
        return {"ok": False, "line": words.LOGIN_NAME}
    if not host:
        return {"ok": False, "line": words.LOGIN_SITE}
    if not user.strip() or not password or any(len(v) > MOST or "\n" in v or "\r" in v for v in (user, password)):
        return {"ok": False, "line": words.LOGIN_EMPTY}
    if room and any(dotenv(v) is None for v in (user.strip(), password)):   # no browser.env line carries it (browser)
        return {"ok": False, "line": words.LOGIN_OWN_QUOTES}
    login = {"site": host, "user": user.strip(), "password": password, "saved": date.today().isoformat(), **({"by": by} if room else {})}
    with lock(private, room) if room else contextlib.nullcontext():
        if room and (by is None or alone is None or alone() != by):     # the room answers someone else, or more, by now
            return {"ok": False, "line": words.LOGIN_OWN_SHARED}
        try:
            if room and not ready(private, room):        # a folder where its browser.env goes: no login written beside it
                return {"ok": False, "line": words.LOGIN_OWN_FOLDER}
            if (file := path(private, name, room)).is_symlink() or (file.exists() and not file.is_file()):
                return {"ok": False, "line": words.LOGIN_LINK.format(name=name)}
            old = read(file) if (again := file.exists()) and room else None     # what a failed browser.env puts back
            write(private, name, login, new=False, room=room)
        except OSError:                                  # the folder refused the file: one line, never its path
            return {"ok": False, "line": words.LOGIN_UNWRITTEN}
        try:
            if room:
                browser(private, room, alone)
        except OSError:                                  # all or nothing: the login is put back as it was
            try:
                if old:
                    write(private, name, old, new=False, room=room)
                else:
                    os.unlink(file)
            except OSError:                              # kept, and said so: its browser file is what is missing
                return {"ok": False, "name": name, "line": words.LOGIN_OWN_HALF.format(name=name)}
            return {"ok": False, "line": words.LOGIN_OWN_UNWRITTEN}
    said = ((words.LOGIN_REPLACED_OWN if again else words.LOGIN_SAVED_OWN) if room else words.LOGIN_REPLACED if again else words.LOGIN_SAVED)
    return {"ok": True, "again": again, "site": host, "user": user.strip(), "name": name,
            "line": said.format(name=name, site=host, user=user.strip())}
