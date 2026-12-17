"""The calls an install makes, and the wall each goes through before the bot's token is put on it: the few Discord calls Yerk AI
needs, each on the install's own server alone. Everything else is refused here and never reaches Discord. A body is read once, for
the one field that can point at another server's message, and is not written, logged or kept after the call."""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from typing import TYPE_CHECKING, Any, NamedTuple
from urllib.parse import quote, unquote

from aiohttp import web

from .table import digest
from .upstream import CONTENT, Answer
from .wire import Handed

if TYPE_CHECKING:
    from .__main__ import Relay

log = logging.getLogger("yerk-relay")

BASE = "/api/v10"
BODY = 25 * 1024 * 1024                                   # a call's body, at most
CHANNEL, SERVER, ANSWER = "channel", "server", "answer"   # what a call is checked against: its channel, its server, its interaction
ID = r"[1-9][0-9]{0,19}"
PARTS = {**dict.fromkeys("cguaim", ID), "e": r"[^/]{1,200}", "t": r"[^/]{1,900}", "o": rf"{ID}|@original"}
CALLS = tuple((how.split(), path, wall, re.compile(re.sub(r"\{(\w)\}", lambda m: f"(?P<{m[1]}>{PARTS[m[1]]})", path))) for how, path, wall in (
    ("GET", "/channels/{c}", CHANNEL),
    ("GET POST", "/channels/{c}/messages", CHANNEL),
    ("GET PATCH DELETE", "/channels/{c}/messages/{m}", CHANNEL),
    ("PUT DELETE", "/channels/{c}/messages/{m}/reactions/{e}/@me", CHANNEL),
    ("POST", "/channels/{c}/typing", CHANNEL),
    ("GET", "/guilds/{g}", SERVER),
    ("GET", "/guilds/{g}/channels", SERVER),
    ("GET", "/guilds/{g}/members/{u}", SERVER),
    ("GET PUT", "/applications/{a}/guilds/{g}/commands", SERVER),
    ("POST", "/interactions/{i}/{t}/callback", ANSWER),
    ("POST", "/webhooks/{a}/{t}", ANSWER),
    ("GET PATCH DELETE", "/webhooks/{a}/{t}/messages/{o}", ANSWER)))
# The two parts of a path that are no id, as they read once unquoted: neither can be taken for more of the path. A reaction is
# `name:id` for a server's own, else an emoji's characters; a token is an interaction's.
TEXTS = {"e": re.compile(rf"(?:a?:)?\w{{1,32}}:{ID}|[^\sA-Za-z/\\.%?&\x00-\x1f\x7f\ufffd]{{1,32}}", re.ASCII),
         "t": re.compile(r"(?!\.+$)[A-Za-z0-9._~=+-]{1,600}")}
# The head of a form's part, whole: its name, a file's own name, a type that says no other charset, and nothing else a reader could heed.
TYPE = rb"(?:\r\n(?i:content-type): ?[\w.+/-]+(?:; ?charset=utf-8)?)?"
PART = re.compile(TYPE + rb'\r\n(?i:content-disposition): ?form-data; ?name="(payload_json|files\[\d{1,2}\])"'
                  rb'(?:; ?filename="(?:[^"\\\r\n]|\\[^\r\n])*")?(?:; ?filename\*=[^;\s]+)?' + TYPE)
WORDS = {401: "401: Unauthorized", 403: "Missing Access", 413: "Request entity too large", 502: "Discord is not connected yet"}
CODES = {403: 50001, 413: 40005}                          # Discord's own codes, so an install's library says what it always says


class Call(NamedTuple):
    """One call an install may make, as it was checked: `path` is put together again from the parts that were, never passed on as it came."""
    method: str
    route: str
    wall: str
    parts: dict[str, str]

    @property
    def path(self) -> str:
        return self.route.format(**{k: quote(v, safe="@") for k, v in self.parts.items()})


def said(body: Any, status: int = 200, headers: dict[str, str] | None = None) -> web.Response:
    """An answer of the relay's own. Its type reads exactly `application/json`: with the charset aiohttp adds, the Discord library reads text."""
    return web.Response(body=json.dumps(body).encode(), status=status, headers={"Content-Type": "application/json", **(headers or {})})


