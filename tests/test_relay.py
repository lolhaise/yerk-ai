"""Checks the shared bot's relay (yerk_ai/relay/) against a fake Discord: each person's events reach their own Yerk and no one
else's, a call that is not on the install's own server never reaches Discord, pairing and leaving, and that nothing of a message
is kept or logged. One test runs the Discord library Yerk AI uses, unchanged, through the relay."""
import ast
import asyncio
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
from contextlib import asynccontextmanager, contextmanager
from datetime import date, timedelta
from pathlib import Path

import aiohttp
import discord
import pytest
import yarl
from aiohttp import web

from fake_discord import (A, A_OTHER, A_ROOM, A_THREAD, APP, B, B_ROOM, BOT, DM, MANAGER, OWNER_ID, OWNER_NAME, PERSON, TOKEN, USER, FakeDiscord, channel,
                          guild, message, thread, typed)
import yerk_ai.relay
from yerk_ai.config import PACKAGE, REPO
from yerk_ai.relay import rest, words
from yerk_ai.relay.__main__ import Relay, main, read_token
from yerk_ai.relay.limits import Clock, Limits
from yerk_ai.relay.table import Refused, Table

KEY_A, KEY_B, STRANGER = "canary-key-of-install-a", "canary-key-of-install-b", "canary-key-of-no-install"
MISSING = {"message": "Missing Access", "code": 50001}
WIDE = Limits(rate=1000, burst=1000, under=1000, wide=1000)      # so the walls are what a test here meets; test_relay_limits.py has the real figures


def sha(key):
    return hashlib.sha256(key.encode()).hexdigest()


ONE, OTHER = sha("550011"), sha("550012")                             # two people who paired a server


class HandClock(Clock):
    """A clock the test moves: `at` in seconds from a day of its own. The line's step from one turn to the next moves it by itself; a longer wait of the
    line's is the test's to end."""
    def __init__(self):
        self.at = 1000.0

    async def sleep(self, seconds):
        await asyncio.sleep(0 if seconds < 0.03 else 0.002)                                         # whoever has the turn goes first
        self.at += seconds if seconds < 0.03 else 0

    def now(self):
        return self.at

    def today(self):
        return date(2026, 1, 1) + timedelta(seconds=self.at)


async def until(true, what="it", timeout=30.0):
    """Wait for something to be so; it is looked at often, so a test is as quick as what it waits for."""
    end = asyncio.get_running_loop().time() + timeout
    while not true():
        assert asyncio.get_running_loop().time() < end, f"{what} never came, in {timeout:g} s"
        await asyncio.sleep(0.002)


async def settle():
    """Time for an event to have gone wherever it goes, for the tests that say it went nowhere."""
    await asyncio.sleep(0.05)


class Install:
    """One install, its calls made by hand: the key on each, and every frame its wire was sent."""

    def __init__(self, relay, http, key):
        self.relay, self.http, self.key, self.base = relay, http, key, f"http://127.0.0.1:{relay.port}"
        self.frames, self.ws, self.code = [], None, None

    async def call(self, method, path, body=None, kind="application/json", key=None, base="/api/v10", headers=None):
        data = json.dumps(body).encode() if isinstance(body, (dict, list)) else body
        head = {**({"Authorization": f"Bot {self.key if key is None else key}"} if key != "" else {}), **({"Content-Type": kind} if data is not None else {}),
                **(headers or {})}
        async with self.http.request(method, yarl.URL(f"{self.base}{base}{path}", encoded=True), data=data, headers=head) as r:
            text = await r.read()
            return r.status, json.loads(text) if text[:1] in (b"{", b"[") else text, r.headers

    async def own(self, method, path, body=None, key=None):
        status, data, _ = await self.call(method, path, body, key=key, base="/relay/v1")
        return status, data

    async def connect(self, identify=True):
        self.ws, self.code = await self.http.ws_connect(f"{self.base}/gateway", max_msg_size=0), None       # as the library connects
        self.reader = asyncio.create_task(self._read(self.ws))
        if identify:
            await self.send(2, {"token": self.key, "intents": 33281, "properties": {}})
            await until(lambda: self.events("GUILD_CREATE") or self.code, "the server")
        return self

    async def _read(self, ws):
        async for m in ws:
            self.frames.append(json.loads(m.data))
        self.code = ws.close_code

    async def send(self, op, d):
        await self.ws.send_str(json.dumps({"op": op, "d": d}))

    def events(self, *kinds):
        return [f["d"] for f in self.frames if f.get("t") in kinds]

    def ops(self):
        return [f["op"] for f in self.frames if f["op"]]


async def held_open(w, key, method, path, size, kind="application/json", base="/api/v10"):
    """A call whose body has not come yet, only its length."""
    ends, meter = await asyncio.open_connection("127.0.0.1", w.relay.port), w.relay.meter(w.relay.table.server(sha(key)))
    before = len(meter.calls)
    ends[1].write(f"{method} {base}{path} HTTP/1.1\r\nHost: relay\r\nAuthorization: Bot {key}\r\nContent-Type: {kind}\r\n"
                  f"{f'Content-Length: {size}' if size else 'Transfer-Encoding: chunked'}\r\nConnection: close\r\n\r\n".encode())
    await until(lambda: len(meter.calls) > before, "the call in the relay")
    return ends


async def let_go(ends, body):
    """Its body at last: the status it is answered with, and the text."""
    ends[1].write(body)
    async with asyncio.timeout(30):
        head, _, text = (await ends[0].read()).partition(b"\r\n\r\n")
    ends[1].close()
    return int(head.split()[1]), text


class World:
    """The fake Discord, the relay on it, and two installs, A's and B's, each paired with its server."""

    def __init__(self, fake, relay, http):
        self.fake, self.relay, self.http = fake, relay, http
        self.a, self.b, self.no_one = (Install(relay, http, k) for k in (KEY_A, KEY_B, STRANGER))

    async def both(self, rooms=True):
        """A and B connected, each having asked for its room."""
        await self.a.connect()
        await self.b.connect()
        if rooms:
            assert (await self.a.own("PUT", "/rooms", {"channels": [A_ROOM]}))[0] == (await self.b.own("PUT", "/rooms", {"channels": [B_ROOM]}))[0] == 200
        return self

    def answered(self):
        """What the relay told a person itself: each interaction's answer, with its Authorization header."""
        return [(json.loads(c.body)["data"], c.auth) for c in self.fake.calls if c.path.endswith("/callback") and json.loads(c.body)["type"] == 4]


@asynccontextmanager
async def world(tmp_path, paired=True, fake=None, clock=None, **kw):
    fake = await (fake or FakeDiscord()).start()
    relay = Relay(tmp_path / "state", TOKEN, "http://127.0.0.1", fake.api, fake.gateway, clock, **{"retry": 0.01, "wait": 5.0, "limits": WIDE, **kw})
    if paired:
        relay.table.pair(A, sha(KEY_A), ONE)
        relay.table.pair(B, sha(KEY_B), OTHER)
    http = aiohttp.ClientSession()
    try:
        await relay.start("127.0.0.1", 0)
        relay.wss = f"ws://127.0.0.1:{relay.port}/gateway"
        await until(lambda: len(relay.up.channels) >= 3 or not fake.identified and relay.ended.done(), "Discord's servers")
        await until(lambda: relay.pairing.put, "/pair and /unpair")
        yield World(fake, relay, http)
    finally:
        await http.close()
        await relay.stop()
        await fake.stop()
        left = asyncio.all_tasks() - {asyncio.current_task()}
        assert not left or not (await asyncio.wait(left, timeout=30))[1], "a task was left running"


def drive(tmp_path, test, **kw):
    async def go():
        async with world(tmp_path, **kw) as w, asyncio.timeout(60):                                # a call that waits for a turn that never comes is a failure
            await test(w)
    asyncio.run(go())


# T1 and T3: one person's events go to their own Yerk


