"""Checks how the relay's one second, its memory and its address are shared between the servers on it, so that no one person can keep another's Yerk
from working: the line a call waits in and what is looked at once it has its turn, what a call and a connect cost by their length, how many bytes one
server and all of them may have in the relay, what Discord is asked before anyone waits, and the one answer the relay gives for its own address."""
import asyncio
import json
import socket
import time
from itertools import pairwise
from types import SimpleNamespace

import aiohttp
import pytest
from aiohttp import web

from fake_discord import A, A_ROOM, A_THREAD, APP, B, B_ROOM, Played, channel, thread, typed
from test_relay import KEY_A, KEY_B, WIDE, HandClock, Install, form, held_open, let_go, settle, sha, until
from test_relay_limits import SAY_A, SAY_B, drive, page, waits
from yerk_ai.relay import body as bodies, wire
from yerk_ai.relay.limits import Limits, Line, Load, Meter

TAP, MORE = "/interactions/570001/interaction-token-one/callback", f"/webhooks/{APP}/interaction-token-one"


def went_up(w):
    """Each call from here on as it goes up: when, for which server, and its path."""
    ups, call = [], w.relay.call

    def up(server, method, path, *rest, **kw):
        ups.append((w.relay.clock.at, server, path))
        return call(server, method, path, *rest, **kw)
    w.relay.call = up
    return ups


async def tapped(w):
    """A's interaction, handed to its install."""
    await w.both()
    await w.fake.push("INTERACTION_CREATE", typed("status"))
    await until(lambda: w.a.events("INTERACTION_CREATE"), "the interaction")


# The line


def lined(test, **kw):
    async def go():
        clock, given = HandClock(), []
        line = Line(40, clock, **kw)

        async def ask(server, then):
            await line.turn(server)
            given.append((server, clock.at))
            if len(given) == 10:
                then()
        async with asyncio.timeout(20):                                                            # a turn that is never given is a red, not a hang
            await test(line, clock, given, lambda server, n, then=lambda: None: [asyncio.create_task(ask(server, then)) for _ in range(n)])
        line.close()
    asyncio.run(go())


def test_the_next_turn_is_the_servers_that_had_its_last_one_longest_ago_and_no_second_has_more_than_forty():
    async def go(line, clock, given, asked):
        await asyncio.gather(*asked("a", 100, lambda: asked("b", 30)))
        first = [s for s, _ in given].index("b")
        assert first <= 11 and [s for s, _ in given[first:first + 60]] == ["b", "a"] * 30          # at once, and then by turns, whatever the other one asks
        clock.at += 10                                                                             # for ten seconds no one asked: nothing was saved up
        await asyncio.gather(*asked("a", 90), *asked("c", 90))
        ats = [at for _, at in given]
        assert max(sum(at <= t < at + 0.999999 for t in ats) for at in ats) == 40 and line.share() == 0
        clock.at += 61
        await asyncio.gather(*asked("d", 1))
        assert list(line.last) == ["d"]                                                            # nothing is remembered of a server for longer than a minute
    lined(go)


def test_a_wait_that_is_cancelled_uses_no_turn_and_none_is_given_while_everyone_waits():
    async def go(line, clock, given, asked):
        start = clock.at
        line.hold(start + 20)
        line.hold(start + 5)                                                                       # a shorter one ends no longer one
        calls = asked("a", 5)
        clock.at += 19
        await settle()
        assert given == [] and line.share() == 1 / 40
        for call in calls[1:4]:
            call.cancel()
        clock.at += 1
        await asyncio.gather(*calls, return_exceptions=True)
        assert [at - start for _, at in given] == pytest.approx([20, 20.025])
        line.hold(clock.at + 1000)
        last = asked("a", 1)
        await settle()
        line.held = clock.at                                                                       # it is over sooner than it said
        await asyncio.gather(*last)
        assert len(given) == 3
    lined(go)


def test_a_server_that_has_enough_waiting_is_passed_over_until_it_has_not():
    full = {"a"}

    async def go(line, clock, given, asked):
        a, b = asked("a", 2), asked("b", 3)
        await asyncio.gather(*b)
        await settle()
        assert [s for s, _ in given] == ["b"] * 3
        full.clear()
        await asyncio.gather(*a)
    lined(go, full=lambda server, size: server in full)


