"""Checks a worker started with no card (the `worker` tool's start with `card` false; workers.py: uncarded, Workers.wait):
nothing of it is posted in its room, in line, running, ended or after a restart, no card and no relay turn; it runs
workers.SHORT_CAP minutes at most; and `wait` hands its room the result, the report's text and the last message, when it
ends, or says it is still going once workers.WAIT has passed. A start with a card beside it posts as before, which is the
wall a room met. Every room, brief and report here is made up."""
import asyncio
import json
import os
from pathlib import Path

from yerk_ai import card, workers
from yerk_ai import words as W

from test_people_workers import go, people
from test_workers import ROOT, Busy, ended, setup  # noqa: F401  (setup is the workers fixture: fake units, fake claude, a room)

CHECK = 'FAKE sleep=0.3 ticks=1 report="The second label reads best" result="The second, by a clear margin."'


def posted(s, wid):
    """Every card post and settle of this worker."""
    return [c for c in (*s.chan.cards, *s.chan.settled) if c[0] == f"worker:{wid}"]


def spec(folder):
    return json.loads((Path(folder) / "worker.json").read_text())


def test_a_start_with_no_card_posts_no_card_and_no_relay_and_wait_gives_its_room_the_result(setup):  # noqa: F811
    s = setup
    room = s.room()

    async def run():
        w = s.make({"r": room})
        w.begin(asyncio.get_running_loop())
        seen = await w.handle("r", {"action": "start", "brief": 'FAKE report="Shelves counted"'})   # with a card, as before
        told = await ended(s.ledger, seen["id"], relay="relayed")
        out = await w.handle("r", {"action": "start", "brief": CHECK, "tasks": ["read both labels"], "card": False})
        got = await w.handle("r", {"action": "wait", "id": out["id"]})
        return seen, told, out, got, await ended(s.ledger, out["id"])
    seen, told, out, got, row = asyncio.run(run())
    assert posted(s, seen["id"]) and told["relay"] == "relayed" and "next" not in seen       # the wall: a card, settled, and a relay turn
    assert [i for _, i in s.chan.replies] == [[f"relay-{seen['id']}"]]
    assert out["ok"] and out["card"] is None and out["next"] == W.WORKER_NO_CARD and out["cap_minutes"] == workers.SHORT_CAP == 5
    assert posted(s, out["id"]) == [] and row["card"] is None                                # nothing posted, start to end
    assert (row["exit"], row["relay"], row["relay_note"]) == ("done", "skipped", workers.NO_CARD)
    assert s.ledger.inbound_get(f"relay-{out['id']}") is None and len(s.chan.replies) == 1    # no relay turn of its own
    assert (got["ok"], got["id"], got["state"], got["first_line"]) == (True, out["id"], "done", "The second label reads best")
    assert got["text"].startswith("# The second label reads best") and got["said"] == "The second, by a clear margin."
    assert spec(out["staging"])["card"] is False and "card" not in spec(seen["staging"])
    assert s.units.calls[-1]["cap"] == 5 * 60
    prompt = (Path(out["staging"]) / "PROMPT.md").read_text()
    assert "card shows" not in prompt and "you have no card in the room's chat, and the room reads the report when you end.\n" in prompt
    assert "The room's card shows these lines as you tick them.\n" in (Path(seen["staging"]) / "PROMPT.md").read_text()


def test_one_with_no_card_runs_five_minutes_at_most_and_less_when_asked(setup):  # noqa: F811
    s = setup

    async def run():
        w = s.make({"r": Busy()})
        w.begin(asyncio.get_running_loop())
        outs = [await w.start("r", 'FAKE report="Counted"', cap_minutes=c, card=False) for c in (0, 2, 45)]
        long = await w.start("r", 'FAKE report="Counted"', cap_minutes=45)
        for x in (*outs, long):
            await ended(s.ledger, x["id"], relay=False)
        return outs, long
    outs, long = asyncio.run(run())
    assert [x["cap_minutes"] for x in outs] == [5, 2, 5] and long["cap_minutes"] == 45       # a card: what was asked, as before
    assert [c["cap"] for c in s.units.calls] == [300, 120, 300, 45 * 60]
    assert all(posted(s, x["id"]) == [] for x in outs) and posted(s, long["id"])
    said = " ".join((ROOT / "docs" / "tools.md").read_text().split())            # the tool's own words name the same two limits
    assert f"{workers.SHORT_CAP:g} minutes at most, with no card in the chat" in said
    assert f"one still going after {workers.WAIT / 60:g} minutes says so: wait again" in said


def test_wait_says_one_still_going_is_and_how_far_then_gives_the_result_once_it_ends(setup, monkeypatch):  # noqa: F811
    s = setup
    monkeypatch.setattr(workers, "WAIT", 0.2)
    monkeypatch.setattr(workers, "WAIT_STEP", 0.05)

    async def run():
        w = s.make({"r": Busy()})
        w.begin(asyncio.get_running_loop())
        out = await w.start("r", 'FAKE sleep=0.7 report="Both tins are in date"', card=False)
        early = await w.handle("r", {"action": "wait", "id": out["id"]})
        monkeypatch.setattr(workers, "WAIT", 20.0)
        late = await w.handle("r", {"action": "wait", "id": out["id"]})
        again = await w.handle("r", {"action": "wait", "id": out["id"]})          # ended already: at once
        return out, early, late, again, await w.handle("r", {"action": "wait", "id": "zz9zz9"})
    out, early, late, again, nobody = asyncio.run(run())
    assert early == {"ok": True, "id": out["id"], "state": "running",
                     "line": f"worker {out['id']} has not ended yet (under 1 min of 5): call wait again for its result"}
    assert (late["state"], late["first_line"], late["said"]) == ("done", "Both tins are in date", "finished") and again == late
    assert nobody == {"ok": False, "error": "no worker 'zz9zz9'"}
    assert card.step("mcp__yerk__worker", {"action": "wait", "id": out["id"]}) == f"waiting for worker {out['id']}"


