"""Checks the six parts a rule is saved only with (shape.parts): every road that saves a lesson runs one check and refuses with one
line a part (its reason, where and when it applies, a real reply on file as its example, no bare never or always, its job's own
file, no clash left); a replace in place is tried on its old words' examples; the nightly read sends each miss to the room that
owns the lesson; and <state>/rules-gate.off turns the refusing off on the next call. Every room, job and day log here is made up."""
import asyncio
import json
import shutil
import time

from yerk_ai import doctor, lessons, shape, words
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


def night(y: Yerkd) -> dict:
    """The nightly read (`yerk doctor`'s lesson_shape) and what it left in the state folder for the rooms."""
    doctor.lessons(y.private, y.state, y.memory, time.time(), post=lambda p: {"ok": True})
    return json.loads((y.state / lessons.MISSES).read_text())


def start(y: Yerkd, room: str, sid: str) -> None:
    y.spec_for(room)
    y.sessions.bind(room, sid, "one")


def told(y: Yerkd, sid: str) -> str:
    out = asyncio.run(y.hook({"hook_event_name": "UserPromptSubmit", "session_id": sid, "prompt": "anything new"}))
    return out.get("hookSpecificOutput", {}).get("additionalContext", "")      # a message with nothing to add has none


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


def test_t6_a_clash_is_settled_superseded_never_kept_and_agreement_rooms_apart_or_a_rulebook_line_are_no_clash(tmp_path):
    y = install(tmp_path / "one")
    put(y, "plain-replies", "plain replies", "In every reply to the owner, send no drafts as tables, since a phone shows a table as raw "
        "pipes." + ex())
    old = at(y, "plain-replies")
    new = "Before a hall booking, send the owner a draft as a short table, so the owner checks it at a glance." + ex(4, "Landed")
    r = rule(y, new, "hall drafts")
    assert r["error"] == words.RULE_SAME and [x["cite"] for x in r["older"]] == [old]                # listed
    assert "it says no to draft, which this rule names" in r["older"][0]["shares"] and "the topic tables" in r["older"][0]["shares"]
    r = rule(y, new, "hall drafts", [f"{old} | kept: both still hold"])
    assert lines(r, "clash") == [f'clash: {old} says no to "draft", which this rule names, settled kept; ' + words.PART_FIX["clash"]
                                 + words.PART_SINCE.format(sentence=shape.said("clash", y.memory.docs, part=True))]
    r = rule(y, new, "hall drafts", [f"{old} | superseded: the table draft replaces it"])
    assert r["ok"] and r["replaced"] == ["rules/plain-replies.md"] and not (y.memory.root / "rules" / "plain-replies.md").exists()

    y = install(tmp_path / "two")                       # both say no to drafts: they agree, a topic alone links them
    put(y, "plain-replies", "plain replies", "In every reply to the owner, send no drafts as tables, since a phone shows a table as raw "
        "pipes." + ex())
    old, agree = at(y, "plain-replies"), "In the hall folder, keep no drafts in tables, since the hall staff read that folder." + ex(4)
    assert rule(y, agree, "hall folder")["older"][0]["shares"] == "the topic tables"
    assert rule(y, agree, "hall folder", [f"{old} | kept: both still hold"])["ok"]

    y = install(tmp_path / "three")                     # kept to rooms that never load together
    put(y, "plain-replies", "plain replies", "In every reply to the owner, send no drafts as tables, since a phone shows a table as raw "
        "pipes." + ex(), (B,))
    put(y, "hall-drafts", "hall drafts", "Before a hall booking, send the owner a note, so the owner knows." + ex(4, "Landed"), (A,))
    old = at(y, "plain-replies")
    r = rule(y, new, "hall drafts")
    assert [x["cite"] for x in r["older"]] == [old] and "says no to draft" in r["older"][0]["shares"]
    assert rule(y, new, "hall drafts", [f"{old} | kept: rooms apart"])["ok"]

    y = install(tmp_path / "four", "- Send no drafts as tables, since a phone shows a table as raw pipes.\n")    # a rulebook line
    r = rule(y, new, "hall drafts")
    [line] = r["older"]
    assert "rulebook" in line["cite"] and "it says no to draft, which this rule names" in line["shares"]
    assert rule(y, new, "hall drafts", [f"{line['cite']} | kept: the owner keeps it"])["ok"]
    r = rule(y, new + " Keep it to one page.", "hall drafts", [f"{line['cite']} | superseded: the table draft replaces it"])
    assert r["ok"] and r["told"] == [line["cite"]]                                                 # told to its keeper, never refused


