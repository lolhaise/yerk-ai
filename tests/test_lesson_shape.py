"""Checks that a rule, a standing instruction the rooms follow, is kept as one lesson in the shape the Claude docs ask for
(shape.LESSON). The cases: each check on a rule of its own, each refusal naming the docs sentence it enforces off the
fetched page, the sentences pinned to their pages (shape.PINS) and still there on the install's own fetch, the whole store
scored for the doctor's daily run, and the code-memory limits read off the page. Every value here is a placeholder."""
import os
from pathlib import Path

import pytest
from test_told_texts import sentences, server_texts, web_texts

from yerk_ai import lessons, memory, shape, words
from yerk_ai.config import EXAMPLE_PRIVATE, budgets

LIMITS = budgets()["shape"]
GOOD = "Open web pages with the example browser. Since it draws what a page shows, a fetch misses parts of it."


def docs_with(tmp_path: Path, **pages: str) -> Path:
    """A docs root holding each page given (slug = text), as docs.py keeps them."""
    (root := tmp_path / "docs" / "claude").mkdir(parents=True)
    for slug, text in pages.items():
        (root / f"{slug.replace('_', '-')}.md").write_text(text)
    return tmp_path / "docs"


def every_pin() -> dict[str, str]:
    """Each pinned page's text holding every sentence pinned to it, as a fetched page would."""
    out: dict[str, str] = {}
    for slug, said in shape.PINS.values():
        out[slug.replace("-", "_")] = out.get(slug.replace("-", "_"), "# A page\n\n") + said + "\n\n"
    return out


def test_a_lesson_with_its_summary_its_reason_and_a_brief_body_passes_every_check():
    assert shape.lesson("open web pages", GOOD, None, LIMITS) == {}
    assert shape.lesson("dates", "Take a date from a file, since a guessed one reads as fact.", None, LIMITS) == {}


def test_an_enumeration_of_cases_is_one_lesson_per_case_or_one_general_rule():
    cases = ("Write it as he would, since it goes in his name. When it is to his manager, keep it short; when it is to a peer, "
             "keep it warm; if it is a client, keep it formal.")
    assert shape.lesson("a message in his name", cases, None, LIMITS)["enumerated"] == ["3 cases (When, when, if)"]
    numbered = "Write it as he would, since it goes in his name. (1) a manager short (2) a peer warm (3) a client formal."
    assert list(shape.lesson("a message in his name", numbered, None, LIMITS)) == ["enumerated"]
    assert "enumerated" not in shape.lesson("a job", "Write it as he would, since it is his. When it is long, cut it; if it is a list, keep it.", None, LIMITS)


def test_a_summary_past_its_characters_a_rule_with_no_reason_a_long_body_and_a_long_sentence_are_each_named():
    long_first = "Open web pages with the example browser " + "and the example tool " * 6 + "since it draws the page."
    assert shape.lesson("pages", long_first, None, LIMITS)["summary"] == [f"a first sentence of {len(long_first)} characters"]
    assert shape.lesson("pages", "Open web pages with the example browser.", None, LIMITS)["no reason"] == ["no because, since, so that or why"]
    body = " ".join(["Since it draws the page, it sees what a fetch misses."] * 12)
    assert shape.lesson("pages", "Open web pages with the example browser. " + body, None, LIMITS)["long"] == [f"a body of {len(body)} characters"]
    cited = "Open web pages with the example browser, since it draws it. " + " ".join(["See daily/2026-01-02.md:41."] * 30)
    assert "long" not in shape.lesson("pages", cited, None, LIMITS)                 # a cite is not counted
    dense = "Open web pages with the browser, since " + "it draws the page and " * 10 + "more."
    assert shape.lesson("pages", dense, None, LIMITS, read=shape.pages(["claude-fable-5-1"]))["dense"] == [f"a sentence of {len(dense.split())} words"]
    assert "dense" not in shape.lesson("pages", dense, None, LIMITS, read=shape.pages(["claude-fable-5-2", "claude-opus-5-5"]))


def test_a_quote_or_an_example_the_day_log_holds_is_cited_and_a_cited_example_keeps_its_gloss_short(tmp_path):
    (daily := tmp_path / "daily").mkdir()
    said = "please write it the way I write to my manager, short and plain"
    (daily / "2026-01-02.md").write_text(f"# 2026-01-02\n\n- 09:00 owner: {said} [m:1]\n")
    pasted = f'Write it short, since he writes that way. <example>Landed: "{said}"</example>'
    assert shape.lesson("his messages", pasted, daily, LIMITS)["on record"] == ["an example the day log holds at daily/2026-01-02.md:3"]
    seen: dict = {}
    assert shape.on_record(said, daily, seen) == "daily/2026-01-02.md:3" and list(seen) == [daily / "2026-01-02.md"]     # read once
    assert shape.on_record("a line no day log holds at all here", daily, seen) == "" and len(seen) == 1
    quoted = f'Write it short, since he said "{said}".'
    assert shape.lesson("his messages", quoted, daily, LIMITS)["on record"] == ["a quote the day log holds at daily/2026-01-02.md:3"]
    cite = "Write it short, since he writes that way. <example>Landed, daily/2026-01-02.md:3, short to his manager</example>"
    assert shape.lesson("his messages", cite, daily, LIMITS) == {}
    chatty = "Write it short, since he writes that way. <example>Landed, daily/2026-01-02.md:3, he liked it a lot and said so twice</example>"
    assert shape.lesson("his messages", chatty, daily, LIMITS)["on record"] == ["a gloss of 9 words beside daily/2026-01-02.md:3"]
    unlogged = 'Write it short, since he writes that way. <example>Landed: "a reply he gave in a meeting no log ever held"</example>'
    assert shape.lesson("his messages", unlogged, daily, LIMITS) == {}             # no day-log line: it stays a quote


def test_the_gate_refuses_each_check_with_its_fix_and_the_docs_sentence_read_off_the_fetched_page(tmp_path):
    m = memory.settings(EXAMPLE_PRIVATE, tmp_path / "state")
    docs_with(tmp_path / "state", **every_pin())
    r = memory.rule(m, "example-room", "m1", "his messages", "When to a manager keep it short; when to a peer keep it warm; if a client formal.")
    assert r["ok"] is False and r["error"] == words.RULE_SHAPE and not (m.root / memory.RULES).exists()
    said = shape.sentence("brief", m.docs)
    assert said == f'"{shape.PINS["brief"][1]}" (docs/claude/prompting-fable-5.md)'
    assert r["fix"][0] == words.RULE_OFFENCE.format(name="an enumeration of cases", said="3 cases (When, when, if)",
                                                    fix=words.LESSON_FIX["enumerated"].format(cap=3, sentence=said))
    assert [x.split(":")[0] for x in r["fix"]] == ["an enumeration of cases", "no reason given"]
    assert memory.rule(m, "example-room", "m2", "open web pages", GOOD)["ok"]


