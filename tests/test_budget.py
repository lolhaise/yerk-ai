"""The budget test: every example room's context fits budgets.toml, and a planted file fails."""
import ast
import asyncio
import json
import os
import re
import shutil
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from yerk_ai import cli, config, context, mcp_server, memindex, memory, owndocs
from yerk_ai.config import EXAMPLE_PRIVATE, budgets, load_toml, rooms, state_dir, uncapped
from yerk_ai.daemon import Yerkd
from yerk_ai.lifted.clock import clock_line
from yerk_ai.lifted.trim import truncate

PLANTED = Path(__file__).parent / "fixtures" / "over-budget"
NOW = datetime(2026, 1, 7, 12, 0, tzinfo=timezone.utc)


def layer_budgets(private):
    """budgets.toml as the layer's daemon reads it, its yerkd.toml's [limits] uncapped included."""
    return budgets(load_toml(private / "yerkd.toml") if (private / "yerkd.toml").is_file() else {})


def held(private, bad, where):
    """The violations that fail the test: an uncapped install's ([limits] uncapped) are each reported, a warning, never a failure."""
    if not uncapped(layer_budgets(private)):
        return bad
    for v in bad:
        warnings.warn(f"uncapped, past its line: {where} {v}", stacklevel=2)
    return []


def build(private, name, state):
    """A room's parts as the daemon and the morning diff build them: the install's rules file included, Claude Code's parts
    as the room last sent them (context.sent, `yerk map`'s read), at their line for a room with no transcript."""
    b = layer_budgets(private)
    room = rooms(private)[name]
    start = context.session_start(private, room, b, rules=memory.settings(private, state).root / memory.RULES, room_name=name)
    msg = context.per_message(name, room, "owner", NOW, NOW - timedelta(minutes=5), b)
    return context.violations(start, msg, b, *context.sent(private, state, name, b)), start


@pytest.mark.parametrize("name", sorted(rooms(EXAMPLE_PRIVATE)))
def test_example_rooms_fit_their_budgets(name, tmp_path):
    bad, _ = build(EXAMPLE_PRIVATE, name, tmp_path)
    assert held(EXAMPLE_PRIVATE, bad, name) == []


def test_planted_over_budget_file_fails_and_is_sent_trimmed(tmp_path):
    bad, start = build(PLANTED, "planted-room", tmp_path)
    assert any(v.startswith("persona:") for v in bad)
    persona = next(p for p in start if p.name == "persona")
    assert persona.over and persona.size <= persona.budget
    assert "[...trimmed persona: kept" in persona.text and "Omitted sections:" in persona.text


def test_planted_over_budget_file_in_an_uncapped_install_is_sent_whole_and_reported_never_a_failure(tmp_path):
    """[limits] uncapped (the owner's call: every cap off, in a way that can be reverted at any point):
    the same planted persona goes out whole, its line kept as a measurement; the fit test reports it and passes."""
    shutil.copytree(PLANTED, private := tmp_path / "planted")
    (private / "yerkd.toml").write_text("[limits]\nuncapped = true\n")
    bad, start = build(private, "planted-room", tmp_path / "state")
    persona = next(p for p in start if p.name == "persona")
    assert any(v.startswith("persona:") for v in bad) and persona.over and persona.size == persona.raw > persona.budget
    assert "[...trimmed" not in context.appended_file(start) and persona.cut == ()
    with pytest.warns(UserWarning, match=r"^uncapped, past its line: planted-room ") as seen:     # its mechanics too (PAID)
        assert held(private, bad, "planted-room") == []
    assert any(str(w.message).startswith("uncapped, past its line: planted-room persona: ") for w in seen)


SUMS = ("[session_start]\n{total}[session_start.claude_code]\nprompt = 3\ntools = 4\n[session_start.appended]\nmechanics = 5\n"
        "[per_message]\ntypical = 1\n{cap}[per_message.parts]\nclock = 6\n[per_message.on_hit]\nrecall = 7\ntaste = 8\n")


def swapped_budgets(tmp_path, monkeypatch, text):
    """config.budgets on a budgets.toml of `text`, every other table as it is."""
    (f := tmp_path / "budgets.toml").write_text(text)
    real = config.table
    monkeypatch.setattr(config, "table", lambda name: f if name == "budgets.toml" else real(name))
    return budgets()


def test_the_loader_adds_the_two_sums_a_budgets_file_leaves_out(tmp_path, monkeypatch):
    """budgets.toml writes no `total` and no `cap`: config.budgets adds each, the sum of the lines below it, so every reader
    of the two (the start checks, `yerk map`, the morning's gap line, an add-on's raise) reads what it read."""
    b = swapped_budgets(tmp_path, monkeypatch, SUMS.format(total="", cap=""))
    assert b["session_start"]["total"] == 3 + 4 + 5 and b["per_message"]["cap"] == 6 + 7 + 8


def test_a_budgets_file_that_writes_the_two_sums_keeps_its_own_numbers(tmp_path, monkeypatch):
    """An install's own budgets.toml may keep writing them: each number stands as written."""
    b = swapped_budgets(tmp_path, monkeypatch, SUMS.format(total="total = 100\n", cap="cap = 50\n"))
    assert b["session_start"]["total"] == 100 and b["per_message"]["cap"] == 50


def test_the_budgets_page_prints_each_sum_once_under_its_table_as_the_loader_adds_it():
    """docs/budgets.md keeps the figures a reader had: `total` and `cap`, which budgets.toml leaves out, once each under its
    table, as config.budgets adds it."""
    page, b = owndocs.budgets(), budgets()
    for top, key in (("session_start", "total"), ("per_message", "cap")):
        assert page.count(f"- `{key} = ") == 1 and f"- `{key} = {b[top][key]}`: the sum of every line in [" in page, key
        assert page.index(f"## [{top}]\n") < page.index(f"- `{key} = ") < page.index(f"## [{top}."), key


def test_the_code_stays_at_or_under_its_ceiling():
    ceiling = budgets()["code"]["lines"]
    lines = sum(f.read_bytes().count(b"\n") for f in Path(context.__file__).parent.rglob("*.py"))
    assert lines <= ceiling, (f"yerk_ai/ is {lines:,} lines, over the ceiling of {ceiling:,} in budgets.toml [code]: cut, or raise the "
                              "ceiling in this change, with one dated line of why")


# Left out of the docstring rule, since something prints or reads each whole: the settings page (config.inherit), the hooks page
# (hooks.settings_for), `yerk docs shape --rules` (shape.py's head) and the test that the relay's head names the tests that hold it.
READ_WHOLE = {("config.py", "inherit"), ("hooks.py", "settings_for"), ("shape.py", "its head"), ("relay/__init__.py", "its head")}


def long_docstrings(root):
    """The docstrings of the .py files under `root` past the rule, a line each: its place, its lines and the most it may have. Out of
    the count: lifted/, kept as it was taken, and mcp_server.py, whose docstrings are the tools' texts as a room is sent them."""
    out = []
    for f in sorted(root.rglob("*.py")):
        rel, todo = f.relative_to(root).as_posix(), [ast.parse(f.read_text())]
        while todo and not rel.startswith("lifted/") and rel != "mcp_server.py":
            n = todo.pop()
            todo += [x for x in ast.iter_child_nodes(n) if isinstance(x, (ast.stmt, ast.ExceptHandler, ast.match_case))]
            if not isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) or ast.get_docstring(n, clean=False) is None:
                continue
            d, name = n.body[0], getattr(n, "name", "its head")
            lines, code = d.end_lineno - d.lineno + 1, 0 if isinstance(n, ast.Module) else n.end_lineno - d.end_lineno + d.lineno - n.lineno
            most = 12 if isinstance(n, ast.Module) else 3 if code <= 60 else 6
            if lines > most and (rel, name) not in READ_WHOLE:
                out.append((rel, d.lineno, f"{rel}:{d.lineno} {name}: {lines} lines, {most} at most"))
    return [x[2] for x in sorted(out)]


def test_a_docstring_says_what_is_promised_and_no_more(tmp_path):
    """A file opens with 12 lines at most, a class or a function with 3, or 6 when its code passes 60 lines. On 2026-12-26 630 of the
    package's ran past that, 2,213 lines of how each function came to be, which a reader had to get through to find what it does."""
    def doc(n: int) -> str:
        return '"""' + "\n".join(["x"] * n) + '"""\n'

    def fn(name: str, n: int, code: int) -> str:           # `code` lines with its def, its docstring of `n` out of the count
        return f"def {name}():\n    {doc(n)}" + "    a = 1\n" * (code - 1)
    (tmp_path / "at.py").write_text(doc(12) + fn("short", 3, 60) + fn("long", 6, 61))
    (tmp_path / "over.py").write_text(doc(13) + fn("short", 4, 60) + fn("long", 7, 61) + "class C:\n    " + doc(4) + "    if 1:\n        async "
                                      + fn("inner", 4, 2).replace("\n    ", "\n            "))
    assert long_docstrings(tmp_path) == ["over.py:1 its head: 13 lines, 12 at most", "over.py:15 short: 4 lines, 3 at most",
                                         "over.py:79 long: 7 lines, 6 at most", "over.py:147 C: 4 lines, 3 at most",
                                         "over.py:153 inner: 4 lines, 3 at most"]
    bad = long_docstrings(Path(context.__file__).parent)
    assert not bad, ("say what it promises and no more: how it came to be goes in the commit message, a warning in a comment at the line "
                     "it guards. In yerk_ai/:\n" + "\n".join(bad))


