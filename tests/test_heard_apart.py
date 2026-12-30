"""Checks that a message's turn waits for neither of the two signals that say it was heard, the typing signal and the eyes on it: with both of Discord's
answers held by the test the turn starts, in the order the messages came, and ends; and what comes late from Discord stays right all the same: no eyes on a
message that was answered, no typing in a room whose turn is over. The channel is the adapter's tests' stand-in; the whole turns run on the daemon's rooms and
the stand-in Claude. Every room, id and sentence is made up."""
import asyncio
from collections import defaultdict

import pytest

import yerk_ai.channels.discord as dmod
from yerk_ai import words
from yerk_ai.channels.discord import ACK, DONE

from test_audience import until
from test_card_quiet import DEN, house  # noqa: F401  (the daemon's rooms on the stand-in client)
from test_discord import ROOM_CH, Attachment, Chan, Msg, Partial, dc  # noqa: F401  (the adapter on it)

TAKEN = words.TAKEN_MARK
ROOM = "test-room"


class Held(Chan):
    """A channel whose typing signals and reactions Discord answers when the test says so: `go("typing")`, `go("eyes")`, `go(DONE)`. `asked`: what was
    asked of it, in order; `marks`: what stands on a message, as a person sees it."""
    def __init__(self, cid):
        super().__init__(cid)
        self.asked, self.let, self.refused = [], defaultdict(asyncio.Event), {}

    def go(self, *what):
        for x in what:
            self.let[x].set()

    async def answer(self, what):
        self.asked.append(what)
        await self.let[what].wait()
        if (e := self.refused.get(what)) is not None:
            raise e

    async def typing(self):
        await self.answer("typing")

    def get_partial_message(self, mid):
        ch = self

        class Slow(Partial):
            async def add_reaction(self, e):
                await ch.answer("eyes" if e == ACK else e)
                await super().add_reaction(e)
        return Slow(self, mid)

    def marks(self, mid):
        on = []
        for m, sign, e in self.reactions:
            if m == mid and sign == "+":
                on.append(e)
            elif m == mid and e in on:
                on.remove(e)
        return on


@pytest.fixture
def slow(dc):  # noqa: F811
    d, client, room = dc
    ch = client.chans[ROOM_CH] = Held(ROOM_CH)
    ch.go(DONE, TAKEN)
    return d, ch, room


async def turns(n=50):
    """What the loop has to do is done, whatever waits for the test itself aside."""
    for _ in range(n):
        await asyncio.sleep(0)


async def at_once(step):
    """`step` over with nothing of Discord's answered meanwhile: red, and never a test without end, where it waits for a signal."""
    task = asyncio.ensure_future(step)
    await turns()
    assert task.done(), "it waits for a signal"
    return task.result()


def test_the_turn_starts_with_both_signals_still_held_and_the_messages_keep_their_order(slow):
    """The first one's file takes its time to come down: the second, with nothing to stage, still waits its place behind it."""
    d, ch, room = slow
    came = asyncio.Event()

    class Late(Attachment):
        async def save(self, dest):
            await came.wait()
            await super().save(dest)

    async def go():
        first = asyncio.ensure_future(d.on_message(Msg(ch, 1, "the first", attachments=[Late("a.txt")])))
        await turns()
        second = asyncio.ensure_future(d.on_message(Msg(ch, 2, "the second")))
        await turns()
        assert room.got == [] and not first.done() and not second.done()
        came.set()
        await turns()
        assert [m.id for m in room.got] == ["1", "2"] and first.done() and second.done() and d.order == {}
        await at_once(d.on_message(Msg(ch, 3, "the third")))
        assert [m.id for m in room.got] == ["1", "2", "3"] and ch.reactions == []
        assert ch.asked == ["typing", "eyes", "eyes"]           # one typing signal for the room, and each other message its eyes at once
        ch.go("typing", "eyes")
        await turns()
        assert [ch.marks(n) for n in (1, 2, 3)] == [[ACK]] * 3 and d.hearing == {} and not d.later
        d._typing_end(ROOM)
    asyncio.run(go())


