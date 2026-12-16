"""Checks an owner room's ask handed to the box's hand command across a restart (daemon.hand, handed, rehand). The hand runs in a
unit of its own (here the stand-in of conftest's Hands), its row written when it is handed: the next start tells an answer that came
while yerkd was down, watches again a hand still running, says once that one was cut, and keeps one ask a room at a time; a stop
never waits on a hand. Rooms, ids and texts are placeholders."""
from __future__ import annotations

import asyncio
import json
import os
import signal
import time
from datetime import datetime

from fake_channel import ConsoleChannel
from test_ask import ANSWER, ASKED, handing
from test_discord import OWNER, ROOM_CH, Client
from test_restart_at_once import until

from yerk_ai import handoff, words
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.daemon import Yerkd

WHO, ROOM = "the other assistant", "example-room"


def cut(y, text=ASKED):
    """The ask handed, then the daemon's loop ends with the hand in flight, as a stop ends it: its task cancelled, its unit left."""
    async def go():
        r = await y.tool_ask(ROOM, text)
        assert r["ok"], r
        await asyncio.sleep(0.2)
        return r["message"]
    return asyncio.run(go())


def again(tmp_path, y, discord=False):
    """The next start: a new daemon on the same state folder and hand command, its harness turns kept as they are queued; on a
    stand-in Discord when `discord`, whose recovery of the room's channel runs what follows it (room_back)."""
    y2 = Yerkd(tmp_path / "private", tmp_path / "state")
    dc = DiscordChannel("token", OWNER, [], y2.ledger, client=Client(), state=tmp_path / "state") if discord else None
    room = y2.add_room(ROOM, dc or ConsoleChannel())
    if dc is not None:
        dc.add_room(ROOM_CH, room)
    y2.conf["watch"] = y.conf["watch"]
    got = []
    y2.workers.ask = lambda name, msg: got.append((name, msg))
    return y2, got, dc


def at_of(tmp_path, mid):
    return datetime.fromisoformat(json.loads((tmp_path / "state" / "asks" / f"{mid}.json").read_text())["at"]).strftime("%H:%M")


def answered_line(at):
    return f"{words.HANDED.format(who=WHO, at=at, text=ASKED)}\n{words.HAND_ANSWERED.format(who=WHO, text=ANSWER)}"


def test_t12_a_hand_the_stop_cut_and_answered_while_yerkd_was_down_is_told_once_at_the_next_start(tmp_path, monkeypatch):
    """The stop ends the daemon with the hand in flight; its unit answers while no yerkd runs. The next start tells that answer
    in its room once, as it would have been told (HANDED with HAND_ANSWERED); once its turn answered, a start after tells nothing."""
    monkeypatch.setenv("HELPER_SLEEP", "0.5")
    y, got = handing(tmp_path)
    mid = cut(y)
    until(lambda: (tmp_path / "state" / "asks" / f"{mid}.answer").exists())      # its unit answered while no yerkd ran
    assert got == [] and y.ledger.inbound_get(f"{mid}.t")["state"] == "received"
    y2, got2, _ = again(tmp_path, y)
    asyncio.run(y2.rehand(ROOM))
    [(room, msg)] = got2
    assert room == ROOM and (msg.id, msg.sender, msg.alone, msg.made) == (f"{mid}.t", "yerk", True, y2.workers.answering(ROOM))
    assert msg.text == answered_line(at_of(tmp_path, mid))
    msg.then("answered", [], 0)                                                   # its turn answered, as the room writes it
    y2.ledger.inbound_set(f"{mid}.t", state="answered")
    y3, got3, _ = again(tmp_path, y)
    asyncio.run(y3.rehand(ROOM))
    assert got3 == [] and list((tmp_path / "state" / "asks").iterdir()) == []