def test_yerk_ais_own_tools_as_a_room_is_sent_them_fit_their_line(tmp_path):
    """No test measured Yerk AI's own tools against `yerk_tools` (the wire test reads a constant), so the line drifted
    under them and only a deploy could see it. Each entry as the MCP server hands it to a room, measured as budgets.toml's
    notes measure it (`mcp__yerk__<name>`, its description and input schema as a room's JSON spaces them): the sum is at or
    under the line, a bound, and a change that crosses it raises the line in the same change with one dated line of why."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    tools = asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())
    sizes = sorted(((context.chars(json.dumps({"name": "mcp__yerk__" + t.name, "description": t.description, "input_schema": t.inputSchema})),
                     t.name) for t in tools), reverse=True)
    total, line = sum(n for n, _ in sizes), budgets()["session_start"]["claude_code"]["yerk_tools"]
    assert total <= line, (f"Yerk AI's {len(sizes)} tools come to {total:,} as a room's JSON spaces them, over yerk_tools = {line:,} in "
                           f"budgets.toml (the largest: {', '.join(f'{name} {n:,}' for n, name in sizes[:3])}): raise the line in this "
                           "change, with one dated line of why")


@pytest.mark.skipif(not os.environ.get("YERK_PRIVATE"), reason="the real private layer exists only on the box")
def test_real_private_layer_fits():
    private, state = Path(os.environ["YERK_PRIVATE"]).expanduser(), state_dir()
    for name in rooms(private):
        bad = held(private, build(private, name, state)[0], name)     # an uncapped install's: reported, never a failure
        assert bad == [], f"{name} {'; '.join(bad)}"      # the line `yerk deploy` puts on its card: the room, then its part


def test_the_recall_bench_is_a_ratchet_a_drop_holds_until_a_dated_note_names_it():
    def run(top_k: int, questions: int = 164) -> dict:
        return {"top_k": top_k, "k": 6, "questions": questions}
    four = [run(116), run(117), run(116), run(116)]
    assert memory.ratchet([*four, run(116)], []) is None                                  # one under the best of four: the slack
    assert memory.ratchet([*four, run(98)], []) == ("top 6 fell to 98 of 164 from 117 in the 4 runs before, and no dated note "
                                                    "in budgets.toml [recall] drops names it")
    assert memory.ratchet([*four, run(98)], ["2026-10-22: 117 to 98, the import"]) is None
    assert memory.ratchet([*four, run(90)], ["2026-10-22: 117 to 98, the import"])         # under the floor the note names
    assert memory.ratchet([*four, run(98)], ["117 to 98, the import"])                      # a note without its date names nothing
    assert memory.ratchet([run(117), *[run(98)] * 4, run(98)], []) is None                 # the best has left the window
    assert memory.ratchet([run(29, 46), run(98)], []) is None and memory.ratchet([run(98)], []) is None    # no history
    rec = budgets()["recall"]
    assert rec["slack"] == 1 and all(re.match(rf"\d{{4}}-\d\d-\d\d: (({'|'.join(memory.KINDS)}) )?\d+ to \d+, \S", n) for n in rec["drops"])


def test_the_ratchet_holds_each_kind_on_its_own_so_a_lever_that_lifts_one_and_sinks_another_is_seen():
    """A row carries each kind's numbers (cli.cmd_recall_bench); a row from before the kinds is the recall kind whole. Recall up 3
    and self down 3 leave the kinds together where they were, and the self kind's fall is still a drop, named for its kind; a
    note names another kind's drop only with the kind before BEST."""
    def run(rec: int, ep: int, me: int) -> dict:
        return {"top_k": rec + ep + me, "k": 6, "questions": 209, "kinds": {
            "recall": {"questions": 164, "top_k": rec}, "episodic": {"questions": 20, "top_k": ep}, "self": {"questions": 25, "top_k": me}}}
    four, lever = [run(100, 14, 20)] * 4, run(103, 14, 17)
    assert [memory.ratchet([*four, lever], [], 1, x) for x in ("recall", "episodic")] == [None, None]
    assert memory.ratchet([*four, lever], [], 1, "self") == ("self: top 6 fell to 17 of 25 from 20 in the 4 runs before, and no "
                                                            "dated note in budgets.toml [recall] drops names it")
    assert memory.ratchet([*four, lever], ["2026-10-25: self 20 to 17, the lever"], 1, "self") is None
    assert memory.ratchet([*four, lever], ["2026-10-25: 20 to 17, the lever"], 1, "self")              # no kind: a recall note
    assert memory.ratchet([*four, run(97, 14, 20)], ["2026-10-25: self 100 to 97, the lever"])         # a self note, not recall's
    old = [{"top_k": 100, "k": 6, "questions": 164}] * 4                                               # before the kinds
    assert memory.ratchet([*old, run(97, 14, 20)], []) and memory.ratchet([*old, run(97, 14, 17)], [], 1, "self") is None


def test_once_the_notes_best_leaves_the_window_a_97_is_refused_and_the_next_honest_run_passes():
    """The series as the first run on this code left it: 116, then 98, 98, 99 and 104, so the four runs before the next one
    no longer hold the 116 a "116 to 98" note names. A faked 97 passed on that note while 116 was in the window; from here
    it is refused, as 102 is, and the next honest run at 103 or more passes."""
    def run(top_k: int) -> dict:
        return {"top_k": top_k, "k": 6, "questions": 164}
    series, note = [run(116), run(98), run(98), run(99), run(104)], ["2026-10-22: 116 to 98, the import"]
    assert memory.ratchet([*series[:-1], run(97)], note) is None                       # 116 in the window: the note's floor
    assert memory.ratchet([*series, run(97)], note) == ("top 6 fell to 97 of 164 from 104 in the 4 runs before, and no dated "
                                                        "note in budgets.toml [recall] drops names it")
    assert memory.ratchet([*series, run(102)], note)
    assert [memory.ratchet([*series, run(n)], note) for n in (103, 104, 105)] == [None, None, None]


@pytest.mark.skipif(not os.environ.get("YERK_PRIVATE"), reason="the real index exists only on the box")
def test_the_real_index_holds_the_recall_bench_ratchet():
    """Where the install's index, question set and series are (the box: `yerk deploy`'s fast tests), the bench runs on the code
    under test, writing nothing, and its top six is held to the series as `yerk recall-bench` holds a run; skipped elsewhere.
    Skipped too, since it takes a deploy four minutes there, where the series' newest run answers for this checkout, the deploy's
    target: it rested on the very same (memory.rests_on, "" never the same), is eight days old at most (the weekly run and a
    day), missed no control and is no drop."""
    s = memory.settings(Path(os.environ["YERK_PRIVATE"]).expanduser(), state_dir())
    series = s.index_db.parent / "recall-bench.jsonl"
    if not (memindex.live(s.index_db).is_file() and s.bench.is_file() and series.is_file()) or memory.meaning_state(s) != "ok":
        pytest.skip("no index, question set, series or meaning search here")

    def dropped(rows: list[dict], kinds: dict) -> list[str]:
        rec = budgets()["recall"]
        return [d for x in kinds if (d := memory.ratchet(rows, rec["drops"], rec["slack"], x))]
    rows = [json.loads(x) for x in series.read_text().splitlines() if x.strip()]
    if (last := rows[-1] if rows else {}).get("runs") and last["runs"] == memory.rests_on(config.REPO, s) and not last["blind"]:
        at = datetime.fromisoformat(last["at"])
        if timedelta(0) <= datetime.now(timezone.utc) - at <= timedelta(days=8) and not dropped(rows, last["kinds"]):
            pytest.skip(f"the run of {at.astimezone(s.tz):%Y-%m-%d} asked these questions of this very code, and it holds")
    r = memory.bench(s)
    if r["ok"] and r["away"]:          # it went away under the bench and stayed so: half a search's number is held to nothing
        pytest.skip(f"the meaning search was away for {len(r['away'])} question(s)")
    assert r["ok"] and not r["blind"], r.get("error") or r["blind"]
    assert (drops := dropped([*rows, r], r["kinds"])) == [], drops


def test_the_real_layer_test_counts_the_rules_file(tmp_path, monkeypatch):
    """A room over budget only through the install's rules file fails the real-layer test, named with its part. Built
    without the rules file, as it was, the test passed such a room."""
    private = tmp_path / "private"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (private / "memory" / memory.RULES).write_text("- a job: done this way.\n" + "- another job: " + "x" * 17000 + "\n")
    monkeypatch.setenv("YERK_PRIVATE", str(private))
    monkeypatch.setenv("YERK_STATE", str(tmp_path / "state"))
    with pytest.raises(AssertionError, match=rf"^example-room rules: 17,\d{{3}} > {budgets()['session_start']['appended']['rules']:,} \("):
        test_real_private_layer_fits()
    (private / "yerkd.toml").write_text("[limits]\nuncapped = true\n")         # the deploy's fast gate on an uncapped install
    with pytest.warns(UserWarning, match=r"^uncapped, past its line: example-(room|quiet) ") as seen:     # each room, reported
        test_real_private_layer_fits()
    assert any(str(w.message).startswith("uncapped, past its line: example-room rules: 17,") for w in seen)


def test_the_rules_file_is_a_part_of_its_own_so_a_full_rulebook_never_pushes_a_rule_out(tmp_path):
    """On 2026-10-20 two rooms' rulebooks with the rules file inside came to 12,290 and 12,326 against 12,000, and the trim
    cut five shared rules from the middle. The rules file is its own part now, after the hand-kept files (the rooms write
    it as they go); past its own budget its trim marker names it; a sealed room gets none."""
    private = tmp_path / "private"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (private / "rulebook.md").write_text("- a rule of this room.\n" * 290)                        # 6,670: near its cap
    rules = private / "memory" / memory.RULES
    rules.write_text("".join(f"- job {i}: how job {i} is done in every room.\n" for i in range(120)))      # 5,300
    bad, start = build(private, "example-room", tmp_path / "state")
    part = {p.name: p for p in start}
    assert list(part) == ["mechanics", "persona", "rulebook", "room_voice", "pinned_memory", "rules"]     # the pack: a first message's
    assert bad == [] and not part["rulebook"].over and part["rules"].raw > 5000
    assert all(f"- job {i}: " in part["rules"].text for i in range(120)) and "[...trimmed" not in context.appended_file(start)
    rules.write_text(rules.read_text() * 4)                                                     # 21,200: past the part's own budget (x3 was 15,986 against 16,000)
    bad, start = build(private, "example-room", tmp_path / "state")
    part = {p.name: p for p in start}
    assert [v.split(":")[0] for v in bad] == ["rules"] and "[...trimmed rules: kept" in part["rules"].text
    assert part["rulebook"].text.endswith("- a rule of this room.") and not part["rulebook"].over
    sealed = context.session_start(private, {**rooms(private)["example-room"], "sealed": True}, budgets(), rules=rules)
    assert next(p for p in sealed if p.name == "rules").raw == 0


