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



def rounds_of(w, pc):
    """Each round of the workers' loop, as it begins: whether the hold's file was there."""
    rounds, look = [], w.look

    async def looks():
        rounds.append(pc.exists())
        await look()
    w.look = looks
    return rounds


async def gone_by(rounds, n):
    """`n` more rounds, each begun after this call and over."""
    n, end = n + len(rounds) + 1, time.monotonic() + 30
    while len(rounds) < n:
        assert time.monotonic() < end, f"the workers' loop came round {len(rounds)} times in 30 s, not {n}"
        await asyncio.sleep(0.01)


async def launched(s, n, timeout=20.0):
    """The units' calls once there are `n` of them."""
    end = time.monotonic() + timeout
    while time.monotonic() < end and len(s.units.calls) < n:
        await asyncio.sleep(0.02)
    return [c["unit"] for c in s.units.calls]


def test_a_held_start_starts_by_itself_within_one_round_of_the_loop_after_the_hold_ends(setup, pc, monkeypatch):  # noqa: F811
    s = setup
    monkeypatch.setattr(workers, "PUMP_EVERY", 0.05)
    busy(pc)

    async def go():
        rounds = rounds_of(w := holding(s.make({"r": s.room()}, per_account=1), pc), pc)
        w.begin(asyncio.get_running_loop())
        out = await w.start("r", 'FAKE report="After the hold"', account="one")
        await gone_by(rounds, 3)                         # while held: nothing starts
        assert s.units.calls == [] and s.ledger.worker_get(out["id"])["waiting"] == 1
        pc.unlink()                                      # the writer's PC has room: the file is gone
        units = await launched(s, 1)
        assert rounds.count(False) <= 1                  # in the first round that finds it gone, or in the one under way
        return out, units, await ended(s.ledger, out["id"], relay=False)
    out, units, row = asyncio.run(go())
    assert units == [f"yerk-worker-{out['id']}"] and row["exit"] == "done" and row["waiting"] == 0
    assert row["started"] >= row["queued"]


def test_two_held_starts_on_one_account_start_one_at_a_time_after_the_hold_in_the_order_they_came(setup, pc, monkeypatch):  # noqa: F811
    s = setup
    monkeypatch.setattr(workers, "PUMP_EVERY", 0.05)
    busy(pc)

    async def go():
        rounds = rounds_of(w := holding(s.make({"r": s.room()}, per_account=1), pc), pc)
        w.begin(asyncio.get_running_loop())
        a = await w.start("r", f'FAKE {s.stays} report="A"', account="one")
        b = await w.start("r", 'FAKE report="B"', account="one")
        assert (a["line"], b["line"]) == (1, 2) and s.units.calls == []
        assert card(s, b["id"]).splitlines()[2] == f"{W.WAITING} 2nd in line for account one"
        pc.unlink()
        assert await launched(s, 1) == [f"yerk-worker-{a['id']}"]
        await gone_by(rounds, 2)                         # with the account busy: b stays in line
        assert len(s.units.calls) == 1
        lines = card(s, b["id"]).splitlines()            # waits for its account now, first in line
        assert lines[:2] == [f"{W.WORKING} worker waiting for an account", f"{W.WAITING} 1st in line for account one"]
        s.go_on()
        ra = await ended(s.ledger, a["id"], relay=False)
        rb = await ended(s.ledger, b["id"], relay=False)
        return a, b, ra, rb
    a, b, ra, rb = asyncio.run(go())
    assert [c["unit"] for c in s.units.calls] == [f"yerk-worker-{a['id']}", f"yerk-worker-{b['id']}"]
    assert rb["started"] >= ra["finished"] - 0.05


