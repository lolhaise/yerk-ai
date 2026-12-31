"""The owner's word said late (need 217): an email was held and shown, the owner said the word after approve_minutes had
passed, and the gate took nothing and said nothing, so the room made the same call again and it was held a second time on a
second card with no reason given. A word that is the next thing the room hears after a held call was shown answers that
call however long it waited, and so does an owner room's plain go-ahead; once anything else has reached the room (a message,
a worker's relay, an edit coming in again) the word counts for approve_minutes as before, and a word past that is told to
the room's session with how long ago the call was shown, so it shows the call again knowing why. A call held a second
time past those minutes says so on its card and in its reason, whatever was said between, and [gates] late_word names the
rules answered late at all (an email unless set; none named, none taken late).
A fake Gmail stands in for the real one, and every address is a placeholder."""
from __future__ import annotations

import time

from test_emails import email, gmail, held, pre, sent, setup  # noqa: F401  (gmail: the fake Gmail, an autouse fixture)
from test_gates import call
from test_gates import setup as gates_setup
from test_go_ahead import approved, say
from yerk_ai import config, context, gates, words
from yerk_ai.ledger import Ledger
from yerk_ai.room import Inbound

ROOM, HOURS = "example-room", 3600.0
LATE = ("push", "text-thread")       # [gates] late_word as the ledger's own tests name it: its holds' rule, and a text's card's too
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
    assert ch.notes[1].startswith(f"{words.WORKING} this same call was shown 2 h 0 min ago and nothing released it: ")   # as a second card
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
    assert "[approval]" not in word(y, room, "m5", "send it") and approved(y) == [] and sent() == []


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
    assert "[approval]" not in word(y, room, "m5", "send it") and approved(y) == []   # as before: a "go" is ordinary talk
    why = ("this same call was shown 2 h 0 min ago and nothing released it: approve counts for 30 min from when a call is shown, "
           "or later as the next thing said here")
    again = pre(y, mail)                                                          # the wall's other half: the same call, held again ...
    assert held(again) and again["hookSpecificOutput"]["permissionDecisionReason"].startswith(f"{why}. Held: an email in your name (")
    assert len(ch.notes) == 2 and ch.notes[1].startswith(                         # ... says why on its card and in its reason
        f"{words.WORKING} {why}\nheld: an email in your name\nsay approve here to let it run once\n```\nfrom: ")
    assert "may run once now" in word(y, room, "m6") and pre(y, mail) == {} and email(y, mail)["ok"] and len(sent()) == 2
    assert held(pre(y, mail)) and "this same call" not in ch.notes[2]             # sent, the second of this test: a first card again
    (two := tmp_path / "two").mkdir()
    y, room, ch, mail = setup(two)
    assert held(pre(y, mail)) and held(pre(y, {**mail, "subject": "Statement, case 0002"}))
    waited(y, 2 * HOURS, 1)
    waited(y, 2 * HOURS, 2)
    assert "[approval]" not in word(y, room, "m5", "send it") and approved(y) == []   # two wait: which one is not plain, and no word after it could count
    (push := tmp_path / "push").mkdir()
    y, room, ch = gates_setup(push)
    assert call(y, PUSH)["hookSpecificOutput"]["permissionDecision"] == "deny"
    waited(y, 2 * HOURS)
    assert "[approval]" not in word(y, room, "m5", "go") and approved(y) == []    # a public post waits for the word, and is past it
    assert "released nothing: the held a public post was shown 2 h 0 min ago" in word(y, room, "m6")   # and the room heard that go
    assert call(y, PUSH)["hookSpecificOutput"]["permissionDecision"] == "deny"    # shown again ...
    assert "may run once now" in word(y, room, "m7") and call(y, PUSH) == {}       # ... and the word, said for it, lets it run


