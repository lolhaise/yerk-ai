"""Every room works on today's lessons. A session keeps the start it began with, and what changed since rides its messages. The case
behind it: a message holds 10,000 characters, a room three weeks into its session was owed 260,000, and what the ceiling cut was
marked as told, so a correction never reached the room it was given in. Now a message tells whole lines and the rest wait for the
next one; a room owed more than a message carries goes on, on the start built that day, at the first compaction that comes anyway,
in the very session that compaction leaves; `yerk doctor` names each room that is owed that much. Every room, lesson and value here
is made up."""
import asyncio
import json
import re
import shutil
import time
from pathlib import Path

import pytest
from test_room_freshen import DAY, FAKE, ROOM, ROWS, Chan, folder, forks, gate, moves, once, record, say, settled, until, wait_idle  # noqa: F401

from yerk_ai import cli, context, doctor, lessons, memory, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE, OWNER_AUDIENCE, audience, budgets, load_toml, rooms
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import SessionTable
from yerk_ai.room import AUDIENCE_RECAP, TAIL_HEAD

QUIET = "example-quiet"                                    # another room of the example layer's
BODY = "Since the first count is often wrong, count again from the other end, and write both counts down before the tray goes in. "


def lesson(i, words="the old way", rooms=(), day=1, size=900):
    text = (BODY * (size // 100))[:size - 80]
    return lessons.Lesson(f"job-{i}", f"job {i}", f"Do job {i} {words}.", f"{text.rstrip()} End of job {i}, {words}.", "shared", tuple(rooms), (),
                          f"{ROOM}, 2026-11-{day:02d} 09:00:00+00:00")


class Install:
    """A private layer of its own with a converted store of `n` lessons and one room's extra lines in rooms.toml; its daemon."""
    def __init__(self, tmp: Path, n=12, key="", limits="[limits]\nuncapped = true\n"):
        self.private, self.state, self.tmp = tmp / "private", tmp / "state", tmp
        shutil.copytree(EXAMPLE_PRIVATE, self.private)
        (self.private / "yerkd.toml").write_text(limits)
        toml = self.private / "rooms.toml"
        toml.write_text(toml.read_text().replace(f"[rooms.{ROOM}]\n", f"[rooms.{ROOM}]\n{key}\n", 1))
        self.root = memory.settings(self.private, self.state).root
        (self.root / lessons.DIR).mkdir(parents=True)
        for i in range(n):
            lessons.put(self.root, lesson(i))
        self.y = self.daemon()

    def daemon(self):
        y = Yerkd(self.private, self.state, only_account=Account("one", self.tmp / "cfg1"))
        y.budgets["session"]["precompact_within"] = 0
        return y

    def change(self, which, words="the new way", first_day=2):
        for k, i in enumerate(which):
            lessons.put(self.root, lesson(i, words, day=first_day + k))

    def whole(self, i):
        return lessons.parse(self.root / lessons.DIR / f"job-{i}.md").whole

    def owed(self, room=ROOM):
        return self.y.owes(room, bound_of(self.state, room))

    def hook(self, prompt="hello", sid=None):
        """What the prompt hook puts in front of the room for a message in its bound session."""
        sid = sid or bound_of(self.state)
        out = asyncio.run(self.y._hook("UserPromptSubmit", ROOM, {"hook_event_name": "UserPromptSubmit", "session_id": sid, "prompt": prompt}))
        return out["hookSpecificOutput"]["additionalContext"]


def bound_of(state, room=ROOM):
    return (SessionTable(state / "sessions.json").get(room) or {}).get("session_id")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    monkeypatch.setenv("FAKE_CLAUDE_TRANSCRIPT", str(ROWS))
    return tmp_path


def talking(inst, chan=None, y=None):
    """The room, its session begun on the store as it stands."""
    y = y or inst.y
    room = y.add_room(ROOM, chan or Chan())
    say(y, room, "1", "hello")
    wait_idle(room)
    return room


def compacts(inst, room, mid, text="a turn in the band", y=None, meanwhile=lambda: None):
    """A turn that ends in the room's own copy band: its copy compacts and is taken, nothing asked for. `meanwhile`: done once that turn is asked."""
    y, n = y or inst.y, len([r for r in (y or inst.y).ledger.rows(50) if str(r["note"] or "").startswith("copy ")])
    room.window, room.precompact_within = 1_000_000, 1.0
    say(y, room, mid, f"{text} CONTEXT:30000")
    meanwhile()
    until(lambda: len([r for r in y.ledger.rows(50) if str(r["note"] or "").startswith("copy ")]) > n)
    settled(room)
    until(room.exited.is_set)
    room.precompact_within = 0


def start_of(inst):
    return (folder(inst.state) / "starts" / f"{bound_of(inst.state)}.md").read_text()


# the compaction that comes anyway

def test_a_room_owed_more_than_a_message_carries_goes_on_on_todays_start_at_the_compaction_its_size_makes(env):
    inst = Install(env)
    room = talking(inst, chan := Chan())
    old = room.rp.session_id
    inst.change(range(8))
    lessons.put(inst.root, lesson(99, "for the first time", day=20))
    assert inst.owed()[0] == 9 and inst.owed()[1] > context.carries(inst.y.budgets) == 4000
    assert not moves(inst.y) and not forks(env)                                        # owed that much, no compaction is started for it
    compacts(inst, room, "2")
    assert len(forks(env)) == 1 and not (folder(inst.state) / "freshen").exists()      # one copy, the room's own; nobody asked
    moved, note = record(inst.state), moves(inst.y)[0]["note"]
    assert moved["from"] == old and moved["to"] == bound_of(inst.state) != old and "on today's start, 9 changed lesson(s) owed" in note
    say(inst.y, room, "3", "after it")
    wait_idle(room)
    assert room.rp.session_id == moved["to"] and room.rp.resume_arg and chan.replies[-1].endswith("after it")
    start = start_of(inst)
    assert all(inst.whole(i) in start for i in (*range(12), 99)) and "job 3 the old way" not in start
    assert inst.owed() == (0, 0) and context.NEWS not in inst.hook()                   # nothing owed, nothing told twice
    compacts(inst, room, "4")
    assert len(moves(inst.y)) == 1                                                     # its next one keeps that start
    if room.rp:
        room.rp.close()


def test_a_room_owed_less_keeps_its_session_and_its_next_message_carries_every_changed_line_whole(env):
    inst = Install(env)
    room = talking(inst)
    began = start_of(inst)
    inst.change(range(4), first_day=3)
    n, size = inst.owed()
    assert n == 4 and 3500 < size <= context.carries(inst.y.budgets)
    compacts(inst, room, "2")
    assert not moves(inst.y) and room.rp.alive() and start_of(inst) == began            # the copy, on the start its session began with
    lines = [{"key": "", "text": "a line on file " + "x" * 400, "cite": f"memory/example.md:{i}", "named": "example"} for i in range(40)]
    inst.y.recall_for = lambda r, p: (lines, [], [], [])                                 # a recall part that would fill the message alone
    (inst.state / lessons.MISSES).write_text(json.dumps({ROOM: [[f"rules/job-{i}.md", "no example " + "x" * 300] for i in range(8, 11)]}))   # and the night's
    text = inst.hook("who is example?")
    assert all(f"changed in rules.md: {inst.whole(i)[2:]}" in text.splitlines() for i in range(4))
    assert "more changed lines" not in text and "the old way" not in text and context.chars(text) < 10000 - context.APPROVAL
    assert text.count("no example ") == 3
    assert context.NEWS not in inst.hook("and the next")
    room.rp.close()


def told(text):
    """The changed lines a message told, in order."""
    return [x for x in text.splitlines() if re.match(r"(?:new|changed|replaced) in ", x)]


def test_a_room_kept_out_by_its_key_keeps_its_start_and_is_told_everything_whole_over_its_next_messages(env):
    inst = Install(env, n=30, key="freshen = false")
    room = talking(inst)
    began = start_of(inst)
    inst.change(range(24))
    lessons.drop(inst.root, "job-29", "2026-11-28")
    compacts(inst, room, "2")
    assert not moves(inst.y) and start_of(inst) == began and inst.owed()[0] == 25
    said, texts = [], []
    while (text := inst.hook(f"message {len(texts)}")) and told(text):
        texts.append(text)
        said += told(text)
        assert context.chars(text) < 10000 - context.APPROVAL and "[uncapped: " not in text           # nothing cut
        assert len(texts) < 12
    want = [f"changed in rules.md: {inst.whole(i)[2:]}" for i in range(24)] + [f"replaced in rules.md: {lesson(29).whole[2:]}"]
    assert sorted(said) == sorted(want) and len(texts) > 1                                             # each once, whole
    assert said[0] == want[23] and said[-1] == want[-1]                                                # the newest correction first
    kept = folder(inst.state) / "work" / context.CHANGED
    assert all(t.splitlines()[-1] == context.NEWS_MORE.format(n=len(want) - k, kept=kept) or k == len(want)
               for t, k in zip([t[:t.index(context.CHANGED) + len(context.CHANGED) + 1] if context.CHANGED in t else t for t in texts],
                               [sum(len(told(x)) for x in texts[:i + 1]) for i in range(len(texts))]))
    ok, line = room.freshen()                                                                          # asked by hand, it goes on all the same
    assert ok and line.startswith("this room is owed 25 changed lessons\n")
    until(lambda: moves(inst.y) and room.exited.is_set())


def test_a_room_that_went_back_keeps_its_old_start_until_it_is_asked_again_or_new(env):
    inst = Install(env)
    room = talking(inst)
    old, began = room.rp.session_id, start_of(inst)
    inst.change(range(8))
    compacts(inst, room, "2")
    assert len(moves(inst.y)) == 1 and room.back()[0] and bound_of(inst.state) == old
    compacts(inst, room, "3")
    assert len(moves(inst.y)) == 1 and bound_of(inst.state) != old and start_of(inst) == began          # owed as much, and left alone
    assert not room.moved_sweep(now=time.time() + 90 * DAY)
    ok, line = room.freshen()
    assert ok and line.startswith("this room is owed 8 changed lessons\n")
    until(lambda: len(moves(inst.y)) == 2 and room.exited.is_set())
    assert "back" not in record(inst.state)


def test_the_two_roads_hand_the_next_turn_the_same_but_for_the_start(env, monkeypatch, gate):  # noqa: F811
    """The same room, played once through a compaction that keeps its start and once through one that takes today's: the session's
    transcript, the message with its tail, its pack and the text that waited, and the account and audience are the same."""
    hands = []

    def overtaken():                                                   # the copy still compacts: this is answered on the live session, and is its tail
        until(lambda: room.fork is not None)
        say(inst.y, room, "3", "said while it compacted")
        wait_idle(room)
        gate.set()
    for road, key in (("kept", "freshen = false"), ("today's", "")):
        (tmp := env / road.replace("'", "")).mkdir()
        monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp / "argv.jsonl"))
        inst = Install(tmp, key=key)
        room = talking(inst, chan := Chan())
        room.pack = lambda: "[recall pack] a made-up commitment"
        inst.change(range(8))
        gate.clear()
        compacts(inst, room, "2", "said before the copy compacts", meanwhile=overtaken)
        assert len(moves(inst.y)) == (road != "kept")
        say(inst.y, room, "4", "and the room goes on")
        wait_idle(room)
        row = SessionTable(inst.state / "sessions.json").get(ROOM)
        ids = {bound_of(inst.state): "ID", str(tmp): "TMP"}
        rows = [json.loads(x) for x in Path(row["transcript"]).read_text().splitlines()]
        flat = json.dumps([{k: v for k, v in r.items() if k not in ("uuid", "timestamp", "cwd")} for r in rows])
        for k, v in ids.items():
            flat = flat.replace(k, v)
        flat, message = (re.sub(r"\[\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\]", "[then]", x) for x in (flat, chan.replies[-1]))       # the tail's times
        hands.append({"rows": flat, "message": message, "account": row["account"], "audience": row["audience"],
                      "resumed": room.rp.session_id == bound_of(inst.state), "start": start_of(inst)})
        room.rp.close()
    kept, today = hands
    assert "isCompactSummary" in kept["rows"] and kept["message"] == (
        f"echo: {TAIL_HEAD}\n\n[then] owner: said while it compacted\n[then] the room: echo: said while it compacted\n\n"
        "[recall pack] a made-up commitment\n\nand the room goes on")
    assert {k: v for k, v in kept.items() if k != "start"} == {k: v for k, v in today.items() if k != "start"}
    assert "job 3 the old way" in kept["start"] and "job 3 the new way" in today["start"] and "the old way" not in today["start"].split("job-7.md")[0]


