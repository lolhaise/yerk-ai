"""Checks that a busy room hears of all its workers that ended meanwhile in one turn, and that what it hears of each is right. A worker's
report waited for the room to be idle and then took a turn of its own, so in a room whose turns run an hour four finished workers were heard of
over seven hours. Now every report that waits goes into one turn: the worker that ended first on top, each under its own name, one ask for them
all, and each still with a row, an end and a line in the reply of its own. And three things a room was told wrong of a worker: one stopped in its
line as one that ran, one whose answer was its last message as one with no report, and Yerk AI's own words "in your own voice" as a question
about a voice. Played on the daemon with the stand-in Discord and the stand-in Claude Code (tests/test_restart_at_once.py's box, and
tests/test_line_together.py's working room). Rooms, workers and texts are made up."""
import asyncio
import json
import time
from types import SimpleNamespace

import pytest
from test_line_together import ids_of, one as reminders, played, quiet, waits, working
from test_restart_at_once import ROOM, crash, cut_line, seen
from test_restart_leftovers import cut_said

from yerk_ai import abilities, cli, hooks, jobs, words, workers
from yerk_ai.config import OWNER_AUDIENCE, audience
from yerk_ai.engine import RoomProcess
from yerk_ai.room import Inbound, fit

MADE_UP_KEY = "-".join(["sk", "ant", "x" * 24])           # a token's shape, no token: put together here, so no line of this file holds one
LAST = "its last message"


def above(n):
    """Yerk AI's own line over the reports of one turn, whole."""
    return (f"[Yerk AI: {n} workers ended while this room was working. Here is each one's report under its name, the one that ended first on top; a "
            "later one can change what an earlier one means.]")


def saved(wid):
    return f"-# report saved: `yerk worker report {wid}`"


def ask(cap, *lines):
    """The one ask under them all, whole: the reply's limit, and each one's own line."""
    each = ", ".join(f'"{x}"' for x in lines)
    return (f"[tell the room what came of each in ONE reply, in your own voice, under {cap:,} characters, what matters most first, and under what you say "
            f"of a worker its own line, word for word: {each}; no file path and no exit code; where a report only begins above, the rest is in it; do "
            "not paste them]")


def head(wid, text, ran=3):
    """One report as it stands in a turn of several: the worker's name, how it ended, its first line and all of it, no ask."""
    return f'[worker {wid} finished] finished clean, {ran} min of 15\nfirst line: "{text.splitlines()[0]}"\nthe report, all of it:\n{text}'


def one(*told, cap=None, again=""):
    """The one line several go to Claude Code in: (worker, its report, minutes it ran) each, the one that ended first on top."""
    return "\n\n".join([above(len(told)), *(head(*t) for t in told), ask(cap or 1500 * min(len(told), 3), *(saved(t[0]) for t in told))]) + again


def worker(y, wid, ago, report=None, said="finished", ran=3, made=None, error=False, **row):
    """A worker of the room that ended `ago` seconds ago after `ran` minutes, as its unit leaves it: REPORT.md (`report`), its last message (`said`),
    its exit record, and who it was started for (`made`, the room's own audience else). Its row runs yet: `tell` settles it."""
    d, now = y.state / "workers" / wid, time.time()
    d.mkdir(parents=True)
    (d / "worker.json").write_text(json.dumps({"audience": made or audience(ROOM, y.rooms[ROOM].conf)}))
    (d / "TASKS.md").write_text("")
    if report is not None:
        (d / "REPORT.md").write_text(report)
    (d / "stdout.jsonl").write_text(json.dumps({"type": "result", "subtype": "success", "is_error": error, "result": said}) + "\n")
    (d / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0", "ended": now - ago}))
    y.ledger.worker_add(**{**dict(id=wid, room=ROOM, account="one", unit=f"yerk-worker-{wid}", model="m", staging=str(d), report=str(d / "REPORT.md"),
                                  tasks=str(d / "TASKS.md"), cap=900.0, started=now - ago - 60 * ran), **row})
    return wid


async def tell(y, *wids):
    """Each worker settled as its end is seen, in this order: its card, then its report into the room's line."""
    for wid in wids:
        await y.workers.complete(wid)


def four(y):
    """Four workers, the first to end the last to have started: aaa111 ended 400 s ago and ran a minute, ddd444 100 s ago and ran fourteen."""
    for (wid, _, ran), ago in zip(FOUR, (400, 300, 200, 100)):
        worker(y, wid, ago, f"{text_of(wid)}\n", ran=ran)
    began = [y.ledger.worker_get(w)["started"] for w, *_ in FOUR]
    assert began == sorted(began, reverse=True)


def text_of(wid):
    return f"{wid} is built\n\nall of {wid}'s checks pass"


FOUR = [("aaa111", text_of("aaa111"), 1), ("bbb222", text_of("bbb222"), 4), ("ccc333", text_of("ccc333"), 8), ("ddd444", text_of("ddd444"), 14)]


async def over(y, *wids, state=("relayed", "failed", "held")):
    """Each worker's row and its report's inbound row, once its telling has ended and the room is idle."""
    await seen(lambda: not y.rooms[ROOM].busy and all(y.ledger.worker_get(w)["relay"] in state for w in wids))
    return [y.ledger.worker_get(w) for w in wids], [y.ledger.inbound_get(f"relay-{w}") for w in wids]


def answers(monkeypatch, text):
    """Each turn's answer is `text` from here on, whatever the stand-in said: it says back what it was told, a report's line among it."""
    real = RoomProcess.read_turn

    def read_turn(self, *a, **k):
        turn = real(self, *a, **k)
        turn.text = text
        return turn
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)