def test_a_server_whose_next_body_is_too_large_for_now_is_passed_over_and_one_that_was_cancelled_holds_up_no_one():
    async def go():
        clock, most, given = HandClock(), [1], []
        line = Line(40, clock, lambda server, size: size > most[0])

        async def ask(server, size):
            await line.turn(server, size)
            given.append((server, size))
        large, after, other, gone, behind = (asyncio.create_task(ask(*x)) for x in (("a", 9), ("a", 0), ("b", 1), ("c", 9), ("c", 0)))
        await other
        await settle()
        assert given == [("b", 1)]
        gone.cancel()
        await behind
        assert given == [("b", 1), ("c", 0)] and not after.done()
        most[0] = 9
        await asyncio.gather(large, after)
        assert given[2:] == [("a", 9), ("a", 0)] and not line.waiting
        line.close()
    asyncio.run(go())


# A call in it


def test_a_call_is_read_and_looked_at_again_only_once_it_has_its_turn(tmp_path, monkeypatch):
    async def go(w):
        clock, meter, read = w.relay.clock, w.relay.meter(A), []
        await tapped(w)
        monkeypatch.setattr(bodies, "json", SimpleNamespace(dumps=json.dumps, loads=lambda text, **kw: read.append(text) or json.loads(text, **kw)))

        async def waited(change, path=SAY_A, body=b'{"content":"x"}'):
            """The status of A's post, and whether it went up, when this happens while it waits."""
            w.relay.line.hold(clock.at + 20)
            before, ends = len(w.fake.calls), await held_open(w, KEY_A, "POST", path, len(body))
            answer = asyncio.create_task(let_go(ends, body))
            await until(lambda: meter.held == len(body), "its body in the relay")
            await settle()
            assert read == [] and len(w.fake.calls) == before                                      # not parsed before its turn: that is everyone's time
            change(ends)
            await settle()
            clock.at += 20
            status = None if change is gone else (await answer)[0]
            await until(lambda: not meter.calls, "its end")
            answer.cancel()
            read.clear()
            return status, len(w.fake.calls) - before

        def gone(ends):
            ends[1].transport.abort()
        assert await waited(lambda _: None) == (200, 1) and await waited(gone) == (None, 0)
        assert await waited(lambda _: setattr(meter, "until", clock.at + 600)) == (429, 0)
        meter.until = 0.0
        w.relay.wires.handed["interaction-token-one"].until = clock.at + 30
        assert await waited(lambda _: None, MORE) == (200, 1) and await waited(lambda _: None, MORE) == (403, 0)            # its fifteen minutes ran out
        assert await waited(lambda _: w.relay.table.forget(A)) == (401, 0)
    drive(tmp_path, go, clock=HandClock())


def test_the_first_answer_to_an_interaction_goes_straight_up_once_and_a_long_wait_is_told_at_once(tmp_path):
    async def go(w):
        clock, line = w.relay.clock, w.relay.line
        await tapped(w)
        line.hold(clock.at + 30)
        waiting = [asyncio.create_task(w.a.call(*what)) for what in (("GET", SAY_A), ("POST", MORE, {"content": "x"}, "application/json", ""),
                                                                     ("PUT", "/rooms", {"channels": [A_ROOM]}, "application/json", None, "/relay/v1"))]
        assert (await w.a.call("POST", TAP, {"type": 5}, key=""))[0] == 204                        # a person waits three seconds for it
        waiting.append(asyncio.create_task(w.a.call("POST", TAP, {"type": 5}, key="")))
        await settle()
        assert not any(t.done() for t in waiting) and len(w.fake.got(f"POST {TAP}")) == 1
        clock.at += 30
        assert [s for s, _, _ in await asyncio.gather(*waiting)] == [200, 200, 200, 204]
        line.hold(clock.at + 45)
        await w.fake.push("INTERACTION_CREATE", typed("status", iid="570002", token="interaction-token-two"))
        await until(lambda: len(w.a.events("INTERACTION_CREATE")) == 2, "another")
        said = [await w.a.call("GET", SAY_A), await w.b.call("POST", SAY_B, {}), await w.a.call("PUT", "/rooms", {"channels": []}, base="/relay/v1")]
        assert waits(said) == [45.0] * 3 and {h["Via"] for _, _, h in said} == {"1.1 yerk-relay"}
        assert (await w.a.call("POST", "/interactions/570002/interaction-token-two/callback", {"type": 5}, key=""))[0] == 204
    drive(tmp_path, go, clock=HandClock())


def test_a_relay_that_stops_leaves_no_call_waiting_in_its_line(tmp_path):
    async def go(w):
        w.relay.line.hold(w.relay.clock.now() + 20)
        (await deaf(w, f"GET /api/v10{SAY_A} HTTP/1.1\r\nHost: relay\r\nAuthorization: Bot {KEY_A}\r\n\r\n".encode())).close()
        await until(lambda: w.relay.line.waiting, "its call in the line")                          # `world` says whether a task was left running
    drive(tmp_path, go)