# the walls

def test_nobodys_room_is_counted_or_given_a_lesson_it_may_not_have(env):
    inst = Install(env)
    room = talking(inst)
    for i in range(40, 52):
        lessons.put(inst.root, lesson(i, "a secret of the quiet room", rooms=(QUIET,), day=9))
    assert inst.owed() == (0, 0)                                                        # none of them is this room's to be owed
    compacts(inst, room, "2")
    assert not moves(inst.y)
    inst.change(range(8))
    compacts(inst, room, "3")
    say(inst.y, room, "4", "on today's")
    wait_idle(room)
    assert len(moves(inst.y)) == 1 and "secret" not in start_of(inst) and "secret" not in inst.hook()
    room.rp.close()


def test_a_sealed_room_is_owed_its_own_files_lines_alone_and_starts_on_no_shared_lesson(env):
    inst = Install(env, key="sealed = true")
    room = talking(inst)
    inst.change(range(10))
    assert inst.owed() == (0, 0)
    book = inst.private / str(rooms(inst.private)[ROOM]["rulebook"])
    book.write_text(book.read_text() + "".join(f"- Its own line {i}: " + "kept the example way, " * 12 + "\n" for i in range(20)))
    n, size = inst.owed()
    assert n == 0 and size > context.carries(inst.y.budgets)
    compacts(inst, room, "2")
    say(inst.y, room, "3", "on today's")
    wait_idle(room)
    assert len(moves(inst.y)) == 1 and "Its own line 19" in start_of(inst) and "job 3" not in start_of(inst)
    room.rp.close()


