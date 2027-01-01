"""Checks what keeps a busy room's session from being compacted with the room held once its single turns have grown long. A turn nobody
waits for (Yerk AI's own: a note, a watch's finding, a worker's report) starts only once a copy of a big session was compacted and
taken ([session] copy_first_at), so it runs on the small session; and a long one that reaches a set size is asked once to finish the
step it is on and end, the rest going on by itself as the room's next turn (handover_at). Seen live: four times in 28 hours one turn, or
ten small ones on end, took a session of 1,000,000 across the copy's whole band, and a message then waited up to 75 s behind the
compaction. The cases are played on their real sizes with a stand-in Claude Code that keeps each session's size (tests/fake_claude.py,
STEPS and TELL), so the same turn ends big or small by the session it ran on. Without the two settings the room is as it was."""
import asyncio
import inspect
import json
import logging
import re
import threading
import time

import pytest
from test_idle_compact import FAKE, ROOM, Cards, bound, compactions, say, until, wait_idle

from yerk_ai import words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import DeliveryFailed
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess
from yerk_ai.room import Inbound

SMALL = 131445                   # what a compaction leaves of that room's session (its rows: 129,548 to 139,938)
# the ten turns that had lined up behind the long one, by what each added to the session it ran on
TEN = {"watch-1": 3729, "watch-2": 3444, "watch-3": 4084, "relay-aaaa01": 6286, "relay-aaaa02": 6915, "relay-aaaa03": 5913,
       "relay-aaaa04": 6785, "watch-4": 13677, "relay-aaaa05": 6241, "relay-aaaa06": 6221}


class Talk(Cards):
    """Each reply, each card, and each quiet end (a final of exactly NO_REPLY) with the card it left, none for one that went."""
    def __init__(self):
        super().__init__()
        self.quiet = []

    def silent(self, room, inbound, card, key=None, how=""):
        self.quiet.append(card)
        return []


@pytest.fixture
def y(tmp_path, monkeypatch):
    """The example room with that busy room's numbers: a window of 1,000,000, so Claude Code's line is 967,000, the copy's band
    starts at 817,000 (0.15) and the held compaction's at 917,000. No minute's quiet after a person's message: that is the pump's
    own rule (tests/test_workers.py)."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    for name, at in (("RECORD", "argv.jsonl"), ("MARK", "mark"), ("SIZES", "sizes"), ("STDIN", "stdin.jsonl")):
        monkeypatch.setenv(f"FAKE_CLAUDE_{name}", str(tmp_path / at))
    monkeypatch.setenv("FAKE_CLAUDE_POST", str(SMALL))
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.budgets["session"]["precompact_within"] = 0.15
    d.room_confs[ROOM]["compact_window"] = 1000000
    d.first_pack = lambda room: ""
    d.workers.conf.idle_seconds = 0
    d.sent, real = [], RoomProcess.send                       # every line written to a Claude Code of the room's, in order

    def send(self, text):
        d.sent.append(text)
        return real(self, text)
    monkeypatch.setattr(RoomProcess, "send", send)
    return d


@pytest.fixture
def gate(monkeypatch):
    """The copy's /compact held until the test opens the gate (test_idle_compact's): a copy's two minutes, at the test's pace."""
    opened, real = threading.Event(), RoomProcess.read_turn

    def read_turn(self, *a, **k):
        t = real(self, *a, **k)
        if self.fork_of:
            opened.wait(20)
        return t
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)
    yield opened
    opened.set()


def room_in(y, first=0.5, chan=None):
    y.room_confs[ROOM]["copy_first_at"] = first
    return y.add_room(ROOM, chan if chan is not None else Talk())


def own(y, mid, text, **k):
    """A turn of Yerk AI's own, as jobs.tell and workers.relay ask one: its row, then the line of harness turns."""
    y.ledger.inbound_add(mid, ROOM, {"relay": "worker"}.get(kind := mid.partition("-")[0], kind), "yerk", len(text))
    y.workers.ask(ROOM, Inbound(mid, "yerk", text, cap=1500, alone=True, **k))


def cut(y, mid, **how):
    """The row a restart leaves of a turn it cut: a planned stop marks it and puts its attempts back, a crash leaves them (`attempts=1`)."""
    y.ledger.inbound_add(mid, ROOM, {"relay": "worker"}.get(kind := mid.partition("-")[0], kind), "yerk", 9)
    y.ledger.inbound_set(mid, state="running", **(how or {"cut_turn": "0123456789ab"}))


def look(y, n=3):
    """The pump's loop looks at the room `n` times (its 5 s cut short); submit is in the same call, so what it starts has started."""
    for _ in range(n):
        y.workers.pump(ROOM)


def pumping(y, test, timeout=30):
    end = time.time() + timeout
    while not test() and time.time() < end:
        y.workers.pump(ROOM)
        time.sleep(0.02)
    assert test()


def state(y, mid):
    return y.ledger.inbound_get(mid)["state"]


def at_once(y, room, mid):
    """The turn of `mid` started as it was asked: it runs, or on a slow machine it is over by now. No loop looks at the room here, so one that
    waited would be neither."""
    return room.busy or state(y, mid) == "answered"


def turns(y, *kinds):
    """Each turn's row in order: its messages, how it ended, the session's size then."""
    return [(r["inbound"], r["outcome"], r["context"]) for r in sorted(y.ledger.rows(100), key=lambda r: (r["ended"], r["id"]))
            if not kinds or r["outcome"] in kinds]


def copied(y):
    """The one copy's row is there. Its own thread writes it a moment behind the turn it let go, which on a starved machine is over first."""
    until(lambda: turns(y, "compacted"))


def held(caplog):
    """The lines of a compaction that held the room, and of a message that waited for one."""
    return [m for m in caplog.messages if re.search(r"Claude Code's line \d+, compacting$|waited up to \d+ s for the compaction", m)]


def lines(caplog, text):
    return [m for m in caplog.messages if text in m]


def test_the_ten_turns_in_line_behind_a_long_one_wait_for_its_copy_and_a_persons_message_runs_at_once(y, tmp_path, gate, caplog):
    """The fourth case. A long turn ended at 878,889, short of the held compaction's line, so its copy started at once; ten turns of
    Yerk AI's own stood in line, ran on the live session one after the other and took it to 942,184 in 73 s, where the copy was
    dropped and the room's own session compacted, the room held. Here none of them starts while the copy compacts, a person's message
    that comes meanwhile runs at once on the live session, and once the copy is taken the ten run on it in their order."""
    room = room_in(y, chan=(chan := Talk()))
    with caplog.at_level(logging.INFO):
        say(y, room, "1", "CONTEXT:878889 the long job")
        wait_idle(room)
        until(lambda: room.fork is not None)
        live = room.rp.session_id
        for mid, n in TEN.items():
            own(y, mid, f"TELL:{n} {mid}")
        look(y)
        assert not room.busy and [state(y, m) for m in TEN] == ["received"] * 10        # none started
        say(y, room, "2", "TELL:1200 and you?")
        until(lambda: state(y, "2") == "answered")
        wait_idle(room)
        assert room.rp.session_id == live and room.fork is not None and len(chan.replies) == 2   # at once, the copy going on
        look(y)
        assert not room.busy and [state(y, m) for m in TEN] == ["received"] * 10        # and they still wait after it
        gate.set()
        pumping(y, lambda: all(state(y, m) == "answered" for m in TEN))
        wait_idle(room)
    small = SMALL
    copied(y)
    assert turns(y, "ok") == [("1", "ok", 878889), ("2", "ok", 880089), *((m, "ok", small := small + n) for m, n in TEN.items())]
    assert turns(y, "compacted") == [(None, "compacted", SMALL)]       # its row is stamped as the /compact came back: ahead of "2" or after it
    assert room.context == small == 194740 and bound(tmp_path) == room.rp.session_id != live
    assert compactions(tmp_path) == 1 and not held(caplog) and not lines(caplog, "is dropped")
    assert lines(caplog, f"room {ROOM}: watch-1, a turn of Yerk AI's own, waits for the copy that compacts, the session at 878889 of its "
                         "1000000 tokens") and len(lines(caplog, "waits for the copy that compacts")) == 1


