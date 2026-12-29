"""The approval word with a slipped key at its end (need 224): a text was held and shown, the owner typed the word and caught
the key beside Enter on the way, the gate read another word and said nothing, and the identical call was held a second time,
so the word had to be typed again. The word followed with no space by what a slipped key leaves (a backslash, a bracket, a
quote: gates.SLIPPED) is the word, read one way in a room's turn, in a reply to a text's card and in the answer to a naming
card (gates.opens). A question mark is never such a mark, a mark before the word is dropped only where it was before, and
another word stays another word. A fake bridge stands in for the Mac and a made-up script for the Discord reader: nothing
leaves the machine, and every number, name and id is a placeholder."""
from __future__ import annotations

import asyncio
import string
from pathlib import Path

from test_go_ahead import approved, say
from test_texting_discord import C1, C2, on
from test_texting_holds import decided, row
from test_texting_holds import setup as cards
from test_texts import TEXT, asked, held, pre, setup, text
from yerk_ai import gates, words
from yerk_ai.texting import discord as tdiscord

YES = ("approve\\", "Approve]", "APPROVE[", "approve'", 'approve"', "approve`", "approve/", "approve=", "approve-", "approve#",
       "approve\\]'", "approve.\\", "approve\\.", "approve…", "approve’", "approve”", "approve\\ the post", "Approve], go ahead",
       "approve\\\nand thanks", ".approve\\")
ASKS = ("approve?", "approve?\\", "approve\\?", "approve?!", "approve…?", "approve？", "approve⁉️")     # it asks, whatever slipped beside it
AROUND = ('"approve"', "'approve'", "`approve`", "(approve)", "[approve]", "*approve*", "~~approve~~", "\\approve", "]approve",
          "¿approve")                                                                  # a mark before it: talk about the word
OTHER = ("approved\\", "approves]", "approve\\d", "approve/deny", "approve\\the", "approve👎", "approve🤔", "\\", "]'", "",
         "I approve\\", "don't approve]", "the approve'")                              # another word, an emoji, or no word at all


def test_the_word_with_a_slipped_key_at_its_end_sends_the_held_text_once_where_the_same_call_was_held_again(tmp_path):
    """The wall: the text was held, the word came with a backslash at its end, and the identical call was held a second time."""
    y, room, ch, log = setup(tmp_path)
    assert held(pre(y, TEXT)) and len(ch.notes) == 1
    assert "[approval] owner said approve: the held a text in your name may run once now" in say(y, room, "approve\\", "m1")
    assert "[approval]" not in say(y, room, "approve\\", "m1")                     # one message, one approval
    assert pre(y, TEXT) == {} and len(ch.notes) == 1                               # the same call, released: no second card
    assert text(y, TEXT) == {"ok": True, "to": "+15550001111", "guid": "GUID-0001"}
    assert text(y, TEXT)["error"] == words.TEXT_NOT_RELEASED and len(asked(log)) == 2     # once: never again on that word
    assert held(pre(y, TEXT))                                                      # the next one is held again
    rows = list(reversed(y.ledger.rows(10, "gates")))
    assert [(r["gate"], r["decision"]) for r in rows] == [
        ("approval", "hold"), ("approval", "approved"), ("approval", "release"), ("text", "sent"), ("approval", "hold")]
    assert rows[1]["detail"] == "a text in your name; by owner" and rows[1]["rule"] == "text-out"


def test_a_question_a_quoted_word_or_another_word_releases_nothing_whatever_key_slipped_beside_it(tmp_path):
    y, room, ch, log = setup(tmp_path)
    assert held(pre(y, TEXT))
    for n, said in enumerate((*ASKS, *AROUND, *OTHER)):
        assert "[approval]" not in say(y, room, said, f"n{n}"), said
    assert approved(y) == [] and held(pre(y, TEXT)) and asked(log) == []             # nothing went, and the call is still held
    assert "[approval]" not in say(y, room, "approve]", "p1", sender="person")      # not an approver, whatever key slipped
    assert "[approval] owner said approve" in say(y, room, "Approve]' thanks", "m2")
    assert pre(y, TEXT) == {} and text(y, TEXT)["ok"] and len(asked(log)) == 2       # the word itself, two keys after it: once