# Claude Code's parts as the widest live room sends them, the largest of each across the six rooms' newest transcripts
# (2026-10-20, Claude Code 2.1.301): the prompt of a session started on Fable 5.1 (4,817 on Opus 5.5), each tool entry.
# Yerk AI's own entries measured again 2026-10-23 (PR 97's cold read): the work room's newest shape, ten tools, plus `seen`
# as this tree sends it on the daemon's Python 3.14; missing-ability's `need` as this tree builds it, 793 on Python 3.13,
# with the 15 `seen` gains as sent (830 built here, 845 sent).
# The web plug-in's research pair measured 2026-10-24 (web-budget, Claude Code 2.1.304) in the six rooms' newest shapes:
# web_research 1,284 and web_research_result 432 in each; web_fetch and web_search keep the bridge's 878 and 621 (a person
# room's newest shape, Oct 22), 7 and 1 over the plug-in's own.
# send-own-channel (2026-10-24): `send` as measured plus the 40 its description gains as this tree builds it (220 to 260).
# measured-budgets (2026-10-24, the same shapes read as sent): the hands plug-in's five tools in the two owner rooms that
# carry it, web_image in those and a person's room, and that room's Edit and Write beside the four built-in tools; Yerk AI's
# from an owner room's new start that evening (the tree of #117): schedule 2,180, seen 861 and need 824 as sent;
# the hands plug-in's five as the work room sent them on 2026-10-29 after need 27 (7,462 together, hands-budget); then the
# browser's `upload` (need-2026-11-01-31) as the plug-in's branch builds it, 31 over on the wire as each of its five goes,
# 2,858 (7,900 together); then its `shot` (need-2026-10-28-28) as the plug-in's merge of it onto that main builds it, the
# same 31 over, 3,079 (8,121 together); then the mail read's links (need-2026-11-01-33) as the plug-in's branch builds
# them, the same 31 over, 1,225 (8,165 together); then the browser's open of a mail's link by its number
# (need-2026-11-07-74) as the plug-in's branch builds it, the same 31 over, 3,477 (8,563 together); then the browser's
# `type` (need-2026-11-09-75) as the plug-in's branch builds it, the same 31 over, 3,622 (8,708 together); then need 74's
# type merged onto it on the plug-in's main (481 more, no line raised) and the browser's `keep` (need-2026-11-09-76, 424
# more) as the plug-in's branch builds it, 4,527 (9,613 together); then keep by the page's url (need 76's cold read, 218
# more, description words only), 4,745 (9,831 together); then the mail tool's `attachment` (need-2026-11-11-85) as the
# plug-in's branch builds it, the same 31 over, 1,525 (10,131 together); then the browser's `video` (need-2026-11-18-111)
# as the plug-in's branch builds it, 339 more, 5,084 (10,470 together); then its `type` with a saved login
# (need-2026-11-20-127, 146 more) and its `scroll` and click's and scroll's `nth` (need-2026-11-21-133, 337 more) as the
# plug-in's branch builds them, 5,567 (10,953 together); then (hands-line-2026-11-22) the browser and the mac as two rooms'
# newest request shapes hold them, 5,587 and 1,309 (10,970 together): the last two changes had been added by the plug-in's
# own count of its entries, 20 under what a room sends, and the mac's entry stood 3 over. The browser then
# (tab-hold-2026-11-27) with `hold` and `release`, built as a room sends it from the plug-in's own list, a build that equals
# four rooms' newest request shapes at the commit before: 720 more, 6,307 (11,690 together). The browser then
# (need-2026-11-29-140) with `pay` and its four parameters, built the same way from the plug-in's own list: 949 more, 7,256
# (12,639 together). Then (need-2026-11-30-144) a sixth entry, `applied`, built the same way: 1,102 (13,741 together).
# The browser then (need-2026-12-06-157) with `reels`, 405 more as a room's JSON spaces it, 7,661 (14,146 together); then
# (need-2026-12-08-161) with `download`, built the same way from the plug-in's own list (7,624 on its main and 7,883 on its
# branch before Claude Code's own key): 259 more, 7,920 (14,405 together). The browser then (need-2026-12-12-181) with its
# pay clause on the store's own control for another card, built the same way (7,883 on its main and 8,024 on its branch
# before Claude Code's own key): 141 more, 8,061 (14,546 together). The desktop then (need-2026-12-12-185, folded over
# need-2026-12-12-181) with its Mac side, and the mac with its clause sending the Mac's screen to desktop's where: mac,
# built the same way from the plug-in's own list (a build that gives desktop, mac, mail and applied at its main exactly as
# they stand here): 1,088 and 36 more, 2,469 and 1,345 (15,670 together). The desktop then (need-2026-12-12-185's fix)
# with window's words on the match and on typing, built the same way: 65 more, 2,534 (15,735 together).
# The browser then (need-2026-12-13-193) with `fetch`, its clause, `headers` and url's, tab's and max_chars' words, built
# the same way (8,024 on its main and 8,573 on its branch before Claude Code's own key): 549 more, 8,610 (16,284 together).
# web_fetch then (need-2026-11-22-136) with its sentence on an ÖBB ticket shop link, 200 more as built and as sent, 1,230.
# web_research and web_research_result then (research-answers-2026-11-26, the owner's order, Wed Nov 25) with the
# kept answer's clause and the list's sentence, its run_id no longer required, 43 and 90 more as built and as sent, 1,327 and 522.
# The web entries then as a live room's newest request shape holds them (2026-11-26, the same change): web_fetch 1,228, web_search
# 1,060 with the filters of Nov 11 and web_research 1,313 with the cap wording of Nov 10, no pin moved for either at the time, so
# web_research 1,356 with its clause and web_research_result 522: 4,380 with the placeholder, where 3,914 stood 466 under.
# web_browser then (need-2026-12-07-158, 2026-12-08) as a room sends it, built from the plug-in's own list as the hands
# entries were (a build that gives the four web entries above exactly and web_research one under): 1,580, so 5,960.
# web_browser then (need-2026-12-09-169) with `hand` and `take` and its sentence on them, built the same way: 220 more,
# 1,800, so 6,180. web_fetch and web_image then (unhobble-tools-2026-12-17) with the how-to the shared start gave up: 266 and
# 115 more as built, web_fetch 1,494 and web_image 1,028, so 6,446.
LIVE_PROMPT = 10889
LIVE_TOOLS = {"Bash": 4248, "Edit": 1037, "Glob": 785, "Grep": 3362, "Read": 2006, "Write": 694, "mcp__web-ladder__web_fetch": 1494,
              "mcp__web-ladder__web_search": 1060, "mcp__web-ladder__web_research": 1356, "mcp__web-ladder__web_research_result": 522,
              "mcp__web-ladder__web_image": 1028, "mcp__web-ladder__web_browser": 1800, "mcp__hands__browser": 8610, "mcp__hands__desktop": 2534, "mcp__hands__discord": 1168,
              "mcp__hands__mac": 1345, "mcp__hands__mail": 1525, "mcp__hands__applied": 1102, "mcp__yerk__hold": 481, "mcp__yerk__read_memory": 551, "mcp__yerk__recall": 656,
              "mcp__yerk__remember": 1656, "mcp__yerk__schedule": 2180, "mcp__yerk__send": 604, "mcp__yerk__settings": 878,
              "mcp__yerk__transcribe": 840, "mcp__yerk__voice_note": 911, "mcp__yerk__seen": 861, "mcp__yerk__need": 824,
              "DeferredToolPlaceholder": 214, "mcp__yerk__worker": 1292}


def entry(name, size):
    """A tool entry that Claude Code counts at `size` as sent (its JSON)."""
    t = {"name": name, "description": ""}
    return {**t, "description": "x" * (size - context.chars(json.dumps(t)))}


