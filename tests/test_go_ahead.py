"""A plain go-ahead (need 60 of 2026-11-05: the owner, shown a held email in his own room, told the room to send it, and its
second try with the same call was held again, since the gate took only the literal word "approve", so he had to type a
second message): in an owner room, an approver's plain go-ahead ("send it", "yes send", "go") stands for the word for the
room's one held email when it is a new message, sent after the email was shown and the next thing the room hears, and
releases that exact call once. A question, a doubt in an emoji, a remark, a condition or a no in any spelling ("don't send
it", "don't send'em yet") is never one; typed before the email was shown, edited (however late the edit reaches the turn),
with two holds waiting (the same email held twice too), a hold of another kind, any message to the room between the hold
and the go-ahead (a worker's relay, an edit of an earlier message coming in again) or in a room with people it releases
nothing, and the room is told to ask for the word.
A fake Gmail stands in for the real one, and every address is a placeholder."""
from __future__ import annotations

import time
from datetime import datetime, timezone

from test_emails import email, gmail, held, pre, sent, setup  # noqa: F401  (gmail: the fake Gmail, an autouse fixture)
from test_discord import ROOM_CH, Msg, dc  # noqa: F401  (dc: the adapter on a fake client, a fixture)
from test_gates import call
from test_gates import setup as gates_setup
from test_owner import env, payload, run  # noqa: F401  (env: the Discord adapter fed raw events, a fixture)
from yerk_ai import gates
from yerk_ai.config import OWNER_AUDIENCE
from yerk_ai.room import Inbound

YES = ("send it", "Send it.", "yes send", "Yes, send!", "go", "Go ahead", "ok, go ahead and send it", "looks good, send it",
       "just send it please", "yep send it off", "send it now, thanks", "do it", "SEND IT 👍", "send the email",
       "send it 👍🏽", "ok ✅ send it", "go 🚀", "send it ✔️", "👌 send it", "send it 🙏", "Send it…", "yes send it!!")
NO = ("", "yes", "ok", "approve the post", "send it?", "send it but fix the date first", "if nothing needs changing, send it",
      "check it and then send it", "send it to someone else", "send it tomorrow", "go home", "send them both", "send it 2 times",
      "not yet", "read it over first and if it all reads right then send it")
NOT = ("don't send it", "do not send", "do not send it", "don't send'em yet", "don’t send'em yet", "don't send 'em yet",
       "dont send it", "don't send", "don't send it!", "don't send it 👍", "no, don't send it", "never send it", "can't send it",
       "won't send it", "shouldn't send it", "send it, don't", "go ahead, don't send it", "send'em", "send 'em", "'send it'",
       "don`t send it", "don‘t send it", "donʼt send it", "do n't send it", "send it not", "no send it", "not send it")
ASKED = ("send it?!", "send it? 🤨", "send it?.", "Send it ?!", "go?!", "send it? please", "¿send it", "send it？", "send it⁉️",
         "send it ❓", "go ahead‽")   # a question whatever follows its mark, and the mark in any form
DOUBT = ("send it 🤔", "send it 🤷", "send it 😬", "send it 👎", "send it 🛑", "send it ❌", "go 🙅", "send it 🙄", "send it :(",
         "send it -.-", "send it 👎🏽", "ok 🤨 send it")   # a doubt, a no or a face: only . , ! … and an affirming emoji go
EDITED = ("edited after it ran (answered)", "edited before it ran", "edited before it was read",
          "one turn with 1, 2; edited before it ran")   # each way Discord's adapter marks an edited message's row


def say(y, room, text: str, mid: str, sender: str = "owner", at: float | None = None) -> str:
    """`text` from `sender` in the room's running turn, as the word is said; the context the hook adds."""
    room.busy, room.inflight = True, [Inbound(mid, sender, text, received=time.time() if at is None else at)]
    return call(y, {"hook_event_name": "UserPromptSubmit", "prompt": text})["hookSpecificOutput"]["additionalContext"]


def approved(y) -> list[str]:
    return [r["what"] for r in y.ledger._select("SELECT * FROM approvals WHERE approved IS NOT NULL", ())]


