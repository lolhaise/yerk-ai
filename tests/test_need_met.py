"""Checks the need tool's look before it files (need 202's lesson: a room filed a build of what the box already did, and a
room should be handed what is built, never ask for it to be built again): an ask whose own words, what was asked and what
was needed, name a built ability by one of its `asked_as` phrases, or an entry of the private folder's lend list
(lends.toml: what the box lends the rooms), is answered with what exists and how to use it, filed nowhere, with one ledger
line. One phrase is a guess at what the ask wants, so the answer says that nothing is filed yet, and the room's next call
about the same ability or lend, within 24 hours, is filed as any need is, its `tried` ending with what the room was handed
(met-once-2027-01-02). A described ability, an ask that names nothing and a lend list missing or unreadable are filed as
before, and a room with `needs = false` is refused first. Every room, ability, lend and phrase here is made up (decision 22)."""
from __future__ import annotations

import asyncio
import logging
import shutil

import pytest
import test_remember
from fake_channel import ConsoleChannel
from test_needs import ASK, FLYER, need, ops
from test_room_needs_off import NO_SHELL
from test_trusted_room import layout

from yerk_ai import abilities, needs, words
from yerk_ai.config import EXAMPLE_PRIVATE, REPO
from yerk_ai.daemon import Yerkd
from yerk_ai.room import Inbound

TIDE = "The tide_chart tool on Yerk's own MCP server: a tide table in a room's own folders becomes the day's highs and lows."
HARBOR = ("The harbor log on Yerk's own command line: " + "each boat in and out of an example harbor, its berth, its hour and "
          "its crew, a line a boat; " * 6).strip()                     # wider than the line's 300 columns
TAB = {
    "tide-chart": {"state": "built", "what": TIDE, "tier": "free", "needs": "nothing more", "free_path": "this is the free path",
                   "asked_as": ["read a tide table", "tide chart"]},
    "harbor-log": {"state": "built", "what": HARBOR, "tier": "free", "needs": "nothing more", "free_path": "this is the free path",
                   "command": "harbor log", "asked_as": ["harbor log"]},
    "kite-forecast": {"state": "described", "what": "A kite forecast from a wind model, for a beach a room names.", "tier": "free",
                      "needs": "a wind model", "free_path": "none", "how": ["Read: the wind model's next hours."],
                      "why_not": "nobody has asked for it yet", "asked_as": ["kite forecast", "wind for kites"]}}
# an ask that a phrase meets by chance: the ability that is here and does something else, its `what`, that phrase (one word, two,
# four, the ability's own name), the ask, and what the ability lacks, as the room's second call says it
BY_CHANCE = [
    ("bird-caller", "The bird_caller tool: plays the song of a bird by its name.", "whistle",
     ("stop the kettle when it sings", "no tool here hears the kitchen", "hear a kettle's whistle"), "it plays a song and hears none"),
    ("boat-folder", "The boat_folder tool: folds a boat from a sheet of a size.", "paper boat",
     ("how many boats are on the pond", "Read: the picture is too dim", "count each paper boat in a dim picture"), "it folds one and counts none"),
    ("pond-ice", "The pond_ice tool: the day a pond's ice will hold a skater.", "when the pond freezes",
     ("where do the ducks go in winter", "a search: nothing on this pond", "a place for ducks when the pond freezes"), "it names a day and no place"),
    ("moon-dial", "The moon_dial tool: the hour a moon dial shows on a dry night.", "moon dial",
     ("what does the dial say tonight", "moon_dial: no hour, since it rains", "the moon dial read in the rain"), "it reads a dry dial alone")]
TAB |= {name: {"state": "built", "what": what, "tier": "free", "needs": "nothing more", "free_path": "this is the free path",
               "asked_as": [phrase]} for name, what, phrase, _, _ in BY_CHANCE}