def test_every_pinned_sentence_is_on_its_page_and_a_page_that_moved_names_the_sentence(tmp_path):
    docs = docs_with(tmp_path, **every_pin())
    assert shape.pinned(docs) == []
    moved = every_pin()
    moved["prompting_fable_5"] = moved["prompting_fable_5"].replace("one lesson per file", "one lesson per note")
    docs = docs_with(tmp_path / "moved", **moved)
    assert shape.pinned(docs) == [("lesson", "prompting-fable-5", shape.PINS["lesson"][1])]
    assert shape.pinned(tmp_path / "none") == []                                   # a page not fetched yet is no finding
    assert set(slug for slug, _ in shape.PINS.values()) <= set(__import__("yerk_ai.config", fromlist=["x"]).DOCS_PAGES)


def test_the_installs_own_fetched_pages_still_hold_every_pinned_sentence():
    """Where `yerk docs refresh` has run, its pages: a docs change turns this red, and the doctor's daily run files the need."""
    state = Path(os.environ.get("YERK_STATE") or Path(os.environ.get("XDG_STATE_HOME", "~/.local/state")).expanduser() / "yerk")
    have = {slug for slug, _ in shape.PINS.values() if (state / "docs" / "claude" / f"{slug}.md").is_file()}
    if not have:
        pytest.skip("no fetched docs on this box: `yerk docs refresh` fetches them")
    assert [x for x in shape.pinned(state / "docs") if x[1] in have] == []


def test_the_index_limits_are_read_off_the_code_memory_page_and_the_store_is_scored_whole(tmp_path):
    docs = docs_with(tmp_path, **every_pin())
    assert shape.index_limits(docs) == (200, 25_000)
    moved = every_pin()
    moved["code_memory"] = moved["code_memory"].replace("200 lines", "150 lines")
    assert shape.index_limits(docs_with(tmp_path / "m", **moved)) == (200, 25_000)      # moved: the pin's own numbers, and a finding
    m = memory.settings(EXAMPLE_PRIVATE, tmp_path / "state")
    m.root.mkdir(parents=True, exist_ok=True)
    (m.root / memory.RULES).write_text("---\nclass: shared\n---\n# Rules\n\n"
                                       f"- open web pages: {GOOD} (example-room, 2026-01-02 09:00:00+00:00) [m:1]\n"
                                       "- dates: Never guess a date. (example-room, 2026-01-02 09:00:00+00:00) [m:2]\n")
    r = shape.store(m, LIMITS, docs)
    assert r == {"lessons": [(f"{memory.cite(m, m.root / memory.RULES)}:7", ["no reason"])], "index": [], "moved": [],
                 "style limits": [], "read": list(shape.EVERY), "size": [7, (m.root / memory.RULES).stat().st_size, 200, 25_000], "listed": []}
    found = shape.store_findings(r, LIMITS, docs)
    assert found == [f"rule shape: 1 lesson out of prompting-fable-5's shape, first {memory.cite(m, m.root / memory.RULES)}:7: no reason; "
                     f"{shape.sentence('reason', docs)}"]
    (m.root / memory.RULES).write_text("".join(f"- job {i}: Do it, since it helps. (r, 2026-01-02 09:00:00+00:00) [m:{i}]\n" for i in range(201)))
    assert shape.store(m, LIMITS, docs)["index"] == ["201 lines, past 200"]


def test_the_index_pin_is_code_memorys_sentence_as_reworded_and_a_page_without_it_files_the_re_pin_need(tmp_path, monkeypatch):
    """code-memory was reworded by 2026-11-21: "The first 200 lines of `MEMORY.md`, or the first 25KB, whichever comes first,
    are loaded at the start of every conversation." left the page, so that day's doctor run said "docs moved" for the index
    check and filed the re-pin need. The pin is the page's sentence now, its "How it works" paragraph below as fetched, word for
    word so a box with no fetched docs checks it too: it holds, the limits are read off it, a finding quotes it, and the
    doctor is silent on it. A page without it is the moved line again, filed as the re-pin need, never as a lesson need."""
    from yerk_ai import doctor, needs
    now = ("### How it works\n\nWhile auto memory is on, the first 200 lines or 25KB of `MEMORY.md`, whichever comes first, load "
           "at session start. Content beyond that threshold is not loaded at session start. Claude keeps `MEMORY.md` concise by "
           "moving detailed notes into separate topic files.\n")
    monkeypatch.setattr(doctor, "rooms", lambda private: {"example-room": {}, "example-machine": {"role": "machine"}})
    private, state = tmp_path / "private", tmp_path / "state"
    __import__("shutil").copytree(EXAMPLE_PRIVATE, private)
    docs = docs_with(state, **{**every_pin(), "code_memory": "# Memory\n\n" + now})
    assert shape.pinned(docs) == [] and shape.index_limits(docs) == (200, 25_000)
    assert shape.sentence("index", docs) == ('"While auto memory is on, the first 200 lines or 25KB of `MEMORY.md`, whichever comes '
                                             'first, load at session start." (docs/claude/code-memory.md)')
    m = memory.settings(private, state)
    m.root.mkdir(parents=True, exist_ok=True)
    rules, posts = m.root / memory.RULES, list[dict]()
    rules.write_text(f"- open web pages: {GOOD} (example-room, 2026-01-02 09:00:00+00:00) [m:1]\n")
    assert doctor.lessons(private, state, m, 1000.0, post=posts.append) == [] and posts == [] and needs.load(state) == []
    green = rules.read_text()
    rules.write_text("".join(f"- job {i}: Do it, since it helps. (r, 2026-01-02 09:00:00+00:00) [m:{i}]\n" for i in range(201)))
    assert doctor.lessons(private, state, m, 1000.0, dry=True) == [
        f"rule index {memory.RULES}: 201 lines, past 200, the code-memory limit a session start loads, {shape.sentence('index', docs)}"]
    rules.write_text(green)
    old = "The first 200 lines of `MEMORY.md`, or the first 25KB, whichever comes first, are loaded at the start of every conversation."
    (docs / "claude" / "code-memory.md").write_text(f"# Memory\n\n### How it works\n\n{old}\n")
    out = doctor.lessons(private, state, m, 1000.0, post=posts.append)
    assert out == [f'docs moved: code-memory no longer says the sentence the index check enforces: "{shape.PINS["index"][1]}"']
    [need] = needs.load(state)
    assert need["ability"] == doctor.PIN_NEED and need["asks"][0]["tried"] == out[0] and need["asks"][0]["room"] == "example-machine"
    assert [p["machine"]["room"] for p in posts] == ["example-machine"] and posts[0]["machine"]["text"].startswith(out[0])
    assert shape.index_limits(docs) == (200, 25_000)                     # moved: the pin's own numbers until it is re-pinned