def posted(box):
    """What stands in the room's channel: each message, cards among them."""
    return [m.content for ch in box.chans.values() for m in ch.sent if m.content]


# one turn for all that wait
def test_four_workers_that_ended_during_a_long_turn_are_told_in_one_turn_the_first_to_end_on_top(tmp_path, monkeypatch):
    """Asked in another order than they ended in, and they ended in another order than they started in. One turn, one reply with each one's line, and four
    rows closed with the same message."""
    async def play(y, box):
        with working(y):
            four(y)
            await tell(y, "ccc333", "aaa111", "ddd444", "bbb222")
            assert {y.ledger.worker_get(w)["relay"] for w, *_ in FOUR} == {"waiting"}
        rows, inbound = await over(y, *(w for w, *_ in FOUR))
        assert box.said() == [one(*FOUR)] and ids_of(y) == [[f"relay-{w}" for w, *_ in FOUR]]
        assert [r["relay"] for r in rows] == ["relayed"] * 4 and [i["state"] for i in inbound] == ["answered"] * 4
        [ids] = {i["reply_ids"] for i in inbound}
        assert ids and {r["relay_note"] for r in rows} == {f"inbound relay-{r['id']}, answered, message(s) {ids}" for r in rows}
        reply = "\n".join(x for x in posted(box) if "echo: " in x or "report saved" in x)
        assert all(saved(w) in reply for w, *_ in FOUR), reply
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("caps", [True, False])
def test_each_ones_own_line_stands_in_the_reply_when_the_room_wrote_none_of_them(tmp_path, monkeypatch, caps):
    """The room's answer names one of the four by its command and has none of the lines: the three others are put under it, once, and on an install with no caps
    ([limits] uncapped) too, where nothing else of a reply is looked at."""
    said = "Three are built; see `yerk worker report aaa111` for the one that is not."
    answers(monkeypatch, said)

    async def play(y, box):
        if not caps:
            y.workers.conf.relay_message = y.workers.conf.relay_reply = 0
        with working(y):
            four(y)
            await tell(y, *(w for w, *_ in FOUR))
        rows, _ = await over(y, *(w for w, *_ in FOUR))
        assert posted(box)[-1] == "\n".join([said, *(saved(w) for w in ("bbb222", "ccc333", "ddd444"))]) and [r["relay"] for r in rows] == ["relayed"] * 4
    played(tmp_path, monkeypatch, play)


def test_one_that_waits_alone_is_told_to_the_letter_as_before(tmp_path, monkeypatch):
    async def play(y, box):
        with working(y):
            worker(y, "aaa111", 60, "Three ticks done\n\nall of it went fine\n")
            await tell(y, "aaa111")
        [row], _ = await over(y, "aaa111")
        assert box.said() == ['[worker aaa111 finished] finished clean, 3 min of 15\nfirst line: "Three ticks done"\nthe report, all of it:\n'
                              'Three ticks done\n\nall of it went fine\n[tell the room the outcome in your own voice, under 1,500 characters, ending with the '
                              f'line "{saved("aaa111")}"; no file path and no exit code; it is all here, so there is no file to open; do not paste it]']
        assert row["relay"] == "relayed"
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("n, cap", [(2, 3000), (3, 4500), (5, 4500)])
def test_the_one_reply_may_be_longer_with_each_of_them_and_three_times_one_reports_at_most(tmp_path, monkeypatch, n, cap):
    """The ask names that limit and the reply is held to it: an answer longer than any of them is cut there, each one's line kept."""
    answers(monkeypatch, "It went well, and here is one more word on it. " * 300)

    async def play(y, box):
        ids = [f"{c * 3}11{i}" for i, c in enumerate("abcde"[:n])]
        with working(y):
            for i, w in enumerate(ids):
                worker(y, w, 1000 - i, f"{w} is done\n")
            await tell(y, *ids)
        fitted = []
        monkeypatch.setattr("yerk_ai.room.fit", lambda *a: (fitted.append((*a[1:], got := fit(*a))), got)[1])
        await over(y, *ids)
        [(most, musts, reply)] = fitted
        assert (most, musts) == (cap, [saved(w) for w in ids]) and f"in your own voice, under {cap:,} characters, " in box.said()[0]
        assert cap - 100 < len(reply) <= cap and reply.endswith("...\n" + "\n".join(musts)) and not y.rooms[ROOM].pending
    played(tmp_path, monkeypatch, play)


