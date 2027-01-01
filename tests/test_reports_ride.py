"""Checks that a worker's report that waits goes along with the next turn its room starts by itself. The reports that wait went in one turn
together, and that turn still stood behind a reminder's, and behind what a long turn had left, in a room where each of those is an hour. Now they
go in it: what stands at the front of the line is chosen and worded as it was, and under it come the reports, the one that ended first on top,
with one ask of theirs and each one's own line in the one reply. None is lost, told twice, or told where the room now answers somebody else, over
a restart too, whose three walks put a line back in pieces; and a line with no report in it is as it was, to the letter. Played on the daemon with
the stand-in Discord and the stand-in Claude Code (tests/test_restart_at_once.py's box), as tests/test_reports_together.py is. Rooms, workers,
jobs and texts are made up."""
import asyncio
import time
from types import SimpleNamespace

import pytest
from test_go_on_together import alone, several
from test_line_together import LIMIT, ids_of, one as reminders, played, quiet, text, waits, working
from test_reports_together import answers, ask as together_ask, head, one as together, over, posted, saved, tell, worker
from test_restart_at_once import ROOM, crash, cut_line, seen
from test_restart_leftovers import cut_said

from yerk_ai import jobs, words, workers
from yerk_ai.config import OWNER_AUDIENCE, audience
from yerk_ai.engine import RoomProcess
from yerk_ai.room import GO_ON, REPAIR, Inbound, OtherAudience, fit, go_on

TWO = [("aaa111", "aaa111 is built", 3), ("bbb222", "bbb222 is built", 3)]
RELAYS = ["relay-aaa111", "relay-bbb222"]
OTHERS = "0123456789abcdef"                               # who a room answered before, or answers since


def above(n):
    """Yerk AI's own line between what the turn is for and the reports that go along, whole."""
    return (f"[Yerk AI: besides what stands above, {n} of this room's workers ended while it was working, and this turn tells you of that too. Read it "
            "before you begin: it can matter more than what stands above, or change it. Each report is under its worker's name, the one that ended first "
            "on top, and a later one can change what an earlier one means.]")


def ask(cap, *lines):
    """The one ask under them, whole: the whole reply's limit, each one's own line, and what NO_REPLY above it is for."""
    limit, each = f", under {cap:,} characters in all" if cap else "", ", ".join(f'"{x}"' for x in lines)
    return (f"[tell the room what came of each worker in the same ONE reply as the rest, in your own voice{limit}, what matters most first, and under what "
            f"you say of a worker its own line, word for word: {each}; no file path and no exit code; where a report only begins above, the rest is in it; "
            "do not paste them. Where something above the reports asks for exactly NO_REPLY, it means its own work alone: with nothing left or nothing to "
            "say there, reply with what came of the workers. Answer with exactly NO_REPLY only when no report here holds anything for the room either.]")


def along(front, *told, cap=None, again=""):
    """The one line such a turn goes to Claude Code in: what it is for, as it is told with no report there, then each report (worker, text, minutes)."""
    limit = 1500 + 1500 * min(len(told), 3) if cap is None else cap
    return "\n\n".join([front, above(len(told)), *(head(*t) for t in told), ask(limit, *(saved(t[0]) for t in told))]) + again


def two(y):
    """Two workers of the room that ended, aaa111 first."""
    for (wid, said, ran), ago in zip(TWO, (600, 300)):
        worker(y, wid, ago, f"{said}\n", ran=ran)


async def left(y, *agos, late=True, made=OWNER_AUDIENCE):
    """What the long turns that ended `agos` seconds ago left, their rows as those turns wrote them (`late`: each had itself gone on), in line."""
    at = [time.time() - ago for ago in agos]
    mids = [f"{GO_ON}-{int(t):012x}" for t in at]
    for mid, t in zip(mids, at):
        assert y.ledger.inbound_add(mid, ROOM, GO_ON, "yerk", 9, audience=made)
        y.ledger.inbound_set(mid, received=t, **({"note": "left by a turn that itself went on"} if late else {}))
    await y.workers.go_on_left(late=False)
    await y.workers.go_on_left()
    return mids, at


def broken(y, tmp, name="pull", ago=900, **row):
    """A job of the room's that failed `ago` seconds ago, its room asked to see to it: the ask's id, and its words."""
    at = time.time() - ago
    rid = y.ledger.job_run_add(**{**dict(job=name, kind="script", room=ROOM, planned=at, fired=at, ended=at + 1, exit="exit 3", result="exit 3", delivery="alert",
                                         folder=str(tmp / name), made=OWNER_AUDIENCE, generation="g1", note="exit 3"), **row})
    msg = y.jobs.ask_of(y.ledger.job_run_get(rid), None, mid := f"{REPAIR}-{rid}")
    said = msg.text
    y.ledger.inbound_add(mid, ROOM, REPAIR, "yerk", len(said))
    y.jobs.ask([(ROOM, msg)])
    return mid, said


async def front(y, tmp, kind):
    """What a turn of the room's own is for, in its line: (the ids of its messages, its words as it is told with no report there, its reply's limit)."""
    if kind in ("reminder", "finding", "three"):
        names = {"reminder": ["water"], "finding": ["watch-mail"], "three": ["old", "watch-mid", "new"]}[kind]
        runs = [waits(y, tmp, n, f"{n} has words", 9000 - 1000 * i) for i, n in enumerate(names)]
        for r in runs:
            y.jobs.tell(r)
        told = [(r, f"{r['job']} has words") for r in runs]
        return [jobs.told_id(r) for r in runs], reminders(*told) if len(told) > 1 else text(*told[0], LIMIT), 1500
    if kind == "failed job":
        mid, said = broken(y, tmp)
        return [mid], said, 1500
    if kind in ("a hand's answer", "a transcripts run's end"):
        mid, said, held = {"a hand's answer": ("ask-1.t", "[your ask to the other one at 12:00 follows]\n[the other one answered: it is done]", words.HAND_HELD),
                           "a transcripts run's end": ("transcripts-1", "[transcripts of a channel finished] 3 of 3 videos have a file", words.TRANSCRIPTS_HELD)}[kind]
        y.ledger.inbound_add(mid, ROOM, mid.partition("-")[0], "yerk", 9)
        y.workers.ask(ROOM, Inbound(mid, "yerk", said, cap=1500, alone=True, made=OWNER_AUDIENCE, held=held))
        return [mid], said, 1500
    mids, ends = await left(y, *((4000,) if kind == "one left it" else (9000, 6000, 4000)))
    return mids, alone(ends[0]) if len(ends) == 1 else several(ends), 1500