def test_the_doctors_daily_run_files_a_need_and_says_one_line_on_a_finding_and_is_silent_on_a_green_day(tmp_path, monkeypatch):
    from yerk_ai import doctor, needs
    monkeypatch.setattr(doctor, "rooms", lambda private: {"example-room": {}, "example-machine": {"role": "machine"}})
    private, state = tmp_path / "private", tmp_path / "state"
    __import__("shutil").copytree(EXAMPLE_PRIVATE, private)
    m = memory.settings(private, state)
    docs_with(state, **every_pin())
    m.root.mkdir(parents=True, exist_ok=True)
    rules = m.root / memory.RULES
    rules.write_text(f"- open web pages: {GOOD} (example-room, 2026-01-02 09:00:00+00:00) [m:1]\n")
    posts: list[dict] = []
    assert doctor.lessons(private, state, m, 1000.0, post=posts.append) == [] and posts == [] and needs.load(state) == []
    assert "in the shape: every pinned sentence" in (state / "docs" / "shape" / "lessons.md").read_text()
    rules.write_text(rules.read_text() + "- dates: Never guess a date. (example-room, 2026-01-02 09:00:00+00:00) [m:2]\n")
    out = doctor.lessons(private, state, m, 1000.0, post=posts.append)
    assert len(out) == 1 and out[0].startswith("rule shape: 1 lesson out of prompting-fable-5's shape, first ") and "no reason" in out[0]
    [need] = needs.load(state)
    assert need["ability"] == doctor.LESSON_NEED and need["asks"][0]["tried"] == out[0]
    assert [p["machine"]["room"] for p in posts] == ["example-machine"] and posts[0]["machine"]["text"].startswith(out[0])
    assert need["asks"][0]["room"] == "example-machine"
    doctor.lessons(private, state, m, 1000.0 + 86400, post=posts.append)            # the next day: the same need, its count up
    assert len(needs.load(state)) == 1 and len(needs.load(state)[0]["asks"]) == 2
    assert doctor.lessons(private, state, m, 1000.0, dry=True) == out and len(needs.load(state)[0]["asks"]) == 2


def test_the_daily_run_counts_no_missing_reason_of_a_lesson_listed_with_none_on_file_and_its_report_names_it(tmp_path, monkeypatch):
    from yerk_ai import doctor, lessons, needs
    monkeypatch.setattr(doctor, "rooms", lambda private: {"example-room": {}, "example-machine": {"role": "machine"}})
    private, state = tmp_path / "private", tmp_path / "state"
    __import__("shutil").copytree(EXAMPLE_PRIVATE, private)
    m = memory.settings(private, state)
    docs_with(state, **every_pin())
    (m.root / lessons.DIR).mkdir(parents=True)
    lessons.put(m.root, lessons.Lesson("open-web-pages", "open web pages", *GOOD.split(" Since", 1)[0:1], "Since" + GOOD.split(" Since", 1)[1]))
    lessons.put(m.root, lessons.Lesson("dates", "dates", "Keep each date as the file gives it."))      # no reason on file
    (m.root / lessons.NO_REASON).write_text("dates\t2026-11-21\ttree/rules.md:9\n")
    posts: list[dict] = []
    assert doctor.lessons(private, state, m, 1000.0, post=posts.append) == [] and posts == [] and needs.load(state) == []
    at = next(a for a, *_ in shape.rows_of(m) if "/dates.md" in a)
    assert (f"Listed as no reason on file, as the owner's side says (rules-no-reason.tsv), its missing reason no finding: 1 lesson, {at}."
            in (state / "docs" / "shape" / "lessons.md").read_text().splitlines())
    (m.root / lessons.NO_REASON).write_text("")
    out = doctor.lessons(private, state, m, 1000.0, dry=True)               # off the list: its missing reason a finding again
    assert len(out) == 1 and out[0].startswith("rule shape: 1 lesson out of") and "no reason" in out[0] and at in out[0]


def test_a_lesson_edited_by_hand_is_found_until_kept_as_it_stands_and_again_once_its_words_change(tmp_path, monkeypatch):
    """Need 137's wall: words written by hand into a lesson after its filing, out of the shape, filed the lesson need every day
    with nothing to settle it. A row of KEPT holding their hash (the owner's apply of a keep) names it apart and files nothing;
    words changed since count again; the file's own layout still counts; a filing through the gate or a retire takes it off.
    Need 143: the finding files no need, since only the owner's keep settles it, and its line says so."""
    from yerk_ai import doctor, lessons, needs
    monkeypatch.setattr(doctor, "rooms", lambda private: {"example-room": {}, "example-machine": {"role": "machine"}})
    private, state = tmp_path / "private", tmp_path / "state"
    __import__("shutil").copytree(EXAMPLE_PRIVATE, private)
    m = memory.settings(private, state)
    docs_with(state, **every_pin())
    (m.root / lessons.DIR).mkdir(parents=True)
    gated = lessons.Lesson("dates", "dates", "Take a date from a file.", "Since a guessed one reads as fact.")
    lessons.put(m.root, gated)
    posts: list[dict] = []
    assert doctor.lessons(private, state, m, 1000.0, post=posts.append) == [] and needs.load(state) == []
    (f := m.root / lessons.DIR / "dates.md").write_text(gated.front() + "Never guess a date.\n")       # by hand, past the gate
    out = doctor.lessons(private, state, m, 1000.0, post=posts.append)
    at = f"memory/rules/dates.md:{gated.front().count(chr(10)) + 1}"
    assert len(out) == 1 and out[0].startswith(f"rule shape: 1 lesson out of prompting-fable-5's shape, first {at}: no reason")
    assert out[0].endswith(f"; {words.LESSON_YOURS}") and needs.load(state) == []          # the owner's word settles it, no build
    assert [p["machine"]["text"] for p in posts] == [words.LESSONS_YOURS_LINE.format(first=out[0], n=1, s="")]
    (m.root / lessons.KEPT).write_text(f"dates\t2026-11-23\t{lessons.said_hash('Never guess a date.')}\tno reason\n")   # the keep applied
    assert doctor.lessons(private, state, m, 1000.0 + 86400, post=posts.append) == [] and needs.load(state) == []
    assert (f"Listed as kept as it stands, on the owner's word, the misses kept no finding (rules-kept.tsv): 1 lesson, {at}."
            in (state / "docs" / "shape" / "lessons.md").read_text().splitlines())
    f.write_text(gated.front().replace("class: shared\n", "") + "Never guess a date.\n")              # the owner's words, its class gone
    assert shape.store(m, LIMITS, state / "docs")["lessons"] == [(at, ["summary"])]                   # a layout miss still counts
    f.write_text(gated.front() + "Never guess a date, ever.\n")                                       # by hand again
    out = doctor.lessons(private, state, m, 1000.0 + 2 * 86400, post=posts.append)
    assert len(out) == 1 and at in out[0] and "no reason" in out[0] and out[0].endswith(words.LESSON_YOURS) and needs.load(state) == []
    assert (f"Listed as kept on the owner's word and changed since, its misses found again (rules-kept.tsv): 1 lesson, {at}."
            in (state / "docs" / "shape" / "lessons.md").read_text().splitlines())
    lessons.put(m.root, gated)                                                       # filed again through the gate's writer
    assert lessons.kept(m.root) == {} and doctor.lessons(private, state, m, 1000.0, dry=True) == []
    (m.root / lessons.KEPT).write_text(f"dates\t2026-11-23\t{lessons.said_hash(gated.summary + ' ' + gated.body)}\t\n")
    lessons.drop(m.root, "dates", "2026-11-23")
    assert lessons.kept(m.root) == {} and (m.root / lessons.KEPT).read_text() == ""


