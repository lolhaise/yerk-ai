"""Checks the owner's standing word that one of their rooms books jobs in another room with no hold each time (need 192). The
case behind it: a room that runs other rooms booked one job in each of them, and each booking waited for the owner's word, one a
room, since the gates hold a job booked in another room (`schedule-elsewhere`) and the `schedule` tool took no standing word.
Now the owner gives it once for a room, in their own words of the running turn, and every job that room books there runs with
no hold; a worker or a send there still waits, and the word is taken back the same way. Every room, person and sentence here
is a placeholder."""
import asyncio
import json

from test_gates import Rec, call, human_turn
from test_room_scope import install

from yerk_ai import abilities
from yerk_ai import words as W
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import SessionTable

WORD = "Book the example jobs in family-room and live-room yourself from now on, no approve each time."
SAID = "book the example jobs in family-room"
BOOK = {"action": "add", "name": "fern", "kind": "note", "when": "2099-01-03 10:00", "what": "Water the example fern.", "room": "family-room"}
HINT = W.STANDING_HINT.format(word="approve")


def admin(tmp_path):
    """install's rooms (example-room and live-room owner rooms, frozen-room a sealed one, family-room a room with one person),
    example-room running and bound to the session the hook reads."""
    y = install(tmp_path, sealed=True, family=True)
    room = y.add_room("example-room", Rec())
    SessionTable(tmp_path / "state" / "sessions.json").bind("example-room", "sid-g", "one")
    return y, room


def standing(y, said=SAID, frm="example-room", **req):
    return asyncio.run(y.tool_schedule(frm, {"action": "standing", "room": "family-room", "said": said, **req}))


def pre(tool, **ti):
    return {"hook_event_name": "PreToolUse", "tool_name": f"mcp__yerk__{tool}", "tool_input": ti}


