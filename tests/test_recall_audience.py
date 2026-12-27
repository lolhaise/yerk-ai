"""A room with people is given, of its own memory, only what was said under the audience it answers now (C5b's promise: nothing
said before reaches a room's new audience). Every line a room with people files carries who it answered then (config.audience,
the line's [a:] mark); every read of the room's own lines, its first prompt's pack, the per-message recall, its recall tool and a
worker's, gives a line only when the one comparison (memory.heard) admits it for the audience its caller answers; a line from
before the mark, only while no change of audience on record is newer than it. An owner room reads every line as ever. The case
behind it: a room's people went from one to two, and the new session's first prompt carried the first audience's days.
Every person, room, word and id here is made up."""
import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import test_import
import test_move
from test_audience import Chan, her_room, joined, rooms_shut, say, wait_idle  # noqa: F401  (rooms_shut: every Room shut after)
from test_import import server  # noqa: F401  (a fixture, asked for by name)
from test_move import layer  # noqa: F401  (a fixture, asked for by name)
from test_people import install
from test_room_scope import sync

from yerk_ai import cli, context, mcp_server, memory, workers
from yerk_ai.accounts import Account
from yerk_ai.config import OWNER_AUDIENCE, audience, room_id, rooms
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, SessionTable
from yerk_ai.room import AUDIENCE_RECAP

ROOM = "her-room"
CANARY = "marrowlark-5093"                                   # said under the first audience: never given to the second
EARLY = f"the copper kettle on the porch is {CANARY}"        # the canary's line, filed under the first audience
LATE = "the copper kettle on the porch got a new lid"        # filed under the second
FOREIGN = "0a1b2c3d4e5f6a7b"                                 # a made-up audience no room here answers


def filed(y, mid, text, room=ROOM, who="p1", when=None):
    """A person's message into the room's day log as the daemon's capture files it, under who the room answers now."""
    assert y.daily.capture(room, mid, "person", text, who=who, when=when)


def legacy(y, at, mid, text, room=ROOM, cls="room", extra=""):
    """A line filed before audiences were (no [a:] mark, or `extra` marks of hand), into its day's file, written as the
    daemon wrote it then."""
    rid = room_id(room, y.room_confs[room])
    day = y.memory.daily / f"{at:%Y-%m-%d}.md"
    off = f"{at:%z}"
    line = f"- {at:%H:%M:%S}{off[:3]}:{off[3:]} {room}#{rid} person@p1: {text} [c:{cls}]{extra} [m:{mid}]"
    y.memory.daily.mkdir(parents=True, exist_ok=True)
    with day.open("a") as f:
        f.write(("" if day.exists() and day.stat().st_size else f"# {at:%Y-%m-%d}\n\n") + line + "\n")


def now(y):
    return datetime.now(y.memory.tz)


def pack(y, room=ROOM):
    return y.room_pack(room)[0]


def hits(r):
    assert r["ok"], r
    return "\n".join(h["text"] for h in r["hits"])


# T1 (R1): the first prompt of the session made for the new audience
def test_t1_the_first_prompt_after_a_change_of_people_holds_no_line_of_the_earlier_audience(tmp_path, monkeypatch):
    y, room, _ = her_room(tmp_path, monkeypatch)              # family, one made-up person
    first = audience(ROOM, y.room_confs[ROOM])
    filed(y, "c1", EARLY)
    msg, _ = say(room, y.ledger, "1", "hello", sender="person")
    wait_idle(room)
    assert CANARY in msg.sent                                 # the control: its own audience's first prompt carries it
    joined(y, 41)                                             # its people become two
    assert audience(ROOM, y.room_confs[ROOM]) != first
    filed(y, "c2", LATE, who="p41")
    msg, _ = say(room, y.ledger, "2", "hi from the newcomer", sender="person")
    wait_idle(room)
    assert msg.sent.startswith(AUDIENCE_RECAP) and "[recall pack]" in msg.sent
    assert CANARY not in msg.sent and EARLY not in msg.sent, msg.sent
    assert LATE in msg.sent                                   # what was filed after the change, for the new audience
    line = next(x for x in (y.memory.daily / f"{now(y):%Y-%m-%d}.md").read_text().splitlines() if "[m:c2]" in x)
    assert line.endswith(f" {LATE} [c:room] [a:{audience(ROOM, y.room_confs[ROOM])}] [m:c2]")
    assert memory.parse_line(line).body == LATE and memory.parse_line(line).audience == audience(ROOM, y.room_confs[ROOM])


# T1b: a post refused because the room answers others now, its message run fresh for them
def test_t1b_a_turn_refused_at_its_post_after_a_change_runs_fresh_with_no_line_of_the_earlier_audience(tmp_path, monkeypatch):
    from yerk_ai import room as rooms
    y, room, _ = her_room(tmp_path, monkeypatch)
    filed(y, "c1", EARLY)
    real, acted, checks = RoomProcess.record, [], {}

    def record(self, turn, *a, **k):                          # the owner adds a person once the reply is read, before its post
        if "trigger-oriole" in (turn.text or "") and not acted:
            joined(y, 41)
            filed(y, "c2", LATE, who="p41")
            acted.append(1)
        return real(self, turn, *a, **k)
    monkeypatch.setattr(RoomProcess, "record", record)
    chan_reply = room.channel.reply
    room.channel.post_check = lambda name, key, fits: checks.__setitem__(key, fits)

    def reply(name, text, ids, card=None, key=None):
        if (fits := checks.pop(key, None)) is not None and not fits():
            raise rooms.OtherAudience()
        return chan_reply(name, text, ids, card, key=key)
    room.channel.reply = reply
    msg, _ = say(room, y.ledger, "1", "trigger-oriole: say hello", sender="person")
    wait_idle(room)
    assert acted and msg.sent.startswith(AUDIENCE_RECAP), msg.sent      # the re-run's first prompt, for the new audience
    assert CANARY not in msg.sent and LATE in msg.sent, msg.sent


def two_audiences(tmp_path, monkeypatch):
    """her-room's first audience files the canary's line; its people become two; the second files its own; indexed."""
    y, room, state = her_room(tmp_path, monkeypatch)
    filed(y, "c1", EARLY)
    joined(y, 41)
    filed(y, "c2", LATE, who="p41")
    sync(y)
    return y, room, state


