"""Checks a need worker that dies on its account's limit (pipeline.py, Pipeline.rested and pick): the account rests until the
limit's reset and the death is no verdict on the need, and at [needs] at_once 1 a need's worker starts only on an account that
does not rest and stands under [needs] week_stop, else it waits. The worker's stream is a stand-in of the death's shape (a
rejected rate_limit_event, then an error result, exited 1); every room, need and account here is made up."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import pytest
from test_needs import ASK, need
from test_needs_pipeline import GREEN, SLUG, host_tmp, pipe, row, to_pr  # noqa: F401

from yerk_ai import words

T = float(int(time.time()))
RESET = T + 3 * 86400 + 600                              # the limit's own reset, three days on


def limited(y, wid: str, resets: float | None = RESET, text: str = "You've hit your weekly limit · resets 12am (UTC)") -> None:
    """The worker dies as Wed's did: a rejected rate limit (its reset when given), an error result, exited 1."""
    d = Path(y.ledger.worker_get(wid)["staging"])
    info = {"status": "rejected", "rateLimitType": "seven_day", **({"resetsAt": resets} if resets else {})}
    lines = [{"type": "system", "subtype": "init"}, {"type": "rate_limit_event", "rate_limit_info": info},
             {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429, "result": text}]
    (d / "stdout.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    (d / "exit.json").write_text(json.dumps({"result": "exit-code", "code": "exited", "status": "1"}))
    asyncio.run(y.workers.complete(wid))


def died(y, wid: str) -> None:
    """The worker dies of anything else: an allowed rate limit in its stream, an error result that names no limit, exited 1."""
    d = Path(y.ledger.worker_get(wid)["staging"])
    lines = [{"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "seven_day", "resetsAt": RESET}},
             {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "the suite would not run"}]
    (d / "stdout.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    (d / "exit.json").write_text(json.dumps({"result": "exit-code", "code": "exited", "status": "1"}))
    asyncio.run(y.workers.complete(wid))


def at(y, wid: str) -> str:
    return y.ledger.worker_get(wid)["account"]


def key(y, wid: str) -> str:
    """The rest's key, as a room's rate limit keys it: kind and the model the worker ran on."""
    return f"rate_limit:{m}" if (m := y.ledger.worker_get(wid)["model"]) else "rate_limit"


@pytest.fixture
def clocked(pipe, monkeypatch):  # noqa: F811
    """The pipe of test_needs_pipeline with its clock held at T, each account's week as `weeks` says (none: unread)."""
    y = pipe[0]
    y.pipeline.now = lambda: T
    weeks: dict[str, float] = {}
    monkeypatch.setattr(y.jobs, "week", lambda a, now: {"pct": weeks[a.name], "resets": None} if a.name in weeks else None)
    return (*pipe, weeks)


# T1, D1: a builder
def test_a_builder_that_dies_on_its_accounts_limit_rests_that_account_until_the_reset_and_the_need_is_queued_uncounted(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    day = need(y, "example-room", *ASK)["day"]
    wid = row(y, day)["worker"]
    assert at(y, wid) == "one" and len(y.workers.launcher.calls) == 1
    limited(y, wid)
    r = row(y, day)
    assert (r["state"], r["worker"], int(r.get("fails") or 0), len(y.workers.launcher.calls)) == ("queued", "", 0, 1)
    assert y.cooldowns.until("one", T) == RESET and set(y.cooldowns.data["one"]) == {key(y, wid)}
    assert y.cooldowns.until("two", T) is None
    asyncio.run(y.pipeline.tick())                       # the queue starts it again, on the account that has room
    assert row(y, day)["state"] == "building" and at(y, row(y, day)["worker"]) == "two" and int(row(y, day).get("fails") or 0) == 0


# T2, D1: a cold read, a fix and a fold
@pytest.mark.parametrize("role", ["read", "fix", "fold"])
def test_a_cold_read_a_fix_or_a_fold_that_dies_on_its_accounts_limit_is_no_verdict_back_to_pr_its_count_as_it_was(clocked, role):
    y, rec, hub, units, rooms, weeks = clocked
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    red = [*GREEN[:6], {"context": "ci/g", "state": "failure"}]
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "failure", "statuses": red} if role == "fix"
                                                                       else {"state": "success", "statuses": GREEN})
    if role == "fold":                                   # a fold worker on the need, as the land line starts one
        out = asyncio.run(y.pipeline.worker(row(y, day), "fold", "fold a placeholder", ["REPORT.md"]))
        asyncio.run(y.pipeline.set(row(y, day), {"state": "folding", "worker": out["id"]}))
    else:
        asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], int(r.get("fixes") or 0)) == ({"read": "reading", "fix": "fixing", "fold": "folding"}[role], int(role == "fix"))
    wid = r["worker"]
    limited(y, wid)
    r = row(y, day)
    assert (r["state"], r["worker"], int(r.get("fixes") or 0), r.get("why")) == ("pr", "", 0, None)
    assert y.cooldowns.until(at(y, wid), T) == RESET and set(y.cooldowns.data[at(y, wid)]) == {key(y, wid)}


# T5, D1: the other deaths
def test_a_builder_that_dies_twice_of_anything_else_is_stuck_as_before_and_a_limit_with_no_reset_rests_by_the_cooldown_uncounted(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    day = need(y, "example-room", *ASK)["day"]
    limited(y, row(y, day)["worker"], resets=None, text="You've hit your limit")
    r = row(y, day)
    assert (r["state"], r["worker"], int(r.get("fails") or 0)) == ("queued", "", 0)
    assert y.cooldowns.until("one", T) == T + y.failures.cooldown_seconds("rate_limit", 0) == T + 30
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "building" and at(y, row(y, day)["worker"]) == "two"
    died(y, row(y, day)["worker"])
    assert (row(y, day)["state"], int(row(y, day)["fails"])) == ("building", 1) and y.cooldowns.until("two", T) is None
    died(y, row(y, day)["worker"])
    r, how = row(y, day), words.outcome("died", why=words.died("exit-code"))[1]
    assert (r["state"], r["why"]) == ("stuck", f"its builder failed twice, last: {how}")
    assert y.cooldowns.until("two", T) is None and len(y.workers.launcher.calls) == 3


def test_a_limit_its_result_text_alone_names_rests_until_the_reset_that_text_names_and_spends_no_try(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    day = need(y, "example-room", *ASK)["day"]
    wid, noon = row(y, day)["worker"], T - T % 86400 + 43200          # noon in that zone: its next 00:00 is twelve hours on
    y.pipeline.now = lambda: noon
    d = Path(y.ledger.worker_get(wid)["staging"])
    said = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429,
            "result": "You've hit your weekly limit · resets 12am (UTC)"}
    (d / "stdout.jsonl").write_text(json.dumps(said) + "\n")   # no rate_limit_event: the failure table reads the text
    (d / "exit.json").write_text(json.dumps({"result": "exit-code", "code": "exited", "status": "1"}))
    asyncio.run(y.workers.complete(wid))
    assert y.cooldowns.until("one", noon) == noon + 43200 and set(y.cooldowns.data["one"]) == {key(y, wid)}
    assert (row(y, day)["state"], row(y, day)["worker"], int(row(y, day).get("fails") or 0)) == ("queued", "", 0)
