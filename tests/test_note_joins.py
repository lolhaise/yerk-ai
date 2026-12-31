"""Checks a note set to reach the turn that runs: a `schedule` note with `now`. A note was always a turn of its own, so one due while its
room worked through a long turn lay in the room's line until that turn had ended, whatever it said about the work in hand. Marked `now`,
it is written into the turn being read, as a message typed in the room is, under a line of its own that says nobody typed it; with no
turn being read it waits for a turn of its own as before, and so does every note without the mark. Played on a room with the stand-in
Claude Code (tests/test_room.py's), from the jobs file through the timer's step (tests/test_jobs.py's manager) and on the daemon
(tests/test_long_turns.py's). Rooms, jobs and texts are made up."""
import asyncio
import contextlib
import dataclasses
import re
from types import SimpleNamespace

import pytest
from test_jobs import ENV, FakeSystemd, manager, settled, setup, write_jobs  # noqa: F401  (setup: the worker fixture)
from test_line_together import ids_of, text, waits
from test_long_turns import ROOM, Talk, pumping, room_in, say, y  # noqa: F401  (y: the daemon fixture)
from test_room import Chan, env, sent_by, until, wait_idle  # noqa: F401  (env: the room fixture)

from yerk_ai import jobs, words, workers
from yerk_ai.config import OWNER_AUDIENCE, audience
from yerk_ai.jobs import JobError, make_job
from yerk_ai.room import HARNESS, Inbound

NOTE = "[reminder jars due] The third jar was counted twice.\n[set here for 9:00 AM: do what it says now and tell the room in your own voice]"
LIMIT = ", under 1,500 characters"
WHEN = 'at = "2099-01-03 10:00"\ntz = "UTC"\nroom = "r"\n'


class Marked(Chan):
    """The room tests' channel with each mark asked of a message kept."""
    def __init__(self):
        super().__init__()
        self.marks = []

    def taken(self, room, message_id):
        self.marks.append(("taken", message_id))


def line(sent):
    """The line ahead of a note written into a running turn, whole, its seconds at none however long the test took."""
    return re.sub(r"working on, \d+ s after", "working on, 0 s after", sent)


def note(ledger, mid, **k):
    """A note's message as jobs.tell makes one marked `now`: its row, then the message its line would offer the room."""
    ledger.inbound_add(mid, "r", "note", HARNESS, len(NOTE))
    return Inbound(mid, HARNESS, NOTE, cap=1500, alone=True, now=True, **k)


@contextlib.contextmanager
def being_read(room, made, turn, alive=True):
    """`room` with a turn being read that holds a message of each sender in `turn`, on the room's own state: what is written into it."""
    sent = []
    room.pending.clear()
    room.busy, room.reading, room.turn_key, room.folds = True, True, "tk-1", []
    room.inflight = [Inbound(f"m{i}", who, "count the jars") for i, who in enumerate(turn)]
    room.rp = SimpleNamespace(send=sent.append, alive=lambda: alive, spec=SimpleNamespace(audience=made), session_id="s1")
    try:
        yield sent
    finally:
        room.rp, room.busy, room.reading, room.inflight = None, False, False, []


def test_a_marked_note_is_written_into_the_turn_being_read_under_its_own_line_and_ends_with_that_turns_reply(env):  # noqa: F811
    """The turn is a person's: the note joins it as that person's own next message would, nobody's post is marked for it, the one reply
    covers both and is not held to the length a note's own turn is, and the note's end is that turn's."""
    make, ledger, _ = env
    room, ended = make(chan := Marked()), []
    assert sent_by(room, ledger, "1", "person", "SLOW count the jars " + "and the lids " * 150) == "started"
    until(lambda: room.reading)
    assert room.join(m := note(ledger, "note-7", then=lambda *a: ended.append(a))) is True
    wait_idle(room)
    assert line(m.sent) == f"{words.FOLDED_NOTE.format(n=0)}\n\n{NOTE}" and "{" not in words.FOLDED_NOTE.format(n=0)
    (reply, ids), = chan.replies
    assert ids == ["1", "note-7"] and reply.endswith(m.sent) and len(reply) > 1500      # the person's reply, whole
    row = ledger.inbound_get("note-7")
    assert (row["state"], row["folded"], row["attempts"]) == ("answered", 1, 1) and row["turn_id"] == ledger.inbound_get("1")["turn_id"]
    assert [(state, chars) for state, _, chars in ended] == [("answered", len(reply))] and chan.marks == []
    assert room.meta_for(m.sent)[0] == HARNESS                  # the hook reads it as Yerk AI's own, never as the person's
    room.rp.close()