FRONTS = ["reminder", "three", "finding", "failed job", "one left it", "three left it", "a hand's answer", "a transcripts run's end"]


# what goes along, and how it is told
@pytest.mark.parametrize("kind", FRONTS)
def test_two_workers_reports_go_along_under_the_turn_that_stood_ahead_of_them_and_every_row_ends_with_its_one_reply(tmp_path, monkeypatch, kind):
    """One turn: the front's own words to the letter, then both, the one that ended first on top though it was told last. One reply, each report's own line
    in it; every row closed by it, what several long turns left and said nothing of by themselves among them."""
    async def play(y, box):
        with working(y):
            mids, said, cap = await front(y, tmp_path, kind)
            two(y)
            await tell(y, "bbb222", "aaa111")
            assert {y.ledger.worker_get(w)["relay"] for w, *_ in TWO} == {"waiting"}
        rows, _ = await over(y, "aaa111", "bbb222")
        assert box.said() == [along(said, *TWO, cap=cap + 3000)] and ids_of(y) == [[*mids, *RELAYS]]
        inbound = [y.ledger.inbound_get(m) for m in (*mids, *RELAYS)]
        [ids] = {i["reply_ids"] for i in inbound}
        assert ids and {i["state"] for i in inbound} == {"answered"} and len({i["turn_id"] for i in inbound}) == 1 and {i["attempts"] for i in inbound} == {1}
        assert [(r["relay"], r["relay_note"]) for r in rows] == [("relayed", f"inbound relay-{w}, answered, message(s) {ids}") for w, *_ in TWO]
        runs = [y.ledger.job_run_get(int(m.partition("-")[2])) for m in mids if m.startswith(("note-", "watch-"))]
        assert [(r["delivery"], r["message_ids"]) for r in runs] == [("delivered", ids)] * len(runs)
        assert not y.workers.waiting[ROOM] and not y.workers.asked and not y.rooms[ROOM].pending
    played(tmp_path, monkeypatch, play)


def test_one_report_alone_goes_along_too_in_the_same_words(tmp_path, monkeypatch):
    async def play(y, box):
        with working(y):
            mids, said, _ = await front(y, tmp_path, "reminder")
            worker(y, "aaa111", 60, "aaa111 is built\n")
            await tell(y, "aaa111")
        await over(y, "aaa111")
        assert box.said() == [along(said, TWO[0])] and ids_of(y) == [[*mids, "relay-aaa111"]]
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("kind", ["reminder", "three", "one left it", "three left it"])
def test_with_no_report_waiting_each_turn_reads_and_comes_as_it_did(tmp_path, monkeypatch, kind):
    """To the letter: no line on workers, no limit but its own, and the line in the same order with the same turns. The report told before it changed nothing."""
    async def play(y, box):
        worker(y, "aaa111", 60, "aaa111 is built\n")
        await tell(y, "aaa111")
        await over(y, "aaa111")
        with working(y):
            mids, said, _ = await front(y, tmp_path, kind)
            last = waits(y, tmp_path, "last", "last has words", 10)
            if kind not in ("reminder", "three"):
                y.jobs.tell(last)
        await quiet(y)
        rest = [] if kind in ("reminder", "three") else [text(last, "last has words", LIMIT)]
        assert box.said()[1:] == [said, *rest] and ids_of(y)[1:] == [mids, *([jobs.told_id(last)] for _ in rest)]
        assert "worker" not in "".join(box.said()[1:])
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("line, heard", [
    ("one old two", ["one two", "old"]), ("one old left", ["one", "old", "left"]), ("old one left two", ["old one two", "left"]),
    ("one two old new", ["one two", "old new"]), ("job one old", ["job", "one", "old"]), ("old job one", ["old one", "job"])])
def test_a_report_that_waits_never_changes_what_comes_next(tmp_path, monkeypatch, line, heard):
    """At the front of the line the reports go by themselves as they did, a reminder behind them staying where it is; further back they bring nothing forward
    and hold nothing back: what stands ahead of them, and after them, comes in the order it stood in."""
    async def play(y, box):
        ids = {"one": "relay-aaa111", "two": "relay-bbb222", "job": "relay-ccc333"}
        with working(y):
            two(y)
            worker(y, "ccc333", 200, "ccc333 is done\n", said="Rain by noon.", job="rain")
            y.ledger.job_run_add(job="rain", kind="agent", room=ROOM, planned=1.0, fired=1.0, worker="ccc333", deliver="announce",
                                 made=audience(ROOM, y.rooms[ROOM].conf), generation="g1")
            for n, what in enumerate(line.split()):
                if what in ids:
                    await tell(y, ids[what].removeprefix("relay-"))
                elif what == "left":
                    ids[what] = f"{GO_ON}-{n:012x}"
                    y.ledger.inbound_add(ids[what], ROOM, GO_ON, "yerk", 9, audience=OWNER_AUDIENCE)
                    y.workers.ask(ROOM, Inbound(ids[what], "yerk", "on with it", alone=True, made=OWNER_AUDIENCE, held=words.GO_ON_HELD))
                else:
                    y.jobs.tell(run := waits(y, tmp_path, what, f"{what} has words", 9000 - n))
                    ids[what] = jobs.told_id(run)
                y.ledger.inbound_set(ids[what], received=time.time() - 500 + n)
        await quiet(y)
        assert ids_of(y) == [[ids[n] for n in turn.split()] for turn in heard]
    played(tmp_path, monkeypatch, play)


