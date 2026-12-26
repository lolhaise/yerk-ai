"""Checks the /card slash command and the money gate on a purchase: a card the owner approves for buying is saved by the
daemon as NAME.card in the private folder's secrets, from a slash command that reaches no room's session, and the browser
plug-in's pay types it, only in a call the money gate held until the owner said the word with its total shown. This is need
140. The wall the ask hit: the checkout's last step was refused by the browser, and no room held a card; a card a room typed
through a tool call would land in its transcript. Every name, number and amount is a placeholder (4242... is the card
networks' published test number)."""
import asyncio
import json
import logging
import stat

import pytest
from test_gates import Rec, call
from test_pictures import picture
from test_slash import FAKE, OWNER, ROOM_CH, STRANGER, It, wire

from yerk_ai import doctor, gates, paycards, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import commands
from yerk_ai.config import EXAMPLE_PRIVATE, audience
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import SessionTable
from yerk_ai.room import Inbound

NUMBER = "4242424242424242"
PAY = {"action": "pay", "tab": "ABCDEF123456", "card": "everyday", "total": "$31.50", "site": "shop.example.com",
       "label": "Place order", "spots": [{"part": "number", "x": 400, "y": 300}], "confirmed": True}


def slash(dc, who=OWNER, channel=ROOM_CH, **options):
    it = It("card", user=who, channel=channel)
    it.data["options"] = [{"name": k, "type": 3, "value": v} for k, v in options.items()]
    asyncio.run(dc.on_interaction(it))
    return it.said