def test_a_message_reaches_its_own_install_and_no_other_and_only_in_a_room_it_asked_for(tmp_path):
    async def go(w):
        await w.both(rooms=False)
        await w.fake.push("MESSAGE_CREATE", message("1", A_ROOM, "before its rooms", A))
        await settle()
        assert w.a.events("MESSAGE_CREATE") == w.b.events("MESSAGE_CREATE") == []
        assert (await w.a.own("PUT", "/rooms", {"channels": [A_ROOM]}))[0] == 200
        assert (await w.b.own("PUT", "/rooms", {"channels": [B_ROOM, A_ROOM]}))[0] == 200          # another's room asked for changes nothing
        sent = message("2", A_ROOM, "hello", A)
        await w.fake.push("MESSAGE_CREATE", sent)
        await w.fake.push("MESSAGE_CREATE", message("3", A_OTHER, "not a room", A))
        for kind in ("MESSAGE_UPDATE", "MESSAGE_DELETE"):
            await w.fake.push(kind, message("2", A_ROOM, "edited", A))
            await w.fake.push(kind, message("3", A_OTHER, "edited", A))
        await w.fake.push("MESSAGE_DELETE_BULK", {"ids": ["2"], "channel_id": A_ROOM, "guild_id": A})
        await w.fake.push("MESSAGE_CREATE", message("4", B_ROOM, "to b", B))
        await until(lambda: w.b.events("MESSAGE_CREATE") and w.a.events("MESSAGE_DELETE_BULK"), "both")
        await settle()
        assert w.a.events("MESSAGE_CREATE") == [sent]                                              # Discord's own payload, unchanged
        assert [len(w.a.events(k)) for k in ("MESSAGE_UPDATE", "MESSAGE_DELETE", "MESSAGE_DELETE_BULK")] == [1, 1, 1]
        assert [m["content"] for m in w.b.events("MESSAGE_CREATE", "MESSAGE_UPDATE", "MESSAGE_DELETE", "MESSAGE_DELETE_BULK")] == ["to b"]
    drive(tmp_path, go)


def test_an_interaction_goes_to_its_own_server_and_a_direct_message_and_the_relays_commands_to_no_install(tmp_path):
    async def go(w):
        await w.both()
        await w.fake.push("INTERACTION_CREATE", typed("status"))
        await w.fake.push("INTERACTION_CREATE", typed("status", server=None, cid=DM, iid="570002", token="interaction-token-dm"))
        await w.fake.push("MESSAGE_CREATE", message("5", DM, "a direct message"))
        for name in ("pair", "unpair"):
            await w.fake.push("INTERACTION_CREATE", typed(name, server="590001", iid="570003", token="interaction-token-own", code="AAAA-AAAA"))
        await w.fake.push("INTERACTION_CREATE", typed("pair", code="AAAA-AAAA", iid="570004", token="interaction-token-own-a"))
        await w.fake.push("CHANNEL_CREATE", channel("510014", A, "new"))
        await w.fake.push("GUILD_ROLE_CREATE", {"guild_id": A, "role": {}})                        # nothing the install asked for
        await w.fake.push("THREAD_CREATE", thread("510015", A, A_ROOM))
        await w.fake.push("GUILD_UPDATE", guild(A))
        await until(lambda: w.a.events("GUILD_UPDATE") and len(w.answered()) == 3, "the last event and the relay's three answers")
        assert [f["t"] for f in w.a.frames if f["op"] == 0] == ["READY", "GUILD_CREATE", "INTERACTION_CREATE", "CHANNEL_CREATE", "THREAD_CREATE",
                                                                "GUILD_UPDATE"]
        assert [f["s"] for f in w.a.frames if f["op"] == 0] == [1, 2, 3, 4, 5, 6]
        assert [f["t"] for f in w.b.frames if f["op"] == 0] == ["READY", "GUILD_CREATE"]
        assert [d["token"] for d in w.a.events("INTERACTION_CREATE")] == ["interaction-token-one"]
    drive(tmp_path, go)


def test_the_wire_refuses_a_key_it_does_not_know_and_a_newer_connection_closes_the_older(tmp_path):
    async def go(w):
        await w.no_one.connect()
        assert w.no_one.code == 4004 and w.no_one.events("READY") == []
        late = await Install(w.relay, w.http, KEY_A).connect(identify=False)
        await w.a.connect()
        [ready] = w.a.events("READY")
        assert ready["user"] == USER and "owner-canary" not in str(w.a.frames) and ready["guilds"] == [{"id": A, "unavailable": True}] and ready["application"] == {"id": APP, "flags": 1 << 19}
        assert ready["resume_gateway_url"] == w.relay.wss and set(ready) == {"v", "user", "guilds", "session_id", "resume_gateway_url", "application"}
        [whole] = w.a.events("GUILD_CREATE")
        assert (whole["id"], [c["id"] for c in whole["channels"]], [t["id"] for t in whole["threads"]]) == (A, [A_ROOM, A_OTHER], [A_THREAD])
        newer = await Install(w.relay, w.http, KEY_A).connect()
        await until(lambda: w.a.code, "the older to close")
        assert w.a.code == 4004 and newer.code is None
        await newer.send(1, None)
        await newer.send(3, {"status": "online"})                                                  # any other op goes nowhere
        await newer.send(6, {"token": KEY_A, "session_id": ready["session_id"], "seq": 2})
        await until(lambda: newer.ops()[-1:] == [9], "the answer to a RESUME")
        assert newer.ops() == [10, 11, 9] and newer.frames[-1]["d"] is False
        assert len(w.fake.identified) == 1 and w.fake.resumed == []                                # none of it reached Discord
        await until(lambda: late.code, "its ten seconds, made one here")
        assert late.code == 4009 and newer.code is None                                            # late is no refusal: a library comes back after it
    drive(tmp_path, go, patience=1.0)


def test_a_wire_whose_heartbeat_stops_is_closed_and_one_that_keeps_it_is_not(tmp_path):
    async def go(w):
        await w.both()
        async with asyncio.timeout(10):
            while w.b.code is None:
                await w.a.send(1, None)
                await asyncio.sleep(0.05)
        assert w.a.code is None and w.b.code == 4009                                               # a code after which a library comes back
    drive(tmp_path, go, beat=0.6)


def test_a_server_discord_does_not_give_is_sent_once_it_does(tmp_path):
    async def go(w):
        from fake_discord import Played
        w.fake.played[f"GET /guilds/{A}"] = Played(500, 1)
        await w.a.connect()
        assert len(w.a.events("READY")) == len(w.a.events("GUILD_CREATE")) == 1 and len(w.fake.got(f"GET /guilds/{A}")) == 2
    drive(tmp_path, go)


# T2: one person's calls go to their own server


def calls_on(c, g):
    return [("GET", f"/channels/{c}", None), ("GET", f"/channels/{c}/messages?limit=50&after=1", None), ("POST", f"/channels/{c}/messages", {"content": "hi"}),
            ("GET", f"/channels/{c}/messages/7", None), ("PATCH", f"/channels/{c}/messages/7", {"content": "edited"}),
            ("DELETE", f"/channels/{c}/messages/7", None), ("PUT", f"/channels/{c}/messages/7/reactions/%F0%9F%91%8D/@me", None),
            ("DELETE", f"/channels/{c}/messages/7/reactions/party%3A77/@me", None), ("POST", f"/channels/{c}/typing", None),
            ("GET", f"/guilds/{g}", None), ("GET", f"/guilds/{g}/channels", None), ("GET", f"/guilds/{g}/members/{PERSON}", None),
            ("GET", f"/applications/{APP}/guilds/{g}/commands", None), ("PUT", f"/applications/{APP}/guilds/{g}/commands", [{"name": "status"}])]


def test_a_call_on_its_own_server_goes_up_with_the_bots_token_and_one_on_anothers_never_goes(tmp_path):
    async def go(w):
        mine = calls_on(A_ROOM, A)
        for method, path, body in mine:
            status, _, headers = await w.a.call(method, path, body)
            assert status in (200, 204), (method, path)
            assert headers.get("X-RateLimit-Limit", "5") == "5" and "Set-Cookie" not in headers
        assert [(c.method, c.path) for c in w.fake.calls][1:] == [(m, p) for m, p, _ in mine]       # the first is the relay's own two commands
        assert {c.auth for c in w.fake.calls} == {f"Bot {TOKEN}"}
        before = len(w.fake.calls)
        theirs = [*calls_on(A_ROOM, A), ("GET", f"/channels/{DM}", None), ("POST", f"/channels/{DM}/messages", {"content": "hi"})]
        for method, path, body in theirs:
            status, said, headers = await w.b.call(method, path, body)
            assert (status, said, headers["Content-Type"]) == (403, MISSING, "application/json"), (method, path)
        assert [c.what for c in w.fake.calls[before:]] == [f"GET /channels/{DM}"]                   # the relay's own look at a channel it did not know, once
    drive(tmp_path, go)


