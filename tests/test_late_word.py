"""The owner's word said late (need 217): an email was held and shown, the owner said the word after approve_minutes had
passed, and the gate took nothing and said nothing, so the room made the same call again and it was held a second time on a
second card with no reason given. A word that is the next thing the room hears after a held call was shown answers that
call however long it waited, and so does an owner room's plain go-ahead; once anything else has reached the room (a message,
a worker's relay, an edit coming in again) the word counts for approve_minutes as before, and a word past that is told to
the room's session with how long ago the call was shown, so it shows the call again knowing why.
A fake Gmail stands in for the real one, and every address is a placeholder."""
from __future__ import annotations

import time

from test_emails import email, gmail, held, pre, sent, setup  # noqa: F401  (gmail: the fake Gmail, an autouse fixture)
from test_gates import call
from test_gates import setup as gates_setup
from test_go_ahead import approved, say
from yerk_ai import context, gates, words
from yerk_ai.ledger import Ledger
from yerk_ai.room import Inbound

ROOM, HOURS = "example-room", 3600.0
PUSH = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git push origin main"}}


def waited(y, seconds: float, hold: int = 1) -> None:
    """Hold `hold` as one shown `seconds` ago."""
    y.ledger._update("approvals", "id", hold, {"held": time.time() - seconds})


def heard(y, mid: str, ago: float = 0.0, sender: str = "owner", channel: str = "c1") -> None:
    """A message on the room's record as one that reached it `ago` seconds back: the adapter ledgers each before it runs."""
    y.ledger.inbound_add(mid, ROOM, channel, sender, 7)
    y.ledger._update("inbound", "message_id", mid, {"received": time.time() - ago})


def word(y, room, mid: str, text: str = "approve") -> str:
    """The owner's `text` as a new message the adapter took now; what the hook adds for the session."""
    heard(y, mid)
    return say(y, room, text, mid)


def decisions(y) -> list[tuple[str, str]]:
    return [(r["gate"], r["decision"]) for r in reversed(y.ledger.rows(20, "gates"))]


def test_the_word_said_long_after_the_held_email_was_shown_sends_it_where_it_was_held_a_second_time(tmp_path):
    """The wall: the email was shown, the word came after the window, nothing was approved and nothing said, and the same call
    was held again. The word was the next thing the room heard after the card, so it is that card's answer."""
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail)) and len(ch.notes) == 1
    waited(y, 2 * HOURS)                                                          # four windows: the card sat unanswered
    assert y.gates.window_s == 1800 and "[approval] owner said approve: the held an email in your name may run once now" in word(y, room, "m5")
    assert pre(y, mail) == {} and len(ch.notes) == 1                              # the same call, released: no second card
    assert email(y, mail)["ok"] and len(sent()) == 1 and email(y, mail)["error"]  # sent once on that word
    assert held(pre(y, mail))                                                     # and the next one is held again
    assert decisions(y) == [("approval", "hold"), ("approval", "approved"), ("approval", "release"), ("email", "sent"),
                            ("approval", "hold")]
    (days := tmp_path / "days").mkdir()
    y, room, ch, mail = setup(days)
    assert held(pre(y, mail))
    waited(y, 9 * 24 * HOURS)                                                     # however long: nothing else was said here
    assert "may run once now" in word(y, room, "m6", "Approve.") and pre(y, mail) == {}


def test_a_word_late_once_the_room_has_heard_anything_else_releases_nothing_and_its_session_is_told_why(tmp_path):
    """Past the window the word no longer plainly answers the card once the room moved on: nothing is approved, and the
    session is told how long ago the call was shown, so it shows it again and the word then sends it."""
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    heard(y, "m4", ago=HOURS)                                                     # a question of the owner's, an hour after the card
    told = word(y, room, "m5")
    assert told.endswith("\n[approval] owner said approve, and it released nothing: the held an email in your name was shown "
                         "2 h 0 min ago, and a word counts for 30 min once anything else has reached the room. If the word "
                         "was for it, make the same call again to show it again.")
    assert approved(y) == [] and sent() == []
    late = y.ledger.rows(1, "gates")[0]
    assert (late["gate"], late["decision"], late["rule"]) == ("approval", "late", "email-out")
    assert late["detail"] == "an email in your name; by owner, shown 2 h 0 min ago"
    assert "[approval]" not in say(y, room, "approve", "m5")                     # one message, one telling
    assert held(pre(y, mail)) and len(ch.notes) == 2                              # the same call again: shown again
    assert "may run once now" in word(y, room, "m6") and pre(y, mail) == {}       # and the word, said for it, sends it
    assert email(y, mail)["ok"] and len(sent()) == 1