def test_t13_a_hand_whose_unit_still_runs_at_the_next_start_is_watched_again_and_told_once_when_it_ends(tmp_path, monkeypatch):
    """Cut by the stop with its unit still running at the next start: watched again, its slot held, and told once when its
    answer comes."""
    monkeypatch.setenv("HELPER_SLEEP", "2")
    y, got = handing(tmp_path)
    mid = cut(y)
    y2, got2, _ = again(tmp_path, y)

    async def back():
        await y2.rehand(ROOM)
        assert got2 == [] and y2.hand_busy(ROOM)
        await asyncio.gather(*list(y2.later))
    asyncio.run(back())
    [(_, msg)] = got2
    assert msg.text == answered_line(at_of(tmp_path, mid)) and not y2.hand_busy(ROOM)


def test_t14_a_hand_with_no_unit_and_no_answer_is_said_cut_once_and_its_row_ended_across_two_more_starts(tmp_path, monkeypatch):
    """Cut, and its unit gone with no answer (the box went down too): the next start, through the room's channel's own recovery,
    tells HAND_CUT once in its room and ends the row; two more starts tell nothing and its files go."""
    monkeypatch.setenv("HELPER_SLEEP", "8")
    y, got = handing(tmp_path)
    mid = cut(y)
    at = at_of(tmp_path, mid)
    for p in handoff.Units.procs.values():
        handoff.Units.kill(p)
    told = []
    for _ in range(3):
        y2, got2, dc = again(tmp_path, y, discord=True)

        async def start():
            dc.loop = asyncio.get_running_loop()
            await dc.recover(ROOM_CH, y2.rooms[ROOM])
        asyncio.run(start())
        told += [m.text for _, m in got2]
        assert (y2.ledger.inbound_get(f"{mid}.t")["state"], y2.hand_busy(ROOM)) == ("abandoned", False)
    assert told == [words.HAND_CUT.format(who=WHO, at=at)]
    assert told[0] == (f"[your ask to {WHO} at {at} was cut by a restart before its answer came back; nothing of it came here. Ask "
                       "again if it still matters]")
    assert list((tmp_path / "state" / "asks").iterdir()) == []


def test_t15_a_second_ask_while_the_first_is_open_across_a_restart_is_refused_in_words(tmp_path, monkeypatch):
    """One ask a room at a time holds across a restart: before the next start reads the room's asks back, and while it watches
    the first again, a second ask from the room is HAND_WAITING and nothing is handed over."""
    monkeypatch.setenv("HELPER_SLEEP", "3")
    y, got = handing(tmp_path)
    cut(y)
    y2, got2, _ = again(tmp_path, y)

    async def back():
        before = await y2.tool_ask(ROOM, "And the one before it?")
        await y2.rehand(ROOM)
        return before, await y2.tool_ask(ROOM, "And the one before it?")
    before, during = asyncio.run(back())
    assert before == during == {"ok": False, "error": words.HAND_WAITING.format(who=WHO)}
    assert len(handoff.Units.procs) == 1


def test_t16_a_stop_with_a_hand_in_flight_ends_as_fast_as_one_without(tmp_path, monkeypatch):
    """The daemon's own stop (SIGTERM, until_stopped) with a hand of eight seconds in flight: the whole run of the loop, its close
    included, ends within 5 s, since nothing of the hand is on the loop's default executor."""
    monkeypatch.setattr("yerk_ai.daemon.notify", lambda *a: None)
    monkeypatch.setenv("HELPER_SLEEP", "8")
    y, got = handing(tmp_path)

    async def go():
        assert (await y.tool_ask(ROOM, ASKED))["ok"]
        await asyncio.sleep(0.3)

        async def close():
            return None
        asyncio.get_running_loop().call_later(0.02, os.kill, os.getpid(), signal.SIGTERM)
        await y.until_stopped([asyncio.create_task(asyncio.Event().wait())], close)
    began = time.monotonic()
    asyncio.run(go())
    assert time.monotonic() - began < 5.0