TIDE_ASK = ("when is high water at the pier", "no tide tool I could find", "read a tide table")
HARBOR_ASK = ("which boats came in, from the harbor log", "Read found no such file", "keep a log of boats")
KITE_ASK = ("is there a kite forecast for the bay", "web_fetch: the forecast site wants a login", "wind for kites")
LEND_ASK = ("print a sticker for the jam jar", "no printer tool here", "a way to print")   # the example layer's lend
NOTHING = ("what does the sundial say", "no sundial tool", "read a sundial")


def manifest(monkeypatch) -> None:
    """The made-up manifest above in place of abilities.toml, as the daemon reads it."""
    monkeypatch.setattr(abilities, "manifest", lambda state=None: dict(TAB))


def met_rows(y) -> list[tuple[str, ...]]:
    """The ledger's need lines, oldest first: (room, gate, decision, tool, rule, detail)."""
    return [(r["room"], r["gate"], r["decision"], r["tool"], r["rule"], r["detail"]) for r in reversed(y.ledger.rows(1000, "gates"))
            if r["gate"] == "need"]


def handed(name: str, use: str) -> dict[str, object]:
    """The answer to a room's first call about what is here already: nothing filed yet."""
    return {"ok": False, "filed": False, "line": words.NEED_MET.format(name=name, use=use)}


def kept(y) -> tuple[bytes, list[str]]:
    """needs.json as it stands and the text of every rules-proposals page: a filing changes both."""
    store, pages = y.state / needs.STORE, sorted((y.memory.root / needs.FOLDER).glob("*.md"))
    return (store.read_bytes() if store.is_file() else b""), [p.read_text() for p in pages]


def test_t1_an_ask_a_built_ability_names_is_answered_with_its_use_and_filed_nowhere_with_one_ledger_line(tmp_path, monkeypatch):
    manifest(monkeypatch)
    y, rec = ops(tmp_path)
    assert need(y, "example-room", *NOTHING)["n"] == 1               # a need on file, so the store is there to compare
    was, lines = kept(y), list(rec.lines)
    r = need(y, "example-room", *TIDE_ASK)
    assert kept(y) == was and rec.lines == lines                     # nothing filed, nothing said in the machine room
    assert r == {"ok": False, "filed": False, "line": (                # never `ok`: nothing is filed yet
        "not filed yet: tide-chart is here already. If it does not do the job, call need again and say in `tried` what it "
        "lacks, and that call is filed. Its use: The tide_chart tool on Yerk's own MCP server: a tide table in a room's own "
        "folders becomes the day's highs and lows.")}
    assert r["line"] == words.NEED_MET.format(name="tide-chart", use=TIDE) and "can't" not in r["line"] and "cannot" not in r["line"]
    assert met_rows(y) == [("example-room", "need", "met, not filed", "mcp__yerk__need", "tide-chart", "ability: read a tide table")]
    wide = need(y, "example-room", *HARBOR_ASK)                      # its what held to one line of 300 columns, its command named
    assert kept(y) == was and wide == {"ok": False, "filed": False, "line": words.NEED_MET.format(
        name="harbor-log", use=words.NEED_MET_BY.format(use=words.line(HARBOR, 300), by="`yerk harbor log`"))}
    assert wide["line"].endswith("... (`yerk harbor log`)") and "\n" not in wide["line"] and words.width(words.line(HARBOR, 300)) <= 300
    assert met_rows(y)[1:] == [("example-room", "need", "met, not filed", "mcp__yerk__need", "harbor-log", "ability: keep a log of boats")]
    assert len(needs.load(y.state)) == 1 and len(needs.load(y.state)[0]["asks"]) == 1


def test_t2_an_ask_the_lend_list_names_is_answered_with_the_lends_use_and_filed_nowhere(tmp_path):
    y, rec = ops(tmp_path)                                           # the example layer's own lend list
    was, lines = kept(y), list(rec.lines)
    r = need(y, "example-room", *LEND_ASK)
    assert kept(y) == was and rec.lines == lines and not (y.state / needs.STORE).exists()
    assert r == {"ok": False, "filed": False, "line": (
        "not filed yet: label-printer is here already. If it does not do the job, call need again and say in `tried` what it "
        "lacks, and that call is filed. Its use: call print_label with the label's text, and it prints on the box's own "
        "printer (mcp__example__print_label)")}
    assert met_rows(y) == [("example-room", "need", "met, not filed", "mcp__yerk__need", "label-printer", "lend: a way to print")]


