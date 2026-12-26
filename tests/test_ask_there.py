"""An owner room leaves the other assistant a note in another of its own channels, the one the owner names (`ask` with a
`channel`, need 204). Before it, `ask` posted only where the room watches, and `send` to that other channel's id was held for
the owner's word, approved, then refused as no room, since `send` knows Yerk's own rooms alone: the owner was asked to approve
a send that could never run. Now the note goes there under a mention of that assistant, its answer staying there for the owner,
held for the word as a send to another room is; and the gate refuses at once, never holding, a send that names no room and a
note to a channel it could not post in. The adapter's half runs on test_watch's fakes; the daemon's on the example layer.
Every id, name and sentence here is an example."""
import asyncio
import re
import shutil
from datetime import timezone
from types import SimpleNamespace as NS

import pytest

import yerk_ai.channels.discord as dmod
from yerk_ai import daemon, gates, hooks, watch, words
from yerk_ai.config import EXAMPLE_PRIVATE, audience
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import SessionTable
from yerk_ai.room import Inbound

import test_paste
from fake_channel import ConsoleChannel
from test_ask import Asked, Refused, asking
from test_discord import Msg
from test_gates import Rec, call
from test_watch import HELPER, OWN, OWNER, ROOM, WATCHED, Bot, Spy, Watching, lines
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.ledger import Ledger
from yerk_ai.memory import DailyLog

GARDEN, PANTRY, BAKERY = 44, 55, 66        # the assistant's thread, a channel it never spoke in, a channel of another server
NOTE = "The club meeting moved to Thursday at the library; please put it on the shared calendar."
POSTED = f"<@{HELPER}> {NOTE}\n-# a note from #studio: your answer stays here"


def there(tmp_path):
    """test_ask's room in #studio watching #lounge, `[watch] assistants` listing HELPER, in a server whose channels the bot
    reads: the thread "Garden Club", where HELPER answered the owner, and #pantry, where it never spoke; #bakery is in
    another server."""
    server = NS(id=1, filesize_limit=0)
    own, watched, garden, pantry, bakery = Spy(OWN), Asked(WATCHED), Asked(GARDEN), Asked(PANTRY), Asked(BAKERY)
    for ch, name in ((own, "studio"), (watched, "lounge"), (garden, "Garden Club"), (pantry, "pantry"), (bakery, "bakery")):
        ch.name, ch.guild = name, server
    bakery.guild = NS(id=2, filesize_limit=0, text_channels=[bakery], threads=[])
    server.text_channels, server.threads = [own, watched, pantry], [garden]
    garden.past = [Msg(garden, 902, "Noted, it is on the list.", author=HELPER), Msg(garden, 901, "Add the plant swap to the list.")]
    pantry.past = [Msg(pantry, 801, "Out of flour again.")]
    room = Watching(tmp_path)
    dc = DiscordChannel("token", OWNER, [], Ledger(tmp_path / "l.sqlite"), client=Bot(own, watched, garden, pantry, bakery),
                        state=tmp_path, capture=DailyLog(tmp_path / "daily", timezone.utc, {ROOM: ("room-id", "room")}).capture,
                        assistants=frozenset({HELPER}))
    dc.add_room(OWN, room, watch=WATCHED)
    return dc, room, NS(server=server, own=own, watched=watched, garden=garden, pantry=pantry, bakery=bakery)


def test_a_note_goes_in_the_channel_the_owner_names_under_the_assistants_mention_and_nothing_waits_on_it(tmp_path):
    """The need: the note posts in the channel the owner named, by its name as a person says it, under a mention of the
    assistant that answers there, that one mention the only one Discord lets ping; its answer is the owner's to read there,
    so no hold, no open row and no turn waits on it, and the room's own channel and the one it watches stay untouched. The
    day log files it as the room's own post, the ledger keeps its row, and its link, mention or id names the same channel."""
    dc, room, s = there(tmp_path)

    async def run():
        dc.loop = asyncio.get_running_loop()
        r = await dc.note(ROOM, f"  {NOTE}  ", "#garden club")
        same = [(await dc.elsewhere(ROOM, g))[:3:2] for g in ("Garden-Club", f"https://discord.com/channels/1/{GARDEN}/902",
                                                                f"<#{GARDEN}>", f" {GARDEN} ")]
        return r, same
    r, same = asyncio.run(run())
    assert r == {"asked": "Helper", "channel": "Garden Club", "message": "1001", "link": f"https://discord.com/channels/1/{GARDEN}/1001"}
    assert [m.content for m in s.garden.sent] == [POSTED] and s.garden.pinged[0].to_dict() == {"parse": [], "users": [HELPER]}
    assert same == [(s.garden, "Garden Club")] * 4
    assert dc.held == {} and dc.asking == set() and room.got == [] and dc.ledger.inbound_get("1001") is None
    assert s.own.writes == s.watched.writes == s.pantry.writes == s.bakery.writes == []
    row = dc.ledger.rows(1, "outbound")[0]
    assert (row["room"], row["channel"], row["kind"], row["message_id"], row["body"]) == (ROOM, str(GARDEN), "ask", "1001", POSTED)
    assert lines(tmp_path) == [POSTED.replace("\n", " / ").replace("<@", "yerk: <@", 1)]