def test_calls_that_waited_for_one_look_go_up_each_in_a_turn_of_its_own(tmp_path):
    """A hundred posts that answer a message in one thread the relay does not know would else go up at once, when Discord says whose it is."""
    async def go(w):
        ups, old = went_up(w), thread("510088", A, A_ROOM)
        w.fake.servers[A].append({**old, "thread_metadata": {**old["thread_metadata"], "archived": True}})
        look = w.fake.hold.setdefault("GET /channels/510088", asyncio.Event())
        body = {"content": "x", "message_reference": {"type": 0, "message_id": "7", "channel_id": "510088"}}
        calls = [asyncio.create_task(w.a.call("POST", SAY_A, body)) for _ in range(20)]
        await until(lambda: w.fake.got("GET /channels/510088"), "the look")
        await settle()
        look.set()
        assert {s for s, _, _ in await asyncio.gather(*calls)} == {200} and len(w.fake.got("GET /channels/510088")) == 1
        ats = [at for at, _, path in ups if path == SAY_A]
        assert len(ats) == 20 and min(b - a for a, b in pairwise(ats)) > 0.0249
    drive(tmp_path, go, clock=HandClock(), limits=Limits())


def test_what_the_relay_asks_for_a_server_waits_in_that_servers_queue_and_is_not_asked_once_it_is_paused_or_unpaired(tmp_path):
    async def go(w):
        clock, calls, ups, waiting = w.relay.clock, w.fake.calls, went_up(w), w.relay.line.waiting
        w.relay.line.hold(clock.at + 20)
        many = [asyncio.create_task(w.a.call("GET", f"{SAY_A}?limit={n}")) for n in range(15)]
        await until(lambda: len(waiting.get(A, ())) == 15, "A's calls in the line")               # each wait is for the line itself: no order is luck
        many += [asyncio.create_task(w.a.call("GET", "/channels/600001/messages"))]                # a channel no one knows: A's look at it waits behind A's calls
        await until(lambda: len(waiting.get(A, ())) == 16, "A's look behind them")
        mine = [asyncio.create_task(w.b.call("GET", "/channels/600001/messages")), asyncio.create_task(w.b.connect())]
        await until(lambda: len(waiting.get(B, ())) == 4, "B's look and its server's three reads")
        clock.at += 20
        await asyncio.gather(*many, *mine)
        assert [s for _, s, _ in ups[:8]] == [A, B] * 4 and ups[19][1:] == (A, "/channels/600001") and len(w.fake.got("GET /channels/600001")) == 2
        # what was asked for A before it was paused, or before its server was another's, is not asked of Discord after
        for change in (lambda: setattr(w.relay.meter(A), "until", clock.at + 600), lambda: w.relay.table.forget(A)):
            w.relay.meter(A).until = 0.0
            clock.at += 60
            w.relay.line.hold(clock.at + 20)
            look, before = asyncio.create_task(w.a.call("GET", "/channels/600002/messages")), len(calls)
            await until(lambda: waiting.get(A), "the look in the line")                            # asked for: its task alone, not yet begun, is none
            change()
            clock.at += 20
            assert (await look)[0] in (502, 401) and len(calls) == before
    drive(tmp_path, go, clock=HandClock())


def test_a_look_whose_server_was_unpaired_before_it_began_is_not_asked_of_discord(tmp_path):
    """The call that needs the look is checked in one step of the loop and the look begins in the next: an unpairing fits between the two."""
    async def go(w):
        look, before = w.relay.rest._look, len(w.fake.calls)

        async def late(channel, server):
            w.relay.table.forget(A)
            return await look(channel, server)
        w.relay.rest._look = late
        assert (await w.a.call("GET", "/channels/600002/messages"))[0] == 401 and len(w.fake.calls) == before
    drive(tmp_path, go, clock=HandClock())


# What a call and a connect cost


async def passed(w):
    """How many of A's calls go at once now, until one is told to wait."""
    n = 0
    while (await w.a.call("GET", SAY_A))[0] == 200:
        n += 1
    return n


def test_a_call_costs_a_turn_more_for_each_8_kib_of_json_it_brings_taken_or_refused(tmp_path):
    async def go(w):
        def wide(size):
            return b'{"content": "' + b"x" * (size - 15) + b'"}'
        small, large = form(("payload_json", None, "{}"), ("files[0]", "x", "x" * (1 << 20))), form(("payload_json", None, wide(65536).decode()), ("files[0]", "x", "x"))
        for data, kind, status, price in ((b"{}", "application/json", 200, 0), (wide(8191), "application/json", 200, 0), (wide(131072), "application/json", 200, 16),
                                          (wide(131064)[:-1] + b',"a":NaN}', "application/json", 403, 16), (*small, 200, 0), (*large, 200, 8)):
            w.relay.clock.at += 60
            assert (await w.a.call("POST", SAY_A, data, kind))[0] == status
            assert await passed(w) == 19 - price, (len(data), kind)
        w.relay.clock.at += 60
        assert (await w.a.call("PUT", "/rooms", {"channels": [A_ROOM] * 999}, base="/relay/v1"))[0] == 200 and await passed(w) == 18
    drive(tmp_path, go, clock=HandClock())