def test_past_thirty_thousand_characters_the_rest_comes_in_the_next_turn_and_none_is_cut(tmp_path, monkeypatch):
    """An install with no caps ([limits] uncapped) is given each report whole: three of 12,000 characters are two turns, never one cut short."""
    async def play(y, box):
        y.workers.conf.relay_message = y.workers.conf.relay_reply = 0
        told = [f"{w} is built\n{'x' * 12000}{w}" for w in ("aaa111", "bbb222", "ccc333")]
        with working(y):
            for i, (w, t) in enumerate(zip(("aaa111", "bbb222", "ccc333"), told)):
                worker(y, w, 1000 - i, t)
            await tell(y, "aaa111", "bbb222", "ccc333")
        await quiet(y)
        first, second = box.said()
        assert ids_of(y) == [["relay-aaa111", "relay-bbb222"], ["relay-ccc333"]]
        assert told[0] in first and told[1] in first and told[2] in second and first.startswith(above(2)) and "in your own voice, what matters most first" in first
        assert sum(len(m) for m in told[:2]) < workers.TOGETHER_MOST < sum(len(m) for m in told)
    played(tmp_path, monkeypatch, play)


def test_their_lines_never_take_more_than_half_of_the_one_reply(tmp_path, monkeypatch):
    """A room told of sixty short workers at once: with each one's line in it, a reply to all of them would have had no room for a word about any."""
    async def play(y, box):
        ids = [f"{i:06x}" for i in range(0xa00000, 0xa00000 + 60)]
        with working(y):
            for i, w in enumerate(ids):
                worker(y, w, 9000 - i, "ok\n")
            await tell(y, *ids)
        await quiet(y)
        turns = ids_of(y)
        assert [x for t in turns for x in t] == [f"relay-{w}" for w in ids] and len(turns) == 2
        lines = len(saved(ids[0])) + 1
        assert len(turns[0]) * lines * 2 <= 4500 < (len(turns[0]) + 1) * lines * 2
        assert {y.ledger.worker_get(w)["relay"] for w in ids} == {"relayed"}
    played(tmp_path, monkeypatch, play)


def test_a_turn_of_several_that_has_nothing_to_say_ends_quiet_for_all_of_them(tmp_path, monkeypatch):
    """A final of exactly NO_REPLY: nothing posted, no line of a report put under it, each row closed."""
    async def play(y, box):
        with working(y):
            four(y)
            (y.state / "workers" / "aaa111" / "REPORT.md").write_text("READ_ALONG nothing to add\n")
            await tell(y, *(w for w, *_ in FOUR))
        before = len(posted(box))
        rows, inbound = await over(y, *(w for w, *_ in FOUR))
        assert [r["relay"] for r in rows] == ["relayed"] * 4 and [(i["state"], i["note"], i["reply_ids"]) for i in inbound] == [("answered", "silent", "")] * 4
        assert not [x for x in posted(box)[before:] if "NO_REPLY" in x or "report saved" in x]
    played(tmp_path, monkeypatch, play)


# what keeps a turn of its own
def test_two_started_for_somebody_else_than_the_room_answers_now_are_not_in_that_turn(tmp_path, monkeypatch):
    """Two of four were started while the room answered others: each is its one held line in a turn of its own, and no word of theirs is in any."""
    async def play(y, box):
        with working(y):
            others = "0123456789abcdef"
            for i, (w, made) in enumerate((("aaa111", None), ("bbb222", others), ("ccc333", None), ("ddd444", others))):
                worker(y, w, 1000 - i, f"{w} is for {'them alone' if made else 'this room'}\n", made=made)
            await tell(y, "aaa111", "bbb222", "ccc333", "ddd444")
        await quiet(y)
        await over(y, "aaa111", "bbb222", "ccc333", "ddd444")
        assert ids_of(y) == [["relay-aaa111", "relay-ccc333"], ["relay-bbb222"], ["relay-ddd444"]]
        assert box.said()[1:] == [words.RELAY_HELD] * 2 and "them alone" not in "\n".join(box.said())
        assert [y.ledger.worker_get(w)["relay"] for w in ("aaa111", "bbb222", "ccc333", "ddd444")] == ["relayed", "held", "relayed", "held"]
    played(tmp_path, monkeypatch, play)


