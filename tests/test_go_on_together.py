"""Checks that what a room's long turns left goes on in one turn. A long turn of Yerk AI's own is asked to end and what it left goes on as a
turn of its own; what that one leaves goes behind the line. In a room whose work has no end each round left one more there, and once the
reminders came first and were heard together, twelve came up one after the other, each a long turn that left another: the next reminder
had eight hours to wait. Now the room's line goes on with all of them at once, one message that says how many turns were asked to end and
when each did, each with its own row and its own end; so a reminder waits for two long turns at most, and one is left in line at most.
Played on the busy room of tests/test_long_turns.py, its every step long: a stand-in Claude Code asked to end at each. Rooms and texts are
made up."""
import asyncio
import json
import logging
import time
from datetime import datetime
from types import SimpleNamespace

import pytest
from test_line_together import working
from test_long_turns import HANDS_OVER, ROOM, Talk, cut, long, look, own, paced, rest, restarted, room_in, say, state, turns, until, wait_idle, y  # noqa: F401
from test_restart_at_once import crash, cut_line, part_sent
from test_restart_leftovers import cut_said

from yerk_ai import words
from yerk_ai.config import OWNER_AUDIENCE
from yerk_ai.engine import RoomProcess
from yerk_ai.room import Inbound, OtherAudience

ON = "[Yerk AI: this goes on from "                      # how it opens, whether one turn's or several's
STEP = 100000                                            # each step of a job grows the session by what a turn is asked to end at
JOB = f"STEPS:{','.join([str(STEP)] * 9)} TELL:0"        # a job with no end in sight: a turn does one step of it and is asked to end
DAY = 86400
ONE = ("[Yerk AI: this goes on from your last long turn here, which was asked to end before its work was done. Go on with what your reply there "
       "says is left, from the first step that is not done, and do no finished step again. If someone here has said since that the work "
       "changed or should stop, that comes first. When nothing is left, answer with exactly NO_REPLY.]")


def clock(at):
    """A time as it is said: with its weekday where it was not today."""
    t = datetime.fromtimestamp(at)
    return t.strftime("%H:%M" if t.date() == datetime.now().date() else "%a %H:%M")


def alone(at):
    """What one turn that had itself gone on left, whole, as it is told alone."""
    return f"{ONE[:-1]} The turn meant here is the one that ended at {clock(at)}: others that were waiting ran since.]"


def several(ends):
    """What the turns that ended at `ends`, the oldest first, left, whole, as it is told in one message."""
    *first, last = [clock(at) for at in ends[-6:][::-1]]
    more = f", and {len(ends) - 6} before them since {clock(ends[0])}" if len(ends) > 6 else ""
    return (f"[Yerk AI: this goes on from {len(ends)} long turns here, each asked to end before its work was done. They ended at "
            f"{', '.join(first)} and {last}{more}. Go on with what your replies there say is left and no later turn has done, the newest first, "
            "since a later reply can already carry what an earlier one left, and do no finished step again. If someone here has said since that "
            "the work changed or should stop, that comes first. When nothing is left, answer with exactly NO_REPLY.]")


@pytest.fixture
def busy(long, monkeypatch):  # noqa: F811
    """The room with no copy between its turns: each starts past the size it is asked to end at and does one more step first."""
    long.room_confs[ROOM]["handover_at"], long.budgets["session"]["precompact_within"] = STEP / 1000000, 0
    monkeypatch.setenv("FAKE_CLAUDE_GOES_ON", ON)
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", str(STEP))
    return long


def opened(y, chan=None):  # noqa: F811
    return room_in(y, first=0, chan=chan)


def left(y, *ends, made=OWNER_AUDIENCE, late=True):  # noqa: F811
    """What the turns that ended at `ends` left, its rows as those turns wrote them (`late`: each had itself gone on), put in line as a start
    of yerkd does. The room is at work, or they start."""
    mids = [f"go-on-{int(at):012x}" for at in ends]
    for mid, at in zip(mids, ends):
        assert y.ledger.inbound_add(mid, ROOM, "go-on", "yerk", 9, audience=made)
        y.ledger.inbound_set(mid, received=at, **({"note": "left by a turn that itself went on"} if late else {}))
    asyncio.run(y.workers.go_on_left(late=False))
    asyncio.run(y.workers.go_on_left())
    return mids