def test_a_never_a_hand_edit_left_with_no_exception_files_no_need_and_a_finding_a_build_fixes_beside_it_still_does(tmp_path, monkeypatch):
    """Need 143's wall: a hand edit deleted a caution whose reason no longer held, as the Claude Fable 5.2 page asks, and with it
    the until that was the lesson's exception, so its never stood with its scope and no exception. `yerk curate --rules` proposed
    its keep, and the daily run filed the lesson need too, whose builder cannot write the owner's word; once the need before it was
    live, each morning's run started a new one. Now its line says the owner's word settles it and it files no need, while a lesson
    no keep can hold (a front matter a room cannot read) still files the need, and the machine room's line names that finding."""
    from yerk_ai import doctor, lessons, needs
    monkeypatch.setattr(doctor, "rooms", lambda private: {"example-room": {"model": "claude-fable-5-2"}, "example-machine": {"role": "machine"}})
    private, state = tmp_path / "private", tmp_path / "state"
    __import__("shutil").copytree(EXAMPLE_PRIVATE, private)
    m = memory.settings(private, state)
    docs_with(state, **every_pin())
    (m.root / lessons.DIR).mkdir(parents=True)
    garden = lessons.Lesson("water-the-garden", "water the garden", "Water the example garden from the rain barrel on a dry day, never from the tap.",
                            "Until the barrel is fitted, skip the watering, since tap water costs more.")
    lessons.put(m.root, garden)
    posts: list[dict] = []
    assert doctor.lessons(private, state, m, 1000.0, post=posts.append) == [] and needs.load(state) == []    # its until lifts it
    words_now = "The barrel is fitted, so the garden is watered from it, since tap water costs more."
    (m.root / lessons.DIR / "water-the-garden.md").write_text(f"{garden.front()}{garden.summary}\n{words_now}\n")   # by hand
    at = f"memory/rules/water-the-garden.md:{garden.front().count(chr(10)) + 1}"
    r = doctor.store_read(private, state, m)[0]
    assert r["lessons"] == [(at, ["absolute"])] and r["to keep"] == [(at, ["absolute"])] and r["by keep"] == [at]
    out = doctor.lessons(private, state, m, 1000.0, post=posts.append)
    assert out == [f"rule shape: 1 lesson out of prompting-fable-5-2's shape, first {at}: absolute; "
                   f"{shape.said('absolute', state / 'docs')}; {words.LESSON_YOURS}"]
    assert needs.load(state) == [] and [p["machine"]["text"] for p in posts] == [words.LESSONS_YOURS_LINE.format(first=out[0], n=1, s="")]
    assert f"- {out[0]}" in (state / "docs" / "shape" / "lessons.md").read_text().splitlines()
    pages = lessons.Lesson("open-web-pages", "open web pages", "Open web pages with the example browser.", GOOD.split(". ", 1)[1])
    lessons.put(m.root, pages)
    (m.root / lessons.DIR / "open-web-pages.md").write_text(pages.text().replace("class: shared\n", ""))   # no class: a room cannot read it
    layout = next(a for a, *_ in shape.rows_of(m) if "/open-web-pages.md" in a)
    out = doctor.lessons(private, state, m, 1000.0 + 86400, post=posts.append)
    assert len(out) == 2 and out[0].endswith(words.LESSON_YOURS) and not out[1].endswith(words.LESSON_YOURS)
    assert out[1].startswith(f"rule shape: 1 lesson out of prompting-fable-5's shape, first {layout}: summary;")
    [need] = needs.load(state)
    assert need["ability"] == doctor.LESSON_NEED and [a["tried"] for a in need["asks"]] == [out[1]]
    assert posts[-1]["machine"]["text"] == words.LESSONS_LINE.format(first=out[1], n=2, s="s", need=f"{need['day']} {need['n']}")
    (m.root / lessons.KEPT).write_text(f"water-the-garden\t2026-01-02\t{lessons.said_hash(f'{garden.summary} {words_now}')}\tabsolute\n")
    assert doctor.lessons(private, state, m, 1000.0 + 2 * 86400, dry=True) == [out[1]]          # kept: the layout alone is left
    lessons.put(m.root, pages)                                                                   # its front matter written again
    assert doctor.lessons(private, state, m, 1000.0 + 2 * 86400, dry=True) == [] and len(needs.load(state)[0]["asks"]) == 1
    wide = lessons.Lesson("greet-a-guest", "greet a guest", "Greet a guest " + "by the example name " * 7 + "at the door.", "Since a name is a welcome.")
    lessons.put(m.root, wide)
    (m.root / lessons.DIR / "greet-a-guest.md").write_text(wide.text().replace("class: shared\n", ""))   # a long summary, no class
    r, there = doctor.store_read(private, state, m)[0], next(a for a, *_ in shape.rows_of(m) if "/greet-a-guest.md" in a)
    assert (there, ["summary"]) in r["to keep"] and there not in r.get("by keep", [])      # a keep holds its words, never its layout


def test_an_uncapped_installs_daily_run_says_the_index_size_as_a_line_of_its_own_and_files_no_need_for_it(tmp_path, monkeypatch):
    from yerk_ai import doctor, needs
    monkeypatch.setattr(doctor, "rooms", lambda private: {"example-room": {}, "example-machine": {"role": "machine"}})
    private, state = tmp_path / "private", tmp_path / "state"
    __import__("shutil").copytree(EXAMPLE_PRIVATE, private)
    (private / "yerkd.toml").write_text("[limits]\nuncapped = true\n")
    m = memory.settings(private, state)
    docs_with(state, **every_pin())
    m.root.mkdir(parents=True, exist_ok=True)
    rules = m.root / memory.RULES
    rules.write_text("".join(f"- job {i}: {GOOD} (example-room, 2026-01-02 09:00:00+00:00) [m:{i}]\n" for i in range(181)))
    posts: list[dict] = []
    out = doctor.lessons(private, state, m, 1000.0, post=posts.append)
    assert out == [f"{shape.SIZED} rules.md is 181 lines of 200 and {rules.stat().st_size:,} bytes of 25,000, code-memory's limits for a "
                   "capped start; a measurement, since this install is uncapped and nothing is trimmed to fit"]
    assert needs.load(state) == [] and [p["machine"]["text"] for p in posts] == out        # said, never a need to trim the owner's rules
    (private / "yerkd.toml").write_text("")
    assert not [x for x in doctor.lessons(private, state, m, 1000.0, dry=True) if x.startswith(shape.SIZED)]     # capped: as built


