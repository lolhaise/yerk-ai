"""Checks a follow-up: a message that comes in while a room is writing a reply. Claude Code taking it into the running reply
marks it on the sender's own message (taken), a message queued behind the turn is marked waiting until it is written, the
line ahead of a fold says who sent it by class and to turn to it now, and the Stop rule passes a fold a `send` answered after
it was taken in. Rooms, people, ids and texts are placeholders."""
from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace

import pytest
from fake_channel import ConsoleChannel
from test_discord import HOOK, OWNER, PERSON, ROOM_CH, Client, Msg, Room as DiscordRoom, run
from test_room import Chan, env, sent_by, until, wait_idle  # noqa: F401  (env: the room fixture)

from yerk_ai import room as roommod, transcribe, transcripts, voice_note, watch, words
from yerk_ai.accounts import Account
from yerk_ai.channels import discord as dmod
from yerk_ai.channels.discord import ACK, DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import Turn
from yerk_ai.ledger import Ledger
from yerk_ai.room import HARNESS, Inbound

WRONG = "The ops team opened it on the 3rd."


class Marked(Chan):
    """The room tests' channel with each mark asked of it kept, in order: (taken, waiting or unwait, the message's id)."""
    def __init__(self):
        super().__init__()
        self.marks: list[tuple[str, str]] = []

    def taken(self, room, message_id):
        self.marks.append(("taken", message_id))

    def waiting(self, room, message_id):
        self.marks.append(("waiting", message_id))

    def unwait(self, room, message_id):
        self.marks.append(("unwait", message_id))


def written(room, first, *folds):
    """A new result on `first` (the owner's) with each of `folds` ((id, sender, text)) written into it a second apart, as the
    room writes them (Room._write), the state reset as a turn's start resets it; no replay seen yet."""
    room.pending.clear()
    room.busy, room.turn_key, room.inflight, room.folds, room.took, room.fold_bounced = True, "tk-1", [], [], {}, False
    room.rp = SimpleNamespace(send=lambda text: 0.0)
    one = Inbound("m1", first[0], first[1])
    room._write(one)
    later = [Inbound(mid, who, text, received=one.received + i + 1) for i, (mid, who, text) in enumerate(folds)]
    for m in later:
        room._write(m, folded=True)
    room.rp = None
    return one, later


def replay(room, turn, text, at=None):
    """Claude Code's replay of `text` as the stream gives it, seen by the room's reader (Turn.observe, then Room._on_event)."""
    ev = {"type": "user", "isReplay": True, "message": {"role": "user", "content": text}}
    turn.observe(time.time() if at is None else at, ev)
    room._on_event(turn, ev)


def test_a_fold_is_marked_taken_once_at_its_replay_never_at_its_write_and_a_relay_s_never(env):  # noqa: F811
    """T1: the mark rides Claude Code's replay of the fold, once, however often a replay carries it; a fold never replayed
    and a relay's fold (no post of its own) get none."""
    make, _, _ = env
    chan = Marked()
    room = make(chan)
    one, (two, three, relay) = written(room, ("owner", "first"), ("2", "owner", "second"), ("3", "owner", "third"),
                                       ("relay-4", HARNESS, "a line of the harness"))
    assert chan.marks == []                                    # written: nothing yet
    turn = Turn(started=time.time())
    replay(room, turn, one.sent)
    assert chan.marks == []                                    # the turn's own message: no fold
    replay(room, turn, two.sent, at=1000.0)
    assert chan.marks == [("taken", "2")] and room.took == {"2": 1000.0}
    replay(room, turn, f"{three.sent}\n{relay.sent}")          # one replay carrying the third and the relay's
    assert chan.marks == [("taken", "2"), ("taken", "3")] and set(room.took) == {"2", "3", "relay-4"}
    replay(room, turn, two.sent)                               # a second replay of the second: no second mark
    assert chan.marks == [("taken", "2"), ("taken", "3")] and room.took["2"] == 1000.0
    _, (late,) = written(room, ("owner", "first"), ("5", "owner", "fifth"))
    turn = Turn(started=time.time())
    replay(room, turn, room.inflight[0].sent)
    assert ("taken", "5") not in chan.marks and late.id not in room.took    # written, never replayed: no mark


