"""Checks a room's own worker that dies on its account's limit in its first seconds (daemon.py, Yerkd.worker_limit; workers.py,
rested, limit and EARLY): its account rests for its model by the one rest a need's worker's death writes (workers.rested), for
every model on a week's limit, and the worker starts once more, once only, where a start would go now: another account free for
its model, else its room's rooms.toml model, and its room hears one line in place of a relay turn. A worker on a named account,
started by hand, dead past its first seconds, dead after a tool call, a retry, a job's and a need's worker are never moved;
each but a need's keeps its rest. Each death is one stream and exit record as such a death writes them (a rejected rate limit,
an error result, exited 1); every room, account, brief and text here is made up."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from test_needs import ASK, need
from test_needs_limit import NAMES, RESET, T, clocked, died, key, limited, three  # noqa: F401
from test_needs_pipeline import host_tmp, pipe, row  # noqa: F401
from test_people_workers import go, people
from test_pictures import Rec

from yerk_ai import config, jobs, words, workers

FABLE, OPUS = "claude-fable-5-2", "claude-opus-5-5"
TEXT = "You've reached your Fable limit. Switch to another model"
BRIEF = "Sort the pantry list into shelves and say which tins are past their date."
TASKS = ["sort the list", "name the old tins"]
NORTH, SOUTH, EAST = NAMES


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


def spec(y, wid: str) -> dict:
    return json.loads((Path(y.ledger.worker_get(wid)["staging"]) / "worker.json").read_text())


def others(y, *wids: str) -> list[dict]:
    """Every worker row but `wids`, oldest first."""
    return sorted((r for r in y.ledger.workers(limit=100) if r["id"] not in wids), key=lambda r: float(r["started"]))


def rests(y, name: str) -> dict[str, float]:
    return {k: v["until"] for k, v in y.cooldowns.data.get(name, {}).items()}


def resting(y, name: str, model: str, until: float = RESET) -> None:
    y.cooldowns.fail(name, "rate_limit", lambda k: 30, T, model=model, until=until)


def relayed(y, wid: str) -> bool:
    """Its relay turn was asked as today: its inbound row, and the row's relay no skip (waiting, sent, or how its turn ended)."""
    return y.ledger.inbound_get(f"relay-{wid}") is not None and y.ledger.worker_get(wid)["relay"] not in ("", None, "skipped")


def when(at: float) -> str:
    return words.short_when(at, T)


# T1, D1 to D5: the rest for its model, once more on the next account, one line, no relay
@pytest.mark.parametrize("assistant", [True, False])
def test_a_rooms_worker_dead_on_fables_limit_in_its_first_seconds_rests_that_account_for_fable_and_starts_once_more_on_the_next(clocked, assistant):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    assert (y.ledger.worker_get(wid)["account"], y.ledger.worker_get(wid)["model"]) == (NORTH, FABLE)
    dies(y, wid, fable(assistant=assistant))
    assert rests(y, NORTH) == {f"rate_limit:{FABLE}": RESET} and not rests(y, SOUTH)
    new, = others(y, wid)
    s, old = spec(y, new["id"]), spec(y, wid)
    assert (new["account"], new["model"], s["again"], s["effort"], s["cap"]) == (SOUTH, FABLE, wid, "high", 30 * 60)
    assert (Path(new["staging"]) / "BRIEF.md").read_text() == BRIEF and Path(new["tasks"]).read_text() == "- [ ] sort the list\n- [ ] name the old tins\n"
    assert s["asked"] == old["asked"] == {"account": "", "tasks": TASKS, "addons": [], "now": False} and "again" not in old
    dead = y.ledger.worker_get(wid)
    assert (dead["exit"], dead["relay"], dead["relay_note"]) == (
        "died", "skipped", f"started again as {new['id']}; worker limit: its line went to its room")
    assert rooms["example-room"].lines == [words.WORKER_LIMIT.format(
        id=wid, model="Fable 5.2", account=NORTH, at=when(RESET), goes=words.WORKER_LIMIT_ON.format(again=new["id"], to=SOUTH))]
    assert y.ledger.inbound_get(f"relay-{wid}") is None and len(y.workers.launcher.calls) == 2 and rec.lines == []