def test_t7_a_replace_in_place_carries_its_old_examples_or_drops_each_by_name_with_why(tmp_path):
    y = install(tmp_path)
    hall = "Before a hall booking, ask the owner for the date, since the hall fills fast."
    assert rule(y, hall + ex(3), "hall bookings")["ok"]
    r = rule(y, hall + " Ask a day ahead." + ex(4, "Landed"), "hall bookings")
    assert [x.split(";")[0] for x in lines(r, "example kept")] == [f"example kept: the old words cite {LOG}:3"]
    assert rule(y, hall + " Ask a day ahead." + ex(3) + ex(4, "Landed"), "hall bookings")["ok"]             # carried
    assert lines(rule(y, hall + ex(4, "Landed"), "hall bookings", [f"{LOG}:3 | dropped: moved"]), "example kept")   # one word: no why
    r = rule(y, hall + ex(4, "Landed"), "hall bookings", [f"{LOG}:3 | dropped: the booking moved online"])
    assert r["ok"] and f"{LOG}:3" not in (y.memory.root / "rules" / "hall-bookings.md").read_text()


def store(y: Yerkd) -> dict[str, str]:
    """A store with one miss of each part, every lesson filed in example-room, the clash pair and the one file pair each named."""
    rows = {"reason": ("short-lines", "short lines", "In every reply to the owner, write short lines." + ex()),
            "scope": ("long-words", "long words", "Write plain words, since long ones tire the owner's eyes." + ex()),
            "example": ("sign-off", "sign off", "In every reply to the owner, sign with initials, since the staff file by name."),
            "absolute": ("deposits", "deposits", "In every booking, never pay a deposit, since the owner pays it." + ex()),
            "one file": ("water-the-office-plant", "water the office plant", "In the office, water the plant, since it dries out." + ex()),
            "clash": ("plain-replies", "plain replies", "In every reply to the owner, send no drafts as tables, since a phone shows a "
                      "table as raw pipes." + ex())}
    for i, (part, (slug, job, text)) in enumerate(rows.items()):
        put(y, slug, job, text, when=f"2026-12-0{i + 1} 09:00:00+00:00")
    put(y, "water-the-office-plants", "water the office plants", "In the office, water the plants, since they dry out." + ex(),
        when="2026-12-08 09:00:00+00:00")
    put(y, "hall-drafts", "hall drafts", "Before a hall booking, send the owner a draft as a short table, so the owner checks it."
        + ex(4, "Landed"), when="2026-12-09 09:00:00+00:00")
    return {part: at(y, slug) for part, (slug, _, _) in rows.items()}


