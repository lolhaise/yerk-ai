"""Checks what a restart may do with a message it cut, and with the approval word: a message is answered only by a session made
for the audience it was written to, and a turn taken up again has no more authority than the turn that was cut. A message
the room's people changed since is not run again (one line of Yerk's own says so), one from before the ledger kept whom it was
written to is judged by the room's record of whom it answered then, a message run again keeps its first time, and one message
approves once, its run after a restart included. Rooms, people, ids, times and texts are placeholders."""
from __future__ import annotations

import asyncio
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pytest
from fake_channel import ConsoleChannel
from test_discord import Client, Msg, OWNER, ROOM_CH, Room as DiscordRoom
from test_follow_up import one
from test_gates import Rec, call, setup as gates_setup
from test_watch import HELPER, OWN, ROOM, WATCHED, Bot, Past, Spy, Watching

from yerk_ai import ledger as ledgermod, memory, transcribe, transcripts, voice_note, watch, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE, OWNER_AUDIENCE, audience, room_id
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import answers, made_for
from yerk_ai.ledger import Ledger
from yerk_ai.room import HARNESS

NOW = {"privacy": "family", "people": [31]}           # whom the room answers now
OTHERS = {"privacy": "family", "people": [31, 32]}    # whom it answered while someone else was in it too
WROTE = "zebra-quartz ninth-plan"                    # the cut message's words: neither is ever in Yerk's line
BEFORE_VERSION = 3                                    # the ledger's version when these two columns came: they move it not


def notice():
    return f"{words.NOT_DONE} {words.NOT_RUN_OTHERS}"


def record(state, conf, t0):
    """The room's record of whom it answered (memory.heard_now): NOW from its first sighting at t0, OTHERS from an hour on,
    NOW again from two hours on. t0 a whole second, as the record keeps it."""
    rid, at = room_id(ROOM, conf), lambda t: datetime.fromtimestamp(t, timezone.utc)
    memory.heard_now(state, rid, audience(ROOM, NOW), at=at(t0))
    memory.heard_now(state, rid, audience(ROOM, OTHERS), at=at(t0 + 3600))
    memory.heard_now(state, rid, audience(ROOM, NOW), at=at(t0 + 7200))


def restart(tmp_path):
    """The next start's adapter on a room that answers NOW, its own channel and the one it watches, each fetch it makes kept."""
    own, watched = Spy(OWN), Past(WATCHED)
    watched.name, room = "lounge", Watching(tmp_path, NOW)
    dc = DiscordChannel("token", OWNER, [], Ledger(tmp_path / "l.sqlite"), client=Bot(own, watched), state=tmp_path,
                        assistants=frozenset({HELPER}))
    dc.add_room(OWN, room, watch=WATCHED)
    fetched: list[int] = []
    for ch in (own, watched):
        def fetch(mid, ch=ch):
            fetched.append(mid)
            return _found(ch, mid)
        ch.fetch_message = fetch
    return dc, room, own, watched, fetched


async def _found(ch, mid):
    return ch.old[mid]


# (what the row is, its channel, its state and attempts, its own audience: "now", "others" or none, the record: "on" or
#  none, its time from the record's first sighting in seconds, whether it runs)
ROWS = [
    ("written to whom it answers now", "own", ("running", 1), "now", None, 0, True),
    ("written to others", "own", ("running", 1), "others", None, 0, False),
    ("written to others, in the watched channel, never run yet", "watched", ("received", 0), "others", None, 0, False),
    ("written to whom it answers now, in the watched channel", "watched", ("running", 1), "now", None, 0, True),
    ("from before the column, the record says now's then", "own", ("running", 1), None, "on", 1800.4, True),
    ("from before the column, the record says others' then, never run yet", "own", ("received", 0), None, "on", 5400.4, False),
    ("from before the column, at a change's own second", "own", ("running", 1), None, "on", 3600.4, False),
    ("from before the column, no record", "own", ("running", 1), None, None, 1800.4, False),
    ("from before the column, before the record's first sighting", "own", ("running", 1), None, "on", -1800.0, False),
]