def test_claude_codes_parts_as_the_rooms_send_them_fit_their_lines_and_what_is_left_goes_to_the_rules(tmp_path):
    """`yerk map --wire` on the live rooms read the other tool entries, Claude Code's deferred-loading placeholder (sent
    in every room, only when deferred tool loading is on) and web-ladder's two tools, at 1,713 against 1,500, and the
    prompt line sat 511 over the largest prompt measured. Each Claude Code part of the widest room fits its line, the
    lines set from the measurement keep at most 2% over it, and the session-start lines add to exactly the total
    (decision 12), so what they freed went to `rules`. On 2026-10-24 the web plug-in's research pair (1,716) took the
    other entries to 3,429 in the six rooms' newest shapes, where the line still held 1,713 (web-budget); read as sent
    that day, the hands plug-in (7,119) and web_image (913) each got a line of their own, the built-in tools went to
    the widest room's 12,132, and Yerk AI's tools to the 11,734 a new start sent, paid by the prompt line (measured-budgets).
    On 2026-10-26 worker-effort's `effort` field (#129) had taken Yerk AI's tools to 11,871 as sent in the two owner rooms
    (`yerk map`) and the deploy of #134 refused on it: `yerk_tools` to 11,900, no part could pay, the total by the 166 to
    108,259 (tools-line); the fixture below still sends the 11,734 of the older start. On 2026-10-28 the `render` tool
    (need-2026-10-28-24, about 883 as sent) took the line to 12,800 and the total by the 900, with its mechanics line's 200,
    to 109,359, and the `watch` tool (need-2026-10-28-26, about 1,313 as sent) to 14,100 and the total by the 1,300, with its
    mechanics line's 300, to 110,959; then (2026-10-29, hands-budget) the hands plug-in's line to 7,462 (need 27), the total by the 343 to 111,302,
    and (note-to-self) the note line's 300 on the mechanics to 111,602; then (2026-10-31, retention-keep) the keep line's 200 to 111,802;
    then (need-2026-10-31-27) the `watch` tool's captions sentence (about 1,576 as sent) to 14,400 and the total by the 300,
    with the watch line's clause's 200 on the mechanics, to 112,302; then (need-2026-10-24-1) the `text` tool (about 719 as
    sent) to 15,100 and the total by the 700, to 113,002; then (need-2026-10-25-21) the code line's 300 on the mechanics,
    to 113,302; then (need-2026-10-25-22) `remember`'s `triggers` (about 279 more as sent) to 15,400 and the total by the
    300, to 113,602; then (need-2026-10-25-23) the `delete` tool (about 636 as sent) to 16,000 and the total by the 600, to
    114,202; then (need-2026-10-26-22) the `reverse_image_search` tool (about 857 as sent) to 16,900 and the total by the
    900, to 115,102; then (need-2026-10-27-23) the `github_state` tool (about 853 as sent) to 17,700 and the total by the
    800, to 115,902; then (need-2026-10-24-22) the `watch` tool's `path`, a video file sent to the room (about 223
    more as sent; all 18 about 17,914 as sent on the tree merged with main 9d747cb), to 18,000 and the total by the 300,
    to 116,202; then (need-2026-11-01-31) the hands line to 7,900 for the browser's `upload` (about 2,858 as
    sent), the total by the 438 to 116,640; then (need-2026-10-28-28) the hands line to 8,121 for the browser's `shot`
    (about 3,079 as sent), the total by the 221 to 116,861; then (need-2026-10-30-25) the `watch` tool's sentence on a
    Discord message's link (about 224 more as sent) to 18,200 and the total by the 200, to 117,061; then
    (need-2026-11-01-33) the hands line to 8,165 for the mail read's links (about 1,225 as sent), the total by the 44 to
    117,105; then (need-2026-11-07-74) the hands line to 8,563 for the browser's open of a mail's link by its number
    (about 3,477 as sent), the total by the 398 to 123,803 on rule-filing-check's 123,405; then (zoom-2026-11-09) the `zoom`
    tool (about 1,112 as sent; all 23 about 24,787) to 24,800 and the total by the 1,100, with its mechanics line's 400, to
    125,303; then (need-2026-11-09-75) the hands line to 8,708 for the browser's `type` (about 3,622 as sent), the total by
    the 145 to 125,448; then (fable-5-2) the mechanics to 8,500 and the total by the 1,300 to 126,748; then
    (need-2026-11-09-77) the `worker` tool's clause on a NO_REPLY end (about 1,481 as sent) with `remember` as main
    47d8d58 builds it (3,016, no line moved for it there; all 23 about 25,551) to 25,600 and the total by the 800 to
    127,548; then (need-2026-11-09-76) the hands line to 9,613 for the browser's `keep` and the plug-in main's merged
    type (about 4,527 as sent), the total by the 905 to 128,453 on main's 127,548; then (need 76's cold read) the hands
    line to 9,831 for keep by the page's url (about 4,745 as sent), the total by the 218 to 128,671 on main's 127,548; then
    (need-2026-11-09-79) the `schedule` tool's `effort` and `model` (about 2,441 as sent; all 23 about 25,812) to 25,900
    and the total by the 300 to 128,971; then (need-2026-11-09-83) the `texts` tool's clause on `blank` (about 1,100 as
    sent; all 23 about 25,894) to 26,000 and the total by the 100 to 129,071; then (need-2026-11-09-81) the `page` tool's
    `chat` (about 2,233 as sent; all 23 about 26,051) to 26,100 and the total by the 100 to 129,171; then
    (need-2026-11-10-82) the `page` tool's `screen` (about 2,555 as sent; all 23 about 26,373) to 26,400 and the total by
    the 300 to 129,471; then (need-2026-11-10-83) the `worker` tool's `addons`, the room's own add-on tools a worker gets
    too (271 more as built; all 23 about 26,644 as sent) to 26,700 and the total by the 300 to 129,771; then
    (need-2026-11-11-85) the hands line to 10,131 for the mail tool's `attachment` (about 1,525 as sent), the total by the
    300 to 130,071; then (need-2026-11-11-87) the other entries to 3,581 for web_fetch's sentence on a PDF or a Word file
    at a link (878 to 1,030 as sent), the total by the 152 to 130,223; then (texting-2) `yerk_tools` to 27,250 for the
    `texting` tool (about 510 as sent, every room: an entry that says only where it works), the total by the 550 to 130,773;
    then (need-2026-11-13-91) `yerk_tools` to 28,000 for the `show` tool (about 761 as sent), the total by the 750 to 131,523;
    then (worker-room-tools) `yerk_tools` to 28,400 for the `schedule` tool's `addons` and the words on what a worker has
    (414 more as built; all 24 about 28,331 as sent), the total by the 400 to 131,923; then (need-2026-11-18-111) the
    hands line to 10,470 for the browser's `video`, an Instagram post's own video read signed in (about 5,085 as sent), the
    total by the 339 to 132,362 on main's 132,023; then (worker-preamble-tools) `yerk_tools` to 28,600 for the `worker` and
    `schedule` tools' words on recall and read_memory where the install gives workers them (159 more as built; all 24 about
    28,490 as sent), the total by the 200 to 132,562; then (need-2026-11-19-123) the mechanics, an appended part, the total
    by the 100 to 132,662; then (need-2026-11-19-124) the mechanics to 8,900 for the docs line's where and who, the total by
    the 200 to 132,862; then (need-2026-11-19-126) `yerk_tools` to 29,300 for the `people` tool (about 779 as sent; all 25
    about 29,269 as sent), the total by the 700 to 133,562; then (need-2026-11-20-127) the hands line to 10,616 for the
    browser's `type` with a saved login, the total by the 146 to 133,708; then (logins-notes-doctor-2026-11-20)
    `yerk_tools` to 29,400 for the `seen` tool's clause on a password a picture shows (119 more as built; all 25 about
    29,388 as sent), the total by the 100 to 133,808; then (need-2026-11-21-133) the hands line to 10,953 for the
    browser's `scroll` and click's and scroll's `nth` (337 more by the plug-in's own measure; the fixture's browser entry
    with need 127's 146 and these 337, 5,567), the total by the 337 to 134,145; then (hands-line-2026-11-22) the hands line
    to 10,970, what the rooms send (the fixture's browser 5,587 and mac 1,309), the total by the 17 to 134,162; then
    (need-2026-11-22-136) the other entries to 3,781 for web_fetch's sentence on an ÖBB ticket shop link (1,030 to 1,230
    as sent), the total by the 200 to 134,362; then (watch-jobs-2026-11-23) `yerk_tools` to 29,600 for the `schedule`
    tool's "tell" and `wakes` (181 more as built), the total by the 200 to 134,562; then (jobs-care-2026-11-23) `yerk_tools`
    to 29,650 for the `schedule` tool's `stop` (58 more as built), the total by the 50 to 134,612; then (due-view-2026-11-25)
    `yerk_tools` to 30,113 for the `remember` tool's `due` and `owes` (486 more as built), the total by the 463 to 135,075; then
    (recall-by-day-2026-11-25) `yerk_tools` to 30,508 for the `recall` tool's `since` and `until` (395 more as built), the total by
    the 395 to 135,470; then (twelve-hits-2026-11-25) `yerk_tools` to 30,648 for the `recall` tool's twelve hits and one sentence
    (140 more as built), the total by the 140 to 135,610; then (end-date-2026-11-25) `yerk_tools` to 30,933 for the `remember`
    tool's `until` and its two sentences (285 more as built), the total by the 285 to 135,895; then (research-answers-2026-11-26)
    the other entries to 3,914 for web_research's clause on its kept answer and web_research_result's sentence on the list
    (43 and 90 more as built and as sent), the total by the 133 to 136,028; then the same line to 4,380, what a live room sends
    (web_search and web_research had grown on Nov 11 and 10 with no pin moved), the total by the 466 to 136,494; then
    (due-words-2026-11-26) `yerk_tools` to 31,363 for the `remember` tool's words on when to reach for `due` (430 more as built),
    the total by the 430 to 136,924; then (due-by-day-2026-11-26) `yerk_tools` to 31,657 for the `recall` tool's sentence on what
    a range past today returns (294 more as built), the total by the 294 to 137,218; then (due-in-words-2026-11-27) `yerk_tools`
    to 32,083 for the `remember` tool's words on a due's day and time in the line (426 more as built), the total by the 426 to 137,644; then
    (tab-hold-2026-11-27) `mcp__hands__` to 11,690 for the browser entry's `hold` and `release` as a room sends them (720 more),
    the total by the 720 to 138,364; then (need-2026-11-29-140) `mcp__hands__` to 12,639 for the browser entry's `pay` as a room
    sends it (949 more), the total by the 949 to 139,313; then (need-2026-11-29-141) the mechanics to 9,000 for the docs
    line's `docs/yerk/`, Yerk's own docs, the total by the 100 to 139,413; then (need-2026-11-30-144) `mcp__hands__` to 13,741 for
    the plug-in's sixth tool, `applied`, as a room sends it (1,102 more), the total by the 1,102 to 140,515."""
    shape = {"system": [{"type": "text", "text": "p" * LIVE_PROMPT}, {"type": "text", "text": "# Yerk AI mechanics"}],
             "tools": [entry(n, size) for n, size in LIVE_TOOLS.items()]}
    (t := tmp_path / "sid.jsonl").write_text(json.dumps({"type": "api-request-shape", "shape": shape}) + "\n")
    b = budgets()
    out = context.render_wire("r", context.wire(t), context.chars("# Yerk AI mechanics"), b)
    rows = {m[1]: (int(m[2].replace(",", "")), int(m[3].replace(",", ""))) for m in re.finditer(
        r"^  (system prompt: Claude Code's own|built-in tools|Yerk AI's tools|other tool entries|mcp__hands__|mcp__web-ladder__web_image)"
        r"(?: \(.*?\))?\s+([\d,]+)\s+([\d,]+)", out, re.M)}
    cc = b["session_start"]["claude_code"]
    assert rows == {"system prompt: Claude Code's own": (LIVE_PROMPT, cc["claude_code_prompt"]), "built-in tools": (12132, cc["builtin_tools"]),
                    "Yerk AI's tools": (11734, cc["yerk_tools"]), "other tool entries": (6446, cc["deferred_tool_names"]),
                    "mcp__hands__": (16284, cc["mcp__hands__"]), "mcp__web-ladder__web_image": (1028, cc["mcp__web-ladder__web_image"])}
    builtin, other = (next(x for x in out.splitlines() if x.startswith(f"  {k} (")) for k in ("built-in tools", "other tool entries"))
    assert "DeferredToolPlaceholder" in other and "DeferredToolPlaceholder" not in builtin and "hands" not in other and "web_image" not in other
    assert all(sent <= line for sent, line in rows.values()), out
    assert all(line <= sent * 1.02 for name, (sent, line) in rows.items() if name != "Yerk AI's tools"), rows
    s = b["session_start"]
    assert sum(s["claude_code"].values()) + sum(s["appended"].values()) == s["total"]


def room_sent(tmp_path, tools, file="# Yerk AI mechanics\n- an example line"):
    """The example layer, and a state binding example-room to a transcript (example values) under the example accounts'
    ~/.claude whose newest request shape sends a prompt of LIVE_PROMPT, `file` after it, and `tools` (name: size as sent);
    an older shape before it sent nothing, and a message after it only names the row's type."""
    private, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (t := tmp_path / "home" / ".claude" / "projects" / "p" / "s1.jsonl").parent.mkdir(parents=True)
    shapes = [{"system": [{"type": "text", "text": "p"}], "tools": []},
              {"system": [{"type": "text", "text": "p" * (LIVE_PROMPT - 1) + "\n" + file}], "tools": [entry(n, size) for n, size in tools.items()]}]
    t.write_text("".join(json.dumps({"type": "api-request-shape", "shape": s}) + "\n" for s in shapes) +
                 json.dumps({"type": "user", "message": {"role": "user", "content": "what is an api-request-shape row?"}}) + "\n")
    state.mkdir()
    (state / "sessions.json").write_text(json.dumps({"example-room": {"session_id": "s1", "transcript": str(t)}}))
    return private, state, t


SENT = {"Bash": 4000, "Read": 2000, "mcp__yerk__send": 600, "mcp__hands__browser": 2000, "mcp__hands__mail": 1000,
        "mcp__web-ladder__web_image": 900, "mcp__web-ladder__web_fetch": 800, "DeferredToolPlaceholder": 214}


def test_the_map_counts_claude_codes_parts_as_the_room_last_sent_them(tmp_path, capsys):
    """measured-budgets (2026-10-24): `yerk map` counted Claude Code's parts at their line, so rooms sent the hands plug-in,
    web_image and a person's room's Edit and Write past theirs and no check saw it. They come from the room's newest
    transcript now, its newest shape, each tool entry under its line, and the map says where it read them."""
    private, state, t = room_sent(tmp_path, SENT)
    b = budgets()
    sent, src, _ = context.sent(private, state, "example-room", b)
    assert src == str(t) and sent == {"claude_code_prompt": LIVE_PROMPT, "builtin_tools": 6000, "yerk_tools": 600, "deferred_tool_names": 1014,
                                       "mcp__hands__": 3000, "mcp__web-ladder__web_image": 900, "skills": 0}
    assert cli.main(["map", "example-room", "--private", str(private), "--state", str(state)]) == 0
    out = capsys.readouterr().out
    assert f"Claude Code's parts as the room last sent them: {t}" in out
    assert re.search(r"^  mcp__hands__ +3,000 +16,284  ok, as sent$", out, re.M) and re.search(r"^  builtin_tools +6,000 +12,132  ok, as sent$", out, re.M)
    start = context.session_start(private, rooms(private)["example-room"], b, memory.settings(private, state).root / memory.RULES)
    total = context.session_total(start, b) - sum(b["session_start"]["claude_code"].values()) + sum(sent.values())
    assert re.search(rf"^  total +{total:,} +{b['session_start']['total']:,}  ok$", out, re.M)


def test_the_gate_fails_on_a_part_the_room_sent_past_its_line_naming_the_room_the_part_and_the_transcript(tmp_path, monkeypatch):
    """The deploy's fast gate runs this file's real-layer test on the layer the daemon serves: the plug-in's entries one
    past their line fail it, named as the deploy card says it (the room, then its part); read at the line, as before this
    change, the same room passed."""
    line = budgets()["session_start"]["claude_code"]["mcp__hands__"]
    private, state, t = room_sent(tmp_path, {**SENT, "mcp__hands__browser": line - 999})        # with mail's 1,000: one past the line
    monkeypatch.setenv("YERK_PRIVATE", str(private))
    monkeypatch.setenv("YERK_STATE", str(state))
    with pytest.raises(AssertionError, match=rf"^example-room mcp__hands__: {line + 1:,} > {line:,} \(as sent, {re.escape(str(t))}\)"):
        test_real_private_layer_fits()