def test_each_channel_a_note_cannot_go_to_is_said_in_words_and_nothing_is_posted(tmp_path):
    """A name no channel has, a name two share, a channel of another server, the channel the room watches (an ask there comes
    back: no `channel`), a room's own channel (`send` posts there), one the assistant never spoke in, an id Discord refuses
    to show the bot, a category's id and an install with no other assistant named: each a line the room can act on, and no
    post anywhere."""
    dc, room, s = there(tmp_path)
    twin = Asked(77)
    twin.name, twin.guild = "Pantry", s.server

    async def refused(cid):
        raise dmod.discord.Forbidden(Refused(), {"message": "Missing Access", "code": 50001})
    dc.client.fetch_channel = refused
    dc.client.chans[88] = NS(id=88, name="notices", guild=s.server)      # a category: no messages of its own to post among

    async def said(given):
        with pytest.raises(watch.Failed) as e:
            await dc.note(ROOM, NOTE, given)
        return str(e.value)

    async def run():
        dc.loop = asyncio.get_running_loop()
        got = [await said(g) for g in ("#kitchen", str(BAKERY), "lounge", "#studio", "pantry", "99", "88")]
        s.server.text_channels.append(twin)
        got.append(await said("pantry"))
        dc.assistants = frozenset()
        got.append(await said("Garden Club"))
        return got
    assert asyncio.run(run()) == [
        words.ASK_THERE_NONE.format(channel="kitchen"), words.ASK_THERE_OUTSIDE, words.ASK_THERE_WATCHED.format(channel="lounge"),
        words.ASK_THERE_ROOM.format(channel="studio", room=ROOM), words.ASK_THERE_NOT_THEIRS.format(channel="pantry", who="Helper", n=dmod.ASK_LOOK),
        words.ASK_NOT_POSTED.format(channel="99", why="Missing Access"), words.ASK_THERE_NONE.format(channel="notices"),
        words.ASK_THERE_MANY.format(channel="pantry", n=2),
        words.ASK_NO_ASSISTANT]
    assert all(c.sent == [] for c in (s.own, s.watched, s.garden, s.pantry, s.bakery, twin)) and dc.held == {}


def test_the_ask_tool_with_a_channel_leaves_the_note_and_the_turn_goes_on(tmp_path):
    """The daemon's half: an owner room's ask naming a channel goes to the adapter's note, even from a room that watches no
    channel, and is told its answer stays there; a blank note, a room off Discord, a refusal and a person's room are each
    told why in words, and the note's words meet the rules a send's do (an old block turned back once)."""
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (state := tmp_path / "state").mkdir()
    y = Yerkd(private, state)
    y.add_room("example-room", ConsoleChannel())
    assert not y.room_confs["example-room"].get("watch")

    class Notes(ConsoleChannel):
        def __init__(self, fail=""):
            super().__init__()
            self.fail, self.noted = fail, []

        async def note(self, room, text, given):
            if self.fail:
                raise watch.Failed(self.fail)
            self.noted.append((room, text, given))
            return {"asked": "Helper", "channel": "Garden Club", "message": "1001", "link": "https://discord.com/channels/1/44/1001"}

    def ask(text, channel="#garden club", room="example-room"):
        return asyncio.run(y.tool_ask(room, text, channel))
    assert ask(NOTE) == {"ok": False, "error": words.WATCH_NO_DISCORD}
    y.channels["example-room"] = ch = Notes()
    assert ask("   ") == {"ok": False, "error": words.ASK_NOTHING}
    assert ask(f"  {NOTE}  ", "  #garden club ") == {"ok": True, "asked": "Helper", "channel": "Garden Club", "message": "1001",
                                                       "link": "https://discord.com/channels/1/44/1001",
                                                       "next": words.ASK_THERE_NEXT.format(who="Helper", channel="Garden Club")}
    assert ch.noted == [("example-room", NOTE, "#garden club")]
    day = test_paste.posted(y, "example-room", test_paste.PLAN, 2)
    assert ask(test_paste.AGAIN) == {"ok": False, "error": words.PASTE.format(when=f"{day} at 19:22")} and len(ch.noted) == 1
    y.channels["example-room"] = Notes(words.ASK_THERE_NONE.format(channel="kitchen"))
    assert ask(NOTE, "kitchen") == {"ok": False, "error": words.ASK_THERE_NONE.format(channel="kitchen")}
    y.room_confs["example-room"] = {**y.room_confs["example-room"], "privacy": "family", "people": [31]}
    assert ask(NOTE) == {"ok": False, "error": words.ASK_OWNER_ONLY}


