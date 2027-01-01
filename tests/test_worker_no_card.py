"""Checks a worker started with no card (the `worker` tool's start with `card` false; workers.py: uncarded, Workers.wait):
nothing of it is posted in its room, running, ended or after a restart, no card and no relay turn; it runs
workers.SHORT_CAP minutes at most and waits in no line, workers.SHORT_MOST of a room's at once; and `wait` hands its room the result, the report's text and the last message, when it
ends, or says it is still going once workers.WAIT has passed, and gives no word of a result briefed for others than its
room answers then or its calling session was made for, as `report` gives none. A start with a card beside it posts as
before, which is the wall a room met. Every room, person, brief and report here is made up."""
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from yerk_ai import card, mcp_server, workers
from yerk_ai import words as W
from yerk_ai.config import audience

from test_people_workers import go, people
from test_workers import ROOT, Busy, Record, ended, setup  # noqa: F401  (setup is the workers fixture: fake units, fake claude, a room)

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
    assert f"it starts at once, {workers.SHORT_MOST} at a time at most" in said


def test_wait_says_one_still_going_is_and_how_far_then_gives_the_result_once_it_ends(setup, monkeypatch):  # noqa: F811
    s = setup
    monkeypatch.setattr(workers, "WAIT", 0.2)
    monkeypatch.setattr(workers, "WAIT_STEP", 0.05)

    async def run():
        w = s.make({"r": Busy()})
        w.begin(asyncio.get_running_loop())
        out = await w.start("r", f'FAKE {s.stays} report="Both tins are in date"', card=False)
        early = await w.handle("r", {"action": "wait", "id": out["id"]})
        monkeypatch.setattr(workers, "WAIT", 20.0)
        s.go_on()
        late = await w.handle("r", {"action": "wait", "id": out["id"]})
        again = await w.handle("r", {"action": "wait", "id": out["id"]})          # ended already: at once
        return out, early, late, again, await w.handle("r", {"action": "wait", "id": "zz9zz9"})
    out, early, late, again, nobody = asyncio.run(run())
    assert early == {"ok": True, "id": out["id"], "state": "running",
                     "line": f"worker {out['id']} has not ended yet (under 1 min of 5): call wait again for its result"}
    assert (late["state"], late["first_line"], late["said"]) == ("done", "Both tins are in date", "finished") and again == late
    assert nobody == {"ok": False, "error": "no worker 'zz9zz9'"}
    assert card.step("mcp__yerk__worker", {"action": "wait", "id": out["id"]}) == f"waiting for worker {out['id']}"


def test_one_with_no_card_starts_past_the_line_a_carded_one_waits_in_and_wait_says_each_and_how_one_died(setup, monkeypatch):  # noqa: F811
    s = setup
    monkeypatch.setattr(workers, "WAIT", 0.1)
    monkeypatch.setattr(workers, "WAIT_STEP", 0.05)

    async def run():
        w = s.make({"r": Busy()}, per_account=1)
        w.begin(asyncio.get_running_loop())
        long = await w.start("r", f'FAKE {s.stays} report="A long one"', account="one", stay=True)
        lined = await w.start("r", 'FAKE report="Behind it"', account="one", stay=True)
        said = await w.handle("r", {"action": "wait", "id": lined["id"]})
        shorts = [await w.start("r", brief, account="one", stay=stay, card=False)
                  for brief, stay in (("FAKE exit=3", True), ('FAKE report="Three labels checked"', False))]
        monkeypatch.setattr(workers, "WAIT", 20.0)
        got = [await w.handle("r", {"action": "wait", "id": x["id"]}) for x in shorts]
        still = {i: s.ledger.worker_get(x["id"])["finished"] for i, x in (("long", long), ("lined", lined))}
        s.go_on()
        for x in (long, lined):
            await ended(s.ledger, x["id"], relay=False)
        return long, lined, said, shorts, got, still
    long, lined, said, shorts, (died, done), still = asyncio.run(run())
    assert lined["waiting"] == W.WAITING_ACCOUNT and posted(s, lined["id"]) and posted(s, long["id"])      # a card: it waits, as before
    assert said == {"ok": True, "id": lined["id"], "state": "waiting",
                    "line": f"worker {lined['id']} has not ended yet (waiting for an account): call wait again for its result"}
    assert all("waiting" not in x and x["next"] == W.WORKER_NO_CARD for x in shorts)
    assert shorts[0]["moved"] == W.WORKER_PAST_SHORT.format(was="one", by=long["id"], to="one") and "the owner's word" not in shorts[0]["moved"]
    assert still == {"long": None, "lined": None}
    assert (died["state"], died["exit_detail"], died["text"], died["report"]) == ("died", "exit-code, exited 3", "finished", W.LAST_FILE)     # it wrote no file
    assert (done["state"], done["first_line"]) == ("done", "Three labels checked")
    assert [posted(s, x["id"]) for x in shorts] == [[], []] and s.chan.replies == []
    assert [s.ledger.worker_get(x["id"])["relay_note"] for x in shorts] == [workers.NO_CARD] * 2


