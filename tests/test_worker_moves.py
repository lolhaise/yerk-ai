"""Checks a worker whose account is full for its kind (workers.py, Workers.start, room_for, next_in_line): it starts on the
first other account in accounts.toml's order with room for it, not resting for its model and its week under the ceiling, its
answer and card saying where it went and why; with none it waits in its own account's line as before, and one in line goes
to an account that frees, the oldest first. `stay` keeps it on its own account; one given `now` never waits in a line. Every
room, account, model and brief here is made up; the units are the fake ones of test_pictures, nothing run."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import re
import time
from pathlib import Path

from test_jobs import Rec
from test_needs import ops
from test_people_workers import machine, people

from yerk_ai import words as W
from yerk_ai import workers

NAMES = ("red-acct", "green-acct", "blue-acct")
MODEL = "made-up-model"


def go(c):
    return asyncio.run(c)


def pool(tmp_path, monkeypatch):
    """The test daemon with three made-up accounts, one worker of no need at once on each, every week at 10% (`weeks`, None:
    unread), the owner room's cards recorded."""
    y, _ = ops(tmp_path, "example-room")
    a0 = y.workers.accounts[0]
    y.workers.accounts[:] = [dataclasses.replace(a0, name=n, order=i, config_dir=tmp_path / f"cfg-{n}") for i, n in enumerate(NAMES)]
    y.workers.conf = dataclasses.replace(y.workers.conf, per_account=1, account="")
    weeks: dict[str, float | None] = dict.fromkeys(NAMES, 10.0)
    monkeypatch.setattr(y.jobs, "week", lambda a, now: None if weeks.get(a.name) is None else {"pct": weeks[a.name], "resets": None})
    y.channels["example-room"] = cards = Rec()
    return y, weeks, cards


def start(y, account, **more):
    return go(y.workers.start("example-room", f"a placeholder brief for {account}", account=account, model=MODEL, **more))


def card(cards, wid):
    return [t for k, t, *_ in cards.cards if k == f"worker:{wid}"][-1].splitlines()


def says(cards, wid, line):
    """Its card's lines right under its head are `line` whole, as the card wraps it to a phone's width."""
    return card(cards, wid)[1:1 + len(W.wrap(line))] == W.wrap(line)


def waits_as_before(out, cards, account, nth=1):
    """Today's wait, to the letter: its answer's words and place, its card's first two lines, no move said, its account kept."""
    assert out["waiting"] == W.WAITING_ACCOUNT and out["line"] == nth and out["account"] == account and "moved" not in out
    assert card(cards, out["id"])[:2] == [f"{W.WORKING} worker waiting for an account",
                                         f"{W.WAITING} {W.IN_LINE.format(nth=W.nth(nth), name=account)}"]


def launched_on(y, wid):
    """The account its unit was started under (its CLAUDE_CONFIG_DIR), its ledger row's and its worker.json's."""
    call = [c for c in y.workers.launcher.calls if c["unit"] == f"yerk-worker-{wid}"][-1]
    row = y.ledger.worker_get(wid)
    spec = json.loads((Path(row["staging"]) / "worker.json").read_text())
    return Path(call["env"]["CLAUDE_CONFIG_DIR"]).name.removeprefix("cfg-"), row["account"], spec["account"]


def test_t1_a_start_named_on_a_full_account_starts_on_the_first_other_free_one_under_its_week_its_answer_and_card_naming_both(tmp_path, monkeypatch):
    y, weeks, cards = pool(tmp_path, monkeypatch)
    first = start(y, "red-acct")
    second = start(y, "red-acct")
    assert "waiting" not in second and second["account"] == "green-acct", second
    line = W.WORKER_MOVED.format(was="red-acct", by=first["id"], to="green-acct")
    assert second["moved"] == line
    assert line == f"red-acct was busy with {first['id']}, so it started on green-acct"
    assert says(cards, second["id"], line) and launched_on(y, second["id"]) == ("green-acct",) * 3
    assert y.ledger.worker_get(second["id"])["moved"] == line and "moved" not in first