def test_t8_the_nightly_read_sends_each_miss_to_the_room_that_owns_the_lesson_three_lines_a_message(tmp_path):
    y = install(tmp_path, machine=True)
    cites = store(y)
    misses = night(y)
    assert set(misses) == {A}                                                    # every lesson here was filed in example-room
    mine = misses[A]
    for part, cite in cites.items():
        assert [c for c, x in mine if c == cite and x.startswith('job "') and f", {part}: " in x], (part, mine)
    assert [c for c, _ in mine][:2] == [cites["reason"], cites["scope"]]               # oldest lesson first
    assert any(c == at(y, "water-the-office-plants") and ", one file: " in x for c, x in mine)
    assert any(c == at(y, "hall-drafts") and ", clash: " in x for c, x in mine)
    start(y, A, "sid-a")
    start(y, B, "sid-b")
    block = told(y, "sid-a")
    shown = block.split(words.RULES_MISSES + "\n", 1)[1].splitlines()[:4]
    assert shown[:3] == [f"- {c}: {x}" for c, x in mine[:3]] and not shown[3:4] == [f"- {mine[3][0]}: {mine[3][1]}"]
    assert words.RULES_MISSES not in told(y, "sid-b")                                  # another room's: none
    assert rule(y, "In every reply to the owner, write short lines, since the owner reads them on a phone." + ex(), "short lines")["ok"]
    assert cites["reason"] not in [c for c, _ in json.loads((y.state / lessons.MISSES).read_text())[A]]     # filed again: cleared
    assert words.RULES_MISSES not in told(y, "sid-a")                                  # once a night: its later messages, none
    night(y)
    again = told(y, "sid-a")
    assert f"- {cites['reason']}:" not in again and f"- {cites['scope']}:" in again     # the next night tells what still misses
    gone = doctor.misses(y.private, [["rules/x.md:4", "x", "old-room, 2026-12-01 09:00:00+00:00 [m:m9]", "x", {"reason": ["no why"]}],
                                     ["rules/y.md:4", "y", f"{SEALED}, 2026-12-02 09:00:00+00:00 [m:m9]", "y", {"scope": ["none"]}]])
    assert [c for c, _ in gone[B]] == ["rules/x.md:4", "rules/y.md:4"]                 # a gone or sealed room's: the machine room's
    (y.state / lessons.MISSES).write_text("{not json")
    assert words.RULES_MISSES not in told(y, "sid-a")                                  # a broken file is no misses


def test_t9_the_owners_words_on_file_are_no_miss_at_night_and_filed_again_as_they_stand_are_filed(tmp_path):
    y = install(tmp_path)
    put(y, "deposits", "deposits", "In every booking, never pay a deposit, since the owner pays it." + ex())
    put(y, "short-lines", "short lines", "In every reply to the owner, write short lines." + ex())
    (y.memory.root / lessons.NO_REASON).write_text("deposits\t2026-11-21\trules.md:7\tan exception\n")
    kept = lessons.said_hash("In every reply to the owner, write short lines. " + ex().strip())
    (y.memory.root / lessons.KEPT).write_text(f"short-lines\t2026-11-22\t{kept}\tno reason\n")
    assert night(y) == {}                                                                # neither is a miss at night
    r = rule(y, "In every booking, never pay a deposit, since the owner pays it." + ex(), "deposits")
    assert r["ok"] and r["cite"] == "rules/deposits.md"                                  # no exception asked of the owner's never
    r = rule(y, "In every reply to the owner, write short lines." + ex(), "short lines")      # nor a part of the six of his keep:
    assert r["error"] == words.RULE_SHAPE and len(r["fix"]) == 1                          # main's own no reason line, as on main


def test_t12_a_rooms_miss_lines_ride_its_first_message_after_the_night_and_none_after_until_the_next_night(tmp_path):
    y = install(tmp_path)
    put(y, "short-lines", "short lines", "In every reply to the owner, write short lines." + ex())                     # no reason
    put(y, "sign-off", "sign off", "In every reply to the owner, sign with initials, since the staff file by name.",     # no example
        when="2026-12-02 09:00:00+00:00")
    mine = night(y)[A]
    start(y, A, "sid-a")
    first = told(y, "sid-a")
    assert first.split(words.RULES_MISSES + "\n", 1)[1].splitlines()[:2] == [f"- {c}: {x}" for c, x in mine]   # its first message
    assert words.RULES_MISSES not in told(y, "sid-a")                                      # its second: none
    assert list(lessons.told(y.state)) == [A] and lessons.misses(y.state) == {A: mine}       # recorded told, by room; the lines kept
    start(y, A, "sid-a2")
    assert words.RULES_MISSES not in told(y, "sid-a2")                                     # the room's new session that night: none
    assert rule(y, "In every reply to the owner, write short lines, since the owner reads them on a phone." + ex(), "short lines")["ok"]
    assert [c for c, _ in lessons.misses(y.state)[A]] == [at(y, "sign-off")] and list(lessons.told(y.state)) == [A]   # cleared, still told
    assert words.RULES_MISSES not in told(y, "sid-a2")
    night(y)                                                                                # the next night: what still misses
    again = told(y, "sid-a2")
    assert f"- {at(y, 'sign-off')}:" in again and f"- {at(y, 'short-lines')}:" not in again
    assert words.RULES_MISSES not in told(y, "sid-a2")


