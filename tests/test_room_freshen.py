"""`yerk room freshen ROOM`: a running room moves once to a fresh session, seeded with its compaction's summary.

A session that began on a start holding the recall pack keeps that start for good (engine.kept_start), so its pack never
gets newer. Asked for one room, the room's next compacted copy is not adopted: its summary and the room's last reply before
it are read out of the copy's transcript (context.summary_of) and ride the first message of a fresh session on today's
start, with the tail and the pack. The old session stays on disk and `--back` goes back to it. The stand-in writes a copy's
transcript from fixtures/copy-rows.jsonl (real keys and order, every text made up) when FAKE_CLAUDE_TRANSCRIPT names it."""
import asyncio
import fcntl
import json
import logging
import shutil
import threading
import time
from pathlib import Path

import pytest

from yerk_ai import cli, context, hooks, retention, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE, budgets, rooms
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import KEEP_STARTS, RoomProcess, SessionTable, kept_start
from yerk_ai.room import MOVE_RETRY_S, MOVE_TRIES, RESERVE, RESUME_RECAP, REFUSAL_RECAP, SEED_HEAD, SEED_LAST, SEED_NO_LAST, TAIL_HEAD, Inbound, Room

FAKE = Path(__file__).with_name("fake_claude.py")
ROWS = Path(__file__).with_name("fixtures") / "copy-rows.jsonl"
ROOM = "example-room"
IDLE = 26 * 60
PACK = "[recall pack] Filed items, newest first:\n- a line filed for the move"
DAY = 86400


class Chan:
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


def fixture_rows() -> list[dict]:
    return [json.loads(x) for x in ROWS.read_text().splitlines()]


SUMMARY = fixture_rows()[5]["message"]["content"]
LAST = "(made-up reply of the room, word for word in the real row)"


def rows_file(tmp_path: Path, rows: list[dict], name: str = "rows.jsonl") -> Path:
    path = tmp_path / name
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return path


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
    meta = folder(tmp_path) / "starts" / f"{sid}.json"
    held = json.loads(meta.read_text())
    meta.write_text(json.dumps({**held, "sizes": {**held.get("sizes", {}), "recall_pack": 12}}))


def old_room(y, tmp_path, chan=None):
    """A room whose bound session answered once and began on an old start."""
    room = y.add_room(ROOM, chan or Chan())
    room.pack = lambda: PACK
    say(y, room, "1", "hello")
    wait_idle(room)
    old_start(tmp_path, room.rp.session_id)
    return room


def moved_now(y, tmp_path, room):
    """freshen asked of a quiet room: the copy compacts and the room moves."""
    ok, line = room.freshen()
    assert ok and line == words.FRESHEN_NOW
    until(lambda: (folder(tmp_path) / "seed.json").is_file() and room.fork is None
          and any(str(r["note"] or "").startswith("copy moved:") for r in y.ledger.rows(5)))      # the take's row comes after the seed
    return json.loads((folder(tmp_path) / "seed.json").read_text())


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


# D7: the readers, pure