@pytest.mark.parametrize("what, where, state, stamp, rec, at, runs", ROWS, ids=[r[0] for r in ROWS])
def test_a_message_cut_by_a_restart_runs_again_only_where_the_room_answers_whom_it_was_written_to(tmp_path, what, where, state,
                                                                                                 stamp, rec, at, runs):
    """T2: recover over (the row's audience, the room's now): the same, it runs (held, in the watched channel); another, it is
    ended abandoned, Yerk's own line posted in the room naming nothing of it, nothing handed over or held, nothing fetched. A
    row with none (from before the column) is judged by whom the room answered at its time on its record; a change's own
    second, no record, or a time before the record began: ended the same way."""
    dc, room, own, watched, fetched = restart(tmp_path)
    t0 = int(time.time()) - 3 * 3600
    if rec:
        record(tmp_path, room.conf, t0)
    ch, cid = (own, OWN) if where == "own" else (watched, WATCHED)
    kept = {"now": audience(ROOM, NOW), "others": audience(ROOM, OTHERS), None: ""}[stamp]
    dc.ledger.inbound_add("901", ROOM, str(cid), "person", len(WROTE), **({"audience": kept} if kept else {}))
    dc.ledger.inbound_set("901", state=state[0], attempts=state[1], received=t0 + at)
    ch.old[901] = Msg(ch, 901, WROTE, author=31, name="Sam Placeholder")
    asyncio.run(dc.recover(cid, room))
    held = dc.held.get(ROOM)
    ran = [g.id for g in room.got] + (list(held.msgs) if held else [])
    row, posted = dc.ledger.inbound_get("901"), [c for k, c in own.writes if k == "send"]
    if runs:
        assert ran == ["901"] and fetched == [901] and posted == [] and row["state"] in ("received", "running"), what
        return
    assert ran == [] and fetched == [] and row["state"] == "abandoned" and row["note"] == "who the room answers changed", what
    assert posted == [notice()] and watched.writes == [], what
    assert not any(w in posted[0] for w in (*WROTE.split(), "Sam", "Placeholder")), what   # nothing of it or its author,
    assert not any(c.isdigit() for c in posted[0]), what                                    # nor an id or a time


def test_take_stamps_a_message_with_whom_the_room_answers_and_a_harness_row_with_none(tmp_path):
    """T2 (item 2): take ledgers a person's and the owner's message with whom the room answers as it comes in (config.audience of
    its conf), in its own channel and the one it watches; the room's own ask there (a harness row) keeps none."""
    dc, room, own, watched, _ = restart(tmp_path)
    asyncio.run(dc.take(room, Msg(own, 911, "hello", author=OWNER)))
    asyncio.run(dc.take(room, Msg(watched, 912, "hello there", author=OWNER)))
    dc.ledger.inbound_add("913", ROOM, str(WATCHED), HARNESS, 5)                      # the ask's row, as `ask` writes it
    assert [dc.ledger.inbound_get(m)["audience"] for m in ("911", "912", "913")] == [audience(ROOM, NOW)] * 2 + [None]


def test_a_message_run_again_keeps_its_rows_time_of_receipt(tmp_path):
    """T3: the message a restart hands the room again is stamped with its row's time of receipt, never the re-submit's."""
    dc, room, own, _, _ = restart(tmp_path)
    dc.ledger.inbound_add("921", ROOM, str(OWN), "owner", 5, audience=audience(ROOM, NOW))
    first = time.time() - 600
    dc.ledger.inbound_set("921", state="running", attempts=1, received=first)
    own.old[921] = Msg(own, 921, "what was the plan", author=OWNER)
    asyncio.run(dc.recover(OWN, room))
    assert [g.id for g in room.got] == ["921"] and room.got[0].received == pytest.approx(first, abs=1e-6)


def approvals(y):
    """{what each approved hold held: the message id whose word approved it} ("" for a row that keeps none, as on main)."""
    return {r["what"]: r.get("word_id") or "" for r in y.ledger._select("SELECT * FROM approvals WHERE approved > 0", ())}


def hold(y, what, at, rule="push"):
    hid = y.ledger.hold_add("example-room", rule, what, 0)
    y.ledger._update("approvals", "id", hid, {"held": at})
    return hid


