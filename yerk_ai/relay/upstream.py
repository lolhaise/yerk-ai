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
from collections import deque
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any, NamedTuple

import aiohttp
from yarl import URL

from .body import parsed
from .limits import Clock

log = logging.getLogger("yerk-relay")

API, GATEWAY = "https://discord.com/api/v10", "wss://gateway.discord.gg/"
DISPATCH, HEARTBEAT, IDENTIFY, RESUME, RECONNECT, INVALID, HELLO, ACK = 0, 1, 2, 6, 7, 9, 10, 11
GUILDS, MESSAGES, CONTENT = 1, 1 << 9, 1 << 15
INTENTS = GUILDS | MESSAGES | CONTENT                     # no direct messages: Discord never sends the bot one
AGAIN = 4000                                              # closed by the relay with this, a session can be taken up again
NO_TOKEN, NO_INTENT = 4004, 4014
FINAL = (NO_TOKEN, 4010, 4011, 4012, 4013, NO_INTENT)     # the codes after which Discord says not to come back
IDENTIFIES = 900                                          # in any 24 hours; at 1,000 Discord ends every session and resets the token
UNSEEN = 10_000                                           # channels remembered as not the bot's, the oldest forgotten first
MOST = 2000                                               # channels of one server in the map, the oldest threads out first
THREADS = (10, 11, 12)                                    # the types of a channel that is one
PIECE = 64 * 1024                                         # what is written of a body at a time
# What an install is handed of the bot's user: what any member of its server can see of it. A library has a default for all but the first four.
USER = ("id", "username", "discriminator", "avatar", "global_name", "banner", "accent_color", "avatar_decoration_data", "primary_guild", "public_flags",
        "bot", "system")
# What an install is handed of an answer's headers. Without `Via` a Discord library does not wait a 429 out but fails the call at once.
PASSED = re.compile("content-type|retry-after|via|x-ratelimit-.*", re.I)


class Answer(NamedTuple):
    """What Discord answered: its status, its body, and those of its headers an install is handed."""
    status: int
    body: bytes
    headers: dict[str, str]

    def header(self, name: str) -> str:
        return next((v for k, v in self.headers.items() if k.lower() == name), "")

    def read(self) -> dict[str, Any] | None:
        """The object of JSON it is, as every refusal of Discord's API is; None for a page, which is what stands in front of Discord speaking."""
        try:
            said = parsed(self.body)
        except (RecursionError, ValueError):
            return None
        return said if isinstance(said, dict) else None

    def everyones(self) -> bool:
        """Whether it is Discord's 429 to the whole bot."""
        return self.status == 429 and (self.read() or {}).get("global") is True

    def wait(self, most: float) -> float:
        """The seconds it asks for before another call, `most` at most and where it names none."""
        for wait in ((self.read() or {}).get("retry_after"), self.header("retry-after")):
            with contextlib.suppress(TypeError, ValueError):
                if float(wait or 0) > 0:
                    return min(float(wait or 0), most)
        return most


SILENT = Answer(502, b'{"message": "Discord did not answer", "code": 0}', {"Content-Type": "application/json"})


async def flow(pieces: Sequence[bytes | memoryview]) -> AsyncIterator[bytes | memoryview]:
    """A body a little at a time: a large one is neither copied nor written in one go."""
    for piece in pieces:
        for at in range(0, len(piece), PIECE):
            yield piece[at:at + PIECE]


