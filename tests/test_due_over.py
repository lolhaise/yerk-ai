"""Checks that a line filed with an hour and no `owes` (a meeting, a booking), or by its day with the event mark and no `owes` (a day off, a
game: `remember`'s `event`), is over once the install's day it was on has ended: `listed` says so beside `overdue` (due.over, the one rule),
and the part a room starts with neither shows it nor counts it. A line filed by its day alone with no event mark, and any line with `owes`,
is never over: it stays overdue until its outcome is filed, as before. `yerk due` lists an over line under a head of its own, and a
`recall` range past today still returns it. Every name, line and day is made up; every clock is stopped but `yerk due`'s, which reads the
day it runs on, as its own tests do."""
from __future__ import annotations

import asyncio
import json
import logging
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
from test_remember import NOTED, daemon as filer, line_at
from test_remember import dated as filed
from yerk_ai import due, memory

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
    (f"{on(-14)}T10:00", NOW, True, True),                                       # and fourteen, still on the list
    (f"{on(-1)} event", NOW, True, True),                                        # the event mark, no `owes`, the day after its day: over
    (f"{on(-1)} event", NOW - timedelta(days=1), False, False),                  # the same line read on its own day
    (f"{on(0)} event", NOW, False, False),                                       # marked, today
    (f"{on(-1)}T10:00 event", NOW, True, True),                                  # the mark beside an hour adds nothing
    (f"{on(-14)} event", NOW, True, True),                                       # marked, fourteen days past, still on the list
    (f"{on(-1)} event owes {OWES}", NOW, True, False),                           # the mark and `owes` typed by hand: owed, never over
    (f"{on(-1)} owes event", NOW, True, False),                                  # owed by someone named event
    (f"{on(-1)} owes {OWES} event", NOW, True, False)])                          # the word after `owes` is the name's, never the mark
def test_a_line_at_an_hour_or_marked_an_event_with_no_owes_is_over_once_its_day_has_ended_and_no_other_line_ever_is(tmp_path, mark, at, overdue, over):
    s = tree(tmp_path)
    items_ = owed(s, f"Example thing | {mark}")
    assert [(x["text"], x["overdue"], x["over"]) for x in due.listed(s, items_, None, at)] == [("Example thing", overdue, over)]
    assert due.over(items_[0], at.astimezone(s.tz).date()) is over


def test_a_line_filed_by_its_day_alone_with_no_event_mark_is_never_over_whatever_clock_time_its_words_hold(tmp_path):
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
OVER_HEAD = "at an hour or an event, on a day now past (no room is shown these):"


def test_yerk_due_lists_an_over_line_under_its_own_head_between_overdue_and_the_coming_days_and_json_marks_it(tmp_path, capsys):
    y, today, where = due_layer(tmp_path)
    before = due_said(capsys, *where)[1]
    d = {n: (today + timedelta(days=n)).isoformat() for n in (-3, -1, 2, 3, 4, 8)}
    assert asyncio.run(y.tool_remember("example-room", f"Owner meeting at 10:00 on {d[-1]}.", "", [], due=f"{d[-1]}T10:00"))["ok"]
    due.Builder(y.memory).refresh(y.memory.scope.files())

    def rows(*flags: str) -> list[str]:
        return [re.sub(r"\(memory/daily/\d{4}-\d\d-\d\d\.md:\d+\)$", "(cite)", x) for x in due_said(capsys, *flags, *where)[1].splitlines()]
    said = ["overdue:", f"- {d[-3]}: Owner item overdue. Due {d[-3]}. (cite)", "at an hour or an event, on a day now past (no room is shown these):",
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
                     "and any line at an hour or marked an event, with no `owes`, whose day has ended, overdue first, then the next 7 days, at "
                     "most 12 lines of the recall pack, the last one saying how many more are open."]
    date = [x for x in abilities.manifest()["open-loops"]["how"] if x.startswith("The date:")]
    assert date == ["The date: `remember` takes `due` (a day, or a day and a time in the install's zone), `owes` (who owes it to the owner, "
                    "empty when the owner does) and `event` (a thing that takes place on its day, no hour given), kept on the line as a mark "
                    "after its words and source, before its class and id."]
    from yerk_ai.config import REPO
    guide = [x for x in (REPO / "docs" / "GUIDE.md").read_text().splitlines() if x.startswith("- A thing with a date is filed with it:")]
    assert len(guide) == 1 and (
        "until its outcome is filed or the 14 days pass. A line filed by its day with `event`, a thing that takes place that day with no hour "
        "given (a day off, a game), carries the mark as `[due 2026-12-02 event]` and is the same; a line by its day without it, a deadline, a "
        "step or an answer, is still shown after its day until its outcome is filed. What is overdue or due in the next 7 days,") in guide[0]
    sub = next(a for a in cli.parser()._actions if isinstance(a, argparse._SubParsersAction))
    assert {c.dest: str(c.help) for c in sub._choices_actions}["due"] == (
        "what is due: the open items filed with a date that a room may recall (no room: an owner room's view), overdue first, then lines "
        "at an hour or marked an event on a day now past under a head of their own, then within --days, each with its cite; read-only (exit "
        "2 with no such room or no list)")


