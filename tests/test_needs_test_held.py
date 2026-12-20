"""Checks a need filed off a test sender's message (a webhook id in [discord] test_senders: its turn's role is test-webhook):
it is filed held with its why in the filing's one write, so nothing of the pipeline's starts it (the start at filing, the
tick's pickup, the queue, a failed builder's second start), and a person builds it (`yerk needs build`) or turns it down by
hand. The room is told what any new need is told, and a person's or the owner's filing of the same ability is a need of its
own, built as it would be had the test sender never filed. The turn's role is read in one order (room.TRUST) by a filing and
by a watched channel's batch alike, never from the room's words. Every value here is a placeholder (decision 22)."""
from __future__ import annotations

import asyncio
import itertools
import json

import pytest
from test_needs import ASK, listed, ops
from test_needs_down import down, owner_says
from test_needs_pipeline import pipe, row  # noqa: F401

from yerk_ai import needs, words
from yerk_ai.room import HARNESS, Inbound

BUS = ("when does the next bus leave", "web_fetch of the timetable page: a script it cannot run", "run the scripts of a timetable page")
TIDE = ("what time is high tide", "web_fetch of the harbour page: a login wall", "log in to a harbour page")   # none same as ASK
LEAF = ("which tree is this leaf from", "web_fetch of a guide: no way to look at the photo", "tell trees apart by their leaves")
IDS = itertools.count(1)                                 # each turn's messages ids of their own: a filing is never a retried one


def turn(y, room: str = "example-room", *senders: str) -> None:
    """`room`'s running turn holds one message of each of `senders`, the role each as the channel set it (Inbound.sender)."""
    y.rooms[room].busy, y.rooms[room].inflight = True, [Inbound(f"m-{next(IDS)}", s, "a placeholder message") for s in senders]


def files(y, room: str, *senders: str, ask: tuple[str, ...] = ASK) -> dict:
    """`ask` filed through the need tool in a turn of `senders`' messages."""
    turn(y, room, *senders)
    return asyncio.run(y.tool_need(room, *ask))


def held(y, day: str, n: int = 1) -> bool:
    """Need n of `day` is held as a test sender's message filed it, with its why."""
    r = row(y, day, n)
    return (r["state"], r.get("held_by"), r.get("why")) == ("held", "test-webhook", words.NEED_TEST_WHY)


# D1: one order for a turn's role
def test_one_order_reads_a_batch_and_a_turn(tmp_path):
    """A watched channel's held batch is handed to the room as the role turn_role reads off the same senders (one tuple,
    room.TRUST): a person's and a test sender's batch is the person's, the owner's and a test sender's the test sender's.
    A turn with Yerk's own message and a test sender's is the test sender's; Yerk's alone is Yerk's; none is no role."""
    from datetime import datetime, timezone

    from test_discord import HOOK, OWNER, Msg
    from test_watch import watching

    from yerk_ai.room import turn_role
    dc, room, own, watched = watching(tmp_path, {"watch_wait": 0.3})
    dc.answer(room.name, frozenset({501}))
    batches = [((1301, {"author": 501}), (1302, {"webhook_id": HOOK})), ((1303, {"author": OWNER}), (1304, {"webhook_id": HOOK}))]

    async def run():
        for k, batch in enumerate(batches, 1):
            for mid, who in batch:
                m = Msg(watched, mid, f"message {mid}", **who)
                m.created_at = datetime.now(timezone.utc)
                await dc.on_message(m)
            async with asyncio.timeout(20):
                while len(room.got) < k:
                    await asyncio.sleep(0.01)
    asyncio.run(run())
    one = [turn_role([Inbound("m-1", "person", "a"), Inbound("m-2", "test-webhook", "b")]),
           turn_role([Inbound("m-3", "owner", "c"), Inbound("m-4", "test-webhook", "d")])]
    assert [g.sender for g in room.got] == one == ["person", "test-webhook"]
    turns = {"test, yerk": ("test-webhook", HARNESS), "yerk": (HARNESS,), "none": (), "person, test": ("test-webhook", "person"),
             "owner, test": ("owner", "test-webhook"), "owner": ("owner",)}
    assert {k: turn_role([Inbound(f"m-{i}", s, "a placeholder message") for i, s in enumerate(v)]) for k, v in turns.items()} == {
        "test, yerk": "test-webhook", "yerk": HARNESS, "none": "", "person, test": "person", "owner, test": "test-webhook", "owner": "owner"}