@pytest.mark.parametrize("mid, before, steps, after", [
    ("note-1", 811301, (9000, 21000, 14000, 30000, 12111, 18000, 7000, 5000), 927412),
    ("relay-aaaa01", 702842, (41000, 38000, 52000, 27192, 44000, 31000, 19000, 5000), 960034)])
def test_a_long_turn_nobody_waits_for_has_the_copy_made_first_and_ends_small(y, tmp_path, caplog, mid, before, steps, after):
    """The first two cases: a note's turn that began at 811,301 and ended at 927,412, and a worker's report's that began at 702,842 and
    ended at 960,034, each compacted with the room held (160 s and 174 s). Neither size had a copy of its own: both are under the
    copy's band. Here the copy is made as the turn is next, and the same work ends on the session that copy became."""
    assert before + sum(steps) == after
    room = room_in(y)
    with caplog.at_level(logging.INFO):
        say(y, room, "1", f"CONTEXT:{before} hello")
        wait_idle(room)
        live = room.rp.session_id
        assert room.fork is None                                # no copy as that turn ended
        own(y, mid, f"STEPS:{','.join(map(str, steps))} TELL:0 the long job")
        look(y)
        pumping(y, lambda: state(y, mid) == "answered")
        wait_idle(room)
    copied(y)
    assert turns(y) == [("1", "ok", before), (None, "compacted", SMALL), (mid, "ok", SMALL + sum(steps))]
    assert room.rp.session_id == bound(tmp_path) != live and compactions(tmp_path) == 1 and not held(caplog)
    assert lines(caplog, f"room {ROOM}: a turn of Yerk AI's own is next at {before} of its 1000000 tokens, {967000 - before} under Claude "
                         "Code's line, compacting a copy")


def test_a_persons_message_while_the_copy_made_first_compacts_runs_at_once_and_the_turn_comes_after_it(y, tmp_path, gate, caplog):
    room = room_in(y, chan=(chan := Talk()))
    with caplog.at_level(logging.INFO):
        say(y, room, "1", "CONTEXT:700000 hello")
        wait_idle(room)
        live = room.rp.session_id
        own(y, "note-1", "STEPS:5000,6000 TELL:0 the job")
        own(y, "watch-1", "TELL:70 found")
        assert room.fork is not None and not room.busy and [state(y, m) for m in ("note-1", "watch-1")] == ["received"] * 2
        assert say(y, room, "2", "TELL:900 and you?") == "started"
        until(lambda: state(y, "2") == "answered")
        wait_idle(room)
        assert room.rp.session_id == live and room.fork is not None and room.context == 700900 and len(chan.replies) == 2
        gate.set()
        pumping(y, lambda: state(y, "watch-1") == "answered")
        wait_idle(room)
    assert [t for t in turns(y) if t[1] == "ok"] == [("1", "ok", 700000), ("2", "ok", 700900), ("note-1", "ok", SMALL + 11000),
                                                     ("watch-1", "ok", SMALL + 11070)]
    assert compactions(tmp_path) == 1 and not held(caplog) and "and you?" in (tmp_path / "stdin.jsonl").read_text().splitlines()[-2]


def test_a_room_whose_process_was_closed_starts_it_for_the_copy_and_a_message_waits_for_that_start_alone(y, tmp_path, gate, caplog):
    """After 30 quiet minutes a room's process is closed, and a copy is made of a live one alone: the room's starts first, as the idle
    compaction starts it. In nine days of that busy room 25 of its 179 turns of this kind came to a session of half its window or
    more after such a quiet."""
    room = room_in(y)
    with caplog.at_level(logging.INFO):
        say(y, room, "1", "CONTEXT:640000 hello")
        wait_idle(room)
        live = room.rp.session_id
        assert room.reap_idle(force=True) and room.rp is None
        own(y, "note-1", "TELL:300 the job")
        until(lambda: room.fork is not None)
        wait_idle(room)
        look(y)
        assert state(y, "note-1") == "received" and room.rp.session_id == live
        assert say(y, room, "2", "TELL:40 and you?") == "started"
        until(lambda: state(y, "2") == "answered")
        wait_idle(room)
        gate.set()
        pumping(y, lambda: state(y, "note-1") == "answered")
        wait_idle(room)
    assert room.context == SMALL + 300 and room.rp.session_id != live and compactions(tmp_path) == 1 and not held(caplog)


def test_one_copy_a_growth_a_session_that_stays_big_after_its_compaction_makes_no_second(y, tmp_path, monkeypatch, caplog):
    """The compaction leaves the session at the share or over it: the turn that waited starts on it, and one that comes after a compaction
    with no turn since, here the idle one's, starts at once."""
    monkeypatch.setenv("FAKE_CLAUDE_POST", "600000")
    y.room_confs[ROOM]["idle_compact_at"] = 0.5
    caplog.set_level(logging.INFO)
    room = room_in(y)
    say(y, room, "1", "CONTEXT:700000 hello")
    wait_idle(room)
    own(y, "note-1", "TELL:300 the job")
    pumping(y, lambda: state(y, "note-1") == "answered")
    wait_idle(room)
    copied(y)
    assert turns(y) == [("1", "ok", 700000), (None, "compacted", 600000), ("note-1", "ok", 600300)]
    assert lines(caplog, "starts on the live session: the copy was taken")
    assert room.idle_compact(asked=True)
    until(lambda: compactions(tmp_path) == 2 and room.fork is None)
    own(y, "note-2", "TELL:20 the job")
    assert at_once(y, room, "note-2")
    until(lambda: state(y, "note-2") == "answered")
    wait_idle(room)
    assert room.context == 600020 and compactions(tmp_path) == 2


def test_a_copy_that_cannot_even_be_asked_for_costs_the_turn_nothing(y, monkeypatch, caplog):
    room = room_in(y)
    say(y, room, "1", "CONTEXT:700000 hello")
    wait_idle(room)
    monkeypatch.setattr(room, "_answers_now", lambda: 1 / 0)
    y.workers.waiting[ROOM] = [Inbound("watch-1", "yerk", "TELL:100 found", cap=1500, alone=True)]
    assert y.workers.copying(y.workers.waiting[ROOM], room) is False and lines(caplog, "no copy could be made ahead of watch-1")


def test_a_workers_report_that_waits_for_a_copy_says_so_in_its_row(y, gate):
    y.ledger.worker_add(id="aaaa01", room=ROOM, account="one", unit="u", staging="/nowhere", started=time.time())
    room = room_in(y)
    say(y, room, "1", "CONTEXT:878889 the long job")
    wait_idle(room)
    until(lambda: room.fork is not None)
    y.ledger.worker_set("aaaa01", relay="sent")               # as relay writes it, the room idle as it asks
    own(y, "relay-aaaa01", "TELL:10 a report")
    row = y.ledger.worker_get("aaaa01")
    assert (row["relay"], row["relay_note"]) == ("waiting", "inbound relay-aaaa01, waiting: a copy of its session compacts first")
    gate.set()
    pumping(y, lambda: state(y, "relay-aaaa01") == "answered")
    wait_idle(room)
    assert y.ledger.worker_get("aaaa01")["relay"] == "sent" and room.context == SMALL + 10