@pytest.mark.parametrize("method, path", [
    ("PUT", f"/applications/{APP}/commands"), ("POST", f"/applications/{APP}/guilds/{B}/commands"), ("PUT", f"/applications/1/guilds/{B}/commands"),
    ("POST", f"/channels/{B_ROOM}/webhooks"), ("POST", f"/channels/{B_ROOM}/invites"), ("DELETE", f"/channels/{B_ROOM}"), ("PATCH", f"/channels/{B_ROOM}"),
    ("GET", f"/guilds/{B}/roles"), ("POST", f"/guilds/{B}/channels"), ("GET", f"/guilds/{B}/members"), ("DELETE", f"/guilds/{B}/members/{PERSON}"),
    ("POST", "/users/@me/channels"), ("GET", "/users/@me/guilds"), ("PATCH", "/users/@me"), ("DELETE", "/webhooks/99"), ("GET", "/webhooks/99/some-token"),
    ("POST", "/webhooks/99/some-token"), ("GET", f"/channels/0{B_ROOM}/messages"), ("GET", f"/channels/{B_ROOM}/messages/"),
    ("GET", f"/channels/{B_ROOM}/../{A_ROOM}/messages"), ("GET", f"/channels/{B_ROOM}%2F..%2F{A_ROOM}/messages"),
    ("PUT", f"/channels/{B_ROOM}/messages/7/reactions/../@me"), ("PUT", f"/channels/{B_ROOM}/messages/7/reactions/%2E%2E%2F%2E%2E/@me"),
    ("PUT", f"/channels/{B_ROOM}/messages/7/reactions/a%3Fb%3D1/@me"), ("PUT", f"/channels/{B_ROOM}/messages/7/reactions/%FF/@me"),
    ("GET", f"/webhooks/{APP}/../messages/7")])
def test_every_other_call_is_refused_by_the_relay(tmp_path, method, path):
    async def go(w):
        status, said, _ = await w.b.call(method, path, {} if method in ("POST", "PATCH", "PUT") else None)
        assert (status, said) == (403, MISSING) and w.fake.whats() == []
    drive(tmp_path, go)


def test_a_key_with_no_server_makes_no_call_and_the_relay_answers_a_login_itself(tmp_path):
    async def go(w):
        for key in (STRANGER, "", sha(KEY_A), TOKEN):
            for method, path, body in [("GET", "/users/@me", None), *calls_on(A_ROOM, A)]:
                assert (await w.a.call(method, path, body, key=key))[0] == 401, (key, path)
            for method, path in (("PUT", "/rooms"), ("DELETE", "/pair")):
                assert (await w.a.own(method, path, {"channels": []}, key=key))[0] == 401, (key, path)
        me, app, gate, bot = [(await w.a.call("GET", p))[1] for p in ("/users/@me", "/oauth2/applications/@me", "/gateway", "/gateway/bot")]
        assert me == USER and gate == {"url": w.relay.wss} and (bot["url"], bot["shards"]) == (w.relay.wss, 1)
        assert app == {"id": APP, "name": "shared-bot", "description": "", "icon": None, "bot_public": True, "bot_require_code_grant": False, "verify_key": "",
                       "flags": 1 << 19, "owner": {"id": BOT, "username": "shared-bot", "discriminator": "0", "avatar": None}}
        assert await w.a.own("GET", "/health", key="") == (200, {"ok": True})
        assert w.fake.whats() == []
    drive(tmp_path, go)


def form(*parts, mark="a-mark"):
    """A form as a Discord library writes one: each part its name, its file name or None, and its content."""
    rows = [f'--{mark}\r\nContent-Type: text/plain\r\nContent-Disposition: form-data; name="{n}"'
            + (f'; filename="{f}"' if f else "") + f"\r\n\r\n{c}\r\n" for n, f, c in parts]
    return ("".join(rows) + f"--{mark}--\r\n").encode(), f"multipart/form-data; boundary={mark}"


def test_a_message_cannot_bring_in_one_of_another_server(tmp_path):
    """A forward copies the message it names into the post, with the shared bot's eyes: B could read A's room in its own."""
    async def go(w):
        def body(**ref):
            return {"content": "hi", "message_reference": {"message_id": "7", **ref}}
        say = f"/channels/{B_ROOM}/messages"
        theirs = [body(type=1, channel_id=A_ROOM), body(type=1, channel_id=int(A_ROOM)), body(type=1, channel_id=A_ROOM, guild_id=B),
                  body(type=0, channel_id=B_ROOM, guild_id=A),
                  body(type=1, channel_id=DM), body(type=1, channel_id=f"0{A_ROOM}"), {"content": "hi", "message_reference": [A_ROOM]}, ["hi"]]
        for b in theirs:
            assert (await w.b.call("POST", say, b))[0] == 403, b
            data, kind = form(("payload_json", None, json.dumps(b)), ("files[0]", "x.txt", "x"))
            assert (await w.b.call("POST", say, data, kind))[0] == 403, b
        there = json.dumps(body(type=1, channel_id=A_ROOM))
        twice = '{"message_reference": {"type": 1, "message_id": "7", "channel_id": "%s"}, "message_reference": null}' % A_ROOM
        for data, kind in [(twice.encode(), "application/json"), (there.encode("utf-16"), "application/json"), (there.encode(), "text/plain"),
                           (b"payload_json=" + there.encode(), "application/x-www-form-urlencoded"),
                           form(("payload_json", None, "{}"), ("payload_json", None, there)), form(("message_reference[channel_id]", None, A_ROOM)),
                           form(("files[0]", "x.txt", f'x\n--a-mark\nContent-Disposition: form-data; name="payload_json"\n\n{there}')),
                           form(("files[0]", 'x"; name="payload_json', there)), (form(("payload_json", None, "{}"))[0], "multipart/form-data"),
                           *((form(("payload_json", None, "{}"))[0].replace(b"text/plain", b"text/plain" + odd), "multipart/form-data; boundary=a-mark")
                             for odd in (b"; charset=utf-16", b"\r\nContent-Transfer-Encoding: base64"))]:
            assert (await w.b.call("POST", say, data, kind))[0] == 403, data
        for b in (theirs[0], {"data": theirs[0]}):                                                 # nor by a body that Discord's papers give no reference
            assert (await w.b.call("PATCH", f"{say}/7", b))[0] == (await w.b.call("PUT", f"/applications/{APP}/guilds/{B}/commands", [b]))[0] == 403
        assert [x for x in w.fake.whats() if not x.startswith("GET")] == []
        fine = [body(type=0), body(type=0, channel_id=B_ROOM, guild_id=B), body(type=1, channel_id=int(B_ROOM)), {"content": "hi", "message_reference": None}]
        for b in fine:
            assert (await w.b.call("POST", say, b))[0] == 200, b
            data, kind = form(("payload_json", None, json.dumps(b)), ("files[0]", 'a "quoted" name.txt'.replace('"', '\\"'), "x"))
            assert (await w.b.call("POST", say, data, kind))[0] == 200, b
        assert b"a-mark" in data and b"a-mark" not in w.fake.calls[-1].body                        # and went up in a form of the relay's own
    drive(tmp_path, go)


