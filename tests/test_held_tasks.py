"""Checks that a step Yerk starts with nobody waiting for it is held until it is done: Python keeps no task only its loop knows, so
one that waits on an answer nobody else holds may be dropped halfway, with no line in the log. Each such road by what starts it (a
message, a slash command, an offer's own timer, a restart, a room's thread), its first wait one that only the step itself holds and
every unheld thing collected meanwhile: it goes on to its end. And two passes at one moment end an offer once, two messages at one
moment start one typing signal. Rooms, people and messages are placeholders."""
from __future__ import annotations

import asyncio
import gc
import sqlite3
import time
import weakref

import pytest
import test_saved as saved
import test_texting_writer as texting
from test_discord import OTHER_CH, OWNER, ROOM_CH, Msg, dc  # noqa: F401  (the adapter on its stand-ins, a fixture)
from test_needs import ops
from test_saved import until, y  # noqa: F401  (the daemon a card is saved on, a fixture)
from test_slash import It

import yerk_ai.channels.discord as dmod
from yerk_ai.channels.discord import DiscordChannel


class Answer:
    """An answer on its way that nobody but the step waiting for it holds: `come` brings it, after all that is unheld is collected."""

    def __init__(self) -> None:
        self.there, self.waits = asyncio.Event(), None

    async def wait(self) -> None:
        if self.waits is None:                             # the first wait alone: what the step does after goes through at once
            coming = asyncio.get_running_loop().create_future()
            self.waits = weakref.ref(coming)
            self.there.set()
            await coming

    async def come(self) -> None:
        await asyncio.wait_for(self.there.wait(), 20)
        await asyncio.sleep(0)
        gc.collect()
        coming = self.waits()
        assert coming is not None, "the step was dropped halfway: nobody held its task"
        coming.set_result(None)


def slowly(at, name: str, monkeypatch) -> Answer:
    """`at`'s own `name`, its first call waiting for the Answer given."""
    answer, real = Answer(), getattr(at, name)

    async def call(*a, **kw):
        await answer.wait()
        return await real(*a, **kw)
    monkeypatch.setattr(at, name, call)
    return answer


def test_a_message_the_ledger_could_not_take_is_read_again_to_its_end(dc, monkeypatch):  # noqa: F811
    d, client, room = dc
    monkeypatch.setattr(dmod, "RETRY", 0)
    d.ledger.inbound_add("899", room.name, str(ROOM_CH), "owner", 5)               # the last it took: the channel is read on from there
    full, take, m = [True], d.ledger.inbound_add, Msg(client.chans[ROOM_CH], 900, "is the fern watered?")
    client.chans[ROOM_CH].past.append(m)

    def inbound_add(*a, **kw):
        if full and full.pop():
            raise sqlite3.OperationalError("database or disk is full")
        return take(*a, **kw)
    monkeypatch.setattr(d.ledger, "inbound_add", inbound_add)

    async def go():
        answer = slowly(d, "catch_up", monkeypatch)
        await d.on_message(m)
        assert room.got == []
        await answer.come()
        await until(lambda: room.got and not d.later)      # and let go once it is done: nothing piles up
    asyncio.run(go())
    assert [x.id for x in room.got] == ["900"]


def test_a_watched_channels_held_messages_are_released_as_a_turn_to_its_end(dc, monkeypatch):  # noqa: F811
    d, client, room = dc
    d.assistants = frozenset({55})
    d.add_room(ROOM_CH, room, OTHER_CH)
    m = Msg(client.chans[OTHER_CH], 901, "what does it say there?")

    async def go():
        await d.on_message(m)
        assert room.got == [] and room.name in d.held
        d.held[room.name].wait = 0                         # its wait for the assistant's answer there runs out
        answer = slowly(d, "_channel", monkeypatch)
        d._arm(room)
        await answer.come()
        await until(lambda: room.got)
    asyncio.run(go())
    assert room.got[0].id == "901"


def test_a_texts_decision_goes_on_to_its_end(tmp_path, monkeypatch):
    w, led = texting.setup(tmp_path, monkeypatch)
    row, done = texting.deciding(led), []

    async def go():
        answer = Answer()

        async def step(r):
            await answer.wait()
            done.append(r["id"])
        running = asyncio.ensure_future(w.run(step=step))
        await answer.come()
        await until(lambda: done and not w.later)
        running.cancel()
    asyncio.run(go())
    assert done[0] == row["id"]


def test_saveds_answer_is_taken_back_to_its_end(y, monkeypatch):  # noqa: F811
    saved.card(y)
    d, _ = saved.by_slash(y, reveal=0.01)
    it = It("saved", user=OWNER, channel=saved.ROOM_CH, part="cvc")
    it.data["options"].append({"name": "name", "type": 3, "value": "everyday"})

    async def go():
        answer = slowly(it, "delete_original_response", monkeypatch)
        await d.on_interaction(it)
        await answer.come()
        await until(lambda: it.said[-1][0] == "deleted")
    asyncio.run(go())