def test_the_owners_plain_go_ahead_sends_the_one_held_email_where_only_the_word_did(tmp_path):
    """The wall: the email was held, the owner said to send it, and the same call was held a second time, since only the
    literal word released a hold."""
    y, room, ch, mail = setup(tmp_path)
    assert "[approval]" not in say(y, room, "go", "m5")                          # nothing held: a go is only a message
    out = pre(y, mail)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and 'a plain go-ahead: "send it", "go"' in out["permissionDecisionReason"]
    assert ch.notes[0].startswith(f"{gates.words.WORKING} held: an email in your name\nsay approve here")   # the card as before
    work = tmp_path / "rooms" / "example-room" / "work"
    room.busy, room.inflight = True, [Inbound("m6", "owner", "send it")]
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "send it", "session_id": "sid-posted", "cwd": str(work)})
    assert approved(y) == []                                                      # posted, not the room's own: nothing
    assert "[approval] owner's go-ahead stands for approve: an email in your name, the one held action, may run" in say(y, room, "Send it.", "m7")
    assert "[approval]" not in say(y, room, "Send it.", "m7")                    # one message, one approval
    assert pre(y, mail) == {}                                                     # the same call, released once
    assert email(y, mail)["ok"] and len(sent()) == 1 and email(y, mail)["error"]   # sent once, never again on that go-ahead
    assert held(pre(y, mail))                                                     # the next one is held again
    rows = list(reversed(y.ledger.rows(10, "gates")))
    assert [(r["gate"], r["decision"]) for r in rows] == [("approval", "hold"), ("approval", "approved"), ("approval", "release"),
                                                         ("email", "sent"), ("approval", "hold")]
    assert rows[1]["detail"] == "an email in your name; by owner, a go-ahead" and rows[1]["rule"] == "email-out"


def test_a_go_ahead_is_the_whole_message_and_never_a_question_a_remark_a_condition_or_a_no():
    s = gates.settings({})
    assert [p for p in YES if not gates.is_go(p, "owner", s)] == []
    assert [p for p in NO if gates.is_go(p, "owner", s)] == []
    assert [p for p in NOT if gates.is_go(p, "owner", s)] == []
    assert [p for p in ASKED if gates.is_go(p, "owner", s)] == []
    assert [p for p in DOUBT if gates.is_go(p, "owner", s)] == []
    assert not gates.is_go("send it", "test-webhook", s) and not gates.is_go("send it", "person", s)   # not an approver
    assert s.go_ahead == ("text-out", "email-out") and not gates.is_go("send it", "owner", gates.settings({"go_ahead": []}))   # turned off
    assert gates.settings({"go_ahead": ["email-out", "text-out"]}).go_ahead == ("email-out", "text-out")


def test_a_no_in_any_spelling_keeps_the_email_held_and_a_plain_go_ahead_after_it_still_sends_it(tmp_path):
    """Need 103's cold read found a texting check that skipped "send" where it touched an apostrophe ("don't send'em yet");
    here every word is read, an apostrophe kept inside its word, so no "don't" in any spelling reads as a go-ahead."""
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    for n, no in enumerate(NOT):
        assert "[approval] owner's go-ahead stands" not in say(y, room, no, f"m{n}") and approved(y) == []
    assert held(pre(y, mail)) and sent() == []                                    # still held, nothing sent
    y.ledger._update("approvals", "id", 1, {"held": time.time() - 3600})         # the first hold out of its window
    assert "go-ahead stands for approve" in say(y, room, "send it", "m40") and pre(y, mail) == {}   # a plain one, as before


def test_a_question_with_anything_after_its_mark_is_no_go_ahead_and_the_email_stays_held(tmp_path):
    """The first cold read: only a last "?" made a question, and the words dropped the marks, so "send it?!" or "send it? 🤨",
    the next thing the room heard after the email was shown, read as "send it" and sent it."""
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    for n, asked in enumerate(ASKED):
        assert "[approval]" not in say(y, room, asked, f"m{n}") and approved(y) == []
    assert sent() == [] and "go-ahead stands for approve" in say(y, room, "send it!", "m20") and pre(y, mail) == {}


def test_a_doubt_or_a_no_in_an_emoji_or_a_face_is_no_go_ahead_and_the_email_stays_held(tmp_path):
    """The second cold read: the words dropped every mark but a question's, so "send it 🤔" or "send it 👎", the next thing
    the room heard after the email was shown, read as "send it" and sent it."""
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    for n, doubt in enumerate(DOUBT):
        assert "[approval]" not in say(y, room, doubt, f"m{n}") and approved(y) == []
    assert sent() == [] and "go-ahead stands for approve" in say(y, room, "send it 👍🏽", "m20") and pre(y, mail) == {}