# T2: the per-message recall, each of its three reads
def test_t2a_a_message_whose_words_match_the_earlier_line_gets_no_topic_hit_of_it(tmp_path, monkeypatch):
    y, _, _ = two_audiences(tmp_path, monkeypatch)
    _, topics, _, _ = y.recall_for(ROOM, "is the copper kettle still on the porch")
    assert [t for t in topics if LATE in t["text"]], topics   # the control: its own audience's line
    assert not [t for t in topics if CANARY in t["text"]], topics


def test_a_recall_setting_that_says_false_in_quotes_is_off(tmp_path, monkeypatch):
    """`topic_recall = "false"` is a text, and any text is true: a room whose recall was switched off so was handed it all the same."""
    y, _, _ = two_audiences(tmp_path, monkeypatch)
    ask = "what do you know about the copper kettle on the porch?"
    names, topics, _, _ = y.recall_for(ROOM, ask)
    assert names and topics
    y.room_confs[ROOM].update(topic_recall="false", mention_recall="False")
    assert y.recall_for(ROOM, ask)[:3] == ([], [], [])
    y.room_confs[ROOM].update(topic_recall="true", mention_recall=True)
    assert y.recall_for(ROOM, ask)[:2] == (names, topics)


def test_t2b_a_message_asking_about_the_thing_gets_no_deep_line_of_the_earlier_audience(tmp_path, monkeypatch):
    y, _, _ = two_audiences(tmp_path, monkeypatch)
    deep, _, _, _ = y.recall_for(ROOM, "what do you know about the copper kettle?")
    assert [e for e in deep if LATE in e["text"]], deep
    assert not [e for e in deep if CANARY in e["text"]], deep


def test_t2c_a_question_about_the_past_gets_no_line_of_the_earlier_audience(tmp_path, monkeypatch):
    y, _, _ = two_audiences(tmp_path, monkeypatch)
    _, _, past, _ = y.recall_for(ROOM, "what did we say about the copper kettle last week?")
    assert [h for h in past if LATE in h["text"]], past
    assert not [h for h in past if CANARY in h["text"]], past


# T3: the room's recall tool, and a worker's, each its own audience's lines alone
def test_t3_the_rooms_recall_tool_gives_its_audience_now_its_lines_alone(tmp_path, monkeypatch):
    y, _, _ = two_audiences(tmp_path, monkeypatch)
    got = hits(asyncio.run(y.tool_recall(ROOM, "copper kettle porch", 10)))
    assert LATE in got and CANARY not in got, got
    day = asyncio.run(y.tool_read_memory(ROOM, f"daily/{now(y):%Y-%m-%d}.md", 1, 50))["text"]
    assert LATE in day and CANARY not in day                  # read_memory reads its lines as recall does
    assert "[a:" not in got and "[a:" not in day and f" {LATE} [c:room] [m:c2]" in day     # shown as before the mark


def test_t3_a_people_workers_recall_gives_the_audience_it_was_started_for_alone(tmp_path, monkeypatch):
    from test_people_workers import go, people
    p = people(tmp_path, monkeypatch)
    y, fam = p.y, "family-room"
    y.workers.conf.yerk_tools = ["recall", "read_memory"]
    conf, check = y.room_confs[fam], y.check()
    filed(y, "c1", EARLY, room=fam)
    early, = go(y.tool_worker(fam, {"action": "start", "brief": "x"}))      # started for the first audience
    token = (Path(early["staging"]) / workers.MEMORY_TOKEN).read_text()
    first = audience(fam, conf)
    conf["people"] = [*conf["people"], 41]                                    # its people change in place, as the tool does
    assert audience(fam, conf) != first
    filed(y, "c2", LATE, room=fam, who="p41")
    sync(y)

    def recall(tok):
        r, = go(y.control({"recall": {"room": fam, "query": "copper kettle porch", "k": 10}}, check("/control", tok)))
        return hits(r)
    got = recall(token)
    assert CANARY in got and LATE not in got, got                            # the earlier audience's worker: its own alone
    go(y.workers.complete(early["id"]))
    later, = go(y.tool_worker(fam, {"action": "start", "brief": "x"}))       # one started for the room's audience now
    got = recall((Path(later["staging"]) / workers.MEMORY_TOKEN).read_text())
    assert LATE in got and CANARY not in got, got
    go(y.workers.complete(later["id"]))
    there, = go(y.tool_worker("work-room", {"action": "start", "room": fam, "brief": "x"}))   # an owner room's, for it
    assert there.get("ok", True) and there.get("staging"), there
    got = recall((Path(there["staging"]) / workers.MEMORY_TOKEN).read_text())
    assert LATE in got and CANARY not in got, got


# T4: an owner room as ever
def test_t4_an_owner_rooms_pack_and_recall_give_every_line_of_the_room(tmp_path, monkeypatch):
    y, _, state = her_room(tmp_path, monkeypatch, privacy="owner", listed="")
    assert audience(ROOM, y.room_confs[ROOM]) == OWNER_AUDIENCE
    at = now(y) - timedelta(minutes=30)
    legacy(y, at, "o1", "the brass lantern by the gate is lit", cls="private")
    legacy(y, at + timedelta(minutes=1), "o2", "the brass lantern by the gate was filed for others", extra=f" [a:{FOREIGN}]")
    rid = room_id(ROOM, y.room_confs[ROOM])                   # a change on record newer than both lines
    memory.heard_file(state, rid).write_text(json.dumps({"room": rid, "first": {"audience": FOREIGN, "at": at.isoformat()}, "changes": [
        {"left": FOREIGN, "now": OWNER_AUDIENCE, "at": now(y).isoformat()}]}))
    text = pack(y)
    assert "the brass lantern by the gate is lit" in text and "was filed for others" in text, text
    sync(y)
    got = hits(asyncio.run(y.tool_recall(ROOM, "brass lantern gate", 10)))
    assert "is lit" in got and "filed for others" in got, got


# T5: lines filed before the mark
def test_t5_a_line_from_before_audiences_is_given_only_while_no_change_on_record_is_newer_than_it(tmp_path, monkeypatch):
    y, room, state = her_room(tmp_path, monkeypatch)
    legacy(y, now(y) - timedelta(minutes=5), "l1", "the walnut ladder leans on the shed")
    assert "walnut ladder" in pack(y)                         # no change on record: as ever
    say(room, y.ledger, "1", "hello", sender="person")
    wait_idle(room)
    joined(y, 41)
    say(room, y.ledger, "2", "hi from the newcomer", sender="person")
    wait_idle(room)                                           # the session for the first audience dropped: on record
    rec = memory.heard_record(state, room_id(ROOM, y.room_confs[ROOM]))
    assert rec["changes"][-1]["now"] == audience(ROOM, y.room_confs[ROOM])
    legacy(y, now(y) + timedelta(seconds=2), "l2", "the walnut ladder got a new rung")
    text = pack(y)
    assert "leans on the shed" not in text, text              # older than the change on record: not given
    assert "got a new rung" in text, text                     # newer than it: given