def test_a_servers_bytes_up_and_down_have_a_bucket_of_their_own(tmp_path):
    async def go(w):
        clock, kib = w.relay.clock, 1024
        w.fake.odd = {f"GET {SAY_A}": lambda q: web.Response(body=b" " * 60 * kib, content_type="application/json"), f"POST {SAY_A}": lambda q: web.Response(body=b"{}")}
        data, kind = form(("payload_json", None, "{}"), ("files[0]", "x", "x" * 30 * kib))
        assert (await w.a.call("GET", SAY_A))[0] == (await w.a.call("POST", SAY_A, data, kind))[0] == 200
        assert (await w.a.call("POST", SAY_A, data, kind + "-not-its"))[0] == 403                  # refused once it was read: its bytes came all the same
        over = 60 + (2 + 2 * len(data)) / kib - 100
        assert over > 0 and waits([await w.a.call("GET", f"/channels/{A_ROOM}")]) == pytest.approx([over], abs=0.01)
        assert (await w.b.call("GET", SAY_B))[0] == 200
        clock.at += over
        assert (await w.a.call("GET", f"/channels/{A_ROOM}"))[0] == 200
    drive(tmp_path, go, clock=HandClock(), limits=Limits(flow=1024, store=100 * 1024, wide=100_000))


def test_a_connect_costs_turns_by_its_servers_length_and_one_server_is_put_together_at_a_time(tmp_path, monkeypatch):
    async def go(w):
        clock = w.relay.clock
        for size, price in ((0, 0), (300 * 1024, 2), (6 << 20, 40)):
            clock.at += 60
            w.fake.servers[A][0]["topic"] = "x" * size
            one = await Install(w.relay, w.http, KEY_A).connect()
            assert len(one.events("GUILD_CREATE")) == 1 and w.relay.meter(A).bucket.free - clock.at == pytest.approx((3 + price) / 5 - 19 / 5, abs=0.001)
        async with w.relay.wires.one:                                                              # another's server is being put together
            connecting = asyncio.create_task(w.b.connect())
            await until(lambda: len(w.fake.got(f"GET /guilds/{B}/threads/active")) == 1, "its reads")
            await settle()
            assert w.b.events("READY") == [] and w.relay.held > 0                                  # what was read for it counts while it waits
        await connecting
        assert w.relay.held == 0
        w.fake.servers[A][0]["topic"], clock.at, ats = "", clock.at + 60, []

        def slow(text):
            if type(text) is bytes:                                                                # an answer of Discord's, not a frame of the wire's
                ats.append(time.monotonic())
                time.sleep(0.04)
            return json.loads(text)
        monkeypatch.setattr(wire, "json", SimpleNamespace(loads=slow, dumps=json.dumps))
        await asyncio.gather(*(Install(w.relay, w.http, key).connect() for key in (KEY_A, KEY_B)))
        assert len(ats) == 6 and ats[3] - ats[0] > 0.22                                            # the first one's three, and as long again for everyone
    drive(tmp_path, go, clock=HandClock())


# What is in the relay's memory


def test_what_was_dropped_counts_neither_more_nor_less_after():
    """A wire that is closed has a frame in hand still: taken off a count that is nothing already, each would leave room for as much that no one counts."""
    everyone = []
    meter = Meter(Limits(), everyone.append)
    load = Load(meter)
    load.add(5)
    load.answer(7)                                                                                 # in place of the body
    assert (meter.held, meter.untaken, sum(everyone)) == (7, 7, 7)
    load.drop()
    load.add(-3)
    load.add(9)
    assert (meter.held, meter.untaken, sum(everyone)) == (0, 0, 0)


async def deaf(w, *sent):
    """A connection that sends this and never reads a word."""
    s, loop = socket.socket(), asyncio.get_running_loop()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    s.setblocking(False)
    await loop.sock_connect(s, ("127.0.0.1", w.relay.port))
    await loop.sock_sendall(s, b"".join(sent))
    return s


async def unread(w, key, path, n=1):
    """Calls whose answers are never read."""
    return [await deaf(w, f"GET /api/v10{path} HTTP/1.1\r\nHost: relay\r\nAuthorization: Bot {key}\r\n\r\n".encode()) for _ in range(n)]