def test_the_discord_marks_go_on_its_own_messages_alone(tmp_path):
    """T1, T2 at the adapter: TAKEN beside the eyes, WAIT on and off in the order asked; a relay's id, no Discord message,
    takes none, as at the reply."""
    client = Client()
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path)
    d.add_room(ROOM_CH, DiscordRoom(tmp_path), people=frozenset())
    for mid in ("5", "6"):                             # ledgered as take ledgers each: a mark goes on its own channel alone
        d.ledger.inbound_add(mid, "test-room", str(ROOM_CH), "owner", 5)

    async def go():
        d.loop = asyncio.get_running_loop()
        d.taken("test-room", "relay-4")
        d.taken("test-room", "5")
        d.waiting("test-room", "6")
        d.unwait("test-room", "6")
        await asyncio.sleep(0.1)
    run(go())
    assert client.chans[ROOM_CH].reactions == [(5, "+", dmod.TAKEN), (6, "+", dmod.WAIT), (6, "-", dmod.WAIT)] and dmod.TAKEN != ACK


def test_a_message_queued_behind_a_turn_is_marked_waiting_until_its_own_turn_writes_it(env, end_turn):  # noqa: F811
    """T2: queued while another's turn runs: waiting at once, unwait as its own turn writes it, never a mark on the harness's."""
    make, ledger, _ = env
    chan = Marked()
    room = make(chan)
    assert sent_by(room, ledger, "1", "alex", "SLOW first") == "started"
    until(lambda: room.reading)
    assert sent_by(room, ledger, "2", "beta", "second") == "queued"
    assert sent_by(room, ledger, "3", HARNESS, "a note", alone=True) == "queued"
    assert chan.marks == [("waiting", "2")]
    end_turn()
    wait_idle(room)
    assert chan.marks == [("waiting", "2"), ("unwait", "2")] and not room.waited
    assert [ids for _, ids in chan.replies] == [["1"], ["2"], ["3"]]
    room.rp.close()


def test_the_fold_s_line_names_its_sender_by_class_and_says_to_turn_to_it_now(env):  # noqa: F811
    """T3: the owner's fold and a person's, each with its class word and no name, and the line's four points; a watched
    channel's message folds with no line, its own line saying how it is answered."""
    make, _, _ = env
    room = make(Chan())
    _, (own, theirs, there) = written(room, ("owner", "first"), ("2", "owner", "41"), ("3", "person", "what about Dana?"),
                                      ("4", "owner", words.SENT_THERE.format(who="Helper", channel="elsewhere", quiet=words.NO_REPLY)))
    line, text = own.sent.split("\n\n", 1)
    assert line.startswith(f"[{words.OWNER} sent this 1 s after the message above") and text == "41"
    assert theirs.sent.startswith(f"[{words.A_PERSON} sent this 1 s after") and "Dana" not in theirs.sent.split("\n\n")[0]
    for point in ("can see it reached you", "Turn to it now, before your next step", "change course", "`send`", "Name it"):
        assert point in line, point
    assert there.sent == there.text and there not in room.folds


def test_a_fold_a_send_answered_after_it_was_taken_in_passes_and_one_answered_only_before_still_bounces(env):  # noqa: F811
    """T4: the reply covering the fold names none of it, but a `send` of the turn posted at or after its take-in carries its
    number: it was answered. A send posted before the take-in (an answer to something else) never counts."""
    make, ledger, _ = env
    room = make(Chan())

    def sent(n, body, at):
        ledger.delivery_plan(f"tk-1-s{n}", "r", "send", body=body)
        ledger.delivery_set(f"tk-1-s{n}", state="sent", sent=at)

    one, (fold,) = written(room, ("owner", "who opened EX-40?"), ("2", "person", "41"))
    turn = Turn(started=900.0)
    replay(room, turn, one.sent, at=900.0)
    replay(room, turn, fold.sent, at=1000.0)
    sent(1, "EX-41 was the one: the ops team, on the 3rd.", 999.0)     # before the take-in
    assert room.fold_check(False, WRONG)[0] == words.FOLD.format(text="41")
    room.fold_bounced = False
    sent(2, "On it: EX-41, not 40.", 1000.5)                            # after it
    sent(3, "unrelated", 1001.0)
    assert room.fold_check(False, WRONG) is None
    assert ledger.sends("tk-1", 1000.0) == ["On it: EX-41, not 40.", "unrelated"] and ledger.sends("", 0) == []