def slow(wait: float, again: bool = True) -> web.Response:
    """Discord's own 429. `Via` makes a Discord library wait `retry_after` seconds and ask again; without it the call fails at once, as it
    should for a long pause, where every call of the install would hang."""
    wait = math.ceil(wait * 1000) / 1000
    return said({"message": "You are being rate limited.", "retry_after": wait, "global": False}, 429,
                {"Retry-After": str(math.ceil(wait)), **({"Via": "1.1 yerk-relay"} if again else {})})


def key_of(request: web.Request) -> str:
    """The key a call carries, as a Discord library sends a token (`Bot <key>`) or alone."""
    return request.headers.get("Authorization", "").removeprefix("Bot ").strip()


def read(method: str, path: str) -> Call | None:
    """The call this is, None when it is none an install may make."""
    for methods, route, wall, shape in CALLS:
        if method in methods and (m := shape.fullmatch(path)):
            parts = m.groupdict()
            for k in TEXTS.keys() & parts.keys():
                if not TEXTS[k].fullmatch(text := unquote(parts[k])):     # what is not UTF-8 reads as U+FFFD, which neither takes
                    return None
                parts[k] = text
            return Call(method, route, wall, parts)
    return None


def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """A JSON object whose keys each stand once: of two, Discord might read the one this did not."""
    if len(d := dict(pairs)) != len(pairs):
        raise ValueError
    return d


def form(kind: str, body: bytes) -> bytes:
    """A form's `payload_json`, `{}` for a form without one. ValueError for a form with any part but that and `files[n]`, or with its
    boundary anywhere but between two parts: what is read here has to be what Discord reads."""
    m = re.search(r'boundary="?([^\s";]{1,70})"?\s*$', kind)
    first, *pieces = body.split(b"--" + m[1].encode()) if m else [b"-"]
    if first or len(pieces) < 2 or pieces.pop() not in (b"--", b"--\r\n"):
        raise ValueError
    found: list[bytes] = []
    for piece in pieces:
        head, gap, content = piece.partition(b"\r\n\r\n")
        if not (part := PART.fullmatch(head)) or not gap or not content.endswith(b"\r\n"):
            raise ValueError
        found += [content[:-2]] if part[1] == b"payload_json" else []
    if len(found) > 1:
        raise ValueError
    return found[0] if found else b"{}"


def points_at(kind: str, body: bytes) -> dict[str, Any]:
    """The `message_reference` of a message about to be posted, the channel and server of a message it answers or forwards, `{}` for none.
    A forward copies that message into the post, so it has to be one of the install's own server. ValueError for a body not read whole."""
    data = json.loads((form(kind, body) if kind.startswith("multipart/") else body).decode(), object_pairs_hook=once)
    ref = data.get("message_reference") if isinstance(data, dict) else ""
    if ref is not None and not isinstance(ref, dict):
        raise ValueError
    return ref or {}