@pytest.mark.parametrize("restarted", [False, True], ids=["its own timer", "the timer the next start gives it"])
def test_an_offer_of_a_saved_secret_is_ended_at_its_due_to_its_end(y, monkeypatch, restarted):  # noqa: F811
    saved.card(y)
    d, room, client = saved.on_discord(y)
    saved.turn(room, ("1001", "owner"))
    monkeypatch.setattr(dmod, "OFFER_LIFE", 0.2)

    async def go():
        with saved.held(0.2) if restarted else saved.held(None) as _:           # the first process's own timer never fires: it is gone
            await y.tool_saved(saved.ROOM, "everyday", "")
        assert client.edits == [] and saved.offers(y)
        at = d if not restarted else DiscordChannel("token", OWNER, [], y.ledger, client=client, state=y.state, daemon=y)
        if restarted:
            at.names = d.names
            at.clock = lambda: time.time() - 1            # not due yet as this one starts
            await at.resume_offers()
            at.clock = time.time
        answer = slowly(at, "_channel", monkeypatch)
        await answer.come()
        await until(lambda: client.edits and saved.offers(y) is None)
    asyncio.run(go())
    assert len(client.edits) == 1


@pytest.mark.parametrize("road", ["open_card", "progress"])
def test_a_turns_card_asked_for_by_its_rooms_thread_is_shown_to_its_end(dc, monkeypatch, road):  # noqa: F811
    d, client, room = dc
    ch = client.chans[ROOM_CH]

    async def go():
        d.loop = asyncio.get_running_loop()
        if road == "progress":
            await d._open(room.name, "at it", "turn")
            answer = slowly(ch.sent[-1], "edit", monkeypatch)
        else:
            answer = slowly(d, "_channel", monkeypatch)
        await asyncio.to_thread(getattr(d, road), room.name, "step one done")
        await answer.come()
        await until(lambda: ch.sent[-1].edits == ["step one done"] if road == "progress" else ch.sent)
    asyncio.run(go())
    assert ch.sent[-1].content == ("at it" if road == "progress" else "step one done")


@pytest.mark.parametrize("road", ["to_machine", "alerted"])
def test_a_line_to_the_machine_room_from_a_rooms_thread_is_said_to_its_end(tmp_path, monkeypatch, road):
    d, rec = ops(tmp_path)
    said: list[str] = []

    async def notify(room, text, **kw):
        said.append(text)
        return ["n1"]
    monkeypatch.setattr(rec, "notify", notify, raising=False)

    async def go():
        d.workers.loop = asyncio.get_running_loop()
        answer = slowly(rec, "notify", monkeypatch)
        await asyncio.to_thread(d.to_machine, "a made-up line") if road == "to_machine" else await asyncio.to_thread(d.alerted, "example-room", "a made-up line")
        await answer.come()
        await until(lambda: said)
    asyncio.run(go())
    assert said == ["a made-up line"]


def test_two_passes_at_one_moment_end_an_offer_once_and_count_it_once(y):  # noqa: F811
    """Two offers made at once end at once, each timer's pass going through both."""
    saved.card(y)
    d, room, client = saved.on_discord(y)
    saved.turn(room, ("1001", "owner"))
    now = [1000.0]
    d.clock = lambda: now[0]

    async def go():
        with saved.held(saved.OFFER_LIFE) as timers:
            await y.tool_saved(saved.ROOM, "everyday", "")
            await y.tool_saved(saved.ROOM, "everyday", "cvc")
            real = d._channel

            async def channel(room):                       # each edit takes its time, so both passes are under way
                await asyncio.sleep(0.02)
                return await real(room)
            d._channel = channel
            now[0] += saved.OFFER_LIFE
            for t in timers:
                t()
            await until(lambda: saved.offers(y) is None)
            await asyncio.sleep(0.1)
    asyncio.run(go())
    assert [g[2] for g in saved.gates(y)].count("lapsed") == 2


def test_two_messages_at_one_moment_start_one_typing_signal_and_the_reply_ends_it(dc, monkeypatch):  # noqa: F811
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    monkeypatch.setattr(dmod, "TYPING_EVERY", 0.01)
    typed: list[float] = []

    async def typing():
        typed.append(time.monotonic())
        await asyncio.sleep(0.02)                          # Discord's own answer: the second message comes while the first's is asked
    ch.typing = typing

    async def go():
        await asyncio.gather(*(d.on_message(Msg(ch, 910 + i, f"line {i}")) for i in range(2)))
        assert len(room.got) == 2 and room.name in d.typing
        d._typing_end(room.name)                           # the reply is up
        await asyncio.sleep(0.05)
        n = len(typed)
        await asyncio.sleep(0.15)
        assert len(typed) == n, "still typing after the reply"
    asyncio.run(go())