# part 2: the owner's message reaches the running reply in any room; one person's never joins another's turn

def one(sender, by="", mid="m", text="a placeholder message"):
    """A message from `sender` (for a person, `by`: which one), as the adapter hands it."""
    m = Inbound(mid, sender, text)
    m.by = by                                          # set after: main's Inbound has no `by`, so its run reads each test's own red
    return m


@pytest.mark.parametrize("turn, msg, joined, folded", [
    (["owner"], "owner", True, True),
    (["owner"], ("person", "p1"), False, False),
    ([("person", "p1")], ("person", "p1"), True, True),
    ([("person", "p1")], ("person", "p2"), False, False),            # two people of one room: never one turn
    ([("person", "p1")], "owner", False, True),                      # the owner's, into a person's turn: folded, never batched
    (["test-webhook"], ("person", "p1"), False, False),
    (["owner"], HARNESS, True, True), ([("person", "p1")], HARNESS, True, True),
    ([HARNESS], ("person", "p1"), True, True), ([], "owner", True, True), ([HARNESS], "test-webhook", True, True),
    ([("person", "several")], ("person", "several"), False, False),  # two holds each merged from several people (SEVERAL)
])
def test_joins_and_folds_into_by_the_turn_s_first_sender_and_the_message_s(turn, msg, joined, folded):
    """T5: joins compares who sent it by key (the class, and for a person which person); folds_into adds the owner's
    message into any turn."""
    def made(x):
        return one(*x) if isinstance(x, tuple) else one(x)
    t, m = [made(x) for x in turn], made(msg)
    assert (roommod.joins(m, t), roommod.folds_into(m, t)) == (joined, folded)


def test_a_discord_message_carries_its_author_and_a_site_its_webhook(tmp_path):
    """T5's input: the adapter sets Inbound.by at intake, a person's author id, a webhook's id for a webhook."""
    client, got = Client(), DiscordRoom(tmp_path)
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path)
    d.add_room(ROOM_CH, got, people=frozenset({PERSON}))
    ch = client.chans[ROOM_CH]
    for mid, kw in ((5, {"author": PERSON}), (6, {"webhook_id": HOOK}), (7, {})):
        run(d.on_message(Msg(ch, mid, "hi", **kw)))
    assert [(m.sender, m.by) for m in got.got] == [("person", str(PERSON)), ("test-webhook", str(HOOK)), ("owner", str(OWNER))]


def test_the_owner_s_message_folds_into_a_person_s_running_turn_and_one_reply_covers_both(env):  # noqa: F811
    """T6: a person's turn running, the owner's message is written into it (on main: queued), with its line."""
    make, ledger, _ = env
    chan = Marked()
    room = make(chan)
    assert sent_by(room, ledger, "1", "person", "SLOW first") == "started"
    until(lambda: room.reading)
    assert sent_by(room, ledger, "2", "owner", "and the owner's line") == "folded"
    wait_idle(room)
    assert [ids for _, ids in chan.replies] == [["1", "2"]] and ledger.inbound_get("2")["folded"] == 1
    assert chan.marks == [("taken", "2")]
    room.rp.close()


def test_a_person_s_message_then_the_owner_s_waiting_at_a_turn_s_end_are_never_one_batch(env):  # noqa: F811
    """T6b: what a turn's batch takes keeps joins: the owner's message waiting behind a person's never starts in the
    person's batch; the drain writes it into that turn as a fold, with its line, and the second person's waits."""
    make, ledger, _ = env
    chan = Chan()
    room = make(chan)
    batches, turn = [], room._turn
    room._turn = lambda batch: (batches.append([m.id for m in batch]), turn(batch))[1]
    room.busy = True                                   # held (a start, a compaction): all three wait
    for mid, who, by in (("1", "person", "31"), ("2", "owner", ""), ("3", "person", "41")):
        ledger.inbound_add(mid, "r", "c", who, 5)
        assert room.submit(one(who, by, mid, f"message {mid}")) == "queued"
    room._run()
    assert batches == [["1"], ["3"]] and [ids for _, ids in chan.replies] == [["1"], ["2"], ["3"]]
    assert ledger.inbound_get("2")["folded"] == 1 and not ledger.inbound_get("3")["folded"]
    assert words.FOLDED_OWNER_IN in room.seen["message 2"].sent
    room.rp.close()