def test_nothing_an_install_wrote_goes_up_but_the_bytes_of_its_files(tmp_path):
    """Two readers of one body need not agree on it: what Discord reads is written by the relay, and what the relay does not read whole is refused."""
    async def go(w):
        say = f"/channels/{B_ROOM}/messages"
        sent = '{"content" : "h\\u0069 \N{THUMBS UP SIGN}", "n":[1.50, 1e2, 9007199254740993],\r\n "message_reference": null}'
        assert (await w.b.call("POST", say, sent.encode()))[0] == 200
        up = w.fake.calls[-1]
        assert up.kind == "application/json" and up.body.decode() == json.dumps(json.loads(sent)) != sent
        name, text = 'a \\"quoted\\" \\\\ n\N{LATIN SMALL LETTER E WITH ACUTE}me; b.txt', 'x\r\n--other\r\n\x00"'
        data, kind = form(("payload_json", None, sent), ("files[0]", name, text), ("files[7]", "b.ogg", ""))
        assert (await w.b.call("POST", say, data.replace(b"text/plain", b"audio/ogg", 3).replace(b"audio/ogg", b"text/plain; charset=utf-8", 1), kind))[0] == 200
        up = w.fake.calls[-1]
        mark = up.kind.removeprefix("multipart/form-data; boundary=")
        assert re.fullmatch("[0-9a-f]{32}", mark) and up.body.decode() == (
            f'--{mark}\r\nContent-Type: application/json\r\nContent-Disposition: form-data; name="payload_json"\r\n\r\n{json.dumps(json.loads(sent))}\r\n'
            f'--{mark}\r\nContent-Type: audio/ogg\r\nContent-Disposition: form-data; name="files[0]"; filename="{name}"\r\n\r\n{text}\r\n'
            f'--{mark}\r\nContent-Type: audio/ogg\r\nContent-Disposition: form-data; name="files[7]"; filename="b.ogg"\r\n\r\n\r\n--{mark}--\r\n')
        assert up.heads["Content-Length"] == str(len(up.body)) and "Transfer-Encoding" not in up.heads                # its length told, as the library tells it
        before, there = len(w.fake.calls), json.dumps({"message_reference": {"type": 1, "channel_id": A_ROOM, "message_id": "7"}})
        for real, odd in (("A boundary=B", 'boundary="A boundary=B"'), ("A", "boundary=A; boundary=B"), ("A", "boundary=A; x=boundary=B"), ("B", 'boundary="B"'),
                          ("A", 'boundary=A; x="boundary=B"'), ("A;boundary=B", 'boundary="A;boundary=B"'), ("A", "boundary=A; xboundary=B"), ("B", " boundary=B"),
                          ("B", "charset=utf-8; boundary=B"), ("B", "boundary=B;"), ("B", f"boundary={'B' * 71}")):
            hidden = form(("payload_json", None, there), mark=real)[0].decode()                       # one harmless file to who reads B, a forward to who reads the other
            assert (await w.b.call("POST", say, form(("files[0]", "x", f"\r\n{hidden}"), mark="B")[0], f"multipart/form-data; {odd}"))[0] == 403, odd
        for odd in ("application/json; charset=utf-7", "application/json; charset=utf-8", "Application/JSON", "text/json", ""):
            assert (await w.b.call("POST", say, b'{"content": "x"}', odd))[0] == 403, odd
        for odd in (b'{"a": NaN}', b'{"a": -Infinity}', b'{"a": 1e999}', b"\xef\xbb\xbf{}", b'{"a": "\xff"}', b"{} {}", b'{"a":' + b"[" * 60_000 + b"]" * 60_000 + b"}"):
            assert (await w.b.call("POST", say, odd))[0] == 403, odd[:20]
        assert (await w.b.call("POST", say, gzip.compress(b'{"content": "x"}'), headers={"Content-Encoding": "gzip"}))[0] == 403
        assert len(w.fake.calls) == before
    drive(tmp_path, go)


def test_a_form_whose_parts_are_headed_otherwise_than_the_library_heads_them_is_refused(tmp_path):
    async def go(w):
        cd, ct, file = "Content-Disposition: form-data; ", "Content-Type: text/plain", 'name="files[0]"; filename="x"'
        there = json.dumps({"message_reference": {"type": 1, "channel_id": A_ROOM, "message_id": "7"}})

        async def status(*parts, before="", mark="--m", end="\r\n", last="--m--\r\n"):
            body = before + "".join(f"{mark}{end}{head}{end}{end}{text}{end}" for head, text in parts) + last
            return (await w.b.call("POST", f"/channels/{B_ROOM}/messages", body.encode(), "multipart/form-data; boundary=m"))[0]
        assert await status((f"{cd}{file}\r\n{ct}", there)) == await status((f'{cd}name="files[0]"'.lower(), there)) == 200      # either order, no file name
        for head in (f'{cd}name="files[0]"; name="payload_json"', f'{cd}name="payload_json"; name="files[0]"', f"{cd}name=payload_json", f"{cd}{file}; x=y",
                     f"{cd}name=\"files[0]\"; name*=utf-8''payload_json", f"{cd}name=\"files[0]\"; filename*=utf-8''x", f"Content-Disposition : form-data; {file}",
                     f'{cd}name="files[0]"; filename="a\\"; name=payload_json; x=\\"b"', f'{cd}name="files[0]"; filename="a; Name =payload_json"',
                     f'{cd}name="files[0]"; filename="a\\nb"', f'{cd}name="files[0]";\r\n name="payload_json"', f'{cd}{file}\r\n{cd}name="payload_json"',
                     "Content-Disposition: attachment; " + file, f'{cd}name="payload_json"; filename="p.json"', f"{cd}{file}\r\nX-A: b", f"{ct}\r\n{cd}{file}\r\n{ct}",
                     f"Content-Type: Multipart/mixed\r\n{cd}{file}", f"Content-Type: message/rfc822\r\n{cd}{file}", f"{ct}; charset=utf-16\r\n{cd}{file}",
                     f'{cd}name="files[00]"', f'{cd}name="files[100]"', f'{cd}name="files"', f'{cd}name="payload_json[]"', ct, "", f'{cd}{file}{" " * 4096}'):
            assert await status((head, there)) == 403, head[:90]
        assert await status((f'{cd}name="payload_json"; filename="p.json"', "{}")) == 403 and await status((f'{cd}name="payload_json"', "{}")) == 200
        good = (f'{cd}name="files[0]"; filename="x"', "x")
        for kw in (dict(before="x\r\n"), dict(end="\n"), dict(mark="--m "), dict(last=""), dict(last="--m--\r\n\r\n"), dict(last=f'--m--\r\n--m\r\n{there}\r\n--m--')):
            assert await status(good, **kw) == 403, kw
        many = [(f'{cd}name="files[{n}]"; filename="x"', "x") for n in range(11)]
        assert await status() == await status(good, good) == await status(*many) == 403 and await status(*many[1:]) == 200
    drive(tmp_path, go)


def test_a_body_is_taken_to_25_mib_and_refused_past_it(tmp_path):
    async def go(w):
        least = len(form(("payload_json", None, "{}"), ("files[0]", "x.bin", ""))[0])
        for over, status in ((0, 200), (1, 413)):
            data, kind = form(("payload_json", None, "{}"), ("files[0]", "x.bin", "x" * (25 * 1024 * 1024 - least + over)))
            async def untold(data=data):                                                           # its length is not told before it comes
                yield data
            assert (await w.a.call("POST", f"/channels/{A_ROOM}/messages", data, kind))[0] == (await w.a.call("POST", f"/channels/{A_ROOM}/messages", untold(), kind))[0] == status
        assert len(w.fake.whats()) == 2 and b"x" * (25 * 1024 * 1024 - least) in w.fake.calls[-1].body
    drive(tmp_path, go)


def test_a_nonce_is_its_installs_own(tmp_path):
    """Every install posts as the one bot, and Discord answers a nonce it has from an author with the message that came with it."""
    async def go(w):
        async def posted(who, nonce, file=False):
            body = {"content": "x", "nonce": nonce, "enforce_nonce": True}
            data, kind = form(("payload_json", None, json.dumps(body)), ("files[0]", "x", "x")) if file else (body, "application/json")
            assert (await who.call("POST", f"/channels/{A_ROOM if who is w.a else B_ROOM}/messages", data, kind))[0] == 200
            up = w.fake.calls[-1].body
            return json.loads(up.split(b"\r\n")[4] if file else up)
        key = "a-key-of-25-characters-:0"
        first, again, file = await posted(w.a, key), await posted(w.a, key), await posted(w.a, key, file=True)
        assert first == again == file == {"content": "x", "nonce": sha(f"{sha(KEY_A)} {key}")[:25], "enforce_nonce": True}
        assert (await posted(w.b, key))["nonce"] == sha(f"{sha(KEY_B)} {key}")[:25] and (await posted(w.b, first["nonce"]))["nonce"] != first["nonce"]
        assert (await posted(w.a, 7))["nonce"] == (await posted(w.a, "7"))["nonce"] == sha(f"{sha(KEY_A)} 7")[:25] and (await posted(w.a, None))["nonce"] is None
        for odd in ([key], {"a": key}, True):
            assert (await w.a.call("POST", f"/channels/{A_ROOM}/messages", {"nonce": odd}))[0] == 403
        assert json.loads(rest.read_body("application/json", b'{"type": 4, "data": {"nonce": 7}}', "x").text)["data"]["nonce"] == sha("x 7")[:25]
    drive(tmp_path, go)


