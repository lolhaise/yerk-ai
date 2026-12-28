"""Checks that a long turn the owner's own message began hands over too ([session] handover_owner), where a room's own long turns do already. Seen
live: in four days nine such turns began in one busy room; two of them, and one in another room, ended at 941,170, 945,999 and 938,997 of a window of
1,000,000, where the session was compacted with the room held, and Claude Code had compacted the first two inside the turn, four times in all: a message sent
in one of those minutes would have waited up to three. Now such a turn is asked once to finish its step and end with its reply; the rest goes on by
itself, as that of a turn of Yerk AI's own does. Each message of the owner's has a tenth of the window worked on before anything is asked, so a short ask is
never cut short, and nobody else's turn is asked. Played on the busy room of tests/test_long_turns.py, on those turns' real sizes; the texts
are made up."""
import asyncio
import logging

import pytest
from test_go_on_together import ON
from test_long_turns import (  # noqa: F401
    HANDS_OVER, ROOM, SMALL, Talk, compactions, cut, gate, held, lines, long, look, own, paced, pumping, rest, restarted, room_in, say, size_of, state, turns, until, wait_idle, written, y)

from yerk_ai import words
from yerk_ai.config import REPO, ROOM_WORDS, load_toml
from yerk_ai.ledger import COMPACTED_IN_TURN
from yerk_ai.room import Inbound, Room

LINE = 967000                    # Claude Code's own, 33,000 under the window
BOTH = "[From Yerk AI, "         # how each line that asks a turn to end opens: the stand-in ends its job at either
ASKED = getattr(words, "HAND_OVER_OWNER", "(no HAND_OVER_OWNER)")


@pytest.fixture
def his(long, monkeypatch):  # noqa: F811
    """The busy room with `handover_owner` on as well. Claude Code compacts inside a turn at its own line, as it did live."""
    long.room_confs[ROOM]["handover_owner"] = True
    monkeypatch.setenv("FAKE_CLAUDE_HANDS_OVER", BOTH)
    monkeypatch.setenv("FAKE_CLAUDE_GOES_ON", ON)                 # one such turn's, or several's
    monkeypatch.setenv("FAKE_CLAUDE_LINE", str(LINE))
    return long


def job(*steps):
    return f"STEPS:{','.join(map(str, steps))} TELL:0 the job"


def of(y, mid):  # noqa: F811
    """The row of the turn that message began."""
    return next(r for r in y.ledger.rows(50) if (r["inbound"] or "").split(",")[0] == mid)


def someone(y, room, mid, sender, text, **k):  # noqa: F811
    y.ledger.inbound_add(mid, ROOM, "console", sender, len(text))
    return room.submit(Inbound(mid, sender, text, **k))


def asked_at(n):
    return f"asked to hand over at {n} of 1000000 tokens"


# when
@pytest.mark.parametrize("starts, steps, at", [
    (671508, (50000, 49999, 1, 150000, 60000), 771508),           # Friday's: it passed Claude Code's line and ended at 941,170
    (798139, (60000, 8860, 1, 60000, 20000), 867000),             # Thursday's: it ended at 938,997
    (860000, (19999, 1, 5000), 880000),                           # nearer than a fiftieth to that: it has its fiftieth all the same
    (447478, (202521, 1, 5000), 650000),                          # a tenth past its start is under the level: at the level
], ids=["a tenth past where it starts", "in time for its end", "never before a fiftieth", "at the level"])
def test_a_long_turn_of_the_owners_is_asked_once_ends_with_its_reply_and_the_rest_goes_on_small(his, tmp_path, monkeypatch, caplog, starts, steps, at):
    """(b) and (c): asked at the first call that starts there and not at the one a token under it. The reply is out before the copy is made, the session
    is never compacted with the room held, nor by Claude Code inside the turn, and what is left is done on the small session."""
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", str(at))            # the step it is asked at runs until the line comes
    if starts >= 817000:                                          # in the copy's band already: none as the message before it ends
        his.budgets["session"]["precompact_within"] = 0
    room = room_in(his, chan=(chan := Talk()))
    say(his, room, "1", f"CONTEXT:{starts} hello")
    wait_idle(room)
    n = next(i for i in range(1, len(steps) + 1) if starts + sum(steps[:i]) == at)
    with caplog.at_level(logging.INFO):
        say(his, room, "2", job(*steps))
        until(lambda: state(his, "2") == "answered")
        wait_idle(room)
        assert chan.replies[1:] == [f"did {' '.join(str(i) for i in range(1, n + 1))}, left {' '.join(str(i) for i in range(n + 1, len(steps) + 1))}"]
        pumping(his, lambda: rest(his) == ["answered"])
        wait_idle(room)
    row = of(his, "2")
    assert (row["inbound"], row["note"], row["context"]) == (f"2,handover-{row['turn_key']}", asked_at(at), at) and at < 917000
    assert [m for x in his.sent if (m := x.split("\n\n")[-1]).startswith("[")] == [ASKED, words.GO_ON], "its own line, once, and what goes on"
    assert chan.replies[2:] == [f"did {' '.join(str(i) for i in range(n + 1, len(steps) + 1))}"] and room.context == SMALL + sum(steps[n:])
    assert compactions(tmp_path) == 1 and not held(caplog) and not [r for r in his.ledger.rows(20) if COMPACTED_IN_TURN in str(r["note"])]
    assert any(words.HANDING_OVER in x for _, x in chan.cards)
    assert lines(caplog, f"room {ROOM}: a turn the owner's message began started a call at {at} of its 1000000 tokens, asked to end after this step")