def test_a_room_with_no_transcript_is_counted_at_its_lines_and_the_map_says_so(tmp_path, capsys, monkeypatch):
    """A session whose path the hooks have not learnt yet is found by its id in an account's projects folder; with no
    transcript written, or no session at all, each of Claude Code's parts is at its line, a plug-in's at 0 in a room whose
    configuration gives it no such server (map-reads-what-a-room-sends), the map says so, and `--wire` has nothing to read."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))           # the example accounts' ~/.claude: room_sent's
    private, state, t = room_sent(tmp_path, SENT)
    b = budgets()
    (state / "sessions.json").write_text(json.dumps({"example-room": {"session_id": "s1", "transcript": ""}}))
    assert context.sent(private, state, "example-room", b)[1] == str(t)
    t.unlink()
    lines = {**b["session_start"]["claude_code"], "mcp__hands__": 0, "mcp__web-ladder__web_image": 0}     # the example room has no server
    assert context.sent(private, state, "example-room", b) == (lines, "", context.Age())
    (state / "sessions.json").unlink()
    assert context.sent(private, state, "example-room", b) == (lines, "", context.Age())
    assert cli.main(["map", "example-room", "--private", str(private), "--state", str(state)]) == 0
    out = capsys.readouterr().out
    assert "Claude Code's parts at their line: no transcript of this room yet" in out and "As sent at" not in out
    assert re.search(r"^  mcp__hands__ +0 +16,284  no such server in this room$", out, re.M)
    assert re.search(r"^  builtin_tools +- +12,132  counted at its line$", out, re.M)
    assert cli.main(["map", "example-room", "--wire", "--private", str(private), "--state", str(state)]) == 2
    assert "no transcript for room example-room" in capsys.readouterr().err


STAMP, AT = "2026-11-16T14:12:05.250Z", datetime(2026, 11, 16, 14, 12, 5, 250000, tzinfo=timezone.utc).timestamp()
SEEN = "Mon 2026-11-16 09:12 EST"            # STAMP in the install's zone ([memory] timezone, America/Toronto)


def session(tmp_path, rows, stamp=STAMP, version="2.1.301", room="example-room", sid="s1", home="home/.claude"):
    """The example layer in the install's zone, and `room` bound to one session's transcript in its own projects folder
    under the account at `home`: `rows` (type, version) before and after its one shape row (`stamp`, `version`, "shape" in
    place), the newest last; a row's version None carries none."""
    private, state = tmp_path / "private", tmp_path / "state"
    if not private.exists():
        shutil.copytree(EXAMPLE_PRIVATE, private)
        (private / "yerkd.toml").write_text('[memory]\ntimezone = "America/Toronto"\n')
        state.mkdir()
    from yerk_ai.engine import project_dir
    (t := tmp_path / home / "projects" / project_dir((state / "rooms" / room / "work").resolve()) / f"{sid}.jsonl").parent.mkdir(parents=True, exist_ok=True)
    shape = {"system": [{"type": "text", "text": "p" * (LIVE_PROMPT - 1) + "\n# Yerk AI mechanics"}], "tools": [entry("Bash", 4000)]}
    out = []
    for kind, v in rows:
        r = {"type": "api-request-shape", "shape": shape, "timestamp": stamp, "sessionId": sid} if kind == "shape" else {"type": kind}
        out.append(json.dumps({**r, **({"version": v} if v else {})}))
    t.write_text("\n".join(out) + "\n")
    return private, state, t


def bind(state, room, t):
    (state / "sessions.json").write_text(json.dumps({room: {"session_id": t.stem, "transcript": str(t)}}))


def said(private, state, room="example-room", wire=False):
    """`yerk map`'s age line, the one line under the parts as sent; with `wire`, `--wire`'s too (the same line)."""
    from io import StringIO
    import contextlib as cl
    out = StringIO()
    with cl.redirect_stdout(out):
        cli.main(["map", room, "--private", str(private), "--state", str(state), *(["--wire"] if wire else [])])
    got = [x for x in out.getvalue().splitlines() if x.startswith("As sent at")]
    return got if wire else (got[0] if got else "")


ONE_SESSION = [("user", "2.1.301"), ("shape", "2.1.301"), ("assistant", "2.1.301"), ("system", "2.1.301"), ("user", "2.1.301"),
               ("assistant", "2.1.301")]      # two process starts, the second writing no shape: one row a session


def test_the_map_says_when_and_by_what_the_parts_as_sent_were_sent_and_the_deploys_proven_since(tmp_path, monkeypatch):
    """map-reads-what-a-room-sends: a session's one shape row is its first request's, days old under many process starts; the
    map says its stamp in the install's zone, the Claude Code that wrote it and the deploys proven after it, a proven one only
    and none at its own second, with the reason a count matters; no ledger: no count, no error; a stamp that is no time: not known."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    private, state, t = session(tmp_path, ONE_SESSION)
    bind(state, "example-room", t)
    head = f"As sent at the first request of this session: {SEEN}, Claude Code 2.1.301"
    assert said(private, state) == head                                      # no ledger: no count, no error
    from yerk_ai.ledger import Ledger
    led = Ledger(state / "ledger.sqlite")
    led.deploy(at=AT - 3600, kind="deploy", after="a1", outcome="proven")    # before the stamp
    led.deploy(at=int(AT) + 0.9, kind="deploy", after="a2", outcome="proven")   # at the stamp's own second
    assert said(private, state) == f"{head}; no deploy proven since"
    led.deploy(at=AT + 60, kind="deploy", after="a3", outcome="failed")
    led.deploy(at=AT + 61, kind="deploy", after="a4", outcome="begun")
    led.deploy(at=AT + 3600, kind="deploy", after="a5", outcome="proven")
    assert said(private, state) == f"{head}; 1 deploy proven since: {context.RESUMED}"
    led.deploy(at=AT + 7200, kind="rollback", after="a6", outcome="proven")
    line = said(private, state)
    assert line == (f"{head}; 2 deploys proven since: a resumed process writes no new shape, so Yerk's own tool entries may "
                    "have changed since") and line.startswith("As sent at the first") and line.endswith("may have changed since")
    assert said(private, state, wire=True) == [line, line]                  # `--wire` prints the same line
    assert "stale" not in line                                              # a count is a number, never the mark
    for f in state.glob("ledger.sqlite*"):
        f.unlink()
    (state / "ledger.sqlite").write_text("not a database")
    assert said(private, state) == head                                     # unreadable: left out, no error
    private, state, t = session(tmp_path, [("shape", "2.1.301")], stamp="last Monday", sid="s2")
    bind(state, "example-room", t)
    assert said(private, state) == "As sent at the first request of this session: age not known, Claude Code 2.1.301"


def test_stale_is_said_only_when_the_transcripts_newest_version_is_another_claude_code(tmp_path, monkeypatch):
    """The mark is for a proven difference: the transcript's newest row with a version names another Claude Code than its
    shape row's. A copy's history under an older one is not it, and rows with no version prove nothing."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    private, state, t = session(tmp_path, [*ONE_SESSION, ("system", "2.1.316"), ("user", "2.1.316")])
    bind(state, "example-room", t)
    line = said(private, state)
    assert line.startswith(f"As sent at the first request of this session: {SEEN}, Claude Code 2.1.301")
    assert line.endswith("; stale: sent by Claude Code 2.1.301, this session now runs 2.1.316")
    assert context.sent(private, state, "example-room", budgets())[2] == context.Age(STAMP, "2.1.301", "2.1.316")
    _, _, t = session(tmp_path, [("user", "2.1.290"), ("assistant", "2.1.290"), *ONE_SESSION, ("summary", None)], sid="s2")
    bind(state, "example-room", t)                                           # a copy: older rows by another one, its newest the shape's
    assert "stale" not in said(private, state) and not context.sent(private, state, "example-room", budgets())[2].stale
    _, _, t = session(tmp_path, [("user", None), ("shape", None), ("assistant", None)], sid="s3")
    bind(state, "example-room", t)
    assert said(private, state) == f"As sent at the first request of this session: {SEEN}, Claude Code version not known"


def test_a_stale_room_is_still_counted_and_the_gate_and_the_morning_say_stale(tmp_path, monkeypatch):
    """A stale room's parts past their line are reported as before, the word stale in the budget test's warning (an uncapped
    install) and on the morning diff's line for the room."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    private, state, t = session(tmp_path, [*ONE_SESSION, ("user", "2.1.316")])
    bind(state, "example-room", t)
    (private / "yerkd.toml").write_text('[memory]\ntimezone = "America/Toronto"\n[limits]\nuncapped = true\n')
    rows = [json.loads(x) for x in t.read_text().splitlines()]
    rows[1]["shape"]["tools"] = [entry("Bash", 30000)]                       # the built-in tools past their line
    t.write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.warns(UserWarning) as seen:
        assert held(private, build(private, "example-room", state)[0], "example-room") == []
    assert f"uncapped, past its line: example-room builtin_tools: 30,000 > 12,132 (as sent, stale, {t})" in [str(w.message) for w in seen]
    from yerk_ai import morning, words
    from yerk_ai.accounts import Cooldowns, load_accounts
    from yerk_ai.ledger import Ledger
    lines, _ = morning.build(private, state, load_accounts(private / "accounts.toml"), Cooldowns(state / "cooldowns.json"),
                             Ledger(state / "ledger.sqlite"), {"started": 0, "units": []}, NOW.timestamp())
    size = context.start_size(morning.sizes(private, state)["example-room"])
    left = b["session_start"]["total"] - size if (b := budgets()) else 0
    assert words.named(f"{words.PLAIN} {words.PAYLOAD}{words.STALE_MARK}", "example-room", size=size, left=left) in lines
    assert [x for x in lines if x.endswith(", stale")] == [words.named(f"{words.PLAIN} {words.PAYLOAD}, stale", "example-room", size=size, left=left)]


def test_a_session_with_no_shape_row_is_read_at_an_earlier_session_of_its_room_never_another_rooms(tmp_path, monkeypatch):
    """A copy for a compaction, adopted, has sent no shape yet: its room is read at the newest row of its other transcripts, in
    its own projects folder under each account, the newer file first, and the line says so; never at another room's newer one."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    private, state, old = session(tmp_path, ONE_SESSION, sid="old")
    _, _, copy = session(tmp_path, [("user", "2.1.301"), ("assistant", "2.1.301")], sid="copy")
    os.utime(old, (AT, AT))
    os.utime(copy, (AT + 60, AT + 60))
    bind(state, "example-room", copy)
    b = budgets()
    parts, src, age = context.sent(private, state, "example-room", b)
    assert (src, age, parts["builtin_tools"]) == (str(old), context.Age(STAMP, "2.1.301", "2.1.301", True), 4000)
    line = said(private, state)
    assert line == f"As sent at the first request of an earlier session of this room (this session has sent none yet): {SEEN}, Claude Code 2.1.301"
    other = session(tmp_path, ONE_SESSION, stamp="2026-11-20T10:00:00Z", room="example-quiet", sid="newer")[2]
    os.utime(other, (AT + 120, AT + 120))                                    # another room's, newer: never read
    assert context.sent(private, state, "example-room", b)[1] == str(old)
    (moved := tmp_path / "home/.claude-two/projects" / old.parent.name / old.name).parent.mkdir(parents=True)
    old.rename(moved)                                                        # the session it came from, on account two
    assert context.sent(private, state, "example-room", b)[1] == str(moved)
    _, _, newer = session(tmp_path, ONE_SESSION, stamp="2026-11-18T10:00:00Z", sid="mid")
    os.utime(moved, (AT, AT))
    os.utime(newer, (AT + 30, AT + 30))
    assert context.sent(private, state, "example-room", b)[1:] == (str(newer), context.Age("2026-11-18T10:00:00Z", "2.1.301", "2.1.301", True))
    os.utime(moved, (AT + 40, AT + 40))
    assert context.sent(private, state, "example-room", b)[1] == str(moved)