class Rest:
    def __init__(self, relay: Relay) -> None:
        self.relay = relay
        self.asking: dict[str, asyncio.Task[Answer]] = {}         # a channel being looked up -> the one call that asks

    def refuse(self, status: int, call: Call | None, install: str) -> web.Response:
        what, whose = f"{call.method} {call.route}" if call else "a call the relay does not pass on", f"install {install[:8]}" if install else "no key"
        log.info("🔴 refused: %s, %d, %s", what, status, whose)
        return said({"message": WORDS[status], "code": CODES.get(status, 0)}, status)

    async def handle(self, request: web.Request) -> web.Response:
        """Any call under /api/v10: whose it is, then its turn, then what it is, then whether it is on that install's own server."""
        path = request.rel_url.raw_path.removeprefix(BASE)
        call, key, now = read(request.method, path), key_of(request), self.relay.clock.now()
        held = self.relay.wires.handed.get(call.parts["t"]) if call and call.wall == ANSWER else None
        held = held if held and held.until > now else None               # an interaction's token lives as long as Discord says
        install = digest(key) if key else held.install if held else ""   # a library puts no key on an interaction's answer
        if (server := self.relay.table.server(install)) is None:
            return self.refuse(401, call, install)
        up, meter = self.relay.up, self.relay.meter(install)
        if left := meter.paused(now):
            return slow(left, again=False)
        mark = f"{request.method} {request.rel_url.raw_path_qs} {request.content_length}"
        due, through = meter.claim(mark, now)
        if not due and (wait := meter.turn(mark, now)):
            return slow(wait)
        if not up.ready.is_set():
            return self.refuse(502, call, install)
        if request.method == "GET" and (own := self._own(path)):
            return said(own)
        if call is None:
            return self.refuse(403, call, install)
        if no := await self._wall(call, install, server, held):
            return no
        kind = request.headers.get("Content-Type", "")
        try:
            body = None if (request.content_length or 0) > BODY else await request.read()
        except web.HTTPRequestEntityTooLarge:
            body = None
        if body is None or body and request.content_type not in ("application/json", "multipart/form-data"):
            return self.refuse(413 if body is None else 403, call, install)
        if (call.method, call.route) == ("POST", "/channels/{c}/messages") and (no := await self._pointed(call, install, server, kind, body)):
            return no
        bot = call.wall != ANSWER                                 # Discord counts no answer to an interaction toward the bot's second
        if bot and not through and (wait := meter.turn(mark, self.relay.clock.now(), self.relay.second)):
            return slow(wait)
        answer = await up.call(call.method, call.path, request.rel_url.raw_query_string, body, kind, bot)
        self.relay.count(install, answer)
        return web.Response(**answer._asdict())                   # Discord's as it came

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
        own = p["g"] == server if call.wall == SERVER else held is None or held.install == install and p.get("i", held.id) == held.id
        return None if own and p.get("a", app) == app else self.refuse(403, call, install)

    async def _channel(self, channel: str, call: Call, install: str, server: str) -> web.Response | None:
        """Whether the channel is in the install's server: the map says, else Discord is asked once and its answer, a refusal too, remembered."""
        up = self.relay.up
        if channel not in up.channels and channel not in up.unseen:
            if channel not in self.asking:                        # one look, however many calls wait for it
                self.asking[channel] = task = asyncio.create_task(self._look(channel, install))
                task.add_done_callback(lambda _: self.asking.pop(channel, None))
            answer = await asyncio.shield(self.asking[channel])
            if answer.status == 429 or answer.status >= 500:      # it says nothing of whose the channel is: tried again by the install
                return web.Response(**answer._asdict())
        return None if up.channels.get(channel) == server else self.refuse(403, call, install)

    async def _look(self, channel: str, install: str) -> Answer:
        answer = await self.relay.read(install, f"/channels/{channel}")
        found = json.loads(answer.body) if answer.status == 200 else {}
        if found.get("guild_id"):
            self.relay.up.note(str(found["guild_id"]), [found])
        elif answer.status in (200, 400, 403, 404):               # a direct message, or a channel that is not the bot's to see
            self.relay.up.not_seen(channel)
        return answer

    async def _pointed(self, call: Call, install: str, server: str, kind: str, body: bytes) -> web.Response | None:
        """A message that answers or forwards another: that one too has to be in the install's own server."""
        try:
            ref = points_at(kind, body)
        except (RecursionError, ValueError):
            return self.refuse(403, call, install)
        there, channel = str(ref.get("guild_id") or server), str(ref.get("channel_id") or call.parts["c"])
        if there != server or not re.fullmatch(ID, channel):
            return self.refuse(403, call, install)
        return await self._channel(channel, call, install, server)

    async def rooms(self, request: web.Request) -> web.Response:
        """PUT /relay/v1/rooms: every channel whose messages the install wants, given again at each connect; until then no message goes to it."""
        install = self.relay.install(request)
        try:
            channels = frozenset(str(c) for c in json.loads(await request.read())["channels"])
        except (KeyError, RecursionError, TypeError, ValueError):
            channels = frozenset({""})
        if len(channels) > 1000 or not all(re.fullmatch(ID, c) for c in channels):
            return said({"message": "channels: a list of channel ids", "code": 0}, 400)
        self.relay.wires.rooms[install] = channels
        return said({"channels": sorted(channels)})

    async def mode(self, request: web.Request) -> web.Response:
        """GET /relay/v1/mode: whether a room reads every message, or only what mentions the bot since Discord refused the rest."""
        self.relay.install(request)
        return said({"messages": "all" if self.relay.up.intents & CONTENT else "mentions"})

    async def health(self, request: web.Request) -> web.Response:
        """GET /relay/v1/health, the one call that needs no key."""
        return said({"ok": True})
