"""The relay's one file, `servers.json`: a row for each paired server, holding the server's id, the hash of its install's key and two
dates. It is plain JSON anyone can open, so the claim that the relay keeps nothing else is easy to check. A server has one install and
an install one server, and a row whose install has not connected for 90 days is forgotten."""
from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Container
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .limits import Clock

NAME = "servers.json"
KEYS = ["guild", "install", "paired", "seen"]
FORGET = timedelta(days=90)
Row = dict[str, str]


class Refused(Exception):
    """The relay does not start; its text is the one line that says why."""


def digest(key: str) -> str:
    """What the relay knows an install by, in lowercase hex, a log line by its first eight. The key itself is never kept."""
    return hashlib.sha256(key.encode(errors="surrogatepass")).hexdigest()


def check(rows: Any) -> None:
    """Each row exactly its four keys, its dates dates, and no server or install in two rows; else nothing is read or written over."""
    try:
        good = isinstance(rows, list) and all(sorted(r) == KEYS and date.fromisoformat(r["paired"]) and date.fromisoformat(r["seen"]) for r in rows)
        twice = any(len({str(r[k]) for r in rows}) != len(rows) for k in KEYS[:2])
    except (TypeError, ValueError):
        good = twice = False
    if not good or twice:
        raise Refused("🔴 not started: servers.json is not a table the relay wrote; put back the one it wrote")


class Table:
    """The rows in memory as they stand on disk: a change is written first and true here only once it is written."""

    def __init__(self, state: Path, clock: Clock) -> None:
        state.mkdir(mode=0o700, parents=True, exist_ok=True)
        state.chmod(0o700)
        self.file, self.new, self.clock = state / NAME, state / f"{NAME}.new", clock
        self.new.unlink(missing_ok=True)                 # what a crash in the middle of a write left
        try:
            rows = json.loads(self.file.read_text()) if self.file.exists() else []
        except ValueError:
            rows = None
        self._hold(rows)

    def _hold(self, rows: Any) -> None:
        check(rows)
        self.rows = {r["guild"]: r for r in rows}
        self.servers = {r["install"]: r["guild"] for r in rows}

    def _write(self, rows: list[Row]) -> None:
        """The whole table to a file beside it, made 0600 before a byte goes in, then renamed over it."""
        check(rows)
        fd = os.open(self.new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "w") as f:
                os.fchmod(f.fileno(), 0o600)
                f.write(json.dumps(rows, indent=1) + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(self.new, self.file)
        finally:
            self.new.unlink(missing_ok=True)
        self._hold(rows)

    def server(self, install: str) -> str | None:
        return self.servers.get(install)

    def install(self, server: str) -> str | None:
        return self.rows[server]["install"] if server in self.rows else None

    def pair(self, server: str, install: str) -> None:
        today = self.clock.today().isoformat()
        self._write([*self.rows.values(), {"guild": server, "install": install, "paired": today, "seen": today}])

    def forget(self, server: str) -> str | None:
        """The server's row out; the install it was for, None when it had no row."""
        if (install := self.install(server)) is not None:
            self._write([r for r in self.rows.values() if r["guild"] != server])
        return install

    def seen(self, install: str) -> None:
        """Its install connected: today's date in its row, written at most once a day."""
        today, server = self.clock.today().isoformat(), self.server(install)
        if server and self.rows[server]["seen"] != today:
            self._write([{**r, "seen": today} if r["guild"] == server else r for r in self.rows.values()])

    def sweep(self, live: Container[str] = ()) -> list[str]:
        """The installs not seen for more than 90 days, their rows gone. One that is `live` is seen today, however long ago it connected."""
        today = self.clock.today()
        rows = [{**r, "seen": today.isoformat()} if r["install"] in live else r for r in self.rows.values()]
        stay = [r for r in rows if today - date.fromisoformat(r["seen"]) <= FORGET]
        if stay != list(self.rows.values()):
            self._write(stay)
        return [r["install"] for r in rows if r not in stay]