def test_four_with_no_card_run_at_once_in_a_room_and_a_fifth_is_refused_until_one_ends(setup):  # noqa: F811
    s = setup

    async def run():
        w = s.make({"r": Busy(), "q": Busy()}, per_account=1)
        w.begin(asyncio.get_running_loop())
        carded = await w.start("r", f"FAKE {s.stays}")                                      # none of the four
        four = [await w.start("r", f"FAKE {s.stays}{first}", card=False) for first in ("-1", *[""] * (workers.SHORT_MOST - 1))]     # one by a file of its own
        rows = len(s.ledger.workers())
        fifth, with_card = await w.start("r", "FAKE", card=False), await w.start("r", "FAKE")
        made, other = len(s.ledger.workers()) - rows, await w.start("q", "FAKE", card=False)
        (s.tmp / "go-on-1").touch()                                                         # one ends, the other three run on
        await w.handle("r", {"action": "wait", "id": four[0]["id"]})
        after = await w.start("r", "FAKE", card=False)
        s.go_on()
        for x in (carded, *four, with_card, other, after):
            await ended(s.ledger, x["id"], relay=False)
        return four, fifth, with_card, made, other, after
    four, fifth, with_card, made, other, after = asyncio.run(run())
    assert workers.SHORT_MOST == 4 and all(x["ok"] and "waiting" not in x for x in four)
    assert fifth == {"ok": False, "line": W.WORKER_NO_CARD_NOT_NOW} and made == 1            # nothing made for it: the carded one alone
    assert with_card["ok"] and with_card["waiting"] == W.WAITING_ACCOUNT and other["ok"] and after["ok"]