# what never goes along
@pytest.mark.parametrize("kind", ["reminder", "three left it"])
def test_two_of_four_started_for_somebody_else_are_not_in_that_turn_and_no_word_of_theirs_is_in_any(tmp_path, monkeypatch, kind):
    async def play(y, box):
        with working(y):
            mids, said, cap = await front(y, tmp_path, kind)
            for i, (w, made) in enumerate((("aaa111", None), ("ccc333", OTHERS), ("bbb222", None), ("ddd444", OTHERS))):
                worker(y, w, 1000 - i, f"{w} is {'for them alone' if made else 'built'}\n", made=made)
            await tell(y, "aaa111", "ccc333", "bbb222", "ddd444")
        await quiet(y)
        rows, _ = await over(y, "aaa111", "bbb222", "ccc333", "ddd444")
        assert box.said() == [along(said, *TWO, cap=cap + 3000), words.RELAY_HELD, words.RELAY_HELD]
        assert ids_of(y) == [[*mids, *RELAYS], ["relay-ccc333"], ["relay-ddd444"]] and [r["relay"] for r in rows] == ["relayed", "relayed", "held", "held"]
    played(tmp_path, monkeypatch, play)


def test_one_that_was_asked_for_the_owner_stays_out_once_the_room_answers_others(tmp_path, monkeypatch):
    """In line as the owner's, and who the room answers changes: a reminder set since is for the people there now, and the owner's report is not under it."""
    async def play(y, box):
        with working(y):
            worker(y, "aaa111", 1000, "the owner's own line\n")
            await tell(y, "aaa111")
            y.ledger.inbound_set("relay-aaa111", received=time.time())
            y.room_confs[ROOM].update(privacy="family", people=[31])
            y.jobs.tell(run := waits(y, tmp_path, "water", "the words", 60))
            y.workers.waiting[ROOM].reverse()
        await quiet(y)
        [row], _ = await over(y, "aaa111")
        assert ids_of(y) == [[jobs.told_id(run)], ["relay-aaa111"]] and "the owner's own line" not in "\n".join(box.said()) and row["relay"] == "held"
        assert "besides what stands above" not in "\n".join(box.said())
    played(tmp_path, monkeypatch, play)


def test_an_agent_jobs_result_is_under_no_turn_and_takes_no_report_under_it(tmp_path, monkeypatch):
    async def play(y, box):
        with working(y):
            mids, said, _ = await front(y, tmp_path, "reminder")
            for i, w in enumerate(("ccc333", "aaa111", "bbb222")):
                worker(y, w, 1000 - i, f"{w} is built\n", said="Rain by noon.", job="rain" if w == "ccc333" else None)
            y.ledger.job_run_add(job="rain", kind="agent", room=ROOM, planned=1.0, fired=1.0, worker="ccc333", deliver="announce",
                                 made=audience(ROOM, y.rooms[ROOM].conf), generation="g1")
            await tell(y, "ccc333", "aaa111")
        await quiet(y)
        with working(y):
            worker(y, "ddd444", 900, "ddd444 is done\n", said="Sun by two.", job="sun")
            y.ledger.job_run_add(job="sun", kind="agent", room=ROOM, planned=1.0, fired=1.0, worker="ddd444", deliver="announce",
                                 made=audience(ROOM, y.rooms[ROOM].conf), generation="g1")
            await tell(y, "ddd444", "bbb222")
        await quiet(y)
        assert ids_of(y) == [[*mids, "relay-aaa111"], ["relay-ccc333"], ["relay-ddd444"], ["relay-bbb222"]]
        assert box.said()[0] == along(said, TWO[0]) and [x.split("]")[0] for x in box.said()[1:3]] == ["[job rain finished", "[job sun finished"]
        assert not any("is built" in x for x in box.said()[1:3])
    played(tmp_path, monkeypatch, play)


def test_nothing_goes_along_under_a_line_told_in_a_reminders_place(tmp_path, monkeypatch):
    """Set for others, due in a room that answers the owner alone: its one line says to say nothing more, so the report is the turn after it."""
    async def play(y, box):
        with working(y):
            assert y.jobs.tell(run := waits(y, tmp_path, "theirs", "for them alone", 900, made=OTHERS))["held"]
            worker(y, "aaa111", 60, "aaa111 is built\n")
            await tell(y, "aaa111")
        await quiet(y)
        assert box.said()[0] == words.NOTE_HELD and ids_of(y) == [[jobs.told_id(run)], ["relay-aaa111"]]
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("kind", ["reminder", "three left it"])
def test_who_the_room_answers_changes_as_their_turn_starts_and_none_of_its_words_goes_out(tmp_path, monkeypatch, kind):
    """One line for the owner, then written into a session made for others: each is its own held line alone, and each row says so."""
    start = RoomProcess.start

    async def play(y, box):
        def changed(self, *a, **k):
            y.room_confs[ROOM].update(privacy="family", people=[31])
            return start(self, *a, **k)
        with working(y):
            mids, _, _ = await front(y, tmp_path, kind)
            two(y)
            await tell(y, "aaa111", "bbb222")
            monkeypatch.setattr(RoomProcess, "start", changed)
        rows, _ = await over(y, "aaa111", "bbb222")
        heard = "\n".join(box.said())
        assert "is built" not in heard and "has words" not in heard and "this goes on from" not in heard and "besides what" not in heard
        assert heard.count(words.RELAY_HELD) == 2 and heard.count(words.NOTE_HELD if kind == "reminder" else words.GO_ON_HELD) == len(mids)
        assert [r["relay"] for r in rows] == ["held"] * 2 and {y.ledger.inbound_get(m)["state"] for m in (*mids, *RELAYS)} == {"answered"}
        assert not y.rooms[ROOM].pending and not y.workers.asked
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("kind", ["reminder", "three left it"])
def test_who_the_room_answers_changes_as_their_reply_goes_out_and_none_of_it_is_posted(tmp_path, monkeypatch, kind):
    """The turn was the owner's and its reply is not posted: each of it runs again for who the room answers now, as its own held line, and no row is left open."""
    async def play(y, box):
        room = y.rooms[ROOM]
        real = room.channel.reply

        def reply(*a, **k):
            if not y.room_confs[ROOM].get("people"):
                y.room_confs[ROOM].update(privacy="family", people=[31])
                raise OtherAudience()
            return real(*a, **k)
        monkeypatch.setattr(room.channel, "reply", reply)
        with working(y):
            mids, _, _ = await front(y, tmp_path, kind)
            two(y)
            await tell(y, "aaa111", "bbb222")
        rows, _ = await over(y, "aaa111", "bbb222")
        first, *after = box.said()
        assert "is built" in first and not any("is built" in x or "has words" in x or "this goes on from" in x for x in after)
        assert sorted(x.split("\n\n")[-1] for x in after) == sorted([words.RELAY_HELD] * 2 + [words.NOTE_HELD if kind == "reminder" else words.GO_ON_HELD] * len(mids))
        assert not any("is built" in x for x in posted(box) if "echo: " in x) and [r["relay"] for r in rows] == ["held"] * 2
        assert {y.ledger.inbound_get(m)["state"] for m in (*mids, *RELAYS)} == {"answered"} and not room.pending and not y.workers.asked
    played(tmp_path, monkeypatch, play)