@pytest.mark.parametrize("window, within, since, at", [
    (1000000, 0.05, 400000, 650000), (1000000, 0.05, 550000, 650000), (1000000, 0.05, 550001, 650001), (1000000, 0.05, 767000, 867000),
    (1000000, 0.05, 847000, 867000), (1000000, 0.05, 847001, 867001), (1000000, 0, 850000, 917000), (250000, 0.05, 100000, 162500),
    (250000, 0.05, 150000, 175000), (250000, 0.05, 180000, 192000), (250000, 0.05, 190000, 195000)])
def test_the_size_it_is_asked_at_by_where_the_last_message_of_theirs_came(his, window, within, since, at):
    """The level; a tenth of the window past that message; a twentieth short of where a turn's end compacts with the room held (917,000 of
    1,000,000; with that rule off, Claude Code's own line); never under a fiftieth past the message."""
    his.room_confs[ROOM].update(compact_window=window, idle_compact_within=within)
    room = room_in(his)
    room.context = since
    room._whose([Inbound("1", "owner", "hello")])
    assert room.theirs and round(room._asked_at(), 6) == at


def test_a_message_of_theirs_that_comes_into_their_own_turn_has_its_tenth_too(his, tmp_path, paced, caplog):  # noqa: F811
    """(d) The turn began at 490,000, so it would be asked at 650,000. The message taken in at 640,000 moves that to 740,000, and both are
    answered in the reply the turn ends with."""
    room = room_in(his, chan=(chan := Talk()))
    say(his, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    say(his, room, "2", job(150000, 50000, 49999, 1, 3000))
    until(lambda: size_of(tmp_path, room) == 640000 and room.card.rows)
    assert say(his, room, "3", "is EX-7 in it?") == "folded"
    paced(3)
    until(lambda: room.handed)
    assert room.since == 640000
    paced()
    until(lambda: state(his, "2") == state(his, "3") == "answered")
    wait_idle(room)
    assert of(his, "2")["note"] == asked_at(740000) and chan.replies[1].startswith("did 1 2 3 4, left 5: and also ") and "is EX-7 in it?" in chan.replies[1]
    assert his.sent.count(ASKED) == 1 and rest(his) == ["received"]


def test_a_message_of_theirs_that_waits_to_be_taken_in_is_never_met_by_the_line(his, paced, monkeypatch):  # noqa: F811
    """It came as the call that would be asked had started and its tool step had not: the line would tell the room to end with that message just come."""
    calls, real = [], Room._on_event
    monkeypatch.setattr(Room, "_on_event", lambda self, turn, ev: (real(self, turn, ev), calls.append(turn.reached))[0])
    room = room_in(his)
    say(his, room, "1", "CONTEXT:500000 hello")
    wait_idle(room)
    say(his, room, "2", "GROW:640000,655000")
    paced()
    until(lambda: calls[-1] == 655000)
    assert say(his, room, "3", "is EX-7 in it?") == "folded"
    paced()
    until(lambda: state(his, "3") == "answered")
    wait_idle(room)
    assert not [x for x in his.sent if x.startswith(BOTH)] and rest(his) == []


def test_a_short_ask_of_theirs_past_the_level_is_never_cut_short(his, monkeypatch):
    """(f) Three small steps from 700,000. A turn of Yerk AI's own that starts past the level has its tenth as before."""
    monkeypatch.delenv("FAKE_CLAUDE_TOOL_AT")
    room = room_in(his, chan=(chan := Talk()))
    say(his, room, "1", "CONTEXT:700000 hello")
    wait_idle(room)
    say(his, room, "2", job(10000, 10000, 10000))
    until(lambda: state(his, "2") == "answered")
    wait_idle(room)
    assert chan.replies[1:] == ["did 1 2 3"] and room.context == 730000 and of(his, "2")["note"] is None
    assert not [x for x in his.sent if x.startswith(BOTH)] and rest(his) == []


@pytest.mark.parametrize("how, at", [({"cut_turn": "0123456789ab"}, 790000), ({"attempts": 1}, 800000)], ids=["a planned stop cut it", "a crash did"])
def test_a_turn_of_theirs_taken_up_after_a_restart_has_its_tenth_from_where_it_starts_again(his, monkeypatch, how, at):
    """A turn of Yerk AI's own is asked at its first step there. A crash leaves no size of the turn it cut, so that one counts from its first call's."""
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", str(at))
    room = room_in(his, chan=(chan := Talk()))
    say(his, room, "1", "CONTEXT:690000 hello")
    wait_idle(room)
    room.context = 400000 if "attempts" in how else room.context
    his.ledger.inbound_add("2", ROOM, "console", "owner", 9)
    his.ledger.inbound_set("2", state="running", **how)
    room.submit(Inbound("2", "owner", job(10000, 80000, at - 780000, 5000), attempt=how.get("attempts", 0)))
    until(lambda: state(his, "2") == "answered")
    wait_idle(room)
    assert of(his, "2")["note"] == asked_at(at) and chan.replies[1:] == ["did 1 2 3, left 4"]


def test_after_claude_code_compacts_inside_their_turn_the_level_counts_again(his):
    """It began at 600,000, so it would be asked at 700,000; one step takes it past Claude Code's own line, ahead of any asking. The session is
    small then, and the turn is asked at the level."""
    room = room_in(his, chan=(chan := Talk()))
    say(his, room, "1", "CONTEXT:600000 hello")
    wait_idle(room)
    say(his, room, "2", job(49999, 330000, 649999 - SMALL - 330000, 1, 5000))
    until(lambda: state(his, "2") == "answered")
    wait_idle(room)
    assert of(his, "2")["note"] == f"{COMPACTED_IN_TURN}; {asked_at(650000)}" and chan.replies[1:] == ["did 1 2 3 4, left 5"]


# whose
@pytest.mark.parametrize("sender, by", [("person", "42"), ("test-webhook", "77")])
def test_a_turn_somebody_else_began_is_never_asked_whoever_folds_in(his, tmp_path, paced, sender, by):  # noqa: F811
    """(e) What goes on with a turn is Yerk AI's own, which may do more than theirs may; the owner's message in it makes it no turn of the owner's."""
    room = room_in(his, chan=(chan := Talk()))
    say(his, room, "1", "CONTEXT:640000 hello")
    wait_idle(room)
    someone(his, room, "2", sender, job(60000, 60000, 60000, 60000), by=by)
    until(lambda: size_of(tmp_path, room) == 700000 and room.card.rows)
    assert say(his, room, "3", "and EX-8?") == "folded"
    paced(9)
    until(lambda: state(his, "2") == state(his, "3") == "answered")
    wait_idle(room)
    assert room.context == 880000 and chan.replies[1].startswith("did 1 2 3 4: and also ") and of(his, "2")["note"] is None
    assert not [x for x in his.sent if x.startswith(BOTH)] and rest(his) == []


def test_a_message_of_theirs_that_came_too_late_for_a_turn_is_asked_as_the_turn_it_becomes(his, monkeypatch):
    """Claude Code goes on to it by itself, in the same process: it counts from the size it begins at, and a person's that comes so is not asked."""
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", "690000")
    came = {}

    class Late(Talk):
        def progress(self, room, text):
            super().progress(room, text)
            for first, mid, sender in (("note-1", "2", "owner"), ("note-2", "3", "person")):
                if "did 1" in text and came.get("on") == first and mid not in came:       # the turn's answer streams: too late to join it
                    came[mid] = someone(his, his.rooms[ROOM], mid, sender, job(60000, 40000, 5000))
    room = room_in(his, first=0, chan=(chan := Late()))
    say(his, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    came["on"] = "note-1"
    own(his, "note-1", "STEPS:100000 TELL:0 the job")
    until(lambda: (his.ledger.inbound_get("2") or {}).get("state") == "answered")
    wait_idle(room)
    assert came["2"] == "folded" and of(his, "2")["note"] == asked_at(690000) and chan.replies[1:] == ["did 1", "did 1 2, left 3"]
    his.workers.stop_rest(ROOM)
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", "")
    room.reap_idle(force=True)                                    # the next process waits for no line
    room.context, came["on"] = 690000, "note-2"
    own(his, "note-2", "STEPS:10 TELL:0 the job")
    until(lambda: (his.ledger.inbound_get("3") or {}).get("state") == "answered")
    wait_idle(room)
    assert came["3"] == "folded" and of(his, "3")["note"] is None and chan.replies[-1] == "did 1 2 3"


def test_a_turn_of_yerks_own_with_a_message_of_theirs_in_it_is_asked_as_before_in_its_own_words(his, tmp_path, paced):  # noqa: F811
    room = room_in(his, chan=Talk())
    say(his, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(his, "note-1", job(155000, 5000, 3000))
    until(lambda: size_of(tmp_path, room) == 645000 and room.card.rows)
    assert say(his, room, "2", "is EX-7 in it?") == "folded"
    paced()
    until(lambda: room.handed)
    paced(9)
    until(lambda: state(his, "2") == "answered")
    wait_idle(room)
    assert of(his, "note-1")["note"] == asked_at(650000) and [x for x in his.sent if x.startswith(BOTH)] == [words.HAND_OVER]


# what follows
def test_a_message_of_theirs_while_the_copy_after_it_compacts_runs_at_once_and_the_rest_after_it(his, tmp_path, monkeypatch, gate, caplog):  # noqa: F811
    """(g)"""
    room = room_in(his, chan=(chan := Talk()))
    say(his, room, "1", "CONTEXT:540000 hello")
    wait_idle(room)
    live = room.rp.session_id
    with caplog.at_level(logging.INFO):
        say(his, room, "2", job(110000, 3000, 4000))
        until(lambda: state(his, "2") == "answered")
        wait_idle(room)
        pumping(his, lambda: room.fork is not None)
        assert not room.busy and rest(his) == ["received"]
        assert say(his, room, "3", "TELL:900 and this?") == "started"
        until(lambda: state(his, "3") == "answered")
        wait_idle(room)
        look(his)
        assert room.rp.session_id == live and room.fork is not None and not room.busy and rest(his) == ["received"]
        gate.set()
        pumping(his, lambda: rest(his) == ["answered"])
        wait_idle(room)
    assert chan.replies[1:] == ["did 1, left 2 3", "did", "did 2 3"] and room.context == SMALL + 7000
    assert compactions(tmp_path) == 1 and not held(caplog) and his.sent.count(ASKED) == 1


def test_a_stop_after_the_line_ends_their_turn_and_nothing_goes_on(his, paced):  # noqa: F811
    """(h)"""
    room = room_in(his)
    say(his, room, "1", "CONTEXT:540000 hello")
    wait_idle(room)
    say(his, room, "2", job(110000, 3000))
    until(lambda: room.handed)
    assert room.handed.text == ASKED
    assert asyncio.run(his.room_stop(ROOM)) == {"ok": True, "line": words.STOP_DONE}
    wait_idle(room)
    look(his)
    assert state(his, "2") == "stopped" and rest(his) == [] and not his.workers.waiting.get(ROOM) and not room.queue and not room.busy
    assert of(his, "2")["note"].startswith(asked_at(650000))


def test_the_reply_to_what_their_turn_left_is_never_cut_short_after_a_restart_either(his, tmp_path, gate):  # noqa: F811
    """What goes on with a turn of theirs has no limit on its reply, as their own turn has none. The row says so, for the next yerkd."""
    room = room_in(his)
    say(his, room, "1", "CONTEXT:540000 hello")
    wait_idle(room)
    say(his, room, "2", job(110000, 3000))
    pumping(his, lambda: rest(his) == ["received"] and room.fork is not None)
    wait_idle(room)
    assert [m.cap for m in his.workers.waiting[ROOM]] == [0]
    room.shutdown()
    gate.set()
    again, room = restarted(his, tmp_path)
    room.idle_reason = lambda *a, **k: "a turn runs"              # the line alone is looked at
    asyncio.run(again.workers.reattach())
    assert [(m.cap, m.late) for m in again.workers.waiting[ROOM]] == [(0, False)] and again.workers.conf.relay_reply == 1500


# the setting
def test_with_the_setting_unset_a_long_turn_of_theirs_runs_on_and_nothing_is_written_into_it(long, monkeypatch, caplog):  # noqa: F811
    """(i) The other two settings on, this one at its default: the lines to Claude Code and to the log are main's. Green before this change too."""
    monkeypatch.delenv("FAKE_CLAUDE_TOOL_AT")
    room = room_in(long, chan=(chan := Talk()))
    assert "handover_owner" not in long.room_confs[ROOM] and not long.budgets["session"].get("handover_owner")
    with caplog.at_level(logging.INFO):
        say(long, room, "1", "CONTEXT:640000 hello")
        wait_idle(room)
        say(long, room, "2", job(60000, 60000, 60000, 60000))
        until(lambda: state(long, "2") == "answered")
        wait_idle(room)
        until(lambda: room.fork is None and compactions_of(caplog))
    assert long.sent[:2] == ["CONTEXT:640000 hello", job(60000, 60000, 60000, 60000)] and long.sent[2].startswith("/compact ") and len(long.sent) == 3
    assert chan.replies[1:] == ["did 1 2 3 4"] and rest(long) == [] and [r["note"] for r in long.ledger.rows(9) if r["inbound"]] == [None, None]
    said = [r.getMessage() for r in caplog.records if r.name in ("yerk.room", "yerk.workers")]
    assert said[0] == f"room {ROOM}: a turn ended at 880000 of its 1000000 tokens, 87000 under Claude Code's line, compacting a copy" and len(said) == 2


def compactions_of(caplog):
    return lines(caplog, f"room {ROOM}: compacted on a copy in ")


@pytest.mark.parametrize("budget, block, on", [(True, None, True), (True, False, False), (False, True, True), (False, "true", True), (False, "yes", False),
                                               (False, 1, False), (False, None, False)])
def test_the_setting_is_read_where_the_level_is_and_does_nothing_without_it(y, monkeypatch, caplog, budget, block, on):  # noqa: F811
    y.budgets["session"]["handover_owner"] = budget
    if block is not None:
        y.room_confs[ROOM]["handover_owner"] = block
    room = room_in(y, first=0)
    assert room.handover_owner is on and room.handover_at == 0
    say(y, room, "1", "CONTEXT:640000 hello")
    wait_idle(room)
    say(y, room, "2", job(120000, 60000))
    until(lambda: state(y, "2") == "answered")
    wait_idle(room)
    assert not [x for x in y.sent if x.startswith("[")] and of(y, "2")["note"] is None and rest(y) == []


def test_the_setting_is_off_by_default_and_the_pages_name_it():
    assert load_toml(REPO / "budgets.toml")["session"]["handover_owner"] is False
    assert f"- `handover_owner`: {ROOM_WORDS['handover_owner']}\n" in (REPO / "docs" / "settings.md").read_text()
    assert "- `handover_owner = false`" in (REPO / "docs" / "budgets.md").read_text()
    guide = next(x for x in (REPO / "docs" / "GUIDE.md").read_text().splitlines() if x.startswith("- Two more keys, both off by default"))
    assert "`handover_owner`" in guide and "Both are about Yerk AI's own turns alone" not in guide


def test_their_line_says_who_it_is_from_and_never_that_it_is_the_owner():
    assert ASKED.startswith(BOTH) and ASKED.endswith(".]") and "the owner's message this turn began with" in ASKED
    assert "as the message this turn began with was" in words.HAND_OVER and "as the message this turn began with was" not in ASKED