def test_a_move_never_crosses_who_its_session_was_made_for(env):
    inst = Install(env)
    room = talking(inst, chan := Chan())
    inst.change(range(8))
    compacts(inst, room, "2")
    moved = record(inst.state)
    assert moved["from_audience"] == OWNER_AUDIENCE and SessionTable(inst.state / "sessions.json").get(ROOM)["audience"] == OWNER_AUDIENCE
    (folder(inst.state) / "copy-tail").write_text(json.dumps({"session_id": moved["to"], "text": "OWNER-WORDS"}))
    room.conf.update({"privacy": "family", "people": [11]})                              # who it answers changed before any message
    say(inst.y, room, "3", "and now?")
    wait_idle(room)
    assert room.rp.session_id not in (moved["to"], moved["from"]) and AUDIENCE_RECAP in chan.replies[-1] and "OWNER-WORDS" not in chan.replies[-1]
    assert SessionTable(inst.state / "sessions.json").get(ROOM)["audience"] == audience(ROOM, room.conf) != OWNER_AUDIENCE
    assert room.back() == (False, words.BACK_AUDIENCE)
    room.rp.close()


# what is told, and what is owed

def news(inst, look, sid, most=4000):
    rules = inst.root / memory.RULES
    return context.news(look, sid, inst.private, rooms(inst.private)[ROOM], rules, most, look.parent / "work" / context.CHANGED, ROOM, inst.state, True)


