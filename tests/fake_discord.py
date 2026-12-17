"""A fake Discord for the relay's tests: its gateway and the part of its REST the relay may call, on 127.0.0.1 with a port the
system picks. It holds two servers, A and B, and writes down every call it gets (the method, the path, the Authorization header,
the body), so a test can say what reached Discord and, above all, what did not. Every id, name and token is made up."""
import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from aiohttp import WSMsgType, web

TOKEN = "canary-bot-token"
A, B = "510001", "520001"                                             # the two servers
A_ROOM, A_OTHER, A_THREAD, B_ROOM = "510011", "510012", "510013", "520011"
DM = "530011"                                                         # a direct message: a channel of no server
BOT, APP = "540001", "540002"
MANAGER, PERSON = "550001", "550002"
OWNER_ID, OWNER_NAME = "560001", "owner-canary"                       # the person the bot belongs to, whom no install may learn of
USER = {"id": BOT, "username": "shared-bot", "discriminator": "0", "avatar": None, "bot": True}
OF_THE_ACCOUNT = {"verified": True, "email": "owner-canary", "mfa_enabled": True, "flags": 0}        # what READY says of the bot beside it
WHEN = "2026-01-02T03:04:05.000000+00:00"


def person(uid, name="someone"):
    return {"id": uid, "username": name, "discriminator": "0", "avatar": None, "global_name": None}


def channel(cid, server, name="general"):
    return {"id": cid, "type": 0, "guild_id": server, "name": name, "position": 0, "permission_overwrites": [], "nsfw": False,
            "parent_id": None, "topic": None, "last_message_id": None, "rate_limit_per_user": 0, "flags": 0}


def thread(cid, server, parent):
    return {"id": cid, "type": 11, "guild_id": server, "parent_id": parent, "owner_id": PERSON, "name": "a thread", "last_message_id": None,
            "message_count": 0, "member_count": 1, "rate_limit_per_user": 0, "flags": 0,
            "thread_metadata": {"archived": False, "auto_archive_duration": 60, "archive_timestamp": WHEN, "locked": False}}


def guild(server):
    return {"id": server, "name": f"server {server[:2]}", "icon": None, "owner_id": MANAGER, "roles": [], "emojis": [], "stickers": [],
            "features": [], "verification_level": 0, "default_message_notifications": 0, "explicit_content_filter": 0, "afk_timeout": 300,
            "afk_channel_id": None, "system_channel_id": None, "system_channel_flags": 0, "rules_channel_id": None, "mfa_level": 0,
            "premium_tier": 0, "preferred_locale": "en-US", "nsfw_level": 0, "public_updates_channel_id": None}


def message(mid, cid, content, server=None, author=None):
    return {"id": mid, "channel_id": cid, "type": 0, "content": content, "author": author or person(PERSON), "timestamp": WHEN,
            "edited_timestamp": None, "tts": False, "mention_everyone": False, "mentions": [], "mention_roles": [], "attachments": [],
            "embeds": [], "components": [], "pinned": False, "flags": 0, **({"guild_id": server} if server else {})}


def typed(name, server=A, cid=A_ROOM, code=None, permissions=1 << 5, iid="570001", token="interaction-token-one", kind=2, uid=MANAGER, own=None):
    """An INTERACTION_CREATE: a slash command typed in a server, /pair with its code among them. A server's `own` command names that server in its
    data; the bot's global ones, /pair and /unpair unless a test says otherwise, do not."""
    data = {"id": "570009", "name": name, "type": 1, **({"guild_id": server} if (name not in ("pair", "unpair") if own is None else own) else {})}
    if code is not None:
        data["options"] = [{"type": 3, "name": "code", "value": code}]
    return {"id": iid, "application_id": APP, "type": kind, "token": token, "version": 1, "channel_id": cid, "channel": channel(cid, server or A),
            "data": data, "locale": "en-US", "app_permissions": "0", "entitlements": [], "attachment_size_limit": 10_485_760,
            **({"guild_id": server, "member": {"user": person(uid), "roles": [], "permissions": str(permissions), "joined_at": WHEN,
                                               "deaf": False, "mute": False, "flags": 0}} if server else {"user": person(uid)})}


@dataclass
class Seen:
    method: str
    path: str                                                         # as it was asked, its query with it
    auth: str | None
    body: bytes
    at: float
    heads: dict[str, str] = field(default_factory=dict)

    @property
    def kind(self):
        return self.heads.get("Content-Type", "")

    @property
    def what(self):
        return f"{self.method} {self.path.partition('?')[0]}"


@dataclass
class Played:
    """What a path answers in place of Discord's usual: a status, `times` times (None: always)."""
    status: int
    times: int | None = None
    retry_after: float = 0.05
    scope: str = "user"