def test_every_mark_a_keyboard_types_but_the_question_mark_is_dropped_from_the_words_end_and_none_new_from_its_start():
    s = gates.settings({})
    assert [p for p in YES if not gates.is_word(p, "owner", s)] == []
    assert [p for p in (*ASKS, *AROUND, *OTHER) if gates.is_word(p, "owner", s)] == []
    assert not gates.is_word("approve\\", "test-webhook", s)
    assert set(string.punctuation) - set(gates.SLIPPED) == {"?"} and set(gates.SLIPPED) - set(string.punctuation) == set("…’”")
    for c in gates.SLIPPED:
        assert gates.is_word(f"approve{c}", "owner", s) and not gates.is_word(f"approve?{c}", "owner", s), c
        assert gates.is_word(f"{c}approve", "owner", s) == (c in ".,!:;"), c           # before the word: as it was read before


def test_an_installs_own_word_is_read_the_same_way_with_its_own_marks_kept_and_an_empty_word_is_said_by_no_message():
    go = gates.settings({"approvers": ["owner", "test-webhook"], "word": "Go"})
    assert gates.is_word("go\\", "owner", go) and gates.is_word("GO] now", "test-webhook", go)
    assert not gates.is_word("go?", "owner", go) and not gates.is_word("going\\", "owner", go) and not gates.is_word("go\\", "stranger", go)
    own = gates.settings({"word": "ok?"})                                           # a word whose own end is a mark: the word whole
    assert gates.is_word("OK?", "owner", own) and gates.is_word("ok?\\ go", "owner", own)
    assert not gates.is_word("ok", "owner", own) and not gates.is_word("ok\\", "owner", own) and not gates.is_word("ok??", "owner", own)
    none = gates.settings({"word": ""})
    assert [p for p in ("", "\\", "...", "]'", "!", "approve") if gates.is_word(p, "owner", none)] == []
    assert gates.opens("Skip\\", "approve", "skip", "edit") == "skip" and gates.opens("edit] new words", "approve", "skip", "edit") == "edit"
    assert gates.opens("nope", "yes", "no") == "" and gates.opens("No.", "yes", "no") == "no" and gates.opens("yes", "") == ""


def test_a_reply_to_a_texts_card_reads_its_word_past_a_slipped_key_and_a_question_stays_the_rooms(tmp_path: Path) -> None:
    h, led, card = cards(tmp_path)
    a, b = decided(led), decided(led, "beta", "g-b", parts=("not tonight",))
    asyncio.run(h.tick())
    for said in ("approve?", "approve?\\", '"approve"', "approved]", "skip?", "skipped\\", "\\"):
        assert asyncio.run(h.word("owner-room", "owner", said, "100")) is False, said      # an ordinary message: the room's
    assert (row(led, a)["state"], row(led, b)["state"]) == ("held", "held")
    assert asyncio.run(h.word("owner-room", "owner", "edit\\", "100")) is True
    assert card.posts[-1][2] == words.TEXTING_EDIT_EMPTY and row(led, a)["state"] == "held"
    assert asyncio.run(h.word("owner-room", "owner", "Approve\\", "100")) is True          # the approval word on a card is send
    assert asyncio.run(h.word("owner-room", "owner", "skip]", "101")) is True
    assert (row(led, a)["state"], row(led, b)["state"]) == ("queued", "skipped")


def test_a_naming_cards_yes_and_no_are_read_past_a_slipped_key_and_a_question_is_no_answer(tmp_path):
    y, rooms, f, tool, dm, chans = on(tmp_path)
    assert asyncio.run(y.control({"discord": {"key": "dana", "first": "Dana", "id": C1}}))["ok"]
    for said in ("yes?", "yes?\\", '"yes"', "yesterday\\", "no?", "\\", "]'"):
        assert asyncio.run(y.texting_word("owner-room", "owner", said, "card-1")) is False, said
    assert not y.discord_list.exists() and "card-1" in y.discord_asked
    assert asyncio.run(y.texting_word("owner-room", "owner", "Yes\\", "card-1")) is True
    assert tdiscord.load(y.discord_list)["dana"].ids == (C1,)
    kept, n = y.discord_list.read_bytes(), len(chans["owner-room"].posts)
    assert asyncio.run(y.control({"discord": {"key": "erin", "first": "Erin", "id": C2}}))["ok"]
    assert asyncio.run(y.texting_word("owner-room", "owner", "no]", f"card-{n + 1}")) is True
    assert y.discord_list.read_bytes() == kept and "erin" not in tdiscord.load(y.discord_list)
    assert chans["owner-room"].posts[-1] == f"edit card-{n + 1}: DRY Discord · Sam Example · not added, nothing written"
