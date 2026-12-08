"""Discord direct messages, the first piece (BUILD 29): ONE conversation of the owner's read on their word by the plug-in's dm.mjs
(a CLI the daemon runs, never an MCP tool, refused inside a room), into a DRY card in the [texting] report room. Nothing is
answered or put out: no draft, no texting row, no cursor, and the conversation list is never read; a naming card alone has a
row, its own in the ledger's naming_cards, open until the owner's answer to it or CARD_DAYS, so it waits through a restart.

[texting.discord] `mode` off or dry (live is refused at the start with one log line), `dm` the path of dm.mjs, `list` the Discord
list's file; absent, off or no dm, nothing of Discord runs, and [texting] mode is its own. A read's card goes where every card's
text goes (the post's rows in the ledger, the owner's day log in its private class), as texts' cards do; beside it, one journal
line naming the key, a count and the outcome, never the conversation's id, a name or a word of it.

The Discord list (the fix round, F1): `<private>/<[texting.discord] list>`, default texting/discord.toml, owner-only, a file of its
own that no older code reads and the reply list (texting/people.toml) never is: `[conversations.<key>]` a conversation's owner,
`first` (a name) and `ids` (17 to 20 digit strings). Absent is empty. A key not [a-z0-9_-]{1,40}, a bad id or an id under two
keys fails the load naming the key, and Discord is then off at the start with one log line; texting runs on untouched. It
changes only by `add`, on the owner's yes to a naming card."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import signal
import stat
import threading
import tomllib
from dataclasses import dataclass
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any

from .. import words
from ..config import toml_value, write_private
from .holds import quote

DIGITS = re.compile(r"\d{17,20}")            # a conversation's id, as dm.mjs takes it
KEY = re.compile(r"[a-z0-9_-]{1,40}")        # a key on the Discord list
CODES = ("room", "args", "held", "brake", "browser", "no-thread", "left", "changed", "not-two", "no-name", "stopped")   # dm.mjs's own
MOST, TIMEOUT, STOP = 30, 90.0, 5.0          # the messages a read gives at most; the seconds one run may take; a stop's grace
CARD_DAYS = 7                                # the days a naming card waits for the owner's reply (the ledger's naming_cards)
LIST, LOG = "texting/discord.toml", "discord.log"
LOCK = threading.Lock()                      # one add at a time


@dataclass(frozen=True)
class Conversations:
    """One key on the Discord list: whose conversations they are (`first`) and their ids, in the order added."""
    key: str
    first: str
    ids: tuple[str, ...]


def list_path(private: Path, conf: dict[str, Any]) -> Path:
    """The Discord list's file: [texting.discord] list under the private layer, default texting/discord.toml."""
    d = conf.get("discord") if isinstance(conf.get("discord"), dict) else {}
    return private / str(dict(d or {}).get("list") or LIST)


def parse(text: str) -> dict[str, Conversations]:
    """The list's words checked whole: a ValueError naming the key (never an id) when a key, a first name or an id is not as
    it must be, or one id is under two keys."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"the Discord list is not TOML: {e}") from None
    out, seen = dict[str, Conversations](), dict[str, str]()
    convs = raw.get("conversations", {})
    if not isinstance(convs, dict):
        raise ValueError("the Discord list: conversations must be a table of keys")
    for key, c in convs.items():
        if not KEY.fullmatch(key) or not isinstance(c, dict):
            raise ValueError(f"conversations.{key[:40]}: a key is 1 to 40 lowercase letters, digits, - or _, with first and ids")
        if not isinstance(first := c.get("first"), str) or not 0 < len(first := " ".join(first.split())) <= 40:
            raise ValueError(f"conversations.{key}: first must be a name of 1 to 40 characters")
        ids = c.get("ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(d, str) and DIGITS.fullmatch(d) and seen.setdefault(d, key) == key
                                                           for d in ids):
            raise ValueError(f"conversations.{key}: ids must be a list of conversation ids, 17 to 20 digits each, no other key's")
        out[key] = Conversations(key, first, tuple(dict.fromkeys(ids)))
    return out


def load(file: Path) -> dict[str, Conversations]:
    """The Discord list by key: absent is empty; a file others can read is refused, as the reply list's load refuses one."""
    if not file.exists():
        return {}
    if stat.S_IMODE(file.stat().st_mode) & 0o077:
        raise ValueError(f"{file.name} must be 0600: others can read it")
    return parse(file.read_text())