# the reply
@pytest.mark.parametrize("caps", [True, False])
@pytest.mark.parametrize("kind", ["reminder", "three left it"])
def test_each_reports_own_line_stands_in_a_reply_that_has_none_of_them(tmp_path, monkeypatch, kind, caps):
    """The room speaks of the front alone, or names one worker by its command: what is missing is put under it, with the caps off ([limits] uncapped) too."""
    answers(monkeypatch, "Watered. `yerk worker report aaa111` has the rest.")

    async def play(y, box):
        if not caps:
            y.workers.conf.relay_message = y.workers.conf.relay_reply = 0
        with working(y):
            mids, _, _ = await front(y, tmp_path, kind)
            two(y)
            await tell(y, "aaa111", "bbb222")
        rows, _ = await over(y, "aaa111", "bbb222")
        assert posted(box)[-1] == f"Watered. `yerk worker report aaa111` has the rest.\n{saved('bbb222')}" and ids_of(y) == [[*mids, *RELAYS]]
        assert (", under 4,500 characters in all, what matters" in box.said()[0]) == caps and ("in your own voice, what matters most first" in box.said()[0]) != caps
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("kind, own, cap", [("reminder", 1500, 4500), ("three", 1500, 4500), ("one left it", 1500, 4500), ("whole", 0, 0), ("one of them whole", 0, 0)])
def test_the_one_reply_may_be_as_long_as_both_may_and_one_that_goes_out_whole_has_no_limit(tmp_path, monkeypatch, kind, own, cap):
    """A reminder's 1,500 characters and two reports' 3,000. What goes on from a turn of the owner's has no limit, so neither has the reply with the reports'
    in it, and nothing of it is cut. Each keeps its own limit on it: what the turn leaves when it is asked to end is held to the front's, not to the sum."""
    long = "It went well, and here is one more word on it. " * 300
    answers(monkeypatch, long)

    async def play(y, box):
        room = y.rooms[ROOM]
        with working(y):
            if "whole" in kind:
                mids, ends = await left(y, *((4000,) if kind == "whole" else (6000, 4000)))
                y.workers.waiting[ROOM][-1].cap = 0
                said = alone(ends[0]) if kind == "whole" else several(ends)
            else:
                mids, said, _ = await front(y, tmp_path, kind)
            two(y)
            await tell(y, "aaa111", "bbb222")
        fitted, covered = [], []
        monkeypatch.setattr("yerk_ai.room.fit", lambda *a: (fitted.append((*a[1:], got := fit(*a))), got)[1])
        monkeypatch.setattr(room, "_rest", lambda c, q: covered.extend(c))
        await over(y, "aaa111", "bbb222")
        lines = [saved(w) for w, *_ in TWO]
        [(most, musts, reply)] = fitted
        assert box.said() == [along(said, *TWO, cap=cap)] and (most, [m for m in musts if m]) == (cap, lines)
        assert reply.endswith("\n".join(lines)) and (reply == "\n".join([long, *lines]) if not cap else cap - 100 < len(reply) <= cap)
        assert min(m.cap for m in covered) == own and [m.id for m in covered] == [*mids, *RELAYS]
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("kind", ["reminder", "three left it"])
def test_a_final_of_exactly_no_reply_is_quiet_for_all_of_them(tmp_path, monkeypatch, kind):
    answers(monkeypatch, words.NO_REPLY)

    async def play(y, box):
        with working(y):
            mids, _, _ = await front(y, tmp_path, kind)
            two(y)
            await tell(y, "aaa111", "bbb222")
        before = len(posted(box))
        rows, _ = await over(y, "aaa111", "bbb222")
        assert {(i["state"], i["note"], i["reply_ids"]) for i in map(y.ledger.inbound_get, (*mids, *RELAYS))} == {("answered", "silent", "")}
        assert [r["relay"] for r in rows] == ["relayed"] * 2 and not [x for x in posted(box)[before:] if "NO_REPLY" in x or "report saved" in x]
    played(tmp_path, monkeypatch, play)