async def deaf_wire(w, key):
    """A wire that identifies, reads nothing and answers no close."""
    text = json.dumps({"op": 2, "d": {"token": key}}).encode()
    return await deaf(w, b"GET /gateway HTTP/1.1\r\nHost: relay\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                      b"Sec-WebSocket-Key: MDEyMzQ1Njc4OWFiY2RlZg==\r\n\r\n", bytes([0x81, 0x80 | len(text), 0, 0, 0, 0]), text)


def long(mib):
    return lambda q: web.Response(body=b" " * (mib << 20), content_type="application/json")


def test_a_body_that_breaks_off_is_paid_for_like_any_other(tmp_path):
    """Else a server past its bytes a second could go on sending, as long as no body of its ends."""
    async def go(w):
        meter = w.relay.meter(A)
        for _ in range(2):
            ends = await held_open(w, KEY_A, "POST", SAY_A, 100_000, "multipart/form-data; boundary=m")
            ends[1].write(b"x" * 60_000)
            await until(lambda: meter.held == 60_000, "what came of it")
            ends[1].transport.abort()
            await until(lambda: not meter.calls, "the end of it")
        status, told, _ = await w.a.call("GET", f"/channels/{A_ROOM}")
        assert status == 429 and 19 < told["retry_after"] < 21                                     # 120,000 bytes, of which 100,000 at once
    drive(tmp_path, go, clock=HandClock(), limits=Limits(flow=1000, store=100_000))


def test_a_server_whose_answers_wait_to_be_taken_gets_no_turn_until_they_are(tmp_path):
    async def go(w):
        w.fake.odd[f"GET {SAY_A}"], meter = long(8), w.relay.meter(A)
        asked = await unread(w, KEY_A, SAY_A)
        await until(lambda: meter.untaken == 8 << 20, "its answer in the relay")
        assert meter.held == w.relay.held == 8 << 20
        more = asyncio.create_task(w.a.call("GET", f"/channels/{A_ROOM}"))
        assert (await w.b.call("GET", SAY_B))[0] == 200
        await settle()
        assert not more.done() and not w.fake.got(f"GET /channels/{A_ROOM}")
        for s in asked:
            s.close()
        assert (await more)[0] == 200 and (meter.held, meter.untaken, w.relay.held) == (0, 0, 0)
    drive(tmp_path, go, limits=Limits(untaken=4 << 20))


def test_past_the_most_for_everyone_the_one_that_holds_most_is_let_go_and_no_one_else(tmp_path, caplog):
    async def go(w):
        await w.both()
        w.fake.odd = {f"GET {SAY_A}": long(6), f"GET {SAY_B}": long(5)}
        asked = [*await unread(w, KEY_B, SAY_B), *await unread(w, KEY_A, SAY_A, 2)]
        await until(lambda: w.relay.held == 17 << 20, "all of them in the relay")
        body = await held_open(w, KEY_A, "POST", SAY_A, 4 << 20, "multipart/form-data; boundary=m")
        for _ in range(4):
            body[1].write(b"x" * ((1 << 20) - 1))
        await until(lambda: w.a.code, "A's wire to close")
        await until(lambda: not w.relay.meter(A).calls, "its calls to end")
        await asyncio.gather(body[0].read(), return_exceptions=True)                               # the connection is dropped, however that reads
        await until(w.relay.relief.done, "the end of it")
        assert w.a.code == 4000 and w.relay.held == w.relay.meter(B).held == 5 << 20
        assert w.b.code is None and (await w.b.call("GET", f"/channels/{B_ROOM}"))[0] == 200 and len(w.relay.meter(B).calls) == 1
        await w.a.connect()                                                                        # and may come back
        for s in asked:
            s.close()
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go, limits=Limits(memory=20 << 20, wide=1000))
    assert [r.getMessage() for r in caplog.records if "let go" in r.getMessage()] == [f"🟠 let go: install {sha(KEY_A)[:8]}, with 15 of the 20 MiB the relay holds"]


def test_a_call_let_go_at_discord_still_counts_for_what_discord_says_of_it(tmp_path):
    """Else an install could have its refusals forgotten by having too much in the relay."""
    async def go(w):
        hold, w.fake.played = w.fake.hold.setdefault(f"POST {SAY_A}", asyncio.Event()), {f"POST {SAY_A}": Played(403)}
        call = asyncio.create_task(w.a.call("POST", SAY_A, {}))
        await until(lambda: w.fake.got(f"POST {SAY_A}"), "it at Discord")
        w.relay._hold(1 << 30)
        with pytest.raises(aiohttp.ClientError):
            await call
        hold.set()
        await until(lambda: len(w.relay.meter(A).refusals) == 1, "its refusal")
    drive(tmp_path, go)