def test_with_no_turn_read_one_of_yerk_ais_own_waiting_a_stop_or_a_session_made_for_others_nothing_is_written(env, end_turn):  # noqa: F811
    """Each time the note stays in its line for a turn of its own, where the write of that turn decides what it is told."""
    make, ledger, _ = env
    room = make(chan := Marked())
    assert room.join(note(ledger, "note-1")) is False and not room.busy          # idle: no turn to join
    assert sent_by(room, ledger, "1", "person", "SLOW count the jars") == "started"
    until(lambda: room.reading)
    assert room.join(note(ledger, "note-2", made="others")) is False              # set for others than this session was made for
    room.conf["privacy"] = "family"                                               # who the room answers changed under the turn
    assert room.join(note(ledger, "note-3")) is False
    room.conf.pop("privacy")
    assert sent_by(room, ledger, "9", HARNESS, "one of Yerk AI's own", alone=True) == "queued"
    assert room.join(note(ledger, "note-4")) is False                             # never past one of Yerk AI's own that waits here
    assert [m.id for m in room.pending] == ["1"] and not any(ledger.inbound_get(f"note-{i}")["folded"] for i in (1, 2, 3, 4))
    end_turn()
    wait_idle(room)
    assert [ids for _, ids in chan.replies] == [["1"], ["9"]]
    assert sent_by(room, ledger, "2", "person", "HANG and count them again") == "started"
    until(lambda: room.reading)
    assert room.stop() and room.join(note(ledger, "note-5")) is False             # a turn /stop ends takes nothing in
    wait_idle(room)
    assert not ledger.inbound_get("note-5")["folded"] and [ids for _, ids in chan.replies] == [["1"], ["9"]]


def test_a_session_between_two_turns_a_dead_one_and_a_turn_being_ended_take_nothing_in_and_one_that_joins_reads_as_begun(env):  # noqa: F811
    """Each alone, the rest of the room as a turn being read has it. A session between two turns is alive and nobody reads it: a note written there
    would be answered to no one. One that joins is begun from the write on, by its row, so a start after a crash knows of it."""
    make, ledger, _ = env
    room = make(Marked())
    room.last_human = 77.0
    for i, (off, alive) in enumerate(((("reading", False), True), (("stopped", True), True), (("closing", True), True), (("reading", True), False))):
        with being_read(room, OWNER_AUDIENCE, ["person"], alive) as sent:
            setattr(room, *off)
            assert room.join(note(ledger, f"note-{i}")) is False and sent == [] and ledger.inbound_get(f"note-{i}")["state"] == "received", (off, alive)
            room.stopped = room.closing = False
    with being_read(room, OWNER_AUDIENCE, ["person"]) as sent:
        assert room.join(m := note(ledger, "note-9")) is True and sent == [m.sent] and m.prev_human == 77.0
    assert [ledger.inbound_get("note-9")[k] for k in ("state", "folded", "attempts")] == ["running", 1, 1]