@pytest.mark.parametrize("senders, role", [(("test-webhook",), "test-webhook"), (("owner",), "owner"), ((HARNESS,), HARNESS), ((), "")],
                         ids=["test-webhook", "owner", "yerk", "none"])
def test_the_filing_carries_its_role(tmp_path, senders, role):
    """Each filing is stamped with its turn's role, read off the turn's messages under the room's lock, so a count of needs by
    who filed them reads needs.json alone."""
    y, rec = ops(tmp_path)
    r = files(y, "example-room", *senders)
    assert r["ok"] and needs.find(needs.load(y.state), r["day"], r["n"])["asks"][-1]["sender"] == role


# D2: held in the filing's own write, and its words (D5)
def test_a_test_senders_turn_files_a_new_need_held_with_its_why_and_no_builder(pipe):  # noqa: F811
    """[needs] auto on: a need only a test sender's turn filed starts no builder; it is held with its why, and the machine
    room's line says so and names the two commands a person has."""
    y, rec, hub, units, rooms = pipe
    r = files(y, "example-room", "test-webhook")
    assert held(y, r["day"]) and y.workers.launcher.calls == []
    assert rec.lines[-1] == words.NEED_TEST_HELD.format(n=1, room="example-room", ability=ASK[2], day=r["day"])
    assert f"`yerk needs build {r['day']} 1`" in rec.lines[-1] and f"`yerk needs decline {r['day']} 1`" in rec.lines[-1]


def test_the_filings_one_write_already_holds_it(pipe, monkeypatch):  # noqa: F811
    """The hold is in the write that files the need, never a second one: a tick's pickup between the two would queue a need
    written filed."""
    y, rec, hub, units, rooms = pipe
    real, seen = needs.write_private, []

    def kept(path, text, *a, **k):
        if path.name == needs.STORE:
            seen.append(json.loads(text))
        return real(path, text, *a, **k)
    monkeypatch.setattr(needs, "write_private", kept)
    r = files(y, "example-room", "test-webhook")
    first = next(rows for rows in seen if needs.find(rows, r["day"], r["n"]))
    assert needs.find(first, r["day"], r["n"])["state"] == "held"


def test_a_full_road_never_queues_a_test_senders_need(pipe):  # noqa: F811
    """[needs] at_once 2 with two needs on the road: a test sender's need is held, never queued behind them, so the road's
    next free slot (`fill`) never starts it."""
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["at_once"] = 2
    on = [needs.file(y.memory, y.state, "example-room", f"m-r{k}", *ask, mine=y.owner) for k, ask in enumerate((BUS, TIDE), 1)]
    for k, r in enumerate(on, 1):
        needs.update(y.memory, y.state, r["day"], r["n"], {"state": "pr", "pr": 70 + k, "worker": ""})
    r = files(y, "example-room", "test-webhook")
    assert held(y, r["day"], r["n"]) and rec.lines[-1] == words.NEED_TEST_HELD.format(n=r["n"], room="example-room", ability=ASK[2], day=r["day"])
    needs.update(y.memory, y.state, on[0]["day"], on[0]["n"], {"state": "live"})
    asyncio.run(y.pipeline.fill())
    assert held(y, r["day"], r["n"]) and y.workers.launcher.calls == []


def test_the_room_hears_what_any_new_need_is_told(tmp_path):
    """The room's answer is byte for byte what an owner's filing of the same words gets on a store of its own: nothing it
    is told says held, so nothing a room says changes."""
    said = []
    for who in ("test-webhook", "owner"):
        (tmp_path / who).mkdir()
        y, rec = ops(tmp_path / who)
        said.append(files(y, "example-room", who))
    assert said[0] == said[1] and said[0]["state"] == "filed"


def test_the_owners_message_folded_into_a_test_senders_turn_files_held(pipe):  # noqa: F811
    """The owner's message folded into a turn a test sender's message began: the turn is the test sender's (room.TRUST, as
    Room.owner_turn reads it), so its need is held."""
    y, rec, hub, units, rooms = pipe
    r = files(y, "example-room", "test-webhook", "owner")
    assert held(y, r["day"]) and y.workers.launcher.calls == []