def test_a_line_longer_than_a_page_waits_and_never_holds_up_the_ones_after_it(tmp_path):
    inst, look = Install(tmp_path, n=4), tmp_path / "look" / "rules-seen.json"
    news(inst, look, "")
    lessons.put(inst.root, lesson(3, "at great length", day=28, size=9000))
    inst.change((0, 1), first_day=5)
    text = news(inst, look, "s1")
    assert len(told(text)) == 2 and "at great length" not in text and text.splitlines()[-1].startswith("1 more changed lines come")
    assert "at great length" in (look.parent / "work" / context.CHANGED).read_text()      # whole, in the file the line names
    assert told(news(inst, look, "s1")) == [] and told(news(inst, look, "s1", 20_000)) == [f"changed in rules.md: {inst.whole(3)[2:]}"]
    assert news(inst, look, "s1") == ""


def test_a_compaction_inside_the_session_owes_what_changed_since_its_start_again(env):
    inst = Install(env)
    room = talking(inst)
    sid = room.rp.session_id
    inst.change(range(3))
    first = told(inst.hook())
    assert len(first) == 3 and not told(inst.hook("again"))
    compact = {"hook_event_name": "SessionStart", "source": "compact", "session_id": sid}
    asyncio.run(inst.y._hook("SessionStart", ROOM, compact))
    assert told(inst.hook("after it")) == first and not told(inst.hook("and again"))       # the summary took them: told once more
    asyncio.run(inst.y._hook("SessionStart", ROOM, {**compact, "session_id": "a-copys-own"}))
    assert not told(inst.hook("a copy's compaction"))                                      # a copy off to the side leaves the record
    room.rp.close()


