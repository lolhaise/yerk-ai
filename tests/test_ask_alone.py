"""A note to the other assistant in a channel the owner alone views goes with no hold (need 227). Before it, the built-in
ask-elsewhere rule held every note that named a channel, since others may read there, though an ask where the room watches
reaches the same assistant with no word: the owner was asked to approve a note nobody but them could read. Now the gate looks at
who views the named channel by Discord's own rules (the server's members against its roles and the channel's permission
overwrites) and holds only where a person other than the owner views it, or where it could not tell. The adapter's half runs on
test_ask_there's server; the daemon's on the example layer. Every id, name and sentence here is an example."""
import asyncio
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace as NS

import discord
import pytest

import yerk_ai.channels.discord as dmod
from yerk_ai import gates, replay, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import SessionTable
from yerk_ai.ledger import Ledger

import test_gates
from test_ask import Refused
from test_ask_there import GARDEN, NOTE, PANTRY, Looks, pre, there
from test_gates import call
from test_watch import BOT, HELPER, OWNER

GUEST, CLUB, STAFF, HELPERS = 31, 71, 72, 73     # a person in the server; a role people hold, one that administers, the helpers' own
HELD = "Held: a note in another channel of the other assistant's (#Garden Club)"


def member(uid, *roles, bot=False):
    """A member as Discord lists one: its user and the roles it holds, the role everyone has left out as Discord leaves it."""
    return {"user": {"id": str(uid), **({"bot": True} if bot else {})}, "roles": [str(r) for r in roles]}


def marks(**by):
    """A channel's permission overwrites as Discord's library answers for one id (overwrites_for): `e` for the role everyone
    has, `o` the owner's own, `g` the guest's own, `c` the club role's, `h` the helpers' role's, each True (views), False
    (does not) or left out."""
    ids = {"e": 1, "o": OWNER, "g": GUEST, "c": CLUB, "h": HELPERS}
    kept = {ids[k]: discord.PermissionOverwrite(view_channel=v) for k, v in by.items()}
    return lambda of: kept.get(of.id, discord.PermissionOverwrite())


def served(tmp_path, *members, everyone=True):
    """test_ask_there's server as Discord tells the bot of it: the owner's own, its roles, and its members read in one call
    (`asked` keeps each call). #pantry is the channel under test, and the thread "Garden Club" hangs under it."""
    dc, room, s = there(tmp_path)
    s.server.owner_id, s.asked = OWNER, []
    s.server.roles = [NS(id=1, permissions=discord.Permissions(view_channel=everyone, send_messages=True)), NS(id=CLUB, permissions=discord.Permissions()),
                      NS(id=STAFF, permissions=discord.Permissions(administrator=True)), NS(id=HELPERS, permissions=discord.Permissions())]
    s.members = [member(OWNER), member(HELPER, HELPERS, bot=True), member(BOT, bot=True), *members]
    s.pantry.overwrites_for, s.garden.parent_id, s.garden.parent = marks(), PANTRY, s.pantry

    async def listed(server, limit, after):
        s.asked.append((server, limit, after))
        return list(s.members)
    dc.client.http.get_members = listed
    return dc, s


def alone(dc, ch):
    return asyncio.run(dc.alone(ch))


def test_a_channel_hidden_from_everyone_but_the_owner_is_the_owners_alone_whoever_else_is_in_the_server(tmp_path):
    """The need: a channel everyone is denied and the owner allowed is viewed by the owner and the bots alone, though a
    person is a member of the server; so is an open channel of a server with no other person in it, and a channel the role
    everyone has never views. The members are read in one call, Discord's most."""
    dc, s = served(tmp_path, member(GUEST))
    s.pantry.overwrites_for = marks(e=False, o=True)
    assert alone(dc, s.pantry) is True and s.asked == [(1, dmod.ASK_MEMBERS, None)]
    s.pantry.overwrites_for = marks()
    assert alone(dc, s.pantry) is False                              # open, and the guest is in the server
    s.members = s.members[:3]
    assert alone(dc, s.pantry) is True                               # open, and the server holds the owner and bots alone
    dc, s = served(tmp_path, member(GUEST), everyone=False)
    assert alone(dc, s.pantry) is True                               # nobody views a channel here unless something lets them


