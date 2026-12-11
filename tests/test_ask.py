"""An owner room asks the other assistant for a step only it can do (the `ask` tool): one post in the channel the room
watches, under a mention of that assistant so a bot's message reaches one that takes it only when mentioned, and the
assistant's answer there comes back to the room as a turn of its own. Before it, the room had no way to post there at all
(`send` posts to Yerk's own rooms, an add-on's Discord tool reads only) and only the owner could pass the ask on.
The adapter's half runs on test_watch's fakes; the daemon's half on the example layer."""
import asyncio
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import yerk_ai.channels.discord as dmod
from yerk_ai import card, daemon, gates, watch, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd

import test_paste
from fake_channel import ConsoleChannel
from test_discord import BOT, Msg
from test_watch import HELPER, OWN, OWNER, ROOM, WATCHED, Bot, Past, Spy, Watching, lines
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.ledger import Ledger
from yerk_ai.memory import DailyLog

ROOT = Path(__file__).resolve().parent.parent
ASKED = "Please open the shared folder on your screen and send back the name of the newest file in it."
POST = f"<@{HELPER}> {ASKED}\n-# asked from #studio: your answer here goes back to it"


class Asked(Past):
    """The watched channel, keeping what each post let ping (Discord's allowed mentions) and stamping each as Discord does."""
    def __init__(self, cid):
        super().__init__(cid)
        self.pinged = []

    async def send(self, content=None, file=None, nonce=None, allowed_mentions=None):
        self.pinged.append(allowed_mentions)
        m = await super().send(content, file, nonce)
        m.created_at = datetime.now(timezone.utc)
        return m


def asking(tmp_path, conf=None):
    """test_watch's room in OWN (#studio) watching #lounge, where `[watch] assistants` lists HELPER, with its day log."""
    own, watched = Spy(OWN), Asked(WATCHED)
    own.name, watched.name, room = "studio", "lounge", Watching(tmp_path, conf)
    dc = DiscordChannel("token", OWNER, [], Ledger(tmp_path / "l.sqlite"), client=Bot(own, watched), state=tmp_path,
                        capture=DailyLog(tmp_path / "daily", timezone.utc, {ROOM: ("room-id", "room")}).capture,
                        assistants=frozenset({HELPER}))
    dc.add_room(OWN, room, watch=WATCHED)
    return dc, room, own, watched


def asked_line(at, text=ASKED):
    return words.ASKED_THERE.format(who="Helper", channel="lounge", at=f"{at:%H:%M}", text=text)


async def turns(room, n=1):
    async with asyncio.timeout(20):                 # the turn the hold releases: waited for, 20 s at most
        while len(room.got) < n:
            await asyncio.sleep(0.01)


def test_an_ask_goes_where_the_room_watches_under_a_mention_and_its_answer_comes_back_as_a_turn_of_its_own(tmp_path, monkeypatch):
    """The wall (need 179): the room had no way to reach the assistant there. Now one post goes in the watched channel, its
    mention the one Discord lets ping, the assistant's settled answer after it comes back as a harness turn of its own
    (never folded into another), with the ask's own line above it, and both are in the day log; nothing else is written
    there, and the room's own channel is never held behind it."""
    monkeypatch.setattr(dmod, "ANSWER_SETTLE", 0.1)
    monkeypatch.setattr(dmod, "SETTLE", 0.2)
    dc, room, own, watched = asking(tmp_path)

    async def run():
        dc.loop = asyncio.get_running_loop()
        r = await dc.ask(ROOM, f"  {ASKED}  ")
        assert r == {"asked": "Helper", "channel": "lounge", "message": "1001", "waits": "10 min"} and room.got == []
        await dc.on_message(Msg(own, 2001, "and in here"))
        assert [g.text for g in room.got] == ["and in here"]          # its own channel: never behind the ask
        reply = Msg(watched, 1002, "The newest file is   notes-week-3.txt.", author=HELPER, name="helper-bot")
        reply.created_at = datetime.now(timezone.utc)
        await dc.on_message(reply)
        await turns(room, 2)
        async with asyncio.timeout(20):             # the answer filed under its own role once it settled
            while dc.settling or len(lines(tmp_path)) < 3:
                await asyncio.sleep(0.01)
        return watched.sent[0].created_at, reply.created_at
    at, answered = asyncio.run(run())
    assert [m.content for m in watched.sent] == [POST] and watched.writes == [("send", POST)] and watched.reactions == []
    assert watched.pinged[0].to_dict() == {"parse": [], "users": [HELPER]}     # that one mention, never everyone or a role
    answer = f"[Helper answered at {answered:%H:%M} in #lounge: The newest file is notes-week-3.txt.]"
    assert [(g.id, g.sender, g.alone, g.text) for g in room.got[1:]] == [("1001", "yerk", True, f"{asked_line(at)}\n{answer}")]
    assert dc.ledger.inbound_get("1001")["sender"] == "yerk" and dc.ledger.inbound_get("1001")["channel"] == str(WATCHED)
    log = lines(tmp_path)
    assert log[0] == f"yerk: <@{HELPER}> {ASKED} / -# asked from #studio: your answer here goes back to it" and log[1:] == ["owner: and in here",
                                                                              "assistant@helper-bot: The newest file is   notes-week-3.txt."]
    assert dc.held == {} and own.sent == []