def test_inside_the_window_the_word_counts_whatever_else_the_room_heard_as_before(tmp_path):
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    waited(y, 600)
    heard(y, "m4", ago=300)                                                       # they talked on, then the word
    assert "may run once now" in word(y, room, "m5") and pre(y, mail) == {}
    assert ("approval", "late") not in decisions(y)


def test_a_workers_relay_or_an_edit_coming_in_again_after_the_card_is_something_the_room_heard(tmp_path):
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    heard(y, "relay-1", ago=HOURS, sender="yerk", channel="worker")              # a worker's report came back between
    assert "released nothing" in word(y, room, "m5") and approved(y) == []
    (edit := tmp_path / "edit").mkdir()
    y, room, ch, mail = setup(edit)
    heard(y, "m1", ago=3 * HOURS)                                                 # an earlier message, answered long ago
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    heard(y, "m5")
    room.busy, room.inflight = True, [Inbound("m5", "owner", "approve", prev_human=time.time() - HOURS)]   # m1's edit, heard since
    told = call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})["hookSpecificOutput"]["additionalContext"]
    assert "released nothing" in told and approved(y) == [] and sent() == []


def test_a_late_word_written_before_the_call_was_shown_takes_nothing(tmp_path):
    """What holds for a word inside the window holds for a late one: nobody had read a hold made after the word was written."""
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    y.ledger.inbound_add("m5", ROOM, "c1", "owner", 7)
    assert "may run once" not in say(y, room, "approve", "m5", at=time.time() - 3 * HOURS) and approved(y) == []
    assert held(pre(y, mail)) and sent() == []


def test_an_older_hold_under_one_answered_since_is_never_taken_late_nor_told(tmp_path):
    """Only the call the room last showed for a word: an email left unanswered, then another sent on its word, and a word long
    after is no answer to the first."""
    y, room, ch, mail = setup(tmp_path)
    other = {**mail, "text": "Hello,\n\nMy statement, corrected."}
    assert held(pre(y, mail)) and held(pre(y, other))
    assert "may run once now" in word(y, room, "m5") and pre(y, other) == {} and email(y, other)["ok"]
    waited(y, 3 * HOURS, 1)
    waited(y, 3 * HOURS, 2)
    y.ledger._update("inbound", "message_id", "m5", {"received": time.time() - 3 * HOURS + 60})
    assert "[approval]" not in word(y, room, "m6") and approved(y) == ["an email in your name"]
    assert held(pre(y, mail)) and len(sent()) == 1


def test_a_texts_own_card_shown_after_the_held_email_keeps_a_late_word_and_a_late_go_ahead_from_it(tmp_path):
    """A text that waits has a card of its own in the room, answered by its own words: a bare word long after both may be
    meant for that card, so it sends no email, and its session is told the email's hold lapsed."""
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    y.ledger.hold_add(ROOM, "text-thread", "a text to Example", 0)                # the newer card: a held text's
    waited(y, HOURS, 2)
    assert "released nothing: the held an email in your name was shown 2 h 0 min ago" in word(y, room, "m5")
    assert approved(y) == [] and held(pre(y, mail)) and sent() == []
    (go := tmp_path / "go").mkdir()
    y, room, ch, mail = setup(go)
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    y.ledger.hold_add(ROOM, "text-thread", "a text to Example", 0)
    waited(y, HOURS, 2)
    assert "go-ahead released nothing" in word(y, room, "m5", "send it") and approved(y) == [] and sent() == []