def test_a_compaction_marks_as_told_only_the_lessons_it_has_room_for(env):
    inst = Install(env, n=30)
    room = talking(inst)
    inst.change(range(24))
    sid = room.rp.session_id
    out = asyncio.run(inst.y._hook("SessionStart", ROOM, {"hook_event_name": "SessionStart", "source": "compact", "session_id": sid}))
    text = out["hookSpecificOutput"]["additionalContext"]
    given = [i for i in range(24) if inst.whole(i) in text]
    assert 3 < len(given) < 24 and context.chars(text) < 10000 and "were cut" not in text
    path = folder(inst.state) / context.TOLD
    assert len(json.loads(path.read_text())["told"]) == len(given)
    left = next(i for i in range(24) if i not in given)
    rode, _ = inst.y.rules_topic(ROOM, sid, f"how is job {left} done?", 9000)
    assert inst.whole(left) in rode                                                         # one it had no room for still rides its topic
    room.rp.close()


def test_a_session_from_before_the_lessons_is_owed_each_one_its_start_does_not_hold(env):
    inst = Install(env)
    room = talking(inst)
    kept = folder(inst.state) / "starts" / f"{room.rp.session_id}.md"
    kept.write_text("# Rules\n- job 1: an old one-line rule\n" + "\n".join(inst.whole(i) for i in (0, 5)) + "\n")
    for texts in ({}, {"mechanics": context.mechanics(), "rules": "- job 1: an old one-line rule"}):       # no texts kept beside it, or old ones
        kept.with_suffix(".json").write_text(json.dumps(texts))
        n, size = inst.owed()
        assert n == 10 and size > 9000
    compacts(inst, room, "2")
    assert len(moves(inst.y)) == 1
    kept.unlink()
    assert context.owed(folder(inst.state), room.name, inst.private, room.conf, inst.root / memory.RULES, ROOM) == (0, 0)


def test_a_store_that_does_not_read_costs_the_count_and_never_the_take(env, monkeypatch, caplog):
    inst = Install(env)
    room = talking(inst)
    inst.change(range(8))
    done = once(monkeypatch, context, "owed")
    compacts(inst, room, "2")
    assert done and not moves(inst.y) and room.rp.alive() and "is owed could not be read" in caplog.text
    room.rp.close()


def test_a_capped_installs_line_is_its_rules_part_and_its_note_names_the_file_as_before(env):
    inst = Install(env, limits="")
    assert context.carries(inst.y.budgets) == inst.y.budgets["per_message"]["on_hit"]["rules"]
    room = talking(inst)
    inst.change(range(8))
    note = next(x for x in inst.hook().splitlines() if x.startswith(context.NEWS))
    assert "8 lines new or replaced, past the 1,500 characters this note holds; read them: Read" in note
    compacts(inst, room, "2")
    assert len(moves(inst.y)) == 1
    say(inst.y, room, "3", "hi")
    wait_idle(room)
    assert "Do job 3 the new way. (rules/job-3.md)" in start_of(inst)                        # its index line, today's
    room.rp.close()


def test_the_line_is_what_the_median_message_has_left_beside_its_recall():
    b = budgets()
    assert b["hook"]["news"] == 4000 and context.carries({**b, "limits": {"uncapped": True}}) == 4000
    assert context.carries(b) == b["per_message"]["on_hit"]["rules"]


# the doctor

def finding(inst, y=None):
    found: list[str] = []
    doctor.checks(inst.private, inst.state, load_toml(inst.private / "yerkd.toml"), memory.settings(inst.private, inst.state), time.time(), {}, found, True)
    return [x for x in found if "changed rules than one message carries" in x or "rooms' starts" in x]


