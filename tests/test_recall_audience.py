"""A room with people is given, of its own memory, only what was said under the audience it answers now (C5b's promise: nothing
said before reaches a room's new audience). Every line a room with people files carries who it answered then (config.audience,
the line's [a:] mark); every read of the room's own lines, its first prompt's pack, the per-message recall, its recall tool and a
worker's, gives a line only when the one comparison (memory.heard) admits it for the audience its caller answers; a line from
before the mark, only while no change of audience on record is newer than it. An owner room reads every line as ever. The case
behind it: a room's people went from one to two, and the new session's first prompt carried the first audience's days.
Every person, room, word and id here is made up."""
import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

from test_audience import her_room, joined, rooms_shut, say, wait_idle  # noqa: F401  (rooms_shut: every Room shut after)
from test_room_scope import sync

from yerk_ai import memory, workers
from yerk_ai.config import OWNER_AUDIENCE, audience, room_id
from yerk_ai.engine import RoomProcess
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
    (state / "rooms" / ROOM).mkdir(parents=True, exist_ok=True)
    (state / "rooms" / ROOM / "heard.json").write_text(json.dumps({"audience": OWNER_AUDIENCE, "at": now(y).isoformat()}))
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
    rec = json.loads((state / "rooms" / ROOM / memory.HEARD).read_text()) if hasattr(memory, "HEARD") else {}
    assert rec.get("audience", audience(ROOM, y.room_confs[ROOM])) == audience(ROOM, y.room_confs[ROOM])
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