@pytest.mark.parametrize("shown", ["a card, then the reply", "the reply alone"])
def test_the_eyes_that_come_late_are_taken_off_again_and_the_turns_end_waits_for_nothing(slow, shown):
    d, ch, room = slow
    ch.go("typing")

    async def go():
        await at_once(d.on_message(Msg(ch, 5, "a made-up question")))
        if shown.startswith("a card"):
            await d._open(ROOM, "working on it", "turn")
        ids = await at_once(d._finish(ROOM, "the answer", ["5"], DONE, key="t1"))       # the turn's end, its eyes still on their way
        assert [str(m.id) for m in ch.sent if m.content == "the answer"] == ids and ch.reactions == []
        ch.go("eyes")
        await turns()
        assert ch.reactions == [(5, "+", ACK), (5, "-", ACK), (5, "+", DONE)] and ch.marks(5) == [DONE] and not d.later
    asyncio.run(go())


def test_every_mark_on_a_message_comes_after_its_eyes(slow):
    """Taken in by a running reply before Discord has the eyes: the two stand in the order a person has always seen them."""
    d, ch, room = slow
    ch.go("typing")

    async def go():
        d.loop = asyncio.get_running_loop()
        await at_once(d.on_message(Msg(ch, 5, "a made-up question")))
        d.taken(ROOM, "5")
        await turns()
        assert ch.reactions == []
        ch.go("eyes")
        await turns()
        assert ch.marks(5) == [ACK, TAKEN] and not d.later
    asyncio.run(go())


@pytest.mark.parametrize("over", ["the card", "the reply", "the room dropped"])
def test_a_typing_signal_answered_after_something_was_shown_begins_no_refresh(slow, monkeypatch, over):
    d, ch, room = slow
    monkeypatch.setattr(dmod, "TYPING_EVERY", 0)
    ch.go("eyes")

    async def go():
        await at_once(d.on_message(Msg(ch, 5, "a made-up question")))
        assert ch.asked == ["typing"]
        if over == "the card":
            await d._open(ROOM, "working on it", "turn")
            d.cards.pop(ROOM)                                    # gone with a reply that went up at once
        elif over == "the reply":
            await at_once(d._finish(ROOM, "the answer", ["5"], DONE, key="t1"))
        else:
            d.forget(ROOM)
        ch.go("typing")
        await turns()
        assert ch.asked.count("typing") == 1 and d.typing == {}
        await at_once(d.on_message(Msg(ch, 6, "and one more")))          # the next message has its own, refreshed until something is shown
        await turns()
        assert ch.asked.count("typing") > 2 and ROOM in d.typing
        d._typing_end(ROOM)
        await turns(5)
        n = ch.asked.count("typing")
        await turns()
        assert ch.asked.count("typing") == n and d.typing == {}
    asyncio.run(go())


@pytest.mark.parametrize("what, line", [("typing", f"typing in {ROOM} failed: Discord said no"), ("eyes", "reaction on 5 failed: OSError: Discord said no")])
def test_a_signal_that_fails_is_one_line_in_the_log_and_the_turn_runs(slow, caplog, what, line):
    d, ch, room = slow
    ch.refused[what] = OSError("Discord said no")
    ch.go("typing", "eyes")

    async def go():
        with caplog.at_level("DEBUG", logger="yerk.discord"):
            await at_once(d.on_message(Msg(ch, 5, "a made-up question")))
        assert [m.id for m in room.got] == ["5"] and caplog.messages == [line] and d.hearing == {} and (ROOM in d.typing) == (what == "eyes")
        d._typing_end(ROOM)
        assert ch.marks(5) == ([ACK] if what == "typing" else [])
    asyncio.run(go())


def test_two_whole_turns_run_and_end_while_discord_answers_neither_signal(house):  # noqa: F811
    """The daemon's own room and the stand-in Claude: asked, answered and on the ledger as answered, both messages, before Discord has said a word to either."""
    h = house
    ch = h.client.chans[ROOM_CH] = Held(ROOM_CH)
    ch.go(DONE, TAKEN)
    h.room(DEN, ROOM_CH)
    for mid in (801, 802):
        h.do(h.d.on_message(Msg(ch, mid, f"a made-up question {mid}")))
        until(lambda: h.answered(str(mid))[0] == "answered")
    h.ended(DEN)
    first, second = [m.content for m in ch.sent if not m.deleted]            # the first of a session comes with the room's own first lines
    assert first.startswith("echo: ") and first.endswith("\na made-up question 801") and second == "echo: a made-up question 802"
    assert ch.reactions == [] and h.d.hearing.keys() == {"801", "802"}
    h.d.loop.call_soon_threadsafe(ch.go, "typing", "eyes")
    until(lambda: not h.d.later)
    assert [ch.marks(n) for n in (801, 802)] == [[DONE], [DONE]] and h.d.typing == {} and h.d.hearing == {}