def test_t3_an_ask_only_a_described_ability_names_is_filed_as_before(tmp_path, monkeypatch):
    manifest(monkeypatch)
    y, rec = ops(tmp_path)
    r = need(y, "example-room", *KITE_ASK)
    assert r["ok"] and (r["n"], r["count"], r["folded"], r["again"], r["state"], r["down"]) == (1, 1, False, False, "filed", False)
    assert r["next"] == words.FILED_NEXT.format(clause=words.NEED_CLAUSE) and list(r)[-1] == "next" and "filed" not in r
    assert rec.lines == [words.NEED_FILED.format(n=1, room="example-room", ability=KITE_ASK[2], day=r["day"])]
    assert [a["needed"] for a in needs.find(needs.load(y.state), r["day"], 1)["asks"]] == [KITE_ASK[2]] and met_rows(y) == []


def test_t4_an_ask_that_names_nothing_is_filed_and_folded_as_before_and_a_turned_down_need_counts_it(tmp_path):
    y, rec = ops(tmp_path)                                           # abilities.toml itself and the example layer's lend list
    first = need(y, "example-room", *ASK)
    assert first["ok"] and (first["n"], first["count"], first["folded"], first["down"]) == (1, 1, False, False)
    assert first["next"] == words.FILED_NEXT.format(clause=words.NEED_CLAUSE) and list(first)[-1] == "next" and "filed" not in first
    assert rec.lines == [words.NEED_FILED.format(n=1, room="example-room", ability=ASK[2], day=first["day"])]
    again = need(y, "example-room", *FLYER)                          # the same ability in other words: folded, counted
    assert (again["n"], again["count"], again["folded"], again["down"]) == (1, 2, True, False)
    assert rec.lines[-1] == words.NEED_AGAIN.format(n=1, room="example-room", ability=ASK[2], count=2)
    assert asyncio.run(y.need_down(first["day"], 1, "an example reason", "m:m-9"))["ok"]    # turned down on the owner's word
    down = need(y, "example-room", "what is on this poster", "web_fetch of the page: no way to look", "see the picture in a tweet's post")
    assert (down["n"], down["count"], down["folded"], down["down"]) == (1, 3, True, True)
    assert down["state"] == "turned down by the owner: an example reason" and not down["again"]
    assert down["next"] == words.FILED_NEXT.format(clause=words.NEED_DOWN_CLAUSE) and list(down)[-1] == "next"
    assert len(needs.find(needs.load(y.state), first["day"], 1)["asks"]) == 3 and len(needs.load(y.state)) == 1 and met_rows(y) == []


@pytest.mark.parametrize("how", ["missing", "not toml", "a directory"])
def test_t5_a_lend_list_missing_or_unreadable_files_the_ask_as_before_and_never_raises(tmp_path, monkeypatch, how):
    private, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    state.mkdir()
    f = private / "lends.toml"
    f.unlink(missing_ok=True)
    if how == "not toml":
        f.write_text('[[lend]]\nname = "label-printer\n')
    elif how == "a directory":
        f.mkdir()
    monkeypatch.setattr(test_remember, "EXAMPLE_PRIVATE", private)
    y, rec = ops(state)
    r = need(y, "example-room", *LEND_ASK)                           # the example's lend, its list unread: filed
    assert r["ok"] and (r["n"], r["count"], r["folded"]) == (1, 1, False) and r["next"] == words.FILED_NEXT.format(clause=words.NEED_CLAUSE)
    assert rec.lines == [words.NEED_FILED.format(n=1, room="example-room", ability=LEND_ASK[2], day=r["day"])] and met_rows(y) == []
    assert need(y, "example-room", *NOTHING)["n"] == 2 and len(rec.lines) == 2      # read again at the next call: no crash


