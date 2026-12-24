"""Checks what keeps one install from getting the shared bot banned for everyone or everyone's Yerk from working, and what the relay does
when an end of it is gone or says odd things: the bucket an install's calls go through, with a turn of its own for each one told to wait, the
relay's own 40 a second, how much of one install is in the relay at once, the pause after too many refusals, the wait Discord asks of everyone,
an install's wire that is slow, silent or too many, the answer a person gets when their Yerk is offline, the bot's own connection to Discord when
it drops, falls silent, is told to come back or is refused the message content, and that a failure is logged by its kind alone."""
import asyncio
import json
import re
import socket
import time
from collections import Counter
from datetime import date
from types import SimpleNamespace

import aiohttp
import discord
import pytest
from aiohttp import web

from fake_discord import A, A_OTHER, A_ROOM, APP, B, B_ROOM, MANAGER, PERSON, TOKEN, FakeDiscord, Played, channel, message, thread, typed
import test_relay
from test_relay import CANARY, KEY_A, KEY_B, ONE, OTHER, STRANGER, WIDE, HandClock, Install, Stock, form, held_open, let_go, pair_typed, settle, sha, until
from yerk_ai.relay import body as bodies, pairing, rest, upstream, wire, words
from yerk_ai.relay.limits import Bucket, Limits, Meter
from yerk_ai.relay.table import Refused, Table

SAY_A, SAY_B = f"/channels/{A_ROOM}/messages", f"/channels/{B_ROOM}/messages"


def drive(tmp_path, test, **kw):
    """As in test_relay.py, at the relay's real figures unless a test gives others, but for the line's, whose every turn would move the test's clock."""
    test_relay.drive(tmp_path, test, **{"limits": Limits(wide=100_000), **kw})


def waits(answers):
    """The `retry_after` of each 429 among them, each with all that Discord's own has."""
    told = [(body, headers) for status, body, headers in answers if status == 429]
    for body, headers in told:
        assert set(body) == {"message", "retry_after", "global"} and body["global"] is False and headers["Content-Type"] == "application/json"
        assert int(headers["Retry-After"]) >= body["retry_after"]
    return [body["retry_after"] for body, _ in told]


# T11: the bucket, the turns, the relay's second and the pause


def test_a_hundred_calls_in_a_second_reach_discord_as_one_bucket_and_anothers_still_pass(tmp_path):
    async def go(w):
        w.relay.clock.at += 1                                                                      # the relay's own start is in the second before
        said = [await w.a.call("POST", SAY_A, {"content": f"a {n:02}"}) for n in range(100)]
        assert [s for s, _, _ in said] == [200] * 20 + [429] * 80 and len(w.fake.got(f"POST {SAY_A}")) == 20
        assert waits(said) == [round(0.2 * n, 3) for n in range(1, 81)]        # each its own, none twice
        assert {h["Via"] for s, _, h in said if s == 429} == {"1.1 yerk-relay"}
        assert [(await w.b.call("POST", SAY_B, {"content": "b"}))[0] for _ in range(20)] == [200] * 20      # the same second
        # a second on, five of A's turns have come: a new call is told to come after all eighty, and takes none of the five
        w.relay.clock.at += 1
        assert waits([await w.a.call("POST", SAY_A, {"content": "one more, a longer one"})]) == [15.2]
        assert [(await w.a.call("POST", SAY_A, {"content": f"a {n:02}"}))[0] for n in range(20, 25)] == [200] * 5
        assert len(w.fake.got(f"POST {SAY_A}")) == 25
    drive(tmp_path, go, clock=HandClock())


def test_fifty_refusals_of_discords_pause_that_install_for_ten_minutes_and_no_other(tmp_path, caplog):
    async def go(w):
        clock, refused = w.relay.clock, {SAY_A: 403, f"/channels/{A_ROOM}": 429, f"/guilds/{A}/members/7": 401}
        w.fake.played = {f"GET {path}": Played(status) for path, status in refused.items()} | {f"GET /guilds/{A}": Played(429, scope="shared")}

        async def some(n):
            for path in (list(refused) * n)[:n]:
                clock.at += 1
                assert (await w.a.call("GET", path))[0] == refused[path]
        for _ in range(60):                                                                        # neither is counted: a `shared` 429, which Discord
            clock.at += 1                                                                          # does not count, and the relay's own 403, which it never saw
            assert (await w.a.call("GET", f"/guilds/{A}"))[0] == 429 and (await w.a.call("GET", SAY_B))[0] == 403
        await some(49)
        clock.at += 600                                                                            # ten minutes on, those are forgotten
        await some(49)
        assert (await w.a.call("POST", SAY_A, {}))[0] == 200
        await some(1)                                                                              # the fiftieth in ten minutes
        seen = len(w.fake.calls)
        told = [await w.a.call(m, path, b) for m, path, b in (("GET", SAY_A, None), ("POST", SAY_A, {}), ("GET", "/users/@me", None))]
        assert waits(told) == [600.0] * 3 and not [1 for _, _, h in told if "Via" in h] and len(w.fake.calls) == seen
        assert (await w.b.call("POST", SAY_B, {}))[0] == 200
        clock.at += 599.5
        assert waits([await w.a.call("POST", SAY_A, {})]) == [0.5]
        clock.at += 0.5
        assert (await w.a.call("POST", SAY_A, {}))[0] == 200
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go, clock=HandClock())
    assert [r.getMessage() for r in caplog.records if "paused" in r.getMessage()] == [f"🟠 paused: install {sha(KEY_A)[:8]}, after 50 refusals of Discord's"]


def test_refusals_are_counted_by_the_server_whoevers_key_it_has(tmp_path):
    """A new key for the same server begins no new count: one person could shut the relay's address out alone, fifty refusals a key."""
    async def go(w):
        clock, table = w.relay.clock, w.relay.table
        w.fake.played[f"GET {SAY_A}"] = Played(403)
        new = Install(w.relay, w.http, "canary-key-of-the-next")

        async def refused(who, n):
            for _ in range(n):
                clock.at += 1
                assert (await who.call("GET", SAY_A))[0] == 403
        await refused(w.a, 30)
        assert (await w.a.own("DELETE", "/pair"))[0] == 200
        w.relay.sweep()                                                                            # the day turns: a count that runs stays
        table.pair(A, sha(new.key), OTHER)
        await refused(new, 20)
        assert waits([await new.call("GET", SAY_A)]) == [600.0]
        table.forget(A)
        w.relay.sweep()
        table.pair(A, sha(KEY_A), ONE)
        clock.at += 599
        assert waits([await w.a.call("GET", SAY_A)]) == [1.0] and len(w.fake.got(f"GET {SAY_A}")) == 50
        table.forget(A)
        clock.at += 1
        w.relay.sweep()
        assert A not in w.relay.meters                                                             # and one that is over goes
    drive(tmp_path, go, clock=HandClock())