# T2, D8: a week's limit rests the whole account, so the fallback never lands there
@pytest.mark.parametrize("case", ["free", "fell"])
def test_a_rooms_worker_dead_on_a_weeks_limit_rests_its_account_for_every_model_and_starts_again_elsewhere_its_rooms_model_too(clocked, case):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    if case == "fell":
        resting(y, SOUTH, OPUS)
        resting(y, EAST, OPUS)
        y.room_confs["example-room"]["model"] = FABLE
    wid = start(y, model=OPUS)
    assert y.ledger.worker_get(wid)["account"] == NORTH
    limited(y, wid, ends={"result": "exit-code", "code": "exited", "status": "1", "ended": float(y.ledger.worker_get(wid)["started"]) + 2})
    assert rests(y, NORTH) == {f"rate_limit:{OPUS}": RESET, "rate_limit": RESET}
    assert y.cooldowns.until(NORTH, T, FABLE) == y.cooldowns.until(NORTH, T, OPUS) == RESET
    new, = others(y, wid)
    goes = (words.WORKER_LIMIT_ON.format(again=new["id"], to=SOUTH) if case == "free" else
            words.WORKER_LIMIT_FELL.format(back=when(RESET), again=new["id"], fell="Fable 5.2", to=SOUTH))
    assert (new["account"], new["model"], spec(y, new["id"])["again"]) == (SOUTH, OPUS if case == "free" else FABLE, wid)
    assert rooms["example-room"].lines == [words.WORKER_LIMIT.format(id=wid, model="Opus 5.5", account=NORTH, at=when(RESET), goes=goes)]
    assert y.ledger.worker_get(wid)["relay"] == "skipped" and y.ledger.inbound_get(f"relay-{wid}") is None