MIXED = [one("person", "31", "p-1", "hello there")]                  # a person's turn, the owner's message folded in after it
HOOKED = [one("test-webhook", "55", "t-1", "hello there")]          # a test webhook's turn, the same


def turns(owner_text):
    """The turns T7 and T9 read: (name, messages, whether it is the owner's own)."""
    own = one("owner", str(OWNER), "m-9", owner_text)
    return [("mixed", [*MIXED, own], False), ("test webhook", [*HOOKED, own], False), ("person only", [*MIXED], False),
            ("owner's own", [own], True)]


def test_what_needs_the_owner_s_own_turn_is_refused_in_a_mixed_turn_and_runs_in_the_owner_s(tmp_path):
    """T7: people (add, drop, site), texting's change, new_room and config each read owner_said, which reads the owner's
    message only in a turn that is the owner's own (Room.owner_turn): refused with their own NOT_SAID line in a turn
    holding a person's or a test webhook's message, run in the owner's own."""
    from test_gates import setup
    from test_people import ASK as PEOPLE_ASK, start
    from test_texting_people import ORDER, daemon
    for sub in ("people", "texting", "gates"):
        (tmp_path / sub).mkdir()
    y, _, _, her, _ = start(tmp_path / "people")
    _, trooms, _, texting = daemon(tmp_path / "texting")
    gy, groom, _ = setup(tmp_path / "gates")
    said = "make a room for my friend please"
    calls = [
        ("people add", her, PEOPLE_ASK, lambda s: asyncio.run(y.tool_people("her-room", "add", "501", s)), words.PEOPLE_NOT_SAID),
        ("people drop", her, PEOPLE_ASK, lambda s: asyncio.run(y.tool_people("her-room", "drop", "@newcomer", s)), words.PEOPLE_NOT_SAID),
        ("people site", her, PEOPLE_ASK, lambda s: asyncio.run(y.tool_people("her-room", "site", "504", s)), words.PEOPLE_NOT_SAID),
        ("texting", trooms["owner-room"], ORDER, lambda s: texting("owner-room", "release", value="on", said=s), words.TEXTING_NOT_SAID),
        ("new_room", groom, said, lambda s: asyncio.run(gy.tool_new_room("example-room", "tryout", "not-an-id", "", "a friend of mine", s)),
         words.PEOPLE_NOT_SAID),
        ("config", groom, said, lambda s: asyncio.run(gy.tool_config("example-room", "no-such-kind", said=s)), words.PEOPLE_NOT_SAID),
    ]
    for name, room, text, call, refused in calls:
        for kind, turn, own in turns(text):
            room.busy, room.inflight = True, turn
            got = call(text)
            assert (got == {"ok": False, "line": refused}) is not own, (name, kind, got)


def test_saved_is_refused_in_a_mixed_turn(tmp_path, monkeypatch):
    """T8, a pin (green on main too): saved_refusal, left as it is, refuses a turn holding a person's message ahead of the
    owner's."""
    from test_saved import card, on_discord, saved, turn
    monkeypatch.setenv("YERK_CLAUDE", "/bin/false")
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    y.private = tmp_path / "private"
    card(y)
    _, room, client = on_discord(y)
    turn(room, ("41", "person"), ("44", "owner"))
    got = saved(y, name="everyday", part="cvc")
    assert got["ok"] is False and got["error"].startswith("not shown: ") and client.posts == []