def test_an_account_wait_and_a_hold_wait_on_one_account_keep_one_line_in_the_order_they_came(setup, pc, monkeypatch):  # noqa: F811
    s = setup
    monkeypatch.setattr(workers, "PUMP_EVERY", 0.05)

    async def go():
        rounds = rounds_of(w := holding(s.make({"r": s.room()}, per_account=1), pc), pc)
        w.begin(asyncio.get_running_loop())
        x = await w.start("r", f'FAKE {s.stays} report="X"', account="one")
        y = await w.start("r", 'FAKE report="Y"', account="one")          # its account is busy
        busy(pc)
        z = await w.start("r", 'FAKE report="Z"', account="one")          # held, behind y
        assert y["waiting"] == W.WAITING_ACCOUNT and z["waiting"] == W.WAITING_PC and (y["line"], z["line"]) == (1, 2)
        assert [r["id"] for r in w.in_line("one")] == [y["id"], z["id"]]
        await gone_by(rounds, 1)                         # while held: y's card says it waits for the PC too
        assert card(s, y["id"]).splitlines()[:3] == [f"{W.WORKING} worker waiting for room on the PC",
                                                     f"{W.WAITING} starts by itself when the PC has room",
                                                     f"{W.WAITING} 1st in line for account one"]
        s.go_on()
        await ended(s.ledger, x["id"], relay=False)      # x ends while held: nothing after it starts
        await gone_by(rounds, 2)
        assert len(s.units.calls) == 1
        pc.unlink()
        for r in (y, z):
            await ended(s.ledger, r["id"], relay=False)
        return x, y, z
    x, y, z = asyncio.run(go())
    assert [c["unit"] for c in s.units.calls] == [f"yerk-worker-{r['id']}" for r in (x, y, z)]


def test_a_start_right_after_the_hold_ends_goes_behind_those_already_in_line(setup, pc):  # noqa: F811
    s = setup
    busy(pc)

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        w.begin(asyncio.get_running_loop())              # its round every PUMP_EVERY (5 s): it never looks in this test
        a = await w.start("r", f'FAKE {s.stays} report="A"', account="one")
        pc.unlink()                                      # the hold ends before the loop has looked
        b = await w.start("r", 'FAKE report="B"', account="one")
        first = [c["unit"] for c in s.units.calls]
        s.go_on()
        return a, b, first, await ended(s.ledger, a["id"], relay=False), await ended(s.ledger, b["id"], relay=False)
    a, b, first, ra, rb = asyncio.run(go())
    assert b["waiting"] == W.WAITING_ACCOUNT and first == [f"yerk-worker-{a['id']}"]
    assert rb["started"] >= ra["finished"] - 0.05


def test_a_hold_that_begins_while_a_worker_runs_leaves_it_running_untouched(setup, pc):  # noqa: F811
    s = setup
    stops = []

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        w.begin(asyncio.get_running_loop())
        first = await w.start("r", f'FAKE {s.stays} report="Ran through the hold"', account="one")
        busy(pc)                                         # the PC reads busy while it runs
        real = s.units.stop
        s.units.stop = lambda unit: (stops.append(unit), real(unit))
        second = await w.start("r", 'FAKE report="Waits"', account="one")
        await w.next_in_line()
        s.go_on()
        return first, second, await ended(s.ledger, first["id"], relay=False)
    first, second, row = asyncio.run(go())
    assert "waiting" not in first and second["waiting"] == W.WAITING_PC
    assert stops == [] and row["exit"] == "done" and not row["stop_requested"]
    assert len(s.units.calls) == 1                       # the second never launched while held


def test_a_start_given_now_launches_at_once_while_held_and_its_card_says_it_started_past_the_hold(setup, pc):  # noqa: F811
    s = setup
    busy(pc)

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        w.begin(asyncio.get_running_loop())
        out = await w.handle("r", {"action": "start", "brief": f'FAKE {s.stays} report="Asked for now"', "account": "one",
                                   "now": True})                       # what the tool and /control hand on
        shown = card(s, out["id"])
        s.go_on()
        return out, shown, await ended(s.ledger, out["id"], relay=False)
    out, shown, row = asyncio.run(go())
    assert out["ok"] and "waiting" not in out and len(s.units.calls) == 1 and row["exit"] == "done"
    lines = shown.splitlines()
    assert lines[1] == "started past the PC's hold, as asked" == W.PAST_NOW and shown.count(W.PAST_NOW) == 1
    assert W.width(f"{W.WAITING} {lines[1]}") <= W.PHONE and row["past"] == "now"


def test_a_start_given_now_with_no_hold_says_nothing_of_one(setup, pc):  # noqa: F811
    s = setup

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        w.begin(asyncio.get_running_loop())
        out = await w.start("r", f'FAKE {s.stays} report="No hold"', account="one", now=True)
        shown = card(s, out["id"])
        s.go_on()
        return out, shown, await ended(s.ledger, out["id"], relay=False)
    out, shown, row = asyncio.run(go())
    assert "waiting" not in out and W.PAST_NOW not in shown and row["past"] == "ask"