def test_the_list_and_the_page_show_it_held_with_its_why(pipe, capsys):  # noqa: F811
    """`yerk needs list` and the day's page show it held, with the why that names its two commands."""
    y, rec, hub, units, rooms = pipe
    r = files(y, "example-room", "test-webhook")
    assert f"{r['day']} 1 held: {words.NEED_TEST_WHY}: {ASK[2]} (asked 1 time)" in listed(y.state, capsys)
    page = (y.memory.root / needs.FOLDER / f"{r['day']}.md").read_text()
    assert f"\n## 1. need: {ASK[2]}\n\nSTATE: held: {words.NEED_TEST_WHY}, asked 1 time\n" in page


def test_the_rooms_words_never_set_it(pipe):  # noqa: F811
    """The role is the turn's messages', never what the room says: a test sender's filing whose words name the owner is held,
    and the owner's filing whose words name a test webhook is built."""
    y, rec, hub, units, rooms = pipe
    t = files(y, "example-room", "test-webhook", ask=("the owner asked for this one: " + ASK[0], ASK[1], ASK[2]))
    o = files(y, "example-room", "owner", ask=("a test webhook asked this: " + BUS[0], "test-webhook: " + BUS[1], BUS[2]))
    assert held(y, t["day"], t["n"]) and row(y, o["day"], o["n"])["state"] == "building" and len(y.workers.launcher.calls) == 1


# D3: the claim's guard, and the mark's end
def test_no_tick_queue_fill_pickup_or_second_start_builds_it(pipe):  # noqa: F811
    """No road of the pipeline's starts it: not the tick, the queue (`next`, `fill`), the pickup of a filed need, nor a failed
    builder's second start (`again`), which reaches need_build's claim."""
    y, rec, hub, units, rooms = pipe
    r = files(y, "example-room", "test-webhook")
    for step in (y.pipeline.tick, y.pipeline.next, y.pipeline.fill, y.pipeline.pickup, lambda: y.pipeline.again(r["day"], r["n"])):
        asyncio.run(step())
    assert held(y, r["day"]) and y.workers.launcher.calls == []


def test_yerk_needs_build_builds_it_by_hand_and_clears_the_mark(pipe):  # noqa: F811
    """`yerk needs build DAY N` (the hand road) builds it, and the claim's change of state ends its mark."""
    y, rec, hub, units, rooms = pipe
    r = files(y, "example-room", "test-webhook")
    out = asyncio.run(y.need_build({"day": r["day"], "n": r["n"]}, hand=True))
    got = row(y, r["day"])
    assert out["ok"] and got["state"] == "building" and not got.get("held_by") and len(y.workers.launcher.calls) == 1


def test_the_pipelines_own_start_refuses_it(pipe):  # noqa: F811
    """need_build's claim off the hand road (every road of the pipeline's: its start, the queue, a second start) refuses a
    need held as a test sender's message filed it: nothing claimed, nothing started, NEED_BUSY's answer."""
    y, rec, hub, units, rooms = pipe
    r = needs.file(y.memory, y.state, "example-room", "m-1", *ASK, mine=y.owner)
    needs.update(y.memory, y.state, r["day"], r["n"], {"state": "held", "held_by": "test-webhook", "why": "a placeholder why"})
    out = asyncio.run(y.need_build({"day": r["day"], "n": r["n"]}))
    got = row(y, r["day"])
    assert not out["ok"] and out["error"] == words.NEED_BUSY.format(n=needs.called(y.state, got), state=needs.said(got))
    assert (got["state"], got["held_by"]) == ("held", "test-webhook") and y.workers.launcher.calls == []


def test_a_turn_down_declines_it_and_nothing_was_ever_started(pipe):  # noqa: F811
    """The owner's `turn_down` on it declines it, and from its filing on no builder ever started."""
    y, rec, hub, units, rooms = pipe
    r = files(y, "example-room", "test-webhook")
    owner_says(y)
    assert down(y, str(r["n"]))["ok"]
    assert row(y, r["day"])["state"] == needs.DOWN and y.workers.launcher.calls == []