def test_a_room_whose_name_holds_this_rooms_name_is_another_room(tmp_path, monkeypatch):
    """The room's own folder is the one project_dir gives for its work folder, whole. A room whose name holds this room's
    name has a folder whose name holds this folder's room too, and its newer transcript is never read as this room's."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    private, state, old = session(tmp_path, ONE_SESSION, sid="old")
    _, _, copy = session(tmp_path, [("user", "2.1.301"), ("assistant", "2.1.301")], sid="copy")
    os.utime(old, (AT, AT))
    os.utime(copy, (AT + 60, AT + 60))
    bind(state, "example-room", copy)
    for i, name in enumerate(("example-room-annex", "an-example-room")):
        other = session(tmp_path, ONE_SESSION, stamp="2026-11-20T10:00:00Z", room=name, sid=f"n{i}")[2]
        os.utime(other, (AT + 120 + i, AT + 120 + i))                        # newer than both of this room's
    assert context.earlier(private, state, "example-room") == [copy, old]
    assert context.sent(private, state, "example-room", budgets())[1] == str(old)


def test_an_uncapped_installs_stale_room_past_the_total_says_stale_on_its_plain_line(tmp_path, monkeypatch):
    """The line an uncapped install prints for a room past the total is plain and no finding, and a stale room's keeps the
    word: it is the line such an install reads every morning."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    private, state, t = session(tmp_path, [*ONE_SESSION, ("user", "2.1.316")])
    bind(state, "example-room", t)
    (private / "yerkd.toml").write_text('[memory]\ntimezone = "America/Toronto"\n[limits]\nuncapped = true\n')
    rows = [json.loads(x) for x in t.read_text().splitlines()]
    rows[1]["shape"]["tools"] = [entry("Bash", 200000)]                      # far past the total
    t.write_text("".join(json.dumps(r) + "\n" for r in rows))
    from yerk_ai import morning, words
    from yerk_ai.accounts import Cooldowns, load_accounts
    from yerk_ai.ledger import Ledger
    lines, stamp = morning.build(private, state, load_accounts(private / "accounts.toml"), Cooldowns(state / "cooldowns.json"),
                                 Ledger(state / "ledger.sqlite"), {"started": 0, "units": []}, NOW.timestamp())
    size, total = context.start_size(morning.sizes(private, state)["example-room"]), budgets()["session_start"]["total"]
    assert size > total
    want = words.named(f"{words.PLAIN} {words.PAST_UNCAPPED}{words.STALE_MARK}", "example-room", size=size)
    assert want in lines and want.endswith(f": {size:,}, uncapped, stale") and want.startswith(f"{words.PLAIN} example-r")
    assert not [k for k in stamp["findings"] if k.startswith("over ")]


def test_a_room_that_never_ran_counts_a_plug_ins_line_only_for_a_server_it_has(tmp_path, monkeypatch):
    """No transcript anywhere: each part at its line, but a plug-in's (`mcp__...`) only for a room whose configuration gives
    it that server (mcp_server.room_servers, as its --mcp-config names them); 0 for one that has none."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    private, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    state.mkdir()
    (rt := private / "rooms.toml").write_text(rt.read_text() + '\n[rooms.example-quiet.mcp.hands]\ncommand = "hands-server"\n')
    b = budgets()
    cc = b["session_start"]["claude_code"]
    has, lacks = (context.sent(private, state, r, b) for r in ("example-quiet", "example-room"))
    assert has == ({**cc, "mcp__web-ladder__web_image": 0}, "", context.Age())
    assert lacks == ({**cc, "mcp__hands__": 0, "mcp__web-ladder__web_image": 0}, "", context.Age())
    assert has[0]["mcp__hands__"] == cc["mcp__hands__"] > 0 and lacks[0]["builtin_tools"] == cc["builtin_tools"]


def mapped(private, state, *more):
    """`yerk map example-room`'s whole output."""
    from io import StringIO
    import contextlib as cl
    out = StringIO()
    with cl.redirect_stdout(out):
        cli.main(["map", "example-room", "--private", str(private), "--state", str(state), *more])
    return out.getvalue()


