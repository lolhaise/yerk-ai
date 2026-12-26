"""Checks the owner's standing word that one of their rooms makes rooms like a person room, each for the owner alone until it
is given to someone, with no words of the owner's each time (need 195). The case behind it: a room that keeps rooms made
ahead of the people they are for took the owner's own words of the turn for each room it made (`new_room`'s `said`), and the
standing word for the jobs in such a room took a second line of theirs after the restart, since `schedule`'s `standing` named
no room the running daemon did not serve yet. Now the owner gives the word once for the room they are made like, a few a day;
a room so made takes the word for jobs that room has, and a room made on the owner's words of a turn is named for its own in
that same turn. Every room, person and sentence here is a placeholder."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

from test_discord import OWNER
from test_gates import call
from test_new_room import ASK, MADE, NEWCOMER, made, tool, tree  # noqa: F401  (the new_room tool against a fake Discord)

from yerk_ai import mcp_server
from yerk_ai import words as W
from yerk_ai.config import rooms
from yerk_ai.daemon import MAKES_A_DAY
from yerk_ai.engine import SessionTable
from yerk_ai.room import Inbound

WORD = "Keep a few spare rooms like her-room ready for me, no need to ask each time."
SAID = "keep a few spare rooms"
JOBS = "Book the example jobs in her-room yourself from now on."


def word(y, home, what="on", said=SAID, like="her-room", sender="owner"):
    """The owner's standing word given, taken back or listed in example-room's running turn, whose message is WORD."""
    home.inflight = [Inbound("m-5", sender, WORD)]
    return asyncio.run(y.tool_new_room("example-room", "", "", "", "", said, like, what))


def ahead(y, home, voice, name="spare-one", person=str(OWNER), like="her-room"):
    """A room made in a turn that holds no words of the owner's (a job's), for the owner alone."""
    home.inflight = []
    return tool(y, name=name, person=person, voice=str(voice), said="", like=like)


def override(y):
    return y.state / "rooms" / "example-room" / "override.json"


def test_a_room_made_on_the_owner_s_standing_word_takes_no_words_of_theirs_and_is_counted_for_the_day(made):  # noqa: F811
    """The wall: each room made ahead of its person took the owner's own words in the turn that made it. With their standing
    word for her-room, a room like it for the owner alone is made in a turn that holds none, by new_room's own road and its
    quiet restart, and counted for the day in the room's override beside what that file held."""
    y, home, fake, changes, voice = made
    kept = tree(y.private)
    assert ahead(y, home, voice) == {"ok": False, "line": W.PEOPLE_NOT_SAID}          # no word yet: as before
    assert fake.calls == [] and changes == [] and tree(y.private) == kept
    override(y).parent.mkdir(parents=True, exist_ok=True)
    override(y).write_text(json.dumps({"effort": "high"}))
    assert word(y, home) == {"ok": True, "line": W.MAKES_ON.format(like="her-room", most=MAKES_A_DAY)}
    assert ahead(y, home, voice) == {"ok": True, "line": W.NEW_ROOM_MADE.format(room="spare-one-on-yerk", like="her-room", channel=MADE)
                                     + W.MAKES_SENDER + f"\n{W.DONE} restart waits"}
    b = rooms(y.private)["spare-one-on-yerk"]
    assert b["people"] == [OWNER] and b["sealed"] is True and b["channel"] == f"discord:{MADE}"
    assert [c[3]["name"] for c in fake.calls if c[0] == "create_channel"] == ["spare-one-on-yerk"]
    assert [c["name"] for c in changes] == ["spare-one-on-yerk"]
    got, today = json.loads(override(y).read_text()), datetime.now(y.memory.tz).date().isoformat()
    assert got["effort"] == "high" and got["made"] == [today, 1] and [(m["like"], m["by"]) for m in got["makes"]] == [("her-room", "m:m-5")]
    assert [(c["room"], c["like"], c["by"]) for c in got["senders"]] == [("spare-one-on-yerk", "her-room", "m:m-5")]


