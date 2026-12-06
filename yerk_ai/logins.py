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
name already saved: the room types it into the sign-up's fields through the browser by the login's name, and no one sees it."""
from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import tempfile
from collections.abc import Iterator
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


def site(raw: str) -> str:
    """The host a login is for, from what the owner typed: an address or a bare host, its scheme, path, port and a leading
    www. dropped, so a sign-in page on the site or a subdomain of it matches; "" when it is no public host name."""
    s = raw.strip().lower()
    s = re.sub(r"^[a-z][a-z0-9+.-]*://", "", s).split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    s = s.rsplit("@", 1)[-1].split(":", 1)[0].rstrip(".")
    s = s[4:] if s.startswith("www.") else s
    return s if HOST.fullmatch(s) else ""


def path(private: Path, name: str) -> Path:
    return private / "secrets" / f"{name}.login"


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


def kept(private: Path) -> Iterator[tuple[str, dict[str, Any]]]:
    """Each saved login, its name and what its file holds (read), the one reader passwords, listed and parts share."""
    for p in sorted((private / "secrets").glob("*.login"), key=lambda p: p.stem):     # by name, as the plug-in lists them
        if (login := read(p)) is not None:
            yield p.stem, login


def passwords(private: Path) -> tuple[str, ...]:
    """The saved logins' passwords that can be looked for by value (the `seen` tool's refusal, the doctor's secrets check):
    one of LOOKED characters or more with a digit or a symbol in it, or of LONG or more of any kind, since a short or plain
    word would be found in ordinary text; its end spaces off, as text holds what shows. The longest first, so one inside
    another is swapped after it. Never logged, never in an answer."""
    out = set[str]()
    for _, login in kept(private):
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


def listed(private: Path, where: str = "") -> dict[str, Any]:
    """The `logins` tool with no op: each saved login by name and site, the day it was saved and the room that made it ("" for
    the owner's own /login), never its user, shown to the owner alone (parts), nor its password nor its length; with `where`, a
    page's address or host, only those the browser types on that page."""
    host = site(where) if where.strip() else ""
    if where.strip() and not host:
        return {"ok": False, "line": words.LOGIN_SITE}
    out = [{"name": n, "site": k["site"], "saved": str(k.get("saved", "")), "made": str(k.get("made", ""))}
           for n, k in kept(private) if not host or on(host, k["site"].lower())]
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


def write(private: Path, name: str, login: dict[str, str], new: bool) -> None:
    """The file whole or not at all: written beside it at 0600 in a 0700 folder, under a temporary name of this call's own
    that no other writer can name (mkstemp: O_CREAT, O_EXCL and O_NOFOLLOW), so two writers of one name never swap files,
    then moved over the one there (save's), or linked in where none is (make's: FileExistsError when a file, a link or a
    folder took the name meanwhile). It removes its own temporary file alone, never another's."""
    folder = private / "secrets"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=f".{name}.", suffix=".login.tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(login) + "\n")
        (os.link if new else os.replace)(tmp, path(private, name))
    except BaseException:
        os.unlink(tmp)
        raise
    if new:                                              # the login linked in, make removes its own name (save moved it)
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def make(private: Path, name: str, where: str, user: str, room: str, size: int = SIZE, symbols: bool = True) -> dict[str, Any]:
    """The `logins` tool's make: a new login for a site account a room opens for the owner, its password drawn here and
    written as save writes one, with the room that made it, so the browser types it by name and no one sees it. A new name
    only, never over a login saved or made before: the owner's own is replaced by /login alone. The line back names the
    login, its site and its user, never the password."""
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
    try:
        if os.path.lexists(path(private, name)):
            raise FileExistsError
        write(private, name, login, new=True)
    except OSError as e:                                 # the name taken (the link refused), or the folder refused the file
        taken = isinstance(e, FileExistsError) and os.path.lexists(path(private, name))
        return {"ok": False, "line": words.LOGIN_TAKEN.format(name=name) if taken else words.LOGIN_UNWRITTEN}
    return {"ok": True, "name": name, "site": host, "user": login["user"],
            "line": words.LOGIN_MADE.format(name=name, site=host, user=login["user"])}


def save(private: Path, name: str, where: str, user: str, password: str) -> dict[str, Any]:
    """Write the login, the owner's own word, so replacing one of the same name is theirs to do (a changed password). The
    line back names the login, its site and its user, never the password, nor its length."""
    name, host = name.strip().lower().removesuffix(".login"), site(where)
    if not NAME.fullmatch(name):
        return {"ok": False, "line": words.LOGIN_NAME}
    if not host:
        return {"ok": False, "line": words.LOGIN_SITE}
    if not user.strip() or not password or any(len(v) > MOST or "\n" in v or "\r" in v for v in (user, password)):
        return {"ok": False, "line": words.LOGIN_EMPTY}
    try:
        if (file := path(private, name)).is_symlink() or (file.exists() and not file.is_file()):
            return {"ok": False, "line": words.LOGIN_LINK.format(name=name)}
        again = file.exists()
        write(private, name, {"site": host, "user": user.strip(), "password": password, "saved": date.today().isoformat()}, new=False)
    except OSError:                                      # the folder refused the file: one line, never its path
        return {"ok": False, "line": words.LOGIN_UNWRITTEN}
    return {"ok": True, "again": again, "site": host, "user": user.strip(), "name": name,
            "line": (words.LOGIN_REPLACED if again else words.LOGIN_SAVED).format(name=name, site=host, user=user.strip())}