def test_one_asked_for_the_owner_is_not_joined_once_the_room_answers_others(tmp_path, monkeypatch):
    """Who the room answers changes while they wait: what was asked for the owner alone is not in the turn of what was asked since, and is not told there."""
    async def play(y, box):
        with working(y):
            worker(y, "aaa111", 1000, "the owner's own line\n")
            await tell(y, "aaa111")                                                     # in line as the owner's, and the room changes
            y.room_confs[ROOM].update(privacy="family", people=[31])
            for i, w in enumerate(("bbb222", "ccc333")):
                worker(y, w, 500 - i, f"{w} is theirs\n")
            await tell(y, "bbb222", "ccc333")
        await quiet(y)
        rows, _ = await over(y, "aaa111", "bbb222", "ccc333")
        assert ids_of(y) == [["relay-aaa111"], ["relay-bbb222", "relay-ccc333"]]
        assert "the owner's own line" not in "\n".join(box.said()) and [r["relay"] for r in rows] == ["held", "relayed", "relayed"]
    played(tmp_path, monkeypatch, play)


def test_who_the_room_answers_changes_as_their_turn_starts_and_none_of_their_words_goes_out(tmp_path, monkeypatch):
    """Joined for the owner, then written into a session made for others: each is the held line alone, no line of Yerk AI's over them, and each row says it was held."""
    start = RoomProcess.start

    async def play(y, box):
        def changed(self, *a, **k):
            y.room_confs[ROOM].update(privacy="family", people=[31])
            return start(self, *a, **k)
        with working(y):
            four(y)
            await tell(y, *(w for w, *_ in FOUR))
            monkeypatch.setattr(RoomProcess, "start", changed)
        rows, inbound = await over(y, *(w for w, *_ in FOUR))
        heard = "\n".join(box.said())
        assert "is built" not in heard and "workers ended" not in heard and heard.count(words.RELAY_HELD) == 4
        assert [r["relay"] for r in rows] == ["held"] * 4 and {i["state"] for i in inbound} == {"answered"}
    played(tmp_path, monkeypatch, play)


def test_an_agent_jobs_result_keeps_a_turn_of_its_own_between_two_reports(tmp_path, monkeypatch):
    async def play(y, box):
        with working(y):
            for i, w in enumerate(("aaa111", "bbb222", "ccc333")):
                worker(y, w, 1000 - i, f"{w} is done\n", said="Rain by noon.", job="rain" if w == "bbb222" else None)
            y.ledger.job_run_add(job="rain", kind="agent", room=ROOM, planned=1.0, fired=1.0, worker="bbb222", deliver="announce",
                                 made=audience(ROOM, y.rooms[ROOM].conf), generation="g1")
            await tell(y, "aaa111", "bbb222", "ccc333")
        await quiet(y)
        assert ids_of(y) == [["relay-aaa111", "relay-ccc333"], ["relay-bbb222"]]
        assert box.said()[1].startswith("[job rain finished]") and "Rain by noon." in box.said()[1] and "rain" not in box.said()[0].lower()
    played(tmp_path, monkeypatch, play)


def test_reminders_that_wait_beside_them_are_a_turn_of_their_own(tmp_path, monkeypatch):
    """Of their own in what they are and say: the first of them stands ahead of the reports, and those go along under it (tests/test_reports_ride.py), in one turn."""
    async def play(y, box):
        with working(y):
            runs = [waits(y, tmp_path, n, f"{n} has words", ago) for n, ago in (("old", 9000), ("new", 3000))]
            y.jobs.tell(runs[0])
            for i, w in enumerate(("aaa111", "bbb222")):
                worker(y, w, 1000 - i, f"{w} is done\n")
            await tell(y, "aaa111", "bbb222")
            y.jobs.tell(runs[1])
        await quiet(y)
        assert ids_of(y) == [[*(jobs.told_id(r) for r in runs), "relay-aaa111", "relay-bbb222"]]
        assert box.said()[0].startswith(reminders(*((r, f"{r['job']} has words") for r in runs)) + "\n\n[Yerk AI: besides what stands above, 2 of this room's workers")
    played(tmp_path, monkeypatch, play)


# over a restart
def test_four_that_wait_over_a_restart_are_told_together_once_and_one_that_ended_meanwhile_with_them(tmp_path, monkeypatch):
    """The restart comes while they wait. At the next start the room is idle before the first of them is back in line: none goes ahead of the others, and a
    worker that ended while the daemon was down is told with them."""
    async def before(y, box):
        room = y.rooms[ROOM]
        room.idle_reason = lambda *a, **k: "a turn was running"
        four(y)
        await tell(y, *(w for w, *_ in FOUR))

    async def after(y, box):
        worker(y, "eee555", 30, "eee555 is built\n")
        monkeypatch.setattr(y.workers.launcher, "running", lambda: set())
        await y.workers.reattach()
        assert not y.workers.filling
        rows, inbound = await over(y, *(w for w, *_ in FOUR), "eee555")
        assert ids_of(y) == [[f"relay-{w}" for w, *_ in FOUR] + ["relay-eee555"]] and box.said() == [one(*FOUR, ("eee555", "eee555 is built", 3))]
        assert {r["relay"] for r in rows} == {"relayed"} and {i["attempts"] for i in inbound} == {1}
    played(tmp_path, monkeypatch, before, after)