def test_a_late_go_ahead_takes_nothing_once_anything_else_was_posted_in_the_room_and_the_word_still_finds_its_card(tmp_path):
    """"do it" is ordinary talk: hours after the card it may answer whatever was posted there last, so a late one counts only while the
    card and its own turn's reply are the last things in the room. The word is the gate's own, so it is the card's answer still."""
    def shown(at, kind="", ago=HOURS, where=ROOM):
        (tmp_path / at).mkdir()
        y, room, ch, mail = setup(tmp_path / at)
        assert held(pre(y, mail))
        waited(y, 2 * HOURS)
        if kind:
            y.ledger.outbound(room=where, channel="c1", kind=kind, message_id=f"p-{at}", chars=9, sent=time.time() - ago)
        return y, room, mail
    for kind in ("reply", "progress", "progress-edit", "card-edit", "card-note", "unsend"):     # its own turn's
        y, room, mail = shown(f"own-{kind}", kind)
        assert "go-ahead stands for approve" in word(y, room, "m5", "do it") and approved(y), kind
    for kind in ("send", "notice", "file", "ask", "worker-card", "thread", "a kind made later"):
        y, room, mail = shown(f"other-{kind}", kind)
        assert "[approval]" not in word(y, room, "m5", "do it") and approved(y) == [], kind
        again = pre(y, mail)                                                      # made again, it is held with its reason said
        assert held(again) and "this same call was shown 2 h 0 min ago" in again["hookSpecificOutput"]["permissionDecisionReason"]
    for at, ago, where in (("before", 3 * HOURS, ROOM), ("elsewhere", HOURS, "example-quiet")):   # not since it, not there
        y, room, mail = shown(at, "send", ago, where)
        assert "go-ahead stands for approve" in word(y, room, "m5", "send it") and approved(y), at
    y, room, mail = shown("word", "send")
    assert "may run once now" in word(y, room, "m5") and pre(y, mail) == {}       # the word itself, with the same post between
    y, room, mail = shown("in-time", "send", 60)
    waited(y, 120)
    assert "go-ahead stands for approve" in word(y, room, "m5", "send it") and approved(y)       # and inside the minutes, as before


def test_only_a_rule_the_setting_names_is_answered_late_and_one_it_does_not_name_waits_the_minutes_alone(tmp_path):
    """The reach of a late word and its off switch: an email alone unless the install says otherwise, so a public post, money
    and every other hold wait approve_minutes and no longer, as before; and an install that names no rule has that for all."""
    assert gates.Settings().late_word == gates.settings({}).late_word == ("text-out", "email-out")
    assert gates.settings({"late_word": []}).late_word == () and gates.settings({"late_word": ["public-post"]}).late_word == ("public-post",)
    assert set(gates.Settings().late_word) <= set(gates.EXTERNAL) and "[] turns it off" in config.YERKD_WORDS["gates"]["late_word"]
    y, room, ch = gates_setup(tmp_path)
    assert call(y, PUSH)["hookSpecificOutput"]["permissionDecision"] == "deny"
    waited(y, 2 * HOURS)
    told = word(y, room, "m5")                                                    # said next, and a public post is not named
    assert told.endswith("\n[approval] owner said approve, and it released nothing: the held a public post was shown 2 h 0 min ago, "
                         "and a word counts for 30 min. If the word was for it, make the same call again to show it again.")
    assert approved(y) == [] and decisions(y)[-1] == ("approval", "late")
    why = "this same call was shown 2 h 0 min ago and nothing released it: approve counts for 30 min from when a call is shown"
    again = call(y, PUSH)                                                         # shown again, its card saying why it is a second one
    assert again["hookSpecificOutput"]["permissionDecisionReason"].startswith(f"{why}. Held: a public post (")
    assert ch.notes[-1].startswith(f"{words.WORKING} {why}\nheld: a public post\nsay approve here to let it run once")
    assert "may run once now" in word(y, room, "m6") and call(y, PUSH) == {}       # and a word in time lets it run
    (named := tmp_path / "named").mkdir()
    y, room, ch = gates_setup(named)
    y.gates.late_word = ("public-post",)                                          # the install names it: answered late as an email is
    assert call(y, PUSH)["hookSpecificOutput"]["permissionDecision"] == "deny"
    waited(y, 2 * HOURS)
    assert "may run once now" in word(y, room, "m5") and call(y, PUSH) == {}
    (off := tmp_path / "off").mkdir()
    y, room, ch, mail = setup(off)
    y.gates.late_word = ()                                                        # late_word = []: the minutes bound every hold again
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    assert "was shown 2 h 0 min ago, and a word counts for 30 min. If" in word(y, room, "m5") and approved(y) == [] and sent() == []
    assert held(pre(y, mail)) and ch.notes[-1].startswith(f"{words.WORKING} {why}\nheld: an email in your name\n")
    (go := tmp_path / "go").mkdir()
    y, room, ch, mail = setup(go)
    y.gates.late_word = ()
    assert held(pre(y, mail))
    waited(y, 2 * HOURS)
    assert "[approval]" not in word(y, room, "m5", "send it") and approved(y) == [] and sent() == []   # nor a go-ahead's


