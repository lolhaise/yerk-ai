"""Checks a worker's start against the machine's hold ([workers] hold, else [needs] hold; hold.py): a start while the PC is
held waits in its account's one line with a card that says so, never naming what the hold file holds besides its time;
a path hold.usable refuses holds nothing and is said once; an empty [workers] hold is off; a stale, future-dated or garbled
file holds nothing; a running worker is never touched. The hold file is a temporary one in every test."""
import asyncio
import dataclasses
import time
from pathlib import Path

import pytest

from yerk_ai import hold, workers
from yerk_ai import words as W

from test_workers import ended, setup  # noqa: F401  (setup is the workers fixture: fake units, fake claude, a room)

WHY = "a-why-the-card-never-shows"                       # the hold file's second line: a writer's words, never shown


@pytest.fixture
def pc(tmp_path_factory, monkeypatch):
    """The hold file, in a temporary folder of its own beside the test's: the test's own folder is the daemon's state
    folder there, where a hold is refused. The host's /tmp is the writer's here, as tests/test_hold.py reads it."""
    monkeypatch.setattr(hold, "OWN_TMP", ())
    return tmp_path_factory.mktemp("pc") / "hold"


def busy(f: Path, t: float | None = None) -> None:
    """The writer's minute: the time, then a why."""
    f.write_text(f"{int(time.time() if t is None else t)}\n{WHY}\n")


def holding(w, f, minutes=10.0, key="[workers] hold"):
    w.conf = dataclasses.replace(w.conf, hold=str(f), hold_key=key, hold_minutes=minutes)
    return w


def card(s, wid):
    """The worker's card as last shown."""
    return [c for c in s.chan.cards if c[0] == f"worker:{wid}"][-1][1]


def test_a_start_while_the_pc_is_held_waits_in_line_with_a_card_that_says_it_waits_for_room_on_the_pc(setup, pc):  # noqa: F811
    s = setup
    busy(pc)

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        out = await w.start("r", 'FAKE report="Held"', account="one")
        return w, out
    w, out = asyncio.run(go())
    assert out["ok"] and out["waiting"] == W.WAITING_PC == "waiting for room on the PC" and out["line"] == 1
    assert s.units.calls == []                           # no unit while held
    row = s.ledger.worker_get(out["id"])
    assert row["waiting"] == 1 and row["queued"] and not row["finished"]
    lines = card(s, out["id"]).splitlines()
    assert lines[:3] == [f"{W.WORKING} worker waiting for room on the PC",
                         f"{W.WAITING} starts by itself when the PC has room",
                         f"{W.WAITING} 1st in line for account one"]
    assert all(W.width(x) <= W.PHONE for x in lines[:3])
    assert all(WHY not in c[1] for c in s.chan.cards)    # nothing of the file but its time is read for a card


@pytest.mark.parametrize("first", ["stale", "future", "garbled", "empty", "missing", "folder"])
def test_a_stale_a_future_dated_a_garbled_or_no_hold_holds_nothing_and_the_start_runs_at_once(setup, pc, first):  # noqa: F811
    s = setup
    if first == "stale":
        busy(pc, time.time() - 10 * 60 - 30)             # older than [needs] hold_minutes
    elif first == "future":
        busy(pc, time.time() + 120)
    elif first == "garbled":
        pc.write_text("in use since nine\n")
    elif first == "empty":
        pc.write_text("")
    elif first == "folder":
        pc.mkdir()

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        w.begin(asyncio.get_running_loop())
        out = await w.start("r", 'FAKE report="Ran"', account="one")
        return out, await ended(s.ledger, out["id"], relay=False)
    out, row = asyncio.run(go())
    assert "waiting" not in out and len(s.units.calls) == 1 and row["exit"] == "done" and not row["waiting"]


def test_a_refused_workers_hold_holds_nothing_and_is_said_once_in_the_machine_room(setup, pc, tmp_path):  # noqa: F811
    s = setup
    inside = tmp_path / "pc" / "hold"                    # inside the daemon's state folder (the test's own): refused
    inside.parent.mkdir()
    busy(inside)
    said = []

    async def say(line):
        said.append(line)

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=10), inside)
        w.begin(asyncio.get_running_loop())
        w.say = say
        a = await w.start("r", 'FAKE report="One"', account="one")
        b = await w.start("r", 'FAKE report="Two"', account="one")
        return [a, b, await ended(s.ledger, a["id"], relay=False), await ended(s.ledger, b["id"], relay=False)]
    a, b, ra, rb = asyncio.run(go())
    assert "waiting" not in a and "waiting" not in b and len(s.units.calls) == 2 and ra["exit"] == rb["exit"] == "done"
    why = hold.usable(inside, (tmp_path, ""))
    assert why == f"its folder {hold.named(inside.parent)} is inside one of the daemon's own"
    assert said == [f"{W.NOT_DONE} [workers] hold {hold.named(inside)} is not used, so no worker's start waits on it: {why}"]


def test_an_empty_workers_hold_is_off_and_with_none_set_the_needs_hold_is_read(setup, pc, tmp_path):  # noqa: F811
    s = setup
    busy(pc)
    off = workers.settings(tmp_path, {"hold": ""}, None, {"hold": str(pc), "hold_minutes": 5})
    read = workers.settings(tmp_path, {}, None, {"hold": str(pc), "hold_minutes": 5})
    own = workers.settings(tmp_path, {"hold": "/elsewhere/hold"}, None, {"hold": str(pc)})
    assert (off.hold, off.hold_key, off.hold_minutes) == ("", "[workers] hold", 5.0)
    assert (read.hold, read.hold_key, read.hold_minutes) == (str(pc), "[needs] hold", 5.0)
    assert (own.hold, own.hold_key, own.hold_minutes) == ("/elsewhere/hold", "[workers] hold", 10.0)
    assert workers.settings(tmp_path, {}).hold == ""     # as shipped: no [workers] hold, no [needs] hold, no hold

    async def go():
        w = s.make({"r": s.room()}, per_account=1)
        w.begin(asyncio.get_running_loop())
        w.conf = dataclasses.replace(off, root=w.conf.root, per_account=1)
        a = await w.start("r", 'FAKE report="Off"', account="one")
        ra = await ended(s.ledger, a["id"], relay=False)
        w.conf = dataclasses.replace(read, root=w.conf.root, per_account=1)
        b = await w.start("r", 'FAKE report="Held by the needs hold"', account="one")
        return a, ra, b
    a, ra, b = asyncio.run(go())
    assert "waiting" not in a and ra["exit"] == "done"
    assert b["waiting"] == W.WAITING_PC and len(s.units.calls) == 1