def test_a_worker_whose_record_does_not_read_is_never_written_a_new_one_of_its_account_alone(tmp_path, monkeypatch):
    """worker.json holds what a worker may do: its gate, its room, whom it answers. Cut off in the middle it read as an empty one, and a move to
    another account wrote back that account and nothing else. Now a move leaves it, and its launch says why it did not start."""
    y, _, _ = pool(tmp_path, monkeypatch)
    out = start(y, NAMES[0])
    row = y.workers.live[out["id"]]
    f = Path(row["staging"]) / "worker.json"
    f.write_text(cut := f.read_text()[:40])
    y.workers.move(row, y.workers.accounts[1], W.WORKER_MOVED)
    assert f.read_text() == cut and row["account"] == y.workers.accounts[1].name
    calls = len(y.workers.launcher.calls)
    assert "cannot be read" in go(y.workers._launch(row))
    assert len(y.workers.launcher.calls) == calls and "cannot be read" in y.ledger.worker_get(out["id"])["exit_detail"]


def test_t2_the_same_start_with_stay_waits_for_its_own_account_as_before_and_the_line_never_moves_it(tmp_path, monkeypatch):
    y, weeks, cards = pool(tmp_path, monkeypatch)
    start(y, "red-acct")
    stays = start(y, "red-acct", stay=True)
    waits_as_before(stays, cards, "red-acct")
    go(y.workers.next_in_line())
    assert y.ledger.worker_get(stays["id"])["waiting"] == 1 and y.ledger.worker_get(stays["id"])["account"] == "red-acct"
    assert len(y.workers.launcher.calls) == 1


def test_t3_a_free_account_resting_for_the_starts_model_is_passed_over(tmp_path, monkeypatch):
    y, weeks, cards = pool(tmp_path, monkeypatch)
    first = start(y, "red-acct")
    y.workers.cooldowns.fail("green-acct", "rate_limit", lambda k: 3600.0, model=MODEL, until=time.time() + 3600)
    second = start(y, "red-acct")
    assert second["account"] == "blue-acct" and second["moved"] == W.WORKER_MOVED.format(was="red-acct", by=first["id"], to="blue-acct")
    assert launched_on(y, second["id"]) == ("blue-acct",) * 3


def test_t4_a_free_account_whose_week_reads_at_the_ceiling_is_passed_over_and_with_none_left_it_waits_as_before(tmp_path, monkeypatch):
    y, weeks, cards = pool(tmp_path, monkeypatch)
    first = start(y, "red-acct")
    weeks["green-acct"] = workers.WEEK_CEILING                     # at the ceiling (97): not under it
    second = start(y, "red-acct")
    assert second["account"] == "blue-acct" and second["moved"] == W.WORKER_MOVED.format(was="red-acct", by=first["id"], to="blue-acct")
    third = start(y, "red-acct")                                    # green free but at its ceiling, blue full: none left
    waits_as_before(third, cards, "red-acct")
    weeks["green-acct"] = 96.9                                      # just under: the line takes it there
    go(y.workers.next_in_line())
    assert launched_on(y, third["id"]) == ("green-acct",) * 3


def test_t5_two_in_line_on_a_full_account_another_frees_the_oldest_starts_there_the_second_keeps_its_place(tmp_path, monkeypatch):
    y, weeks, cards = pool(tmp_path, monkeypatch)
    w = y.workers
    on = {n: start(y, n) for n in NAMES}                             # every account full
    older, younger = start(y, "red-acct"), start(y, "red-acct")
    waits_as_before(older, cards, "red-acct")
    waits_as_before(younger, cards, "red-acct", 2)
    w.live.pop(on["green-acct"]["id"])                              # green's worker ended: its account frees
    go(w.next_in_line())
    assert y.ledger.worker_get(older["id"])["waiting"] == 0 and launched_on(y, older["id"]) == ("green-acct",) * 3
    line = W.WORKER_MOVED.format(was="red-acct", by=on["red-acct"]["id"], to="green-acct")
    assert y.ledger.worker_get(older["id"])["moved"] == line and says(cards, older["id"], line)
    assert y.ledger.worker_get(younger["id"])["waiting"] == 1 and y.ledger.worker_get(younger["id"])["account"] == "red-acct"
    assert card(cards, younger["id"])[:2] == [f"{W.WORKING} worker waiting for an account", f"{W.WAITING} {W.IN_LINE.format(nth='1st', name='red-acct')}"]


def test_t6_a_needs_worker_and_a_jobs_worker_are_counted_apart_so_neither_moves_the_other(tmp_path, monkeypatch):
    y, weeks, cards = pool(tmp_path, monkeypatch)
    need = {"need": {"day": "2026-01-01", "n": 1}}
    built = start(y, "red-acct", more=need)
    job = start(y, "red-acct", job="made-up-job")                   # a need on red: no reason to move a job's worker
    assert "waiting" not in built and "waiting" not in job and job["account"] == "red-acct" and "moved" not in job
    second = start(y, "red-acct", job="made-up-job")                # red full for a job's worker: the job's own named
    assert second["account"] == "green-acct" and second["moved"] == W.WORKER_MOVED.format(was="red-acct", by=job["id"], to="green-acct")
    nxt = start(y, "red-acct", more={"need": {"day": "2026-01-01", "n": 2}})   # a need's worker: the pipeline's own line, as before
    waits_as_before(nxt, cards, "red-acct")
    assert (y.workers.busy("red-acct"), y.workers.busy("red-acct", True), y.workers.busy("green-acct", True)) == (1, 1, 0)


