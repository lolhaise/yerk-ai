"""Sends one text for the text tool, an iMessage or else an SMS, in your name from your Mac, to one person by their phone
number or email address, or into a group chat you already have. Plain ssh holds no grant to drive Messages, so the Mac's
bridge does it (a small app there that holds Messages' grants and serves imsg's JSON-RPC on a socket), reached as the
iMessage rooms reached it (docs/STATUS.md, Layer 8a): ssh to [imessage] `host`, then socat to its `socket` there, or
`command` whole, else (reach) the Mac and its bridge's socket as an owner room's add-on names them together in its
mac.json. Each text is a connection of its own: a `status` first, whose answer (any answer, an old bridge's unknown-method
error too) says the bridge is there, then one `send` of `to`, `text` and `service`, then the connection closes. A group
chat is named by everyone in it but you, comma-separated (group): between the two the bridge lists your chats, and the
text goes by `chat_id` into the one with exactly those people (chat_for), never to a new group. So a text that did not go
is told apart from one that may have: no answer to the status, or an error to the send, is not sent; no answer to the
send, or the bridge's own "may have completed" (-32001), may have gone, and nothing here ever sends it again. The gate
shows the owner the text first (gates.py, the text-out rule), and the daemon sends only a call that gate released.
A list of texts (`many`: several people, each their own words) is one call, so one hold, one card and one word: the card
shows every text of it (preview), and on the word each goes in its order, a connection of its own as ever, the list
stopping at the first that does not go (result).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
import shlex
from pathlib import Path
from typing import Any

from . import words
from .channels import page

TOOL = "mcp__yerk__text"
HELLO = 20.0                 # seconds the status waits: the ssh connect and the bridge's first answer
SEND = 60.0                  # seconds a send waits on Messages itself ([imessage] send_timeout)
LINE = 16 * 1024 * 1024      # the longest line read from the bridge: a list of chats (texting's bridge reads as long)
CHATS = 1000                 # the chats listed where a group chat is looked for (as many as texting's link lists)
MAYBE = -32001               # imsg: the operation may have completed or remains in flight
MOST, NAME = 20, 40          # the texts one list holds at most; the columns of a person's name on its card
PHONE, EMAIL = re.compile(r"\+?[\d\s().-]+"), re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
SOCKET = "imessage_socket"   # the Mac's bridge socket in an add-on's mac.json, beside its ssh: a whole path, nothing a shell reads
WHOLE = re.compile(r"/[\w.@+/-]+", re.ASCII)
SSH = ("ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10")     # ssh to the Mac: the bridge's way and the hands'


def reach(conf: dict[str, Any], mac: dict[str, Any]) -> dict[str, Any]:
    """[imessage] as a text goes: yerkd.toml's own when it names a way (transport), else its keys with the host and socket
    an owner room's add-on names together in its mac.json (`mac`, page.addon_file), so the Mac and its bridge are named
    once and a socket is never paired with another Mac; a socket that is not a whole path of plain characters is none,
    since it rides ssh's command line to the Mac's shell."""
    if transport(conf) or not WHOLE.fullmatch(sock := str(mac.get(SOCKET) or "").strip()) or not mac.get("ssh"):
        return conf
    return {**conf, "host": str(mac["ssh"]), "socket": sock}


def owner_servers(rooms: dict[str, dict[str, Any]]) -> list[Any]:
    """The MCP tables of the owner's rooms, where an add-on's mac.json is looked for (page.addon_file); never a person's."""
    return [s for c in rooms.values() if str(c.get("privacy", "owner")) == "owner" for s in dict(c.get("mcp") or {}).values()]


def way(conf: dict[str, Any], rooms: dict[str, dict[str, Any]], state: Path) -> dict[str, Any]:
    """[imessage] as the daemon reaches the Mac (reach), for the `text` tool, texting's link and hands, and doctor."""
    return reach(dict(conf.get("imessage") or {}), page.addon_file(owner_servers(rooms), state))


def head(way: dict[str, Any]) -> list[str]:
    """The live hands' command head, ssh to `way`'s host; [] with none, or one that begins with a dash: no text can go."""
    host = str(way.get("host") or "")
    return [*SSH, host] if host and not host.startswith("-") else []


def transport(conf: dict[str, Any]) -> list[str]:
    """The command whose stdin and stdout are the bridge: `command` as given, else ssh to `host` and socat to `socket`
    there; [] when neither is set, so no text can go."""
    if c := conf.get("command"):
        return shlex.split(c) if isinstance(c, str) else [str(x) for x in c]
    if not conf.get("host") or not conf.get("socket"):
        return []
    return [*SSH, str(conf["host"]),
            str(conf.get("socat", "/opt/homebrew/bin/socat")), "-", f"UNIX-CONNECT:{conf['socket']}"]


def handle(to: str) -> str:
    """A person as Messages takes them: a phone number by its digits and a leading +, an email address as given; "" for
    anything else (a name, which the room must look up first, or a group chat's people, which group takes)."""
    t = to.strip()
    if PHONE.fullmatch(t) and 5 <= len(digits := re.sub(r"\D", "", t)) <= 15:
        return ("+" if t.startswith("+") else "") + digits
    return t if EMAIL.fullmatch(t) else ""