def test_an_install_put_out_gets_nothing_by_a_call_it_held_open(tmp_path, monkeypatch):
    """Its server is another's the moment it is unpaired, whatever its old install had under way: a body still to come, an answer of Discord's."""
    async def go(w):
        say, answer = f"/channels/{A_ROOM}/messages", w.fake.hold.setdefault(f"GET /guilds/{A}", asyncio.Event())
        held = [await held_open(w, KEY_A, method, path, 2) for method, path in (("GET", say), ("POST", say), ("GET", f"/guilds/{A}/members/{PERSON}"))]
        rooms, asked = await held_open(w, KEY_A, "PUT", "/rooms", 16, base="/relay/v1"), asyncio.create_task(w.a.call("GET", f"/guilds/{A}"))
        await until(lambda: w.fake.got(f"GET /guilds/{A}"), "the call Discord has not answered")
        assert await pair_typed(w, 1, name="unpair") == words.UNPAIRED
        w.relay.table.pair(A, sha("canary-key-of-the-next"), OTHER)
        w.relay.table.pair("590001", sha(KEY_A), ONE)                                              # and the old one has another: nothing it held open is for that one
        before = len(w.fake.calls)
        assert [(await let_go(ends, b"{}"))[0] for ends in held] == [401] * 3 and len(w.fake.calls) == before
        assert (await let_go(rooms, b'{"channels": []}'))[0] == 401 and w.relay.wires.rooms == {}
        answer.set()
        status, said, _ = await asked
        assert status == 401 and "name" not in said
        monkeypatch.setattr(rest, "SLOW", 0.1)                                                    # a body has a minute to come
        assert (await let_go(await held_open(w, KEY_B, "POST", f"/channels/{B_ROOM}/messages", 2), b""))[0] == 408
        assert (await let_go(await held_open(w, KEY_B, "PUT", "/rooms", 2, base="/relay/v1"), b""))[0] == 408
    drive(tmp_path, go)


def test_an_interactions_answer_goes_up_without_a_key_and_only_for_the_install_it_was_handed_to(tmp_path):
    """A Discord library puts no key on these calls, so the relay knows whose one is by the interaction it handed out."""
    async def go(w):
        await w.both()
        await w.fake.push("INTERACTION_CREATE", typed("status", token="interaction-token-one=="))
        await until(lambda: w.a.events("INTERACTION_CREATE"), "the interaction")
        token, reply = "interaction-token-one%3D%3D", {"type": 4, "data": {"content": "hi"}}          # as a library quotes it
        answers = [("POST", f"/interactions/570001/{token}/callback?with_response=1", reply),
                   ("POST", f"/webhooks/{APP}/{token}?wait=true", {"content": "more"}),
                   *((m, f"/webhooks/{APP}/{token}/messages/@original", {"content": "x"} if m == "PATCH" else None) for m in ("GET", "PATCH", "DELETE")),
                   ("PATCH", f"/webhooks/{APP}/{token}/messages/7", {"content": "x"})]
        for method, path, body in answers:
            assert (await w.a.call(method, path, body, key=""))[0] in (200, 204), path
            assert (w.fake.calls[-1].method, w.fake.calls[-1].path, w.fake.calls[-1].auth) == (method, path, None)
            assert (await w.a.call(method, path, body))[0] in (200, 204) and w.fake.calls[-1].auth is None
        sent = len(w.fake.calls)
        for method, path, body in answers:
            assert (await w.b.call(method, path, body))[0] == 403, path                            # B, with A's token in its hand
            assert (await w.b.call(method, path.replace(token, "a-guess"), body, key=""))[0] == 401, path
        assert (await w.a.call("POST", f"/interactions/570002/{token}/callback", reply))[0] == 403
        assert (await w.a.call("POST", f"/webhooks/1/{token}", reply, key=""))[0] == 403
        assert len(w.fake.calls) == sent
    drive(tmp_path, go)


def test_an_answer_goes_up_for_an_interaction_of_the_last_fifteen_minutes_and_of_this_pairing_alone(tmp_path):
    async def go(w):
        async def tapped(n):
            await w.fake.push("INTERACTION_CREATE", typed("status", iid="570001", token=f"interaction-token-{n}"))
            await until(lambda: w.a.events("INTERACTION_CREATE")[-1:] and w.a.events("INTERACTION_CREATE")[-1]["token"].endswith(n), "it")

        async def answered(n):
            """What A is told with its key on the answer and without, at either address."""
            return [(await w.a.call("POST", path, {"type": 4, "content": "x"}, key=key))[0] for path in (f"/webhooks/{APP}/interaction-token-{n}",
                    f"/interactions/570001/interaction-token-{n}/callback") for key in (None, "")]
        await w.both()
        before = len(w.fake.calls)
        assert await answered("made-up") == [403, 401] * 2 and len(w.fake.calls) == before
        await tapped("a")
        w.relay.clock.at += 15 * 60 - 1
        assert await answered("a") == [200, 200, 204, 204]
        w.relay.clock.at += 1
        assert await answered("a") == [403, 401] * 2 and len(w.fake.calls) == before + 4
        await tapped("b")
        assert (await w.a.own("DELETE", "/pair"))[0] == 200
        w.relay.table.pair(A, sha(KEY_A), ONE)                                                          # its own once more, under the same key
        assert await answered("b") == [403, 401] * 2 and len(w.fake.calls) == before + 4
    drive(tmp_path, go, clock=HandClock())


def test_an_answer_that_holds_the_bots_token_is_handed_to_no_one_and_a_redirect_is_not_followed(tmp_path, caplog):
    async def go(w):
        path, looked = f"/channels/{A_ROOM}/messages", "GET /channels/600001"
        for what, odd in ((f"GET {path}", lambda q: web.Response(status=500, text=f"upstream: {q.headers['Authorization']}")),
                          (f"GET {path}", lambda q: web.json_response([], headers={"X-RateLimit-Bucket": TOKEN})),
                          (f"GET {path}", lambda q: web.json_response([], headers={"X-Other": f"a {TOKEN}"})),
                          (looked, lambda q: web.Response(status=503, text=TOKEN))):
            w.fake.odd[what] = odd
            status, said, headers = await w.a.call("GET", path if what != looked else "/channels/600001/messages")
            assert status == 502 and TOKEN not in f"{said} {dict(headers)}"
        for status in (301, 302, 307, 308):
            w.fake.odd[f"GET {path}"] = lambda q, status=status: web.Response(status=status, headers={"Location": f"{w.fake.api}/users/@me"})
            got, _, headers = await w.a.call("GET", path)
            assert got == status and "Location" not in headers
        assert not w.fake.got("GET /users/@me")
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go)
    assert [r.getMessage() for r in caplog.records if "token" in r.getMessage()] == ["🔴 an answer of Discord's held the bot's token: it was handed to no one"] * 4
    assert TOKEN not in caplog.text


# T4 and T13: pairing and leaving


async def pair_typed(w, n, **kw):
    """An interaction typed, and what the person who typed it was told."""
    before = len(w.answered())
    await w.fake.push("INTERACTION_CREATE", typed(kw.pop("name", "pair"), iid=str(570100 + n), token=f"interaction-token-{n}", **kw))
    await until(lambda: len(w.answered()) > before, "an answer")
    await settle()
    assert len(w.answered()) == before + 1
    said, auth = w.answered()[-1]
    assert said["flags"] == 64 and auth is None
    return said["content"]


