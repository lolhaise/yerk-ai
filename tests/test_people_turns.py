"""Checks that a long turn a person's own message began hands over too ([session] handover_people), as a room's own long turns and the owner's do
already, and that what goes on with it has that person's rights and no more. Such a turn was never asked: what goes on with a turn is a message of
Yerk AI's own, and a turn of Yerk AI's own may do what a person's may not (in a room that answers the owner alone it is the owner's turn for a paid
call past its limit, its need is filed to be built, its message has the place line). So a room that answers a person ran its longest turns to the
session's end. Now what goes on carries whose turn it goes on from (Inbound.role), on its row too, and each reader of a turn's rights reads that.
Played on the busy room of tests/test_long_turns.py with the stand-in's made-up jobs; a test sender's turn is asked the same way."""
import asyncio
import json
import logging
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest
from test_go_on_together import ON, several
from test_long_turns import (  # noqa: F401
    ROOM, SMALL, Talk, compactions, copied, gate, held, lines, long, look, own, paced, pumping, rest, restarted, room_in, say, size_of, state, turns, until,
    wait_idle, y)
from test_needs import ASK, ops
from test_needs_pipeline import row as need_row
from test_owner_turns import BOTH, LEFT, LINE, asked_at, job, of, someone, told
from test_restart_at_once import cut_line, part_sent

from yerk_ai import cuts, words
from yerk_ai.config import OWNER_AUDIENCE, REPO, ROOM_WORDS, load_toml
from yerk_ai.daemon import Yerkd
from yerk_ai.ledger import Ledger
from yerk_ai.room import AS, HARNESS, LATE, PEOPLE, SEVERAL, WHOLE, Inbound, Room, folds_into, go_on, joins, turn_role

ASKED = getattr(words, "HAND_OVER_PERSON", "(no HAND_OVER_PERSON)")
WHO = [("person", "42"), ("test-webhook", "77")]         # a person of the room's, and a test sender: each the channel's own name for them
CUT_AT, LONG = 450000, job(150000, 49999, 1, 320000, 40000)      # made-up sizes: a turn cut at the first, and a job that from there is asked at 650,000


@pytest.fixture
def theirs(long, monkeypatch):  # noqa: F811
    """The busy room with `handover_people` on as well. Claude Code compacts inside a turn at its own line."""
    long.room_confs[ROOM]["handover_people"] = True
    monkeypatch.setenv("FAKE_CLAUDE_HANDS_OVER", BOTH)
    monkeypatch.setenv("FAKE_CLAUDE_GOES_ON", ON)
    monkeypatch.setenv("FAKE_CLAUDE_LINE", str(LINE))
    return long


def roles(monkeypatch):
    """Each event of a turn with whose turn it is to every reader of a turn's rights: its first message, its role, and whether it is the owner's own."""
    seen, real = [], Room._on_event

    def on_event(self, turn, ev):
        with self.lock:
            first = self.inflight[0].id if self.inflight else ""
        seen.append((first.partition("-")[0], turn_role(self.inflight), bool(self.owner_turn())))
        return real(self, turn, ev)
    monkeypatch.setattr(Room, "_on_event", on_event)
    return seen


def whose(sender, by="42"):
    """What the row of what their turn left says of whose it is: a person by who they are on the channel, a test sender by that alone."""
    return f"{AS}{sender} {by}" if sender == "person" else f"{AS}{sender}"


def asked(room):
    """The line that asks the turn to end is written, not only made: the card says so once it is (Room._hand_over), so a step let go now takes it in."""
    return room.handed and room.card.narration == words.HANDING_OVER