def test_an_ask_unanswered_within_its_wait_says_so_and_a_second_while_it_waits_is_refused(tmp_path, monkeypatch):
    """An ask waits ASK_WAIT at least (a step takes the assistant a while), past a shorter `watch_wait`; one at a time, the
    second said in words and never posted; with no answer the turn says it had not come within the wait."""
    monkeypatch.setattr(dmod, "ASK_WAIT", 0.3)
    dc, room, own, watched = asking(tmp_path, {"watch_wait": 0.1})

    async def run():
        dc.loop = asyncio.get_running_loop()
        await dc.ask(ROOM, "Is the shared printer on?")
        assert dc.held[ROOM].wait == 0.3
        with pytest.raises(watch.Failed) as e:
            await dc.ask(ROOM, "And the scanner?")
        assert str(e.value) == words.ASK_WAITING.format(channel="lounge", who="Helper")
        await turns(room)
    asyncio.run(run())
    late = words.ASK_UNANSWERED.format(who="Helper", channel="lounge", wait=words.span(0.3))
    assert len(watched.sent) == 1 and room.got[0].text.endswith(f"\n{late}") and (room.got[0].sender, room.got[0].alone) == ("yerk", True)


def test_the_owners_message_there_while_an_ask_waits_joins_its_turn_and_moves_the_answer_after_it(tmp_path, monkeypatch):
    """The owner talks to the assistant there while the ask waits: one turn, the owner's (their words never ride as the
    harness's), the asked line, then the owner's message under its sent-to line, then the answer after the newest."""
    monkeypatch.setattr(dmod, "ANSWER_SETTLE", 0.1)
    dc, room, own, watched = asking(tmp_path)

    async def run():
        dc.loop = asyncio.get_running_loop()
        await dc.ask(ROOM, "Is the shared printer on?")
        await dc.on_message(Msg(watched, 1002, "check the scanner too"))
        reply = Msg(watched, 1003, "Both are on.", author=HELPER, name="helper-bot")
        reply.created_at = datetime.now(timezone.utc)
        await dc.on_message(reply)
        await turns(room)
        return watched.sent[0].created_at, reply.created_at
    at, answered = asyncio.run(run())
    sent = words.SENT_THERE.format(who="Helper", channel="lounge", quiet=words.NO_REPLY)
    assert [(g.id, g.sender, g.alone) for g in room.got] == [("1001", "owner", False)]
    assert room.got[0].text == "\n".join([asked_line(at, "Is the shared printer on?"), sent, "check the scanner too",
                                          f"[Helper answered at {answered:%H:%M} in #lounge: Both are on.]"])


def test_after_a_restart_an_open_ask_with_its_answer_in_history_comes_back_at_once(tmp_path):
    """A restart while an ask waited: its row, the room's own message there, is read back as any open row there is, and the
    answer already in the channel's history after it comes back at once, the ask's words off its post."""
    dc, room, own, watched = asking(tmp_path)
    now = datetime.now(timezone.utc)
    dc.ledger.inbound_add("1301", ROOM, str(WATCHED), "yerk", len(ASKED), created=(now - timedelta(seconds=90)).timestamp())
    watched.old[1301] = Msg(watched, 1301, POST, author=BOT)
    watched.old[1301].created_at = now - timedelta(seconds=90)
    watched.past.append(Msg(watched, 1302, "It is notes-week-3.txt.", author=HELPER, name="helper-bot"))
    watched.past[-1].created_at = now - timedelta(seconds=30)

    async def run():
        await dc.recover(WATCHED, room)
        await turns(room)
    asyncio.run(run())
    answer = f"[Helper answered at {now - timedelta(seconds=30):%H:%M} in #lounge: It is notes-week-3.txt.]"
    assert [(g.id, g.sender, g.alone, g.text) for g in room.got] == [
        ("1301", "yerk", True, f"{asked_line(now - timedelta(seconds=90))}\n{answer}")]
    assert watched.sent == [] and dc.held == {}