def test_the_large_bodies_discord_takes_at_once_have_a_most_whoever_is_let_go_and_hold_up_no_one_elses_call(tmp_path):
    """A call that is let go is Discord's all the same and its body stays in memory: uncounted, server after server could fill it again."""
    large, kind = form(("files[0]", "a", "x" * (3 << 20)))

    async def go(w):
        hold = w.fake.hold.setdefault(f"POST {SAY_A}", asyncio.Event())
        mine = asyncio.create_task(w.a.call("POST", SAY_A, large, kind))
        await until(lambda: w.fake.got(f"POST {SAY_A}"), "it at Discord")
        w.relay._hold(1 << 30)
        with pytest.raises(aiohttp.ClientError):
            await mine
        await until(w.relay.relief.done, "the end of it")
        w.relay._hold(-(1 << 30))
        assert (w.relay.held, w.relay.rising) == (0, len(large))
        more = asyncio.create_task(w.b.call("POST", SAY_B, large, kind))
        await until(lambda: w.relay.held == len(large), "the next one in the relay")
        assert (await w.a.call("POST", f"/channels/{A_THREAD}/messages", {"content": "x"}))[0] == 200                  # a small one goes past it
        await settle()
        assert not more.done() and not w.fake.got(f"POST {SAY_B}")
        hold.set()
        assert (await more)[0] == 200 and w.relay.rising == 0
    drive(tmp_path, go, limits=Limits(rising=3 << 20))                                             # one that is larger than that goes alone


def test_a_large_body_that_waited_for_a_look_goes_up_only_when_there_is_room_for_it_by_then(tmp_path):
    async def go(w):
        old = thread("510088", A, A_ROOM)
        w.fake.servers[A].append({**old, "thread_metadata": {**old["thread_metadata"], "archived": True}})
        look, hold = (w.fake.hold.setdefault(what, asyncio.Event()) for what in ("GET /channels/510088", f"POST {SAY_B}"))
        there = json.dumps({"message_reference": {"type": 0, "message_id": "7", "channel_id": "510088"}})
        mine = asyncio.create_task(w.a.call("POST", SAY_A, *form(("payload_json", None, there), ("files[0]", "a", "x" * (3 << 20)))))
        await until(lambda: w.fake.got("GET /channels/510088"), "the look")
        other = asyncio.create_task(w.b.call("POST", SAY_B, *form(("files[0]", "a", "x" * (3 << 20)))))
        await until(lambda: w.fake.got(f"POST {SAY_B}"), "the other one at Discord")
        look.set()
        await settle()
        assert not w.fake.got(f"POST {SAY_A}") and not mine.done()
        hold.set()
        assert (await other)[0] == (await mine)[0] == 200 and w.relay.rising == 0
    drive(tmp_path, go, limits=Limits(rising=5 << 20))


def test_what_waits_for_a_servers_install_counts_as_text_and_its_own_server_does_not(tmp_path):
    async def go(w):
        w.fake.servers[A][0]["topic"] = "x" * 300_000                                              # its server is longer than a wire may be behind
        hold = w.fake.hold.setdefault(f"GET /guilds/{A}", asyncio.Event())
        reads, reading = [], w.relay.read

        async def read_whole(server, path, *load):
            got = await reading(server, path, *load)
            reads.append(path)
            return got
        w.relay.read = read_whole
        for n, code in ((3, None), (4, 4000)):
            reads.clear()
            await w.a.connect(identify=False)
            await w.a.send(2, {"token": KEY_A})
            await until(lambda: {f"/guilds/{A}/channels", f"/guilds/{A}/threads/active"} <= {*reads}, "what is read of its server, whole")
            [waiting], read = w.relay.wires.waiting.values(), w.relay.held
            assert read > 300_000
            for _ in range(n):
                await w.fake.push("CHANNEL_UPDATE", {**channel(A_ROOM, A), "topic": "y" * 30_000})
            await until(lambda: w.a.code or len(waiting.meanwhile) == n, "them")
            if code is None:
                assert w.relay.held - read == waiting.behind > 90_000 and all(type(d) is bytes for _, d in waiting.meanwhile)
                hold.set()
                await until(lambda: len(w.a.events("CHANNEL_UPDATE")) == 3, "them, after its server")
                assert w.a.code is None
                hold.clear()
            await until(lambda: w.a.code == code and not w.relay.held, "all of it gone")
        hold.set()
    drive(tmp_path, go, limits=Limits(unread=100_000))