# the wall: asked, and what goes on is theirs
@pytest.mark.parametrize("sender, by", WHO)
def test_a_long_turn_of_theirs_is_asked_once_ends_with_its_reply_and_the_rest_goes_on_small_as_theirs(theirs, tmp_path, monkeypatch, caplog, sender, by):
    """Asked at a tenth of the window past where it started, as the owner's is; its reply is out before the copy is made; what is left is done on the
    small session in a turn that is theirs to each reader: never the owner's own, though the room answers the owner alone and the message is Yerk AI's."""
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", "780000")
    seen, room = roles(monkeypatch), room_in(theirs, chan=(chan := Talk()))
    say(theirs, room, "1", "CONTEXT:680000 hello")
    wait_idle(room)
    with caplog.at_level(logging.INFO):
        someone(theirs, room, "2", sender, job(60000, 39999, 1, 140000, 70000), by=by)
        until(lambda: state(theirs, "2") == "answered")
        wait_idle(room)
        assert chan.replies[1:] == ["did 1 2 3, left 4 5"]
        pumping(theirs, lambda: rest(theirs) == ["answered"])
        wait_idle(room)
    turn = of(theirs, "2")
    assert (turn["inbound"], turn["note"], turn["context"]) == (f"2,handover-{turn['turn_key']}", asked_at(780000), 780000)
    assert [m for x in theirs.sent if (m := x.split("\n\n")[-1]).startswith("[")] == [ASKED, words.go_on([0.0], False, True)], "its line, once, and what goes on"
    assert chan.replies[2:] == ["did 4 5"] and room.context == SMALL + 210000 and compactions(tmp_path) == 1 and not held(caplog)
    assert theirs.ledger.inbound_get(f"go-on-{turn['turn_key']}")["note"] == f"{WHOLE}; {whose(sender)}"
    went = [(role, owners) for first, role, owners in seen if first == "go"]
    assert went and set(went) == {(sender, False)} and {role for first, role, _ in seen if first == "2"} == {sender}
    who = "person" if sender == "person" else "test sender"
    assert lines(caplog, f"room {ROOM}: a turn a {who}'s message began started a call at 780000 of its 1000000 tokens, asked to end after this step")


# the line answered after the turn
@pytest.mark.parametrize("sender, by", WHO)
def test_the_line_answered_in_a_result_of_its_own_is_theirs_and_so_is_what_goes_on(theirs, monkeypatch, sender, by):
    """The step's tool ended before the line was in, so Claude Code runs the line after their turn, as a result of its own (tests/test_long_turns.py plays
    it for a turn of Yerk AI's own). That result holds the line alone, with no message of theirs in it: the line carries whose turn it was written
    into, so the result is theirs to each reader, and so is the turn that goes on, which finds nothing left. Its row says whose in the one write
    that makes it."""
    monkeypatch.setenv("FAKE_CLAUDE_DEAF", "1")
    monkeypatch.delenv("FAKE_CLAUDE_TOOL_AT")
    seen, room = roles(monkeypatch), room_in(theirs, chan=(chan := Talk()))
    left, rows, real, add = [], [], Room._rest, Ledger.inbound_add

    def _rest(self, covered, quiet):
        real(self, covered, quiet)
        if self.rest:
            left.append(([m.id.partition("-")[0] for m in covered], self.rest.role, self.left_by(ASKED)))

    def inbound_add(self, mid, *a, **k):
        rows.append((mid.partition("-")[0], k.get("note")))
        return add(self, mid, *a, **k)
    monkeypatch.setattr(Room, "_rest", _rest)
    monkeypatch.setattr(Ledger, "inbound_add", inbound_add)
    say(theirs, room, "1", "CONTEXT:500000 hello")
    wait_idle(room)
    someone(theirs, room, "2", sender, "STEPS:150000 TELL:0 the job", by=by)
    pumping(theirs, lambda: rest(theirs) == ["answered"])
    wait_idle(room)
    assert chan.replies[1:] == ["did 1"] and state(theirs, "2") == "answered" and of(theirs, "2")["inbound"] == "2", "their turn ended without the line"
    assert [m for x in theirs.sent if (m := x.split("\n\n")[-1]).startswith("[")] == [ASKED, words.go_on([0.0], False, True)]
    assert left == [(["handover"], sender, sender)] and rows[2:] == [("go", f"{WHOLE}; {whose(sender)}")]
    assert {(role, owners) for first, role, owners in seen if first in ("handover", "go")} == {(sender, False)}
    assert {first for first, _, _ in seen} >= {"2", "handover", "go"}


@pytest.mark.parametrize("sender", PEOPLE)
def test_what_goes_on_from_their_turn_is_no_turn_of_the_owners_and_a_need_it_files_is_theirs(tmp_path, sender):
    """The same message with nobody's role is the owner's own turn in a room that answers the owner alone, and its need is filed to be built. With
    theirs it is neither: a test sender's need is held, as the one its own turn files is."""
    y, rec = ops(tmp_path)  # noqa: F811
    room = y.rooms["example-room"]
    room.busy, room.inflight = True, [go_on("0123456789ab", OWNER_AUDIENCE)]
    assert room.owner_turn() and turn_role(room.inflight) == HARNESS
    room.inflight = [go_on("0123456789ab", OWNER_AUDIENCE, role=sender)]
    assert room.owner_turn() == [] and turn_role(room.inflight) == sender
    r = asyncio.run(y.tool_need("example-room", *ASK))
    filed = need_row(y, r["day"], r["n"])
    assert r["ok"] and filed["asks"][-1]["sender"] == sender and (filed["state"] == "held") is (sender == "test-webhook")