def word_run_again(tmp_path, text, holds, after=None, conf=None):
    """The owner's `text` (message 931) said in a turn, `holds` [(what, seconds before it, rule)] made before it, approving what
    it approves; `after` (what, rule), a hold made later in that turn; the daemon stops, the row left running as Room.shutdown
    leaves it; the next start (a new daemon on the same state: nothing in memory) runs recover, whose _reopen hands the message
    to the room again, and its hook reads that Inbound as the word. (what the first run approved, what stands after the second)."""
    y, room, _ = gates_setup(tmp_path, conf)
    said = time.time() - 60
    for what, t, rule in holds:
        hold(y, what, said - t, rule)
    y.ledger.inbound_add("931", "example-room", str(ROOM_CH), "owner", len(text), audience=audience("example-room", room.conf))
    y.ledger.inbound_set("931", received=said)
    room.busy, room.turn_key, room.inflight = True, "tk-1", [one("owner", str(OWNER), "931", text)]
    room.inflight[0].received = said
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": text})
    first = approvals(y)
    if after:
        hold(y, after[0], said + 30, after[1])
    y.ledger.inbound_set("931", state="running", attempts=1)
    y2 = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y2.gates, room2 = y.gates, y2.add_room("example-room", Rec())
    dc = DiscordChannel("token", OWNER, [], y2.ledger, client=Client(), state=tmp_path)
    adapter = DiscordRoom(tmp_path)
    adapter.name, adapter.conf = "example-room", room2.conf
    dc.add_room(ROOM_CH, adapter)
    dc.client.chans[ROOM_CH].old[931] = Msg(dc.client.chans[ROOM_CH], 931, text)
    asyncio.run(dc.recover(ROOM_CH, adapter))
    assert [g.id for g in adapter.got] == ["931"]
    room2.busy, room2.turn_key, room2.inflight = True, "tk-2", list(adapter.got)
    call(y2, {"hook_event_name": "UserPromptSubmit", "prompt": adapter.got[0].text})
    return first, approvals(y2)


def test_an_approve_run_again_after_a_restart_approves_nothing_more_with_two_holds_open_before_it(tmp_path):
    """T4: the word approved the newer of two holds made before it; run again at the next start it approves nothing more."""
    first, then = word_run_again(tmp_path, "approve", [("push a", 30, "push"), ("push b", 20, "push")])
    assert set(then) == set(first) == {"push b"} and first == {"push b": "931"}


def test_an_approve_that_approved_nothing_never_approves_a_hold_made_after_it_when_run_again(tmp_path):
    """T4: a word said with nothing held, a hold made after it in the same turn: its run after the restart keeps the word's own
    time, so that hold, which nobody had read when the word was written, is never approved by it (no approval kept its id)."""
    first, then = word_run_again(tmp_path, "approve", [], after=("push later", "push"))
    assert first == {} and then == {}


def test_a_go_ahead_run_again_after_a_restart_never_releases_a_hold_made_after_it(tmp_path):
    """T4, the go-ahead in an owner's room: it released the one email held before it; another held later in that turn is never
    released by its run after the restart. A pin on main too: Ledger.go_ahead reads its message's own row for its time."""
    first, then = word_run_again(tmp_path, "send it", [("an email", 20, "email-out")], after=("another email", "email-out"))
    assert set(then) == set(first) == {"an email"} and first == {"an email": "931"}


def test_one_message_approves_once_whichever_branch_reads_it_when_the_word_is_a_go_ahead_too(tmp_path):
    """T4, the go-ahead's branch: with the owner's word one a go-ahead reads too ("go"), the message approved the newer of two
    emails held before it by the word; run again, the word's branch passes it by (its id on the approval) and so must the
    go-ahead's, which would release the older one, the one hold left waiting."""
    first, then = word_run_again(tmp_path, "go", [("email a", 30, "email-out"), ("email b", 20, "email-out")], conf={"word": "go"})
    assert set(then) == set(first) == {"email b"} and first == {"email b": "931"}


def test_a_go_ahead_whose_id_an_approval_keeps_releases_nothing_more_in_the_next_daemon(tmp_path):
    """T4, the go-ahead's branch by itself: the restart's road hands a message that ran back with its restart line, which no
    go-ahead reads as one, so this pins the branch's own read of word_id for any road that hands it back as written. The
    first daemon's go-ahead released the one email held before it; in the next daemon (nothing in memory) the same message,
    as written, with another email left open from before it, releases nothing."""
    first, then = go_ahead_again(tmp_path)
    assert set(then) == set(first) == {"an email"} and first == {"an email": "951"}