@pytest.mark.parametrize("size", [820000, 700000], ids=["the turn's end made the copy", "it was made first"])
def test_a_copy_that_fails_or_takes_over_five_minutes_lets_the_turn_start_on_the_live_session(y, tmp_path, gate, caplog, monkeypatch, size):
    """Bounded: one copy before one turn, and COPY_FIRST_MOST seconds of it."""
    monkeypatch.setenv("FAKE_CLAUDE_COMPACT_FAIL", "1")
    room = room_in(y)
    with caplog.at_level(logging.INFO):
        say(y, room, "1", f"CONTEXT:{size} the long job")
        wait_idle(room)
        live = room.rp.session_id
        own(y, "watch-1", "TELL:100 found")
        until(lambda: room.fork is not None)
        look(y)
        assert state(y, "watch-1") == "received" and not room.busy
        gate.set()                                            # the copy's compaction comes back failed
        pumping(y, lambda: state(y, "watch-1") == "answered")
        wait_idle(room)
        assert room.rp.session_id == live and room.context == size + 100
        until(lambda: lines(caplog, "is dropped after"))      # the copy's own thread says it, a moment behind the turn it let go
        assert lines(caplog, "starts on the live session: the copy failed or was dropped")
        gate.clear()                                          # the next copy, one that takes its time
        own(y, "watch-2", "TELL:100 found more")
        until(lambda: room.fork is not None)
        look(y)
        assert state(y, "watch-2") == "received" and not room.busy
        monkeypatch.setattr("yerk_ai.room.COPY_FIRST_MOST", 0.0, raising=False)          # the five minutes are over
        pumping(y, lambda: state(y, "watch-2") == "answered")
        wait_idle(room)
        assert room.fork is not None and room.rp.session_id == live and room.context == size + 200    # the copy still compacts
        assert len(lines(caplog, "starts on the live session: the copy is not done")) == 1


def test_a_turn_taken_up_again_after_a_restart_never_waits_and_goes_ahead_of_one_that_does(y, gate):
    """It was in the middle of something, and a summary could lose which step it had done: it runs at once on its own whole session.
    Its row says it began, whether a planned stop cut it (`cut_turn`, its attempts put back) or a crash did (its attempts)."""
    room = room_in(y)
    say(y, room, "1", "CONTEXT:820000 the long job")
    wait_idle(room)
    until(lambda: room.fork is not None)
    live = room.rp.session_id
    for n, (mid, how) in enumerate((("note-1", {"cut_turn": "0123456789ab"}), ("watch-1", {"attempts": 1})), 1):
        y.ledger.inbound_add(mid, ROOM, mid.partition("-")[0], "yerk", 9)
        y.ledger.inbound_set(mid, state="running", **how)
        own(y, mid, f"TELL:{n} on with it")
        assert at_once(y, room, mid)
        until(lambda: state(y, mid) == "answered")            # noqa: B023
        wait_idle(room)
    assert room.fork is not None and room.rp.session_id == live and room.context == 820003
    own(y, "watch-2", "TELL:5 found")
    look(y)
    assert state(y, "watch-2") == "received" and not room.busy    # one never begun waits,
    y.ledger.inbound_add("note-2", ROOM, "note", "yerk", 9)
    y.ledger.inbound_set("note-2", state="running", cut_turn="0123456789ab")
    assert y.workers.copying([*y.workers.waiting[ROOM], Inbound("note-2", "yerk", "TELL:6 on with it", alone=True)], room)
    own(y, "note-2", "TELL:6 on with it")                     # also while one that began stands behind it: that one goes, at once,
    assert at_once(y, room, "note-2")
    until(lambda: state(y, "note-2") == "answered")
    wait_idle(room)
    look(y)                                                   # and the one that waits goes on waiting for the same copy
    assert state(y, "watch-2") == "received" and not room.busy and room.context == 820009
    assert room.rp.session_id == live and room.fork is not None
    gate.set()
    pumping(y, lambda: state(y, "watch-2") == "answered")
    wait_idle(room)
    assert [t[0] for t in turns(y, "ok")][-2:] == ["note-2", "watch-2"] and room.rp.session_id != live and room.context == SMALL + 5


FOUR = ("note-1", "watch-1", "note-2", "relay-aaaa01")        # a line that formed while a message was answered, in the order they came


@pytest.mark.parametrize("cuts, order", [
    ({"note-2": {}}, ("note-2", "note-1", "watch-1", "relay-aaaa01")),
    ({"watch-1": {"attempts": 1}, "relay-aaaa01": {}}, ("watch-1", "relay-aaaa01", "note-1", "note-2"))],
    ids=["the third of four", "the second, by a crash, and the last"])
def test_a_turn_a_restart_cut_goes_first_from_anywhere_in_the_line_and_the_others_wait_for_one_copy_in_their_order(
        y, tmp_path, paced, gate, cuts, order):
    """Those that began go at once on their whole session, in their own order. The others wait for the copy, whatever stood behind them, and
    run on the small one."""
    room = room_in(y)
    say(y, room, "1", "CONTEXT:700000 hello")
    wait_idle(room)
    live, n = room.rp.session_id, len(cuts)
    say(y, room, "2", "STEPS:1000 TELL:0 and this?")
    for mid in FOUR:
        if mid in cuts:
            cut(y, mid, **cuts[mid])
        own(y, mid, "TELL:10 a line")
    assert [m.id for m in y.workers.waiting[ROOM]] == list(FOUR)
    paced()
    pumping(y, lambda: all(state(y, m) == "answered" for m in cuts))
    wait_idle(room)
    look(y)
    assert not room.busy and room.fork is not None and room.rp.session_id == live
    assert [state(y, m) for m in order[n:]] == ["received"] * (4 - n)
    gate.set()
    pumping(y, lambda: all(state(y, m) == "answered" for m in FOUR))
    wait_idle(room)
    assert turns(y, "ok") == [("1", "ok", 700000), ("2", "ok", 701000), *((m, "ok", 701010 + 10 * i) for i, m in enumerate(order[:n])),
                              *((m, "ok", SMALL + 10 + 10 * i) for i, m in enumerate(order[n:]))]
    assert compactions(tmp_path) == 1


@pytest.mark.parametrize("over, order", [(0, FOUR), (0.65, ("note-2", "note-1", "watch-1", "relay-aaaa01"))],
                         ids=["neither setting", "handover_at alone"])
def test_with_neither_setting_the_line_and_the_log_are_the_ones_there_were_whatever_a_restart_cut(y, tmp_path, paced, caplog, over, order):
    """The same four in a room with neither key, its third cut by a restart: they run in the order they came. Green before this change too.
    With `handover_at` alone nothing is there to wait for, and the one that was cut goes first all the same."""
    y.room_confs[ROOM]["handover_at"] = over
    room = room_in(y, 0)
    caplog.clear()
    with caplog.at_level(logging.INFO):
        say(y, room, "1", "CONTEXT:700000 hello")
        wait_idle(room)
        say(y, room, "2", "STEPS:1000 TELL:0 and this?")
        cut(y, "note-2")
        for mid in FOUR:
            own(y, mid, "TELL:10 a line")
        paced()
        pumping(y, lambda: all(state(y, m) == "answered" for m in FOUR))
        wait_idle(room)
    assert turns(y) == [("1", "ok", 700000), ("2", "ok", 701000), *((m, "ok", 701010 + 10 * i) for i, m in enumerate(order))]
    assert [m for m in caplog.messages if m.startswith((f"room {ROOM}:", "harness"))] == [f"harness turn {m} asked in {ROOM}" for m in order]
    assert compactions(tmp_path) == 0


def test_the_share_is_read_as_the_idle_compactions_is_and_under_it_or_at_none_nothing_waits(y, gate, caplog):
    """budgets.toml [session], a room's own over it; the install's default is 0, off. Under the share the turns run as before. A hand-over
    level with no copy's share at or under it is said at the start: what a long turn left would go on in the same big session."""
    assert y.budgets["session"].get("copy_first_at") == 0 and "copy_first_at" not in y.room_confs[ROOM]
    assert y.budgets["session"].get("handover_at") == 0 and "handover_at" not in y.room_confs[ROOM]
    for over, share, said in ((0.65, 0.5, 0), (0.65, 0, 1), (0.5, 0.65, 1), (0, 0, 0)):
        caplog.clear()
        y.room_confs[ROOM]["handover_at"] = over
        assert room_in(y, share).handover_at == over and len(lines(caplog, "and no copy_first_at at or under it")) == said
    del y.room_confs[ROOM]["handover_at"], y.room_confs[ROOM]["copy_first_at"]
    y.budgets["session"]["copy_first_at"] = 0.6
    room = y.add_room(ROOM, Talk())
    assert room.copy_first_at == 0.6
    room = room_in(y, 0.9)                                    # the room's own: 900,000 of its 1,000,000
    assert room.copy_first_at == 0.9
    say(y, room, "1", "CONTEXT:820000 the long job")
    wait_idle(room)
    until(lambda: room.fork is not None)
    own(y, "watch-1", "TELL:100 found")
    assert at_once(y, room, "watch-1")
    until(lambda: state(y, "watch-1") == "answered")
    wait_idle(room)
    assert room.context == 820100 and room.fork is not None