def test_one_with_no_card_waits_in_line_runs_and_dies_with_nothing_posted_and_wait_says_each(setup, monkeypatch):  # noqa: F811
    s = setup
    monkeypatch.setattr(workers, "WAIT", 0.1)
    monkeypatch.setattr(workers, "WAIT_STEP", 0.05)

    async def run():
        w = s.make({"r": Busy()}, per_account=1)
        w.begin(asyncio.get_running_loop())
        first = await w.start("r", "FAKE sleep=0.4 exit=3", account="one", stay=True, card=False)
        second = await w.start("r", 'FAKE report="Three labels checked"', account="one", stay=True, card=False)
        lined = await w.handle("r", {"action": "wait", "id": second["id"]})
        monkeypatch.setattr(workers, "WAIT", 20.0)
        return first, second, lined, [await w.handle("r", {"action": "wait", "id": x["id"]}) for x in (first, second)]
    first, second, lined, (died, done) = asyncio.run(run())
    assert second["waiting"] == W.WAITING_ACCOUNT and second["card"] is None and second["next"] == W.WORKER_NO_CARD
    assert lined == {"ok": True, "id": second["id"], "state": "waiting",
                     "line": f"worker {second['id']} has not ended yet (waiting for an account): call wait again for its result"}
    assert (died["state"], died["exit_detail"], died["text"]) == ("died", "exit-code, exited 3", "")
    assert (done["state"], done["first_line"]) == ("done", "Three labels checked")
    assert posted(s, first["id"]) == posted(s, second["id"]) == [] and s.chan.replies == []
    assert [s.ledger.worker_get(x["id"])["relay_note"] for x in (first, second)] == [workers.NO_CARD] * 2


def test_a_restart_gives_one_with_no_card_no_card_back_and_its_end_no_relay(setup):  # noqa: F811
    s = setup
    room = s.room()

    async def run():
        loop = asyncio.get_running_loop()
        a = s.make({"r": room})
        a.begin(loop)
        out = await a.start("r", 'FAKE sleep=0.7 report="Still nothing to see"', card=False)
        loop.remove_reader(a.watch.fd)                  # the old daemon is gone; its unit is not
        os.close(a.watch.fd)
        b = s.make({"r": room})
        b.begin(loop)
        await b.reattach()
        await b.reconcile()                             # the minute's pass shows every live card again
        got = await b.handle("r", {"action": "wait", "id": out["id"]})
        return out, got, await ended(s.ledger, out["id"])
    out, got, row = asyncio.run(run())
    assert posted(s, out["id"]) == [] and s.chan.replies == [] and row["card"] is None
    assert (row["exit"], row["relay"], row["relay_note"]) == ("done", "skipped", workers.NO_CARD)
    assert (got["state"], got["first_line"]) == ("done", "Still nothing to see")


def test_every_room_that_starts_workers_starts_one_with_no_card_and_waits_for_its_own_alone(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    p.y.workers.conf.per_account = 5
    mine, owners = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes.", "card": False, "cap_minutes": 30}),
                      p.y.tool_worker("work-room", {"action": "start", "brief": "Count the shelves.", "card": False}))
    assert mine["ok"] and owners["ok"] and mine["cap_minutes"] == owners["cap_minutes"] == 5
    assert [spec(x["staging"])["card"] for x in (mine, owners)] == [False, False] and mine["next"] == owners["next"] == W.WORKER_NO_CARD
    made_up = "zz9zz9"
    theirs, nobody = go(p.y.tool_worker("family-room", {"action": "wait", "id": owners["id"]}),
                        p.y.tool_worker("family-room", {"action": "wait", "id": made_up}))
    assert json.dumps(theirs).replace(owners["id"], made_up) == json.dumps(nobody) == json.dumps({"ok": False, "error": f"no worker {made_up!r}"})
    for x in (mine, owners):
        (Path(x["staging"]) / "REPORT.md").write_text("Sorted by course\n")
        (Path(x["staging"]) / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
        go(p.y.workers.complete(x["id"]))
    got, own = go(p.y.tool_worker("family-room", {"action": "wait", "id": mine["id"]}),
                  p.y.tool_worker("work-room", {"action": "wait", "id": owners["id"]}))
    assert (got["ok"], got["state"], got["first_line"]) == (own["ok"], own["state"], own["first_line"]) == (True, "done", "Sorted by course")
    assert [p.y.ledger.worker_get(x["id"])["relay_note"] for x in (mine, owners)] == [workers.NO_CARD] * 2
    there, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "Sort the recipes.", "room": "family-room", "card": False}))
    assert there["ok"] and there["room"] == "family-room" and spec(there["staging"])["card"] is False and there["cap_minutes"] == 5
    shut = people(tmp_path / "shut", monkeypatch, mom='tools = ["Read", "Grep", "Glob"]\n')     # no trusted shell: no worker call at all
    assert go(shut.y.tool_worker("family-room", {"action": "wait", "id": mine["id"]})) == [{"ok": False, "line": W.WORKERS_OWNER_ONLY}]
