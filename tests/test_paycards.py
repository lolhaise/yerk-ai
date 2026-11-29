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
from test_slash import FAKE, OWNER, ROOM_CH, STRANGER, It, wire

from yerk_ai import doctor, gates, paycards, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import commands
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd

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
        assert doctor.first_secret({"text": line}, values) == ("text", 1, doctor.SAVED), line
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
