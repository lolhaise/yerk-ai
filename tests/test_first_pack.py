"""Checks that a room's recall pack rides the first message of a session, never its start. A start is kept for its session's
life (engine.kept_start), so nothing dated lives in it: the pack is built when a fresh session's (or an adopted copy's) first
message is written, rides ahead of that message's own text, is owed across a restart until Claude Code takes the message,
and the prompt hook reads the message without it. An old session, whose kept start holds a pack, is left as it was. Every
room and name here is the example layer's or made up; the stand-in engine (fake_claude.py) answers every turn."""
import asyncio
import json
import os
import time
from pathlib import Path

import pytest

from yerk_ai import cli, context, hooks, morning
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE, budgets, rooms
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, SessionTable
from yerk_ai.room import Inbound

FAKE = Path(__file__).with_name("fake_claude.py")
ROOM = "example-room"
PACK = "[recall pack] Filed items, newest first:\n- an example line filed for the pack"
# What main's kept_start wrote for a session begun before this change (an earlier version's .json, by hand): no sizes, and
# sizes with the pack's key. Its text held the pack as the last part of the start.
OLD_TEXT = "[from /example/persona.md]\nAn example persona.\n\n[recall pack] Filed items, newest first:\n- an old filed line\n"
OLD_JSONS = ({"rules": "", "built": 1763300000.0}, {"rules": "", "built": 1763300000.0, "sizes": {"persona": 40, "recall_pack": 60}})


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