def test_a_call_is_said_shown_before_only_while_its_last_hold_still_waits_past_the_window(tmp_path):
    led, now = Ledger(tmp_path / "l.sqlite"), time.time()

    def hold(call: str, ago: float, cwd: str = "/w", **more) -> int:
        hid = led.hold_add("r", "push", "a public post", 0, call, cwd, **more)
        led._update("approvals", "id", hid, {"held": now - ago})
        return hid
    assert led.shown_late("r", "push", "git push", "/w", 1800.0) is None                       # never held
    first = hold("git push", 2 * HOURS)
    assert abs(led.shown_late("r", "push", "git push", "/w", 1800.0) - (now - 2 * HOURS)) < 1   # when it was shown
    assert led.shown_late("r", "push", "git push", None, 1800.0) is not None                   # a call bound to no folder
    assert led.shown_late("r", "push", "git push", "/other", 1800.0) is None                   # the same words in another folder
    assert led.shown_late("r", "push", "git push --tags", "/w", 1800.0) is None                # another call
    assert led.shown_late("r", "other", "git push", "/w", 1800.0) is None and led.shown_late("x", "push", "git push", "/w", 1800.0) is None
    assert led.shown_late("r", "push", "git push", "/w", 3 * HOURS) is None                    # inside the window: a word still takes it
    led.hold_approve(first, "owner")
    assert led.shown_late("r", "push", "git push", "/w", 1800.0) is None                       # answered: the next is a first card
    hold("git push", HOURS)
    assert led.shown_late("r", "push", "git push", "/w", 1800.0) is not None                   # held again and left
    led.hold_withheld(hold("git push", 0.9 * HOURS))
    assert led.shown_late("r", "push", "git push", "/w", 1800.0) is None                       # its last one closed, never shown ...
    hold("git push", 0.8 * HOURS, waits=True)
    assert led.shown_late("r", "push", "git push", "/w", 1800.0) is None                       # ... or waiting for its line still


def test_the_ledger_takes_late_only_a_hold_open_to_the_word_and_never_a_texts_own_card(tmp_path):
    led, now = Ledger(tmp_path / "l.sqlite"), time.time()

    def hold(rule: str = "push", ago: float = 2 * HOURS, **more) -> int:
        hid = led.hold_add("r", rule, f"{rule} {ago:g}", 0, **more)
        led._update("approvals", "id", hid, {"held": now - ago})
        return hid
    unseen, closed = hold(waits=True), hold()
    led.hold_withheld(closed)
    assert led.unanswered("r", "", None) == [] and led.approve("r", "owner", 1800.0, late=LATE) is None    # one never shown, one closed
    assert led.lapsed("r", now, 1800.0) is None and led.approval(unseen)["approved"] == -1.0
    card = hold("text-thread")
    assert led.approve("r", "owner", 1800.0, late=LATE) is None and led.lapsed("r", now, 1800.0) is None    # its card has its own words
    old, new = hold(ago=5 * HOURS), hold(ago=4 * HOURS)
    assert [h["id"] for h in led.unanswered("r", "", None)] == [new, old, card]
    assert [h["id"] for h in led.unanswered("r", "", now - 4.5 * HOURS)] == [new, card]        # a message heard after the oldest
    assert led.lapsed("r", now, 1800.0)["id"] == new and led.lapsed("r", now - 4.5 * HOURS, 1800.0) is None
    assert led.lapsed("r", now, 6 * HOURS) is None                                             # inside the window: not lapsed
    assert led.approve("r", "owner", 1800.0, before=now - 4.5 * HOURS, late=LATE) is None      # written before the last was shown
    assert led.approve("r", "owner", 1800.0, word="w0") is None                                # no rule named: none is taken late
    assert led.approve("r", "owner", 1800.0, word="w0", late=("email-out",)) is None           # nor under another rule's name
    assert led.approve("r", "owner", 1800.0, word="w1", late=LATE)["id"] == new
    assert led.unanswered("r", "", None) == [] and led.approve("r", "owner", 1800.0, word="w2", late=LATE) is None   # one answered since: no older one
    assert led.approve("other", "owner", 1800.0, late=LATE) is None                            # another room's word
    again = hold(ago=3 * HOURS)
    assert [h["id"] for h in led.unanswered("r", "", None)] == [again, old, card]              # the last shown waits, and those under it
    text = hold("text-thread", ago=HOURS)
    assert led.approve("r", "owner", 1800.0, word="w3", late=LATE) is None                     # a text's card shown since: the word may be its
    assert [h["id"] for h in led.unanswered("r", "", None)][:2] == [text, again] and led.lapsed("r", now, 1800.0)["id"] == again


def test_the_late_line_fits_the_room_the_hook_keeps_for_it_and_the_setting_says_both_waits():
    longest = max((r["what"] for r in gates.EXTERNAL.values()), key=len) + " (an-example-room-with-a-long-name)"
    line = words.WORD_LATE.format(who="owner", word="approve", what=words.line(longest, 80), ago=words.since(40 * 24 * HOURS), minutes="30",
                                  rest=words.WORD_LATE_NEXT)
    assert len(line) <= context.APPROVAL and "\n" not in line[1:]
    card = words.HELD_LATE.format(ago=words.since(40 * 24 * HOURS), word="approve", minutes="30", rest=words.HELD_LATE_NEXT)
    assert "\n" not in card and len(card) < 160                                   # one line ahead of the card's own
    said = config.YERKD_WORDS["gates"]["approve_minutes"]
    assert "however late" in said and "default 30" in said
