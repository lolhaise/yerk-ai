"""Checks /btw, a side question: the owner's quick question is answered from the room's conversation while its turn goes on, in a
message of the room's own under the question quoted, and the turn never sees it: not its result, its card, its transcript or the
session's next message. Its rows never look like a message still owed, so a restart takes none of them up; with no answer one line
says why. The room's processes are the stand-in Claude Code (fake_claude.py's `side_question`, as 2.1.354 answered it), Discord a
stand-in client on a loop of its own. Rooms, people, ids and texts are placeholders."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from pathlib import Path

import pytest
from helpers import Driven
from test_discord import Client, OWNER, ROOM_CH
from test_slash import PERSON, STRANGER, It

import yerk_ai.channels.discord as dmod
from yerk_ai import words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import DiscordChannel, commands
from yerk_ai.config import EXAMPLE_PRIVATE, table
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, RoomSpec
from yerk_ai.ledger import ASIDE, Ledger
from yerk_ai.lifted.classify import FailureTable
from yerk_ai.room import SIDE_FOR, Inbound

FAKE = Path(__file__).with_name("fake_claude.py")
ROOM = "example-room"
ASK = "what are you\ndoing now?"
QUOTED = "> what are you doing now?\n"


@pytest.fixture(autouse=True)
def stand_in(tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_ASKS", str(tmp_path / "asks.jsonl"))       # each control request's line
    monkeypatch.setenv("FAKE_CLAUDE_STDIN", str(tmp_path / "stdin.jsonl"))     # each message line
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))     # each start
    monkeypatch.setattr("yerk_ai.daemon.Yerkd.first_pack", lambda self, room: "")
    monkeypatch.setattr(dmod, "QUICK", 0.05)


def until(test, timeout=20):
    end = time.time() + timeout
    while not (got := test()) and time.time() < end:
        time.sleep(0.02)
    assert got
    return got


def lines(path: Path) -> list:
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def sides(tmp_path) -> list[dict]:
    """Each side question the stand-in was asked."""
    return [x["request"] for x in lines(tmp_path / "asks.jsonl") if x["request"]["subtype"] == "side_question"]


class Live:
    """A yerkd with the example room behind the real Discord adapter, whose loop runs on a thread of its own as yerkd's does."""

    def __init__(self, state: Path):
        state.mkdir(exist_ok=True)
        self.y = Yerkd(EXAMPLE_PRIVATE, state, only_account=Account("one", state / "cfg1"))
        self.client, self.loop = Client(), asyncio.new_event_loop()
        self.dc = DiscordChannel("token", OWNER, [], self.y.ledger, client=self.client, state=state, capture=self.y.daily.capture, daemon=self.y)
        self.room = self.y.add_room(ROOM, self.dc)
        self.dc.add_room(ROOM_CH, self.room, people=frozenset({PERSON}))
        self.dc.loop, self.ch, self.n = self.loop, self.client.chans[ROOM_CH], 700
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()

    def on_loop(self, coro, wait=30):
        fut = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return fut.result(wait) if wait else fut

    def btw(self, question=ASK, wait=30, **kw) -> It:
        """The command typed; with no `wait`, its interaction and the call still running."""
        it = It("btw", question=question, **kw)
        self.n += 1
        it.id, fut = self.n, None
        fut = self.on_loop(self.dc.on_interaction(it), wait)
        return it if wait else (it, fut)

    def say(self, mid: str, text: str) -> None:
        self.y.ledger.inbound_add(mid, ROOM, str(ROOM_CH), "owner", len(text))
        self.room.submit(Inbound(mid, "owner", text))

    def idle(self) -> None:
        until(lambda: not self.room.busy)

    def posts(self) -> list[str]:
        return [m.content for m in self.ch.sent]

    def row(self, mid) -> dict:
        return self.y.ledger.inbound_get(str(mid))

    def turns(self) -> list[dict]:
        return self.y.ledger.rows(50)

    def close(self) -> None:                                     # its turn's own thread is over first, its process closed by it
        until(lambda: not self.room.busy and not any(t.name == f"room-{ROOM}" and t.is_alive() for t in threading.enumerate()))
        self.room.shutdown()
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(5)


@pytest.fixture
def live(tmp_path):
    made: list[Live] = []

    def make(state: Path = tmp_path) -> Live:
        made.append(Live(state))
        return made[-1]
    yield make
    for one in made:
        one.close()