@pytest.mark.parametrize("held, over, owned, views", [
    ((CLUB,), dict(e=False, o=True, c=True), OWNER, True),           # their role is let in
    ((), dict(e=False, o=True, g=True), OWNER, True),                # they are let in by name
    ((CLUB,), dict(e=False, c=True, g=False), OWNER, False),         # their role is let in and they are kept out by name
    ((CLUB,), dict(e=False, o=True, c=False), OWNER, False),         # their role is kept out too
    ((CLUB, HELPERS), dict(e=False, c=False, h=True), OWNER, True),  # of their two roles one is kept out and one let in: let in
    ((STAFF,), dict(e=False, o=True), OWNER, True),                  # they administer the server: every channel is theirs to view
    ((), dict(e=False, o=True), GUEST, True),                        # the server is theirs
    ((), dict(c=False), OWNER, True),                                # an open channel that keeps out a role they do not hold
    ((CLUB,), dict(c=False), OWNER, False),                          # and one that keeps out the role they hold
], ids=["role-in", "named-in", "named-out", "role-out", "two-roles", "administers", "their-server", "open", "open-role-out"])
def test_a_person_who_views_the_channel_by_any_of_discords_rules_makes_it_not_the_owners_alone(tmp_path, held, over, owned, views):
    """Discord's rules in their order: who owns the server or holds a role that administers it views every channel; else
    what everyone is let or kept from, then the person's roles together (a role let in outweighs one kept out), then the
    person by name, which outweighs both."""
    dc, s = served(tmp_path, member(GUEST, *held))
    s.server.owner_id, s.pantry.overwrites_for = owned, marks(**over)
    assert alone(dc, s.pantry) is (not views)


def test_the_librarys_own_channel_answers_for_a_person_the_bot_never_met(tmp_path):
    """On discord.py's own channel class, its overwrites as Discord sends them: one that lets a person in by name counts,
    though the bot keeps no list of members and so never met them (the library's own list of overwrites leaves such a one
    out in some versions; the answer by id never does)."""
    dc, s = served(tmp_path, member(GUEST))
    real, view = discord.TextChannel.__new__(discord.TextChannel), str(discord.Permissions(view_channel=True).value)
    real.id, real.name, real.guild = PANTRY, "pantry", s.server
    sent = [{"id": "1", "type": 0, "allow": "0", "deny": view}, {"id": str(OWNER), "type": 1, "allow": view, "deny": "0"}]
    real._overwrites = [discord.abc._Overwrites(o) for o in sent]
    assert alone(dc, real) is True
    real._overwrites.append(discord.abc._Overwrites({"id": str(GUEST), "type": 1, "allow": view, "deny": "0"}))
    assert alone(dc, real) is False


def test_a_server_that_whoever_is_no_member_can_look_into_counts_one_such_with_what_everyone_has(tmp_path):
    """A server Discord lets people look into before they join has readers its list of members never names: an open channel
    there is not the owner's alone though the owner and bots are its only members, and one hidden from everyone still is."""
    dc, s = served(tmp_path)
    assert alone(dc, s.pantry) is True
    s.server.features = ["COMMUNITY", "DISCOVERABLE"]
    assert alone(dc, s.pantry) is False
    s.pantry.overwrites_for = marks(e=False, o=True)
    assert alone(dc, s.pantry) is True
    s.server.features, s.pantry.overwrites_for = ["PREVIEW_ENABLED"], marks()
    assert alone(dc, s.pantry) is False


def test_a_thread_is_viewed_by_whoever_views_the_channel_it_hangs_under(tmp_path):
    """A thread carries no rules of its own: its channel's decide, and a thread whose channel the bot does not know is not told."""
    dc, s = served(tmp_path, member(GUEST))
    s.garden.overwrites_for = marks(e=False, o=True)                     # never read: a thread's own are not Discord's rules
    assert alone(dc, s.garden) is False
    s.pantry.overwrites_for = marks(e=False, o=True)
    assert alone(dc, s.garden) is True
    s.garden.parent = None
    assert alone(dc, s.garden) is None and len(s.asked) == 2