# BUILD 27: `remember`'s `event`, a thing that takes place on its day with no hour given, over once its day has ended as a line at an hour is
FILED_AT = r"\(example-room#discord:CHANNEL_ID, \d{4}-\d\d-\d\d \d\d:\d\d:\d\d[+-]\d\d:\d\d\)"
TAIL = r" \[c:private\] \[m:m-1\.d[0-9a-f]{8}\]"


def session(tmp_path, monkeypatch):
    """test_recall_due's daemon, its clock at its NOW, with the example room's session and a message in flight, as `remember` needs."""
    from fake_channel import ConsoleChannel
    from yerk_ai.room import Inbound
    y = yerkd(tmp_path, monkeypatch)
    y.add_room(ROOM, ConsoleChannel()).inflight = [Inbound("m-1", "owner", "a placeholder message")]
    return y


def test_the_day_an_event_is_over_after_is_the_installs_own_on_both_sides_of_its_midnight_west_and_east_of_utc(tmp_path):
    west = replace(tree(tmp_path), tz=ZoneInfo("America/Vancouver"))
    items_ = owed(west, "Example holiday | 2026-01-20 event")
    east = replace(west, tz=ZoneInfo("Pacific/Kiritimati"))
    for s, before, after in ((west, datetime(2026, 1, 21, 7, 59, tzinfo=UTC), datetime(2026, 1, 21, 8, 0, tzinfo=UTC)),    # UTC on the 21st
                             (east, datetime(2026, 1, 20, 9, 59, tzinfo=UTC), datetime(2026, 1, 20, 10, 0, tzinfo=UTC))):   # UTC on the 20th
        assert [(x["text"], x["overdue"], x["over"]) for x in due.listed(s, items_, None, before)] == [("Example holiday", False, False)]
        assert due.part(s, items_, None, 10 ** 6, before).split("\n") == [due.HEAD.format(at="2026-01-20 23:59", days=7),
                                                                          f"- 2026-01-20: Example holiday {CITE.format(3)}"]
        assert [(x["text"], x["overdue"], x["over"]) for x in due.listed(s, items_, None, after)] == [("Example holiday", True, True)]
        assert due.part(s, items_, None, 10 ** 6, after) == ""


def test_an_event_keeps_its_fourteen_days_on_the_list_and_leaves_it_on_the_fifteenth_as_every_dated_line_does(tmp_path):
    s = tree(tmp_path)
    items_ = owed(s, f"Fourteen days past | {on(-14)} event", f"Fifteen days past | {on(-15)} event")
    assert [(x["text"], x["over"]) for x in due.listed(s, items_, None, NOW)] == [("Fourteen days past", True)]
    assert due.listed(s, items_, None, NOW + timedelta(days=1)) == []