def test_a_server_is_paused_sooner_once_the_relays_address_has_had_half_of_what_discord_takes(tmp_path):
    async def go(w):
        clock = w.relay.clock
        w.fake.played = {f"GET {say}": Played(403) for say in (SAY_A, SAY_B)}

        async def statuses(who, say, n):
            clock.at += n
            return [(await who.call("GET", say))[0] for _ in range(n)]
        assert await statuses(w.a, SAY_A, 20) + await statuses(w.b, SAY_B, 10) == [403] * 30        # thirty are not past thirty
        assert await statuses(w.b, SAY_B, 2) == [403, 429] and waits([await w.b.call("GET", SAY_B)]) == [600.0]
        clock.at += 601
        assert await statuses(w.b, SAY_B, 12) == [403] * 12                                        # ten minutes on it is fifty again
    drive(tmp_path, go, clock=HandClock(), limits=Limits(address=30))


def test_a_dead_interaction_asked_for_again_and_again_counts_as_refused(tmp_path):
    async def go(w):
        await w.both()
        await w.fake.push("INTERACTION_CREATE", typed("status"))
        await until(lambda: w.a.events("INTERACTION_CREATE"), "the interaction")
        w.fake.played[f"POST /webhooks/{APP}/interaction-token-one"] = Played(404)
        for status in [404] * 50 + [429]:
            w.relay.clock.at += 1
            assert (await w.a.call("POST", f"/webhooks/{APP}/interaction-token-one", {"content": "x"}, key=""))[0] == status
        w.fake.played[f"GET {SAY_B}/7"] = Played(404)                                              # a message that is gone is no refusal
        for _ in range(51):
            w.relay.clock.at += 1
            assert (await w.b.call("GET", f"{SAY_B}/7"))[0] == 404
    drive(tmp_path, go, clock=HandClock())


def page(status, headers=None):
    return lambda q: web.Response(status=status, text="<html>error code: 1015</html>", content_type="text/html", headers=headers)


def test_a_look_at_a_channel_discord_refuses_counts_and_a_paused_install_looks_at_none(tmp_path):
    async def go(w):
        for n in range(50):
            w.fake.played[f"GET /channels/{600001 + n}"] = Played(403)
            w.relay.clock.at += 1
            assert (await w.a.call("GET", f"/channels/{600001 + n}/messages"))[0] == 403
        assert (await w.a.call("GET", "/channels/600099/messages"))[0] == 429 and not w.fake.got("GET /channels/600099")
        await w.a.connect(identify=False)                                                          # its server is not read for it either
        await w.a.send(2, {"token": KEY_A})
        await until(lambda: w.a.events("READY"), "its READY")
        await settle()
        assert w.a.events("GUILD_CREATE") == [] and not w.fake.got(f"GET /guilds/{A}")
        held = await held_open(w, KEY_B, "POST", SAY_B, 2)
        w.relay.meter(B).until = w.relay.clock.now() + 600
        assert (await let_go(held, b"{}"))[0] == 429 and not w.fake.got(f"POST {SAY_B}")           # nor does a call go up that was open when the pause began
    drive(tmp_path, go, clock=HandClock())


def test_a_look_at_a_channel_is_made_once_and_only_a_plain_no_is_remembered(tmp_path, monkeypatch):
    async def go(w):
        w.fake.servers[A].append(channel("510077", A))
        w.fake.played["GET /channels/510077"] = Played(500, 1)
        assert [(await w.a.call("GET", "/channels/510077/messages"))[0] for _ in range(2)] == [500, 200]        # Discord's hiccup shuts no one out of a room
        hold = w.fake.hold.setdefault("GET /channels/600002", asyncio.Event())
        asks = [asyncio.create_task(w.a.call("GET", "/channels/600002/messages")) for _ in range(5)]
        await settle()
        hold.set()
        assert [s for s, _, _ in await asyncio.gather(*asks)] == [403] * 5 and len(w.fake.got("GET /channels/600002")) == 1
        monkeypatch.setattr(upstream, "UNSEEN", 3)
        for n in range(5):
            await w.a.call("GET", f"/channels/{600010 + n}")
        assert list(w.relay.up.unseen) == ["600012", "600013", "600014"]
        await w.fake.push("CHANNEL_DELETE", channel(A_OTHER, A))
        await until(lambda: A_OTHER not in w.relay.up.channels, "a channel gone from the map")
        w.relay.up.api = "http://127.0.0.1:1/api/v10"                                              # no one there
        assert (await w.a.call("GET", f"/channels/{A_ROOM}"))[:2] == (502, {"message": "Discord did not answer", "code": 0})
        w.relay.up.ready.clear()                                                                   # and before the bot's READY no call goes
        assert (await w.a.call("GET", f"/channels/{A_ROOM}"))[:2] == (502, {"message": "Discord is not connected yet", "code": 0})
    drive(tmp_path, go)


@pytest.mark.parametrize("whose", ["its own bucket", "the line", "no room", "Discord's"])
def test_a_busy_install_slows_down_and_loses_nothing(tmp_path, monkeypatch, whose):
    """The stock library sends far more at once than may pass: nothing is raised, and each message reaches Discord once."""
    rooms = [str(611000 + n) for n in range(40)]
    fake = FakeDiscord()
    fake.servers[A] += [channel(c, A) for c in rooms]
    limits, least = {"its own bucket": (Limits(rate=60, burst=5, wide=1000), 30 / 60),
                     "the line": (Limits(rate=1000, burst=1000, under=1000, wide=30), 39 / 30),
                     "no room": (Limits(rate=40, burst=40, under=5, wide=1000), 0.5),
                     "Discord's": (Limits(rate=1000, burst=1000, under=1000, wide=1000, refused=1000), 0)}[whose]
    if whose == "Discord's":
        fake.played = {f"POST /channels/{c}/messages": Played(429, times=1 + n % 4, retry_after=0.02) for n, c in enumerate(rooms)}

    async def go(w):
        async with Stock(w.relay, monkeypatch).up(KEY_A) as s:
            begun = time.monotonic()
            sent = await asyncio.gather(*(s.client.get_channel(int(c)).send(f"to {c}") for c in rooms))
            took = time.monotonic() - begun
        went = Counter(c.path for c in w.fake.calls if c.method == "POST")
        tries = {f"/channels/{c}/messages": 1 + (1 + n % 4 if whose == "Discord's" else 0) for n, c in enumerate(rooms)}
        assert went == tries and [m.content for m in sent] == [f"to {c}" for c in rooms]
        assert took >= least                                                                       # slowed to the pace of the limit it met
    drive(tmp_path, go, fake=fake, limits=limits)