def test_what_it_cannot_tell_is_never_the_owners_alone(tmp_path, monkeypatch):
    """Each way the look comes back without knowing: the members refused (the bot's Server Members intent off), the call lost
    on the way, as many members as one call brings (more may follow), a member holding a role the bot was not told of, a list
    the bot itself is not in (an empty one too) and an install that names no owner. Each is None, so the note waits for the word."""
    dc, s = served(tmp_path, member(GUEST))
    s.pantry.overwrites_for = marks(e=False, o=True)
    assert alone(dc, s.pantry) is True
    s.members.append(member(GUEST + 1, 4242))
    assert alone(dc, s.pantry) is None                              # a role not known: what it lets them view is not known
    s.members.pop()
    monkeypatch.setattr(dmod, "ASK_MEMBERS", len(s.members))
    assert alone(dc, s.pantry) is None                              # a full call: the server may hold more
    monkeypatch.setattr(dmod, "ASK_MEMBERS", 1000)
    kept, s.members = s.members, []
    assert alone(dc, s.pantry) is None                              # no member at all: no answer, since the bot itself is one
    s.members = [m for m in kept if m["user"]["id"] != str(BOT)]
    assert alone(dc, s.pantry) is None and len(s.asked) == 5        # the same for a list the bot is not in
    s.members = kept
    assert alone(dc, s.pantry) is True
    dc.owner = None
    assert alone(dc, s.pantry) is None and len(s.asked) == 6        # no owner named: nobody is, and Discord is not asked
    dc.owner = OWNER
    for fault in (dmod.discord.Forbidden(Refused(), {"message": "Missing Access", "code": 50001}), ConnectionResetError("a made-up drop")):
        async def refused(server, limit, after, fault=fault):
            raise fault
        dc.client.http.get_members = refused
        assert alone(dc, s.pantry) is None


class Views(Looks):
    """test_ask_there's look, with who views the thread it knows: `says` is the answer, raised when it is an exception, never
    given when it is None."""
    def __init__(self, says=True):
        super().__init__()
        self.says, self.asked = says, []

    async def alone(self, ch):
        self.asked.append(ch.id)
        if isinstance(self.says, BaseException):
            raise self.says
        if self.says is None:
            await asyncio.sleep(5)
        return self.says


def viewed(tmp_path, says=True, conf=None):
    tmp_path.mkdir(exist_ok=True)
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    if conf is not None:
        test_gates.gated(y, conf)
    y.gates.trash = ("trash",)
    ch = Views(says)
    room = y.add_room("example-room", ch)
    SessionTable(tmp_path / "sessions.json").bind("example-room", "sid-g", "one")
    return y, room, ch


def note(channel="#Garden Club"):
    return pre("mcp__yerk__ask", {"text": NOTE, "channel": channel})


def rows(y):
    return [(r["gate"], r["decision"], r["rule"]) for r in y.ledger.rows(9, "gates")]


def test_a_note_in_a_channel_the_owner_alone_views_goes_with_no_hold_and_its_row_says_why(tmp_path):
    """The wall: the note was held for a word though nobody but the owner could read it. Now it runs at once, each time,
    nothing shown to the room, and the ledger keeps a row that says the owner alone views that channel; a channel it could
    not post in is still refused before any look at who views it."""
    y, room, ch = viewed(tmp_path)
    assert call(y, note()) == {} and call(y, note()) == {}
    assert ch.notes == [] and ch.asked == [GARDEN, GARDEN]
    assert rows(y) == [("approval", "alone", "ask-elsewhere")] * 2
    assert all(r["detail"].endswith("; the owner alone views #Garden Club") for r in y.ledger.rows(9, "gates"))
    assert not y.ledger.rows(9, "approvals")                         # nothing held, so nothing a word could release
    out = call(y, note("#kitchen"))["hookSpecificOutput"]
    assert out["permissionDecisionReason"] == words.ASK_NOT_THERE.format(why=words.ASK_THERE_NONE.format(channel="kitchen"))
    assert ch.asked == [GARDEN, GARDEN]


