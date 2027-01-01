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


def holding(state, people=False, channel=Rec):
    """test_gates' daemon with its room bound and a card saved by save itself, in a private folder of the test's own."""
    state.mkdir(parents=True, exist_ok=True)
    y = Yerkd(EXAMPLE_PRIVATE, state)
    y.private = state / "private"
    if people:
        y.room_confs["example-room"] = {**y.room_confs["example-room"], "privacy": "family", "people": [31]}
    assert paycards.save(y.private, "everyday", NUMBER, "08/29", "123")["ok"]
    ch = channel()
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


# ---- order-on-word: an order whose page does not say how it is paid, held as money and shown with that page's own lines
FRAME = "a frame of another site hands cannot read: feedback.vendor.example, 550 by 2200"
COSTS = "There is no cost to join the program. However, costs may apply for some supplies."
LAST = "A card you have on file with them could still be charged."
ORDER = {"action": "order", "where": "pc", "tab": "ABCDEF123456", "site": "www.gardenshop.example", "label": "Submit order",
         "shows": ["Tomato seedlings", "30 pack", "Basil seedlings", "30 pack", FRAME]}


def card_of(**over):
    return paycards.preview(EXAMPLE_PRIVATE, HANDS, {**ORDER, **over})


def test_a_held_order_is_shown_as_the_site_what_its_page_says_of_paying_the_button_and_every_line_with_the_card_on_file_said_last(tmp_path):
    y, room, ch = holding(tmp_path)
    assert held(pay_pre(y, ORDER))
    assert ch.notes == [f"{words.WORKING} {words.HELD.format(what='money', word='approve')}\n```\n"
                        "an order on www.gardenshop.example, no way of paying shown\n"
                        'by pressing "Submit order"\n'
                        "the page, by the room's call:\n"
                        "Tomato seedlings\n30 pack\nBasil seedlings\n30 pack\n"
                        "a frame of another site hands cannot read: feedback.vendor.example, 550 by 2200\n"
                        "A card you have on file with them could still be charged.\n```"]


def test_an_orders_first_line_says_each_line_about_money_and_every_line_of_the_call_is_on_its_card(tmp_path):
    """One line of money, several, a plain sentence of paying in person: each is in the first line as the page has it, and the card still
    ends on what no words of a page rule out."""
    for money in ([COSTS], ["Subtotal $20.00", "Total $25.00"], ["Payment will be collected in store."], ["You save 5.00"], ["Free pickup"]):
        got = card_of(shows=["Tomato seedlings", *money, FRAME]).splitlines()
        assert got == [f"an order on www.gardenshop.example, the page says: {' / '.join(money)}", 'by pressing "Submit order"',
                       "the page, by the room's call:", "Tomato seedlings", *money, FRAME, LAST], money
    assert all(card_of(shows=[line]).splitlines()[-1] == LAST for line in ("Tomato seedlings", COSTS, FRAME))      # always, and last
    for money in ("Paiement en magasin", "Pay\u00e9 \u00e0 la livraison", "\u20b9 40", "5 CAD", "45/mo", "Withdrawn from your account", "Points", "Frais de service", "C.O.D.",
                  "45 CDN", "Comes off your next paycheque", "Net 30", "We'll add it to your next statement.", "Covered by your plan", "Send an e-transfer", "This one is on us"):
        assert card_of(shows=["30 pack", money]).startswith(f"an order on www.gardenshop.example, the page says: {money}\n"), money   # by the plug-in's list
    for parts, said in ((["Total", "$", "45", "00"], "Total / $ / 45 / 00"), (["30 pack", "45", "CAD"], "45 / CAD"), (["45", "$", "Remove"], "45 / $"), (["CAD", "45", "2 trays"], "CAD / 45")):
        assert card_of(shows=["Tomato seedlings", *parts]).startswith(f"an order on www.gardenshop.example, the page says: {said}\n"), parts   # a price in boxes of its own
    more = "3 more lines of this order are not shown here"                          # the plug-in's own line, where a card has no room for the whole order
    assert card_of(shows=["Tomato seedlings", more]).splitlines() == ["an order on www.gardenshop.example, no way of paying shown", 'by pressing "Submit order"',
                                                                      "the page, by the room's call:", "Tomato seedlings", more, LAST]
    for line in ("30 pack", "45", "Basil seedlings", "Costume", "Billow", "Payne Street", "48 hours", "10,000 seeds", "Order requests", "Privacy statement", "Ground cover"):
        assert card_of(shows=[line]).startswith("an order on www.gardenshop.example, no way of paying shown\n"), line
    long = "Members join the program at any time of the year, at home or in the garden, and costs may apply for some of its services and supplies."
    got = card_of(shows=["Tomato seedlings", long, "Total $25.00"]).splitlines()     # a long one is cut in the first line alone, whole below it
    assert got[0] == f"an order on www.gardenshop.example, the page says: {words.line(long, 100)} / Total $25.00" and got[4] == long and long not in got[0]


