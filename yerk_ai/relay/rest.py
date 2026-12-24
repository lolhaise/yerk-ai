"""The calls an install makes, and the wall each goes through before the bot's token is put on it: the few Discord calls Yerk AI
needs, each on the install's own server alone. Everything else is refused here and never reaches Discord. A body is read for the one
field that can point at another server's message and goes up as the relay wrote it anew (body.py), as a call's query does; it is not written
down, logged or kept after the call. A call waits here for its turn (limits.py), and a server's pairing can end while it does: that is looked at
again right before the call goes up and once it is back."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from typing import TYPE_CHECKING, Any, NamedTuple
from urllib.parse import quote, unquote

from aiohttp import web

from .body import JSON, Body, TooLong, longest, parsed, read as read_body
from .limits import Load, Meter
from .table import digest
from .upstream import CONTENT, Answer
from .wire import Handed

if TYPE_CHECKING:
    from .__main__ import Relay

log = logging.getLogger("yerk-relay")

BASE = "/api/v10"
SLOW = 60.0                                               # seconds a body has to come, and an answer to be taken
FAR = 30.0                                                # a wait for everyone that is longer is told, not waited out in the relay
CHANNEL, SERVER, ANSWER = "channel", "server", "answer"   # what a call is checked against: its channel, its server, its interaction
ID = r"[1-9][0-9]{0,19}"
PARTS = {**dict.fromkeys("cguaim", ID), "e": r"[^/]{1,200}", "t": r"[^/]{1,900}", "o": rf"{ID}|@original"}
FIRST = "/interactions/{i}/{t}/callback"                  # the answer to an interaction that Discord gives three seconds
# Each call, what it is checked against, and the names its query may have: those the Discord library and Yerk send.
CALLS = tuple((how.split(), path, wall, asks.split(), re.compile(re.sub(r"\{(\w)\}", lambda m: f"(?P<{m[1]}>{PARTS[m[1]]})", path)))
              for how, path, wall, asks in (
    ("GET", "/channels/{c}", CHANNEL, ""),
    ("GET", "/channels/{c}/messages", CHANNEL, "limit before after around"),
    ("POST", "/channels/{c}/messages", CHANNEL, ""),
    ("GET PATCH DELETE", "/channels/{c}/messages/{m}", CHANNEL, ""),
    ("PUT DELETE", "/channels/{c}/messages/{m}/reactions/{e}/@me", CHANNEL, ""),
    ("POST", "/channels/{c}/typing", CHANNEL, ""),
    ("GET", "/guilds/{g}", SERVER, "with_counts"),
    ("GET", "/guilds/{g}/channels", SERVER, ""),
    ("GET", "/guilds/{g}/members/{u}", SERVER, ""),
    ("GET PUT", "/applications/{a}/guilds/{g}/commands", SERVER, ""),
    ("POST", FIRST, ANSWER, "with_response"),
    ("POST", "/webhooks/{a}/{t}", ANSWER, "wait thread_id with_components"),
    ("GET PATCH DELETE", "/webhooks/{a}/{t}/messages/{o}", ANSWER, "thread_id")))
ASKED = re.compile(r"(\w+)=([A-Za-z0-9_]{1,32})", re.ASCII)
# The two parts of a path that are no id, as they read once unquoted: neither can be taken for more of the path. A reaction is
# `name:id` for a server's own, else an emoji's characters; a token is an interaction's.
TEXTS = {"e": re.compile(rf"(?:a?:)?\w{{1,32}}:{ID}|[^\sA-Za-z/\\.%?&\x00-\x1f\x7f\ufffd]{{1,32}}", re.ASCII),
         "t": re.compile(r"(?!\.+$)[A-Za-z0-9._~=+-]{1,600}")}
WORDS = {401: "401: Unauthorized", 403: "Missing Access", 408: "The body took too long", 413: "Request entity too large",
         502: "Discord is not connected yet"}
CODES = {403: 50001, 413: 40005}                          # Discord's own codes, so an install's library says what it always says


class Call(NamedTuple):
    """One call an install may make, as it was checked: `path` and `query` are put together again from the parts that were, never passed on as they
    came."""
    method: str
    route: str
    wall: str
    parts: dict[str, str]
    query: str

    @property
    def path(self) -> str:
        return self.route.format(**{k: quote(v, safe="@") for k, v in self.parts.items()})


def said(body: Any, status: int = 200, headers: dict[str, str] | None = None) -> web.Response:
    """An answer of the relay's own. Its type reads exactly `application/json`: with the charset aiohttp adds, the Discord library reads text."""
    return web.Response(body=json.dumps(body).encode(), status=status, headers={"Content-Type": "application/json", **(headers or {})})