def go_ahead_again(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    y, room, _ = gates_setup(tmp_path)
    said = time.time() - 60
    hold(y, "an email", said - 20, rule="email-out")
    y.ledger.inbound_add("951", "example-room", str(ROOM_CH), "owner", 7, audience=audience("example-room", room.conf))
    y.ledger.inbound_set("951", received=said)
    room.busy, room.turn_key, room.inflight = True, "tk-1", [one("owner", str(OWNER), "951", "send it")]
    room.inflight[0].received = said
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "send it"})
    first = approvals(y)
    hold(y, "an older email", said - 10, rule="email-out")                          # open, from before the message
    y2 = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y2.gates, room2 = y.gates, y2.add_room("example-room", Rec())
    room2.busy, room2.turn_key, room2.inflight = True, "tk-2", [one("owner", str(OWNER), "951", "send it")]
    room2.inflight[0].received = said
    call(y2, {"hook_event_name": "UserPromptSubmit", "prompt": "send it"})
    return first, approvals(y2)


NEW = (("inbound", "audience"), ("approvals", "word_id"))


def before_this_build(m):
    """The ledger code before these two columns, as a deploy rolled back runs it: ADDED and INBOUND without them, its own steps."""
    m.setattr(ledgermod, "ADDED", {t: {c: k for c, k in cols.items() if (t, c) not in NEW} for t, cols in ledgermod.ADDED.items()})
    m.setattr(ledgermod, "INBOUND", tuple(c for c in ledgermod.INBOUND if c != "audience"))
    m.setattr(ledgermod, "MIGRATIONS", [x for x in ledgermod.MIGRATIONS if x[0] <= BEFORE_VERSION])