def test_remember_with_event_puts_the_word_in_the_mark_of_a_fact_a_note_a_persons_words_and_a_line_at_an_hour_and_due_of_reads_it(tmp_path):
    y = filer(tmp_path)
    fact = filed(y, "example-room", "Example hall: the yearly fair, Dec 2, 2026.", "example hall", due="2026-12-02", event=True)
    note = filed(y, "example-room", "Example day off on Dec 2, 2026.", due="2026-12-02", event=True)
    said = filed(y, "example-room", "I am off on the second (Dec 2, 2026)", said="Dana", source="message m-9", due="2026-12-02", event=True)
    hour = filed(y, "example-room", "Example match at 10:00 on Dec 2, 2026.", due="2026-12-02T10:00", event=True)
    plain = filed(y, "example-room", "Example form back by Dec 2, 2026.", due="2026-12-02", event=False)
    for r, due_ in ((fact, "2026-12-02"), (note, "2026-12-02"), (said, "2026-12-02"), (hour, "2026-12-02T10:00")):
        assert r["ok"] and r["due"] == due_ and r["event"] is True and list(r)[list(r).index("due") + 1] == "event" and "owes" not in r, r
    assert plain["ok"] and plain["due"] == "2026-12-02" and "event" not in plain
    assert re.fullmatch(re.escape("- Example hall: the yearly fair, Dec 2, 2026. ") + FILED_AT + re.escape(" [due 2026-12-02 event] [m:m-1]"),
                        line_at(y, fact["cite"]))
    assert re.fullmatch(NOTED + re.escape("note: Example day off on Dec 2, 2026. [due 2026-12-02 event]") + TAIL, line_at(y, note["cite"]))
    assert re.fullmatch(NOTED + re.escape('said: Dana: "I am off on the second (Dec 2, 2026)" (from message m-9) [due 2026-12-02 event]') + TAIL,
                        line_at(y, said["cite"]))
    assert re.fullmatch(NOTED + re.escape("note: Example match at 10:00 on Dec 2, 2026. [due 2026-12-02T10:00 event]") + TAIL, line_at(y, hour["cite"]))
    assert re.fullmatch(NOTED + re.escape("note: Example form back by Dec 2, 2026. [due 2026-12-02]") + TAIL, line_at(y, plain["cite"]))
    day = note["cite"].rpartition("/")[2].partition(".")[0]
    got = [memory.due_of(line_at(y, fact["cite"])), *(memory.due_of(line_at(y, r["cite"]), day) for r in (note, said, hour, plain))]
    assert [{**x, "filed": ""} for x in got if x] == [
        {"date": "2026-12-02", "time": "", "owes": "", "event": "event", "text": "Example hall: the yearly fair, Dec 2, 2026.", "role": "note", "filed": ""},
        {"date": "2026-12-02", "time": "", "owes": "", "event": "event", "text": "Example day off on Dec 2, 2026.", "role": "note", "filed": ""},
        {"date": "2026-12-02", "time": "", "owes": "", "event": "event", "text": 'Dana: "I am off on the second (Dec 2, 2026)" (from message m-9)',
         "role": "said", "filed": ""},
        {"date": "2026-12-02", "time": "10:00", "owes": "", "event": "event", "text": "Example match at 10:00 on Dec 2, 2026.", "role": "note", "filed": ""},
        {"date": "2026-12-02", "time": "", "owes": "", "event": "", "text": "Example form back by Dec 2, 2026.", "role": "note", "filed": ""}]
    assert all(datetime.fromisoformat(x["filed"]).tzinfo is not None for x in got if x)


def test_due_of_reads_the_event_word_only_between_the_day_or_hour_and_owes_and_after_owes_it_is_the_names(tmp_path):
    """The mark typed by hand, in a fact file's line and a day log's: the one place the word is read, and `owes` beside it kept whole."""
    marks = ("2026-12-02 event", "2026-12-02T10:00 event", f"2026-12-02 event owes {OWES}", "2026-12-02 owes event", f"2026-12-02 owes {OWES} event",
             "2026-12-02", "2026-12-02 Event", "2026-12-02 events", "2026-12-02  event", "2026-12-02 event event")
    read = [("2026-12-02", "", "event", ""), ("2026-12-02", "10:00", "event", ""), ("2026-12-02", "", "event", OWES), ("2026-12-02", "", "", "event"),
            ("2026-12-02", "", "", f"{OWES} event"), ("2026-12-02", "", "", ""), None, None, None, None]
    for raw, logged in (("- Example thing (example-room, 2026-11-20 09:00:00+00:00) [due {}] [m:m-1]", ""),
                        ("- 09:00:00+00:00 example-room#rid note: Example thing [due {}] [c:private] [m:m-1.d0a1b2c3d]", "2026-11-20")):
        got = [memory.due_of(raw.format(m), logged) for m in marks]
        assert [x and (x["date"], x["time"], x["event"], x["owes"]) for x in got] == read, logged
        assert all(x is None or x["text"] == "Example thing" for x in got), logged