def test_a_code_typed_by_a_manager_pairs_that_server_and_the_waiting_computer_hears(tmp_path):
    async def go(w):
        table = tmp_path / "state" / "servers.json"
        status, asked = await w.a.own("POST", "/pair")
        assert status == 200 and re.fullmatch(r"[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}", asked["code"]) and asked["expires_in"] == 600
        assert asked["invite"] == (f"https://discord.com/oauth2/authorize?client_id={APP}&scope=bot+applications.commands"
                                   "&permissions=274878008384&integration_type=0")
        waits = asyncio.create_task(w.a.own("GET", "/pair"))
        await settle()
        assert not waits.done() and (await w.a.call("GET", "/users/@me"))[0] == 401                # no server yet, no call
        assert await pair_typed(w, 1, code=asked["code"], permissions=1 << 11) == words.NOT_MANAGER
        assert await pair_typed(w, 2, code="AAAA-AAAA") == words.NO_CODE and not table.exists() and not waits.done()
        assert await pair_typed(w, 3, code=f" {asked['code'].lower()} ") == words.PAIRED
        assert await waits == (200, {"paired": True, "guild": A, "channel": A_ROOM, "user": MANAGER})
        [row] = json.loads(table.read_text())
        today = w.relay.clock.today().isoformat()
        assert row == {"guild": A, "install": sha(KEY_A), "by": sha(MANAGER), "paired": today, "seen": today}
        assert (await w.a.call("GET", "/users/@me"))[0] == 200
        assert (await w.a.own("GET", "/pair"))[1]["user"] == MANAGER                               # asked again, its answer lost on the way

        held = table.read_bytes()
        assert await pair_typed(w, 4, code=asked["code"], server=B, cid=B_ROOM) == words.NO_CODE    # spent
        _, other = await w.b.own("POST", "/pair")
        assert await pair_typed(w, 5, code=other["code"]) == words.SERVER_TAKEN                     # A's server already has one
        _, again = await w.a.own("POST", "/pair")
        assert await pair_typed(w, 6, code=again["code"], server=B, cid=B_ROOM) == words.INSTALL_TAKEN
        _, older = await w.b.own("POST", "/pair")
        _, newer = await w.b.own("POST", "/pair")
        assert await pair_typed(w, 7, code=older["code"], server=B, cid=B_ROOM) == words.NO_CODE    # one code a key
        w.relay.clock.at += 601
        assert await pair_typed(w, 8, code=newer["code"], server=B, cid=B_ROOM) == words.NO_CODE    # past ten minutes
        assert table.read_bytes() == held
        _, last = await w.b.own("POST", "/pair")
        w.relay.clock.at += 599
        assert await pair_typed(w, 9, code=last["code"], server=B, cid=B_ROOM, permissions=1 << 3) == words.PAIRED       # an administrator
        assert (await w.a.own("GET", "/pair"))[1] == {"paired": True, "guild": A, "channel": None, "user": None}        # only the table's, by now
    drive(tmp_path, go, paired=False, clock=HandClock())


def test_a_computer_that_waits_for_a_code_no_one_types_is_told_so(tmp_path):
    async def go(w):
        assert await w.no_one.own("GET", "/pair") == (200, {"paired": False})
        assert (await w.no_one.own("GET", "/pair", key=""))[0] == (await w.no_one.own("POST", "/pair", key=""))[0] == 401
    drive(tmp_path, go, wait=0.05)


def test_the_bots_two_commands_are_put_at_its_start(tmp_path):
    async def go(w):
        [put] = w.fake.got(f"PUT /applications/{APP}/commands")
        pair, unpair = json.loads(put.body)
        assert [(c["name"], c["default_member_permissions"], c["contexts"]) for c in (pair, unpair)] == [("pair", "32", [0]), ("unpair", "32", [0])]
        assert [(o["name"], o["type"], o["required"]) for o in pair["options"]] == [("code", 3, True)] and "options" not in unpair
    drive(tmp_path, go)


@pytest.mark.parametrize("how", ["unpair", "the bot removed", "the install gives it up"])
def test_a_server_that_leaves_is_forgotten_and_its_wire_closed_for_good(tmp_path, how):
    async def go(w):
        await w.both()
        if how == "unpair":
            assert await pair_typed(w, 1, name="unpair", permissions=1 << 11) == words.NOT_MANAGER and w.a.code is None
            assert await pair_typed(w, 2, name="unpair") == words.UNPAIRED
            assert await pair_typed(w, 3, name="unpair") == words.NOT_PAIRED
        elif how == "the bot removed":
            await w.fake.push("GUILD_DELETE", {"id": A, "unavailable": True})                       # an outage of Discord's: nothing
            await settle()
            assert w.a.code is None and w.relay.table.install(A)
            await w.fake.push("GUILD_DELETE", {"id": A})
        else:
            assert await w.a.own("DELETE", "/pair") == (200, {"paired": False})
        await until(lambda: w.a.code, "its wire to close")
        assert w.a.code == 4004 and w.b.code is None
        assert [r["guild"] for r in json.loads((tmp_path / "state" / "servers.json").read_text())] == [B]
        assert (await w.a.call("GET", f"/channels/{A_ROOM}"))[0] == 401 and sha(KEY_A) not in w.relay.wires.rooms
        back = await Install(w.relay, w.http, KEY_A).connect()
        assert back.code == 4004
    drive(tmp_path, go)


def test_an_install_not_seen_for_90_days_is_forgotten_and_one_that_is_connected_is_not(tmp_path):
    clock = HandClock()
    table = Table(tmp_path / "state", clock)
    table.pair(A, sha(KEY_A), ONE)
    clock.at += 2 * 86400
    table.pair(B, sha(KEY_B), OTHER)
    clock.at += 89 * 86400                                                                         # A last seen 91 days ago, B 89
    assert table.sweep() == [sha(KEY_A)] and list(table.rows) == [B]
    assert [r["guild"] for r in json.loads((tmp_path / "state" / "servers.json").read_text())] == [B]
    clock.at += 40 * 86400
    assert table.sweep({sha(KEY_B)}) == [] and table.rows[B]["seen"] == clock.today().isoformat()   # its wire is open today
    clock.at += 91 * 86400
    assert Relay(tmp_path / "state", TOKEN, "http://127.0.0.1", clock=clock).table.sweep() == [sha(KEY_B)]

    async def go(w):
        w.relay.clock.at += 60 * 86400
        await w.a.connect()                                                                        # seen at a connect
        w.relay.clock.at += 31 * 86400
        w.a.ws and await w.a.ws.close()
        await until(lambda: not w.relay.wires.live, "its wire to close")
        w.relay.sweep()
        assert list(w.relay.table.rows) == [A]
    drive(tmp_path / "two", go, clock=HandClock())


def test_the_table_is_whole_private_and_never_two_rows_for_one(tmp_path):
    table = Table(tmp_path / "state", HandClock())
    table.pair(A, sha(KEY_A), ONE)
    assert (tmp_path / "state").stat().st_mode & 0o777 == 0o700 and table.file.stat().st_mode & 0o777 == 0o600
    for server, install in ((A, sha(KEY_B)), (B, sha(KEY_A))):
        with pytest.raises(Refused):
            table.pair(server, install, ONE)
    assert list(table.rows) == [A] and os.listdir(tmp_path / "state") == ["servers.json"]
    (tmp_path / "state" / "servers.json.new").write_text("[{")                                      # cut off in the middle of a write
    assert list(Table(tmp_path / "state", HandClock()).rows) == [A] and os.listdir(tmp_path / "state") == ["servers.json"]
    good = json.loads(table.file.read_text())[0]
    for bad in ("{}", "[{", json.dumps([{**good, "name": "x"}]), json.dumps([good, {**good, "guild": B}]), json.dumps([{**good, "seen": "today"}])):
        table.file.write_text(bad)
        with pytest.raises(Refused):
            Table(tmp_path / "state", HandClock())
        assert table.file.read_text() == bad


# T5, T6 and T7: nothing kept, nothing logged


CANARY = "canary-line-of-a-message"


async def a_busy_hour(w):
    """Everything a person does, with a canary in each place their words go."""
    _, asked = await w.a.own("POST", "/pair")
    waits = asyncio.create_task(w.a.own("GET", "/pair"))
    assert await pair_typed(w, 1, code=asked["code"]) == words.PAIRED and (await waits)[0] == 200
    await w.a.connect()
    await w.a.own("PUT", "/rooms", {"channels": [A_ROOM]})
    for n in range(100):
        await w.fake.push("MESSAGE_CREATE", message(str(580100 + n), A_ROOM, f"{CANARY} {n}", A))
        assert (await w.a.call("POST", f"/channels/{A_ROOM}/messages", {"content": f"{CANARY} {n}"}))[0] == 200
    await w.fake.push("INTERACTION_CREATE", typed(f"{CANARY}", token="interaction-token-last"))
    await until(lambda: w.a.events("INTERACTION_CREATE"), "the last of it")
    assert len(w.a.events("MESSAGE_CREATE")) == 100 and w.a.events("MESSAGE_CREATE")[99]["content"] == f"{CANARY} 99"
    await w.a.call("POST", "/interactions/570001/interaction-token-last/callback", {"type": 4, "data": {"content": CANARY}}, key="")
    for method, path in (("POST", f"/channels/{B_ROOM}/messages"), ("POST", f"/channels/{CANARY}/messages"), ("POST", f"/channels/{A_ROOM}/{CANARY}")):
        assert (await w.a.call(method, path, {"content": CANARY}))[0] == 403
    assert (await w.a.call("POST", f"/channels/{A_ROOM}/messages", b'{"content": "' + CANARY.encode()))[0] == 403
    assert (await w.no_one.call("POST", f"/channels/{A_ROOM}/messages", {"content": CANARY}))[0] == 401
    await w.fake.push("MESSAGE_CREATE", {"guild_id": A, "channel_id": {"a": CANARY}})                # an event of no shape the relay knows
    assert await pair_typed(w, 2, name="unpair") == words.UNPAIRED
    await until(lambda: w.a.code, "its wire to close")