def test_a_paused_installs_library_fails_its_call_at_once(tmp_path, monkeypatch):
    """Ten minutes' wait, and no `Via`: with it every call of the install would hang for all of them."""
    async def go(w):
        async with Stock(w.relay, monkeypatch).up(KEY_A) as s:
            w.relay.meter(A).until = w.relay.clock.now() + 600
            async with asyncio.timeout(2):
                with pytest.raises(discord.HTTPException) as e:
                    await s.client.get_channel(int(A_ROOM)).send("now")
            assert e.value.status == 429 and not w.fake.got(f"POST {SAY_A}")
    drive(tmp_path, go)


def test_turns_in_a_bucket_are_given_once_each_and_told_ones_stand_as_far_apart_as_the_servers_share():
    bucket = Bucket(5, 20)
    first = [bucket.take(0.0) for _ in range(25)]
    assert first[:20] == [0.0] * 20 and first[20:] == pytest.approx([0.2, 0.4, 0.6, 0.8, 1.0])
    assert bucket.take(1.1) == pytest.approx(0.1) and bucket.take(100.0) == 0.0                     # behind those told, then full again
    assert [bucket.take(100.0) for _ in range(20)][-1] == pytest.approx(0.2)
    busy = Bucket(5, 20)                                                                           # a hundred servers wait: 2.5 seconds a turn
    assert [busy.take(0.0, 2.5) for _ in range(23)] == pytest.approx([0.0] * 20 + [0.2, 2.7, 5.2])  # the burst goes as ever, and no told call comes back to no room
    busy.spend(100.0, 30)
    assert busy.wait(100.0) == pytest.approx(30 / 5 - 19 / 5)


def test_a_wait_is_told_to_the_millisecond_whatever_the_last_bits_of_the_clock_say():
    """0.2 seconds on from a clock's reading, less that reading, is 0.2 and some last bits for many a reading, by how long the machine has
    been up: rounded up as they stood, a wait of 0.2 was told as 0.201."""
    def told(wait):
        return json.loads(rest.slow(wait).body)["retry_after"]
    waits_read = {at + 0.2 - at for at in (1234.567 * n for n in range(1, 200))}
    assert min(waits_read) < 0.2 < max(waits_read) and {told(wait) for wait in waits_read} == {0.2}
    assert (told(0.2001), told(0.200001), told(1e-6), told(0.0)) == (0.201, 0.201, 0.001, 0.0)          # up to the next one, never down


def test_a_turn_told_is_taken_once_and_one_no_one_comes_for_is_spent():
    meter = Meter(Limits())
    assert [meter.turn("same", 0.0) for _ in range(21)][19:] == pytest.approx([0.0, 0.2])
    assert [meter.turn("same", 0.3) for _ in range(3)] == pytest.approx([0.0, 0.1, 0.3])            # its own, and then the next two
    for n in range(1100):
        meter.turn(f"gone {n}", 0.3)
    assert len(meter.owed) == 1000 and meter.turn("one more", 0.3) == pytest.approx(max(meter.owed)[0] - 0.3 + 0.2)            # after all of them
    assert [meter.turn(f"new {n}", 3600.0) for n in range(20)] == [0.0] * 20
    full = Meter(Limits())                                                                         # no room: each told the next turn, never two the same
    assert [full.turn(f"{n}", 0.0, room=False) for n in range(3)] == pytest.approx([0.2, 0.4, 0.6])
    assert full.turn("0", 0.2, room=False) == pytest.approx(0.6) and full.turn("1", 0.4) == 0.0


def test_one_install_has_forty_calls_twenty_of_them_with_a_body_and_two_large_ones_in_the_relay_and_anothers_pass(tmp_path):
    async def go(w):
        clock, size, kind = w.relay.clock, 25 * 1024 * 1024, "multipart/form-data; boundary=m"
        holds = [w.fake.hold.setdefault(f"{how} {SAY_A}", asyncio.Event()) for how in ("GET", "POST")]
        calls = [asyncio.create_task(w.a.call("POST", SAY_A, {"content": f"{n:02}"})) for n in range(20)]
        await until(lambda: len(w.fake.got(f"POST {SAY_A}")) == 20, "all of them at Discord")
        clock.at += 10                                                                             # its bucket is full again
        assert waits([await w.a.call("POST", SAY_A, {"content": f"more {n}"}) for n in range(2)]) == [0.2, 0.4]
        for n in range(40):
            clock.at += 10
            calls.append(asyncio.create_task(w.a.call("GET", f"{SAY_A}?limit={n}")))
            await until(lambda: len(w.fake.got(f"GET {SAY_A}")) == n + 1, "it at Discord")
        clock.at += 10
        told = [await w.a.call("GET", f"{SAY_A}?before={n}") for n in range(1, 6)]
        assert waits(told) == [0.2, 0.4, 0.6, 0.8, 1.0] and told[0][2]["Via"] and (await w.b.call("GET", SAY_B))[0] == 200
        for hold in holds:
            hold.set()
        assert {s for s, _, _ in await asyncio.gather(*calls)} == {200}
        for length in (size, None):                                                                # one that names no length counts as the largest
            clock.at += 60
            held = [await held_open(w, KEY_A, "POST", SAY_A, length, kind) for _ in range(2)]
            assert waits([await w.a.call("POST", SAY_A, {"content": "x"}), await w.a.call("PUT", "/rooms", {"channels": []}, base="/relay/v1")]) == [0.2, 0.4]
            assert (await w.a.call("GET", SAY_A))[0] == 429 and (await w.b.call("POST", SAY_B, {"content": "x"}))[0] == 200     # it comes after those two
            for _, writer in held:
                writer.close()
            await until(lambda: not w.relay.meter(A).calls, "their end")
            clock.at += 1
            assert (await w.a.call("POST", SAY_A, {"content": "x"}))[0] == 200
    drive(tmp_path, go, clock=HandClock())