def test_t6_a_room_with_needs_false_is_refused_first_even_for_an_ask_a_built_ability_or_a_lend_meets(tmp_path, monkeypatch):
    manifest(monkeypatch)
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL + "needs = false\n")
    y = Yerkd(private, state)
    y.add_room("family-room", ConsoleChannel()).inflight = [Inbound("m-1", "someone", "a placeholder message")]
    for ask in (TIDE_ASK, LEND_ASK, NOTHING):
        assert asyncio.run(y.tool_need("family-room", *ask)) == {"ok": False, "error": words.NEED_OFF}, ask
    assert not (state / needs.STORE).exists() and met_rows(y) == []


def test_n2_a_lend_list_that_cannot_be_read_is_said_once_in_the_log_and_the_example_layers_reads_whole(tmp_path, caplog):
    assert abilities.lends(EXAMPLE_PRIVATE) == [{
        "name": "label-printer", "what": "The box's label printer, lent to the rooms through an example tool.",
        "asked_as": ["print a label", "label printer", "print a sticker"],
        "use": "call print_label with the label's text, and it prints on the box's own printer", "tool": "mcp__example__print_label"}]
    for how in ("missing", "not toml"):
        private = tmp_path / how
        private.mkdir()
        if how == "not toml":
            (private / abilities.LENDS).write_text("[[lend]\n")
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="yerk.abilities"):
            assert abilities.lends(private) == [] and abilities.lends(private) == []
        assert [x.getMessage().startswith(f"lends: {private / abilities.LENDS} ") for x in caplog.records] == [True], how


@pytest.mark.parametrize(("name", "what", "phrase", "ask", "lacks"), BY_CHANCE, ids=["one word", "two words", "four words", "its own name"])
def test_m1_an_ask_a_phrase_meets_by_chance_is_filed_on_the_second_call_and_its_builder_reads_what_the_room_was_handed(
        tmp_path, monkeypatch, name, what, phrase, ask, lacks):
    manifest(monkeypatch)
    y, rec = ops(tmp_path)
    asked, tried, needed = ask
    assert phrase in needed and need(y, "example-room", *ask) == handed(name, what)
    assert kept(y) == (b"", []) and rec.lines == []                  # the first call: nothing filed, nothing said in the machine room
    r = need(y, "example-room", asked, f"{tried}; {lacks}", needed)
    assert r == {"ok": True, "day": r["day"], "n": 1, "ability": needed, "count": 1, "folded": False, "again": False, "state": "filed",
                 "down": False, "next": words.FILED_NEXT.format(clause=words.NEED_CLAUSE)}       # the second: filed as any need is
    assert rec.lines == [words.NEED_FILED.format(n=1, room="example-room", ability=needed, day=r["day"])]
    told = f"{tried}; {lacks} (the room was handed {name}, and it does not do the job)"
    on_file = needs.find(needs.load(y.state), r["day"], 1)
    assert [a["tried"] for a in on_file["asks"]] == [told] and f"; tried: {told}; needed: {needed} [m:m-1]\n" in needs.brief(on_file, REPO)
    assert met_rows(y) == [("example-room", "need", how, "mcp__yerk__need", name, f"ability: {needed}") for how in ("met, not filed", "met, filed")]