def since(n, first=DAY):
    """When `n` turns ended, half an hour apart, the oldest `first` seconds ago."""
    return [time.time() - first + 1800 * i for i in range(n)]


def heard(y):  # noqa: F811
    """The messages of each turn that ended well, in order, without the line that asked it to end."""
    return [[m for m in t[0].split(",") if not m.startswith("handover-")] for t in turns(y, "ok")]


def over(room, go):
    """The running turn, asked to end at the step it is on, ends."""
    until(lambda: room.handed)
    go()
    wait_idle(room)


# the line
def test_twelve_that_wait_go_on_in_one_turn_and_a_reminder_that_came_after_them_is_the_next(busy, caplog):
    room = opened(busy, chan=(chan := Talk()))
    ends = since(12)
    caplog.set_level(logging.INFO, logger="yerk.workers")
    with working(busy):
        mids = left(busy, *ends)
        own(busy, "note-1", "TELL:10 water the garden", due=time.time())
    wait_idle(room)
    assert busy.sent == [several(ends)] and heard(busy) == [mids]
    look(busy)
    wait_idle(room)
    assert heard(busy) == [mids, ["note-1"]] and busy.sent[1:] == ["TELL:10 water the garden"]
    assert [m for m in caplog.messages if m.startswith("harness turn")] == [f"harness turn {','.join(mids)} asked in {ROOM}", f"harness turn note-1 asked in {ROOM}"]
    assert {state(busy, m) for m in mids} == {"answered"} and chan.quiet == [None], "nothing was left, so nothing is said, once"


@pytest.mark.parametrize("comes, longest", [("the reminder before it", 2), ("what goes on from that", 1)])
def test_in_three_rounds_of_long_turns_each_reminder_waits_for_two_of_them_at_most_and_one_go_on_is_left_in_line(busy, paced, comes, longest):  # noqa: F811
    """A room whose every turn is asked to end, twelve left there from the day before. The next reminder comes as the turn named runs: as early
    as it can in a round, or in its middle. It waits for the rest of that turn and for what goes on from it, never for more, every round."""
    room, waited, in_line = opened(busy), [], []
    with working(busy):
        left(busy, *since(12))
        own(busy, "note-0", JOB, due=1.0, attempt=1)     # a reminder's turn runs first: one a restart cut
    for n in (1, 2, 3):
        until(lambda: room.handed and busy.workers.asked[ROOM] == f"note-{n - 1}")
        if comes != "the reminder before it":
            over(room, paced)
            look(busy, 1)
            until(lambda: room.handed)
        own(busy, mid := f"note-{n}", JOB, due=time.time())
        before = len(turns(busy, "ok"))
        while busy.workers.asked.get(ROOM) != mid:
            until(lambda: room.handed or not room.busy)
            paced(bool(room.handed))
            wait_idle(room)
            look(busy, 1)
        waited.append(len(turns(busy, "ok")) - before)
        in_line.append(sum(m.late for m in busy.workers.waiting[ROOM]))
    assert (waited, in_line) == ([longest] * 3, [1] * 3)
    over(room, paced)
    assert all("handover-" in t[0] for t in turns(busy, "ok")) and len(turns(busy, "ok")) == 7, "each of them was long"
    assert [m.late for m in busy.workers.waiting[ROOM]] == [False, True], "what the last reminder's turn left just now, and the one"


def test_what_goes_on_at_once_takes_with_it_what_waits_behind_the_line_oldest_first(busy, paced):  # noqa: F811
    """The turn that ends just now is a reminder's: what it left goes on at once, ahead of the line, and what earlier ones left goes with it."""
    room = opened(busy, chan=(chan := Talk()))
    with working(busy):
        own(busy, "note-0", JOB, due=1.0)
    until(lambda: room.handed)
    mids = left(busy, *(ends := since(2)))
    own(busy, "note-1", "TELL:10 water the garden", due=time.time())
    over(room, paced)
    [now] = [m.id for m in busy.workers.waiting[ROOM] if m.id not in (*mids, "note-1")]
    look(busy, 1)
    over(room, paced)
    assert heard(busy) == [["note-0"], [*mids, now]] and busy.sent[-2:] == [several([*ends, busy.ledger.inbound_get(now)["received"]]), words.HAND_OVER]
    assert chan.replies == ["did 1, left 2 3 4 5 6 7 8 9", "did 2, left 3 4 5 6 7 8 9"]
    [behind] = [m for m in busy.workers.waiting[ROOM] if m.id.startswith("go-on-")]
    assert behind.late and busy.ledger.inbound_get(behind.id)["note"] == "left by a turn that itself went on"
    look(busy, 1)
    wait_idle(room)
    assert heard(busy)[-1] == ["note-1"]


