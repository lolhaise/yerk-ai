"""Checks the workers' line while a launch of it is under way (workers.py next_in_line, _launch, reattach, _show), which takes a
second or so: a worker stopped in that time is never started, whether it still stood in line, was on its way out of it or its unit
was just being made; none is started twice when two looks at the line run at once; a card settled meanwhile is never drawn over. By the
`worker` tool and the loop's own rounds. The unit is the fake one of test_pictures, held at its start by the test; rooms and briefs are made up."""
from __future__ import annotations

import asyncio
import dataclasses
import threading

from test_worker_moves import pool

from yerk_ai import words

ROOM = "example-room"


class Line:
    """Two workers of the room in one account's line, by its own tool, while the PC is held; `free` ends the hold. Each unit's start
    says it began (`until`) and waits for `go`."""

    def __init__(self, tmp_path, monkeypatch, n: int = 2):
        self.y, _, self.cards = pool(tmp_path, monkeypatch)
        w = self.w = self.y.workers
        w.accounts[:], w.conf = w.accounts[:1], dataclasses.replace(w.conf, per_account=n + 1)          # room for one more: a full account would hide a second start
        self.on, self.n, self.started, self.stops, self.ended = True, n, [], [], []
        self.go, self.begun, real = threading.Event(), threading.Event(), w.launcher.start
        self.asked: list[str] = []                         # the workers a launch hook was asked about: each on its way to a unit

        async def hook(row) -> str:
            self.asked.append(row["id"])
            return ""
        w.launches.append(hook)

        async def held() -> bool:
            return self.on

        def start(unit, *a, **k):
            self.started.append(unit)
            if self.started.count(unit) > 1:               # as systemd says it
                raise OSError(f"systemd-run exited 1: Unit {unit}.service was already loaded or has a fragment file.")
            self.begun.set()
            assert self.go.wait(20)
            real(unit, *a, **k)
        settle = self.cards.worker_settle

        async def worker_settle(room, key, text, how, message_id=None):
            self.ended.append(key)
            return await settle(room, key, text, how, message_id)
        monkeypatch.setattr(w, "held", held)
        monkeypatch.setattr(w, "ask", lambda room, msg: None)            # no room runs a turn for a report
        monkeypatch.setattr(w.launcher, "start", start)
        monkeypatch.setattr(w.launcher, "stop", self.stops.append)
        monkeypatch.setattr(self.cards, "worker_settle", worker_settle)

    async def tool(self, **req):
        return await self.y.tool_worker(ROOM, req)

    async def queue(self) -> list[str]:
        out = [await self.tool(action="start", brief=f"a made-up brief {i}") for i in range(self.n)]
        assert [o["waiting"] for o in out] == [words.WAITING_PC] * self.n, out
        return [o["id"] for o in out]

    async def until(self, event: threading.Event) -> None:
        assert await asyncio.to_thread(event.wait, 20)

    def row(self, wid: str) -> dict:
        return self.y.ledger.worker_get(wid)

    def drawn(self, wid: str) -> list[str]:
        return [t for k, t, *_ in self.cards.cards if k == f"worker:{wid}"]


def test_a_worker_stopped_in_line_while_the_one_ahead_is_launched_is_never_started(tmp_path, monkeypatch):
    line = Line(tmp_path, monkeypatch)

    async def go():
        first, second = await line.queue()
        line.on = False
        look = asyncio.ensure_future(line.w.look())
        await line.until(line.begun)
        out = await line.tool(action="stop", id=second)
        assert out == {"ok": True, "id": second, "stopped": "it was still waiting for an account"}
        line.go.set()
        await look
        await line.w.reconcile()                           # and at the minute's pass
        assert line.started == [f"yerk-worker-{first}"] and line.asked == [first]
        assert line.row(second)["exit"] == "stopped" and second not in line.w.live and first in line.w.live
    asyncio.run(go())


def test_a_worker_stopped_while_the_one_ahead_is_moved_to_an_account_that_freed_is_never_started(tmp_path, monkeypatch):
    """The line's second walk: their own account stays full, and two others have room."""
    line = Line(tmp_path, monkeypatch)
    w, own = line.w, line.w.accounts[0]
    others = [dataclasses.replace(own, name=n, order=i, config_dir=tmp_path / f"cfg-{n}") for i, n in enumerate(("spare-1", "spare-2"), 1)]
    monkeypatch.setattr(w, "week", lambda a, now: {"pct": 10.0, "resets": None})
    monkeypatch.setattr(w, "busy", lambda account, need=False: w.conf.per_account if account == own.name else 0)

    async def go():
        first, second = await line.queue()
        w.accounts.extend(others)
        line.on = False
        look = asyncio.ensure_future(w.look())
        await line.until(line.begun)
        assert (await line.tool(action="stop", id=second))["ok"]
        line.go.set()
        await look
        assert line.started == [f"yerk-worker-{first}"] and line.asked == [first] and line.row(first)["account"] == "spare-1"
        assert line.row(second)["exit"] == "stopped" and second not in w.live
    asyncio.run(go())


def test_two_looks_at_the_line_at_once_start_each_worker_once(tmp_path, monkeypatch):
    line = Line(tmp_path, monkeypatch)

    async def go():
        ids = await line.queue()
        line.on = False
        looks = [asyncio.ensure_future(line.w.look()) for _ in range(3)]            # the loop's round, an end's and the minute's pass
        await line.until(line.begun)
        line.go.set()
        await asyncio.gather(*looks)
        assert sorted(line.started) == sorted(f"yerk-worker-{i}" for i in ids)
        assert [line.row(i)["exit"] for i in ids] == [None, None] and set(line.w.live) == set(ids)     # both run: none settled as "did not start"
    asyncio.run(go())


