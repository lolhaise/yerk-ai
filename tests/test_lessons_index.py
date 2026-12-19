"""Checks the room key `lessons_index` (rooms.toml): on an uncapped install, which starts every room on each shared lesson whole, a
room that sets it starts on each lesson's index line instead, its summary and its file, under one sentence that says how a lesson is
opened. Nothing else moves: a room without the key, a sealed room and a capped install start as they did. Every room, lesson and
value here is made up."""
import asyncio
import re
import shutil

import pytest
from test_lesson_store import HALL, WEB

from yerk_ai import cli, context, hooks, lessons, memory
from yerk_ai.config import EXAMPLE_PRIVATE, budgets, load_toml, rooms
from yerk_ai.daemon import Yerkd

ROOM, ON = "example-room", "[limits]\nuncapped = true\n"
GAUGE = "Read the example gauge twice. Since its needle sticks, a single read can be an hour old."
THREE = {"open web pages": WEB, "book the hall": HALL, "read the gauge": GAUGE}       # a job and its lesson, each with a body
ROAD = ("Each line is a lesson's summary and its file. Before a job one of them names, open it with read_memory, by the path in "
        "its parentheses.")
INDEX = ["- Open web pages with the example browser. (rules/open-web-pages.md)", "- Book the example hall a week ahead. (rules/book-the-hall.md)",
         "- Read the example gauge twice. (rules/read-the-gauge.md)"]
WHOLE = [f"- {WEB} (rules/open-web-pages.md)", f"- {HALL} (rules/book-the-hall.md)", f"- {GAUGE} (rules/read-the-gauge.md)"]


def install(tmp_path, key="", limits=ON):
    """The example layer, uncapped unless `limits` says otherwise, its store converted and holding THREE; `key`, the lines its
    owner writes in the room's table."""
    private, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (private / "yerkd.toml").write_text(limits)
    toml = private / "rooms.toml"
    toml.write_text(toml.read_text().replace(f"[rooms.{ROOM}]\n", f"[rooms.{ROOM}]\n{key}\n", 1))
    m = memory.settings(private, state)
    (m.root / lessons.DIR).mkdir(parents=True)
    (state / lessons.GATE_OFF).touch()       # the six parts' way back: these read how a start carries lessons, not what one holds
    for i, (job, text) in enumerate(THREE.items()):
        assert memory.rule(m, ROOM, f"m{i}", job, text)["ok"]
    return private, state, m


def started(private, m, line=0, **room):
    """The room's start, its parts by name: as rooms.toml and yerkd.toml write it, `room`'s keys over it, the rules part's line at `line`."""
    b = budgets(load_toml(private / "yerkd.toml"))
    if line:
        b["session_start"]["appended"]["rules"] = line
    return {p.name: p for p in context.session_start(private, {**rooms(private)[ROOM], **room}, b, m.root / memory.RULES, ROOM)}


@pytest.mark.parametrize("key", ["lessons_index = true", 'lessons_index = "true"'])
def test_a_room_with_the_key_starts_on_each_lessons_index_line_under_the_road_to_it(tmp_path, key):
    private, state, m = install(tmp_path, key)
    start = started(private, m)
    text = start["rules"].text
    assert text.splitlines() == [f"[from {(m.root / memory.RULES).resolve()}]", ROAD, *INDEX]      # the road once, and no body
    y = Yerkd(private, state)
    y.spec_for(ROOM)
    assert f"\n\n{text}\n" in (state / "rooms" / ROOM / "context.md").read_text()              # the file the daemon starts the room on
    for line, whole in zip(INDEX, THREE.values()):                        # and it is true: read_memory opens each path the lines name
        got = asyncio.run(y.tool_read_memory(ROOM, re.search(r"\((\S+)\)$", line)[1], 1, 12))
        assert got["ok"] and whole in got["text"].replace("\n", " "), line
    assert started(private, m, line=60)["rules"].text == text             # past its line: the install is uncapped, so nothing is cut
    bare = started(private, m, lessons_index=False)
    assert {n: p.text for n, p in start.items() if n != "rules"} == {n: p.text for n, p in bare.items() if n != "rules"}


@pytest.mark.parametrize("key", ["", "lessons_index = false", 'lessons_index = "false"'])
def test_a_room_without_the_key_starts_on_every_lesson_whole(tmp_path, key):
    private, _, m = install(tmp_path, key)
    assert started(private, m)["rules"].text.splitlines() == [f"[from {(m.root / memory.RULES).resolve()}]", *WHOLE]


