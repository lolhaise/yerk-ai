"""Checks a restart that comes while rooms are in the middle of something. A planned stop writes down which turn it cut and is never a
try of its messages; the next start takes the turn up again, once, and tells the session that was cut, and no other, what was lost,
what of it is done and what may have gone through; a call let through on the owner's word whose end never came is said so, there and
when it is asked again. Then the restart itself: at once, waiting for a memory index rebuild and, a minute at most, the running turn
of the room that asked. Rooms, people, ids, addresses and texts are placeholders."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import signal
import sqlite3
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_discord import OTHER_CH, OWNER, ROOM_CH, Chan as DiscordChan, Client, Msg
from test_emails import Gmail, at
from test_gates import Rec, call, setup as gates_setup
from test_restart_invariants import restart as restart_watching
from test_room import Chan, env, wait_idle  # noqa: F401  (env: the room fixture)
from test_watch import ROOM as WATCH_ROOM, WATCHED

from yerk_ai import cuts, emails, engine, gates, ledger as ledgermod, room as roommod, setup, texts, words, workers
from yerk_ai.accounts import Account, Cooldowns
from yerk_ai.channels.discord import CUT_MOST, DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE, audience
from yerk_ai.daemon import Yerkd
from yerk_ai.ledger import LATE, Ledger
from yerk_ai.room import Inbound

FAKE = Path(__file__).with_name("fake_claude.py")
ROOM, OTHER = "example-room", "example-quiet"
PUSH = {"command": "git push origin main"}
NEW = (("inbound", "cut_turn"), ("inbound", "cuts"), ("approvals", "use"), ("approvals", "ended"))
HEAD = "[your reply to this was cut by a restart "
AGAIN = "[redelivered after a restart]"


def until(test, timeout=20):
    end = time.time() + timeout
    while not test() and time.time() < end:
        time.sleep(0.02)
    assert test()


async def seen(test, timeout=20):
    end = time.time() + timeout
    while not test() and time.time() < end:
        await asyncio.sleep(0.02)
    assert test()


def cut_line(parts="none", done="none", loose="", n=0):
    """words.REPLY_CUT, whole, as the session gets it."""
    return (f"[your reply to this was cut by a restart {n} s ago. What you were writing is lost and nobody saw it; a line \"No response "
            "requested.\" above is put there by the program when a reply is cut, it is not your answer. What you did stands in your "
            f"session above. Already in the room, not to be posted again: {parts}. Done and recorded: {done}. {loose}A call above whose "
            "result says it was cut, killed, interrupted or closed may have done its work: look before you do it again, and say in your "
            "reply what you redid.]")


# T1
def columns(path, table):
    db = sqlite3.connect(path)
    try:
        return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
    finally:
        db.close()


def before_this_build(m):
    """The ledger code before these four columns, as a deploy rolled back runs it."""
    m.setattr(ledgermod, "ADDED", {t: {c: k for c, k in cols.items() if (t, c) not in NEW} for t, cols in ledgermod.ADDED.items()})
    m.setattr(ledgermod, "INBOUND", tuple(c for c in ledgermod.INBOUND if ("inbound", c) not in NEW))
    m.setattr(ledgermod, "MIGRATIONS", [x for x in ledgermod.MIGRATIONS if x[0] <= 3])


def test_the_ledger_gains_the_four_columns_by_itself_keeps_its_version_and_the_code_before_still_opens_it(tmp_path, monkeypatch):
    """T1: a ledger from before this build, opened once: the four columns are there, its rows empty in them, its version the same
    (a step of MIGRATIONS would make the code before refuse it, so a failed deploy could not roll back). The way back: the code
    that does not know them opens it, reads and writes as before."""
    path = tmp_path / "l.sqlite"
    with monkeypatch.context() as m:
        before_this_build(m)
        old = Ledger(path)
        old.inbound_add("m-1", "r", "c", "owner", 1)
        hid, v = old.hold_add("r", "push", "a push", 0), old.version()
        old.close()
    assert not {c for t, c in NEW if c in columns(path, t)} and v == 3
    new = Ledger(path)
    assert {(t, c) for t, c in NEW if c in columns(path, t)} == set(NEW) and new.version() == v and new.migrated == []
    assert [new.inbound_get("m-1")[c] for c in ("cut_turn", "cuts")] == [None, None]
    assert [new.approval(hid)[c] for c in ("use", "ended")] == [None, None]
    assert new.cut("r", "tk-1", "s-1", time.time(), {"m-1": 0}, asked=True) == 1
    new.close()
    with monkeypatch.context() as m:                                   # the way back
        before_this_build(m)
        back = Ledger(path)
        assert back.version() == v and back.migrated == [] and back.inbound_add("m-2", "r", "c", "owner", 1)
        back.inbound_set("m-1", state="running", attempts=1)
        hid2 = back.hold_add("r", "push", "another push", 0, call="git push")
        assert back.approve("r", "owner", 1800.0, word="m-2")["what"] == "another push"
        back._update("approvals", "id", hid2, {"released": time.time()})       # as that code writes a release
        assert back.inbound_get("m-1")["attempts"] == 1 and back.approval(hid2)["released"]
        assert [r["message_id"] for r in back.inbound_open("r")] == ["m-1", "m-2"]
        back.close()


# the room on the stand-in, and the adapter's recovery of it at the next start
def adapter(ledger, tmp, room, texts_):
    """The next start's adapter over a stand-in Discord that holds each message of `texts_` (id: its words) in the room's channel."""
    client = Client()
    d = DiscordChannel("token", OWNER, [], ledger, client=client, state=tmp)
    d.add_room(ROOM_CH, room)
    ch = client.chans[ROOM_CH]
    ch.old = {int(k): Msg(ch, int(k), v) for k, v in texts_.items()}
    return d, ch


def say(room, ledger, mid, text):
    ledger.inbound_add(mid, room.name, str(ROOM_CH), "owner", len(text), audience=audience(room.name, room.conf))
    return room.submit(Inbound(mid, "owner", text))


def mid_turn(room, *ids):
    """Waits until the room's turn holds each of `ids`, written and being read, and the row of each says so: the mark of an earlier cut
    is off it, which the room's thread takes off one row after the other."""
    until(lambda: room.reading and room.rp is not None and [m.id for m in room.inflight] == list(ids) and all(
        r["state"] == "running" and not r["cut_turn"] for i in ids if (r := room.ledger.inbound_get(i))))


def wait_for_thread(room):
    """The room's own thread has ended: whatever it does after a stop, it has done."""
    until(lambda: not any(t.name == f"room-{room.name}" and t.is_alive() for t in threading.enumerate()))


def crash(room):
    """The daemon gone with no stop: nothing written, the room's thread left for dead, its process with it."""
    room.closing = True
    room.halt.set()
    rp = room.rp
    rp.end_now()
    rp.close()                                                         # its session's lock goes with the dead process
    wait_idle(room)


def state_of(ledger, *ids):
    return [tuple(ledger.inbound_get(i).get(k) for k in ("state", "attempts", "cut_turn", "cuts")) for i in ids]


def test_a_stop_marks_each_message_of_the_turn_counts_no_try_and_the_next_start_runs_them_as_one_turn_every_time(env):  # noqa: F811
    """T2: two messages in one turn, stopped five times in a row: each time both rows keep the turn's key, their attempts as before
    the run and no count of a stop the room never asked for; each next start runs them again as one turn with the line on what was
    cut. The sixth is let run: answered once, one reply for both, and the mark is gone from the rows once they were written."""
    make, ledger, tmp = env
    room, texts_ = make(Chan()), {"1": "HANG the plan for the week", "2": "and the budget"}
    say(room, ledger, "1", texts_["1"])
    mid_turn(room, "1")
    assert say(room, ledger, "2", texts_["2"]) == "folded"
    keys = []
    for n in range(5):
        mid_turn(room, "1", "2")
        assert [x[2] for x in state_of(ledger, "1", "2")] == [None, None]                       # written again: no mark stands
        keys.append(room.turn_key)
        assert room.shutdown() is True
        wait_idle(room)
        assert state_of(ledger, "1", "2") == [("running", 0, keys[-1], 0)] * 2, n
        room = make(chan := Chan())
        d, ch = adapter(ledger, tmp, room, texts_ if n < 4 else {**texts_, "1": "HOLD_OPEN the plan for the week"})
        asyncio.run(d.recover(ROOM_CH, room))
        assert ch.sent == []                                                                  # nothing posted for it
    wait_idle(room)
    assert len(set(keys)) == 5 and len(chan.replies) == 1 and chan.replies[0][1] == ["1", "2"]
    got = re.sub(r"a restart \d+ s ago", "a restart 0 s ago", chan.replies[0][0])                 # however long the start took
    assert got.count(HEAD) == got.count(cut_line(n=0)) == 2 and AGAIN not in got                  # the whole line, one on each
    assert [x[:3] for x in state_of(ledger, "1", "2")] == [("answered", 1, None)] * 2
    assert [(r["gate"], r["decision"], r["rule"]) for r in ledger.rows(20, "gates")] == [("stop", "cut", "")] * 5