def test_what_was_sent_to_a_wire_that_reads_nothing_goes_with_it(tmp_path, monkeypatch):
    monkeypatch.setattr(wire, "FLUSH", 0.3)

    async def go(w):
        w.fake.servers[A][0]["topic"] = "x" * (12 << 20)                                           # more than the system takes off the relay's hands
        s = await deaf_wire(w, KEY_A)
        await until(lambda: w.relay.wires.live, "its READY")
        [one] = w.relay.wires.live.values()
        kept = one.ws._req.transport
        await until(kept.get_write_buffer_size, "its server on the way")
        await one.close(4000)
        await until(lambda: not kept.get_write_buffer_size(), "the end of it")
        assert w.relay.held == 0 and not w.relay.wires.open
        s.close()
    drive(tmp_path, go)


# What Discord is asked before anyone waits


def refused(wait, everyone=True):
    return lambda q: web.json_response({"message": "x", "global": everyone, **({"retry_after": wait} if wait else {})}, status=429)


def test_a_page_makes_no_one_wait_unless_discord_gives_one_to_the_relays_own_question_too(tmp_path, caplog):
    """One odd call may bring the page of what stands in front of Discord on itself alone. When the address is shut out, each call more lengthens that."""
    async def go(w):
        relay, clock, fake, asks = w.relay, w.relay.clock, w.fake, lambda: len(w.fake.got("GET /gateway"))
        await tapped(w)
        for status in (403, 401, 429):
            fake.odd[f"GET {SAY_A}"], n = page(status), asks()
            assert (await w.a.call("GET", SAY_A))[0] == status
            await until(lambda: asks() == n + 1 and relay.asker.done(), "the question")
            assert not relay.shut and (await w.b.call("GET", SAY_B))[0] == 200
        assert {c.auth for c in fake.got("GET /gateway")} == {None} and len(relay.meter(A).refusals) == 3            # its own call's doing, then
        # a page for the question too: everyone waits, a tap's answer with them, and Discord is asked again and again until it answers
        holds, hold = [], relay.line.hold
        relay.line.hold = lambda until: holds.append(round(until - clock.at)) or hold(until)
        fake.odd["GET /gateway"], n = page(403), asks()
        assert (await w.a.call("GET", SAY_A))[0] == 429
        await until(lambda: relay.shut, "the answer to it")
        calls = [asyncio.create_task(w.b.call("GET", SAY_B)), asyncio.create_task(w.a.call("POST", TAP, {"type": 5}, key=""))]
        await until(lambda: len(holds) == 4, "more questions")
        fake.odd["GET /gateway"] = page(429, {"Retry-After": "7"})
        await until(lambda: holds[-1] == 12, "a shorter wait, that it names itself")
        assert holds[:5] == [20, 35, 65, 65, 12] and not any(c.done() for c in calls) and len(fake.got(f"POST {TAP}")) == 0
        assert waits([await w.b.call("GET", SAY_B)]) == [65.0]                                     # no shorter one ends a longer one
        await fake.push("INTERACTION_CREATE", typed("pair", code="AAAA-AAAA", iid="570007", token="interaction-token-late"))
        await settle()
        assert w.answered() == []                                                                  # nor does the relay answer a person itself
        del fake.odd["GET /gateway"]
        assert [s for s, _, _ in await asyncio.gather(*calls)] == [200, 204] and not relay.shut    # the first good answer ends it, whatever it was to be
        assert len(relay.meter(A).refusals) == 3 and len(relay.refusals) == 4 + asks() - n - 1     # and a page that spoke to everyone is no one's
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go, clock=HandClock(), retry=0.005)
    assert [m for r in caplog.records if (m := r.getMessage().split(":")[0]) in ("🟠 every call waits", "🟢 calls go on")] == ["🟠 every call waits", "🟢 calls go on"]


def test_one_question_is_asked_at_a_time_for_every_page_before_it_and_silence_says_nothing(tmp_path):
    async def go(w):
        relay, fake, asks = w.relay, w.fake, lambda: len(w.fake.got("GET /gateway"))
        hold = fake.hold.setdefault("GET /gateway", asyncio.Event())
        fake.odd = {f"GET {say}": page(403) for say in (SAY_A, SAY_B)}
        for who, say in ((w.a, SAY_A), (w.a, SAY_A), (w.b, SAY_B)):
            assert (await who.call("GET", say))[0] == 403
        await until(lambda: asks() == 1, "the question")
        assert [len(relay.meter(g).refusals) for g in (A, B)] == [0, 0]
        hold.set()
        await until(relay.asker.done, "its answer, and that of one more for the pages that came after it was sent")
        assert asks() == 2 and [len(relay.meter(g).refusals) for g in (A, B)] == [2, 1]
        for silent in (lambda q: web.json_response({}, status=500), lambda q: web.Response(status=200, text="<html>"), None):
            if silent is None:
                relay.up.api, there = "http://127.0.0.1:1/api/v10", relay.up.api                   # a socket that does not open
                relay.paged.append(A)
                relay._ask()
                await asyncio.sleep(0.05)
                relay.up.api = there
            else:
                fake.odd["GET /gateway"], n = silent, asks()
                assert (await w.a.call("GET", SAY_A))[0] == 403
                await until(lambda: asks() == n + 2, "it asked again")
                assert (await w.b.call("GET", f"/channels/{B_ROOM}"))[0] == 200                    # meanwhile no one waits
                del fake.odd["GET /gateway"]
            assert not relay.shut and relay.line.held < relay.clock.now()
            await until(relay.asker.done, "a good answer")
        assert len(relay.meter(A).refusals) == 5                                                   # each page counted once
    drive(tmp_path, go, limits=WIDE)