def by_id(convs: dict[str, Conversations], conv: Any) -> Conversations | None:
    """Whose conversation `conv` is: the whole id, never a part of one."""
    c = str(conv or "")
    return next((x for x in convs.values() if DIGITS.fullmatch(c) and c in x.ids), None)


def added(text: str, key: str, first: str, conv: str, there: bool) -> str | None:
    """The list's words with `conv` added: a new `[conversations.<key>]` table when the key is not there, else the id on its own
    `ids` line, every other byte as it was. None when the key is there but not under that header to the letter, or its ids are
    not on one line: nothing is written then."""
    if not there:
        gap = "" if not text or text.endswith("\n\n") else "\n" if text.endswith("\n") else "\n\n"
        return f"{text}{gap}[conversations.{key}]\nfirst = {toml_value(first)}\nids = {toml_value([conv])}\n"
    lines = text.splitlines(keepends=True)
    if (head := next((i for i, x in enumerate(lines) if x.strip() == f"[conversations.{key}]"), None)) is None:
        return None
    end = next((i for i in range(head + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
    if (at := next((i for i in range(head + 1, end) if re.match(r"\s*ids\s*=", lines[i])), None)) is None:
        return None
    try:
        was = tomllib.loads(lines[at]).get("ids")
    except tomllib.TOMLDecodeError:
        return None
    return "".join([*lines[:at], f"ids = {toml_value([*(was if isinstance(was, list) else []), conv])}\n", *lines[at + 1:]])


def add(file: Path, key: str, first: str, conv: str, source: str) -> tuple[bool, str]:
    """One conversation put on the Discord list as `key`'s, on the owner's yes to its card (`source`: where they said it). Its
    new words are built and proven to load as wanted before a byte is written (the key holds its ids and this one, every other
    key as it was); then written whole in the file's own mode (0600 for a new file), read back, and every byte put back on a
    mismatch; one line of discord.log that holds no id and no name. (False, the one line why) writes nothing."""
    first, conv = " ".join(str(first).split()), str(conv)
    if not KEY.fullmatch(key) or not DIGITS.fullmatch(conv) or not 0 < len(first) <= 40:
        return False, words.DISCORD_BAD_ADD
    with LOCK:
        try:
            was = load(file)
        except (OSError, ValueError) as e:
            return False, words.DISCORD_LIST_BAD.format(why=e)
        if (other := by_id(was, conv)) is not None:
            return False, words.DISCORD_SAME.format(first=other.first) if other.key == key else words.DISCORD_TAKEN.format(key=other.key)
        old = was.get(key)
        want = {**was, key: Conversations(key, old.first, (*old.ids, conv)) if old else Conversations(key, first, (conv,))}
        before = file.read_bytes() if file.exists() else None
        new = added((before or b"").decode(), key, first, conv, old is not None)
        try:
            proven = new is not None and parse(new) == want
        except ValueError:
            proven = False
        if not proven or new is None:
            return False, words.DISCORD_UNWRITTEN.format(file=file.name, key=key)
        mode = stat.S_IMODE(file.stat().st_mode) if before is not None else 0o600
        file.parent.mkdir(parents=True, exist_ok=True)
        write_private(file, new, mode)
        try:                                      # read back: what is not as written is put back, byte for byte
            if file.read_bytes() != new.encode() or load(file) != want:
                raise ValueError(file.name)
        except (OSError, ValueError):
            if before is None:
                file.unlink(missing_ok=True)
            else:
                write_private(file, before, mode)
            return False, words.TEXTING_UNREAD.format(file=file.name)
        row = {"at": datetime.now().astimezone().isoformat(timespec="seconds"), "key": key, "what": "a conversation added",
               "source": source, "before": hashlib.sha256(before or b"").hexdigest(), "after": hashlib.sha256(new.encode()).hexdigest()}
        with os.fdopen(os.open(file.parent / LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return True, words.DISCORD_ADDED.format(first=want[key].first)


def settings(conf: dict[str, Any]) -> tuple[Path | None, str]:
    """[texting.discord] as (the dm.mjs to run, the line to log): a path only for mode dry with a dm; live, or a mode no one
    knows, is none and its line; absent or off is none and no line."""
    d: dict[str, Any] = conf["discord"] if isinstance(conf.get("discord"), dict) else {}
    mode = str(d.get("mode") or "off")
    if mode == "live":
        return None, words.DISCORD_LIVE
    if mode not in ("off", "dry"):
        return None, words.DISCORD_MODE.format(mode=mode[:20])
    return (Path(str(d["dm"])).expanduser() if mode == "dry" and str(d.get("dm") or "") else None), ""


def shape(out: str, name_only: bool) -> dict[str, Any]:
    """dm.mjs's one JSON line taken in its own shape and built again from those fields alone: a refusal of its own words, the
    name, and unless name_only the messages, oldest first. Anything else is the refusal `answer`."""
    try:
        a = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"refused": "answer"}
    if not isinstance(a, dict):
        return {"refused": "answer"}
    if "refused" in a:
        return {"refused": a["refused"] if a["refused"] in CODES else "answer"}
    if not isinstance(name := a.get("name"), str) or not (name := " ".join(name.split())[:100]):
        return {"refused": "answer"}
    if name_only:
        return {"name": name}
    ms = a.get("messages")
    if not isinstance(ms, list) or not 0 < len(ms) <= MOST:
        return {"refused": "answer"}
    got = []
    for m in ms:
        if not (isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"].isdigit() and m.get("side") in ("you", "them")
                and isinstance(m.get("text"), str) and isinstance(m.get("attached"), bool) and isinstance(m.get("at"), str)):
            return {"refused": "answer"}
        try:
            at = datetime.fromisoformat(m["at"].replace("Z", "+00:00"))
        except ValueError:
            return {"refused": "answer"}
        if at.tzinfo is None:
            return {"refused": "answer"}
        got.append({"id": m["id"], "side": m["side"], "at": at, "text": m["text"], "attached": m["attached"]})
    return {"name": name, "messages": got}


def naming(text: str, mark: str) -> bool:
    """Whether `text` is a naming card as posted (DISCORD_CONFIRM, before the owner's answer edits it)."""
    return text.startswith(f"{mark} Discord · ") and text.endswith("reply: yes · no")


class Reader:
    """`node <dm> read <id> [--name-only]`: no shell, its stdin closed, 90 s at most (dm.mjs's own longest road is under 60), one
    run at a time. Past the limit: SIGTERM, so dm.mjs closes its tab and lets its lease go, up to `stop` seconds for it to end,
    then a kill; `timeout` either way."""

    def __init__(self, dm: Path, node: str = "node", timeout: float = TIMEOUT, stop: float = STOP) -> None:
        self.dm, self.node, self.timeout, self.stop, self.lock = Path(dm), node, timeout, stop, asyncio.Lock()

    async def read(self, conv: str, name_only: bool = False) -> dict[str, Any]:
        if not DIGITS.fullmatch(str(conv)):
            return {"refused": "args"}
        argv = [self.node, str(self.dm), "read", str(conv), *(["--name-only"] if name_only else [])]
        async with self.lock:
            try:
                run = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                                           stderr=asyncio.subprocess.DEVNULL, cwd=str(self.dm.parent))
            except OSError:
                return {"refused": "browser"}
            try:
                out, _ = await asyncio.wait_for(run.communicate(), self.timeout)
            except asyncio.TimeoutError:
                run.send_signal(signal.SIGTERM)
                try:
                    await asyncio.wait_for(run.wait(), self.stop)
                except asyncio.TimeoutError:
                    run.kill()
                    await run.wait()
                return {"refused": "timeout"}
        return shape(out.decode(errors="replace"), name_only)


def card(got: dict[str, Any], tz: tzinfo | None) -> str:
    """The DRY card of a read: who and the newest message's time, then a line a message, oldest first: whose side, its time, its
    words on one line, and a mark where it had files, which are never read."""
    def when(m: dict[str, Any], f: str) -> str:
        return m["at"].astimezone(tz).strftime(f)
    ms = got["messages"]
    return "\n".join([words.DISCORD_CARD.format(mark=words.TEXTING_CARD_MARK["dry"], name=got["name"], at=when(ms[-1], "%a %H:%M")),
                      *(quote(" ".join(x for x in (m["side"], when(m, "%a %H:%M"), m["text"], words.DISCORD_ATTACHED if m["attached"] else "")
                                       if x)) for m in ms)])