def test_owner_yes_is_the_owner_s_in_the_owner_s_own_turn_alone(tmp_path, monkeypatch):
    """T9: transcribe, watch, transcripts and voice_note take `owner_yes` only in a turn that is the owner's own; in a
    mixed turn and a person's turn it is false, so the paid layer (or the tool's own line) refuses over the cap."""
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
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    room = y.add_room("example-room", ConsoleChannel())
    monkeypatch.setattr(y, "transcripts_run", nothing)
    (inbox := tmp_path / "rooms" / "example-room" / "work" / "inbox" / "5").mkdir(parents=True)
    (inbox / "memo.ogg").write_bytes(b"OggS")
    link = "https://x.com/example_user/status/1001"

    def over(r):
        return r.get("error") == words.TRANSCRIPTS_OVER_GATE.format(n=1, minutes=round(transcripts.GUESS / 60), usd=5.0, engine="groq/"
                                                                + transcribe.PASSES["groq"][1])
    tools = [("transcribe", lambda: asyncio.run(y.tool_transcribe("example-room", str(inbox / "memo.ogg"), True)) and asked.pop()),
             ("watch", lambda: asyncio.run(y.tool_watch("example-room", link, 1, True)) and asked.pop()),
             ("voice_note", lambda: asyncio.run(y.tool_voice_note("example-room", "a short script", "", True)) and asked.pop()),
             ("transcripts", lambda: (y.transcribing.clear(), not over(asyncio.run(y.tool_transcripts("example-room", "", [link], True)))
                                      )[1])]
    for name, call in tools:
        for kind, turn, own in turns("yes, go ahead"):
            room.busy, room.inflight = True, turn
            assert call() is own, (name, kind)


def test_a_person_s_approve_approves_nothing_and_the_owner_s_approves_the_hold_made_before_it_alone(tmp_path):
    """T10: the approval word stays the message's own: in a mixed turn a person's "approve" is no approver's, and the
    owner's approves the hold made before it was written, never a person's call held after it."""
    from test_gates import call, setup
    y, room, _ = setup(tmp_path)
    before = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git push origin main"}}
    after = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git push origin other"}}
    room.busy, room.turn_key, room.inflight = True, "tk-1", [one("person", "31", "p-1", "push it please")]
    assert call(y, before)["hookSpecificOutput"]["permissionDecision"] == "deny"            # held, before the owner's word
    time.sleep(0.02)
    room.inflight.append(one("owner", str(OWNER), "m-2", "approve"))                       # the owner's word, folded in
    time.sleep(0.02)
    assert call(y, after)["hookSpecificOutput"]["permissionDecision"] == "deny"             # a person's call, held after it
    room.inflight.append(one("person", "31", "p-3", "Approve."))
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "Approve."})                  # the person's: nothing
    assert y.ledger._select("SELECT count(*) AS n FROM approvals WHERE approved IS NOT NULL", ()) == [{"n": 0}]
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})                   # the owner's
    assert [(r["call"], bool(r["approved"]), r["approved_by"]) for r in y.ledger._select("SELECT * FROM approvals ORDER BY id", ())] == [
        ("git push origin main", True, "owner"), ("git push origin other", False, None)]
    assert call(y, before) == {} and call(y, after)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_the_owner_s_fold_into_a_person_s_turn_alone_says_what_that_turn_cannot_do(env):  # noqa: F811
    """T11: FOLDED_OWNER_IN rides the owner's fold into a turn whose first sender (not the harness) is a person or a test
    webhook, and no other fold."""
    make, _, _ = env
    room = make(Chan())
    for first, sender, has in ((("person", "hi"), "owner", True), (("test-webhook", "hi"), "owner", True),
                               (("owner", "hi"), "owner", False), (("person", "hi"), "person", False),
                               ((HARNESS, "a relay"), "owner", False), (("owner", "hi"), "person", False)):
        _, (fold,) = written(room, first, ("2", sender, "the follow-up"))
        assert (words.FOLDED_OWNER_IN in fold.sent) is has, (first, sender)
        assert fold.sent.split("\n\n")[0].endswith("]") and fold.sent.endswith("\n\nthe follow-up")