@pytest.fixture
def y(tmp_path, monkeypatch):
    """test_slash's daemon, its private folder's secrets in the test's own folder, never the example layer's."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.private = tmp_path / "private"
    return d


def test_card_is_saved_by_the_owner_alone_as_a_0600_secret_and_no_answer_or_log_line_holds_its_number(y, tmp_path, caplog):
    dc, room, chan = wire(y)
    caplog.set_level(logging.DEBUG)
    said = slash(dc, card="everyday", number="4242 4242 4242 4242", expiry="08/29", cvc="123", holder="Sam Example", postal="A1A 1A1")
    assert said == [("message", f"{words.DONE} " + words.CARD_SAVED.format(name="everyday", brand="Visa", last4="4242"), True)]
    f = tmp_path / "private" / "secrets" / "everyday.card"
    kept = json.loads(f.read_text())
    assert (kept["number"], kept["expiry"], kept["cvc"], kept["holder"], kept["postal"]) == (NUMBER, "08/29", "123", "Sam Example", "A1A 1A1")
    assert stat.S_IMODE(f.stat().st_mode) == 0o600 and stat.S_IMODE(f.parent.stat().st_mode) == 0o700
    assert not room.busy and chan.replies == [] and chan.notified == []        # nothing reached the room or its channel
    assert NUMBER not in json.dumps(said) and NUMBER not in caplog.text and "08/29" not in caplog.text
    assert [p.name for p in f.parent.iterdir()] == ["everyday.card"]           # no temporary file left beside it
    again = slash(dc, card="everyday", number="5555555555554444", expiry="09/30", cvc="321")
    assert again[0][1] == f"{words.DONE} " + words.CARD_REPLACED.format(name="everyday", brand="Mastercard", last4="4444")
    assert paycards.numbers(tmp_path / "private") == ("5555555555554444",)


def test_card_from_anyone_but_the_owner_saves_nothing(y, tmp_path):
    dc, _, _ = wire(y)
    slash(dc, who=STRANGER, card="everyday", number=NUMBER, expiry="08/29", cvc="123")
    assert not (tmp_path / "private" / "secrets" / "everyday.card").exists()


def test_card_refuses_a_bad_name_a_number_that_fails_its_check_a_bad_expiry_or_cvc_and_a_link_in_its_place(tmp_path):
    private = tmp_path / "private"
    for args, line in (((("Every Day", NUMBER, "08/29", "123")), words.CARD_NAME), (("everyday", "4242424242424241", "08/29", "123"), words.CARD_NUMBER),
                       (("everyday", "4242", "08/29", "123"), words.CARD_NUMBER), (("everyday", NUMBER, "13/29", "123"), words.CARD_EXPIRY),
                       (("everyday", NUMBER, "08/29", "12"), words.CARD_CVC)):
        assert paycards.save(private, *args) == {"ok": False, "line": line}, args
    assert paycards.save(private, "everyday", NUMBER, "08/29", "123", holder="x" * 81)["line"] == words.CARD_LONG
    (private / "secrets").mkdir(parents=True, exist_ok=True)
    (private / "secrets" / "linked.card").symlink_to(tmp_path / "elsewhere")
    assert paycards.save(private, "linked", NUMBER, "08/29", "123")["line"] == words.CARD_LINK.format(name="linked")
    assert paycards.save(private, "everyday", NUMBER, "8 / 2029", "1234")["ok"]          # the expiry as people write it
    assert json.loads((private / "secrets" / "everyday.card").read_text())["expiry"] == "08/29"


def test_the_command_takes_its_card_parts_and_no_room_reads_the_file(y):
    card = next(c for c in commands() if c["name"] == "card")
    assert [(o["name"], o["required"]) for o in card["options"]] == [("card", True), ("number", True), ("expiry", True), ("cvc", True),
                                                                       ("holder", False), ("postal", False)]
    assert all(len(o["description"]) <= 100 for o in card["options"]) and len(card["description"]) <= 100
    folders, _ = y.secrets_at()                                                  # the wall stands: every room's Read denies it
    assert (y.private / "secrets").resolve() in folders


def test_the_wall_a_purchase_is_held_as_money_until_the_owner_says_the_word_its_total_and_card_in_the_exact_call():
    s = gates.Settings()
    rule, what, _ = gates.external_hit("mcp__hands__browser", PAY, "example-room", s)
    assert (rule, what) == ("money-action", "money")
    key = gates.call_key("mcp__hands__browser", PAY)
    _, line = gates.held(what, key, s.word, exact=key)
    assert line.startswith(f"{words.WORKING} {words.HELD.format(what='money', word='approve')}")
    assert all(w in line for w in ('"total": "$31.50"', '"site": "shop.example.com"', '"card": "everyday"'))   # what the owner reads
    for action in ("click", "type", "open", "read"):                             # the rest of a checkout is the browser's own gate
        assert gates.external_hit("mcp__hands__browser", {**PAY, "action": action}, "example-room", s) is None, action
    assert gates.external_hit("mcp__yerk__show", {"action": "pay"}, "example-room", s) is None   # Yerk's own tools are named


def test_a_worker_never_pays(tmp_path):
    spec = {"room": "example-room", "addon_tools": ["mcp__hands__browser"], "gate": {"external": gates.EXTERNAL}}
    out = gates.worker_check({"tool_name": "mcp__hands__browser", "tool_input": {**PAY, "confirmed": False}}, tmp_path, spec)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "is an external action, and a worker never takes one" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_a_saved_cards_number_is_looked_for_by_value_where_a_saved_password_is_whole_and_in_its_groups(tmp_path):
    """numbers() had no caller: the seen refusal, the doctor's scan and its scrub looked only for saved passwords, so a
    saved card's number in a filed line or a day log was found nowhere. doctor.kept gives them both."""
    private = tmp_path / "private"
    assert paycards.save(private, "everyday", NUMBER, "08/29", "123")["ok"]
    assert paycards.save(private, "travel", "378282246310005", "08/29", "1234")["ok"]     # the networks' Amex test number
    values = doctor.kept(private)
    for line in (f"card {NUMBER} ok", "card 4242 4242 4242 4242 ok", "card 4242-4242-4242-4242 ok", "amex 3782 822463 10005"):
        assert doctor.first_secret({"text": line}, values) == ("text", 1, doctor.CARD), line     # its own kind (need 140's last round)
    assert doctor.first_secret({"text": "ending 4242, total 31.50"}, values) is None
    assert doctor.unshaped(f"paid with {NUMBER} today\n".encode(), values) == f"paid with {doctor.MARK} today\n".encode()