def test_the_wire_names_each_part_the_session_was_given_at_another_size_and_the_map_says_the_day_its_start_was_built(tmp_path, monkeypatch):
    """map-reads-what-a-room-sends: `--wire` said "`yerk map` builds N now" against the file as sent and named no part. A start
    kept since keeps each part's size; the wire names each that differs from the map's build with both numbers, and the map
    says the day the text was built, which a resumed or copied session keeps, so its pack holds nothing filed since."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    private, state, t = session(tmp_path, ONE_SESSION)
    bind(state, "example-room", t)
    b, conf = budgets(), rooms(private)["example-room"]
    pack, due = context.packs(private, state, "example-room")       # an old start: the six parts and the pack, as one held it
    parts = [*context.session_start(private, conf, b, memory.settings(private, state).root / memory.RULES, "example-room"),
             context.first_pack(private, conf, b, pack, due)]
    now = {p.name: p.size for p in parts}
    (starts := state / "rooms" / "example-room" / "starts").mkdir(parents=True)
    (starts / "s1.md").write_text(context.appended_file(parts))
    (starts / "s1.json").write_text(json.dumps({"rules": "", "built": AT, "sizes": {**now, "recall_pack": now["recall_pack"] + 500}}))
    out = mapped(private, state, "--wire")
    line = "Start text built Mon 2026-11-16; a resumed or copied session keeps that text, so its recall pack holds nothing filed since."
    assert out.splitlines().count(line) == 1 and line.startswith("Start text built") and line.endswith("holds nothing filed since.")
    named = [x for x in out.splitlines() if x.startswith("    ") and "`yerk map` builds" in x]
    assert named == [f"    {'recall_pack':<32}{now['recall_pack'] + 500:>9,}{'':>9}  `yerk map` builds {now['recall_pack']:,} now"]
    assert not re.search(r"^  system prompt: Yerk AI's file .*`yerk map` builds", out, re.M) and "as sent, not known" not in out
    (starts / "s1.json").write_text(json.dumps({"rules": ""}))       # a start kept before built and sizes
    grown = [p.text + ("\n- an example line the start held" if p.name == "persona" else "") for p in parts]
    (starts / "s1.md").write_text(context.SEP.join(x for x in grown if x) + "\n")
    (starts / "s0.md").write_text((starts / "s1.md").read_text())      # an older kept file holding the same text
    (starts / "s9.md").write_text("another text\n")
    os.utime(starts / "s0.md", (AT - 3 * 86400, AT - 3 * 86400))
    os.utime(starts / "s9.md", (AT - 9 * 86400, AT - 9 * 86400))
    out = mapped(private, state, "--wire")
    assert "Start text built on or before Fri 2026-11-13; a resumed or copied session keeps that text" in out
    named = [x for x in out.splitlines() if x.startswith("    ") and "`yerk map` builds" in x]
    extra = context.chars("\n- an example line the start held")
    assert named == [f"    {'persona':<32}{now['persona'] + extra:>9,}{'':>9}  `yerk map` builds {now['persona']:,} now"]
    empty = [p.name for p in parts if not p.text]
    assert [x for x in out.splitlines() if "as sent, not known" in x] == (
        [f"    {'as sent, not known':<32}{'':>9}{'':>9}  {', '.join(empty)}"] if empty else [])
    assert "Start text built" in mapped(private, state)                 # without --wire too, the one line
    (state / "sessions.json").unlink()
    assert "Start text built" not in mapped(private, state)             # no bound session: no kept start to read


def test_the_wire_shows_a_new_starts_kept_pack_beside_the_pack_built_now_and_reads_an_old_start_as_before(tmp_path, monkeypatch):
    """A session on a start without a pack (its .json's sizes without the pack's key): `--wire` has a row of its own for the
    pack its first message carried, its kept size beside the pack `yerk map` builds now, and the start's parts hold no pack.
    An old start (sizes with the pack's key) has no such row: its pack is read in the start as before (sent_parts)."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    private, state, t = session(tmp_path, ONE_SESSION)
    bind(state, "example-room", t)
    b, conf = budgets(), rooms(private)["example-room"]
    pack, due = context.packs(private, state, "example-room")
    start = context.session_start(private, conf, b, memory.settings(private, state).root / memory.RULES, "example-room")
    first = context.first_pack(private, conf, b, pack, due)
    now = {p.name: p.size for p in start}
    (starts := state / "rooms" / "example-room" / "starts").mkdir(parents=True)
    (starts / "s1.md").write_text(context.appended_file(start))
    (starts / "s1.json").write_text(json.dumps({"rules": "", "built": AT, "sizes": now}))
    (starts / "s1.pack").write_text(kept := "[recall pack] Filed items, newest first:\n- the line its first message carried")
    out = mapped(private, state, "--wire")
    rows = [x for x in out.splitlines() if "first message's recall pack" in x]
    name = "first message's recall pack"
    assert rows == [f"  {name:<34}{context.chars(kept):>9,}{b[context.FIRST][context.PACK]:>9,}  `yerk map` builds {first.size:,} now"]
    assert not [x for x in out.splitlines() if x.startswith("    ") and "`yerk map` builds" in x]   # its six parts as built
    (starts / "s1.md").write_text(context.appended_file([*start, first]))     # an old start: the six parts and the pack
    (starts / "s1.json").write_text(json.dumps({"rules": "", "built": AT, "sizes": {**now, "recall_pack": first.size + 500}}))
    out = mapped(private, state, "--wire")
    assert not [x for x in out.splitlines() if "first message's recall pack" in x]
    named = [x for x in out.splitlines() if x.startswith("    ") and "`yerk map` builds" in x]
    assert named == [f"    {'recall_pack':<32}{first.size + 500:>9,}{'':>9}  `yerk map` builds {first.size:,} now"]


def filed(name, body):
    """A file's part as a start holds it: its text under the path it came from (context.cited)."""
    return context.cited(Path(f"/layer/{name}"), body)


def split(now, *texts):
    """context.sent_parts for a start kept before its sizes were, holding `texts` in order."""
    return context.sent_parts({"text": context.SEP.join(texts) + "\n", "sizes": None}, now)


def test_a_start_kept_in_another_minute_or_before_the_dated_block_is_split_where_its_pack_opens():
    """The live proof of map-reads-what-a-room-sends (2026-11-30): a start kept before its sizes were was split at the first
    line each part has now. The recall pack's first line now is its dated block's, which holds the minute it was built and is
    newer than those starts, so no kept pack was ever found and the part before it was given the pack's characters: a room's
    rules read at five times their size, its pack as not known. The pack is found by the tag its dated block or its filed
    items open with or by a file it cites now, whichever comes first and whatever the pack holds now; and a file in a kept
    pack is the pack's."""
    P, S, c = context.Part, context.SEP, context.chars
    pack, loops = "[recall pack] Room example-room, the last 14 days, newest first.\n- a filed line", filed("open-loops.md", "- an open line")
    now = [P("mechanics", "# Example mechanics\nhow it runs", 0, 0), P("persona", filed("persona.md", "who\n\nhow it sounds"), 0, 0),
           P("pinned_memory", "", 0, 0), P("rules", filed("rules.md", "- a rule"), 0, 0),
           P("recall_pack", S.join(["[due] Dated items on file as of 2026-11-30 14:35, overdue first.\n- a dated line", pack, loops]), 0, 0)]
    then = ["# Example mechanics\nhow it ran", filed("persona.md", "who"), filed("rules.md", "- a rule\n- one since retired")]
    known = {"mechanics": c(then[0]), "persona": c(then[1]), "pinned_memory": None, "rules": c(then[2])}
    older = S.join([pack + "\n- an older line", loops])                                         # from before the dated block
    dated = S.join(["[due] Dated items on file as of 2026-11-26 09:12, overdue first.\n- due then", older])      # another minute's
    cited = S.join([pack, filed("loops-then.md", "- a file the pack cites no more")])           # still the pack's: it is the last part
    for held in (older, dated, cited, loops):                                                   # the last: a pack that held its one file
        assert split(now, *then, held) == {**known, "recall_pack": c(held)}
    quiet = [*now[:4], P("recall_pack", S.join(["[due] As of 2026-11-30 14:35: nothing overdue or due.", loops]), 0, 0)]     # no filed items now
    assert split(quiet, *then, older) == {**known, "recall_pack": c(older)}


def test_a_kept_part_that_may_hold_another_parts_characters_is_not_known():
    """The same proof's other half: a size is given only for a part whose stretch is its own. A part with text now that the
    kept text does not hold by its first line (a file since moved, a pack under words with no tag) is not known, and neither
    is the part found before it, which runs over it; a part with no text now that the start did hold (a pinned file since
    emptied) is seen by its head, a file's that is none of the part's before it; a block of the part's own that opens like a
    file's head is its own; and a file's part is never found by a block inside it."""
    P, c = context.Part, context.chars
    pack = "[recall pack] Room example-room.\n- a filed line"
    words = "who\n\n[voice] how it sounds\n\n[from the owner] a line of theirs"
    now = [P("mechanics", "# Example mechanics", 0, 0), P("persona", filed("persona.md", words), 0, 0),
           P("pinned_memory", "", 0, 0), P("rules", filed("rules.md", "- a rule"), 0, 0), P("recall_pack", pack, 0, 0)]
    m, p, r = now[0].text, now[1].text, now[3].text
    known = {"mechanics": c(m), "persona": c(p), "pinned_memory": None, "rules": c(r), "recall_pack": c(pack)}
    assert split(now, m, p, r, pack) == known                                                    # the same text: every part its own
    assert split(now, m, p, filed("old-rules.md", "- a rule"), pack) == {**known, "persona": None, "rules": None}     # a file since moved
    assert split(now, m, p, r, "Filed items, newest first:\n- a filed line") == {**known, "rules": None, "recall_pack": None}
    assert split(now, m, p, filed("pinned.md", "- pinned then"), r, pack) == {**known, "persona": None}                # held then, empty now
    assert split(now, m, filed("old-persona.md", words), r, pack) == {**known, "mechanics": None, "persona": None}


def test_the_wire_view_splits_the_prompt_where_that_starts_file_began_and_leaves_the_first_message_out_of_the_total(tmp_path):
    """The audit (2026-10-24): `yerk map --wire` took today's file from a prompt recorded at the room's last start, so
    Claude Code's own prompt read -6,401 in a room whose layer had changed since, and its total added the first message's
    blocks, which no line names."""
    _, _, t = room_sent(tmp_path, {"Read": 2000}, file="# Yerk AI mechanics\n" + "f" * 99)
    out = context.render_wire("example-room", context.wire(t), 5000, budgets())
    assert re.search(rf"^  system prompt: Claude Code's own +{LIVE_PROMPT:,} ", out, re.M)
    assert re.search(r"^  system prompt: Yerk AI's file +119 +`yerk map` builds 5,000 now$", out, re.M)
    assert re.search(rf"^  total +{LIVE_PROMPT + 119 + 2000:,} ", out, re.M)


# The largest room rulebook, the room's own text only since PR 47, across the six rooms: the work room's, read as session
# start builds it (13,518 before a hand edit took two blocks out of it).
LIVE_RULEBOOK = 12696


def test_the_rulebook_line_keeps_about_1000_over_the_largest_room_text_and_what_it_freed_went_to_the_rules(tmp_path):
    """Once the rules file left the rulebook, its line held 12,000 for a room text of 6,019 at the most. It keeps about
    1,000 over that now and every character it freed went to `rules`: a rulebook of that size and a rules file of about
    11,000 both go out whole, where `rules` at 6,886 trimmed that file, the total holding at 80,000 (decision 12). On
    2026-10-21 the taste rules took the largest room text to 9,860: the line followed it, `rules` kept its 11,886, and the
    total rose by the rulebook's 3,850 and room_voice's 500 to 84,350; on 2026-10-22 by the mechanics' 200 (the voice_note
    line) to 84,550, then by the mechanics' 200 again (the paste line) to 84,750. That day both line-per-rule parts were
    found cut from the middle at every start since Oct 21: the work room's rulebook (13,518, then 12,696) went to 14,000,
    about 10% over it, `rules` to 12,500 for the shared file's 12,298, and the total rose by the 3,764 to 88,514; the
    doctor's fit check reads red the day a part passes its line. On 2026-10-23 the mechanics' 200 (the web_image line)
    took it to 88,714, and the mechanics' 200 again (the X-links line) to 88,914. Later that day two rules sat held in
    rules-overflow.md with the shared file at 12,923 against 12,500 and curate proposing nothing to cut, so a lesson from
    two misses in one morning loaded in no room: `rules` to 15,000 and the total by the same 2,500 to 94,514; within hours four were held, so 16,000 and 95,514.
    Then the place line (200, location) took it to 95,714, and missing-ability's `need` tool (700) and its mechanics line
    (200) to 96,614, and the web plug-in's research pair (1,716, no part could pay) to 98,330. On 2026-10-24 Claude Code's
    parts read as sent (the hands plug-in, web_image, a person's room's Edit and Write: 9,763, no part could pay) to 108,093.
    On 2026-10-26 Yerk AI's tools, grown by the `worker` tool's `effort` field to 11,871 as sent (166, tools-line, no part
    could pay), to 108,259. On 2026-10-28 the `render` tool (900) and its mechanics line (200), no part could pay, to 109,359;
    then the `watch` tool (1,300) and its mechanics line (300), no part could pay, to 110,959; then the hands line (343, need 27) to 111,302;
    then the note line (300, note-to-self) to 111,602; then the keep line (200, retention-keep) to 111,802; then the `watch`
    tool's captions sentence (300) and the watch line's clause (200), no part could pay, to 112,302 (need-2026-10-31-27); then
    the `text` tool (700), no part could pay, to 113,002 (need-2026-10-24-1); then the code line (300, its checkout's path
    in it), no part could pay, to 113,302 (need-2026-10-25-21); then `remember`'s `triggers` (300), no part could pay, to
    113,602 (need-2026-10-25-22); then the `delete` tool (600), no part could pay, to 114,202 (need-2026-10-25-23); then the
    `reverse_image_search` tool (900), no part could pay, to 115,102 (need-2026-10-26-22); then the `github_state` tool
    (800), no part could pay, to 115,902 (need-2026-10-27-23); then the `watch` tool's `path` (300), no part could pay, to
    116,202 (need-2026-10-24-22); then the hands line (438, the browser's `upload`), no part could pay, to 116,640
    (need-2026-11-01-31); then the hands line (221, the browser's `shot`), no part could pay, to 116,861
    (need-2026-10-28-28); then the `watch` tool's sentence on a Discord message's link (200), no part could pay, to
    117,061 (need-2026-10-30-25); then the hands line (44, the mail read's links), no part could pay, to 117,105
    (need-2026-11-01-33); then the `page` tool (1,450), no part could pay, to 118,555 (need-2026-11-03-43); then its `open`
    and `off` (250), no part could pay, to 118,805 (need-2026-11-03-44); then its words for the scoreboard (100), no part
    could pay, to 118,905 (need-2026-11-03-46); then its `where`, an open on the Mac (100), no part could pay, to
    119,005 (need-2026-11-03-49); then the `render` tool's sentence on a .tex (200), no part could pay, to 119,205
    (need-2026-11-04-47); then the fold line's clause (200, a message arriving mid-turn answered by name), no part could
    pay, to 119,405 (fold-named-2026-11-04); then the `texts` tool (1,000, the owner's recent texts read from the Mac and
    kept as a copy on the box), no part could pay, to 120,405 (need-2026-11-04-53); then the `email` tool (1,000, an email
    in the owner's name from their own Gmail with the room's files attached), no part could pay, to 121,405 (need-2026-11-05-59);
    then the `page` tool's clauses on the talk in the program (200 with main folded in), no part could pay, to 121,605
    (need-2026-11-04-51); then the `attachments` tool (800, the files an earlier Discord message carries saved again to the
    room's inbox), no part could pay, to 122,405 (need-2026-11-06-69); then `remember`'s `older` (400) and the filing
    line's new text with four wording-only rewrites on the mechanics (600), no part could pay, to 123,405
    (rule-filing-check-2026-11-06); then the hands line (398, the browser's open of a mail's link by its number), no part
    could pay, to 123,803 (need-2026-11-07-74); then the `zoom` tool (1,100) and its mechanics line (400), no part could
    pay, to 125,303 (zoom-2026-11-09); then the hands line (145, the browser's `type`), no part could pay, to 125,448
    (need-2026-11-09-75); then the mechanics in Claude Fable 5.2's words (1,300), no part could pay, to 126,748
    (fable-5-2); then the `worker` tool's clause on a NO_REPLY end (100) and `remember`'s growth on main 47d8d58 (700),
    no part could pay, to 127,548 (need-2026-11-09-77); then the hands line (905, the browser's `keep` and the plug-in
    main's merged type), no part could pay, to 128,453 on main's 127,548 (need-2026-11-09-76), then by the 218 of keep
    by url, to 128,671 on main's 127,548 (its cold read); then the `schedule` tool's `effort` and `model` (300), no part
    could pay, to 128,971 (need-2026-11-09-79); then the `texts` tool's clause on `blank` (100), no part could pay, to
    129,071 (need-2026-11-09-83); then the `page` tool's `chat`, the live page's chat closed or opened by the room (100),
    no part could pay, to 129,171 (need-2026-11-09-81); then its `screen`, the PC monitor the owner names, the page
    maximized there and said painted only once it is (300), no part could pay, to 129,471 (need-2026-11-10-82); then the
    `worker` tool's `addons`, the room's own add-on tools a worker gets too (300), no part could pay, to 129,771
    (need-2026-11-10-83); then the hands line (300, the mail tool's `attachment`, a file a mail carries saved for the room
    to read), no other line lowered, to 130,071 (need-2026-11-11-85); then the other entries' line (152, web_fetch's
    sentence on a PDF or a Word file at a link), no other line lowered, to 130,223 (need-2026-11-11-87); then Yerk AI's
    tools' line (550, the report room's `texting` tool), no part could pay, to 130,773 (texting-2); then Yerk AI's tools'
    line (750, the `show` tool, a file of the room's folders opened on the PC's screen), no part could pay, to
    131,523 (need-2026-11-13-91); then Yerk AI's tools' line (400, the `schedule` tool's `addons` and the words on what a
    worker has), no part could pay, to 131,923 (worker-room-tools); then the hands line (339, the browser's `video`, an
    Instagram post's own video read signed in for watch), no other line lowered, to 132,362 on main's 132,023 (need-2026-11-18-111);
    then Yerk AI's tools' line (200, the `worker` and `schedule` tools' words on recall and read_memory where the install
    gives workers them), no part could pay, to 132,562 (worker-preamble-tools); then the mechanics (100, the code line's
    clause on a worker's own folder, open to an owner room's Read and Grep), no part could pay, to 132,662
    (need-2026-11-19-123); then the mechanics' docs line saying where the fetched docs and the doctor's findings are and who
    reads them how (200), no part could pay, to 132,862 (need-2026-11-19-124); then Yerk AI's tools' line (700, the
    `people` tool, a person who wrote in the room's channel answered there on the owner's own words), no part could pay,
    to 133,562 (need-2026-11-19-126); then the hands line (146, the browser's `type` with a saved login), no other line
    lowered, to 133,708 (need-2026-11-20-127); then Yerk AI's tools' line (100, the `seen` tool's clause: a password, a
    passphrase, a key or a token a picture shows written [left out]), no part could pay, to 133,808
    (logins-notes-doctor-2026-11-20); then the hands line (337, the browser's `scroll` and click's and scroll's `nth`), no
    other line lowered, to 134,145 (need-2026-11-21-133); then the hands line again (17, set to what the rooms send), no
    other line lowered, to 134,162 (hands-line-2026-11-22); then the other entries' line (200, web_fetch's sentence on an
    ÖBB ticket shop link), no other line lowered, to 134,362 (need-2026-11-22-136); then Yerk AI's tools' line (200, the
    `schedule` tool's "tell" and `wakes`, a watch), no part could pay, to 134,562 (watch-jobs-2026-11-23); then Yerk AI's
    tools' line (50, the `schedule` tool's `stop`), no part could pay, to 134,612 (jobs-care-2026-11-23); then Yerk AI's
    tools' line (463, the `remember` tool's `due` and `owes`), no part could pay, to 135,075 (due-view-2026-11-25); then Yerk AI's
    tools' line (395, the `recall` tool's `since` and `until`), no part could pay, to 135,470 (recall-by-day-2026-11-25); then Yerk AI's
    tools' line (140, the `recall` tool's twelve hits), no part could pay, to 135,610 (twelve-hits-2026-11-25); then Yerk AI's
    tools' line (285, the `remember` tool's `until`), no part could pay, to 135,895 (end-date-2026-11-25); then the other entries'
    line (133, web_research's clause on its kept answer and web_research_result's sentence on the list), no other line lowered,
    to 136,028 (research-answers-2026-11-26), then 466 more on that line, set from what a live room sends, to 136,494; then Yerk AI's
    tools' line (430, the `remember` tool's words on when to reach for `due`), no part could pay, to 136,924 (due-words-2026-11-26); then
    Yerk AI's tools' line (294, the `recall` tool's sentence on what a range past today returns), no part could pay, to 137,218
    (due-by-day-2026-11-26); then Yerk AI's tools' line (426, the `remember` tool's words on a due's day and time in the line), no
    part could pay, to 137,644 (due-in-words-2026-11-27); then the hands line (720, the browser entry's `hold` and `release` as a
    room sends them), no part could pay, to 138,364 (tab-hold-2026-11-27); then the hands line (949, the browser entry's `pay` as a
    room sends it), no part could pay, to 139,313 (need-2026-11-29-140); then the mechanics line (100, the docs line's
    `docs/yerk/`, Yerk's own docs for every room), no part could pay, to 139,413 (need-2026-11-29-141); then the hands line
    (1,102, the plug-in's sixth tool, `applied`, as a room sends it), no part could pay, to 140,515 (need-2026-11-30-144); then
    Yerk AI's tools (216, remember's sentence on `older`), no part could pay, to 140,731 (summary-lines-on-filing-2026-11-30); then
    the pack's 6,000 off the start, to 134,731 (pack-rides-the-first-message-2026-12-01); then Yerk AI's tools (121, the `text`
    tool's words on a group chat the owner already has), no part could pay, to 134,852 (need-2026-12-02-145); then Yerk AI's
    tools (232, remember's sentence on a line with an hour), no other line lowered, to 135,084 (an-hour-is-over-with-its-day-2026-12-02);
    then Yerk AI's tools (299, the `schedule` tool's sentence on a web watch), no other line lowered, to 135,383
    (a-watch-asks-the-web-2026-12-03); then Yerk AI's tools (367, the `schedule` tool's sentence on a mail watch), no other line
    lowered, to 135,750 (a-mail-watch-2026-12-04); then Yerk AI's tools (676, the `unsend` tool's entry), no other line lowered,
    to 136,426 (need-2026-12-04-147); then Yerk AI's tools (533, the `remember` tool's `event` and its sentence), no other line
    lowered, to 136,959 (an-event-is-over-with-its-day-2026-12-05); then Yerk AI's tools (1,048, the `transcripts`
    tool's entry), no other line lowered, to 138,007 (need-2026-12-05-149); then Yerk AI's tools (948, the `saved` tool's entry), no
    other line lowered, to 138,955 (a-saved-secret-to-its-owner-2026-12-05); then Yerk AI's tools (84, the `saved` tool's
    description: a button in the room, never a direct message), no other line lowered, to 139,039 (the same branch); then the
    mechanics line (100, the code line's clause on a plug-in's checkout), no part could pay, to 139,139 (need-2026-12-06-152); then
    Yerk AI's tools (1,119, the `logins` tool's entry), no other line lowered, to 140,258 (need-2026-12-05-151); then the hands
    line (259, the browser entry's `download` as a room's JSON spaces it), no other line lowered, to 142,659 (need-2026-12-08-161);
    then Yerk AI's tools (630, the `setup` tool's entry), no other line lowered, to 143,289 (setup-menu-2026-12-08); then the
    mechanics line (200, the line on another room's work files), no part could pay, to 143,489 (need-2026-12-09-165); then the
    other entries' line (220, web_browser's `hand` and `take`), no other line lowered, to 143,709 (need-2026-12-09-169); then
    Yerk AI's tools (99, the `logins` tool's sentence on a person's own /login), no other line lowered, to 143,808
    (need-2026-12-09-166); then Yerk AI's tools (1,078, the `new_room` tool's entry), no other line lowered, to 144,567 on
    143,489 (need-2026-12-09-170);
    then Yerk AI's tools (19, that entry measured again on the third fix, 1,097), no other line lowered, to 144,586 on it
    (need-2026-12-09-170); with both, main folded in, 144,806; with need-2026-12-09-166's 99 folded over it, 144,905;
    then (need-2026-12-09-167) Yerk AI's `usage` tool (796 as a room's JSON spaces its entry), 145,701; and its entry in new
    words on the fix (769), 145,674; then (need-2026-12-10-175) Yerk AI's `codes` tool (826 as a room's JSON spaces its
    entry), 146,500; then (need-2026-12-11-179) Yerk AI's `ask` tool (729 as a room's JSON spaces its entry), 147,229; then
    (need-2026-12-12-186) the `people` tool's `site` and `room` (339 as a room's JSON spaces its entry), 147,568; then
    (need-2026-12-12-181, folded over it) the hands line (141, the browser entry's pay clause on the store's own control
    for another card, as a room's JSON spaces it), no other line lowered, 147,709; then
    (need-2026-12-12-184, folded over both) the `worker` and `schedule` tools' words on `room` (199 as a room's JSON spaces
    them), 147,908; then (its fix) those words' "that is not sealed" (54), 147,962; then (need-2026-12-12-188, folded over it) Yerk AI's `form_file` tool (619 as a
    room's JSON spaces its entry), 148,581; then (need-2026-12-12-185, folded over need-2026-12-12-188) the hands line (1,124,
    the desktop entry's Mac side and the mac entry's clause on it as a room sends them), no other line lowered, 149,705; then
    (its fix) the hands line (65, the desktop entry's window words on the match and on typing), no other line lowered,
    149,770; then (need-2026-12-13-192) Yerk AI's tools (280, the `schedule` tool's `standing` and `said` as a room's JSON
    spaces its entry), no other line lowered, 150,050; then (need-2026-12-13-193, folded
    over need-2026-12-13-192) the hands line (549, the browser entry's `fetch` as a room's JSON spaces it), no other line
    lowered, 150,599; then (need-2026-12-13-194, folded over need-2026-12-13-193) `ask`'s words on a room that watches no
    channel (118), no other line lowered, 150,717; then (need-2026-12-13-195, folded over need-2026-12-13-194) Yerk AI's
    tools (262, the `new_room` tool's `standing` and its words asked for no more as a room's JSON spaces its entry), no
    other line lowered, 150,979; then (need-2026-12-14-201) Yerk AI's tools (835, the `turn_down` tool's entry), no other
    line lowered, 151,814; then (pictures-lend-2026-12-14) Yerk AI's tools (1,002, the `picture` tool's entry as a room's
    JSON spaces it), no other line lowered, 152,816."""
    s = budgets()["session_start"]
    assert 900 <= s["appended"]["rulebook"] - LIVE_RULEBOOK <= 1400 and s["appended"]["rules"] == 16000
    assert sum(s["claude_code"].values()) + sum(s["appended"].values()) == s["total"]
    private = tmp_path / "private"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (private / "rulebook.md").write_text("r" * (LIVE_RULEBOOK - 1) + "\n")
    (private / "memory" / memory.RULES).write_text("".join(f"- job {i}: " + "x" * 100 + "\n" for i in range(100)))
    bad, start = build(private, "example-room", tmp_path / "state")
    part = {p.name: p for p in start}
    assert bad == [] and part["rules"].raw > 11000 and "[...trimmed" not in context.appended_file(start)


def test_the_mechanics_say_when_work_goes_to_a_worker_inside_their_budget():
    """Seen live: a 36-step job ran 15 minutes inside a room's own turn; knowing `worker` exists is not knowing
    when to use it."""
    text = context.MECHANICS.read_text().strip()
    line = next(x for x in text.splitlines() if "`worker`" in x)
    assert "five minutes" in line and "one line now" in line
    assert context.chars(text) < budgets()["session_start"]["appended"]["mechanics"]


def test_the_mechanics_say_when_to_use_the_place_unasked_in_one_line_inside_their_budget():
    """The place line is used unasked where it bears: a line used only when asked went unused."""
    text = context.MECHANICS.read_text().strip()
    lines = [x for x in text.splitlines() if "`[place]`" in x]
    assert len(lines) == 1 and all(w in lines[0] for w in ("unasked", "gym", "log the session", "work", "commute", "moving", "short"))
    assert context.chars(text) < budgets()["session_start"]["appended"]["mechanics"]


def test_the_mechanics_say_a_message_arriving_mid_turn_is_answered_by_name_in_one_line_inside_their_budget():
    """Seen live: a number fixed 0.8 s after the question it corrected folded into that turn, and the one reply
    covering both never said it; the fold's line ahead of such a message is explained here, once."""
    text = context.MECHANICS.read_text().strip()
    lines = [x for x in text.splitlines() if "mid-turn" in x]
    assert len(lines) == 1 and all(w in lines[0] for w in ("marked as sent while you were answering", "this same reply", "name the message",
                                                           "a correction replaces the question", "its sender sees it reached you"))
    assert context.chars(text.replace(context.CODE, "x" * 129)) <= budgets()["session_start"]["appended"]["mechanics"]


def test_declared_parts_fit_the_declared_total():
    s = budgets()["session_start"]
    assert sum(s["claude_code"].values()) + sum(s["appended"].values()) <= s["total"]
    pm = budgets()["per_message"]
    assert sum(pm["parts"].values()) <= pm["typical"] <= pm["cap"]
    assert sum(pm["parts"].values()) + sum(pm["on_hit"].values()) <= pm["cap"]     # a message with every hit


def test_characters_are_counted_as_claude_code_counts_them():
    assert context.chars("ab") == 2 and context.chars("a\U0001F600") == 3


def test_trim_leaves_short_text_alone():
    assert truncate("short", "x", 100) == ("short", 0)


def test_clock_line_has_weekday_zone_and_gap():
    line = clock_line(NOW, NOW - timedelta(hours=2, minutes=5))
    assert line == "[clock] Wednesday 2026-01-07 12:00 UTC, 2h 5m since the previous human message"