def test_one_turn_with_what_several_left_has_the_least_of_their_rights_and_says_so():
    """What a turn of Yerk AI's own left and what a person's left go on in one turn (Workers.together): that turn is the person's."""
    from yerk_ai.workers import goes_on
    both = [go_on("0123456789ab", OWNER_AUDIENCE), go_on("0123456789ac", OWNER_AUDIENCE, role="person")]
    goes_on(both, [1.0, 2.0])
    assert turn_role([both[0], *both[0].along]) == "person" and both[0].text.endswith(words.GO_ON_THEIRS) and both[0].text.count("]") == 1
    alone = [go_on("0123456789ab", OWNER_AUDIENCE)]
    goes_on(alone, [1.0])
    assert alone[0].text == words.GO_ON and turn_role(alone) == HARNESS


# its tenth
@pytest.mark.parametrize("who, by", [("owner", ""), ("person", "42")], ids=["the owner's", "their own second"])
def test_a_message_that_comes_into_their_turn_has_its_tenth_too_whoever_wrote_it(theirs, tmp_path, paced, who, by):  # noqa: F811
    """The turn began at 490,000, so it would be asked at 650,000. The owner's message taken in at 640,000 moves that to 740,000, and so does a second
    one of the person's own; the turn is still the person's, and so is what goes on."""
    room = room_in(theirs, chan=(chan := Talk()))
    say(theirs, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    someone(theirs, room, "2", "person", job(150000, 50000, 49999, 1, 3000), by="42")
    until(lambda: size_of(tmp_path, room) == 640000 and room.card.rows)
    assert someone(theirs, room, "3", who, "is EX-7 in it?", by=by) == "folded"
    paced(3)
    until(lambda: room.handed)
    assert room.since == 640000 and room.handed.text == ASKED
    paced()
    until(lambda: state(theirs, "2") == state(theirs, "3") == "answered")
    wait_idle(room)
    assert of(theirs, "2")["note"] == asked_at(740000) and chan.replies[1].startswith("did 1 2 3 4, left 5: and also ")
    assert theirs.sent.count(ASKED) == 1 and theirs.ledger.inbound_get(f"go-on-{of(theirs, '2')['turn_key']}")["note"] == f"{WHOLE}; {whose('person')}"


def test_a_second_message_of_theirs_that_waits_to_be_taken_in_is_never_met_by_the_line(theirs, paced, monkeypatch):  # noqa: F811
    """As the owner's is not (tests/test_owner_turns.py): it came as the call that would be asked had started and its tool step had not."""
    calls, real = [], Room._on_event
    monkeypatch.setattr(Room, "_on_event", lambda self, turn, ev: (real(self, turn, ev), calls.append(turn.reached))[0])
    room = room_in(theirs)
    say(theirs, room, "1", "CONTEXT:500000 hello")
    wait_idle(room)
    someone(theirs, room, "2", "person", "GROW:640000,655000", by="42")
    paced()
    until(lambda: calls[-1] == 655000)
    assert someone(theirs, room, "3", "person", "is EX-7 in it?", by="42") == "folded"
    paced()
    until(lambda: state(theirs, "3") == "answered")
    wait_idle(room)
    assert not [x for x in theirs.sent if x.startswith(BOTH)] and rest(theirs) == []


@pytest.mark.parametrize("who, by, since", [("person", "42", 655000), ("test-webhook", "77", 655000), ("owner", "", 655000), (HARNESS, "", 640000)])
def test_the_tenth_counts_from_the_size_a_message_was_taken_in_at(theirs, who, by, since):
    """One written before the running call had said its size is taken in a step later, at that size: the turn has its tenth from there, whoever wrote
    it. A note of Yerk AI's own that joined moves nothing."""
    room, msg = room_in(theirs), Inbound("3", who, "is EX-7 in it?", by=by)
    msg.sent, room.since, room.pending, room.folds = msg.text, 640000, [msg], [msg]
    room._taken(SimpleNamespace(replayed=[msg.text], accepted=[1.0], reached=655000))
    assert list(room.took) == ["3"] and room.since == since


def test_a_short_ask_of_theirs_past_the_level_is_never_cut_short(theirs, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", "")
    room = room_in(theirs, first=0, chan=(chan := Talk()))
    say(theirs, room, "1", "CONTEXT:700000 hello")
    wait_idle(room)
    someone(theirs, room, "2", "person", job(30000, 30000), by="42")
    until(lambda: state(theirs, "2") == "answered")
    wait_idle(room)
    assert chan.replies[1:] == ["did 1 2"] and not [x for x in theirs.sent if x.startswith(BOTH)] and rest(theirs) == []


# what follows
@pytest.mark.parametrize("sender, by", WHO)
def test_whose_turn_it_goes_on_from_is_on_its_row_for_the_next_yerkd(theirs, tmp_path, gate, sender, by):  # noqa: F811
    """A restart while what their turn left waits: it comes back theirs, its reply whole, as their own turn's is."""
    room = room_in(theirs)
    say(theirs, room, "1", "CONTEXT:540000 hello")
    wait_idle(room)
    someone(theirs, room, "2", sender, job(110000, 3000), by=by)
    pumping(theirs, lambda: rest(theirs) == ["received"] and room.fork is not None)
    wait_idle(room)
    which = by if sender == "person" else ""                      # a test sender is one by that alone (room.key)
    assert [(m.cap, m.role, m.by) for m in theirs.workers.waiting[ROOM]] == [(0, sender, which)]
    room.shutdown()
    gate.set()
    again, room = restarted(theirs, tmp_path)
    room.idle_reason = lambda *a, **k: "a turn runs"              # the line alone is looked at
    asyncio.run(again.workers.reattach())
    assert [(m.cap, m.late, m.role, m.by) for m in again.workers.waiting[ROOM]] == [(0, False, sender, which)]


def test_what_the_turn_that_goes_on_leaves_in_its_turn_is_theirs_still(theirs, tmp_path, monkeypatch, caplog):
    """Ten steps of 120,000: more than one session's worth, so the turn that goes on is asked too, as a turn of Yerk AI's own is, in those words: nobody
    wrote in it, so the line for a person's turn, which asks for the answer to what they wrote, would not be true. What it leaves says first that it is
    late, and whose."""
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", "650000")
    seen, room = roles(monkeypatch), room_in(theirs, chan=(chan := Talk()))
    left, real = [], Room._rest

    def _rest(self, covered, quiet):                              # each as its row is written: a quiet end puts its own note there later
        real(self, covered, quiet)
        if self.rest:
            left.append((self.rest.role, self.rest.late, theirs.ledger.inbound_get(self.rest.id)["note"]))
    monkeypatch.setattr(Room, "_rest", _rest)
    say(theirs, room, "1", "CONTEXT:130000 hello")
    wait_idle(room)
    with caplog.at_level(logging.INFO):
        someone(theirs, room, "2", "person", job(*[120000] * 10), by="42")
        pumping(theirs, lambda: rest(theirs) == ["answered"] * 2)
        wait_idle(room)
    look(theirs)
    assert chan.replies[1:] == ["did 1 2 3 4 5, left 6 7 8 9 10", "did 6 7 8 9 10"] and not room.busy
    assert left == [("person", False, f"{WHOLE}; {whose('person')}"), ("person", True, f"{LATE}; {WHOLE}; {whose('person')}")]
    assert [m for x in theirs.sent if (m := x.split("\n\n")[-1]).startswith(BOTH)] == [ASKED, words.HAND_OVER], "each line whole: both open alike"
    assert [m.partition(" started a call")[0].partition(": ")[2] for m in lines(caplog, "asked to end after this step")] == [
        "a turn a person's message began", "a turn of Yerk AI's own"]
    assert {(role, owners) for first, role, owners in seen if first == "go"} == {("person", False)}


def test_a_stop_after_the_line_ends_their_turn_and_nothing_goes_on(theirs, paced):  # noqa: F811
    room = room_in(theirs)
    say(theirs, room, "1", "CONTEXT:540000 hello")
    wait_idle(room)
    someone(theirs, room, "2", "person", job(110000, 3000), by="42")
    until(lambda: room.handed)
    assert room.handed.text == ASKED
    assert asyncio.run(theirs.room_stop(ROOM)) == {"ok": True, "line": words.STOP_DONE}
    wait_idle(room)
    look(theirs)
    assert state(theirs, "2") == "stopped" and rest(theirs) == [] and not theirs.workers.waiting.get(ROOM) and not room.queue and not room.busy


def test_what_a_restart_cut_waits_for_the_copy_after_a_long_turn_of_theirs_and_goes_on_with_what_that_one_left(theirs, tmp_path, paced, gate, monkeypatch, caplog):  # noqa: F811
    """As after a long turn of the owner's (tests/test_owner_turns.py): what a long turn left is cut at 450,000 with a person's message folded in. That
    message comes back as a turn of its own and is asked at 650,000, so the session is no longer in the middle of the cut one: one copy, then the cut one
    and what theirs left in one turn on it, which is the person's, then the row that waited."""
    room, two_steps = room_in(theirs), [[[1, CUT_AT - SMALL], [2, 1]], 0]
    say(theirs, room, "1", f"CONTEXT:{SMALL} hello")
    wait_idle(room)
    (tmp_path / "sizes" / f"{room.rp.session_id}.left").write_text(json.dumps(two_steps))      # its session holds what that turn left
    theirs.ledger.inbound_add(LEFT, ROOM, "go-on", "yerk", 9, audience=OWNER_AUDIENCE)
    asyncio.run(theirs.workers.go_on_left(late=False))
    until(lambda: size_of(tmp_path, room) == CUT_AT and room.card.rows)
    assert someone(theirs, room, "2", "person", LONG, by="42") == "folded"
    part_sent(theirs.ledger, f"{room.turn_key}-s1", "Half of it is done.")
    assert room.shutdown()
    wait_idle(room)
    monkeypatch.delenv("FAKE_CLAUDE_GROW_GATE")
    seen = roles(monkeypatch)
    with caplog.at_level(logging.INFO):
        again, room = restarted(theirs, tmp_path, chan := Talk())
        was = cuts.of(again.ledger, ROOM, again.ledger.inbound_get("2")["cut_turn"], "", [])
        room.submit(Inbound("2", "person", LONG + was[0][1], by="42", cut=was))   # as the channel hands it over at the next start
        asyncio.run(again.workers.reattach())
        own(again, "note-2", "TELL:20 note-2")
        until(lambda: state(again, "2") == "answered")
        wait_idle(room)
        assert chan.replies == ["did 1 2 3, left 4 5"] and of(again, "2")["note"] == asked_at(650000)
        mine = f"go-on-{of(again, '2')['turn_key']}"
        look(again)
        assert not room.busy and room.fork is not None and [m.id for m in again.workers.waiting[ROOM]] == [mine, LEFT, "note-2"]
        gate.set()
        pumping(again, lambda: state(again, "note-2") == "answered")
        wait_idle(room)
    copied(again)
    ends = [again.ledger.inbound_get(m)["received"] for m in (LEFT, mine)]      # the copy's row names the session it was made of: told what was cut in it
    assert told(again, ON) == (f"{several(ends)[:-1]}{words.GO_ON_THEIRS}\n{cut_line(parts=words.CUT_SAID.format(said='Half of it is done.'))}")
    assert turns(again)[-4:] == [(f"2,handover-{mine[6:]}", "ok", 650000), (None, "compacted", SMALL), (f"{LEFT},{mine}", "ok", SMALL + 360000),
                                 ("note-2", "ok", SMALL + 360020)]
    assert chan.replies[1:] == ["did 4 5", "did"] and compactions(tmp_path) == 1 and not held(caplog)
    assert {(role, owners) for first, role, owners in seen if first == "go"} == {("person", False)}
    assert {(role, owners) for first, role, owners in seen if first == "note"} == {(HARNESS, True)}, "and the note's turn is Yerk AI's own, as ever"


def test_the_owners_message_into_the_turn_that_goes_on_from_theirs_is_told_what_that_turn_cannot_do(theirs, paced):  # noqa: F811
    """As their fold into a person's own turn is (words.FOLDED_OWNER_IN): the turn is still the person's, and never the owner's own."""
    room = room_in(theirs, first=0, chan=(chan := Talk()))
    say(theirs, room, "1", "CONTEXT:540000 hello")
    wait_idle(room)
    someone(theirs, room, "2", "person", job(110000, 3000, 4000), by="42")
    until(lambda: asked(room))                                    # at its first step, which ends only now: two let go at once ran past the line
    paced()
    until(lambda: state(theirs, "2") == "answered")
    assert chan.replies[1:] == ["did 1, left 2 3"]
    pumping(theirs, lambda: room.reading and room.card.rows and any(m.role for m in room.inflight))   # what goes on, held at its own first step
    assert say(theirs, room, "3", "and EX-8?") == "folded"
    assert words.FOLDED_OWNER_IN in room.seen["and EX-8?"].sent and turn_role(room.inflight) == "person" and room.owner_turn() == []
    paced(9)
    until(lambda: state(theirs, "3") == "answered")
    wait_idle(room)
    assert chan.replies[2].startswith("did 2 3: and also ") and chan.replies[2].endswith("and EX-8?")


def test_nobody_elses_message_joins_what_goes_on_from_theirs_and_their_own_does(theirs, paced, monkeypatch):  # noqa: F811
    """As in the person's own turn: what goes on is theirs, so another person's message or a test sender's waits for a turn of its own, each with its own
    rights (a test sender's need is held, where one filed in the person's turn is built); the person's next message joins it."""
    seen, room = roles(monkeypatch), room_in(theirs, first=0, chan=(chan := Talk()))
    say(theirs, room, "1", "CONTEXT:540000 hello")
    wait_idle(room)
    someone(theirs, room, "2", "person", job(110000, 3000, 4000), by="42")
    until(lambda: asked(room))
    paced()
    until(lambda: state(theirs, "2") == "answered")
    pumping(theirs, lambda: room.reading and room.card.rows and any(m.role for m in room.inflight))
    assert [someone(theirs, room, mid, sender, f"EX-{mid}?", by=by) for mid, sender, by in (
        ("3", "test-webhook", "77"), ("4", "person", "43"), ("5", "person", "42"))] == ["queued", "queued", "folded"]
    assert {(m.sender, m.role, m.by) for m in room.inflight} == {(HARNESS, "person", "42"), ("person", "", "42")}
    paced(9)
    until(lambda: state(theirs, "3") == state(theirs, "4") == state(theirs, "5") == "answered")
    wait_idle(room)
    assert chan.replies[2].startswith("did 2 3: and also ") and chan.replies[2].endswith("EX-5?") and rest(theirs) == ["answered"]
    assert [(of(theirs, mid)["inbound"], {(role, owners) for first, role, owners in seen if first == mid}) for mid in "34"] == [
        ("3", {("test-webhook", False)}), ("4", {("person", False)})]


def test_who_may_join_what_goes_on_is_read_from_whose_turn_it_goes_on_from():
    one, other, test, his, note = (Inbound("9", sender, "hello", by=by) for sender, by in (
        ("person", "42"), ("person", "43"), ("test-webhook", "77"), ("owner", ""), (HARNESS, "")))
    mine, theirs_, tests, holds = (go_on(f"0123456789a{k}", OWNER_AUDIENCE, role=role, by=by) for k, (role, by) in enumerate((
        ("", ""), ("person", "42"), ("test-webhook", ""), ("person", SEVERAL))))
    who = [one, other, test, his, note]
    assert [joins(m, [mine]) for m in who] == [True] * 5, "what Yerk AI's own or the owner's turn left: as ever"
    for turn in ([theirs_], [mine, theirs_], [theirs_, mine]):
        assert [joins(m, turn) for m in who] == [True, False, False, False, True]
    assert [joins(m, [tests]) for m in who] == [False, False, True, False, True] and [joins(m, [holds]) for m in who] == [False] * 4 + [True]
    assert all(folds_into(his, turn) for turn in ([mine], [theirs_], [tests], [holds])), "the owner's own message goes in any turn"


def test_what_two_peoples_turns_left_never_goes_on_in_one_turn(theirs):
    """What Yerk AI's own turns left goes along with a person's, and that turn is the person's. Another person's and a test sender's stay in line for turns of
    their own: together, a need the test sender's work files would be the person's, to be built."""
    room_in(theirs)
    line = [go_on(f"0123456789a{k}", OWNER_AUDIENCE, role=role, by=by) for k, (role, by) in enumerate((
        ("", ""), ("person", "42"), ("test-webhook", ""), ("person", "43"), ("person", "42"), ("", "")))]
    for k, m in enumerate(line):
        theirs.ledger.inbound_add(m.id, ROOM, "go-on", HARNESS, 9, audience=OWNER_AUDIENCE)
        theirs.ledger.db.execute("UPDATE inbound SET received = ? WHERE message_id = ?", (1000.0 + k, m.id))
    took = lambda q, m: [line.index(x) for x in theirs.workers.together(ROOM, q, m)]  # noqa: E731
    assert took(line, line[0]) == took(line, line[1]) == [0, 1, 4, 5]
    assert took(line, line[2]) == [0, 2, 5] and took(line, line[3]) == [0, 3, 5]
    assert took(line[2:4], line[2]) == [2] and took([line[0], line[5]], line[0]) == [0, 5]


@pytest.mark.parametrize("late", [False, True])
def test_what_a_persons_turn_and_a_test_senders_left_goes_on_in_a_turn_each_and_each_says_which_turn_is_meant(theirs, monkeypatch, late):
    """Both wait in line at once. Each goes on with its own rights and no more, the newest first. By the time the person's does, the last long turn here is the
    test sender's: its message names the time the person's ended, so neither's work is taken for the other's. `late`: each line is answered after its turn, in
    a result of its own, which then is the one that left it. On a busy machine the stand-in's last step can end first without that, so no key is taken for granted."""
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", "")
    if late:
        monkeypatch.setenv("FAKE_CLAUDE_DEAF", "1")
        monkeypatch.delenv("FAKE_CLAUDE_TOOL_AT")
    seen, room, keys = roles(monkeypatch), room_in(theirs, first=0), []
    say(theirs, room, "1", "CONTEXT:540000 hello")
    wait_idle(room)
    for mid, sender, by in (("2", "person", "42"), ("3", "test-webhook", "77")):
        someone(theirs, room, mid, sender, job(110000, 3000, 3000), by=by)
        until(lambda: state(theirs, mid) == "answered")  # noqa: B023
        wait_idle(room)
        keys.append(next(m.id for m in theirs.workers.waiting[ROOM] if m.id not in keys))
        assert not late or keys[-1] != f"go-on-{of(theirs, mid)['turn_key']}"
    assert [(m.id, m.role, m.by) for m in theirs.workers.waiting[ROOM]] == [(keys[1], "test-webhook", ""), (keys[0], "person", "42")]
    pumping(theirs, lambda: rest(theirs) == ["answered"] * 2)
    wait_idle(room)
    assert [t[0] for t in turns(theirs)[-2:]] == [keys[1], keys[0]]
    ended = theirs.ledger.inbound_get(keys[0])["received"]
    assert [x for x in theirs.sent if x.startswith("[Yerk AI: this goes on")] == [words.go_on([0.0], False, True), words.go_on([ended], True, True)]
    assert f"The turn meant here is the one that ended at {words.clock(ended)}" in theirs.sent[-1]
    assert [(role, owners) for k, (first, role, owners) in enumerate(seen) if first == "go" and seen[k - 1] != seen[k]] == [
        ("test-webhook", False), ("person", False)]


def test_whose_turn_left_something_is_known_where_the_asking_line_was_answered_after_it(tmp_path):
    """The turn that left it then holds that line alone, which has no row (room.asks): it is read by the turn the line was written into, for the owner's too."""
    led = Ledger(tmp_path / "ledger.sqlite")
    for n, (mid, sender) in enumerate((("5", "owner"), ("6", "person"))):
        asked_, left, began = f"{n}a" * 6, f"{n}b" * 6, time.time()
        led.inbound_add(mid, ROOM, "console", sender, 5)
        for key, first in ((asked_, mid), (left, f"handover-{asked_},note-1")):
            led._insert("turns", {"room": ROOM, "turn_key": key, "inbound": first, "started": began, "outcome": "ok"})
        assert not led.owner_left(ROOM, "go-on", began, (sender,))             # asked and answered, and nothing left yet
        led.inbound_add(f"go-on-{left}", ROOM, "go-on", HARNESS, 5)
        assert led.owner_left(ROOM, "go-on", began, (sender,)) and not led.owner_left(ROOM, "go-on", began, ("test-webhook",))


def test_with_the_key_unset_what_a_turn_of_yerk_ais_own_leaves_is_theirs_once_a_persons_message_came_into_it(long, tmp_path, paced, monkeypatch):  # noqa: F811
    """`handover_at` alone. A turn of Yerk AI's own is asked as ever, by its own sizes and in its own words; a person's message that came into it made
    it theirs to each reader, so the line carries that and what goes on is theirs too, whatever the key says: the role is read, never the key."""
    monkeypatch.setenv("FAKE_CLAUDE_HANDS_OVER", BOTH)
    monkeypatch.setenv("FAKE_CLAUDE_GOES_ON", ON)
    seen, room = roles(monkeypatch), room_in(long, first=0, chan=(chan := Talk()))
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", job(100000, 60000, 3000))
    until(lambda: size_of(tmp_path, room) == 590000 and room.card.rows)
    assert room.handover_people is False and someone(long, room, "2", "person", "is EX-7 in it?", by="42") == "folded"
    paced()                                                       # its first step ends with their message taken in; the second starts at 650,000
    until(lambda: asked(room))
    assert (room.handed.text, room.handed.role) == (words.HAND_OVER, "person")
    paced(9)
    pumping(long, lambda: rest(long) == ["answered"])
    wait_idle(room)
    assert chan.replies[1].startswith("did 1 2, left 3: and also ") and chan.replies[2:] == ["did 3"]
    assert long.ledger.inbound_get(f"go-on-{of(long, 'note-1')['turn_key']}")["note"] == whose("person")
    assert {(role, owners) for first, role, owners in seen if first == "go"} == {("person", False)}


# the place line
def test_the_place_line_is_never_on_what_a_persons_turn_left(tmp_path):
    """A person's message has no place line (hooks.user_prompt_submit), a test sender's has. What their long turn left is Yerk AI's own message, which
    has one, so the hook's place is asked with the prompt: none where it goes on from a person's turn, alone or with what other turns left."""
    from test_location import LAST, TABLE, install
    y, now = Yerkd(install(tmp_path, TABLE), tmp_path / "state"), LAST + timedelta(minutes=7)  # noqa: F811
    room = y.add_room("example-room", Talk())
    mine, his, test = (go_on(f"0123456789a{k}", OWNER_AUDIENCE, role=r) for k, r in enumerate(("", "person", "test-webhook")))
    for m, text in ((mine, "what Yerk AI's own turn left"), (his, "what a person's turn left"), (test, "what a test sender's turn left")):
        m.text = text
        room.seen[text] = m
    assert (place := y.place_for("example-room", now)).startswith("[place] near home") and y.place_for("example-room", now, "a prompt of nobody's") == place
    assert [y.place_for("example-room", now, f"{m.text}\n") for m in (mine, his, test)] == [place, "", place]
    mine.along = (his,)
    assert y.place_for("example-room", now, mine.text) == "" and room.left_by(test.text) == "test-webhook" and room.left_by("not a prompt of its") == ""
    room.seen[ASKED] = Inbound("handover-0123456789ab", HARNESS, ASKED, role="person")       # the line that asked their turn to end, answered after it
    assert y.place_for("example-room", now, ASKED) == "" and room.left_by(ASKED) == "person"


# the setting
@pytest.mark.parametrize("sender, by", WHO)
def test_with_the_key_unset_a_long_turn_of_theirs_runs_on_whatever_the_owners_key_says(long, tmp_path, monkeypatch, sender, by):  # noqa: F811
    """The wall as it stood: `handover_at` and `handover_owner` on, and a person's turn crosses the level and the copy's band with no line written into it."""
    long.room_confs[ROOM]["handover_owner"] = True
    monkeypatch.setenv("FAKE_CLAUDE_HANDS_OVER", BOTH)
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", "")
    room = room_in(long, chan=(chan := Talk()))
    assert room.handover_people is False and "handover_people" not in long.room_confs[ROOM]
    say(long, room, "1", "CONTEXT:640000 hello")
    wait_idle(room)
    someone(long, room, "2", sender, job(60000, 60000, 60000, 60000), by=by)
    until(lambda: state(long, "2") == "answered")
    wait_idle(room)
    assert chan.replies[1:] == ["did 1 2 3 4"] and of(long, "2")["context"] == 880000 and of(long, "2")["note"] is None
    assert not [x for x in long.sent if x.startswith(BOTH)] and rest(long) == []


@pytest.mark.parametrize("budget, block, on", [(True, None, True), (True, False, False), (False, True, True), (False, "true", True), (False, "yes", False),
                                               (False, 1, False), (False, None, False)])
def test_the_key_is_read_where_the_level_is_and_does_nothing_without_it(y, budget, block, on):  # noqa: F811
    y.budgets["session"]["handover_people"] = budget
    if block is not None:
        y.room_confs[ROOM]["handover_people"] = block
    room = room_in(y, first=0)
    assert room.handover_people is on and room.handover_at == 0 and room.handover_owner is False
    say(y, room, "1", "CONTEXT:640000 hello")
    wait_idle(room)
    someone(y, room, "2", "person", job(120000, 60000), by="42")
    until(lambda: state(y, "2") == "answered")
    wait_idle(room)
    assert not [x for x in y.sent if x.startswith("[")] and of(y, "2")["note"] is None and rest(y) == []


def test_the_key_is_off_by_default_and_the_pages_name_it():
    assert load_toml(REPO / "budgets.toml")["session"]["handover_people"] is False
    assert f"- `handover_people`: {ROOM_WORDS['handover_people']}\n" in (REPO / "docs" / "settings.md").read_text()
    assert "- `handover_people = false`" in (REPO / "docs" / "budgets.md").read_text()
    guide = next(x for x in (REPO / "docs" / "GUIDE.md").read_text().splitlines() if x.startswith("- Two more keys, both off by default"))
    assert "`handover_people = true`" in guide and "is never asked, whoever's message joins it" not in guide


def test_their_line_names_nobody_and_parts_from_the_owners_in_that_alone():
    assert ASKED.startswith(BOTH) and ASKED.endswith(".]") and "which brought you the message this turn began with" in ASKED and "owner" not in ASKED
    assert ASKED.replace("the message", "the owner's message", 1) == words.HAND_OVER_OWNER
    assert words.GO_ON_THEIRS.endswith("]") and "not the owner's" in words.GO_ON_THEIRS and words.go_on([0.0], False) == words.GO_ON


def test_a_message_has_nobodys_role_unless_it_goes_on_from_theirs():
    assert Inbound("1", "person", "hello").role == "" and go_on("0123456789ab", OWNER_AUDIENCE).role == "" and PEOPLE == ("person", "test-webhook")
    assert turn_role([Inbound("1", "owner", "hello"), go_on("0123456789ab", OWNER_AUDIENCE, role="test-webhook")]) == "test-webhook"