# how many
def test_past_thirty_thousand_characters_of_reports_the_rest_waits_for_the_next_turn_its_row_open_till_then(tmp_path, monkeypatch):
    """Reports of 12,000 characters, whole (an install with no caps): two go along and the third does not, whatever the front holds itself. Nothing of it is
    in that turn, and its row is open until the next, which a second reminder began."""
    async def play(y, box):
        y.workers.conf.relay_message = y.workers.conf.relay_reply = 0
        told = {w: f"{w} is built\n{'x' * 12000}{w}" for w in ("aaa111", "bbb222", "ccc333")}
        state = []
        with working(y):
            first = waits(y, tmp_path, "first", "y" * 9000, 900)
            y.jobs.tell(first)
            for i, (w, t) in enumerate(told.items()):
                worker(y, w, 1000 - i, t)
            await tell(y, *told)
            done = y.workers.waiting[ROOM][0].then
            y.workers.waiting[ROOM][0].then = lambda *a: (state.append(y.ledger.inbound_get("relay-ccc333")["state"]), done(*a))
        await over(y, "aaa111", "bbb222")
        y.jobs.tell(second := waits(y, tmp_path, "second", "second has words", 5))
        await quiet(y)
        assert ids_of(y)[0] == [jobs.told_id(first), *RELAYS] and state == ["received"] and "ccc333" not in box.said()[0]
        assert told["aaa111"] in box.said()[0] and told["bbb222"] in box.said()[0] and told["ccc333"] in "".join(box.said()[1:])
        assert sorted(x for t in ids_of(y)[1:] for x in t) == sorted(["relay-ccc333", jobs.told_id(second)])
        assert y.ledger.worker_get("ccc333")["relay"] == "relayed"
    played(tmp_path, monkeypatch, play)


def test_one_longer_than_that_by_itself_goes_along_whole(tmp_path, monkeypatch):
    """Else it would stand behind every other turn for good."""
    async def play(y, box):
        y.workers.conf.relay_message = y.workers.conf.relay_reply = 0
        with working(y):
            mids, _, _ = await front(y, tmp_path, "reminder")
            worker(y, "aaa111", 900, big := f"aaa111 is built\n{'x' * workers.TOGETHER_MOST}")
            worker(y, "bbb222", 800, "bbb222 is built\n")
            await tell(y, "aaa111", "bbb222")
        await quiet(y)
        assert ids_of(y) == [[*mids, "relay-aaa111"], ["relay-bbb222"]] and big in box.said()[0]
    played(tmp_path, monkeypatch, play)


# over a restart
async def walks(y, monkeypatch, *steps):
    """A start's three walks, in the order yerkd takes them (Yerkd.run_discord)."""
    monkeypatch.setattr(y.workers.launcher, "running", lambda: set())
    for walk in (y.workers.reattach, y.jobs.reattach, y.workers.go_on_left):
        await walk()
        for step in steps:
            step()


@pytest.mark.parametrize("kind", ["reminder", "three", "finding", "failed job", "one left it", "three left it"])
def test_a_restart_while_they_wait_changes_nothing_they_go_in_one_turn_as_they_would_have(tmp_path, monkeypatch, kind):
    """The reports are back in line first, in a room that is idle by then, and what they wait under comes back in a later walk: none of them goes ahead of
    it, with the pump looking at the room between two walks."""
    kept = {}

    async def before(y, box):
        y.rooms[ROOM].idle_reason = lambda *a, **k: "a turn was running"
        kept["front"] = await front(y, tmp_path, kind)
        two(y)
        await tell(y, "aaa111", "bbb222")
        if kind != "one left it" and kind != "three left it":
            return
        for m in kept["front"][0]:                                   # each came before the reports did, as the turn that left it had ended by then
            assert y.ledger.inbound_get(m)["received"] < y.ledger.inbound_get(RELAYS[0])["received"]

    async def after(y, box):
        mids, said, cap = kept["front"]
        worker(y, "eee555", 30, "eee555 is built\n")                 # one that ended while yerkd was down is told with them
        began = []
        await walks(y, monkeypatch, lambda: (y.workers.pump(ROOM), began.append(y.rooms[ROOM].busy or bool(ids_of(y)))))
        await over(y, "aaa111", "bbb222", "eee555")
        await quiet(y)
        assert ids_of(y) == [[*mids, *RELAYS, "relay-eee555"]] and box.said() == [along(said, *TWO, ("eee555", "eee555 is built", 3), cap=cap + 4500)]
        assert began == ([False, True, True] if "left" not in kind else [False, False, True]) and not y.workers.walking
        assert {y.ledger.inbound_get(m)["attempts"] for m in (*mids, *RELAYS)} == {1}
    played(tmp_path, monkeypatch, before, after)


def test_after_a_restart_the_reports_wait_for_nothing_that_came_after_them(tmp_path, monkeypatch):
    """Ahead of the reminder before the stop, and ahead of it after: they go at once, as they did."""
    runs = []

    async def before(y, box):
        y.rooms[ROOM].idle_reason = lambda *a, **k: "a turn was running"
        two(y)
        await tell(y, "aaa111", "bbb222")
        y.jobs.tell(waits(y, tmp_path, "water", "the words", 900))
        runs.extend(y.ledger.job_runs(job="water"))

    async def after(y, box):
        monkeypatch.setattr(y.workers.launcher, "running", lambda: set())
        await y.workers.reattach()
        assert y.workers.asked.get(ROOM, "") == ",".join(RELAYS) or ids_of(y) == [RELAYS]
        await y.jobs.reattach()
        await y.workers.go_on_left()
        await quiet(y)
        assert ids_of(y) == [RELAYS, [jobs.told_id(runs[0])]] and box.said() == [together(*TWO), text(runs[0], "the words", LIMIT)]
    played(tmp_path, monkeypatch, before, after)


def test_what_never_comes_back_is_not_waited_for_once_the_starts_last_walk_is_over(tmp_path, monkeypatch):
    """The reminder's words are gone from its folder: its row stays open for the next start, and the reports are told."""
    async def before(y, box):
        y.rooms[ROOM].idle_reason = lambda *a, **k: "a turn was running"
        await front(y, tmp_path, "reminder")
        two(y)
        await tell(y, "aaa111", "bbb222")
        (tmp_path / "runs" / "water" / "message").unlink()

    async def after(y, box):
        await walks(y, monkeypatch)
        await over(y, "aaa111", "bbb222")
        assert ids_of(y) == [RELAYS] and box.said() == [together(*TWO)]
    played(tmp_path, monkeypatch, before, after)