class Looks(Rec):
    """A room's channel whose look at a named channel knows the assistant's thread "Garden Club" alone, and posts nothing."""
    async def elsewhere(self, room, given):
        if given.strip().lstrip("#").lower() != "garden club":
            raise watch.Failed(words.ASK_THERE_NONE.format(channel=given.strip().lstrip("#")))
        return NS(id=GARDEN), HELPER, "Garden Club"


def gated(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.gates.trash = ("trash",)
    ch = Looks()
    room = y.add_room("example-room", ch)
    SessionTable(tmp_path / "sessions.json").bind("example-room", "sid-g", "one")
    return y, room, ch


def pre(tool, ti):
    return {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti}


def test_a_send_to_a_channel_no_room_has_is_refused_at_once_never_held_for_a_word_and_names_the_way(tmp_path):
    """The wall: a send to a channel id no room has was held, the owner approved its exact text, and the send then answered
    no room. Now the gate refuses it before any hold, in the words the tool says, which on an install with another
    assistant name the way to one of its channels; nothing is shown to the room or asked of the owner."""
    y, room, ch = gated(tmp_path)
    y.conf["watch"] = {"assistants": [str(HELPER)]}
    why = words.SEND_NO_ROOM.format(room="4242", rooms="example-room") + words.SEND_NO_ROOM_ASK
    out = call(y, pre("mcp__yerk__send", {"room": "4242", "text": NOTE}))["hookSpecificOutput"]
    assert (out["permissionDecision"], out["permissionDecisionReason"]) == ("deny", words.SEND_NOT_SENT.format(why=why))
    assert ch.notes == [] and [(r["gate"], r["decision"]) for r in y.ledger.rows(5, "gates")] == [("send", "deny")]
    made = audience("example-room", y.room_confs["example-room"])
    assert asyncio.run(y.tool_send("4242", NOTE, "", "example-room", made=made)) == {"ok": False, "error": why}
    y.conf["watch"] = {}                                              # no other assistant: the rooms alone, as before
    assert asyncio.run(y.tool_send("4242", NOTE, "", "example-room", made=made)) == {
        "ok": False, "error": "no room '4242'; rooms: example-room"}
    assert "Held:" in call(y, pre("mcp__yerk__send", {"room": "example-quiet", "text": NOTE}))["hookSpecificOutput"][
        "permissionDecisionReason"]                                   # a room of rooms.toml's: held for the word as before


def test_a_note_to_a_channel_it_cannot_reach_is_refused_at_once_and_one_it_can_waits_for_the_word(tmp_path):
    """An ask naming a channel the adapter's look cannot post in is refused at the gate, never held; one it can is held for
    the owner's word as a send to another room is (ask-elsewhere), the room shown its exact text, and the word lets that
    same call run once. An ask with no channel, where the room watches, is held by no default rule, as before."""
    y, room, ch = gated(tmp_path)
    out = call(y, pre("mcp__yerk__ask", {"text": NOTE, "channel": "#kitchen"}))["hookSpecificOutput"]
    assert out["permissionDecisionReason"] == words.ASK_NOT_THERE.format(why=words.ASK_THERE_NONE.format(channel="kitchen"))
    assert ch.notes == [] and [(r["gate"], r["decision"]) for r in y.ledger.rows(5, "gates")] == [("ask", "deny")]
    note = pre("mcp__yerk__ask", {"text": NOTE, "channel": "#Garden Club"})
    out = call(y, note)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and out["permissionDecisionReason"].startswith(
        "Held: a note in another channel of the other assistant's (#Garden Club)")
    assert ch.notes[0].startswith(f"{words.WORKING} held: a note in another channel of the other assistant's (#Garden Club)\n")
    assert NOTE in ch.notes[0]                                        # the exact text the word would let go
    room.busy, room.inflight = True, [Inbound("m2", "owner", "approve")]
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})
    assert call(y, note) == {}                                        # released, once: the same call
    assert call(y, note)["hookSpecificOutput"]["permissionDecision"] == "deny"     # the next is held again
    assert call(y, pre("mcp__yerk__ask", {"text": NOTE})) == {}
    assert gates.external_hit("mcp__yerk__ask", {"text": NOTE, "channel": "  "}, "example-room", gates.Settings()) is None