def test_with_event_false_every_mark_is_as_before_byte_for_byte_and_with_it_the_word_goes_after_the_day_or_the_hour():
    for args, mark in ((("2026-12-02", ""), " [due 2026-12-02]"), (("2026-12-02T09:30", ""), " [due 2026-12-02T09:30]"),
                       (("2026-12-02", " Example Roofers "), " [due 2026-12-02 owes Example Roofers]")):
        assert memory.due_mark(*args) == memory.due_mark(*args, False) == (mark, ""), args
    assert memory.due_mark("2026-12-02", "", True) == (" [due 2026-12-02 event]", "")
    assert memory.due_mark("2026-12-02T09:30", " ", True) == (" [due 2026-12-02T09:30 event]", "")
    assert memory.due_mark("", "", False) == ("", "")


def test_the_same_turns_filing_made_again_with_event_is_that_filing_again_and_the_same_words_with_no_mark_are_another_line(tmp_path):
    y = filer(tmp_path)
    for text, about in (("Example day off on Dec 2, 2026.", ""), ("Example hall: the yearly fair, Dec 2, 2026.", "example hall")):
        first, again = (filed(y, "example-room", text, about, due="2026-12-02", event=True) for _ in range(2))
        other = filed(y, "example-room", text, about, due="2026-12-02")
        assert first["ok"] and again["ok"] and other["ok"] and first["cite"] == again["cite"] != other["cite"], text
        path = y.memory.root / first["cite"].removeprefix("tree/").rpartition(":")[0]
        assert [re.findall(r" \[due [^\]]+\]", x) for x in path.read_text().splitlines() if text in x] == [
            [" [due 2026-12-02 event]"], [" [due 2026-12-02]"]], text


def test_on_a_marked_lines_own_day_the_part_shows_it_and_the_day_after_neither_shows_nor_counts_it_beside_an_owed_line_and_a_day_alone(tmp_path):
    s = tree(tmp_path)
    items_ = owed(s, f"Example day off | {on(-1)} event", f"Example game | {on(-2)} event", f"Example form | {on(-1)}",
                  f"Example answer | {on(-1)} owes {OWES}", f"Example renewal | {on(9)}")
    assert due.part(s, items_, None, 10 ** 6, NOW - timedelta(days=1)).split("\n") == [
        due.HEAD.format(at="2026-01-19 15:00", days=7), f"- {on(-1)}: Example day off {CITE.format(3)}", f"- {on(-1)}: Example form {CITE.format(5)}",
        f"- {on(-1)}, waiting on Example Roofers: Example answer {CITE.format(6)}",
        "(1 more open, not shown; `recall` with `since` and `until` lists what is due in a range)"]
    assert due.part(s, items_, None, 10 ** 6, NOW).split("\n") == [
        HEAD, f"- {on(-1)}: Example form {CITE.format(5)}", f"- {on(-1)}, waiting on Example Roofers: Example answer {CITE.format(6)}",
        "(1 more open, not shown; `recall` with `since` and `until` lists what is due in a range)"]
    assert [(x["text"], x["overdue"], x["over"]) for x in due.listed(s, items_, None, NOW)] == [
        ("Example game", True, True), ("Example day off", True, True), ("Example form", True, False), ("Example answer", True, False),
        ("Example renewal", False, False)]


def test_yerk_due_lists_a_marked_line_on_a_past_day_under_the_over_head_and_a_day_alone_with_no_mark_under_overdue(tmp_path, capsys):
    y, today, where = due_layer(tmp_path)
    d = {n: (today + timedelta(days=n)).isoformat() for n in (-3, -1, 2, 3, 4, 8)}
    assert asyncio.run(y.tool_remember("example-room", f"Owner day off on {d[-1]}.", "", [], due=d[-1], event=True))["event"] is True
    assert "event" not in asyncio.run(y.tool_remember("example-room", f"Owner form to send by {d[-1]}.", "", [], due=d[-1]))
    due.Builder(y.memory).refresh(y.memory.scope.files())
    rows = [re.sub(r"\(memory/daily/\d{4}-\d\d-\d\d\.md:\d+\)$", "(cite)", x) for x in due_said(capsys, *where)[1].splitlines()]
    assert rows == ["overdue:", f"- {d[-3]}: Owner item overdue. Due {d[-3]}. (cite)", f"- {d[-1]}: Owner form to send by {d[-1]}. (cite)",
                    OVER_HEAD, f"- {d[-1]}: Owner day off on {d[-1]}. (cite)", "due in the next 7 days:",
                    f"- {d[2]}, waiting on Dana: Owner item soon. Due {d[2]}. (cite)", f"- {d[3]}: Sealed item soon. Due {d[3]}. (cite)",
                    f"- {d[4]}, waiting on Riley: Her item soon. Due {d[4]}. (cite)", "(1 more open: yerk due --all)"]
    got = json.loads(due_said(capsys, "--json", *where)[1])
    assert {x["text"]: (x["overdue"], x["over"], x["event"]) for x in got["items"] if x["date"] < today.isoformat()} == {
        f"Owner item overdue. Due {d[-3]}.": (True, False, ""), f"Owner form to send by {d[-1]}.": (True, False, ""),
        f"Owner day off on {d[-1]}.": (True, True, "event")}


