"""What a turn leaves when its final is exactly NO_REPLY. One that posted its answer before it ended (a `send` into its own room,
a file, a voice note) leaves that answer and no card over it; one nobody typed for, the room told something by Yerk AI itself (a
watch's finding, a due note, a worker's report), leaves nothing, unless its job asks for its card (`card = true`); every other one
keeps the note it kept before: its card, reading "read it, nothing to add". The cases behind it: a room posted its answer partway
through a turn and ended quiet, and the card above the answer said nothing was added; and a room whose watches poll all day filled
up with such cards while nobody had typed a word.
Whole turns: the daemon's rooms on the Discord adapter's stand-in client and the stand-in Claude, whose turn is held in a tool
call until the test lets it go on, so what the test does meanwhile is mid-turn. Every room, id, job and sentence is made up."""
import asyncio
import base64
import hashlib
import json
import sqlite3
import time
from types import SimpleNamespace as NS

import pytest

from yerk_ai import cli, jobs, voice_note, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import ACK, DONE, DiscordChannel
from yerk_ai.channels.page import Mirror
from yerk_ai.config import OWNER_AUDIENCE, audience
from yerk_ai.daemon import Yerkd
from yerk_ai.jobs import JobError, make_job
from yerk_ai.ledger import Ledger
from yerk_ai.room import HARNESS, SEVERAL, Inbound

from test_audience import FAKE, joined, until, wait_idle
from test_discord import HOOK, OTHER_CH, OWNER, ROOM_CH, Client, card_hows, on_a_loop
from test_jobs import FakeSystemd
from test_ledger_hot_reads import room_with, steps
from test_people import install

QUIET, VERDICT = f"{words.DONE} {words.QUIET}", f"{words.NOT_DONE} {words.NO_VERDICT}"
SPOKE, NOBODY = "the turn's answer was posted before it ended", "nobody typed for it, and it had nothing to say"     # why a card's row closed
LISTED = "its card stays when the room has nothing to add"                                         # the jobs list's words
DEN, ATTIC = "example-room", "example-quiet"
HELD = "GROW:1000\nREAD_ALONG a made-up question"      # held in one tool call until on(), then a final of exactly NO_REPLY
ANSWER = "It opens at nine."


class House:
    """The daemon, its rooms and their channels; `ask` a room a message, `held` until its turn is under way, `send` as a
    room's session does (or as the owner's command line, `caller` ""), `on` lets a held tool call go, `ended` waits for the end."""
    def __init__(self, tmp_path, y, d, client, sd):
        self.tmp, self.y, self.d, self.client, self.sd, self.ledger, self.at = tmp_path, y, d, client, sd, y.ledger, {}

    def room(self, name, cid, **conf):
        self.y.room_confs[name].update(conf)
        room = self.y.add_room(name, self.d)
        self.d.add_room(cid, room)
        self.at[name] = cid
        return room

    def do(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.d.loop).result(20)

    def ask(self, name, mid, text=HELD, at=None):
        self.ledger.inbound_add(mid, name, str(at or self.at[name]), "owner", len(text))
        return self.y.rooms[name].submit(Inbound(mid, "owner", text))

    def held(self, name):
        until(lambda: self.y.rooms[name].reading and name in self.d.cards)

    def send(self, name, text="", file="", caller=None):
        caller = name if caller is None else caller
        made = audience(caller, self.y.room_confs[caller]) if caller else None
        out = self.do(self.y.tool_send(name, text, str(file), caller, made=made))
        assert out["ok"], out
        return out["message_ids"]

    def on(self, calls=1):
        with (self.tmp / "gate").open("a") as f:
            f.write("on\n" * calls)

    def ended(self, *names):
        for n in names:
            wait_idle(self.y.rooms[n])

    def sent(self, name):
        return self.client.chans[self.at[name]].sent

    def answered(self, mid):
        r = self.ledger.inbound_get(mid)
        return r["state"], r["reply_ids"]

    def work(self, name, file):
        (folder := self.y.state / "rooms" / name / "work").mkdir(parents=True, exist_ok=True)
        return folder / file

    # jobs, as `yerk schedule add` writes one and its unit runs it
    def yerk(self, *argv):
        return cli.main([*argv, "--private", str(self.y.private), "--state", str(self.y.state)])

    def watch(self, name, says, *flags, room=DEN):
        file = self.tmp / f"{name}.txt"                             # what its script prints, line for line
        file.write_text(says + "\n")
        assert self.yerk("schedule", "add", name, "--kind", "script", "--deliver", "tell", "--when", "*:00", "--tz", "UTC", "--what",
                         f"cat {file}", "--room", room, *flags) == 0

    def fire(self, name, between=lambda: None):
        """One run of the job by its unit's own step, `between` run once its row is made and before the daemon hears of it."""
        def handoff(payload):
            between()
            return self.do(self.y.jobs.handle("", payload["job"]))
        assert jobs.run(name, self.y.private, self.y.state, units=self.sd, handoff=handoff) == 0
        return self.ledger.job_runs(job=name)[0]["id"]

    def told(self, run):
        until(lambda: self.ledger.job_run_get(run)["delivery"] in ("delivered", "failed"))
        self.ended(DEN)
        return self.ledger.job_run_get(run)