def test_a_plain_go_ahead_said_next_after_the_held_email_sends_it_however_late_and_none_after_anything_else(tmp_path):
    y, room, ch, mail = setup(tmp_path)
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    assert "go-ahead stands for approve: an email in your name, the one held action, may run once" in word(y, room, "m5", "send it")
    assert pre(y, mail) == {} and email(y, mail)["ok"] and len(sent()) == 1
    (between := tmp_path / "between").mkdir()
    y, room, ch, mail = setup(between)
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    heard(y, "m4", ago=HOURS)
    assert "[approval]" not in word(y, room, "m5", "send it") and approved(y) == []   # as before: it asks nothing of the room
    (two := tmp_path / "two").mkdir()
    y, room, ch, mail = setup(two)
    assert held(pre(y, mail)) and held(pre(y, {**mail, "subject": "Statement, case 0002"}))
    waited(y, 2 * HOURS, 1)
    waited(y, 2 * HOURS, 2)
    assert "go-ahead released nothing" in word(y, room, "m5", "send it") and approved(y) == []   # two wait: which one is not plain
    (push := tmp_path / "push").mkdir()
    y, room, ch = gates_setup(push)
    assert call(y, PUSH)["hookSpecificOutput"]["permissionDecision"] == "deny"
    waited(y, 2 * HOURS)
    assert "go-ahead released nothing" in word(y, room, "m5", "go") and approved(y) == []   # a public post waits for the word
    assert "released nothing: the held a public post was shown 2 h 0 min ago" in word(y, room, "m6")   # and the room heard that go
    assert call(y, PUSH)["hookSpecificOutput"]["permissionDecision"] == "deny"    # shown again ...
    assert "may run once now" in word(y, room, "m7") and call(y, PUSH) == {}       # ... and the word, said for it, lets it run


def test_the_ledger_takes_late_only_a_hold_open_to_the_word_and_never_a_texts_own_card(tmp_path):
    led, now = Ledger(tmp_path / "l.sqlite"), time.time()

    def hold(rule: str = "push", ago: float = 2 * HOURS, **more) -> int:
        hid = led.hold_add("r", rule, f"{rule} {ago:g}", 0, **more)
        led._update("approvals", "id", hid, {"held": now - ago})
        return hid
    unseen, closed = hold(waits=True), hold()
    led.hold_withheld(closed)
    assert led.unanswered("r", "", None) == [] and led.approve("r", "owner", 1800.0) is None    # one never shown, one closed
    assert led.lapsed("r", now, 1800.0) is None and led.approval(unseen)["approved"] == -1.0
    card = hold("text-thread")
    assert led.approve("r", "owner", 1800.0) is None and led.lapsed("r", now, 1800.0) is None    # its card has its own words
    old, new = hold(ago=5 * HOURS), hold(ago=4 * HOURS)
    assert [h["id"] for h in led.unanswered("r", "", None)] == [new, old, card]
    assert [h["id"] for h in led.unanswered("r", "", now - 4.5 * HOURS)] == [new, card]        # a message heard after the oldest
    assert led.lapsed("r", now, 1800.0)["id"] == new and led.lapsed("r", now - 4.5 * HOURS, 1800.0) is None
    assert led.lapsed("r", now, 6 * HOURS) is None                                             # inside the window: not lapsed
    assert led.approve("r", "owner", 1800.0, before=now - 4.5 * HOURS) is None                 # written before the last was shown
    assert led.approve("r", "owner", 1800.0, word="w1")["id"] == new
    assert led.unanswered("r", "", None) == [] and led.approve("r", "owner", 1800.0, word="w2") is None   # one answered since: no older one
    assert led.approve("other", "owner", 1800.0) is None                                       # another room's word
    again = hold(ago=3 * HOURS)
    assert [h["id"] for h in led.unanswered("r", "", None)] == [again, old, card]              # the last shown waits, and those under it
    text = hold("text-thread", ago=HOURS)
    assert led.approve("r", "owner", 1800.0, word="w3") is None                                # a text's card shown since: the word may be its
    assert [h["id"] for h in led.unanswered("r", "", None)][:2] == [text, again] and led.lapsed("r", now, 1800.0)["id"] == again


def test_the_late_line_fits_the_room_the_hook_keeps_for_it_and_the_setting_says_both_waits():
    longest = max((r["what"] for r in gates.EXTERNAL.values()), key=len) + " (an-example-room-with-a-long-name)"
    line = words.WORD_LATE.format(who="owner", word="approve", what=words.line(longest, 80), ago=words.since(40 * 24 * HOURS), minutes="30")
    assert len(line) <= context.APPROVAL and "\n" not in line[1:]
    from yerk_ai import config
    said = config.YERKD_WORDS["gates"]["approve_minutes"]
    assert "however late" in said and "default 30" in said