def test_m2_a_call_from_another_room_about_another_ability_or_over_a_day_later_is_a_first_call_again(tmp_path, monkeypatch):
    manifest(monkeypatch)
    y, rec = ops(tmp_path, "example-room", "her-room")
    tide, harbor = handed("tide-chart", TIDE), handed("harbor-log", words.NEED_MET_BY.format(use=words.line(HARBOR, 300), by="`yerk harbor log`"))

    def later(minutes: int) -> None:
        y.ledger.db.execute("UPDATE gates SET t = t - ? WHERE gate = 'need'", (60.0 * minutes,))
    assert need(y, "example-room", *TIDE_ASK) == tide
    assert need(y, "her-room", *TIDE_ASK) == tide                    # another room was handed it, and this one never
    assert need(y, "example-room", *HARBOR_ASK) == harbor            # another ability than the one this room was handed
    assert need(y, "example-room", *TIDE_ASK) == tide                # and the one it was handed last is the harbor log
    later(24 * 60 + 1)
    assert need(y, "example-room", *TIDE_ASK) == tide                # a day and a minute after the newest
    assert kept(y) == (b"", []) and rec.lines == [] and [x[2] for x in met_rows(y)] == ["met, not filed"] * 5
    later(24 * 60 - 1)
    assert need(y, "her-room", *HARBOR_ASK) == harbor                # a newer row of another room's stands in nobody's way
    r = need(y, "example-room", *TIDE_ASK)
    assert r["ok"] and r["n"] == 1 and [(x[0], x[2], x[4]) for x in met_rows(y)[5:]] == [
        ("her-room", "met, not filed", "harbor-log"), ("example-room", "met, filed", "tide-chart")]


@pytest.mark.parametrize(("kind", "name", "ask", "more"), [
    ("lend", "label-printer", LEND_ASK, ("the lid too", "it has no color", "print a label in two colors")),
    ("ability", "tide-chart", TIDE_ASK, ("and on Sunday", "it has no Sunday", "a tide chart of the whole week"))])
def test_m3_what_was_handed_is_remembered_by_the_ledger_so_a_daemon_made_again_between_the_calls_files_the_second(
        tmp_path, monkeypatch, kind, name, ask, more):
    if kind == "ability":
        manifest(monkeypatch)                                        # the lend: abilities.toml itself and the example layer's list
    y, _ = ops(tmp_path)
    assert (first := need(y, "example-room", *ask))["ok"] is first["filed"] is False and name in first["line"]
    y.ledger.close()
    y, rec = ops(tmp_path)
    assert kept(y) == (b"", [])
    r = need(y, "example-room", *more)                               # about the same one, its words another's
    assert (r["ok"], r["n"], r["count"], r["folded"], r["state"]) == (True, 1, 1, False, "filed") and len(rec.lines) == 1
    assert needs.load(y.state)[0]["asks"][0]["tried"] == f"{more[1]} (the room was handed {name}, and it does not do the job)"
    assert met_rows(y) == [("example-room", "need", how, "mcp__yerk__need", name, f"{kind}: {x[2]}") for how, x in (
        ("met, not filed", ask), ("met, filed", more))]


def test_m4_the_second_call_folds_and_is_retried_as_any_needs_is_and_one_with_nothing_tried_is_refused(tmp_path, monkeypatch):
    manifest(monkeypatch)
    y, rec = ops(tmp_path)
    assert need(y, "example-room", "how high is the water", "no tool", "a table of the tide, read")["n"] == 1    # open, in other words
    assert need(y, "example-room", *TIDE_ASK) == handed("tide-chart", TIDE)
    was, rows = kept(y), met_rows(y)
    assert need(y, "example-room", TIDE_ASK[0], " \n ", TIDE_ASK[2]) == {
        "ok": False, "error": "a need is three things, each as text: what was asked, what you tried, what you needed"}
    assert kept(y) == was and met_rows(y) == rows and len(rows) == 1     # refused: not filed, so not counted as filed
    r = need(y, "example-room", *TIDE_ASK)
    assert (r["ok"], r["n"], r["count"], r["folded"], r["again"]) == (True, 1, 2, True, False)
    assert rec.lines[1:] == [words.NEED_AGAIN.format(n=1, room="example-room", ability="a table of the tide, read", count=2)]
    again = need(y, "example-room", *TIDE_ASK)                       # the same call once more: on file once, said once, counted once
    assert (again["ok"], again["count"], again["again"]) == (True, 2, True) and len(rec.lines) == 2
    assert [x[2] for x in met_rows(y)] == ["met, not filed", "met, filed"]
