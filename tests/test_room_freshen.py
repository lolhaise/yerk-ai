"""`yerk room freshen ROOM` and its way back: a running room goes on, on the start built today, at its next compaction.

A session keeps the start it began with (engine.kept_start). Asked for one room, the room's next compacted copy is taken as any
copy is, the same session with everything its compaction kept, but its kept start is let go, so its next process takes today's
(Room._today); a room owed more changed lessons than a message carries goes on so by itself (tests/test_todays_lessons.py). The old
session stays on disk and `--back` goes back to it. The stand-in writes a copy's transcript from fixtures/copy-rows.jsonl (real
keys and order, every text made up) when FAKE_CLAUDE_TRANSCRIPT names it."""
import asyncio
import fcntl
import json
import logging
import shutil
import threading
import time
from pathlib import Path

import pytest

from fake_channel import Guarded
from yerk_ai import cli, context, retention, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import KEEP_STARTS, RoomProcess, SessionLock, SessionTable, kept_start
from yerk_ai.room import MOVE_RETRY_S, MOVE_TRIES, REFUSAL_RECAP, RESERVE, TAIL_HEAD, Inbound, Room

FAKE = Path(__file__).with_name("fake_claude.py")
ROWS = Path(__file__).with_name("fixtures") / "copy-rows.jsonl"
ROOM = "example-room"
IDLE = 26 * 60
PACK = "[recall pack] Filed items, newest first:\n- a line filed for the move"
DAY = 86400
OLD = "a start built long ago, its recall pack in it\n"
NOW, LATER, COPYING = (f"{words.FRESHEN_OWED.format(n=0, s='s')}\n{x}" for x in (words.FRESHEN_NOW, words.FRESHEN_LATER, words.FRESHEN_COPYING))


class Chan(Guarded):
    def __init__(self):
        self.replies = []

    def open_card(self, room, text, kind="turn"):
        pass

    def taken(self, room, message_id):
        pass

    def waiting(self, room, message_id):
        pass

    def unwait(self, room, message_id):
        pass

    def progress(self, room, text):
        pass

    def reply(self, room, text, inbound, card=None, key=None):
        self.replies.append(text)
        return [f"m{len(self.replies)}"]

    def notice(self, room, text, inbound, card=None, key=None):
        self.replies.append(text)
        return ["n1"]


def daemon(tmp_path: Path) -> Yerkd:
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.budgets["session"]["precompact_within"] = 0       # no copy of its own: only the one the command asks for
    return d


@pytest.fixture
def y(tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    monkeypatch.setenv("FAKE_CLAUDE_TRANSCRIPT", str(ROWS))
    return daemon(tmp_path)


def say(y, room, mid, text):
    y.ledger.inbound_add(mid, ROOM, "console", "owner", len(text))
    return room.submit(Inbound(mid, "owner", text))


def until(test, timeout=15):
    end = time.time() + timeout
    while not test() and time.time() < end:
        time.sleep(0.02)
    assert test()


def wait_idle(room, timeout=20):
    until(lambda: not (room.busy or room.queue), timeout)


def bound(tmp_path):
    return (SessionTable(tmp_path / "sessions.json").get(ROOM) or {}).get("session_id")


def folder(tmp_path):
    return tmp_path / "rooms" / ROOM


def old_start(tmp_path, sid):
    """Session `sid`'s kept start made one with the pack in it, as every start was before the pack moved to the first message."""
    kept = folder(tmp_path) / "starts" / f"{sid}.md"
    kept.write_text(OLD)
    held = json.loads(kept.with_suffix(".json").read_text())
    kept.with_suffix(".json").write_text(json.dumps({**held, "sizes": {**held.get("sizes", {}), "recall_pack": 12}}))


def old_room(y, tmp_path, chan=None):
    """A room whose bound session answered once and began on an old start."""
    room = y.add_room(ROOM, chan or Chan())
    room.pack = lambda: PACK
    say(y, room, "1", "hello")
    wait_idle(room)
    old_start(tmp_path, room.rp.session_id)
    return room


def moves(y):
    """The rows of the takes that went on, on today's start."""
    return [r for r in y.ledger.rows(30) if str(r["note"] or "").startswith("copy moved:")]


def moved_now(y, tmp_path, room):
    """freshen asked of a quiet room: its copy compacts, is taken and goes on, on today's start. The record of the way back."""
    n = len(moves(y))
    assert room.freshen() == (True, NOW)
    until(lambda: len(moves(y)) > n and room.exited.is_set())     # the row and the copy's end come after the take
    settled(room)
    return record(tmp_path)


def record(tmp_path):
    return json.loads((folder(tmp_path) / "moved.json").read_text())


def settled(room):
    """Nothing runs, waits or is half taken: read under the room's lock, since a copy's last step clears `fork` and writes the
    move's record in one hold of it."""
    def quiet():
        with room.lock:
            return room.fork is None and room.ready is None and not room.busy
    until(quiet)


def started_on(tmp_path):
    """The start the room's newest process was launched on: its file's text, and that the same is kept for the bound session."""
    text = (folder(tmp_path) / "context.md").read_text()
    assert (folder(tmp_path) / "starts" / f"{bound(tmp_path)}.md").read_text() == text
    return text


def argvs(tmp_path):
    return [json.loads(x)["argv"] for x in (tmp_path / "argv.jsonl").read_text().splitlines()]


def mode(path: Path) -> int:
    return path.stat().st_mode & 0o777


def reap(y, room, idle=0.0):
    room.last_active = time.time() - idle

    async def passes():
        ended, two = [], asyncio.Event()

        async def counted():
            ended.append(1)
            if len(ended) >= 2:
                two.set()
        y.workers.reconcile = counted
        task = asyncio.create_task(y.reap(0.01))
        await asyncio.wait_for(two.wait(), 30)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    asyncio.run(passes())


@pytest.fixture
def gate(monkeypatch):
    """The copy's /compact held until the test opens the gate."""
    opened, real = threading.Event(), RoomProcess.read_turn

    def read_turn(self, *a, **k):
        t = real(self, *a, **k)
        if self.fork_of:
            opened.wait(20)
        return t
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)
    yield opened
    opened.set()


def forks(tmp_path):
    return [json.loads(x)["argv"] for x in (tmp_path / "argv.jsonl").read_text().splitlines() if "--fork-session" in x]


# the readers, pure

def test_moved_and_carried_read_what_was_written(tmp_path):
    folder(tmp_path).mkdir(parents=True)
    assert context.moved(tmp_path, ROOM) == {}
    rec = {"from": "a", "to": "b", "at": 1000.0}

    def write(table="b", **more):
        (tmp_path / "sessions.json").write_text(json.dumps({ROOM: {"session_id": table}}))
        (folder(tmp_path) / "moved.json").write_text(json.dumps({**rec, **more}))
    write()
    assert context.moved(tmp_path, ROOM, now=1000.0 + 90 * DAY)["stands"]                      # no process on the new start yet: it stands
    write(since=2000.0)
    assert context.moved(tmp_path, ROOM, now=2000.0 + 14 * DAY - 1)["stands"]
    assert not context.moved(tmp_path, ROOM, now=2000.0 + 14 * DAY)["stands"]
    write(back=1001.0)
    assert not context.moved(tmp_path, ROOM, now=1002.0)["stands"] and context.moved(tmp_path, ROOM)["back"] == 1001.0
    write(table="a")
    assert context.moved(tmp_path, ROOM) == {}                                                  # died before it bound the copy: no move
    write(table="a", since=2000.0)
    assert context.moved(tmp_path, ROOM, now=2001.0)["stands"]                                  # its way back died halfway: to be asked again
    write(table="a", back=1001.0)
    assert context.moved(tmp_path, ROOM)["back"] == 1001.0                                      # gone back: bound to it again
    (folder(tmp_path) / "moved.json").write_text("[]")
    assert context.moved(tmp_path, ROOM) == {}
    text = "[recall pack] a made-up pack"
    path = tmp_path / "session.jsonl"
    path.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": f"a tail\n\n{text}\n\nthe message"}}) + "\n"
                    + json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "a reply"}]}}) + "\n")
    assert context.carried(path, text) and not context.carried(path, "nothing like it")
    assert not context.carried(None, text) and not context.carried(path, "")
    assert not context.carried(path, "a reply")             # an assistant row's text is no message the room wrote