def turn_with(one: Live, side: bool) -> dict:
    """A turn held open by HOLD_OPEN till a second message folds in; `side`, a side question asked and answered meanwhile. What
    the room was shown of the turn, and what it left behind, the clock's figures out."""
    shown, real = list[str](), one.dc.progress                  # each text its card was given, an edit made of it or not

    def progress(room, text):
        shown.append(str(text))
        real(room, text)
    one.dc.progress = progress
    one.say("601", "HOLD_OPEN first")
    until(lambda: one.room.reading and one.ch.sent)             # its card is up and its words are being read
    if side:
        one.btw()
    one.say("602", "second")
    one.idle()
    until(lambda: any("echo:" in p for p in one.posts()))
    mine = [m for m in one.ch.sent if not m.content.startswith("> ")]
    return {"posts": [re.sub(r"\d+", "N", m.content) for m in mine], "edits": [[re.sub(r"\d+", "N", e) for e in m.edits][-1:] for m in mine],
            "carded": [x for x in shown if "side:" in x or "what are you" in x], "deleted": [m.deleted for m in mine], "turns": [(r["outcome"], r["output_chars"], r["accepted"]) for r in one.turns()],
            "states": [one.row(m)["state"] for m in ("601", "602")]}


def test_t1_a_side_question_mid_turn_is_answered_in_a_message_of_its_own_and_the_turn_never_sees_it(live, tmp_path):
    asked, plain = live(tmp_path / "asked"), live(tmp_path / "plain")
    before = turn_with(plain, side=False)
    n = len(lines(tmp_path / "stdin.jsonl"))
    got = turn_with(asked, side=True)
    assert got == before and [(t[0], t[2]) for t in got["turns"]] == [("ok", 2)]     # its result, its card and its rows
    assert sum("HOLD_OPEN first" in p and "second" in p for p in got["posts"]) == 1 and "side:" not in json.dumps(got)
    [answer] = [m for m in asked.ch.sent if m.content.startswith("> ")]
    assert answer.content == f"{QUOTED}side: {ASK}"
    assert asked.ch.sent.index(answer) < next(i for i, p in enumerate(asked.posts()) if "echo:" in p)   # while the turn went on
    assert ASK not in json.dumps(lines(tmp_path / "stdin.jsonl")[n:])          # no message line of the session's carried it
    row = asked.row(701)
    assert (row["state"], row["channel"], row["sender"], row["chars"], row["reply_ids"]) == (ASIDE, "btw", "owner", len(ASK), str(answer.id))
    assert row["answered"] and not row["note"] and not row["turn_id"]
    [out] = [r for r in asked.y.ledger._select("SELECT * FROM outbound WHERE message_id = ?", (str(answer.id),))]
    assert (out["room"], out["kind"], out["chars"]) == (ROOM, "send", len(answer.content))
    day = "".join(p.read_text() for p in asked.y.memory.daily.glob("*.md"))
    assert f"owner: {words.SIDE_ASKED}what are you / doing now?" in day          # recall finds both, said to be a side question's
    assert f"yerk: {words.SIDE_ANSWERED}> what are you doing now? / side: what are you / doing now?" in day


def test_t1_the_commands_own_answer_is_deferred_and_taken_back_and_a_long_question_is_cut_in_the_quote(live, monkeypatch):
    one = live()
    one.say("601", "hi")
    one.idle()
    fast = one.btw("a" * 300)
    assert fast.said == [("defer", "", True), ("deleted", None, None)]          # seen by its sender alone, then gone
    assert one.posts()[-1].splitlines()[0] == "> " + "a" * (words.SIDE_CUT - 3) + "..."
    real = one.y.room_side

    async def slow(*a):
        await asyncio.sleep(0.2)                                # past QUICK
        return await real(*a)
    monkeypatch.setattr(one.y, "room_side", slow)
    assert one.btw("b").said == [("defer", "", True), ("deleted", None, None)] and one.posts()[-1] == "> b\nside: b"


def test_t2_a_room_with_people_gets_the_one_line_and_nothing_is_asked_or_written(live, tmp_path):
    one = live()
    one.say("601", "HOLD_OPEN first")
    until(lambda: one.room.reading)
    one.y.room_confs[ROOM]["privacy"] = "family"
    rows = one.y.ledger._select("SELECT count(*) AS n FROM inbound", ())[0]["n"]
    it = one.btw()
    assert it.said == [("message", f"{words.NOT_DONE} not in this room yet", True)]
    assert sides(tmp_path) == [] and not any(p.startswith("> ") for p in one.posts())
    assert one.row(701) is None and one.y.ledger._select("SELECT count(*) AS n FROM inbound", ())[0]["n"] == rows
    one.y.room_confs[ROOM]["privacy"] = "owner"                                 # so the held turn takes its last message and ends
    one.say("602", "second")