def test_in_a_room_that_answers_others_the_owners_own_turn_takes_no_note_in_and_every_other_turn_does(env):  # noqa: F811
    """What only the owner may do runs in a turn that holds the owner's messages alone (Room.owner_turn). A note is words set in its room, so
    where the room answers others it never rides in such a turn, whichever came first; a turn it joins is never the owner's own after."""
    make, ledger, _ = env

    def offered(room, made, turn):
        """Whether a marked note joins a turn being read that holds a message of each sender in `turn`, and whether the turn is the owner's own then."""
        with being_read(room, made, turn):
            return room.join(note(ledger, f"note-{room.conf.get('privacy', 'owner')}-{'-'.join(turn)}", made=made)), bool(room.owner_turn())
    family = make(Marked(), conf={"privacy": "family"})
    for turn, joined in ((["owner"], False), (["owner", HARNESS], False), (["person"], True), (["person", "owner"], True), ([HARNESS], True)):
        assert offered(family, audience("r", family.conf), turn) == (joined, not joined), turn
    assert offered(make(Marked()), OWNER_AUDIENCE, ["owner"]) == (True, True)   # a room that answers the owner alone: every word in it is theirs


def test_from_the_jobs_file_a_marked_note_reaches_the_running_turn_and_an_unmarked_one_waits_for_its_end(  # noqa: F811
        setup, tmp_path, end_turn, monkeypatch):  # noqa: F811
    """The wall: two notes fire while their room's turn runs. The one without the mark, first in line, waits for the turn's end as
    every note did; the marked one, behind it, is in that turn the moment it fires, and its run ends with that turn's reply."""
    monkeypatch.setattr(workers, "PUMP_EVERY", 0.05)      # the line's own look at the test's pace: nobody waits out its five seconds
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": (room := s.room())}, {"r": s.chan})
    s.ledger.__init__(state / "ledger.sqlite")
    j.ledger = w.ledger = s.ledger
    w.conf = dataclasses.replace(w.conf, idle_seconds=0)
    path = write_jobs(priv / "jobs.toml", f'[jobs.plain]\nkind = "note"\n{WHEN}message = "Water the ferns."\n\n'
                                          f'[jobs.marked]\nkind = "note"\n{WHEN}now = true\nmessage = "The third jar was counted twice."\n')
    jobs.sync(path, sd, ENV)
    run_of = lambda name: s.ledger.job_runs(job=name)[0]  # noqa: E731

    async def go():
        loop = asyncio.get_running_loop()
        w.begin(loop)
        handoff = lambda p: asyncio.run_coroutine_threadsafe(j.handle("", p["job"]), loop).result(30)  # noqa: E731
        assert sent_by(room, s.ledger, "1", "owner", "SLOW count the jars") == "started"
        await asyncio.to_thread(until, lambda: room.reading)
        assert await asyncio.to_thread(jobs.run, "plain", priv, state, sd, handoff) == 0
        assert [m.id for m in w.waiting["r"]] == [f"note-{run_of('plain')['id']}"] and [m.id for m in room.pending] == ["1"]
        assert await asyncio.to_thread(jobs.run, "marked", priv, state, sd, handoff) == 0
        assert [m.id for m in w.waiting["r"]] == [f"note-{run_of('plain')['id']}"]          # the marked one left the line for the turn
        assert [m.id for m in room.pending] == ["1", f"note-{run_of('marked')['id']}"]
        return [await settled(s.ledger, run_of(n)["id"]) for n in ("marked", "plain")]
    marked, plain = asyncio.run(go())
    assert (marked["now"], plain["now"]) == (1, 0)
    with pytest.raises(ValueError):                                                      # a run's own record, written at its making alone
        s.ledger.job_run_set(marked["id"], now=0)
    assert [(r["exit"], r["result"], r["delivery"], r["message_ids"]) for r in (marked, plain)] == [("done", "note", "delivered", "m1"),
                                                                                                    ("done", "note", "delivered", "m2")]
    (first, with_it), (second, alone) = s.chan.replies
    assert with_it == ["1", f"note-{marked['id']}"] and alone == [f"note-{plain['id']}"]
    told = f"[reminder marked due] The third jar was counted twice.\n[set here for {words.clock(marked['planned'])}: do what it says now and " \
           f"tell the room in your own voice{LIMIT}]"
    assert line(first) == f"echo: SLOW count the jars + {words.FOLDED_NOTE.format(n=0)}\n\n{told}"
    assert second.startswith("echo: [reminder plain due] Water the ferns.\n") and words.FOLDED_NOTE[:40] not in second
    assert s.ledger.inbound_get(with_it[1])["folded"] == 1 and not s.ledger.inbound_get(alone[0])["folded"]
    assert "plain" not in path.read_text() and "marked" not in path.read_text()            # each a one-shot, gone as any