def test_on_the_word_a_room_for_someone_else_one_like_no_room_it_was_given_for_or_one_past_the_day_s_count_waits(made):  # noqa: F811
    """The standing word makes rooms that let in no one new: a room for anyone but the owner, one like no room the word was
    given for (the default like included), and one past MAKES_A_DAY made on it today are each refused with their line, and
    nothing is made or sent; an install with no owner's id set makes none on it. The owner's own words of a turn still make
    a room past each of those walls, and it is never counted against the word."""
    y, home, fake, changes, voice = made
    word(y, home)
    kept, today = tree(y.private), datetime.now(y.memory.tz).date().isoformat()
    assert ahead(y, home, voice, person=str(NEWCOMER)) == {"ok": False, "line": W.MAKES_OWNER}
    assert ahead(y, home, voice, like="") == {"ok": False, "line": W.PEOPLE_NOT_SAID}
    override(y).write_text(json.dumps({**json.loads(override(y).read_text()), "made": [today, MAKES_A_DAY]}))
    assert ahead(y, home, voice) == {"ok": False, "line": W.MAKES_MOST.format(most=MAKES_A_DAY)}
    override(y).write_text(json.dumps({**json.loads(override(y).read_text()), "made": ["2000-01-02", MAKES_A_DAY]}))  # another day's
    y.conf["discord"].pop("owner")
    assert ahead(y, home, voice) == {"ok": False, "line": W.MAKES_OWNER}
    assert fake.calls == [] and changes == [] and tree(y.private) == kept
    home.inflight = [Inbound("m-9", "owner", ASK)]
    assert tool(y, voice=str(voice))["ok"] and json.loads(override(y).read_text())["made"] == ["2000-01-02", MAKES_A_DAY]


def test_the_standing_word_is_kept_only_on_the_owner_s_own_words_of_this_turn_and_taken_back_the_same_way(made):  # noqa: F811
    """No `said`, a scrap under three words, words the owner did not write this turn, or a person's message: nothing kept. A
    `standing` that is neither on nor off, or a `like` that is no person room, is refused; with no `like` the word's rooms
    are listed with the day each was given. Given again, nothing changes; taken back, a room made with no words waits again.
    A room that is not the owner's has no word to keep."""
    y, home, fake, changes, voice = made
    for said in ("", "a few", "keep every spare room"):
        assert word(y, home, said=said) == {"ok": False, "line": W.PEOPLE_NOT_SAID}, said
    assert word(y, home, sender="person") == {"ok": False, "line": W.PEOPLE_NOT_SAID}
    assert not override(y).exists()
    assert word(y, home, what="maybe") == {"ok": False, "line": W.MAKES_ON_OFF}
    assert word(y, home, like="example-room") == {"ok": False, "line": W.NEW_ROOM_LIKE.format(like="example-room", rooms="her-room")}
    assert word(y, home, like="") == {"ok": True, "line": W.MAKES_NOW.format(rooms=W.PEOPLE_NONE)}
    assert word(y, home) == {"ok": True, "line": W.MAKES_ON.format(like="her-room", most=MAKES_A_DAY)}
    assert word(y, home) == {"ok": True, "line": W.MAKES_SAME.format(like="her-room", needs=W.MAKES_NEEDS["on"])}
    now = datetime.now(y.memory.tz)
    listed = W.STANDING_ONE.format(room="her-room", day=f"{now:%b} {now.day}")
    assert word(y, home, like="") == {"ok": True, "line": W.MAKES_NOW.format(rooms=listed)}
    assert word(y, home, what="off") == {"ok": True, "line": W.MAKES_OFF.format(like="her-room")}
    assert ahead(y, home, voice) == {"ok": False, "line": W.PEOPLE_NOT_SAID}
    assert asyncio.run(y.tool_new_room("her-room", "", "", "", "", SAID, "her-room", "on")) == {"ok": False, "line": W.NEW_ROOM_OWNER_ONLY}
    assert fake.calls == [] and changes == []


def test_a_file_that_does_not_read_refuses_the_word_and_a_room_made_meanwhile_is_said_as_made(made, monkeypatch):  # noqa: F811
    """The standing word is kept in the room's override, never written over one that does not read. Gone bad between the word's reading and
    the day's count, the room is made and said so, with why it is not counted; its test sender's make is refused, with its row."""
    y, home, fake, changes, voice = made
    assert word(y, home)["ok"]
    good, no = override(y).read_text(), {"ok": False, "line": W.OVERRIDE_UNREAD.format(room="example-room")}
    override(y).write_text(good[:-9])
    assert word(y, home) == word(y, home, what="off") == word(y, home, like="") == no
    assert ahead(y, home, voice) == {"ok": False, "line": W.PEOPLE_NOT_SAID}      # no word that reads: the owner's own are asked for
    override(y).write_text(good)
    count = y.made_on
    monkeypatch.setattr(y, "made_on", lambda *a: [override(y).write_text(good[:-9]), count(*a)][1])
    got = ahead(y, home, voice)
    assert got["ok"] and got["line"].startswith(W.NEW_ROOM_MADE.format(room="spare-one-on-yerk", like="her-room", channel=MADE) + f"\n{no['line']}")
    assert asyncio.run(y.config_run("example-room", "test-sender-make", "spare-one-on-yerk", "one", "", "", word=True)) == no
    assert [(r["gate"], r["decision"], r["rule"]) for r in y.ledger.rows(1, "gates")] == [("config", "refused", "test-sender-make")]
    assert override(y).read_text() == good[:-9]