def test_nothing_of_a_message_and_no_key_is_on_the_relays_disk_or_goes_to_discord(tmp_path):
    async def go(w):
        state = tmp_path / "state"
        seen = []
        write = w.relay.table._write

        def writes(rows):                                                                          # the folder as it stood after each write, not only the last
            write(rows)
            seen.append({p.name: p.read_text() for p in state.iterdir()})
        w.relay.table._write = writes
        await a_busy_hour(w)
        assert len(seen) == 2 and all(set(files) == {"servers.json"} for files in seen)
        assert not [1 for files in seen for text in files.values() if CANARY in text or KEY_A in text or TOKEN in text]
        [row] = json.loads(seen[0]["servers.json"])
        assert sorted(row) == ["by", "guild", "install", "paired", "seen"] and (row["install"], row["by"]) == (sha(KEY_A), sha(MANAGER))
        assert [p.name for p in state.iterdir()] == ["servers.json"] and json.loads((state / "servers.json").read_text()) == []
        assert not [c for c in w.fake.calls if KEY_A in f"{c.path} {c.auth} {c.body!r}"]
        assert not w.relay.up.channels.keys() - {A_ROOM, A_OTHER, A_THREAD, B_ROOM}                  # and in memory one map, of ids
    drive(tmp_path, go, paired=False)


def test_no_line_of_the_log_holds_a_message_a_name_an_id_a_key_or_the_token(tmp_path, caplog):
    caplog.set_level(1)
    for name in ("yerk-relay", "aiohttp", "aiohttp.access", "aiohttp.server", "aiohttp.client", "asyncio"):
        caplog.set_level(1, logger=name)

    async def go(w):
        await a_busy_hour(w)
        assert (await w.no_one.http.get(f"{w.no_one.base}/{CANARY}")).status == 404
        await until(lambda: "no key the relay knows" in caplog.text, "the lines of what was refused")
    drive(tmp_path, go, paired=False)
    lines = [f"{r.name} {r.getMessage()} {r.exc_text or ''} {r.exc_info or ''}" for r in caplog.records]
    ours = [line for line in lines if line.startswith("yerk-relay")]
    assert len(ours) >= 9 and any(f"install {sha(KEY_A)[:8]}" in line for line in ours), ours
    held = re.compile("|".join([CANARY, KEY_A, STRANGER, TOKEN, sha(KEY_A), "interaction-token", r"\b5[0-9]{5}\b", "shared-bot", "someone", OWNER_NAME]))
    assert [line for line in lines if held.search(line)] == []
    assert any(line.startswith("yerk-relay 🔴 refused: POST /channels/{c}/messages, 403, install " + sha(KEY_A)[:8] + ": ") for line in ours), ours


# T8: the import wall


def test_the_relay_imports_the_standard_library_aiohttp_and_itself(tmp_path):
    found, files = {}, sorted((PACKAGE / "relay").rglob("*.py"))
    assert [f.name for f in files] == ["__init__.py", "__main__.py", "body.py", "limits.py", "pairing.py", "rest.py", "table.py", "upstream.py", "wire.py", "words.py"]
    for f in files:
        for n in ast.walk(ast.parse(f.read_text())):
            names = [a.name for a in n.names] if isinstance(n, ast.Import) else []
            if isinstance(n, ast.ImportFrom):
                names = [("yerk_ai.relay." if n.level == 1 else "a folder up: ") + str(n.module or "") if n.level else str(n.module)]
            for name in names:
                if name.split(".")[0] not in {*sys.stdlib_module_names, "aiohttp", "yarl"} and not name.startswith("yerk_ai.relay"):
                    found.setdefault(f.name, []).append(name)
    assert found == {}
    run = "import sys, yerk_ai.relay.__main__; print(sorted(m for m in sys.modules if m.split('.')[0] in ('discord', 'yerk_ai')))"
    loaded = subprocess.run([sys.executable, "-c", run], cwd=REPO, env={**os.environ, "PYTHONPATH": str(REPO)}, capture_output=True, text=True, check=True)
    assert all(m == "yerk_ai" or m.startswith("yerk_ai.relay") for m in ast.literal_eval(loaded.stdout)), loaded.stdout      # and at run time


def test_the_package_names_for_each_thing_it_says_a_test_that_is_there():
    here = [Path(__file__), *(Path(__file__).with_name(f"test_relay_{n}.py") for n in ("limits", "line"))]
    tests = {n.name for f in here for n in ast.parse(f.read_text()).body if isinstance(n, ast.FunctionDef)}
    named = set(re.findall(r"\btest_\w+(?!\.py)\b", yerk_ai.relay.__doc__)) - {"test_relay", "test_relay_limits", "test_relay_line"}
    assert len(named) >= 10 and named <= tests, named - tests


# T9 and T10: the Discord library Yerk AI uses, unchanged


class Stock:
    """discord.py's own client, started as yerk_ai/channels/discord.py starts it."""

    def __init__(self, relay, monkeypatch):
        monkeypatch.setattr(discord.http.Route, "BASE", f"http://127.0.0.1:{relay.port}/api/v10")
        monkeypatch.setattr(discord.gateway.DiscordWebSocket, "DEFAULT_GATEWAY", yarl.URL(relay.wss))
        wants = discord.Intents.none()
        wants.guilds = wants.guild_messages = wants.message_content = True
        self.client = discord.Client(intents=wants, max_messages=None, chunk_guilds_at_startup=False, guild_ready_timeout=0.25,
                                     member_cache_flags=discord.MemberCacheFlags.none())
        self.ready, self.messages, self.tapped = 0, [], []

        @self.client.event
        async def on_ready():
            self.ready += 1

        @self.client.event
        async def on_message(m):
            self.messages.append(m)

        @self.client.event
        async def on_interaction(i):
            self.tapped.append(i)
            await i.response.send_message("done", ephemeral=True)

    @asynccontextmanager
    async def up(self, key):
        self.running = asyncio.create_task(self.client.start(key))
        try:
            await until(lambda: self.ready or self.running.done(), "on_ready")
            yield self
        finally:
            await self.client.close()
            await asyncio.gather(self.running, return_exceptions=True)


def test_the_discord_library_yerk_uses_works_through_the_relay_unchanged(tmp_path, monkeypatch):
    async def go(w):
        async with Stock(w.relay, monkeypatch).up(KEY_A) as s:
            assert s.ready == 1 and [g.id for g in s.client.guilds] == [int(A)] and s.client.application_id == int(APP) and s.client.user.id == int(BOT)
            room = s.client.get_channel(int(A_ROOM))
            assert type(room) is discord.TextChannel and type(s.client.get_channel(int(A_THREAD))) is discord.Thread
            print(f"\nthe stock client is ready: servers {[g.id for g in s.client.guilds]}, its room {room!r}")
            await w.a.own("PUT", "/rooms", {"channels": [A_ROOM]})
            await w.fake.push("MESSAGE_CREATE", message("580050", A_ROOM, "hello", A))
            await until(lambda: s.messages, "the message")
            assert (s.messages[0].content, s.messages[0].channel, s.messages[0].guild.id) == ("hello", room, int(A))
            print(f"a message in: {s.messages[0].content!r} in {s.messages[0].channel.id}")
            sent = await room.send("a reply")
            await sent.edit(content="a reply, edited")
            await s.messages[0].add_reaction("\N{THUMBS UP SIGN}")
            await s.messages[0].remove_reaction("\N{THUMBS UP SIGN}", s.client.user)
            async with room.typing():
                pass
            assert [m.content async for m in room.history(limit=5)] == ["two", "one"]
            (tmp_path / "notes.txt").write_text("notes")
            await room.send("a file", file=discord.File(tmp_path / "notes.txt"))
            assert (await s.client.fetch_channel(int(A_ROOM))).id == int(A_ROOM) and (await room.fetch_message(7)).id == 7
            assert (await room.guild.fetch_member(int(PERSON))).id == int(PERSON)
            with pytest.raises(discord.Forbidden, match="Missing Access"):
                await s.client.fetch_channel(int(B_ROOM))
            with pytest.raises(discord.Forbidden):
                await sent.forward(s.client.get_partial_messageable(int(B_ROOM)))
            await w.fake.push("INTERACTION_CREATE", typed("status"))
            await until(lambda: w.fake.got("POST /interactions/570001/interaction-token-one/callback"), "its answer")
            await s.tapped[0].followup.send("more")
            await s.tapped[0].edit_original_response(content="done, edited")
            did = [c for c in w.fake.calls[4:] if not c.path.startswith(("/interactions", "/webhooks"))]    # after the relay's commands and its three reads
            assert [c.what for c in did] == [
                f"POST /channels/{A_ROOM}/messages", f"PATCH /channels/{A_ROOM}/messages/{sent.id}",
                f"PUT /channels/{A_ROOM}/messages/580050/reactions/%F0%9F%91%8D/@me",
                f"DELETE /channels/{A_ROOM}/messages/580050/reactions/%F0%9F%91%8D/@me", f"POST /channels/{A_ROOM}/typing", f"GET /channels/{A_ROOM}/messages",
                f"POST /channels/{A_ROOM}/messages", f"GET /channels/{A_ROOM}", f"GET /channels/{A_ROOM}/messages/7", f"GET /guilds/{A}/members/{PERSON}"]
            assert {c.auth for c in did} == {f"Bot {TOKEN}"}
            print(f"a post out: {did[0].what}, its body {did[0].body[:40]!r}, Authorization {did[0].auth!r} (the fake's own token), never the key")
            answers = [c for c in w.fake.calls if c.path.startswith(("/interactions", "/webhooks"))]
            assert len(answers) == 3 and {c.auth for c in answers} == {None}
            assert not [c for c in w.fake.calls if KEY_A in f"{c.path} {c.auth} {c.body!r}"]
            # the login names nobody: Discord was never asked, and the install was given the bot itself
            app = await s.client.application_info()
            assert (app.owner.id, app.owner.name) == (int(BOT), "shared-bot") and not w.fake.got("GET /oauth2/applications/@me")
            me = [await w.a.call("GET", p) for p in ("/users/@me", "/oauth2/applications/@me")]
            assert OWNER_NAME not in str(me) and OWNER_ID not in str(me)
    drive(tmp_path, go)