def test_one_alone_reads_as_it_did_and_a_turn_that_did_not_end_today_has_its_weekday(busy):
    """Whole, each: one behind the line from just now, one from yesterday, and one that goes on at once, which names no time."""
    room, now = opened(busy), time.time()
    for at, late, said in ((now, True, f"{ONE[:-1]} The turn meant here is the one that ended at {datetime.fromtimestamp(now):%H:%M}: others that "
                            "were waiting ran since.]"),
                           (now - DAY, True, alone(now - DAY)), (now - DAY - 60, False, ONE)):
        with working(busy):
            [mid] = left(busy, at, late=late)
        wait_idle(room)
        assert busy.sent[-1] == said and heard(busy)[-1] == [mid] and state(busy, mid) == "answered"
    assert f"ended at {datetime.fromtimestamp(now - DAY):%a %H:%M}: others" in busy.sent[1]


@pytest.mark.parametrize("n", [2, 6, 7, 8])
def test_six_ends_are_named_at_most_the_newest_first_and_the_rest_by_how_many_and_since_when(busy, n):
    """Eight long turns, the first three days ago: the message whole, at its edges and one past each."""
    room, ends = opened(busy), [time.time() - DAY * 3 + 30000 * i for i in range(n)]
    with working(busy):
        mids = left(busy, *ends)
    wait_idle(room)
    assert busy.sent == [several(ends)] and heard(busy) == [mids]
    assert busy.sent[0].count(":") - 1 == min(n, 6) + (n > 6) and ("before them since" in busy.sent[0]) == (n > 6)


@pytest.mark.parametrize("first", [True, False])
def test_one_made_for_others_than_the_room_answers_now_is_a_turn_of_its_own_and_gets_its_one_line(busy, first):
    room, ends = opened(busy), since(4)
    with working(busy):
        theirs = left(busy, ends[0 if first else 1], made="0123456789abcdef")
        ours = left(busy, *(ends[1:] if first else [ends[0], *ends[2:]]))
        if first:                                        # in line as they came
            busy.workers.waiting[ROOM].sort(key=lambda m: busy.ledger.inbound_get(m.id)["received"])
    for _ in range(4):
        wait_idle(room)
        look(busy, 1)
    said = [several(ends[1:] if first else [ends[0], *ends[2:]]), words.GO_ON_HELD]
    assert heard(busy) == ([theirs, ours] if first else [ours, theirs])
    assert [x.split("\n\n")[-1] for x in busy.sent] == (said[::-1] if first else said)


def test_who_the_room_answers_changes_as_their_turn_starts_and_each_is_its_own_one_line_there(busy, monkeypatch):
    """Joined for the owner, then written into a session made for others: nothing of the work, and none waited for that was never written."""
    room, start = opened(busy), RoomProcess.start

    def changed(self, *a, **k):
        busy.room_confs[ROOM].update(privacy="family", people=[31])
        return start(self, *a, **k)
    monkeypatch.setattr(RoomProcess, "start", changed)
    with working(busy):
        mids = left(busy, *since(3))
    until(lambda: {state(busy, m) for m in mids} == {"answered"} and not room.busy)
    assert [x.split("\n\n")[-1] for x in busy.sent] == [words.GO_ON_HELD] * 3 and not any(ON in x for x in busy.sent)
    assert not room.pending and not room.inflight and busy.workers.asked == {}


def test_a_workers_report_between_two_keeps_its_own_turn_and_its_place(busy):
    """One that keeps its own turn, as a job's result does. It came after the first of them and before the second, and a reminder after all three: the two, then
    it, then the reminder. A report goes along with the first of these: tests/test_reports_ride.py."""
    room, ends = opened(busy), since(3)
    with working(busy):
        one, two = left(busy, ends[0], ends[2])
        own(busy, "relay-aaaa01", "TELL:20 a report")
        busy.ledger.inbound_set("relay-aaaa01", received=ends[1])
        own(busy, "note-1", "TELL:10 water the garden", due=time.time())
        busy.workers.waiting[ROOM][1:3] = busy.workers.waiting[ROOM][2:0:-1]
        assert [m.id for m in busy.workers.waiting[ROOM]] == [one, "relay-aaaa01", two, "note-1"]
    for _ in range(3):
        wait_idle(room)
        look(busy, 1)
    wait_idle(room)
    assert heard(busy) == [[one, two], ["relay-aaaa01"], ["note-1"]]


