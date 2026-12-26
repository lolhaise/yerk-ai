"""A turn whose Claude Code process ends keeps how it ended: its row's note says the exit code, or the signal by its name, read
from the process itself; one that has not ended a short wait after its stream did says so. A turn whose process ended while
yerkd itself was stopping is a cut, never a failure: no class, no action, its note says so, and its message runs again at the
next start as before. Every room, account and folder here is made up."""
import asyncio
from pathlib import Path

import pytest
from test_discord import ROOM_CH, Msg
from test_restart_at_once import HEAD, ROOM, Box, seen, state_of

from yerk_ai import engine
from yerk_ai.accounts import Account
from yerk_ai.config import table
from yerk_ai.engine import RoomProcess, RoomSpec
from yerk_ai.ledger import COMPACTED_IN_TURN, Ledger
from yerk_ai.lifted.classify import FailureTable

FAKE = Path(__file__).with_name("fake_claude.py")
PUT_BACK = "Claude Code put back account loft's settings file from a backup"


@pytest.fixture
def proc(tmp_path, monkeypatch):
    """A room's process on the stand-in Claude Code, its rows in a ledger of its own; each closed after the test."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    ledger, made = Ledger(tmp_path / "ledger.sqlite"), []

    def make():
        rp = RoomProcess(RoomSpec(room="den", model="m", cwd=tmp_path, tools=["Read"]), Account("loft", tmp_path / "cfg-loft"),
                         tmp_path, ledger=ledger, failures=FailureTable.load(table("failures.toml")))
        made.append(rp)
        rp.start()
        return rp
    yield make
    for rp in made:
        rp.close()


def row_of(rp, turn_id):
    return rp.ledger._first("SELECT outcome, failure, action, source, note FROM turns WHERE id = ?", (turn_id,))


def test_t1_a_process_that_exits_with_code_3_mid_turn_is_exited_fatal_and_stop_with_its_code_in_the_note(proc):
    rp = proc()
    turn = rp.read_turn(rp.send("EXIT:3 the plan for the week"), 20, record=False)
    assert (turn.outcome, turn.accepted != [], turn.text) == ("exited", True, "")          # mid-turn: written, taken, nothing said
    assert dict(row_of(rp, rp.record(turn))) == {"outcome": "exited", "failure": "fatal", "action": "stop", "source": "none",
                                                 "note": "exited: code 3"}


def test_t2_a_process_killed_by_sigkill_mid_turn_has_the_signal_by_its_name_never_a_negative_code(proc):
    rp = proc()
    turn = rp.read_turn(rp.send("KILL:SIGKILL the plan for the week"), 20, record=False)
    assert dict(row_of(rp, rp.record(turn))) == {"outcome": "exited", "failure": "fatal", "action": "stop", "source": "none",
                                                 "note": "exited: signal SIGKILL"}


def test_t4_an_ok_turn_has_no_exit_note(proc):
    rp = proc()
    turn = rp.read_turn(rp.send("the plan for the week"), 20, record=False)
    assert dict(row_of(rp, rp.record(turn))) == {"outcome": "ok", "failure": None, "action": None, "source": None, "note": None}


def test_a_stream_that_ends_while_its_process_stays_up_says_still_running_and_nothing_else_changes(proc, monkeypatch):
    monkeypatch.setattr(engine, "EXIT_WAIT", 0.2)               # the short wait, shorter: the stand-in stays up until its stdin closes
    rp = proc()
    turn = rp.read_turn(rp.send("CLOSE_STDOUT the plan for the week"), 20, record=False)
    assert not rp.over() and dict(row_of(rp, rp.record(turn))) == {"outcome": "exited", "failure": "fatal", "action": "stop",
                                                                   "source": "none", "note": "exited: still running"}


def test_the_exit_comes_after_the_rooms_own_note_and_before_a_restore_line_each_joined_by_a_semicolon(proc, monkeypatch, tmp_path):
    cfg = tmp_path / "cfg-loft"
    monkeypatch.setenv("FAKE_CLAUDE_STDERR", f"Restored {cfg}/.claude.json from {cfg}/backups/.claude.json.backup.1")
    rp = proc()
    turn = rp.read_turn(rp.send("EXIT:3 the plan for the week"), 20, record=False)
    assert row_of(rp, rp.record(turn, note=COMPACTED_IN_TURN))["note"] == f"{COMPACTED_IN_TURN}; exited: code 3; {PUT_BACK}"
    assert rp.ledger.compactions(0) == {"den": 1}                # still counted by the room card's broom


def test_t3_a_turn_yerkds_own_stop_ends_is_a_cut_with_no_failure_and_its_message_runs_again_after_the_restart(tmp_path, monkeypatch):
    """The daemon whole: SIGTERM taken by its own road (Yerkd.until_stopped) while a turn runs. The turn's row is a cut, its
    note says so beside the exit, no class and no action; its message stays open and marked; the next daemon on the same state
    runs it again, the line on what was cut ahead of it, and answers it once."""
    box = Box(tmp_path, monkeypatch)
    ch = box.chans[ROOM_CH]

    async def go():
        async with box.up() as (y, dc):
            await box.hear(dc, ROOM_CH, 101, "HANG the plan for the week")
            room = y.rooms[ROOM]
            await seen(lambda: room.reading and len(room.inflight) == 1)
            key = room.turn_key
            await box.stop(y)
            await seen(lambda: y.ledger._first("SELECT id FROM turns WHERE turn_key = ?", (key,)) is not None)
            cut = dict(y.ledger._first("SELECT outcome, failure, action, source, note FROM turns WHERE turn_key = ?", (key,)))
            assert state_of(y.ledger, "101") == [("running", 0, key, 0)]
        ch.old[101] = Msg(ch, 101, "the plan for the week")              # it would hang again
        async with box.up() as (y, dc):
            room = y.rooms[ROOM]
            await seen(lambda: y.ledger.inbound_get("101")["state"] == "answered" and not room.busy)
            return cut, state_of(y.ledger, "101"), [(t["outcome"], t["failure"]) for t in reversed(y.ledger.rows(50, "turns"))]
    cut, after, turns = asyncio.run(go())
    assert cut == {"outcome": "cut", "failure": None, "action": None, "source": None,
                   "note": "cut by yerkd's stop; exited: signal SIGTERM"}
    assert turns == [("cut", None), ("ok", None)] and [x[:3] for x in after] == [("answered", 1, None)]
    assert box.said()[-1].startswith(f"the plan for the week\n{HEAD}")
    assert [m.content for m in ch.sent if m.content.startswith("echo: the plan for the week")] != []