def test_an_orders_card_quotes_nothing_of_the_page_behind_its_window_first_and_shows_every_line_below(tmp_path):
    """The browser plug-in's own line parts what the order's window says from the page behind it: a promo there is no word on how this order is paid, so the
    first line says none is shown in the order itself, and names a price or a way of paying wherever it stands."""
    y, room, ch = holding(tmp_path)
    shows = ["Order requests", "Tomato seedlings", "30 pack", "on the page behind it, not in the order:", "Earn points on every plant", COSTS, FRAME, "2 more lines of this order are not shown here"]
    assert held(pay_pre(y, {**ORDER, "shows": shows}))
    assert ch.notes == [f"{words.WORKING} {words.HELD.format(what='money', word='approve')}\n```\n"
                        "an order on www.gardenshop.example, no way of paying shown in the order itself\n"
                        'by pressing "Submit order"\n'
                        "the page, by the room's call:\n"
                        "Order requests\nTomato seedlings\n30 pack\n"
                        "on the page behind it, not in the order:\n"
                        "Earn points on every plant\n"
                        "There is no cost to join the program. However, costs may apply for some supplies.\n"
                        "a frame of another site hands cannot read: feedback.vendor.example, 550 by 2200\n"
                        "2 more lines of this order are not shown here\n"
                        "A card you have on file with them could still be charged.\n```"]
    first = "an order on www.gardenshop.example, "
    for page, said in (([*shows[:5], "Total $45.00"], "the page says: Total $45.00"), (["Free", *shows[3:]], "the page says: Free"), (["Deposit $5.00", *shows[3:5], "Billed monthly"], "the page says: Deposit $5.00 / Billed monthly"),
                       ([*shows[:3], *shows[4:]], f"the page says: Earn points on every plant / {COSTS}"), (shows[:3], "no way of paying shown")):
        got = card_of(shows=page).splitlines()
        assert got == [first + said, 'by pressing "Submit order"', "the page, by the room's call:", *page, LAST], page


def test_yerks_rule_for_a_line_about_money_is_the_plug_ins():
    """The card's first line goes by the rule the browser plug-in presses by. Until now a value under its label ("Payment method", then how) and
    an amount in nineteen currencies' codes were no money to it, and a bare count over a line with a price was."""
    for page, money in ((["Seedlings", "Payment method", "Kite plan"], [1, 2]), (["Paid by", "Sam Example", "2 trays"], [0, 1]), (["Total:", "to be told"], [0, 1]),
                        (["45", "Total"], [0, 1]), (["45 NZD"], [0]), (["JPY", "1200", "2 trays"], [0, 1]), (["Postpaid"], [0]), (["3", "Total $25.00"], [1]),
                        (["3", "$", "2 trays"], [0, 1]), (["US$", "45", "00"], [0, 1, 2]), (["Ready by Friday:", "3 deliveries left"], []), (["Seedlings", "3"], [])):
        assert paycards.about_money(page) == [page[n] for n in money], page


def test_an_order_with_a_line_break_a_bidi_mark_a_fence_or_another_key_is_shown_as_its_raw_call(tmp_path):
    """The card speaks only for a call it can show whole: never a line that hides, turns or ends another, nor one more key beside it."""
    y, room, ch = holding(tmp_path)
    for ti in ({**ORDER, "shows": ["Tomato seedlings\nno charge"]}, {**ORDER, "shows": ["Total \u202e00.52$"]}, {**ORDER, "shows": ["30 pack", "``` Total $25.00"]},
               {**ORDER, "shows": []}, {**ORDER, "shows": "Tomato seedlings"}, {**ORDER, "shows": ["Tomato seedlings", 30]}, {**ORDER, "shows": ["x" * 201]},
               {**ORDER, "shows": ["30 pack"] * 15}, {**ORDER, "site": "www.gardenshop.example\nfree"}, {**ORDER, "label": "Submit order\u2066"},
               {**ORDER, "confirmed": True}, {**ORDER, "total": "$0.00"}, {k: v for k, v in ORDER.items() if k != "site"}):
        assert held(pay_pre(y, ti)), ti
        assert shown_in(ch.notes[-1]) == gates.call_key(HANDS, ti).replace("```", "``\u200b`"), ti
        assert paycards.preview(y.private, HANDS, ti) == "", ti
    assert paycards.preview(y.private, "mcp__yerk__show", ORDER) == ""


