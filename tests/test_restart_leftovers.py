"""Checks what a restart at once had left over. What Yerk AI tells a room itself (a note that is due, a watch's finding, a worker's
report) and a restart cut is told again as a person's message is: the session that was cut hears what was lost and what of it is
done, any other hears the telling as before. A hand whose unit ended with no answer is said so in seconds, a cut ask names nothing to
a room whose people changed, and one whose answer was in the room is told no more. Rooms, people, ids
and texts are placeholders."""
from __future__ import annotations

import asyncio
import json
import re
import time

import pytest
from test_ask import ANSWER, ASKED, ask_and_wait, handing
from test_discord import ROOM_CH
from test_hand_restart import WHO, again, answered_line, at_of, cut
from test_restart_at_once import HEAD, ROOM, Box, crash, cut_line, part_sent, seen

from yerk_ai import handoff, jobs, words, workers
from yerk_ai.config import audience

PART = "The hose is on the left."


# what Yerk AI tells a room, cut and told again
def note_due(y, folder, text, **row):
    """A note's run as its unit leaves it to the daemon: its words in its folder, its row made for who the room answers."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "message").write_text(text)
    now = time.time()
    return y.ledger.job_run_get(y.ledger.job_run_add(**{
        "job": "water", "kind": "note", "room": ROOM, "planned": now, "fired": now, "folder": str(folder), "deliver": "tell",
        "made": audience(ROOM, y.rooms[ROOM].conf), "generation": "g1", **row}))


def report_in(y, folder, text, job=None):
    """A worker of the room (of the scheduled job `job`, its run's, where one is named) that ended clean with `text` as its report
    and its last words, its row settled and not yet told."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "REPORT.md").write_text(text)
    (folder / "stdout.jsonl").write_text(json.dumps({"type": "result", "result": text}) + "\n")
    y.ledger.worker_add(id="w1", room=ROOM, unit="u-w1", staging=str(folder), report=str(folder / "REPORT.md"), cap=60.0, started=1.0,
                        finished=2.0, exit="done", result="the beds", tasks=str(folder / "TASKS.md"), job=job)
    if job:
        y.ledger.job_run_add(job=job, kind="agent", room=ROOM, planned=1.0, fired=1.0, worker="w1", deliver="announce",
                             made=audience(ROOM, y.rooms[ROOM].conf), generation="g1")
    return y.ledger.worker_get("w1")


async def in_turn_of(box, y, *mids):
    """The room once its running turn holds each of `mids`, in order, and the stand-in for Claude Code has read them."""
    room = y.rooms[ROOM]
    await seen(lambda: room.reading and [m.id for m in room.inflight] == list(mids) and all(m.sent in box.said() for m in room.inflight))
    return room


async def cut_mid_turn(box, y, mid):
    """The telling `mid` runs and posts one part, then the stop cuts its turn: (the text it was told, its session)."""
    room = await in_turn_of(box, y, mid)
    part_sent(y.ledger, f"{room.turn_key}-s1:0", PART, inbound=mid)
    sid = room.rp.session_id
    await box.stop(y)
    row = y.ledger.inbound_get(mid)
    assert (row["state"], row["attempts"], bool(row["cut_turn"])) == ("running", 0, True)
    return box.said()[-1], sid


async def answered(y, mid):
    await seen(lambda: y.ledger.inbound_get(mid)["state"] == "answered" and not y.rooms[ROOM].busy)


def cut_said(text):
    """`text` with the seconds in its cut line at none, however long the start took."""
    return re.sub(r"a restart \d+ s ago", "a restart 0 s ago", text)


def test_a_note_a_restart_cut_is_told_again_once_with_what_it_had_posted_and_silent_leaves_no_card(tmp_path, monkeypatch):
    """T5: a note whose turn the stop cut after one part was in the room. The next start tells it again once: the session that was cut
    gets its words, then REPLY_CUT naming that part; its card opens as picked up again and, the turn ending silent, is gone with
    nothing said in the room."""
    box, folder = Box(tmp_path, monkeypatch), tmp_path / "run"

    async def go():
        async with box.up() as (y, dc):
            run = note_due(y, folder, "HANG water the garden")
            assert y.jobs.tell(run)["ok"]
            mid = jobs.told_id(run)
            first, sid = await cut_mid_turn(box, y, mid)
            assert first == y.jobs.told_text(run)
        (folder / "message").write_text("READ_ALONG water the garden")
        before = len(box.chans[ROOM_CH].sent)
        async with box.up() as (y, dc):
            await y.jobs.reattach()
            await y.jobs.reattach()                                    # in hand: never a second telling
            await answered(y, mid)
            await seen(lambda: y.ledger.job_run_get(run["id"])["delivery"] == "delivered")
            assert y.rooms[ROOM].rp.session_id == sid and len(box.said()) == 2
            assert cut_said(box.said()[-1]) == f"{y.jobs.told_text(run)}\n" + cut_line(parts=f'"{PART}"')
            cards = box.chans[ROOM_CH].sent[before:]
            assert [m.content for m in cards] == [f"{words.WORKING} {words.PICKED_UP}"]
            await seen(lambda: y.ledger.cards_open(ROOM) == [])
            assert cards[0].deleted or cards[0].id in box.chans[ROOM_CH].deleted
    asyncio.run(go())


def test_a_finding_a_restart_cut_is_told_with_no_line_to_a_session_that_was_not_cut(tmp_path, monkeypatch):
    """T5: a watch's finding, cut the same way, whose session cannot be resumed: the fresh one gets the finding's words as a first
    telling gives them, and nothing of what the cut turn posted."""
    box, folder = Box(tmp_path, monkeypatch), tmp_path / "run"

    async def go():
        async with box.up() as (y, dc):
            run = note_due(y, folder, "", kind="script", result="output", delivery=None)
            (folder / "stdout").write_text("HANG the gate is open\n")
            assert y.jobs.tell(run)["ok"]
            mid = jobs.told_id(run)
            _, sid = await cut_mid_turn(box, y, mid)
        (folder / "stdout").write_text("the gate is open\n")
        monkeypatch.setenv("FAKE_CLAUDE_MISSING", "1")                 # --resume finds no conversation: a fresh one, with a recap
        async with box.up() as (y, dc):
            await y.jobs.reattach()
            await answered(y, mid)
            assert y.rooms[ROOM].rp.session_id != sid
            assert box.said()[-1].endswith(y.jobs.told_text(run)) and HEAD not in box.said()[-1] and PART not in box.said()[-1]
    asyncio.run(go())


@pytest.mark.parametrize("job", [None, "beds"])
def test_a_report_a_restart_cut_tells_the_session_that_was_cut_what_it_had_posted_and_any_other_the_old_line(tmp_path, monkeypatch, job):
    """T6: a worker's report, a scheduled job's result as well, whose telling the stop cut after one part. The session that was cut
    gets REPLY_CUT in RELAY_AGAIN's place; a fresh one gets RELAY_AGAIN, whole as before; and so does a telling a crash cut, which
    nobody wrote down."""
    box, folder = Box(tmp_path, monkeypatch), tmp_path / "w1"

    async def told_again(y):
        before, y.workers.launcher.running = len(box.said()), set           # no unit of the box's is read
        await y.workers.reattach()
        await seen(lambda: len(box.said()) > before and y.rooms[ROOM].reading)
        return box.said()[-1]

    async def go():
        async with box.up() as (y, dc):
            row = report_in(y, folder, "HANG the beds are planted\n", job)
            await y.workers.tell(row, workers.ending(row, {}, "done", "", row["finished"], row["result"]))
            first, sid = await cut_mid_turn(box, y, "relay-w1")
            assert words.RELAY_AGAIN not in first and "HANG the beds are planted" in first
        async with box.up() as (y, dc):
            assert cut_said(await told_again(y)) == f"{first}\n" + cut_line(parts=f'"{PART}"')
            assert y.rooms[ROOM].rp.session_id == sid
            await box.stop(y)
            assert y.ledger.inbound_get("relay-w1")["attempts"] == 0
        with monkeypatch.context() as m:
            m.setenv("FAKE_CLAUDE_MISSING", "1")
            async with box.up() as (y, dc):
                text = await told_again(y)
                assert y.rooms[ROOM].rp.session_id != sid
                assert text.endswith(f"{first}\n{words.RELAY_AGAIN}") and HEAD not in text and PART not in text
                crash(y.rooms[ROOM])                                   # the daemon gone with no stop: its try stands, nothing written
                assert y.ledger.inbound_get("relay-w1")["attempts"] == 1 and y.ledger.inbound_get("relay-w1")["cut_turn"] is None
        async with box.up() as (y, dc):
            assert await told_again(y) == f"{first}\n{words.RELAY_AGAIN}"
    asyncio.run(go())


def test_a_telling_a_restart_cut_is_held_as_before_once_its_room_answers_others(tmp_path, monkeypatch):
    """T5, T6: who the room answers changed while the cut telling was down: the note and the report are each their own held line,
    whole and alone, with no word of what the cut turn did."""
    box = Box(tmp_path, monkeypatch)

    async def go():
        async with box.up() as (y, dc):
            run = note_due(y, tmp_path / "run", "water the garden")
            report_in(y, tmp_path / "w1", "the beds are planted\n")
            (tmp_path / "w1" / "worker.json").write_text(json.dumps({"audience": audience(ROOM, y.rooms[ROOM].conf)}))
            for mid in (jobs.told_id(run), "relay-w1"):
                y.ledger.inbound_add(mid, ROOM, "worker" if mid == "relay-w1" else "note", "yerk", 5)
                y.ledger.inbound_set(mid, state="running", attempts=1)
                assert y.ledger.cut(ROOM, f"tk-{mid}", "s-1", time.time(), {mid: 0}) == 1
            y.room_confs[ROOM].update(privacy="family", people=[31])
            got, y.workers.launcher.running = [], set
            y.workers.ask = lambda room, msg: got.append(msg)
            assert y.jobs.tell(run)["held"]
            await y.workers.reattach()
            assert [(m.id, m.text, m.cut) for m in got] == [(jobs.told_id(run), words.NOTE_HELD, ()), ("relay-w1", words.RELAY_HELD, ())]
    asyncio.run(go())


# the hand
def changed(y):
    """Who the room answers, changed while yerkd was down."""
    y.room_confs[ROOM].update(privacy="family", people=[31])


def test_a_hand_whose_unit_ends_with_no_answer_is_said_so_in_seconds_and_the_room_may_ask_again(tmp_path, monkeypatch):
    """T7: the hand's unit is killed before it wrote an answer, no restart near: the first look at the units to miss it (one every
    handoff.LOOK, 15 s, never more often) ends the wait, and the room is told so, whole, in its session; its row is ended and its
    one ask is free."""
    assert (handoff.LOOK, handoff.EVERY) == (15.0, 1.0)                # so within LOOK and a second of the unit's end
    monkeypatch.setenv("HELPER_SLEEP", "30")
    monkeypatch.setattr(handoff, "LOOK", 0.2)
    monkeypatch.setattr(handoff, "EVERY", 0.05)
    y0, _ = handing(tmp_path)                                          # its command alone
    (tmp_path / "box").mkdir()
    box, looks, read = Box(tmp_path / "box", monkeypatch), [], handoff.Units.running

    async def running(self):
        units = await read(self)
        looks.append((time.monotonic(), bool(units)))
        return units
    monkeypatch.setattr(handoff.Units, "running", running)

    async def go():
        async with box.up() as (y, dc):
            y.conf["watch"] = y0.conf["watch"]
            mid = (await y.tool_ask(ROOM, ASKED))["message"]
            at = json.loads((y.state / "asks" / f"{mid}.json").read_text())["at"][11:16]
            await seen(lambda: (tmp_path / "seen.txt").exists() and len(looks) > 1)     # its command runs, looked at twice: nothing said
            assert y.hand_busy(ROOM) and box.said() == []
            [p] = handoff.Units.procs.values()
            await asyncio.to_thread(handoff.Units.kill, p)
            await seen(lambda: y.ledger.inbound_get(f"{mid}.t")["note"] == f"told in its room ({WHO})")
            assert not y.hand_busy(ROOM) and [there for _, there in looks] == [True] * (len(looks) - 1) + [False]
            assert all(b - a >= handoff.LOOK for (a, _), (b, _) in zip(looks, looks[1:]))
            await answered(y, f"{mid}.t")
            assert box.said() == [f"{words.HANDED.format(who=WHO, at=at, text=ASKED)}\n[the other assistant's hand ended with no answer: "
                                  "nothing came back. Ask again if it still matters]"]
            assert list((y.state / "asks").iterdir()) == []
    asyncio.run(go())


def test_a_hand_that_answered_between_two_looks_is_told_and_a_unit_list_that_cannot_be_read_says_nothing(tmp_path, monkeypatch):
    """T7: the unit writes its answer and exits while the list is read: not among the units, and its answer is told, never that it
    ended with none. A list that cannot be read (None) leaves the hand watched, as it was, until one can be."""
    monkeypatch.setenv("HELPER_SLEEP", "30")
    monkeypatch.setattr(handoff, "LOOK", 0.05)
    monkeypatch.setattr(handoff, "EVERY", 0.02)
    y, got = handing(tmp_path)
    looks = []

    async def running(self):
        looks.append(len(got))
        if len(looks) < 4:
            return None
        [f] = (tmp_path / "state" / "asks").glob("*.json")
        handoff.write(f.with_suffix(".answer"), json.dumps({"code": 0, "out": ANSWER, "err": ""}))      # it ends as it is looked for
        return set()
    monkeypatch.setattr(handoff.Units, "running", running)

    async def go():
        r = await y.tool_ask(ROOM, ASKED)
        await asyncio.wait_for(asyncio.gather(*list(y.later)), 10)
        return r["message"]
    mid = asyncio.run(go())
    [(_, msg)] = got
    assert looks == [0, 0, 0, 0] and msg.text == answered_line(at_of(tmp_path, mid))


def test_a_cut_ask_told_to_a_room_whose_people_changed_names_nothing_of_it_and_never_says_an_answer_came(tmp_path, monkeypatch):
    """T8: a hand the stop cut, its unit gone with no answer, and who the room answers changed meanwhile: its session hears a line
    of Yerk's own that says an ask was cut, in the turn's text and in the line a later write would put there. An answer told before
    the restart and told again to a room that changed: HAND_HELD, as before."""
    monkeypatch.setenv("HELPER_SLEEP", "30")
    y, _ = handing(tmp_path)
    mid = cut(y)
    for p in handoff.Units.procs.values():
        handoff.Units.kill(p)
    y2, got, _ = again(tmp_path, y)
    changed(y2)
    asyncio.run(y2.rehand(ROOM))
    [(_, msg)] = got
    assert msg.text == msg.held == ("[an ask made before who this room answers changed was cut by a restart before an answer came back; nothing "
                                    "of it is told here: say that in one line, nothing more]")
    assert (msg.made, msg.card) == ("", True) and y2.ledger.inbound_get(f"{mid}.t")["state"] == "abandoned"

    monkeypatch.setenv("HELPER_SLEEP", "0")
    told = {}
    y, told["first"] = handing(tmp_path / "told")
    asyncio.run(ask_and_wait(y, ASKED))
    y2, got, _ = again(tmp_path / "told", y)
    changed(y2)
    asyncio.run(y2.rehand(ROOM))
    assert [(m.text, m.held) for _, m in got] == [(words.HAND_HELD, words.HAND_HELD)] and ANSWER in told["first"][0][1].text


@pytest.mark.parametrize("posted", [True, False])
def test_a_hand_s_answer_whose_reply_was_in_the_room_before_the_stop_is_told_no_more(tmp_path, posted):
    """T9: the answer told, its turn recorded ok and its reply's one part in the room, then the stop before the message was marked
    answered: the next start ends it answered, naming that part, and tells nothing. The control, no part in the room: the same line
    once more."""
    y, first = handing(tmp_path)
    [r] = asyncio.run(ask_and_wait(y, ASKED))
    mid = f"{r['message']}.t"
    y.ledger.inbound_set(mid, state="running", attempts=1)
    y.ledger.record(room=ROOM, session_id="s-1", started=time.time(), outcome="ok", turn_key="tk-1", inbound=mid)
    if posted:
        part_sent(y.ledger, "tk-1:0", "It is notes-week-3.", "reply", inbound=mid)
    assert y.ledger.cut(ROOM, "tk-1", "s-1", time.time(), {mid: 0}) == 1
    y2, got, _ = again(tmp_path, y)
    asyncio.run(y2.rehand(ROOM))
    row = y2.ledger.inbound_get(mid)
    if posted:
        assert got == [] and (row["state"], row["reply_ids"]) == ("answered", "900") and not y2.hand_busy(ROOM)
    else:
        assert [(m.id, m.text) for _, m in got] == [(mid, first[0][1].text)] and row["state"] == "running"
