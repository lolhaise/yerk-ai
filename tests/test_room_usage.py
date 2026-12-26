"""Checks the `usage` tool and the record under it: how much of the Claude accounts one room used over a day or a week.
Each turn's row in the ledger keeps its own tokens (its result's `usage`) and Claude Code's estimate (the result's running
total_cost_usd less the one before it: the process's own, or on a resume the session's newest row), a settled
worker's row its run's (the last result's modelUsage and total_cost_usd), and Ledger.use sums them by room and account
over a window. The wall a room met (no tool said a room's use, and the ledger and the meters are walled off from rooms) is
now the tool, in the owner's rooms alone: a person's room is refused in one line, the tool is off its allow, and the answer
holds figures only, never a message, a brief or a reply, and no dollar figure: the estimate weighs each account's share."""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any

from yerk_ai import card, daemon, mcp_server, usage, words, workers
from yerk_ai.accounts import Account
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, RoomSpec, Turn, used
from yerk_ai.ledger import Ledger
from yerk_ai.workers import run_use

from fake_channel import ConsoleChannel
from helpers import Driven

EXAMPLE_PRIVATE = Path(__file__).resolve().parents[1] / "examples" / "private"
FAKE = Path(__file__).with_name("fake_claude.py")
NOW = 1_800_000_000.0
DAY = 86400.0
NO_PRICE_WORDS = re.compile(r"dollar|usd|price|api|bill|cost|\$", re.I)    # none in what a room reads of its use


def result(total: float | None, tokens: tuple[int, int, int, int] = (10, 200, 3000, 40)) -> dict[str, Any]:
    """A result event as Claude Code prints one at a turn's end: input, cache writes, cache reads and output."""
    inp, write, read, out = tokens
    return {"type": "result", "subtype": "success", "result": "an answer", "usage": {"input_tokens": inp, "cache_creation_input_tokens": write,
            "cache_read_input_tokens": read, "output_tokens": out}, **({"total_cost_usd": total} if total is not None else {})}


def turn(ev: dict[str, Any] | None) -> Turn:
    t = Turn(started=NOW)
    if ev is not None:
        t.observe(NOW + 1, ev)
    return t


def process(tmp_path: Path, ledger: Ledger | None = None) -> RoomProcess:
    return Driven(RoomSpec(room="example-room", model="fake-model", cwd=tmp_path), _account(tmp_path), tmp_path, ledger=ledger)


def _account(tmp_path: Path) -> Account:
    return Account(name="one", config_dir=tmp_path / "claude-one")


def test_a_turn_keeps_its_own_tokens_and_dollars_measured_from_the_one_before_it(tmp_path):
    assert used(result(0.5)) == {"tokens_in": 210, "tokens_written": 200, "tokens_cached": 3000, "tokens_out": 40}
    assert used(None) == used({"type": "result"}) == {"tokens_in": None, "tokens_written": None, "tokens_cached": None, "tokens_out": None}
    rp = process(tmp_path)                                    # a fresh session: its totals start at nothing
    first, second = turn(result(0.25)), turn(result(0.75))
    assert rp.spend(first) == 0.25 and rp.spend(second) == 0.5 and second.spent == 0.75
    assert rp.spend(turn(None)) is None and rp.spent == 0.75  # no result: nothing said, the next turn measured from the last
    assert rp.spend(turn(result(None))) is None and rp.spent == 0.75
    assert rp.spend(turn(result(0.0))) is None and rp.spent == 0.0   # a crash's zeroed result: not known, never negative
    assert rp.spend(turn(result(0.1))) == 0.1


def test_a_turn_s_row_keeps_its_use_and_running_total_and_the_session_s_newest_is_read_back(tmp_path):
    led = Ledger(tmp_path / "ledger.sqlite")
    rp = process(tmp_path, led)
    rp.session_id = "sid-1"
    t = turn(result(1.5))
    rp.spent = 1.0
    t.usd = rp.spend(t)
    rp.record(t)
    row = led.rows(1)[0]
    assert (row["tokens_in"], row["tokens_cached"], row["tokens_out"], row["usd"], row["spent"]) == (210, 3000, 40, 0.5, 1.5)
    assert led.last_spent("sid-1") == 1.5 and led.last_spent("sid-other") is None