CUT = ["reminder", "three", "failed job", "one left it", "three left it"]


@pytest.mark.parametrize("first", [0.65, 0.0])
@pytest.mark.parametrize("kind, how", [(k, h) for k in CUT for h in ("stop", "crash")])
def test_a_restart_in_the_middle_of_that_turn_brings_it_back_as_it_was_once_more_and_never_a_third_time(tmp_path, monkeypatch, kind, how, first):
    """The same front and the same reports in one turn, each part put back by its own walk, what was cut said once under them all; a report and a reminder
    that came since are not in it. Cut by a crash again, no report of it is told a third time. `first`: a room where the turn a restart cut goes ahead of
    the line wherever it stands (`handover_at`), and one where the line goes by its order."""
    kept, hang = {}, {"on": True}
    real = RoomProcess.read_turn

    def read_turn(self, *a, **k):                                    # the turn runs until the daemon ends it, and no answer of it is read
        if not hang["on"]:
            return real(self, *a, **k)
        self.proc.wait()
        t = real(self, *a, **k)
        t.outcome, t.failure = "exited", None
        return t
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)

    async def before(y, box):
        with working(y):
            kept["front"] = await front(y, tmp_path, kind)
            two(y)
            await tell(y, "aaa111", "bbb222")
        room, mids = y.rooms[ROOM], kept["front"][0]
        await seen(lambda: room.reading and [m.id for m in room.inflight] == [*mids, *RELAYS] and len(box.said()) == 1)
        await (box.stop(y) if how == "stop" else asyncio.to_thread(crash, room))
        assert [(r["attempts"], bool(r["cut_turn"])) for r in map(y.ledger.inbound_get, (*mids, *RELAYS))] == [
            (0, True) if how == "stop" else (1, False)] * (len(mids) + 2)
        hang["on"] = False

    async def after(y, box):
        mids, said, cap = kept["front"]
        y.rooms[ROOM].handover_at = first
        worker(y, "eee555", 30, "eee555 is built\n")
        new = waits(y, tmp_path, "new-one", "new words", 5, delivery=jobs.WAITING)
        await walks(y, monkeypatch, lambda: y.workers.pump(ROOM))
        await quiet(y)
        mixed = along(said, *TWO, cap=cap + 3000, again="\n" + (cut_line() if how == "stop" else words.RELAY_AGAIN))
        turns = ids_of(y)[-len(box.said()) + 1:]
        at = turns.index([*mids, *RELAYS])                           # as it was: every message of it, in its order, in one turn
        assert cut_said(box.said()[1:][at]) == mixed and sum(x.count("is built\nthe report") for x in box.said()[1:]) == 0
        rest = [x for i, t in enumerate(turns) if i != at for x in t]
        assert sorted(rest) == sorted(["relay-eee555", jobs.told_id(new)]) and not any(w in x for i, x in enumerate(box.said()[1:]) if i != at for w in ("aaa111", "bbb222"))
        rows, inbound = await over(y, "aaa111", "bbb222")
        assert {r["relay"] for r in rows} == {"relayed"} and len({y.ledger.inbound_get(m)["reply_ids"] for m in (*mids, *RELAYS)}) == 1
        for m in (*mids, *RELAYS):                                   # both of their turns cut by a crash: no report of them is told again
            y.ledger.inbound_set(m, state="running", attempts=2, reply_ids=None, turn_id=None)
        monkeypatch.setattr(y.ledger, "delivered_for", lambda mid: [])
        n = len(box.said())
        await y.workers.reattach()
        y.jobs.told.clear()
        y.jobs.left_asks()
        await y.workers.go_on_left()
        assert {y.ledger.worker_get(w)["relay_note"] for w, *_ in TWO} == {words.RELAY_CUT_TWICE} and len(box.said()) == n
        assert {y.ledger.inbound_get(m)["state"] for m in (*mids, *RELAYS) if not m.startswith(("note-", "watch-"))} == {"abandoned"}
    played(tmp_path, monkeypatch, before, after)


def test_a_reminder_a_restart_cut_by_itself_takes_no_report_that_was_never_begun(tmp_path, monkeypatch):
    """Its turn had none in it. Somebody's message runs as yerkd starts, so both stand in line as the room comes free: the reminder first, as it was, then the report."""
    kept = {}

    async def before(y, box):
        with working(y):
            run = waits(y, tmp_path, "water", "HANG the words", 900)
            y.jobs.tell(run)
        kept["id"] = jobs.told_id(run)
        room = y.rooms[ROOM]
        await seen(lambda: room.reading and [m.id for m in room.inflight] == [kept["id"]] and len(box.said()) == 1)
        worker(y, "aaa111", 60, "aaa111 is built\n")
        await tell(y, "aaa111")
        (tmp_path / "runs" / "water" / "message").write_text("the words")
        await box.stop(y)

    async def after(y, box):
        y.rooms[ROOM].handover_at = 0.65
        with working(y):
            await walks(y, monkeypatch)
            assert sorted(m.id for m in y.workers.waiting[ROOM]) == sorted([kept["id"], "relay-aaa111"])
        await quiet(y)
        assert ids_of(y)[-2:] == [[kept["id"]], ["relay-aaa111"]] and "besides what stands above" not in "".join(box.said())
    played(tmp_path, monkeypatch, before, after)