def test_a_list_file_written_before_the_mark_loads_whole_and_no_item_of_it_is_over_by_the_mark(tmp_path):
    s = tree(tmp_path)
    old = [{"date": on(-1), "time": t, "owes": o, "text": w, "role": "note", "filed": "", "cite": f"a.md:{i}", "class": "private", "room": "",
            "path": str(s.root / "facts" / "a.md"), "raw": f"- {w}"} for i, (w, t, o) in enumerate(
        (("Example form", "", ""), ("Example answer", "", OWES), ("Example meeting", "10:00", "")), 1)]
    s.due.parent.mkdir(parents=True, exist_ok=True)
    s.due.write_text(json.dumps({"built": 0, "sources": 1, "items": old}))
    got = due.Index(s.due).load()
    assert got == old and all("event" not in x for x in got)
    assert [(x["text"], x["overdue"], x["over"]) for x in due.listed(s, got, None, NOW)] == [
        ("Example form", True, False), ("Example answer", True, False), ("Example meeting", True, True)]


def test_the_road_the_install_takes_a_marked_line_through_remember_the_list_file_and_its_load_is_over_the_day_after(tmp_path, monkeypatch):
    y = session(tmp_path, monkeypatch)
    for text, kw in ((f"Example day off on {west_on(-1)}.", {"event": True}), (f"Example form to send by {west_on(-1)}.", {})):
        assert asyncio.run(y.tool_remember(ROOM, text, "", [], due=west_on(-1), **kw))["ok"]
    assert due.Builder(y.memory).refresh(y.memory.scope.files(), WEST_NOW) == 2
    written = json.loads(y.memory.due.read_text())["items"]
    assert sorted((x["text"], x["event"]) for x in written) == [(f"Example day off on {west_on(-1)}.", "event"), (f"Example form to send by {west_on(-1)}.", "")]
    items_ = due.Index(y.memory.due).load()
    assert items_ == written
    got = {x["text"][:15]: (x["overdue"], x["over"]) for x in due.listed(y.memory, items_, y.reader(ROOM), WEST_NOW)}
    assert got == {"Example day off": (True, True), "Example form to": (True, False)}
    part = due.part(y.memory, items_, y.reader(ROOM), 10 ** 6, WEST_NOW).split("\n")
    assert [re.sub(r"\(memory/daily/[^()]+\)$", "(cite)", x) for x in part] == [
        due.HEAD.format(at="2019-03-12 20:00", days=7), f"- {west_on(-1)}: Example form to send by {west_on(-1)}. (cite)"]
    assert [x["over"] for x in due.listed(y.memory, items_, y.reader(ROOM), WEST_NOW - timedelta(days=1))] == [False, False]


def test_a_range_past_today_still_returns_a_marked_line_inside_it_which_the_part_leaves_out(tmp_path, monkeypatch):
    y = yerkd(tmp_path, monkeypatch)
    items_ = dated(y, f"Example day off | {west_on(-1)} event", f"Example visit | {west_on(1)}")
    found = ask(y, west_on(-1), west_on(1))
    assert found["due"] == ["- 2019-03-11: Example day off (memory/facts/example-dates.md:3)", "- 2019-03-13: Example visit (memory/facts/example-dates.md:4)"]
    assert due.part(y.memory, items_, y.reader(ROOM), 10 ** 6, WEST_NOW).split("\n") == [
        due.HEAD.format(at="2019-03-12 20:00", days=7), "- 2019-03-13: Example visit (memory/facts/example-dates.md:4)"]