@pytest.mark.parametrize("says", [False, RuntimeError("a made-up fault"), None, 1], ids=["others-view", "broke", "hangs", "no-plain-yes"])
def test_a_note_in_a_channel_others_view_or_one_it_could_not_tell_waits_for_the_word_as_before(tmp_path, monkeypatch, says):
    """A person views the channel, the look broke, it ran past what is left of the gate's wait, or it answered anything but a
    plain yes: the note is held for the owner's word, its exact text shown, never refused and never let go. Where the look
    could not tell, the room is told so with the hold, and what the owner switches on; where others view it, it is not."""
    monkeypatch.setattr("yerk_ai.daemon.ASK_LOOK_WAIT", 0.4)
    y, room, ch = viewed(tmp_path, says)
    began = time.monotonic()
    out = call(y, note())["hookSpecificOutput"]
    assert time.monotonic() - began < 4
    assert out["permissionDecision"] == "deny" and out["permissionDecisionReason"].startswith(HELD)
    assert NOTE in ch.notes[0] and ch.asked == [GARDEN] and rows(y) == [("approval", "hold", "ask-elsewhere")]
    unseen = words.ASK_UNSEEN.format(word="approve")
    assert "Server Members intent" in unseen and out["permissionDecisionReason"].endswith(unseen) is (says is not False)
    assert (unseen in out["permissionDecisionReason"]) is (says is not False) and "Server Members" not in ch.notes[0]


def test_only_the_built_in_rule_gives_way_to_the_look(tmp_path):
    """An install's own ask-elsewhere rule is the owner's own word on which notes wait: it holds what it says, and who views
    the channel is never asked. A room that dropped the rule holds no note, and asks nothing either. Any other rule that
    holds a call is deaf to the look: a send to another room waits for the word whatever the gate was told."""
    own = {"external": {"ask-elsewhere": {"tool": "^mcp__yerk__ask$", "channel": "(?i)garden", "what": "a note in a club's channel"}}}
    y, room, ch = viewed(tmp_path, conf=own)
    assert not gates.looks(y.room_gates["example-room"]) and gates.looks(gates.Settings())
    out = call(y, note())["hookSpecificOutput"]
    assert out["permissionDecisionReason"].startswith("Held: a note in a club's channel (#Garden Club)") and ch.asked == []
    told = y.pre_tool("example-room", NS(turn_key="tk-1"), "sid-1", {**note(), "cwd": str(y.state)}, "", None, "Garden Club")[0]
    assert told["hookSpecificOutput"]["permissionDecisionReason"].startswith("Held: a note in a club's channel")
    y, room, ch = viewed(tmp_path / "dropped", conf={"gates_off": ["ask-elsewhere"]})
    assert not gates.looks(y.room_gates["example-room"])
    assert call(y, note()) == {} and ch.asked == [] and rows(y) == []
    y, room, ch = viewed(tmp_path / "send")
    send = {**pre("mcp__yerk__send", {"room": "example-quiet", "text": NOTE}), "cwd": str(y.state)}
    told = y.pre_tool("example-room", NS(turn_key="tk-1"), "sid-1", send, "", None, "Garden Club")[0]
    assert told["hookSpecificOutput"]["permissionDecisionReason"].startswith("Held: a send to another room")


ASK_OUT = {"external": {"ask-out": {"tool": "^mcp__yerk__ask$", "what": "an ask to the other assistant"}}}     # docs/GUIDE.md's rule that holds every ask