def test_a_start_given_now_passes_its_accounts_line_too_at_once_past_the_hold_while_one_held_waits(setup, pc):  # noqa: F811
    s = setup
    busy(pc)

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        w.begin(asyncio.get_running_loop())
        a = await w.start("r", f'FAKE {s.stays} report="A"', account="one", now=True)
        held = await w.start("r", 'FAKE report="Held"', account="one")
        b = await w.start("r", 'FAKE report="B"', account="one", now=True)       # its account full, no week read: there, past the line
        assert held["waiting"] == W.WAITING_PC and held["line"] == 1 and "waiting" not in b and b["account"] == "one"
        assert b["moved"] == W.WORKER_PAST_LINE.format(was="one", by=a["id"], to="one")
        assert card(s, b["id"]).splitlines()[1:1 + len(W.wrap(b["moved"]))] == W.wrap(b["moved"])
        s.go_on()
        await ended(s.ledger, a["id"], relay=False)
        rb = await ended(s.ledger, b["id"], relay=False)
        return a, held, b, rb
    a, held, b, rb = asyncio.run(go())
    assert [c["unit"] for c in s.units.calls] == [f"yerk-worker-{a['id']}", f"yerk-worker-{b['id']}"]
    assert rb["past"] == "now" and s.ledger.worker_get(held["id"])["waiting"] == 1     # the held one still waits


def test_now_reaches_the_daemon_from_the_command_line_and_the_room_tool(monkeypatch, tmp_path):
    from yerk_ai import cli, mcp_server
    asked: list[dict] = []
    monkeypatch.setattr(cli, "_control", lambda state, payload, timeout: asked.append(payload["worker"]) or {"ok": True})
    (brief := tmp_path / "brief.md").write_text("look\n")
    assert cli.main(["worker", "start", "--brief", str(brief), "--now"]) == 0
    assert cli.main(["worker", "start", "--brief", str(brief)]) == 0

    class Daemon:
        async def tool_worker(self, room, req):
            return asked.append(req) or {"ok": True}

    async def none(*a, **k):
        return {}
    server = mcp_server.build(Daemon(), 0, none)
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "r")
    asyncio.run(server.call_tool("worker", {"action": "start", "brief": "look", "now": True}))
    asyncio.run(server.call_tool("worker", {"action": "start", "brief": "look"}))
    assert [r["now"] for r in asked] == [True, False, True, False]


def back(s, w, wid, seconds):
    """The worker in line `seconds` longer than it has been, in memory and in the ledger alike."""
    w.live[wid]["queued"] = float(w.live[wid]["queued"]) - seconds
    s.ledger.worker_set(wid, queued=w.live[wid]["queued"])


@pytest.mark.parametrize("waited,said", [(3601, ["started past the hold after 60 min"]),
                                         (600_000, ["started past the hold after 166 h 40 min"])])   # the widest it says
def test_a_worker_held_past_hold_most_starts_anyway_and_its_card_says_so_once(setup, pc, waited, said):  # noqa: F811
    s = setup
    busy(pc)

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        w.begin(asyncio.get_running_loop())
        out = await w.start("r", f'FAKE {s.stays} report="Past the most"', account="one")
        await w.look()
        assert s.units.calls == []                       # in line under the most: still held
        back(s, w, out["id"], waited)
        busy(pc)
        await w.look()                                   # a round: in line past [workers] hold_most, so it starts
        await w.look()                                   # and a second round starts nothing more
        shown = card(s, out["id"])
        s.go_on()
        return out, shown, await ended(s.ledger, out["id"], relay=False)
    out, shown, row = asyncio.run(go())
    assert len(s.units.calls) == 1 and row["exit"] == "done" and row["past"] == "most"
    lines = shown.splitlines()
    assert lines[1:1 + len(said)] == said and shown.count("started past the hold") == 1
    assert all(W.width(x) <= W.PHONE for x in lines)