def slow(wait: float, again: bool = True) -> web.Response:
    """Discord's own 429. `Via` makes a Discord library wait `retry_after` seconds and ask again; without it the call fails at once, as it
    should for a long pause, where every call of the install would hang."""
    wait = math.ceil(round(wait * 1000, 3)) / 1000        # to the next whole millisecond; the clock's last bits are none: 0.2 s is said 0.2, not 0.201
    return said({"message": "You are being rate limited.", "retry_after": wait, "global": False}, 429,
                {"Retry-After": str(math.ceil(wait)), **({"Via": "1.1 yerk-relay"} if again else {})})


def key_of(request: web.Request) -> str:
    """The key a call carries, as a Discord library sends a token (`Bot <key>`) or alone."""
    return request.headers.get("Authorization", "").removeprefix("Bot ").strip()


def read(method: str, path: str, query: str) -> Call | None:
    """The call this is, None when it is none an install may make."""
    for methods, route, wall, asks, shape in CALLS:
        if method in methods and (m := shape.fullmatch(path)):
            parts = m.groupdict()
            for k in TEXTS.keys() & parts.keys():
                if not TEXTS[k].fullmatch(text := unquote(parts[k])):     # what is not UTF-8 reads as U+FFFD, which neither takes
                    return None
                parts[k] = text
            asked = [ASKED.fullmatch(a) for a in query.split("&")] if query else []
            names = [a[1] for a in asked if a and a[1] in asks]
            if len({*names}) < len(asked):                # a name twice, one the call does not take, or a value that is no number or word
                return None
            return Call(method, route, wall, parts, "&".join(f"{a[1]}={a[2]}" for a in asked if a))
    return None


async def given(request: web.Request, answer: web.Response) -> None:
    """The answer, until the install has taken it: one it never reads is its call still under way, and is dropped after as long as a body has."""
    taken = False
    try:
        async with asyncio.timeout(SLOW):
            await answer.prepare(request)
            await answer.write_eof()
            taken = True
    except (ConnectionError, TimeoutError):
        pass
    finally:
        if not taken and request.transport:               # what is left of it goes with the connection
            request.transport.abort()