def test_a_room_made_on_the_word_takes_the_word_for_jobs_its_like_has_and_a_room_made_this_run_is_named_for_its_own(made):  # noqa: F811
    """The second wall: the standing word for the jobs in a new room was refused until the restart served that room, so it
    took a line of the owner's after the restart. A room made on the standing word takes the word for jobs that her-room
    has, by that same message, and its line says so; one made on the owner's words of a turn is named for its own in that
    turn. Each is kept through another room's word given or taken back before the restart, and once served, a job booked
    in it runs with no hold."""
    y, home, fake, changes, voice = made
    ids = iter(range(70, 90))

    async def create(guild, kind, **kw):
        fake.calls.append(("create_channel", guild, kind, kw))
        return {"id": str(next(ids))}
    fake.create_channel = create
    home.inflight = [Inbound("m-4", "owner", JOBS)]
    standing = {"action": "standing", "room": "her-room", "said": "book the example jobs"}
    assert asyncio.run(y.tool_schedule("example-room", standing)) == {"ok": True, "line": W.STANDING_ON.format(room="her-room", word="approve")}
    word(y, home)
    assert ahead(y, home, voice) == {"ok": True, "line": W.NEW_ROOM_MADE.format(room="spare-one-on-yerk", like="her-room", channel="70")
                                     + W.MAKES_SENDER + W.MAKES_JOBS.format(word="approve", like="her-room") + f"\n{W.DONE} restart waits"}
    home.inflight = [Inbound("m-9", "owner", ASK)]
    assert tool(y, voice=str(voice))["ok"]                              # tryout-on-yerk, on the owner's words: no word carried
    assert set(y.standing("example-room")) == {"her-room", "spare-one-on-yerk"}
    home.inflight = [Inbound("m-6", "owner", "Book the example jobs in tryout-on-yerk yourself too.")]
    assert asyncio.run(y.tool_schedule("example-room", {**standing, "room": "tryout-on-yerk"}))["line"] == W.STANDING_ON.format(
        room="tryout-on-yerk", word="approve")
    assert {r: s["by"] for r, s in y.standing("example-room").items()} == {"her-room": "m:m-4", "spare-one-on-yerk": "m:m-4",
                                                                           "tryout-on-yerk": "m:m-6"}
    y.made.clear()                                                      # the restart: served now, from rooms.toml
    y.room_confs.update({r: rooms(y.private)[r] for r in ("spare-one-on-yerk", "tryout-on-yerk")})
    assert set(y.standing("example-room")) == {"her-room", "spare-one-on-yerk", "tryout-on-yerk"}
    SessionTable(y.state / "sessions.json").bind("example-room", "sid-g", "one")
    home.busy, home.turn_key = True, "tk-1"
    book = {"action": "add", "name": "fern", "kind": "note", "when": "2099-01-03 10:00", "what": "Water the example fern.",
            "room": "spare-one-on-yerk"}
    pre = {"hook_event_name": "PreToolUse", "tool_name": "mcp__yerk__schedule", "tool_input": book}
    assert call(y, pre) == {}


def test_a_job_booked_in_a_made_room_before_the_restart_serves_it_asks_nothing_of_the_owner(made):  # noqa: F811
    """The made line said a job booked in the new room needs no approve, but until the quiet restart served it a booking
    there was held for the owner's approve, then refused as no room. Now the line says the word holds once the restart
    serves it, and a booking before that is refused by the gate before any hold and by the tool alike, nothing held and
    nothing booked; once served, it passes with no hold."""
    y, home, fake, changes, voice = made
    home.inflight = [Inbound("m-4", "owner", JOBS)]
    standing = {"action": "standing", "room": "her-room", "said": "book the example jobs"}
    assert asyncio.run(y.tool_schedule("example-room", standing))["ok"]
    word(y, home)
    assert W.MAKES_JOBS.format(word="approve", like="her-room") in ahead(y, home, voice)["line"]
    assert "once the restart serves it" in W.MAKES_JOBS
    SessionTable(y.state / "sessions.json").bind("example-room", "sid-g", "one")
    home.busy, home.turn_key = True, "tk-1"
    book = {"action": "add", "name": "fern", "kind": "note", "when": "2099-01-03 10:00", "what": "Water the example fern.",
            "room": "#spare-one-on-yerk"}
    pre = {"hook_event_name": "PreToolUse", "tool_name": "mcp__yerk__schedule", "tool_input": book}
    line = W.JOB_NOT_SERVED.format(room="spare-one-on-yerk")
    assert call(y, pre) == {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                   "permissionDecisionReason": line}}
    assert y.ledger.holds_open("example-room", 0) == []                    # no card for the owner's approve
    assert asyncio.run(y.tool_schedule("example-room", book)) == {"ok": False, "line": line}
    assert "fern" not in y.jobs.jobs()
    y.made.clear()                                                      # the restart: served now, from rooms.toml
    y.room_confs["spare-one-on-yerk"] = rooms(y.private)["spare-one-on-yerk"]
    book["room"] = "spare-one-on-yerk"
    assert call(y, pre) == {} and y.ledger.holds_open("example-room", 0) == []