def test_a_rule_that_turned_out_wrong_is_retired_its_line_emptied_and_its_words_kept_in_the_day_log(tmp_path):
    m = memory.settings(EXAMPLE_PRIVATE, tmp_path / "state")
    log = memory.DailyLog(m.daily, m.tz)
    assert memory.rule(m, "example-room", "m1", "open web pages", GOOD)["ok"]
    assert memory.rule(m, "example-room", "m2", "dates", "Take a date from a file, since a guessed one reads as fact.")["ok"]
    rules = m.root / memory.RULES
    at, later = f"{memory.cite(m, rules)}:6", rules.read_text().splitlines()[6]
    assert memory.retire(m, log, "example-room", "m3", at, "")["ok"] is False                     # no why: nothing retired
    r = memory.retire(m, log, "example-room", "m3", at, "the example browser was the wrong tool for it")
    assert r["ok"] and r["retired"] == at and r["cite"] == f"{memory.cite(m, m.daily)}/{r['cite'].rsplit('/', 1)[1]}"
    rows = rules.read_text().splitlines()
    assert rows[5] == "" and rows[6] == later                         # emptied, so the next rule's cite stays the same
    day = (m.daily / r["cite"].rsplit("/", 1)[1].rsplit(":", 1)[0]).read_text()
    assert f'rule "open web pages" retired from {at}, since the example browser was the wrong tool for it: open web pages: {GOOD}' in day
    assert memory.retire(m, log, "example-room", "m4", at, "again")["error"].startswith(f"nothing retired: {at} is no live rule line")
    assert memory.retire(m, log, "example-room", "m4", "facts/x.md:1", "not a rule")["ok"] is False


# Claude Fable 5.2 (2026-11-09): the checks follow the model each room runs, the 5.2 page's pins, and its four new checks.
FABLE2 = shape.pages(["claude-fable-5-2", "claude-opus-5-5"])


def test_a_rooms_checks_read_its_own_models_page_and_a_model_with_no_page_names_the_page_to_add(tmp_path):
    from yerk_ai.config import DOCS_PAGES
    assert shape.page_of("claude-fable-5-2") == "prompting-fable-5-2" and shape.page_of("claude-opus-5-5") == "prompting-opus-5-5"
    assert shape.page_of("claude-haiku-5-5-20261001") == "prompting-haiku-5-5"            # a dated id: its date dropped
    assert FABLE2 == ("prompting-guide", "prompting-fable-5", "code-memory", "prompting-fable-5-2", "prompting-opus-5-5")
    rooms = {"work": {"model": "claude-fable-5-2"}, "home": {"model": "opus"}, "plain": {}, "kept": {"model": "claude-opus-5-5"}}
    (tmp_path / "rooms" / "kept").mkdir(parents=True)
    (tmp_path / "rooms" / "kept" / "override.json").write_text('{"model": "claude-fable-5-2"}')   # the settings tool's, over rooms.toml
    listed = {"opus": "claude-opus-5-5", "fable": "claude-fable-5-2"}
    by = shape.run_by(rooms, tmp_path, {**listed, "fable52": "claude-fable-5-2"})
    assert by == {"claude-fable-5-2": ["work", "kept"], "claude-opus-5-5": ["home"]}      # a room on the model's default: none
    assert shape.unpaged(by, DOCS_PAGES) == []
    later = shape.unpaged({"claude-nova-6": ["work"]}, DOCS_PAGES)
    assert later == [("claude-nova-6", "prompting-nova-6", ["work"])]
    assert shape.unpaged_lines(later) == ["docs: no prompting page fetched for claude-nova-6, which 1 room runs; add prompting-nova-6 "
                                          "(https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-nova-6) "
                                          "to the pages `yerk docs refresh` fetches"]


def test_the_fable_5_2_pins_match_through_a_link_and_the_density_pin_binds_a_5_1_room_only(tmp_path):
    pages = every_pin()
    pages["prompting_fable_5_2"] = pages["prompting_fable_5_2"].replace(
        "put them in the newest turn", "[put them in the newest turn](https://platform.claude.com/docs/x#changing-context)")
    docs = docs_with(tmp_path, **pages)
    assert shape.pinned(docs) == [] and "[put" not in shape.sentence("newest-turn", docs)
    assert {k for k, (slug, _) in shape.PINS.items() if slug == shape.FABLE2} >= {
        "caution", "no-approval", "exception", "approvals", "style-limit", "built-up", "think-less", "reasoning", "new-conversations",
        "append-only", "clearly", "finishing", "recap"}
    moved = every_pin()
    moved["prompting_fable_5_1"] = moved["prompting_fable_5_1"].replace("denser", "plainer")
    docs = docs_with(tmp_path / "moved", **moved)
    assert shape.pinned(docs, FABLE2) == []                                                # no room on 5.1: its page moving is no finding
    assert [k for k, *_ in shape.pinned(docs, shape.pages(["claude-fable-5-1"]))] == ["density"]


def test_a_pin_after_a_bold_lead_matches_the_page_and_is_quoted_with_its_lead_and_no_marks(tmp_path):
    """Claude Fable 5.2's page as fetched 2026-11-13 opens two bullets with a bold lead: "Claude Fable 5.2 follows them
    closely" leans on its lead "Style rules for writing:", so that pin is the lead with its sentence, and "Be explicit about
    exceptions." is a sentence itself. flat drops the bold marks, so both hold on the page as it is, and a refusal quotes
    them as a person reads them, with no marks."""
    pages = every_pin()
    for lead in ("Style rules for writing:", "Be explicit about exceptions."):
        pages["prompting_fable_5_2"] = pages["prompting_fable_5_2"].replace(lead, f"* **{lead}**")
    docs = docs_with(tmp_path, **pages)
    assert "* **Style rules for writing:** Claude Fable 5.2 follows them closely" in (docs / "claude" / "prompting-fable-5-2.md").read_text()
    assert shape.pinned(docs) == []
    assert shape.sentence("style-limit", docs) == ('"Style rules for writing: Claude Fable 5.2 follows them closely, so a hard limit such '
                                                   'as "one instruction per sentence, in 20 words or fewer" can make its prose choppy." '
                                                   '(docs/claude/prompting-fable-5-2.md)')
    assert shape.sentence("exception", docs) == '"Be explicit about exceptions." (docs/claude/prompting-fable-5-2.md)'
    assert shape.flat("a **bold** lead, a [link](https://example.com/x) and “curly” quotes") == 'a bold lead, a link and "curly" quotes'


def test_an_absolute_rule_states_its_scope_its_reason_and_the_exception_that_lifts_it():
    bare = shape.lesson("dates", "Never guess a date, since a guessed one reads as fact.", None, LIMITS, read=FABLE2)
    assert bare == {"absolute": ['"never" with no scope and no exception written in']}
    assert shape.lesson("dates", "In a reply, never guess a date, since a guessed one reads as fact, even when asked.", None, LIMITS, read=FABLE2) == {}
    lifted = "Always ask before a push to main, unless he gave the go-ahead in the thread, since a push deploys."
    assert shape.lesson("pushes", lifted, None, LIMITS, read=FABLE2) == {}
    assert "absolute" not in shape.lesson("dates", "Never guess a date, since a guessed one reads as fact.", None, LIMITS)   # no 5.2 room