# how that one turn ends
@pytest.mark.parametrize("how", ["answered", "nothing left", "failed", "stopped"])
def test_each_of_them_ends_as_it_would_have_alone_once(busy, paced, monkeypatch, how):  # noqa: F811
    """The reply is each one's reply, a failure and /stop each one's end, and what its asker gave to be called is called once with it. The turn
    that answers was asked to end, so it leaves one more; the others leave none."""
    room, ended = opened(busy, chan=(chan := Talk())), []
    if how != "nothing left":                            # the session has a job whose first step was done in a turn before
        own(busy, "note-0", JOB)
        over(room, paced)
        busy.workers.stop_rest(ROOM)
    if how == "failed":
        real = RoomProcess.read_turn

        def read_turn(self, *a, **k):
            t = real(self, *a, **k)
            t.outcome, t.failure = "error", None
            return t
        monkeypatch.setattr(RoomProcess, "read_turn", read_turn)
    with working(busy):
        mids = left(busy, *since(3))
        for m in busy.workers.waiting[ROOM]:
            m.then = lambda state, ids, chars, mid=m.id: ended.append((mid, state, ids, ROOM in busy.workers.asked))
    if how == "stopped":
        until(lambda: room.handed)
        assert asyncio.run(busy.room_stop(ROOM)) == {"ok": True, "line": words.STOP_DONE}
        wait_idle(room)
    elif how != "nothing left":
        over(room, paced)
    wait_idle(room)
    ids = {"answered": ["m2"], "nothing left": []}.get(how, ["n1"])
    rows = [busy.ledger.inbound_get(m) for m in mids]
    assert ended == [(m, "answered" if how in ("answered", "nothing left") else "failed", ids, True) for m in mids] and ROOM not in busy.workers.asked
    assert {(r["state"], r["reply_ids"], r["attempts"]) for r in rows} == {({"nothing left": "answered"}.get(how, how), ",".join(ids), 1)}
    assert [m.late for m in busy.workers.waiting.get(ROOM) or []] == [True] * (how == "answered") and not room.pending and not room.inflight
    assert (chan.quiet == [None]) == (how == "nothing left") and [x for x in busy.sent if x.startswith(ON)] == [several([r["received"] for r in rows])]


def test_a_message_somebody_sends_into_their_turn_is_answered_in_it_and_the_turn_ends_as_any(busy, paced):  # noqa: F811
    """Their one line, Yerk AI's that asks it to end and the message: three lines, three read back, and the turn is over with none waited for."""
    room = opened(busy, chan=(chan := Talk()))
    own(busy, "note-0", JOB)
    over(room, paced)
    busy.workers.stop_rest(ROOM)
    with working(busy):
        mids = left(busy, *since(3))
    until(lambda: room.handed)
    assert say(busy, room, "7", "and the gate?") == "folded"
    paced()
    until(lambda: state(busy, "7") == "answered")
    assert not room.pending and not room.busy
    assert set(heard(busy)[-1]) == {*mids, "7"} and {busy.ledger.inbound_get(m)["reply_ids"] for m in (*mids, "7")} == {"m2"}
    assert chan.replies[1].startswith("did 2, left 3 4 5 6 7 8 9: and also ") and [m.late for m in busy.workers.waiting[ROOM]] == [True]


def test_their_turn_run_again_is_the_same_one_message_and_no_empty_line_for_the_others(busy, monkeypatch):
    """An empty answer has the room ask its session once more, as an account that ran out has it go on with the next: each still ends once."""
    room, real, outcomes = opened(busy, chan=(chan := Talk())), RoomProcess.read_turn, []

    def read_turn(self, *a, **k):
        t = real(self, *a, **k)
        t.outcome = t.outcome if outcomes else "empty"
        outcomes.append(t.outcome)
        return t
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)
    with working(busy):
        mids = left(busy, *(ends := since(3)))
    wait_idle(room)
    assert outcomes == ["empty", "ok"] and busy.sent == [several(ends)] * 2 and heard(busy) == [mids]
    assert [(state(busy, m), busy.ledger.inbound_get(m)["attempts"]) for m in mids] == [("answered", 1)] * 3 and chan.quiet == [None]
    assert not room.pending and not room.inflight and ROOM not in busy.workers.asked