class Rest:
    def __init__(self, relay: Relay) -> None:
        self.relay = relay
        self.asking: dict[tuple[str, str], asyncio.Task[tuple[Answer, str | None]]] = {}      # a server's look at a channel -> the one call that asks

    def refuse(self, status: int, call: Call | None, install: str) -> web.Response:
        what = f"{call.method} {call.route}" if call else "a call the relay does not pass on"
        self.relay.often(f"🔴 refused: {what}, {status}, install {install[:8]}" if install else f"🔴 refused: {status}, no key the relay knows")
        return said({"message": WORDS[status], "code": CODES.get(status, 0)}, status)

    def _turn(self, request: web.Request, meter: Meter, size: int) -> float:
        """The seconds until this call's turn in its server's buckets, 0 for now; told one when there is no room for it."""
        mark = f"{request.method} {request.rel_url.raw_path_qs} {request.content_length}"
        return meter.turn(mark, self.relay.clock.now(), self.relay.line.share(), meter.room(size))

    def _first(self, call: Call, held: Handed | None) -> bool:
        """Whether this goes straight up: the first answer to an interaction, which a person waits for, has three seconds, and Discord counts it toward
        no limit of the bot's. Not while the relay's address is shut out."""
        return held is not None and held.first and call.route == FIRST and not self.relay.shut

    async def _taken(self, request: web.Request, most: int, load: Load) -> bytearray:
        """A call's body, whole. It is taken by hand, since aiohttp's own reading would hold it twice; each byte counts, of one that breaks off too."""
        body = bytearray()
        try:
            async with asyncio.timeout(SLOW):
                async for piece in request.content.iter_any():
                    body += piece
                    load.add(len(piece))
                    if len(body) > most:
                        raise TooLong
        finally:
            load.meter.flow.spend(self.relay.clock.now(), len(body))
        return body

    async def handle(self, request: web.Request) -> web.Response:
        """Any call under /api/v10: whose it is, then its turn in that server's buckets, then what it is, then whether it is on that server."""
        path = request.rel_url.raw_path.removeprefix(BASE)
        call, key, now = read(request.method, path, request.rel_url.raw_query_string), key_of(request), self.relay.clock.now()
        held = self.relay.wires.handed.get(call.parts["t"]) if call and call.wall == ANSWER else None
        held = held if held and held.until > now else None               # an interaction's token lives as long as Discord says
        install = digest(key) if key else held.install if held else ""   # a library puts no key on an interaction's answer
        if (server := self.relay.table.server(install)) is None:
            return self.refuse(401, call, "")
        meter = self.relay.meter(server)
        if left := meter.paused(now):
            return slow(left, again=False)
        most = longest(request.headers.get("Content-Type", "")) if request.can_read_body else 0
        size = most if request.content_length is None else request.content_length
        if wait := self._turn(request, meter, min(size, most)):
            return slow(wait)
        if not self.relay.up.ready.is_set():
            return self.refuse(502, call, install)
        if request.method == "GET" and (own := self._own(path)):
            return said(own)
        if call is None or request.can_read_body and not most:
            return self.refuse(403, call, install)
        if size > most:
            return self.refuse(413, call, install)
        if (left := self.relay.line.held - now) > FAR and not self._first(call, held):
            return slow(left)
        with meter.under_way(size) as load:
            answer = await self._pass(request, call, install, server, held, most, load)
            if answer is None or self.relay.table.server(install) != server:     # put out meanwhile: what Discord said is not its to read
                answer = self.refuse(401, call, install)
            await given(request, answer)
        return answer

    async def _pass(self, request: web.Request, call: Call, install: str, server: str, held: Handed | None, most: int, load: Load) -> web.Response | None:
        """The wall, the body's bytes, its turn toward Discord, what the body says, and the call made; None when the server is the install's no more. The
        turn comes before the body is parsed, since that is everyone's time too."""
        relay, meter, body = self.relay, self.relay.meter(server), Body()
        if no := await self._wall(call, install, server, held):
            return no
        try:
            raw = await self._taken(request, most, load) if most else bytearray()
            if held and self._first(call, held):
                held.first = False
            else:
                await relay.line.turn(server, len(raw))
            if most:
                body = read_body(request.headers["Content-Type"], raw, install, lambda n: meter.bucket.spend(relay.clock.now(), n // relay.limits.heavy))
        except (RecursionError, TimeoutError, ValueError) as e:
            return self.refuse(413 if isinstance(e, TooLong) else 408 if isinstance(e, TimeoutError) else 403, call, install)
        if most and (no := await self._pointed(call, install, server, body, len(raw))):
            return no
        now = relay.clock.now()
        if left := meter.paused(now):
            return slow(left, again=False)
        if request.transport is None or request.transport.is_closing():
            raise ConnectionResetError                    # whoever asked has gone, and may ask again
        if held and held.until <= now:
            return self.refuse(403, call, install)
        if relay.table.server(install) != server:         # the last look: nothing is waited for between it and the call
            return None
        kind, pieces = body.sent()
        del body                                          # what was parsed is a score of times its text, and Discord may take long
        # in a task of its own, begun at once: a call that is dropped here is one Discord has, and may refuse, all the same
        up = asyncio.eager_task_factory(asyncio.get_running_loop(), relay.call(server, call.method, call.path, call.query, pieces, kind, call.wall != ANSWER))
        relay.rise(up, len(raw))
        answer = await asyncio.shield(up)
        load.answer(len(answer.body))
        return web.Response(**answer._asdict())           # Discord's as it came

    def _own(self, path: str) -> dict[str, Any] | None:
        """What the relay answers itself, from the READY Discord gave the bot. The application's own page is never asked of Discord for an
        install: it names the person the bot belongs to. Its eight fields are those a Discord library's login reads."""
        up, gateway = self.relay.up, {"url": self.relay.wss}
        if path == "/oauth2/applications/@me":
            owner = {k: up.user.get(k) for k in ("id", "username", "discriminator", "avatar")}
            return {**up.app, "name": up.user.get("username", ""), "description": "", "icon": None, "bot_public": True, "bot_require_code_grant": False,
                    "verify_key": "", "owner": owner}
        limit = {"total": 1000, "remaining": 1000, "reset_after": 0, "max_concurrency": 1}
        return {"/users/@me": up.user, "/gateway": gateway, "/gateway/bot": {**gateway, "shards": 1, "session_start_limit": limit}}.get(path)

    async def _wall(self, call: Call, install: str, server: str, held: Handed | None) -> web.Response | None:
        """None for a call on the install's own server, else the answer that refuses it."""
        p, app = call.parts, self.relay.up.app["id"]
        if call.wall == CHANNEL:
            return await self._channel(p["c"], call, install, server)
        own = p["g"] == server if call.wall == SERVER else held is not None and held.install == install and p.get("i", held.id) == held.id
        return None if own and p.get("a", app) == app else self.refuse(403, call, install)

    async def _channel(self, channel: str, call: Call, install: str, server: str) -> web.Response | None:
        """Whether the channel is in the install's server: the map says, else Discord is asked once and its answer, a refusal too, remembered."""
        up = self.relay.up
        there = up.channels.get(channel)
        if there is None and channel not in up.unseen:
            if (look := (server, channel)) not in self.asking:    # one, however many of its calls wait for it; another server's waits in its own queue
                self.asking[look] = task = asyncio.create_task(self._look(channel, server))
                task.add_done_callback(lambda _: self.asking.pop(look, None))
            answer, there = await asyncio.shield(self.asking[look])
            if answer.status == 429 or answer.status >= 500:      # it says nothing of whose the channel is: tried again by the install
                return web.Response(**answer._asdict())
            there = there or up.channels.get(channel)             # made while Discord was asked
        return None if there == server else self.refuse(403, call, install)

    async def _look(self, channel: str, server: str) -> tuple[Answer, str | None]:
        """What Discord says of a channel, and the server it is in."""
        answer = await self.relay.read(server, f"/channels/{channel}")
        found = (answer.read() or {}) if answer.status == 200 else {}
        if there := found.get("guild_id"):
            self.relay.up.note(str(there), [found])
            return answer, str(there)
        if answer.status in (200, 400, 403, 404):                 # a direct message, or a channel that is not the bot's to see
            self.relay.up.not_seen(channel)
        return answer, None

    async def _pointed(self, call: Call, install: str, server: str, body: Body, size: int) -> web.Response | None:
        """A message that answers or forwards another: that one too has to be in the install's own server. A forward copies it into the post, with
        the bot's eyes. The wall is for any body, though Discord's pages name a reference on a room's message alone."""
        if len(body.refs) > 1 or not isinstance(body.data, dict) and call.route == "/channels/{c}/messages":
            return self.refuse(403, call, install)
        if not body.refs:
            return None
        ref = body.refs[0] if isinstance(body.refs[0], dict) else {"guild_id": "none"}
        there, channel = str(ref.get("guild_id") or server), str(ref.get("channel_id") or call.parts.get("c"))
        if there != server or not re.fullmatch(ID, channel):
            return self.refuse(403, call, install)
        known = channel in self.relay.up.channels
        no = await self._channel(channel, call, install, server)
        if no is None and not known:
            await self.relay.line.turn(server, size)              # many may have waited for that one look: each goes up in a turn of its own
        return no

    async def rooms(self, request: web.Request) -> web.Response:
        """PUT /relay/v1/rooms: every channel whose messages the install wants, given again at each connect; until then no message goes to it."""
        install = self.relay.install(request)
        server = self.relay.table.servers[install]
        meter, size = self.relay.meter(server), JSON if request.content_length is None else request.content_length
        if wait := self._turn(request, meter, min(size, JSON)):
            return slow(wait)
        if size > JSON:
            return self.refuse(413, None, install)
        if (left := self.relay.line.held - self.relay.clock.now()) > FAR:
            return slow(left)
        try:
            with meter.under_way(size) as load:
                raw = await self._taken(request, JSON, load)
                await self.relay.line.turn(server)
                meter.bucket.spend(self.relay.clock.now(), len(raw) // self.relay.limits.heavy)
                given = parsed(raw)["channels"]
            channels = frozenset(map(str, given)) if isinstance(given, list) and len(given) <= 1000 else frozenset({""})
        except (TimeoutError, TooLong) as e:
            return self.refuse(413 if isinstance(e, TooLong) else 408, None, install)
        except (KeyError, RecursionError, TypeError, ValueError):
            channels = frozenset({""})
        if not all(re.fullmatch(ID, c) for c in channels):
            return said({"message": "channels: a list of channel ids", "code": 0}, 400)
        if self.relay.table.server(install) != server:            # put out while they came: nothing is held for it
            return self.refuse(401, None, install)
        self.relay.wires.rooms[install] = channels
        return said({"channels": sorted(channels)})

    async def mode(self, request: web.Request) -> web.Response:
        """GET /relay/v1/mode: whether a room reads every message, or only what mentions the bot since Discord refused the rest."""
        self.relay.install(request)
        return said({"messages": "all" if self.relay.up.intents & CONTENT else "mentions"})

    async def health(self, request: web.Request) -> web.Response:
        """GET /relay/v1/health, the one call that needs no key."""
        return said({"ok": True})