def test_the_look_lifts_its_own_rules_hold_and_no_other_rules(tmp_path):
    """An install whose own rule holds every ask (`[gates.external.ask-out]`, the one the guide gives) held each note before
    the look, under the built-in rule, the first that names it. The look lifts that one hold alone: the note the owner alone
    views waits under the install's rule, its exact text shown and an approval opened, and never goes on a row that says alone.
    One others view waits under the built-in rule as before, and a room that dropped the built-in rule under the install's."""
    y, room, ch = viewed(tmp_path, conf=ASK_OUT)
    assert gates.looks(y.room_gates["example-room"])                 # the built-in rule stands, so the look is made
    out = call(y, note())["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and out["permissionDecisionReason"].startswith("Held: an ask to the other assistant (`")
    assert NOTE in ch.notes[0] and ch.asked == [GARDEN] and rows(y) == [("approval", "hold", "ask-out")]
    assert [r["rule"] for r in y.ledger.rows(9, "approvals")] == ["ask-out"]
    y, room, ch = viewed(tmp_path / "others", False, conf=ASK_OUT)
    assert call(y, note())["hookSpecificOutput"]["permissionDecisionReason"].startswith(HELD) and rows(y) == [("approval", "hold", "ask-elsewhere")]
    y, room, ch = viewed(tmp_path / "dropped", conf={**ASK_OUT, "gates_off": ["ask-elsewhere"]})
    assert call(y, note())["hookSpecificOutput"]["permissionDecision"] == "deny" and ch.asked == [] and rows(y) == [("approval", "hold", "ask-out")]
    kept = gates.without(y.gates, gates.NOTE).external
    assert gates.NOTE not in kept and list(kept) == [k for k in y.gates.external if k != gates.NOTE] and gates.NOTE in y.gates.external


def test_the_standing_word_lifts_its_own_rules_hold_and_no_other_rules(tmp_path, monkeypatch):
    """The same for the one rule the owner's standing word lifts, a job booked in another room: on the word it goes with no
    hold, and an install's own rule on the schedule tool, which the word skipped before, holds the same job under its own name."""
    job = pre("mcp__yerk__schedule", {"action": "add", "name": "fern", "kind": "note", "when": "2099-01-03 10:00", "what": NOTE, "room": "example-quiet"})
    for own, row in (({}, ("approval", "standing", "schedule-elsewhere")), ({"external": {"jobs-out": {"tool": "^mcp__yerk__schedule$", "what": "a job booked"}}},
                                                                           ("approval", "hold", "jobs-out"))):
        y, room, ch = viewed(tmp_path / (row[2]), conf=own)
        assert call(y, job)["hookSpecificOutput"]["permissionDecisionReason"].startswith("Held: a job booked in another room (example-quiet)")
        monkeypatch.setattr(y, "standing", lambda room: {"example-quiet": {"room": "example-quiet", "by": "owner"}})
        out = call(y, job)
        assert rows(y)[0] == row and (out == {}) is (not own), out
        assert not own or out["hookSpecificOutput"]["permissionDecisionReason"].startswith("Held: a job booked (example-quiet) (`")


def test_a_replay_reads_a_note_that_went_on_the_look_as_the_hold_its_rule_gives(tmp_path):
    """A deploy's replay asks each version the recorded call with no look at Discord, so a version answers hold. The live row
    of a note that went because the owner alone views its channel is read as that hold, as a released one is, never as an
    answer that came out otherwise; and `alone` is among the decisions that let a call run."""
    led, held = Ledger(tmp_path / "ledger.sqlite"), {**replay.PASS, "gate": "approval", "decision": "hold", "rule": "ask-elsewhere"}
    made = {"who": "room", "room": "example-room", "t": datetime.now(timezone.utc).isoformat(),
            "payload": {"tool_name": "mcp__yerk__ask", "tool_use_id": "use-1"}}
    (record := tmp_path / "record.jsonl").write_text(json.dumps(made) + "\n")
    led.gate(room="example-room", session_id="sid-1", turn="tk-1", gate="approval", decision="alone", tool="mcp__yerk__ask",
             rule="ask-elsewhere", detail="a note; the owner alone views #Garden Club", tool_use_id="use-1")
    led.db.commit()
    got = replay.known(tmp_path, record, replay.Asked({0: held}, {}, {}), 0.0, time.time() + 60)
    assert (got["calls"], got["same"], got["off"]) == (1, 1, {})
    assert replay.way(held, {**held, "decision": "alone"}) == replay.NOW_GOES
