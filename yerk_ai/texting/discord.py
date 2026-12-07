"""Discord direct messages, the first piece (BUILD 29): ONE conversation of the owner's read on their word by the plug-in's dm.mjs
(a CLI the daemon runs, never an MCP tool, refused inside a room), into a DRY card in the [texting] report room. Nothing is
answered or put out: no draft, no row, no cursor, and the conversation list is never read.

[texting.discord] `mode` off or dry (live is refused at the start with one log line), `dm` the path of dm.mjs; absent, off or no
dm, nothing of Discord runs, and [texting] mode is its own. What a read leaves (DESIGN 8): its card, and one journal line naming
the person's key, a count and the outcome, never the conversation's id, a name or a word of it."""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, tzinfo
from pathlib import Path
from typing import Any

from .. import words
from .holds import quote

DIGITS = re.compile(r"\d{17,20}")            # a conversation's id, as dm.mjs takes it
CODES = ("room", "args", "held", "brake", "browser", "no-thread", "left", "changed", "not-two", "no-name")   # dm.mjs's own refusals
MOST, TIMEOUT = 30, 90.0                     # the messages a read gives at most; the seconds one run may take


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


class Reader:
    """`node <dm> read <id> [--name-only]`: no shell, its stdin closed, 90 s at most, one run at a time."""

    def __init__(self, dm: Path, node: str = "node", timeout: float = TIMEOUT) -> None:
        self.dm, self.node, self.timeout, self.lock = Path(dm), node, timeout, asyncio.Lock()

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