@pytest.fixture
def y(tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.budgets["session"]["precompact_within"] = 0
    return d


def say(y, room, mid, text):
    y.ledger.inbound_add(mid, ROOM, "console", "owner", len(text))
    return room.submit(Inbound(mid, "owner", text))


def wait_idle(room, timeout=20):
    end = time.time() + timeout
    while (room.busy or room.queue) and time.time() < end:
        time.sleep(0.05)
    assert not room.busy


def echoed(chan, i):
    return chan.replies[i].removeprefix("echo: ")


def bound(tmp_path):
    return SessionTable(tmp_path / "sessions.json").get(ROOM)["session_id"]


def packed(room, n=[0]):
    """A pack callable that says when it was built: each call's text is new, so a test sees it was built at the write."""
    def build():
        n[0] += 1
        return f"{PACK} {n[0]}"
    room.pack = build
    return n


# D1: the start holds no pack; the one builder; a kept start new or old by its .json

@pytest.mark.parametrize("uncap", [False, True])
def test_the_start_is_six_parts_and_its_file_holds_no_pack_capped_or_not(uncap):
    b = budgets()
    b = {**b, "limits": {"uncapped": True}} if uncap else b
    parts = context.session_start(EXAMPLE_PRIVATE, rooms(EXAMPLE_PRIVATE)[ROOM], b)
    assert [p.name for p in parts] == list(context.APPENDED) and len(parts) == 6 and context.PACK not in context.APPENDED
    text = context.appended_file(parts)
    assert not any(f"\n\n{h}" in text or text.startswith(h) for h in context.PACK_OPENS)


@pytest.mark.parametrize("uncap", [False, True])
def test_the_one_pack_builder_gives_what_recall_pack_gave_whole_uncapped_and_fitted_capped(uncap):
    conf, b = rooms(EXAMPLE_PRIVATE)[ROOM], budgets()
    b = {**b, "limits": {"uncapped": True}} if uncap else b
    long = "[recall pack] Filed items, newest first:\n" + "\n".join(f"- example line {i} " + "x" * 80 for i in range(200))
    pack = lambda left: (long, "the day logs")          # noqa: E731
    base = context.layer_dir(EXAMPLE_PRIVATE, conf)
    got = context.first_pack(EXAMPLE_PRIVATE, conf, b, pack)
    if uncap:
        assert got.text == context.recall_pack(base, conf, context.NONE, pack)[0] and got.raw > 6000
    else:
        text, src = context.recall_pack(base, conf, 6000, pack)
        assert got.text == context.fit(context.PACK, text, 6000, src)[0] and got.size <= 6000 < got.raw


def test_a_kept_start_is_new_only_with_sizes_and_no_pack_key(tmp_path):
    starts = tmp_path / "starts"
    starts.mkdir()
    md = starts / "s1.md"
    md.write_text(OLD_TEXT)
    assert not context.packless(md)                                          # no .json: old
    for meta in OLD_JSONS:                                                   # no sizes; sizes with the key: old
        md.with_suffix(".json").write_text(json.dumps(meta))
        assert not context.packless(md)
    md.with_suffix(".json").write_text(json.dumps({"rules": "", "built": 1.0, "sizes": {"persona": 40}}))
    assert context.packless(md)                                              # sizes, no key: new
    md.with_suffix(".json").write_text("not json")
    assert not context.packless(md)


# The pure function: the pack taken off exactly or not at all

def test_unpacked_takes_the_pack_off_exactly_and_leaves_a_recap_and_a_tail():
    assert context.unpacked(f"{PACK}\n\nhello", PACK) == "hello"
    assert context.unpacked(f"a tail\n\na recap\n\n{PACK}\n\nhello", PACK) == "a tail\n\na recap\n\nhello"
    for like in (f"{PACK}x\n\nhello", f"{PACK[:-1]}\n\nhello", f"{PACK}\nhello", "hello", f"say {PACK}\n\nhello"):
        assert context.unpacked(like, PACK) == like
    assert context.unpacked(f"{PACK}\n\nhello", "") == f"{PACK}\n\nhello"


def test_unpacked_takes_off_a_pack_with_nothing_after_it_and_not_one_that_only_resembles_it():
    """A first message whose own text is empty ends with the pack, and its trailing blank lines may be dropped on the way."""
    for prompt, left in ((PACK, ""), (f"{PACK}\n", ""), (f"{PACK}\n\n", ""), (f"a recap\n\n{PACK}", "a recap"),
                         (f"a tail\n\na recap\n\n{PACK}\n", "a tail\n\na recap")):
        assert context.unpacked(prompt, PACK) == left
    for like in (PACK[:-1], f"{PACK}x", f"x{PACK}", f"a recap\n{PACK}", f"a recap\n\n{PACK[1:]}", f"a recap\n\n{PACK}x",
                 f"a recap\n\n{PACK[:-1]}", f"a recap\n\nx{PACK}"):
        assert context.unpacked(like, PACK) == like


def test_a_pack_holding_a_carriage_return_is_kept_exactly_and_taken_off_the_prompt_it_rode(y, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_STDIN", str(got := tmp_path / "stdin.jsonl"))
    room = y.add_room(ROOM, Chan())
    pack = "[recall pack] Filed items, newest first:\r\n- a line\r- another"
    room.pack = lambda: pack
    say(y, room, "1", "hello there")
    wait_idle(room)
    sent = [json.loads(x) for x in got.read_text().splitlines()]
    kept = context.kept_pack(tmp_path, ROOM, bound(tmp_path))
    assert kept == pack and sent[0] == f"{pack}\n\nhello there" and context.unpacked(sent[0], kept) == "hello there"
    like = pack.replace("\r\n", "\n").replace("\r", "\n")          # what a reading with newline translation gives
    assert context.unpacked(f"{like}\n\nhello there", kept) == f"{like}\n\nhello there"
    room.rp.close()


# D2: the ride, with the stand-in engine

def test_a_fresh_sessions_first_message_carries_recap_then_pack_then_text_and_the_next_none(y, tmp_path):
    room = y.add_room(ROOM, chan := Chan())
    built = packed(room)
    room.renew()                                                             # /new: a recap
    say(y, room, "1", "hello there")
    wait_idle(room)
    first = echoed(chan, 0)
    recap, pack, text = first.split("\n\n", 2)[0], first.split("\n\n")[1], first.split("\n\n")[-1]
    assert first.index(context.PACK_OPENS[1]) > len(recap) and text == "hello there" and first.startswith("(Yerk AI: ")
    assert f"{PACK} {built[0]}" in first and pack.startswith("[recall pack]")
    sid = bound(tmp_path)
    assert context.kept_pack(tmp_path, ROOM, sid) == f"{PACK} {built[0]}"
    kept = tmp_path / "rooms" / ROOM / "starts" / f"{sid}.pack"
    assert oct(kept.stat().st_mode & 0o777) == "0o600" and not (tmp_path / "rooms" / ROOM / "pack-owed").exists()
    say(y, room, "2", "and again")
    wait_idle(room)
    assert echoed(chan, 1) == "and again"
    rec = [json.loads(x) for x in (tmp_path / "rooms" / ROOM / "assembled.jsonl").read_text().splitlines()]
    assert [r["parts"] for r in rec if r["event"] == context.FIRST] == [{context.PACK: len(f"{PACK} {built[0]}")}]
    assert all(r["text"] == "" for r in rec if r["event"] == "session_start")
    room.rp.close()


def test_the_pack_is_kept_on_disk_before_the_first_message_is_written_to_the_process(y, tmp_path, monkeypatch):
    """The prompt hook runs as soon as Claude Code reads the message and takes the pack off by the kept file: the stand-in
    process, at the moment it is sent the first message, already finds that file, and the record and the evidence too."""
    room = y.add_room(ROOM, Chan())
    room.pack = lambda: PACK
    found, send = [], RoomProcess.send

    def sending(rp, text):
        kept = context.kept_pack(tmp_path, ROOM, rp.session_id)
        rec = tmp_path / "rooms" / ROOM / "assembled.jsonl"
        found.append((text, kept, rec.is_file() and f'"{context.FIRST}"' in rec.read_text(), PACK in room.evidence.given))
        return send(rp, text)
    monkeypatch.setattr(RoomProcess, "send", sending)
    say(y, room, "1", "hello there")
    wait_idle(room)
    assert found and found[0] == (f"{PACK}\n\nhello there", PACK, True, True)
    room.rp.close()


def test_the_pack_is_built_at_the_write_and_owed_through_a_restart_before_the_first_message(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    with room.lock:
        pass
    room._start(room._account(""), fresh=True)                               # the process starts: the mark is written
    sid = room.rp.session_id
    owed = tmp_path / "rooms" / ROOM / "pack-owed"
    assert json.loads(owed.read_text())["session_id"] == sid
    room.shutdown()
    again = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    again.budgets["session"]["precompact_within"] = 0
    room = again.add_room(ROOM, chan := Chan())
    room.pack = lambda: "[recall pack] a line filed after the start"         # built now, at the write
    say(again, room, "1", "after the restart")
    wait_idle(room)
    assert bound(tmp_path) == sid and echoed(chan, 0) == "[recall pack] a line filed after the start\n\nafter the restart"
    assert not owed.exists()
    room.rp.close()


def test_a_line_filed_between_the_process_start_and_the_first_message_is_in_its_pack(y, tmp_path):
    """The pack is built at the first message's write, never when the process starts and kept until then."""
    room = y.add_room(ROOM, chan := Chan())
    filed = ["- a line filed before the start"]
    room.pack = lambda: "[recall pack] Filed items, newest first:\n" + "\n".join(reversed(filed))
    room._start(room._account(""), fresh=True)
    filed.append("- a line filed after the start")
    say(y, room, "1", "hello")
    wait_idle(room)
    assert echoed(chan, 0) == ("[recall pack] Filed items, newest first:\n- a line filed after the start\n"
                               "- a line filed before the start\n\nhello")
    room.rp.close()


def test_the_turn_in_flights_own_line_is_left_out_of_the_pack_its_first_message_carries(y, tmp_path):
    """The daemon's pack (first_pack), built at the write less the ids of the turn in flight: the message's own line, filed as
    it came in, is not in the pack it rides with; a line filed before it is."""
    room = y.add_room(ROOM, Chan())
    y.memory.daily.mkdir(parents=True, exist_ok=True)
    for d in {time.strftime("%Y-%m-%d"), time.strftime("%Y-%m-%d", time.gmtime())}:
        (y.memory.daily / f"{d}.md").write_text(f"# {d}\n\n- 00:00:01 {ROOM} owner: an example line filed before [m:e1]\n"
                                                 f"- 00:00:02 {ROOM} owner: the example message in flight [m:t7]\n")
    say(y, room, "t7", "the example message in flight")
    wait_idle(room)
    kept = context.kept_pack(tmp_path, ROOM, bound(tmp_path))
    assert "an example line filed before" in kept and "the example message in flight" not in kept
    room.rp.close()


def test_a_resumed_session_after_an_idle_close_gets_none(y, tmp_path):
    room = y.add_room(ROOM, chan := Chan())
    packed(room)
    say(y, room, "1", "one")
    wait_idle(room)
    assert room.reap_idle(force=True)
    say(y, room, "2", "two")
    wait_idle(room)
    assert echoed(chan, 1) == "two" and context.PACK_OPENS[1] in echoed(chan, 0)
    room.rp.close()


def test_the_mark_goes_at_the_receipt_not_the_write_and_a_rerun_to_the_same_process_goes_bare(y, tmp_path, monkeypatch):
    room = y.add_room(ROOM, chan := Chan())
    packed(room)
    taken = []
    real = room._pack_taken
    monkeypatch.setattr(room, "_pack_taken", lambda sid: (taken.append(sid), real(sid)))
    room._start(room._account(""), fresh=True)
    owed = tmp_path / "rooms" / ROOM / "pack-owed"
    first = room._pack_due()
    assert first and first.startswith(PACK)
    with room.lock:
        room._pack_given(Inbound("x", "owner", "hi"), first)
    assert owed.exists() and room._pack_due() is None                        # written to this process: a rerun goes bare
    room.packed = None                                                       # as a new process for the session: written again
    assert room._pack_due() and owed.exists()
    room.rp.close()
    room.rp = None
    say(y, room, "1", "taken")
    wait_idle(room)
    assert taken and not owed.exists() and context.PACK_OPENS[1] in echoed(chan, 0)
    room.packed = None                                                       # once taken: never again
    assert room._pack_due() is None
    room.rp.close()


def test_a_500000_character_pack_rides_through_the_write_the_receipt_and_the_hooks_lookup(y, tmp_path):
    room = y.add_room(ROOM, chan := Chan())
    big = "[recall pack] Filed items, newest first:\n" + "\n".join(f"- example line {i:06d} " + "y" * 60 for i in range(6500))
    assert len(big) >= 500000
    room.pack = lambda: big
    say(y, room, "1", "the big one")
    wait_idle(room)
    sent = big + "\n\nthe big one"
    assert echoed(chan, 0) == sent and not (tmp_path / "rooms" / ROOM / "pack-owed").exists()
    assert room.meta_for(sent) == ("owner", None)
    out = hooks.user_prompt_submit({"session_id": bound(tmp_path), "prompt": sent}, tmp_path, y.room_confs,
                                   lambda r, p: room.meta_for(p), y.budgets, room=ROOM)
    assert "from owner" in out["hookSpecificOutput"]["additionalContext"]
    rec = json.loads((tmp_path / "rooms" / ROOM / "assembled.jsonl").read_text().splitlines()[-1])
    assert rec["prompt_chars"] == len("the big one")
    room.rp.close()


# D2: the hook reads the message without its pack

def test_the_hooks_recall_and_topic_rules_read_the_message_without_the_pack(tmp_path):
    sid, asked, rode = "s-new", [], []
    starts = tmp_path / "rooms" / ROOM / "starts"
    starts.mkdir(parents=True)
    pack = "[recall pack] Filed items, newest first:\n- Example Person asked about the example boiler"
    (starts / f"{sid}.pack").write_text(pack)

    def recall(room, prompt):
        asked.append(prompt)
        return [], [], [], []

    def ride(room, s, prompt, left):
        rode.append(prompt)
        return ("", [])
    for prompt, own in ((f"{pack}\n\nhello", "hello"), ("Example Person and the example boiler", "Example Person and the example boiler")):
        hooks.user_prompt_submit({"session_id": sid, "prompt": prompt}, tmp_path, rooms(EXAMPLE_PRIVATE), lambda r, p: ("owner", None),
                                 budgets(), recall=recall, room=ROOM, ride=ride)
        rec = json.loads((tmp_path / "rooms" / ROOM / "assembled.jsonl").read_text().splitlines()[-1])
        assert asked[-1] == own and rode[-1] == own and rec["prompt_chars"] == len(own)


# D2: the evidence

def test_a_later_turn_is_given_the_kept_pack_and_an_old_session_nothing_more(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    packed(room)
    say(y, room, "1", "one")
    wait_idle(room)
    say(y, room, "2", "two")
    wait_idle(room)
    assert any(g.startswith(PACK) for g in room.evidence.given)
    sid = bound(tmp_path)
    (tmp_path / "rooms" / ROOM / "starts" / f"{sid}.pack").unlink()     # as an old session: no kept pack
    say(y, room, "3", "three")
    wait_idle(room)
    assert not any(g.startswith(PACK) for g in room.evidence.given)
    room.rp.close()


def test_a_turn_that_starts_fresh_gives_the_evidence_the_new_sessions_pack_not_the_replaced_ones(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    built = packed(room)
    say(y, room, "1", "one")
    wait_idle(room)
    old, first = bound(tmp_path), f"{PACK} {built[0]}"
    assert context.kept_pack(tmp_path, ROOM, old) == first
    room.renew()                                                             # /new: the next turn starts a fresh session
    say(y, room, "2", "two")
    wait_idle(room)
    assert bound(tmp_path) != old and context.kept_pack(tmp_path, ROOM, bound(tmp_path)) == f"{PACK} {built[0]}"
    assert [g for g in room.evidence.given if g.startswith(PACK)] == [f"{PACK} {built[0]}"]
    say(y, room, "3", "three")                                               # its next turn: its own kept pack, once
    wait_idle(room)
    assert [g for g in room.evidence.given if g.startswith(PACK)] == [f"{PACK} {built[0]}"]
    room.rp.close()


def test_a_kept_pack_goes_with_its_pruned_start(tmp_path):
    from yerk_ai.engine import KEEP_STARTS, kept_start
    built = tmp_path / "context.md"
    built.write_text("a start\n")
    for i in range(KEEP_STARTS + 1):
        kept_start(tmp_path, built, f"s{i:02d}")
        (tmp_path / "starts" / f"s{i:02d}.pack").write_text("a pack")
        os.utime(tmp_path / "starts" / f"s{i:02d}.md", (1000 + i, 1000 + i))
    kept_start(tmp_path, built, "s99")
    assert not (tmp_path / "starts" / "s00.pack").exists() and (tmp_path / "starts" / "s12.pack").exists()


# D3 and D4: the compaction hook; an old session as on main

def old_session(tmp_path, sid, meta):
    starts = tmp_path / "rooms" / ROOM / "starts"
    starts.mkdir(parents=True, exist_ok=True)
    (starts / f"{sid}.md").write_text(OLD_TEXT)
    if meta is not None:
        (starts / f"{sid}.json").write_text(json.dumps(meta))


@pytest.mark.parametrize("meta", [None, *OLD_JSONS])
def test_an_old_sessions_copy_and_the_bound_session_get_mains_answer_a_new_sessions_copy_none(y, tmp_path, meta):
    y.add_room(ROOM, Chan())
    want = context.first_pack(y.private, y.room_confs[ROOM], y.budgets, lambda left: y.room_pack(ROOM, left),
                              lambda left: y.due_pack(ROOM, left)).text
    assert want and y.compact_pack(ROOM, "") == want
    old_session(tmp_path, "copy-old", meta)
    assert y.compact_pack(ROOM, "copy-old") == want                         # an old session's copy: main's answer
    old_session(tmp_path, "copy-new", {"rules": "", "built": 1.0, "sizes": {"persona": 40}})
    assert y.compact_pack(ROOM, "copy-new") == ""                           # a new one's: none, its first message carries it
    SessionTable(tmp_path / "sessions.json").bind(ROOM, "copy-new", "one", "t")
    assert y.compact_pack(ROOM, "copy-new") == want                         # the bound session's: as on main


@pytest.mark.parametrize("meta", [None, *OLD_JSONS])
def test_an_old_session_resumed_is_given_its_kept_start_and_no_pack_on_any_message(y, tmp_path, meta):
    room = y.add_room(ROOM, chan := Chan())
    packed(room)
    say(y, room, "1", "one")
    wait_idle(room)
    sid = bound(tmp_path)
    room.reap_idle(force=True)
    old_session(tmp_path, sid, meta)                                         # its kept start: an earlier version's
    (tmp_path / "rooms" / ROOM / "starts" / f"{sid}.pack").unlink()
    say(y, room, "2", "two")
    wait_idle(room)
    assert echoed(chan, 1) == "two" and (tmp_path / "rooms" / ROOM / "context.md").read_text() == OLD_TEXT
    assert not (tmp_path / "rooms" / ROOM / "pack-owed").exists()
    room.rp.close()


def test_a_mark_that_names_another_session_is_dropped_and_the_session_the_room_runs_gets_no_pack(y, tmp_path):
    """A mark left for a session the room no longer runs is stale: the session its process runs, here one on an old start,
    is written its message bare, and the mark goes. Honoured, it would hand an old session the pack a second time."""
    room = y.add_room(ROOM, chan := Chan())
    packed(room)
    say(y, room, "1", "one")
    wait_idle(room)
    sid = bound(tmp_path)
    room.reap_idle(force=True)
    old_session(tmp_path, sid, OLD_JSONS[1])                                 # its kept start: one that holds the pack
    (tmp_path / "rooms" / ROOM / "starts" / f"{sid}.pack").unlink()
    owed = tmp_path / "rooms" / ROOM / "pack-owed"
    owed.write_text(json.dumps({"session_id": "a-session-the-room-no-longer-runs"}))
    say(y, room, "2", "two")
    wait_idle(room)
    assert echoed(chan, 1) == "two" and not owed.exists()
    room.rp.close()


def test_a_start_that_fails_after_the_start_was_kept_leaves_the_session_owed(y, tmp_path, monkeypatch):
    """A session whose kept text is gone takes the files of the day at its next process start. When that start then fails
    (the session's lock still held by a closing process), the mark is written already: its next message carries the pack."""
    from yerk_ai import engine
    room = y.add_room(ROOM, chan := Chan())
    room.pack = lambda: PACK
    say(y, room, "1", "one")
    wait_idle(room)
    sid = bound(tmp_path)
    room.reap_idle(force=True)
    for f in (tmp_path / "rooms" / ROOM / "starts").glob(f"{sid}.*"):        # its kept text gone
        f.unlink()
    real, calls = engine.SessionLock.acquire, []

    def acquire(lock):                                                       # the start fails once, after the start was kept
        calls.append(1)
        if len(calls) == 1:
            raise engine.SessionBusy(lock.path.stem)
        return real(lock)
    monkeypatch.setattr(engine.SessionLock, "acquire", acquire)
    say(y, room, "2", "two")
    wait_idle(room)
    owed = tmp_path / "rooms" / ROOM / "pack-owed"
    assert len(calls) == 1 and json.loads(owed.read_text())["session_id"] == sid == bound(tmp_path)
    say(y, room, "3", "three")
    wait_idle(room)
    assert chan.replies[-1] == f"echo: {PACK}\n\nthree" and not owed.exists()
    room.rp.close()


def test_the_start_a_copy_is_made_from_is_never_pruned_and_one_no_copy_names_is(tmp_path):
    """More copies of a live session than starts are kept: its own start, its .json and its .pack stay, so it is never
    given the files of the day, and a pack, a second time. A start nothing is copied from goes as before."""
    from yerk_ai.engine import KEEP_STARTS, kept_start
    built = tmp_path / "context.md"
    built.write_text("a start\n")
    kept_start(tmp_path, built, "an-old-one")
    os.utime(tmp_path / "starts" / "an-old-one.md", (1000, 1000))
    kept_start(tmp_path, built, "live", sizes={"persona": 8})
    (tmp_path / "starts" / "live.pack").write_text("a pack")
    os.utime(tmp_path / "starts" / "live.md", (2000, 2000))
    for i in range(KEEP_STARTS + 1):
        kept_start(tmp_path, built, f"copy{i:02d}", "live")
    left = {p.name for p in (tmp_path / "starts").iterdir()}
    assert {"live.md", "live.json", "live.pack"} <= left and "an-old-one.md" not in left
    assert not kept_start(tmp_path, built, "live", "live")                   # resumed on its own kept text: nothing owed again


# D5: the morning stamp and the start's size

def test_the_morning_stamp_holds_the_pack_under_its_own_key_and_the_start_size_leaves_it_out(tmp_path):
    got = morning.sizes(EXAMPLE_PRIVATE, tmp_path)[ROOM]
    assert context.FIRST in got and context.PACK not in got and got[context.FIRST] > 0
    assert context.start_size(got) == context.start_size({k: v for k, v in got.items() if k != context.FIRST})
    assert context.FIRST not in morning.STATIC
    b = budgets()
    # 2026-12-03, a-watch-asks-the-web-2026-12-03: 135,084 to 135,383, the `schedule` tool's sentence on a web watch (299 as sent)
    # 2026-12-04, a-mail-watch-2026-12-04: 135,383 to 135,750, the `schedule` tool's sentence on a mail watch (367 as sent)
    # 2026-12-04, need-2026-12-04-147: 135,750 to 136,426, the `unsend` tool's entry (676 as sent)
    # 2026-12-05, an-event-is-over-with-its-day-2026-12-05: 136,426 to 136,959, the `remember` tool's `event` and its sentence (533 as sent)
    # 2026-12-05, need-2026-12-05-149: 136,959 to 138,007, the `transcripts` tool's entry (1,048 as sent)
    # 2026-12-05, a-saved-secret-to-its-owner-2026-12-05: 138,007 to 138,955, the `saved` tool's entry (948 as sent)
    # 2026-12-05, a-saved-secret-to-its-owner-2026-12-05: 138,955 to 139,039, the `saved` tool's description: a button, not a direct message (84 more)
    # 2026-12-06, need-2026-12-06-152: 139,039 to 139,139, the mechanics line's 100 for the code line's clause on a plug-in's checkout
    # 2026-12-06, need-2026-12-05-151: 139,139 to 140,258, the `logins` tool's entry (1,119 as sent)
    # 2026-12-06, need-2026-12-06-157: 140,258 to 140,820, `transcripts`'s `path` (157) and the hands browser's `reels` (405)
    # 2026-12-07, need-2026-12-07-158: 140,820 to 142,220, the web plug-in's `web_browser` entry in the other entries (1,400)
    # 2026-12-08, need-2026-12-07-158: 142,220 to 142,400, that entry measured as a room sends it (1,580)
    # 2026-12-08, need-2026-12-08-161: 142,400 to 142,659, the hands browser's `download` (259)
    # 2026-12-08, setup-menu-2026-12-08: 142,659 to 143,289, Yerk AI's `setup` tool (630)
    # 2026-12-10, need-2026-12-09-165: 143,289 to 143,489, the mechanics line's 200 for another room's work files
    # 2026-12-09, need-2026-12-09-169: 143,489 to 143,709, web_browser's `hand` and `take` (220)
    # 2026-12-10, need-2026-12-09-166: 143,709 to 143,808, the `logins` tool's sentence on a person's own /login (99)
    # 2026-12-10, need-2026-12-09-170: 143,489 to 144,567, Yerk AI's `new_room` tool (1,078)
    # 2026-12-10, need-2026-12-09-170's third fix: 144,567 to 144,586, that entry measured again (1,097)
    # 2026-12-10, need-2026-12-09-170 with main ee4fd4cb folded in: both of the above, 144,806
    # 2026-12-10, need-2026-12-09-166 with main 9f698e76 folded in: 143,709 plus the 99 and the 1,097, 144,905
    # 2026-12-10, need-2026-12-09-167: 144,905 to 145,701, Yerk AI's `usage` tool (796 as a room's JSON spaces its entry)
    # 2026-12-11, need-2026-12-10-175: 145,674 to 146,500, Yerk AI's `codes` tool (826 as a room's JSON spaces its entry)
    # 2026-12-11, need-2026-12-11-179: 146,500 to 147,229, Yerk AI's `ask` tool (729 as a room's JSON spaces its entry)
    # 2026-12-12, need-2026-12-12-186: 147,229 to 147,568, the `people` tool's `site` and `room` (339 as a room's JSON spaces its entry)
    # 2026-12-12, need-2026-12-12-181 folded over it: 147,568 to 147,709, the hands browser's pay clause on another card (141 as a room's JSON spaces it)
    # 2026-12-12, need-2026-12-12-184 folded over both: 147,709 to 147,908, the `worker` and `schedule` tools' words on `room` (199)
    # 2026-12-12, need-2026-12-12-184's fix: 147,908 to 147,962, those words' "that is not sealed" (54)
    # 2026-12-12, need-2026-12-12-188 folded over need-2026-12-12-184: 147,962 to 148,581, Yerk AI's `form_file` tool (619 as a room's JSON spaces its entry)
    # 2026-12-12, need-2026-12-12-185 folded over need-2026-12-12-188: 148,581 to 149,705, the hands desktop's Mac side and mac's clause on it (1,124 as a room sends them)
    # 2026-12-13, need-2026-12-12-185's fix: 149,705 to 149,770, the desktop entry's window words on the match and on typing (65 as a room sends them)
    # 2026-12-13, need-2026-12-13-192: 149,770 to 150,050, the `schedule` tool's `standing` and `said` (280 as a room's JSON spaces its entry)
    # 2026-12-13, need-2026-12-13-193 folded over need-2026-12-13-192: 150,050 to 150,599, the hands browser's `fetch` (549 as a room's JSON spaces it)
    # 2026-12-13, need-2026-12-13-194 folded over need-2026-12-13-193: 150,599 to 150,717, `ask`'s words on a room that watches no channel (118 as a room's JSON spaces them)
    # 2026-12-13, need-2026-12-13-195 folded over need-2026-12-13-194: 150,717 to 150,979, the `new_room` tool's `standing` and its words asked for no more (262 as a room's JSON spaces its entry)
    assert b["session_start"]["total"] == 151814 and context.PACK not in b["session_start"]["appended"]
    assert b[context.FIRST] == {context.PACK: 6000, "due": 2400} and b["per_message"]["cap"] == 6649   # need-2026-12-04-146, need-2026-12-06-152 (need-2026-12-05-151 on the same 100) and need-2026-12-07-159 (need-2026-12-07-158 on the same 100): the recall line's 100 each; need-2026-12-09-166 folded over need-2026-12-09-169: its 5; and over need-2026-12-09-170: its 10; need-2026-12-09-167: its 12; need-2026-12-10-174: its 13; need-2026-12-10-175 folded over it: its 12; need-2026-12-10-172: its 14; need-2026-12-11-179: its 15; need-2026-12-12-186: its 12; need-2026-12-12-181 folded over it: its 14; need-2026-12-12-184 folded over both: its 12; need-2026-12-12-187 folded over that: its 15; need-2026-12-12-188 folded over need-2026-12-12-187: its 17; owner-config-2026-12-12: its 14; need-2026-12-12-190 folded over it: its 14; need-2026-12-12-185 folded over need-2026-12-12-190: its 12; need-2026-12-13-191: its 15; need-2026-12-13-192: its 15; need-2026-12-13-193 folded over it: its 11; need-2026-12-13-194 folded over that: its 16; need-2026-12-13-195 folded over need-2026-12-13-194: its 16; need-2026-12-13-196: its 12; need-2026-12-14-198: its 13 · need-2026-11-05-60-rebuild folded over it: +10


def test_the_start_size_counts_every_part_of_a_start_and_leaves_out_the_first_messages_key_alone():
    sizes = {"a_part_of_claude_codes": 3, "mechanics": 5, "persona": 7, "pinned_memory": 11, context.FIRST: 100}
    assert context.start_size(sizes) == 3 + 5 + 7 + 11 + 2 * context.chars(context.SEP)    # three of Yerk AI's: two separators
    for part in ("a_part_of_claude_codes", *context.APPENDED):               # each part counts, by its own name
        assert context.start_size({**sizes, part: sizes.get(part, 0) + 1000}) >= context.start_size(sizes) + 1000, part
    assert context.start_size({**sizes, context.FIRST: 5000}) == context.start_size(sizes)


def test_the_maps_line_on_a_start_says_one_without_a_pack_holds_none_and_an_old_one_as_before():
    k = {"built": 1764000000.0, "upto": None, "packless": True}
    new, old = context.built_line(k, None), context.built_line({**k, "packless": False}, None)
    assert new.endswith("keeps that text. It holds no recall pack: the session's first message carried it.")
    assert old.endswith("keeps that text, so its recall pack holds nothing filed since.") and new.split(";")[0] == old.split(";")[0]


def test_the_map_has_a_table_of_its_own_for_the_first_messages_pack(tmp_path, capsys):
    t = context.pack_table(EXAMPLE_PRIVATE, tmp_path, ROOM)
    assert t["line"] == 6000 and t["status"] in ("ok", "empty") and t["size"] == len(context.first_pack_text(EXAMPLE_PRIVATE, tmp_path, ROOM))
    assert cli.main(["map", ROOM, "--private", str(EXAMPLE_PRIVATE), "--state", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "First message, as built now" in out and out.index("Session start, in load order") < out.index("First message, as built now")


# D6: yerk room new ROOM

def test_yerk_room_new_reaches_room_new_and_a_name_that_is_no_room_is_refused(y, tmp_path):
    room = y.add_room(ROOM, chan := Chan())
    say(y, room, "1", "one")
    wait_idle(room)
    first = bound(tmp_path)
    assert asyncio.run(y.control({"new": "no-such-room"}))["ok"] is False
    out = asyncio.run(y.control({"new": ROOM}))
    assert out["ok"] and (tmp_path / "rooms" / ROOM / "fresh-next").exists()
    packed(room)
    say(y, room, "2", "two")
    wait_idle(room)
    assert bound(tmp_path) != first and echoed(chan, 1).startswith("(Yerk AI: ") and context.PACK_OPENS[1] in echoed(chan, 1)
    assert echoed(chan, 1).index(PACK) > 0 and echoed(chan, 1).endswith("\n\ntwo")
    room.rp.close()