def test_start_measures_a_fresh_session_from_nothing_a_resumed_one_from_its_newest_row_and_a_copy_from_nothing_known(tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    led = Ledger(tmp_path / "ledger.sqlite")

    def make() -> RoomProcess:
        return Driven(RoomSpec(room="example-room", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"),
                           tmp_path, ledger=led)
    with make() as rp:
        sid = rp.start()
        assert rp.spent == 0.0
    led.record(room="example-room", account="one", session_id=sid, started=NOW, ended=NOW, outcome="ok", spent=1.5)
    with make() as rp:
        assert rp.start() == sid and rp.spent == 1.5          # Claude Code restores the session's 1.5: never this turn's
        assert rp.spend(turn(result(1.75))) == 0.25
    with make() as rp:
        rp.start(fork=True)                                   # a copy restores the source's saved totals, whenever saved
        assert rp.spent is None and rp.spend(turn(result(9.0))) is None and rp.spend(turn(result(9.5))) == 0.5


def test_a_crash_s_zeroed_total_is_never_where_the_next_resume_is_measured_from(tmp_path, monkeypatch):
    """A crash's result may carry a zeroed total_cost_usd, and a crashed process saves no totals, so the next resume restores
    the ones saved at the session's last normal exit. Its row keeps no running total: the resume is measured from the row
    before it, its first turn not known or at most its own, never the session's whole earlier spend again."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    led = Ledger(tmp_path / "ledger.sqlite")

    def make() -> RoomProcess:
        return Driven(RoomSpec(room="example-room", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"),
                           tmp_path, ledger=led)

    def run(rp: RoomProcess, ev: dict[str, Any]) -> None:
        t = turn(ev)
        t.usd = rp.spend(t)
        rp.record(t)
    with make() as rp:                                        # two turns, then a normal close: Claude Code saves 2.0
        sid = rp.start()
        run(rp, result(1.0))
        run(rp, result(2.0))
    with make() as rp:                                        # resumed at 2.0: a turn to 2.5, then a crash's zeroed result
        rp.start()
        run(rp, result(2.5))
        run(rp, {**result(0.0), "subtype": "error_during_execution"})
        assert rp.spent == 0.0                                # the rest of this process is measured from it
    assert led.last_spent(sid) == 2.5
    with make() as rp:                                        # resumed again: 2.0 restored, the first turn's own 0.25 on it
        rp.start()
        run(rp, result(2.25))
        run(rp, result(2.5))
    rows = [(r["usd"], r["spent"]) for r in reversed(led.rows(9))]
    assert rows == [(1.0, 1.0), (1.0, 2.0), (0.5, 2.5), (None, None), (None, 2.25), (0.25, 2.5)]


def test_the_ledger_sums_a_rooms_turns_and_workers_by_account_over_a_window(tmp_path):
    led = Ledger(tmp_path / "ledger.sqlite")
    row = {"session_id": "s", "outcome": "ok", "ended": NOW}
    led.record(room="example-room", account="one", started=NOW - 3600, tokens_in=100, tokens_cached=1000, tokens_out=10, usd=0.5, **row)
    led.record(room="example-room", account="two", started=NOW - 7200, tokens_in=50, tokens_cached=0, tokens_out=5, usd=None, **row)
    led.record(room="other-room", account="one", started=NOW - 600, tokens_in=300, tokens_cached=0, tokens_out=30, usd=1.5, **row)
    led.record(room="example-room", account="one", started=NOW - 9 * DAY, tokens_in=999, tokens_cached=0, tokens_out=9, usd=9.0, **row)
    led.record(room="example-room", account="one", started=NOW - 60, **row)        # no use recorded (as before the upgrade): never counted
    led.worker_add(id="w1", room="example-room", account="one", started=NOW - 900)
    led.worker_set("w1", finished=NOW - 300, tokens_in=20, tokens_cached=200, tokens_out=2, usd=0.25)
    rows = led.use(NOW - 7 * DAY, NOW)
    mine = {(r["account"], r["kind"]): r for r in rows if r["room"] == "example-room"}
    assert set(mine) == {("one", "turns"), ("two", "turns"), ("one", "workers")}
    assert (mine["one", "turns"]["n"], mine["one", "turns"]["usd"], mine["two", "turns"]["priced"]) == (1, 0.5, 0)
    assert led.use_from() == NOW - 9 * DAY
    said = usage.room_use(rows, "example-room", 7, NOW - 7 * DAY, NOW, led.use_from(),
                          {"one": {"seven_day": {"pct": 57.6, "resets": NOW + 2 * DAY}}, "two": {"error": "no stream has reported it yet"}}, NOW)
    assert (said["turns"], said["workers"]) == (2, 1) and not {"usd", "unpriced", "share"} & set(said)
    assert said["tokens"] == {"input": 170, "cache_reads": 1200, "output": 17}
    assert said["all_rooms"] == {"turns": 3, "workers": 1}
    one = next(a for a in said["accounts"] if a["name"] == "one")
    assert one["share"] == 33.3 and one["week"] == {"pct": 58, "resets": words.short_when(NOW + 2 * DAY, NOW)}
    assert "week" not in next(a for a in said["accounts"] if a["name"] == "two")
    assert "counted_from" not in said and said["note"] == words.USAGE_NOTE
    late = usage.room_use(rows, "example-room", 7, NOW - 7 * DAY, NOW, NOW - DAY, {}, NOW)
    assert late["counted_from"] == words.day_clock(NOW - DAY, NOW)
    tiny = [{"room": "example-room", "account": "one", "kind": "turns", "n": 1, "tokens_in": 1, "tokens_cached": 0, "tokens_out": 1,
             "usd": 0.00004, "priced": 1}, {**rows[0], "room": "other-room", "usd": 0.00012}]
    assert usage.room_use(tiny, "example-room", 1, NOW - DAY, NOW, NOW - DAY, {}, NOW)["accounts"][0]["share"] == 25.0   # never a cent's rounding
    none = usage.room_use([], "example-room", 1, NOW - DAY, NOW, None, {}, NOW)
    assert none["counted_from"] == words.USAGE_NONE_YET and none["accounts"] == [] and none["turns"] == 0


def test_a_settled_worker_keeps_its_runs_tokens_and_dollars(tmp_path):
    folder = tmp_path / "w1"
    folder.mkdir()
    assert run_use(folder) == {}
    (folder / "stdout.jsonl").write_text("\n".join(json.dumps(e) for e in [
        {"type": "system", "subtype": "init"},
        {"type": "result", "subtype": "success", "result": "done", "total_cost_usd": 1.25,
         "modelUsage": {"model-a": {"inputTokens": 5, "cacheCreationInputTokens": 50, "cacheReadInputTokens": 500, "outputTokens": 7},
                        "model-b": {"inputTokens": 1, "cacheCreationInputTokens": 0, "cacheReadInputTokens": 0, "outputTokens": 2}}}]) + "\n")
    assert run_use(folder) == {"tokens_in": 56, "tokens_written": 50, "tokens_cached": 500, "tokens_out": 9, "usd": 1.25}


def ran(folder: Path, *events: dict[str, Any]) -> Path:
    """A worker's folder whose stdout.jsonl holds `events`, one a line."""
    folder.mkdir()
    (folder / "stdout.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    return folder


def run_result(total: Any, inp: Any = 3) -> dict[str, Any]:
    return {"type": "result", "subtype": "success", "result": "done", "total_cost_usd": total,
            "modelUsage": {"model-a": {"inputTokens": inp, "cacheCreationInputTokens": 0, "cacheReadInputTokens": 0, "outputTokens": 1}}}


def test_a_worker_s_use_is_its_last_result_event_s(tmp_path):
    """A run whose stdout.jsonl holds two result events keeps the last one's figures, its whole run's."""
    f = ran(tmp_path / "w", run_result(0.25, 100), {"type": "assistant", "message": {"content": []}}, run_result(0.75, 7))
    assert run_use(f) == {"tokens_in": 7, "tokens_written": 0, "tokens_cached": 0, "tokens_out": 1, "usd": 0.75}


def test_a_worker_s_total_that_is_no_number_is_no_dollar_figure(tmp_path):
    """A total_cost_usd of true or "0.5" is no estimate, never 1.0."""
    for i, bad in enumerate((True, "0.5", None)):
        assert run_use(ran(tmp_path / f"w{i}", run_result(bad)))["usd"] is None, bad


def test_a_line_that_says_result_but_is_no_result_event_is_passed_over(tmp_path):
    """An event of another type with a "result" key after the run's result (a hook's or a notice's) is not the run's use."""
    f = ran(tmp_path / "w", run_result(0.5), {"type": "system", "subtype": "notice", "result": "said after",
                                              "modelUsage": {"m": {"inputTokens": 999}}, "total_cost_usd": 9.0})
    assert run_use(f) == {"tokens_in": 3, "tokens_written": 0, "tokens_cached": 0, "tokens_out": 1, "usd": 0.5}


def test_run_use_takes_any_shape_a_worker_s_shell_wrote_as_no_use_never_a_raise(tmp_path):
    """A worker's stdout.jsonl sits in its own folder, which its shell writes: a last result whose modelUsage is a list, a
    string or a table of no tables, or whose count is a word, Infinity, a fraction or past 2**53, is no use ({}), never a
    raise; so is a line nested too deep to read."""
    for i, by in enumerate(([{"inputTokens": 1}], "many", {"m": 3}, {"m": {"inputTokens": "many"}}, {"m": {"inputTokens": float("inf")}},
                            {"m": {"inputTokens": 2**70}}, {"m": {"inputTokens": 1e30}}, {"m": {"inputTokens": 2.5}})):
        assert run_use(ran(tmp_path / f"w{i}", {**run_result(0.5), "modelUsage": by})) == {}, by
    (f := tmp_path / "deep").mkdir()
    (f / "stdout.jsonl").write_text('{"type": "result", "result": "x", "modelUsage": ' + "[" * 100000 + "]" * 100000 + "}\n")
    assert run_use(f) == {}


def test_a_negative_total_is_no_dollar_figure(tmp_path):
    assert run_use(ran(tmp_path / "w", run_result(-0.5)))["usd"] is None


def test_a_total_or_a_count_that_is_no_figure_is_never_written_nor_summed(tmp_path):
    """A total that is negative, NaN, infinite or a bool is no total, for a turn (spend: the next turn measured as before) and
    for a worker (no estimate, its tokens kept); a token count that is negative, not finite, a word or past 2**53 makes that
    result's use unknown, so the ledger never writes nor sums it."""
    rp = process(tmp_path)
    for bad in (-3.0, float("nan"), float("inf"), True, "0.5"):
        assert rp.spend(turn(result(bad))) is None and rp.spent == 0.0, bad
    assert rp.spend(turn(result(0.25))) == 0.25
    for bad in (-900, float("nan"), float("inf"), "many", 2**70):
        assert used({**result(0.5), "usage": {"input_tokens": bad}}) == {"tokens_in": None, "tokens_written": None, "tokens_cached": None, "tokens_out": None}, bad
    led = Ledger(tmp_path / "ledger.sqlite")
    for i, total in enumerate((-3.0, float("nan"), float("inf"))):
        use = run_use(ran(tmp_path / f"t{i}", run_result(total)))
        assert use == {"tokens_in": 3, "tokens_written": 0, "tokens_cached": 0, "tokens_out": 1, "usd": None}, total
        led.worker_add(id=f"t{i}", room="example-room", account="one", started=NOW - 900)
        led.worker_set(f"t{i}", finished=NOW - 300, **use)
    for i, count in enumerate((-900, float("nan"), float("inf"), 1e30)):
        assert run_use(ran(tmp_path / f"c{i}", run_result(0.5, count))) == {}, count
    [w] = led.use(NOW - DAY, NOW)
    assert (w["n"], w["tokens_in"], w["usd"], w["priced"]) == (3, 9, None, 0)


def test_a_crash_s_result_keeps_no_use_even_on_a_fresh_session_s_first_turn(tmp_path):
    """Claude Code's crash result (error_during_execution) may carry zeroed usage, total and modelUsage: no known zero is
    kept from it, on a fresh session's first turn (0.0 measured from 0.0 is no fall) nor for a worker."""
    led = Ledger(tmp_path / "ledger.sqlite")
    rp = process(tmp_path, led)
    rp.session_id = "sid-fresh"
    t = turn({**result(0.0, (0, 0, 0, 0)), "subtype": "error_during_execution", "is_error": True})
    t.usd = rp.spend(t)
    rp.record(t)
    row = led.rows(1)[0]
    assert (row["outcome"], row["usd"], row["spent"], row["tokens_in"], row["tokens_out"]) == ("error", None, None, None, None)
    assert led.last_spent("sid-fresh") is None
    crash = {**run_result(0.0, 0), "subtype": "error_during_execution", "is_error": True}
    assert run_use(ran(tmp_path / "w", run_result(0.5), crash)) == {}


def test_a_worker_s_use_is_read_from_the_end_of_its_stdout_never_past_its_last_8_mib(tmp_path):
    """run_use reads back from the file's end by blocks: 20 MiB of other events before the result still give it, and a run
    whose only result lies before its last 8 MiB gives none."""
    other = (json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "x" * 1000}]}}) + "\n").encode()
    filler = other * (20 * 1024 * 1024 // len(other) + 1)
    last = (json.dumps(run_result(0.5)) + "\n").encode()
    (f := tmp_path / "w1").mkdir()
    (f / "stdout.jsonl").write_bytes(filler + last)
    assert run_use(f) == {"tokens_in": 3, "tokens_written": 0, "tokens_cached": 0, "tokens_out": 1, "usd": 0.5}
    (g := tmp_path / "w2").mkdir()
    (g / "stdout.jsonl").write_bytes(last + filler)
    assert run_use(g) == {}


def test_a_turn_s_total_of_true_is_no_dollar_figure_and_moves_nothing(tmp_path):
    """A result whose total_cost_usd is a bool is no estimate: the turn has none and the next is measured as before."""
    rp = process(tmp_path)
    t = Turn(started=1.0)
    t.observe(2.0, {"type": "result", "subtype": "success", "result": "x", "total_cost_usd": True})
    assert rp.spend(t) is None and rp.spent == 0.0


def asked(tmp_path: Path, monkeypatch: Any, *texts: str) -> tuple[list[Turn], Ledger]:
    """Turns asked through read_turn and record on the fake, each a fixture of result events that carry use (tests/fixtures)."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    monkeypatch.setenv("FAKE_CLAUDE_MARK", str(tmp_path / "mark"))
    led = Ledger(tmp_path / "ledger.sqlite")
    with Driven(RoomSpec(room="example-room", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"), tmp_path,
                     ledger=led) as rp:
        rp.start()
        return [rp.ask(t) for t in texts], led


def test_a_real_turn_keeps_its_dollars_on_its_row(tmp_path, monkeypatch):
    """Two turns asked through read_turn, their results saying a running total: each row has its own 0.125."""
    (first, second), led = asked(tmp_path, monkeypatch, "FIXTURE:use-first", "FIXTURE:use-second")
    assert (first.usd, second.usd) == (0.125, 0.125)
    assert [(r["usd"], r["spent"], r["tokens_in"]) for r in reversed(led.rows(2))] == [(0.125, 0.125, 1100), (0.125, 0.25, 1100)]


def test_an_error_turn_s_total_is_read_too(tmp_path, monkeypatch):
    """A turn that ended in an error (Claude Code's overloaded result) has its own figure, so the next good turn holds only its own."""
    turns, _ = asked(tmp_path, monkeypatch, "FIXTURE:use-first", "FIXTURE:use-overloaded", "FIXTURE:use-third")
    assert [t.outcome == "ok" for t in turns] == [True, False, True]
    assert [t.usd for t in turns] == [0.125, 0.125, 0.125]


def test_a_worker_counts_in_the_window_it_finished_in(tmp_path):
    """A worker started before the window and finished inside it is in it; one finished before the window is not."""
    led = Ledger(tmp_path / "ledger.sqlite")
    led.worker_add(id="w-long", room="room-a", account="acct-a", started=NOW - 9 * DAY)
    led.worker_set("w-long", finished=NOW - 600, tokens_in=10, tokens_cached=0, tokens_out=1, usd=0.5)
    led.worker_add(id="w-old", room="room-a", account="acct-a", started=NOW - 2 * DAY)
    led.worker_set("w-old", finished=NOW - 8 * DAY + 1, tokens_in=10, tokens_cached=0, tokens_out=1, usd=0.25)   # the clock moved
    [w] = [r for r in led.use(NOW - 7 * DAY, NOW) if r["kind"] == "workers"]
    assert (w["n"], w["usd"]) == (1, 0.5)


def test_the_window_s_end_is_its_own(tmp_path):
    """A turn after `until` is never in the window."""
    led = Ledger(tmp_path / "ledger.sqlite")
    row = {"session_id": "s", "outcome": "ok", "ended": NOW}
    led.record(room="room-a", account="acct-a", started=NOW - 2 * DAY, tokens_in=1, tokens_cached=0, tokens_out=1, usd=0.5, **row)
    led.record(room="room-a", account="acct-a", started=NOW - 3600, tokens_in=1, tokens_cached=0, tokens_out=1, usd=4.0, **row)
    [t] = led.use(NOW - 7 * DAY, NOW - DAY)
    assert (t["n"], t["usd"]) == (1, 0.5)


def test_the_record_begins_at_the_first_turn_with_its_use(tmp_path):
    """Turns from before the upgrade (no use recorded) never move where the record begins."""
    led = Ledger(tmp_path / "ledger.sqlite")
    row = {"session_id": "s", "outcome": "ok", "ended": NOW}
    led.record(room="room-a", account="acct-a", started=NOW - 20 * DAY, **row)
    led.record(room="room-a", account="acct-a", started=NOW - 3 * DAY, tokens_in=1, tokens_cached=0, tokens_out=1, usd=0.5, **row)
    assert led.use_from() == NOW - 3 * DAY


def test_the_record_begins_at_the_earliest_row_with_use_a_worker_s_too(tmp_path):
    """A worker that finished with its use before the first turn with use begins the record, so `counted_from` says so;
    one with no use recorded never moves it."""
    led = Ledger(tmp_path / "ledger.sqlite")
    led.record(room="example-room", account="one", session_id="s", started=NOW - 2 * DAY, ended=NOW, outcome="ok",
               tokens_in=1, tokens_cached=0, tokens_out=1, usd=0.5)
    led.worker_add(id="w-early", room="example-room", account="one", started=NOW - 6 * DAY)
    led.worker_set("w-early", finished=NOW - 5 * DAY, tokens_in=10, tokens_cached=0, tokens_out=1, usd=0.25)
    led.worker_add(id="w-none", room="example-room", account="one", started=NOW - 20 * DAY)
    led.worker_set("w-none", finished=NOW - 19 * DAY)
    assert led.use_from() == NOW - 5 * DAY
    said = usage.room_use(led.use(NOW - 7 * DAY, NOW), "example-room", 7, NOW - 7 * DAY, NOW, led.use_from(), {}, NOW)
    assert (said["turns"], said["workers"], said["counted_from"]) == (1, 1, words.day_clock(NOW - 5 * DAY, NOW))


def room(tmp_path: Path) -> Yerkd:
    private = tmp_path / "private"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (state := tmp_path / "state").mkdir(parents=True)
    y = Yerkd(private, state)
    y.add_room("example-room", ConsoleChannel())
    return y


def test_the_tool_answers_an_owner_room_with_figures_alone_and_refuses_a_persons_room(tmp_path):
    y = room(tmp_path)
    now = time.time()
    y.ledger.record(room="example-room", account="one", session_id="s", started=now - 600, ended=now, outcome="ok",
                    tokens_in=10, tokens_cached=100, tokens_out=1, usd=0.25)
    r = asyncio.run(y.tool_usage("example-room", "", 1))
    assert r["ok"] and r["room"] == "example-room" and r["days"] == 1 and r["turns"] == 1 and next(a for a in r["accounts"] if a["name"] == "one")["share"] == 100.0
    assert asyncio.run(y.tool_usage("example-room", "", 400)) == {"ok": False, "error": words.USAGE_DAYS_OUT.format(most=daemon.USAGE_DAYS)}
    assert asyncio.run(y.tool_usage("example-room", "no-such-room", 7)) == {
        "ok": False, "error": words.USAGE_NO_ROOM.format(name="no-such-room", rooms=", ".join(sorted(y.room_confs)))}
    said = json.dumps(r)
    assert all(k not in said for k in ("session_id", "brief", "inbound", "result")), said    # figures only
    assert "mcp__yerk__usage" in daemon.OWNER_TOOLS and "mcp__yerk__usage" in y.spec_for("example-room").settings["permissions"]["allow"]
    y.room_confs["example-room"] = {**y.room_confs["example-room"], "privacy": "family", "people": [31]}
    assert asyncio.run(y.tool_usage("example-room", "", 7)) == {"ok": False, "error": words.USAGE_OWNER_ONLY}
    assert asyncio.run(y.tool_usage("example-room", "other-room", 7)) == {"ok": False, "error": words.USAGE_OWNER_ONLY}
    assert "mcp__yerk__usage" not in y.spec_for("example-room").settings["permissions"]["allow"]
    assert card.step("mcp__yerk__usage", {"room": "example-room", "days": 7}) == words.STEP["usage"]


def test_what_a_room_reads_of_its_use_holds_no_dollar_figure_and_each_account_s_part_of_its_week(tmp_path):
    """The answer, its note, the tool's description and the ability's `what` say no dollar figure and no price word: each
    account's `share` is the room's part of the use Yerk recorded there (the estimate its weight, tokens in and out where
    no row has one), and its `part` that share of the account's week as last read."""
    rows = [{"room": "room-a", "account": "acct-1", "kind": "turns", "n": 40, "tokens_in": 100000, "tokens_cached": 3000000, "tokens_out": 50000,
             "usd": 6.0, "priced": 40},
            {"room": "room-a", "account": "acct-1", "kind": "workers", "n": 2, "tokens_in": 40000, "tokens_cached": 400000, "tokens_out": 2000,
             "usd": 3.0, "priced": 2},
            {"room": "room-b", "account": "acct-1", "kind": "turns", "n": 90, "tokens_in": 1, "tokens_cached": 0, "tokens_out": 1, "usd": 21.0, "priced": 89},
            {"room": "room-a", "account": "acct-2", "kind": "turns", "n": 5, "tokens_in": 9000, "tokens_cached": 0, "tokens_out": 1000, "usd": None, "priced": 0},
            {"room": "room-b", "account": "acct-2", "kind": "turns", "n": 5, "tokens_in": 25000, "tokens_cached": 0, "tokens_out": 5000, "usd": None, "priced": 0}]
    weeks = {"acct-1": {"seven_day": {"pct": 52, "resets": NOW + 2 * DAY}}, "acct-2": {"seven_day": {"pct": 18.2, "resets": NOW + 4 * DAY}}}
    said = usage.room_use(rows, "room-a", 7, NOW - 7 * DAY, NOW, NOW - 30 * DAY, weeks, NOW)
    assert list(said) == ["ok", "room", "days", "since", "until", "turns", "workers", "tokens", "all_rooms", "accounts", "note"]
    assert (said["turns"], said["workers"], said["all_rooms"]) == (45, 2, {"turns": 140, "workers": 2})
    assert said["tokens"] == {"input": 149000, "cache_reads": 3400000, "output": 53000}
    assert said["accounts"] == [
        {"name": "acct-1", "turns": 40, "workers": 2, "share": 30.0, "week": {"pct": 52, "resets": words.short_when(NOW + 2 * DAY, NOW)}, "part": 15.6},
        {"name": "acct-2", "turns": 5, "workers": 0, "share": 25.0, "week": {"pct": 18, "resets": words.short_when(NOW + 4 * DAY, NOW)}, "part": 4.5}]
    assert all(a["part"] == round(a["share"] * a["week"]["pct"] / 100, 1) for a in said["accounts"])
    y = room(tmp_path)
    tools = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    what = tomllib.loads((EXAMPLE_PRIVATE.parents[1] / "abilities.toml").read_text())["abilities"]["room-usage"]["what"]
    for text in (json.dumps(said), json.dumps(usage.room_use(rows, "room-b", 1, NOW - DAY, NOW, None, {}, NOW)), words.USAGE_NOTE,
                 str(tools["usage"].description), what):
        assert not NO_PRICE_WORDS.findall(text), (NO_PRICE_WORDS.findall(text), text[:200])


def test_days_not_given_reads_a_week_and_a_number_outside_1_to_31_is_refused_in_one_line(tmp_path):
    y = room(tmp_path)
    assert asyncio.run(y.tool_usage("example-room"))["days"] == 7
    assert [asyncio.run(y.tool_usage("example-room", "", n))["days"] for n in (1, 31)] == [1, 31]
    for bad in (0, -1, 32, True):
        assert asyncio.run(y.tool_usage("example-room", "", bad)) == {"ok": False, "error": words.USAGE_DAYS_OUT.format(most=daemon.USAGE_DAYS)}, bad
    assert "\n" not in words.USAGE_DAYS_OUT


def test_the_window_s_times_say_their_date_for_any_day_but_today():
    """`since`, `until` and `counted_from` say the date for any other day: a bare weekday would read a week ago as today's."""
    t = datetime(2030, 6, 20, 15, 33).timestamp()
    assert [words.day_clock(x, t) for x in (t, t - DAY, t - 7 * DAY)] == ["15:33", "Jun 19 15:33", "Jun 13 15:33"]
    said = usage.room_use([], "example-room", 7, t - 7 * DAY, t, t - 2 * DAY, {}, t)
    assert (said["since"], said["until"], said["counted_from"]) == ("Jun 13 15:33", "15:33", "Jun 18 15:33")


def test_a_result_with_no_figures_is_unknown_use_never_zero_and_moves_no_record_s_start(tmp_path):
    """A last result with no modelUsage, or an empty one, gave no figure: the worker's row keeps no use, never a zero that would
    count as a run of no tokens and begin the record at its finish (Ledger.use_from)."""
    from types import SimpleNamespace
    from yerk_ai.workers import Workers
    led = Ledger(tmp_path / "ledger.sqlite")
    for i, shape in enumerate(("missing", None, [], "", {})):
        ev = {k: v for k, v in run_result(0.5).items() if k != "modelUsage"} | ({} if shape == "missing" else {"modelUsage": shape})
        folder = ran(tmp_path / f"w{i}", ev)
        assert run_use(folder) == {}, shape
        led.worker_add(id=f"w{i}", room="example-room", account="one", started=NOW - 900)
        led.worker_set(f"w{i}", finished=NOW - 300)
        asyncio.run(Workers.keep_use(SimpleNamespace(ledger=led), f"w{i}", folder))
        assert led.worker_get(f"w{i}")["tokens_in"] is None, shape
    assert led.use_from() is None and led.use(NOW - 7 * DAY, NOW) == []
    assert words.USAGE_NOTE.endswith("A reply or a worker Claude Code gave no figure for is counted as unknown, not as zero")


def test_the_tool_hands_any_days_to_its_rule_which_answers_in_its_one_line(tmp_path, monkeypatch):
    """A word, a fraction and true each get USAGE_DAYS_OUT's one line, never the server's own four, nor true read as 1; null reads 7."""
    y = room(tmp_path)
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "example-room")
    server = mcp_server.build(y, y.port, y.hook)

    def call(**args: Any) -> dict:
        got = asyncio.run(server.call_tool("usage", args))
        return json.loads((got[0] if isinstance(got, tuple) else got)[0].text)
    for bad in (True, 7.5, "a week"):
        assert call(days=bad) == {"ok": False, "error": words.USAGE_DAYS_OUT.format(most=daemon.USAGE_DAYS)}, bad
    assert call(days=None)["days"] == call()["days"] == 7 and call(days=3)["days"] == 3


def test_a_result_line_a_block_boundary_cuts_is_still_read_whole(tmp_path):
    use = {"type": "result", "subtype": "success", "total_cost_usd": 0.5,
           "modelUsage": {"m": {"inputTokens": 3, "cacheCreationInputTokens": 0, "cacheReadInputTokens": 0, "outputTokens": 1}}}
    other = (json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "x" * 500}]}}) + "\n").encode()
    long = (json.dumps({**use, "result": "y" * (2 * workers.TAIL_BLOCK)}) + "\n").encode()          # spans three blocks
    (a := tmp_path / "a").mkdir()
    (a / "stdout.jsonl").write_bytes(other * 10 + long)
    line = (json.dumps({**use, "result": "done"}) + "\n").encode()
    pad, head, tail = workers.TAIL_BLOCK - len(line) // 2, b'{"type": "assistant", "t": "', b'"}\n'
    after = head + b"z" * (pad - len(head) - len(tail)) + tail            # one line: the last block starts mid-line
    assert len(after) == pad
    (b := tmp_path / "b").mkdir()
    (b / "stdout.jsonl").write_bytes(other * 3000 + line + after)
    want = {"tokens_in": 3, "tokens_written": 0, "tokens_cached": 0, "tokens_out": 1, "usd": 0.5}
    assert run_use(a) == want and run_use(b) == want


