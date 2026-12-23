"""Checks what keeps a busy room's session from being compacted with the room held once its single turns have grown long: a turn nobody
waits for (Yerk AI's own: a note, a watch's finding, a worker's report) starts only once a copy of a big session was compacted and
taken ([session] copy_first_at), so it runs on the small session. Seen live: four times in 28 hours one turn, or ten small ones on
end, took a session of 1,000,000 across the copy's whole band, and a message then waited up to 75 s behind the compaction. The cases are
played on their real sizes with a stand-in Claude Code that keeps each session's size (tests/fake_claude.py, STEPS and TELL), so the
same turn ends big or small by the session it ran on. Without the setting the room is as it was."""
import logging
import re
import threading
import time

import pytest
from test_idle_compact import FAKE, ROOM, Chan, bound, compactions, say, until, wait_idle

from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess
from yerk_ai.room import Inbound

SMALL = 131445                   # what a compaction leaves of that room's session (its rows: 129,548 to 139,938)
# the ten turns that had lined up behind the long one, by what each added to the session it ran on
TEN = {"watch-1": 3729, "watch-2": 3444, "watch-3": 4084, "relay-aaaa01": 6286, "relay-aaaa02": 6915, "relay-aaaa03": 5913,
       "relay-aaaa04": 6785, "watch-4": 13677, "relay-aaaa05": 6241, "relay-aaaa06": 6221}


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
    yield d
    end = time.time() + 10                                    # a copy still compacting as a test ends says so in the log of no other
    for x in [x for x in threading.enumerate() if x.name.startswith(("room-", "compact-", "precompact-"))]:
        x.join(max(end - time.time(), 0))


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
    return y.add_room(ROOM, chan if chan is not None else Chan())


def own(y, mid, text, **k):
    """A turn of Yerk AI's own, as jobs.tell and workers.relay ask one: its row, then the line of harness turns."""
    y.ledger.inbound_add(mid, ROOM, {"relay": "worker"}.get(kind := mid.partition("-")[0], kind), "yerk", len(text))
    y.workers.ask(ROOM, Inbound(mid, "yerk", text, cap=1500, alone=True, **k))


def look(y, n=3):
    """The pump's loop looks at the room `n` times (its 5 s cut short); submit is in the same call, so what it starts has started."""
    for _ in range(n):
        y.workers.pump(ROOM)


def pumping(y, test, timeout=10):
    end = time.time() + timeout
    while not test() and time.time() < end:
        y.workers.pump(ROOM)
        time.sleep(0.02)
    assert test()


def state(y, mid):
    return y.ledger.inbound_get(mid)["state"]


def turns(y, *kinds):
    """Each turn's row in order: its messages, how it ended, the session's size then."""
    return [(r["inbound"], r["outcome"], r["context"]) for r in sorted(y.ledger.rows(100), key=lambda r: (r["ended"], r["id"]))
            if not kinds or r["outcome"] in kinds]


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
    room = room_in(y, chan=(chan := Chan()))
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
    assert turns(y)[2:] == [(None, "compacted", SMALL), *((m, "ok", small := small + n) for m, n in TEN.items())]
    assert turns(y)[:2] == [("1", "ok", 878889), ("2", "ok", 880089)]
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
    assert turns(y) == [("1", "ok", before), (None, "compacted", SMALL), (mid, "ok", SMALL + sum(steps))]
    assert room.rp.session_id == bound(tmp_path) != live and compactions(tmp_path) == 1 and not held(caplog)
    assert lines(caplog, f"room {ROOM}: a turn of Yerk AI's own is next at {before} of its 1000000 tokens, {967000 - before} under Claude "
                         "Code's line, compacting a copy")


def test_a_persons_message_while_the_copy_made_first_compacts_runs_at_once_and_the_turn_comes_after_it(y, tmp_path, gate, caplog):
    room = room_in(y, chan=(chan := Chan()))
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
    """The compaction leaves the session at the share or over it: the turn that waited starts on it, and so does the next one that
    comes before a turn grew it."""
    monkeypatch.setenv("FAKE_CLAUDE_POST", "600000")
    room = room_in(y)
    with caplog.at_level(logging.INFO):
        say(y, room, "1", "CONTEXT:700000 hello")
        wait_idle(room)
        own(y, "note-1", "TELL:300 the job")
        pumping(y, lambda: state(y, "note-1") == "answered")
        wait_idle(room)
    assert turns(y) == [("1", "ok", 700000), (None, "compacted", 600000), ("note-1", "ok", 600300)] and compactions(tmp_path) == 1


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
        assert lines(caplog, "is dropped after") and lines(caplog, "starts on the live session: the copy failed or was dropped")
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


def test_a_turn_taken_up_again_after_a_restart_never_waits_nor_does_what_stands_ahead_of_it(y, gate):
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
        assert room.busy                                      # started as it was asked
        until(lambda: state(y, mid) == "answered")            # noqa: B023
        wait_idle(room)
    assert room.fork is not None and room.rp.session_id == live and room.context == 820003
    own(y, "watch-2", "TELL:5 found")
    look(y)
    assert state(y, "watch-2") == "received" and not room.busy    # one never begun waits,
    y.ledger.inbound_add("note-2", ROOM, "note", "yerk", 9)
    y.ledger.inbound_set("note-2", state="running", cut_turn="0123456789ab")
    own(y, "note-2", "TELL:6 on with it")                     # until one that began stands in line behind it: both go, in order
    assert room.busy
    pumping(y, lambda: state(y, "note-2") == "answered")
    wait_idle(room)
    assert [t[0] for t in turns(y)][-2:] == ["watch-2", "note-2"] and room.rp.session_id == live and room.fork is not None


def test_the_share_is_read_as_the_idle_compactions_is_and_under_it_or_at_none_nothing_waits(y, gate):
    """budgets.toml [session], a room's own over it; the install's default is 0, off. Under the share the turns run as before."""
    assert y.budgets["session"].get("copy_first_at") == 0 and "copy_first_at" not in y.room_confs[ROOM]
    y.budgets["session"]["copy_first_at"] = 0.6
    room = y.add_room(ROOM, Chan())
    assert room.copy_first_at == 0.6
    room = room_in(y, 0.9)                                    # the room's own: 900,000 of its 1,000,000
    assert room.copy_first_at == 0.9
    say(y, room, "1", "CONTEXT:820000 the long job")
    wait_idle(room)
    until(lambda: room.fork is not None)
    own(y, "watch-1", "TELL:100 found")
    assert room.busy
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
        until(lambda: room.fork is not None)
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