def test_a_session_made_for_others_takes_nothing_in_not_even_the_owner_s(env, end_turn):  # noqa: F811
    """T12: a person's turn running on a session made for whom the room answered then: once the room answers others, the
    owner's message waits for its own turn too, never written into that session."""
    make, ledger, _ = env
    room = make(Chan())
    assert sent_by(room, ledger, "1", "person", "SLOW first") == "started"
    until(lambda: room.reading)
    assert sent_by(room, ledger, "2", "owner", "the owner's line") == "folded"     # while it answers them: taken in
    wait_idle(room)
    assert sent_by(room, ledger, "3", "person", "SLOW again") == "started"
    until(lambda: room.reading)
    room.conf["privacy"] = "family"                    # who the room answers changed under the running turn
    assert sent_by(room, ledger, "4", "owner", "and the owner's next line") == "queued"
    room.conf.pop("privacy")
    end_turn()
    wait_idle(room)
    room.rp.close()


# part 3: the queue holds a message back only behind one of its own sender, and what waited is written in as the turn starts

def test_a_person_s_next_message_folds_past_another_s_waiting_and_never_past_its_own(env):  # noqa: F811
    """T13: a person's turn running, a second person's message waiting: the first person's next one folds (on main:
    queued); one waiting of a sender holds that sender's next back, even the owner's."""
    make, ledger, _ = env
    room = make(Chan())

    def said(mid, who, by, text):
        ledger.inbound_add(mid, "r", "c", who, len(text))
        return room.submit(one(who, by, mid, text))
    assert said("1", "person", "31", "SLOW first") == "started"
    until(lambda: room.reading)
    assert said("2", "person", "41", "from the second person") == "queued"
    assert said("3", "person", "31", "and one more") == "folded"
    room.conf["privacy"] = "family"                    # held back meanwhile: the session no longer answers the room
    assert said("4", "owner", "", "the owner's first") == "queued"
    room.conf.pop("privacy")
    assert said("5", "owner", "", "the owner's second") == "queued"      # behind its own sender's: never past it
    wait_idle(room)
    assert [r["state"] for r in map(ledger.inbound_get, "12345")] == ["answered"] * 5
    room.rp.close()


def test_what_lands_while_the_process_starts_is_written_in_as_the_turn_begins_reading(env):  # noqa: F811
    """T14, and T2 by the drain: a message that came while the room's process started is written into the turn as a fold
    when it starts reading (on main: a turn of its own), its waiting mark taken off; never an alone one, and never one
    behind a waiting message of its own sender."""
    make, ledger, _ = env
    chan = Marked()
    room = make(chan)
    batches, turn, start, write, order = [], room._turn, room._start, room._write, []
    starting, go_on = threading.Event(), threading.Event()
    room._turn = lambda batch: (batches.append([m.id for m in batch]), turn(batch))[1]
    room._start = lambda account, fresh=False: (starting.set(), go_on.wait(20), start(account, fresh=fresh))[2]
    room._write = lambda m, recap=None, folded=False: (order.append(m.id), write(m, recap, folded))[1]
    assert sent_by(room, ledger, "1", "owner", "HOLD_OPEN first") == "started"     # its result open until the next line
    assert starting.wait(20)                           # the process is starting, held there until all three have come
    assert sent_by(room, ledger, "2", "owner", "second") == "queued"
    assert sent_by(room, ledger, "3", HARNESS, "a note", alone=True) == "queued"
    assert sent_by(room, ledger, "4", HARNESS, "a line of the harness") == "queued"
    go_on.set()
    wait_idle(room)
    assert batches == [["1"], ["3"]] and order == ["1", "2", "3", "4"]
    assert ledger.inbound_get("2")["folded"] == 1 and ledger.inbound_get("1")["turn_id"] == ledger.inbound_get("2")["turn_id"]
    assert ledger.inbound_get("4")["folded"] == 1 and chan.replies[0] == (f"echo: HOLD_OPEN first + {room.seen['second'].sent}", ["1", "2"])
    assert chan.marks == [("waiting", "2"), ("unwait", "2"), ("taken", "2")] and not room.waited and not room.queue   # then taken in
    room.rp.close()


