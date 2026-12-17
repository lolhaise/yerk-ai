"""Checks what keeps one install from getting the shared bot banned for everyone, and what the relay does when an end of it is gone:
the bucket an install's calls go through, with a turn of its own for each one told to wait, the relay's own 40 a second, the pause
after too many refusals, the answer a person gets when their Yerk is offline, and the bot's own connection to Discord when it drops,
is told to come back, or is refused the message content."""
import asyncio
import time
from collections import Counter
from datetime import date

import discord
import pytest

from fake_discord import A, A_ROOM, APP, B_ROOM, TOKEN, FakeDiscord, Played, channel, message, typed
import test_relay
from test_relay import KEY_A, HandClock, Install, Stock, settle, sha, until
from yerk_ai.relay import words
from yerk_ai.relay.limits import Bucket, Limits, Second

SAY_A, SAY_B = f"/channels/{A_ROOM}/messages", f"/channels/{B_ROOM}/messages"


def drive(tmp_path, test, **kw):
    """As in test_relay.py, at the relay's real figures unless a test gives others."""
    test_relay.drive(tmp_path, test, **{"limits": Limits(), **kw})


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
        assert waits(said) == pytest.approx([round(0.2 * n, 3) for n in range(1, 81)], abs=0.0011)        # each its own, none twice
        assert {h["Via"] for s, _, h in said if s == 429} == {"1.1 yerk-relay"}
        assert [(await w.b.call("POST", SAY_B, {"content": "b"}))[0] for _ in range(20)] == [200] * 20      # the same second
        # a second on, five of A's turns have come: a new call is told to come after all eighty, and takes none of the five
        w.relay.clock.at += 1
        assert waits([await w.a.call("POST", SAY_A, {"content": "one more, a longer one"})]) == pytest.approx([0.2 * 81 - 1], abs=0.0011)
        assert [(await w.a.call("POST", SAY_A, {"content": f"a {n:02}"}))[0] for n in range(20, 25)] == [200] * 5
        assert len(w.fake.got(f"POST {SAY_A}")) == 25
    drive(tmp_path, go, clock=HandClock())


def test_the_relays_own_calls_and_every_installs_share_forty_a_second_and_an_interactions_answer_does_not_count(tmp_path):
    async def go(w):
        await w.both()
        await w.fake.push("INTERACTION_CREATE", typed("status"))
        await until(lambda: w.a.events("INTERACTION_CREATE"), "the interaction")
        w.relay.clock.at += 1                                                                      # the connects' reads are in the second before
        before = len(w.fake.calls)
        said = [await i.call("POST", say, {"content": f"{n:02}"}) for n in range(30) for i, say in ((w.a, SAY_A), (w.b, SAY_B))]
        assert [s for s, _, _ in said] == [200] * 40 + [429] * 20 and len(w.fake.calls) - before == 40
        assert waits(said) == [1.0] * 20                                                           # forty more turns stand a second on
        answer = {"type": 4, "data": {"content": "hi"}}
        assert (await w.a.call("POST", "/interactions/570001/interaction-token-one/callback", answer, key=""))[0] == 204
        w.relay.clock.at += 1
        assert [(await i.call("POST", say, {"content": f"{n:02}"}))[0] for n in range(20, 30) for i, say in ((w.a, SAY_A), (w.b, SAY_B))] == [200] * 20
        assert len(w.fake.calls) - before == 61
    drive(tmp_path, go, clock=HandClock(), limits=Limits(rate=100, burst=100))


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
    drive(tmp_path, go, clock=HandClock())


@pytest.mark.parametrize("whose", ["its own bucket", "the relay's second", "Discord's"])
def test_a_busy_install_slows_down_and_loses_nothing(tmp_path, monkeypatch, whose):
    """The stock library sends far more at once than may pass: nothing is raised, and each message reaches Discord once."""
    rooms = [str(611000 + n) for n in range(40)]
    fake = FakeDiscord()
    fake.servers[A] += [channel(c, A) for c in rooms]
    limits, least = {"its own bucket": (Limits(rate=60, burst=5, wide=1000), 30 / 60), "the relay's second": (Limits(rate=1000, burst=1000, wide=30), 0.9),
                     "Discord's": (Limits(rate=1000, burst=1000, wide=1000, refused=1000), 0)}[whose]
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
            w.relay.meter(sha(KEY_A)).until = w.relay.clock.now() + 600
            async with asyncio.timeout(2):
                with pytest.raises(discord.HTTPException) as e:
                    await s.client.get_channel(int(A_ROOM)).send("now")
            assert e.value.status == 429 and not w.fake.got(f"POST {SAY_A}")
    drive(tmp_path, go)


def test_turns_are_given_once_each_and_never_more_than_the_limit_in_any_second():
    bucket = Bucket(5, 20)
    first = [bucket.take(0.0) for _ in range(25)]
    assert first[:20] == [0.0] * 20 and first[20:] == pytest.approx([0.2, 0.4, 0.6, 0.8, 1.0])
    assert bucket.take(1.1) == pytest.approx(0.1) and bucket.take(100.0) == 0.0                     # behind those told, then full again
    assert [bucket.take(100.0) for _ in range(20)][-1] == pytest.approx(0.2)
    second, turns = Second(40), []
    for n in range(500):                                                                           # a call every 5 ms: five times what it takes
        turns.append(n * 0.005 + second.take(n * 0.005))
    assert max(sum(1 for t in turns if at <= t < at + 0.999999) for at in turns) == 40


def test_an_install_that_connects_over_and_over_slows_itself_alone(tmp_path):
    async def go(w):
        for _ in range(7):                                                                         # three reads each: 21 of the bucket's 20
            await Install(w.relay, w.http, KEY_A).connect()
        assert (await w.a.call("GET", f"/channels/{A_ROOM}"))[0] == 429 and (await w.b.call("GET", f"/channels/{B_ROOM}"))[0] == 200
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


def test_a_bot_that_began_900_sessions_today_begins_no_more_until_tomorrow(tmp_path, caplog):
    async def go(w):
        up = w.relay.up
        up.identified = 900
        await w.fake.send(9, False)
        await until(lambda: "not connecting again today" in caplog.text, "its line")
        await asyncio.sleep(0.2)
        assert len(w.fake.identified) == 1
        w.relay.clock.at += 86400
        await until(lambda: len(w.fake.identified) == 2, "the next day", 10)
        assert up.identified == 1 and up.day > date(2026, 1, 1)
    with caplog.at_level("INFO", logger="yerk-relay"):
        drive(tmp_path, go, clock=HandClock(), retry=0.001)
    assert len([r for r in caplog.records if "not connecting again today" in r.getMessage()]) == 1