def test_summary_of_reads_the_summary_as_written_and_the_last_reply_without_its_thinking(tmp_path):
    summary, last = context.summary_of(ROWS)
    assert summary == SUMMARY and summary.startswith("This session is being continued") and last == LAST
    assert context.summary_of(None) == ("", "") and context.summary_of(tmp_path / "none.jsonl") == ("", "")
    rows = fixture_rows()
    rows[0]["message"]["content"][0]["thinking"] = "the room's own thinking"
    rows[1]["message"]["content"].insert(0, {"type": "thinking", "thinking": "more thinking", "signature": "x"})
    rows[1]["message"]["content"].append({"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "x"}})
    assert context.summary_of(rows_file(tmp_path, rows)) == (SUMMARY, LAST)


def test_summary_of_reads_the_last_boundary_never_the_first(tmp_path):
    second = fixture_rows()
    second[1]["message"]["content"][0]["text"] = "the second reply"
    second[5]["message"]["content"] = "the second summary"
    path = rows_file(tmp_path, [*fixture_rows(), *second])
    assert context.summary_of(path) == ("the second summary", "the second reply")


def test_summary_of_takes_only_a_summary_row_and_none_is_no_summary(tmp_path):
    rows = fixture_rows()
    plain = {**rows[5], "isCompactSummary": False, "message": {"role": "user", "content": "not the summary"}}
    assert context.summary_of(rows_file(tmp_path, [*rows[:5], plain, *rows[6:]], "a.jsonl")) == ("", "")
    assert context.summary_of(rows_file(tmp_path, [*rows[:5], plain, *rows[5:]], "b.jsonl")) == (SUMMARY, LAST)
    assert context.summary_of(rows_file(tmp_path, [r for r in rows if r.get("subtype") != "compact_boundary"], "c.jsonl")) == ("", "")
    blocks = {**rows[5], "message": {"role": "user", "content": [{"type": "text", "text": "one"}, {"type": "text", "text": "two"}]}}
    assert context.summary_of(rows_file(tmp_path, [*rows[:5], blocks], "d.jsonl")) == ("one\n\ntwo", LAST)


def test_summary_of_gives_none_when_the_last_boundary_has_no_summary_whatever_an_earlier_one_had(tmp_path):
    rows = fixture_rows()
    boundary = next(r for r in rows if r.get("subtype") == "compact_boundary")
    after = {"type": "user", "message": {"role": "user", "content": "a message after it"}, "uuid": "made-up-after"}
    assert context.summary_of(rows_file(tmp_path, [*rows, boundary], "a.jsonl")) == ("", "")           # the newest compaction's summary
    assert context.summary_of(rows_file(tmp_path, [*rows, boundary, after], "b.jsonl")) == ("", "")    # or none: never an older one


def test_summary_of_gives_no_last_reply_when_the_segment_is_not_named_or_not_found(tmp_path):
    rows = fixture_rows()
    unnamed = json.loads(json.dumps(rows))
    del unnamed[4]["compactMetadata"]["preservedSegment"]
    assert context.summary_of(rows_file(tmp_path, unnamed, "a.jsonl")) == (SUMMARY, "")
    lost = json.loads(json.dumps(rows))
    lost[4]["compactMetadata"]["preservedSegment"]["headUuid"] = "00000000-0000-0000-0000-0000000000ff"
    assert context.summary_of(rows_file(tmp_path, lost, "b.jsonl")) == (SUMMARY, "")


def test_summary_of_never_reads_the_last_reply_from_after_the_boundary(tmp_path):
    rows = fixture_rows()
    after = {**rows[1], "uuid": "00000000-0000-0000-0000-0000000000aa", "message": {**rows[1]["message"],
             "content": [{"type": "text", "text": "AFTER the boundary"}]}}
    moved_seg = json.loads(json.dumps(rows))
    moved_seg[4]["compactMetadata"]["preservedSegment"].update(headUuid=after["uuid"], tailUuid=after["uuid"])   # named, but after it
    assert context.summary_of(rows_file(tmp_path, [*moved_seg, after], "a.jsonl")) == (SUMMARY, "")
    assert "AFTER" not in context.summary_of(rows_file(tmp_path, [*rows, after], "b.jsonl"))[1]


def test_unpacked_takes_the_seed_off_exactly_or_not_at_all_and_keeps_its_meaning_without_one():
    seed, tail, recap, pack = "SEED part\n\nsummary", f"{TAIL_HEAD}\n\nx", REFUSAL_RECAP, PACK
    prompt = "\n\n".join([seed, tail, recap, pack, "the text"])
    assert context.unpacked(prompt, pack, seed) == "\n\n".join([tail, recap, "the text"])
    assert context.unpacked(prompt, pack) == "\n\n".join([seed, tail, recap, "the text"])     # main's call, main's answer
    assert context.unpacked("SEED part\n\nsummar and more", pack, seed) == "SEED part\n\nsummar and more"
    assert context.unpacked(f"before\n\n{seed}\n\nthe text", "", seed) == f"before\n\n{seed}\n\nthe text"
    assert context.unpacked(seed, "", seed) == "" and context.unpacked("plain", "", "") == "plain"


def test_kept_seed_moved_and_carried_read_what_was_written(tmp_path):
    starts = folder(tmp_path) / "starts"
    starts.mkdir(parents=True)
    (starts / "s1.seed").write_bytes("a\r\nseed".encode())
    assert context.kept_seed(tmp_path, ROOM, "s1") == "a\r\nseed" and context.kept_seed(tmp_path, ROOM, "s2") == ""
    assert context.moved(tmp_path, ROOM) == {}
    (folder(tmp_path) / "moved.json").write_text(json.dumps({"from": "a", "at": 1000.0}))
    assert context.moved(tmp_path, ROOM, now=1000.0 + 14 * DAY - 1)["stands"]
    assert not context.moved(tmp_path, ROOM, now=1000.0 + 14 * DAY)["stands"]
    (folder(tmp_path) / "moved.json").write_text(json.dumps({"from": "a", "at": 1000.0, "back": 1001.0}))
    assert not context.moved(tmp_path, ROOM, now=1002.0)["stands"]
    assert context.carried(ROWS, SUMMARY) and not context.carried(ROWS, "nothing like it")
    assert not context.carried(None, SUMMARY) and not context.carried(ROWS, "")
    assert not context.carried(ROWS, LAST)                 # an assistant row's text is no message the room wrote


# D1: the command

def test_carried_wants_the_whole_text_never_its_first_characters_alone(tmp_path):
    text = "[recall pack] Filed items, newest first:\n- a made-up line that every pack of this room opens with\n- and the line only this one holds"
    row = lambda said: json.dumps({"type": "user", "message": {"role": "user", "content": said}}) + "\n"      # noqa: E731
    path = tmp_path / "session.jsonl"
    path.write_text(row(text[:80] + "\n- a line of an older pack"))                                    # the same opening, another pack
    assert len(text) > 80 and not context.carried(path, text)
    path.write_text(row(text[:80] + "\n- a line of an older pack") + row("a seed\n\n" + text + "\n\nthe message"))
    assert context.carried(path, text)


def test_summary_of_gives_none_and_never_raises_on_rows_in_a_shape_it_does_not_know(tmp_path):
    rows = fixture_rows()
    at = next(i for i, r in enumerate(rows) if r.get("subtype") == "compact_boundary")
    odd = {**rows[at], "compactMetadata": "not an object"}                  # the boundary's metadata another type
    assert context.summary_of(rows_file(tmp_path, [*rows[:at], odd, *rows[at + 1:]], "a.jsonl")) == ("", "")
    said = {**rows[5], "message": "not an object"}                          # the summary row's message another type
    assert context.summary_of(rows_file(tmp_path, [*rows[:5], said, *rows[6:]], "b.jsonl")) == ("", "")
    kept = {**rows[1], "message": ["not", "an", "object"]}                  # a row of the kept segment another type
    assert context.summary_of(rows_file(tmp_path, [rows[0], kept, *rows[2:]], "c.jsonl")) == ("", "")
    assert context.summary_of(rows_file(tmp_path, rows, "d.jsonl")) == (SUMMARY, LAST)                  # and the shape it knows, as ever


def test_carried_is_false_and_never_raises_on_a_row_in_a_shape_it_does_not_know(tmp_path):
    text = "[recall pack] Filed items, newest first:\n- a made-up line of a pack that a session's first message carried"
    path = tmp_path / "session.jsonl"
    path.write_text(json.dumps({"type": "user", "message": text}) + "\n")       # its message a string, not an object
    assert not context.carried(path, text)
    path.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")
    assert context.carried(path, text)


def test_the_asks_numbers_are_the_decisions_three_copies_ten_minutes_apart():
    assert (MOVE_TRIES, MOVE_RETRY_S) == (3, 600)           # as decided: a fourth forced copy, or two closer together, is a new decision


def test_a_seed_whose_sessions_name_could_not_be_written_is_still_owed_after_that_session_answers(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path, chan := Chan())
    moved_now(y, tmp_path, room)
    import yerk_ai.room as room_mod
    real, failed = room_mod.write_private, []

    def failing(path, data):
        if Path(path).name == "seed.json" and not failed:              # the fresh session's name into it, once (_seed_to)
            failed.append(1)
            raise OSError("disk full once")
        return real(path, data)
    monkeypatch.setattr(room_mod, "write_private", failing)
    say(y, room, "2", "answered with no seed")
    wait_idle(room)
    unnamed = bound(tmp_path)
    assert failed and not chan.replies[-1].startswith("echo: " + SEED_HEAD)       # a session the seed does not name gets none
    assert (folder(tmp_path) / "seed.json").is_file()                             # and its answer never ends the seed: still owed
    say(y, room, "3", "seeded now")
    wait_idle(room)
    assert chan.replies[-1].startswith("echo: " + SEED_HEAD) and bound(tmp_path) != unnamed
    assert not (folder(tmp_path) / "seed.json").exists()                          # gone at the answer of the session it names
    room.rp.close()


def test_each_refusal_says_why_and_writes_no_mark(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    assert room.freshen() == (False, words.FRESHEN_NONE)
    say(y, room, "1", "hello")
    wait_idle(room)
    assert room.freshen() == (False, words.FRESHEN_PACKLESS)          # a start without a pack: nothing to freshen
    old_start(tmp_path, room.rp.session_id)
    room.renew()
    assert room.freshen() == (False, words.FRESHEN_NEW)
    (folder(tmp_path) / "fresh-next").unlink()
    room.fresh_next = None
    (folder(tmp_path) / "seed.json").write_text(json.dumps({"from": "s"}))
    assert room.freshen() == (False, words.FRESHEN_SEED)
    (folder(tmp_path) / "seed.json").unlink()
    assert not (folder(tmp_path) / "freshen").exists()
    out = asyncio.run(y.room_freshen("no-such-room"))
    assert out == {"ok": False, "line": words.FRESHEN_NO_ROOM.format(room="no-such-room")}
    room.rp.close()


def test_the_mark_is_private_and_a_second_ask_is_told_it_was_asked(y, tmp_path, gate):
    room = old_room(y, tmp_path)
    ok, line = room.freshen()
    mark = folder(tmp_path) / "freshen"
    assert ok and line == words.FRESHEN_NOW and mode(mark) == 0o600 and abs(json.loads(mark.read_text())["asked"] - time.time()) < 30
    assert room.freshen() == (False, words.FRESHEN_ASKED)
    assert asyncio.run(y.room_freshen(ROOM))["line"] == words.FRESHEN_ASKED
    gate.set()
    until(lambda: (folder(tmp_path) / "seed.json").is_file())
    assert room.freshen() == (False, words.FRESHEN_SEED)


def test_a_quiet_room_copies_at_once_whatever_its_size(y, tmp_path):
    room = old_room(y, tmp_path)
    assert room.context < room.compact_at * room.window       # far under the idle compaction's line
    moved_now(y, tmp_path, room)
    assert len(forks(tmp_path)) == 1


def test_a_busy_room_copies_as_its_turn_ends(y, tmp_path):
    room = old_room(y, tmp_path)
    say(y, room, "2", "SLOW a turn that runs")
    until(lambda: room.reading)
    assert room.freshen() == (True, words.FRESHEN_LATER) and room.fork is None and not forks(tmp_path)
    until(lambda: (folder(tmp_path) / "seed.json").is_file())
    assert len(forks(tmp_path)) == 1


def test_the_mark_survives_a_restart_and_the_reaper_copies_a_marked_room_only(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    monkeypatch.setattr(Room, "idle_compact", lambda self, now=None, asked=False: False)   # the ask lands, no copy yet
    assert room.freshen() == (True, words.FRESHEN_LATER)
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
    assert not forks(tmp_path) and plain.fork is None
    (folder(tmp_path) / "freshen.aside").rename(folder(tmp_path) / "freshen")
    plain.grown = True
    reap(again, plain, idle=IDLE)                           # marked: the sizes waived
    until(lambda: (folder(tmp_path) / "seed.json").is_file())
    assert len(forks(tmp_path)) == 1 and bound(tmp_path) == old
    until(lambda: not plain.busy)


# D2: the take of a marked room

def test_a_marked_rooms_copy_is_moved_never_adopted_and_its_transcript_kept(y, tmp_path, caplog):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    with caplog.at_level(logging.INFO, logger="yerk.room"):
        seed = moved_now(y, tmp_path, room)
        until(lambda: any("and moved" in m for m in caplog.messages))     # said after the row
    moved = json.loads((folder(tmp_path) / "moved.json").read_text())
    copy = seed["copy"]
    assert mode(folder(tmp_path) / "seed.json") == mode(folder(tmp_path) / "moved.json") == 0o600
    assert (seed["from"], seed["summary"], seed["last_reply"], seed["tail"]) == (old, SUMMARY, LAST, "")
    assert Path(seed["copy_transcript"]).is_file() and Path(seed["copy_transcript"]).stem == copy
    assert (moved["from"], moved["copy"], moved["copy_transcript"], moved["to"], moved["from_account"]) == (old, copy, seed["copy_transcript"], "", "one")
    assert Path(moved["from_transcript"]).name == f"{old}.jsonl"
    assert bound(tmp_path) == old and room.rp is None                     # nothing adopted, the old process closed
    assert not (folder(tmp_path) / "freshen").exists() and not (folder(tmp_path) / "copy-tail").exists()
    assert not (folder(tmp_path) / "pack-owed").exists()
    row = next(r for r in y.ledger.rows(5) if r["session_id"] == copy)
    assert row["outcome"] == "compacted" and row["note"].startswith("copy moved: compacted in ")
    assert f"summary {context.chars(SUMMARY)} chars, 0 turn(s) overtook it, tail 0 chars" in row["note"]
    assert any("and moved" in m for m in caplog.messages)
    until(lambda: not any(p.alive() for p in [] ))
    time.sleep(0.5)
    assert Path(seed["copy_transcript"]).is_file()                       # ended, never discarded


def test_an_unmarked_rooms_copy_holding_a_summary_is_adopted_as_ever(y, tmp_path):
    room = old_room(y, tmp_path)
    with room.lock:
        room._fork_off("a turn ended")
    until(lambda: forks(tmp_path) and room.fork is None and room.rp is not None and bound(tmp_path) != y.ledger.rows(5)[-1]["session_id"])
    copy = forks(tmp_path)[0][forks(tmp_path)[0].index("--session-id") + 1]
    until(lambda: bound(tmp_path) == copy)
    assert context.summary_of(Path(SessionTable(tmp_path / "sessions.json").get(ROOM)["transcript"]))[0] == SUMMARY
    assert not (folder(tmp_path) / "seed.json").exists() and not (folder(tmp_path) / "moved.json").exists()
    assert next(r for r in y.ledger.rows(5) if r["session_id"] == copy)["note"].startswith("copy taken:")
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
    copy = forks(tmp_path)[0][forks(tmp_path)[0].index("--session-id") + 1]
    until(lambda: bound(tmp_path) == copy)                              # adopted as ever, its summary in it or not
    assert not (folder(tmp_path) / "seed.json").exists() and not (folder(tmp_path) / "moved.json").exists() and (other / "freshen").is_file()
    room.rp.close()


def test_a_copy_with_no_summary_is_adopted_as_main_adopts_it_and_the_mark_stays(y, tmp_path, monkeypatch, caplog):
    rows = [r for r in fixture_rows() if not r.get("isCompactSummary")]
    monkeypatch.setenv("FAKE_CLAUDE_TRANSCRIPT", str(rows_file(tmp_path, rows)))
    room = old_room(y, tmp_path)
    with caplog.at_level(logging.INFO, logger="yerk.room"):
        assert room.freshen()[0]
        until(lambda: room.fork is None and bound(tmp_path) != y.ledger.rows(5)[-1]["session_id"] and forks(tmp_path))
        until(lambda: any("compacted on a copy" in m for m in caplog.messages))
    copy = forks(tmp_path)[0][forks(tmp_path)[0].index("--session-id") + 1]
    assert bound(tmp_path) == copy == room.rp.session_id and (folder(tmp_path) / "freshen").is_file()
    assert not (folder(tmp_path) / "seed.json").exists() and not (folder(tmp_path) / "moved.json").exists()
    assert next(r for r in y.ledger.rows(5) if r["session_id"] == copy)["note"].startswith("copy taken:")
    assert any("holds no summary" in m for m in caplog.messages)
    room.rp.close()


def test_a_marked_room_whose_session_began_without_a_pack_is_adopted_and_the_mark_goes(y, tmp_path, caplog):
    room = y.add_room(ROOM, Chan())
    say(y, room, "1", "hello")
    wait_idle(room)
    (folder(tmp_path) / "freshen").write_text("1")                  # left from before its session started fresh
    with caplog.at_level(logging.INFO, logger="yerk.room"):
        assert room.idle_compact(asked=True)
        until(lambda: forks(tmp_path) and room.fork is None and not (folder(tmp_path) / "freshen").exists())
        until(lambda: any("compacted on a copy" in m for m in caplog.messages))
    copy = forks(tmp_path)[0][forks(tmp_path)[0].index("--session-id") + 1]
    assert bound(tmp_path) == copy and not (folder(tmp_path) / "seed.json").exists() and not (folder(tmp_path) / "moved.json").exists()
    assert any("nothing to move" in m for m in caplog.messages)
    room.rp.close()


def test_a_moved_room_makes_no_copy_while_its_seed_waits(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    room.grown, room.context = True, room.window              # past every line: only the waiting seed holds it back
    assert not room.idle_compact(now=time.time() + IDLE) and not room.idle_compact(asked=True)
    room._start(y.accounts[0])                                      # a live process to copy from
    with room.lock:
        room._fork_off("a turn mid-turn")
    assert room.fork is None
    room.rp.close()
    room.rp = None
    assert room._stale(RoomProcess(room.spec(), y.accounts[0], tmp_path)) == "the next run starts a fresh session"
    with room.lock:
        assert room._ended() is False
    assert len(forks(tmp_path)) == 1


def test_a_start_on_the_old_session_waits_for_the_moved_rooms_old_process_to_let_its_lock_go(y, tmp_path, monkeypatch):
    room, real, closing = old_room(y, tmp_path), RoomProcess.close, threading.Event()
    old = room.rp

    def slow(self):
        if self is old:
            closing.set()
            time.sleep(0.5)                                             # a process that takes its time to exit
        return real(self)
    monkeypatch.setattr(RoomProcess, "close", slow)
    moved_now(y, tmp_path, room)
    until(closing.is_set)
    assert bound(tmp_path) == old.session_id and not room.exited.is_set()      # still the room's session: its lock is held
    room._start(y.accounts[0])                                          # as `--back` then a message would: it waits, never SessionBusy
    assert room.rp.session_id == old.session_id and room.exited.is_set()
    room.rp.close()


def test_a_fresh_start_with_no_seed_leaves_the_mark_for_the_copys_take(y, tmp_path, gate):
    room = old_room(y, tmp_path)
    (folder(tmp_path) / "freshen").write_text("1")
    room.fresh_next = REFUSAL_RECAP                                 # a refusal fallback's fresh start, no move made
    say(y, room, "2", "on a fresh session")
    wait_idle(room)
    assert (folder(tmp_path) / "freshen").is_file() and not (folder(tmp_path) / "seed.json").exists()     # its end's copy held at the gate
    gate.set()
    settled(room)                                                   # and the take has the mark: nothing to move, that session has no pack
    assert not (folder(tmp_path) / "freshen").exists() and not (folder(tmp_path) / "seed.json").exists()
    room.rp.close()


def test_new_while_a_seed_or_the_mark_stands_removes_both(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    (folder(tmp_path) / "freshen").write_text("1")
    room.renew()
    assert not (folder(tmp_path) / "seed.json").exists() and not (folder(tmp_path) / "freshen").exists()
    say(y, room, "2", "after new")
    wait_idle(room)
    assert SEED_HEAD not in room.channel.replies[-1] and room.channel.replies[-1].startswith("echo: (Yerk AI: the owner asked")
    room.rp.close()


# D3: the fresh session's first message

def test_the_first_message_is_seed_tail_recap_pack_text_and_the_seed_kept_before_its_write(y, tmp_path, gate, monkeypatch):
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    assert room.freshen()[0]
    say(y, room, "2", "SLOW said while it compacted")
    until(lambda: room.reading)
    gate.set()
    until(lambda: (folder(tmp_path) / "seed.json").is_file())
    wait_idle(room)
    seed = json.loads((folder(tmp_path) / "seed.json").read_text())
    assert seed["tail"].startswith(TAIL_HEAD) and "owner: SLOW said while it compacted" in seed["tail"]
    room.fresh_next = REFUSAL_RECAP                                   # a recap due as well, as a refusal fallback leaves one
    at_write, real = [], Room._write

    def write(self, msg, recap=None, folded=False):
        sid = self.rp.session_id
        at_write.append(((folder(tmp_path) / "starts" / f"{sid}.seed").is_file(), (folder(tmp_path) / "seed.json").is_file()))
        return real(self, msg, recap, folded)
    monkeypatch.setattr(Room, "_write", write)
    say(y, room, "3", "the text")
    wait_idle(room)
    new = room.rp.session_id
    part1 = "\n\n".join([SEED_HEAD, SUMMARY, SEED_LAST, LAST])
    assert chan.replies[-1] == "echo: " + "\n\n".join([part1, seed["tail"], REFUSAL_RECAP, PACK, "the text"])
    kept = folder(tmp_path) / "starts" / f"{new}.seed"
    assert kept.read_bytes() == part1.encode() and mode(kept) == 0o600 and at_write == [(True, True)]
    assert new != old and bound(tmp_path) == new
    assert json.loads((folder(tmp_path) / "moved.json").read_text())["to"] == new
    assert not (folder(tmp_path) / "seed.json").exists() and not (folder(tmp_path) / "pack-owed").exists()
    recs = [json.loads(x) for x in (folder(tmp_path) / "assembled.jsonl").read_text().splitlines()]
    s = [r for r in recs if r["event"] == "seed"]
    assert len(s) == 1 and s[0]["session_id"] == new and s[0]["text"] == "" and s[0]["chars"] == 0
    assert s[0]["parts"] == {"summary": context.chars(SUMMARY), "last_reply": context.chars(LAST), "tail": context.chars(seed["tail"])}
    assert not any(g.startswith(SEED_HEAD) for g in room.evidence.given)            # never given to the evidence
    say(y, room, "4", "and the next")
    wait_idle(room)
    assert chan.replies[-1] == "echo: and the next"
    room.rp.close()


def test_seed_json_names_the_new_session_before_its_write(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path, chan := Chan())
    moved_now(y, tmp_path, room)
    seen, real = [], Room._write

    def write(self, msg, recap=None, folded=False):
        seen.append(json.loads((folder(tmp_path) / "seed.json").read_text())["to"] == self.rp.session_id == bound(tmp_path))
        return real(self, msg, recap, folded)
    monkeypatch.setattr(Room, "_write", write)
    say(y, room, "2", "/compact as a first message")
    wait_idle(room)
    assert seen == [True]
    assert chan.replies[-1].startswith("echo: " + SEED_HEAD) and chan.replies[-1].endswith(f"{PACK}\n\n/compact as a first message")
    assert "\n\n".join([SEED_HEAD, SUMMARY, SEED_LAST, LAST]) in chan.replies[-1]
    room.rp.close()


def test_a_rerun_to_the_same_process_goes_bare_and_a_new_process_writes_it_again(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    room._start(y.accounts[0], fresh=True)
    room._seed_to(room.rp.session_id)
    first = room._seed_due()
    assert first is not None and first[0].startswith(SEED_HEAD) and first[1] == ""
    with room.lock:
        room._seed_given(first[0], first[2])
    assert room._seed_due() is None                                 # the same process: bare
    other = room.rp
    room.rp = RoomProcess(room.spec(), y.accounts[0], tmp_path)
    room.rp.session_id = "another-session"
    assert room._seed_due() is None                                 # never a session seed.json does not name
    room.rp = other
    sid = room.rp.session_id
    room.rp.close()
    room.rp = RoomProcess(room.spec(), y.accounts[0], tmp_path)     # a new process for that session, seed.json standing
    room.rp.session_id = sid
    assert room._seed_due()[0] == first[0]
    room._seed_taken(sid)
    assert room._seed_due() is None and not (folder(tmp_path) / "seed.json").exists()


def test_a_seed_with_no_last_reply_says_so(y, tmp_path, monkeypatch):
    rows = json.loads(json.dumps(fixture_rows()))
    del rows[4]["compactMetadata"]["preservedSegment"]
    monkeypatch.setenv("FAKE_CLAUDE_TRANSCRIPT", str(rows_file(tmp_path, rows)))
    room = old_room(y, tmp_path, chan := Chan())
    assert moved_now(y, tmp_path, room)["last_reply"] == ""
    say(y, room, "2", "hi")
    wait_idle(room)
    assert chan.replies[-1].startswith("echo: " + "\n\n".join([SEED_HEAD, SUMMARY, SEED_NO_LAST, PACK, "hi"]))
    room.rp.close()


def test_the_first_message_at_real_size_is_written_once_proven_received_and_both_marks_go(y, tmp_path, monkeypatch, gate):
    rows = fixture_rows()
    head = SUMMARY[:200]
    rows[5]["message"]["content"] = head + "x" * (53152 - len(head) - len(SUMMARY[-600:])) + SUMMARY[-600:]
    assert len(rows[5]["message"]["content"]) == 53152
    monkeypatch.setenv("FAKE_CLAUDE_TRANSCRIPT", str(rows_file(tmp_path, rows)))
    room = old_room(y, tmp_path, chan := Chan())
    big = "[recall pack] Filed items, newest first:\n" + "".join(f"- line {i:06d} " + "y" * 80 + "\n" for i in range(4500))
    big = big[:414250]
    room.pack = lambda: big
    assert room.freshen()[0]
    say(y, room, "2", "SLOW said while it compacted")
    until(lambda: room.reading)
    gate.set()
    until(lambda: (folder(tmp_path) / "seed.json").is_file())
    wait_idle(room)
    lines, send = [], RoomProcess.send
    monkeypatch.setattr(RoomProcess, "send", lambda self, text: lines.append(text) or send(self, text))
    say(y, room, "3", "the text at size")
    wait_idle(room, 60)
    first = chan.replies[-1].removeprefix("echo: ")
    assert len(lines) == 1 and lines[0] == first and first.endswith(big + "\n\nthe text at size")
    assert first.startswith(SEED_HEAD) and rows[5]["message"]["content"] in first and TAIL_HEAD in first
    assert len(first) > 53152 + 414250
    assert not (folder(tmp_path) / "seed.json").exists() and not (folder(tmp_path) / "pack-owed").exists()
    assert y.ledger.rows(1)[0]["outcome"] == "ok"
    room.rp.close()


# D4: the hook reads the message, never the seed

def test_the_hook_searches_the_tail_recap_and_text_never_the_seed(tmp_path):
    sid, asked = "s-moved", []
    starts = folder(tmp_path) / "starts"
    starts.mkdir(parents=True)
    seed = "\n\n".join([SEED_HEAD, SUMMARY, SEED_LAST, LAST])
    (starts / f"{sid}.seed").write_bytes(seed.encode())
    (starts / f"{sid}.pack").write_bytes(PACK.encode())
    tail = f"{TAIL_HEAD}\n\n[2026-01-01 00:00:00] owner: hi\n[2026-01-01 00:00:01] the room: hello"

    def recall(room, prompt):
        asked.append(prompt)
        return [], [], [], []
    for prompt, own in (("\n\n".join([seed, tail, PACK, "the text"]), f"{tail}\n\nthe text"),
                        (seed[:-3] + "\n\nlater", seed[:-3] + "\n\nlater")):
        hooks.user_prompt_submit({"session_id": sid, "prompt": prompt}, tmp_path, rooms(EXAMPLE_PRIVATE), lambda r, p: ("owner", None),
                                 budgets(), recall=recall, room=ROOM)
        rec = json.loads((folder(tmp_path) / "assembled.jsonl").read_text().splitlines()[-1])
        assert asked[-1] == own and rec["prompt_chars"] == len(own)


# D5: the way back

def test_back_binds_the_old_session_removes_the_seeds_marks_and_counts_the_new_sessions_turns(y, tmp_path):
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    moved_now(y, tmp_path, room)
    say(y, room, "2", "on the new one")
    wait_idle(room)
    new = room.rp.session_id
    (folder(tmp_path) / "pack-owed").write_text(json.dumps({"session_id": new}))
    (folder(tmp_path) / "copy-tail").write_text(json.dumps({"session_id": new, "text": "t"}))
    ok, line = room.back()
    assert ok and line == words.BACK_DONE.format(n=1)
    row = SessionTable(tmp_path / "sessions.json").get(ROOM)
    assert row["session_id"] == old and Path(row["transcript"]).name == f"{old}.jsonl" and room.rp is None
    assert not (folder(tmp_path) / "pack-owed").exists() and not (folder(tmp_path) / "copy-tail").exists()
    assert json.loads((folder(tmp_path) / "moved.json").read_text())["back"] > 0
    assert room.back() == (False, words.BACK_ALREADY)
    say(y, room, "3", "back again")
    wait_idle(room)
    argv = json.loads((tmp_path / "argv.jsonl").read_text().splitlines()[-1])["argv"]
    assert room.rp.session_id == old and argv[argv.index("--resume") + 1] in (old, row["transcript"])
    assert chan.replies[-1] == "echo: back again"
    room.rp.close()


def test_back_is_refused_mid_turn_with_no_move_and_on_the_fifteenth_day(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    assert room.back() == (False, words.BACK_NONE)
    folder(tmp_path).mkdir(parents=True, exist_ok=True)
    (folder(tmp_path) / "moved.json").write_text(json.dumps({"from": "a", "at": time.time() - 14 * DAY - 1}))
    assert room.back() == (False, words.BACK_OLD.format(days=14))
    (folder(tmp_path) / "moved.json").write_text(json.dumps({"from": "a", "at": time.time()}))
    room.busy = True
    assert room.back() == (False, words.BACK_BUSY)
    room.busy = False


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
    (room_dir / "moved.json").write_text(json.dumps({"from": "from-sid", "at": time.time() - 14 * DAY}))
    kept_start(room_dir, built, "one-more")
    assert not (room_dir / "starts" / "from-sid.md").exists() and not (room_dir / "starts" / "from-sid.seed").exists()


def test_the_reaper_removes_the_record_and_the_copys_transcript_only_once_the_move_stops_standing(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    copy = tmp_path / "cfg1" / "c-sid.jsonl"
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text("{}\n")
    rec = {"from": "f", "copy": "c-sid", "copy_transcript": str(copy), "to": "t", "at": time.time() - 14 * DAY + 60}
    folder(tmp_path).mkdir(parents=True, exist_ok=True)
    (folder(tmp_path) / "moved.json").write_text(json.dumps(rec))
    assert not room.moved_sweep() and copy.is_file()
    assert room.moved_sweep(now=time.time() + 120) and not copy.exists() and not (folder(tmp_path) / "moved.json").exists()


def test_retention_keeps_both_transcripts_a_standing_move_names(tmp_path):
    keep = retention.moving(tmp_path, [folder(tmp_path)], time.time())
    assert keep == set()
    folder(tmp_path).mkdir(parents=True)
    (folder(tmp_path) / "moved.json").write_text(json.dumps({"from": "f-sid", "copy": "c-sid", "at": time.time()}))
    assert retention.moving(tmp_path, [folder(tmp_path)], time.time()) == {"f-sid", "c-sid"}
    assert retention.moving(tmp_path, [folder(tmp_path)], time.time() + 15 * DAY) == set()


# the pairs of writes: a failure between the two, then a restart, leaves the room not moved or moved with its seed owed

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


def seeded_next(again, r, tmp_path, text="after the restart"):
    """The next message: a fresh session, its first message the seed; the room bound to it, nothing owed after it."""
    say(again, r, "9", text)
    wait_idle(r)
    first = r.channel.replies[-1]
    assert first.startswith("echo: " + SEED_HEAD) and first.endswith(f"{PACK}\n\n{text}") and bound(tmp_path) == r.rp.session_id
    assert not (folder(tmp_path) / "seed.json").exists() and json.loads((folder(tmp_path) / "moved.json").read_text())["to"] == r.rp.session_id
    r.rp.close()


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
    assert (folder(tmp_path) / "freshen").is_file() and not (folder(tmp_path) / "seed.json").exists() and bound(tmp_path) == old
    again, r = restart(room, tmp_path)
    reap(again, r, idle=IDLE)                                       # the failed copy was the ask's first try: the next waits
    assert not (folder(tmp_path) / "seed.json").is_file() and json.loads((folder(tmp_path) / "freshen").read_text())["tries"] == 1
    later(tmp_path)
    reap(again, r, idle=IDLE)
    until(lambda: (folder(tmp_path) / "seed.json").is_file())
    until(lambda: not r.busy)
    seeded_next(again, r, tmp_path)


def later(tmp_path, s=MOVE_RETRY_S):
    """The clock moved on `s` seconds for the mark: its last copy made that much earlier."""
    mark = folder(tmp_path) / "freshen"
    held = json.loads(mark.read_text())
    mark.write_text(json.dumps({**held, "last": held["last"] - s}))


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_pair_the_mark_and_seed_json(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    import yerk_ai.room as room_mod
    real, done = room_mod.write_private, []

    def failing(path, data):
        if Path(path).name == "seed.json" and not done:
            done.append(1)
            raise OSError("disk full once")
        return real(path, data)
    monkeypatch.setattr(room_mod, "write_private", failing)
    assert room.freshen()[0]
    until(lambda: done and room.fork is None and bound(tmp_path) != old)   # not moved: the copy taken as ever, the mark kept
    assert (folder(tmp_path) / "freshen").is_file() and not (folder(tmp_path) / "seed.json").exists()
    assert not (folder(tmp_path) / "moved.json").exists() and room.rp.session_id == bound(tmp_path)
    again, r = restart(room, tmp_path)
    r.grown = True
    later(tmp_path)
    reap(again, r, idle=IDLE)
    until(lambda: (folder(tmp_path) / "seed.json").is_file())
    until(lambda: not r.busy)
    seeded_next(again, r, tmp_path)


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_pair_the_way_back_is_written_before_the_seed_and_goes_again_when_the_seeds_write_fails(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    import yerk_ai.room as room_mod
    real, wrote, fail = room_mod.write_private, [], [1]

    def spy(path, data):
        wrote.append(Path(path).name)
        if Path(path).name == "seed.json" and fail:
            fail.pop()
            raise OSError("disk full once")
        return real(path, data)
    monkeypatch.setattr(room_mod, "write_private", spy)
    assert room.freshen()[0]
    until(lambda: "seed.json" in wrote and room.fork is None)
    assert wrote.index("moved.json") < wrote.index("seed.json")     # a death between the two leaves a record, never a move with no way back
    assert not (folder(tmp_path) / "moved.json").exists() and not (folder(tmp_path) / "seed.json").exists()    # not moved: no record stands
    assert (folder(tmp_path) / "freshen").is_file() and not context.moved(tmp_path, ROOM)
    until(lambda: bound(tmp_path) != old and room.rp is not None and room.rp.session_id == bound(tmp_path))   # taken as ever


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_pair_seed_json_and_the_copys_end(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    done = once(monkeypatch, RoomProcess, "retire")
    seed = moved_now(y, tmp_path, room)
    until(lambda: done)
    again, r = restart(room, tmp_path)
    seeded_next(again, r, tmp_path)
    assert Path(seed["copy_transcript"]).is_file()


def test_pair_the_session_tables_bind_and_to(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    done = once(monkeypatch, Room, "_seed_to")
    say(y, room, "2", "lost to the failure")
    until(lambda: done and (y.ledger.inbound_get("2") or {}).get("state") == "failed")   # the crashed turn's rows closed
    wait_idle(room)
    lost = bound(tmp_path)
    assert json.loads((folder(tmp_path) / "seed.json").read_text()).get("to", "") == ""
    again, r = restart(room, tmp_path)
    seeded_next(again, r, tmp_path)
    assert bound(tmp_path) != lost


def test_pair_the_kept_seed_and_the_write(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    done = once(monkeypatch, Room, "_write")
    say(y, room, "2", "never written")
    until(lambda: done and (y.ledger.inbound_get("2") or {}).get("state") == "failed")
    wait_idle(room)
    to = json.loads((folder(tmp_path) / "seed.json").read_text())["to"]
    assert (folder(tmp_path) / "starts" / f"{to}.seed").is_file() and bound(tmp_path) == to
    again, r = restart(room, tmp_path)
    seeded_next(again, r, tmp_path)
    assert bound(tmp_path) == to                                   # the same session, resumed, owed its seed


def test_pair_the_receipt_and_seed_jsons_removal(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    done = once(monkeypatch, Room, "_seed_taken")
    say(y, room, "2", "taken, not marked")
    until(lambda: done and (y.ledger.inbound_get("2") or {}).get("state") == "failed")
    wait_idle(room)                                   # the receipt read, the daemon gone before seed.json went
    to = json.loads((folder(tmp_path) / "seed.json").read_text())["to"]
    assert (folder(tmp_path) / "starts" / f"{to}.seed").is_file() and bound(tmp_path) == to
    again, r = restart(room, tmp_path, chan2 := Chan())
    say(again, r, "3", "after the restart")
    wait_idle(r)
    assert r.rp.session_id == to == bound(tmp_path) and not (folder(tmp_path) / "seed.json").exists()
    assert chan2.replies[-1] == "echo: after the restart"            # carried already (context.carried): never twice
    r.rp.close()


def test_pair_backs_bind_and_back(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    moved_now(y, tmp_path, room)
    say(y, room, "2", "on the new one")
    wait_idle(room)
    import yerk_ai.room as room_mod
    real = room_mod.write_private
    done = []

    def failing(path, data):
        if Path(path).name == "moved.json" and not done:
            done.append(1)
            raise OSError("disk full once")
        return real(path, data)
    monkeypatch.setattr(room_mod, "write_private", failing)
    with pytest.raises(OSError):
        room.back()
    assert bound(tmp_path) == old and not (folder(tmp_path) / "seed.json").exists()
    assert not json.loads((folder(tmp_path) / "moved.json").read_text()).get("back")
    again, r = restart(room, tmp_path, chan := Chan())
    say(again, r, "3", "resumed")
    wait_idle(r)
    assert r.rp.session_id == old and chan.replies[-1] == "echo: resumed"
    assert r.back()[0] and bound(tmp_path) == old


# D6: the map says it

def test_the_maps_start_line_says_the_move_its_way_back_and_its_last_day():
    from datetime import datetime, timezone
    at = 1764600000.0
    k = {"built": at, "upto": None, "packless": True}
    plain = context.built_line(k, timezone.utc)
    rec = {"at": at, "since": at + DAY, "stands": True, "until": at + 15 * DAY}
    day = lambda x: datetime.fromtimestamp(x, timezone.utc).strftime("%a %Y-%m-%d")     # noqa: E731
    assert context.built_line(k, timezone.utc, rec, ROOM) == plain + (
        f" The room moved to a new session on {day(at)}; the way back is `yerk room freshen {ROOM} --back`, until {day(at + 15 * DAY - 1)}.")
    assert context.built_line(k, timezone.utc, {**rec, "since": None}, ROOM) == plain + (
        f" The room moved to a new session on {day(at)}; the way back is `yerk room freshen {ROOM} --back`, for 14 days from the new "
        "session's first answer.")
    assert context.built_line(k, timezone.utc, {**rec, "stands": False}, ROOM) == plain == context.built_line(k, timezone.utc, {}, ROOM)


# the finish: what a cold read found, closed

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


def settled(room):
    """Nothing runs, waits or is half taken: read under the room's lock, since a copy's last step clears `fork` and writes the move's
    seed.json in one hold of it, and a look between the two (red on the box Dec 2, 7 and 15) had the test's own file written over."""
    def quiet():
        with room.lock:
            return room.fork is None and room.ready is None and not room.busy
    until(quiet)


def no_summary(monkeypatch):
    import yerk_ai.room as room_mod
    monkeypatch.setattr(room_mod, "summary_of", lambda p, since=0.0: ("", ""))


def test_a_hop_on_the_seeded_first_message_seeds_the_session_it_lands_on(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path, chan := Chan())
    moved_now(y, tmp_path, room)
    room.accounts.append(Account("two", tmp_path / "cfg2"))
    monkeypatch.setenv("FAKE_CLAUDE_FAIL_DIRS", str(tmp_path / "cfg1"))     # account one rate limited on this turn
    say(y, room, "2", "first after the move")
    wait_idle(room)
    last = chan.replies[-1]
    assert last.startswith("echo: " + "\n\n".join([SEED_HEAD, SUMMARY, SEED_LAST, LAST])) and last.endswith(f"{PACK}\n\nfirst after the move")
    assert not (folder(tmp_path) / "seed.json").exists() and (folder(tmp_path) / "starts" / f"{bound(tmp_path)}.seed").is_file()
    assert json.loads((folder(tmp_path) / "moved.json").read_text())["to"] == bound(tmp_path) == room.rp.session_id
    assert room.rp.account.name == "two"
    room.rp.close()


def test_seed_json_stands_past_the_receipt_and_goes_at_the_answer(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path, Chan())
    moved_now(y, tmp_path, room)
    seen, real = [], RoomProcess.record

    def record(self, turn, inbound=None, **k):
        if inbound:                               # the receipt is read: the turn's row, before its outcome is acted on
            seen.append((folder(tmp_path) / "seed.json").is_file())
        return real(self, turn, inbound, **k)
    monkeypatch.setattr(RoomProcess, "record", record)
    say(y, room, "2", "seeded")
    wait_idle(room)
    assert seen == [True] and not (folder(tmp_path) / "seed.json").exists()
    room.rp.close()


def test_a_failed_first_turn_keeps_the_seed_owed_and_the_next_answer_never_writes_it_twice(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path, chan := Chan())
    moved_now(y, tmp_path, room)
    monkeypatch.setenv("FAKE_CLAUDE_FAIL_DIRS", str(tmp_path / "cfg1"))     # the only account rate limited: the turn fails
    say(y, room, "2", "fails")
    until(lambda: (y.ledger.inbound_get("2") or {}).get("state") == "failed")
    wait_idle(room)
    to = json.loads((folder(tmp_path) / "seed.json").read_text())["to"]
    assert to == bound(tmp_path)
    monkeypatch.delenv("FAKE_CLAUDE_FAIL_DIRS")
    y.cooldowns.clear("one")
    say(y, room, "3", "answered")
    wait_idle(room)
    assert room.rp.session_id == to and chan.replies[-1] == "echo: answered"
    assert not (folder(tmp_path) / "seed.json").exists()
    transcript = next((tmp_path / "cfg1" / "projects").glob(f"*/{to}.jsonl")).read_text()
    assert transcript.count(json.dumps(SEED_HEAD)[1:40]) == 1
    room.rp.close()


def test_a_fresh_retry_of_a_seeded_session_is_seeded_with_its_recap(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path, chan := Chan())
    moved_now(y, tmp_path, room)
    monkeypatch.setenv("FAKE_CLAUDE_FAIL_DIRS", str(tmp_path / "cfg1"))
    say(y, room, "2", "fails")
    until(lambda: (y.ledger.inbound_get("2") or {}).get("state") == "failed")
    wait_idle(room)
    lost = bound(tmp_path)
    monkeypatch.delenv("FAKE_CLAUDE_FAIL_DIRS")
    y.cooldowns.clear("one")
    monkeypatch.setenv("FAKE_CLAUDE_MISSING", "1")                           # that session cannot be resumed
    recap = RESUME_RECAP.format(last=room.last_reply)
    say(y, room, "3", "retried fresh")
    wait_idle(room)
    assert bound(tmp_path) != lost and chan.replies[-1] == "echo: " + "\n\n".join([SEED_HEAD, SUMMARY, SEED_LAST, LAST, recap, PACK,
                                                                                    "retried fresh"])
    assert not (folder(tmp_path) / "seed.json").exists() and json.loads((folder(tmp_path) / "moved.json").read_text())["to"] == bound(tmp_path)
    room.rp.close()


def test_a_tail_owed_to_the_old_session_rides_the_seed_ahead_of_the_new_one_and_waits_for_the_way_back(y, tmp_path, gate):
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    owed = f"{TAIL_HEAD}\n\n[2026-01-01 00:00:00] owner: OWED-LINE\n[2026-01-01 00:00:01] the room: owed reply"
    assert room.freshen()[0]
    say(y, room, "2", "SLOW said while it compacted")
    until(lambda: room.reading)                                     # written: a tail owed to the old session now waits beside
    (folder(tmp_path) / "copy-tail").write_text(json.dumps({"session_id": old, "text": owed}))   # the copy's new one
    gate.set()
    until(lambda: (folder(tmp_path) / "seed.json").is_file())
    wait_idle(room)
    tail = json.loads((folder(tmp_path) / "seed.json").read_text())["tail"]
    new = tail.removeprefix(owed + "\n\n")
    assert new != tail and new.startswith(TAIL_HEAD) and "SLOW said while it compacted" in new and "OWED-LINE" not in new
    say(y, room, "3", "first after the move")
    wait_idle(room)
    assert chan.replies[-1] == "echo: " + "\n\n".join([SEED_HEAD, SUMMARY, SEED_LAST, LAST, owed, new, PACK, "first after the move"])
    assert (folder(tmp_path) / "back-tail").is_file() and not (folder(tmp_path) / "copy-tail").exists()
    assert room.back()[0]
    assert (folder(tmp_path) / "copy-tail").is_file() and not (folder(tmp_path) / "back-tail").exists()
    say(y, room, "4", "back on the old one")
    wait_idle(room)
    assert room.rp.session_id == old and chan.replies[-1] == f"echo: {owed}\n\nback on the old one"
    say(y, room, "5", "once only")
    wait_idle(room)
    assert chan.replies[-1] == "echo: once only"
    assert not (folder(tmp_path) / "copy-tail").exists() and not (folder(tmp_path) / "back-tail").exists()
    room.rp.close()


def test_the_note_after_a_safety_stop_says_what_happened_and_nothing_of_the_person():
    assert REFUSAL_RECAP == ("(Yerk AI: this is a new session, so the earlier one's messages are not in this context. An automated safety check stopped a "
                             "response there, and another model finished that turn. If asked, say that much and do not guess why. It says nothing about the "
                             "person or about what is asked now.)")


def test_a_tail_of_another_session_stays_out_of_the_seed_and_goes_as_ever(y, tmp_path):
    room = old_room(y, tmp_path, chan := Chan())
    (folder(tmp_path) / "copy-tail").write_text(json.dumps({"session_id": "another-session", "text": "NOT-OURS"}))
    seed = moved_now(y, tmp_path, room)
    assert seed["tail"] == ""
    say(y, room, "2", "first after the move")
    wait_idle(room)
    assert chan.replies[-1] == "echo: " + "\n\n".join([SEED_HEAD, SUMMARY, SEED_LAST, LAST, PACK, "first after the move"])
    assert not (folder(tmp_path) / "copy-tail").exists() and not (folder(tmp_path) / "back-tail").exists()
    room.rp.close()


def test_the_sweep_removes_a_tail_kept_for_a_way_back_no_longer_there(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    folder(tmp_path).mkdir(parents=True, exist_ok=True)
    (folder(tmp_path) / "moved.json").write_text(json.dumps({"from": "a", "to": "b", "at": time.time(), "back": time.time()}))
    (folder(tmp_path) / "back-tail").write_text(json.dumps({"session_id": "a", "text": "t"}))
    assert room.moved_sweep() and not (folder(tmp_path) / "back-tail").exists() and not (folder(tmp_path) / "moved.json").exists()


def test_an_ask_makes_one_copy_in_ten_minutes_three_at_most_and_the_rooms_own_copy_is_moved_after(y, tmp_path, monkeypatch):
    no_summary(monkeypatch)
    room = old_room(y, tmp_path)
    assert room.freshen() == (True, words.FRESHEN_NOW)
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
    assert len(forks(tmp_path)) == MOVE_TRIES == mark["tries"] and not (folder(tmp_path) / "seed.json").exists()
    import yerk_ai.room as room_mod
    monkeypatch.setattr(room_mod, "summary_of", context.summary_of)
    room.window, room.precompact_within = 1_000_000, 1.0             # the room's own copy band, as its size makes it
    say(y, room, "c", "a turn in the band CONTEXT:30000")
    wait_idle(room)
    until(lambda: (folder(tmp_path) / "seed.json").is_file() and not (folder(tmp_path) / "freshen").exists())      # the mark goes a step after the seed is there
    assert len(forks(tmp_path)) == MOVE_TRIES + 1 and not (folder(tmp_path) / "freshen").exists()
    settled(room)


def test_a_second_ask_counts_again_once_the_tries_are_spent_and_is_told_it_was_asked_before(y, tmp_path, monkeypatch):
    no_summary(monkeypatch)
    room = old_room(y, tmp_path)
    assert room.freshen() == (True, words.FRESHEN_NOW)
    until(lambda: len(forks(tmp_path)) == 1)
    settled(room)
    assert room.freshen() == (False, words.FRESHEN_ASKED)
    mark = folder(tmp_path) / "freshen"
    mark.write_text(json.dumps({**json.loads(mark.read_text()), "tries": MOVE_TRIES, "last": time.time()}))
    assert room.freshen() == (True, words.FRESHEN_NOW)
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


@pytest.mark.parametrize("name", ["seed.json", "moved.json"])
def test_a_failed_move_write_at_a_turns_end_posts_nothing_and_the_copy_is_taken(y, tmp_path, gate, monkeypatch, name):
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    done = write_fails(monkeypatch, name)
    assert room.freshen()[0]
    say(y, room, "2", "SLOW a turn while the copy compacts")
    until(lambda: room.reading)
    gate.set()
    until(lambda: done and bound(tmp_path) != old)
    settled(room)
    assert chan.replies[1:] == ["echo: SLOW a turn while the copy compacts"]
    assert y.ledger.inbound_get("2")["state"] == "answered" and room.rp.session_id == bound(tmp_path)
    assert (folder(tmp_path) / "freshen").is_file()
    assert not (folder(tmp_path) / "seed.json").exists() and not (folder(tmp_path) / "moved.json").exists()
    room.rp.close()


@pytest.mark.parametrize("name", ["seed.json", "moved.json"])
def test_a_failed_move_write_on_the_idle_road_takes_the_copy_and_frees_nothing_it_holds(y, tmp_path, monkeypatch, name):
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    done = write_fails(monkeypatch, name)
    assert room.freshen() == (True, words.FRESHEN_NOW)
    until(lambda: done and bound(tmp_path) != old and room.rp is not None and room.rp.session_id == bound(tmp_path))
    assert room.fork is None and room.rp.alive() and chan.replies[1:] == []
    assert (folder(tmp_path) / "freshen").is_file()
    assert not (folder(tmp_path) / "seed.json").exists() and not (folder(tmp_path) / "moved.json").exists()
    until(lambda: unheld(tmp_path / "locks" / f"{old}.lock"))      # the old process closed: nothing left running
    room.rp.close()


BACK_N = "back on the session it was moved from; the room answered {n} turn(s) since the move, which that session does not hold"


def test_back_counts_the_rooms_turns_since_the_move_whatever_their_session(y, tmp_path):
    assert words.BACK_DONE == BACK_N
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    say(y, room, "2", "seeded")
    wait_idle(room)
    to = room.rp.session_id
    with room.lock:                                                 # the fresh session's own copy, taken as ever (a compacted row)
        room._fork_off("a turn ended")
    until(lambda: bound(tmp_path) != to and room.fork is None)
    for i in ("3", "4", "5"):
        say(y, room, i, f"turn {i}")
        wait_idle(room)
    assert room.back() == (True, BACK_N.format(n=4))


def test_back_counts_the_turns_after_a_new_that_came_before_the_fresh_session(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    room.renew()
    for i in ("2", "3", "4"):
        say(y, room, i, f"turn {i}")
        wait_idle(room)
    assert room.back() == (True, BACK_N.format(n=3))


def test_back_never_counts_a_turn_that_began_before_the_move(y, tmp_path, gate):
    room = old_room(y, tmp_path)
    assert room.freshen()[0]
    say(y, room, "2", "SLOW began before the move, ended after it")
    until(lambda: room.reading)
    gate.set()
    until(lambda: (folder(tmp_path) / "seed.json").is_file())
    wait_idle(room)
    at = json.loads((folder(tmp_path) / "moved.json").read_text())["at"]
    y.ledger.db.execute("UPDATE turns SET ended = ? WHERE inbound = '2'", (at + 1,))   # its row's end after the move's time
    say(y, room, "3", "after the move")
    wait_idle(room)
    assert room.back() == (True, BACK_N.format(n=1))


def test_compact_now_is_refused_while_a_seed_waits_and_runs_with_none(y, tmp_path):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    moved_now(y, tmp_path, room)
    started, rows = len((tmp_path / "argv.jsonl").read_text().splitlines()), len(y.ledger.rows(100))
    out = asyncio.run(y.control({"compact": ROOM}))
    assert out == {"ok": False, "room": ROOM, "compact": words.COMPACT_MOVING}
    assert words.COMPACT_MOVING == "a move is pending: the next message starts the new session, so nothing was compacted"
    assert len((tmp_path / "argv.jsonl").read_text().splitlines()) == started and len(y.ledger.rows(100)) == rows
    assert room.rp is None and not room.busy and bound(tmp_path) == old and (folder(tmp_path) / "seed.json").is_file()
    say(y, room, "2", "seeded")
    wait_idle(room)
    assert room.compact_now() == "ok"
    room.rp.close()


def test_summary_of_since_reads_only_a_boundary_stamped_at_or_after_it(tmp_path):
    from datetime import datetime, timezone
    at, rows = 1764600000.0, fixture_rows()
    assert rows[4]["subtype"] == "compact_boundary"
    rows[4]["timestamp"] = datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    path = rows_file(tmp_path, rows)
    assert context.summary_of(path, since=at + 0.001) == ("", "")
    assert context.summary_of(path, since=at) == (SUMMARY, LAST) == context.summary_of(path)
    for stamp in (None, "not a time"):
        rows[4]["timestamp"] = stamp
        path = rows_file(tmp_path, rows)
        assert context.summary_of(path, since=at) == ("", "") and context.summary_of(path) == (SUMMARY, LAST)


def test_a_marked_rooms_copy_holding_only_an_old_boundary_is_taken_as_ever_and_the_mark_stands(y, tmp_path, monkeypatch):
    rows = fixture_rows()
    rows[4]["timestamp"] = "2026-01-01T00:00:00.000Z"                # the origin's boundary: the copy's own never written
    monkeypatch.setenv("FAKE_CLAUDE_TRANSCRIPT", str(rows_file(tmp_path, rows)))
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    assert room.freshen()[0]
    until(lambda: bound(tmp_path) != old and room.fork is None)
    assert (folder(tmp_path) / "freshen").is_file() and not (folder(tmp_path) / "seed.json").exists()
    assert not (folder(tmp_path) / "moved.json").exists() and room.rp.session_id == bound(tmp_path)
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
    assert room.back() == (True, BACK_N.format(n=1)) and not (folder(tmp_path) / "freshen").exists()


def test_a_move_that_died_between_its_two_writes_is_no_move(y, tmp_path):
    room = old_room(y, tmp_path)
    sid, f = bound(tmp_path), folder(tmp_path)
    copy = tmp_path / "c0.jsonl"
    copy.write_text("{}\n")
    (f / "freshen").write_text(json.dumps({"asked": time.time(), "tries": 1, "last": time.time()}))
    (f / "moved.json").write_text(json.dumps({"from": sid, "from_transcript": "", "from_account": "one", "copy": "c0",
                                              "copy_transcript": str(copy), "to": "", "at": time.time()}))
    assert room.back() == (True, words.BACK_WITHDRAWN) and not (f / "freshen").exists()
    assert room.back() == (False, words.BACK_NONE)
    assert room.moved_sweep() and not (f / "moved.json").exists() and not copy.exists()
    with room.lock:                                                 # the room's next copy: taken as ever, never moved
        room._fork_off()
    until(lambda: bound(tmp_path) != sid and room.fork is None)
    assert not (f / "seed.json").exists() and not (f / "moved.json").exists()
    room.rp.close()


def test_back_takes_a_fresh_start_asked_before_it_and_the_next_message_resumes_the_old_session(y, tmp_path):
    room = old_room(y, tmp_path, chan := Chan())
    old = bound(tmp_path)
    moved_now(y, tmp_path, room)
    room.renew()                                                    # /new while the seed waits, then the way back before any message
    assert room.back()[0] and bound(tmp_path) == old
    assert room.fresh_next is None and not (folder(tmp_path) / "fresh-next").exists()
    say(y, room, "2", "after the way back")
    wait_idle(room)
    assert bound(tmp_path) == old and room.rp.resume_arg            # the old session resumed: no fresh one with a recap
    assert chan.replies[-1] == "echo: after the way back" and json.loads((folder(tmp_path) / "moved.json").read_text())["back"] > 0
    room.rp.close()


def test_a_seed_that_cannot_be_removed_at_its_answer_costs_no_reply_and_goes_at_the_next(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path, chan := Chan())
    moved_now(y, tmp_path, room)
    real, hit = Path.unlink, []

    def unlink(self, missing_ok=False):
        if self.name == "seed.json" and not hit:                    # once, at the first answer of the seeded session
            hit.append(1)
            raise PermissionError(13, "denied once")
        return real(self, missing_ok=missing_ok)
    monkeypatch.setattr(Path, "unlink", unlink)
    n = len(chan.replies)
    say(y, room, "2", "the first message after the move")
    wait_idle(room)
    assert hit and len(chan.replies) == n + 1 and chan.replies[-1].startswith("echo: " + SEED_HEAD)
    assert (y.ledger.inbound_get("2") or {}).get("state") == "answered" and (folder(tmp_path) / "seed.json").is_file()
    say(y, room, "3", "the next")
    wait_idle(room)
    assert chan.replies[n + 1:] == ["echo: the next"] and not (folder(tmp_path) / "seed.json").exists()
    room.rp.close()


@pytest.mark.parametrize("text", ['{"tries": "x"}', '{"asked": [1], "tries": 1}', '{"tries": 1e999}', "[1, 2]", "7", "not json"])
def test_a_mark_that_is_no_object_of_numbers_reads_as_zeros_and_never_raises(y, tmp_path, text):
    room = y.add_room(ROOM, Chan())
    folder(tmp_path).mkdir(parents=True, exist_ok=True)
    (folder(tmp_path) / "freshen").write_text(text)
    assert room._mark() == {"asked": 0.0, "tries": 0, "last": 0.0} and room._forcing(time.time()) is True


def test_the_sweep_never_removes_the_transcript_of_the_session_the_room_is_bound_to(y, tmp_path):
    room = old_room(y, tmp_path)
    sid, f = bound(tmp_path), folder(tmp_path)
    live = tmp_path / f"{sid}.jsonl"                                # as a failed move whose undoing failed too leaves it: the copy
    live.write_text("{}\n")                                         # adopted, its record standing, and fifteen days gone
    (f / "moved.json").write_text(json.dumps({"from": "a0", "from_transcript": "", "from_account": "one", "copy": sid,
                                              "copy_transcript": str(live), "to": "", "at": time.time() - 15 * DAY}))
    assert room.moved_sweep() and not (f / "moved.json").exists() and live.is_file()
    room.rp.close()


def test_the_sweep_leaves_a_finished_move_that_stands(y, tmp_path):
    room = old_room(y, tmp_path)
    seed = moved_now(y, tmp_path, room)
    assert not room.moved_sweep() and (folder(tmp_path) / "moved.json").is_file() and Path(seed["copy_transcript"]).is_file()
    room.rp = None


def test_a_seed_json_that_does_not_read_holds_nothing_and_the_sweep_removes_it(y, tmp_path, caplog):
    room = old_room(y, tmp_path)
    (folder(tmp_path) / "seed.json").write_text('{"from": "s", "summ')
    assert not room._seeding()
    with room.lock:
        room._fork_off()
    assert room.fork is not None                                    # a copy is made as if none waited
    settled(room)
    (folder(tmp_path) / "seed.json").write_text('{"from": "s", "summ')
    assert room.freshen() != (False, words.FRESHEN_SEED)
    settled(room)
    (folder(tmp_path) / "seed.json").write_text("[]")
    with caplog.at_level(logging.WARNING, logger="yerk.room"):
        room.moved_sweep()
    assert not (folder(tmp_path) / "seed.json").exists() and "seed.json does not read as a seed" in caplog.text
    if room.rp:
        room.rp.close()


def test_the_sweep_reads_and_removes_under_the_rooms_lock(y, tmp_path, monkeypatch):
    import yerk_ai.room as room_mod
    room = y.add_room(ROOM, Chan())
    f = folder(tmp_path)
    f.mkdir(parents=True, exist_ok=True)
    (f / "moved.json").write_text(json.dumps({"from": "a", "to": "b", "at": time.time(), "back": time.time()}))
    second = {"from": "b", "to": "", "at": time.time(), "copy": "c", "copy_transcript": ""}
    real = room_mod.moved

    def write_second():
        with room.lock:                                             # a second move writes under the room's lock, as _move does
            (f / "moved.json").write_text(json.dumps(second))
            (f / "seed.json").write_text(json.dumps({"from": "b"}))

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
    room = old_room(y, tmp_path, chan := Chan())
    old = room.rp.session_id
    seed = moved_now(y, tmp_path, room)
    later_on = time.time() + 15 * DAY
    assert not room.moved_sweep(now=later_on) and context.moved(tmp_path, ROOM, later_on)["stands"]
    assert Path(seed["copy_transcript"]).is_file() and (folder(tmp_path) / "starts" / f"{old}.md").is_file()
    say(y, room, "2", "back after two weeks")
    wait_idle(room)
    assert chan.replies[-1].startswith("echo: " + SEED_HEAD)
    assert room.back() == (True, BACK_N.format(n=1)) and bound(tmp_path) == old


def test_since_is_written_at_the_first_answer_once_and_the_days_run_from_it(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    rec = json.loads((folder(tmp_path) / "moved.json").read_text())
    assert "since" not in rec and context.moved(tmp_path, ROOM, rec["at"] + 15 * DAY)["stands"]
    say(y, room, "2", "first answer")
    wait_idle(room)
    since = json.loads((folder(tmp_path) / "moved.json").read_text())["since"]
    assert since > rec["at"]
    say(y, room, "3", "second answer")
    wait_idle(room)
    path = folder(tmp_path) / "moved.json"
    assert json.loads(path.read_text())["since"] == since
    path.write_text(json.dumps({**json.loads(path.read_text()), "at": since - 5 * DAY}))   # taken five days before that answer
    assert context.moved(tmp_path, ROOM, since + 14 * DAY - 1)["stands"]
    assert not context.moved(tmp_path, ROOM, since + 14 * DAY)["stands"]
    room.rp.close()


def test_new_while_the_seed_waits_writes_since(y, tmp_path):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    asked = time.time()
    room.renew()
    since = json.loads((folder(tmp_path) / "moved.json").read_text())["since"]
    assert since >= asked and not (folder(tmp_path) / "seed.json").exists()
    assert context.moved(tmp_path, ROOM, since + 14 * DAY - 1)["stands"] and not context.moved(tmp_path, ROOM, since + 14 * DAY)["stands"]
    room.rp = None


def test_pair_since_and_seed_jsons_removal(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    moved_now(y, tmp_path, room)
    done = once(monkeypatch, Path, "unlink", lambda self, **k: self.name == "seed.json")
    say(y, room, "2", "answered, the seed still on file")
    until(lambda: done and (y.ledger.inbound_get("2") or {}).get("state") == "failed")
    wait_idle(room)
    since, to = json.loads((folder(tmp_path) / "moved.json").read_text())["since"], json.loads((folder(tmp_path) / "seed.json").read_text())["to"]
    assert bound(tmp_path) == to
    again, r = restart(room, tmp_path, chan := Chan())
    say(again, r, "3", "after the restart")
    wait_idle(r)
    assert r.rp.session_id == to and chan.replies[-1] == "echo: after the restart"      # carried already: never twice
    assert not (folder(tmp_path) / "seed.json").exists() and json.loads((folder(tmp_path) / "moved.json").read_text())["since"] == since
    r.rp.close()


def test_pair_the_seeds_tail_and_the_back_tail_set_aside(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    owed = f"{TAIL_HEAD}\n\n[2026-01-01 00:00:00] owner: OWED-LINE"
    (folder(tmp_path) / "copy-tail").write_text(json.dumps({"session_id": room.rp.session_id, "text": owed}))
    assert moved_now(y, tmp_path, room)["tail"] == owed
    done = once(monkeypatch, Path, "replace", lambda self, target: Path(target).name == "back-tail")
    say(y, room, "2", "lost to the failure")
    until(lambda: done and (y.ledger.inbound_get("2") or {}).get("state") == "failed")
    wait_idle(room)
    assert (folder(tmp_path) / "copy-tail").is_file() and not (folder(tmp_path) / "back-tail").exists()
    again, r = restart(room, tmp_path, chan := Chan())
    say(again, r, "3", "after the restart")
    wait_idle(r)
    assert chan.replies[-1].startswith("echo: " + SEED_HEAD) and chan.replies[-1].count("OWED-LINE") == 1
    assert (folder(tmp_path) / "back-tail").is_file() and not (folder(tmp_path) / "copy-tail").exists()
    r.rp.close()


def test_pair_backs_bind_and_the_tails_return(y, tmp_path, monkeypatch):
    room = old_room(y, tmp_path)
    old = room.rp.session_id
    owed = f"{TAIL_HEAD}\n\n[2026-01-01 00:00:00] owner: OWED-LINE"
    (folder(tmp_path) / "copy-tail").write_text(json.dumps({"session_id": old, "text": owed}))
    moved_now(y, tmp_path, room)
    say(y, room, "2", "on the new one")
    wait_idle(room)
    done = once(monkeypatch, Path, "replace", lambda self, target: self.name == "back-tail")
    with pytest.raises(RuntimeError):
        room.back()
    assert done and bound(tmp_path) == old and (folder(tmp_path) / "back-tail").is_file()
    assert not json.loads((folder(tmp_path) / "moved.json").read_text()).get("back")
    again, r = restart(room, tmp_path, chan := Chan())
    assert r.back()[0] and (folder(tmp_path) / "copy-tail").is_file() and not (folder(tmp_path) / "back-tail").exists()
    say(again, r, "3", "back")
    wait_idle(r)
    assert r.rp.session_id == old and chan.replies[-1] == f"echo: {owed}\n\nback"
    r.rp.close()


# `--back --if-unanswered`: refused once the room has answered since the move, the count and the going back in one hold of the lock

ANSWERED_N = "not taken back: the room answered {n} turn(s) since the move, which the session it was moved from does not hold"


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
    old, seed = bound(tmp_path), moved_now(y, tmp_path, room)
    say(y, room, "2", "on the new one")
    wait_idle(room)
    rp, new, runs = room.rp, room.rp.session_id, room.runs
    for name, held in (("seed.json", {**seed, "to": new}), ("freshen", {"asked": 1.0, "tries": MOVE_TRIES, "last": 1.0}),
                       *((n, {"session_id": new, "text": n}) for n in ("pack-owed", "copy-tail", "back-tail"))):
        (f / name).write_text(json.dumps(held))                     # each file a going back removes, or puts in another's place
    before = on_file(tmp_path)
    assert yerk_room("freshen", ROOM, "--back", "--if-unanswered") == (1, ANSWERED_N.format(n=1) + "\n", "")
    assert on_file(tmp_path) == before and len(before) > 6
    assert not room.busy and room.rp is rp and rp.alive() and room.runs == runs       # nothing closed, no copy dropped
    assert yerk_room("freshen", ROOM, "--back") == (0, BACK_N.format(n=1) + "\n", "") and bound(tmp_path) == old     # asked plainly: back


@pytest.mark.parametrize("first", ["nothing said since", "its first turn stopped"])
def test_back_if_unanswered_goes_back_as_back_does_when_none_answered(y, tmp_path, yerk_room, first):
    one, two = tmp_path / "one", tmp_path / "two"                   # one room, moved; then the same state twice
    one.mkdir()
    d = daemon(one)
    room, f = old_room(d, one), folder(one)
    moved_now(d, one, room)
    if first != "nothing said since":                               # the walk: the fresh session's first turn, stopped from the box
        say(d, room, "2", "HANG the first message after the move")
        until(lambda: room.reading)
        until(lambda: len((tmp_path / "argv.jsonl").read_text().splitlines()) == 3)      # the old session, the copy, the fresh one
        assert asyncio.run(d.control({"stop": ROOM}))["ok"]
        wait_idle(room)
        assert [r["outcome"] for r in d.ledger.rows()] == ["stopped", "compacted", "ok"] and (f / "seed.json").is_file()
    to = json.loads((f / "moved.json").read_text())["to"] or "s"
    for name in ("pack-owed", "copy-tail", "back-tail"):
        (f / name).write_text(json.dumps({"session_id": to, "text": name}))
    room.shutdown()
    d.ledger.close()
    shutil.copytree(one, two)
    said, left = [], []
    for state, flags in ((one, ["--if-unanswered"]), (two, [])):
        d = yerk_room.to = daemon(state)
        r = d.add_room(ROOM, Chan())
        said.append(yerk_room("freshen", ROOM, "--back", *flags))
        files = on_file(state)
        rec, row = json.loads(files.pop(f"rooms/{ROOM}/moved.json")), json.loads(files.pop("sessions.json"))[ROOM]
        assert rec.pop("back") and row.pop("bound") and row.pop("token_sha256") and not r.busy       # two goings back share none of these
        left.append((files, rec, row))
        d.ledger.close()
    assert said[0] == said[1] == (0, BACK_N.format(n=0) + "\n", "")
    assert left[0] == left[1] and left[0][2]["session_id"] == left[0][1]["from"] and f"rooms/{ROOM}/seed.json" not in left[0][0]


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
    assert said == (True, BACK_N.format(n=0)) and len(counts) == 2
    wait_idle(room)
    assert chan.replies[-1] == "echo: sent while it counted" and room.rp.session_id == old == bound(tmp_path)     # no seed, the old session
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
