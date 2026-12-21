"""A damaged .claude.json that Claude Code 2.1.348 and later put back from its backup (account_env sets
CLAUDE_CODE_RESTORE_CONFIG_FROM_BACKUP) is said, never silent: the turn whose process wrote the restore line on its stderr has
it as its row's note, whatever the turn's outcome, and the machine room one line of its own by the jobs' alert route, never a
room with people; each restore one line, none folded into another. Every room, account and folder here is made up."""
import shutil
import time
from pathlib import Path

import pytest
from test_jobs import Rec

from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE, table
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, RoomSpec
from yerk_ai.ledger import COMPACTED_IN_TURN, Ledger
from yerk_ai.lifted.classify import FailureTable
from yerk_ai.room import Inbound

FAKE = Path(__file__).with_name("fake_claude.py")
PUT_BACK = "Claude Code put back account loft's settings file from a backup"
ON_BACKUP = "Claude Code couldn't put back account loft's settings file and ran on a backup"


def restored(cfg):
    return f"Restored {cfg}/.claude.json from {cfg}/backups/.claude.json.backup.1"


def not_restored(cfg):
    return f"Claude Code couldn't restore {cfg}/.claude.json, so this run uses a backup"


@pytest.fixture
def den(tmp_path, monkeypatch):
    """A daemon on a copy of the example layer: its owner room example-room and a machine room on one recording channel, the
    stand-in Claude Code on one made-up account, loft; the room shut after the test's last check."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    priv, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, priv)
    state.mkdir()
    y = Yerkd(priv, state, only_account=Account("loft", tmp_path / "cfg-loft"))
    chan = Rec()
    y.room_confs["machine"] = {"role": "machine", "model": "m"}
    y.channels["machine"] = chan
    room = y.add_room("example-room", chan)
    yield y, room, chan, tmp_path / "cfg-loft"
    room.shutdown()


def turn(y, room, mid, text):
    """One message from the owner, read to its end: its turn's row and its inbound row."""
    y.ledger.inbound_add(mid, room.name, "c", "owner", len(text))
    room.submit(Inbound(mid, "owner", text))
    end = time.time() + 20
    while (room.busy or room.queue or not (y.ledger.inbound_get(mid) or {}).get("answered")) and time.time() < end:
        time.sleep(0.02)
    rows = y.ledger._select("SELECT * FROM turns WHERE room = ? ORDER BY id", (room.name,))
    return rows[-1], y.ledger.inbound_get(mid)


@pytest.mark.parametrize("line, said", [(restored, PUT_BACK), (not_restored, ON_BACKUP)], ids=["put_back", "on_backup"])
def test_a_restore_line_on_stderr_is_the_ok_turns_note_and_one_line_in_the_machine_room_once(den, monkeypatch, line, said):
    """T2 (put_back) and T3 (on_backup): the start prints the line, then answers; the turn is ok and answered, its row has the
    line in Yerk's words, the machine room has it once and the room never; the process's next turn, no new restore, has neither."""
    y, room, chan, cfg = den
    monkeypatch.setenv("FAKE_CLAUDE_STDERR", line(cfg))
    row, inbound = turn(y, room, "m1", "hello")
    assert (row["outcome"], row["note"]) == ("ok", said)
    assert inbound["answered"] and inbound["turn_id"] == row["id"] and [ids for _, ids in chan.replies] == [["m1"]]
    assert chan.notified == [("machine", said)]
    row, inbound = turn(y, room, "m2", "and again")         # the same process: its start's line was said once, at its first row
    assert (row["outcome"], row["note"], bool(inbound["answered"])) == ("ok", None, True)
    assert chan.notified == [("machine", said)] and [ids for _, ids in chan.replies] == [["m1"], ["m2"]]


def test_a_turn_whose_stderr_holds_neither_line_has_no_note_and_says_nothing(den, monkeypatch):
    """T4: a stderr line of another kind, a warning that names the file, is no restore: no note, no line anywhere."""
    y, room, chan, cfg = den
    monkeypatch.setenv("FAKE_CLAUDE_STDERR", f"Warning: {cfg}/.claude.json was written by a newer version; restored nothing from it")
    row, inbound = turn(y, room, "m1", "hello")
    assert (row["outcome"], row["note"], bool(inbound["answered"])) == ("ok", None, True)
    assert chan.notified == [] and [ids for _, ids in chan.replies] == [["m1"]]


def test_a_failed_turn_still_has_the_restore_as_its_note_and_the_line_after_a_kept_note(tmp_path, monkeypatch):
    """Whatever the turn's outcome: a turn that fails (a usage limit) after a start that put the file back has the line as its
    note, after the room's own note when it gives one, and one line each, each restore its own; the compaction count still
    counts a turn that compacted."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    cfg, ledger, told = tmp_path / "cfg-loft", Ledger(tmp_path / "ledger.sqlite"), []
    monkeypatch.setenv("FAKE_CLAUDE_FAIL_DIRS", str(cfg))
    rows = []
    for n, line in enumerate((restored, not_restored)):
        monkeypatch.setenv("FAKE_CLAUDE_STDERR", line(cfg))
        rp = RoomProcess(RoomSpec(room="den", model="m", cwd=tmp_path, tools=["Read"]), Account("loft", cfg), tmp_path,
                         ledger=ledger, failures=FailureTable.load(table("failures.toml")), told=lambda room, text: told.append((room, text)))
        rp.start()
        try:
            t = rp.read_turn(rp.send(f"hello {n}"), 20, record=False)
            rows.append((t.outcome, rp.record(t, note=COMPACTED_IN_TURN if n else None)))
        finally:
            rp.close()
    got = {r["id"]: r for r in ledger._select("SELECT id, outcome, note FROM turns ORDER BY id", ())}
    assert [(o, got[i]["outcome"], got[i]["note"]) for o, i in rows] == [
        ("error", "error", PUT_BACK), ("error", "error", f"{COMPACTED_IN_TURN}; {ON_BACKUP}")]
    assert told == [("den", PUT_BACK), ("den", ON_BACKUP)]
    assert ledger.compactions(0) == {"den": 1}