def test_a_card_in_digits_of_another_script_or_a_superscript_is_no_card(tmp_path):
    """str.isdigit() takes them: a superscript then crashed the check digit, and Arabic-Indic digits were saved for a card
    the plug-in's own shape check refuses, so /card said saved and pay said no card."""
    private = tmp_path / "private"
    for number in ("424242424242424²", "٤٢٤٢٤٢٤٢٤٢٤٢٤٢٤٢"):
        assert paycards.save(private, "everyday", number, "08/29", "123") == {"ok": False, "line": words.CARD_NUMBER}, number
    assert paycards.save(private, "everyday", NUMBER, "08/29", "١٢٣") == {"ok": False, "line": words.CARD_CVC}
    (private / "secrets").mkdir(parents=True, exist_ok=True)
    (private / "secrets" / "other.card").write_text(json.dumps({"number": "٤٢٤٢٤٢٤٢٤٢٤٢٤٢٤٢"}))
    assert paycards.numbers(private) == ()


# ---- need 140's last round: the hold in plain words, the total first; a card's own kind; a case for each guard a break got past
HANDS = "mcp__hands__browser"
SHOWN = 'pay $31.50 at shop.example.com\nwith card everyday (Visa ending 4242)\nby pressing "Place order"'


def holding(state, people=False):
    """test_gates' daemon with its room bound and a card saved by save itself, in a private folder of the test's own."""
    state.mkdir(parents=True, exist_ok=True)
    y = Yerkd(EXAMPLE_PRIVATE, state)
    y.private = state / "private"
    if people:
        y.room_confs["example-room"] = {**y.room_confs["example-room"], "privacy": "family", "people": [31]}
    assert paycards.save(y.private, "everyday", NUMBER, "08/29", "123")["ok"]
    ch = Rec()
    room = y.add_room("example-room", ch)
    SessionTable(state / "sessions.json").bind("example-room", "sid-g", "one", audience=audience("example-room", y.room_confs["example-room"]))
    return y, room, ch


def pay_pre(y, ti):
    return call(y, {"hook_event_name": "PreToolUse", "tool_name": HANDS, "tool_input": ti})


def held(out):
    return out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


def shown_in(note):
    """The text a hold's card shows the owner, between its fences."""
    return note.split("```\n", 1)[1].rsplit("\n```", 1)[0]


def test_a_held_pay_is_shown_in_plain_words_the_total_first_and_its_card_by_brand_and_last_four_in_every_kind_of_room(tmp_path):
    """The owner was shown the call's key for a held pay, 294 characters of JSON whose last key was the total; a text, an
    email and a delete each had words of their own. Now a purchase has: the total and the store, the card by its name,
    brand and last four off its saved file, and the button pressed, in an owner room and in a room with people alike."""
    for people in (False, True):
        y, room, ch = holding(tmp_path / f"people-{people}", people)
        assert held(pay_pre(y, PAY))
        assert ch.notes == [f"{words.WORKING} {words.HELD.format(what='money', word='approve')}\n```\n{SHOWN}\n```"], people
        assert NUMBER[:12] not in ch.notes[0] and "08/29" not in ch.notes[0] and '"total"' not in ch.notes[0]
    assert paycards.preview(y.private, HANDS, PAY).splitlines() == [f"pay {PAY['total']} at {PAY['site']}", "with card everyday (Visa ending 4242)",
                                                                   'by pressing "Place order"']


def test_a_pay_naming_no_saved_card_says_so_and_a_call_pay_would_not_take_as_it_is_is_shown_as_its_key(tmp_path):
    """The preview speaks only for a call it understands whole: one more key, a line break or a control character in a part
    it shows, a total that is no string, another action word or Yerk's own tool is shown as before, the call's key."""
    y, room, ch = holding(tmp_path)
    assert held(pay_pre(y, {**PAY, "card": "travel"}))
    assert shown_in(ch.notes[-1]) == 'pay $31.50 at shop.example.com\nwith card travel (no such card is saved)\nby pressing "Place order"'
    for ti in ({**PAY, "note": "and a gift card"}, {**PAY, "label": "Place order\nand subscribe"}, {**PAY, "site": "shop.example.com\u202e"},
               {**PAY, "total": 31.5}, {**PAY, "action": "Pay"}):
        assert held(pay_pre(y, ti)), ti
        assert shown_in(ch.notes[-1]) == gates.call_key(HANDS, ti), ti
    assert paycards.preview(y.private, "mcp__yerk__show", PAY) == ""