def test_a_send_it_typed_before_the_email_was_shown_releases_nothing_however_late_its_message_reaches_the_turn(tmp_path):
    """The second cold read: the go-ahead's time was when its message was built, and Discord ledgers a message before its
    reaction, its files and the room's order wait, so an email held in that gap went on a "send it" typed before it was
    shown; so would one read late, after a reconnect (its own time on the channel) or replayed after a restart."""
    y, room, ch, mail = setup(tmp_path)
    y.ledger.inbound_add("m6", "example-room", "c1", "owner", 7)                  # taken and ledgered ...
    assert held(pre(y, mail))                                                     # ... the email held and shown ...
    assert "released nothing" in say(y, room, "send it", "m6") and approved(y) == []   # ... then its message built
    y.ledger.inbound_add("m7", "example-room", "c1", "owner", 7, created=time.time() - 60)   # typed before, read after
    assert "released nothing" in say(y, room, "send it", "m7") and approved(y) == []
    assert "released nothing" in say(y, room, "send it", "m8", at=time.time() - 60)   # one built before the hold, run after
    assert held(pre(y, mail)) and sent() == []


def test_an_edited_message_never_releases_the_email_however_late_the_edit_reaches_the_turn(tmp_path):
    """The third cold read: a "send it" still released the held email by way of an edit, though the PR said that never
    happens. A go-ahead is a new message of the owner's; one edited, run again after the edit, revised while it waited, read
    late already edited or merged into one turn with others, is never one, its own time after the hold or not."""
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    for n, note in enumerate(EDITED):
        y.ledger.inbound_add(f"e{n}", "example-room", "c1", "owner", 7, created=time.time() + 1)   # sent after it was shown
        y.ledger.inbound_set(f"e{n}", note=note)                                  # ... and edited since
        assert "released nothing" in say(y, room, "send it", f"e{n}", at=time.time() + 1) and approved(y) == []
        y.ledger._update("inbound", "message_id", f"e{n}", {"received": time.time() - 3600})   # not between the hold and the next
    assert sent() == [] and held(pre(y, mail))                                     # still held: shown again
    y.ledger._update("approvals", "id", 1, {"held": time.time() - 3600})         # the first hold out of its window
    y.ledger.inbound_add("n1", "example-room", "c1", "owner", 7, created=time.time() + 1)   # a new message, never edited
    assert "go-ahead stands for approve" in say(y, room, "send it", "n1", at=time.time() + 1)
    assert pre(y, mail) == {} and email(y, mail)["ok"] and len(sent()) == 1


def test_an_edit_of_an_earlier_message_that_reaches_the_room_after_the_email_was_shown_comes_between_it_and_a_go_ahead(tmp_path):
    """The third cold read, the other way to read it: an earlier message edited after the email was shown comes in again
    (Discord's adapter submits it with its old id, so its ledger row keeps its old time), and a "send it" after it was still
    the next thing the room heard. The room heard the edit: the go-ahead's previous human message is after the hold."""
    y, room, ch, mail = setup(tmp_path)
    y.ledger.inbound_add("m1", "example-room", "c1", "owner", 9, created=time.time() - 120)   # an earlier message, run already
    room.busy = True                                                              # the room's order: queued here, never run
    assert held(pre(y, mail))
    room.submit(Inbound("m1", "owner", "[an earlier message was edited; it now reads:]\nhold the email, I'm checking the date"))
    go = Inbound("m2", "owner", "send it")
    room.submit(go)
    room.queue.clear()
    assert go.prev_human is not None and go.prev_human > y.ledger.approval(1)["held"]
    room.inflight = [go]
    told = call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "send it"})["hookSpecificOutput"]["additionalContext"]
    assert "released nothing" in told and "ask for approve" in told and approved(y) == [] and sent() == []
    assert held(pre(y, mail))


def test_discord_marks_a_message_read_late_and_already_edited_so_it_is_never_a_go_ahead(env):  # noqa: F811  (the fixture)
    """A message edited before the adapter read it (read back after a reconnect) carries its edit: its row says so, as an edit
    of one already taken does, and Ledger.go_ahead reads that note."""
    d, client, room, p = env
    run(d.on_message(p.create(payload(601, "send it", edited_timestamp="2026-10-17T23:21:00.000000+00:00"))))
    run(d.on_message(p.create(payload(602, "send it"))))
    assert [m.text for m in room.got] == ["send it", "send it"]
    assert d.ledger.inbound_get("601")["note"] == "edited before it was read" and not d.ledger.inbound_get("602")["note"]


