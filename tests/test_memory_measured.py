"""Checks three promises of the memory. The recall bench, the fixed questions that score the memory's search, prints the number of a
whole search or says it is blind: it waits for a meaning search that went away, names the questions left on keywords alone, and
keeps no row of such a run. The ranking puts a fact card's line above a note's, and a hit that says again what one above it says
makes room for the next. The nightly curation skips no day: a missed night is made up the next, and an account at work is waited
for. Every clock here is moved by hand, no provider and no model is called, and every value is a placeholder."""
import json
import logging
import math
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from yerk_ai import cli, curate, memory

from test_curate import NOW, fake, layer, proposals  # noqa: F401  (layer: the curate tests' fixture)
from test_recall_day import questions
from test_recall_twelve import bench_layer, halves

STATES = ("ok", "no-index", "no-key", "empty", "provider-timeout", "provider-error", "index-timeout", "failure")
KIN = ("provider-timeout", "provider-error", "index-timeout", "failure")     # logged a query each, as before


class Clock:
    """The time module's monotonic clock, moved by its sleeps alone: nothing here waits."""

    def __init__(self, monkeypatch):
        self.now, self.slept = 1000.0, list[float]()
        monkeypatch.setattr(memory.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(memory.time, "sleep", self.sleep)

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def serving(s: memory.Settings, key: bool = True, vectors: int = 10) -> None:
    """The status file a running yerk-index writes (index.json), this process standing for it."""
    s.index_status.parent.mkdir(parents=True, exist_ok=True)
    s.index_status.write_text(json.dumps({"pid": os.getpid(), "port": 1, "embeddings": {"key": key, "vectors": vectors}}))


def gap(monkeypatch, clock: Clock, after: int, seconds: float, state: str = "no-index", costs: float = 0.0) -> None:
    """The meaning half goes away once it was asked `after` times and is back `seconds` later; each ask in between costs `costs`."""
    real, asked, gone = memory.meaning, [], []

    def meaning(s, query, **wait):
        asked.append(query)
        if len(asked) > after and not gone:
            gone.append(clock.now)
        if gone and clock.now < gone[0] + seconds:
            clock.now += costs
            return state, []
        return real(s, query, **wait)
    monkeypatch.setattr(memory, "meaning", meaning)


def bench_args(s: memory.Settings, tmp_path: Path, qfile: Path) -> list[str]:
    return ["recall-bench", "--private", str(s.private), "--state", str(tmp_path / "state"), "--questions", str(qfile)]


# T1, T2, T3: the bench waits for a meaning half that went away, or says it is blind
@pytest.mark.parametrize("state", ["no-index", *KIN])
def test_a_meaning_search_that_goes_away_in_the_middle_of_a_bench_and_comes_back_leaves_a_whole_runs_score(tmp_path, monkeypatch, state):
    """A deploy restarts yerk-index under the bench: 22 seconds of keywords alone, scored on main as if they were the whole search."""
    s, rows, qfile = bench_layer(tmp_path)
    halves(monkeypatch, rows[:4], rows[4:24])
    serving(s)
    clock = Clock(monkeypatch)
    whole = memory.bench(s, qfile)
    assert whole["top_k"] == 1 and whole["blind"] == [] and clock.slept == []           # what the meaning half finds, with no wait
    gap(monkeypatch, clock, after=2, seconds=22, state=state)
    got = memory.bench(s, qfile)
    assert got == whole and got["away"] == []
    assert clock.slept == [2.0] * 11                                                     # a look every 2 s, and not one past its return


def test_a_meaning_search_that_never_comes_back_names_its_questions_exits_5_and_keeps_no_row(tmp_path, monkeypatch, capsys):
    s, rows, qfile = bench_layer(tmp_path)
    halves(monkeypatch, rows[:4], rows[4:24])
    serving(s)
    clock, args = Clock(monkeypatch), bench_args(s, tmp_path, qfile)
    assert cli.main(args) == 0
    series = tmp_path / "state" / "memory" / "recall-bench.jsonl"
    row = json.loads(series.read_text())
    better = {**row, "kinds": {"recall": {**row["kinds"]["recall"], "top_k": row["top_k"] + 9}}}
    series.write_text("".join(json.dumps(better) + "\n" for _ in range(4)))              # runs before, far above what half a search finds
    kept = series.read_bytes()
    capsys.readouterr()
    gap(monkeypatch, clock, after=3, seconds=math.inf)
    assert cli.main(args) == 5
    err = capsys.readouterr().err.splitlines()
    assert "BLIND: 3 question(s) ran on keywords alone, the meaning search was away: q4, q5, c1" in err
    assert not [x for x in err if x.startswith("RATCHET")], "half a search was held to the series"
    assert series.read_bytes() == kept, "the run's row is in the series, where the ratchet compares later runs with it"
    assert sum(clock.slept) == memory.BENCH_WAIT == 90.0 and max(clock.slept) == 2.0     # in all, not for each question
    assert cli.main([*args, "--json"]) == 5
    said = capsys.readouterr()
    assert json.loads(said.out)["away"] == ["q1", "q2", "q3", "q4", "q5", "c1"] and "BLIND: 6 question(s)" in said.err
    assert series.read_bytes() == kept


def test_the_wait_counts_the_asks_themselves_so_a_slow_index_cannot_stretch_it(tmp_path, monkeypatch):
    s, rows, qfile = bench_layer(tmp_path)
    halves(monkeypatch, rows[:4], rows[4:24])
    serving(s)
    clock = Clock(monkeypatch)
    gap(monkeypatch, clock, after=0, seconds=math.inf, state="index-timeout", costs=5.0)        # each ask waits its 5 s for nothing
    t = clock.now
    got = memory.bench(s, qfile)
    assert got["away"] == ["q1", "q2", "q3", "q4", "q5", "c1"]
    assert clock.now - t <= memory.BENCH_WAIT + 6 * 5.0 + 5.0, "the wait is over within its 90 s, then each question is asked once"


def test_a_dated_search_left_on_keywords_alone_is_named_too(tmp_path, monkeypatch, capsys):
    """The weekly run asks the dated questions once more with their day: a number of that run like any other."""
    s, qfile = questions(tmp_path)
    monkeypatch.setattr(memory, "meaning", lambda s, q, **wait: ("ok", []))
    serving(s)
    clock, args = Clock(monkeypatch), bench_args(s, tmp_path, qfile)
    whole = memory.bench(s, qfile, days=True)
    assert whole["away"] == [] and whole["dated"]["questions"] == 4
    gap(monkeypatch, clock, after=7, seconds=10)                                         # gone once the seven plain searches are done
    assert memory.bench(s, qfile, days=True) == whole and sum(clock.slept) == 10
    gap(monkeypatch, clock, after=8, seconds=math.inf)
    got = memory.bench(s, qfile, days=True)
    assert got["away"] == ["q2", "q3", "e1"] and cli.main(args) == 5
    assert "the meaning search was away: " in capsys.readouterr().err


@pytest.mark.parametrize("status, state", [(None, "no-index"), ({"key": False}, "no-key"), ({"vectors": 0}, "empty")])
def test_an_install_with_no_meaning_search_is_scored_on_keywords_and_is_not_blind(tmp_path, monkeypatch, capsys, status, state):
    """No yerk-index at all, one with no key (the free path), one whose first vectors are not in yet: nothing went away."""
    s, rows, qfile = bench_layer(tmp_path)
    real = memory.meaning
    halves(monkeypatch, rows[:4], [])
    monkeypatch.setattr(memory, "meaning", real)
    if status is not None:
        serving(s, **status)
    clock = Clock(monkeypatch)
    got = memory.bench(s, qfile)
    assert memory.ranked(s, "kettle")["meaning"] == state
    assert got["away"] == [] and clock.slept == [] and got["top_k"] == 2                # notes 02 and 01, which the keywords hold
    (qfile.parent / "recall-questions.json").write_text(json.dumps({"questions": [
        q for q in json.loads(qfile.read_text())["questions"] if not q.get("control")]}))       # the control is the meaning half's find
    assert cli.main(bench_args(s, tmp_path, qfile)) == 0 and "BLIND" not in capsys.readouterr().err
    assert len((tmp_path / "state" / "memory" / "recall-bench.jsonl").read_text().splitlines()) == 1 and clock.slept == []


# T4: the state, and its one log line a restart
def test_a_search_says_its_meaning_halfs_state_and_an_index_that_went_away_is_logged_once(tmp_path, monkeypatch, caplog):
    s, rows, qfile = bench_layer(tmp_path)
    halves(monkeypatch, rows[:4], rows[4:24])
    now = ["ok"]
    monkeypatch.setattr(memory, "meaning", lambda s, q, **wait: (now[0], []))

    def asks(state: str, n: int) -> list[str]:
        """The log lines of n searches while the half is in `state`, each search saying it."""
        now[0] = state
        caplog.clear()
        assert [memory.ranked(s, "kettle")["meaning"] for _ in range(n)] == [state] * n
        return [r.getMessage() for r in caplog.records if r.name == "yerk.memory"]
    with caplog.at_level(logging.INFO, logger="yerk.memory"):
        assert asks("no-index", 3) == []                                                 # no status file: none was ever here, so none is gone
        serving(s)
        assert asks("ok", 1) == asks("no-key", 2) == asks("empty", 2) == []
        for state in KIN:
            assert asks(state, 2) == [f"recall: meaning search skipped ({state}); keywords only for this query"] * 2
        gone = asks("no-index", 5)
        assert len(gone) == 1 and gone[0].startswith("recall: meaning search skipped (no-index); ")     # once a restart
        assert asks("no-index", 5) == [] and asks("ok", 1) == []                         # the same gap, then its end
        assert asks("no-index", 5) == gone                                               # the next restart says it again
    assert memory.ranked(s, "kettle", wide=False)["meaning"] == "off"                    # the exact half alone, as it was asked
    assert {state for state in STATES if state in memory.AWAY} == {"no-index", *KIN}
    assert sorted(memory.recall(s, "kettle")) == ["hits", "ok", "status"]                # what a room is handed is as it was


# T5: a fact counts more
def test_a_fact_cards_line_comes_before_a_notes_of_equal_rank_and_a_facts_folder_elsewhere_is_a_note(tmp_path):
    also = tmp_path / "box" / "facts"
    also.mkdir(parents=True)
    s = memory.settings(tmp_path / "private", tmp_path / "state", {"timezone": "UTC", "also": [str(also)]})
    weight = memory.record(s, datetime(2026, 10, 22, 12, tzinfo=timezone.utc))

    def hit(cid: int, path: Path) -> dict:
        return {"id": cid, "path": str(path), "line": 1, "lines": "1-1", "text": f"t{cid}", "score": 0.9}
    card, note = s.root / "facts" / "lamp.md", s.root / "lamp-notes.md"
    both = [hit(1, note), hit(2, card)]                                     # the note first in both lists, the card second
    assert [h["id"] for h in memory.fuse(both, both, 6, keep=0, weight=weight)] == [2, 1]
    assert [h["id"] for h in memory.fuse(both, [], 6, keep=0, weight=weight)] == [2, 1]       # and on the exact half alone
    assert weight(hit(1, card)) == memory.FACT == 1.5 and weight(hit(1, note)) == 1.0
    for other in (also / "lamp.md", s.root / "trips" / "facts" / "lamp.md", s.root / "facts.md", s.root / "facts" / "old" / "lamp.md",
                  s.root / "facts" / "lamp.txt", tmp_path / "private" / "facts" / "lamp.md"):
        assert weight(hit(1, other)) == 1.0, other                                            # no card the curation sweeps
        both = [hit(1, note), hit(2, other)]
        assert [h["id"] for h in memory.fuse(both, both, 6, keep=0, weight=weight)] == [1, 2], other


# T6: a copy gives up its place
SAID = "the spare key of the garden shed hangs behind the blue door"            # ten words of its own
COPY = "Reminder: " + SAID + " since spring"                                    # the same again
OTHERS = ("lamp oil and matches are kept in a tin under the kitchen sink", "bus nine leaves from platform four at seven each weekday morning",
          "a recipe wants two eggs flour milk butter and one pinch salt", "piano lessons moved to tuesdays after school from next month on",
          "our boiler was serviced last autumn by somebody from Example Heating")


def said(*texts: str) -> list[dict]:
    """Hits that say these, best first, each in a file of its own."""
    return [{"id": i, "path": f"/n{i}.md", "line": 1, "lines": "1-1", "text": t, "score": 1.0 - i / 100} for i, t in enumerate(texts, 1)]


def ids(hits: list[dict]) -> list[int]:
    return [h["id"] for h in hits]


def test_a_hit_that_says_again_what_one_above_it_says_makes_room_for_the_next(tmp_path, monkeypatch):
    rows = said(SAID, COPY, *OTHERS)
    assert ids(memory.fuse(rows, rows, 2)) == [1, 3] and ids(memory.fuse(rows, rows, 6)) == [1, 3, 4, 5, 6, 7]     # the third is in
    pair = rows[:2]
    assert ids(memory.fuse(pair, pair, 6)) == [1, 2]                                  # no next one: nothing is dropped
    assert ids(memory.fuse(rows[:6], rows[:6], 6)) == [1, 2, 3, 4, 5, 6]              # six for six places, each at its own rank
    twice = said(SAID, COPY, COPY + " too", *OTHERS[:4])
    assert ids(memory.fuse(twice, twice, 6)) == [1, 2, 4, 5, 6, 7]                    # one place left over: the better copy has it
    by_meaning = [rows[1], rows[0], *rows[2:]]                                        # the copy is the meaning search's own first hit
    assert set(ids(memory.fuse(rows, by_meaning, 2))) == {1, 2} and 2 in ids(memory.fuse(rows, by_meaning, 6))       # held: it stays
    words_first, meaning_first = [rows[2], rows[0], *rows[3:]], [rows[1], rows[0], *rows[2:]]        # a held copy that ranks last of all,
    low = memory.fuse(words_first, meaning_first, 6, weight=lambda h: memory.RECORD if h["id"] == 2 else 1.0)     # a stored message
    assert ids(low)[0] == 1 and ids(low)[-1] == 2 and len(low) == 6                   # takes no place from the better one above it
    assert ids(memory.fuse(rows, rows, 7)) == [1, 2, 3, 4, 5, 6, 7] == ids(memory.fuse(rows, rows, 20))     # past the first six: as it was
    assert ids(memory.fuse(rows, [], 2, weight=lambda h: 1.0)) == [1, 2]              # by the words alone nobody measured it: as it was
    brief = said("shed key blue door", "shed key blue door", "lamp oil tin sink", "bus nine")      # under eight words: no measure of a copy
    assert ids(memory.fuse(brief, brief, 2)) == [1, 2]
    half = said(SAID, "the spare key of the garden gate is under a pot near our old green bench", *OTHERS)     # five of its words, not sixty percent
    assert ids(memory.fuse(half, half, 2)) == [1, 2]


def test_what_every_line_of_a_rooms_log_shares_makes_no_copy_of_two_things_said():
    """A day-log line's time, room, author and marks: with them two short messages of one room share most of their words."""
    line = "- 09:{}:05+00:00 den#discord:100200300 owner@someone: {} [c:private] [m:{}]".format
    for one, two in (("is the blue kettle fixed", "swimming ends when tonight exactly"),
                     ("is the blue kettle back from the repair shop", "what is the time of the swimming class tonight")):
        rows = said(line(11, one, 71), line(12, two, 72), *OTHERS)
        assert ids(memory.fuse(rows, rows, 2)) == [1, 2], one
    again = said(line(11, SAID, 71), f"notes of the day\n{line(12, SAID, 72)}", *OTHERS)                  # the same thing said twice still is one
    assert ids(memory.fuse(again, again, 2)) == [1, 3]


def test_the_copy_stands_in_the_twelve_a_room_is_given_below_the_six(tmp_path, monkeypatch):
    s, rows, _ = bench_layer(tmp_path)
    pick = [dict(rows[i], text=t) for i, t in enumerate((SAID, COPY, *OTHERS))]
    halves(monkeypatch, pick, pick)
    stems = [Path(h["path"]).stem for h in memory.ranked(s, "shed key", 12)["hits"]]
    assert stems == ["n00", "n02", "n03", "n04", "n05", "n06", "n01"]                 # out of the six, never out of reach
    assert [Path(h["path"]).stem for h in memory.ranked(s, "shed key", 6)["hits"]] == stems[:6]


# T7: no night skipped
def last(state: Path, *days: str) -> None:
    (state / curate.LAST).write_text(json.dumps({"at": NOW - 86400, "days": list(days)}))


def test_a_missed_night_is_made_up_by_the_next_the_newest_seven_days_at_most(layer):  # noqa: F811
    priv, state, s, log = layer
    last(state, "2026-10-17", "2026-10-18")                                              # the night that should have read Oct 19 never ran
    calls: list = []
    r = curate.run(priv, state, now=NOW, model=fake([], calls))
    assert r["days"] == ["2026-10-19", "2026-10-20"] and "green tea" in calls[0][0] and "new job" in calls[0][0]
    assert json.loads((state / curate.LAST).read_text())["days"] == r["days"] and r["checked"] == []
    assert curate.run(priv, state, now=NOW + 86400, model=fake([], []))["days"] == ["2026-10-21"]        # each day once
    assert curate.run(priv, state, now=NOW + 90000, model=fake([], []))["days"] == ["2026-10-21"]        # run again that day: as it was
    last(state, "2026-10-11")                                                            # nine nights missed
    r = curate.run(priv, state, now=NOW, model=fake([], []))
    assert r["days"] == [f"2026-10-{d}" for d in range(14, 21)]
    assert r["checked"] == ["not curated: 2026-10-12 to 2026-10-13, which no run has read: yerk curate --since 2026-10-12"]      # not in silence
    r = curate.run(priv, state, since="2026-10-12", now=NOW, model=fake([], []))
    assert r["days"] == [f"2026-10-{d}" for d in range(12, 21)] and r["checked"] == []
    last(state, "2026-10-18")
    r = curate.run(priv, state, since="2026-10-20", now=NOW, model=fake([], []))         # a range by hand that starts past the gap
    assert r["days"] == ["2026-10-20"] and r["checked"] == ["not curated: 2026-10-19, which no run has read: yerk curate --since 2026-10-19"]


@pytest.mark.parametrize("text", [None, "not json", "[]", "{}", '{"days": []}', '{"days": ["yesterday"]}', '{"days": 7}', '{"days": ["2026-10-30"]}'])
def test_with_no_day_on_file_a_run_reads_yesterday_alone_and_the_next_goes_on_from_there(layer, text):  # noqa: F811
    priv, state, s, log = layer
    if text is not None:
        (state / curate.LAST).write_text(text)
    assert curate.run(priv, state, now=NOW, model=fake([], []))["days"] == ["2026-10-20"]
    assert curate.run(priv, state, now=NOW + 3 * 86400, model=fake([], []))["days"] == ["2026-10-21", "2026-10-22", "2026-10-23"]


def test_a_run_that_dies_leaves_its_day_to_the_next(layer, capsys):  # noqa: F811
    priv, state, s, log = layer
    last(state, "2026-10-18")
    before = (state / curate.LAST).read_bytes()

    def dies(prompt, tools):
        raise RuntimeError("account two has a worker running")
    with pytest.raises(RuntimeError):
        curate.run(priv, state, now=NOW - 86400, model=dies)                             # the night that should read Oct 19
    assert (state / curate.LAST).read_bytes() == before
    assert curate.run(priv, state, now=NOW, model=fake([], []))["days"] == ["2026-10-19", "2026-10-20"]


# T8: the account is waited for
def turn(monkeypatch, *busy: set[str]) -> tuple[list[float], list[dict]]:
    """The accounts at work at each look (the last for good), the sleeps between and the turns that ran."""
    looks, slept, ran = list(busy), list[float](), list[dict]()
    monkeypatch.setattr(curate, "busy", lambda state: looks.pop(0) if len(looks) > 1 else looks[0])
    monkeypatch.setattr(curate.time, "sleep", slept.append)
    monkeypatch.setattr(curate.subprocess, "run", lambda argv, env, **k: ran.append(env) or subprocess.CompletedProcess(argv, 0, '{"type": "result", "subtype": "success", "result": "ok"}', ""))
    return slept, ran


def test_an_account_at_work_is_waited_for_a_look_a_minute_and_used_once_free(layer, monkeypatch, caplog):  # noqa: F811
    priv, state, s, log = layer
    slept, ran = turn(monkeypatch, {"two"}, {"two"}, {"two"}, set())
    with caplog.at_level(logging.INFO, logger="yerk.curate"):
        assert curate.ask(priv, state, {"account": "two"}, "p", "") == "ok"
    assert slept == [60.0] * 3 and ran[0]["CLAUDE_CONFIG_DIR"].endswith(".claude-two")                  # the one it names, never another
    assert len(caplog.records) == 1 and "account two" in caplog.records[0].getMessage() and "60 minutes" in caplog.records[0].getMessage()
    slept, ran = turn(monkeypatch, {"one", "two"}, {"one"})                              # none named: the first that is free
    assert curate.ask(priv, state, {}, "p", "") == "ok" and slept == [60.0] and ran[0]["CLAUDE_CONFIG_DIR"].endswith(".claude-two")


def test_an_account_that_never_frees_gives_the_same_error_after_the_wait_and_at_once_with_none(layer, monkeypatch, caplog):  # noqa: F811
    priv, state, s, log = layer
    for conf, minutes in (({}, 60), ({"wait_minutes": 3}, 3), ({"wait_minutes": 0}, 0)):
        slept, ran = turn(monkeypatch, {"one", "two"})
        with pytest.raises(RuntimeError, match="^account two has a worker running$"):
            curate.ask(priv, state, {"account": "two", **conf}, "p", "")
        with pytest.raises(RuntimeError, match="^every account has a worker running$"):
            curate.ask(priv, state, {**conf}, "p", "")
        assert slept == [60.0] * minutes * 2 and ran == []
    assert len([r for r in caplog.records if r.name == "yerk.curate"]) == 4              # one a wait, none where there was no wait


def test_a_night_waits_its_minutes_once_however_many_turns_it_takes(layer, monkeypatch):  # noqa: F811
    """The unit stops a run at its time limit, so the wait is the run's, not each turn's."""
    priv, state, s, log = layer
    (priv / "yerkd.toml").write_text((priv / "yerkd.toml").read_text() + "wait_minutes = 3\n")
    slept, ran = turn(monkeypatch, {"one", "two"}, {"one", "two"}, set(), {"one", "two"})        # free for the first turn, then taken for good
    with pytest.raises(RuntimeError, match="every account has a worker running"):
        curate.run(priv, state, now=NOW)
    assert slept == [60.0] * 3 and len(ran) == 1 and not (state / curate.LAST).exists()


# T9: a curate whose bench was away
AWAY = {"ok": True, "top_k": 10, "top_1": 5, "blind": [], "away": ["q1", "q2", "q3"]}
WHOLE = {"ok": True, "top_k": 10, "top_1": 5, "blind": [], "away": []}


@pytest.mark.parametrize("runs", [[AWAY], [WHOLE, AWAY]], ids=["before the lines", "with the lines on trial"])
def test_a_curate_whose_bench_was_away_lands_nothing_and_says_so(layer, monkeypatch, capsys, runs):  # noqa: F811
    priv, state, s, log = layer
    turns, line, card = iter(runs), proposals(s)[0], s.root / "facts" / "ada.md"
    before = card.read_text()
    monkeypatch.setattr(curate.memory, "bench", lambda s: next(turns))
    monkeypatch.setattr(curate, "taken", lambda s, cards: True)
    monkeypatch.setattr(curate, "ask", lambda private, state, conf, p, tools: line if "=== proposed" not in p else f"KEEP {line}")
    monkeypatch.setattr(curate.time, "time", lambda: NOW)
    assert curate.main(priv, state) == 1
    out = capsys.readouterr().out
    assert "checked: nothing landed: the bench ran on keywords alone for 3 question(s), the meaning search was away\n" in out
    assert card.read_text().replace("\n", "") == before.replace("\n", "") and "landed: " not in out.replace("nothing landed: ", "")
    assert "no bench to hold" not in out and "did not take" not in out                   # which of the two it was
    assert out.count("bench: top ") == len(runs) - 1                                     # no number for the run that was away


def test_a_second_bench_that_missed_a_control_is_not_called_an_index_that_took_nothing_in(layer, monkeypatch):  # noqa: F811
    priv, state, s, log = layer
    turns, line = iter([WHOLE, {**WHOLE, "blind": ["control-1"]}]), proposals(s)[0]
    monkeypatch.setattr(curate.memory, "bench", lambda s: next(turns))
    monkeypatch.setattr(curate, "taken", lambda s, cards: True)
    r = curate.run(priv, state, now=NOW, model=fake([line, f"KEEP {line}"], []))
    assert r["landed"] == [] and r["checked"] == ["nothing landed: no bench to hold the lines to"]


def test_a_night_whose_bench_was_away_leaves_its_day_to_the_next(layer, monkeypatch):  # noqa: F811
    priv, state, s, log = layer
    last(state, "2026-10-18", "2026-10-19")
    line = proposals(s)[0]
    monkeypatch.setattr(curate.memory, "bench", lambda s: AWAY)
    monkeypatch.setattr(curate, "taken", lambda s, cards: True)
    r = curate.run(priv, state, now=NOW, model=fake([line, f"KEEP {line}"], []))
    assert r["landed"] == [] and r["days"] == ["2026-10-19"] == json.loads((state / curate.LAST).read_text())["days"]     # the last day done with
    monkeypatch.setattr(curate.memory, "bench", lambda s: WHOLE)
    r = curate.run(priv, state, now=NOW + 86400, model=fake([line, f"KEEP {line}"], []))                # Oct 20's notes, late and not lost
    assert r["days"] == ["2026-10-20", "2026-10-21"] and r["landed"] == [line]


def test_an_away_night_with_no_day_on_file_and_a_run_that_reads_no_day_lose_none(layer, monkeypatch):  # noqa: F811
    priv, state, s, log = layer
    line = proposals(s)[0]
    monkeypatch.setattr(curate.memory, "bench", lambda s: AWAY)
    assert curate.run(priv, state, now=NOW, model=fake([line, f"KEEP {line}"], []))["days"] == ["2026-10-19"]        # Oct 20 is still to do
    assert curate.run(priv, state, since="2026-10-21", now=NOW, model=fake([], []))["days"] == ["2026-10-19"]        # the sweep alone
    assert curate.run(priv, state, now=NOW + 86400, model=fake([], []))["days"] == ["2026-10-20", "2026-10-21"]