def test_a_day_off_filed_with_event_is_over_the_next_day_and_a_form_to_send_by_that_day_filed_without_it_is_overdue_and_not_over(tmp_path, monkeypatch):
    """The tool's own example: a day off takes place on its day; a form to send by that day is still owed after it."""
    y = session(tmp_path, monkeypatch)
    off = asyncio.run(y.tool_remember(ROOM, f"Example day off on {west_on(-1)}.", "", [], due=west_on(-1), event=True))
    form = asyncio.run(y.tool_remember(ROOM, f"Send the example form by {west_on(-1)}.", "", [], due=west_on(-1)))
    assert off["ok"] and form["ok"] and off["event"] is True and "event" not in form
    due.Builder(y.memory).refresh(y.memory.scope.files(), WEST_NOW)
    shown = {x["cite"]: (x["overdue"], x["over"]) for x in due.listed(y.memory, y.owed.load(), y.reader(ROOM), WEST_NOW)}
    assert shown == {off["cite"]: (True, True), form["cite"]: (True, False)}


# BUILD 27, D4 and D5: what is refused, and the one journal line a filing by its day alone gives
def test_event_with_no_due_or_with_owes_is_refused_and_beside_job_or_retire_the_tool_refuses_it_each_with_nothing_written(tmp_path, monkeypatch):
    from yerk_ai import mcp_server
    y = filer(tmp_path)
    made = [filed(y, "example-room", "Example hall: the yearly fair, Dec 2, 2026.", "example hall", due="2026-12-02", event=True),
            filed(y, "example-room", "Example day off on Dec 2, 2026.", due="2026-12-02", event=True)]
    files = [y.memory.root / r["cite"].removeprefix("tree/").rpartition(":")[0] for r in made]
    before = [f.read_bytes() for f in files]
    for about in ("example hall", ""):
        assert filed(y, "example-room", "Example day off on Dec 3, 2026.", about, event=True) == {
            "ok": False, "error": "event needs due: the day the thing takes place, as the words give it"}, about
        assert filed(y, "example-room", "Example quote back on Dec 3, 2026.", about, due="2026-12-03", owes="Example Roofers", event=True) == {
            "ok": False, "error": "event and owes do not go together: a thing someone owes is never over when its day ends, so file a wait "
                                  "with owes alone"}, about
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "example-room")
    server = mcp_server.build(y, y.port, y.hook)

    def call(**args: object) -> dict:
        got = asyncio.run(server.call_tool("remember", args))
        return json.loads((got[0] if isinstance(got, tuple) else got)[0].text)
    for args in ({"job": "example job"}, {"retire": "tree/rules.md:6"}):
        for more in ({"event": True}, {"due": "2026-12-03", "event": True}):
            assert call(text="Example day off on Dec 3, 2026.", **args, **more) == {"ok": False, "error": (
                "due, owes and event date a fact, a decision or a person's words, never a rule (job) or its retiring (retire)")}, (args, more)
    assert [f.read_bytes() for f in files] == before and not (y.memory.root / memory.RULES).exists()
    assert call(text="Example day off on Dec 4, 2026.", due="2026-12-04", event=True)["event"] is True       # the tool hands it on


def test_the_journal_counts_a_line_by_its_day_alone_with_no_owes_an_event_or_not_and_never_says_a_day_or_a_word(tmp_path, caplog):
    y = filer(tmp_path)
    with caplog.at_level(logging.INFO, logger="yerk.daemon"):
        filed(y, "example-room", "Example day off on Dec 2, 2026.", due="2026-12-02", event=True)
        filed(y, "example-room", "Example day off on Dec 2, 2026.", due="2026-12-02", event=True)         # the same turn's filing again
        filed(y, "example-room", "Example form back by Dec 2, 2026.", due="2026-12-02")
        filed(y, "example-room", "Example hall: the yearly fair, Dec 2, 2026.", "example hall", due="2026-12-02", event=True)
        filed(y, "example-room", "Example match at 10:00 on Dec 2, 2026.", due="2026-12-02T10:00", event=True)
        filed(y, "example-room", "Example match at 11:00 on Dec 2, 2026.", due="2026-12-02T11:00")
        filed(y, "example-room", "Example quote back by Dec 2, 2026.", due="2026-12-02", owes="Example Roofers")
        filed(y, "example-room", "Example note with no day.")
        filed(y, "example-room", "Example day off on Dec 3, 2026.", event=True)                              # refused
    said = [r.getMessage() for r in caplog.records if r.name == "yerk.daemon" and r.getMessage().startswith("remember: ")]
    assert [x for x in said if "by its day alone" in x] == ["remember: a line by its day alone with no owes filed in example-room, an event",
                                                            "remember: a line by its day alone with no owes filed in example-room, not an event",
                                                            "remember: a line by its day alone with no owes filed in example-room, an event"]
    assert said and not any(re.search(r"\d{4}-\d\d-\d\d|\d\d:\d\d|Example|Dec|Roofers", x) for x in said), said


