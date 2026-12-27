"""Checks a need worker that dies on its account's limit (pipeline.py, Pipeline.rested and pick): the account rests until the
limit's reset and the death is no verdict on the need, and at [needs] at_once 1 a need's worker starts only on an account that
does not rest and stands under [needs] week_stop, else it waits; a need worker launches on no account that rests, a rest
written while its start waited included (Pipeline.launched), and a need's rest never shortens one the account has. The
worker's stream is a stand-in of the death's shape (a rejected rate_limit_event, then an error result, exited 1); every
room, need and account here is made up."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import time
from pathlib import Path

import pytest
from test_needs import ASK, need
from test_needs_pipeline import GREEN, SLUG, host_tmp, pipe, row, to_pr  # noqa: F401

from yerk_ai import jobs, needs, words

T = float(int(time.time()))
RESET = T + 3 * 86400 + 600                              # the limit's own reset, three days on
OTHER = ("what key is this song in", "no audio tool", "name the key of a song")
NAMES = ("north-acct", "south-acct", "east-acct")


def limited(y, wid: str, resets: float | None = RESET, text: str = "You've hit your weekly limit · resets 12am (UTC)",
            ends: dict | None = None) -> None:
    """The worker dies as Wed's did: a rejected rate limit (its reset when given), an error result, exited 1 (or as `ends`)."""
    d = Path(y.ledger.worker_get(wid)["staging"])
    info = {"status": "rejected", "rateLimitType": "seven_day", **({"resetsAt": resets} if resets else {})}
    lines = [{"type": "system", "subtype": "init"}, {"type": "rate_limit_event", "rate_limit_info": info},
             {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429, "result": text}]
    (d / "stdout.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    (d / "exit.json").write_text(json.dumps(ends or {"result": "exit-code", "code": "exited", "status": "1"}))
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
    monkeypatch.setenv("YERK_CLAUDE", str(Path(__file__).with_name("fake_claude.py")))     # a dead worker's relay turn, never the real one
    weeks: dict[str, float] = {}
    monkeypatch.setattr(y.jobs, "week", lambda a, now: {"pct": weeks[a.name], "resets": None} if a.name in weeks else None)
    return (*pipe, weeks)


def three(y) -> None:
    """Three made-up accounts in this order, the first the one a test pins."""
    y.workers.accounts[:] = [dataclasses.replace(y.workers.accounts[0], name=n, order=i) for i, n in enumerate(NAMES)]


def rest(y, name: str, until: float) -> None:
    y.cooldowns.fail(name, "rate_limit", lambda k: 30, T, until=until)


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


# T3, D2: at at_once 1, the pin and the pick
def test_at_once_one_a_resting_pin_starts_no_worker_and_the_need_waits_queued_and_with_no_pin_the_pick_skips_rest_and_week_stop(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    y.conf["needs"]["account"] = NAMES[0]
    rest(y, NAMES[0], T + 3600)
    day = need(y, "example-room", *ASK)["day"]           # a new one through `filed`: queued, nothing claimed
    assert row(y, day)["state"] == "queued" and not y.workers.launcher.calls
    assert rec.lines[-1] == words.NEED_NO_ACCOUNT and rec.lines.count(words.NEED_NO_ACCOUNT) == 1
    got = asyncio.run(y.need_build({"day": day, "n": 1}))
    assert (got["ok"], got["waits"]) == (False, True) and not y.workers.launcher.calls
    need(y, "example-room", *OTHER)
    asyncio.run(y.pipeline.tick())
    assert [r["state"] for r in (row(y, day, 1), row(y, day, 2))] == ["queued", "queued"] and not y.workers.launcher.calls
    assert rec.lines.count(words.NEED_NO_ACCOUNT) == 1
    y.conf["needs"].pop("account")
    y.conf["curate"] = {"account": NAMES[0]}             # [curate] account pins it at at_once 1 too
    assert y.pipeline.pick("build") is None
    y.conf.pop("curate")
    weeks.update({NAMES[1]: 40, NAMES[2]: 20})
    assert [y.pipeline.pick(r) for r in ("build", "read", "fix", "fold")] == [NAMES[2]] * 4     # the least week
    weeks[NAMES[1]] = 20
    assert y.pipeline.pick("build") == NAMES[1]         # a tie: the accounts' order
    weeks.update({NAMES[1]: 95, NAMES[2]: 40})          # 95 stands past week_stop
    assert y.pipeline.pick("build") == NAMES[2]
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "building" and at(y, row(y, day)["worker"]) == NAMES[2] and len(y.workers.launcher.calls) == 1


# T4, D2: none fits
def test_at_once_one_every_account_resting_or_at_week_stop_starts_nothing_never_the_last_anyway_and_the_first_rest_to_end_takes_it(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    rest(y, NAMES[0], T + 600)
    rest(y, NAMES[1], T + 300)
    weeks[NAMES[2]] = 95
    day = need(y, "example-room", *ASK)["day"]
    for _ in range(2):
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "queued" and not y.workers.launcher.calls and "worker" not in row(y, day)
    assert rec.lines.count(words.NEED_NO_ACCOUNT) == 1
    assert asyncio.run(y.need_build({"day": day, "n": 1}))["waits"] and y.pipeline.opens() == T + 300
    y.pipeline.now = lambda: T + 301                     # the earliest rest is over
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "building" and at(y, row(y, day)["worker"]) == NAMES[1] and len(y.workers.launcher.calls) == 1
    assert rec.lines[-1] == words.NEED_STARTS.format(n=1, room="example-room", ability=ASK[2])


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


# T6, D3: the machine room's line
def test_the_limits_line_names_the_account_its_reset_and_where_the_need_goes_both_ways_and_no_room(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    day = need(y, "example-room", *ASK)["day"]
    limited(y, row(y, day)["worker"])                    # another account has room
    on = words.NEED_LIMIT_BUILD.format(n=1, account="one", at=words.short_when(RESET, T), goes=words.NEED_LIMIT_ON, ability=ASK[2])
    assert rec.lines[-1] == on and rec.lines.count(on) == 1
    assert on.endswith(f" need 1: its builder hit the limit of account one, which resets {words.short_when(RESET, T)}, so it starts again on another account: {ASK[2]}")
    asyncio.run(y.pipeline.tick())
    y.conf["needs"]["account"] = "two"                   # pinned: while it rests the need waits for it
    limited(y, row(y, day)["worker"], resets=RESET + 3600)
    waits = words.NEED_LIMIT_WAITS.format(until=words.short_when(RESET + 3600, T))
    assert rec.lines[-1] == words.NEED_LIMIT_BUILD.format(n=1, account="two", at=words.short_when(RESET + 3600, T), goes=waits, ability=ASK[2])
    assert rec.lines[-1].endswith(f"which resets {words.short_when(RESET + 3600, T)}, and no account has room, so it waits until "
                                  f"{words.short_when(RESET + 3600, T)}: {ASK[2]}")
    assert not any(room in x for x in (on, rec.lines[-1]) for room in ("example-room", "her-room", "ops-room"))
    assert row(y, day)["state"] == "queued" and int(row(y, day).get("fails") or 0) == 0


def test_the_limits_lines_at_their_widest_are_one_line_that_fits_a_rooms_line():
    n, ab, acct, when = words.NEED_OF.format(n=99999, day="2026-12-31"), "x" * 80, "a" * 64, "Wed 12:59p"
    goes = words.NEED_LIMIT_WAITS.format(until=when)
    said = [words.NEED_LIMIT_BUILD.format(n=n, account=acct, at=when, goes=goes, ability=ab),
            words.NEED_LIMIT.format(n=n, pr=99999, what=words.NEED_CUT_WHAT["read"], account=acct, at=when, goes=goes)]
    assert all(len(x) <= jobs.ALERT_MAX and "\n" not in x for x in said), [len(x) for x in said]
    assert said[1] == (f"{words.WORKING} need {n}: the cold read on PR 99999 hit the limit of account {acct}, which resets {when}, "
                       f"and no account has room, so it waits until {when}")


# G3: above at_once 1, the pick as main gives it
def test_above_at_once_one_the_pick_over_three_accounts_is_as_it_was(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    y.conf["needs"].update({"at_once": 5, "account": NAMES[0]})
    rest(y, NAMES[0], T + 3600)
    assert y.pipeline.pick("build") is None
    y.conf["needs"].pop("account")
    weeks.update({NAMES[1]: 40, NAMES[2]: 20})
    assert y.pipeline.pick("build") == NAMES[2]
    weeks[NAMES[1]] = 20
    assert y.pipeline.pick("build") == NAMES[1]
    weeks.update({NAMES[1]: 95, NAMES[2]: 40})
    assert y.pipeline.pick("build") == NAMES[2]
    rest(y, NAMES[2], T + 60)
    assert y.pipeline.pick("build") is None


# T7, X2: a rest written while a need worker's start waits
def test_a_rest_written_while_a_need_workers_start_waits_launches_nothing_puts_the_need_back_and_the_next_tick_takes_one_with_room(clocked, monkeypatch):
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wrote, settled, plugins = [], [], needs.plugins

    def plugged(confs, repo):                            # a room's rest lands on the builder's account while its plug-ins are read
        if not wrote:
            wrote.append(rest(y, NAMES[0], T + 3600))
        return plugins(confs, repo)

    async def settle(room, key, text, how, message_id=None):
        settled.append(text)
        return "card-1"

    monkeypatch.setattr(needs, "plugins", plugged)
    monkeypatch.setattr(rec, "worker_settle", settle)
    day = need(y, "example-room", *ASK)["day"]
    r, held = row(y, day), [w for w in y.ledger.workers() if w["exit"] == "did not start"]
    assert (r["state"], r["worker"], int(r.get("fails") or 0), r.get("why")) == ("queued", "", 0, None) and not y.workers.launcher.calls
    assert [(w["account"], w["exit_detail"], w["relay"]) for w in held] == [(NAMES[0], words.NOT_LAUNCHED, "skipped")]
    assert len(settled) == 1 and settled[0].splitlines()[0].endswith(" worker did not start")       # its card says so
    assert not any(words.NEED_NO_BUILDER.split(":")[0] in x for x in rec.lines)
    asyncio.run(y.pipeline.tick())                       # the next tick picks again: an account with no rest
    r = row(y, day)
    assert (r["state"], at(y, r["worker"]), int(r.get("fails") or 0), len(y.workers.launcher.calls)) == ("building", NAMES[1], 0, 1)
    was = to_pr(y, hub, day)                             # a cold read's worker: its rest lands while its start waits on the hold
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})

    async def hold():
        if len(wrote) == 1:
            wrote.append(rest(y, NAMES[1], T + 3600))
        return False

    monkeypatch.setattr(y.workers, "held", hold)
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["worker"], int(r.get("fixes") or 0), r.get("why"), len(y.workers.launcher.calls)) == ("pr", was["worker"], 0, None, 1)
    assert [w["account"] for w in y.ledger.workers() if w["exit"] == "did not start"] == [NAMES[1], NAMES[0]]
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], at(y, r["worker"]), len(y.workers.launcher.calls)) == ("reading", NAMES[2], 2)
    y.conf["needs"]["account"] = NAMES[0]                # by hand, its pin resting: it launches there, as before
    two = need(y, "her-room", *OTHER)
    got = asyncio.run(y.need_build({"day": two["day"], "n": two["n"]}, hand=True))
    assert got["ok"] and at(y, got["id"]) == NAMES[0] and len(y.workers.launcher.calls) == 3 and y.cooldowns.until(NAMES[0], T) == T + 3600