@pytest.mark.parametrize("how", ["stop", "crash"])
def test_a_restart_in_the_middle_of_their_turn_tells_the_same_four_together_once_more_and_never_a_third_time(tmp_path, monkeypatch, how):
    """Their turn was cut. The next start tells the same four in one turn, what was cut said once under them, and one that ended since is not with them: a stop
    counts no try, a crash does, and a second crash ends all four."""
    async def before(y, box):
        with working(y):
            four(y)
            (y.state / "workers" / "aaa111" / "REPORT.md").write_text(f"HANG\n{text_of('aaa111')}\n")
            await tell(y, *(w for w, *_ in FOUR))
        room = y.rooms[ROOM]
        await seen(lambda: room.reading and [m.id for m in room.inflight] == [f"relay-{w}" for w, *_ in FOUR] and len(box.said()) == 1)
        assert [(y.ledger.worker_get(w)["relay"], y.ledger.worker_get(w)["relay_note"]) for w, *_ in FOUR] == [("sent", f"inbound relay-{w}") for w, *_ in FOUR]
        (y.state / "workers" / "aaa111" / "REPORT.md").write_text(f"{text_of('aaa111')}\n")
        await (box.stop(y) if how == "stop" else asyncio.to_thread(crash, room))
        y.ledger.worker_set("aaa111", result="aaa111 is built")
        assert [(r["attempts"], bool(r["cut_turn"])) for r in (y.ledger.inbound_get(f"relay-{w}") for w, *_ in FOUR)] == [
            (0, True) if how == "stop" else (1, False)] * 4

    async def after(y, box):
        monkeypatch.setattr(y.workers.launcher, "running", lambda: set())
        y.rooms[ROOM].handover_at = 0.65                              # its cut turn goes first (cut_first)
        worker(y, "eee555", 30, "eee555 is built\n")
        await y.workers.reattach()
        await quiet(y)
        again, last = (cut_said(x) for x in box.said()[1:])
        assert again == one(*FOUR, again="\n" + (cut_line() if how == "stop" else words.RELAY_AGAIN))
        assert "[worker eee555 finished]" in last and ids_of(y)[-2:] == [[f"relay-{w}" for w, *_ in FOUR], ["relay-eee555"]]
        rows, inbound = await over(y, *(w for w, *_ in FOUR))
        assert {r["relay"] for r in rows} == {"relayed"} and len({i["reply_ids"] for i in inbound}) == 1
        for w, *_ in FOUR:                                            # both of their turns cut by a crash: the next start says so and tells none again
            y.ledger.inbound_set(f"relay-{w}", state="running", attempts=2, reply_ids=None, turn_id=None)
            y.ledger._update("deliveries", "inbound", ",".join(f"relay-{x}" for x, *_ in FOUR), {"inbound": ""})
        monkeypatch.setattr(y.ledger, "delivered_for", lambda mid: [])
        await y.workers.reattach()
        assert {y.ledger.worker_get(w)["relay_note"] for w, *_ in FOUR} == {words.RELAY_CUT_TWICE} and len(box.said()) == 3
    played(tmp_path, monkeypatch, before, after)


def test_a_stop_between_their_joining_and_their_turn_leaves_all_four_to_be_told_together_at_the_next_start(tmp_path, monkeypatch):
    """Joined and handed to the room, and the daemon is gone before a word of it was written: no row was closed for it, nothing was cut, and the next start tells all
    four in one turn, each once, with no line on a restart."""
    async def before(y, box):
        handed = []
        y.rooms[ROOM].submit = handed.append                         # the room takes it and never comes to it
        with working(y):
            four(y)
            await tell(y, *(w for w, *_ in FOUR))
        [msg] = handed
        assert [m.id for m in (msg, *msg.along)] == [f"relay-{w}" for w, *_ in FOUR] and y.workers.waiting[ROOM] == []
        assert {(i["state"], i["attempts"], i["cut_turn"]) for i in (y.ledger.inbound_get(f"relay-{w}") for w, *_ in FOUR)} == {("received", 0, None)}

    async def after(y, box):
        monkeypatch.setattr(y.workers.launcher, "running", lambda: set())
        await y.workers.reattach()
        rows, inbound = await over(y, *(w for w, *_ in FOUR))
        assert box.said() == [one(*FOUR)] and [r["relay"] for r in rows] == ["relayed"] * 4 and {i["attempts"] for i in inbound} == {1}
    played(tmp_path, monkeypatch, before, after)


