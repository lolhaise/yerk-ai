"""Checks that a line filed with an hour and no `owes` (a meeting, a booking) is over once the install's day it was on has ended: `listed`
says so beside `overdue` (due.over, the one rule), and the part a room starts with neither shows it nor counts it. A line filed by its day
alone, and any line with `owes`, is never over: it stays overdue until its outcome is filed, as before. `yerk due` lists an over line
under a head of its own, and a `recall` range past today still returns it. Every name, line and day is made up; every clock is stopped
but `yerk due`'s, which reads the day it runs on, as its own tests do."""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from test_cli import due_layer, due_said
from test_pack_fit import on, owed
from test_recall import NOW, day, tree
from test_recall_due import ROOM, ask, dated, yerkd
from test_recall_due import NOW as WEST_NOW, on as west_on
from yerk_ai import due

UTC = timezone.utc
CITE = "(memory/facts/example-owed.md:{})"
OWES = "Example Roofers"
HEAD = due.HEAD.format(at="2026-01-20 15:00", days=7)


# D1: due.over, the one rule, read off the line's own form
@pytest.mark.parametrize("mark, at, overdue, over", [
    (f"{on(-1)}T10:00", NOW, True, True),                                        # an hour, no `owes`, yesterday: over
    (f"{on(-1)}T10:00", NOW - timedelta(days=1), True, False),                   # the same line on its own day, its minute past
    (f"{on(0)}T14:59", NOW, True, False),                                        # today, one minute after its time
    (f"{on(0)}T14:59", datetime(2026, 1, 20, 23, 59, tzinfo=UTC), True, False),  # its day's last minute
    (f"{on(0)}T14:59", datetime(2026, 1, 21, 0, 0, tzinfo=UTC), True, True),     # the next day's first
    (f"{on(0)}T15:01", NOW, False, False),                                       # today, before its time
    (f"{on(-1)}T10:00 owes {OWES}", NOW, True, False),                           # an hour with `owes`, yesterday
    (f"{on(-1)}", NOW, True, False),                                             # a day alone, yesterday
    (f"{on(-1)} owes {OWES}", NOW, True, False),                                 # a day with `owes`, yesterday
    (f"{on(-13)}T10:00", NOW, True, True),                                       # an hour thirteen days past
    (f"{on(-14)}T10:00", NOW, True, True)])                                      # and fourteen, still on the list
def test_a_line_at_an_hour_with_no_owes_is_over_once_its_day_has_ended_and_no_other_line_ever_is(tmp_path, mark, at, overdue, over):
    s = tree(tmp_path)
    items_ = owed(s, f"Example thing | {mark}")
    assert [(x["text"], x["overdue"], x["over"]) for x in due.listed(s, items_, None, at)] == [("Example thing", overdue, over)]
    assert due.over(items_[0], at.astimezone(s.tz).date()) is over


def test_a_line_filed_by_its_day_alone_is_never_over_whatever_clock_time_its_words_hold(tmp_path):
    """The form the tool's words give for a thing still owed after its day: its day in the mark, its hour in the words. The rule reads
    the mark and never the words."""
    s = tree(tmp_path)
    items_ = owed(s, f"Example bid, in by 17:00 | {on(-1)}", f"Example counter opens 9:30, file the form | {on(-2)}",
                  f"Example answer by 12:00 | {on(-1)} owes {OWES}", f"Example meeting | {on(-1)}T17:00")
    assert [(x["text"], x["time"], x["overdue"], x["over"]) for x in due.listed(s, items_, None, NOW)] == [
        ("Example counter opens 9:30, file the form", "", True, False), ("Example bid, in by 17:00", "", True, False),
        ("Example answer by 12:00", "", True, False), ("Example meeting", "17:00", True, True)]
    assert due.part(s, items_, None, 10 ** 6, NOW).split("\n") == [
        HEAD, f"- {on(-2)}: Example counter opens 9:30, file the form {CITE.format(4)}", f"- {on(-1)}: Example bid, in by 17:00 {CITE.format(3)}",
        f"- {on(-1)}, waiting on Example Roofers: Example answer by 12:00 {CITE.format(5)}"]


def test_an_over_line_keeps_its_fourteen_days_on_the_list_and_leaves_it_on_the_fifteenth_as_every_dated_line_does(tmp_path):
    s = tree(tmp_path)
    items_ = owed(s, f"Fourteen days past | {on(-14)}T10:00", f"Fifteen days past | {on(-15)}T10:00", f"Thirteen days past | {on(-13)}T10:00")
    assert [x["text"] for x in items_] == ["Fourteen days past", "Thirteen days past"]                  # the list file, as on main
    assert [(x["text"], x["over"]) for x in due.listed(s, items_, None, NOW)] == [("Fourteen days past", True), ("Thirteen days past", True)]
    assert [x["text"] for x in due.listed(s, items_, None, NOW + timedelta(days=1))] == ["Thirteen days past"]   # no rebuild between