def test_what_a_restart_cut_and_a_long_turn_of_the_owners_passed_goes_on_with_its_report_still_under_it():
    """A room whose own long turns hand over (`handover_owner`): what a cut turn was to go on with goes in one turn with what the owner's left since, and the report that was
    cut with it is in that turn, as one that came since is; what was cut is said once, at the end, for the session that holds it in short. Not passed by, it goes as it was."""
    def line(passed):
        """The line, and the workers' own look at it: `a` and `old` were cut in one turn, `b` is what the owner's turn left, `new` came last."""
        a, b = go_on("a", OWNER_AUDIENCE), go_on("b", OWNER_AUDIENCE)
        old, new = (Inbound(f"relay-{w}", "yerk", f"{w} told{cut}", due=due, made=OWNER_AUDIENCE, must=f"line of {w}", report=w)
                    for w, due, cut in (("old", 1.0, "\n(cut)"), ("new", 2.0, "")))
        a.cut, old.cut = (("s1", "\n(cut)", ""),), (("s1", "\n(cut)", "\n(again)"),)
        a.passed = old.passed = passed
        rows = {m.id: {"cut_turn": "X" if m.cut else None, "received": n} for n, m in enumerate((a, old, b, new))}
        return SimpleNamespace(ledger=SimpleNamespace(inbound_get=rows.get), answering=lambda name: OWNER_AUDIENCE, came=lambda m: rows[m.id]["received"]), [
            b, a, old, new] if passed else [a, b, old, new]
    w, q = line(True)
    turn = workers.Workers.together(w, ROOM, q, q[0])
    assert [m.id for m in turn] == ["go-on-a", "go-on-b", "relay-old", "relay-new"]
    workers.goes_on(turn[:2], [1.0, 3.0])
    workers.reports_turn(turn[2:], turn[:2])
    whole = "\n".join(m.text for m in turn if m.text)
    assert whole.count("(cut)") == 1 and whole.endswith("(cut)") and not turn[0].cut and turn[-1].cut[0][0] == "s1" and turn[-1].passed
    w, q = line(False)
    assert [m.id for m in workers.Workers.together(w, ROOM, q, q[0])] == ["go-on-a", "relay-old"]


def test_a_crash_after_their_reply_was_posted_tells_none_again_and_closes_each_with_that_reply(tmp_path, monkeypatch):
    """The reply was in the room, and the first of them had its end on record as the daemon died: each walk finds its own told by that reply."""
    kept = {}

    async def before(y, box):
        with working(y):
            kept["front"] = await front(y, tmp_path, "three left it")
            two(y)
            await tell(y, "aaa111", "bbb222")
        await over(y, "aaa111", "bbb222")
        kept["ids"] = y.ledger.inbound_get(RELAYS[0])["reply_ids"]
        for m in (*kept["front"][0][1:], *RELAYS):
            y.ledger.inbound_set(m, state="running", reply_ids=None, answered=None)
        for w, *_ in TWO:
            y.ledger.worker_set(w, relay="sent")

    async def after(y, box):
        await walks(y, monkeypatch)
        rows, _ = await over(y, "aaa111", "bbb222")
        inbound = [y.ledger.inbound_get(m) for m in (*kept["front"][0], *RELAYS)]
        assert kept["ids"] and {(i["state"], i["reply_ids"]) for i in inbound} == {("answered", kept["ids"])} and {r["relay"] for r in rows} == {"relayed"}
        assert len(box.said()) == 1 and not y.workers.waiting.get(ROOM)
    played(tmp_path, monkeypatch, before, after)


# a turn that ends badly
@pytest.mark.parametrize("how", ["fails", "runs out of time"])
def test_a_report_whose_turn_failed_goes_along_with_the_next_turn_once_more_and_says_so(tmp_path, monkeypatch, how):
    """The reminder it was under is over, as it would have been alone. The report is in line again before the line goes on, with the reminder that waited, its own
    line under it that says it is told again, beside one that is told for the first time. Its second turn failed too, it is over."""
    bad, real = {"n": 2}, RoomProcess.read_turn

    def read_turn(self, *a, **k):
        t = real(self, *a, **k)
        if bad["n"]:
            bad["n"] -= 1
            t.outcome, t.failure = "error" if how == "fails" else "timeout", None
        return t
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)
    tried = f"\n{words.RELAY_TRIED}"

    async def play(y, box):
        with working(y):
            y.workers.loop = asyncio.get_running_loop()
            mids, said, _ = await front(y, tmp_path, "reminder")
            worker(y, "aaa111", 600, "aaa111 is built\n")
            await tell(y, "aaa111")
        await seen(lambda: y.ledger.worker_get("aaa111")["relay"] == "waiting" and y.ledger.inbound_get(mids[0])["state"] == "failed")
        row = y.ledger.inbound_get("relay-aaa111")
        assert (row["state"], row["attempts"], row["note"]) == ("received", 0, words.RELAY_TRIED_NOTE)
        assert y.ledger.worker_get("aaa111")["relay_note"] == f"inbound relay-aaa111, {words.RELAY_TRIED_NOTE}"
        with working(y):
            y.jobs.tell(new := waits(y, tmp_path, "new", "new has words", 5))
            worker(y, "bbb222", 300, "bbb222 is built\n")
            await tell(y, "bbb222")
            y.workers.waiting[ROOM].sort(key=lambda m: not m.id.startswith("note-"))
        await seen(lambda: (y.workers.pump(ROOM), y.ledger.worker_get("aaa111")["relay"] == "failed")[1])
        again = along(text(new, "new has words", LIMIT), ("aaa111", "aaa111 is built", 3), TWO[1]).replace(
            "the report, all of it:\naaa111 is built", f"the report, all of it:\naaa111 is built{tried}")
        assert box.said() == [along(said, TWO[0]), again]
        await quiet(y)
        last = box.said()[2:]                                        # bbb222's turn failed for the first time: it alone comes once more
        assert len(last) == 1 and last[0].startswith("[worker bbb222 finished]") and last[0].endswith(tried) and "aaa111" not in last[0]
        assert [y.ledger.worker_get(w)["relay"] for w in ("aaa111", "bbb222")] == ["failed", "relayed"]
        assert [y.ledger.inbound_get(m)["state"] for m in (*mids, *RELAYS)] == ["failed", "failed", "answered"]
    played(tmp_path, monkeypatch, play)