def test_with_the_setting_off_the_ten_turns_run_and_the_session_is_compacted_with_the_room_held_as_before(y, tmp_path, gate, caplog):
    """The room without the setting, line for line: green before this change too. The ten run on the live session while the copy
    compacts, the tenth ends nearer the line than `copy_room`, the copy is dropped and a message waits for the compaction."""
    room = room_in(y, 0)
    with caplog.at_level(logging.INFO):
        say(y, room, "1", "CONTEXT:878889 the long job")
        wait_idle(room)
        until(lambda: compactions(tmp_path) == 1)             # the copy compacts as the ten begin: dropped before that, it never would
        live = room.rp.session_id
        for mid, n in TEN.items():
            own(y, mid, f"TELL:{n} {mid}")
        pumping(y, lambda: state(y, "relay-aaaa06") == "answered")
        until(lambda: compactions(tmp_path) == 2)             # the copy's, then the live session's
        wait_idle(room)
        gate.set()
        until(lambda: lines(caplog, "is dropped"))
    size = 878889
    assert turns(y, "ok") == [("1", "ok", 878889), *((m, "ok", size := size + n) for m, n in TEN.items())]
    assert size == 942184 and room.rp.session_id == live and room.context == SMALL
    fits = "a copy is compacting and a turn still fits, so the session waits for it"
    asked = [f"harness turn {m} asked in {ROOM}" for m in TEN]
    assert [re.sub(r"\d+ s\b", "N s", m) for m in caplog.messages if m.startswith((f"room {ROOM}:", "harness")) and "did not say" not in m] == [
        f"room {ROOM}: a turn ended at 878889 of its 1000000 tokens, 88111 under Claude Code's line, compacting a copy",
        *asked[:8], f"room {ROOM}: a turn ended at 929722 of its 1000000 tokens, Claude Code's line 967000; {fits}",
        asked[8], f"room {ROOM}: a turn ended at 935963 of its 1000000 tokens, Claude Code's line 967000; {fits}",
        asked[9], f"room {ROOM}: a turn ended at 942184 of its 1000000 tokens, Claude Code's line 967000, compacting",
        f"room {ROOM}: compact (end-of-turn) ended compacted in N s, 942184 to {SMALL} tokens",
        f"room {ROOM}: the compaction on a copy is dropped after N s: the end-of-turn compaction of the live session started"]


# a long turn hands over ([session] handover_at)
HANDS_OVER, GOES_ON = (getattr(words, x, f"(no {x})")[:60] for x in ("HAND_OVER", "GO_ON"))


@pytest.fixture
def long(y, monkeypatch):
    """`y` with both settings on, and a stand-in that ends its job at the step it is asked to and goes on with what it left."""
    y.room_confs[ROOM]["handover_at"] = 0.65
    monkeypatch.setenv("FAKE_CLAUDE_HANDS_OVER", HANDS_OVER)
    monkeypatch.setenv("FAKE_CLAUDE_GOES_ON", GOES_ON)
    monkeypatch.setenv("FAKE_CLAUDE_TOOL_AT", "650000")       # a step past the level runs until the line comes, as a real tool takes a while
    return y


@pytest.fixture
def paced(monkeypatch, tmp_path):
    """Each step of a job waits, its tool call out, until the test lets `n` of them go on: the stand-in's gate."""
    monkeypatch.setenv("FAKE_CLAUDE_GROW_GATE", str(tmp_path / "grow"))

    def go(n=1):
        with open(tmp_path / "grow", "a") as f:
            f.write("go\n" * n)
    return go


def written(y, start):
    """How many lines the room wrote to a Claude Code that open with `start`, after a tail or a recap ahead of them."""
    return sum(x.split("\n\n")[-1].startswith(start) for x in y.sent)


def rest(y):
    """What goes on with the turns that were asked to end: each row's state, in order."""
    return [str(r["state"]) for r in y.ledger._select("SELECT state FROM inbound WHERE channel = 'go-on' ORDER BY received", ())]


def size_of(tmp_path, room):
    f = tmp_path / "sizes" / f"{room.rp.session_id}.size"
    return json.loads(f.read_text() or "0") if f.is_file() else 0


def restarted(y, tmp_path, chan=None):
    """The next yerkd on the same state folder, its units' list its own."""
    again = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    again.budgets, again.room_confs, again.first_pack, again.sent = y.budgets, y.room_confs, y.first_pack, y.sent
    again.workers.conf.idle_seconds, again.workers.launcher.running = 0, set
    return again, room_in(again, chan=chan)


def test_a_long_turn_a_restart_cut_is_taken_up_at_once_asked_to_end_once_and_goes_on_small_ahead_of_the_line(long, tmp_path, paced, monkeypatch, caplog):
    """The third case. A watch's turn began at 129,689, was cut by a restart at 584,429, was taken up again and ended at 941,282, where the
    session was compacted with the room held (107 s). Taken up again it runs at once on its own whole session, though that holds more
    than `copy_first_at`; the step of its first call past 650,000 is its last, and what it left goes on by itself on the small session,
    ahead of the report that stood in line."""
    room = room_in(long)
    say(long, room, "1", "CONTEXT:129689 hello")
    wait_idle(room)
    own(long, "watch-1", "STEPS:454740,1 TELL:0 the long job")
    until(lambda: size_of(tmp_path, room) == 584429 and room.card.rows)
    live = room.rp.session_id
    assert room.shutdown()                                    # yerkd stops: the turn is cut, and its row says so
    wait_idle(room)
    assert (row := long.ledger.inbound_get("watch-1"))["cut_turn"] and (row["state"], row["attempts"]) == ("running", 0)
    monkeypatch.delenv("FAKE_CLAUDE_GROW_GATE")
    again, room = restarted(long, tmp_path, chan := Talk())
    steps = (60000, 10571, 90000, 100000, 50000, 46282)
    assert room.context + sum(steps) == 584429 + sum(steps) == 941282
    with caplog.at_level(logging.INFO):
        own(again, "watch-1", f"STEPS:{','.join(map(str, steps))} TELL:0 on with it")
        assert at_once(again, room, "watch-1")
        own(again, "relay-aaaa01", "TELL:500 a report")
        pumping(again, lambda: state(again, "relay-aaaa01") == "answered")
        wait_idle(room)
    asked = next(r for r in again.ledger.rows(20) if (r["inbound"] or "").startswith("watch-1,"))
    assert (asked["inbound"], asked["session_id"]) == (f"watch-1,handover-{(key := asked['turn_key'])}", live)
    copied(again)
    assert turns(again)[-4:] == [(asked["inbound"], "ok", 655000), (None, "compacted", SMALL), (f"go-on-{key}", "ok", SMALL + 286282),
                                 ("relay-aaaa01", "ok", SMALL + 286782)]
    assert chan.replies == ["did 1 2, left 3 4 5 6", "did 3 4 5 6", "did"]                # no step done twice, none dropped
    assert asked["note"] == "asked to hand over at 655000 of 1000000 tokens" and rest(again) == ["answered"]
    assert written(again, HANDS_OVER) == written(again, GOES_ON) == 1 and not held(caplog)
    assert any(words.HANDING_OVER in x for _, x in chan.cards)                            # its card said so, until the model's next words
    assert lines(caplog, f"room {ROOM}: a turn of Yerk AI's own started a call at 655000 of its 1000000 tokens, asked to end after this step")