def test_part_is_the_shown_share_of_the_shown_week():
    rows = [{"room": r, "account": "acct-1", "kind": "turns", "n": 1, "tokens_in": 10, "tokens_cached": 0, "tokens_out": 1,
             "usd": u, "priced": 1} for r, u in (("room-a", 0.3), ("room-b", 0.7))]
    said = usage.room_use(rows, "room-a", 7, NOW - 7 * DAY, NOW, NOW - 30 * DAY, {"acct-1": {"seven_day": {"pct": 47.6}}}, NOW)
    [a] = said["accounts"]
    assert (a["share"], a["week"]["pct"], a["part"]) == (30.0, 48, 14.4)


def test_an_account_with_no_use_in_the_window_has_no_share_and_no_part():
    rows = [{"room": "room-a", "account": "acct-1", "kind": "turns", "n": 1, "tokens_in": 10, "tokens_cached": 0, "tokens_out": 1,
             "usd": 0.5, "priced": 1}]
    weeks = {"acct-1": {"seven_day": {"pct": 40}}, "acct-2": {"seven_day": {"pct": 12}}}
    said = usage.room_use(rows, "room-a", 7, NOW - 7 * DAY, NOW, NOW - 30 * DAY, weeks, NOW)
    two = next(a for a in said["accounts"] if a["name"] == "acct-2")
    assert (two["turns"], two["workers"], two["share"], two["part"]) == (0, 0, None, None)