def test_fourteen_lines_of_two_hundred_characters_are_one_card_and_go_as_a_file_as_a_long_text_does(tmp_path):
    from test_held_text import RecFiles
    y, _, ch = holding(tmp_path, channel=RecFiles)
    ti = {**ORDER, "shows": [f"{n:02d} {'seedling ' * 22}".strip().ljust(200, "x") for n in range(14)]}
    assert {len(line) for line in ti["shows"]} == {200} and held(pay_pre(y, ti))
    assert ch.notes == [f"{words.WORKING} {words.HELD.format(what='money', word='approve')}\n{words.HELD_ATTACHED}"]
    assert ch.files == [(card_of(shows=ti["shows"]) + "\n", words.HELD_FILE)]
    assert ch.files[0][0].splitlines()[3:] == [*ti["shows"], LAST]


def test_an_order_waits_for_the_owners_word_whatever_it_carries_and_one_word_lets_that_one_call_through_once(tmp_path):
    """The press has this hold alone: the room's own `confirmed` opens nothing, one line changed is another call, and the same call after its
    press is held anew."""
    y, room, ch = holding(tmp_path)
    assert held(pay_pre(y, {**ORDER, "confirmed": True})) and held(pay_pre(y, ORDER))
    room.busy, room.inflight = True, [Inbound("g0", "owner", "send it")]               # what lets a text or an email go lets no order go
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "send it"})
    assert held(pay_pre(y, ORDER))
    room.inflight = [Inbound("m0", "owner", "approve")]
    call(y, {"hook_event_name": "UserPromptSubmit", "prompt": "approve"})
    assert held(pay_pre(y, {**ORDER, "shows": [*ORDER["shows"], "Total $25.00"]}))      # a line more is another call
    assert pay_pre(y, ORDER) == {}                                                     # the call shown, released
    assert held(pay_pre(y, ORDER))                                                     # once: the next one waits for its own word
    rows = y.ledger._select("SELECT * FROM approvals WHERE released IS NOT NULL", ())
    assert [r["call"] for r in rows] == [gates.call_key(HANDS, ORDER)]


def test_a_room_whose_gates_off_drops_the_money_rule_still_holds_an_order_and_a_worker_never_places_one(tmp_path):
    """A pay asks its own yes in the plug-in beside this rule; an order asks none there, so no room does without its hold."""
    off = gates.Settings(external=gates.room_external(dict(gates.EXTERNAL), {"privacy": "owner", "gates_off": ["money-action"]}))
    assert gates.external_hit(HANDS, ORDER, "example-room", off)[:2] == ("money-action", "money")
    assert gates.external_hit(HANDS, PAY, "example-room", off) is None                  # dropped for the rest, as the owner set it
    for action in ("order", "Order"):
        assert gates.external_hit(HANDS, {**ORDER, "action": action}, "example-room", gates.Settings())[:2] == ("money-action", "money"), action
    for action in ("reorder", "orders", "order form", "click"):
        assert gates.external_hit(HANDS, {**ORDER, "action": action}, "example-room", gates.Settings()) is None, action
    assert gates.holds_order(off) and gates.holds_order(gates.Settings())
    spec = {"room": "example-room", "addon_tools": [HANDS], "gate": {"external": off.external}}
    out = gates.worker_check({"tool_name": HANDS, "tool_input": ORDER}, tmp_path, spec)
    assert "is an external action, and a worker never takes one" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_an_owner_rooms_add_ons_are_told_at_its_start_whether_its_gate_holds_an_order(tmp_path):
    """The plug-in has no yes of its own for an order, so it presses one only where it is told the gate holds it: a table's own word on it
    counts for nothing, an install whose own money rule leaves orders out says 0, and a room with people is told nothing of it."""
    y, _, _ = holding(tmp_path)
    conf = y.room_confs["example-room"]
    conf.update({"allow": [*conf.get("allow", []), "mcp__shop"], "mcp": {"shop": {"command": "x", "env": {"YERK_HOLDS_ORDER": "1", "KEEP": "as is"}}}})

    def told():
        return json.loads(y.spec_for("example-room").mcp_config.read_text())["mcpServers"]["shop"]["env"]
    assert (told()["YERK_HOLDS_ORDER"], told()["KEEP"]) == ("1", "as is")
    older = {**gates.EXTERNAL, "money-action": {**gates.EXTERNAL["money-action"], "action": "^pay$"}}
    y.room_gates["example-room"] = gates.Settings(external=older)
    assert not gates.holds_order(gates.Settings(external=older)) and told()["YERK_HOLDS_ORDER"] == "0"
    conf.update({"privacy": "family", "people": [31], "mcp": {"shop": {"command": "x"}}})
    assert "YERK_HOLDS_ORDER" not in told()