def test_an_answer_an_install_never_reads_is_its_call_still_under_way_and_is_dropped_after_a_minute(tmp_path, monkeypatch):
    """Else it asks for long ones and leaves them, and they fill the relay's memory."""
    async def go(w):
        w.fake.odd[f"GET {SAY_A}"] = lambda q: web.Response(body=b" " * (16 << 20), content_type="application/json")
        asked, meter = [], w.relay.meter(A)
        for _ in range(3):
            asked.append(socket.create_connection(("127.0.0.1", w.relay.port)))
            asked[-1].sendall(f"GET /api/v10{SAY_A} HTTP/1.1\r\nHost: relay\r\nAuthorization: Bot {KEY_A}\r\n\r\n".encode())
        await until(lambda: len(w.fake.got(f"GET {SAY_A}")) == 3, "all of them at Discord")
        await asyncio.sleep(0.3)
        assert len(meter.calls) == 3 and waits([await w.a.call("GET", f"/channels/{A_ROOM}")]) == [0.2]
        assert (await w.b.call("POST", SAY_B, {"content": "x"}))[0] == 200
        await until(lambda: not meter.calls, "the end of them, its minute made one second here")
        assert (await w.a.call("POST", SAY_A, {"content": "x"}))[0] == 200 and (meter.held, meter.untaken, w.relay.held) == (0, 0, 0)
        for one in asked:
            one.close()
    monkeypatch.setattr(rest, "SLOW", 1.0)
    drive(tmp_path, go, limits=Limits(bare=3, untaken=1 << 30))


def test_the_bots_own_connection_waits_behind_no_ones_calls(tmp_path):
    async def go(w):
        hold = w.fake.hold.setdefault(f"POST {SAY_A}", asyncio.Event())
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0)) as http:
            calls = [asyncio.create_task(Install(w.relay, http, KEY_A).call("POST", SAY_A, {"content": f"{n}"})) for n in range(110)]
            await until(lambda: len(w.fake.got(f"POST {SAY_A}")) == 110, "more than aiohttp's own hundred at Discord")
            await w.fake.ws.close(code=4000)
            await until(lambda: w.fake.resumed, "the bot's own connection back")
            assert (await w.b.call("GET", SAY_B))[0] == 200
            hold.set()
            assert {s for s, _, _ in await asyncio.gather(*calls)} == {200}
    drive(tmp_path, go, limits=WIDE)


def test_json_past_128_kib_is_never_parsed(tmp_path, monkeypatch):
    """Everyone's events and calls wait while the relay's one loop parses."""
    async def go(w):
        def wide(size):
            return b'{"content": "' + b"x" * (size - 15) + b'"}'
        longest, read = 128 * 1024, []
        monkeypatch.setattr(bodies, "json", SimpleNamespace(dumps=json.dumps, loads=lambda text, **kw: read.append(len(text)) or json.loads(text, **kw)))
        for over, status in ((0, 200), (1, 413)):
            data, kind = form(("payload_json", None, wide(longest + over).decode()), ("files[0]", "x", "x"))
            assert (await w.a.call("POST", SAY_A, wide(longest + over)))[0] == (await w.a.call("POST", SAY_A, data, kind))[0] == status
            assert (await w.a.call("PUT", f"/applications/{APP}/guilds/{A}/commands", b"[" + wide(longest + over - 2) + b"]"))[0] == status

        async def unsaid():                                                                        # its length is not told before it comes
            yield wide(longest + 1)
        assert (await w.a.call("POST", SAY_A, unsaid()))[0] == (await w.a.call("PUT", "/rooms", unsaid(), base="/relay/v1"))[0] == 413
        assert (await w.a.call("PUT", "/rooms", wide(longest + 1), base="/relay/v1"))[0] == 413 and max(read) == longest
    drive(tmp_path, go, limits=WIDE)


def test_rooms_take_their_turn_like_any_call_and_are_a_list_of_channel_ids(tmp_path):
    async def go(w):
        for odd in (list(range(1, 1002)), ["x"], ["0"], [None], [True], "11", {"1": 1}, None):
            assert (await w.a.own("PUT", "/rooms", {"channels": odd}))[0] == 400, odd
        for odd in (b"", b"[]", b"7", b"{}", b'{"channels": [1]', b"[" * 8000):
            assert (await w.a.call("PUT", "/rooms", odd or None, base="/relay/v1"))[0] == 400, odd[:9]
        assert w.relay.wires.rooms == {} and await w.a.own("PUT", "/rooms", {"channels": list(range(1, 1001))})
        assert len(w.relay.wires.rooms[sha(KEY_A)]) == 1000
        said = [await w.a.call("PUT", "/rooms", {"channels": [n]}, base="/relay/v1") for n in range(10, 17)]
        assert [s for s, _, _ in said] == [200] * 5 + [429] * 2 and waits(said) == [0.2, 0.4]
        assert (await w.a.call("GET", SAY_A))[0] == 429 and (await w.b.own("PUT", "/rooms", {"channels": [B_ROOM]}))[0] == 200
    drive(tmp_path, go, clock=HandClock())


def test_an_install_that_connects_over_and_over_slows_itself_alone(tmp_path):
    async def go(w):
        for _ in range(7):                                                                         # three reads each: 21 of the bucket's 20
            await Install(w.relay, w.http, KEY_A).connect()
        assert (await w.a.call("GET", f"/channels/{A_ROOM}"))[0] == 429 and (await w.b.call("GET", f"/channels/{B_ROOM}"))[0] == 200
    drive(tmp_path, go, clock=HandClock())


def test_connects_that_took_turns_far_ahead_leave_no_hours_of_waiting_behind(tmp_path):
    async def go(w):
        for _ in range(321):                                                                       # twenty at once and then sixty seconds and a bit of five
            w.relay.meter(A).bucket.take(w.relay.clock.now())
        for _ in range(3):
            one = await Install(w.relay, w.http, KEY_A).connect()
            assert one.code == 4008 and one.events("READY") == []                                  # a code after which a library comes back
        assert not w.fake.got(f"GET /guilds/{A}") and waits([await w.a.call("GET", SAY_A)])[0] < 61
        w.relay.clock.at += 64
        await w.a.connect()
        assert w.a.code is None and len(w.a.events("GUILD_CREATE")) == 1
    drive(tmp_path, go, clock=HandClock())