# T3, D3: past its first seconds it ran: the rest, never moved, the relay
def test_a_rooms_worker_dead_on_its_limit_past_its_first_seconds_keeps_the_rest_starts_nothing_and_is_told_by_the_relay(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    dies(y, wid, after=600)
    assert rests(y, NORTH) == {f"rate_limit:{FABLE}": RESET}
    assert others(y, wid) == [] and rooms["example-room"].lines == [] and relayed(y, wid)


# T3b, D3: a worker started before its start's own arguments were kept (no `asked`): the rest, never moved
def test_a_rooms_worker_with_no_kept_arguments_dead_on_its_limit_keeps_the_rest_and_is_never_started_again(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    f = Path(y.ledger.worker_get(wid)["staging"]) / "worker.json"
    f.write_text(json.dumps({k: v for k, v in json.loads(f.read_text()).items() if k != "asked"}))
    dies(y, wid)
    assert rests(y, NORTH) == {f"rate_limit:{FABLE}": RESET}
    assert others(y, wid) == [] and rooms["example-room"].lines == [] and relayed(y, wid)


# T4: a stop is no limit (control)
def test_a_rooms_worker_stopped_whose_stream_carries_a_limit_rests_nothing_and_ends_stopped_as_before(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    asyncio.run(y.workers.stop(wid))
    dies(y, wid)
    assert y.ledger.worker_get(wid)["exit"] == "stopped" and not rests(y, NORTH)
    assert others(y, wid) == [] and rooms["example-room"].lines == []


# T5, D6: an account its caller named, or [workers] account
@pytest.mark.parametrize("how", ["named", "pinned"])
def test_a_rooms_worker_on_an_account_its_caller_named_or_workers_account_pins_keeps_the_rest_and_is_never_moved(clocked, how):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    if how == "pinned":
        y.workers.conf.account = SOUTH
    wid = start(y, **({"account": SOUTH} if how == "named" else {}))
    assert y.ledger.worker_get(wid)["account"] == SOUTH and spec(y, wid)["asked"]["account"] == (SOUTH if how == "named" else "")
    dies(y, wid)
    assert rests(y, SOUTH) == {f"rate_limit:{FABLE}": RESET} and not rests(y, NORTH)
    assert others(y, wid) == [] and rooms["example-room"].lines == [] and relayed(y, wid)


# T6, D4: a hand start (`yerk worker start`, /control)
def test_a_worker_started_by_hand_is_marked_so_keeps_its_rest_and_is_never_moved(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    out = asyncio.run(y.control({"worker": {"action": "start", "room": "example-room", "brief": BRIEF, "model": FABLE, "now": True}}))
    wid = out["id"]
    assert out["ok"] and spec(y, wid)["hand"] is True and spec(y, wid)["asked"] == {"account": "", "tasks": [], "addons": [], "now": True}
    dies(y, wid)
    assert rests(y, NORTH) == {f"rate_limit:{FABLE}": RESET}
    assert others(y, wid) == [] and rooms["example-room"].lines == [] and relayed(y, wid)


# T6b: one started with no card (the tool's `card` false): its room waits on its id and reads how it ended
def test_a_worker_started_with_no_card_keeps_its_rest_is_never_moved_and_nothing_of_it_is_posted(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y, card=False)
    assert spec(y, wid)["card"] is False
    dies(y, wid)
    assert rests(y, NORTH) == {f"rate_limit:{FABLE}": RESET}
    dead = y.ledger.worker_get(wid)
    assert others(y, wid) == [] and rooms["example-room"].lines == [] and rooms["example-room"].cards == [] and not relayed(y, wid)
    assert (dead["exit"], dead["relay"], dead["relay_note"]) == ("died", "skipped", workers.NO_CARD)


# T7, D3: every account out of its model: its room's rooms.toml model, on the first account free for it
def test_with_every_account_out_of_its_model_the_worker_starts_again_on_its_rooms_model_on_the_first_account_free_for_it(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    y.room_confs["example-room"]["model"] = OPUS
    wid = start(y)
    assert y.ledger.worker_get(wid)["account"] == NORTH
    for name, until in ((NORTH, RESET + 7200), (SOUTH, RESET + 3600), (EAST, RESET + 7200)):   # while it starts, every account
        resting(y, name, FABLE, until)                                                         # runs out of Fable
    dies(y, wid)
    new, = others(y, wid)                               # Fable's own limit leaves north-acct open to Opus: the first free for it
    assert (new["account"], new["model"]) == (NORTH, OPUS) and rests(y, NORTH) == {f"rate_limit:{FABLE}": RESET + 7200}
    assert rooms["example-room"].lines == [words.WORKER_LIMIT.format(
        id=wid, model="Fable 5.2", account=NORTH, at=when(RESET + 7200),
        goes=words.WORKER_LIMIT_FELL.format(back=when(RESET + 3600), again=new["id"], fell="Opus 5.5", to=NORTH))]
    assert y.ledger.worker_get(wid)["relay_note"] == f"started again as {new['id']}; worker limit: its line went to its room"


# T8, D3: nowhere to go: no start, the line says until when
@pytest.mark.parametrize("usual", [FABLE, None])
def test_with_every_account_out_of_its_model_and_no_other_rooms_model_nothing_starts_and_the_line_says_the_soonest_reset(clocked, usual):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    if usual:
        y.room_confs["example-room"]["model"] = usual
    else:
        y.room_confs["example-room"].pop("model", None)
    wid = start(y)
    for name, until in ((NORTH, RESET + 7200), (SOUTH, RESET + 3600), (EAST, RESET + 5400)):
        resting(y, name, FABLE, until)
    dies(y, wid)
    assert others(y, wid) == [] and rests(y, NORTH) == {f"rate_limit:{FABLE}": RESET + 7200}
    assert rooms["example-room"].lines == [words.WORKER_LIMIT.format(
        id=wid, model="Fable 5.2", account=NORTH, at=when(RESET + 7200), goes=words.WORKER_LIMIT_NONE.format(back=when(RESET + 3600)))]
    assert relayed(y, wid)


# T9, D4: once only: a retry's own death rests its account and starts nothing
def test_a_retry_that_dies_on_its_limit_in_turn_rests_its_account_and_is_never_started_a_third_time(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    dies(y, wid)
    again, = others(y, wid)
    dies(y, again["id"])
    assert rests(y, SOUTH) == {f"rate_limit:{FABLE}": RESET}
    assert others(y, wid, again["id"]) == [] and len(rooms["example-room"].lines) == 1 and relayed(y, again["id"])


# T10, D2 and D6: a job's worker keeps its rest (the hook runs before Jobs.worker_done) and its run ends as before
def test_a_jobs_worker_dead_on_its_limit_rests_its_account_starts_nothing_and_its_run_ends_as_before(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    run = y.ledger.job_run_add(job="pantry-job", kind="agent", room="example-room", unit="yerk-job-pantry-job", planned=T, fired=T)
    out = asyncio.run(y.workers.start("example-room", BRIEF, job="pantry-job", model=FABLE, cap_minutes=30,
                                      made=lambda wid: y.ledger.job_run_set(run, worker=wid)))
    wid = out["id"]
    dies(y, wid)
    assert rests(y, NORTH) == {f"rate_limit:{FABLE}": RESET} and others(y, wid) == [] and rooms["example-room"].lines == []
    r = y.ledger.job_run_for_worker(wid)
    assert (r["exit"], r["result"], r["delivery"]) == ("died", "died", "alert") and r["note"].startswith(f"worker {wid}: ")


# T11: a need's worker as before (control)
def test_a_needs_builder_dead_on_its_limit_is_rested_once_queued_uncounted_and_said_in_the_machine_room_as_before(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    day = need(y, "example-room", *ASK)["day"]
    wid = row(y, day)["worker"]
    dies(y, wid)
    r = row(y, day)
    assert (r["state"], r["worker"], int(r.get("fails") or 0)) == ("queued", "", 0)
    assert {k: v["repeats"] for k, v in y.cooldowns.data[NORTH].items()} == {key(y, wid): 1}
    assert rec.lines[-1] == words.NEED_LIMIT_BUILD.format(n=1, account=NORTH, at=when(RESET), goes=words.NEED_LIMIT_ON, ability=ASK[2])
    assert len(y.workers.launcher.calls) == 1 and others(y, wid) == [] and rooms["example-room"].lines == []


# T12, D3 and D5: a room with people: its own model on the next account, a line with no account and no model
@pytest.mark.parametrize("case", ["next", "none"])
def test_a_people_rooms_worker_dead_on_its_limit_starts_again_on_the_next_account_with_its_own_model_and_its_line_names_neither(
        tmp_path, monkeypatch, case):
    p = people(tmp_path, monkeypatch)
    y, room = p.y, Rec()
    y.channels["family-room"] = room
    three(y)
    y.room_confs["family-room"]["model"] = OPUS          # its rooms.toml model; its live one, its own override's, Fable
    (over := y.state / "rooms" / "family-room" / "override.json").parent.mkdir(parents=True, exist_ok=True)
    over.write_text(json.dumps({"model": FABLE}))
    model = config.room_settings(y.room_confs["family-room"], y.state, "family-room", y.models)["model"][0]
    assert model == FABLE
    if case == "none":                                   # every account out of Fable, Opus free: a room with people never falls to it
        for name, until in ((NORTH, RESET + 7200), (SOUTH, RESET + 3600), (EAST, RESET + 5400)):
            resting(y, name, model, until)
    out, = go(y.tool_worker("family-room", {"action": "start", "brief": BRIEF, "tasks": TASKS}))
    wid = out["id"]
    assert out["ok"] and spec(y, wid)["people"] is True and y.ledger.worker_get(wid)["model"] == model
    dies(y, wid)
    if case == "next":
        new, = others(y, wid)
        assert (new["account"], new["model"], spec(y, new["id"])["people"], spec(y, new["id"])["again"]) == (SOUTH, model, True, wid)
        assert room.lines == [words.WORKER_LIMIT_THERE.format(id=wid, goes=words.WORKER_LIMIT_THERE_ON.format(again=new["id"]))]
        assert y.ledger.worker_get(wid)["relay"] == "skipped" and y.ledger.inbound_get(f"relay-{wid}") is None
    else:
        assert others(y, wid) == [] and rests(y, EAST) == {f"rate_limit:{model}": RESET + 5400}
        assert room.lines == [words.WORKER_LIMIT_THERE.format(id=wid, goes=words.WORKER_LIMIT_THERE_NONE.format(back=when(RESET + 3600)))]
        assert relayed(y, wid)
    assert not any(name in room.lines[0] for name in NAMES) and words.model_name(model) not in room.lines[0]


# T13: a death that is no limit (control)
def test_a_rooms_worker_that_dies_of_anything_else_in_its_first_seconds_rests_nothing_starts_nothing_and_is_relayed(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    died(y, wid)
    assert not any(rests(y, n) for n in NAMES) and others(y, wid) == [] and rooms["example-room"].lines == [] and relayed(y, wid)


# T14, D4: the retry waits in its account's line as any start does
def test_a_retry_whose_account_is_busy_waits_in_its_line_and_the_line_says_it_waits(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    busy = start(y, account=SOUTH)
    wid = start(y)
    assert y.ledger.worker_get(wid)["account"] == NORTH
    dies(y, wid)
    new, = others(y, wid, busy)
    assert (new["account"], y.workers.live[new["id"]]["waiting"], [r["id"] for r in y.workers.in_line(SOUTH)]) == (SOUTH, 1, [new["id"]])
    line = words.WORKER_LIMIT.format(id=wid, model="Fable 5.2", account=NORTH, at=when(RESET),
                                     goes=words.WORKER_LIMIT_ON.format(again=new["id"], to=SOUTH) + ", " + words.WAITING_ACCOUNT)
    assert rooms["example-room"].lines == [line] and line.endswith(", waiting for an account")


# T15, D1: a rest that cannot be read (control)
def test_a_rooms_worker_whose_rest_cannot_be_read_starts_nothing_says_no_line_and_is_relayed_as_before(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    (y.state / "cooldowns.json").write_text("not json, a hand edit cut short {")
    dies(y, wid)
    assert others(y, wid) == [] and rooms["example-room"].lines == [] and relayed(y, wid)


# T16, D5: the lines at their widest
def test_the_worker_limits_lines_at_their_widest_are_one_line_that_fits_a_rooms_line():
    n, acct, at, why = "a1b2c3", "a" * 64, "Wed 12:59p", words.line("the unit did not start: " + "x" * 300, 120)
    model = max((words.model_name(m) for m in config.models({}).values()), key=len)
    head = dict(id=n, model=model, account=acct, at=at)
    said = [words.WORKER_LIMIT.format(**head, goes=words.WORKER_LIMIT_ON.format(again=n, to=acct) + ", " + words.WAITING_PC),
            words.WORKER_LIMIT.format(**head, goes=words.WORKER_LIMIT_FELL.format(back=at, again=n, fell=model, to=acct)),
            words.WORKER_LIMIT.format(**head, goes=words.WORKER_LIMIT_NONE.format(back=at)),
            words.WORKER_LIMIT.format(**head, goes=words.WORKER_LIMIT_NOT.format(why=why)),
            words.WORKER_LIMIT_THERE.format(id=n, goes=words.WORKER_LIMIT_THERE_ON.format(again=n) + ", " + words.WAITING_PC),
            words.WORKER_LIMIT_THERE.format(id=n, goes=words.WORKER_LIMIT_THERE_NONE.format(back=at)),
            words.WORKER_LIMIT_THERE.format(id=n, goes=words.WORKER_LIMIT_NOT.format(why=why))]
    assert all(len(x) <= jobs.ALERT_MAX and "\n" not in x for x in said), [len(x) for x in said]
    w = f"{words.WORKING} worker {n} hit the {model} limit of account {acct}, which resets {at}"
    assert said == [f"{w}, so it starts again as {n} on account {acct}, waiting for room on the PC",
                    f"{w}; no account has it until {at}, so it starts again as {n} on {model} on account {acct}",
                    f"{w}; no account has it until {at}, so it is not started again",
                    f"{w}, and it could not start again: {why}",
                    f"{words.WORKING} worker {n} hit a usage limit, so it starts again as {n}, waiting for room on the PC",
                    f"{words.WORKING} worker {n} hit a usage limit and cannot start again before {at}",
                    f"{words.WORKING} worker {n} hit a usage limit, and it could not start again: {why}"]
    assert len(said[1]) == 297 and model == "Sonnet 5.6"


# T16b, D4 and D5: a retry that cannot start is never tried again: its line says why, cut to fit, and the relay as before
def test_a_retry_that_cannot_start_says_why_in_its_rooms_line_cut_to_fit_and_the_dead_worker_is_relayed(clocked, monkeypatch):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    calls = []

    async def refused(*a, **k):
        calls.append(k)
        return {"ok": False, "error": "the unit did not start: " + "a reason far too long " * 20}
    monkeypatch.setattr(y.workers, "start", refused)
    dies(y, wid)
    why = words.line("the unit did not start: " + "a reason far too long " * 20, 120)
    assert len(calls) == 1 and calls[0]["more"] == {"again": wid} and calls[0]["model"] == FABLE and "account" not in calls[0]
    assert rooms["example-room"].lines == [words.WORKER_LIMIT.format(
        id=wid, model="Fable 5.2", account=NORTH, at=when(RESET), goes=words.WORKER_LIMIT_NOT.format(why=why))]
    assert len(rooms["example-room"].lines[0]) <= jobs.ALERT_MAX and relayed(y, wid)


# T17, D7: a run that did something before its limit is never run again
def test_a_rooms_worker_that_made_a_tool_call_before_its_limit_keeps_the_rest_and_is_never_started_again(clocked):  # noqa: F811
    y, rec, hub, units, rooms, weeks = clocked
    three(y)
    wid = start(y)
    dies(y, wid, fable(tool=True), after=5)
    assert rests(y, NORTH) == {f"rate_limit:{FABLE}": RESET}
    assert others(y, wid) == [] and rooms["example-room"].lines == [] and relayed(y, wid)
