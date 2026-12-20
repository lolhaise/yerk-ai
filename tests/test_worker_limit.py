"""Checks the one rest every worker's limit death writes (workers.py, rested; pipeline.py, Pipeline.rested calls it): a room's
own worker whose rest cannot be read starts nothing, says no line and is told by the relay as before. Each death is one stream
and exit record as such a death writes them (a rejected rate limit, an error result, exited 1); every room, account, brief and
text here is made up."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from test_needs_limit import RESET, clocked, three  # noqa: F401
from test_needs_pipeline import host_tmp, pipe  # noqa: F401

FABLE = "claude-fable-5-2"
TEXT = "You've reached your Fable limit. Switch to another model"
BRIEF = "Sort the pantry list into shelves and say which tins are past their date."
TASKS = ["sort the list", "name the old tins"]


def fable(tool: bool = False, assistant: bool = True, resets: float = RESET) -> list[dict]:
    """ROW-FABLE, the four events such a death writes (the assistant event's `error` classifies it), or with a tool call and its
    result ahead of the rejected event (ROW-TOOL)."""
    said = {"type": "assistant", "error": "rate_limit", "api_error_status": 429,
            "message": {"role": "assistant", "content": [{"type": "text", "text": TEXT}]}}
    call = [{"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "toolu_01", "name": "Write", "input": {"file_path": "shelves.md", "content": "tins"}}]}},
            {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_01", "content": "ok"}]}}]
    return [{"type": "system", "subtype": "init"}, *call * tool,
            {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "seven_day_overage_included",
                                                             "resetsAt": resets}},
            *[said] * assistant,
            {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429, "num_turns": 1, "duration_ms": 300,
             "result": TEXT}]


def dies(y, wid: str, events: list[dict] | None = None, after: float = 3.0) -> None:
    """The worker's stream and its exit record, `after` seconds past its launch (the row's `started`), then its end."""
    r = y.ledger.worker_get(wid)
    d = Path(r["staging"])
    (d / "stdout.jsonl").write_text("".join(json.dumps(x) + "\n" for x in (fable() if events is None else events)))
    (d / "exit.json").write_text(json.dumps({"result": "exit-code", "code": "exited", "status": "1", "oom_kill": 0,
                                             "ended": float(r["started"]) + after}))
    asyncio.run(y.workers.complete(wid))


def start(y, room: str = "example-room", **ask) -> str:
    """A worker started as a room starts one (the `worker` tool)."""
    out = asyncio.run(y.tool_worker(room, {"action": "start", "brief": BRIEF, "model": FABLE, "effort": "high", "cap_minutes": 30,
                                           "tasks": TASKS, **ask}))
    assert out["ok"], out
    return str(out["id"])


def others(y, *wids: str) -> list[dict]:
    """Every worker row but `wids`, oldest first."""
    return sorted((r for r in y.ledger.workers(limit=100) if r["id"] not in wids), key=lambda r: float(r["started"]))


def relayed(y, wid: str) -> bool:
    """Its relay turn was asked as today: its inbound row, and the row's relay no skip (waiting, sent, or how its turn ended)."""
    return y.ledger.inbound_get(f"relay-{wid}") is not None and y.ledger.worker_get(wid)["relay"] not in ("", None, "skipped")


# T15, D1: a rest that cannot be read (control)
def test_a_rooms_worker_whose_rest_cannot_be_read_starts_nothing_says_no_line_and_is_relayed_as_before(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    (y.state / "cooldowns.json").write_text("not json, a hand edit cut short {")
    dies(y, wid)
    assert others(y, wid) == [] and rooms["example-room"].lines == [] and relayed(y, wid)