def test_a_message_read_back_after_a_restart_already_edited_is_marked_so_too(dc):  # noqa: F811  (the fixture)
    """One taken before a restart and edited while Yerk was away is read back with its new words and no edit event: its row
    says it was edited, beside what it said before."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    for mid, note in ((5, "one turn with 5"), (6, None)):
        d.ledger.inbound_add(str(mid), "test-room", str(ROOM_CH), "owner", 7, audience=OWNER_AUDIENCE)    # taken, never run
        d.ledger.inbound_set(str(mid), note=note)
        ch.old[mid] = Msg(ch, mid, "send it")
    ch.old[5].edited_at, ch.old[6].edited_at = datetime.now(timezone.utc), None   # 5 edited while Yerk was away
    run(d.recover(ROOM_CH, room))
    assert sorted(m.text for m in room.got) == ["send it", "send it"]
    assert d.ledger.inbound_get("5")["note"] == "one turn with 5; edited before it was read" and not d.ledger.inbound_get("6")["note"]


def test_with_two_holds_waiting_the_same_email_twice_too_or_a_hold_of_another_kind_a_go_ahead_releases_nothing(tmp_path):
    y, room, ch, mail = setup(tmp_path)
    edit = {**mail, "text": "Hello,\n\nMy statement, corrected."}
    assert held(pre(y, mail)) and held(pre(y, edit))                              # an edit is a second email waiting
    told = say(y, room, "send it", "m7")
    assert "go-ahead released nothing" in told and "an email in your name, was shown" in told and "ask for approve" in told
    assert approved(y) == [] and held(pre(y, edit))
    assert "[approval] owner said approve" in say(y, room, "approve", "m8")        # the word, as before: the newest
    assert pre(y, edit) == {} and held(pre(y, mail))

    (twice := tmp_path / "twice").mkdir()
    y, room, ch, mail = setup(twice)
    assert held(pre(y, mail)) and held(pre(y, mail))                              # one email held twice: two holds waiting
    assert "go-ahead released nothing" in say(y, room, "send it", "m9") and approved(y) == [] and sent() == []
    assert "[approval] owner said approve" in say(y, room, "approve", "m10") and pre(y, mail) == {}   # the word does, once

    (other := tmp_path / "push").mkdir()
    y, room, ch = gates_setup(other)
    push = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git push origin main"}}
    out = call(y, push)["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and "go-ahead" not in out["permissionDecisionReason"]
    assert "go-ahead released nothing" in say(y, room, "go", "m11") and approved(y) == []
    assert call(y, push)["hookSpecificOutput"]["permissionDecision"] == "deny"     # a public post waits for the word
    y.gates = gates.settings({"go_ahead": ["public-post"], "trash": "trash"})     # unless yerkd.toml puts it under one
    y.ledger._update("approvals", "id", 1, {"held": time.time() - 3600})         # the first push's hold out of its window
    assert "go-ahead stands for approve" in say(y, room, "go", "m12") and call(y, push) == {}


def test_a_go_ahead_counts_only_as_the_next_thing_the_room_hears_after_the_email_was_shown(tmp_path):
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    assert "released nothing" in say(y, room, "send it", "m6", at=time.time() - 60)   # typed before the email was shown
    y.ledger.inbound_add("m7", "example-room", "c1", "owner", 40)                  # a question of the owner's ...
    assert "released nothing" in say(y, room, "send it", "m7-go") and approved(y) == []
    y.ledger._update("inbound", "message_id", "m7", {"received": time.time() - 3600})   # answered long ago, then
    y.ledger.inbound_add("m8", "example-room", "worker", "yerk", 40)              # ... or a worker's relay, between
    assert "released nothing" in say(y, room, "send it", "m8-go") and approved(y) == [] and sent() == []
    y.ledger._update("inbound", "message_id", "m8", {"received": time.time() - 3600})
    assert "go-ahead stands for approve" in say(y, room, "yes, send it", "m9")    # nothing between: it goes
    assert pre(y, mail) == {} and email(y, mail)["ok"] and len(sent()) == 1


def test_a_go_ahead_releases_nothing_in_a_room_with_people_and_their_hold_never_offers_one(tmp_path):
    """Owner rooms only: a room with people in it waits for the word, whoever says "send it", and its hold's line for the
    model never says a go-ahead will do."""
    for n, conf in enumerate(({"privacy": "family", "people": [31]}, {"privacy": "owner", "people": [31]}, {"privacy": "family"})):
        (here := tmp_path / f"r{n}").mkdir()
        y, room, ch = gates_setup(here, {"go_ahead": ["public-post"], "trash": "trash"})
        y.room_confs["example-room"] = {**y.room_confs["example-room"], **conf}
        push = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git push origin main"}}
        out = call(y, push)["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny" and "go-ahead" not in out["permissionDecisionReason"]
        assert "[approval]" not in say(y, room, "go", f"m{n}") and approved(y) == []
        assert call(y, push)["hookSpecificOutput"]["permissionDecision"] == "deny"
    (own := tmp_path / "own").mkdir()
    y, room, ch = gates_setup(own, {"go_ahead": ["public-post"], "trash": "trash"})
    assert "a plain go-ahead" in call(y, push)["hookSpecificOutput"]["permissionDecisionReason"]   # the owner's own room: it does
    assert "go-ahead stands for approve" in say(y, room, "go", "m9") and call(y, push) == {}