def test_after_a_restart_the_turn_it_cut_goes_first_and_is_the_one_turn_asked_on_the_big_session(
        long, tmp_path, paced, gate, monkeypatch, caplog):
    """Seen live, on its sizes. A note's turn had its copy first and was asked to hand over at 650,195; a restart cut it at 656,651. The next
    yerkd asked another note first, one never begun: it waited, the room's process starting for its copy, and the one that was cut came
    back into the line behind it. Then nothing waited any more: the other ran on the big session, and so did what it left, twice, each
    asked to end at its first step. Three turns were asked, three posts went out in two minutes, the session was at 704,753, and the
    turn that was cut was still in line. Here it goes first, at once on its own session, and is asked at its first step; what it left waits
    for the one copy and runs on the small session, and the other note after it."""
    monkeypatch.setenv("FAKE_CLAUDE_HANDS_OVER", "")          # its session was still at the step it was on as the restart came
    monkeypatch.setenv("FAKE_CLAUDE_POST", "130456")
    gate.set()
    room = room_in(long)
    say(long, room, "1", "CONTEXT:576406 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:519739,6456,1 TELL:0 the long job")
    pumping(long, lambda: room.handed)
    own(long, "note-2", "STEPS:20000 TELL:0 the other job")
    paced()
    until(lambda: size_of(tmp_path, room) == 656651 and len(room.card.rows) == 2)
    live = room.rp.session_id
    assert room.shutdown()
    wait_idle(room)
    assert [(r["state"], bool(r["cut_turn"])) for r in map(long.ledger.inbound_get, ("note-1", "note-2"))] == [("running", True), ("received", False)]
    assert turns(long)[-1][2] == 656651 and compactions(tmp_path) == written(long, HANDS_OVER) == 1

    monkeypatch.setenv("FAKE_CLAUDE_HANDS_OVER", HANDS_OVER)
    monkeypatch.setenv("FAKE_CLAUDE_POST", "131857")
    monkeypatch.delenv("FAKE_CLAUDE_GROW_GATE")
    gate.clear()
    again, room = restarted(long, tmp_path, chan := Talk())
    with caplog.at_level(logging.INFO):
        own(again, "note-2", "STEPS:23797,10915,13390 TELL:0 the other job")
        assert (room.busy or room.fork) and state(again, "note-2") == "received"       # the process starts, for the copy, or has by now
        own(again, "note-1", "STEPS:9000,12000,15000 TELL:0 on with it")
        assert [m.id for m in again.workers.waiting[ROOM]] == ["note-2", "note-1"] or state(again, "note-1") != "received"     # or it has begun
        pumping(again, lambda: state(again, "note-1") == "answered")
        wait_idle(room)
        look(again)
        assert not room.busy and room.fork is not None and rest(again) == [state(again, "note-2")] == ["received"]    # both wait for it
        gate.set()
        pumping(again, lambda: state(again, "note-2") == "answered")
        wait_idle(room)
    asked = next(r for r in again.ledger.rows(20) if (r["inbound"] or "").startswith("note-1,"))
    assert (asked["session_id"], asked["note"]) == (live, "asked to hand over at 665651 of 1000000 tokens")
    assert turns(again, "ok")[1:] == [(f"note-1,handover-{(key := asked['turn_key'])}", "ok", 665651), (f"go-on-{key}", "ok", 131857 + 27000),
                                      ("note-2", "ok", 131857 + 27000 + 48102)]
    assert chan.replies == ["did 1, left 2 3", "did 2 3", "did 1 2 3"]
    assert written(again, HANDS_OVER) == compactions(tmp_path) == 2 and written(again, GOES_ON) == 1     # one of each since the restart
    assert not held(caplog)


def test_a_turn_a_restart_cut_goes_ahead_of_what_a_long_turn_left(long, paced, gate):
    """One never begun had started when the turn that was cut came back: it is not taken back, and what it leaves goes to the front of the
    line, but for the one that was cut."""
    room = room_in(long)
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-2", "STEPS:162000 TELL:0 the job")
    own(long, "watch-1", "TELL:20 found")
    cut(long, "note-1")
    own(long, "note-1", "TELL:700 on with it")
    until(lambda: room.handed)
    paced(9)
    until(lambda: state(long, "note-2") == "answered")
    wait_idle(room)
    assert [m.id.partition("-")[0] for m in long.workers.waiting[ROOM]] == ["go", "watch", "note"]
    look(long, 1)
    until(lambda: not room.busy)
    look(long)
    assert not room.busy and room.fork is not None and state(long, "note-1") == "answered"
    assert rest(long) == [state(long, "watch-1")] == ["received"]
    gate.set()
    pumping(long, lambda: state(long, "watch-1") == "answered")
    wait_idle(room)
    assert [(t[0].partition("-")[0], t[2]) for t in turns(long, "ok")] == [
        ("1", 490000), ("note", 652000), ("note", 652700), ("go", SMALL), ("watch", SMALL + 20)]


@pytest.mark.parametrize("starts, steps, asked, said", [
    (690000, (50000, 49999, 1, 20000), 790000, ["did 1 2 3, left 4", "did 4"]),
    (650000, (99999, 1, 5000), 750000, ["did 1 2, left 3", "did 3"]),
    (649999, (1, 5000), 650000, ["did 1, left 2", "did 2"])], ids=["past the level", "at the level", "under it"])
def test_a_turn_that_starts_past_the_level_with_no_copy_is_asked_once_it_grew_by_a_tenth_of_the_window(
        long, monkeypatch, paced, starts, steps, asked, said):
    """Every copy fails here, so each turn runs on the live session. One that starts at the level or past it is not asked at its first step,
    or it would end there, post, and leave a turn that does the same, a step at a time; one that starts under it is asked at the level.
    What each leaves starts past the level too, and its one step is far from a tenth of the window: it is not asked."""
    monkeypatch.setenv("FAKE_CLAUDE_COMPACT_FAIL", "1")
    room = room_in(long, chan=(chan := Talk()))
    say(long, room, "1", f"CONTEXT:{starts} hello")
    wait_idle(room)
    own(long, "note-1", f"STEPS:{','.join(map(str, steps))} TELL:0 the job")
    paced(len(steps) - 2)                                     # up to the step it is asked at
    pumping(long, lambda: room.handed)
    paced(9)
    until(lambda: state(long, "note-1") == "answered")
    row = next(r for r in long.ledger.rows(20) if (r["inbound"] or "").startswith("note-1"))
    assert row["note"] == f"asked to hand over at {asked} of 1000000 tokens"
    pumping(long, lambda: rest(long) and rest(long)[0] == "answered")
    wait_idle(room)
    assert written(long, HANDS_OVER) == 1 and rest(long) == ["answered"]
    assert chan.replies[1:] == said and room.context == starts + sum(steps)


@pytest.mark.parametrize("how", [{"cut_turn": "0123456789ab"}, {"attempts": 1}], ids=["a planned stop cut it", "a crash did"])
def test_a_turn_taken_up_again_past_the_level_is_asked_at_its_first_step(long, paced, gate, how):
    """As before: it is in the middle of its work, on a session of any size, and what it leaves has a copy made for it. The message of a note
    a crash cut says nothing of it: its row does."""
    room = room_in(long)
    say(long, room, "1", "CONTEXT:690000 hello")
    wait_idle(room)
    cut(long, "note-1", **how)
    own(long, "note-1", "STEPS:10000,5000 TELL:0 on with it")
    until(lambda: room.handed)
    paced(9)
    until(lambda: state(long, "note-1") == "answered")
    wait_idle(room)
    assert long.ledger.rows(1)[0]["note"] == "asked to hand over at 700000 of 1000000 tokens" and rest(long) == ["received"]