def test_an_approval_rule_names_the_exact_actions_it_covers():
    vague = shape.lesson("outward", "In a work room, ask first before anything outward, since he answers for it.", None, LIMITS, read=FABLE2)
    assert vague == {"approval": ['asking first of "anything outward" with no action named']}
    people = shape.lesson("outward", "In a work room, get his go-ahead for messages to people, since he answers for them.", None, LIMITS, read=FABLE2)
    assert list(people) == ["approval"]
    named = "In a work room, get his go-ahead before an email to a client or a payment, since he answers for them."
    assert shape.lesson("outward", named, None, LIMITS, read=FABLE2) == {}


def test_the_gate_refuses_a_think_less_line_a_reasoning_line_and_an_unscoped_absolute_and_only_counts_a_style_limit(tmp_path):
    m = memory.settings(EXAMPLE_PRIVATE, tmp_path / "state")
    docs_with(tmp_path / "state", **every_pin())
    r = memory.rule(m, "example-room", "m1", "quick answers", "In a chat room, answer directly without deliberating, since he wants speed.", read=FABLE2)
    assert r["ok"] is False and r["fix"] == [words.RULE_OFFENCE.format(
        name="a line telling the model to think less", said='"answer directly without"',
        fix=f"remove the line, since the docs say {shape.sentence('think-less', m.docs)}")]
    assert "effort" not in words.LESSON_FIX["think less"]
    r = memory.rule(m, "example-room", "m2", "answers", "In a reply, explain your reasoning, so he can check it.", read=FABLE2)
    assert [x.split(":")[0] for x in r["fix"]] == ["a line asking for reasoning in the reply"]
    r = memory.rule(m, "example-room", "m3", "dates", "Never guess a date, since a guessed one reads as fact.", read=FABLE2)
    assert r["fix"][0].startswith('an absolute rule missing its scope or exception: "never" with no scope and no exception written in; ')
    assert shape.sentence("built-up", m.docs) in r["fix"][0] and shape.sentence("exception", m.docs) in r["fix"][0]
    assert memory.rule(m, "example-room", "m4", "replies", "Keep a reply to three lines, since he reads it on a phone.", read=FABLE2)["ok"]
    r = memory.rule(m, "example-room", "m5", "summaries", "Keep a summary to two sentences.", read=FABLE2)
    assert [x.split(":")[0] for x in r["fix"]] == ["no reason given", "a hard style limit with no reason"]
    dense = "Open web pages with the browser, since it draws them. It draws " + "the page and " * 20 + "more."
    assert "dense" in shape.lesson("pages", dense, None, LIMITS, read=shape.pages(["claude-fable-5-1"]))
    assert memory.rule(m, "example-room", "m6", "pages", dense, read=shape.pages(["claude-fable-5-1"]))["ok"]     # no sentence cap at the gate


def test_the_store_is_scored_against_every_model_any_room_runs_each_finding_naming_its_page(tmp_path):
    docs = docs_with(tmp_path, **every_pin())
    m = memory.settings(EXAMPLE_PRIVATE, tmp_path / "state")
    m.root.mkdir(parents=True, exist_ok=True)
    (m.root / memory.RULES).write_text("---\nclass: shared\n---\n# Rules\n\n"
                                       "- dates: Never guess a date, since it reads as fact. (r, 2026-01-02 09:00:00+00:00) [m:1]\n"
                                       "- replies: Keep a reply to three lines, since he reads on a phone. (r, 2026-01-02 09:00:00+00:00) [m:2]\n"
                                       "- notes: Write it down. (r, 2026-01-02 09:00:00+00:00) [m:3]\n")
    at = memory.cite(m, m.root / memory.RULES)
    r = shape.store(m, LIMITS, docs, FABLE2)
    assert r["lessons"] == [(f"{at}:6", ["absolute"]), (f"{at}:8", ["no reason"])] and r["style limits"] == [f"{at}:7"]
    assert shape.store_findings(r, LIMITS, docs) == [
        f"rule shape: 1 lesson out of prompting-fable-5-2's shape, first {at}:6: absolute; {shape.said('absolute', docs)}",
        f"rule shape: 1 lesson out of prompting-fable-5's shape, first {at}:8: no reason; {shape.sentence('reason', docs)}"]
    report = shape.store_report(r, shape.store_findings(r, LIMITS, docs), "2026-11-09")
    assert "## Style limits, counted, never refused: 1" in report and f"- {at}:7" in report and "prompting-fable-5-2" in report
    assert shape.store(m, LIMITS, docs)["lessons"] == [(f"{at}:8", ["no reason"])]          # no room on 5.2: its checks not read


def test_the_doctors_daily_run_reads_the_rooms_models_and_files_a_need_for_a_model_with_no_page(tmp_path, monkeypatch):
    from yerk_ai import doctor, needs
    rooms = {"example-room": {"model": "claude-fable-5-2"}, "example-machine": {"role": "machine", "model": "claude-opus-5-5"}}
    monkeypatch.setattr(doctor, "rooms", lambda private: rooms)
    private, state = tmp_path / "private", tmp_path / "state"
    __import__("shutil").copytree(EXAMPLE_PRIVATE, private)
    m = memory.settings(private, state)
    docs_with(state, **every_pin())
    m.root.mkdir(parents=True, exist_ok=True)
    (m.root / memory.RULES).write_text(f"- open web pages: {GOOD} (example-room, 2026-01-02 09:00:00+00:00) [m:1]\n")
    posts: list[dict] = []
    assert doctor.lessons(private, state, m, 1000.0, post=posts.append) == [] and needs.load(state) == []    # a green day: silent
    (m.root / memory.RULES).write_text((m.root / memory.RULES).read_text() +
                                       "- dates: Never guess a date, since it reads as fact. (example-room, 2026-01-02 09:00:00+00:00) [m:2]\n")
    out = doctor.lessons(private, state, m, 1000.0, post=posts.append)
    assert len(out) == 1 and out[0].startswith("rule shape: 1 lesson out of prompting-fable-5-2's shape, first ")
    rooms["example-room"]["model"] = "claude-nova-6"
    out = doctor.lessons(private, state, m, 2000.0, post=posts.append)
    assert out[0].startswith("docs: no prompting page fetched for claude-nova-6, which 1 room runs; add prompting-nova-6 (")
    assert {n["ability"] for n in needs.load(state)} == {doctor.LESSON_NEED, doctor.MODEL_NEED}
    assert next(n for n in needs.load(state) if n["ability"] == doctor.MODEL_NEED)["asks"][0]["tried"] == out[0]