def test_the_word_after_a_plain_preview_releases_the_exact_call_once_and_the_receipt_is_the_whole_call(tmp_path):
    y, room, ch = holding(tmp_path)
    assert held(pay_pre(y, PAY))
    room.busy, room.inflight = True, [Inbound("m0", "owner", "approve")]       # the owner's word, in the turn
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})
    other = {**PAY, "total": "$3.15"}
    assert held(pay_pre(y, other))                                              # another total is another call: held
    assert pay_pre(y, PAY) == {}                                                # the call shown, released
    assert held(pay_pre(y, PAY))                                                # once: the next one is held again
    rows = y.ledger._select("SELECT * FROM approvals ORDER BY id", ())
    assert [(r["call"], bool(r["approved"]), bool(r["released"])) for r in rows] == [
        (gates.call_key(HANDS, PAY), True, True), (gates.call_key(HANDS, other), False, False), (gates.call_key(HANDS, PAY), False, False)]


def test_seen_refuses_a_line_holding_a_saved_cards_number_naming_its_own_kind_and_files_nothing(tmp_path):
    """Y16: the daemon's own seen call, the case before asked the helper only; and its kind is a card's, never a password's."""
    y, _, _ = holding(tmp_path)
    pic = picture(tmp_path, "example-room", "m-1")
    for text, shows, part in (("EX-42\nthe receipt shows 4242 4242 4242 4242\nthanks", "a receipt", "text"),
                              ("EX-42", f"a receipt\npaid by {NUMBER}", "shows")):
        r = asyncio.run(y.tool_seen("example-room", str(pic), text, shows))
        assert r == {"ok": False, "error": words.SEEN_SECRET.format(n=2, part=part, kind="saved card number")}, r
    assert not pic.with_name("photo.seen.txt").exists()


def test_the_action_rule_holds_pay_in_any_case_and_only_the_whole_word(tmp_path):
    """Y04, Y05: the rule matched without its anchors (an action that only holds a money word was held) and without (?i)."""
    s = gates.Settings()
    for action in ("pay", "Pay", "PAY", "Purchase"):
        assert gates.external_hit(HANDS, {**PAY, "action": action}, "example-room", s)[:2] == ("money-action", "money"), action
    for action in ("repay", "payee", "pay ", "prepayment", ["pay"]):
        assert gates.external_hit(HANDS, {**PAY, "action": action}, "example-room", s) is None, action


def test_an_action_rule_never_holds_a_call_that_has_no_action(tmp_path):
    """Y06: an add-on call with no action, or an empty one, is no purchase."""
    s = gates.Settings()
    for ti in ({"tab": "ABCDEF123456", "label": "Pay now"}, {"action": "", "total": "$31.50"}, {"action": None}):
        assert gates.external_hit(HANDS, ti, "example-room", s) is None, ti


def test_a_cvc_of_five_digits_or_two_is_no_cvc(tmp_path):
    """Y11: the cvc is 3 or 4 digits; 12345 was saved."""
    for cvc in ("12345", "12", "1234 5"):
        assert paycards.save(tmp_path / "private", "everyday", NUMBER, "08/29", cvc) == {"ok": False, "line": words.CARD_CVC}, cvc
    assert not (tmp_path / "private" / "secrets" / "everyday.card").exists()


def test_no_card_log_line_holds_the_number_as_it_was_typed_or_as_digits_alone(y, caplog):
    """Y19: the case before looked for the digits alone, and the number was typed in fours, so a log line carrying it as typed
    passed; each spelling the owner may type is looked for, and the digits alone."""
    dc, _, _ = wire(y)
    caplog.set_level(logging.DEBUG)
    for typed in ("4242 4242 4242 4242", "4242-4242-4242-4242", NUMBER):
        said = slash(dc, card="everyday", number=typed, expiry="08/29", cvc="123")
        assert said[0][1].startswith(words.DONE), said
        assert typed not in caplog.text and NUMBER not in caplog.text and typed not in json.dumps(said)
    assert "/card saved everyday ending 4242" in caplog.text