def test_the_day_an_hour_is_over_after_is_the_installs_own_never_utcs_or_the_boxs(tmp_path):
    west = replace(tree(tmp_path), tz=ZoneInfo("America/Vancouver"))
    items_ = owed(west, "Example hall | 2026-01-20T10:00")
    at = datetime(2026, 1, 21, 2, 0, tzinfo=UTC)                         # UTC is on the 21st, the install still on the 20th, at 18:00
    assert [(x["text"], x["overdue"], x["over"]) for x in due.listed(west, items_, None, at)] == [("Example hall", True, False)]
    assert due.part(west, items_, None, 10 ** 6, at).split("\n") == [due.HEAD.format(at="2026-01-20 18:00", days=7),
                                                                    f"- 2026-01-20 10:00: Example hall {CITE.format(3)}"]
    east = replace(west, tz=ZoneInfo("Pacific/Kiritimati"))
    at = datetime(2026, 1, 20, 10, 30, tzinfo=UTC)                       # the install is on the 21st, at 00:30; UTC and every other zone not
    assert [(x["text"], x["overdue"], x["over"]) for x in due.listed(east, items_, None, at)] == [("Example hall", True, True)]
    assert due.part(east, items_, None, 10 ** 6, at) == ""


# D2: listed says it, and changes nothing else
FORMS = (f"Day, two days ago | {on(-2)}", f"Day owed, two days ago | {on(-2)} owes {OWES}", f"Day, yesterday | {on(-1)}",
         f"Day owed, yesterday | {on(-1)} owes {OWES}", f"Day, today | {on(0)}", f"Day owed, today | {on(0)} owes {OWES}",
         f"Hour, two days ago | {on(-2)}T09:00", f"Hour owed, two days ago | {on(-2)}T09:30 owes {OWES}", f"Hour, yesterday | {on(-1)}T18:00",
         f"Hour owed, yesterday | {on(-1)}T08:00 owes {OWES}", f"Hour, today, past | {on(0)}T09:00",
         f"Hour owed, today, past | {on(0)}T10:00 owes {OWES}", f"Hour, today, to come | {on(0)}T16:00")


def test_listed_marks_the_over_ones_beside_overdue_in_mains_order_to_the_item(tmp_path):
    s = tree(tmp_path)
    got = due.listed(s, owed(s, *FORMS), None, NOW)
    assert [(x["text"], x["overdue"], x["over"]) for x in got] == [
        ("Day, two days ago", True, False), ("Day owed, two days ago", True, False), ("Hour, two days ago", True, True),
        ("Hour owed, two days ago", True, False), ("Day, yesterday", True, False), ("Day owed, yesterday", True, False),
        ("Hour owed, yesterday", True, False), ("Hour, yesterday", True, True), ("Hour, today, past", True, False),
        ("Hour owed, today, past", True, False), ("Day, today", False, False), ("Day owed, today", False, False),
        ("Hour, today, to come", False, False)]
    assert got == sorted(got, key=lambda x: (not x["overdue"], x["date"], x["time"], x["cite"]))          # main's sort, unchanged
    assert all(x["overdue"] == ((x["date"], x["time"] or "24:00") < (on(0), "15:00")) for x in got)       # main's overdue, unchanged


def test_a_persons_words_in_a_day_log_at_an_hour_on_a_past_day_are_over_exactly_as_a_fact_files_note_is(tmp_path):
    s = tree(tmp_path)
    mark = f"[due {on(-1)}T10:00] [c:private]"
    day(s, 1, [f"- 09:00:00+00:00 example-room#rid said: Dana: \"I will be at the example hall at 10:00 on {on(-1)}\" (from message m-9) "
               f"{mark} [m:m-9.d0a1b2c3d]", f"- 09:00:01+00:00 example-room#rid note: Example hall at 10:00 on {on(-1)} {mark} [m:m-10.d0a1b2c3e]"])
    items_ = owed(s, f"Example hall at 10:00 on {on(-1)} | {on(-1)}T10:00")
    for at, over in ((NOW, True), (NOW - timedelta(days=1), False)):
        assert [(x["role"], x["cite"], x["overdue"], x["over"]) for x in due.listed(s, items_, None, at)] == [
            ("said", f"memory/daily/{on(-1)}.md:3", True, over), ("note", f"memory/daily/{on(-1)}.md:4", True, over),
            ("note", "memory/facts/example-owed.md:3", True, over)], at
    assert due.part(s, items_, None, 10 ** 6, NOW) == ""