def test_a_turn_whose_session_is_small_again_is_asked_at_the_level_wherever_it_started(long, paced):
    """It starts past the level, and a new session takes the big one's place as it starts: what counts is the session it runs on."""
    room = room_in(long)
    say(long, room, "1", "CONTEXT:700000 hello")
    wait_idle(room)
    room.fresh_next, live = "(a recap)", room.rp.session_id
    own(long, "note-1", "STEPS:640000,10000,5000 TELL:0 the job")
    paced()
    until(lambda: room.handed)
    paced(9)
    until(lambda: state(long, "note-1") == "answered")
    wait_idle(room)
    assert room.rp.session_id != live and long.ledger.rows(1)[0]["note"] == "asked to hand over at 650000 of 1000000 tokens"


def test_a_turn_is_asked_once_however_many_of_its_calls_start_past_the_level(long, monkeypatch):
    """This session reads the line and works on: it is not asked again, and one message goes on with it all the same."""
    monkeypatch.setenv("FAKE_CLAUDE_HANDS_OVER", "")
    monkeypatch.delenv("FAKE_CLAUDE_TOOL_AT")
    room = room_in(long, chan=(chan := Talk()))
    say(long, room, "1", "CONTEXT:400000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:260000,10000,10000,10000 TELL:0 the job")
    pumping(long, lambda: rest(long) == ["answered"])
    wait_idle(room)
    assert written(long, HANDS_OVER) == written(long, GOES_ON) == 1 and chan.replies[1].startswith("did 1 2 3 4")


def test_a_turn_that_goes_on_past_the_level_is_asked_like_any_other_and_nothing_left_ends_it_unsaid(long, tmp_path):
    """Ten steps of 120,000: more than one session's worth, so the turn that goes on is asked too, as its last step runs. What goes on
    with that one finds nothing left and says NO_REPLY: no post, no card, and no further message."""
    room = room_in(long, chan=(chan := Talk()))
    say(long, room, "1", "CONTEXT:130000 hello")
    wait_idle(room)
    own(long, "note-1", f"STEPS:{','.join(['120000'] * 10)} TELL:0 the job")
    pumping(long, lambda: rest(long) == ["answered"] * 2)
    wait_idle(room)
    look(long)
    assert chan.replies[1:] == ["did 1 2 3 4 5, left 6 7 8 9 10", "did 6 7 8 9 10"] and not room.busy
    assert written(long, HANDS_OVER) == written(long, GOES_ON) == 2 and compactions(tmp_path) == 2
    assert [c for _, how, c in turns(long) if how == "ok"] == [130000, 730000, SMALL + 600000, SMALL]


def test_a_turn_that_goes_on_only_to_look_ends_there_even_where_no_copy_can_be_made(long, monkeypatch):
    """Every copy fails, so what goes on runs on the big session: its one look, a big one, is a tenth of the window past its start, so it is
    asked, and its NO_REPLY says nothing is left. That ends it, or each such turn would bring the next one for good."""
    monkeypatch.setenv("FAKE_CLAUDE_COMPACT_FAIL", "1")
    monkeypatch.setenv("FAKE_CLAUDE_LOOKS", "100000")
    room = room_in(long, chan=(chan := Talk()))
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000 TELL:0 the job")
    pumping(long, lambda: rest(long) == ["answered"])
    wait_idle(room)
    look(long)
    assert not room.busy and rest(long) == ["answered"] and not long.workers.waiting[ROOM]
    assert written(long, HANDS_OVER) == 2 and written(long, GOES_ON) == 1 and chan.replies[1:] == ["did 1"]


def test_a_line_that_comes_after_the_turns_last_step_is_answered_unsaid_and_the_room_is_left_idle(long, monkeypatch):
    """The step's tool ended before the line was in: Claude Code runs it after the turn as a result of its own. Nothing is posted for
    it, and what goes on says nothing is left."""
    monkeypatch.setenv("FAKE_CLAUDE_DEAF", "1")
    monkeypatch.delenv("FAKE_CLAUDE_TOOL_AT")
    room = room_in(long, chan=(chan := Talk()))
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000 TELL:0 the job")
    pumping(long, lambda: rest(long) == ["answered"])
    wait_idle(room)
    assert chan.replies[1:] == ["did 1"] and state(long, "note-1") == "answered" and written(long, HANDS_OVER) == 1


def test_a_turn_that_answers_in_one_call_is_never_asked_however_big_the_session(long, monkeypatch):
    """The line goes in at a tool step alone: a call with no tool is the turn's last, and a line written into it would be a turn of its own
    after it, on that same big session (seen on 2.1.354), and what goes on with that one the next."""
    monkeypatch.setenv("FAKE_CLAUDE_COMPACT_FAIL", "1")       # no copy comes, so the report is told on the live session
    room = room_in(long, chan=(chan := Talk()))
    say(long, room, "1", "CONTEXT:700000 hello")
    wait_idle(room)
    own(long, "relay-aaaa01", "TELL:3000 a report")
    pumping(long, lambda: state(long, "relay-aaaa01") == "answered")
    wait_idle(room)
    look(long)
    assert room.context == 703000 and chan.replies[1:] == ["did"] and not chan.quiet and not room.busy
    assert written(long, HANDS_OVER) == 0 and rest(long) == []


def test_a_turn_that_starts_over_in_a_new_session_is_not_told_there_to_end(long, monkeypatch):
    """Its answer comes back empty twice: the session is asked once more, the line with it, then a new session starts, which is small."""
    real, runs = RoomProcess.read_turn, []

    def read_turn(self, *a, **k):
        t = real(self, *a, **k)
        if t.tools and not self.fork_of:
            runs.append(self.session_id)
            t.outcome = "empty" if len(runs) < 3 else t.outcome
            monkeypatch.delenv("FAKE_CLAUDE_TOOL_AT", raising=False)     # the next process waits for no line: it has it already
        return t
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)
    room = room_in(long, chan=(chan := Talk()))
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000,3000 TELL:0 the job")
    pumping(long, lambda: state(long, "note-1") == "answered")
    wait_idle(room)
    look(long)
    assert runs[0] == runs[1] != runs[2] and chan.replies[1:] == ["did 1 2"] and room.context == 165000
    assert long.sent[-1].endswith("STEPS:162000,3000 TELL:0 the job") and rest(long) == [] and not room.busy


def test_a_persons_message_folded_into_a_turn_that_hands_over_is_answered_in_it_and_the_rest_comes_after(long, tmp_path, paced, gate):
    """A message before the line and one after it: both are answered in the running turn, which is asked all the same, and what it left
    waits for its copy as any turn of Yerk AI's own."""
    room = room_in(long, chan=(chan := Talk()))
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:155000,12000,3000,4000 TELL:0 the job")
    until(lambda: size_of(tmp_path, room) == 645000 and room.card.rows)
    assert say(long, room, "2", "is EX-7 in it?") == "folded"
    paced()
    until(lambda: room.handed)                                # its second step's call started at 657,000
    assert say(long, room, "3", "and EX-8?") == "folded"
    paced()
    until(lambda: all(state(long, m) == "answered" for m in ("note-1", "2", "3")))
    wait_idle(room)
    assert chan.replies[1].startswith("did 1 2, left 3 4: and also ") and "is EX-7 in it?" in chan.replies[1] and "and EX-8?" in chan.replies[1]
    look(long)
    assert rest(long) == ["received"] and room.fork is not None and not room.busy
    paced(9)
    gate.set()
    pumping(long, lambda: rest(long) == ["answered"])
    wait_idle(room)
    assert chan.replies[2:] == ["did 3 4"] and room.context == SMALL + 7000 and written(long, HANDS_OVER) == 1


def test_a_turn_a_persons_message_started_is_never_asked(long, monkeypatch):
    """Its own turn, and the result Claude Code goes on to by itself for a message that came too late to join the running turn."""
    monkeypatch.delenv("FAKE_CLAUDE_TOOL_AT")

    class Late(Talk):
        def progress(self, room, text):
            super().progress(room, text)
            if "did 1" in text and long.ledger.inbound_get("2") is None:      # the turn's answer streams: too late to join it
                assert say(long, long.rooms[ROOM], "2", "STEPS:60000,5000 TELL:0 and this one?") == "folded"
    room = room_in(long, chan=(chan := Late()))
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:100000 TELL:0 the job")
    until(lambda: (long.ledger.inbound_get("2") or {}).get("state") == "answered")
    wait_idle(room)
    assert [t for t in turns(long)[1:]] == [("note-1", "ok", 590000), ("2", "ok", 655000)]     # one process, one turn after the other
    say(long, room, "3", "STEPS:10000,10000,10000 TELL:0 a long one")
    until(lambda: state(long, "3") == "answered")
    wait_idle(room)
    assert room.context == 685000 and chan.replies[1:] == ["did 1", "did 1 2", "did 1 2 3"]
    assert written(long, HANDS_OVER) == 0 and rest(long) == []