class RaisingMarks(Chan):
    """The room tests' channel whose every mark raises, each ask kept with whether the room's lock was free when it came."""
    def __init__(self):
        super().__init__()
        self.marks: list[tuple[str, str, str]] = []
        self.room = None

    def _ask(self, how, mid):
        free = self.room.lock.acquire(timeout=0.5)
        if free:
            self.room.lock.release()
        self.marks.append((how, mid, "lock free" if free else "lock held"))
        raise RuntimeError("a channel that raises on a mark")

    def taken(self, room, mid):
        self._ask("taken", mid)

    def waiting(self, room, mid):
        self._ask("waiting", mid)

    def unwait(self, room, mid):
        self._ask("unwait", mid)


def test_a_message_withdrawn_while_it_waits_and_a_channel_that_raises_on_every_mark_never_hold_a_turn(env):  # noqa: F811
    """A person's turn running, a second person's two messages queued (marked waiting), the first person's next and the
    owner's line folded in; the second's next deleted while it waits. A channel that raises on every mark holds no turn and
    is never asked under the room's lock: every message but the withdrawn one is answered, and that one never runs."""
    make, ledger, _ = env
    chan = RaisingMarks()
    room = make(chan)
    chan.room = room

    def said(mid, who, by, text):
        ledger.inbound_add(mid, "r", "c", who, len(text))
        return room.submit(one(who, by, mid, text))
    out = [said("1", "person", "31", "SLOW first")]
    until(lambda: room.reading)
    out += [said("2", "person", "41", "from the second person"), said("3", "person", "41", "and the second's next"),
            said("4", "person", "31", "the first's own next"), said("5", "owner", "", "the owner's line")]
    withdrew = room.withdraw("3")                      # deleted on Discord while it waits
    waited_after = sorted(room.waited)
    wait_idle(room)
    states = {i: ledger.inbound_get(i)["state"] for i in "12345"}
    room.rp.close()
    assert out == ["started", "queued", "queued", "folded", "folded"] and withdrew and "3" not in waited_after
    assert states == {"1": "answered", "2": "answered", "3": "received", "4": "answered", "5": "answered"}
    assert chan.marks and all(x[2] == "lock free" for x in chan.marks)


def test_the_owner_is_one_sender_from_the_page_and_from_discord_and_a_test_webhook_never_folds_into_a_persons_turn():
    """The owner's message from the page (no author id) and from Discord (one) join each other's turn; a test webhook's
    message never folds into a person's turn, nor a person's into a test webhook's."""
    from yerk_ai.room import folds_into, joins
    page, on_discord = one("owner", "", "page-x-1"), one("owner", "9", "1201")
    hook, person = one("test-webhook", "55", "1202"), one("person", "1001", "1203")
    rows = {"owner page then discord": joins(on_discord, [page]), "owner discord then page": joins(page, [on_discord]),
            "test hook into a person's turn": folds_into(hook, [person]), "person into a test hook's turn": folds_into(person, [hook])}
    assert rows == {"owner page then discord": True, "owner discord then page": True, "test hook into a person's turn": False,
                    "person into a test hook's turn": False}


def test_a_watched_channels_hold_from_two_people_is_several_and_from_one_is_that_persons(tmp_path):
    """A watched channel's held group with messages from two people is handed over as no one person's (SEVERAL); one from a
    single person carries that person's id."""
    from datetime import datetime, timezone
    from test_watch import watching
    from yerk_ai.room import SEVERAL
    dc, room, own, watched = watching(tmp_path, {"watch_wait": 0.3})
    dc.answer(room.name, frozenset({501, 502}))

    async def run():
        for mid, who, text in ((1301, 501, "from the first person"), (1302, 502, "from the second person")):
            m = Msg(watched, mid, text, author=who)
            m.created_at = datetime.now(timezone.utc)
            await dc.on_message(m)
        async with asyncio.timeout(20):
            while not room.got:
                await asyncio.sleep(0.01)
        m = Msg(watched, 1303, "only the first person", author=501)
        m.created_at = datetime.now(timezone.utc)
        await dc.on_message(m)
        async with asyncio.timeout(20):
            while len(room.got) < 2:
                await asyncio.sleep(0.01)
    asyncio.run(run())
    assert [(g.id, g.sender, g.by) for g in room.got] == [("1301", "person", SEVERAL), ("1303", "person", "501")]