def landing(monkeypatch, y: Yerkd, job: str, text: str) -> list[dict]:
    """Another room's filing that lands while this one's checks run: played when this one reaches the writers' lock (memory.rule_lesson),
    every check of its own read, through the road (memory.rule, its own checks first); its result in the list."""
    from yerk_ai import memory
    real, got = memory.rule_lesson, list[dict]()

    def lock(*a, **k):
        if not got:
            got.append({})
            got[0] = memory.rule(y.memory, B, "m-8", job, text, 0, y.daily)
        return real(*a, **k)
    monkeypatch.setattr(memory, "rule_lesson", lock)
    return got


def test_t13_a_filing_whose_try_read_the_store_before_its_jobs_first_lesson_landed_is_refused_and_the_first_keeps_its_example(
        tmp_path, monkeypatch):
    y = install(tmp_path / "one")
    hall = "Before a hall booking, ask the owner for the date, since the hall fills fast."
    first = landing(monkeypatch, y, "hall bookings", hall + ex(3))
    r = rule(y, hall + ex(4, "Landed"), "hall bookings")                  # its checks read no lesson of the job: nothing to try
    assert first[0]["ok"] and first[0]["cite"] == "rules/hall-bookings.md"                     # the other landed meanwhile
    assert r["ok"] is False and r == {"ok": False, "error": words.RULE_MOVED}
    assert f"{LOG}:3" in (y.memory.root / "rules" / "hall-bookings.md").read_text()              # nothing lost
    monkeypatch.undo()
    r = rule(y, hall + ex(4, "Landed"), "hall bookings")                  # called again: the try reads the first's example
    assert [x.split(";")[0] for x in lines(r, "example kept")] == [f"example kept: the old words cite {LOG}:3"]

    y = install(tmp_path / "two")                                         # the same filing twice at once: a retried call
    landing(monkeypatch, y, "hall bookings", hall + ex(3))
    r = rule(y, hall + ex(3), "hall bookings")
    assert r["ok"] and r["replaced"] == [] and r["cite"] == "rules/hall-bookings.md"             # writes nothing, as before


def test_t14_two_filings_that_clash_whose_checks_read_the_store_before_either_landed_are_never_both_filed(tmp_path, monkeypatch):
    y = install(tmp_path)
    plain = "In every reply to the owner, send no drafts as tables, since a phone shows a table as raw pipes." + ex()
    new = "Before a hall booking, send the owner a draft as a short table, so the owner checks it at a glance." + ex(4, "Landed")
    first = landing(monkeypatch, y, "plain replies", plain)
    r = rule(y, new, "hall drafts")                                       # its same() read no lesson saying no to drafts
    assert first[0]["ok"] and first[0]["cite"] == "rules/plain-replies.md"                      # the other landed meanwhile
    assert r["ok"] is False and r == {"ok": False, "error": words.RULE_MOVED}
    assert not (y.memory.root / "rules" / "hall-drafts.md").exists()                            # never both
    monkeypatch.undo()
    r = rule(y, new, "hall drafts")                                       # called again: same() lists the clash, as in order
    assert r["error"] == words.RULE_SAME and [x["cite"] for x in r["older"]] == [at(y, "plain-replies")]
    (y.state / lessons.GATE_OFF).touch()                                  # the switch skips the lock's read, as it skips the parts
    landing(monkeypatch, y, "hall notes", "In every hall note, give the room number, since the staff file by it." + ex())
    assert rule(y, "In every reply to the owner, sign with initials, since the staff file by name." + ex(), "sign off")["ok"]