def test_a_crash_after_their_reply_was_posted_tells_none_again_and_closes_each_with_that_reply(tmp_path, monkeypatch):
    """The reply was in the room, and one of the four had its end on record as the daemon died: the three others are found told by that reply."""
    async def before(y, box):
        with working(y):
            four(y)
            await tell(y, *(w for w, *_ in FOUR))
        await over(y, *(w for w, *_ in FOUR))
        for w, *_ in FOUR[1:]:
            y.ledger.worker_set(w, relay="sent", relay_note=f"inbound relay-{w}")
            y.ledger.inbound_set(f"relay-{w}", state="running", reply_ids=None, answered=None)

    async def after(y, box):
        monkeypatch.setattr(y.workers.launcher, "running", lambda: set())
        await y.workers.reattach()
        rows, inbound = await over(y, *(w for w, *_ in FOUR))
        [ids] = {i["reply_ids"] for i in inbound}
        assert ids and {i["state"] for i in inbound} == {"answered"} and {r["relay"] for r in rows} == {"relayed"} and len(box.said()) == 1
        assert all(r["relay_note"].endswith(f"message(s) {ids}") for r in rows) and not y.workers.waiting.get(ROOM)
    played(tmp_path, monkeypatch, before, after)


def test_a_copy_of_the_session_is_waited_for_and_each_of_them_says_so_in_its_row(tmp_path, monkeypatch):
    async def play(y, box):
        room = y.rooms[ROOM]
        room.copy_first_at, room.copy_first = 0.5, lambda mid, now=None: "a copy of the session"
        for i, w in enumerate(("aaa111", "bbb222")):
            worker(y, w, 1000 - i, f"{w} is done\n")
            y.ledger.inbound_add(f"relay-{w}", ROOM, "worker", "yerk", 9)
        with working(y):
            await tell(y, "aaa111", "bbb222")
        for w in ("aaa111", "bbb222"):
            y.ledger.worker_set(w, relay="sent")
        y.workers.pump(ROOM)
        assert [(r["relay"], r["relay_note"]) for r in map(y.ledger.worker_get, ("aaa111", "bbb222"))] == [
            ("waiting", f"inbound relay-{w}, waiting: a copy of the session") for w in ("aaa111", "bbb222")]
        room.copy_first = lambda mid, now=None: ""
        y.workers.pump(ROOM)
        await over(y, "aaa111", "bbb222")
        assert ids_of(y) == [["relay-aaa111", "relay-bbb222"]]
    played(tmp_path, monkeypatch, play)


# a worker stopped in its line never ran
def test_a_worker_stopped_in_its_line_is_told_everywhere_as_one_that_never_ran(tmp_path, monkeypatch, capsys):
    """Forty minutes in line, no unit ever made for it: the room, its card, `worker list` and the ledger say it never ran, and count no minute of the wait
    against its cap. The row reads the same after a restart."""
    async def play(y, box):
        now = time.time()
        with working(y):
            worker(y, "aaa111", 0, None, said="", started=now - 2400, cap=2700.0, queued=now - 2400, waiting=1)
            (y.state / "workers" / "aaa111" / "exit.json").unlink()
            (y.state / "workers" / "aaa111" / "stdout.jsonl").unlink()
            y.workers.live["aaa111"] = y.ledger.worker_get("aaa111")
            assert (await y.workers.stop("aaa111"))["ok"]
        [row], _ = await over(y, "aaa111")
        assert (row["exit"], row["exit_detail"]) == ("stopped", "stopped while waiting, it never ran")
        assert box.said()[0].startswith("[worker aaa111 finished] stopped while waiting, it never ran\n")
        [card] = [m.content for ch in box.chans.values() for m in ch.sent if "worker stopped" in (m.content or "")]
        assert card.splitlines() == [f"{words.NOT_DONE} worker stopped while waiting", "-# it never ran", "-# no report: `yerk worker report aaa111`"]
        [listed] = workers.listing(y.ledger)
        assert (listed["state"], listed["elapsed"]) == ("stopped while waiting, it never ran", "0m 00s")
        monkeypatch.setenv("YERK_STATE", str(y.state))
        assert cli.main(["worker", "list"]) == 0 and "aaa111 stopped while waiting, it never ran in " in capsys.readouterr().out
        end = workers.ending(row, {}, row["exit"], row["exit_detail"], row["finished"], row["result"])
        assert workers.relay_text(row, end, 1500).splitlines()[0] == "[worker aaa111 finished] stopped while waiting, it never ran"
    played(tmp_path, monkeypatch, play)


def test_a_worker_stopped_once_its_unit_ran_is_told_with_its_minutes_as_before(tmp_path, monkeypatch):
    async def play(y, box):
        with working(y):
            worker(y, "aaa111", 0, "half of it\n", ran=3, stop_requested=time.time())
            await tell(y, "aaa111")
        [row], _ = await over(y, "aaa111")
        assert row["exit"] == "stopped" and box.said()[0].startswith("[worker aaa111 finished] stopped by the owner, 3 min of 15\n")
    played(tmp_path, monkeypatch, play)


# with no report file, the last message is the report
CASES = {
    "said": ("The kettle is on the third shelf.\nIt needs a new lid.", "last message: The kettle is on the third shelf.",
             f"{LAST}, all of it:\nThe kettle is on the third shelf.\nIt needs a new lid."),
    "over": ("The count\n" + "a line of the answer, long enough to fill it\n" * 60, "last message: The count", f"{LAST} begins:\nThe count\na line of the answer"),
    "token": (f"The key is {MADE_UP_KEY} and it works.", "last message: The key is [anthropic-key withheld] and it works.",
              f"{LAST}, all of it:\nThe key is [anthropic-key withheld] and it works."),
    "empty": ("", "no report file", "the report, all of it:\n(no report file)"),
}