@dataclass
class FakeDiscord:
    beat: float = 41.25                                               # seconds, what its HELLO asks for
    calls: list[Seen] = field(default_factory=list)
    played: dict[str, Played] = field(default_factory=dict)           # "METHOD /path" -> what it answers
    odd: dict[str, Callable] = field(default_factory=dict)            # the same, for an answer of any kind: called with the request
    hold: dict[str, asyncio.Event] = field(default_factory=dict)      # the same, for an answer that comes once this is set
    mute: int = 0                                                     # gateway connections that are taken and never told a word
    identified: list[dict] = field(default_factory=list)              # the `d` of each IDENTIFY, RESUME and heartbeat
    resumed: list[dict] = field(default_factory=list)
    beats: list[object] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)                  # each gateway connection's path and query
    no_content: bool = False                                          # close an IDENTIFY that asks for message content with 4014
    refuse_resume: bool = False                                       # answer a RESUME with op 9, false
    acks: bool = True
    servers: dict[str, list[dict]] = field(default_factory=lambda: {A: [channel(A_ROOM, A), channel(A_OTHER, A, "other")], B: [channel(B_ROOM, B)]})

    async def start(self):
        app = web.Application(client_max_size=64 * 1024 * 1024)
        app.router.add_get("/gateway", self._gateway)
        app.router.add_get("/gateway-again", self._gateway)           # the address a session is taken up at
        app.router.add_route("*", "/api/v10/{path:.*}", self._rest)
        self.runner = web.AppRunner(app, access_log=None, shutdown_timeout=0.1)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", 0).start()
        port = self.runner.addresses[0][1]
        self.api, self.gateway = f"http://127.0.0.1:{port}/api/v10", f"ws://127.0.0.1:{port}/gateway"
        self.ws, self.s, self.messages = None, 0, 580000
        return self

    async def stop(self):
        if self.ws and not self.ws.closed:
            await self.ws.close(code=1001)
        await self.runner.cleanup()

    def whats(self):
        """Every call it got, as METHOD /path, the relay's own start (its two commands put) left out."""
        return [c.what for c in self.calls if c.what != f"PUT /applications/{APP}/commands"]

    def got(self, what):
        return [c for c in self.calls if c.what == what]

    # the gateway

    async def push(self, kind, d):
        self.s += 1
        await self.ws.send_str(json.dumps({"op": 0, "t": kind, "s": self.s, "d": d}))

    async def send(self, op, d=None):
        await self.ws.send_str(json.dumps({"op": op, "d": d, "s": None, "t": None}))

    async def _gateway(self, request):
        ws = web.WebSocketResponse(max_msg_size=4096)
        await ws.prepare(request)
        self.queries.append(request.path_qs)
        if self.mute:
            self.mute -= 1
            async for _ in ws:
                pass
            return ws
        await ws.send_str(json.dumps({"op": 10, "d": {"heartbeat_interval": int(self.beat * 1000)}, "s": None, "t": None}))
        async for m in ws:
            if m.type is not WSMsgType.TEXT:
                break
            frame = json.loads(m.data)
            op, d = frame["op"], frame["d"]
            if op == 1:
                self.beats.append(d)
                if self.acks:
                    await ws.send_str(json.dumps({"op": 11, "d": None, "s": None, "t": None}))
            elif op == 2:
                self.identified.append(d)
                if d["token"] != TOKEN:
                    await ws.close(code=4004)
                elif self.no_content and d["intents"] & 1 << 15:
                    await ws.close(code=4014)
                else:
                    self.ws, self.s = ws, 0
                    await self.push("READY", {"v": 10, "user": {**USER, **OF_THE_ACCOUNT}, "guilds": [{"id": g, "unavailable": True} for g in self.servers],
                                              "session_id": f"session-{len(self.identified)}", "resume_gateway_url": self.gateway + "-again",
                                              "application": {"id": APP, "flags": 1 << 19}})
                    for g, channels in self.servers.items():
                        await self.push("GUILD_CREATE", {**guild(g), "unavailable": False, "channels": [{k: v for k, v in c.items() if k != "guild_id"}
                                                                                                       for c in channels],
                                                         "threads": [], "members": [], "presences": [], "voice_states": [], "member_count": 2})
            elif op == 6:
                self.resumed.append(d)
                if self.refuse_resume:
                    await ws.send_str(json.dumps({"op": 9, "d": False, "s": None, "t": None}))
                else:
                    self.ws = ws
                    await self.push("RESUMED", {})
        return ws

    # REST

    async def _rest(self, request):
        path = request.raw_path.removeprefix("/api/v10")
        body = await request.read()
        self.calls.append(seen := Seen(request.method, path, request.headers.get("Authorization"), body, asyncio.get_running_loop().time(),
                                       dict(request.headers)))
        if seen.what in self.hold:
            await self.hold[seen.what].wait()
        if seen.what in self.odd:
            return self.odd[seen.what](request)
        play = self.played.get(seen.what)
        if play and play.times != 0:
            play.times = play.times and play.times - 1
            if play.status == 429:
                return self._say({"message": "You are being rate limited.", "retry_after": play.retry_after, "global": False}, 429,
                                 {"Via": "1.1 fake", "Retry-After": "1", "X-RateLimit-Scope": play.scope})
            return self._say({"message": "played", "code": 0}, play.status)
        for shape, answer in ROUTES:
            if m := re.fullmatch(shape, seen.what):
                return self._say(*answer(self, *m.groups(), seen))
        return self._say({"message": "404: Not Found", "code": 0}, 404)

    def _say(self, data, status=200, headers=None):
        if data is None:
            return web.Response(status=204)
        return web.Response(body=json.dumps(data).encode(), status=status,
                            headers={"Content-Type": "application/json", "X-RateLimit-Limit": "5", "Set-Cookie": "fake=1", **(headers or {})})

    def _channels(self):
        return {c["id"]: c for cs in self.servers.values() for c in cs} | {A_THREAD: thread(A_THREAD, A, A_ROOM), DM: {"id": DM, "type": 1, "recipients": []}}

    def _channel(self, cid, seen):
        c = self._channels().get(cid)
        return (c, 200) if c else ({"message": "Unknown Channel", "code": 10003}, 404)

    def _post(self, cid, seen):
        self.messages += 1
        text = seen.body if seen.body.startswith(b"{") else re.search(rb'name="payload_json"\r\n\r\n(.*?)\r\n--', seen.body, re.S)[1]
        return message(str(self.messages), cid, json.loads(text or b"{}").get("content", ""), author=USER), 200

    def _server(self, server, seen):
        return (guild(server), 200) if server in self.servers else ({"message": "Missing Access", "code": 50001}, 403)

    def _callback(self, iid, seen):
        data = json.loads(seen.body)
        if "with_response=1" not in seen.path:
            return None, 204
        return {"interaction": {"id": iid, "type": 2}, "resource": {"type": data["type"], "message": message("580999", A_ROOM, "", author=USER)}}, 200