def test_several_started_at_once_while_one_waits_in_the_accounts_line_never_pass_the_four_and_each_end_lets_its_claim_go(setup, monkeypatch):  # noqa: F811
    """Each start looked at the four and then waited for the line ahead of it to move, so six at once were six that ran."""
    s = setup

    async def run():
        w = s.make({"r": Busy(), "q": Busy()}, launcher=Record(s.tmp), per_account=1)        # its units run nothing: each stands until it is ended here
        await w.start("r", "Count the shelves.", account="one", stay=True)
        assert (await w.start("r", "Count the shelves.", account="one", stay=True))["waiting"] == W.WAITING_ACCOUNT
        moved, go_on = asyncio.Event(), asyncio.Event()

        async def line():                                    # the line's own move, held open: a launch in it takes its second
            moved.set()
            await go_on.wait()

        def six(rooms="rrrrrr"):
            return [asyncio.ensure_future(w.start(x, "Count the shelves.", account="one", card=False)) for x in rooms]
        with monkeypatch.context() as m:
            m.setattr(w, "next_in_line", line)
            starts = six("rrrrrrq")
            await asyncio.wait_for(moved.wait(), 20)
            await asyncio.sleep(0)
            claimed = sorted(w.shorts.values())
            go_on.set()
            outs = await asyncio.gather(*starts)
            left = dict(w.shorts)
            for x in outs:
                if x["ok"]:
                    await w.complete(x["id"], lost=True)
            # a start that ends any other way lets go too: refused, failed on the way, cancelled while it waited
            for _ in range(workers.SHORT_MOST + 1):
                assert (await w.start("r", " ", card=False))["error"].startswith("a worker needs a brief")
            with monkeypatch.context() as fault:
                fault.setattr(w, "room_gate", lambda room: 1 / 0)
                for _ in range(workers.SHORT_MOST + 1):
                    with pytest.raises(ZeroDivisionError):
                        await w.start("r", "Count the shelves.", card=False)
            moved.clear()
            go_on.clear()
            cut = six()
            await asyncio.wait_for(moved.wait(), 20)
            for t in cut:
                t.cancel()
            await asyncio.gather(*cut, return_exceptions=True)
            go_on.set()
            again = await asyncio.gather(*six())
        return claimed, outs, left, again, dict(w.shorts)
    claimed, outs, left, again, last = asyncio.run(run())
    assert [x["ok"] for x in outs] == [True] * 4 + [False] * 2 + [True]                      # the other room's own is none of the four
    assert outs[4] == outs[5] == {"ok": False, "line": W.WORKER_NO_CARD_NOT_NOW}
    assert claimed == ["q", "r", "r", "r", "r"] and left == last == {} and [x["ok"] for x in again] == [True] * 4 + [False] * 2


@pytest.mark.parametrize("room,starts", [("work-room", True), ("family-room", False)])
def test_while_the_machine_is_held_the_owner_s_short_check_starts_and_a_room_with_people_s_is_refused_never_left_waiting(tmp_path, monkeypatch, room, starts):
    p = people(tmp_path, monkeypatch)

    async def held():
        return True
    p.y.workers.held = held
    out, carded = go(p.y.tool_worker(room, {"action": "start", "brief": "Count the shelves.", "card": False}),
                     p.y.tool_worker(room, {"action": "start", "brief": "Count the shelves."}))
    assert (out["ok"] and "waiting" not in out) if starts else out == {"ok": False, "line": W.WORKER_NO_CARD_NOT_NOW}
    assert carded["ok"] and carded["waiting"] == W.WAITING_PC                                # one with its card waits for the PC, as before


def test_the_tool_starts_one_with_its_card_unless_told_and_hands_card_false_on(monkeypatch):
    asked = []

    class Daemon:
        async def tool_worker(self, room, req):
            return asked.append(req) or {"ok": True}

    async def none(*a, **k):
        return {}
    server = mcp_server.build(Daemon(), 0, none)
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: "r")
    for more in ({}, {"card": False}, {"card": True}):
        asyncio.run(server.call_tool("worker", {"action": "start", "brief": "look", **more}))
    assert [x["card"] for x in asked] == [True, False, True]


def test_a_restart_gives_one_with_no_card_no_card_back_and_its_end_no_relay(setup):  # noqa: F811
    s = setup
    room = s.room()

    async def run():
        loop = asyncio.get_running_loop()
        a = s.make({"r": room})
        a.begin(loop)
        out = await a.start("r", f'FAKE {s.stays} report="Still nothing to see"', card=False)
        loop.remove_reader(a.watch.fd)                  # the old daemon is gone; its unit is not
        os.close(a.watch.fd)
        b = s.make({"r": room})
        b.begin(loop)
        await b.reattach()
        await b.reconcile()                             # the minute's pass shows every live card again
        s.go_on()
        got = await b.handle("r", {"action": "wait", "id": out["id"]})
        return out, got, await ended(s.ledger, out["id"])
    out, got, row = asyncio.run(run())
    assert posted(s, out["id"]) == [] and s.chan.replies == [] and row["card"] is None
    assert (row["exit"], row["relay"], row["relay_note"]) == ("done", "skipped", workers.NO_CARD)
    assert (got["state"], got["first_line"]) == ("done", "Still nothing to see")