# D3: the part neither shows an over line nor counts it
def test_the_part_neither_shows_nor_counts_an_over_line_and_shows_every_other_overdue_one_as_before(tmp_path):
    s = tree(tmp_path)
    items_ = owed(s, f"Example meeting | {on(-1)}T10:00", f"Example booking | {on(-2)}T18:30", f"Example call | {on(0)}T09:00",
                  f"Example answer | {on(-1)}T12:00 owes {OWES}", f"Example form | {on(-1)}", f"Example visit | {on(1)}T11:00",
                  f"Example fee | {on(3)}", f"Example renewal | {on(9)}")
    assert due.part(s, items_, None, 10 ** 6, NOW).split("\n") == [
        HEAD, f"- {on(-1)}: Example form {CITE.format(7)}", f"- {on(-1)} 12:00, waiting on Example Roofers: Example answer {CITE.format(6)}",
        f"- {on(0)} 09:00: Example call {CITE.format(5)}", f"- {on(1)} 11:00: Example visit {CITE.format(8)}", f"- {on(3)}: Example fee {CITE.format(9)}",
        "(1 more open, not shown; `recall` with `since` and `until` lists what is due in a range)"]


def test_twelve_over_lines_and_twelve_coming_ones_give_ten_coming_lines_and_two_more(tmp_path):
    s = tree(tmp_path)
    items_ = owed(s, *(f"Example meeting {i:02d} | {on(-1 - i)}T10:00" for i in range(12)), *(f"Example visit {i:02d} | {on(1 + i % 7)}" for i in range(12)))
    assert due.part(s, items_, None, 10 ** 6, NOW).split("\n") == [
        HEAD, *(f"- {on(1 + i % 7)}: Example visit {i:02d} {CITE.format(15 + i)}" for i in (0, 7, 1, 8, 2, 9, 3, 10, 4, 11)),
        "(2 more open, not shown; `recall` with `since` and `until` lists what is due in a range)"]


FAR_TWO = ("[due] As of 2026-01-20 15:00: nothing overdue or due in the next 7 days; 2 open further out, which `recall` with `since` and "
           "`until` lists by day.")


def test_with_every_near_line_over_the_part_is_the_far_line_counting_the_two_further_out_and_with_every_line_over_none(tmp_path):
    s = tree(tmp_path)
    assert due.part(s, owed(s, f"Example meeting | {on(-1)}T10:00", f"Example booking | {on(-3)}T18:30", f"Example library | {on(8)}",
                            f"Example renewal | {on(40)}"), None, 10 ** 6, NOW) == FAR_TWO
    assert due.part(s, owed(s, f"Example meeting | {on(-1)}T10:00", f"Example booking | {on(-3)}T18:30"), None, 10 ** 6, NOW) == ""


# D4: `yerk due` lists them under a head of their own
OVER_HEAD = "at an hour, on a day now past (no room is shown these):"


def test_yerk_due_lists_an_over_line_under_its_own_head_between_overdue_and_the_coming_days_and_json_marks_it(tmp_path, capsys):
    y, today, where = due_layer(tmp_path)
    before = due_said(capsys, *where)[1]
    d = {n: (today + timedelta(days=n)).isoformat() for n in (-3, -1, 2, 3, 4, 8)}
    assert asyncio.run(y.tool_remember("example-room", f"Owner meeting at 10:00 on {d[-1]}.", "", [], due=f"{d[-1]}T10:00"))["ok"]
    due.Builder(y.memory).refresh(y.memory.scope.files())

    def rows(*flags: str) -> list[str]:
        return [re.sub(r"\(memory/daily/\d{4}-\d\d-\d\d\.md:\d+\)$", "(cite)", x) for x in due_said(capsys, *flags, *where)[1].splitlines()]
    said = ["overdue:", f"- {d[-3]}: Owner item overdue. Due {d[-3]}. (cite)", "at an hour, on a day now past (no room is shown these):",
            f"- {d[-1]} 10:00: Owner meeting at 10:00 on {d[-1]}. (cite)", "due in the next 7 days:",
            f"- {d[2]}, waiting on Dana: Owner item soon. Due {d[2]}. (cite)", f"- {d[3]}: Sealed item soon. Due {d[3]}. (cite)",
            f"- {d[4]}, waiting on Riley: Her item soon. Due {d[4]}. (cite)"]
    assert rows() == [*said, "(1 more open: yerk due --all)"] and OVER_HEAD == said[2]
    assert rows("--room", "example-room") == rows() and rows("--all") == [*said, "later:", f"- {d[8]}: Owner item eight days out. Due {d[8]}. (cite)"]
    assert [x for x in rows() if x not in said[2:4]] == [re.sub(r"\(memory/daily/[^()]+\)$", "(cite)", x) for x in before.splitlines()]
    got = json.loads(due_said(capsys, "--json", *where)[1])
    assert [(x["text"], x["overdue"], x["over"]) for x in got["items"]] == [
        (f"Owner item overdue. Due {d[-3]}.", True, False), (f"Owner meeting at 10:00 on {d[-1]}.", True, True),
        (f"Owner item soon. Due {d[2]}.", False, False), (f"Sealed item soon. Due {d[3]}.", False, False), (f"Her item soon. Due {d[4]}.", False, False)]
    assert got["open"] == 6 and [x["over"] for x in json.loads(due_said(capsys, "--json", "--all", *where)[1])["items"]] == [False, True] + [False] * 4