def test_the_tool_takes_standing_through_the_server_and_its_other_words_are_no_longer_asked_for(made, monkeypatch):  # noqa: F811
    y, home, fake, changes, voice = made
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "example-room")
    server = mcp_server.build(y, y.port, y.hook)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert list(tools["new_room"].inputSchema["properties"]) == ["name", "person", "voice", "who", "said", "like", "standing"]
    assert not tools["new_room"].inputSchema.get("required")
    home.inflight = [Inbound("m-5", "owner", WORD)]
    got = asyncio.run(server.call_tool("new_room", {"standing": "on", "like": "her-room", "said": SAID}))
    assert json.loads((got[0] if isinstance(got, tuple) else got)[0].text) == {"ok": True, "line": W.MAKES_ON.format(
        like="her-room", most=MAKES_A_DAY)}


class Hooks:
    """Discord's side of config's test-sender-make: the bot's make on a channel, and the webhook's own record. No test
    reaches Discord; the token is made up."""

    def __init__(self):
        self.made: list[tuple[int, str]] = []

    async def make(self, cid, *, name):
        self.made.append((cid, name))
        return {"id": str(60 + len(self.made)), "type": 1, "channel_id": str(cid), "name": name, "token": "made-up-token-of-this-test"}

    async def get(self, address):
        wid = address.split("/webhooks/")[1].split("/")[0]
        return {"id": wid, "type": 1, "channel_id": str(self.made[-1][0]), "name": "a-hook", "token": "made-up-token-of-this-test"}


def chat(y, to="spare-one-on-yerk", name="spare-chat", said=""):
    """config's test-sender-make from example-room on `to`'s channel, in a turn that holds no words of the owner's."""
    return asyncio.run(y.tool_config("example-room", "test-sender-make", to, name, "", "", said))


def test_a_room_made_on_the_word_takes_its_one_test_sender_with_no_words_of_the_owner_s(made, monkeypatch):  # noqa: F811
    """The third wall: a ready room's chat line, the test sender config's test-sender-make makes on its channel, took the
    owner's words of a turn for every room made on the word. Now a room made on it takes its one test sender with none
    while the word for its like stands: made, kept and added as with their words, its row naming the word. A second one,
    one on a room not made on the word, one refused with nothing made (taken again after), and one after the word is
    taken back each wait for their words, nothing made."""
    from types import SimpleNamespace as NS
    y, home, fake, changes, voice = made
    hooks = Hooks()
    y.link = NS(test_senders=set())
    monkeypatch.setattr(y, "webhook_make", hooks.make, raising=False)
    monkeypatch.setattr(y, "webhook_get", hooks.get, raising=False)
    word(y, home)
    assert W.MAKES_SENDER in ahead(y, home, voice)["line"]
    home.inflight = []
    assert chat(y, to="her-room") == {"ok": False, "line": W.PEOPLE_NOT_SAID}                # no room made on the word
    assert chat(y, name="no good") == {"ok": False, "line": W.CONFIG_NAME} and hooks.made == []     # refused: nothing made
    got = chat(y)
    assert got["ok"] and got["line"].startswith(W.CONFIG_MADE.format(name="spare-chat", room="spare-one-on-yerk"))
    assert got["line"].endswith(W.CONFIG_ON_WORD.format(like="her-room")) and y.link.test_senders == {61}
    assert hooks.made == [(int(MADE), "spare-chat")] and (y.private / "secrets" / "spare-chat.webhook").exists()
    row = y.ledger.db.execute("SELECT decision, detail FROM gates WHERE gate = 'config' ORDER BY id DESC").fetchone()
    assert tuple(row) == ("done", "test-sender-make, room example-room, key spare-chat.webhook, id 61, spare-one-on-yerk's channel, "
                                  "on the standing word m:m-5")
    assert chat(y, name="second-chat") == {"ok": False, "line": W.PEOPLE_NOT_SAID} and len(hooks.made) == 1   # its one alone
    assert ahead(y, home, voice, name="spare-two")["ok"]
    word(y, home, what="off")
    home.inflight = []
    assert chat(y, to="spare-two-on-yerk", name="two-chat") == {"ok": False, "line": W.PEOPLE_NOT_SAID} and len(hooks.made) == 1
    home.inflight = [Inbound("m-7", "owner", "Make the chat line for spare-two-on-yerk too.")]
    assert chat(y, to="spare-two-on-yerk", name="two-chat", said="make the chat line")["ok"] and len(hooks.made) == 2