def test_an_install_has_one_connection_that_waits_for_its_server_the_newest(tmp_path):
    """A thousand of them held open would be all the files the relay may open."""
    async def go(w):
        hold, wires = w.fake.hold.setdefault(f"GET /guilds/{A}", asyncio.Event()), []
        for n in range(5):
            wires.append(await Install(w.relay, w.http, KEY_A).connect(identify=False))
            await wires[n].send(2, {"token": KEY_A})
            await until(lambda: len(w.fake.got(f"GET /guilds/{A}")) == n + 1, "its server being read")
        await until(lambda: len([i for i in wires if i.code]) == 4, "the older four to close")
        await w.b.connect()
        assert [i.code for i in wires] == [4000] * 4 + [None] and len(w.relay.wires.open) == 2
        hold.set()
        await until(lambda: wires[4].events("GUILD_CREATE"), "its server")
        assert wires[4].code is None and not [i for i in wires[:4] if i.events("READY")] and w.relay.wires.waiting == {}
    drive(tmp_path, go)


def test_what_happens_to_a_servers_channels_while_an_install_connects_is_told_to_it(tmp_path):
    async def go(w):
        hold = w.fake.hold.setdefault(f"GET /guilds/{A}/threads/active", asyncio.Event())
        connecting = asyncio.create_task(w.a.connect())
        await until(lambda: w.fake.got(f"GET /guilds/{A}/channels"), "its channels being read")
        await settle()
        await w.a.own("PUT", "/rooms", {"channels": [A_ROOM]})
        for kind, d in (("CHANNEL_CREATE", channel("510050", A)), ("MESSAGE_CREATE", message("1", A_ROOM, "read back later", A)), ("CHANNEL_DELETE", channel(A_OTHER, A))):
            await w.fake.push(kind, d)
        await settle()
        assert w.a.frames[1:] == []
        hold.set()
        await connecting
        await w.fake.push("CHANNEL_UPDATE", channel(A_ROOM, A, "renamed"))
        await until(lambda: w.a.events("CHANNEL_UPDATE"), "the one after it")
        assert [f["t"] for f in w.a.frames if f["op"] == 0] == ["READY", "GUILD_CREATE", "CHANNEL_CREATE", "CHANNEL_DELETE", "CHANNEL_UPDATE"]
        assert [f["s"] for f in w.a.frames if f["op"] == 0] == [1, 2, 3, 4, 5] and w.a.events("CHANNEL_CREATE")[0]["id"] == "510050"
    drive(tmp_path, go)


def test_a_server_unpaired_while_it_was_read_is_given_to_no_one(tmp_path):
    async def go(w):
        hold = w.fake.hold.setdefault(f"GET /guilds/{A}", asyncio.Event())
        await w.a.connect(identify=False)
        await w.a.send(2, {"token": KEY_A})
        await until(lambda: w.fake.got(f"GET /guilds/{A}"), "its server being read")
        w.relay.table.forget(A)                                                                    # its row alone, as the daily sweep takes it
        hold.set()
        await until(lambda: w.a.code, "its wire to close")
        assert w.a.code == 4004 and w.a.ops() == [10] and len(w.a.frames) == 1
    drive(tmp_path, go)


def test_a_wire_that_never_identifies_sends_too_much_at_once_or_falls_too_far_behind_is_closed(tmp_path):
    async def go(w):
        idle = await Install(w.relay, w.http, KEY_A).connect(identify=False)
        async with asyncio.timeout(5):
            while idle.code is None:                                                               # it keeps its heart going and says nothing else
                await idle.send(1, None)
                await asyncio.sleep(0.02)
        assert idle.code == 4009
        loud = await Install(w.relay, w.http, KEY_A).connect(identify=False)
        await loud.ws.send_str("x" * (wire.FRAME + 1))
        await until(lambda: loud.code, "the close")
        assert loud.code == 1009
        await w.both()
        await w.a.send(2, {"token": KEY_B})                                                        # a second IDENTIFY on one wire is no one's
        await settle()
        assert len(w.a.events("READY")) == 1 and set(w.relay.wires.live) == {sha(KEY_A), sha(KEY_B)} and w.b.code is None
        for n in range(9):                                                                         # more than it was let take any of
            w.relay.wires.route("MESSAGE_CREATE", message(str(n), A_ROOM, "x" * (1 << 20), A))
        one = w.relay.wires.live[sha(KEY_A)]
        assert one.behind > 9 << 20 and w.relay.held > 9 << 20
        await until(lambda: one.over, "its end")
        assert one.out.empty()                                                                     # what it has not taken is gone at once
        await until(lambda: w.a.code, "the close")
        assert w.a.code == 4000 and sha(KEY_A) not in w.relay.wires.live and w.b.code is None      # so it knows, and reads the gap back
        assert w.relay.held == w.relay.meter(A).held == 0
    drive(tmp_path, go, patience=1.0, limits=WIDE)


def test_only_the_relays_own_unpair_typed_and_sent_unpairs_a_server(tmp_path, monkeypatch):
    async def go(w):
        await w.both()
        for n, kw in enumerate((dict(kind=4, own=True), dict(own=True), dict(kind=4)), 1):         # an install's own command of that name, or one still being typed
            await w.fake.push("INTERACTION_CREATE", typed("unpair", iid=str(570200 + n), token=f"interaction-token-{n}", **kw))
            await until(lambda: len(w.a.events("INTERACTION_CREATE")) == n, "it, like any other")
        assert w.a.code is None and w.relay.table.install(A) == sha(KEY_A) and w.answered() == []
        monkeypatch.setattr(w.relay.table, "_write", broken)                                       # a disk that is full
        assert await pair_typed(w, 1, name="unpair") == words.NOT_SAVED and (await w.a.own("DELETE", "/pair"))[0] == 503
        assert w.a.code is None and w.relay.table.install(A) == sha(KEY_A)
        monkeypatch.undo()
        assert await pair_typed(w, 2, name="unpair") == words.UNPAIRED
    drive(tmp_path, go, limits=WIDE)


def test_no_more_codes_than_the_relay_holds_are_given_until_one_is_spent(tmp_path, monkeypatch):
    monkeypatch.setattr(pairing, "CODES", 3)

    async def go(w):
        assert [(await w.no_one.own("POST", "/pair", key=f"made-up-{n}"))[0] for n in range(4)] == [200, 200, 200, 503]
        w.relay.clock.at += 600
        assert (await w.no_one.own("POST", "/pair"))[0] == 200
    drive(tmp_path, go, clock=HandClock())


def test_more_than_120_frames_a_minute_close_the_wire(tmp_path):
    async def go(w):
        await w.a.connect()
        for _ in range(119):                                                                       # with its IDENTIFY, 120
            await w.a.send(1, None)
        await until(lambda: len(w.a.ops()) == 120, "every answer")
        assert w.a.code is None
        await w.a.send(1, None)
        await until(lambda: w.a.code, "the close")
        assert w.a.code == 4008
        await w.b.connect()
        for _ in range(300):
            w.relay.clock.at += 0.51
            answers = len(w.b.ops())
            await w.b.send(1, None)
            await until(lambda: len(w.b.ops()) > answers, "its answer")
        assert w.b.code is None
    drive(tmp_path, go, clock=HandClock())