def test_a_builder_in_its_accounts_line_whose_account_rests_by_its_turn_launches_nothing_and_its_need_is_queued_as_it_was(clocked, monkeypatch):
    y, rec, hub, units, rooms, weeks = clocked
    pc = [True]

    async def held():
        return pc[0]

    monkeypatch.setattr(y.workers, "held", held)       # the PC is held: its builder waits in its account's line
    day = need(y, "example-room", *ASK)["day"]
    wid = row(y, day)["worker"]
    assert row(y, day)["state"] == "building" and y.workers.live[wid].get("waiting") and not y.workers.launcher.calls
    rest(y, "one", T + 3600)                             # a room's rest lands while it waits
    pc[0] = False
    asyncio.run(y.workers.next_in_line())                # the hold ends: its turn, on the line's own road
    r = row(y, day)
    assert (r["state"], r["worker"], int(r.get("fails") or 0), r.get("why")) == ("queued", "", 0, None) and not y.workers.launcher.calls
    assert (y.ledger.worker_get(wid)["exit"], wid in y.workers.live) == ("did not start", False)
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], at(y, row(y, day)["worker"]), len(y.workers.launcher.calls)) == ("building", "two", 1)

# T8, X3: a need's rest never shortens a longer one
def test_a_limit_naming_no_reset_on_an_account_rested_to_its_weekly_reset_keeps_that_rest_and_with_none_there_rests_by_the_cooldown(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    day = need(y, "example-room", *ASK)["day"]
    wid = row(y, day)["worker"]
    week, model = T + 5 * 86400 + 900, y.ledger.worker_get(wid)["model"]
    y.cooldowns.fail("one", "rate_limit", lambda r: y.failures.cooldown_seconds("rate_limit", r),   # as health's own call writes it
                     model=model, until=week)
    limited(y, wid, resets=None, text="You've hit your limit")
    assert y.cooldowns.until("one", T) == y.cooldowns.until("one", T, model) == week and set(y.cooldowns.data["one"]) == {key(y, wid)}
    assert (row(y, day)["state"], row(y, day)["worker"], int(row(y, day).get("fails") or 0)) == ("queued", "", 0)
    asyncio.run(y.pipeline.tick())
    assert at(y, wid := row(y, day)["worker"]) == "two"
    limited(y, wid, resets=None, text="You've hit your limit")   # none there: the cooldown, as T5 reads it
    assert y.cooldowns.until("two", T) == T + y.failures.cooldown_seconds("rate_limit", 0) == T + 30


# T9 and T10, X1: a death for memory and a cut-off whose stream carries a limit are what they were
def test_a_builder_out_of_memory_whose_stream_carries_a_limit_is_held_as_ever_and_its_account_rests_nothing(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    day = need(y, "example-room", *ASK)["day"]
    limited(y, row(y, day)["worker"], ends={"result": "oom-kill", "code": "exited", "status": "143"})
    r, how = row(y, day), words.outcome("died", why=words.DIED["oom-kill"])[1]
    assert (r["state"], r["worker"], r["why"], int(r.get("fails") or 0)) == ("held", "", f"its builder {how}", 0)
    assert y.cooldowns.until("one", T) is None and not y.cooldowns.data.get("one") and len(y.workers.launcher.calls) == 1


def test_a_builder_cut_off_whose_stream_carries_a_limit_is_said_as_a_cut_off_and_its_account_rests_nothing(clocked):
    y, rec, hub, units, rooms, weeks = clocked
    day = need(y, "example-room", *ASK)["day"]
    limited(y, row(y, day)["worker"], ends={"result": "exit-code", "code": "exited", "status": "143"})
    r = row(y, day)
    assert (r["state"], r["worker"], int(r.get("fails") or 0)) == ("queued", "", 0)
    assert rec.lines[-1] == words.NEED_CUT_BUILD.format(n=1, ability=ASK[2]) and not any("hit the limit" in x for x in rec.lines)
    assert y.cooldowns.until("one", T) is None and not y.cooldowns.data.get("one")


# T11, X4: a rest that cannot be read or kept
@pytest.mark.parametrize("how", ["unreadable", "unwritable"])
def test_a_limit_death_whose_rest_cannot_be_read_or_kept_counts_its_try_as_before_and_is_never_queued_uncounted(clocked, monkeypatch, how):
    y, rec, hub, units, rooms, weeks = clocked
    day = need(y, "example-room", *ASK)["day"]
    if how == "unreadable":
        (y.state / "cooldowns.json").write_text("not json, a hand edit cut short {")
    else:
        def full() -> None:
            raise OSError(28, "No space left on device")
        monkeypatch.setattr(y.cooldowns, "_save", full)
    limited(y, row(y, day)["worker"])
    r = row(y, day)
    assert int(r.get("fails") or 0) == 1 and r["state"] != "queued" and not any("hit the limit" in x for x in rec.lines)