FAMILY, BOTH = {"privacy": "family", "people": [11]}, {"privacy": "family", "people": [11, 22]}   # a room's person, then two
KEPT = ("thistledown-4406", "larkspur-9012")        # a word only the report holds, and one only the worker's last message


class InTurn(Busy):
    """A room in a turn of its session, all the tool's wall reads of one (Workers.briefed, answering, calling): the conf its
    Room reads, which the people tool changes in place, and its live process, made for who the room answered at its start."""

    def __init__(self, conf):
        self.conf, self.rp = conf, NS(spec=NS(audience=audience("r", conf)))


@pytest.mark.parametrize("case", ["as briefed", "a person added before the wait", "a person added inside the wait",
                                  "a session made with a person dropped again"])
def test_wait_gives_no_word_of_a_result_briefed_for_others_than_its_room_answers_or_its_session_was_made_for(setup, monkeypatch, case):  # noqa: F811
    """`wait` is how one with no card hands its result over, so it keeps the wall `report` keeps (Workers.withheld), at its
    answer: a result briefed by a session made for one person is the held line alone, no word of the report or of the last
    message, once the room answers two (added in the calling turn before the wait, or while it waits), and to a session made
    for two after the second was dropped again. The owner's command line reads it whole, and nothing of it is posted."""
    s = setup
    conf = dict(FAMILY)
    room = InTurn(conf)
    monkeypatch.setattr(workers, "WAIT_STEP", 0.05)

    async def run():
        w = s.make({"r": room})
        w.begin(asyncio.get_running_loop())
        out = await w.handle("r", {"action": "start", "card": False,
                                   "brief": f'FAKE {s.stays} report="{KEPT[0]} reads best" result="{KEPT[1]}, by a clear margin."'})
        if case == "a person added before the wait":
            conf.update(BOTH)
        waiting = asyncio.ensure_future(w.handle("r", {"action": "wait", "id": out["id"]}))
        await asyncio.sleep(0)                              # the wait has read its worker once and waits for its end
        going = not waiting.done() and not s.ledger.worker_get(out["id"])["finished"]
        if case == "a person added inside the wait":
            conf.update(BOTH)
        s.go_on()
        got = first = await waiting
        if case == "a session made with a person dropped again":
            room.rp = NS(spec=NS(audience=audience("r", BOTH)))             # the next session's turn; the conf is as briefed again
            got = await w.handle("r", {"action": "wait", "id": out["id"]})
        return out, going, first, got, await w.handle("r", {"action": "report", "id": out["id"]}), await ended(s.ledger, out["id"])
    out, going, first, got, read, row = asyncio.run(run())
    held = {"ok": False, "line": W.WORKER_HELD.format(id=out["id"])}
    assert going and spec(out["staging"])["audience"] == audience("r", FAMILY) != audience("r", BOTH)   # briefed for the one
    assert KEPT[0] in workers.report(s.ledger, out["id"])["text"] and KEPT[1] in workers.last_message(Path(out["staging"]))
    if case == "as briefed":
        assert got["ok"] and KEPT[0] in got["first_line"] and KEPT[0] in got["text"] and got["said"] == f"{KEPT[1]}, by a clear margin."
        assert read == {k: v for k, v in got.items() if k != "said"}
    else:
        assert got == read == held and not [x for x in KEPT if x in json.dumps(got)]          # as `report` withholds, its line alone
        assert (first == held) is (case != "a session made with a person dropped again")       # that one's first: as briefed, given
    assert posted(s, out["id"]) == [] and s.chan.replies == [] and row["relay_note"] == workers.NO_CARD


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