class Upstream:
    """`heard(kind, event)` is called with each event, `greeted(again)` at each new session, `again` when an earlier one was lost."""

    deaf = 90.0                                           # seconds without a frame, a HELLO too, that end a connection; a heartbeat's answer comes every 41

    def __init__(self, token: str, api: str, gateway: str, agent: str, clock: Clock, heard: Callable[[str, dict[str, Any]], None],
                 greeted: Callable[[bool], None], retry: float) -> None:
        self.token, self.api, self.gateway, self.agent, self.clock = token, api.rstrip("/"), gateway, agent, clock
        self.heard, self.greeted, self.retry, self.intents, self.ready = heard, greeted, retry, INTENTS, asyncio.Event()
        self.user: dict[str, Any] = {}                    # the bot's own, from READY
        self.app: dict[str, Any] = {}                     # its application's id and flags
        self.channels: dict[str, str] = {}                # channel -> its server
        self.of: dict[str, dict[str, bool]] = {}          # and a server -> its channels, whether each is a thread
        self.unseen: dict[str, None] = {}                 # channels Discord did not show the bot
        self.session, self.resume_at, self.seq = "", "", None
        self.began: deque[float] = deque(maxlen=IDENTIFIES)      # when each new session began
        self.acked = self.alive = self.full = False
        self.http: aiohttp.ClientSession

    async def open(self) -> None:
        # no limit of aiohttp's own: at its hundred connections the bot's gateway would wait behind installs' calls (limits.py bounds those)
        self.http = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0), cookie_jar=aiohttp.DummyCookieJar(),
                                          headers={"User-Agent": self.agent}, timeout=aiohttp.ClientTimeout(total=120, sock_connect=15))

    async def call(self, method: str, path: str, query: str = "", body: Sequence[bytes | memoryview] = (), kind: str = "", bot: bool = True,
                   within: float = 120.0) -> Answer:
        """One call to Discord, answered `within` so many seconds. `path` and `query` go as they are, so whoever calls has checked and quoted them.
        With `bot` the bot's token goes on it; an interaction's answer carries none, its own token being in the path. The token comes back in no
        answer."""
        headers = {**({"Content-Type": kind} if kind else {}), **({"Authorization": f"Bot {self.token}"} if bot else {})}
        data = (body[0] if body else None) if len(body) < 2 else flow(body)
        if len(body) > 1:
            headers["Content-Length"] = str(sum(map(len, body)))
        url = URL(f"{self.api}{path}{'?' + query if query else ''}", encoded=True)
        try:
            async with self.http.request(method, url, data=data, headers=headers, allow_redirects=False,
                                         timeout=aiohttp.ClientTimeout(total=within, sock_connect=15)) as r:
                text = await r.read()
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError):     # an install's library tries a 502 again by itself
            return SILENT
        if self.token.encode() in text or any(self.token in k or self.token in v for k, v in r.headers.items()):
            log.error("🔴 an answer of Discord's held the bot's token: it was handed to no one")
            return SILENT
        return Answer(r.status, text, {k: v for k, v in r.headers.items() if PASSED.fullmatch(k)})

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
        full = len(self.began) == IDENTIFIES and self.began[0] > self.clock.now() - 86400
        if full and not self.full:
            log.error("🔴 not connecting again for now: %d new sessions in 24 hours, and Discord resets the token at 1,000", IDENTIFIES)
        self.full = full
        return not full

    async def _connection(self) -> int:
        """One connection, from its HELLO to its end: the code it closed with, 0 when the network ended it."""
        self.alive, self.acked, beat = False, True, None
        url = URL(self.resume_at if self.session else self.gateway).with_query(v="10", encoding="json")
        try:                                              # no size limit: a large server's GUILD_CREATE is past aiohttp's 4 MiB
            async with asyncio.timeout(self.deaf):
                ws = await self.http.ws_connect(url, max_msg_size=0, timeout=aiohttp.ClientWSTimeout(ws_receive=self.deaf, ws_close=2.0))
            async with ws:
                try:
                    async for m in ws:
                        frame = json.loads(m.data)
                        if frame["op"] == HELLO:
                            beat = asyncio.create_task(self._beat(ws, frame["d"]["heartbeat_interval"] / 1000))
                        await self._hear(ws, frame)
                except asyncio.TimeoutError:              # silence
                    await ws.close(code=AGAIN)
                    raise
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
            self.began.append(self.clock.now())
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
            again, self.app = self.ready.is_set(), {"id": str(d["application"]["id"]), "flags": d["application"].get("flags", 0)}
            self.user = {k: d["user"][k] for k in USER if k in d["user"]}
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
            self._gone(str(d["id"]))
        elif kind == "GUILD_DELETE" and not d.get("unavailable"):
            for c in [*self.of.get(str(d["id"]), ())]:
                self._gone(c)

    def note(self, server: str, channels: list[dict[str, Any]]) -> None:
        """The server's channels as Discord gives them. A thread that is put away leaves the map, where it would stay for good."""
        for c in channels:
            self._gone(cid := str(c["id"]))
            self.unseen.pop(cid, None)
            if not (c.get("thread_metadata") or {}).get("archived"):
                self.channels[cid] = server
                self.of.setdefault(server, {})[cid] = c.get("type") in THREADS
        if (over := len(mine := self.of.get(server, {})) - MOST) > 0:
            for cid in sorted(mine, key=lambda c: (not mine[c], int(c)))[:over]:
                self._gone(cid)

    def _gone(self, channel: str) -> None:
        if (server := self.channels.pop(channel, None)) is not None:
            del self.of[server][channel]
            if not self.of[server]:
                del self.of[server]

    def not_seen(self, channel: str) -> None:
        self.unseen[channel] = None
        if len(self.unseen) > UNSEEN:
            del self.unseen[next(iter(self.unseen))]