def test_with_two_assistants_listed_the_ask_mentions_the_newest_to_speak_there_and_with_neither_asks_no_one(tmp_path):
    dc, room, own, watched = asking(tmp_path)
    dc.assistants = frozenset({HELPER, 6666})

    async def run():
        with pytest.raises(watch.Failed) as e:                      # neither has spoken there: whom to ask is not known
            await dc.ask(ROOM, "Is the shared printer on?")
        assert str(e.value) == words.ASK_WHOM.format(channel="lounge") and watched.sent == []
        watched.past = [Msg(watched, 990, "hello"), Msg(watched, 980, "on it", author=6666), Msg(watched, 970, "hi", author=HELPER)]
        await dc.ask(ROOM, "Is the shared printer on?")               # newest first, as Discord reads a channel back
    asyncio.run(run())
    assert watched.sent[0].content.startswith("<@6666> Is the shared printer on?") and watched.pinged[0].to_dict()["users"] == [6666]


def test_the_ask_tool_is_the_owner_rooms_alone_and_says_each_wall_in_words(tmp_path):
    """The daemon's half: an owner room that watches a channel on Discord asks, and is told to end its turn; a room that
    watches none, a blank ask, a room off Discord and a person's room are each told why in words, and the tool is on the
    owner rooms' allow alone."""
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (state := tmp_path / "state").mkdir()
    y = Yerkd(private, state)
    y.add_room("example-room", ConsoleChannel())

    def ask(text, room="example-room"):
        return asyncio.run(y.tool_ask(room, text))
    assert ask("Is the shared printer on?", "no-such-room") == {"ok": False, "error": words.ASK_NO_ROOM}
    assert ask("Is the shared printer on?") == {"ok": False, "error": words.ASK_NO_WATCH}
    y.room_confs["example-room"] = {**y.room_confs["example-room"], "watch": f"discord:{WATCHED}"}
    assert ask("   ") == {"ok": False, "error": words.ASK_NOTHING}
    assert ask("Is the shared printer on?") == {"ok": False, "error": words.WATCH_NO_DISCORD}

    class Asks(ConsoleChannel):
        def __init__(self, fail=""):
            super().__init__()
            self.fail, self.asked = fail, []

        async def ask(self, room, text):
            if self.fail:
                raise watch.Failed(self.fail)
            self.asked.append((room, text))
            return {"asked": "Helper", "channel": "lounge", "message": "1001", "waits": "10 min"}
    y.channels["example-room"] = ch = Asks()
    assert ask("  Is the shared printer on?  ") == {"ok": True, "asked": "Helper", "channel": "lounge", "message": "1001",
                                                    "waits": "10 min", "next": words.ASK_NEXT.format(who="Helper")}
    assert ch.asked == [("example-room", "Is the shared printer on?")]
    y.channels["example-room"] = Asks(words.ASK_NO_ASSISTANT)
    assert ask("Is the shared printer on?") == {"ok": False, "error": words.ASK_NO_ASSISTANT}
    assert "mcp__yerk__ask" in daemon.YERK_TOOLS and "mcp__yerk__ask" in daemon.OWNER_TOOLS
    assert "mcp__yerk__ask" in y.spec_for("example-room").settings["permissions"]["allow"]
    y.room_confs["example-room"] = {**y.room_confs["example-room"], "privacy": "family", "people": [31]}
    assert ask("Is the shared printer on?") == {"ok": False, "error": words.ASK_OWNER_ONLY}
    assert "mcp__yerk__ask" not in y.spec_for("example-room").settings["permissions"]["allow"]
    assert card.step("mcp__yerk__ask", {"text": "Is the shared printer on?"}) == words.STEP["ask"]


class Refused:
    """Discord's answer to a refused call, as discord.HTTPException reads it."""
    def __init__(self, status=403, reason="Forbidden"):
        self.status, self.reason = status, reason


def test_a_discord_fault_on_the_way_is_refused_in_words_and_gives_the_slot_back(tmp_path):
    """The channel's fetch refused, the read for whom to mention cut off and the post refused each reach the room as
    ASK_NOT_POSTED in words, never Discord's own exception, with nothing posted or held; the next ask posts."""
    dc, room, own, watched = asking(tmp_path)
    del dc.client.chans[WATCHED]                    # not in the cache: fetched, and the fetch refused

    async def fetch_channel(cid):
        raise dmod.discord.Forbidden(Refused(), {"message": "Missing Access", "code": 50001})

    async def cut(limit=100, **kw):
        raise OSError("connection reset")
        yield

    async def refused(content=None, file=None, nonce=None, allowed_mentions=None):
        raise dmod.discord.Forbidden(Refused(), {"message": "Missing Permissions", "code": 50013})
    dc.client.fetch_channel, sent = fetch_channel, watched.send

    async def run():
        dc.loop = asyncio.get_running_loop()
        got = []
        for step in ("fetch", "history", "post"):
            if step == "history":
                dc.client.chans[WATCHED], dc.assistants, watched.history = watched, frozenset({HELPER, 6666}), cut
            if step == "post":
                dc.assistants, watched.send = frozenset({HELPER}), refused
            with pytest.raises(watch.Failed) as e:
                await dc.ask(ROOM, "Is the shared printer on?")
            got.append(str(e.value))
            assert ROOM not in dc.held and dc.asking == set()
        watched.send = sent
        r = await dc.ask(ROOM, "Is the shared printer on?")
        dc.held[ROOM].timer.cancel()
        return got, r
    got, r = asyncio.run(run())
    assert got == [words.ASK_NOT_POSTED.format(channel=WATCHED, why="Missing Access"),
                   words.ASK_NOT_POSTED.format(channel="lounge", why=words.ASK_DOWN),
                   words.ASK_NOT_POSTED.format(channel="lounge", why="Missing Permissions")]
    assert r["message"] == "1001" and len(watched.sent) == 1