@pytest.fixture
def house(tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_GROW_GATE", str(tmp_path / "gate"))
    priv, state = install(tmp_path)
    y, client = Yerkd(priv, state, only_account=Account("one", tmp_path / "cfg1")), Client()
    d = DiscordChannel("token", OWNER, [HOOK], y.ledger, client=client, state=state)
    on_a_loop(d)
    y.jobs.units = sd = FakeSystemd(tmp_path / "units")
    monkeypatch.setattr(jobs, "Systemd", lambda: sd)
    yield (h := House(tmp_path, y, d, client, sd))
    h.on(9)
    for room in y.rooms.values():
        room.shutdown()
    d.loop.call_soon_threadsafe(d.loop.stop)


def noted(h, name, mid, head=QUIET):
    """The note a quiet end leaves: the turn's card still there, reading `head`, its row closed as kept, the message answered by it."""
    card = h.sent(name)[0]
    assert not card.deleted and card.edits and card.edits[-1].split("\n")[0] == head, card.edits
    assert card_hows(h.d)[str(card.id)] == f"kept: {head}" and h.answered(mid) == ("answered", str(card.id))
    return card


# D1: a quiet end of a turn that already spoke
def test_t1_a_turn_that_sent_its_answer_and_then_ended_no_reply_leaves_the_answer_and_no_card(house):
    h = house
    h.room(DEN, ROOM_CH)
    h.ask(DEN, "701")
    h.held(DEN)
    [mid] = h.send(DEN, ANSWER)
    h.on()
    h.ended(DEN)
    card, answer = h.sent(DEN)                                     # the card and the answer: nothing else was posted
    assert card.deleted and not answer.deleted and (answer.content, str(answer.id)) == (ANSWER, mid)
    assert not [e for e in card.edits if words.QUIET in e]
    assert card_hows(h.d) == {str(card.id): SPOKE} and h.ledger.cards_open(DEN) == []
    assert h.answered("701") == ("answered", mid) and h.ledger.inbound_get("701")["note"] == "silent"
    assert h.client.chans[ROOM_CH].reactions[-2:] == [(701, "-", ACK), (701, "+", DONE)]


def test_t2_the_same_with_a_file_and_with_a_voice_note_and_its_words_sent_mid_turn(house):
    h = house
    h.room(DEN, ROOM_CH)

    async def send_message(channel_id, *, params):                 # the voice form, as Discord answers it
        return {"id": "4001", "flags": 8192}
    h.client.http = NS(send_message=send_message)
    h.work(DEN, "hours.png").write_bytes(b"a made-up picture")
    (ogg := h.work(DEN, "hours.ogg")).write_bytes(b"OggS" + bytes(range(40)))
    voice_note.sidecar(ogg).write_text(json.dumps({"bytes": ogg.stat().st_size, "duration": 1.5,
                                                   "waveform": base64.b64encode(bytes(range(0, 64, 4))).decode()}))
    h.ask(DEN, "701")
    h.held(DEN)
    [doc] = h.send(DEN, "", h.work(DEN, "hours.png"))
    h.on()
    h.ended(DEN)
    card, file = h.sent(DEN)
    assert card.deleted and (str(file.id), file.attachments[0].filename) == (doc, "hours.png") and h.answered("701") == ("answered", doc)
    h.ask(DEN, "702")
    h.held(DEN)
    note, after = h.send(DEN, ANSWER, ogg)
    h.on()
    h.ended(DEN)
    second, said = h.sent(DEN)[2:]
    assert second.deleted and note == "4001" and (str(said.id), said.content) == (after, ANSWER)
    assert h.answered("702") == ("answered", f"4001,{after}") and card_hows(h.d) == {str(card.id): SPOKE, str(second.id): SPOKE}


def test_t3_a_send_into_another_room_leaves_the_quiet_note_in_the_turns_own_room(house):
    h = house
    h.room(DEN, ROOM_CH)
    h.room(ATTIC, OTHER_CH)
    h.ask(DEN, "701")
    h.held(DEN)
    [there] = h.send(ATTIC, "A line for the attic.", caller=DEN)
    key = h.y.rooms[DEN].turn_key
    h.on()
    h.ended(DEN)
    noted(h, DEN, "701")
    assert len(h.sent(DEN)) == 1 and [m.content for m in h.sent(ATTIC)] == ["A line for the attic."]
    assert h.ledger.turn_posts(DEN, key) == [] and [r["message_id"] for r in h.ledger.turn_posts(ATTIC, key)] == [there]   # by its room alone


def test_t3b_another_rooms_send_into_this_one_while_its_turn_runs_leaves_the_quiet_note(house):
    """The other room's own turn made it, so this turn said nothing; nor did the other room in its own."""
    h = house
    h.room(DEN, ROOM_CH)
    h.room(ATTIC, OTHER_CH)
    h.ask(DEN, "701")
    h.ask(ATTIC, "801")
    h.held(DEN)
    h.held(ATTIC)
    [line] = h.send(DEN, "A line from the attic.", caller=ATTIC)
    own, theirs = (h.y.rooms[n].turn_key for n in (DEN, ATTIC))
    h.on(2)
    h.ended(DEN, ATTIC)
    noted(h, DEN, "701")
    noted(h, ATTIC, "801")
    assert [m.content for m in h.sent(DEN)[1:]] == ["A line from the attic."]
    assert h.ledger.turn_posts(DEN, own) == [] and [r["message_id"] for r in h.ledger.turn_posts(DEN, theirs)] == [line]   # by its key alone


def test_t3c_a_send_of_the_owners_command_line_while_the_turn_runs_is_not_the_turns_own_words(house):
    """Its key is this turn's (tool_send keys a call of no room by the room it lands in), its row made for no session (OWN)."""
    h = house
    h.room(DEN, ROOM_CH)
    h.ask(DEN, "701")
    h.held(DEN)
    h.send(DEN, "A line typed at the box.", caller="")
    [row] = [r for r in h.ledger.deliveries(DEN) if r["kind"] == "send"]
    assert row["key"].startswith(f"{h.y.rooms[DEN].turn_key}-s")
    h.on()
    h.ended(DEN)
    noted(h, DEN, "701")


def test_t3d_an_answer_taken_back_in_the_same_turn_is_no_answer_and_one_left_standing_is(house):
    """unsend deletes the post and its row still reads sent: with nothing of the turn's left in the room, the note stays."""
    h = house
    h.room(DEN, ROOM_CH)

    def back(mid):
        h.client.chans[ROOM_CH].old[int(mid)] = next(m for m in h.sent(DEN) if str(m.id) == mid)
        assert h.do(h.y.tool_unsend(DEN, [mid], "", made=OWNER_AUDIENCE))["deleted"] == [mid]
    h.ask(DEN, "701")
    h.held(DEN)
    [mid] = h.send(DEN, ANSWER)
    back(mid)
    h.on()
    h.ended(DEN)
    noted(h, DEN, "701")
    h.ask(DEN, "702")
    h.held(DEN)
    [first], [second] = h.send(DEN, "It opens at ten."), h.send(DEN, ANSWER)
    back(first)
    h.on()
    h.ended(DEN)
    assert h.answered("702") == ("answered", second) and list(card_hows(h.d).values())[-1] == SPOKE


def test_t4_a_turn_that_said_nothing_keeps_the_quiet_note_and_one_stands(house):
    """As before: the quiet card before goes when the next one stands, and stays once the room said anything after it."""
    h = house
    h.room(DEN, ROOM_CH)
    for mid in ("701", "702"):
        h.ask(DEN, mid, "READ_ALONG a made-up line")
        h.ended(DEN)
    first, second = h.sent(DEN)
    assert h.client.chans[ROOM_CH].deleted == [first.id] and second.edits[-1].split("\n")[0] == QUIET
    assert card_hows(h.d) == {str(first.id): "superseded by the next quiet card", str(second.id): f"kept: {QUIET}"}
    h.ask(DEN, "703", "a made-up question")                         # answered with a reply
    h.ended(DEN)
    h.ask(DEN, "704", "READ_ALONG a made-up line")
    h.ended(DEN)
    assert h.client.chans[ROOM_CH].deleted == [first.id] and card_hows(h.d)[str(second.id)] == f"kept: {QUIET}"     # history now
    assert h.answered("704") == ("answered", str(h.sent(DEN)[-1].id)) and h.sent(DEN)[-1].edits[-1].split("\n")[0] == QUIET


def test_a_quiet_note_before_a_turn_that_sent_its_answer_is_history_and_the_next_quiet_turn_leaves_its_own(house):
    h = house
    h.room(DEN, ROOM_CH)
    h.ask(DEN, "701", "READ_ALONG a made-up line")
    h.ended(DEN)
    h.ask(DEN, "702")
    h.held(DEN)
    h.send(DEN, ANSWER)
    h.on()
    h.ended(DEN)
    h.ask(DEN, "703", "READ_ALONG a made-up line")
    h.ended(DEN)
    before, gone, answer, after = h.sent(DEN)
    assert h.client.chans[ROOM_CH].deleted == [] and gone.deleted and not (before.deleted or answer.deleted or after.deleted)
    assert card_hows(h.d) == {str(before.id): f"kept: {QUIET}", str(gone.id): SPOKE, str(after.id): f"kept: {QUIET}"}


def test_t5_a_verdict_owed_and_not_given_is_said_whatever_the_turn_sent(house):
    h = house
    h.room(DEN, ROOM_CH, watch=f"discord:{OTHER_CH}", watch_audit=True)
    h.ask(DEN, "701", at=OTHER_CH)                                  # a message of the channel the room watches
    h.held(DEN)
    h.send(DEN, "Reading their answer now.")
    h.on()
    h.ended(DEN)
    noted(h, DEN, "701", VERDICT)


def test_an_answer_sent_before_who_the_room_answers_changed_ends_its_turn_once_and_its_message_never_runs_again(house):
    """The answer met its own comparison as it went out; the turn's quiet end posts no word, so it has nothing to compare."""
    h = house
    room = h.room("her-room", ROOM_CH)
    h.ask("her-room", "701")
    h.held("her-room")
    first = room.rp.session_id
    [mid] = h.send("her-room", ANSWER)
    joined(h.y, 41)
    h.on()
    h.ended("her-room")
    card, answer = h.sent("her-room")
    assert card.deleted and not answer.deleted and room.rp.session_id == first
    assert card_hows(h.d) == {str(card.id): SPOKE} and h.answered("701") == ("answered", mid)


def test_what_a_turn_left_standing_is_read_by_its_key_alone_and_costs_nothing_of_the_rooms_history(tmp_path):
    led1, led2 = room_with(tmp_path, 50, "a.sqlite"), room_with(tmp_path, 2000, "b.sqlite")
    for led in (led1, led2):
        for n, (key, room, kind, state) in enumerate((
                ("k1-s10:0", "r", "send", "sent"), ("k1-s9:0", "r", "file", "sent"), ("k1-s9-t:0", "r", "send", "sent"),       # its own, in the order sent
                ("k1-s11:0", "attic", "send", "sent"), ("k1-s12:0", "r", "send", "failed"), ("k1-s12-notice:0", "r", "notice", "sent"),
                ("k1-s13:0", "r", "send", "sent"), ("k1:0", "r", "reply", "sent"), ("k2-s1:0", "r", "send", "sent"))):       # k1-s13: taken back
            led.delivery_plan(key, room, kind, "a line", state=state, message_id=f"m-{key}", sent=float(n))
        led.taken_back("r", "m-k1-s13:0")
    a, rows1 = steps(led1, lambda: led1.turn_posts("r", "k1"))
    b, rows2 = steps(led2, lambda: led2.turn_posts("r", "k1"))
    assert [r["message_id"] for r in rows1] == [r["message_id"] for r in rows2] == ["m-k1-s10:0", "m-k1-s9:0", "m-k1-s9-t:0"]
    assert led1.turn_posts("r", "") == led1.turn_posts("r", "nokey") == [] and b <= a + 2, f"{a} ticks in a room of 100 replies and {b} in one of 4,000"


# D2: a turn nobody typed for
def test_t6_a_told_turn_that_says_nothing_leaves_nothing_and_one_whose_job_asks_for_its_card_keeps_the_note(house, capsys):
    h = house
    h.room(DEN, ROOM_CH)
    h.watch("shop", "READ_ALONG nothing new")
    h.watch("gate", "READ_ALONG nothing new", "--card")
    said, table = capsys.readouterr().out.splitlines(), jobs.load(h.y.private / jobs.FILE)[0]
    assert (h.y.private / jobs.FILE).read_text().count("\ncard = ") == 1 and (table["shop"].card, table["gate"].card) == (False, True)
    assert [LISTED in x for x in said] == [False, True]
    run = h.told(h.fire("shop"))
    [card] = h.sent(DEN)
    assert card.deleted and not [e for e in card.edits if words.QUIET in e] and card_hows(h.d) == {str(card.id): NOBODY}
    assert (run["result"], run["delivery"], run["message_ids"], run["card"]) == ("output", "delivered", "", 0)
    assert h.answered(f"watch-{run['id']}") == ("answered", "") and h.ledger.cards_open(DEN) == []
    plain = h.told(h.fire("gate"))
    _, note = h.sent(DEN)
    assert not note.deleted and note.edits[-1].split("\n")[0] == QUIET and card_hows(h.d)[str(note.id)] == f"kept: {QUIET}"
    assert (plain["result"], plain["delivery"], plain["message_ids"], plain["card"]) == ("output", "delivered", str(note.id), 1)
    assert h.yerk("jobs", "list") == h.yerk("schedule", "list") == 0
    lines = capsys.readouterr().out.splitlines()
    assert [LISTED in x for x in lines if x.startswith("shop: ")] == [False] * 2 and [LISTED in x for x in lines if x.startswith("gate: ")] == [True] * 2
    rows = {r["name"]: r for r in jobs.schedule_list(h.y.private / jobs.FILE, h.sd)["jobs"]}
    assert rows["gate"]["card"] is True and "card" not in rows["shop"]


def test_t6_a_told_turn_that_has_something_to_say_says_it_whatever_the_key_and_one_that_already_did_answers_with_it(house):
    h = house
    h.room(DEN, ROOM_CH)
    h.watch("shop", "a made-up finding")
    run = h.told(h.fire("shop"))
    card, reply = h.sent(DEN)
    assert card.deleted and "a made-up finding" in reply.content and run["message_ids"] == str(reply.id)
    assert card_hows(h.d) == {str(card.id): "replaced by the reply"}
    h.watch("door", HELD, "--no-card")
    rid = h.fire("door")
    h.held(DEN)
    [mid] = h.send(DEN, ANSWER)
    h.on()
    assert h.told(rid)["message_ids"] == mid and list(card_hows(h.d).values())[-1] == SPOKE


def test_t6_the_key_is_the_runs_own_kept_at_its_making_and_never_read_by_its_jobs_name(house):
    """The job edited in place between its run's making and its telling: the run is told as it was made, both ways."""
    h = house
    h.room(DEN, ROOM_CH)
    file = h.y.private / jobs.FILE
    h.watch("shop", "READ_ALONG nothing new", "--card")
    run = h.told(h.fire("shop", between=lambda: file.write_text(file.read_text().replace("card = true\n", ""))))
    assert run["delivery"] == "delivered" and not h.sent(DEN)[0].deleted and h.sent(DEN)[0].edits[-1].split("\n")[0] == QUIET
    run = h.told(h.fire("shop", between=lambda: file.write_text(file.read_text().replace("deliver = ", "card = true\ndeliver = "))))
    assert run["delivery"] == "delivered" and h.sent(DEN)[1].deleted
    with pytest.raises(ValueError, match="written once"):
        h.ledger.job_run_set(run["id"], card=1)


def test_t6_a_turn_that_took_in_a_message_of_the_owners_keeps_its_note_whatever_the_key(house):
    """A mixed turn: the job's told message and one the owner wrote meanwhile, which must not look unread."""
    h = house
    h.room(DEN, ROOM_CH)
    h.watch("shop", "HOLD_OPEN READ_ALONG nothing new")
    rid = h.fire("shop")
    h.held(DEN)
    assert h.ask(DEN, "701", "and one more thing") == "folded"
    run = h.told(rid)
    card = noted(h, DEN, "701")
    assert run["message_ids"] == str(card.id) and h.answered(f"watch-{rid}") == ("answered", str(card.id))


def test_t6_the_line_that_says_a_finding_is_held_is_owed_to_the_room_so_its_silent_turn_keeps_the_note(house, monkeypatch):
    """Set for others than the room answers now: the room is asked to say one line, not the finding, and that line is owed
    though nobody typed. Held as it is told (Jobs.tell), or as it is written (who the room answers changed in between)."""
    h = house
    room = h.room(DEN, ROOM_CH)
    monkeypatch.setattr(words, "FOUND_HELD", "READ_ALONG " + words.FOUND_HELD)
    h.watch("shop", "a made-up finding")
    job = jobs.load(h.y.private / jobs.FILE)[0]["shop"]
    jobs.stamp(h.y.state, "shop", DEN, "made-for-others", jobs.taken(h.y.state, job.name))
    rid = h.fire("shop")
    until(lambda: h.answered(f"watch-{rid}")[0] == "answered")
    h.ended(DEN)
    noted(h, DEN, f"watch-{rid}")
    assert h.ledger.job_run_get(rid)["delivery"] == words.JOB_HELD
    h.ledger.inbound_add("watch-99", DEN, "watch", HARNESS, 9)
    room.submit(Inbound("watch-99", HARNESS, "READ_ALONG a made-up finding", alone=True, made="made-for-others", held=words.FOUND_HELD))
    h.ended(DEN)
    note = h.sent(DEN)[-1]
    assert not note.deleted and note.edits[-1].split("\n")[0] == QUIET and h.answered("watch-99") == ("answered", str(note.id))


def test_t6_a_told_turn_whose_room_answers_others_by_its_end_is_run_again_for_them_and_says_the_line_they_are_owed(house):
    """Its session was made for those the room answered before someone joined: its silence is not theirs. The message runs again
    for who the room answers now, as any quiet end's does, and there the job, set for others, is the one line."""
    h = house
    h.room("her-room", ROOM_CH)
    h.watch("shop", HELD, room="her-room")
    rid = h.fire("shop")
    h.held("her-room")
    joined(h.y, 41)
    h.on()
    until(lambda: h.answered(f"watch-{rid}")[0] == "answered")
    h.ended("her-room")
    card, theirs, line = h.sent("her-room")                        # the card of their run went as their line came
    assert card.deleted and card_hows(h.d)[str(card.id)] == words.POST_OTHERS and words.FOUND_HELD in line.content and theirs.deleted
    assert h.answered(f"watch-{rid}") == ("answered", str(line.id)) and h.ledger.job_run_get(rid)["delivery"] == words.JOB_HELD


def test_t6_a_told_turn_that_left_no_card_is_not_told_again_by_the_start_after_a_crash_at_its_very_end(house):
    """The daemon died between the turn's end and the run's row: the next start reads that the turn was over, as it reads the kept
    note's row, and tells the finding no second time."""
    h = house
    h.room(DEN, ROOM_CH)
    h.watch("shop", "READ_ALONG nothing new")
    rid = h.told(h.fire("shop"))["id"]
    h.ledger.job_run_set(rid, delivery=jobs.WAITING, message_ids=None)
    h.ledger.inbound_set(f"watch-{rid}", state="running", reply_ids=None)
    y = h.y
    again = jobs.Jobs(y.private, y.state, y.ledger, {}, y.rooms, y.channels, y.room_confs, y.conf, y.workers, units=h.sd)
    h.do(again.reattach())
    h.ended(DEN)
    assert h.ledger.job_run_get(rid)["delivery"] == "delivered" and h.answered(f"watch-{rid}") == ("answered", "")
    assert len(h.sent(DEN)) == 1 and h.ledger.inbound_open() == []


# the key itself
def test_the_key_is_for_a_job_its_room_is_told_of_a_note_or_a_watch_and_false_unless_said():
    note = {"kind": "note", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "Look at the kettle."}
    tell = {"kind": "script", "schedule": "*:00", "tz": "UTC", "room": "r", "command": "true", "deliver": "tell"}
    for raw in (note, tell):
        assert [make_job("k", {**raw, **x}).card for x in ({}, {"card": True}, {"card": False})] == [False, True, False]
        for bad in ("false", 0, 1, "no"):
            with pytest.raises(JobError, match="`card` must be true or false"):
                make_job("k", {**raw, "card": bad})
    for raw in ({**tell, "deliver": "announce"}, {**tell, "deliver": "silent"}, {"kind": "agent", "schedule": "*:00", "tz": "UTC", "room": "r", "message": "m"}):
        assert make_job("k", raw).card is False
        for said in (True, False):
            with pytest.raises(JobError, match="`card` is for a job its room is told of in a turn"):
                make_job("k", {**raw, "card": said})
    assert "read it, nothing to add" in jobs.KEYS["card"] and "card" in jobs.CONTENT


def test_a_due_notes_told_turn_leaves_nothing_either_and_takes_the_key_too(house, capsys):
    h = house
    h.room(DEN, ROOM_CH)
    for name, flags in (("kettle", ()), ("lamp", ("--no-card",)), ("stove", ("--card",))):
        assert h.yerk("schedule", "add", name, "--kind", "note", *flags, "--when", "*:00", "--tz", "UTC", "--what", "READ_ALONG look at it", "--room", DEN) == 0
        run, card = h.told(h.fire(name)), h.sent(DEN)[-1]
        assert (run["exit"], run["result"], run["delivery"]) == ("done", "note", "delivered")
        assert (card.deleted, run["message_ids"]) == ((True, "") if name != "stove" else (False, str(card.id)))
    lines = {x.split(": ")[0]: x for x in jobs.schedule_list(h.y.private / jobs.FILE, h.sd)["lines"]}
    assert [lines[n].endswith(f", note, {LISTED}") for n in ("kettle", "lamp", "stove")] == [False, False, True] and lines["kettle"].endswith(", note")


@pytest.mark.parametrize("sender, by, typed", [(HARNESS, "", False), ("owner", str(OWNER), True), ("person", "41", True),
                                               ("test-webhook", str(HOOK), True), (SEVERAL, SEVERAL, True)])
def test_t7_who_sent_it_decides_so_no_message_yerk_ai_tells_a_room_leaves_the_note_and_every_one_somebody_typed_does(house, sender, by, typed):
    """By construction, never a list of the roads that tell a room: one added later, saying nothing of its card, leaves none."""
    h = house
    room = h.room(DEN, ROOM_CH)
    h.ledger.inbound_add("701", DEN, str(ROOM_CH), sender, 9)
    room.submit(Inbound("701", sender, "READ_ALONG made up", by=by))
    until(lambda: h.answered("701")[0] == "answered")
    h.ended(DEN)
    if typed:
        noted(h, DEN, "701")
    else:
        [card] = h.sent(DEN)
        assert card.deleted and h.answered("701") == ("answered", "") and card_hows(h.d) == {str(card.id): NOBODY}



def test_t7_a_workers_report_held_from_its_room_is_one_line_owed_so_that_turn_alone_keeps_its_card(house, monkeypatch, tmp_path):
    """The report itself: a silent turn on it leaves nothing, its worker's own card being in the room. Held (the room answers others
    than at the worker's start): the fixed line that says so is owed, though nobody typed."""
    h, asked, row = house, [], {"id": "w1", "room": DEN, "report": str(tmp_path / "REPORT.md")}
    h.room(DEN, ROOM_CH)
    monkeypatch.setattr(h.y.workers, "ask", lambda room, msg: asked.append(msg))
    for why in ("", words.HELD_CHANGED):
        monkeypatch.setattr(h.y.workers, "withheld", lambda row, session="", why=why: why)
        assert h.do(h.y.workers.relay(row, {"exit": "done"}, text="a made-up report")) == why
    assert [(m.sender, m.text, m.card) for m in asked] == [(HARNESS, "a made-up report", False), (HARNESS, words.RELAY_HELD, True)]


def test_a_job_without_the_key_holds_the_fingerprint_it_held_before_it_so_no_taking_is_renewed_by_the_upgrade():
    base = {"schedule": "*:00", "tz": "UTC", "room": "r"}
    tell = {**base, "kind": "script", "command": "true", "deliver": "tell", "wakes": 3}
    was = ("kind", "room", "payload", "deliver", "cap", "account", "model", "effort", "addons", "wakes")
    for raw in (tell, {**base, "kind": "note", "message": "m"}, {**base, "kind": "agent", "message": "m"}):
        job = make_job("k", raw)
        assert jobs.fingerprint(job) == hashlib.sha256(json.dumps([[k, getattr(job, k)] for k in was]).encode()).hexdigest()[:16]
    lined = make_job("k", {**base, "kind": "agent", "message": "m", "week_under": 70})
    assert jobs.fingerprint(lined) == hashlib.sha256(json.dumps([[k, getattr(lined, k)] for k in (*was, "week_under")]).encode()).hexdigest()[:16]
    assert jobs.fingerprint(make_job("k", {**tell, "card": True})) != jobs.fingerprint(make_job("k", tell)) == jobs.fingerprint(make_job("k", {**tell, "card": False}))


def test_a_run_made_before_runs_kept_the_key_leaves_none_either(tmp_path):
    """A ledger written before the column: it is added at the open, and a run with none kept is read as a job without the key."""
    db = sqlite3.connect(tmp_path / "l.sqlite")
    db.execute("CREATE TABLE job_runs (id INTEGER PRIMARY KEY, job TEXT, kind TEXT, room TEXT, unit TEXT, planned REAL, fired REAL, ended REAL, "
               "exit TEXT, result TEXT, delivery TEXT, message_ids TEXT, worker TEXT, chars INTEGER, folder TEXT, note TEXT)")
    db.execute("INSERT INTO job_runs (id, job, kind, room, fired) VALUES (1, 'shop', 'script', 'r', ?)", (time.time(),))
    db.commit()
    db.close()
    run = Ledger(tmp_path / "l.sqlite").job_run_get(1)
    assert run["card"] is None and jobs.card_of(run) is False and [jobs.card_of({"card": x}) for x in (0, 1)] == [False, True]


def test_a_page_beside_the_channel_takes_its_typing_mark_away_at_an_end_that_leaves_no_card():
    got = []
    inner = NS(silent=lambda *a, **k: got.append((a, k)) or [])
    assert Mirror(inner, NS(ended=lambda room, inbound: got.append((room, inbound)))).silent(DEN, ["701"], None, key="t1", how=SPOKE) == []
    assert got == [((DEN, ["701"], None, "t1", SPOKE), {}), (DEN, ["701"])]