def test_one_person_has_three_servers_at_most_whoevers_yerks_they_are(tmp_path):
    """What an install may ask is bounded by the server, so a person with fifty servers would have fifty shares of it."""
    async def go(w):
        table = w.relay.table
        for server in (A, B):
            table.forget(server)
        servers = [str(590001 + n) for n in range(4)]

        async def pair(n, server, uid):
            _, asked = await Install(w.relay, w.http, f"canary-key-{n}").own("POST", "/pair")
            return await pair_typed(w, n, code=asked["code"], server=server, uid=uid)
        assert [await pair(n, server, MANAGER) for n, server in enumerate(servers)] == [words.PAIRED] * 3 + [words.THREE]
        assert list(table.rows) == servers[:3] and {r["by"] for r in table.rows.values()} == {sha(MANAGER)} and MANAGER not in table.file.read_text()
        assert await pair(4, servers[3], PERSON) == words.PAIRED                                   # someone else may
        assert await pair_typed(w, 5, name="unpair", server=servers[0]) == words.UNPAIRED and await pair(6, A, MANAGER) == words.PAIRED
        rows = json.loads(table.file.read_text())
        table.file.write_text(json.dumps([*rows, {**rows[0], "guild": B, "install": sha("x"), "by": sha(MANAGER)}]))
        with pytest.raises(Refused):                                                               # nor does a table with four of one person's stand
            Table(tmp_path / "state", w.relay.clock)
    drive(tmp_path, go)


# What another reader might take otherwise, and the map of channels


def test_a_calls_query_is_written_anew_from_the_names_the_call_takes(tmp_path):
    async def go(w):
        members, mine = f"/guilds/{A}/members/{PERSON}", f"/applications/{APP}/guilds/{A}/commands"
        for path in (f"{SAY_A}?limit=100&before=7&after=8&around=9", f"/guilds/{A}?with_counts=1", f"/guilds/{A}?with_counts=True", f"{SAY_A}?"):
            assert (await w.a.call("GET", path))[0] == 200 and w.fake.calls[-1].path == path.rstrip("?")
        before = len(w.fake.calls)
        for path in (f"{SAY_A}?x=1", f"{SAY_A}?limit=1&limit=2", f"{SAY_A}?limit=", f"{SAY_A}?limit", f"{SAY_A}?limit=1&", f"{SAY_A}?=1", f"{SAY_A}?limit=<b>", f"{SAY_A}?limit=%31",
                     f"{SAY_A}?limit=" + "1" * 33, f"{SAY_A}?Limit=1", f"{SAY_A}?limit=1%26before=2", f"{SAY_A}?limit=1;before=2", f"{SAY_A}?limit=1?", f"/guilds/{A}?limit=1",
                     f"{members}?limit=1", f"{mine}?with_localizations=1", f"/channels/{A_ROOM}?limit=1"):
            assert (await w.a.call("GET", path))[0] == 403, path
        assert (await w.a.call("POST", f"{SAY_A}?limit=1", {}))[0] == 403 and len(w.fake.calls) == before
    drive(tmp_path, go, limits=WIDE)


def test_no_key_in_an_installs_json_can_be_taken_for_another_and_no_text_holds_half_a_character(tmp_path):
    async def go(w):
        def odd(key, value='"x"'):
            return ('{"content": "x", "data": [{%s: %s}]}' % (key, value)).encode()
        for key in ('"Message_Reference"', '"MESSAGE_REFERENCE"', r'"message_reference\u0000"', '" message_reference"', r'"message_\ud800reference"', '"Nonce"', '""',
                    '"a b"', '"a.b"', r'"ıd"', r'"message_reference\n"', f'"{"k" * 101}"'):
            assert (await w.a.call("POST", SAY_A, odd(key)))[0] == 403, key
        for half in (r'"\ud800"', r'"a\uDFFFb"', r'"\udc00\ud800"', r'["\uD83D \uDE00"]', r'"\ud83d\\ude00"', r'"\ud83d😀"'):
            assert (await w.a.call("POST", SAY_A, odd('"a"', half)))[0] == (await w.a.call("POST", SAY_A, odd('"nonce"', half)))[0] == 403, half
            data, kind = form(("payload_json", None, odd('"a"', half).decode()), ("files[0]", "x", "x"))
            assert (await w.a.call("POST", SAY_A, data, kind))[0] == 403, half
        assert w.fake.got(f"POST {SAY_A}") == []
        for key, value in ((f'"{"k" * 100}"', '"x"'), ('"en-US"', '"x"'), ('"message_references"', "1"),
                           ('"a_1"', r'"😀 😀 é \\ud800 \\😀 \"\n"')):
            assert (await w.a.call("POST", SAY_A, odd(key, value)))[0] == 200, key
            assert json.loads(w.fake.calls[-1].body) == json.loads(odd(key, value))
    drive(tmp_path, go, limits=WIDE)


def test_the_map_of_channels_holds_no_thread_that_was_put_away_and_so_many_of_a_server(tmp_path, monkeypatch):
    async def go(w):
        up, old = w.relay.up, thread("510088", A, A_ROOM)
        away = {**old, "thread_metadata": {**old["thread_metadata"], "archived": True}}
        await w.fake.push("THREAD_CREATE", old)
        await until(lambda: up.channels.get("510088") == A, "a thread in the map")
        await w.fake.push("THREAD_UPDATE", away)
        await until(lambda: "510088" not in up.channels, "it gone")
        w.fake.servers[A].append(away)
        for n in (1, 2):                                                                           # it may be read all the same, after a look each time
            assert (await w.a.call("GET", "/channels/510088/messages"))[0] == 200 and (await w.b.call("GET", "/channels/510088/messages"))[0] == 403
            assert len(w.fake.got("GET /channels/510088")) == 2 * n and "510088" not in up.channels
        hold = w.fake.hold.setdefault("GET /channels/510099", asyncio.Event())                     # one that is made while Discord is asked for it
        asked = asyncio.create_task(w.a.call("GET", "/channels/510099/messages"))
        await until(lambda: w.fake.got("GET /channels/510099"), "the look")
        await w.fake.push("CHANNEL_CREATE", channel("510099", A))
        await until(lambda: "510099" in up.channels, "it in the map")
        hold.set()
        assert (await asked)[0] == 200
        await w.fake.push("CHANNEL_DELETE", channel("510099", A))
        await until(lambda: "510099" not in up.channels, "it gone")
        monkeypatch.setattr(upstream, "MOST", 4)
        for n in (9, 7, 8, 11):
            await w.fake.push("THREAD_CREATE", thread(str(510100 + n), A, A_ROOM))
        await until(lambda: "510111" in up.channels, "the last of them")
        assert {c for c, g in up.channels.items() if g == A} == {A_ROOM, A_OTHER, "510109", "510111"}              # the oldest threads are out, no room is
        assert up.channels[B_ROOM] == B and {c: g for g, cs in up.of.items() for c in cs} == up.channels
        await w.fake.push("GUILD_DELETE", {"id": A})
        await until(lambda: up.channels == {B_ROOM: B}, "all of a server's gone with it")
        assert up.of == {B: {B_ROOM: False}}
    drive(tmp_path, go, limits=WIDE)