def test_a_stop_after_the_line_was_written_ends_the_turn_and_nothing_goes_on(long, tmp_path, paced):
    room = room_in(long)
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000,3000 TELL:0 the job")
    own(long, "watch-1", "TELL:10 found")
    until(lambda: room.handed)
    assert asyncio.run(long.room_stop(ROOM)) == {"ok": True, "line": words.STOP_DONE}
    wait_idle(room)
    assert state(long, "note-1") == "stopped" and rest(long) == [] and [m.id for m in long.workers.waiting[ROOM]] == ["watch-1"]
    assert "asked to hand over at 652000" in long.ledger.rows(1)[0]["note"] and not room.queue
    pumping(long, lambda: state(long, "watch-1") == "answered")
    wait_idle(room)
    assert written(long, GOES_ON) == 0


def test_a_stop_while_what_a_turn_left_waits_stops_that_too(long, gate):
    """The turn has ended and the copy compacts: nothing runs, and what the turn left would start by itself in a minute or two."""
    room = room_in(long)
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000,3000 TELL:0 the job")
    own(long, "watch-1", "TELL:10 found")
    pumping(long, lambda: rest(long) == ["received"] and room.fork is not None)
    wait_idle(room)
    assert asyncio.run(long.room_stop(ROOM)) == {"ok": True, "line": words.STOP_REST} and rest(long) == ["stopped"]
    assert asyncio.run(long.room_stop(ROOM)) == {"ok": False, "line": words.NOTHING_TO_STOP}
    gate.set()
    pumping(long, lambda: state(long, "watch-1") == "answered")
    wait_idle(room)
    assert written(long, GOES_ON) == 0


def test_a_stop_that_comes_as_the_reply_goes_out_stops_what_the_turn_left(long):
    """The turn has ended well and its reply is on its way to the channel, what goes on with it on record already."""
    class Stops(Talk):
        def reply(self, room, text, inbound, card=None, key=None):
            if text.startswith("did"):
                assert long.rooms[ROOM].stop() and rest(long) == ["received"]
            return super().reply(room, text, inbound, card, key)
    room = room_in(long, chan=(chan := Stops()))
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000,3000 TELL:0 the job")
    until(lambda: state(long, "note-1") == "answered")
    wait_idle(room)
    look(long)
    assert chan.replies[1:] == ["did 1, left 2"] and rest(long) == ["stopped"] and not room.busy and not long.workers.waiting[ROOM]


def test_a_stop_of_the_turn_that_came_in_between_stops_what_the_long_turn_left_too(long, gate):
    room = room_in(long)
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000,3000 TELL:0 the job")
    pumping(long, lambda: rest(long) == ["received"] and room.fork is not None)
    wait_idle(room)
    say(long, room, "2", "HANG and this?")
    until(lambda: room.reading)
    assert asyncio.run(long.room_stop(ROOM)) == {"ok": True, "line": f"{words.STOP_DONE}\n{words.STOP_REST}"} and rest(long) == ["stopped"]
    wait_idle(room)
    look(long)
    assert not room.busy and state(long, "2") == "stopped" and written(long, GOES_ON) == 0


def test_what_a_turn_left_is_not_gone_on_with_once_the_room_answers_others(long, gate):
    """The work was begun for the owner alone, and its session is not carried to a room that answers someone else: the new session gets
    the held line and nothing of the work."""
    room = room_in(long)
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000,3000 TELL:0 the job")
    pumping(long, lambda: rest(long) == ["received"])
    wait_idle(room)
    long.room_confs[ROOM].update(people=[42], privacy="shared")
    gate.set()
    pumping(long, lambda: rest(long) == ["answered"])
    wait_idle(room)
    assert written(long, GOES_ON) == 0 and long.sent[-1].endswith(words.GO_ON_HELD)


def test_a_turn_whose_reply_never_went_out_or_that_failed_brings_nothing_on(long, monkeypatch):
    """What those have today stands, and the line in them is no message of anybody's to run again. The next turn starts right behind the one whose
    reply was lost, and its process takes its time to end."""
    class Lost(Talk):
        def reply(self, room, text, inbound, card=None, key=None):
            if text.startswith("did"):
                raise DeliveryFailed("fake")
            return super().reply(room, text, inbound, card, key)
    close = RoomProcess.close
    monkeypatch.setattr(RoomProcess, "close", lambda self, *a, **k: time.sleep(0.15) or close(self, *a, **k))
    room = room_in(long, chan=(chan := Lost()))
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000,3000 TELL:0 the job")
    pumping(long, lambda: state(long, "note-1") == "failed")
    wait_idle(room)
    look(long)
    assert rest(long) == ["abandoned"] and not long.workers.waiting[ROOM] and not room.queue and len(chan.replies) == 2
    real = RoomProcess.read_turn

    def read_turn(self, *a, **k):
        t = real(self, *a, **k)
        if t.tools:
            t.outcome, t.failure = "error", None
        return t
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)
    own(long, "note-2", "STEPS:12000,3000 TELL:0 the job", attempt=1)     # taken up again, so at once
    pumping(long, lambda: state(long, "note-2") == "failed")
    wait_idle(room)
    look(long)
    assert rest(long) == ["abandoned"] and not room.queue and not room.busy
    assert written(long, HANDS_OVER) == 2 and written(long, GOES_ON) == 0


@pytest.mark.parametrize("moment", ["as its notice goes out", "as its process ends"])
def test_a_message_right_behind_a_reply_that_never_went_out_is_answered_and_nothing_starts_before_that_process_is_over(long, monkeypatch, moment):
    """The room read free while the failed turn still held it (2026-12-26): what came in then was written to a process about to be closed, or could
    not take the session that process still held (SessionBusy), and failed too."""
    asked, early, shut, close, start = [], [], [], RoomProcess.close, RoomProcess.start

    def right_behind(at):
        if at == moment and not asked:
            asked.append(say(long, room, "2", "and this?"))

    class Lost(Talk):
        def reply(self, room, text, inbound, card=None, key=None):
            if inbound == ["1"]:
                raise DeliveryFailed("fake")
            return super().reply(room, text, inbound, card, key)

        def notice(self, *a, **k):
            right_behind("as its notice goes out")
            return super().notice(*a, **k)

    def ends(self, *a, **k):
        shut.append(room.exited.is_set())                     # a start that comes from anywhere waits for it, as after an idle close
        right_behind("as its process ends")
        time.sleep(0.15)                                      # the process takes its time
        return close(self, *a, **k)

    def starts(self, *a, **k):
        early.extend(p.session_id for p in room.procs if p is not self and not p.over())
        return start(self, *a, **k)
    monkeypatch.setattr(RoomProcess, "close", ends)
    monkeypatch.setattr(RoomProcess, "start", starts)
    room = room_in(long, chan=(chan := Lost()))
    say(long, room, "1", "hello")
    until(lambda: asked and state(long, "2") in ("answered", "failed"))
    wait_idle(room)
    assert (state(long, "1"), state(long, "2"), early) == ("failed", "answered", []) and chan.replies[-1] == "echo: and this?"
    assert shut == [False] and room.exited.is_set() and room.rp.alive()