def test_a_mark_goes_on_a_messages_own_channel_or_nowhere(tmp_path):
    """taken, waiting and unwait each ask a mark only for a message of the room's own channel: one from the channel it watches
    (only read there) and one with no row ask none."""
    from test_watch import OWN, ROOM, WATCHED, watching
    dc, room, own, watched = watching(tmp_path)
    dc.ledger.inbound_add("1301", ROOM, str(WATCHED), "owner", 5)
    dc.ledger.inbound_add("1401", ROOM, str(OWN), "owner", 5)
    asked = []

    def call(coro, wait=True):
        asked.append(coro.cr_frame.f_locals["mid"])
        coro.close()
    dc._call = call
    for how in (dc.taken, dc.waiting, dc.unwait):
        for mid in ("1301", "1401", "1501"):
            how(ROOM, mid)
    assert asked == [1401, 1401, 1401]


def test_a_fold_claude_code_runs_as_its_next_result_is_marked_taken_at_its_replay(env):  # noqa: F811
    """A message written into the running turn that Claude Code takes as its next result (it came after the session's last
    tool call, while it wrote its final text) is marked taken when that result's replay comes, as one taken mid-result is:
    its line told the session the sender can see it reached the room."""
    make, ledger, _ = env
    chan = Marked()
    room = make(chan)
    out = [sent_by(room, ledger, "1", "owner", "SLOW first")]
    until(lambda: room.reading)
    out.append(sent_by(room, ledger, "2", "owner", "taken in by the slow line"))
    out.append(sent_by(room, ledger, "3", "owner", "written right behind it"))
    wait_idle(room)
    replies = [ids for _, ids in chan.replies]
    room.rp.close()
    assert out == ["started", "folded", "folded"], out
    assert replies == [["1", "2"], ["3"]] and ("taken", "2") in chan.marks and ("taken", "3") in chan.marks, (replies, chan.marks)


class OwnTurnAtMark(Marked):
    """The marks kept, and at each taken mark whose own turn the room's running turn is (Room.owner_turn), by message id."""
    def __init__(self):
        super().__init__()
        self.room = None
        self.own: dict[str, list[str]] = {}

    def taken(self, room, message_id):
        super().taken(room, message_id)
        self.own[message_id] = [m.id for m in self.room.owner_turn()]


def mixed_then_next(made):
    """A person's slow turn; the owner's 2 taken into that reply, the owner's 3 run by Claude Code as the next result."""
    make, ledger, _ = made
    chan = OwnTurnAtMark()
    room = make(chan)
    chan.room = room
    out = [sent_by(room, ledger, "1", "person", "SLOW first")]
    until(lambda: room.reading)
    out += [sent_by(room, ledger, "2", "owner", "taken in by the slow line"), sent_by(room, ledger, "3", "owner", "written right behind it")]
    wait_idle(room)
    sent = {m.id: m.sent for m in room.seen.values()}
    room.rp.close()
    assert out == ["started", "folded", "folded"] and [ids for _, ids in chan.replies] == [["1", "2"], ["3"]], (out, chan.replies)
    return chan, sent


def test_the_mixed_turn_sentence_is_true_for_the_owners_fold_the_persons_reply_takes_in(env):  # noqa: F811
    """The owner's fold taken into a person's reply carries the mixed-turn sentence, and what it says holds there: the running
    turn is no one's own while that reply is written, so the owner's own-turn tools are refused."""
    chan, sent = mixed_then_next(env)
    assert words.FOLDED_OWNER_IN in sent["2"] and chan.own["2"] == []


def test_the_mixed_turn_sentence_is_true_for_the_owners_fold_claude_code_runs_as_its_next_result(env):  # noqa: F811
    """The owner's fold Claude Code runs as its next result carries the same sentence, written before that was known; there
    the turn is the owner's own (Room.owner_turn gives it) and those tools run, so the sentence ties the refusal to a reply that
    still answers the person and never says the turn refuses them."""
    chan, sent = mixed_then_next(env)
    assert words.FOLDED_OWNER_IN in sent["3"] and chan.own["3"] == ["3"]
    assert "still answers that person" in words.FOLDED_OWNER_IN and "refused while this turn runs" not in words.FOLDED_OWNER_IN
