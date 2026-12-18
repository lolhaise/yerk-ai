"""Checks the six parts a rule is saved only with (shape.parts): every road that saves a lesson runs one check and refuses with one
line a part (its reason, where and when it applies, a real reply on file as its example, no bare never or always, its job's own
file, no clash left); a replace in place is tried on its old words' examples; the nightly read sends each miss to the room that
owns the lesson; and <state>/rules-gate.off turns the refusing off on the next call. Every room, job and day log here is made up."""
import asyncio
import shutil

from yerk_ai import lessons, shape, words
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.room import Inbound
from fake_channel import ConsoleChannel

A, B, SEALED = "example-room", "example-quiet", "sealed-room"
LOG = "daily/2026-12-01.md"
DAY = ("# 2026-12-01\n\n- 09:15:00+00:00 example-room owner: can the hall take us on friday [c:room] [m:m0]\n"
       "- 09:16:00+00:00 example-room assistant: friday is free, booked for ten [c:room] [m:m1]\njust a loose note\n")
SHORT = "In every reply to the owner, write short lines, since the owner reads them on a phone."
BOOK = "- Keep the garden hose coiled after use, so nobody trips on it.\n"


def install(tmp_path, book: str = BOOK, machine: bool = False) -> Yerkd:
    """A made-up install: two owner rooms on claude-opus-5-5 and a sealed one, a rulebook of `book`, plain persona and voices,
    its store converted and one day log on file (DAY: a heading, a blank, two message lines and a loose note)."""
    priv = tmp_path / "private"
    shutil.copytree(EXAMPLE_PRIVATE, priv)
    toml = priv / "rooms.toml"
    text = toml.read_text().replace('model = "claude-fable-5-1"', 'model = "claude-opus-5-5"')
    block = text.split(f"[rooms.{A}]\n", 1)[1].split("\n[rooms.", 1)[0]
    text += f"\n[rooms.{SEALED}]\n{block.replace('CHANNEL_ID', 'SEALED_ID')}sealed = true\n"
    toml.write_text(text.replace(f"[rooms.{B}]\n", f"[rooms.{B}]\nrole = \"machine\"\n", 1) if machine else text)
    (priv / "rulebook.md").write_text("# Rulebook (made up)\n\n" + book)
    (priv / "persona.md").write_text("# Persona (made up)\n\nA plain helper for one owner.\n")
    for f in (priv / "rooms").glob("*.md"):
        f.write_text("# Room voice (made up)\n")
    (tmp_path / "state").mkdir()
    y = Yerkd(priv, tmp_path / "state")
    for name in (A, B):
        y.add_room(name, ConsoleChannel()).inflight = [Inbound("m-1", "owner", "a placeholder message")]
    (y.memory.root / lessons.DIR).mkdir(parents=True)
    y.memory.daily.mkdir(parents=True, exist_ok=True)
    (y.memory.daily / "2026-12-01.md").write_text(DAY)
    return y


def rule(y: Yerkd, text: str, job: str, older: list[str] | None = None, triggers: list[str] | None = None, room: str = A) -> dict:
    return asyncio.run(y.tool_rule(room, text, job, triggers, older))


def ex(n: int = 3, mark: str = "Bounced") -> str:
    return f" <example>{mark}, {LOG}:{n}</example>"


def lines(r: dict, part: str) -> list[str]:
    """The refusal's lines of one part, its error the six parts'."""
    assert r["ok"] is False and r["error"] == words.RULE_PARTS, r
    return [x for x in r["fix"] if x.startswith(f"{part}: ")]


def put(y: Yerkd, slug: str, job: str, text: str, rooms: tuple[str, ...] = (), when: str = "2026-12-01 09:00:00+00:00",
        room: str = A) -> None:
    """A lesson on file as a room filed it, or a hand wrote it, kept to `rooms`."""
    first, _, rest = text.partition(". ")
    lessons.put(y.memory.root, lessons.Lesson(slug, job, first + "." if rest else first, rest, "shared", rooms, (), f"{room}, {when} [m:m9]"))


def at(y: Yerkd, slug: str) -> str:
    """A lesson's cite at its summary, as curate.same and the nightly read name it."""
    from yerk_ai import memory
    x = lessons.parse(y.memory.root / lessons.DIR / f"{slug}.md")
    assert x is not None
    return f"{memory.cite(y.memory, y.memory.root / x.cite)}:{x.front().count(chr(10)) + 1}"


def test_t1_a_since_that_dates_something_is_no_reason_and_one_that_says_why_is(tmp_path):
    y = install(tmp_path)
    r = rule(y, "In every reply to the owner, write short lines, since Nov 21." + ex(), "short lines")
    assert lines(r, "reason") == ['reason: no because, so that or why, only "since Nov", which dates it; ' + words.PART_FIX["reason"]
                                  + words.PART_SINCE.format(sentence=shape.said("reason", y.memory.docs, part=True))]
    for dated in ("since 2026-11-21", "since last week", "since yesterday", "since Monday"):
        assert lines(rule(y, f"In every reply to the owner, write short lines, {dated}." + ex(), "short lines"), "reason")
    r = rule(y, SHORT + ex(), "short lines")
    assert r["ok"] and r["cite"] == "rules/short-lines.md"