def test_who_the_room_answers_changes_as_their_reply_goes_out_and_each_is_its_own_one_line_there(busy, paced):  # noqa: F811
    """The reply was for the owner and is not posted: the three run again for who the room answers now, nothing of the work in it."""
    room = opened(busy, chan=(chan := Talk()))
    own(busy, "note-0", JOB)
    over(room, paced)
    busy.workers.stop_rest(ROOM)
    real, began = chan.reply, len(busy.sent)

    def reply(*a, **k):
        if not busy.room_confs[ROOM].get("people"):
            busy.room_confs[ROOM].update(privacy="family", people=[31])
            raise OtherAudience()
        return real(*a, **k)
    chan.reply = reply
    with working(busy):
        mids = left(busy, *(ends := since(3)))
    until(lambda: room.handed)
    paced()
    until(lambda: {state(busy, m) for m in mids} == {"answered"} and not room.busy)
    after = [x.split("\n\n")[-1] for x in busy.sent[began:]]
    assert after == [several(ends), words.HAND_OVER, *[words.GO_ON_HELD] * 3], "their one message first, then a line each"
    assert not room.pending and not room.inflight and busy.workers.asked == {} and set(rest(busy)) <= {"stopped", "answered", "abandoned"}


# a restart
@pytest.mark.parametrize("how", ["stop", "crash", "twice"])
def test_a_restart_before_their_reply_brings_them_back_as_one_turn_first_in_line_and_alone(busy, tmp_path, paced, how):  # noqa: F811
    """A planned stop: the same three, said again as they were, with the line on the cut reply once under them. A crash leaves no such line. One
    more is in line by then, no part of their turn, and it goes with what that leaves. Cut by a crash twice, they are not run a third time."""
    room = opened(busy)
    own(busy, "note-0", JOB)
    over(room, paced)
    busy.workers.stop_rest(ROOM)
    ends = since(3)
    with working(busy):
        mids = left(busy, *ends)
    until(lambda: room.handed)
    [other] = left(busy, time.time() - 60)
    busy.workers.waiting.clear()
    session = room.rp.session_id
    room.shutdown() if how == "stop" else crash(room)
    wait_idle(room)
    (tmp_path / "sizes" / f"{session}.left").write_text(json.dumps([[[i, STEP] for i in range(2, 10)], 0]))     # no step of theirs was done
    rows = [busy.ledger.inbound_get(m) for m in mids]
    assert [(r["state"], r["attempts"], bool(r["cut_turn"])) for r in rows] == [("running", *((0, True) if how == "stop" else (1, False)))] * 3
    if how == "twice":
        for m in mids:
            busy.ledger.inbound_set(m, attempts=2)
    again, room = restarted(busy, tmp_path, chan := Talk())
    began = len(again.sent)
    with working(again):                                 # somebody's message runs there as yerkd starts, so all of it is in line by then
        asyncio.run(again.workers.reattach())
        asyncio.run(again.workers.go_on_left())
    if how == "twice":
        assert [(state(again, m), again.ledger.inbound_get(m)["note"]) for m in mids] == [("abandoned", "redelivered once already")] * 3
        over(room, paced)
        assert heard(again)[-1] == [other]
        return
    until(lambda: room.handed)
    assert cut_said(again.sent[began]) == several(ends) + f"\n{cut_line()}" * (how == "stop")
    over(room, paced)
    assert heard(again)[-1] == mids and {state(again, m) for m in mids} == {"answered"} and len(chan.replies) == 1
    look(again, 1)
    over(room, paced)
    assert heard(again)[-1][0] == other and len(heard(again)[-1]) == 2 and not room.busy


def test_a_restart_after_their_reply_was_posted_runs_none_of_them_again(busy, tmp_path):
    """The reply was in the room and one of the three had its end on record as the daemon died."""
    room = opened(busy)
    with working(busy):
        mids = left(busy, *since(3))
    wait_idle(room)
    part_sent(busy.ledger, f"{room.turn_key}:0", "All of it is done.", kind="reply", inbound=",".join(mids))
    for m in mids[1:]:
        busy.ledger.inbound_set(m, state="running", reply_ids=None, answered=None)
    room.shutdown()
    again, room = restarted(busy, tmp_path)
    asyncio.run(again.workers.reattach())
    asyncio.run(again.workers.go_on_left())
    assert not room.busy and not again.workers.waiting.get(ROOM) and len(again.sent) == 1 and heard(again) == [mids]
    assert [(r["state"], r["reply_ids"]) for r in map(again.ledger.inbound_get, mids[1:])] == [("answered", "900")] * 2