# T12: an install that is not connected


def test_a_person_whose_yerk_is_offline_is_told_so_once_and_a_message_there_goes_nowhere(tmp_path):
    async def go(w):
        await w.b.connect()
        await w.a.own("PUT", "/rooms", {"channels": [A_ROOM]})
        await w.fake.push("MESSAGE_CREATE", message("1", A_ROOM, "canary-of-the-offline", A))
        await w.fake.push("INTERACTION_CREATE", typed("status"))
        await w.fake.push("INTERACTION_CREATE", typed("status", iid="570002", token="interaction-token-tap", kind=3))
        await w.fake.push("INTERACTION_CREATE", typed("model", iid="570003", token="interaction-token-list", kind=4))
        await w.fake.push("INTERACTION_CREATE", typed("status", server="590001", iid="570004", token="interaction-token-else"))    # a server with no Yerk
        await until(lambda: len(w.fake.whats()) == 3 + 3, "B's reads and three answers")
        await settle()
        assert [(d["content"], d["flags"], auth) for d, auth in w.answered()] == [(words.OFFLINE, 64, None)] * 2
        [suggestions] = w.fake.got("POST /interactions/570003/interaction-token-list/callback")
        assert suggestions.body == b'{"type": 8, "data": {"choices": []}}' and suggestions.auth is None
        assert w.b.events("MESSAGE_CREATE", "INTERACTION_CREATE") == []
        assert [p.name for p in (tmp_path / "state").iterdir()] == ["servers.json"] and "canary" not in (tmp_path / "state" / "servers.json").read_text()
        await w.a.connect()
        assert w.a.events("MESSAGE_CREATE", "INTERACTION_CREATE") == []                            # nothing waited for it
        await w.fake.push("INTERACTION_CREATE", typed("status", iid="570005", token="interaction-token-back"))
        await until(lambda: w.a.events("INTERACTION_CREATE"), "it, now that its Yerk is back")
        assert len(w.answered()) == 2
        closing = asyncio.create_task(w.relay.wires.live[sha(KEY_A)].close(4000))                  # its wire on the way down is no wire
        await asyncio.sleep(0)
        w.relay.wires.route("INTERACTION_CREATE", typed("status", iid="570006", token="interaction-token-late"))
        await until(lambda: len(w.answered()) == 3, "an answer")
        await closing
    drive(tmp_path, go)


# T15: the bot's own connection


def test_a_connection_discord_drops_or_calls_back_is_taken_up_where_it_stopped(tmp_path):
    async def go(w):
        await w.a.connect()
        await w.a.own("PUT", "/rooms", {"channels": [A_ROOM]})
        fake = w.fake
        assert fake.queries == ["/gateway?v=10&encoding=json"] and fake.identified[0]["token"] == TOKEN and fake.identified[0]["intents"] == 33281
        for n, drop in enumerate((lambda: fake.send(7), lambda: fake.ws.close(code=4000), lambda: fake.ws.close(code=1001)), 1):
            last = fake.s
            await drop()
            await until(lambda: len(fake.resumed) == n, "a RESUME")
            assert fake.resumed[-1] == {"token": TOKEN, "session_id": "session-1", "seq": last} and fake.queries[-1] == "/gateway-again?v=10&encoding=json"
            await fake.push("MESSAGE_CREATE", message(str(n), A_ROOM, f"after drop {n}", A))
            await until(lambda: len(w.a.events("MESSAGE_CREATE")) == n, "the message after it")
        assert len(fake.identified) == 1 and w.a.code is None and 7 not in w.a.ops()               # the install never knew
    drive(tmp_path, go, fake=Again())


class Again(FakeDiscord):
    """The fake with Discord's other address, the one a session is taken up at."""
    async def start(self):
        await super().start()
        return self


def test_a_session_discord_no_longer_has_is_begun_again_and_every_install_told_to_connect_again(tmp_path):
    async def go(w):
        await w.a.connect()
        await w.fake.send(9, False)
        await until(lambda: len(w.fake.identified) == 2, "a new IDENTIFY")
        await until(lambda: 7 in w.a.ops(), "its wire told to connect again")                      # which is when it reads the gap back
        assert w.fake.resumed == [] and len(w.fake.got(f"PUT /applications/{APP}/commands")) == 1
        w.fake.refuse_resume = True
        await w.fake.ws.close(code=4000)
        await until(lambda: len(w.fake.identified) == 3, "a RESUME refused, then an IDENTIFY")
        assert len(w.fake.resumed) == 1
    drive(tmp_path, go)


def test_a_bot_refused_the_message_content_connects_without_it_and_says_so(tmp_path, caplog):
    async def go(w):
        assert [d["intents"] for d in w.fake.identified] == ([33281, 513] if w.fake.no_content else [33281])
        assert await w.a.own("GET", "/mode") == (200, {"messages": "mentions" if w.fake.no_content else "all"})
        assert (await w.no_one.own("GET", "/mode"))[0] == 401
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path / "with", go)
        assert "message content" not in caplog.text
        drive(tmp_path / "without", go, fake=FakeDiscord(no_content=True))
    assert len([r for r in caplog.records if "refused the message content" in r.getMessage()]) == 1


def test_a_heart_that_gets_no_answer_is_a_connection_gone(tmp_path):
    async def go(w):
        await until(lambda: len(w.fake.beats) >= 2, "two heartbeats")
        assert w.fake.beats[-1] == w.fake.s and w.fake.resumed == []
        w.fake.acks = False
        await until(lambda: w.fake.resumed, "a new connection")
        assert len(w.fake.identified) == 1
    drive(tmp_path, go, fake=FakeDiscord(beat=0.4))