def test_carried_wants_the_whole_text_never_its_first_characters_alone(tmp_path):
    text = "[recall pack] Filed items, newest first:\n- a made-up line that every pack of this room opens with\n- and the line only this one holds"
    row = lambda said: json.dumps({"type": "user", "message": {"role": "user", "content": said}}) + "\n"      # noqa: E731
    path = tmp_path / "session.jsonl"
    path.write_text(row(text[:80] + "\n- a line of an older pack"))                                    # the same opening, another pack
    assert len(text) > 80 and not context.carried(path, text)
    path.write_text(row(text[:80] + "\n- a line of an older pack") + row("a seed\n\n" + text + "\n\nthe message"))
    assert context.carried(path, text)


def test_carried_is_false_and_never_raises_on_a_row_in_a_shape_it_does_not_know(tmp_path):
    text = "[recall pack] Filed items, newest first:\n- a made-up line of a pack that a session's first message carried"
    path = tmp_path / "session.jsonl"
    path.write_text(json.dumps({"type": "user", "message": text}) + "\n")       # its message a string, not an object
    assert not context.carried(path, text)
    path.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
    assert context.carried(path, text)


# the command

def test_the_asks_numbers_are_the_decisions_three_copies_ten_minutes_apart():
    assert (MOVE_TRIES, MOVE_RETRY_S) == (3, 600)           # as decided: a fourth forced copy, or two closer together, is a new decision