def owners(y: Yerkd, reason: str = "", kept: str = "") -> None:
    """The owner's two lists as a conversion and his keeps leave them: `reason`, NO_REASON's rows; `kept`, KEPT's."""
    (y.memory.root / lessons.NO_REASON).write_text(reason)
    (y.memory.root / lessons.KEPT).write_text(kept)


def test_t10_the_owners_listed_words_are_told_no_word_part_at_night_and_a_twin_beside_them_is_told_by_the_twins_name(tmp_path):
    y = install(tmp_path)
    put(y, "nicknames", "nicknames", "In every reply to the owner, never use a nickname, since the owner keeps it formal.")   # no example
    put(y, "door-bell", "door bell", "Never ring the front bell." + ex(), when="2026-12-02 09:00:00+00:00")   # no reason, a bare never
    owners(y, "nicknames\t2026-11-21\trules.md:4\tan exception\n",
           f"door-bell\t2026-11-22\t{lessons.said_hash('Never ring the front bell. ' + ex().strip())}\tno reason\n")
    assert night(y) == {}                                     # whatever its row names: no reason, scope, example or absolute asked
    put(y, "nickname", "nickname", "In every reply to the owner, write the owner's full name, since the staff file by it." + ex(4),
        when="2026-12-03 09:00:00+00:00")                     # the room's own second copy of the job
    mine = night(y)[A]
    his, twin = at(y, "nicknames"), at(y, "nickname")
    assert [c for c, _ in mine] == [his, twin]                # one file still told for his lesson, and for the twin
    assert mine[0][1] == ('job "nicknames", one file: job "nickname" has rules/nickname.md; ' + words.PART_FIX_OWNED["one file"])
    assert mine[1][1] == ('job "nickname", one file: job "nicknames" has rules/nicknames.md; ' + words.PART_FIX_BESIDE["one file"])
    assert not [x for _, x in mine if any(f", {k}: " in x for k in ("reason", "scope", "example", "absolute"))]


def test_t11_the_owners_listed_words_filed_again_are_never_refused_for_a_part_his_list_keeps_as_his(tmp_path):
    y = install(tmp_path)
    put(y, "deposits", "deposits", "Never pay a deposit, since the owner pays it." + ex())              # a bare never, his
    dated = "In every reply to the owner, write short lines, since Nov 21." + ex()                     # a since that only dates it
    put(y, "short-lines", "short lines", dated)                                                         # listed for no reason, his
    owners(y, "deposits\t2026-11-21\trules.md:7\tan exception\nshort-lines\t2026-11-21\trules.md:8\ta reason\n")
    r = rule(y, "In every booking, never pay a deposit, since the owner pays it." + ex(), "deposits")     # a scope added, no exception
    assert r["ok"] and r["replaced"] == ["rules/deposits.md"]
    r = rule(y, dated, "short lines")                                                                   # its words as they stand
    assert r["ok"] and r["cite"] == "rules/short-lines.md"
    put(y, "brief-lines", "brief lines", dated)                                                         # the same words, no list's
    r = rule(y, dated, "brief lines")                                                                   # as today: refused
    assert [x.split(";")[0] for x in lines(r, "reason")] == ['reason: no because, so that or why, only "since Nov", which dates it']
    assert "deposits" not in lessons.listed(y.memory.root)    # main's: a replace that passed takes it off his list, nothing new writes it


def test_t0_the_switch_lists_and_never_refuses_and_is_read_on_each_filing(tmp_path):
    y = install(tmp_path)
    off = y.state / lessons.GATE_OFF
    off.touch()
    assert rule(y, SHORT, "short lines")["ok"]                                          # no example: filed, the switch on
    assert [x for c, x in night(y)[A] if c == at(y, "short-lines")] == [
        'job "short lines", example: no reply on file cited; ' + words.PART_FIX["example"]]
    off.unlink()
    r = rule(y, "In every hall note, give the room number, since the staff file by it.", "hall notes")    # no restart between
    assert [x.split(";")[0] for x in lines(r, "example")] == ["example: no reply on file cited"]
    off.touch()
    assert rule(y, "In every hall note, give the room number, since the staff file by it.", "hall notes")["ok"]