# T6: back to the earlier audience
def test_t6_back_to_the_earlier_audience_its_own_lines_come_back_and_the_others_do_not(tmp_path, monkeypatch):
    y, room, _ = her_room(tmp_path, monkeypatch)
    first = audience(ROOM, y.room_confs[ROOM])
    filed(y, "c1", EARLY)
    joined(y, 41)
    filed(y, "c2", LATE, who="p41")
    joined(y)                                                 # the newcomer goes: the first audience again
    assert audience(ROOM, y.room_confs[ROOM]) == first
    text = pack(y)
    assert EARLY in text and LATE not in text, text
    _, topics, _, _ = y.recall_for(ROOM, "is the copper kettle still on the porch")
    assert [t for t in topics if CANARY in t["text"]] and not [t for t in topics if LATE in t["text"]], topics


# B8's own: the paste check's read of the room's earlier days
def test_the_paste_checks_view_of_earlier_days_is_the_audience_it_answers_nows(tmp_path, monkeypatch):
    y, _, _ = her_room(tmp_path, monkeypatch)
    block = "```\nfern-ledger-882 line one\n```"
    assert y.daily.capture(ROOM, "y1", "yerk", f"here it is\n{block}", when=now(y) - timedelta(days=1))
    assert [b for b in y.earlier_blocks(ROOM) if "fern-ledger-882" in b]      # its own audience: the block is there
    joined(y, 41)
    assert not [b for b in y.earlier_blocks(ROOM) if "fern-ledger-882" in b], y.earlier_blocks(ROOM)


# Fix 20b: the record of who a room answered, kept by its id (memory.heard_now: the start, the people tool, every run's top),
# the writers by the one rule (context.filing), the mark out of a recall hit, and the two breaks that lived.
ROADS = ["deep", "pack", "past", "read_memory", "recall", "topics"]
LISTED_ONE = {"id": "41", "name": "p41", "day": "Jan 1", "by": "m:1"}      # the people tool's one added person


def record(y, room=ROOM):
    """The room's record of who it answered (memory.heard_record), found by its id."""
    return memory.heard_record(y.state, room_id(room, y.room_confs[room]))


def restart(tmp_path, y, room=ROOM):
    """The daemon started again on the same files (a restart, a deploy, a roll forward), with `room`'s Room."""
    y2 = Yerkd(y.private, y.state, only_account=Account("one", tmp_path / "cfg1"))
    return y2, y2.add_room(room, Chan())


def hits_text(r):
    return "\n".join(h["text"] for h in r.get("hits", [])) if r.get("ok") else f"NOT OK {r}"


def roads(y, room, thing, query, days):
    """What each road gives `room` now: its pack, recall_for's three reads (words, asked, past), its recall tool, and
    read_memory of each day in `days`."""
    sync(y)
    out = {"pack": y.room_pack(room)[0]}
    out["topics"] = "\n".join(t["text"] for t in y.recall_for(room, f"is the {thing} still there")[1])
    out["deep"] = "\n".join(e["text"] for e in y.recall_for(room, f"what do you know about the {thing}?")[0])
    out["past"] = "\n".join(h["text"] for h in y.recall_for(room, f"what did we say about the {thing} last week?")[2])
    out["recall"] = hits_text(asyncio.run(y.tool_recall(room, query, 10)))
    out["read_memory"] = "\n".join(asyncio.run(y.tool_read_memory(room, f"daily/{d}.md", 1, 300)).get("text", "") for d in days)
    return out


def where(got, words):
    return {w: sorted(r for r, t in got.items() if w in t) for w in words}


# R1 (J's S1): a room with people, never a session; its people change; the first session's reads
def test_q1_s1_no_session_yet_the_people_change_and_the_first_session_gets_no_line_of_before(tmp_path, monkeypatch):
    y, room, state = her_room(tmp_path, monkeypatch)                     # family, person 31: audience A, no session ever
    t = now(y) - timedelta(minutes=30)
    legacy(y, t, "u1", "the slate birdbath holds kestrel-4471")           # unmarked: before the release, or no people then
    assert y.daily.capture(ROOM, "a1", "person", "the slate birdbath holds wren-6620", who="p31")   # under A
    row0 = SessionTable(state / "sessions.json").get(ROOM)
    joined(y, 41)                                                          # audience B, the room still has no session
    msg, _ = say(room, y.ledger, "1", "hi from the newcomer", sender="person")
    wait_idle(room)
    words = ("kestrel-4471", "wren-6620")
    got = roads(y, ROOM, "slate birdbath", "slate birdbath", {f"{t:%Y-%m-%d}", f"{now(y):%Y-%m-%d}"})
    out = {"row_before": row0, "record_after": record(y),
           "first_prompt": {w: w in msg.sent for w in words}, "roads": where(got, words)}
    assert not any(out["first_prompt"].values()) and not any(out["roads"].values()), out


# R2 (J's S2): the room answered nobody (family, no people), never a session; a person added; the first session
def test_q1_s2_a_room_that_answered_nobody_gets_a_person_and_their_first_session_gets_no_line_of_before(tmp_path, monkeypatch):
    y, room, state = her_room(tmp_path, monkeypatch, listed="")          # family, no people: audience N
    t = now(y) - timedelta(minutes=20)
    assert y.daily.capture(ROOM, "o1", "owner", "the cedar gate code is heron-3318", when=t)   # filed as the daemon files it
    row0 = SessionTable(state / "sessions.json").get(ROOM)
    joined(y, 41)
    msg, _ = say(room, y.ledger, "1", "hi from the newcomer", sender="person")
    wait_idle(room)
    words = ("heron-3318",)
    got = roads(y, ROOM, "cedar gate code", "cedar gate code", {f"{t:%Y-%m-%d}", f"{now(y):%Y-%m-%d}"})
    line = next(x for x in (y.memory.daily / f"{t:%Y-%m-%d}.md").read_text().splitlines() if "[m:o1]" in x)
    out = {"row_before": row0, "o1_marked": "[a:" in line, "record_after": record(y),
           "first_prompt": {w: w in msg.sent for w in words}, "roads": where(got, words)}
    assert not any(out["first_prompt"].values()) and not any(out["roads"].values()), out