def test_a_crash_writes_nothing_and_keeps_its_two_tries(env):  # noqa: F811
    """T2, the control: a daemon that dies with no stop marks nothing: its message runs once more with the old line, and after a
    second crash it is ended, said in the room. A planned stop between the two is no try: it runs again with the new line."""
    make, ledger, tmp = env
    room = make(Chan())
    say(room, ledger, "1", "HANG the plan")
    mid_turn(room, "1")
    crash(room)
    assert state_of(ledger, "1") == [("running", 1, None, None)]
    for n, end, after in ((1, "stop", 1), (2, "crash", 2)):
        room = make(Chan())
        d, ch = adapter(ledger, tmp, room, {"1": "HANG the plan"})
        asyncio.run(d.recover(ROOM_CH, room))
        mid_turn(room, "1")
        told = room.inflight[0].sent
        assert (told == f"HANG the plan\n{AGAIN}") if n == 1 else (HEAD in told and AGAIN not in told), n
        room.shutdown() if end == "stop" else crash(room)
        assert state_of(ledger, "1")[0][1] == after, n
    room = make(Chan())
    d, ch = adapter(ledger, tmp, room, {"1": "HANG the plan"})
    asyncio.run(d.recover(ROOM_CH, room))
    assert [m.content for m in ch.sent] == [f"{words.NOT_DONE} {words.NOT_RUN_AGAIN}"] and not room.busy
    assert ledger.inbound_get("1")["state"] == "abandoned" and ledger.inbound_get("1")["note"] == "redelivered once already"


def test_a_message_never_written_when_the_stop_came_runs_plainly_and_one_answered_is_never_marked(env):  # noqa: F811
    """T2: a message still waiting (the process starting) has no reply to cut: its row is as it came, and it runs with no line. A
    row already answered when the stop takes the lock is left as it is."""
    make, ledger, tmp = env
    room = make(Chan())
    ledger.inbound_add("1", "r", str(ROOM_CH), "owner", 5, audience=audience("r", room.conf))
    room.busy = True
    room.queue.append(Inbound("1", "owner", "hello"))
    assert room.shutdown() is True and state_of(ledger, "1") == [("received", 0, None, None)] and ledger.rows(5, "gates") == []
    room = make(chan := Chan())
    d, _ = adapter(ledger, tmp, room, {"1": "hello"})
    asyncio.run(d.recover(ROOM_CH, room))
    wait_idle(room)
    assert chan.replies == [("echo: hello", ["1"])]
    room.busy, room.inflight = True, [Inbound("1", "owner", "hello")]                          # its reply went out this moment
    room.shutdown()
    assert state_of(ledger, "1") == [("answered", 1, None, None)] and ledger.rows(5, "gates") == []


def test_a_message_waiting_behind_the_cut_turn_opens_no_card_as_the_daemon_stops_and_loses_its_waiting_mark_at_the_next_start(env):  # noqa: F811
    """T2: another person's message queued behind the turn a stop cuts: no turn begins for it as the daemon goes (a card posted then
    stood with nothing under it until the next start), its row is as it came, and at the next start it runs, the mark that said it
    was waiting taken off; a mark someone else put stays."""
    make, ledger, tmp = env
    room = make(chan := Chan())
    ledger.inbound_add("1", "r", str(ROOM_CH), "alex", 4, audience=audience("r", room.conf))
    room.submit(Inbound("1", "alex", "HANG"))
    mid_turn(room, "1")
    for mid in ("2", "3"):
        ledger.inbound_add(mid, "r", str(ROOM_CH), "beta", 4, audience=audience("r", room.conf))
        assert room.submit(Inbound(mid, "beta", "and mine")) == "queued"
    cards = len(chan.cards)
    assert room.shutdown() is True
    wait_for_thread(room)
    assert len(chan.cards) == cards and not room.busy and state_of(ledger, "2") == [("received", 0, None, None)]
    ledger.inbound_set("1", state="answered")
    room = make(chan := Chan())
    d, ch = adapter(ledger, tmp, room, {"2": "and mine", "3": "and mine"})
    ch.old[2].reactions = [SimpleNamespace(emoji=words.WAIT_MARK, me=True), SimpleNamespace(emoji="x", me=True)]
    ch.old[3].reactions = [SimpleNamespace(emoji=words.WAIT_MARK, me=False)]
    asyncio.run(d.recover(ROOM_CH, room))
    until(lambda: all(ledger.inbound_get(i)["state"] == "answered" for i in ("2", "3")))
    assert ch.reactions == [(2, "-", words.WAIT_MARK)]


def test_an_edit_of_a_message_waiting_to_be_taken_up_again_keeps_the_line_on_its_cut_reply(env):  # noqa: F811
    """T2: edited while it waits for its turn, the message runs as edited and its session is still told what was cut."""
    make, ledger, tmp = env
    room = make(Chan())
    room.busy = True
    room.submit(Inbound("1", "owner", f"the plan\n{HEAD}1 s ago.]", cut=(("s-1", f"\n{HEAD}1 s ago.]", f"\n{AGAIN}"),)))
    assert room.revise("1", "the new plan") and room.queue[0].text == f"the new plan\n{HEAD}1 s ago.]"


# the daemon whole: rooms on the real adapter over a stand-in Discord, one state folder across restarts
class Box:
    """One install across restarts: each `up` is a new daemon on the same state folder and the same stand-in Discord."""

    def __init__(self, tmp_path, monkeypatch, rooms=((ROOM, ROOM_CH),)):
        monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
        monkeypatch.setenv("FAKE_CLAUDE_STDIN", str(tmp_path / "said.jsonl"))
        monkeypatch.setattr("yerk_ai.daemon.notify", lambda *a: None)
        monkeypatch.setattr("yerk_ai.daemon.Yerkd.first_pack", lambda self, room: "")
        self.state, self.rooms = tmp_path / "state", rooms
        self.state.mkdir()
        self.chans = {cid: DiscordChan(cid) for _, cid in rooms}
        self.heard = tmp_path / "said.jsonl"

    def said(self):
        """Each line the stand-in for Claude Code was written, in order; one it is still writing is not there yet."""
        return [json.loads(x) for x in self.heard.read_text().splitlines(keepends=True) if x.endswith("\n")] if self.heard.is_file() else []

    @contextlib.asynccontextmanager
    async def up(self):
        y = Yerkd(EXAMPLE_PRIVATE, self.state, only_account=Account("one", self.state / "cfg1"))
        client = Client()
        client.chans = self.chans
        dc = DiscordChannel("token", OWNER, [], y.ledger, client=client, state=self.state)
        dc.loop = asyncio.get_running_loop()
        for name, cid in self.rooms:
            dc.add_room(cid, y.add_room(name, dc))
        for cid, room in list(dc.rooms.items()):
            await dc.recover(cid, room)
        try:
            yield y, dc
        finally:
            if not any(r.closing for r in y.rooms.values()):
                await self.stop(y)

    async def stop(self, y):
        """The stop systemd asks for: SIGTERM, taken by the daemon's own road (Yerkd.until_stopped), to the end of its process: its rooms'
        threads are over, so nothing of it is written into the next start (a cut turn's own row, once it stood there as the newest)."""
        async def close():
            pass
        tasks = [asyncio.create_task(asyncio.Event().wait())]
        asyncio.get_running_loop().call_later(0.02, os.kill, os.getpid(), signal.SIGTERM)
        await y.until_stopped(tasks, close)
        await seen(lambda: not {f"room-{r}" for r in y.rooms} & {t.name for t in threading.enumerate()})

    async def hear(self, dc, cid, mid, text):
        """The owner's message in a room's channel, as Discord hands it over and as it is read back after a restart."""
        ch = self.chans[cid]
        ch.old[mid] = m = Msg(ch, mid, text)
        await dc.on_message(m)
        return m