def test_t3_between_turns_the_process_that_is_up_answers_and_no_turn_starts(live, tmp_path):
    one = live()
    one.say("601", "hi")
    one.idle()
    turns, starts, said = len(one.turns()), len(lines(tmp_path / "argv.jsonl")), len(lines(tmp_path / "stdin.jsonl"))
    one.btw()
    assert one.posts()[-1] == f"{QUOTED}side: {ASK}"
    assert (len(one.turns()), len(lines(tmp_path / "argv.jsonl")), len(lines(tmp_path / "stdin.jsonl"))) == (turns, starts, said)
    assert not one.room.busy


def test_t3_the_reaper_leaves_an_idle_rooms_process_up_while_an_answer_is_out(live, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SIDE", "held")
    monkeypatch.setenv("FAKE_CLAUDE_CONTEXT", "10")
    one = live()
    one.say("601", "hi")
    one.idle()
    one.room.last_active = time.time() - one.room.idle_seconds - 60            # the reaper's next minute would close it
    it, call = one.btw(wait=0)
    until(lambda: sides(tmp_path))
    assert one.room.reap_idle() is False
    one.room.rp.size()                                                          # and now it is answered
    call.result(10)
    assert one.posts()[-1] == f"{QUOTED}side: {ASK}"


def test_t3b_an_asleep_rooms_process_is_started_for_it_on_its_own_session_and_no_turn(live, tmp_path):
    one = live()
    one.say("601", "hi")
    one.idle()
    sid = one.room.rp.session_id
    assert one.room.reap_idle(force=True) and one.room.rp is None              # asleep: no process up
    turns, said = len(one.turns()), len(lines(tmp_path / "stdin.jsonl"))
    one.btw()
    assert one.posts()[-1] == f"{QUOTED}side: {ASK}"
    last = lines(tmp_path / "argv.jsonl")[-1]["argv"]
    assert last[last.index("--resume") + 1] == sid and one.room.rp.session_id == sid and one.room.rp.alive()
    assert (len(one.turns()), len(lines(tmp_path / "stdin.jsonl")), one.room.busy) == (turns, said, False)
    one.say("602", "again")                                                    # and the room answers its next message as ever
    until(lambda: "echo: again" in one.posts()[-1])


def test_t3b_an_asleep_room_whose_next_message_starts_a_new_session_says_it_is_asleep_and_starts_nothing(live, tmp_path, monkeypatch):
    monkeypatch.setattr(dmod, "QUICK", 30.0)                                    # one answer, however busy the machine
    one = live()
    asleep = [("message", f"{words.NOT_DONE} {words.SIDE_WHYS['asleep']}", True)]
    assert "type it as a message" in words.SIDE_WHYS["asleep"]
    assert one.btw().said == asleep                                             # a room that has said nothing yet: no session
    one.say("601", "hi")
    one.idle()
    one.room.reap_idle(force=True)
    one.on_loop(one.y.room_new(ROOM))                                           # /new: the next message starts a fresh one
    starts = len(lines(tmp_path / "argv.jsonl"))
    assert one.btw().said == asleep and len(lines(tmp_path / "argv.jsonl")) == starts and one.room.rp is None
    assert one.row(702)["note"] == "no answer: asleep" and sides(tmp_path) == []


def test_t3b_a_message_that_comes_while_the_asleep_room_starts_runs_right_after(live, tmp_path, monkeypatch):
    one = live()
    one.say("601", "hi")
    one.idle()
    one.room.reap_idle(force=True)
    real = one.room._start

    def start(*a, **k):
        one.say("602", "meanwhile")                                              # it finds the room held, and waits
        assert [m.id for m in one.room.queue] == ["602"]
        real(*a, **k)
    monkeypatch.setattr(one.room, "_start", start)
    one.btw()
    monkeypatch.setattr(one.room, "_start", real)
    until(lambda: any("echo: meanwhile" in p for p in one.posts()))
    assert any(p == f"{QUOTED}side: {ASK}" for p in one.posts())


def process(tmp_path) -> RoomProcess:
    spec = RoomSpec(room="r1", model="m", cwd=tmp_path, tools=["Read"])
    return Driven(spec, Account("one", tmp_path / "cfg"), tmp_path, ledger=Ledger(tmp_path / "l.sqlite"),
                       failures=FailureTable.load(table("failures.toml")))


def asked_on_a_thread(rp: RoomProcess, question: str, **kw) -> tuple[threading.Thread, list]:
    got: list = []
    t = threading.Thread(target=lambda: got.append(rp.side(question, **kw)), name=f"asker-{question}", daemon=True)
    t.start()
    return t, got


def test_t4_a_size_asked_while_side_questions_are_out_returns_at_once_and_each_answer_reaches_its_own_asker(tmp_path, monkeypatch):
    """The stand-in answers both side questions only after the size asked after them, so a side question that held control's
    lock, or whose answer went into control's queue, fails here."""
    monkeypatch.setenv("FAKE_CLAUDE_SIDE", "held")
    monkeypatch.setenv("FAKE_CLAUDE_CONTEXT", "1234")
    with process(tmp_path) as rp:
        rp.start()
        (one, a), (two, b) = asked_on_a_thread(rp, "one", wait=5), asked_on_a_thread(rp, "two", wait=5)
        until(lambda: len(sides(tmp_path)) == 2)
        began = time.monotonic()
        assert rp.size() == 1234 and time.monotonic() - began < 2
        one.join(5), two.join(5)
        assert [x.answer for x in (*a, *b)] == ["side: one", "side: two"] and rp.answers.empty()
        assert rp.side("late", wait=0.05).why == "silent"                       # given up on: its answer comes after the next size
        assert rp.size() == 1234
        assert rp.size() == 1234 and rp.answers.empty() and rp.sides == {}      # and is taken by nobody


def test_t4_a_side_question_and_a_turn_never_take_each_others_answer(tmp_path):
    with process(tmp_path) as rp:
        rp.start()
        started = rp.send("HOLD_OPEN hello")                                    # open till the next line, so answered inside it
        side = rp.side("mid", history=[{"question": "q", "response": "a"}], wait=10)
        rp.send("more")
        turn = rp.read_turn(started, 20)
    assert side.answer == "side: mid" and side.session == rp.session_id
    assert turn.text == "echo: HOLD_OPEN hello + more" and turn.outcome == "ok" and "side: mid" not in json.dumps(turn.result)
    assert sides(tmp_path) == [{"subtype": "side_question", "question": "mid", "history": [{"question": "q", "response": "a"}]}]


def test_t5_a_process_that_ends_while_a_side_question_is_out_gives_the_one_line_and_leaves_no_thread(live, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SIDE", "silent")
    one = live()
    one.say("601", "HOLD_OPEN first")
    until(lambda: one.room.reading)
    it, call = one.btw(wait=0)
    until(lambda: sides(tmp_path))
    until(lambda: it.said == [("defer", "", True)])
    assert one.room.stop()                                                      # /stop: the process ends under it
    call.result(10)
    assert it.said[1:] == [("followup", f"{words.NOT_DONE} {words.SIDE_WHYS['ended']}", True)]
    assert not any(p.startswith("> ") for p in one.posts()) and one.row(701)["note"] == "no answer: ended"
    until(lambda: not any(t.name.startswith("side-") for t in threading.enumerate()))


def test_t5_a_question_to_a_process_already_ended_comes_back_at_once(tmp_path):
    rp = process(tmp_path)
    rp.start()
    t, got = asked_on_a_thread(rp, "x")
    t.join(10)
    assert got[0].answer == "side: x"
    rp.end_now()
    rp.close()
    until(lambda: rp.sides is None)
    began = time.monotonic()
    assert rp.side("y").why == "ended" and time.monotonic() - began < 2


@pytest.mark.parametrize("how, line", [
    ("limit", words.SIDE_WHYS["quota"]), ("error", "no answer: Claude Code said Side question failed: fake")])
def test_t5_an_error_answer_is_said_in_one_line_and_nothing_is_posted(live, monkeypatch, how, line):
    one = live()
    one.say("601", "hi")
    one.idle()
    monkeypatch.setenv("FAKE_CLAUDE_SIDE", how)
    one.room.reap_idle(force=True)                                              # the next process reads the stand-in's new way
    assert one.btw().said[-1][1:] == (f"{words.NOT_DONE} {line}", True)
    assert not any(p.startswith("> ") for p in one.posts()) and one.row(701)["answered"] is None


def test_t5_an_answer_whose_room_answers_someone_else_by_then_is_not_posted(live, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_SIDE", "held")
    monkeypatch.setenv("FAKE_CLAUDE_CONTEXT", "10")
    one = live()
    one.say("601", "hi")
    one.idle()
    it, call = one.btw(wait=0)
    until(lambda: sides(tmp_path))
    one.y.room_confs[ROOM]["people"] = [PERSON]                                 # who the room answers changed while it was out
    one.room.rp.size()                                                          # and now it is answered
    call.result(10)
    assert it.said[-1][1] == f"{words.NOT_DONE} {words.SIDE_WHYS['others']}" and not any(p.startswith("> ") for p in one.posts())


def test_t6_a_restart_with_a_side_question_out_starts_no_turn_and_the_unanswered_check_names_nothing(live, tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("FAKE_CLAUDE_SIDE", "silent")
    one = live()
    one.say("601", "hi")
    one.idle()
    it, call = one.btw(wait=0)
    until(lambda: sides(tmp_path))
    one.loop.call_soon_threadsafe(one.loop.stop)                                # killed: nothing more of it is written
    one.thread.join(5)
    row = one.row(701)
    assert (row["state"], row["answered"], row["note"]) == (ASIDE, None, None)
    one.room.shutdown()
    until(lambda: not [t for t in threading.enumerate() if t.name.startswith("side-")])     # a killed yerkd's thread says nothing more
    monkeypatch.setenv("FAKE_CLAUDE_SIDE", "")
    turns = len(one.turns())
    with caplog.at_level(logging.INFO):
        two = live()                                                           # the next start on the same state
    assert [r.getMessage() for r in caplog.records if "side question" in r.getMessage()] == [words.SIDE_LOST % (ROOM, "701")]
    assert two.y.ledger.inbound_open() == [] and two.y.ledger.dead_turns(0, time.time() + 9) == []
    two.on_loop(two.dc.recover(ROOM_CH, two.room))
    time.sleep(0.2)
    assert not two.room.busy and len(two.turns()) == turns and two.room.queue == two.room.queue.__class__()
    assert two.y.ledger.last_received(ROOM) == one.row("601")["received"]       # nor is it the room's last message, nor the
    assert two.y.ledger.last_inbound(str(ROOM_CH)) == "601"                     # place its channel is read on from
    caplog.clear()
    with caplog.at_level(logging.INFO):
        live()
    assert not [r for r in caplog.records if "side question" in r.getMessage()]  # said once


def test_t7_a_second_side_question_carries_the_first_and_none_after_new(live, tmp_path):
    one = live()
    one.say("601", "hi")
    one.idle()
    one.btw("first?")
    one.btw("second?")
    one.on_loop(one.y.room_new(ROOM))
    one.btw("third?")                                                          # the old session, still up until the next message
    one.say("602", "on the new session")
    until(lambda: "on the new session" in one.posts()[-1])                     # with /new's recap line ahead of it
    one.btw("fourth?")
    one.btw("fifth?")
    kept = [x.get("history") for x in sides(tmp_path)]
    assert kept == [None, [{"question": "first?", "response": "side: first?"}], None, None, [{"question": "fourth?", "response": "side: fourth?"}]]


def test_t7_the_history_is_the_last_five_of_the_last_hour(live, tmp_path):
    one = live()
    one.say("601", "hi")
    one.idle()
    now = time.time()
    one.room.sides[:] = [(now - SIDE_FOR - 5, "old", "a"), *((now - 60, f"q{i}", "a") for i in range(7))]
    one.btw("next?")
    assert [x["question"] for x in sides(tmp_path)[-1]["history"]] == ["q2", "q3", "q4", "q5", "q6"]


def test_t8_only_the_owner_asks_one_and_the_command_takes_one_question(live, tmp_path):
    [btw] = [c for c in commands() if c["name"] == "btw"]
    assert [(o["name"], o["type"], o["required"]) for o in btw["options"]] == [("question", 3, True)]
    one = live()
    one.say("601", "hi")
    one.idle()
    for who in (STRANGER, PERSON):                                              # PERSON: one the channel's people list names
        assert one.btw(user=who).said == [("message", f"{words.NOT_DONE} {words.NOT_OWNER}", True)]
    assert sides(tmp_path) == [] and one.row(701) is None and one.row(702) is None