def test_a_worker_stopped_on_its_way_out_of_the_line_has_no_unit_made(tmp_path, monkeypatch):
    line = Line(tmp_path, monkeypatch, n=1)
    line.go.set()
    there, on = asyncio.Event(), asyncio.Event()

    async def hook(row) -> str:                            # a launch hook that reads the week: the worker is out of its line, and has no unit
        there.set()
        await on.wait()
        return ""
    line.w.launches.append(hook)

    async def go():
        wid, = await line.queue()
        line.on = False
        look = asyncio.ensure_future(line.w.look())
        await asyncio.wait_for(there.wait(), 20)
        assert (await line.tool(action="stop", id=wid))["ok"]
        on.set()
        await look
        assert line.started == [] and line.row(wid)["exit"] == "stopped" and wid not in line.w.live
    asyncio.run(go())


def test_a_stop_that_comes_while_the_unit_is_being_made_is_asked_again_once_it_is_there(tmp_path, monkeypatch):
    line = Line(tmp_path, monkeypatch, n=1)

    async def go():
        wid, = await line.queue()
        line.on = False
        look = asyncio.ensure_future(line.w.look())
        await line.until(line.begun)
        out = await line.tool(action="stop", id=wid)
        assert out["ok"] and line.stops == [f"yerk-worker-{wid}"]                    # systemd has no such unit yet: this one stops nothing
        line.go.set()
        await look
        assert line.stops == [f"yerk-worker-{wid}"] * 2 and line.w.launcher.calls
    asyncio.run(go())


def test_a_card_settled_while_the_lines_places_are_told_is_not_drawn_over(tmp_path, monkeypatch):
    line = Line(tmp_path, monkeypatch, n=3)
    there, on, shown = asyncio.Event(), asyncio.Event(), line.cards.worker_card

    async def go():
        first, second, third = await line.queue()

        async def worker_card(room, key, text, message_id=None):
            if key == f"worker:{second}":                  # the line's cards are told one by one, each an edit that takes its time
                there.set()
                await on.wait()
            return await shown(room, key, text, message_id)
        monkeypatch.setattr(line.cards, "worker_card", worker_card)
        stop = asyncio.ensure_future(line.tool(action="stop", id=first))       # the two behind it move up, and their cards are told so
        await asyncio.wait_for(there.wait(), 20)
        last = asyncio.ensure_future(line.tool(action="stop", id=third))       # the last in line, stopped while the one before it is told
        while f"worker:{third}" not in line.ended:
            await asyncio.sleep(0.01)
        n = len(line.drawn(third))
        on.set()
        await asyncio.wait_for(asyncio.gather(stop, last), 20)
        assert line.ended == [f"worker:{first}", f"worker:{third}"] and len(line.drawn(third)) == n, line.drawn(third)[n:]
    asyncio.run(go())


def test_a_card_settled_while_the_minutes_pass_goes_through_the_others_is_not_drawn_over(tmp_path, monkeypatch):
    line = Line(tmp_path, monkeypatch)
    line.on, there, on, shown = False, asyncio.Event(), asyncio.Event(), line.cards.worker_card
    line.go.set()

    async def go():
        first, second = [(await line.tool(action="start", brief=f"a made-up brief {i}"))["id"] for i in range(2)]

        async def worker_card(room, key, text, message_id=None):
            if key == f"worker:{first}":
                there.set()
                await on.wait()
            return await shown(room, key, text, message_id)
        monkeypatch.setattr(line.cards, "worker_card", worker_card)
        pas = asyncio.ensure_future(line.w.reconcile())
        await asyncio.wait_for(there.wait(), 20)
        await line.w.complete(second)                      # its unit ended: settled, its card with it
        n = len(line.drawn(second))
        on.set()
        await pas
        assert line.ended == [f"worker:{second}"] and len(line.drawn(second)) == n, line.drawn(second)[n:]
    asyncio.run(go())


def test_a_worker_stopped_while_a_start_goes_through_the_ledgers_rows_is_not_put_back_in_line(tmp_path, monkeypatch):
    line = Line(tmp_path, monkeypatch)
    line.go.set()

    async def go():
        first, second = await line.queue()
        line.w.live.clear()                                # the daemon came back: both rows are read, still in line
        line.w.ledger.worker_set(first, waiting=0)         # the first ran, and its unit is gone: settling it takes its time
        there, on, tell = asyncio.Event(), asyncio.Event(), line.w.tell

        async def told(row, end) -> None:
            if row["id"] == first:
                there.set()
                await on.wait()
            await tell(row, end)
        monkeypatch.setattr(line.w, "tell", told)
        monkeypatch.setattr(line.w, "_gone", lambda row: asyncio.sleep(0, True))
        back = asyncio.ensure_future(line.w.reattach())
        await asyncio.wait_for(there.wait(), 20)
        assert (await line.tool(action="stop", id=second))["ok"]
        n = len(line.drawn(second))
        on.set()
        await back
        assert second not in line.w.live and len(line.drawn(second)) == n, line.drawn(second)[n:]
        line.on = False
        await line.w.look()
        assert line.started == line.asked == [] and line.row(second)["exit"] == "stopped"
    asyncio.run(go())