def columns(path, table):
    db = sqlite3.connect(path)
    try:
        return {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
    finally:
        db.close()


def old_row(led, mid):
    """An inbound row as the code before writes it: its own columns alone."""
    led._insert("inbound", {"message_id": mid, "room": "r", "channel": "c", "sender": "owner", "received": time.time(), "chars": 1,
                            "state": "received", "created": None})


def test_the_ledger_gains_the_two_columns_by_itself_keeps_its_version_and_the_code_before_still_opens_it(tmp_path, monkeypatch):
    """T1: a ledger from before this build, opened once: inbound.audience and approvals.word_id are there, its old rows empty,
    its version unchanged (no step of MIGRATIONS: a step would make the code before refuse it). The way back: that ledger,
    opened again by code that does not know them, opens, reads and writes as before."""
    path = tmp_path / "l.sqlite"
    with monkeypatch.context() as m:
        before_this_build(m)
        old = Ledger(path)
        old_row(old, "m-1")
        hid = old.hold_add("r", "push", "a push", 0)
        old._update("approvals", "id", hid, {"approved": time.time(), "approved_by": "owner"})
        v = old.version()
        old.close()
    assert v == BEFORE_VERSION and "audience" not in columns(path, "inbound") and "word_id" not in columns(path, "approvals")
    new = Ledger(path)
    assert "audience" in columns(path, "inbound") and "word_id" in columns(path, "approvals")
    assert new.version() == v and new.migrated == []
    assert new.inbound_get("m-1")["audience"] is None and new.approval(hid)["word_id"] is None
    new.inbound_add("m-2", "r", "c", "owner", 1, audience="0123456789abcdef")
    new.hold_add("r", "push", "another push", 0)
    assert new.approve("r", "owner", 1800.0, word="m-2")["what"] == "another push" and new.word_used("m-2")
    new.close()
    with monkeypatch.context() as m:                  # the way back
        before_this_build(m)
        back = Ledger(path)
        assert back.version() == v and back.migrated == [] and back.inbound_get("m-2")["audience"] == "0123456789abcdef"
        old_row(back, "m-3")
        back.inbound_set("m-1", state="answered")
        hid3 = back.hold_add("r", "push", "a third push", 0)
        back._update("approvals", "id", hid3, {"approved": time.time(), "approved_by": "owner"})
        assert back.inbound_get("m-3")["state"] == "received" and back.inbound_get("m-1")["state"] == "answered"
        assert back.approval(hid3)["approved_by"] == "owner" and back.approval(hid3)["word_id"] is None
        back.close()


def i1(tmp_path):
    """A session is resumed only for the audience it was made for (engine.answers over its row's made_for)."""
    row = {"session_id": "s-1", "audience_for": "s-1", "audience": audience(ROOM, OTHERS)}
    assert not answers(made_for(row), audience(ROOM, NOW)) and answers(made_for(row), audience(ROOM, OTHERS))
    assert not answers("", audience(ROOM, NOW)) and answers("", OWNER_AUDIENCE)


def i2(tmp_path):
    """A message waiting for one audience is not handed to a session of another."""
    dc, room, own, _, fetched = restart(tmp_path)
    dc.ledger.inbound_add("941", ROOM, str(OWN), "person", 5, audience=audience(ROOM, OTHERS))
    own.old[941] = Msg(own, 941, WROTE, author=31)
    asyncio.run(dc.recover(OWN, room))
    assert room.got == [] and fetched == [] and dc.ledger.inbound_get("941")["state"] == "abandoned"


def i3(tmp_path):
    """Nothing a restart re-sends reaches a room whose people changed since: a reply's part made for the others stays unposted."""
    dc, room, own, _, _ = restart(tmp_path)
    dc.ledger.delivery_plan("r1:0", ROOM, "reply", WROTE, "942", audience=audience(ROOM, OTHERS))
    asyncio.run(dc.recover(OWN, room))
    assert not any(WROTE in str(c) for _, c in own.writes) and dc.ledger.deliveries_of(ROOM, "r1")[0]["state"] == "failed"


def i4(tmp_path):
    """A turn run again has no more authority than the turn that was cut: its word approves once, whichever branch reads it."""
    (word := tmp_path / "word").mkdir()
    first, then = word_run_again(word, "go", [("email a", 30, "email-out"), ("email b", 20, "email-out")], conf={"word": "go"})
    assert set(then) == set(first) == {"email b"} and first == {"email b": "931"}
    first, then = go_ahead_again(tmp_path / "go-ahead")
    assert set(then) == set(first) == {"an email"} and first == {"an email": "951"}


INVARIANTS = [("I1 a session is resumed only for the audience it was made for", i1),
              ("I2 a message waiting for one audience is not handed to a session of another", i2),
              ("I3 nothing a restart re-sends reaches a room whose people changed since", i3),
              ("I4 a turn run again has no more authority than the turn that was cut", i4)]


@pytest.mark.parametrize("name, check", INVARIANTS, ids=[n.split()[0] for n, _ in INVARIANTS])
def test_the_restart_invariants_hold_one_row_each(tmp_path, name, check):
    """T5: the invariants, one row each (I1 and I3 pins: they held before this build)."""
    check(tmp_path)


def test_in_a_room_with_people_a_turn_of_the_harness_alone_gives_no_owner_yes(tmp_path, monkeypatch):
    """T6: in a room that answers people, owner_yes reads as given only in a turn that holds the owner's own message: a turn of
    the harness's messages alone (a relay, a job's result) gives none, nor one with a person's; nor, since Dec 17, in an owner's
    room, on the model's word alone. Each of the four tools that take it: transcribe, watch, transcripts, voice_note."""
    y, room, tools = paid(tmp_path, monkeypatch)
    relay, job = one(HARNESS, "", "relay-1", "a worker's report"), one(HARNESS, "", "job-1", "a job's result")
    turns = [("people", "the harness's alone", [relay, job], False),
             ("people", "the harness's and the owner's", [relay, one("owner", str(OWNER), "m-1", "yes, go ahead")], True),
             ("people", "the harness's and a person's", [relay, one("person", "31", "p-1", "yes, go ahead")], False),
             ("owner", "the harness's alone", [relay, job], False),
             ("owner", "the harness's and the owner's", [relay, one("owner", str(OWNER), "m-1", "yes, go ahead")], True)]
    owners = dict(room.conf)
    for name, call_tool in tools:
        for kind, what, turn, given in turns:
            room.conf.clear()
            room.conf.update(owners if kind == "owner" else {**owners, **NOW})
            room.busy, room.inflight = True, turn
            assert call_tool() is given, (name, kind, what)


def test_in_the_owners_room_a_turn_only_yerk_opened_takes_the_yes_by_words_of_theirs_on_file_there_and_by_no_other(tmp_path, monkeypatch, caplog):
    """The model's word was enough there: a job's result could carry a paid call past its limit on a yes nobody gave. It is tied
    now to a message the owner wrote in this room in the last 14 days, read from the day log so that it outlives a restart, and
    the log names it. Each of the four tools."""
    caplog.set_level("INFO", logger="yerk")
    y, room, tools = paid(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc)

    def filed(mid, role, text, days=1.0, where="example-room", **k):
        assert y.daily.capture(where, mid, role, text, when=now - timedelta(days=days), **k)
    filed("901", "owner", "Yes,  run the\nwhole lot tonight")
    filed("902", "yerk", "shall I go on past the limit with it")
    filed("903", "person", "sure, spend what it takes", who="sam")
    filed("904", "note", "the owner is fine with the cost of it")
    filed("905", "owner", "hear the three long ones too", where="another-room")
    filed("906", "owner", "do every video they ever made", days=15.5)
    filed("907", "owner", "take the long road with these")
    filed("907", "owner", "leave these alone for now", edited=True)
    relay = one(HARNESS, "", "relay-1", "ready: do I go on with the rest of them")
    said = {"": False, "go ahead": False, "run the": False,                                            # the model's word alone; two words
            "go on with the rest of them": False, "go on past the limit": False,                       # Yerk's own, in this turn and on file
            "spend what it takes": False, "fine with the cost": False,                                 # a person's; the room's own note
            "the three long ones": False, "every video they ever made": False,                         # another room's; past the 14 days
            "take the long road": False, "leave these alone": True,                                    # as the message reads since its edit
            "yes, run THE whole lot": True}                                                            # over a line break, spacing and case aside
    person = [relay, one("person", "31", "p-1", "run the whole lot tonight")]
    for name, call_tool in tools:
        for words_, given in said.items():
            room.busy, room.inflight = True, [relay]
            caplog.clear()
            assert call_tool(words_) is given, (name, words_)
            line, = [r.getMessage() for r in caplog.records if "an owner_yes in a turn only Yerk opened" in r.getMessage()]
            assert line.rpartition(" ")[2] == ("901" if "run" in words_ else "907") if given else "not taken" in line, (name, words_, line)
            room.inflight = person
            assert call_tool(words_) is False, (name, "a person's message in the turn", words_)


def paid(tmp_path, monkeypatch):
    """(the daemon, its one room, the four tools that take an owner_yes as (name, its call with `said`)), each claiming the yes and
    answering whether it was taken; nothing is heard, spoken, pulled or paid."""
    asked: list[bool] = []

    def heard(audio, openai_key, groq_key, book, owner_yes=False, meta_key=None, gemini_key=None, **_):
        asked.append(owner_yes)
        return {"ok": False, "error": "over the cap" if not owner_yes else "heard"}

    def spoke(script, name, folder, private, key, book, owner_yes=False, **_):
        asked.append(owner_yes)
        return {"ok": False, "error": "over the cap" if not owner_yes else "spoken"}

    async def nothing(*a, **k):
        return None
    monkeypatch.setattr(transcribe, "run", heard)
    monkeypatch.setattr(voice_note, "run", spoke)
    monkeypatch.setattr(watch, "run", lambda url, frames, root, hear, home=None, see=None: (hear(root / "v.mp4", None), ({"ok": False, "error": "x"}, 0.0))[1])
    monkeypatch.setattr(transcripts, "estimate", lambda todo, name: 5.0)
    monkeypatch.setattr(transcripts, "engine", lambda *keys: ("groq", "placeholder"))
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    room = y.add_room("example-room", ConsoleChannel())
    monkeypatch.setattr(y, "transcripts_run", nothing)
    (inbox := tmp_path / "rooms" / "example-room" / "work" / "inbox" / "5").mkdir(parents=True)
    (inbox / "memo.ogg").write_bytes(b"OggS")
    link = "https://x.com/example_user/status/1001"

    def over(r):                                  # the gate's refusal, its figures said in an owner's room, not in one with people
        return r.get("error") in {t.format(n=1, minutes=round(transcripts.GUESS / 60), usd=5.0, engine="groq/" + transcribe.PASSES["groq"][1])
                                  for t in (words.TRANSCRIPTS_OVER_GATE, words.TRANSCRIPTS_OVER_GATE_PEOPLE)}
    return y, room, [
        ("transcribe", lambda said="": asyncio.run(y.tool_transcribe("example-room", str(inbox / "memo.ogg"), True, said)) and asked.pop()),
        ("watch", lambda said="": asyncio.run(y.tool_watch("example-room", link, 1, True, said=said)) and asked.pop()),
        ("voice_note", lambda said="": asyncio.run(y.tool_voice_note("example-room", "a short script", "", True, said)) and asked.pop()),
        ("transcripts", lambda said="": (y.transcribing.clear(), not over(asyncio.run(y.tool_transcripts("example-room", "", [link], True, said=said))))[1])]