def test_a_job_booked_in_a_room_the_owner_gave_their_standing_word_for_runs_with_no_hold_each_time(tmp_path):
    """The wall: each job an owner room booked in another room was held for the owner's word, one a booking, and the
    `schedule` tool took no standing word. With the owner's standing word for family-room, every job booked there, any kind,
    runs with no hold, each a gates row naming the owner's message; a job in a room it was not given for, a worker started
    there and a send there still wait, and a held job in another room tells the room the standing word is there to offer."""
    y, room = admin(tmp_path)
    held = call(y, pre("schedule", **BOOK))["hookSpecificOutput"]
    assert held["permissionDecision"] == "deny" and held["permissionDecisionReason"].startswith("Held: a job booked in another room (family-room)")
    assert held["permissionDecisionReason"].endswith(HINT)
    human_turn(room, WORD)
    assert standing(y) == {"ok": True, "line": W.STANDING_ON.format(room="family-room", word="approve")}
    watch = {**BOOK, "kind": "script", "what": "echo a new letter", "deliver": "tell"}
    assert call(y, pre("schedule", **BOOK)) == {} == call(y, pre("schedule", **watch)) == call(y, pre("schedule", **BOOK))
    for tool, ti, what in (("schedule", {**BOOK, "room": "live-room"}, "a job booked in another room (live-room)"),
                           ("worker", {"action": "start", "brief": "Tidy the example notes.", "room": "family-room"},
                            "a worker started for another room (family-room)"),
                           ("send", {"room": "family-room", "text": "The example parcel came."}, "a send to another room (family-room)")):
        out = call(y, pre(tool, **ti))["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny" and out["permissionDecisionReason"].startswith(f"Held: {what}"), tool
        assert (HINT in out["permissionDecisionReason"]) is (tool == "schedule"), tool
    rows = [(r["gate"], r["decision"], r["rule"], r["detail"]) for r in reversed(y.ledger.rows(20, "gates"))]
    assert [r[1] for r in rows] == ["hold", "standing", "standing", "standing", "hold", "hold", "hold"]
    assert rows[1][:3] == ("approval", "standing", "schedule-elsewhere") and rows[1][3].endswith("; on the owner's standing word, m:m1")


def test_the_standing_word_is_kept_only_on_the_owners_own_words_of_this_turn_beside_the_rest_of_the_override(tmp_path):
    """No `said`, a scrap under three words, words the owner did not write this turn, or a person's message: nothing kept, and
    the next job there still waits. On the owner's own words it is kept in the room's override, the daemon's own file, beside
    what the override held already, with the owner's message; given again, nothing changes."""
    y, room = admin(tmp_path)
    over = tmp_path / "state" / "rooms" / "example-room" / "override.json"
    over.parent.mkdir(parents=True, exist_ok=True)
    over.write_text(json.dumps({"effort": "high"}))
    human_turn(room, WORD)
    for said in ("", "the example", "book every example job anywhere"):
        assert standing(y, said) == {"ok": False, "line": W.PEOPLE_NOT_SAID}, said
    human_turn(room, WORD, sender="person")
    assert standing(y) == {"ok": False, "line": W.PEOPLE_NOT_SAID}
    assert json.loads(over.read_text()) == {"effort": "high"}
    assert call(y, pre("schedule", **BOOK))["hookSpecificOutput"]["permissionDecision"] == "deny"
    human_turn(room, WORD)
    assert standing(y)["ok"]
    kept = json.loads(over.read_text())
    assert kept["effort"] == "high" and [(s["room"], s["by"], bool(s["day"])) for s in kept["standing"]] == [("family-room", "m:m1", True)]
    assert standing(y) == {"ok": True, "line": W.STANDING_SAME.format(room="family-room", needs="needs no approve")}
    assert json.loads(over.read_text()) == kept


def test_off_takes_the_standing_word_back_on_the_owners_word_and_the_next_job_there_waits_again(tmp_path):
    y, room = admin(tmp_path)
    human_turn(room, WORD)
    assert standing(y)["ok"] and call(y, pre("schedule", **BOOK)) == {}
    human_turn(room, "Ask me again before each example job in family-room.")
    assert standing(y, what="off") == {"ok": False, "line": W.PEOPLE_NOT_SAID}        # the words of an earlier turn carry nothing
    off = standing(y, "ask me again before each example job", what="off")
    assert off == {"ok": True, "line": W.STANDING_OFF.format(room="family-room", word="approve")}
    assert call(y, pre("schedule", **BOOK))["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert standing(y, "ask me again before each example job", what="off") == {
        "ok": True, "line": W.STANDING_SAME.format(room="family-room", needs="waits for approve")}
    assert json.loads((tmp_path / "state" / "rooms" / "example-room" / "override.json").read_text()) == {"standing": []}


def test_only_an_owner_room_that_is_not_sealed_keeps_one_and_never_for_its_own_room_or_a_room_that_is_none(tmp_path):
    """A sealed room and a room whose privacy is not owner book jobs for themselves only, so neither keeps a standing word;
    nor does a room for itself, whose jobs never wait, or for a name that is no room. A room named by its channel is that room."""
    y, room = admin(tmp_path)
    human_turn(room, WORD)
    for frm in ("frozen-room", "family-room", "no-such-room", ""):
        assert standing(y, frm=frm) == {"ok": False, "line": W.STANDING_ADMIN}, frm
    assert standing(y, room="example-room") == {"ok": False, "line": W.STANDING_OWN.format(word="approve")}
    assert standing(y, room="no-such-room") == {"ok": False, "line": W.PEOPLE_NO_ROOM.format(room="no-such-room")}
    assert standing(y, what="maybe") == {"ok": False, "line": W.STANDING_ON_OFF}
    assert not (tmp_path / "state" / "rooms" / "example-room" / "override.json").exists()
    assert standing(y, room="MOM_ID") == {"ok": True, "line": W.STANDING_ON.format(room="family-room", word="approve")}
    assert call(y, pre("schedule", **{**BOOK, "room": "discord:MOM_ID"})) == {}


def test_no_room_lists_the_rooms_held_and_none_holds_for_a_room_gone_from_rooms_toml_or_a_booker_sealed_since(tmp_path):
    """The list names each room held, with the day it was given, and the orders beside them (tests/test_standing_order.py). A room rooms.toml no longer names is held no more, and a room
    sealed since holds none, so its next job there waits again; an entry of the override that is no room is never read as one."""
    y, room = admin(tmp_path)
    over = tmp_path / "state" / "rooms" / "example-room" / "override.json"
    assert standing(y, room="") == {"ok": True, "line": W.STANDING_NOW.format(word="approve", rooms="none", orders="none")}
    human_turn(room, WORD)
    assert standing(y)["ok"] and standing(y, "book the example jobs", room="live-room")["ok"]
    day = {s["room"]: s["day"] for s in json.loads(over.read_text())["standing"]}
    rooms = f"family-room (since {day['family-room']}), live-room (since {day['live-room']})"
    assert standing(y, room="") == {"ok": True, "line": W.STANDING_NOW.format(word="approve", rooms=rooms, orders="none")}
    live = y.room_confs.pop("live-room")
    assert standing(y, room="") == {"ok": True, "line": W.STANDING_NOW.format(
        word="approve", rooms=f"family-room (since {day['family-room']})", orders="none")}
    y.room_confs["live-room"] = live
    y.room_confs["example-room"]["sealed"] = True
    assert y.standing("example-room") == {}
    assert call(y, pre("schedule", **BOOK))["hookSpecificOutput"]["permissionDecision"] == "deny"
    y.room_confs["example-room"].pop("sealed")
    over.write_text(json.dumps({"standing": [{"room": ["family-room"]}, "family-room", {"room": 7}, {"room": "example-room"}, {"by": "m:1"}]}))
    assert y.standing("example-room") == {}
    assert call(y, pre("schedule", **BOOK))["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_room_asked_about_booking_with_no_approve_each_time_answers_from_the_entry(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for asked in ("can you book those jobs with no approve each time?", "keep my standing word for that room"):
        assert [e["key"] for e in abilities.asked(asked, y.memory)] == ["standing-word"], asked
