"""Checks the `usage` tool and the record under it: how much of the Claude accounts one room used over a day or a week.
Each turn's row in the ledger keeps its own tokens (its result's `usage`) and its dollars at API list prices (the result's
running total_cost_usd less the one before it: the process's own, or on a resume the session's newest row), a settled
worker's row its run's (the last result's modelUsage and total_cost_usd), and Ledger.use sums them by room and account
over a window. The wall a room met (no tool said a room's use, and the ledger and the meters are walled off from rooms) is
now the tool, in the owner's rooms alone: a person's room is refused in one line, the tool is off its allow, and the answer
holds figures only, never a message, a brief or a reply."""
from __future__ import annotations

import asyncio
import json
import shutil
import time
from pathlib import Path
from typing import Any

from yerk_ai import card, daemon, usage, words
from yerk_ai.accounts import Account
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, RoomSpec, Turn, used
from yerk_ai.ledger import Ledger
from yerk_ai.workers import run_use

from fake_channel import ConsoleChannel

EXAMPLE_PRIVATE = Path(__file__).resolve().parents[1] / "examples" / "private"
FAKE = Path(__file__).with_name("fake_claude.py")
NOW = 1_800_000_000.0
DAY = 86400.0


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
    return RoomProcess(RoomSpec(room="example-room", model="fake-model", cwd=tmp_path), _account(tmp_path), tmp_path, ledger=ledger)


def _account(tmp_path: Path) -> Account:
    return Account(name="one", config_dir=tmp_path / "claude-one")


def test_a_turn_keeps_its_own_tokens_and_dollars_measured_from_the_one_before_it(tmp_path):
    assert used(result(0.5)) == {"tokens_in": 210, "tokens_cached": 3000, "tokens_out": 40}
    assert used(None) == used({"type": "result"}) == {"tokens_in": None, "tokens_cached": None, "tokens_out": None}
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
        return RoomProcess(RoomSpec(room="example-room", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"),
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
        return RoomProcess(RoomSpec(room="example-room", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"),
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
    led.record(room="example-room", account="one", started=NOW - 60, **row)        # before the record began: never counted
    led.worker_add(id="w1", room="example-room", account="one", started=NOW - 900)
    led.worker_set("w1", finished=NOW - 300, tokens_in=20, tokens_cached=200, tokens_out=2, usd=0.25)
    rows = led.use(NOW - 7 * DAY, NOW)
    mine = {(r["account"], r["kind"]): r for r in rows if r["room"] == "example-room"}
    assert set(mine) == {("one", "turns"), ("two", "turns"), ("one", "workers")}
    assert (mine["one", "turns"]["n"], mine["one", "turns"]["usd"], mine["two", "turns"]["priced"]) == (1, 0.5, 0)
    assert led.use_from() == NOW - 9 * DAY
    said = usage.room_use(rows, "example-room", 7, NOW - 7 * DAY, NOW, led.use_from(),
                          {"one": {"seven_day": {"pct": 41.4, "resets": NOW + 2 * DAY}}, "two": {"error": "no stream has reported it yet"}}, NOW)
    assert (said["turns"], said["workers"], said["usd"], said["unpriced"]) == (2, 1, 0.75, 1)
    assert said["tokens"] == {"input": 170, "cache_reads": 1200, "output": 17}
    assert said["share"] == 33.3 and said["all_rooms"] == {"turns": 3, "workers": 1, "usd": 2.25}
    one = next(a for a in said["accounts"] if a["name"] == "one")
    assert one["share"] == 33.3 and one["week"] == {"pct": 41, "resets": words.short_when(NOW + 2 * DAY, NOW)}
    assert "week" not in next(a for a in said["accounts"] if a["name"] == "two")
    assert "counted_from" not in said and said["note"] == words.USAGE_NOTE
    late = usage.room_use(rows, "example-room", 7, NOW - 7 * DAY, NOW, NOW - DAY, {}, NOW)
    assert late["counted_from"] == words.clock(NOW - DAY, NOW)
    tiny = [{"room": "example-room", "account": "one", "kind": "turns", "n": 1, "tokens_in": 1, "tokens_cached": 0, "tokens_out": 1,
             "usd": 0.00004, "priced": 1}, {**rows[0], "room": "other-room", "usd": 0.00012}]
    assert usage.room_use(tiny, "example-room", 1, NOW - DAY, NOW, NOW - DAY, {}, NOW)["share"] == 25.0   # never a cent's rounding
    none = usage.room_use([], "example-room", 1, NOW - DAY, NOW, None, {}, NOW)
    assert none["counted_from"] == words.USAGE_NONE_YET and none["share"] is None and none["turns"] == 0


def test_a_settled_worker_keeps_its_runs_tokens_and_dollars(tmp_path):
    folder = tmp_path / "w1"
    folder.mkdir()
    assert run_use(folder) == {}
    (folder / "stdout.jsonl").write_text("\n".join(json.dumps(e) for e in [
        {"type": "system", "subtype": "init"},
        {"type": "result", "subtype": "success", "result": "done", "total_cost_usd": 1.25,
         "modelUsage": {"model-a": {"inputTokens": 5, "cacheCreationInputTokens": 50, "cacheReadInputTokens": 500, "outputTokens": 7},
                        "model-b": {"inputTokens": 1, "cacheCreationInputTokens": 0, "cacheReadInputTokens": 0, "outputTokens": 2}}}]) + "\n")
    assert run_use(folder) == {"tokens_in": 56, "tokens_cached": 500, "tokens_out": 9, "usd": 1.25}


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
    assert r["ok"] and r["room"] == "example-room" and r["days"] == 1 and r["turns"] == 1 and r["usd"] == 0.25 and r["share"] == 100.0
    assert asyncio.run(y.tool_usage("example-room", "", 400))["days"] == daemon.USAGE_DAYS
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