def test_the_mechanics_say_the_5_2_blocks_in_their_own_voice_and_each_absolute_carries_its_scope_and_exception():
    """Claude Fable 5.2's page: "Be explicit about exceptions." and "Name the steps that need no approval." Each mechanics
    line is read as the store's checks read a rule, so no absolute, vague approval, think-less or reasoning line comes back;
    so is each absolute that left the mechanics for its tool's own words on 2026-12-17, read there."""
    from yerk_ai import context
    text = context.MECHANICS.read_text()
    moved = [s for t in server_texts() + web_texts() if t.key in ("render", "web_fetch", "web_image") for s in sentences(t.text)]
    rows = [x[2:] for x in text.splitlines() if x.startswith("- ")] + list(dict.fromkeys(s for s in moved if shape.ABSOLUTE.search(s)))
    assert sum(bool(shape.ABSOLUTE.search(x)) for x in rows) >= 9
    assert [(x[:50], k) for x in rows for k in shape.lesson("mechanics", x, None, LIMITS, read=FABLE2)
            if k in ("absolute", "approval", "think less", "reasoning")] == []
    assert "need no approval" in text and "a retry of a call that is safe to repeat" in text           # the no-approval line
    assert "say in a line what you are about to do" in text and "a short recap that stands on its own" in text
    assert "write for a reader who has not seen your tool calls or files: key points first, plain words in full sentences" in text
    assert "an ordinary obstacle" in text and "is left alone: say plainly what you found" in text            # finishing work


def test_a_hyphened_never_orders_nothing_and_only_for_and_skip_when_are_exceptions_where_nothing_forbids_the_skip():
    """ABSOLUTE passes over the first part of a hyphened name; EXCEPTION reads "only for" and "skip ... when" or "skip ... if"
    inside one sentence, never after never, not or n't. A bare "never" with no exception is named as before. Made-up rules."""
    assert not shape.ABSOLUTE.search("Keep the never-a-lid rule for the soup pot.") and shape.ABSOLUTE.search("Never lift the lid.")
    assert not shape.ABSOLUTE.search("A never-ending list of chores.") and shape.ABSOLUTE.search("Always, never-minded or not, knock.")
    for said in ("Use the blue pot only for soup.", "Skip the garnish when the plate is full.", "Skip it if the guest says no.",
                 "Always rinse the pot; skip the rinse when it is new."):
        assert shape.EXCEPTION.search(said), said
    for said in ("Never skip it when the pot is hot.", "Do not skip it when a guest waits.", "Don't skip the rinse if it smells.",
                 "Don’t skip the rinse if it smells.", "Skip the garnish. When the plate is full, serve.", "Use the blue pot for soup."):
        assert not shape.EXCEPTION.search(said), said
    named = shape.lesson("pots", "Never lift the lid while the rice cooks, since the steam is the cook.", None, LIMITS, read=FABLE2)
    assert named == {"absolute": ['"never" with no exception written in']}, named
    assert shape.lesson("pots", "Keep the never-a-lid rule while the rice cooks, since the steam is the cook.", None, LIMITS, read=FABLE2) == {}
    assert shape.lesson("pots", "Never lift the lid while the rice cooks, since the steam is the cook; skip it when the timer rang.",
                        None, LIMITS, read=FABLE2) == {}
    assert shape.lesson("pots", "Never skip the timer when the rice cooks, since the steam is the cook.", None, LIMITS, read=FABLE2) == {
        "absolute": ['"never" with no exception written in']}


# doctor-checks-2026-12-22: the morning's checks read what a person reads. Made-up kitchens, as everywhere here.
SAID = "the soup is flat each time I sit down here"
SOUP = "In the dining room, set {what} by the soup, since a guest {why}. <example>Bounced, daily/2026-01-05.md:3</example>"


def kitchen(tmp_path: Path) -> tuple[memory.Settings, memory.DailyLog]:
    """A converted store with one day log on file, the reply its lessons' example cites (shape.parts), and nothing filed yet."""
    m = memory.settings(EXAMPLE_PRIVATE, tmp_path / "state")
    (m.root / lessons.DIR).mkdir(parents=True)
    m.daily.mkdir(parents=True)
    (m.daily / "2026-01-05.md").write_text("# 2026-01-05\n\n- 09:15:00+00:00 example-room owner: is the salt out [c:room] [m:m0]\n")
    return m, memory.DailyLog(m.daily, m.tz)


def line_of(m: memory.Settings, mid: str) -> str:
    """The cite of the day-log line whose id begins with `mid`, counted here from the file itself."""
    return next(f"daily/{p.name}:{n}" for p in m.daily.glob("*.md") for n, x in enumerate(p.read_text().split("\n"), 1) if f"[m:{mid}" in x)


def test_a_lessons_own_history_is_no_record_and_a_person_who_said_the_same_words_is_found_at_the_right_line(tmp_path):
    """A lesson replaced in place leaves its old words in the day log as the store's own note, which nobody said: the quote the
    lesson still holds is on record nowhere, so the morning names nothing and the lesson can be filed again. Said by a person
    too, the quote is found at that person's line, by its number in the file, whether the note stands above it or below."""
    m, log = kitchen(tmp_path)
    quoted = f'said "{SAID}" and left'
    for mid, what in (("m1", "salt"), ("m2", "salt and pepper")):
        assert memory.rule(m, "example-room", mid, "soup", SOUP.format(what=what, why=quoted), log=log)["ok"]
    note = line_of(m, "m2.l")                                     # the store's note of the first words, the quote in it
    day = m.daily / note.partition("/")[2].partition(":")[0]
    assert SAID in day.read_text() and 'lesson rules/soup.md "soup" replaced in place, it said: ' in day.read_text()
    seen: dict = {}
    assert shape.on_record(SAID, m.daily, seen) == "" and shape.store(m, LIMITS)["lessons"] == []
    assert SAID not in seen[day] and seen[day].count("\n") == len(day.read_text().splitlines()) - 1     # passed over, its line kept
    assert memory.rule(m, "example-room", "m3", "soup", SOUP.format(what="salt", why=quoted), log=log)["ok"]     # the gate: no record
    log.capture("example-room", "p1", "owner", f"well, {SAID}")
    assert shape.on_record(SAID, m.daily) == line_of(m, "p1") and shape.on_record(SAID, m.daily, {}) == line_of(m, "p1")
    assert shape.store(m, LIMITS)["lessons"] == [(f"{memory.cite(m, m.root / 'rules' / 'soup.md')}:6", ["on record"])]

    m, log = kitchen(tmp_path / "below")                          # the person first, the note of the old words under them
    assert memory.rule(m, "example-room", "m1", "soup", SOUP.format(what="salt", why=quoted), log=log)["ok"]
    log.capture("example-room", "p1", "owner", f"well, {SAID}")
    assert memory.rule(m, "example-room", "m2", "soup", SOUP.format(what="salt", why="asks for it"), log=log)["ok"]
    at, _, n = line_of(m, "m2.l").rpartition(":")
    assert SAID in (m.daily.parent / at).read_text().split("\n")[int(n) - 1]
    assert shape.on_record(SAID, m.daily) == line_of(m, "p1")