def named(to: str) -> list[str]:
    """Each person `to` names, as written: one, or for a group chat each of its comma-separated parts (an empty one dropped)."""
    return [p.strip() for p in to.split(",") if p.strip()] if "," in to else [to]


def group(to: str) -> list[str]:
    """The people of the group chat `to` names, each as handle() makes it, no one twice, in the order given; [] when `to`
    names one person (no comma), whose text goes one-to-one as ever, or holds a part that is no number or address."""
    hs = [handle(p) for p in named(to)] if "," in to else []
    return list(dict.fromkeys(hs)) if all(hs) else []


def refusal(to: str) -> str:
    """Why `to` names no one a text can go to, "" when it does: each part a phone number or an email address, and a group
    chat two or more people."""
    if bad := [p for p in named(to) if not handle(p)]:
        return words.TEXT_NO_HANDLE.format(given=words.line(words.no_paths(bad[0]), 60))
    return words.TEXT_GROUP_TWO if "," in to and len(group(to)) < 2 else ""


def who(to: str) -> str:
    """Who a text to `to` reaches, as the send has it: one handle, or the group chat with its people."""
    return words.TEXT_GROUP.format(people=", ".join(g)) if (g := group(to)) else handle(to)


def same(h: Any) -> str:
    """A handle as two spellings of one person compare: a number by its digits, an address lowercased, "" for neither; the
    E: or P: a chat's own account is written with is dropped first."""
    t = handle(re.sub(r"^[EP]:", "", str(h or "").strip(), flags=re.I))
    return t.lower() if "@" in t else t.lstrip("+")


def chat_for(listed: Any, people: list[str]) -> dict[str, Any] | None:
    """The group chat whose listed people are exactly `people`, from the bridge's chats.list answer (the owner's handles,
    a chat's account and the one last used in it, are dropped from `people` unless that chat lists one as a person); of
    several, the one written in last, since each reaches the same people. None for none, and a text never starts a group."""
    rows, want = listed.get("chats") if isinstance(listed, dict) else None, {same(p) for p in people}
    found: list[dict[str, Any]] = []
    for c in rows if isinstance(rows, list) else []:
        them = c.get("participants") if isinstance(c, dict) and c.get("is_group") is True and type(c.get("id")) is int else None
        if isinstance(them, list) and all(isinstance(x, str) for x in them):
            own = {k for f in ("account_login", "last_addressed_handle") if (k := same(c.get(f)))}
            if (have := {same(x) for x in them}) and have == want - (own - have):    # a chat's people as listed, none dropped
                found.append(c)
    return max(found, key=lambda c: str(c.get("last_message_at") or ""), default=None)


def listed(ti: dict[str, Any]) -> list[dict[str, str]]:
    """The texts of a call's list (`many`), each its `to`, its `text` and its `name` as written, in the order they go; []
    for a call that is one text, and for a list in no shape to read (unfit says so)."""
    rows = ti.get("many")
    if not isinstance(rows, list) or not all(isinstance(r, dict) and all(isinstance(v, str) for v in r.values()) for r in rows):
        return []
    return [{k: r.get(k, "") for k in ("to", "text", "name")} for r in rows]


def normal(ti: dict[str, Any]) -> dict[str, Any]:
    """A text call as the gate keys its hold and the tool its send, so the word for the one shown is for the one sent: a
    list as its texts alone, one text as its `to` and `text`."""
    rows = listed(ti)
    return {"many": rows} if rows else {"to": ti.get("to") or "", "text": ti.get("text") or ""}


def unfit(ti: dict[str, Any]) -> str:
    """Why the call `ti` holds no text that can go, "" when it does. One text: who it goes to (refusal) and its words. A
    list: alone in its call, MOST texts at most, each with who it goes to, its words and the name its card shows, said by
    its place in the list, and no person twice, since one number under two names gives one of them the other's text."""
    if not ti.get("many"):
        return refusal(str(ti.get("to") or "")) or ("" if str(ti.get("text") or "").strip() else words.TEXT_EMPTY)
    rows, first = listed(ti), dict[frozenset[str], int]()
    if not rows or ti.get("to") or ti.get("text"):
        return words.TEXT_MANY_SHAPE
    if len(rows) > MOST:
        return words.TEXT_MANY_MOST.format(most=MOST, n=len(rows))
    for i, r in enumerate(rows, 1):
        if why := refusal(r["to"]) or ("" if r["text"].strip() else words.TEXT_EMPTY) or ("" if r["name"].strip() else words.TEXT_MANY_NO_NAME):
            return words.TEXT_MANY_AT.format(n=i, why=why)
        if (a := first.setdefault(frozenset(same(p) for p in named(r["to"])), i)) != i:
            return words.TEXT_MANY_TWICE.format(a=a, b=i)
    return ""