def test_a_connection_that_drops_identifies_again_and_is_ready_again(tmp_path, monkeypatch):
    waits, hook = [], discord.Client.before_identify_hook

    async def noted(seconds):
        waits.append(seconds)

    async def at_once(self, shard_id, *, initial=False):
        """The library's own wait before every identify but its first, noted and not slept."""
        with monkeypatch.context() as m:
            m.setattr(asyncio, "sleep", noted)
            await hook(self, shard_id, initial=initial)
    monkeypatch.setattr(discord.Client, "before_identify_hook", at_once)

    async def go(w):
        async with Stock(w.relay, monkeypatch).up(KEY_A) as s:
            first = w.relay.wires.live[sha(KEY_A)]
            await first.ws.close(code=4000)
            await until(lambda: s.ready == 2, "a second on_ready")
            assert w.relay.wires.live[sha(KEY_A)] is not first and not s.running.done()
            assert waits == [5.0] and w.relay.wires.patience >= 2 * 5.0                            # the relay waits longer for it than that
            assert len(w.fake.identified) == 1 and w.fake.resumed == []                            # the bot's own session is one and stays
    drive(tmp_path, go)


def test_a_key_with_no_server_is_a_login_refused_for_good(tmp_path, monkeypatch):
    async def go(w):
        async with Stock(w.relay, monkeypatch).up(STRANGER) as s:
            assert type(s.running.exception()) is discord.LoginFailure
        async with Stock(w.relay, monkeypatch).up(KEY_A) as s:
            await w.fake.push("INTERACTION_CREATE", typed("unpair"))
            await until(s.running.done, "the library to stop")
            assert s.running.exception().code == 4004 and s.ready == 1                              # it does not come back
    drive(tmp_path, go)


# T14: the token and the command


@contextmanager
def beside():
    """The fake on a loop and a thread of its own, for a test that calls `main`, which makes itself a loop."""
    loop, fake = asyncio.new_event_loop(), FakeDiscord()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    try:
        yield asyncio.run_coroutine_threadsafe(fake.start(), loop).result(30)
        asyncio.run_coroutine_threadsafe(fake.stop(), loop).result(30)
    finally:
        loop.call_soon_threadsafe(loop.stop)


@pytest.fixture
def there():
    """The options that send `main` to the fake, so that a guard that breaks meets no one else; the fake refuses the token, and is not asked."""
    with beside() as fake:
        yield ["--discord-api", fake.api, "--discord-gateway", fake.gateway]
    assert fake.queries == []


def test_the_token_is_read_from_a_file_no_one_else_can_read_and_is_said_nowhere(tmp_path, capsys, caplog, there):
    file, token = tmp_path / "token", "canary-token-of-a-file"
    file.write_text(f"{token}\n")
    argv = ["serve", "--state", str(tmp_path / "state"), "--token-file", str(file), "--listen", "127.0.0.1:0", "--public-url", "https://relay.example", *there]
    for mode in (0o644, 0o640, 0o604, 0o660):
        file.chmod(mode)
        assert main(argv) == 2 and not (tmp_path / "state").exists()
        said = capsys.readouterr()
        assert said.out == "" and said.err == "🔴 not started: other users can read the token file; give it to one user alone (chmod 600)\n"
    file.chmod(0o600)
    assert read_token(file) == token
    file.write_text("")
    assert main(argv) == 2 and "holds no token" in capsys.readouterr().err
    file.unlink()
    assert main(argv) == 2 and capsys.readouterr().err == "🔴 not started: the token file could not be read (FileNotFoundError)\n"
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "servers.json").write_text("not a table")
    file.write_text(token)
    file.chmod(0o600)
    assert main(argv) == 2 and "servers.json is not a table the relay wrote" in capsys.readouterr().err
    assert token not in caplog.text


def test_the_command_serves_stops_at_a_token_discord_refuses_and_prints_its_help(tmp_path):
    """The program itself, on a fake Discord: it starts, answers /health, and ends with 2 when Discord refuses its token."""
    async def run(token, *more):
        file = tmp_path / "token"
        file.write_text(token)
        file.chmod(0o600)
        fake = await FakeDiscord().start()
        p = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "yerk_ai.relay", "serve", "--state", str(tmp_path / "state"), "--token-file", str(file), "--listen", "127.0.0.1:0",
            "--public-url", "https://relay.example", "--discord-api", fake.api, "--discord-gateway", fake.gateway, cwd=REPO,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env={**os.environ, "PYTHONPATH": str(REPO)})
        try:
            if token == TOKEN:
                await until(lambda: fake.got(f"PUT /applications/{APP}/commands"), "its start", 20)
                p.terminate()
            async with asyncio.timeout(20):
                out, _ = await p.communicate()
        finally:
            if p.returncode is None:
                p.kill()
            await fake.stop()
        return p.returncode, out.decode()
    assert asyncio.run(run("canary-wrong-token")) == (2, "🟢 relay started\n🔴 relay stopped: Discord refused the bot's token\n")
    code, out = asyncio.run(run(TOKEN))
    assert (code, out) == (0, "🟢 relay started\n🟢 upstream ready: 0 servers paired\n") and os.listdir(tmp_path / "state") == []
    for argv in (["--help"], ["serve", "--help"]):
        done = subprocess.run([sys.executable, "-m", "yerk_ai.relay", *argv], cwd=REPO, env={**os.environ, "PYTHONPATH": str(REPO)},
                              capture_output=True, text=True)
        assert done.returncode == 0 and "yerk-relay" in done.stdout and done.stderr == ""


def test_the_address_and_the_url_are_checked_as_they_are_typed(capsys):
    for at, public in (("8080", "https://r.example"), ("host:port", "https://r.example"), ("127.0.0.1:99999", "https://r.example"),
                       ("127.0.0.1:1", "r.example")):
        with pytest.raises(SystemExit):
            main(["serve", "--state", "s", "--token-file", "t", "--listen", at, "--public-url", public])
    capsys.readouterr()
    r = Path("nowhere")
    from yerk_ai.relay.__main__ import parser
    a = parser().parse_args(["serve", "--state", "s", "--token-file", str(r), "--listen", "[::1]:8080", "--public-url", "https://relay.example/"])
    assert a.listen == ("::1", 8080) and a.public_url == "https://relay.example" and a.memory == Limits().memory // 2**20 == 512
    assert (a.discord_api, a.discord_gateway) == ("https://discord.com/api/v10", "wss://gateway.discord.gg/")