# R3 (J's Q2): unmarked lines at the upgrade; a change with a session; then back to the first audience
def test_q2_unmarked_lines_before_and_after_a_change_and_back(tmp_path, monkeypatch):
    y, room, state = her_room(tmp_path, monkeypatch)                     # family, person 31: A
    t = now(y) - timedelta(days=2)
    for i, w in enumerate(("plover-1101", "plover-1102", "plover-1103")):
        legacy(y, t + timedelta(minutes=i), f"u{i}", f"the tin rain gauge read {w}")    # three lines from before the release
    days = {f"{t:%Y-%m-%d}", f"{now(y):%Y-%m-%d}"}
    say(room, y.ledger, "1", "hello", sender="person")                    # A's session (a row for A), as on the upgrade day
    wait_idle(room)
    words = ("plover-1101", "grebe-2202", "dunlin-3303")
    a1 = where(roads(y, ROOM, "tin rain gauge", "tin rain gauge", days), words)
    joined(y, 41)                                                          # B, with a session to drop
    assert y.daily.capture(ROOM, "b1", "person", "the tin rain gauge read grebe-2202", who="p41")
    say(room, y.ledger, "2", "hi from the newcomer", sender="person")
    wait_idle(room)
    rec1 = record(y)
    b = where(roads(y, ROOM, "tin rain gauge", "tin rain gauge", days), words)
    joined(y)                                                              # the newcomer goes: A again
    assert y.daily.capture(ROOM, "a2", "person", "the tin rain gauge read dunlin-3303", who="p31")
    say(room, y.ledger, "3", "back to us", sender="person")
    wait_idle(room)
    rec2 = record(y)
    a2 = where(roads(y, ROOM, "tin rain gauge", "tin rain gauge", days), words)
    out = {"A_before_any_change": a1, "B_after_change": b, "A_back": a2, "record_1": rec1, "record_2": rec2}
    assert not b["plover-1101"] and not b["dunlin-3303"], out              # B: no line of A's, unmarked or marked
    assert not a2["grebe-2202"], out                                       # A again: no line of B's
    assert a2["plover-1101"] == ROADS and not b["plover-1101"], out        # A again: its lines from before the mark, every road


# R4: a rename in rooms.toml that keeps the channel keeps the record, as the lines keep their id
def test_a_room_renamed_with_its_channel_kept_finds_its_record_and_gets_no_line_of_before(tmp_path, monkeypatch):
    y, _, state = her_room(tmp_path, monkeypatch)                        # family, person 31: A
    t = now(y) - timedelta(minutes=30)
    legacy(y, t, "u1", "the oak bench holds puffin-5150")                 # from before the mark, said to A
    joined(y, 41)                                                          # A to B, on record
    kept = memory.heard_file(state, room_id(ROOM, y.room_confs[ROOM])).read_bytes()
    toml = (y.private / "rooms.toml").read_text()
    assert toml.count("[rooms.her-room]") == 1 and toml.count("people = [31]") == 1
    (y.private / "rooms.toml").write_text(toml.replace("[rooms.her-room]", "[rooms.his-room]").replace("people = [31]", "people = [31, 41]"))
    y2, _ = restart(tmp_path, y, "his-room")                               # the override is her-room's: rooms.toml carries B
    assert audience("his-room", y2.room_confs["his-room"]) == audience(ROOM, y.room_confs[ROOM])
    assert memory.heard_file(state, room_id("his-room", y2.room_confs["his-room"])).read_bytes() == kept     # by the id: same
    got = roads(y2, "his-room", "oak bench", "oak bench", {f"{t:%Y-%m-%d}", f"{now(y):%Y-%m-%d}"})
    assert not where(got, ("puffin-5150",))["puffin-5150"], got


# R5: the start puts each room's first sighting on record; a start with the same files writes nothing
def test_a_start_puts_each_rooms_first_sighting_on_record_and_a_second_start_writes_nothing(tmp_path, monkeypatch):
    y, _, state = her_room(tmp_path, monkeypatch)
    for n, c in y.room_confs.items():
        rec = memory.heard_record(state, room_id(n, c))
        assert rec["room"] == room_id(n, c) and rec["first"]["audience"] == audience(n, c) and rec["changes"] == [], (n, rec)
        assert memory.heard_file(state, room_id(n, c)).stat().st_mode & 0o777 == 0o600
    files = {p.name: p.read_bytes() for p in (state / memory.HEARD_DIR).iterdir()}
    assert len(files) == len({room_id(n, c) for n, c in y.room_confs.items()}), files
    restart(tmp_path, y)
    assert {p.name: p.read_bytes() for p in (state / memory.HEARD_DIR).iterdir()} == files


# R6: a change puts on record the audience it left
def test_a_change_of_people_puts_on_record_the_audience_it_left_and_the_one_it_answers(tmp_path, monkeypatch):
    y, _, _ = her_room(tmp_path, monkeypatch)
    a = audience(ROOM, y.room_confs[ROOM])
    joined(y, 41)
    b, rec = audience(ROOM, y.room_confs[ROOM]), record(y)
    assert a != b and rec["first"]["audience"] == a and rec["changes"] == [{"left": a, "now": b, "at": rec["changes"][-1]["at"]}], rec
    assert datetime.fromisoformat(rec["changes"][-1]["at"]).isoformat(timespec="seconds") == rec["changes"][-1]["at"]