def waiting(state, *rooms, **more):
    """setup's waiting record, as the config tool's restart leaves it for the rooms that asked; `goes`, as its run writes it right before it restarts yerkd."""
    setup.keep_waits(state, {"unit": "yerkd-standin", "changes": [{"name": "config restart", "op": "restart", "room": r} for r in rooms], **more})


def test_only_a_restart_the_room_itself_asked_for_is_counted_and_the_fourth_ends_the_message(tmp_path, monkeypatch):
    """T3: two rooms mid-turn, four restarts asked by the first one (the waiting record names it): its message is taken up again
    after the third and ended after the fourth, said in its room; the other room's, cut by the same four, is taken up every time."""
    box = Box(tmp_path, monkeypatch, ((ROOM, ROOM_CH), (OTHER, OTHER_CH)))

    async def go():
        for n in range(1, 5):
            async with box.up() as (y, dc):
                if n == 1:
                    await box.hear(dc, ROOM_CH, 101, "HANG restart yourself")
                    await box.hear(dc, OTHER_CH, 201, "HANG the plan")
                await seen(lambda: all(r.reading and len(r.inflight) == 1 for r in y.rooms.values()))
                waiting(box.state, ROOM, goes=time.time())
                await box.stop(y)
                assert state_of(y.ledger, "101", "201") == [("running", 0, y.rooms[ROOM].turn_key, n), ("running", 0, y.rooms[OTHER].turn_key, 0)]
            posted = [m.content for m in box.chans[ROOM_CH].sent]
            assert not any(words.NOT_RUN_AGAIN in x for x in posted), n
        async with box.up() as (y, dc):
            await seen(lambda: y.rooms[OTHER].reading and len(y.rooms[OTHER].inflight) == 1)
            assert not y.rooms[ROOM].busy and y.ledger.inbound_get("101")["state"] == "abandoned"
            assert y.ledger.inbound_get("101")["note"] == "cut by 4 restarts its own room asked for"
    asyncio.run(go())
    assert CUT_MOST == 3 and [m.content for m in box.chans[ROOM_CH].sent][-1] == f"{words.NOT_DONE} {words.NOT_RUN_AGAIN}"
    assert not any(words.NOT_RUN_AGAIN in m.content for m in box.chans[OTHER_CH].sent)


@pytest.mark.parametrize("held", ["before-it-is-made", "before-it-launches", "as-it-launches", "once-it-is-up"])
def test_a_stop_that_lands_as_a_room_s_process_starts_leaves_none_running_and_its_message_to_the_next_start(tmp_path, monkeypatch, caplog, held):
    """The process is the room's only once its start is done, so a stop in between ended nothing: the start went on, the message was written into it, and it ran on
    behind yerkd. The start stands still at `held` until the stop asks for its end, or has gone by without."""
    box, made, there, go = Box(tmp_path, monkeypatch), [], threading.Event(), threading.Event()

    def still():
        if not there.is_set():
            there.set()
            assert go.wait(20)

    def wrap(m, owner, name, before=lambda: None, after=lambda got: None):
        def fn(*a, real=getattr(owner, name), **k):
            before()
            got = real(*a, **k)
            after(got)
            return got
        m.setattr(owner, name, fn)

    async def play():
        with monkeypatch.context() as m:
            async with box.up() as (y, dc):
                r = y.rooms[ROOM]
                wrap(m, roommod.Room, "_made", after=made.append)
                if held == "once-it-is-up":
                    wrap(m, roommod, "started", after=lambda got: still())
                else:
                    wrap(m, *{"before-it-is-made": (r, "spec"), "before-it-launches": (engine.RoomProcess, "launch_settings"),
                              "as-it-launches": (engine.scope, "behind")}[held], before=still)
                wrap(m, engine.RoomProcess, "never_launch", before=go.set)             # the stop asks for its end
                wrap(m, roommod.Room, "shutdown", after=lambda got: go.set())          # or is over
                await box.hear(dc, ROOM_CH, 101, "go on")
                assert await asyncio.to_thread(there.wait, 20) and r.busy and not r.reading
                await box.stop(y)                                                      # to the end of the room's thread
                assert [rp.proc is not None and rp.proc.poll() is None for rp in made] == [False] * (held != "before-it-is-made")
                assert (r.busy, box.said()) == (False, []) and state_of(y.ledger, "101")[0][:2] == ("received", 0)
        assert not [x for x in caplog.records if x.exc_info] and not [c.content for c in box.chans[ROOM_CH].sent if words.NOT_DONE in c.content]
        async with box.up() as (y, dc):
            await seen(lambda: y.ledger.inbound_get("101")["state"] == "answered")
        assert len(box.said()) == 1
    asyncio.run(play())


def test_a_deploy_s_stop_in_the_wait_is_no_room_s_own_and_the_waiting_restart_s_is_the_asking_room_s(tmp_path, monkeypatch):
    """A room's restart waits for hours, and its record names the room all that time: whatever stopped yerkd meanwhile was one of the four stops of the room's
    own after which its message is ended. Two stops in the wait, a deploy's, count for nobody; then the waiting run itself, as it runs, restarts yerkd."""
    box = Box(tmp_path, monkeypatch, ((ROOM, ROOM_CH), (OTHER, OTHER_CH)))
    waiting(box.state, ROOM, asked={ROOM: time.time() - 3600})
    monkeypatch.setattr(setup.status, "alive", lambda state: True)
    monkeypatch.setattr(setup.status, "ask", lambda state: {"rooms": []})

    def cuts(y):
        return [y.ledger.inbound_get(i)["cuts"] for i in ("101", "201")]

    async def go():
        for n in range(3):
            async with box.up() as (y, dc):
                if not n:
                    await box.hear(dc, ROOM_CH, 101, "HANG restart yourself")
                    await box.hear(dc, OTHER_CH, 201, "HANG the plan")
                await seen(lambda: all(r.reading and len(r.inflight) == 1 for r in y.rooms.values()))
                if n < 2:
                    await box.stop(y)
                    assert cuts(y) == [0, 0] and setup.asked_by(setup.waits(box.state)).keys() == {ROOM}
                    continue
                loop, said = asyncio.get_running_loop(), []
                monkeypatch.setattr(setup.deploy, "Systemd", lambda unit: SimpleNamespace(
                    unit=unit, restart=lambda: asyncio.run_coroutine_threadsafe(box.stop(y), loop).result(30)))
                assert await asyncio.to_thread(setup.restart, EXAMPLE_PRIVATE, box.state, say=said.append) == 0, said
                assert cuts(y) == [1, 0] and setup.waits(box.state) == {}
    asyncio.run(go())


def test_the_waiting_run_s_word_that_it_restarts_yerkd_is_good_for_that_stop_alone(tmp_path):
    """`goes` in the record: of no use to a yerkd that began after it (the very start it led to), nor once its call can no longer be the one that stops yerkd (its
    run ended between the two), nor when it is no time at all."""
    now = time.time()
    for goes, began, own in ((now, now - 5, {ROOM}), (now - 100, now - 200, {ROOM}), (now - 5, now - 1, set()), (now - 1000, now - 2000, set()),
                             (None, now - 5, set()), ("soon", now - 5, set())):
        waiting(tmp_path, ROOM, **({} if goes is None else {"goes": goes}))
        assert setup.own_stop(tmp_path, began).keys() == own, (goes, began)


def hooked(y, event, use, tool="Bash", ti=None, sid="sid-g", **more):
    return call(y, {"hook_event_name": event, "tool_name": tool, "tool_input": PUSH if ti is None else ti, "tool_use_id": use, "session_id": sid, **more})