@pytest.mark.parametrize("hello", [False, True])
def test_a_connection_on_which_discord_says_nothing_is_begun_again(tmp_path, monkeypatch, caplog, hello):
    """Without it everyone's Yerk waits, for good, behind one silent connection."""
    monkeypatch.setattr(upstream.Upstream, "deaf", 0.5, raising=False)

    async def go(w):
        if hello:                                                                                  # it was well, and then no frame came, not a heartbeat's answer
            await until(lambda: w.fake.resumed, "its session taken up on another")
        assert len(w.fake.identified) == 1 and len(w.fake.queries) > 1 and w.relay.up.ready.is_set()
        ended = [r.getMessage() for r in caplog.records if "ended" in r.getMessage()]
        assert ended == ["🟠 the connection to Discord ended: TimeoutError"] * (len(w.fake.queries) - 1)
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go, fake=FakeDiscord(mute=0 if hello else 1))


def test_a_session_that_timed_out_or_an_address_gone_for_minutes_is_not_asked_for_again(tmp_path):
    async def go(w):
        for n, code in enumerate((4009, 4007), 2):
            await w.fake.ws.close(code=code)
            await until(lambda: len(w.fake.identified) == n, "a new IDENTIFY")
        await until(lambda: w.relay.up.session == "session-3", "its READY")
        w.relay.up.resume_at = "ws://127.0.0.1:1/"                                                 # no one there
        await w.fake.ws.close(code=4000)
        await until(lambda: len(w.fake.identified) == 4, "one more, at the first address")
        assert w.fake.resumed == []
        await w.fake.ws.close(code=4013)                                                           # after which Discord says not to come back
        assert await asyncio.wait_for(w.relay.ended, 5) == "Discord refused the bot's connection, code 4013"
    drive(tmp_path, go, retry=0.0005)


def broken(*_):
    raise OSError(f"{CANARY} {TOKEN}")


def test_a_failure_is_logged_by_its_kind_and_calls_with_no_key_the_relay_knows_by_their_count(tmp_path, monkeypatch, caplog):
    def counted():
        """How many calls each of its lines stands for."""
        return [int(r.getMessage().removeprefix("🔴 refused: 401, no key the relay knows: ").split()[0]) for r in caplog.records if "no key" in r.getMessage()]

    async def go(w):
        monkeypatch.setattr(w.relay.rest, "_own", broken)
        status, said, _ = await w.a.call("GET", "/users/@me")
        assert (status, said) == (500, {"message": "The relay failed", "code": 0})
        await w.fake.ws.send_str(CANARY)                                                           # a frame that is no JSON
        await until(lambda: w.fake.resumed, "a new connection")
        monkeypatch.setattr(w.relay.table, "_write", broken)
        assert (await w.a.own("DELETE", "/pair"))[0] == 503
        for n in range(30):
            assert (await w.no_one.call("GET", SAY_A, key=("", STRANGER, f"made-up-{n}")[n % 3]))[0] == 401
            assert (await w.a.call("POST", SAY_B, {}))[0] == 403                                   # an install's refused calls stand in one line too
        await until(lambda: sum(counted()) == 30, "their one line, or on a slow day two")
        assert len(counted()) < 10
        for n in range(50):
            w.relay.often(f"odd {n % 25}")
        await until(lambda: "and 30 more of other kinds in that second" in caplog.text, "ten lines and one for the rest")
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go, limits=WIDE)
    lines = [r.getMessage() for r in caplog.records]
    assert {re.sub(r": \d+ in a second", "", line) for line in lines if not line.startswith(("🟢", "odd", "🔴 and 30"))} == {
        "🔴 a call failed inside the relay: OSError", "🟠 the connection to Discord ended: JSONDecodeError", "🔴 the table could not be written: OSError",
        "🔴 refused: 401, no key the relay knows", f"🔴 refused: POST /channels/{{c}}/messages, 403, install {sha(KEY_A)[:8]}"} and len(lines) < 35
    assert "🔴 a call failed inside the relay: OSError: 1 in a second" in lines


def test_each_figure_a_test_here_makes_smaller_is_the_one_meant():
    assert Limits() == Limits(rate=5.0, burst=20, under=20, bodies=2 * bodies.BODY, wide=40, refused=50, address=5000, tight=10, pause=600.0, behind=60.0, frames=120)
    assert (bodies.JSON, rest.SLOW, upstream.Upstream.deaf, upstream.IDENTIFIES, upstream.UNSEEN, pairing.CODES) == (131072, 60.0, 90.0, 900, 10_000, 10_000)


def test_neither_an_odd_event_nor_a_fault_of_the_relays_own_ends_the_bots_connection(tmp_path, caplog):
    async def go(w):
        await w.fake.push("CHANNEL_CREATE", {"guild_id": A})                                       # a channel with no id
        await w.fake.push("CHANNEL_CREATE", channel("510014", A))
        await until(lambda: "510014" in w.relay.up.channels, "the event after it")
        assert "an event could not be handed on: KeyError" in caplog.text and w.fake.resumed == []

        async def broken():
            raise RuntimeError(TOKEN)
        real, w.relay.up._connection = w.relay.up._connection, broken
        await w.fake.ws.close(code=4000)
        await until(lambda: "the connection to Discord failed: RuntimeError" in caplog.text, "its line")
        w.relay.up._connection = real
        await until(lambda: w.fake.resumed, "a RESUME")
        assert not w.relay.ended.done() and TOKEN not in caplog.text
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go)


def test_a_bot_that_began_900_sessions_in_24_hours_begins_no_more_until_the_first_of_them_is_a_day_old(tmp_path, caplog):
    async def go(w):
        up, clock = w.relay.up, w.relay.clock
        up.began.clear()
        up.began.extend([clock.at] * 450 + [clock.at + 80_000] * 450)                              # by the calendar, 450 of them another day's
        clock.at += 86_000
        assert clock.today() > date(2026, 1, 1)
        await w.fake.send(9, False)
        await until(lambda: "not connecting again for now: 900 new sessions in 24 hours" in caplog.text, "its line")
        await asyncio.sleep(0.2)
        assert len(w.fake.identified) == 1
        clock.at += 400
        await until(lambda: len(w.fake.identified) == 2, "a day after the first", 10)
        assert up.began[-1] == clock.at and len(up.began) == 900
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go, clock=HandClock(), retry=0.001)
    assert len([r for r in caplog.records if "not connecting again" in r.getMessage()]) == 1