# R7 (J's worker road): a worker started for B reads none of the owner's words once the room answers nobody, no run between
def test_a_people_worker_gets_none_of_the_owners_lines_once_the_room_answers_nobody_with_no_run_between(tmp_path, monkeypatch):
    import test_people_workers as tpw
    from test_people_workers import go
    real = tpw.layout

    def bare(*a, **k):                                                    # family-room with none listed in rooms.toml
        home, private, state = real(*a, **k)
        toml = (private / "rooms.toml").read_text()
        (private / "rooms.toml").write_text(re.sub(r'people = \[\d+\]\nlayer = "mom"', 'people = []\nlayer = "mom"', toml, count=1))
        return home, private, state
    monkeypatch.setattr(tpw, "layout", bare)
    p = tpw.people(tmp_path, monkeypatch)
    y, fam = p.y, "family-room"
    y.workers.conf.yerk_tools = ["recall", "read_memory"]
    conf, check, rid = y.room_confs[fam], y.check(), room_id(fam, y.room_confs[fam])
    n = audience(fam, conf)
    assert conf["people"] == [] and memory.heard_record(p.state, rid)["first"]["audience"] == n    # N on record at the start
    y.joined(fam, [LISTED_ONE])                                           # the people tool: B
    b, busy = audience(fam, conf), y.rooms[fam]
    y.add_room(fam, Chan())._fresh_recap(b)                               # a message from 41: its run's top
    y.rooms[fam] = busy
    assert b != n and memory.heard_record(p.state, rid)["changes"][-1]["now"] == b                  # B on record by then
    later, = go(y.tool_worker(fam, {"action": "start", "brief": "x"}))    # a people worker started for B
    y.joined(fam, [])                                                     # the room answers nobody
    assert audience(fam, conf) == n
    assert y.daily.capture(fam, "o1", "owner", "the copper kettle on the porch is a gift: ibis-7273",
                           when=datetime.now(y.memory.tz) + timedelta(seconds=2))                    # right after, no run between
    sync(y)
    r, = go(y.control({"recall": {"room": fam, "query": "copper kettle porch gift", "k": 10}},
                      check("/control", (Path(later["staging"]) / workers.MEMORY_TOKEN).read_text())))
    assert "ibis-7273" not in hits(r), r


def window(tmp_path, monkeypatch, listed=31):
    """her-room with a record a start of this release wrote two hours ago (for who it answered then), its daemon started."""
    priv, state = install(tmp_path, listed=listed)
    conf = rooms(priv)[ROOM]
    t0 = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=2)
    assert memory.heard_now(state, room_id(ROOM, conf), audience(ROOM, conf), at=t0) == "first"
    y, room, state = her_room(tmp_path, monkeypatch, listed=listed)
    return y, room, state, t0


# R8 (D4b): the roll forward; the same people, then people changed in the override while rolled back
def test_a_roll_forward_with_the_same_people_writes_nothing_and_after_a_change_holds_the_window_for_no_one(tmp_path, monkeypatch):
    y, _, state, t0 = window(tmp_path, monkeypatch)
    a, rid = audience(ROOM, y.room_confs[ROOM]), room_id(ROOM, y.room_confs[ROOM])
    before, during = now(y) - timedelta(days=2), now(y) - timedelta(hours=1)
    legacy(y, before, "u0", "the pewter weathervane points to tern-1010")  # before the first start, a day file of its own: A's
    legacy(y, during, "u1", "the pewter weathervane points to skua-2020")  # filed as a release with no mark files it
    days, words = {f"{x:%Y-%m-%d}" for x in (before, during, now(y))}, ("tern-1010", "skua-2020")
    kept = memory.heard_file(state, rid).read_bytes()
    y1, _ = restart(tmp_path, y)                                           # (i) the same people: nothing written
    assert memory.heard_file(state, rid).read_bytes() == kept
    assert where(roads(y1, ROOM, "pewter weathervane", "pewter weathervane", days), words) == {w: ROADS for w in words}
    (state / "rooms" / ROOM).mkdir(parents=True, exist_ok=True)
    (state / "rooms" / ROOM / "override.json").write_text(json.dumps({"people": [LISTED_ONE]}))   # changed while rolled back
    y2, _ = restart(tmp_path, y)                                           # (ii)
    b, rec = audience(ROOM, y2.room_confs[ROOM]), record(y2)
    assert rec["changes"] == [{"left": a, "now": memory.NOBODY, "at": t0.isoformat()},
                              {"left": memory.NOBODY, "now": b, "at": rec["changes"][-1]["at"]}], rec
    assert where(roads(y2, ROOM, "pewter weathervane", "pewter weathervane", days), words) == {w: [] for w in words}
    joined(y2)                                                             # the room answers A again
    assert audience(ROOM, y2.room_confs[ROOM]) == a
    assert where(roads(y2, ROOM, "pewter weathervane", "pewter weathervane", days), words) == {"tern-1010": ROADS, "skua-2020": []}


# R8b (D4b): a room that answered nobody gets a person at a start: one entry, and its own lines stay its own
def test_a_room_that_answered_nobody_gets_a_person_at_a_start_in_one_entry_and_keeps_its_own_lines(tmp_path, monkeypatch):
    y, _, state, t0 = window(tmp_path, monkeypatch, listed="")
    n, during = audience(ROOM, y.room_confs[ROOM]), now(y) - timedelta(hours=1)
    assert y.daily.capture(ROOM, "o1", "owner", "the pewter weathervane points to rail-6061", when=during)   # no mark: none listed
    days, toml = {f"{x:%Y-%m-%d}" for x in (during, now(y))}, (y.private / "rooms.toml").read_text()
    assert toml.count("people = []") == 1
    (y.private / "rooms.toml").write_text(toml.replace("people = []", "people = [41]"))
    y2, _ = restart(tmp_path, y)                                           # a person listed while no daemon ran
    b, rec = audience(ROOM, y2.room_confs[ROOM]), record(y2)
    assert b != n and rec["changes"] == [{"left": n, "now": b, "at": rec["changes"][-1]["at"]}], rec     # one entry
    assert not where(roads(y2, ROOM, "pewter weathervane", "pewter weathervane", days), ("rail-6061",))["rail-6061"]
    (y.private / "rooms.toml").write_text(toml)                            # none listed again
    y3, _ = restart(tmp_path, y)
    assert audience(ROOM, y3.room_confs[ROOM]) == n
    assert where(roads(y3, ROOM, "pewter weathervane", "pewter weathervane", days), ("rail-6061",))["rail-6061"] == ROADS


# R9: every run's top puts who the room answers on record, whatever sessions exist, before its pack is read
def test_a_runs_top_puts_a_change_made_in_place_on_record_before_its_pack(tmp_path, monkeypatch):
    y, room, _ = her_room(tmp_path, monkeypatch)                          # A on record at the start, no session row
    a = audience(ROOM, y.room_confs[ROOM])
    legacy(y, now(y) - timedelta(minutes=30), "u1", "the linen awning hides gannet-8808")
    y.room_confs[ROOM]["people"] = [31, 41]                                 # B in place: no people tool, no row
    filed(y, "c2", LATE, who="p41")                                       # under B: the pack's own line
    b, seen, real = audience(ROOM, y.room_confs[ROOM]), [], context.packs

    def packs(private, state, name, **kw):                                # what the record said as the pack was read
        seen.append(memory.heard_record(state, room_id(name, y.room_confs[name])))
        return real(private, state, name, **kw)
    monkeypatch.setattr(context, "packs", packs)
    msg, _ = say(room, y.ledger, "1", "hi from the newcomer", sender="person")
    wait_idle(room)
    assert seen and seen[0]["changes"] == [{"left": a, "now": b, "at": seen[0]["changes"][-1]["at"]}], seen
    assert "[recall pack]" in msg.sent and LATE in msg.sent and "gannet-8808" not in msg.sent, msg.sent