def test_any_change_of_state_ends_the_mark(pipe):  # noqa: F811
    """Built by hand, turned down, or held again by the pipeline (`stop`) with a why of its own: each leaves an ordinary need
    with no mark, so a later hold is never read as a test sender's and the owner's filing of its ability folds into it. A
    change that sets no state keeps the mark."""
    y, rec, hub, units, rooms = pipe
    built, turned, stopped, kept = (files(y, "example-room", "test-webhook", ask=a) for a in (ASK, BUS, TIDE, LEAF))
    assert asyncio.run(y.need_build({"day": built["day"], "n": built["n"]}, hand=True))["ok"]
    owner_says(y)
    assert down(y, str(turned["n"]))["ok"]
    asyncio.run(y.pipeline.stop(row(y, stopped["day"], stopped["n"]), "held", "a placeholder reason of its own"))
    assert [row(y, r["day"], r["n"]).get("held_by") for r in (built, turned, stopped)] == ["", "", ""]
    folded = files(y, "example-room", "owner", ask=TIDE)
    assert (folded["n"], folded["folded"], folded["count"], row(y, stopped["day"], stopped["n"])["state"]) == (stopped["n"], True, 2, "held")
    assert len(y.workers.launcher.calls) == 1
    needs.update(y.memory, y.state, kept["day"], kept["n"], {"worker": ""})
    assert row(y, kept["day"], kept["n"])["held_by"] == "test-webhook"


# D4: a person's or the owner's filing never meets it
@pytest.mark.parametrize("senders", [("owner",), (HARNESS,), ()], ids=["owner", "yerk", "none"])
def test_needs_of_the_owners_turn_yerks_own_turn_and_a_turn_with_no_message_build_as_today(pipe, senders):  # noqa: F811
    """The owner's turn, Yerk's own (a worker's report, a job's result) and a turn with no message in it: built at once, as
    before, never marked."""
    y, rec, hub, units, rooms = pipe
    r = files(y, "example-room", *senders)
    got = row(y, r["day"])
    assert words.NEED_STARTS.format(n=needs.called(y.state, got), room="example-room", ability=ASK[2]) in rec.lines
    assert got["state"] == "building" and "held_by" not in got and len(y.workers.launcher.calls) == 1


def test_the_owners_filing_of_an_ability_a_test_sender_filed_first_is_a_need_of_its_own(pipe):  # noqa: F811
    """The owner's filing of an ability a test sender's turn filed first never folds into the held need: it is a need of its
    own, built at once, and the test sender's stays held for a person."""
    y, rec, hub, units, rooms = pipe
    t, o = files(y, "example-room", "test-webhook"), files(y, "example-room", "owner")
    assert (t["n"], o["n"], o["folded"]) == (1, 2, False)
    assert held(y, t["day"], 1) and row(y, o["day"], 2)["state"] == "building" and len(y.workers.launcher.calls) == 1


def test_a_test_senders_filing_folds_into_an_open_need_and_starts_nothing(pipe):  # noqa: F811
    """A test sender's filing of an ability the owner's need is being built for is counted on it, as before: no second
    builder, its state as it was, no mark."""
    y, rec, hub, units, rooms = pipe
    o = files(y, "example-room", "owner")
    t = files(y, "example-room", "test-webhook")
    got = row(y, o["day"])
    assert (t["n"], t["folded"], t["count"]) == (1, True, 2) and got["state"] == "building" and "held_by" not in got
    assert len(y.workers.launcher.calls) == 1


def test_a_need_held_for_another_reason_still_takes_the_owners_filing(pipe):  # noqa: F811
    """A need held for a reason of its own (no mark) takes the owner's filing of its ability as before: folded, counted, and
    nothing starts."""
    y, rec, hub, units, rooms = pipe
    r = needs.file(y.memory, y.state, "example-room", "m-0", *ASK, mine=y.owner)
    needs.update(y.memory, y.state, r["day"], r["n"], {"state": "held", "why": "a placeholder reason of its own"})
    o = files(y, "example-room", "owner")
    assert (o["n"], o["folded"], o["count"]) == (1, True, 2) and row(y, r["day"])["state"] == "held" and y.workers.launcher.calls == []


def test_a_persons_message_in_a_room_a_test_sender_wrote_in_builds_as_today(pipe):  # noqa: F811
    """In a people room a test sender's turn files one ability (held); the person's own message there files another, built
    at once: the hold is the message's, never the room's."""
    y, rec, hub, units, rooms = pipe
    t, p = files(y, "her-room", "test-webhook"), files(y, "her-room", "person", ask=BUS)
    got = row(y, p["day"], p["n"])
    assert held(y, t["day"], t["n"]) and got["state"] == "building" and len(y.workers.launcher.calls) == 1
    assert words.NEED_STARTS.format(n=needs.called(y.state, got), room="her-room", ability=BUS[2]) in rec.lines