def test_each_of_a_turn_that_is_starting_is_in_hand_and_is_not_put_in_line_again(busy):
    """A start looks for what waits behind the line while their turn starts its process: no row of theirs says yet that it runs."""
    room, taken = opened(busy), []
    room.submit = lambda msg: taken.append(msg.id)
    with working(busy):
        mids = left(busy, *since(3))
    asyncio.run(busy.workers.go_on_left())
    assert taken == mids[:1] and not busy.workers.waiting[ROOM] and busy.workers.asked[ROOM].split(",") == mids


# /stop, and what a copy of the session is told
def test_stop_ends_each_of_them_while_they_wait_and_while_their_turn_runs(busy, paced):  # noqa: F811
    room = opened(busy, chan=(chan := Talk()))
    own(busy, "note-0", JOB)
    over(room, paced)                                    # what it left waits too, the newest
    with working(busy):
        waits = [*left(busy, *since(3)), *[m.id for m in busy.workers.waiting[ROOM] if not m.late]]
        assert len(waits) == 4 and asyncio.run(busy.room_stop(ROOM)) == {"ok": True, "line": words.STOP_REST}
        assert [state(busy, m) for m in waits] == ["stopped"] * 4 and not busy.workers.waiting[ROOM]
    assert not room.busy
    with working(busy):
        runs = left(busy, *since(3, first=DAY + 60))
    until(lambda: room.handed)
    assert asyncio.run(busy.room_stop(ROOM)) == {"ok": True, "line": words.STOP_DONE}, "none of them waits any more"
    wait_idle(room)
    look(busy)
    assert [(state(busy, m), busy.ledger.inbound_get(m)["reply_ids"]) for m in runs] == [("stopped", "n1")] * 3
    assert not room.busy and not busy.workers.waiting[ROOM] and set(rest(busy)) == {"stopped"} and len(chan.replies) == 2


def test_a_copy_made_meanwhile_is_told_their_one_message_once_and_nothing_for_the_others(busy, paced):  # noqa: F811
    room = opened(busy, chan=(chan := Talk()))
    own(busy, "note-0", JOB)
    over(room, paced)
    busy.workers.stop_rest(ROOM)
    with working(busy):
        left(busy, *(ends := since(3)))
    until(lambda: room.handed)
    room.fork = room.rp                                  # a copy compacts as their turn ends
    paced()
    until(lambda: len(chan.replies) == 2 and not room.reading)
    room._said([Inbound("8", "owner", "")], "a picture of the gate", time.time())      # one somebody sent with no words is named as before
    told = [x.partition("] ")[2] for x in room._tail().splitlines() if x.startswith("[")]
    room.fork = None
    assert told == [f"yerk: {several(ends)}", f"yerk: {words.HAND_OVER}", "the room: did 2, left 3 4 5 6 7 8 9", "owner: ", "the room: a picture of the gate"]


# an end the ledger refuses
def test_a_turn_whose_end_the_ledger_refuses_to_write_leaves_the_line_going_and_the_log_says_so(busy, caplog):
    room, called = opened(busy), []

    def then(state, ids, chars):
        raise OSError(28, "No space left on device")
    with working(busy):
        busy.ledger.inbound_add("note-1", ROOM, "note", "yerk", 9)
        busy.workers.ask(ROOM, Inbound("note-1", "yerk", "TELL:10 water the garden", cap=1500, alone=True, then=then))
        own(busy, "relay-aaaa01", "TELL:20 a report")
        busy.workers.loop = SimpleNamespace(call_soon_threadsafe=lambda f, *a: called.append((f, *a)))      # yerkd's, which this thread has none of
    wait_idle(room)
    assert ROOM not in busy.workers.asked and called == [(busy.workers.pump, ROOM)], "the next is asked for at once"
    look(busy)
    wait_idle(room)
    assert heard(busy) == [["note-1"], ["relay-aaaa01"]]
    [said] = [r for r in caplog.records if r.message == f"room {ROOM}: the callback of note-1 failed"]
    assert said.levelname == "ERROR" and "No space left on device" in str(said.exc_info[1])