def test_t7_a_people_rooms_worker_moves_in_its_own_rooms_order_its_card_naming_no_account(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    ops_room, fam = machine(p)
    w = p.y.workers
    w.week = lambda a, now: {"pct": 10.0, "resets": None}
    a, b = (x.name for x in p.y.accounts)
    owners = [go(p.y.tool_worker("work-room", {"action": "start", "brief": "x", "account": n})) for n in (a, b)]
    behind = go(p.y.tool_worker("work-room", {"action": "start", "brief": "y", "account": a}))     # the owner's, in line first
    mine = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes."}))
    assert behind["waiting"] and mine["waiting"] and "moved" not in mine and mine["line"] == 1, mine
    w.live.pop(owners[1]["id"])                                     # one account frees: the oldest in line takes it
    go(w.next_in_line())
    assert p.y.ledger.worker_get(behind["id"])["waiting"] == 0 and p.y.ledger.worker_get(mine["id"])["waiting"] == 1
    assert [x for x in fam.cards if x[0] == f"worker:{mine['id']}"][-1][1].splitlines()[1] == f"{W.WAITING} {W.IN_LINE_PEOPLE.format(nth='1st')}"
    w.live.pop(behind["id"])                                        # it frees again: the room's own worker goes
    go(w.next_in_line())
    row, spec = p.y.ledger.worker_get(mine["id"]), json.loads((Path(mine["staging"]) / "worker.json").read_text())
    assert row["waiting"] == 0 and row["account"] == spec["account"] == b and row["moved"]
    shell = json.loads((Path(mine["staging"]) / "settings.json").read_text())["sandbox"]["filesystem"]["denyRead"]
    assert spec["token_file"] == workers.own_token(p.y.accounts[1]) and shell == [spec["token_file"]]
    text = [x for x in fam.cards if x[0] == f"worker:{mine['id']}"][-1][1]
    assert not re.search(rf"\b({a}|{b})\b", text) and W.wrap(row["moved"])[0] not in text   # a room with people: no account named


def test_t8_nothing_free_waits_with_todays_words_exactly(tmp_path, monkeypatch):
    y, weeks, cards = pool(tmp_path, monkeypatch)
    for n in NAMES:
        start(y, n)
    out = start(y, "green-acct")
    waits_as_before(out, cards, "green-acct")
    assert y.ledger.worker_get(out["id"])["moved"] is None
    weeks.update(dict.fromkeys(NAMES))                              # no week read anywhere, one account frees: no move
    y.workers.live.pop(next(r["id"] for r in y.workers.live.values() if r["account"] == "blue-acct"))
    go(y.workers.next_in_line())
    assert y.ledger.worker_get(out["id"])["waiting"] == 1


def test_t9_every_account_full_a_start_given_now_starts_at_once_on_the_one_with_fewest_running_under_its_week(tmp_path, monkeypatch):
    y, weeks, cards = pool(tmp_path, monkeypatch)
    on = {n: start(y, n) for n in NAMES}
    first = start(y, "red-acct", now=True)                          # each has one: the first in order, its own
    assert "waiting" not in first and first["account"] == "red-acct"
    assert first["moved"] == W.WORKER_PAST_LINE.format(was="red-acct", by=on["red-acct"]["id"], to="red-acct")
    assert says(cards, first["id"], first["moved"])
    weeks["green-acct"] = 98.0                                      # over the ceiling: blue has as few
    second = start(y, "red-acct", now=True)
    by = f"{on['red-acct']['id']} and {first['id']}"
    line = W.WORKER_PAST_LINE.format(was="red-acct", by=by, to="blue-acct")
    assert second["account"] == "blue-acct" and second["moved"] == line and launched_on(y, second["id"]) == ("blue-acct",) * 3
    assert line == f"red-acct was busy with {by}: started on blue-acct past the line, on the owner's word"
    assert says(cards, second["id"], line)
    plain = start(y, "red-acct")                                    # beside it, one not given now: the queue, as before
    waits_as_before(plain, cards, "red-acct")