def test_stop_ends_the_reports_with_the_turn_they_were_in(tmp_path, monkeypatch):
    """The room had read them."""
    async def play(y, box):
        with working(y):
            y.workers.loop = asyncio.get_running_loop()
            run = waits(y, tmp_path, "water", "HANG the words", 900)
            y.jobs.tell(run)
            two(y)
            await tell(y, "aaa111", "bbb222")
        room = y.rooms[ROOM]
        await seen(lambda: room.reading and len(room.inflight) == 3 and len(box.said()) == 1)
        assert room.stop()
        rows, inbound = await over(y, "aaa111", "bbb222")
        assert [r["relay"] for r in rows] == ["failed"] * 2 and {i["state"] for i in inbound} == {"stopped"} and not y.workers.waiting[ROOM]
        assert y.ledger.job_run_get(run["id"])["delivery"] == "failed" and len(box.said()) == 1
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("row, back", [
    ({"state": "failed", "attempts": 1}, True), ({"state": "failed", "attempts": 0}, True), ({"state": "failed", "attempts": 2}, False),
    ({"state": "stopped", "attempts": 1}, False), ({"state": "failed", "attempts": 1, "posted": True}, False)])
def test_which_ends_bring_a_report_back(tmp_path, monkeypatch, row, back):
    """Not /stop, nor a turn that was its second already, a crash's retelling among them, nor one whose reply, or a part of it, is in the room."""
    async def play(y, box):
        row_, posted_ = {k: v for k, v in row.items() if k != "posted"}, row.get("posted")
        y.ledger.inbound_add("relay-aaa111", ROOM, "worker", "yerk", 9)
        y.ledger.inbound_set("relay-aaa111", **row_)
        monkeypatch.setattr(y.ledger, "delivered_for", lambda mid: ["900"] if posted_ else [])
        assert y.workers.failed_once("relay-aaa111") is back
        assert (y.ledger.inbound_get("relay-aaa111")["state"] == "received") is back
    played(tmp_path, monkeypatch, play)


@pytest.mark.parametrize("how", ["waiting", "crash"])
def test_a_restart_after_a_report_was_put_back_tells_it_once_more_and_no_more(tmp_path, monkeypatch, how):
    """Its first turn failed, and the restart comes while it waits: told again, in the words of one told again. Or in the middle of its second turn, as a crash:
    that was its second, and it is over."""
    async def before(y, box):
        y.rooms[ROOM].idle_reason = lambda *a, **k: "a turn was running"
        worker(y, "aaa111", 600, "aaa111 is built\n")
        await tell(y, "aaa111")
        y.ledger.inbound_set("relay-aaa111", state="failed", attempts=1)
        assert y.workers.failed_once("relay-aaa111")
        if how == "crash":
            y.ledger.inbound_set("relay-aaa111", state="running", attempts=1)

    async def after(y, box):
        await walks(y, monkeypatch)
        [row], _ = await over(y, "aaa111")
        if how == "crash":
            assert (row["relay"], row["relay_note"]) == ("failed", words.RELAY_CUT_TWICE) and not box.said()
            return
        assert row["relay"] == "relayed" and box.said()[0].endswith(f"do not paste it]\n{words.RELAY_TRIED}") and len(box.said()) == 1
        assert "restart" not in box.said()[0]
    played(tmp_path, monkeypatch, before, after)


# the rest of the room
def test_a_copy_of_the_session_is_waited_for_and_each_report_along_says_so_in_its_row(tmp_path, monkeypatch):
    """A report that comes while the turn waits for the copy goes along too."""
    async def play(y, box):
        room = y.rooms[ROOM]
        room.copy_first_at, room.copy_first = 0.5, lambda mid, now=None: "a copy of the session"
        mids, said, _ = await front(y, tmp_path, "reminder")
        two(y)
        await tell(y, "aaa111", "bbb222")
        for w, *_ in TWO:
            y.ledger.worker_set(w, relay="sent")
        y.workers.pump(ROOM)
        assert [(r["relay"], r["relay_note"]) for r in (y.ledger.worker_get(w) for w, *_ in TWO)] == [
            ("waiting", f"inbound {m}, waiting: a copy of the session") for m in RELAYS] and not box.said()
        room.copy_first = lambda mid, now=None: ""
        y.workers.pump(ROOM)
        await over(y, "aaa111", "bbb222")
        assert ids_of(y) == [[*mids, *RELAYS]] and box.said() == [along(said, *TWO)]
    played(tmp_path, monkeypatch, play)


def test_their_one_line_ends_them_all_whatever_its_replay_reads(tmp_path, monkeypatch):
    """Claude Code gives the line back as it took it. Were it ever to read otherwise, no one of them may wait for a second reply."""
    real = RoomProcess.read_turn

    def read_turn(self, *a, **k):
        t = real(self, *a, **k)
        t.replayed = [x.upper() for x in t.replayed]
        return t
    monkeypatch.setattr(RoomProcess, "read_turn", read_turn)

    async def play(y, box):
        with working(y):
            mids, _, _ = await front(y, tmp_path, "three left it")
            two(y)
            await tell(y, "aaa111", "bbb222")
        rows, _ = await over(y, "aaa111", "bbb222")
        assert ids_of(y) == [[*mids, *RELAYS]] and not y.rooms[ROOM].pending and [r["relay"] for r in rows] == ["relayed"] * 2
        assert {y.ledger.inbound_get(m)["state"] for m in mids} == {"answered"} and len(box.said()) == 1
    played(tmp_path, monkeypatch, play)


def test_the_words_between_and_under_them_are_whole_at_their_widest():
    assert words.REPORTS_ALONG.format(n=12) == above(12)
    assert words.REPORTS_ALONG_ASK.format(under=words.under(6000) + " in all", saved=f'"{saved("aaa111")}"') == ask(6000, saved("aaa111"))
    assert words.REPORTS_ALONG_ASK.format(under="", saved=f'"{saved("aaa111")}"') == ask(0, saved("aaa111")) != together_ask(0, saved("aaa111"))
    assert words.RELAY_TRIED == "[told again: the turn that began to tell this failed before its reply reached the room; tell it now, once]"