def test_on_the_daemon_a_marked_note_joins_a_long_turn_and_one_held_from_its_room_never_does(y, tmp_path):  # noqa: F811
    """A note set for others than its room answers now is told as one line in a turn of its own, mark or no mark: its words are never
    written anywhere, and the line that stands for them joins no turn."""
    room = room_in(y, chan=Talk())
    say(y, room, "1", "HOLD_OPEN sort the shelf")
    until(lambda: room.reading and len(y.sent) == 1)
    held = waits(y, tmp_path, "old", "words set for others", 30, now=1, made="others")
    assert y.jobs.tell(held) == {"ok": True, "run": held["id"], "inbound": jobs.told_id(held), "held": True}
    assert len(y.sent) == 1 and [(m.id, m.now) for m in y.workers.waiting[ROOM]] == [(jobs.told_id(held), False)]
    marked = waits(y, tmp_path, "jars", "the third jar was counted twice", 10, now=1)
    y.workers.filling = True                                  # a start that still puts the lines back writes nothing of one anywhere
    assert y.jobs.tell(marked)["ok"] and len(y.sent) == 1
    y.workers.filling = False
    y.workers.pump(ROOM)
    assert len(y.sent) == 2
    assert line(y.sent[1]) == f"{words.FOLDED_NOTE.format(n=0)}\n\n{text(marked, 'the third jar was counted twice', LIMIT)}"
    pumping(y, lambda: all(y.ledger.job_run_get(r["id"])["delivery"] in ("delivered", words.JOB_HELD) and y.ledger.job_run_get(r["id"])["message_ids"]
                           for r in (marked, held)), timeout=20)
    wait_idle(room)
    assert ids_of(y) == [["1", jobs.told_id(marked)], [jobs.told_id(held)]] and y.sent[2].endswith(words.NOTE_HELD)
    assert "words set for others" not in "".join(y.sent)
    assert y.ledger.job_run_get(marked["id"])["delivery"] == "delivered" and y.ledger.inbound_get(jobs.told_id(marked))["folded"] == 1


def test_the_mark_is_a_notes_too_true_or_false_and_said_where_its_job_is_listed_and_a_run_without_it_joins_nothing():
    when = {"at": "2099-01-03 10:00", "tz": "UTC", "room": "r", "message": "Count the jars."}
    marked, plain = make_job("jars", {"kind": "note", "now": True, **when}), make_job("jars", {"kind": "note", **when})
    assert marked.now is True and plain.now is False and jobs.fingerprint(marked) != jobs.fingerprint(plain)
    with pytest.raises(JobError) as e:
        make_job("jars", {"kind": "note", "now": "yes", **when})
    assert str(e.value) == "`now` must be true or false: true, and a note joins the turn running in its room as it is due"
    assert jobs.kind_text(marked) == f"note, {words.NOTE_NOW}" and jobs.kind_text(plain) == "note" and "notes: true" in jobs.KEYS["now"]
    assert jobs.fields_for("note", "2099-01-03 10:00", "Count the jars.", "r", "UTC", now=True)["now"] is True
    assert jobs.now_of({"kind": "note", "now": 1}) is True
    assert not any(jobs.now_of(run) for run in ({"kind": "note"}, {"kind": "note", "now": 0}, {"kind": "note", "now": None},
                                                {"kind": "agent", "now": 1}, {"kind": "script", "now": 1}))