def test_what_a_turn_left_outlives_a_restart_waiting_or_cut_and_starts_ahead_of_the_line(long, tmp_path, paced, gate):
    """Its row was written before the turn's reply went out. A restart while it waits for its copy: the next start asks it again, ahead of
    the report in line, which goes along with it. One that cuts it: both are taken up at once, on their own session, told what was cut."""
    room = room_in(long)
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    (folder := tmp_path / "workers" / "aaaa01").mkdir(parents=True)
    (folder / "REPORT.md").write_text("Built\n")             # a finished worker whose report no turn has told yet
    long.ledger.worker_add(id="aaaa01", room=ROOM, account="one", unit="u", staging=str(folder), started=time.time(), cap=600,
                           report=str(folder / "REPORT.md"), tasks=str(folder / "TASKS.md"))
    long.ledger.worker_set("aaaa01", finished=time.time(), exit="done", exit_detail="success", result="ok", relay="waiting")
    long.ledger.inbound_add("relay-aaaa01", ROOM, "worker", "yerk", 9)
    own(long, "note-1", "STEPS:162000,3000,4000 TELL:0 the job")
    until(lambda: room.handed)
    paced()
    pumping(long, lambda: rest(long) == ["received"] and room.fork is not None)
    wait_idle(room)
    room.shutdown()
    gate.set()
    again, room = restarted(long, tmp_path, chan := Talk())
    asyncio.run(again.workers.reattach())
    assert room.busy or [m.id.split("-")[0] for m in again.workers.waiting[ROOM]] == ["go", "relay"]
    pumping(again, lambda: room.rp and size_of(tmp_path, room) == SMALL + 3000 and room.card.rows)     # its first step runs, on the small one
    assert state(again, "relay-aaaa01") == "running"
    live, began = room.rp.session_id, len(again.sent)
    room.shutdown()
    wait_idle(room)
    third, room = restarted(again, tmp_path, chan := Talk())
    assert room.context == SMALL + 3000
    room.copy_first_at = 0.1                                  # even were it a big session: one that was cut never waits
    asyncio.run(third.workers.reattach())
    assert room.busy or len(third.sent) > began               # started there, and on a slow machine over by now: no loop runs to start it later
    until(lambda: len(third.sent) > began)
    assert GOES_ON in third.sent[began] and third.sent[began].count("your reply to this was cut by a restart") == 1
    assert third.sent[began].index(GOES_ON) < third.sent[began].index("[worker aaaa01 finished]") < third.sent[began].index("your reply to this was cut")
    paced(9)
    pumping(third, lambda: state(third, "relay-aaaa01") == "answered")
    wait_idle(room)
    assert rest(third) == ["answered"] and [m.partition("-")[0] for m in turns(third, "ok")[-1][0].split(",")] == ["go", "relay"]
    ran = [r["session_id"] for r in third.ledger.rows(20) if (r["inbound"] or "").startswith("go-") and r["outcome"] == "ok"]
    assert ran == [live] and state(third, "relay-aaaa01") == "answered" and third.ledger.worker_get("aaaa01")["relay"] == "relayed"


def aged(y, *mids):
    """The rows of `mids` as if each came a minute after the one before it."""
    for n, mid in enumerate(mids):
        y.ledger.inbound_set(mid, received=1_700_000_000.0 + 60 * n)


def test_what_a_turn_that_went_on_leaves_waits_behind_those_in_line_and_ahead_of_those_that_came_later(long):
    """A room whose work has no end: ahead of the line every time, what each long turn left kept its reports and notes waiting for good (live: eleven hours)."""
    room = room_in(long)
    say(long, room, "1", "CONTEXT:490000 hello")
    wait_idle(room)
    own(long, "note-1", "STEPS:162000,530000,530000,3000 TELL:0 the job")
    own(long, "relay-aaaa01", "TELL:20 a report")
    own(long, "watch-1", "TELL:30 found")
    pumping(long, lambda: len(rest(long)) == 2)
    own(long, "note-2", "TELL:40 later")
    pumping(long, lambda: state(long, "note-2") == "answered")
    pumping(long, lambda: rest(long) == ["answered"] * 3)
    wait_idle(room)
    assert [t[0].partition("-")[0] for t in turns(long, "ok")] == ["1", "note", "go", "relay", "watch", "go", "note", "go"]
    said = [x for x in long.sent if GOES_ON in x]            # the first goes on at once; the others say which turn they mean
    assert [words.GO_ON in x for x in said] == [True, False, False]
    assert all(re.search(r" The turn meant here is the one that ended at \d\d:\d\d: others that were waiting ran since\.\]$", x) for x in said[1:])


def test_its_place_is_the_same_after_a_restart_and_one_the_restart_cut_goes_first(long, tmp_path, gate):
    room = room_in(long)
    say(long, room, "1", "hello")
    wait_idle(room)
    for mid, kind in (("note-1", "note"), ("go-on-aaaaaaaaaaaa", "go-on"), ("watch-1", "watch")):
        long.ledger.inbound_add(mid, ROOM, kind, "yerk", 9, audience="owner" if kind == "go-on" else "")
    aged(long, "note-1", "go-on-aaaaaaaaaaaa", "watch-1")
    long.ledger.inbound_set("go-on-aaaaaaaaaaaa", note="left by a turn that itself went on")
    room.shutdown()
    again, room = restarted(long, tmp_path)
    room.idle_reason = lambda *a, **k: "a turn runs"         # the line alone is looked at
    asyncio.run(again.workers.reattach())
    assert not again.workers.waiting.get(ROOM), "it waits for the notes and findings to be back in line"
    own(again, "note-1", "TELL:10 told again")
    own(again, "watch-1", "TELL:10 told again")
    asyncio.run(again.workers.go_on_left())
    asyncio.run(again.workers.go_on_left())                  # in line once, however often it is looked for
    line = again.workers.waiting[ROOM]
    assert [m.id for m in line] == ["go-on-aaaaaaaaaaaa", "note-1", "watch-1"] and line[0].late
    again.workers.in_place(line)
    assert [m.id for m in line] == ["note-1", "go-on-aaaaaaaaaaaa", "watch-1"]
    again.workers.in_place(line)
    assert [m.id for m in line] == ["note-1", "go-on-aaaaaaaaaaaa", "watch-1"]
    again.ledger.inbound_set("go-on-aaaaaaaaaaaa", cut_turn="0123456789ab")
    third, room = restarted(again, tmp_path)
    room.idle_reason = lambda *a, **k: "a turn runs"
    asyncio.run(third.workers.reattach())
    assert [m.id for m in third.workers.waiting[ROOM]] == ["go-on-aaaaaaaaaaaa"]       # begun: it is taken up at once, as any turn a restart cut


def test_what_waits_behind_the_line_is_asked_again_after_the_notes_and_findings():
    """Yerkd's own order after a restart: the reports, then the notes and findings, then what a turn that itself went on left."""
    hooks = re.findall(r"dc\.after_recover\.append\(self\.(\w+\.\w+)\)", inspect.getsource(Yerkd))
    assert [x for x in hooks if x.endswith((".reattach", ".go_on_left"))] == ["workers.reattach", "jobs.reattach", "workers.go_on_left"]


def test_without_the_setting_a_long_turn_runs_on_and_nothing_is_written_into_it(y, tmp_path, caplog):
    """Both settings at their default: the lines to Claude Code and to the log are the ones there were. Green before this change too."""
    room = y.add_room(ROOM, chan := Talk())
    assert y.budgets["session"].get("handover_at", 0) == 0
    with caplog.at_level(logging.INFO):
        say(y, room, "1", "CONTEXT:600000 hello")
        wait_idle(room)
        own(y, "note-1", "STEPS:60000,100000 TELL:0 the job")
        pumping(y, lambda: state(y, "note-1") == "answered")
        wait_idle(room)
    assert y.sent == ["CONTEXT:600000 hello", "STEPS:60000,100000 TELL:0 the job"] and chan.replies[1:] == ["did 1 2"]
    assert [m for m in caplog.messages if m.startswith((f"room {ROOM}:", "harness"))] == [f"harness turn note-1 asked in {ROOM}"]
    assert turns(y) == [("1", "ok", 600000), ("note-1", "ok", 760000)] and [r["note"] for r in y.ledger.rows(5)] == [None, None]