def line_at(t):
    return memory.parse_line(f"- {t} r#r-id person@p: a line with no mark [c:room] [m:x1]")


# R10: a line in the very second of a change is given to neither side
def test_a_line_in_the_very_second_of_a_change_is_given_to_neither_side(tmp_path):
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    memory.heard_now(tmp_path, "r-id", "2" * 16, at=t0)
    assert memory.heard_now(tmp_path, "r-id", "3" * 16, at=t0 + timedelta(hours=2)) == "changed"
    held = memory.hearing(tmp_path, "r", {"id": "r-id", "privacy": "family", "people": [7]}).held
    for t, who in (("10:59:59+00:00", {"2" * 16}), ("11:00:00+00:00", set()), ("11:00:01+00:00", {"3" * 16})):
        assert {x for x in ("2" * 16, "3" * 16) if memory.heard(line_at(t), "2026-12-01", memory.Heard(x, held))} == who, t


# R11: a state folder whose heard/ cannot be written: the start, the people tool and a run go on, each saying so once
def test_a_record_that_cannot_be_written_stops_no_start_change_or_run_and_hands_no_line_of_another_audience(tmp_path, monkeypatch, caplog):
    _, state = install(tmp_path)
    (state / memory.HEARD_DIR).write_text("a file where the folder would be\n")

    def said():
        return [r.getMessage() for r in caplog.records if r.getMessage().startswith(f"room {ROOM}: who it answers could not be put on record")]
    with caplog.at_level(logging.WARNING):
        y, room, _ = her_room(tmp_path, monkeypatch)                      # the start goes on
        assert len(said()) == 1, said()
        filed(y, "c1", EARLY)                                              # under A
        joined(y, 41)                                                      # the people tool's change goes on
        assert len(said()) == 2, said()
        filed(y, "c2", LATE, who="p41")
        msg, _ = say(room, y.ledger, "1", "hi from the newcomer", sender="person")
        wait_idle(room)                                                    # the run goes on
        assert len(said()) == 3, said()
    assert CANARY not in msg.sent and LATE in msg.sent, msg.sent
    sync(y)
    got = hits(asyncio.run(y.tool_recall(ROOM, "copper kettle porch", 10)))
    assert LATE in got and CANARY not in got, got


# R12 (D4b): a line in a span held by nobody is given to no read, one that answers nobody included
def test_a_line_in_a_span_held_by_nobody_is_given_to_no_read(tmp_path):
    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    memory.heard_now(tmp_path, "r-id", "2" * 16, at=t0)
    assert memory.heard_now(tmp_path, "r-id", "3" * 16, at=t0 + timedelta(hours=4), alone="4" * 16) == "changed"
    held = memory.hearing(tmp_path, "r", {"id": "r-id", "privacy": "family", "people": [7]}).held
    assert held == (("2" * 16, ""), (memory.NOBODY, t0.isoformat()), ("3" * 16, (t0 + timedelta(hours=4)).isoformat())), held
    for x in ("2" * 16, "3" * 16, "4" * 16, memory.NOBODY):
        assert not memory.heard(line_at("11:00:00+00:00"), "2026-12-01", memory.Heard(x, held)), x
    assert memory.heard(line_at("08:00:00+00:00"), "2026-12-01", memory.Heard("2" * 16, held))     # before the span: its own


# L1: a second change of audience is on record at its own time, not the first's
def test_a_second_change_of_audience_is_on_record_at_its_own_time(tmp_path):
    t1 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    t0, t2 = t1 - timedelta(hours=2), t1 + timedelta(hours=5)
    memory.heard_now(tmp_path, "r-id", "2" * 16, at=t0)
    memory.heard_now(tmp_path, "r-id", "0" * 16, at=t1)
    memory.heard_now(tmp_path, "r-id", "1" * 16, at=t2)
    rec = memory.heard_record(tmp_path, "r-id")
    assert rec["changes"] == [{"left": "2" * 16, "now": "0" * 16, "at": t1.isoformat(timespec="seconds")},
                              {"left": "0" * 16, "now": "1" * 16, "at": t2.isoformat(timespec="seconds")}], rec
    ln = memory.parse_line("- 11:00:00+00:00 r person@p: a line from before the mark [c:room] [m:x1]")
    held = memory.hearing(tmp_path, "r", {"id": "r-id", "privacy": "family", "people": [7]}).held
    assert not memory.heard(ln, "2026-12-01", memory.Heard("1" * 16, held))
    assert memory.heard(ln, "2026-12-01", memory.Heard("0" * 16, held))


# L2: two live tokens of one room, started for different audiences: neither read is given either audience's line
def test_two_live_tokens_of_one_room_for_different_audiences_read_no_line_of_either(tmp_path, monkeypatch):
    from test_people_workers import go, people
    p = people(tmp_path, monkeypatch)
    y, fam = p.y, "family-room"
    y.workers.conf.yerk_tools = ["recall", "read_memory"]
    conf, check = y.room_confs[fam], y.check()
    assert y.daily.capture(fam, "c1", "person", f"the copper kettle on the porch is {CANARY}", who="p1")
    early, = go(y.tool_worker(fam, {"action": "start", "brief": "x"}))       # for the first audience
    conf["people"] = [*conf["people"], 41]
    assert y.daily.capture(fam, "c2", "person", "the copper kettle on the porch got a new lid", who="p41")
    d = tmp_path / "second-worker"                                            # the room's second token, as a re-attach gives it
    d.mkdir()
    spec = json.loads((Path(early["staging"]) / "worker.json").read_text())
    spec["audience"] = audience(fam, conf)
    (d / "worker.json").write_text(json.dumps(spec))
    (d / workers.MEMORY_TOKEN).write_text("b" * 32)
    (d / workers.MEMORY_TOKEN).chmod(0o600)
    y.workers.keep_token({"id": "w2nd", "room": fam, "staging": str(d)})
    sync(y)
    for tok in ((Path(early["staging"]) / workers.MEMORY_TOKEN).read_text(), "b" * 32):
        r, = go(y.control({"recall": {"room": fam, "query": "copper kettle porch", "k": 10}}, check("/control", tok)))
        got = hits(r)
        assert CANARY not in got and "new lid" not in got, got