def test_two_asks_made_at_once_post_one_and_refuse_the_other_in_words(tmp_path):
    """A turn's calls made together: the first takes the room's slot before its post's await, so the second is refused as
    one waiting is, and only one post goes there."""
    dc, room, own, watched = asking(tmp_path)
    sent = watched.send

    async def slow(content=None, file=None, nonce=None, allowed_mentions=None):
        await asyncio.sleep(0.01)                    # a real post waits on the network
        return await sent(content, file, nonce, allowed_mentions)
    watched.send = slow

    async def run():
        dc.loop = asyncio.get_running_loop()
        got = await asyncio.gather(dc.ask(ROOM, "Is the shared printer on?"), dc.ask(ROOM, "And the scanner?"), return_exceptions=True)
        dc.held[ROOM].timer.cancel()
        return got
    first, second = asyncio.run(run())
    assert first["message"] == "1001" and isinstance(second, watch.Failed)
    assert str(second) == words.ASK_WAITING.format(channel="lounge", who="Helper") and len(watched.sent) == 1 and dc.asking == set()


def test_no_default_gate_holds_an_ask_and_the_rule_the_docs_name_holds_it(tmp_path):
    """The owner's rooms ask unheld (the switch is the other assistant's own, whether it takes a bot's message), where a
    send to another room is held by default; SECURITY.md and the GUIDE say so and name the rule that holds each ask too."""
    call, built_in = ("mcp__yerk__ask", {"text": "Is the shared printer on?"}), gates.settings({"trash": "true"})
    assert gates.external_hit(*call, "example-room", built_in) is None
    assert gates.external_hit("mcp__yerk__send", {"room": "another-room", "text": "hi"}, "example-room", built_in)[0] == "send-elsewhere"
    held = gates.settings({"trash": "true", "external": {"ask-out": {"tool": "^mcp__yerk__ask$", "what": "an ask to the other assistant"}}})
    assert gates.external_hit(*call, "example-room", held) == ("ask-out", "an ask to the other assistant",
                                                              "mcp__yerk__ask {'text': 'Is the shared printer on?'}")
    for doc in ("SECURITY.md", "docs/GUIDE.md"):
        text = (ROOT / doc).read_text()
        assert "`[gates.external.ask-out]` with `tool = \"^mcp__yerk__ask$\"`" in text and "allowBots" in text, doc


def test_an_asks_words_meet_the_rules_a_sends_do_so_an_old_block_is_turned_back_once(tmp_path):
    """An ask posts the room's own words in another channel, so it is no way around the rules a send's words meet
    (turned_back): a block the room posted two days ago is turned back once, its shadow row written and nothing asked, as
    `send` and an `unsend` edit turn it back; the room's next call goes."""
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (state := tmp_path / "state").mkdir()
    y = Yerkd(private, state)
    y.add_room("example-room", ConsoleChannel())
    y.room_confs["example-room"] = {**y.room_confs["example-room"], "watch": f"discord:{WATCHED}"}

    class Asks(ConsoleChannel):
        def __init__(self):
            super().__init__()
            self.asked = []

        async def ask(self, room, text):
            self.asked.append((room, text))
            return {"asked": "Helper", "channel": "lounge", "message": "1001", "waits": "10 min"}
    y.channels["example-room"] = ch = Asks()
    day = test_paste.posted(y, "example-room", test_paste.PLAN, 2)
    assert asyncio.run(y.tool_ask("example-room", test_paste.AGAIN)) == {"ok": False, "error": words.PASTE.format(when=f"{day} at 19:22")}
    assert ch.asked == [] and y.ledger._select("SELECT rule, room FROM shadow", ()) == [{"rule": "paste", "room": "example-room"}]
    assert asyncio.run(y.tool_ask("example-room", test_paste.AGAIN))["ok"] is True
    assert ch.asked == [("example-room", test_paste.AGAIN.strip())]