def test_hold_most_zero_lets_a_held_worker_wait_with_no_limit(setup, pc, tmp_path):  # noqa: F811
    s = setup
    busy(pc)
    assert workers.settings(tmp_path, {}).hold_most == 60.0 == workers.HOLD_MOST
    assert [workers.settings(tmp_path, {"hold_most": v}).hold_most for v in ("0", 0, 15, "x", -3)] == [0.0, 0.0, 15.0, 60.0, 60.0]

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        w.conf = dataclasses.replace(w.conf, hold_most=0.0)
        out = await w.start("r", 'FAKE report="Waits on"', account="one")
        back(s, w, out["id"], 10 * 24 * 3600)            # ten days in line
        busy(pc)
        await w.look()
        return out
    out = asyncio.run(go())
    assert s.units.calls == [] and s.ledger.worker_get(out["id"])["waiting"] == 1
    assert card(s, out["id"]).splitlines()[0] == f"{W.WORKING} worker waiting for room on the PC"


def test_two_starts_in_line_in_the_same_millisecond_keep_the_order_they_came_in(setup, pc, monkeypatch):  # noqa: F811
    s = setup
    busy(pc, 1000)
    monkeypatch.setattr(workers.time, "time", lambda: 1000.0)   # one clock reading for both starts

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=1), pc)
        got = [await w.start("r", f'FAKE report="{n}"', account="one") for n in range(4)]
        return w, got
    w, got = asyncio.run(go())
    assert [r["id"] for r in w.in_line("one")] == [g["id"] for g in got] and [g["line"] for g in got] == [1, 2, 3, 4]
    assert [s.ledger.worker_get(g["id"])["queued"] for g in got] == [1000.0, 1000.001, 1000.002, 1000.003]


def test_a_restart_while_held_keeps_the_worker_in_line_unlaunched_with_the_same_card_until_the_hold_ends(setup, pc):  # noqa: F811
    s = setup
    busy(pc)

    async def go():
        w = holding(s.make({"r": s.room()}, per_account=2), pc)    # room on its account: only the hold keeps it
        out = await w.start("r", 'FAKE report="Kept in line"', account="one")
        now = await w.start("r", 'FAKE report="Asked for now"', account="one", now=True)
        before, n = {k: card(s, k) for k in (out["id"], now["id"])}, len(s.chan.cards)
        w2 = holding(s.make({"r": s.room()}, per_account=2), pc)   # the daemon again, the same ledger
        w2.begin(asyncio.get_running_loop())
        await w2.reattach()
        after = [c for c in s.chan.cards[n:] if c[0] == f"worker:{out['id']}"]
        await w2.look()
        held_still = (s.ledger.worker_get(out["id"])["waiting"], [c["unit"] for c in s.units.calls])
        pc.unlink()
        await w2.look()
        return out, now, before, after, held_still, await ended(s.ledger, out["id"], relay=False)
    out, now, before, after, held_still, row = asyncio.run(go())
    assert [t for _, t, _ in after] == [before[out["id"]]]          # shown once again, as it was, never as an account wait
    assert before[out["id"]].splitlines()[0] == f"{W.WORKING} worker waiting for room on the PC"
    assert held_still == (1, [f"yerk-worker-{now['id']}"])         # the one given now started before the restart; it did not
    assert row["exit"] == "done" and s.units.calls[-1]["unit"] == f"yerk-worker-{out['id']}"


def test_the_hand_road_builder_starts_past_the_hold_and_the_pipelines_own_waits(tmp_path, pc):
    """`yerk needs build` by hand is never held (the needs hold's promise): its builder starts with `now`, its card saying
    so; the same need's builder started by the pipeline's own road waits in line for the PC."""
    from test_needs import ASK, need, ops
    y, rec = ops(tmp_path, "example-room")
    y.conf["needs"] = {"account": y.accounts[-1].name, "auto": False}
    holding(y.workers, pc)
    busy(pc)
    day = need(y, "example-room", *ASK)["day"]
    hand = asyncio.run(y.control({"needs": {"action": "build", "day": day, "n": 1}}))
    assert hand["ok"] and "waiting" not in hand and len(y.workers.launcher.calls) == 1
    assert y.ledger.worker_get(hand["id"])["past"] == "now"
    other = need(y, "example-room", "what does this chalkboard say", "no board reader", "read a chalkboard")   # nothing built names it
    own = asyncio.run(y.need_build({"day": other["day"], "n": other["n"]}))   # the pipeline's road: no hand
    assert own["ok"] and own["waiting"] == W.WAITING_PC and len(y.workers.launcher.calls) == 1