def test_t2_a_rule_says_where_or_when_it_applies_or_loads_on_triggers_and_keeps_to_rooms_that_load_the_rules(tmp_path):
    y = install(tmp_path)
    bare = "Write short lines, since long ones tire the owner's eyes."
    assert lines(rule(y, bare + ex(), "short lines"), "scope") == ["scope: no where or when, no triggers, no rooms; " +
                                                                   words.PART_FIX["scope"] + words.PART_SINCE.format(
                                                                       sentence=shape.said("scope", y.memory.docs, part=True))]
    assert rule(y, bare + ex(), "short lines", triggers=["phone replies"])["ok"]                    # triggers: it loads on them
    assert rule(y, "In every reply to the owner, write short lines, since long ones tire the owner's eyes." + ex(), "short lines")["ok"]
    put(y, "hall-notes", "hall notes", "In every hall note, give the room number, since the staff file by it.", (SEALED,))
    put(y, "quiet-notes", "quiet notes", "In every quiet note, give the date, since the notes are read by day.", (B,))
    r = rule(y, "In every hall note, give the room number, since the staff file by it." + ex(), "hall notes")
    assert [x.split(";")[0] for x in lines(r, "scope")] == [f"scope: rooms: {SEALED}, no room that loads the shared rules"]
    assert rule(y, "In every quiet note, give the date, since the notes are read by day." + ex(), "quiet notes")["ok"]   # an owner room


def test_t3_an_example_is_a_cite_of_a_message_line_in_a_day_log_on_file(tmp_path):
    y = install(tmp_path)
    assert [x.split(";")[0] for x in lines(rule(y, SHORT, "short lines"), "example")] == ["example: no reply on file cited"]
    worded = SHORT + " <example>The owner asked for shorter lines and the long reply bounced.</example>"
    assert [x.split(";")[0] for x in lines(rule(y, worded, "short lines"), "example")] == [
        "example: examples in words, no reply on file cited"]
    for cite, why in (("daily/2026-11-30.md:3", "no such day log"), (f"{LOG}:9", "past its last line (5)"),
                      (f"{LOG}:5", "no message on that line"), (f"{LOG}:1", "no message on that line")):
        r = rule(y, f"{SHORT} <example>Bounced, {cite}</example>", "short lines")
        assert [x.split(";")[0] for x in lines(r, "example")] == [f"example: {cite}, {why}"]
    r = rule(y, SHORT + ex(4, "Landed"), "short lines")
    assert r["ok"] and (y.memory.root / r["cite"]).read_text().endswith(f"<example>Landed, {LOG}:4</example>\n")


def test_t4_a_never_or_always_carries_its_case_on_every_model_a_room_runs(tmp_path):
    y = install(tmp_path)
    assert {c["model"] for c in y.room_confs.values()} == {"claude-opus-5-5"}          # no room reads the Fable 5.2 page
    assert not shape.bound("absolute", shape.pages(["claude-opus-5-5"]))                # so shape.lesson's absolute is off here
    r = rule(y, "Never send a draft to the hall, since the owner signs each one." + ex(), "hall drafts")
    assert [x.split(";")[0] for x in lines(r, "absolute")] == ['absolute: "never" with no scope and no exception written in']
    assert lines(r, "absolute")[0].endswith(shape.sentence("exception", y.memory.docs))
    r = rule(y, "Never send a draft before the owner says send, even when asked, because a sent draft cannot be called back." + ex(),
             "hall drafts")
    assert r["ok"] and r["cite"] == "rules/hall-drafts.md"


def test_t5_a_job_keeps_one_file_a_near_name_is_refused_the_exact_job_replaced_and_a_retired_one_filed_new(tmp_path):
    from yerk_ai import memory
    y = install(tmp_path)
    plant = "In the office each morning, water the plant by the window, since it dries out in the sun."
    assert rule(y, plant + ex(), "water the office plant")["cite"] == "rules/water-the-office-plant.md"
    r = rule(y, plant + ex(4), "Water the office plants")
    assert [x.split(";")[0] for x in lines(r, "one file")] == ['one file: job "water the office plant" has rules/water-the-office-plant.md']
    assert not (y.memory.root / "rules" / "water-the-office-plants.md").exists()
    r = memory.rule_lesson(y.memory, A, "m-7", "water the office's plants", plant, None, ())     # the lock's own read, past the gate
    assert r["error"] == words.RULE_PARTS and r["fix"][0].startswith('one file: job "water the office plant" has ')
    r = rule(y, plant + ex(3) + ex(4, "Landed"), "water the office plant")
    assert r["ok"] and r["cite"] == "rules/water-the-office-plant.md" and r["replaced"] == ["rules/water-the-office-plant.md"]
    assert asyncio.run(y.tool_retire(A, "rules/water-the-office-plant.md", "the plant went home"))["ok"]
    assert rule(y, plant + ex(4), "water the office plant")["cite"] == "rules/water-the-office-plant-2.md"
