"""The bot's one connection to Discord: the gateway it hears every server on, and the calls made there with its token. An event is handed
on the moment it comes, and is not kept, written or logged; of the whole stream one thing stays, a map of which channel is in which
server, for the wall an install's calls go through (rest.py)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import re
import sys
from collections.abc import Callable
from typing import Any, NamedTuple

import aiohttp
from yarl import URL

from .limits import Clock

log = logging.getLogger("yerk-relay")

API, GATEWAY = "https://discord.com/api/v10", "wss://gateway.discord.gg/"
DISPATCH, HEARTBEAT, IDENTIFY, RESUME, RECONNECT, INVALID, HELLO, ACK = 0, 1, 2, 6, 7, 9, 10, 11
GUILDS, MESSAGES, CONTENT = 1, 1 << 9, 1 << 15
INTENTS = GUILDS | MESSAGES | CONTENT                     # no direct messages: Discord never sends the bot one
AGAIN = 4000                                              # closed by the relay with this, a session can be taken up again
NO_TOKEN, NO_INTENT = 4004, 4014
FINAL = (NO_TOKEN, 4010, 4011, 4012, 4013, NO_INTENT)     # the codes after which Discord says not to come back
IDENTIFIES = 900                                          # a day; at 1,000 Discord ends every session and resets the token
UNSEEN = 10_000                                           # channels remembered as not the bot's, the oldest forgotten first
# What an install is handed of an answer's headers. Without `Via` a Discord library does not wait a 429 out but fails the call at once.
PASSED = re.compile("content-type|retry-after|via|x-ratelimit-.*", re.I)


class Answer(NamedTuple):
    """What Discord answered: its status, its body, and those of its headers an install is handed."""
    status: int
    body: bytes
    headers: dict[str, str]


class Upstream:
    """`heard(kind, event)` is called with each event, `greeted(again)` at each new session, `again` when an earlier one was lost."""

    def __init__(self, token: str, api: str, gateway: str, agent: str, clock: Clock, heard: Callable[[str, dict[str, Any]], None],
                 greeted: Callable[[bool], None], retry: float) -> None:
        self.token, self.api, self.gateway, self.agent, self.clock = token, api.rstrip("/"), gateway, agent, clock
        self.heard, self.greeted, self.retry, self.intents, self.ready = heard, greeted, retry, INTENTS, asyncio.Event()
        self.user: dict[str, Any] = {}                    # the bot's own, from READY
        self.app: dict[str, Any] = {}                     # its application's id and flags
        self.channels: dict[str, str] = {}                # channel -> its server
        self.unseen: dict[str, None] = {}                 # channels Discord did not show the bot
        self.session, self.resume_at, self.seq = "", "", None
        self.identified, self.day = 0, clock.today()
        self.acked = self.alive = False
        self.http: aiohttp.ClientSession

    async def open(self) -> None:
        self.http = aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar(), headers={"User-Agent": self.agent},
                                          timeout=aiohttp.ClientTimeout(total=120, sock_connect=15))

    async def call(self, method: str, path: str, query: str = "", body: bytes = b"", kind: str = "", bot: bool = True) -> Answer:
        """One call to Discord. `path` and `query` go as they are, so whoever calls has checked and quoted them. With `bot` the bot's token
        goes on it; an interaction's answer carries none, its own token being in the path."""
        headers = {**({"Content-Type": kind} if kind else {}), **({"Authorization": f"Bot {self.token}"} if bot else {})}
        url = URL(f"{self.api}{path}{'?' + query if query else ''}", encoded=True)
        try:
            async with self.http.request(method, url, data=body or None, headers=headers, allow_redirects=False) as r:
                return Answer(r.status, await r.read(), {k: v for k, v in r.headers.items() if PASSED.fullmatch(k)})
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError):     # an install's library tries a 502 again by itself
            return Answer(502, b'{"message": "Discord did not answer", "code": 0}', {"Content-Type": "application/json"})

    async def run(self) -> str:
        """Connected until Discord says the bot may not be: returns why. A connection that drops is taken up again where it stopped, or begun
        again when Discord no longer has it, after a wait that grows while Discord does not answer."""
        tries = 0
        while True:
            if not self.session and not self._may_identify():
                await asyncio.sleep(60 * self.retry)
                continue
            code = await self._connection()
            if code == NO_INTENT and self.intents & CONTENT:
                self.intents = INTENTS & ~CONTENT
                log.warning("🟠 Discord refused the message content: rooms now read only what mentions the bot")
                continue
            if code in FINAL:
                return "Discord refused the bot's token" if code == NO_TOKEN else f"Discord refused the bot's connection, code {code}"
            tries = 0 if self.alive else tries + 1
            if code in (4007, 4009) or tries > 8:         # a session Discord no longer has, or an address gone for minutes
                self.session, self.seq = "", None
            await asyncio.sleep(min(60.0, 2.0 ** tries) * random.random() * self.retry)

    def _may_identify(self) -> bool:
        if self.day != self.clock.today():
            self.identified, self.day = 0, self.clock.today()
        if self.identified == IDENTIFIES:                 # said once: the count goes one past, and this one is not made either
            self.identified += 1
            log.error("🔴 not connecting again today: %d new sessions, and Discord resets the token at 1,000", IDENTIFIES)
        return self.identified < IDENTIFIES

    async def _connection(self) -> int:
        """One connection, from its HELLO to its end: the code it closed with, 0 when the network ended it."""
        self.alive, self.acked, beat = False, True, None
        url = URL(self.resume_at if self.session else self.gateway).with_query(v="10", encoding="json")
        try:                                              # no size limit: a large server's GUILD_CREATE is past aiohttp's 4 MiB
            async with self.http.ws_connect(url, max_msg_size=0, timeout=aiohttp.ClientWSTimeout(ws_close=2.0)) as ws:
                async for m in ws:
                    frame = json.loads(m.data)
                    if frame["op"] == HELLO:
                        beat = asyncio.create_task(self._beat(ws, frame["d"]["heartbeat_interval"] / 1000))
                    await self._hear(ws, frame)
                return ws.close_code or 0
        except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, OSError, TypeError, ValueError) as e:
            log.info("🟠 the connection to Discord ended: %s", type(e).__name__)        # its kind alone: its text could hold what was in a frame
            return 0
        finally:
            if beat:
                beat.cancel()

    async def _beat(self, ws: aiohttp.ClientWebSocketResponse, every: float) -> None:
        await asyncio.sleep(every * random.random())
        with contextlib.suppress(ConnectionError, aiohttp.ClientError):     # the connection went first: `_connection` sees it
            while self.acked:
                self.acked = False
                await ws.send_json({"op": HEARTBEAT, "d": self.seq})
                await asyncio.sleep(every)
            await ws.close(code=AGAIN)                    # Discord has gone quiet: the session is taken up on a new connection

    async def _hear(self, ws: aiohttp.ClientWebSocketResponse, frame: dict[str, Any]) -> None:
        op, d = frame["op"], frame.get("d")
        if op == DISPATCH:
            self.seq = frame["s"]
            self._dispatch(frame["t"], d)
        elif op == HELLO and self.session:
            await ws.send_json({"op": RESUME, "d": {"token": self.token, "session_id": self.session, "seq": self.seq}})
        elif op == HELLO:
            self.identified += 1
            about = {"os": sys.platform, "browser": "yerk-relay", "device": "yerk-relay"}
            await ws.send_json({"op": IDENTIFY, "d": {"token": self.token, "intents": self.intents, "properties": about, "compress": False}})
        elif op == HEARTBEAT:
            await ws.send_json({"op": HEARTBEAT, "d": self.seq})
        elif op == ACK:
            self.acked = True
        elif op in (RECONNECT, INVALID):
            if op == INVALID:
                self.session, self.seq = (self.session, self.seq) if d is True else ("", None)
                await asyncio.sleep(random.uniform(1, 5) * self.retry)       # the wait Discord asks for before the next try
            await ws.close(code=AGAIN)

    def _dispatch(self, kind: str, d: Any) -> None:
        self.alive = self.alive or kind in ("READY", "RESUMED")
        if kind == "READY":
            again, self.user, self.app = self.ready.is_set(), d["user"], {"id": str(d["application"]["id"]), "flags": d["application"].get("flags", 0)}
            self.session, self.resume_at = d["session_id"], d.get("resume_gateway_url") or self.gateway
            self.ready.set()
            self.greeted(again)
        elif kind != "RESUMED":
            try:
                self._learn(kind, d)
                self.heard(kind, d)
            except Exception as e:                        # one event that cannot be handed on ends no one's connection
                log.error("🔴 an event could not be handed on: %s", type(e).__name__)

    def _learn(self, kind: str, d: dict[str, Any]) -> None:
        if kind == "GUILD_CREATE":
            self.note(str(d["id"]), [*d.get("channels", []), *d.get("threads", [])])
        elif kind in ("CHANNEL_CREATE", "CHANNEL_UPDATE", "THREAD_CREATE", "THREAD_UPDATE") and d.get("guild_id"):
            self.note(str(d["guild_id"]), [d])
        elif kind == "THREAD_LIST_SYNC":
            self.note(str(d["guild_id"]), d.get("threads", []))
        elif kind in ("CHANNEL_DELETE", "THREAD_DELETE"):
            self.channels.pop(str(d["id"]), None)
        elif kind == "GUILD_DELETE" and not d.get("unavailable"):
            self.channels = {c: g for c, g in self.channels.items() if g != str(d["id"])}

    def note(self, server: str, channels: list[dict[str, Any]]) -> None:
        for c in channels:
            self.channels[str(c["id"])] = server
            self.unseen.pop(str(c["id"]), None)

    def not_seen(self, channel: str) -> None:
        self.unseen[channel] = None
        if len(self.unseen) > UNSEEN:
            del self.unseen[next(iter(self.unseen))]