def test_discords_429_to_the_whole_bot_holds_at_once_a_minute_at_most_and_is_no_ones(tmp_path):
    async def go(w):
        relay, clock, look = w.relay, w.relay.clock, f"/channels/{A_ROOM}"
        await tapped(w)
        for n, (odd, told) in enumerate(((refused(7.5), 7.5), (refused(None), 60), (refused("soon"), 60), (refused(3600), 60)), 1):
            clock.at += 100
            w.fake.odd[f"GET {look}"] = odd
            assert (await w.a.call("GET", look))[0] == 429 and relay.line.held - clock.at == told
            assert (await w.a.call("GET", SAY_A) if told > 30 else (429,))[0] == 429 and w.fake.got(f"GET {SAY_A}") == []
            if told == 60:                                                                         # never longer without asking
                await until(lambda: relay.asker and relay.asker.done(), "the question at its end")
                assert len(w.fake.got("GET /gateway")) == n - 1
        assert (await w.a.call("POST", TAP, {"type": 5}, key=""))[0] == 204                        # Discord counts that one toward no limit of the bot's
        clock.at += 100
        w.fake.odd[f"GET {look}"] = refused(5, everyone=False)
        assert (await w.a.call("GET", look))[0] == 429 and relay.line.held < clock.at
        assert len(relay.meter(A).refusals) == 1 and len(relay.refusals) == 5
    drive(tmp_path, go, clock=HandClock(), retry=0.0001)


# What is under way while something else happens


def test_the_daily_sweep_leaves_the_count_of_a_call_under_way(tmp_path):
    async def go(w):
        hold = w.fake.hold.setdefault(f"GET {SAY_A}", asyncio.Event())
        call = asyncio.create_task(w.a.call("GET", SAY_A))
        await until(lambda: w.fake.got(f"GET {SAY_A}"), "it at Discord")
        meter = w.relay.meter(A)
        w.relay.table.forget(A)
        w.relay.sweep()
        assert w.relay.meters.get(A) is meter
        hold.set()
        assert (await call)[0] == 401
        w.relay.sweep()
        assert A not in w.relay.meters
    drive(tmp_path, go)


def test_a_wire_closed_or_put_out_while_its_server_is_read_joins_no_one_and_is_told_nothing(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(wire, "FLUSH", 0.3)
    server = wire.Wire._server

    async def late(self, _):
        """Its server, the moment after the wire was closed."""
        self.relay.spawn(self.close(4000))
        await asyncio.sleep(0)
        return b"{}"

    async def go(w):
        monkeypatch.setattr(wire.Wire, "_server", late)
        await w.a.connect()
        assert w.a.code == 4000 and w.a.events("READY") == []
        monkeypatch.setattr(wire.Wire, "_server", server)
        hold, wires = w.fake.hold.setdefault(f"GET /guilds/{A}", asyncio.Event()), w.relay.wires
        s = await deaf_wire(w, KEY_A)                                                              # it answers no close, so its end takes a moment
        await until(lambda: w.fake.got(f"GET /guilds/{A}"), "its server being read")
        [one] = wires.open
        closing = asyncio.create_task(one.close(4000))
        await asyncio.sleep(0)
        hold.set()
        await settle()
        assert one.over and wires.live == {} and one.sent == w.relay.held == 0
        await closing
        s.close()
        # the same when Discord gave its server only at a later try: another has that server by then
        w.fake.played[f"GET /guilds/{A}"] = Played(500, 1)
        hold.clear()
        s = await deaf_wire(w, KEY_A)
        await until(lambda: len(w.fake.got(f"GET /guilds/{A}")) == 2, "its server being read")
        [one] = [x for x in wires.open if not x.over]
        hold.set()
        await until(lambda: one.sent == 1, "its READY, without a server")
        w.relay.table.forget(A)
        await until(lambda: one.over, "its end")
        assert one.sent == 1
        s.close()
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go, retry=0.02)
    assert len([r for r in caplog.records if "connected" in r.getMessage()]) == 1                  # the last of the three, until its server was another's