def test_a_sealed_room_with_the_key_is_sent_no_shared_lesson(tmp_path):
    private, _, m = install(tmp_path, "lessons_index = true\nsealed = true")
    assert (p := started(private, m)["rules"]).text == "" and p.source == ""


def test_a_capped_install_starts_the_same_byte_for_byte_with_the_key(tmp_path):
    private, _, m = install(tmp_path, "lessons_index = true", limits="")
    head = f"[from {(m.root / memory.RULES).resolve()}]"
    assert started(private, m)["rules"].text.splitlines() == [head, *INDEX]                         # its own index, no road said
    for line in (0, len(head) + 120):                                                               # whole, and trimmed to its line
        assert started(private, m, line=line) == started(private, m, line=line, lessons_index=False)


def test_a_room_with_the_key_is_told_no_road_where_no_lesson_is_shown(tmp_path):
    private, _, m = install(tmp_path, "lessons_index = true")
    for f in (m.root / lessons.DIR).glob("*.md"):                                                   # each kept to another room
        f.write_text(f.read_text().replace("class: shared\n", "class: shared\nrooms: example-quiet\n"))
    assert started(private, m)["rules"].text == ""
    shutil.rmtree(m.root / lessons.DIR)                                                             # a store of one-line rules
    (m.root / memory.RULES).write_text("---\nclass: shared\n---\n# Rules\n\n- dates: take a date from a file\n")
    (m.root / memory.TOPIC_RULES).write_text("# Topic rules\n\n- gauge: read it twice\n")
    text = started(private, m)["rules"].text
    assert "- dates: take a date from a file" in text and ROAD not in text
    assert "- gauge: read it twice" not in text                           # its topic rules ride on a message that names them, as capped


def test_a_message_naming_a_lessons_words_brings_a_room_with_the_key_the_lesson_whole(tmp_path):
    private, state, m = install(tmp_path, "lessons_index = true")
    start = context.appended_file(list(started(private, m).values()))
    (told := state / "rooms" / ROOM / context.TOLD).parent.mkdir(parents=True)
    text, jobs = context.topics(told, "s1", ROOM, m.root / memory.RULES, "can you book the hall", 4000, start)
    assert text.splitlines() == [context.LESSONS_TOPICAL, WHOLE[1]] and jobs == ["book the hall"]


def test_a_compaction_leaves_a_room_with_the_key_its_lessons_to_ride_again_and_re_adds_none(tmp_path):
    private, state, _ = install(tmp_path, "lessons_index = true")
    y = Yerkd(private, state)
    y.spec_for(ROOM)
    y.sessions.bind(ROOM, "s1", "one")                                    # as RoomProcess.start binds it: the compaction is the room's own

    def say() -> str:
        out = hooks.user_prompt_submit({"session_id": "s1", "prompt": "can you book the hall"}, state, y.room_confs, lambda r, p: ("owner", None),
                                       y.budgets, None, None, ROOM, y.rules_news, None, None, y.rules_topic)
        return out["hookSpecificOutput"]["additionalContext"]
    assert WHOLE[1] in say() and WHOLE[1] not in say()                    # once a session
    back = asyncio.run(y._hook("SessionStart", ROOM, {"hook_event_name": "SessionStart", "source": "compact", "session_id": "s1"}))
    text = (back.get("hookSpecificOutput") or {}).get("additionalContext", "")
    assert context.LESSONS_TOPICAL not in text and not any(x in text for x in WHOLE)
    assert WHOLE[1] in say()                                              # and again after a compaction, as on a capped install


def test_the_map_shows_a_room_with_the_key_its_index_parts_size(tmp_path, capsys):
    private, state, m = install(tmp_path, "lessons_index = true")
    assert cli.main(["map", ROOM, "--private", str(private), "--state", str(state)]) == 0
    out, rules = capsys.readouterr().out, (m.root / memory.RULES).resolve()
    size = context.chars("\n".join([f"[from {rules}]", ROAD, *INDEX]))
    assert re.search(rf"^  rules +{size:,} +16,000  ok  \[{re.escape(str(rules))}\]$", out, re.M), out
    said = next(x for x in out.splitlines() if x.startswith("Topic rules (rules/, each lesson body): 3, "))
    assert said.endswith("each rides in a message's `rules` part when the message names its topic, never at session start")