def test_each_refusal_says_why_and_writes_no_mark(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    assert room.freshen() == (False, words.FRESHEN_NONE)
    say(y, room, "1", "hello")
    wait_idle(room)
    assert room.freshen() == (False, words.FRESHEN_TODAY)             # nothing changed since its start, and no pack in it
    old_start(tmp_path, room.rp.session_id)
    room.renew()
    assert room.freshen() == (False, words.FRESHEN_NEW)
    (folder(tmp_path) / "fresh-next").unlink()
    room.fresh_next = None
    assert not (folder(tmp_path) / "freshen").exists()
    out = asyncio.run(y.room_freshen("no-such-room"))
    assert out == {"ok": False, "line": words.FRESHEN_NO_ROOM.format(room="no-such-room")}
    room.rp.close()


def test_the_mark_is_private_and_a_second_ask_is_told_it_was_asked(y, tmp_path, gate):
    room = old_room(y, tmp_path)
    ok, line = room.freshen()
    mark = folder(tmp_path) / "freshen"
    assert ok and line == NOW and mode(mark) == 0o600 and abs(json.loads(mark.read_text())["asked"] - time.time()) < 30
    assert room.freshen() == (False, words.FRESHEN_ASKED)
    assert asyncio.run(y.room_freshen(ROOM))["line"] == words.FRESHEN_ASKED
    gate.set()
    until(lambda: moves(y) and room.exited.is_set())
    assert room.freshen() == (False, words.FRESHEN_TODAY)


def test_a_quiet_room_copies_at_once_whatever_its_size(y, tmp_path):
    room = old_room(y, tmp_path)
    assert room.context < room.compact_at * room.window       # far under the idle compaction's line
    moved_now(y, tmp_path, room)
    assert len(forks(tmp_path)) == 1


def test_a_busy_room_copies_as_its_turn_ends(y, tmp_path, end_turn):
    room = old_room(y, tmp_path)
    say(y, room, "2", "SLOW a turn that runs")
    until(lambda: room.reading)
    assert room.freshen() == (True, LATER) and room.fork is None and not forks(tmp_path)
    end_turn()
    until(lambda: moves(y))
    assert len(forks(tmp_path)) == 1


def test_a_copy_compacting_when_it_is_asked_is_the_one_that_goes_on_so(y, tmp_path, gate):
    room = old_room(y, tmp_path)
    with room.lock:
        room._fork_off("a turn ended")
    assert room.freshen() == (True, COPYING)
    gate.set()
    until(lambda: moves(y) and room.exited.is_set())
    assert len(forks(tmp_path)) == 1 and not (folder(tmp_path) / "freshen").exists()


def test_the_mark_survives_a_restart_and_the_reaper_copies_a_marked_room_only(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    monkeypatch.setattr(Room, "idle_compact", lambda self, now=None, asked=False: False)   # the ask lands, no copy yet
    assert room.freshen() == (True, LATER)
    monkeypatch.undo()
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    monkeypatch.setenv("FAKE_CLAUDE_TRANSCRIPT", str(ROWS))
    room.shutdown()
    again = daemon(tmp_path)
    plain = again.add_room(ROOM, Chan())
    (folder(tmp_path) / "freshen").rename(folder(tmp_path) / "freshen.aside")
    reap(again, plain, idle=IDLE)                           # unmarked, its session small: no copy
    time.sleep(0.3)
    assert not forks(tmp_path) and plain.fork is None and bound(tmp_path) == old
    (folder(tmp_path) / "freshen.aside").rename(folder(tmp_path) / "freshen")
    plain.grown = True
    reap(again, plain, idle=IDLE)                           # marked: the sizes waived
    until(lambda: moves(again))
    assert len(forks(tmp_path)) == 1 and record(tmp_path)["from"] == old
    settled(plain)


# the take

def test_a_marked_rooms_copy_goes_on_on_todays_start_and_is_otherwise_the_copy_any_compaction_makes(y, tmp_path, caplog):
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    with caplog.at_level(logging.INFO, logger="yerk.room"):
        moved = moved_now(y, tmp_path, room)
        until(lambda: any("on today's start" in m for m in caplog.messages))
    copy, row = bound(tmp_path), SessionTable(tmp_path / "sessions.json").get(ROOM)
    assert mode(folder(tmp_path) / "moved.json") == 0o600 and copy != old and room.rp is None and room.exited.is_set()
    assert (moved["from"], moved["to"], moved["from_account"], moved["tail"]) == (old, copy, "one", "")
    assert Path(moved["from_transcript"]).name == f"{old}.jsonl" and moved["from_audience"] == row["audience"]
    assert Path(row["transcript"]).stem == copy and row["account"] == "one"             # the copy's own transcript, summary and all
    assert "isCompactSummary" in Path(row["transcript"]).read_text() and Path(row["transcript"]).is_file()
    assert not (folder(tmp_path) / "freshen").exists() and not (folder(tmp_path) / "copy-tail").exists()
    note = next(r for r in y.ledger.rows(5) if r["session_id"] == copy)
    assert note["outcome"] == "compacted" and note["note"].startswith("copy moved: compacted in ")
    assert note["note"].endswith("on today's start, 0 changed lesson(s) owed, 0 turn(s) overtook it, tail 0 chars")
    assert (folder(tmp_path) / "starts" / f"{old}.md").read_text() == OLD                # the way back's, kept
    room.window, room.compact_at, room.context = 1000, 0.5, 900                          # past every line, and no copy before a turn grows it
    assert not room.idle_compact(now=time.time() + IDLE) and len(forks(tmp_path)) == 1
    say(y, room, "2", "the text")
    wait_idle(room)
    assert room.rp.session_id == copy == bound(tmp_path) and argvs(tmp_path)[-1][argvs(tmp_path)[-1].index("--resume") + 1] == copy
    assert started_on(tmp_path) != OLD and "# Yerk AI mechanics" in started_on(tmp_path)
    assert chan.replies[-1] == f"echo: {PACK}\n\nthe text"                              # its pack with it, built today, and nothing of a move
    room.rp.close()


def test_an_unmarked_rooms_copy_holding_a_summary_is_adopted_as_ever(y, tmp_path):
    room = old_room(y, tmp_path, chan := Chan())
    with room.lock:
        room._fork_off("a turn ended")
    until(lambda: forks(tmp_path) and room.fork is None and room.rp is not None and bound(tmp_path) != y.ledger.rows(5)[-1]["session_id"])
    copy = forks(tmp_path)[0][forks(tmp_path)[0].index("--session-id") + 1]
    until(lambda: bound(tmp_path) == copy and copy in [r["session_id"] for r in y.ledger.rows(5)])  # the take's row comes after its binding
    assert room.rp.alive() and not moves(y) and not (folder(tmp_path) / "moved.json").exists()      # its own process goes on, as ever
    assert next(r for r in y.ledger.rows(5) if r["session_id"] == copy)["note"].startswith("copy taken:")
    room.rp.close()
    say(y, room, "2", "hi")
    wait_idle(room)
    assert started_on(tmp_path) == OLD and chan.replies[-1] == "echo: hi"                           # on the start it began with
    room.rp.close()


def test_a_mark_in_another_rooms_folder_moves_no_room_but_that_one(y, tmp_path):
    room = old_room(y, tmp_path)
    other = folder(tmp_path).parent / "another-room"
    other.mkdir(parents=True, exist_ok=True)
    (other / "freshen").write_text("1.0\n")                             # another room was asked to move; this one never was
    assert not room._marked()
    with room.lock:
        room._fork_off("a turn ended")
    until(lambda: forks(tmp_path) and room.fork is None and room.rp is not None and bound(tmp_path) != y.ledger.rows(5)[-1]["session_id"])
    assert not (folder(tmp_path) / "moved.json").exists() and (other / "freshen").is_file()
    room.rp.close()


def test_a_marked_room_whose_session_began_without_a_pack_goes_on_on_todays_start_too(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    say(y, room, "1", "hello")
    wait_idle(room)
    kept = folder(tmp_path) / "starts" / f"{room.rp.session_id}.md"
    kept.write_text("a start of three weeks ago, no pack in it\n")
    assert context.packless(kept)
    (folder(tmp_path) / "freshen").write_text("1")
    assert room.idle_compact(asked=True)
    until(lambda: moves(y) and room.exited.is_set())
    assert not (folder(tmp_path) / "freshen").exists()
    say(y, room, "2", "hi")
    wait_idle(room)
    assert "three weeks ago" not in started_on(tmp_path)
    room.rp.close()


def test_a_message_that_waits_as_the_copy_is_done_runs_right_after_on_todays_start(y, tmp_path, gate, end_turn):
    room = old_room(y, tmp_path, chan := Chan())
    assert room.freshen()[0]
    say(y, room, "2", "SLOW a turn while it compacts")
    until(lambda: room.reading)
    room.submit(Inbound("p", "person", "a person's, waiting its turn"))         # never folded into the owner's turn: it waits
    gate.set()
    until(lambda: room.ready is not None)                                       # compacted while the turn runs: taken as it ends
    end_turn()
    until(lambda: len(chan.replies) == 3)
    wait_idle(room)
    moved = record(tmp_path)
    assert room.rp.session_id == moved["to"] == bound(tmp_path) and started_on(tmp_path) != OLD
    last = chan.replies[-1].removeprefix("echo: ")
    assert last.startswith(TAIL_HEAD) and "SLOW a turn while it compacts" in last              # what was said meanwhile, then the pack,
    assert last.endswith(f"{PACK}\n\na person's, waiting its turn")                            # then the message that waited, whole
    room.rp.close()


def test_a_message_that_lands_while_the_copys_process_closes_waits_for_that_alone_and_runs_on_todays_start(y, tmp_path, monkeypatch):
    room, real, closing, go = old_room(y, tmp_path, chan := Chan()), RoomProcess.close, threading.Event(), threading.Event()

    def slow(self, *a, **k):
        if threading.current_thread().name.startswith("precompact-example"):        # the copy's own end, in the take's thread
            closing.set()
            assert go.wait(20)
        return real(self, *a, **k)
    monkeypatch.setattr(RoomProcess, "close", slow)
    assert room.freshen()[0]
    until(closing.is_set)
    assert bound(tmp_path) == record(tmp_path)["to"] and room.rp is None and say(y, room, "2", "in between") == "started"
    time.sleep(0.2)
    assert len(chan.replies) == 1 and room.busy                                    # held for that close, never on a session whose lock is taken
    go.set()
    wait_idle(room)
    assert chan.replies[-1] == f"echo: {PACK}\n\nin between" and started_on(tmp_path) != OLD and room.rp.session_id == record(tmp_path)["to"]
    room.rp.close()


def test_a_fresh_start_leaves_the_mark_for_the_copys_take(y, tmp_path, gate):
    room = old_room(y, tmp_path)
    (folder(tmp_path) / "freshen").write_text("1")
    room.fresh_next = REFUSAL_RECAP                                 # a refusal fallback's fresh start, no move made
    say(y, room, "2", "on a fresh session")
    wait_idle(room)
    assert (folder(tmp_path) / "freshen").is_file() and not (folder(tmp_path) / "moved.json").exists()     # its end's copy held at the gate
    gate.set()
    until(lambda: moves(y))
    settled(room)
    assert not (folder(tmp_path) / "freshen").exists()


def test_new_while_the_mark_stands_removes_it_and_ends_a_way_back_taken(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    (folder(tmp_path) / "freshen").write_text("1")
    room.renew()
    assert not (folder(tmp_path) / "freshen").exists() and (folder(tmp_path) / "moved.json").is_file()     # its way back stands
    say(y, room, "2", "after new")
    wait_idle(room)
    assert room.channel.replies[-1].startswith("echo: (Yerk AI: the owner asked")
    assert room.back()[0] and record(tmp_path)["back"]
    say(y, room, "3", "on the old one")
    wait_idle(room)
    assert record(tmp_path)["back"]                                                                         # it holds the room there
    room.renew()
    say(y, room, "4", "after new")
    wait_idle(room)
    assert not (folder(tmp_path) / "moved.json").exists() and room.rp.resume_arg is None                    # a new session: nothing to hold
    room.rp.close()


def test_the_first_message_after_a_move_is_tail_recap_pack_text(y, tmp_path, gate, end_turn):
    room = old_room(y, tmp_path, chan := Chan())
    assert room.freshen()[0]
    say(y, room, "2", "SLOW said while it compacted")
    until(lambda: room.reading)
    gate.set()
    until(lambda: room.ready is not None)
    end_turn()
    until(lambda: moves(y))
    wait_idle(room)
    tail = json.loads((folder(tmp_path) / "copy-tail").read_text())
    assert tail["session_id"] == bound(tmp_path) and tail["text"].startswith(TAIL_HEAD) and "owner: SLOW said while it compacted" in tail["text"]
    say(y, room, "3", "the text")
    wait_idle(room)
    assert chan.replies[-1] == "echo: " + "\n\n".join([tail["text"], PACK, "the text"])
    assert not (folder(tmp_path) / "copy-tail").exists() and not (folder(tmp_path) / "pack-owed").exists()
    say(y, room, "4", "and the next")
    wait_idle(room)
    assert chan.replies[-1] == "echo: and the next"
    room.rp.close()


def test_a_hop_on_the_first_message_after_a_move_carries_the_session_to_the_next_account(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path, chan := Chan())
    moved = moved_now(y, tmp_path, room)
    room.accounts = [*room.accounts, Account("two", tmp_path / "cfg2")]
    monkeypatch.setenv("FAKE_CLAUDE_FAIL_DIRS", str(tmp_path / "cfg1"))          # account one at its limit
    say(y, room, "2", "after the hop")
    wait_idle(room)
    argv = argvs(tmp_path)[-1]
    assert room.rp.account.name == "two" and argv[argv.index("--resume") + 1].endswith(f"{moved['to']}.jsonl")
    assert room.rp.session_id == moved["to"] and started_on(tmp_path) != OLD and chan.replies[-1].endswith("after the hop")
    room.rp.close()


# the way back

def test_back_binds_the_old_session_and_counts_the_turns_since(y, tmp_path):
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    moved_now(y, tmp_path, room)
    say(y, room, "2", "on today's start")
    wait_idle(room)
    new = room.rp.session_id
    (folder(tmp_path) / "pack-owed").write_text(json.dumps({"session_id": new}))
    (folder(tmp_path) / "copy-tail").write_text(json.dumps({"session_id": new, "text": "t"}))
    ok, line = room.back()
    assert ok and line == words.BACK_DONE.format(n=1)
    row = SessionTable(tmp_path / "sessions.json").get(ROOM)
    assert row["session_id"] == old and Path(row["transcript"]).name == f"{old}.jsonl" and room.rp is None
    assert not (folder(tmp_path) / "pack-owed").exists() and not (folder(tmp_path) / "copy-tail").exists()
    assert record(tmp_path)["back"] > 0
    assert room.back() == (False, words.BACK_ALREADY)
    say(y, room, "3", "back again")
    wait_idle(room)
    argv = argvs(tmp_path)[-1]
    assert room.rp.session_id == old and argv[argv.index("--resume") + 1] in (old, row["transcript"])
    assert chan.replies[-1] == "echo: back again" and started_on(tmp_path) == OLD                # on the start it began with
    room.rp.close()


def test_back_after_two_moves_goes_to_the_session_before_the_second(y, tmp_path):
    room = old_room(y, tmp_path, chan := Chan())
    first = moved_now(y, tmp_path, room)
    say(y, room, "2", "after the first")
    wait_idle(room)
    old_start(tmp_path, first["to"])                                 # and that day's start grew old in its turn
    second = moved_now(y, tmp_path, room)
    assert second["from"] == first["to"] and second["to"] == bound(tmp_path) != first["to"]
    say(y, room, "3", "after the second")
    wait_idle(room)
    assert room.back() == (True, words.BACK_DONE.format(n=1)) and bound(tmp_path) == first["to"]
    say(y, room, "4", "back")
    wait_idle(room)
    assert room.rp.session_id == first["to"] and chan.replies[-1] == "echo: back"
    assert room.back() == (False, words.BACK_ALREADY)                # one step: never on to the session before the first
    room.rp.close()


def test_back_waits_for_the_old_sessions_own_process_to_let_its_lock_go(y, tmp_path, monkeypatch):
    room, real, closing = old_room(y, tmp_path, chan := Chan()), RoomProcess.close, threading.Event()
    old = room.rp

    def slow(self, *a, **k):
        if self is old:
            closing.set()
            time.sleep(0.5)                                             # a process that takes its time to exit
        return real(self, *a, **k)
    monkeypatch.setattr(RoomProcess, "close", slow)
    moved_now(y, tmp_path, room)
    until(closing.is_set)
    assert room.back()[0] and old.over()
    say(y, room, "2", "right after")
    wait_idle(room)
    assert room.rp.session_id == old.session_id and chan.replies[-1] == "echo: right after"          # never SessionBusy
    room.rp.close()


def test_back_waits_for_the_old_sessions_lock_while_its_process_is_over_and_its_close_still_holds_it(y, tmp_path, monkeypatch):
    room, real, over, let_go, order = old_room(y, tmp_path, chan := Chan()), SessionLock.release, threading.Event(), threading.Event(), []
    old = room.rp

    def late(self):                                                     # the close's step after its process ended (RoomProcess.close)
        if self is old.lock:
            over.set()
            let_go.wait(20)
            order.append("let go")
        return real(self)
    monkeypatch.setattr(SessionLock, "release", late)
    moved_now(y, tmp_path, room)
    until(lambda: over.is_set() and old.over())                         # over by the system's word, off the room's list, its lock held
    assert SessionLock(old.lock.path).held()
    back = threading.Thread(target=lambda: order.append(room.back()[0]))
    back.start()
    back.join(0.3)
    let_go.set()
    back.join(20)
    assert order == ["let go", True]                                    # the way back came after the lock was let go, never before
    say(y, room, "2", "right after")
    wait_idle(room)
    assert room.rp.session_id == old.session_id and chan.replies[-1] == "echo: right after"          # never SessionBusy
    room.rp.close()


def test_the_wait_for_a_sessions_lock_ends_at_its_time_while_it_is_held_and_at_once_when_it_is_free(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    (tmp_path / "locks").mkdir(exist_ok=True)
    lock = SessionLock(tmp_path / "locks" / "a.lock").acquire()
    assert room._freed("a", 0) is False and room._freed("b", 0) is True      # held: said so; one nobody ever took: free
    began = time.monotonic()
    assert room._freed("a", 0.2) is False and time.monotonic() - began >= 0.2    # its time waited out, and still not called free
    lock.release()
    assert room._freed("a", 0) is True


def test_back_is_refused_mid_turn_with_no_move_and_on_the_fifteenth_day(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    assert room.back() == (False, words.BACK_NONE)
    folder(tmp_path).mkdir(parents=True, exist_ok=True)
    (folder(tmp_path) / "moved.json").write_text(json.dumps({"from": "a", "at": time.time(), "since": time.time() - 14 * DAY - 1}))
    assert room.back() == (False, words.BACK_OLD.format(days=14))
    (folder(tmp_path) / "moved.json").write_text(json.dumps({"from": "a", "at": time.time()}))
    room.busy = True
    assert room.back() == (False, words.BACK_BUSY)
    room.busy = False


def test_a_move_recorded_before_the_copy_itself_went_on_keeps_its_way_back(y, tmp_path):
    """moved.json as the road before 2026-12-26 wrote it (a fresh session seeded with a copy's summary) still goes back."""
    room, at = old_room(y, tmp_path), time.time()
    (folder(tmp_path) / "moved.json").write_text(json.dumps({
        "from": "an-older-session", "from_transcript": "", "from_account": "one", "copy": "c0", "copy_transcript": "", "to": bound(tmp_path), "at": at,
        "from_audience": room.rp.spec.audience, "since": at}))
    assert retention.moving(tmp_path, [folder(tmp_path)], at) == {"an-older-session", "c0"}
    say(y, room, "2", "since the move")
    wait_idle(room)
    assert room.back() == (True, words.BACK_DONE.format(n=1)) and bound(tmp_path) == "an-older-session"


def test_the_prune_keeps_the_start_a_move_stands_from_past_twelve_newer_and_lets_it_go_after(tmp_path):
    room_dir = folder(tmp_path)
    built = tmp_path / "context.md"
    built.write_text("start")
    kept_start(room_dir, built, "from-sid")
    (room_dir / "starts" / "from-sid.seed").write_text("s")
    (room_dir / "moved.json").write_text(json.dumps({"from": "from-sid", "at": time.time()}))
    for i in range(KEEP_STARTS + 2):
        time.sleep(0.002)
        kept_start(room_dir, built, f"s{i:02d}")
    assert (room_dir / "starts" / "from-sid.md").is_file()
    (room_dir / "moved.json").write_text(json.dumps({"from": "from-sid", "at": time.time(), "since": time.time() - 14 * DAY}))
    kept_start(room_dir, built, "one-more")
    assert not (room_dir / "starts" / "from-sid.md").exists() and not (room_dir / "starts" / "from-sid.seed").exists()


def test_the_reaper_removes_the_record_only_once_the_move_stops_standing(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    rec = {"from": "f", "to": "t", "at": 1.0, "since": time.time() - 14 * DAY + 60}
    folder(tmp_path).mkdir(parents=True, exist_ok=True)
    assert not room.moved_sweep()                                                    # no record: nothing went
    (folder(tmp_path) / "moved.json").write_text(json.dumps(rec))
    assert not room.moved_sweep() and (folder(tmp_path) / "moved.json").is_file()
    assert room.moved_sweep(now=time.time() + 120) and not (folder(tmp_path) / "moved.json").exists()
    (folder(tmp_path) / "moved.json").write_text(json.dumps({**rec, "back": 2.0}))
    assert not room.moved_sweep(now=time.time() + 90 * DAY) and (folder(tmp_path) / "moved.json").is_file()      # gone back: it holds the start


def test_retention_keeps_the_transcript_a_standing_move_goes_back_to(tmp_path):
    keep = retention.moving(tmp_path, [folder(tmp_path)], time.time())
    assert keep == set()
    folder(tmp_path).mkdir(parents=True)
    (folder(tmp_path) / "moved.json").write_text(json.dumps({"from": "f-sid", "to": "t-sid", "at": time.time(), "since": time.time()}))
    assert retention.moving(tmp_path, [folder(tmp_path)], time.time()) == {"f-sid"}
    assert retention.moving(tmp_path, [folder(tmp_path)], time.time() + 15 * DAY) == set()


# the writes of a take, one after another: a stop between any two leaves the room where it was, or on the copy, with all of it

def restart(room, tmp_path, chan=None):
    room.shutdown()
    until(lambda: unheld(tmp_path / "locks" / f"{bound(tmp_path)}.lock"))   # a daemon's death frees its session's lock at once;
    again = daemon(tmp_path)                      # here the old room's thread may still be closing a failed turn's process
    r = again.add_room(ROOM, chan or Chan())
    r.pack = lambda: PACK
    return again, r


def unheld(lock: Path) -> bool:
    """No process holds this session's lock (none was ever taken: there is no file)."""
    if not lock.is_file():
        return True
    with open(lock, "rb") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


def later(tmp_path, s=MOVE_RETRY_S):
    """The clock moved on `s` seconds for the mark: its last copy made that much earlier."""
    mark = folder(tmp_path) / "freshen"
    held = json.loads(mark.read_text())
    mark.write_text(json.dumps({**held, "last": held["last"] - s}))


def once(monkeypatch, cls, name, when=lambda *a, **k: True):
    real, done = getattr(cls, name), []

    def failing(*a, **k):
        if not done and when(*a, **k):
            done.append(1)
            raise RuntimeError(f"{name} failed once")
        return real(*a, **k)
    monkeypatch.setattr(cls, name, failing)
    return done


def test_pair_the_mark_and_the_copys_start(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    done = once(monkeypatch, RoomProcess, "start", lambda self, **k: k.get("fork"))
    assert room.freshen()[0]
    until(lambda: done and room.fork is None)
    assert (folder(tmp_path) / "freshen").is_file() and not (folder(tmp_path) / "moved.json").exists() and bound(tmp_path) == old
    again, r = restart(room, tmp_path)
    reap(again, r, idle=IDLE)                                       # the failed copy was the ask's first try: the next waits
    assert not moves(again) and json.loads((folder(tmp_path) / "freshen").read_text())["tries"] == 1
    later(tmp_path)
    reap(again, r, idle=IDLE)
    until(lambda: moves(again) and r.exited.is_set())
    assert record(tmp_path)["from"] == old


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_pair_the_way_back_and_the_binding(y, tmp_path, monkeypatch):
    """Dead between the record and the binding: the room is on its old session, no move is on file, and the ask stands."""
    room = old_room(y, tmp_path)
    old, bind = room.rp.session_id, SessionTable.bind
    done = once(monkeypatch, SessionTable, "bind")
    assert room.freshen()[0]
    until(lambda: done and room.fork is None)
    assert bound(tmp_path) == old and record(tmp_path)["to"] and context.moved(tmp_path, ROOM) == {}
    assert room.back() == (True, words.BACK_WITHDRAWN) and room.back() == (False, words.BACK_NONE)
    (folder(tmp_path) / "freshen").write_text(json.dumps({"asked": time.time(), "tries": 1, "last": 0}))
    monkeypatch.setattr(SessionTable, "bind", bind)
    again, r = restart(room, tmp_path, chan := Chan())
    say(again, r, "2", "after the restart")
    wait_idle(r)
    assert chan.replies[0] == "echo: after the restart"             # the old session went on with it, whole
    until(lambda: moves(again) and r.exited.is_set())               # and the ask's next copy, at that turn's end, went on
    assert record(tmp_path)["from"] == old and bound(tmp_path) == record(tmp_path)["to"]


def test_pair_the_binding_and_the_copys_first_process(y, tmp_path):
    """Dead after the take, before any message: the next start resumes the copy, on today's start, its tail and its pack still owed."""
    room = old_room(y, tmp_path)
    moved = moved_now(y, tmp_path, room)
    (folder(tmp_path) / "copy-tail").write_text(json.dumps({"session_id": moved["to"], "text": "what was said meanwhile"}))
    again, r = restart(room, tmp_path, chan := Chan())
    say(again, r, "2", "after the restart")
    wait_idle(r)
    assert r.rp.session_id == moved["to"] == bound(tmp_path) and started_on(tmp_path) != OLD
    assert chan.replies[-1] == f"echo: what was said meanwhile\n\n{PACK}\n\nafter the restart"
    r.rp.close()


@pytest.mark.parametrize("road", ["idle", "a turn's end"])
def test_a_failed_write_of_the_way_back_takes_the_copy_as_ever_and_posts_nothing(y, tmp_path, gate, monkeypatch, end_turn, road):
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    done = write_fails(monkeypatch, "moved.json")
    assert room.freshen() == (True, NOW)
    if road != "idle":
        say(y, room, "2", "SLOW a turn while the copy compacts")
        until(lambda: room.reading)
    gate.set()
    if road != "idle":
        until(lambda: room.ready is not None)
        end_turn()
    until(lambda: done and bound(tmp_path) != old)
    settled(room)
    until(lambda: room.rp is not None and room.rp.session_id == bound(tmp_path))
    assert chan.replies[1:] == ([] if road == "idle" else ["echo: SLOW a turn while the copy compacts"]) and room.rp.alive()
    assert road == "idle" or y.ledger.inbound_get("2")["state"] == "answered"
    assert (folder(tmp_path) / "freshen").is_file() and not (folder(tmp_path) / "moved.json").exists() and not moves(y)
    assert (folder(tmp_path) / "starts" / f"{bound(tmp_path)}.md").read_text() == OLD
    until(lambda: unheld(tmp_path / "locks" / f"{old}.lock"))      # the old process closed: nothing left running
    room.rp.close()


def write_fails(monkeypatch, name, err=OSError):
    """room.write_private fails once for the file `name`; the list says it did."""
    import yerk_ai.room as room_mod
    real, done = room_mod.write_private, []

    def failing(path, data):
        if Path(path).name == name and not done:
            done.append(1)
            raise err("disk full once")
        return real(path, data)
    monkeypatch.setattr(room_mod, "write_private", failing)
    return done


def test_pair_backs_bind_and_back(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    moved_now(y, tmp_path, room)
    say(y, room, "2", "on the new one")
    wait_idle(room)
    done = write_fails(monkeypatch, "moved.json")
    with pytest.raises(OSError):
        room.back()
    assert done and bound(tmp_path) == old and not record(tmp_path).get("back")
    again, r = restart(room, tmp_path, chan := Chan())
    say(again, r, "3", "resumed")
    wait_idle(r)
    assert r.rp.session_id == old and chan.replies[-1] == "echo: resumed" and started_on(tmp_path) == OLD
    assert r.back()[0] and bound(tmp_path) == old and record(tmp_path)["back"]                      # asked again, it is finished


# the map says it

def test_the_maps_start_line_says_the_move_its_way_back_and_its_last_day():
    from datetime import datetime, timezone
    at = 1764600000.0
    k = {"built": at, "upto": None, "packless": True}
    plain = context.built_line(k, timezone.utc)
    rec = {"at": at, "since": at + DAY, "stands": True, "until": at + 15 * DAY}
    day = lambda x: datetime.fromtimestamp(x, timezone.utc).strftime("%a %Y-%m-%d")     # noqa: E731
    assert context.built_line(k, timezone.utc, rec, ROOM) == plain + (
        f" The room went on, on that day's start, on {day(at)}; the way back is `yerk room freshen {ROOM} --back`, until {day(at + 15 * DAY - 1)}.")
    assert context.built_line(k, timezone.utc, {**rec, "since": None}, ROOM) == plain + (
        f" The room went on, on that day's start, on {day(at)}; the way back is `yerk room freshen {ROOM} --back`, for 14 days from its "
        "next message.")
    assert context.built_line(k, timezone.utc, {**rec, "stands": False}, ROOM) == plain == context.built_line(k, timezone.utc, {}, ROOM)


def test_a_tail_owed_to_the_old_session_rides_ahead_of_the_new_one_and_waits_for_the_way_back(y, tmp_path, gate, end_turn):
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    owed = f"{TAIL_HEAD}\n\n[2026-01-01 00:00:00] owner: OWED-LINE\n[2026-01-01 00:00:01] the room: owed reply"
    assert room.freshen()[0]
    say(y, room, "2", "SLOW said while it compacted")
    until(lambda: room.reading)                                     # written: a tail owed to the old session now waits beside
    (folder(tmp_path) / "copy-tail").write_text(json.dumps({"session_id": old, "text": owed}))   # the copy's new one
    gate.set()
    until(lambda: room.ready is not None)
    end_turn()
    until(lambda: moves(y))
    wait_idle(room)
    tail = json.loads((folder(tmp_path) / "copy-tail").read_text())["text"]
    new = tail.removeprefix(owed + "\n\n")
    assert new != tail and new.startswith(TAIL_HEAD) and "SLOW said while it compacted" in new and "OWED-LINE" not in new
    say(y, room, "3", "first after the move")
    wait_idle(room)
    assert chan.replies[-1] == "echo: " + "\n\n".join([owed, new, PACK, "first after the move"])
    assert not (folder(tmp_path) / "copy-tail").exists()
    assert room.back()[0] and "tail" not in record(tmp_path)
    assert json.loads((folder(tmp_path) / "copy-tail").read_text()) == {"session_id": old, "text": owed}
    say(y, room, "4", "back on the old one")
    wait_idle(room)
    assert room.rp.session_id == old and chan.replies[-1] == f"echo: {owed}\n\nback on the old one"
    say(y, room, "5", "once only")
    wait_idle(room)
    assert chan.replies[-1] == "echo: once only" and not (folder(tmp_path) / "copy-tail").exists()
    room.rp.close()


def test_the_note_after_a_safety_stop_says_what_happened_and_nothing_of_the_person():
    assert REFUSAL_RECAP == ("(Yerk AI: this is a new session, so the earlier one's messages are not in this context. An automated safety check stopped a "
                             "response there, and another model finished that turn. If asked, say that much and do not guess why. It says nothing about the "
                             "person or about what is asked now.)")


def test_a_tail_of_another_session_stays_out_and_goes_as_ever(y, tmp_path):
    room = old_room(y, tmp_path, chan := Chan())
    (folder(tmp_path) / "copy-tail").write_text(json.dumps({"session_id": "another-session", "text": "NOT-OURS"}))
    assert moved_now(y, tmp_path, room)["tail"] == "" and not (folder(tmp_path) / "copy-tail").exists()
    say(y, room, "2", "first after the move")
    wait_idle(room)
    assert chan.replies[-1] == f"echo: {PACK}\n\nfirst after the move"
    room.rp.close()


def test_an_ask_makes_one_copy_in_ten_minutes_three_at_most_and_the_rooms_own_copy_goes_on_after(y, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_COMPACT_FAIL", "1")             # each compaction fails: the copy is dropped, the ask stands
    room = old_room(y, tmp_path)
    assert room.freshen() == (True, NOW)
    until(lambda: len(forks(tmp_path)) == 1)
    settled(room)
    for i in range(5):                                              # five short turns inside ten minutes: no copy more
        say(y, room, f"a{i}", f"turn {i}")
        wait_idle(room)
        settled(room)
    assert len(forks(tmp_path)) == 1
    for i in range(4):                                              # the clock past ten minutes each time: two more, never a fourth
        later(tmp_path)
        say(y, room, f"b{i}", f"later turn {i}")
        wait_idle(room)
        settled(room)
    mark = json.loads((folder(tmp_path) / "freshen").read_text())
    assert len(forks(tmp_path)) == MOVE_TRIES == mark["tries"] and not moves(y)
    monkeypatch.delenv("FAKE_CLAUDE_COMPACT_FAIL")
    room.window, room.precompact_within = 1_000_000, 1.0             # the room's own copy band, as its size makes it
    say(y, room, "c", "a turn in the band CONTEXT:30000")
    wait_idle(room)
    until(lambda: moves(y))
    assert len(forks(tmp_path)) == MOVE_TRIES + 1 and not (folder(tmp_path) / "freshen").exists()
    settled(room)


def test_a_second_ask_counts_again_once_the_tries_are_spent_and_is_told_it_was_asked_before(y, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_COMPACT_FAIL", "1")
    room = old_room(y, tmp_path)
    assert room.freshen() == (True, NOW)
    until(lambda: len(forks(tmp_path)) == 1)
    settled(room)
    assert room.freshen() == (False, words.FRESHEN_ASKED)
    mark = folder(tmp_path) / "freshen"
    mark.write_text(json.dumps({**json.loads(mark.read_text()), "tries": MOVE_TRIES, "last": time.time()}))
    assert room.freshen() == (True, NOW)
    until(lambda: len(forks(tmp_path)) == 2)
    settled(room)
    assert json.loads(mark.read_text())["tries"] == 1 and mode(mark) == 0o600


def test_a_marked_room_at_its_line_gets_the_held_compaction_never_the_marks_copy(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    (folder(tmp_path) / "freshen").write_text(json.dumps({"asked": time.time(), "tries": 0, "last": 0}))
    held = []
    monkeypatch.setattr(Room, "_idle_compact", lambda self, why="idle": held.append(why))
    room.window, room.compact_within, room.grown = 1_000_000, 0.1, True
    room.context = room.window - RESERVE - 1000
    with room.lock:
        assert room._ended() is True
    until(lambda: held)
    assert held == ["end-of-turn"] and room.fork is None and json.loads((folder(tmp_path) / "freshen").read_text())["tries"] == 0
    room.shortening = False
    room.rp.close()


BACK_N = ("back on the session it was moved from; the room answered {n} turn(s) since the move, which that session does not hold. It keeps that "
          "session's start until you freshen it again")


def test_back_counts_the_rooms_turns_since_the_move_whatever_their_session(y, tmp_path):
    assert words.BACK_DONE == BACK_N                                # a watch outside reads its start and the number
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    say(y, room, "2", "on today's start")
    wait_idle(room)
    to = room.rp.session_id
    with room.lock:                                                 # that session's own copy, taken as ever (a compacted row)
        room._fork_off("a turn ended")
    until(lambda: bound(tmp_path) != to and room.fork is None)
    for i in ("3", "4", "5"):
        say(y, room, i, f"turn {i}")
        wait_idle(room)
    assert len(moves(y)) == 1 and room.back() == (True, words.BACK_DONE.format(n=4))


def test_back_counts_the_turns_after_a_new_that_came_before_any_message(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    room.renew()
    for i in ("2", "3", "4"):
        say(y, room, i, f"turn {i}")
        wait_idle(room)
    assert room.back() == (True, words.BACK_DONE.format(n=3))


def test_back_never_counts_a_turn_that_began_before_the_move(y, tmp_path, gate, end_turn):
    room = old_room(y, tmp_path)
    assert room.freshen()[0]
    say(y, room, "2", "SLOW began before the move, ended after it")
    until(lambda: room.reading)
    gate.set()
    until(lambda: room.ready is not None)
    end_turn()
    until(lambda: moves(y))
    wait_idle(room)
    at = record(tmp_path)["at"]
    y.ledger.db.execute("UPDATE turns SET ended = ? WHERE inbound = '2'", (at + 1,))   # its row's end after the move's time
    say(y, room, "3", "after the move")
    wait_idle(room)
    assert room.back() == (True, words.BACK_DONE.format(n=1))


def test_compact_now_runs_after_a_move_on_the_session_the_room_went_on_in(y, tmp_path):
    room = old_room(y, tmp_path)
    to = moved_now(y, tmp_path, room)["to"]
    assert room.compact_now() == "ok" and bound(tmp_path) == to and room.rp.session_id == to and started_on(tmp_path) != OLD
    room.rp.close()


def test_back_withdraws_an_ask_not_yet_moved_and_says_none_with_no_ask(y, tmp_path):
    room = old_room(y, tmp_path)
    mark = folder(tmp_path) / "freshen"
    mark.write_text(json.dumps({"asked": time.time(), "tries": MOVE_TRIES, "last": time.time()}))
    assert asyncio.run(y.room_freshen(ROOM, True)) == {"ok": True, "room": ROOM, "line": words.BACK_WITHDRAWN}
    assert words.BACK_WITHDRAWN == "the ask is withdrawn: the room stays on its session" and not mark.exists()
    assert room.back() == (False, words.BACK_NONE)
    room.rp.close()


def test_back_on_a_moved_room_removes_a_standing_mark(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    say(y, room, "2", "on the new one")
    wait_idle(room)
    (folder(tmp_path) / "freshen").write_text(json.dumps({"asked": time.time(), "tries": 0, "last": 0}))
    assert room.back() == (True, words.BACK_DONE.format(n=1)) and not (folder(tmp_path) / "freshen").exists()


def test_a_move_that_died_between_its_two_writes_is_no_move(y, tmp_path):
    room = old_room(y, tmp_path)
    sid, f = bound(tmp_path), folder(tmp_path)
    (f / "freshen").write_text(json.dumps({"asked": time.time(), "tries": 1, "last": time.time()}))
    (f / "moved.json").write_text(json.dumps({"from": sid, "from_transcript": "", "from_account": "one", "to": "c0", "at": time.time(), "tail": ""}))
    assert room.back() == (True, words.BACK_WITHDRAWN) and not (f / "freshen").exists()
    assert room.back() == (False, words.BACK_NONE)
    assert room.moved_sweep() and not (f / "moved.json").exists()
    with room.lock:                                                 # the room's next copy: taken as ever, never moved
        room._fork_off()
    until(lambda: bound(tmp_path) != sid and room.fork is None)
    assert not moves(y) and not (f / "moved.json").exists()
    room.rp.close()


def test_back_takes_a_fresh_start_asked_before_it_and_the_next_message_resumes_the_old_session(y, tmp_path):
    room = old_room(y, tmp_path, chan := Chan())
    old = bound(tmp_path)
    moved_now(y, tmp_path, room)
    room.renew()                                                    # /new before any message, then the way back
    assert room.back()[0] and bound(tmp_path) == old
    assert room.fresh_next is None and not (folder(tmp_path) / "fresh-next").exists()
    say(y, room, "2", "after the way back")
    wait_idle(room)
    assert bound(tmp_path) == old and room.rp.resume_arg            # the old session resumed: no fresh one with a recap
    assert chan.replies[-1] == "echo: after the way back" and record(tmp_path)["back"] > 0
    room.rp.close()


@pytest.mark.parametrize("text", ['{"tries": "x"}', '{"asked": [1], "tries": 1}', '{"tries": 1e999}', "[1, 2]", "7", "not json"])
def test_a_mark_that_is_no_object_of_numbers_reads_as_zeros_and_never_raises(y, tmp_path, text):
    room = y.add_room(ROOM, Chan())
    folder(tmp_path).mkdir(parents=True, exist_ok=True)
    (folder(tmp_path) / "freshen").write_text(text)
    assert room._mark() == {"asked": 0.0, "tries": 0, "last": 0.0} and room._forcing(time.time()) is True


def test_the_sweep_leaves_a_finished_move_that_stands(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    transcript = Path(SessionTable(tmp_path / "sessions.json").get(ROOM)["transcript"])
    assert not room.moved_sweep() and (folder(tmp_path) / "moved.json").is_file() and transcript.is_file()
    (folder(tmp_path) / "moved.json").write_text(json.dumps({**record(tmp_path), "since": time.time() - 15 * DAY}))
    assert room.moved_sweep() and transcript.is_file()              # past its days the record goes, never the session the room is on


def test_the_sweep_reads_and_removes_under_the_rooms_lock(y, tmp_path, monkeypatch):
    import yerk_ai.room as room_mod
    room = y.add_room(ROOM, Chan())
    f = folder(tmp_path)
    f.mkdir(parents=True, exist_ok=True)
    (f / "moved.json").write_text(json.dumps({"from": "a", "to": "b", "at": 1.0, "since": 1.0}))
    second = {"from": "b", "to": "c", "at": time.time()}
    real = room_mod.moved

    def write_second():
        with room.lock:                                             # a second move writes under the room's lock, as _today does
            (f / "moved.json").write_text(json.dumps(second))

    def spy(*a, **k):                                               # between the sweep's read and its removal
        rec = real(*a, **k)
        writer = threading.Thread(target=write_second)
        writer.start()
        writer.join(0.3)
        return rec
    monkeypatch.setattr(room_mod, "moved", spy)
    assert room.moved_sweep()
    until(lambda: (f / "moved.json").is_file())
    assert json.loads((f / "moved.json").read_text()) == second


def test_a_room_quiet_for_fifteen_days_after_its_take_keeps_its_way_back(y, tmp_path):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    moved_now(y, tmp_path, room)
    later_on = time.time() + 15 * DAY
    assert not room.moved_sweep(now=later_on) and context.moved(tmp_path, ROOM, later_on)["stands"]
    assert (folder(tmp_path) / "starts" / f"{old}.md").is_file()
    say(y, room, "2", "back after two weeks")
    wait_idle(room)
    assert room.back() == (True, words.BACK_DONE.format(n=1)) and bound(tmp_path) == old


def test_since_is_written_at_the_first_process_on_the_new_start_once_and_the_days_run_from_it(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    rec = record(tmp_path)
    assert "since" not in rec and context.moved(tmp_path, ROOM, rec["at"] + 15 * DAY)["stands"]
    say(y, room, "2", "first answer")
    wait_idle(room)
    since = record(tmp_path)["since"]
    assert since > rec["at"]
    room.rp.close()
    say(y, room, "3", "second answer")
    wait_idle(room)
    assert record(tmp_path)["since"] == since
    assert context.moved(tmp_path, ROOM, since + 14 * DAY - 1)["stands"]
    assert not context.moved(tmp_path, ROOM, since + 14 * DAY)["stands"]
    room.rp.close()


def test_new_before_any_message_dates_the_way_back_from_the_fresh_sessions_start(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    asked = time.time()
    room.renew()
    say(y, room, "2", "after new")
    wait_idle(room)
    since = record(tmp_path)["since"]
    assert since >= asked
    assert context.moved(tmp_path, ROOM, since + 14 * DAY - 1)["stands"] and not context.moved(tmp_path, ROOM, since + 14 * DAY)["stands"]
    room.rp.close()


# `--back --if-unanswered`: refused once the room has answered since the move, the count and the going back in one hold of the lock

ANSWERED_N = "not taken back: the room answered {n} turn(s) since the move, which the session it was moved from does not hold"


def quiet(room):
    """Nothing of the room's works any more: neither a thread of its own (a move closes the process it left in one, behind its answer) nor a process."""
    for t in [t for t in threading.enumerate() if t.name.startswith(("room-", "compact-", "precompact-", "side-"))]:      # conftest's rooms_over: each test's own
        t.join(20)
        assert not t.is_alive(), t.name
    until(lambda: all(rp.over() for rp in room.procs))


def on_file(state: Path) -> dict[str, bytes]:
    """The room's folder, each file by its name and bytes, and the session table."""
    return {str(p.relative_to(state)): p.read_bytes() for p in [*folder(state).rglob("*"), state / "sessions.json"] if p.is_file()}


@pytest.fixture
def yerk_room(y, tmp_path, monkeypatch, capsys):
    """`yerk room ...` as typed, its one POST answered by the daemon's own /control (`to`, the test's unless it names another): the exit
    code, what it printed and what it printed as an error. Each payload and its limit are kept in `sent`."""
    def run(*args):
        code = cli.main(["room", *args, "--state", str(run.to.state)])
        return (code, *capsys.readouterr())
    run.to, run.sent = y, []
    monkeypatch.setattr(cli, "_control", lambda state, payload, timeout=60: run.sent.append((payload, timeout)) or asyncio.run(run.to.control(payload)))
    return run


def test_back_if_unanswered_is_refused_after_an_answer_and_changes_nothing(y, tmp_path, yerk_room):
    assert words.BACK_ANSWERED == ANSWERED_N                        # a watch outside reads its start and the number
    room, f = old_room(y, tmp_path), folder(tmp_path)
    old = bound(tmp_path)
    moved_now(y, tmp_path, room)
    say(y, room, "2", "on the new one")
    wait_idle(room)
    rp, new, runs = room.rp, room.rp.session_id, room.runs
    for name, held in (("freshen", {"asked": 1.0, "tries": MOVE_TRIES, "last": 1.0}),
                       *((n, {"session_id": new, "text": n}) for n in ("pack-owed", "copy-tail"))):
        (f / name).write_text(json.dumps(held))                     # each file a going back removes
    before = on_file(tmp_path)
    assert yerk_room("freshen", ROOM, "--back", "--if-unanswered") == (1, ANSWERED_N.format(n=1) + "\n", "")
    assert on_file(tmp_path) == before and len(before) > 6
    assert not room.busy and room.rp is rp and rp.alive() and room.runs == runs       # nothing closed, no copy dropped
    assert yerk_room("freshen", ROOM, "--back") == (0, words.BACK_DONE.format(n=1) + "\n", "") and bound(tmp_path) == old     # asked plainly: back


@pytest.mark.parametrize("first", ["nothing said since", "its first turn stopped"])
def test_back_if_unanswered_goes_back_as_back_does_when_none_answered(y, tmp_path, yerk_room, first):
    one, two = tmp_path / "one", tmp_path / "two"                   # one room, moved; then the same state twice
    one.mkdir()
    d = daemon(one)
    room, f = old_room(d, one), folder(one)
    moved_now(d, one, room)
    if first != "nothing said since":                               # the walk: the first turn on the new start, stopped from the box
        say(d, room, "2", "HANG the first message after the move")
        until(lambda: room.reading)
        until(lambda: len((tmp_path / "argv.jsonl").read_text().splitlines()) == 3)      # the old session, the copy, the copy resumed
        assert asyncio.run(d.control({"stop": ROOM}))["ok"]
        wait_idle(room)
        assert [r["outcome"] for r in d.ledger.rows()] == ["stopped", "compacted", "ok"]
    to = json.loads((f / "moved.json").read_text())["to"]
    for name in ("pack-owed", "copy-tail"):
        (f / name).write_text(json.dumps({"session_id": to, "text": name}))
    room.shutdown()
    quiet(room)
    d.ledger.close()
    shutil.copytree(one, two)
    said, left = [], []
    for state, flags in ((one, ["--if-unanswered"]), (two, [])):
        d = yerk_room.to = daemon(state)
        d.add_room(ROOM, Chan())
        said.append(yerk_room("freshen", ROOM, "--back", *flags))
        files = on_file(state)
        rec, row = json.loads(files.pop(f"rooms/{ROOM}/moved.json")), json.loads(files.pop("sessions.json"))[ROOM]
        assert rec.pop("back") and row.pop("bound") and row.pop("token_sha256") and not d.rooms[ROOM].busy       # two goings back share none of these
        left.append((files, rec, row))
        d.ledger.close()
    assert said[0] == said[1] == (0, words.BACK_DONE.format(n=0) + "\n", "")
    a, b = left[0][0], left[1][0]
    assert {f: (a.get(f), b.get(f)) for f in a.keys() | b.keys() if a.get(f) != b.get(f)} == {}          # which file, when one differs
    assert left[0] == left[1] and left[0][2]["session_id"] == left[0][1]["from"]


class InTurn:
    """A lock handed to whoever has waited longest. A threading.Lock let go and taken again at once may go to the same thread twice,
    so a gap between two holds is met only some of the time; here a thread that waits gets it in that gap every time."""
    def __init__(self):
        self.cond, self.given, self.now = threading.Condition(), 0, 0

    def __enter__(self):
        with self.cond:
            mine, self.given = self.given, self.given + 1
            self.cond.wait_for(lambda: self.now == mine)

    def __exit__(self, *exc):
        with self.cond:
            self.now += 1
            self.cond.notify_all()

    def wanted(self):
        """Held, with another thread waiting for it."""
        with self.cond:
            return self.given - self.now > 1


def test_back_if_unanswered_counts_and_goes_back_in_one_hold_of_the_lock(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path, chan := Chan())
    old = bound(tmp_path)
    moved_now(y, tmp_path, room)
    settled(room)
    room.lock, counts, found = InTurn(), [], []

    def answered_since(name, since):                                # while it counts, a message comes in
        counts.append(since)
        if len(counts) == 1:
            threading.Thread(target=lambda: found.append(say(y, room, "2", "sent while it counted"))).start()
            until(lambda: found or room.lock.wanted())
        return 0
    monkeypatch.setattr(y.ledger, "answered_since", answered_since)
    said = room.back(if_unanswered=True)
    until(lambda: found)
    assert found == ["queued"]                                      # it found the room held by the going back; "started": idle
    assert said == (True, words.BACK_DONE.format(n=0)) and len(counts) == 2
    wait_idle(room)
    assert chan.replies[-1] == "echo: sent while it counted" and room.rp.session_id == old == bound(tmp_path)     # the old session
    room.rp.close()


def test_if_unanswered_without_back_is_refused_unsent_and_with_it_rides_beside_back(y, tmp_path, yerk_room):
    y.add_room(ROOM, Chan())
    for action in ("freshen", "new"):                               # never dropped unsaid: `new` would go through without it
        code, out, err = yerk_room(action, ROOM, "--if-unanswered")
        assert (code, out, err.count("\n")) == (2, "", 1) and "--back" in err, action
    assert yerk_room.sent == []
    for flags in ([], ["--if-unanswered"]):
        assert yerk_room("freshen", ROOM, "--back", *flags) == (1, words.BACK_NONE + "\n", "")
    assert yerk_room.sent == [({"freshen": ROOM, "back": True}, 120), ({"freshen": ROOM, "back": True, "if_unanswered": True}, 120)]


def test_backs_other_answers_come_before_the_count(y, tmp_path):
    room = old_room(y, tmp_path)                                    # it answered, and never moved
    (folder(tmp_path) / "freshen").write_text(json.dumps({"asked": time.time(), "tries": MOVE_TRIES, "last": time.time()}))
    assert room.back(if_unanswered=True) == (True, words.BACK_WITHDRAWN) and not (folder(tmp_path) / "freshen").exists()
    assert room.back(if_unanswered=True) == (False, words.BACK_NONE)
    moved_now(y, tmp_path, room)
    say(y, room, "2", "on the new one")
    wait_idle(room)
    room.busy = True
    assert room.back(if_unanswered=True) == (False, words.BACK_BUSY)
    room.busy = False
    assert room.back(if_unanswered=True) == (False, ANSWERED_N.format(n=1)) and room.back()[0]
    assert room.back(if_unanswered=True) == (False, words.BACK_ALREADY)