# M1 (J's Q7, D3): a people room's note superseded by a correction, then recalled: no [a:] mark in any hit
def test_q7_a_recall_after_a_correction_shows_no_audience_mark(tmp_path, monkeypatch):
    y, room, state = her_room(tmp_path, monkeypatch)                     # family, person 31
    s, rd = y.scoped.get(ROOM, y.memory), y.reader(ROOM)
    r1 = memory.remember(s, y.daily, ROOM, "m1", "the red ladder is in the barn by the gate", "", (), rd)
    assert r1["ok"], r1
    r2 = memory.remember(s, y.daily, ROOM, "m2", "the red ladder is now in the shed by the gate", "",
                         (f"{r1['cite']} | the red ladder is in the barn by the gate",), rd)
    assert r2["ok"], r2
    sync(y)
    got = asyncio.run(y.tool_recall(ROOM, "red ladder gate", 10))
    texts = [h["text"] for h in got.get("hits", [])]
    day = asyncio.run(y.tool_read_memory(ROOM, r2["cite"].split("/", 1)[-1].rpartition(":")[0], 1, 50)).get("text", "")
    raw = (y.memory.daily / r2["cite"].rpartition("/")[2].rpartition(":")[0]).read_text() if "/" in r2["cite"] else ""
    out = {"hits_with_mark": [t[-150:] for t in texts if "[a:" in t], "hits": len(texts), "read_memory_mark": "[a:" in day,
           "file_lines_marked": raw.count("[a:"), "r2_cite": r2.get("cite")}
    assert not out["hits_with_mark"] and not out["read_memory_mark"], out


# W1 (J's Q4, D2): `yerk calls fix`'s note, filed after the people tool added someone, is given to the audience it was filed under
def test_q4_a_line_filed_by_the_call_fix_log_is_given_to_the_audience_it_was_filed_under(tmp_path, monkeypatch):
    y, room, state = her_room(tmp_path, monkeypatch)                     # family, person 31 in rooms.toml: A
    joined(y, 41)                                                          # the people tool adds 41 (override): the room answers B
    (y.memory.root / "sheds.md").write_text("# Sheds\n\n- the blue shed is let for 20 a month (her-room) [m:s-1]\n")
    cid = y.ledger.call(t=time.time(), room=ROOM, session_id="s", turn="tk-1", whom=ROOM, call="The blue shed is 20 a month.",
                        reads=json.dumps(["sheds.md:3"]), no_reads=0)
    assert cli.main(["calls", "fix", str(cid), "sheds.md:3", "the blue shed is 45 a month: heron-9911",
                     "--private", str(y.private), "--state", str(state)]) == 0                       # cmd_calls itself
    day = f"{now(y):%Y-%m-%d}"
    raw = next(x for x in (y.memory.daily / f"{day}.md").read_text().splitlines() if "heron-9911" in x)
    sync(y)
    b_now = audience(ROOM, y.room_confs[ROOM])
    got_b = roads(y, ROOM, "blue shed", "blue shed", {day})
    joined(y)                                                              # 41 goes: the room answers A
    a_now = audience(ROOM, y.room_confs[ROOM])
    got_a = roads(y, ROOM, "blue shed", "blue shed", {day})
    mark = getattr(memory.parse_line(raw), "audience", "")
    out = {"mark_is_B_the_room_then": mark == b_now, "mark_is_A_rooms_toml": mark == a_now,
           "B_given_on": sorted(k for k, t in got_b.items() if "heron-9911" in t),
           "A_given_on": sorted(k for k, t in got_a.items() if "heron-9911" in t)}
    assert not out["A_given_on"], out                                      # filed while the room answered B: never A's
    assert out["B_given_on"] == ROADS, out                                 # and B's, on every road


# W2 (D2): the import's lines in a room the people tool added someone to carry the audience the room answers
def test_the_imports_lines_in_a_room_the_people_tool_added_to_carry_the_audience_it_answers(request):
    priv, state, _ = request.getfixturevalue("server")
    toml = (priv / "rooms.toml").read_text()
    for name in ("cousin", "kid"):                                        # a layer of its own, as the daemon has a people room
        (priv / name).mkdir(mode=0o700)
        toml = toml.replace(f"[rooms.{name}-room]\n", f'[rooms.{name}-room]\nlayer = "{name}"\n')
    (priv / "rooms.toml").write_text(toml)
    (state / "rooms" / "cousin-room").mkdir(parents=True)
    (state / "rooms" / "cousin-room" / "override.json").write_text(json.dumps({"people": [{"id": str(test_import.UNCLE), "name": "uncle-handle"}]}))
    assert test_import.run(priv, state, "discord:60") == 0
    conf = rooms(priv)["cousin-room"]
    answered = audience("cousin-room", {**conf, "people": [test_import.COUSIN, test_import.UNCLE]})
    marks = [memory.parse_line(x).audience for x in test_import.day_lines(priv)]
    assert marks and set(marks) == {answered} and answered != audience("cousin-room", conf), marks


# W3 (D2): `yerk room add`'s history in a room the people tool added someone to carries the audience the room answers
def test_a_moves_history_in_a_room_the_people_tool_added_to_carries_the_audience_it_answers(request):
    priv, state, _ = request.getfixturevalue("layer")
    (state / "rooms" / "cousin-on-yerk").mkdir(parents=True)
    (state / "rooms" / "cousin-on-yerk" / "override.json").write_text(json.dumps({"people": [{"id": str(test_move.UNCLE), "name": "uncle"}]}))
    assert test_move.run(priv, state, "cousin", "--from", f"discord:{test_move.OLD}", "--person", str(test_move.COUSIN)) == 0
    conf = rooms(priv)["cousin-on-yerk"]
    answered = audience("cousin-on-yerk", {**conf, "people": [test_move.COUSIN, test_move.UNCLE]})
    marks = [memory.parse_line(x).audience for x in test_move.day_lines(priv)]
    assert marks and set(marks) == {answered} and answered != audience("cousin-on-yerk", conf), marks


# P5 (fix 20b part two): a room session's own reads, the per-message recall, its recall and its read_memory, read as the audience the
# session that calls was made for (its token's, as the token check gives it), not as who its room answers at the call
SID_A, TOKEN_A = "sa1", "ta" * 16                     # the session made for the first audience, and its process's token
INSTALL = {"kind": "install", "room": ""}             # the install's own call, as the token check gives it (mcp_server.checker)
ASK = "is the copper kettle still on the porch"