def let_through(y, room, use, ti=None, tool="Bash"):
    """One call held, the owner's word said, the same call again: let through under tool_use id `use`. Its approvals row's id."""
    room.busy = True
    assert hooked(y, "PreToolUse", f"{use}-held", tool, ti)["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert y.ledger.approve(room.name, "owner", 1800.0)
    assert hooked(y, "PreToolUse", use, tool, ti) == {}
    return y.ledger._first("SELECT id FROM approvals WHERE released IS NOT NULL ORDER BY released DESC", ())["id"]


def test_a_released_call_keeps_its_id_and_its_end_and_one_cut_between_has_none(tmp_path):
    """T4: the call let through keeps its tool_use id; its PostToolUse writes its end, its PostToolUseFailure too; another call's end
    writes nothing on it. One cut between the two has no end, after a planned stop (a failure the stop itself causes is no end)
    and after a kill alike: nothing is written for it at the stop."""
    y, room, _ = gates_setup(tmp_path)
    done, failed = let_through(y, room, "toolu_1"), let_through(y, room, "toolu_2")
    assert [y.ledger.approval(i)["use"] for i in (done, failed)] == ["toolu_1", "toolu_2"]
    assert [y.ledger.approval(i)["ended"] for i in (done, failed)] == [None, None] and y.uses == {"toolu_1", "toolu_2"}
    hooked(y, "PostToolUse", "toolu_9")
    assert y.ledger.approval(done)["ended"] is None
    hooked(y, "PostToolUse", "toolu_1")
    hooked(y, "PostToolUseFailure", "toolu_2", error="Exit code 1")
    for i in (done, failed):
        assert y.ledger.approval(i)["ended"] >= y.ledger.approval(i)["released"]
    assert y.uses == set()
    stopped, killed = let_through(y, room, "toolu_3"), let_through(y, room, "toolu_4")
    room.inflight = [Inbound("m1", "owner", "push it")]
    room.shutdown()
    hooked(y, "PostToolUseFailure", "toolu_3", error="Exit code 137")
    y2 = Yerkd(EXAMPLE_PRIVATE, tmp_path)                              # the next start: nothing in memory, the rows as they were
    assert y2.uses == set() and [y2.ledger.approval(i)["ended"] for i in (stopped, killed)] == [None, None]


def test_a_report_a_stop_cut_is_told_again_with_what_was_cut_though_the_stop_was_no_try(tmp_path):
    """T2, a worker's report (its own road at the start, Workers.reattach): cut in its telling by a planned stop, its row says no try
    and which turn was cut, and it is told again with the line that says what was cut, for the session that was cut, and the old
    line for any other; one whose turn never began goes plain."""
    led = Ledger(tmp_path / "l.sqlite")
    w = workers.Workers(led, workers.Settings(root=tmp_path / "workers"), [Account("one", tmp_path / "cfg1")], Cooldowns(None),
                        {"r": SimpleNamespace(idle_reason=lambda *a: "a turn is running", conf={})}, {}, {"r": {"model": "m"}})
    for wid in ("cut", "plain"):
        (tmp_path / wid).mkdir()
        led.worker_add(id=wid, room="r", unit=f"u-{wid}", staging=str(tmp_path / wid), report="", cap=60.0, started=1.0, finished=2.0,
                       exit="done", relay="sent", tasks=str(tmp_path / wid / "TASKS.md"))
        led.inbound_add(f"relay-{wid}", "r", "worker", "yerk", 10)
    led.inbound_set("relay-cut", state="running", attempts=1)
    assert led.cut("r", "tk-1", "s-1", time.time(), {"relay-cut": 0, "gone": 0}) == 1
    asyncio.run(w.reattach())
    told = {m.id: m for m in w.waiting["r"]}
    n = int(re.search(r"restart (\d+) s ago", told["relay-cut"].text)[1])
    assert told["relay-cut"].text.endswith("; do not paste it]\n" + cut_line(n=n)) and told["relay-cut"].attempt == 0
    assert told["relay-cut"].cut == (("s-1", "\n" + cut_line(n=n), "\n" + words.RELAY_AGAIN),) and words.RELAY_AGAIN not in told["relay-cut"].text
    assert words.RELAY_AGAIN not in told["relay-plain"].text and led.inbound_get("relay-cut")["state"] == "received"
    assert told["relay-plain"].cut == ()


# T4b
def held_at(led, what, when, rule="push"):
    hid = led.hold_add("r", rule, what, 0)
    led._update("approvals", "id", hid, {"held": when})
    return hid


@pytest.mark.parametrize("late", [60.0, LATE + 0.5])
def test_a_word_read_late_never_approves_a_hold_made_after_it_was_written(tmp_path, late):
    """T4b: the word typed while the daemon was down, read `late` seconds after: of a hold from before it was written and one made
    after it but before it was read, the first is approved, and the second never, nor by a second word row of nothing."""
    led, now = Ledger(tmp_path / "l.sqlite"), time.time()
    first, second = held_at(led, "push a", now - late - 5), held_at(led, "push b", now - late / 2)
    led.inbound_add("w", "r", "c", "owner", 7, created=now - late)
    led.inbound_set("w", received=now)
    assert led.approve("r", "owner", 1800.0, before=now, word="w")["id"] == first
    assert led.approval(second)["approved"] is None and led.approval(first)["word_id"] == "w"
    led.inbound_add("w2", "r", "c", "owner", 7, created=now - late)
    led.inbound_set("w2", received=now)
    assert led.approve("r", "owner", 1800.0, before=now, word="w2") is None and led.approval(second)["approved"] is None


def test_a_word_read_at_once_approves_the_hold_though_the_channel_s_clock_stands_seconds_behind(tmp_path):
    """T4b, the control: a word whose row says it was written 5 s before the hold and that was read right after it is the two
    clocks apart, not a late read: it approves the hold, as on main; so does one whose row has no time of its own."""
    for n, created in enumerate((5.0, LATE - 0.5, None)):
        led, now = Ledger(tmp_path / f"{n}.sqlite"), time.time()
        hid = held_at(led, "push a", now - 0.2)
        led.inbound_add("w", "r", "c", "owner", 7, created=None if created is None else now - created)
        led.inbound_set("w", received=now)
        assert led.approve("r", "owner", 1800.0, before=now, word="w")["id"] == hid, created


# T4c
@pytest.mark.parametrize("road", ["run twice already", "cut by too many of its own restarts", "written to others"])
def test_a_line_that_cannot_be_posted_leaves_its_message_open_and_the_next_start_says_it_once_and_ends_it(env, road):  # noqa: F811
    """T4c: each road that ends a message unrun posts its line first and ends the row after. The post refused: the message stays
    open, is never run, and the next start says the line once and ends it."""
    make, ledger, tmp = env
    room = make(Chan())
    ours, others = audience("r", room.conf), audience("r", {"privacy": "family", "people": [31]})
    ledger.inbound_add("1", "r", str(ROOM_CH), "owner", 5, audience=others if road == "written to others" else ours)
    ledger.inbound_set("1", state="running", attempts=2 if road == "run twice already" else 0, **({"cuts": 4} if road.startswith("cut by") else {}))
    d, ch = adapter(ledger, tmp, room, {"1": "hello"})

    async def refused(*a, **k):
        raise OSError("the gateway is unreachable")
    d._post, post = refused, d._post
    asyncio.run(d.recover(ROOM_CH, room))
    assert ledger.inbound_get("1")["state"] == "running" and ch.sent == [] and not room.busy and not room.queue
    d, ch = adapter(ledger, tmp, room, {"1": "hello"})
    asyncio.run(d.recover(ROOM_CH, room))
    asyncio.run(d.recover(ROOM_CH, room))                              # and once: the row is ended
    line = words.NOT_RUN_OTHERS if road == "written to others" else words.NOT_RUN_AGAIN
    assert [m.content for m in ch.sent] == [f"{words.NOT_DONE} {line}"] and ledger.inbound_get("1")["state"] == "abandoned"
    assert not room.busy and not room.queue and post is not refused


# T5
def in_turn(y, room, key, *messages):
    """The room mid-turn under `key` as a turn that starts now is, on the session the hooks name."""
    room.busy, room.turn_key, room.turn_began = True, key, time.time()
    room.inflight = list(messages)
    for m in messages:
        m.into = "sid-g"
        y.ledger.inbound_add(m.id, room.name, str(ROOM_CH), m.sender, len(m.text), audience=audience(room.name, room.conf))
        y.ledger.inbound_set(m.id, state="running", attempts=1)


def part_sent(led, key, text, kind="send", file="", inbound="", state="sent", room=ROOM):
    led.delivery_plan(key, room, kind, text, inbound, **({"file": file} if file else {}))
    led.delivery_set(key, state=state, message_id="900" if state == "sent" else None, sent=time.time())


def worker_made(led, wid, room=ROOM, job=None, staging="", queued=None):
    led.worker_add(id=wid, room=room, account="one", staging=staging, started=round(time.time(), 3), job=job, queued=queued)
    time.sleep(0.005)                                                  # the next one's time is after it


def cut_text(y, room, mid="5"):
    """What the next start's adapter hands the room for message `mid`: its words, then the line."""
    d, _ = adapter(y.ledger, y.state, room, {mid: "send them both"})
    got = []
    room.submit = got.append
    asyncio.run(d.recover(ROOM_CH, room))
    [m] = got
    n = re.search(r"restart (\d+) s ago", m.text)
    return m, int(n[1]) if n else None


def mailed(y, room, to, text, mode, use, back=True):
    """One email let through on the word and handed to the stand-in for Gmail, which answers as `mode`; its call's end, unless the
    stop came between (`back` False)."""
    ti = {"to": [to], "subject": "the plan", "text": text, "files": []}
    let_through(y, room, use, ti, emails.TOOL)
    Gmail.mode = mode
    asyncio.run(y.tool_email(room.name, ti))
    Gmail.mode = "ok"
    if back:
        hooked(y, "PostToolUse", use, emails.TOOL, ti)


@pytest.fixture
def mail(tmp_path, monkeypatch):
    """An owner's room with email set up on the stand-in for Gmail."""
    monkeypatch.setattr(emails, "SMTP", Gmail)
    Gmail.log, Gmail.mode = [], "ok"
    y, room, _ = gates_setup(tmp_path)
    (pw := tmp_path / "gmail.password").write_text("abcd efgh ijkl mnop\n")
    y.conf["gmail"] = {"user": at(["owner", "example.test"]), "password_file": str(pw), "name": "Example Owner"}
    return y, room


DESK, SHOP = at(["desk", "example.org"]), at(["shop", "example.org"])


def test_the_line_names_what_the_cut_turn_did_and_nothing_of_another_turn(mail, tmp_path):
    """T5, the whole line: the text parts (by their first eight words) and files the turn put in the room, an email sent, one that may
    have gone, a hold waiting for the word, the worker it started, and the released call that never came back; nothing of the turn
    before it, of another room, of a scheduled job's or a need's worker, of a part not posted, or of Yerk's own notices."""
    y, room = mail
    led = y.ledger
    in_turn(y, room, "tk-0", Inbound("4", "owner", "the turn before"))         # another turn of the room, its own rows
    part_sent(led, "tk-0-s1:0", "a part of the turn before")
    part_sent(led, "tk-0-s2:0", "", "file", "before.pdf", inbound="4")
    mailed(y, room, SHOP, "before", "ok", "toolu_0")
    let_through(y, room, "toolu_00", {"command": "git push origin before"})     # cut short by /stop, say: no end either
    worker_made(led, "w-before")
    led.inbound_set("4", state="answered")
    time.sleep(0.01)
    in_turn(y, room, "tk-1", Inbound("5", "owner", "send them both"))
    part_sent(led, "tk-1-s3:0", "Here is the plan for the week, day by \"day\",\nwith its costs")
    part_sent(led, "tk-1-s4:0", "The short one")
    part_sent(led, "tk-1-s5:0", "its caption", "file", "plan.pdf", inbound="5")
    part_sent(led, "tk-1-s6:0", "never went", state="failed")
    part_sent(led, "tk-1-s7:0", "went late", state="pending")                   # the next start posts it before it takes the turn up
    part_sent(led, "tk-1-s8:0", "a line for the other room", room=OTHER)          # its own send, into another room
    part_sent(led, "tk-1:fast:0", "Yerk's own notice", "notice")
    mailed(y, room, DESK, "the whole plan", "ok", "toolu_1")
    mailed(y, room, SHOP, "the short plan", "drop", "toolu_2")
    hooked(y, "PreToolUse", "toolu_3", ti={"command": "npm publish"})           # held, its line in the room: waiting for the word
    y.ledger.hold_shown(y.ledger._first("SELECT id FROM approvals ORDER BY id DESC", ())["id"])
    let_through(y, room, "toolu_4")
    worker_made(led, "w-1")
    worker_made(led, "w-line", queued=time.time())                              # in line for its account
    worker_made(led, "w-job", job="nightly")
    worker_made(led, "w-elsewhere", room=OTHER)
    (tmp_path / "need").mkdir()
    (tmp_path / "need" / "worker.json").write_text(json.dumps({"need": {"n": 3}}))
    worker_made(led, "w-need", staging=str(tmp_path / "need"))
    room.shutdown()
    led.gate(room=OTHER, session_id="s", turn="tk-1", gate="email", decision="sent", tool=emails.TOOL, rule="email-out", detail="to x, 1 characters, ")
    m, n = cut_text(y, room)
    assert m.text == "send them both\n" + cut_line(
        n=n, parts="\"Here is the plan for the week, day...\"; \"The short one\"; file plan.pdf; \"went late\"; "
                   "\"a line for the other room\" (sent to example-quiet)",
        done=f"an email sent to {DESK}; an email to {SHOP} that may have gone, check its sent box before sending again; a call held for "
             "the owner's word (a public post); worker w-1 started; worker w-line started",
        loose="Let through on the owner's word and not known to have finished: a public post (git push origin main). It may have gone "
              "through: check that first, and never do it again without saying so. ")
    assert n is not None and n <= 60 and m.cut == (("sid-g", "\n" + cut_line(n=n, parts=m.text.split("again: ")[1].split(". Done")[0],
                                                                         done=m.text.split("recorded: ")[1].split(". Let")[0],
                                                                         loose=m.text[m.text.index("Let through"):m.text.index("A call above")]),
                                                   f"\n{AGAIN}\n[already in the room from before the restart, not to be sent again: "
                                                   "file plan.pdf (message 900)]"),)


def test_each_empty_part_of_the_line_says_none(tmp_path):
    """T5: a turn that posted, sent and started nothing: "none" in each place, and no sentence on a released call."""
    y, room, _ = gates_setup(tmp_path)
    in_turn(y, room, "tk-1", Inbound("5", "owner", "send them both"))
    room.shutdown()
    m, n = cut_text(y, room)
    assert m.text == "send them both\n" + cut_line(n=n) == "send them both\n" + words.REPLY_CUT.format(n=n, parts="none", done="none", loose="")


@pytest.mark.parametrize("mode, said", [("ok", "an email sent to {to}"), ("refuse", "an email to {to} that did not go"),
                                        ("drop", "an email to {to} that may have gone, check its sent box before sending again")])
def test_a_released_call_whose_outcome_is_on_record_is_not_said_again_as_one_that_may_have_run(mail, mode, said):
    """T5: the stop came after the email's outcome was written and before its call came back: the record says it, so the line on
    calls not known to have finished leaves it out; a second email to the same address whose outcome never came is in it."""
    y, room = mail
    in_turn(y, room, "tk-1", Inbound("5", "owner", "send them both"))
    mailed(y, room, DESK, "the whole plan", mode, "toolu_1", back=False)
    room.shutdown()
    m, n = cut_text(y, room)
    assert m.text == "send them both\n" + cut_line(n=n, done=said.format(to=DESK))
    room.closing = False
    y.ledger.inbound_set("5", state="answered")
    in_turn(y, room, "tk-2", Inbound("6", "owner", "send them both"))
    mailed(y, room, DESK, "the whole plan", mode, "toolu_2", back=False)
    let_through(y, room, "toolu_3", {"to": [DESK], "subject": "the plan", "text": "a longer plan", "files": []}, emails.TOOL)
    room.shutdown()
    m, n = cut_text(y, room, "6")
    assert m.text == "send them both\n" + cut_line(n=n, done=said.format(to=DESK), loose=words.CUT_LOOSE.format(
        what=f"an email in your name (to {DESK})"))


def test_a_line_that_cannot_be_built_never_costs_the_message(tmp_path, monkeypatch):
    """T5: the ledger's rows of the cut turn unreadable: the message runs all the same, with the old line."""
    y, room, _ = gates_setup(tmp_path)
    in_turn(y, room, "tk-1", Inbound("5", "owner", "send them both"))
    room.shutdown()
    monkeypatch.setattr(cuts, "line", lambda *a: 1 / 0)
    m, _ = cut_text(y, room)
    assert m.text == f"send them both\n{AGAIN}" and m.cut == ()


def test_a_message_of_the_watched_channel_a_stop_cut_carries_the_line_into_the_turn_it_is_held_for(tmp_path):
    """T5, the channel a room watches: the message whose turn was cut is held for that assistant's answer again, and the turn it
    then runs in carries the line, with the session it is for, so another session is given the old one (Room._write)."""
    dc, room, _, watched, _ = restart_watching(tmp_path)
    dc.ledger.inbound_add("901", WATCH_ROOM, str(WATCHED), "owner", 5, audience=audience(WATCH_ROOM, room.conf))
    dc.ledger.inbound_set("901", state="running", attempts=1)
    assert dc.ledger.cut(WATCH_ROOM, "tk-1", "s-1", time.time(), {"901": 0}) == 1
    watched.old[901] = Msg(watched, 901, "what was the plan", author=OWNER)

    async def go():
        await dc.recover(WATCHED, room)
        dc._close(dc.held[WATCH_ROOM])
        await seen(lambda: room.got)
    asyncio.run(go())
    [m] = room.got
    n = int(re.search(r"restart (\d+) s ago", m.text)[1])
    assert f"what was the plan\n{cut_line(n=n)}\n" in m.text and m.attempt == 0
    assert m.cut == (("s-1", "\n" + cut_line(n=n), f"\n{AGAIN}"),)


def row_of(tool, rule, gate, decision, detail, t=10.0):
    return {"id": 1, "t": t, "tool": tool, "rule": rule, "gate": gate, "decision": decision, "detail": detail}


def test_every_outcome_a_tool_writes_is_said_and_matched_to_its_own_call():
    """T5: each outcome of a text and a delete in its own words, with whom or what, matched to exactly the call that asked it (the
    rows as Yerkd.tool_text and tool_delete write them); one to another chat, or written before the call went, matches nothing."""
    to = "+1" + "5" * 10
    text = {"what": "a text in your name", "released": 5.0, "ended": None, "call": gates.call_key(texts.TOOL, {"to": to, "text": "on my way"})}
    for decision, said in (("sent", f"a text sent to {texts.who(to)}"), ("failed", f"a text to {texts.who(to)} that did not go"),
                           ("maybe sent", f"a text to {texts.who(to)} that may have gone, check that chat before sending again")):
        g = row_of(texts.TOOL, "text-out", "text", decision, f"to {texts.who(to)}, 9 characters, guid-1")
        assert cuts.outcome(g, {}) == said and cuts.told(text, [g]), decision
        assert not cuts.told(text, [{**g, "detail": f"to {texts.who(to)}, 12 characters, guid-1"}, {**g, "t": 4.0}])
    gone = ["/home/someone/old plan.txt", "/home/someone/older"]
    delete = {"what": "a delete for good", "released": 5.0, "ended": None, "call": gates.call_key("mcp__yerk__delete", {"paths": gone})}
    for decision, n, said in (("deleted", 2, "a delete done ({d})"), ("partly", 1, "a delete done in part ({d})"),
                              ("failed", 0, "a delete that removed nothing ({d})")):
        g = row_of("mcp__yerk__delete", "delete-outside", "delete", decision, f"{n} of 2, 1.2 MB freed: {', '.join(gone)}"[:300])
        assert cuts.outcome(g, {}) == said.format(d=g["detail"]) and cuts.told(delete, [g]), decision
        assert not cuts.told(delete, [{**g, "detail": f"{n} of 1, 1.2 MB freed: /home/someone/new"}])
    assert not cuts.told({**text, "call": "git push origin main"}, [g]) and not cuts.told({**text, "call": f"{texts.TOOL} not json"}, [g])


def test_a_hold_is_said_waiting_only_while_it_is_and_one_never_shown_says_so():
    """T5: a hold of the cut turn by where its row stands: waiting for the word; made and never shown (the stop came before its
    line): to be asked again; approved, let through or closed since: not said."""
    g = row_of("Bash", "push", "approval", "hold", "a git push: git push origin main")
    says = [(None, "a call held for the owner's word (a git push)"), (12.0, ""), (0.0, ""),
            (-1.0, "a call held (a git push) whose text never reached the room, so no word runs it: make the same call again to show it")]
    for approved, said in says:
        assert cuts.outcome(g, {1: {"approved": approved}}) == said, approved
    assert cuts.outcome(g, {}) == cuts.outcome(row_of("Bash", "", "trash", "rewrite", "rm a"), {}) == ""


def test_a_long_word_a_long_name_and_many_words_are_cut_to_one_width():
    """T5, the widest: eight words of any length, a file's name and a call are each held to one width."""
    here = {"room": ROOM}
    wide = cuts.part({**here, "kind": "send", "body": " ".join(["x" * 300] * 9), "file": None}, ROOM)
    assert wide == '"' + words.line(" ".join(["x" * 300] * 8), cuts.WIDE) + '..."' and len(wide) <= cuts.WIDE + 5
    assert cuts.part({**here, "kind": "file", "file": "n" * 300, "body": ""}, ROOM) == f"file {words.line('n' * 300, cuts.WIDE)}"
    assert cuts.part({**here, "kind": "reply", "body": "one two three four five six seven eight", "file": None}, ROOM) == '"one two three four five six seven eight"'


# T6
def test_the_same_call_asked_again_after_a_restart_is_held_with_what_may_have_happened_said_first(tmp_path):
    """T6: the push let through and cut by a restart, asked again in the next daemon: held as ever, and the owner's line and the
    session's both open with when it was let through and that it may have gone. Another call, the same call in another room and one
    that came back hold as on main; so does the same one once a later run of it came back."""
    y, room, _ = gates_setup(tmp_path)
    when = y.ledger.approval(let_through(y, room, "toolu_1"))["released"]
    let_through(y, room, "toolu_2", {"command": "git push origin other"})
    hooked(y, "PostToolUse", "toolu_2")
    y.ledger.close()

    def held(y, ch, command, sid="sid-g"):
        out = hooked(y, "PreToolUse", "toolu_x", ti={"command": command}, sid=sid)["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny"
        return ch.notes[-1], out["permissionDecisionReason"]
    y2, room2, ch = gates_setup(tmp_path)
    y2.add_room(OTHER, other := Rec())
    y2.sessions.bind(OTHER, "sid-o", "one")
    said = f"this same call was let through at {words.day_clock(when)} and a restart cut it: it may have gone through already"
    plain = gates.held("a public post", PUSH["command"], "approve", exact=PUSH["command"])
    line, told = held(y2, ch, PUSH["command"])
    assert line == f"{words.WORKING} {said}\n{plain[1].removeprefix(words.WORKING + ' ')}" and told == f"{said}. {plain[0]}"
    cold = gates.held("a public post", "git push origin other", "approve", exact="git push origin other")
    assert held(y2, ch, "git push origin other") == (cold[1], cold[0])            # it came back: nothing to say
    assert held(y2, other, PUSH["command"], "sid-o") == (plain[1], plain[0])       # another room's
    room2.busy = True
    assert [y2.ledger.approve(ROOM, "owner", 1800.0)["call"] for _ in range(2)] == ["git push origin other", PUSH["command"]]
    assert hooked(y2, "PreToolUse", "toolu_3") == {} and hooked(y2, "PostToolUse", "toolu_3") is not None
    assert held(y2, ch, PUSH["command"]) == (plain[1], plain[0])                   # run again and back: the cut one is answered


# T7
def test_the_line_is_withheld_from_a_session_made_fresh_for_others_or_since_the_old_one_could_not_be_resumed(env, monkeypatch):  # noqa: F811
    """T7: the message goes with the old line, and nothing of what the cut session did, when the session it is written into is not the
    one that was cut: one that could not be resumed (the same run, its second process), one made fresh for a new audience. The
    session that was cut, resumed, is told (the control)."""
    make, ledger, tmp = env
    room = make(Chan())
    say(room, ledger, "1", "HANG the plan")
    for n in range(2):
        mid_turn(room, "1")
        assert (HEAD in room.inflight[0].sent) is bool(n) and (n == 0 or '"a part only that session wrote"' in room.inflight[0].sent)
        part_sent(ledger, f"{room.turn_key}-s1:0", "a part only that session wrote")
        first = room.rp.session_id
        room.shutdown()
        wait_idle(room)
        if n == 0:
            room = make(Chan())
            asyncio.run(adapter(ledger, tmp, room, {"1": "HANG the plan"})[0].recover(ROOM_CH, room))
    with monkeypatch.context() as m:
        m.setenv("FAKE_CLAUDE_MISSING", "1")                           # --resume finds no conversation: a fresh one, with a recap
        room = make(chan := Chan())
        d, _ = adapter(ledger, tmp, room, {"1": "the plan"})
        asyncio.run(d.recover(ROOM_CH, room))
        wait_idle(room)
    assert room.rp.session_id != first and chan.replies[-1][1] == ["1"]
    got = chan.replies[-1][0]
    assert got.endswith(f"the plan\n{AGAIN}") and HEAD not in got and "a part only" not in got
    say(room, ledger, "2", "HANG more")
    mid_turn(room, "2")
    room.shutdown()
    wait_idle(room)
    room = make(chan := Chan())
    d, _ = adapter(ledger, tmp, room, {"2": "more"})
    monkeypatch.setattr(room, "_answers_now", lambda: False)           # who it answers changed since: a new session (_new_audience)
    asyncio.run(d.recover(ROOM_CH, room))
    wait_idle(room)
    assert chan.replies[-1][0].endswith(f"more\n{AGAIN}") and HEAD not in chan.replies[-1][0]


def test_a_stop_before_the_message_is_written_again_keeps_the_session_that_was_cut(env):  # noqa: F811
    """T7: cut in one session, then a fresh one bound and stopped before the message was written into it: at the next start the
    line is still for the session that was cut, so the fresh one, resumed then, is given the old line."""
    make, ledger, tmp = env
    room = make(Chan())
    say(room, ledger, "1", "HANG the plan")
    mid_turn(room, "1")
    first = room.rp.session_id
    room.shutdown()
    wait_idle(room)
    assert ledger.cut_of(ledger.inbound_get("1")["cut_turn"])["session"] == first
    table = json.loads((tmp / "sessions.json").read_text())
    table["r"]["session_id"] = "0" * 8 + "-0000-4000-8000-" + "0" * 12  # the fresh start's own bind
    (tmp / "sessions.json").write_text(json.dumps(table))
    room = make(chan := Chan())
    d, _ = adapter(ledger, tmp, room, {"1": "the plan"})
    asyncio.run(d.recover(ROOM_CH, room))
    wait_idle(room)
    assert room.rp.session_id != first and chan.replies == [(f"echo: the plan\n{AGAIN}", ["1"])]


# T9
class Clock:
    """setup's clock and its sleep as one: each sleep moves it on, and `at` (seconds in: what then happens) runs as it passes."""
    def __init__(self, monkeypatch, at=()):
        self.start, self.now, self.slept, self.at = 1792303200.0, 1792303200.0, [], sorted(at, key=lambda x: x[0])
        monkeypatch.setattr(setup, "time", SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now, sleep=self.sleep))
        monkeypatch.setattr(setup.deploy, "time", setup.time)           # what holds the restart is counted there (deploy.Waits), on the same clock

    def sleep(self, s):
        self.slept.append(s)
        assert len(self.slept) < 200, "still waiting"                  # never a loop without an end
        self.now += s
        while self.at and self.now - self.start >= self.at[0][0]:
            self.at.pop(0)[1]()


class Restarts:
    """`yerk setup restart` over made-up rooms: {room: its status row's turn}, whether the index rebuilds, when each restart came."""
    def __init__(self, monkeypatch, tmp_path, busy, at=()):
        self.busy, self.rebuilding, self.went = dict(busy), False, []
        self.priv, self.state = tmp_path / "private", tmp_path / "state"
        for d in (self.priv, self.state):
            d.mkdir()
        self.clock = Clock(monkeypatch, at)
        monkeypatch.setattr(setup.status, "alive", lambda state: True)
        monkeypatch.setattr(setup.status, "ask", lambda state: {"rebuilding": self.rebuilding, "rooms": [
            {"room": r, "busy": b, "waiting": 2 * b, "copy": 1.0} for r, b in self.busy.items()]})
        monkeypatch.setattr(setup.deploy, "Systemd", lambda unit: SimpleNamespace(unit=unit, restart=lambda: self.went.append(
            self.clock.now - self.clock.start)))

    def run(self, *rooms, asked=None, **kw):
        """The waiting run over one change of each of `rooms` ("" for one of no room), asked `asked` s before it starts."""
        setup.keep_waits(self.state, {"unit": "yerkd-standin", "changes": [{"name": f"c{i}", "op": "on", "texts": {}, "written": [], "moved": [],
                                                                           **({"room": r} if r else {})} for i, r in enumerate(rooms)],
                                      "asked": {r: self.clock.start - (asked or 0) for r in rooms if r}})
        said = []
        return setup.restart(self.priv, self.state, say=said.append, sleep=self.clock.sleep, **kw), said


def test_the_restart_waits_for_no_other_room_s_turn_queue_message_or_copy(tmp_path, monkeypatch):
    """T9: a turn running in another room with two messages waiting, a copy a second old and a message a second old (on main each
    holds it for minutes): it restarts at once, for a change of no room and for one whose own room is in no turn."""
    for n, rooms in enumerate((("",), (ROOM,))):
        (tmp_path / str(n)).mkdir()
        r = Restarts(monkeypatch, tmp_path / str(n), {ROOM: False, OTHER: True})
        led = Ledger(r.state / "ledger.sqlite")
        led.inbound_add("m1", OTHER, "c", "owner", 2)
        led.inbound_set("m1", received=r.clock.now - 1)
        led.outbound(room=ROOM, channel="1", kind="reply", message_id="r1", chars=9, sent=r.clock.now - 1)
        assert r.run(*rooms) == (0, [f"{words.DONE} restarted yerkd-standin: yerkd answers its status"])
        assert r.went == [0.0] and r.clock.slept == [] and setup.waits(r.state) == {}


def test_the_restart_waits_for_the_asking_room_s_own_turn_a_minute_from_its_ask_at_most(tmp_path, monkeypatch):
    """T9: the room that asked is mid-turn: the restart comes a second after that turn ends; when it does not end, at 60 s from
    the ask, not from the waiting run's start; a record from before the ask's time was kept counts from that start. A clock set
    back meanwhile holds nothing."""
    cases = [("ends at 7 s", 3.0, 7.0, 7.0), ("ends after the minute", 20.0, 55.0, 40.0), ("asked a minute ago", 61.0, None, 0.0),
             ("never ends", 0.0, None, 60.0), ("a clock set back an hour", -3600.0, None, 0.0)]
    for n, (what, asked, ends, came) in enumerate(cases):
        (tmp_path / str(n)).mkdir()
        r = Restarts(monkeypatch, tmp_path / str(n), {ROOM: True, OTHER: True})
        r.clock.at = [(ends, lambda r=r: r.busy.update({ROOM: False}))] if ends else []
        assert r.run(ROOM, asked=asked)[0] == 0 and r.went == [came], what
        assert set(r.clock.slept) <= {1.0}, what
    (tmp_path / "old").mkdir()
    r = Restarts(monkeypatch, tmp_path / "old", {ROOM: True})
    setup.keep_waits(r.state, {"unit": "yerkd-standin", "changes": [{"name": "c", "op": "on", "room": ROOM}]})
    assert setup.restart(r.priv, r.state, say=lambda x: None, sleep=r.clock.sleep) == 0 and r.went == [60.0]


def test_a_rebuild_holds_the_restart_to_the_cap_and_then_the_room_that_asked_is_told_why(tmp_path, monkeypatch):
    """T9: a full memory index rebuild running: it waits, looking every 5 s, and goes as it ends, the asking turn's minute long
    past; still going at [deploy] cap_minutes, it gives up, its line saying what it waited for and kept for the room."""
    for n, (ends, went) in enumerate(((90.0, [90.0]), (None, []))):
        (tmp_path / str(n)).mkdir()
        r = Restarts(monkeypatch, tmp_path / str(n), {ROOM: True})
        (r.priv / "yerkd.toml").write_text("[deploy]\ncap_minutes = 2\n")
        r.rebuilding = True
        r.clock.at = [(ends, lambda r=r: setattr(r, "rebuilding", False))] if ends else []
        code, said = r.run(ROOM)
        assert r.went == went and set(r.clock.slept) == {5.0} and code == (0 if went else 1)
    line = (f"{words.PLAIN} waited 2 min and gave up, the memory index is rebuilding: not restarted; the files stay as written and yerkd's "
            "next start reads them")
    assert said == [line] and setup.told_lines(r.state) == [{"room": ROOM, "line": line}] and setup.waits(r.state) == {}


def test_the_waiting_record_keeps_when_each_room_first_asked_and_drops_it_with_the_restart_it_was_for(tmp_path, monkeypatch):
    """T9: the config tool's change names its room: the record keeps the time of that ask, a second ask of the room never moves it,
    another room's joins with its own, and the terminal's has none. Once the restart proved itself those asks are spent: one
    for a change that joined while it restarted stays, so the next stop counts only its own rooms (Yerkd.until_stopped)."""
    r = Restarts(monkeypatch, tmp_path, {ROOM: False, OTHER: False})
    monkeypatch.setattr(setup.deploy, "unit_of", lambda *a, **k: "yerkd-standin")
    monkeypatch.setattr(setup, "begin", lambda argv: SimpleNamespace(returncode=0, stdout="", stderr=""))
    up = []
    monkeypatch.setattr(setup.deploy, "Systemd", lambda unit: SimpleNamespace(unit=unit, active=lambda: bool(up)))

    def ask(room, at):
        r.clock.now = r.clock.start + at
        said = setup.restarting(r.priv, r.state, {"name": "c", "op": "on", "texts": {}, "written": [], "moved": [], **({"room": room} if room else {})}, "")
        up.append(1)
        return said
    first = ask(ROOM, 0)
    assert first == (f"{words.DONE} yerkd restarts once this room's reply has ended, 1 min at most, after a memory index rebuild if one runs; "
                     "a reply it cuts in any room is picked up again after it, and the rooms then have c on")
    for room, when in (("", 5), (ROOM, 20), (OTHER, 30)):
        assert ask(room, when) == f"{words.DONE} a restart already waits: the rooms have c on with it"
    assert setup.asked_by(setup.waits(r.state)) == {ROOM: r.clock.start, OTHER: r.clock.start + 30}

    def restart():                                                     # a third room's ask joins while the unit restarts
        rec = setup.waits(r.state)
        counted.append(sorted(setup.asked_by(rec)))
        assert setup.own_stop(r.state, r.clock.now - 60).keys() == set(counted[-1])
        if len(counted) == 1:
            setup.keep_waits(r.state, {**rec, "changes": [*rec["changes"], {"name": "d", "op": "on", "room": "third-room"}],
                                       "asked": {**rec["asked"], "third-room": r.clock.now}})
    counted = []
    monkeypatch.setattr(setup.deploy, "Systemd", lambda unit: SimpleNamespace(unit=unit, restart=restart))
    assert setup.restart(r.priv, r.state, say=lambda x: None, sleep=r.clock.sleep) == 0
    assert counted == [[OTHER, ROOM], ["third-room"]] and setup.waits(r.state) == {}
    assert setup.asked_by({"changes": [{"room": ROOM}, {}, "no change"], "asked": "no table"}) == {ROOM: 0.0} and setup.asked_by({}) == {}


# T8
def test_the_card_says_the_turn_is_picked_up_again_until_the_model_s_first_words(env, end_turn):  # noqa: F811
    """T8: the card of a turn taken up again opens with that line and keeps it until the model says something; the next turn's, and
    one a crash left, open as ever. A card opened so that no row names is still known as Yerk's own after the next restart."""
    make, ledger, tmp = env
    room = make(Chan())
    say(room, ledger, "1", "HANG the plan")
    mid_turn(room, "1")
    room.shutdown()
    wait_idle(room)
    room = make(chan := Chan())
    d, ch = adapter(ledger, tmp, room, {"1": "CHATTY the plan"})
    up = f"{words.WORKING} picked up again after a restart"
    ch.past = [Msg(ch, 1, up, author=99)]                              # posted by the process before, never written down
    asyncio.run(d.recover(ROOM_CH, room))
    until(lambda: chan.cards and chan.cards[-1] != up)                 # its first words, the turn still running
    assert room.busy
    end_turn()
    wait_idle(room)
    assert chan.cards[0] == up and not any("picked up" in c for c in chan.cards if "echo" in c) and "echo" in chan.cards[-1]
    assert ch.past[0].deleted
    say(room, ledger, "2", "hello")
    wait_idle(room)
    assert f"{words.WORKING} {words.START}" in chan.cards and chan.cards.count(up) <= 2


# T11
def test_a_restart_in_the_middle_of_a_turn_end_to_end(tmp_path, monkeypatch):
    """T11: the daemon whole, a room mid-turn: one part posted, one call let through and not back. Stopped by SIGTERM and made anew on
    the same state: the message is answered once, the stand-in was given the line on what was cut, whole; the posted part is in the
    room once, the old card is gone and the new one opened saying the turn is picked up again; nothing else is posted."""
    box = Box(tmp_path, monkeypatch)
    ch = box.chans[ROOM_CH]
    part = "Monday is the kitchen, Tuesday the roof, and Wednesday rests."

    async def go():
        async with box.up() as (y, dc):
            await box.hear(dc, ROOM_CH, 101, "HANG the plan, and push it")
            room = y.rooms[ROOM]
            await seen(lambda: room.reading and len(room.inflight) == 1 and bool(dc.cards))
            sid, key = room.rp.session_id, room.turn_key
            assert (await y.tool_send(ROOM, part, "", ROOM, made=audience(ROOM, room.conf)))["ok"]
            ask = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": PUSH, "session_id": sid}
            assert (await y.hook({**ask, "tool_use_id": "toolu_1"}))["hookSpecificOutput"]["permissionDecision"] == "deny"
            await asyncio.gather(*y.later)
            assert y.ledger.approve(ROOM, "owner", 1800.0)
            assert await y.hook({**ask, "tool_use_id": "toolu_2"}) == {}
            card = dc.cards[ROOM].id
            await box.stop(y)
            assert state_of(y.ledger, "101") == [("running", 0, key, 0)]
        ch.old[101] = Msg(ch, 101, "the plan, and push it")                  # it would hang again
        before = len(ch.sent)
        async with box.up() as (y, dc):
            room = y.rooms[ROOM]
            await seen(lambda: y.ledger.inbound_get("101")["state"] == "answered" and not room.busy)
            assert room.rp.session_id == sid and card in ch.deleted
            return ch.sent[before:], y.ledger.rows(50, "turns")
    after, turns = asyncio.run(go())
    line = re.search(r"\[your reply to this was cut by a restart (\d+) s ago", box.said()[-1])
    told = cut_line(n=int(line[1]), parts='"Monday is the kitchen, Tuesday the roof, and..."', loose=words.CUT_LOOSE.format(
        what="a public post (git push origin main)"))
    assert box.said()[-1] == f"the plan, and push it\n{told}" and int(line[1]) <= 120
    assert [m.content for m in ch.sent].count(part) == 1
    assert after[0].content == f"{words.WORKING} picked up again after a restart" and after[0].deleted
    assert [m.content for m in after[1:]] == [f"echo: the plan, and push it\n{told}"]
    assert [t["outcome"] for t in turns if t["outcome"] == "ok"] == ["ok"]