def result(rows: list[dict[str, str]], got: list[dict[str, Any]]) -> dict[str, Any]:
    """A list's outcome for the room, `got` each send's own in the order tried: `ok` when every text went, `maybe_sent`
    when the one it stopped at may have, how many went of how many, and each text by its name with its own outcome, one
    the list stopped before said as never tried."""
    rest = {"ok": False, "maybe_sent": False, "error": words.TEXT_MANY_STOPPED}
    each = [{"name": r["name"], "to": who(r["to"]), **(got[i] if i < len(got) else rest)} for i, r in enumerate(rows)]
    sent = sum(1 for g in got if g["ok"])
    out = {"ok": sent == len(rows), "maybe_sent": any(g.get("maybe_sent") for g in got), "sent": sent, "of": len(rows), "texts": each}
    return out if out["ok"] else {**out, "error": words.TEXT_MANY_SOME.format(sent=sent, n=len(rows))}


def preview(ti: dict[str, Any]) -> str:
    """A held text as the owner reads it before the word: its first line who it goes to exactly as the send has it (who,
    one line), never as the room wrote it or as no_paths would cut a path-shaped address to its name; then its words. A
    list: every text in the order it goes, its numbered line who it goes to the same way and then, in brackets, the name
    the room gave them, on one line; its words under it, each line set in, so no line of a text reads as the next one's."""
    if rows := listed(ti):
        return "\n".join(f"{i}. to: {who(r['to'])} ({words.line(r['name'], NAME)})\n" + "\n".join(f"  {x}" for x in r["text"].splitlines())
                         for i, r in enumerate(rows, 1))
    return f"to: {who(str(ti.get('to') or ''))}\n{ti.get('text') or ''}"


async def ask(proc: asyncio.subprocess.Process, rid: int, method: str, params: dict[str, Any], wait: float) -> dict[str, Any] | None:
    """One request on the line and its answer, a result or an error; None when none came in `wait` or the line closed."""
    assert proc.stdin is not None and proc.stdout is not None
    try:
        proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) + "\n").encode())
        await proc.stdin.drain()
        async with asyncio.timeout(wait):
            while line := await proc.stdout.readline():
                with contextlib.suppress(ValueError):
                    msg = json.loads(line)
                    if isinstance(msg, dict) and msg.get("id") == rid and ("result" in msg or "error" in msg):
                        return msg
    except (OSError, TimeoutError, ValueError):        # a closed pipe, no answer in time, a line past LINE
        return None
    return None


async def into(proc: asyncio.subprocess.Process, people: list[str]) -> tuple[dict[str, Any] | None, str]:
    """The group chat of `people` as the bridge lists it on this connection (chat_for), and why none ("" with one)."""
    listed = await ask(proc, 2, "chats.list", {"limit": CHATS}, HELLO)
    if not listed or not isinstance(listed.get("result"), dict):
        return None, words.TEXT_NO_CHATS
    chat = chat_for(listed["result"], people)
    return chat, "" if chat else words.TEXT_NO_GROUP


async def send(conf: dict[str, Any], to: str, text: str) -> dict[str, Any]:
    """One text to `to`: {"ok": True, "to", "guid"} once the bridge answered the send, else {"ok": False, "error",
    "maybe_sent"}, true when it may have gone out. A group chat's text goes by its chat's id, with no service: the
    chat's own."""
    def no(why: str) -> dict[str, Any]:
        return {"ok": False, "maybe_sent": False, "error": words.TEXT_NOT_SENT.format(why=why)}
    if not (argv := transport(conf)):
        return no(words.TEXT_NO_SETUP)
    if bad := refusal(to):                              # a group's part that is no handle never goes one-to-one
        return no(bad)
    try:
        proc = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.DEVNULL, limit=LINE)
    except OSError as e:
        return no(e.strerror or type(e).__name__)
    way = {"transport": str(conf["send_transport"])} if conf.get("send_transport") else {}
    params, why, answer = {"to": handle(to), "text": text, "service": str(conf.get("service", "auto")), **way}, "", None
    try:
        hello = await ask(proc, 1, "status", {}, HELLO)
        if hello and (people := group(to)):            # into the group chat with exactly them, else nothing is sent
            chat, why = await into(proc, people)
            params = {"chat_id": chat["id"], "text": text, **way} if chat else params
        if hello and not why:
            answer = await ask(proc, 3, "send", params, float(conf.get("send_timeout", SEND)))
    finally:
        with contextlib.suppress(OSError, RuntimeError):
            if proc.stdin is not None:
                proc.stdin.close()
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
    if hello is None or why:                            # the send was never written
        return no(why or words.TEXT_AWAY)
    err = answer.get("error") if answer else None
    code = err.get("code") if isinstance(err, dict) else None
    if answer is None or code == MAYBE:
        return {"ok": False, "maybe_sent": True, "error": words.TEXT_MAYBE}
    if err is not None:
        return no(words.TEXT_WHY.get(code, words.TEXT_NO_WHY) if isinstance(code, int) else words.TEXT_NO_WHY)
    got = answer.get("result")
    return {"ok": True, "to": who(to), "guid": str(got.get("guid") or "") if isinstance(got, dict) else ""}