def test_a_retired_lessons_note_is_no_record_so_its_quote_can_be_filed_again_under_another_job(tmp_path):
    """A lesson retired leaves its words in the day log as the store's own note too: the same quote filed again under another job is
    on record nowhere, at the gate and in the morning's read, and so is the quote of a rule line retired from a store not converted."""
    m, log = kitchen(tmp_path)
    quoted = f'said "{SAID}" and left'
    assert memory.rule(m, "example-room", "m1", "soup", SOUP.format(what="salt", why=quoted), log=log)["ok"]
    gone = memory.retire(m, log, "example-room", "m2", "rules/soup.md", "it moved: to the starters")
    assert gone["ok"] and SAID in (day := m.daily / Path(gone["cite"].rpartition(":")[0]).name).read_text() and lessons.store(m.root) == []
    assert ' retired, since it moved: to the starters: ' in day.read_text() and shape.on_record(SAID, m.daily) == ""
    assert memory.rule(m, "example-room", "m3", "starters", SOUP.format(what="salt", why=quoted), log=log)["ok"]
    assert shape.store(m, LIMITS)["lessons"] == []

    old = memory.settings(EXAMPLE_PRIVATE, tmp_path / "flat")     # a store not converted: one rule line, then its note
    old.root.mkdir(parents=True)
    old.daily.mkdir(parents=True)
    (old.root / memory.RULES).write_text(f'- soup: set salt by the soup, since a guest {quoted}\n')
    assert memory.retire(old, memory.DailyLog(old.daily, old.tz), "example-room", "m1", memory.cite(old, old.root / memory.RULES) + ":1", "wrong")["ok"]
    assert any(SAID in p.read_text() for p in old.daily.glob("*.md")) and shape.on_record(SAID, old.daily) == ""


def test_only_the_stores_own_note_is_passed_over_never_a_line_that_quotes_it_or_another_note(tmp_path):
    """Whatever rule it names, the store's note of one replaced or retired is passed over. A person who quotes such a note, a room's
    own note that holds one further in, and any other line of the day log are read as they were. The notes are written out here as the
    day logs on file hold them: the pattern is built from the words they are written with now, so a rewording leaves those lines read."""
    (daily := tmp_path / "daily").mkdir()
    note = f'lesson rules/old-pan-2.md "the "old" pan" replaced in place, it said: Keep it, since "{SAID}". (rules/old-pan-2.md)'
    gone = [f'lesson rules/old-pan.md "old pan" retired, since the pan broke: it leaks: Keep it, since "{SAID}". (rules/old-pan.md)',
            f'rule "the "old" pan" retired from memory/rules.md:12, since the pan broke: old pan: keep it, since "{SAID}"']

    def day(role: str, text: str) -> str:
        (daily / "2026-01-02.md").write_text(f"# 2026-01-02\n\n- 09:00:00+00:00 example-room#r1 {role}: {text} [c:room] [m:m1.l0a1b2c3d]\n")
        return shape.on_record(SAID, daily)
    assert [day("note", x) for x in (note, *gone)] == ["", "", ""]
    for role, text in (*((r, x) for r in ("owner", "owner@cook", "yerk") for x in (note, *gone)), ("note", f"the store wrote: {note}"),
                       ("note", f"a guest: {SAID}"), ("note", f'the old pan is retired, since "{SAID}"')):
        assert day(role, text) == "daily/2026-01-02.md:3", (role, text)


# each made-up rule, and whether it holds an order with a bare never or always: a fact about somebody and a reason hold none
ORDERS = {
    "Keep the pot shut, since he never lifts the lid.": False,
    "Write the note so he never has to ask twice.": False,
    "Fold the napkins, because the last tray always spilled.": False,
    "Serve anyone who never ate here before.": False,
    "Leave it out, because the shelf adds one and it never shows.": False,
    "The reply never opens with a joke.": True,
    "A caption always goes under the picture.": True,
    "Never lift the lid while the rice cooks, since the steam is the cook.": True,
    "The pot is hot, so never touch the lid.": True,
    "It never leaves the shelf.": True,
    "Stir slowly, because it burns; never walk away.": True,
    "Put the total first, since that is what they read, never the parts.": True,
}


# an order beside a reason: the reason ends at the bracket it was opened in and where any of ABSOLUTE's words opens the next clause, and a
# since that only dates the order is no reason, as the six parts read it (shape.DATING)
AFTER = {
    "Stir slowly (since it burns) and never walk away.": True,
    "Keep the pan covered, since it spits, but never lock the lid.": True,
    "Keep the pan covered, since it spits, and under no circumstances lift the lid.": True,
    "Keep the pan covered, since the lid (the blue one) never holds.": False,          # a bracket inside a reason is part of it
    "Since March the bread never stays in overnight.": True,
    "Since 2026-11-09 a plate always goes back clean.": True,
}


def test_an_order_beside_a_reason_counts_past_its_bracket_or_its_comma_and_after_a_since_that_only_dates_it():
    assert {said: bool(shape.absolute(said)) for said in AFTER} == AFTER


def test_a_never_or_always_counts_where_a_rule_orders_and_not_in_its_reason_or_a_fact_about_somebody():
    assert {said: bool(shape.absolute(said)) for said in ORDERS} == ORDERS
    assert shape.absolute("Never lift the lid while the rice cooks, since the steam is the cook.") == ['"never" with no exception written in']
    assert shape.absolute("Put the total first, since he always reads it, never the parts.") == [        # the order's word, not the reason's
        '"never" with no scope and no exception written in']


def test_the_gate_and_the_mornings_read_of_the_store_agree_on_each_never_and_always(tmp_path):
    """What the gate refuses is what the morning names: each made-up rule asked of the gate, and put in the store by hand and read
    by the store's pass, by the lesson check of a room on the 5.2 page and by the six parts every model is read by."""
    m, _ = kitchen(tmp_path)
    for n, said in enumerate(rules := ORDERS | AFTER):
        lessons.put(m.root, lessons.Lesson(f"pot-{n}", f"pot {n}", *memory.split_summary(said)))
    r = shape.store(m, LIMITS, None, FABLE2, hits=lambda job, text: [])
    named = {at.rpartition("/")[2].partition(".")[0] for at, bad in r["lessons"] if "absolute" in bad}
    told = {slug for _, slug, _, _, owes, _ in r["parts"] if "absolute" in owes}
    for n, (said, want) in enumerate(rules.items()):
        fix = (memory.unshaped(f"pot {n}", said, None, m, FABLE2) or {"fix": []})["fix"]
        gate = [any(x.startswith(f"{words.LESSON_NAMES['absolute']}: ") for x in fix), any(x.startswith("absolute: ") for x in fix)]
        assert [*gate, f"pot-{n}" in named, f"pot-{n}" in told] == [want] * 4, said