N = r"(\d+)"
ROUTES = [(shape, answer) for shape, answer in (
    (r"GET /users/@me", lambda f, seen: (USER, 200)),
    (r"GET /gateway", lambda f, seen: ({"url": "wss://gateway.example"}, 200)),
    (r"GET /oauth2/applications/@me", lambda f, seen: ({"id": APP, "name": "shared", "description": "", "icon": None, "bot_public": True,
                                                        "bot_require_code_grant": False, "verify_key": "", "flags": 0,
                                                        "owner": person(OWNER_ID, OWNER_NAME)}, 200)),
    (rf"GET /channels/{N}", FakeDiscord._channel),
    (rf"GET /channels/{N}/messages", lambda f, c, seen: ([message("580002", c, "two"), message("580001", c, "one")], 200)),
    (rf"POST /channels/{N}/messages", FakeDiscord._post),
    (rf"(?:GET|PATCH) /channels/{N}/messages/{N}", lambda f, c, m, seen: (message(m, c, "as it stands", author=USER), 200)),
    (rf"DELETE /channels/{N}/messages/{N}", lambda f, c, m, seen: (None, 204)),
    (rf"(?:PUT|DELETE) /channels/{N}/messages/{N}/reactions/([^/]+)/@me", lambda f, c, m, e, seen: (None, 204)),
    (rf"POST /channels/{N}/typing", lambda f, c, seen: (None, 204)),
    (rf"GET /guilds/{N}", FakeDiscord._server),
    (rf"GET /guilds/{N}/channels", lambda f, g, seen: (f.servers.get(g, []), 200)),
    (rf"GET /guilds/{N}/threads/active", lambda f, g, seen: ({"threads": [thread(A_THREAD, A, A_ROOM)] if g == A else [], "members": []}, 200)),
    (rf"GET /guilds/{N}/members/{N}", lambda f, g, u, seen: ({"user": person(u), "roles": [], "joined_at": WHEN, "deaf": False, "mute": False,
                                                              "flags": 0}, 200)),
    (rf"(?:GET|PUT) /applications/{N}/guilds/{N}/commands", lambda f, a, g, seen: (json.loads(seen.body or b"[]"), 200)),
    (rf"PUT /applications/{N}/commands", lambda f, a, seen: (json.loads(seen.body), 200)),
    (rf"POST /interactions/{N}/[^/]+/callback", FakeDiscord._callback),
    (rf"POST /webhooks/{N}/[^/]+", lambda f, a, seen: (message("580998", A_ROOM, "followed", author=USER), 200)),
    (rf"(?:GET|PATCH) /webhooks/{N}/[^/]+/messages/(@original|\d+)", lambda f, a, m, seen: (message("580999", A_ROOM, "", author=USER), 200)),
    (rf"DELETE /webhooks/{N}/[^/]+/messages/(@original|\d+)", lambda f, a, m, seen: (None, 204)),
)]