def test_a_look_at_the_named_channel_that_hangs_is_refused_in_time_and_never_held(tmp_path, monkeypatch):
    """The gate's look waits ASK_LOOK_WAIT at most: Discord not answering refuses the note in words, holds nothing and leaves
    the hook answering."""
    monkeypatch.setattr("yerk_ai.daemon.ASK_LOOK_WAIT", 0.05)
    y, room, ch = gated(tmp_path)

    async def hangs(room, given):
        await asyncio.sleep(5)
    ch.elsewhere = hangs
    out = call(y, pre("mcp__yerk__ask", {"text": NOTE, "channel": "#Garden Club"}))["hookSpecificOutput"]
    assert out["permissionDecisionReason"] == words.ASK_NOT_THERE.format(why=words.ASK_DOWN) and ch.notes == []


def test_the_gates_look_ends_inside_the_gate_hooks_own_wait():
    """The look runs inside the PreToolUse hook, whose curl gives up at its --max-time, and Claude Code then refuses the
    call itself (GATE_DOWN) while the daemon goes on: a look bound past that wait would end as GATE_DOWN, and one done
    after it would still hold the call and post its card. So the bound sits inside the curl's wait with 3 s left for
    pre_tool and the answer, read off the command settings_for writes, and the hook's own timeout outlasts the curl."""
    gate = hooks.settings_for("URL", "HEADER")["PreToolUse"][0]["hooks"][0]
    wait = float(re.search(r"--max-time (\d+(?:\.\d+)?) ", gate["command"]).group(1))
    assert 0 < daemon.ASK_LOOK_WAIT <= wait - 3 and wait < gate["timeout"]
    assert wait == hooks.GATE_WAIT


def test_the_gates_look_in_a_room_that_is_not_the_owners_answers_owner_only_and_never_asks_the_adapter(tmp_path):
    """ask_refusal in a room with people: the tool is the owner's rooms' alone, so its look at a named channel is never made."""
    y, room, ch = gated(tmp_path)
    looked = []

    async def look(room, given):
        looked.append(given)
        return NS(id=GARDEN), HELPER, "Garden Club"
    ch.elsewhere = look
    y.room_confs["example-room"] = {**y.room_confs["example-room"], "privacy": "family", "people": [31]}
    got = asyncio.run(y.ask_refusal("example-room", pre("mcp__yerk__ask", {"text": NOTE, "channel": "#Garden Club"})))
    assert got == words.ASK_OWNER_ONLY and looked == []


@pytest.mark.parametrize("where", ["", "#garden club"], ids=["an-ask", "a-note"])
def test_a_post_of_an_ask_or_a_note_lost_on_the_way_back_goes_once_more_under_the_first_ones_nonce(tmp_path, monkeypatch, where):
    """_mentioning: Discord took the first post and its answer was lost on the connection; the second carries the first one's
    nonce byte for byte, so Discord gives that message back and the channel holds one post."""
    monkeypatch.setattr(dmod, "ANSWER_SETTLE", 0.1)
    if where:
        dc, room, s = there(tmp_path)
        ch = s.garden
    else:
        dc, room, own, ch = asking(tmp_path)
        ch.past = [Msg(ch, 902, "Noted.", author=HELPER)]
    real, took = ch.send, {}

    async def lossy(content=None, file=None, nonce=None, allowed_mentions=None):
        if nonce in took:                                       # as Discord answers a nonce it took a moment ago
            ch.nonces.append(nonce)
            return took[nonce]
        took[nonce] = m = await real(content, file, nonce, allowed_mentions)
        if len(took) == 1:
            raise ConnectionResetError("a made-up drop on the way back")
        return m
    ch.send = lossy

    async def run():
        dc.loop = asyncio.get_running_loop()
        return await (dc.note(ROOM, NOTE, where) if where else dc.ask(ROOM, NOTE))
    r = asyncio.run(run())
    first, again = ch.nonces
    assert first and first.encode() == again.encode() and len(ch.sent) == 1 and r["message"] == str(ch.sent[0].id), (ch.nonces, r)
