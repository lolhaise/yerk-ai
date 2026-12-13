"""Checks a follow-up: a message that comes in while a room is writing a reply. Claude Code taking it into the running reply
marks it on the sender's own message (taken), a message queued behind the turn is marked waiting until it is written, the
line ahead of a fold says who sent it by class and to turn to it now, and the Stop rule passes a fold a `send` answered after
it was taken in. Rooms, people, ids and texts are placeholders."""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

from test_discord import HOOK, OWNER, ROOM_CH, Client, Room as DiscordRoom, run
from test_room import Chan, env, sent_by, wait_idle  # noqa: F401  (env: the room fixture)

from yerk_ai import words
from yerk_ai.channels import discord as dmod
from yerk_ai.channels.discord import ACK, DiscordChannel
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

    async def go():
        d.loop = asyncio.get_running_loop()
        d.taken("test-room", "relay-4")
        d.taken("test-room", "5")
        d.waiting("test-room", "6")
        d.unwait("test-room", "6")
        await asyncio.sleep(0.1)
    run(go())
    assert client.chans[ROOM_CH].reactions == [(5, "+", dmod.TAKEN), (6, "+", dmod.WAIT), (6, "-", dmod.WAIT)] and dmod.TAKEN != ACK


def test_a_message_queued_behind_a_turn_is_marked_waiting_until_its_own_turn_writes_it(env):  # noqa: F811
    """T2: queued while another's turn runs: waiting at once, unwait as its own turn writes it, never a mark on the harness's."""
    make, ledger, _ = env
    chan = Marked()
    room = make(chan)
    assert sent_by(room, ledger, "1", "alex", "SLOW first") == "started"
    time.sleep(0.4)
    assert sent_by(room, ledger, "2", "beta", "second") == "queued"
    assert sent_by(room, ledger, "3", HARNESS, "a note", alone=True) == "queued"
    assert chan.marks == [("waiting", "2")]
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