def test_the_doctor_names_each_room_owed_more_than_a_message_carries_and_how_many_lessons(env):
    inst = Install(env)
    room = talking(inst)
    inst.change(range(4))
    assert finding(inst) == []                                                                # less than one carries: its next message tells it
    inst.change(range(8))
    toml = inst.private / "rooms.toml"
    said = words.OWED.format(rooms=f"{ROOM} 8 lessons")
    assert finding(inst) == [f"{words.WORKING} {said}"]
    toml.write_text(toml.read_text().replace(f"[rooms.{ROOM}]\n", f"[rooms.{ROOM}]\nfreshen = false\n", 1))
    waits = words.OWED.format(rooms=f"{ROOM} 8 lessons (waits for `yerk room freshen {ROOM}`)")
    assert finding(inst) == [f"{words.WORKING} {waits}"]
    toml.write_text(toml.read_text().replace("freshen = false\n", "", 1))
    compacts(inst, room, "2")
    assert finding(inst) == []
    assert room.back()[0] and finding(inst) == [f"{words.WORKING} {waits}"]                    # gone back: it waits for a word too


def test_the_doctor_says_what_a_room_is_owed_of_its_rule_files_beside_the_lessons_and_neither_alone_reads_as_none(env):
    """A room owed 29,000 characters of its own rulebook and no lesson read \"0 lessons\" (2026-12-26)."""
    inst = Install(env)
    talking(inst)
    book = context.layer_dir(inst.private, rooms(inst.private)[ROOM]) / str(rooms(inst.private)[ROOM]["rulebook"])
    lines = [f"- rule {i}: count again from the other end, and write both counts down before tray {i} goes in." for i in range(300)]
    book.write_text(book.read_text().rstrip() + "\n" + "\n".join(lines) + "\n")
    files = len("\n".join(f"new in {book.name}: {x.removeprefix('- ')}" for x in lines))
    assert files > 29_000 and finding(inst) == [f"{words.WORKING} {words.OWED.format(rooms=f'{ROOM} {files:,} characters of its rule files')}"]
    inst.change((3,))
    assert finding(inst) == [f"{words.WORKING} {words.OWED.format(rooms=f'{ROOM} 1 lesson and {files:,} characters of its rule files')}"]


def test_the_doctor_leaves_out_a_room_nobody_has_written_in_for_14_days(env):
    """Its next messages bring it all; a report or a note Yerk itself told it meanwhile is nobody writing."""
    inst = Install(env)
    talking(inst)
    inst.change(range(8))
    named, now = [f"{words.WORKING} {words.OWED.format(rooms=f'{ROOM} 8 lessons')}"], time.time()
    for row in inst.y.ledger._select("SELECT message_id FROM inbound WHERE room = ?", (ROOM,)):
        inst.y.ledger.inbound_set(row["message_id"], received=now - 14 * 86400 + 60)
    assert finding(inst) == named
    for row in inst.y.ledger._select("SELECT message_id FROM inbound WHERE room = ?", (ROOM,)):
        inst.y.ledger.inbound_set(row["message_id"], received=now - 14 * 86400 - 1)
    inst.y.ledger.inbound_add("relay-1", ROOM, "worker", "yerk", 9)
    assert finding(inst) == []
    inst.y.ledger.inbound_add("m-9", ROOM, "console", "owner", 9)                              # and a word there brings it back
    assert finding(inst) == named
    with inst.y.ledger.lock, inst.y.ledger.db:
        inst.y.ledger.db.execute("DELETE FROM inbound WHERE room = ?", (ROOM,))
    assert finding(inst) == []                                                                 # nor is one nobody ever wrote in


def test_the_command_says_how_many_changed_lessons_the_room_is_owed(env, monkeypatch, capsys):
    inst = Install(env)
    room = talking(inst)
    inst.change((3,))
    monkeypatch.setattr(cli, "_control", lambda state, payload, timeout=60: asyncio.run(inst.y.control(payload)))
    assert cli.main(["room", "freshen", ROOM, "--state", str(inst.state)]) == 0
    assert capsys.readouterr().out == f"this room is owed 1 changed lesson\n{words.FRESHEN_NOW}\n"
    until(lambda: moves(inst.y) and room.exited.is_set())