def test_yerk_due_with_only_over_lines_shows_their_head_alone_and_with_none_prints_no_such_head(tmp_path, capsys):
    y, today, where = due_layer(tmp_path)
    assert OVER_HEAD not in due_said(capsys, "--all", *where)[1]
    met = {"date": (today - timedelta(days=2)).isoformat(), "time": "09:00", "owes": "", "text": "x", "role": "note", "filed": "", "cite": "a.md:1",
           "class": "private", "room": "", "path": str(y.memory.root / "facts" / "a.md"), "raw": "- x"}
    y.memory.due.write_text(json.dumps({"items": [met]}))
    assert due_said(capsys, *where)[:2] == (0, f"{OVER_HEAD}\n- {met['date']} 09:00: x (a.md:1)\n")


# D5: a range a room asks for still returns them
def test_a_range_past_today_still_returns_an_over_line_due_inside_it_which_the_part_leaves_out(tmp_path, monkeypatch):
    y = yerkd(tmp_path, monkeypatch)
    items_ = dated(y, f"Example hall | {west_on(-1)}T10:00", f"Example visit | {west_on(1)}")
    found = ask(y, west_on(-1), west_on(1))
    assert found["due_line"] == ("Due from 2019-03-11 until 2019-03-13, every open dated line this room may read, the soonest first (2). A "
                                 "thing filed with no `due` is not among them.")
    assert found["due"] == ["- 2019-03-11 10:00: Example hall (memory/facts/example-dates.md:3)", "- 2019-03-13: Example visit (memory/facts/example-dates.md:4)"]
    assert due.part(y.memory, items_, y.reader(ROOM), 10 ** 6, WEST_NOW).split("\n") == [
        due.HEAD.format(at="2019-03-12 20:00", days=7), "- 2019-03-13: Example visit (memory/facts/example-dates.md:4)"]


# D6: the tool's words, which tell a room which of the two forms to file
D6 = ("A line with an hour is a thing at that hour: it is over when its day ends and is not shown as overdue after it, so a thing still owed "
      "after its day (a deadline, a step, an answer) is filed by its day alone, its hour in the words.")


def test_the_remember_tool_says_a_line_with_an_hour_is_over_when_its_day_ends_right_after_a_minute_is_never_chosen(tmp_path, monkeypatch):
    from yerk_ai import mcp_server
    y = yerkd(tmp_path, monkeypatch)
    said = " ".join(str(next(t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools()) if t.name == "remember").description).split())
    assert ("A time goes in only when the words give the hour (a meeting's, a booking's): a thing with a day and no hour is filed by its day, "
            "and a minute of your own choosing is never one. " + D6 + " What might happen then (a call someone may make) is not a thing due: "
            "it stays in the line's words.") in said and said.count(D6) == 1


# BUILD 24's papers: the two sentences that still described the due list as it was before an hour could be over
def test_the_open_loops_entry_and_yerk_dues_help_say_the_over_lines_whole():
    import argparse

    from yerk_ai import abilities, cli
    start = [x for x in abilities.manifest()["open-loops"]["how"] if x.startswith("At a session start:")]
    assert start == ["At a session start: the open items the room may recall, less another room's own lines, any line marked do-not-surface "
                     "and any line at an hour with no `owes` whose day has ended, overdue first, then the next 7 days, at most 12 lines of "
                     "the recall pack, the last one saying how many more are open."]
    sub = next(a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction))
    assert {c.dest: str(c.help) for c in sub._choices_actions}["due"] == (
        "what is due: the open items filed with a date that a room may recall (no room: an owner room's view), overdue first, then lines "
        "at an hour on a day now past under a head of their own, then within --days, each with its cite; read-only (exit 2 with no such "
        "room or no list)")