def made_then_changed(tmp_path, monkeypatch, made=None):
    """her-room's session bound for the audience it answers (A), or for `made`, with its token; A's line filed; the people tool
    adds 41 (the room answers B); B's line filed; indexed. The session's row is not dropped: no turn runs. (y, A, B)"""
    y, _, state = her_room(tmp_path, monkeypatch)
    a = audience(ROOM, y.room_confs[ROOM])
    SessionTable(state / "sessions.json").bind(ROOM, SID_A, "one", token=TOKEN_A, audience=a if made is None else made)
    filed(y, "c1", EARLY)
    joined(y, 41)
    filed(y, "c2", LATE, who="p41")
    sync(y)
    assert audience(ROOM, y.room_confs[ROOM]) != a
    return y, a, audience(ROOM, y.room_confs[ROOM])


def call_as(auth):
    """A tool call's context as the server hands it to the tool: its request's state holds who the token check found (Guard)."""
    return SimpleNamespace(request_context=SimpleNamespace(request=SimpleNamespace(state=SimpleNamespace(yerk_auth=auth))))


def tool(y, name):
    """The room's tool as the server keeps it (mcp_server.build), its own function."""
    return mcp_server.build(y, y.port, y.hook)._tool_manager.get_tool(name).fn


def prompt_context(y, auth):
    """What the hook's UserPromptSubmit hands the session that `auth` names (None: a call with no token) for ASK."""
    out = asyncio.run(y.hook({"hook_event_name": "UserPromptSubmit", "session_id": SID_A, "prompt": ASK}, auth))
    return out["hookSpecificOutput"]["additionalContext"]


def day_text(y, auth):
    got = json.loads(asyncio.run(tool(y, "read_memory")(path=f"daily/{now(y):%Y-%m-%d}.md", from_line=1, lines=50, ctx=call_as(auth))))
    assert got["ok"], got
    return got["text"]


def recalled(y, auth):
    return hits(json.loads(asyncio.run(tool(y, "recall")(query="copper kettle porch", k=10, ctx=call_as(auth)))))


# P5a: the per-message recall of the session made for A, its room answering B since
def test_a_sessions_own_per_message_recall_reads_the_audience_it_was_made_for_after_its_rooms_people_change(tmp_path, monkeypatch):
    y, a, _ = made_then_changed(tmp_path, monkeypatch)
    auth = y.check()("/hook", TOKEN_A)
    assert auth == {"kind": "room", "room": ROOM, "session_id": SID_A, "audience": a}     # the call, as the token check builds it
    said = prompt_context(y, auth)
    assert EARLY in said and LATE not in said, said


# P5b: the room's recall tool, called by that session
def test_a_sessions_own_recall_tool_reads_the_audience_it_was_made_for_after_its_rooms_people_change(tmp_path, monkeypatch):
    y, a, _ = made_then_changed(tmp_path, monkeypatch)
    auth = y.check()("/mcp", TOKEN_A)
    assert auth == {"kind": "room", "room": ROOM, "session_id": SID_A, "audience": a}
    got = recalled(y, auth)
    assert EARLY in got and LATE not in got, got


# P5c: the room's read_memory, called by that session
def test_a_sessions_own_read_memory_reads_the_audience_it_was_made_for_after_its_rooms_people_change(tmp_path, monkeypatch):
    y, a, _ = made_then_changed(tmp_path, monkeypatch)
    day = day_text(y, y.check()("/mcp", TOKEN_A))
    assert EARLY in day and LATE not in day, day


# P5d (control): a call no session's token made, the install's own, reads the room as it answers now
def test_an_install_call_to_the_rooms_recall_and_read_memory_reads_the_room_as_it_answers_now(tmp_path, monkeypatch):
    y, _, _ = made_then_changed(tmp_path, monkeypatch)
    real = mcp_server.caller_room
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: real(ctx) or ROOM)      # the install's call names no room: her-room here
    got, day = recalled(y, INSTALL), day_text(y, INSTALL)
    assert LATE in got and EARLY not in got, got
    assert LATE in day and EARLY not in day, day


# P5e: a session row with no audience ("", a row from before audiences) reads none of a people room's own lines, at any of its doors
def test_a_session_row_with_no_audience_reads_none_of_a_people_rooms_own_lines(tmp_path, monkeypatch):
    y, _, _ = made_then_changed(tmp_path, monkeypatch, made="")
    auth = y.check()("/mcp", TOKEN_A)
    assert auth == {"kind": "room", "room": ROOM, "session_id": SID_A, "audience": ""}
    for read in (recalled(y, auth), day_text(y, auth), prompt_context(y, y.check()("/hook", TOKEN_A))):
        assert CANARY not in read and "new lid" not in read, read


# P5f: after the session's own recall, an install call in the same context reads the room as it answers now (the reset)
def test_after_a_sessions_own_read_an_install_call_in_the_same_context_reads_the_room_as_it_answers_now(tmp_path, monkeypatch):
    y, _, _ = made_then_changed(tmp_path, monkeypatch)
    real = mcp_server.caller_room
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: real(ctx) or ROOM)
    recall, mine = tool(y, "recall"), call_as(y.check()("/mcp", TOKEN_A))

    async def both():                                  # one task: the two calls share its context
        first = hits(json.loads(await recall(query="copper kettle porch", k=10, ctx=mine)))
        return first, hits(json.loads(await recall(query="copper kettle porch", k=10, ctx=call_as(INSTALL))))
    first, then = asyncio.run(both())
    assert EARLY in first and LATE not in first, first
    assert LATE in then and EARLY not in then, then


# P5g (control): a hook call with no token whose payload names the A session reads the room as it answers now (that row is a
# gate line's comparison, C5g-1b F1, and not made a read), also right after that session's own hook call in the same context
def test_a_hook_call_with_no_token_naming_the_earlier_session_reads_the_room_as_it_answers_now(tmp_path, monkeypatch):
    y, a, _ = made_then_changed(tmp_path, monkeypatch)
    assert y.hook_made(ROOM, {"session_id": SID_A}, None) == a
    ask = {"hook_event_name": "UserPromptSubmit", "session_id": SID_A, "prompt": ASK}

    async def both():                                  # one task: the two calls share its context
        await y.hook(ask, y.check()("/hook", TOKEN_A))
        return (await y.hook(ask))["hookSpecificOutput"]["additionalContext"]
    for said in (prompt_context(y, None), asyncio.run(both())):
        assert LATE in said and EARLY not in said, said
