"""Checks a need filed off a test sender's message (a webhook id in [discord] test_senders: its turn's role is test-webhook):
it is filed held with its why in the filing's one write, so nothing of the pipeline's starts it (the start at filing, the
tick's pickup, the queue, a failed builder's second start), and a person builds it (`yerk needs build`) or turns it down by
hand. The room is told what any new need is told, and a person's or the owner's filing of the same ability is a need of its
own, built as it would be had the test sender never filed. The turn's role is read in one order (room.TRUST) by a filing and
by a watched channel's batch alike, never from the room's words. Every value here is a placeholder (decision 22)."""
from __future__ import annotations

import asyncio
import itertools

import pytest
from test_needs import ASK, ops

from yerk_ai import needs
from yerk_ai.room import HARNESS, Inbound

IDS = itertools.count(1)                                 # each turn's messages ids of their own: a filing is never a retried one


def turn(y, room: str = "example-room", *senders: str) -> None:
    """`room`'s running turn holds one message of each of `senders`, the role each as the channel set it (Inbound.sender)."""
    y.rooms[room].busy, y.rooms[room].inflight = True, [Inbound(f"m-{next(IDS)}", s, "a placeholder message") for s in senders]


def files(y, room: str, *senders: str, ask: tuple[str, ...] = ASK) -> dict:
    """`ask` filed through the need tool in a turn of `senders`' messages."""
    turn(y, room, *senders)
    return asyncio.run(y.tool_need(room, *ask))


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