# BUILD 27, D6: the tool's words, the one place a room learns when to reach for the mark
EVENT_WORDS = ("`event`, with a `due` by its day and no `owes`: true when the thing takes place on that day and no hour was given (a day "
               "off, a holiday, a game, a meeting whose hour nobody said): like a line with an hour, it is over when its day ends and is "
               "not shown as overdue after it. A thing still to be done, sent or answered by that day is never an `event`: by its day alone "
               "it is shown as overdue after its day until its outcome is filed, and so is a thing you are not sure of.")


def test_the_remember_tool_says_when_a_line_is_an_event_once_right_after_what_might_happen_then_and_before_your_own_plan(tmp_path, monkeypatch):
    from yerk_ai import mcp_server
    y = yerkd(tmp_path, monkeypatch)
    said = " ".join(str(next(t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools()) if t.name == "remember").description).split())
    assert ("What might happen then (a call someone may make) is not a thing due: it stays in the line's words. " + EVENT_WORDS +
            " Your own plan to act at a set time is a `schedule` job. Clear a thing by filing its outcome with `replaces` naming its line.") in said
    assert said.count(EVENT_WORDS) == 1 and said.count("`event`") == 2


# The judge's tests (BUILD 27): three roads no other test walks. Every name, line and day is made up.
def test_through_the_tool_a_filing_by_its_day_or_its_hour_with_no_event_carries_no_mark_and_its_answer_no_event(tmp_path, monkeypatch):
    """The tool is the road a room files by: with `event` left out, the line's mark is as before, byte for byte."""
    from yerk_ai import mcp_server
    y = filer(tmp_path)
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "example-room")
    server = mcp_server.build(y, y.port, y.hook)

    def call(**args: object) -> dict:
        got = asyncio.run(server.call_tool("remember", args))
        return json.loads((got[0] if isinstance(got, tuple) else got)[0].text)
    plain = call(text="Example form back by Dec 2, 2026.", due="2026-12-02")
    hour = call(text="Example match at 10:00 on Dec 2, 2026.", due="2026-12-02T10:00")
    assert plain["ok"] and hour["ok"] and "event" not in plain and "event" not in hour, (plain, hour)
    assert re.fullmatch(NOTED + re.escape("note: Example form back by Dec 2, 2026. [due 2026-12-02]") + TAIL, line_at(y, plain["cite"]))
    assert re.fullmatch(NOTED + re.escape("note: Example match at 10:00 on Dec 2, 2026. [due 2026-12-02T10:00]") + TAIL, line_at(y, hour["cite"]))


def test_a_line_by_its_day_alone_whose_words_name_a_day_off_a_holiday_a_game_or_an_event_is_never_over_without_the_mark(tmp_path):
    """Only a filing says a line is an event: words that sound like one never make it over."""
    s = tree(tmp_path)
    items_ = owed(s, f"Example day off form, send it | {on(-1)}", f"Example holiday cards to post | {on(-1)}",
                  f"Example game tickets to pay, an event | {on(-2)}")
    assert [(x["event"], x["overdue"], x["over"]) for x in due.listed(s, items_, None, NOW)] == [("", True, False)] * 3
    assert len(due.part(s, items_, None, 10 ** 6, NOW).split("\n")) == 4


def test_with_a_marked_line_over_and_nothing_near_the_far_line_counts_only_the_lines_further_out(tmp_path):
    s = tree(tmp_path)
    items_ = owed(s, f"Example day off | {on(-1)} event", f"Example renewal | {on(9)}", f"Example visit | {on(10)}")
    assert due.part(s, items_, None, 10 ** 6, NOW) == due.FAR.format(at="2026-01-20 15:00", days=7, n=2)