@pytest.mark.parametrize("case", CASES)
def test_with_no_report_file_the_last_message_is_the_report_wherever_one_is_read(tmp_path, monkeypatch, capsys, case):
    """A worker that wrote no REPORT.md and answered in its last message: the room, its card, the ledger and `yerk worker report` give that as its report
    and call it its last message, held to the same limit; a key's shape in it is withheld; and one that said nothing has no report."""
    said, result, body = CASES[case]

    async def play(y, box):
        with working(y):
            worker(y, "aaa111", 60, None, said=said)
            await tell(y, "aaa111")
        [row], _ = await over(y, "aaa111")
        text, none = box.said()[0], case == "empty"
        line = saved("aaa111").replace("report saved", "no report") if none else saved("aaa111")
        assert row["result"] == result and len(text) <= 1500 and body in text and f'ending with the line "{line}"' in text
        assert text.startswith(f"[worker aaa111 finished] {'finished, no report' if none else 'finished clean'}, 3 min of 15\n")
        assert ("\n...\n[tell the room" in text and "the rest is in the report" in text) == (case == "over")
        got = workers.report(y.ledger, "aaa111")
        assert got["first_line"] == ("" if none else result.removeprefix("last message: "))
        assert got["report"] == (row["report"] if none else "its last message (it wrote no report file)") and not got["trimmed"]
        assert got["text"] == (said.strip().replace(MADE_UP_KEY, "[anthropic-key withheld]"))
        monkeypatch.setenv("YERK_STATE", str(y.state))
        assert cli.main(["worker", "report", "aaa111"]) == 0
        out = capsys.readouterr().out
        assert ("report: its last message (it wrote no report file)\n" in out) != none and got["text"] in out
        [card] = [m.content for ch in box.chans.values() for m in ch.sent if "worker finished" in (m.content or "")]
        assert ("last message: " in card) != none and MADE_UP_KEY not in "\n".join([text, out, card, str(row["result"]), *posted(box)])
    played(tmp_path, monkeypatch, play)


def test_a_report_file_that_stands_is_the_report_whatever_the_last_message_says(tmp_path, monkeypatch):
    async def play(y, box):
        with working(y):
            worker(y, "aaa111", 60, "The report's own line\n", said="Done, see the report.")
            worker(y, "bbb222", 50, "", said="It wrote an empty file, and this.")
            await tell(y, "aaa111", "bbb222")
        rows, _ = await over(y, "aaa111", "bbb222")
        assert [r["result"] for r in rows] == ["The report's own line", "last message: It wrote an empty file, and this."]
        assert "Done, see the report." not in box.said()[0] and f"{LAST}, all of it:\nIt wrote an empty file, and this." in box.said()[0]
        assert [workers.report(y.ledger, w)["text"] for w in ("aaa111", "bbb222")] == ["The report's own line\n", "It wrote an empty file, and this."]
        assert workers.report(y.ledger, "aaa111")["report"] == rows[0]["report"]
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("error, said", [(True, "You have hit your limit, resets at 3"), (False, words.NO_REPLY)])
def test_an_errors_words_and_no_reply_are_no_report(tmp_path, monkeypatch, error, said):
    """An error's text is Claude Code's own, and may speak of the account; NO_REPLY says there is nothing to tell."""
    async def play(y, box):
        worker(y, "aaa111", 60, None, said=said, error=error)
        row = y.ledger.worker_get("aaa111")
        assert workers.last_words(row) == "" and workers.ending(row, {}, "died" if error else "done", "")["result"] == ("" if error else "no report file")
        y.ledger.worker_set("aaa111", finished=1.0)
        assert workers.report(y.ledger, "aaa111")["text"] == ""
    played(tmp_path, monkeypatch, play)


def test_a_running_workers_last_message_is_not_read_as_its_report_yet(tmp_path, monkeypatch):
    """The stream of a worker that goes on after an answer holds a result that is not its last."""
    async def play(y, box):
        worker(y, "aaa111", 60, None, said="not the end")
        got = workers.report(y.ledger, "aaa111")
        assert got["state"] == "running" and got["text"] == "" and got["report"] == str(y.state / "workers" / "aaa111" / "REPORT.md")
    played(tmp_path, monkeypatch, play)


def test_a_very_long_last_message_is_held_before_it_is_masked_and_says_so():
    assert workers.shown("word " * 100) == "word " * 100
    kept = workers.shown("word " * 50000)
    assert kept.endswith("word\n...") and len(kept) <= workers.LAST_MOST + 4


# what matches an ability reads what somebody typed
def test_yerk_ais_own_line_under_a_report_names_no_ability_and_a_persons_question_does(tmp_path, monkeypatch):
    """"in your own voice" stands under every report, and `voice` is an ability; so is a plug-in's named by a word of that line. Neither is added to the turn
    that hears of a worker, nor to one that hears a reminder; what somebody asks still is, folded in under Yerk AI's own line too."""
    real = abilities.manifest
    tab = {**real(None), "outcome": {**real(None)["worker-addons"], "what": "A made-up plug-in's ability.", "asked_as": ["outcome"]}}
    monkeypatch.setattr(abilities, "manifest", lambda state=None: tab)

    async def play(y, box):
        room, got = y.rooms[ROOM], {}

        def hook(prompt):
            return y.recall_for(ROOM, prompt)[0]
        with working(y):
            worker(y, "aaa111", 60, "The voice memo is cut\n")
            await tell(y, "aaa111")
            [msg] = y.workers.waiting[ROOM]
        await over(y, "aaa111")
        prompt = box.said()[0]
        assert "in your own voice" in prompt and "the outcome" in prompt and abilities.asked(prompt, y.memory)
        with room.lock:
            room.inflight = [Inbound("relay-aaa111", "yerk", msg.text)]
        got["relay"] = [e["key"] for e in hook(prompt)]
        with room.lock:
            room.inflight = [Inbound("1", "owner", "[a reply to the voice room]\ncan you make a phone call, and what was the outcome?")]
        got["asked"] = [e["key"] for e in hook(f"{words.FOLDED.format(who='the owner', n=3)}\n\n{room.inflight[0].text}")]
        with room.lock:
            room.inflight = [Inbound("relay-aaa111", "yerk", msg.text), Inbound("2", "owner", "a phone call?")]
        got["both"] = [e["key"] for e in hook(f"{prompt}\na phone call?")]
        with room.lock:
            room.inflight = []
        assert "voice" not in got["relay"] and "outcome" not in got["relay"]
        assert {"voice", "outcome"} <= set(got["asked"]) and "voice" in got["both"] and "outcome" not in got["both"]
        assert "voice" in [e["key"] for e in hook("can you do voice?")]                                # a text of no message of the room's: as typed
    played(tmp_path, monkeypatch, play)


def test_the_hook_adds_no_ability_to_the_turn_that_hears_a_report(tmp_path, monkeypatch):
    """The whole hook, as Claude Code asks it for the prompt the room wrote: nothing of the manifest beside a report, and its answer beside a person's question."""
    async def play(y, box):
        room = y.rooms[ROOM]
        with working(y):
            worker(y, "aaa111", 60, "All three are in\n")
            await tell(y, "aaa111")
            [msg] = y.workers.waiting[ROOM]
        await over(y, "aaa111")
        asked = {}
        for sender, text in (("yerk", msg.text), ("owner", "can you do voice?")):
            with room.lock:
                room.inflight = [Inbound("m1", sender, text)]
            out = await asyncio.to_thread(hooks.user_prompt_submit, {"session_id": room.rp.session_id, "prompt": text}, y.state, y.room_confs,
                                          lambda r, p: (sender, None), y.budgets, None, y.recall_for, ROOM)
            asked[sender] = out["hookSpecificOutput"]["additionalContext"]
        with room.lock:
            room.inflight = []
        voice = abilities.brief("voice", abilities.manifest(None)["voice"], abilities.manifest(None), y.memory)
        assert voice[:60] not in asked["yerk"] and voice[:60] in asked["owner"]
    played(tmp_path, monkeypatch, play)


def test_a_reply_with_no_limit_is_never_cut_and_carries_the_lines_it_lacks():
    long = "First sentence here. " * 400
    assert fit(long, 0, [saved("aaa111"), saved("bbb222")]) == f"{long}\n{saved('aaa111')}\n{saved('bbb222')}"
    assert fit(f"Built. {saved('aaa111')}", 0, [saved("aaa111")]) == f"Built. {saved('aaa111')}"


def test_the_lines_over_and_under_them_are_whole_at_their_widest_and_name_no_person():
    assert words.REPORTS.format(n=12) == above(12)
    assert words.REPORTS_ASK.format(under=words.under(4500), saved=f'"{saved("aaa111")}"') == ask(4500, saved("aaa111"))
    assert words.REPORTS_ASK.format(under="", saved="x").startswith("[tell the room what came of each in ONE reply, in your own voice, what matters most first")
    m = [Inbound(f"relay-{w}", "yerk", "alone", cap=1500, must=saved(w), made=OWNER_AUDIENCE, due=i, report=head(*t)) for i, (w, *t) in enumerate(
        (t[0], t[0], t[1], t[2]) for t in FOUR[:2])]
    workers.reports_turn(m)
    assert m[0].along == (m[1],) and "\n".join(x.text for x in m) == one(*FOUR[:2]) and [x.cap for x in m] == [3000, 3000]
    assert SimpleNamespace(**vars(m[1])).must == saved("bbb222")
