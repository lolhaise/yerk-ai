"""Checks the owner's standing word that one order is placed again with no card each time (order-standing). The case behind it: the
owner had said once that a room was to go on placing one order by itself, and the money gate holds every order whose page does not
say how it is paid, so each time a card would have stood there and waited for them. Now an order that went once on their word
on a card goes again with none, on their own words and once in seven days at most, while its page says of money what it said then; a
line about money more, less or other, another button, another site and anyone else's call wait for the word as before. Every shop,
plant, room and sentence here is a placeholder."""
import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest
from test_gates import call, gated
from test_paycards import HANDS, PAY, held, holding, shown_in
from test_standing_word import admin

from yerk_ai import abilities, gates, paycards
from yerk_ai import words as W
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.room import Inbound

SHOP, BUTTON = "gardenshop.example", "Submit order"
COSTS = "There is no cost to join the garden club. However, costs may apply for some supplies."
MONEY = [COSTS, "Paid in store"]
SHOWS = ["Tomato seedlings", "30 pack", "3 deliveries left", *MONEY, "a frame of another site hands cannot read: feedback.vendor.example, 550 by 2200"]
ORDER = {"action": "order", "where": "pc", "tab": "ABCDEF123456", "site": SHOP, "label": BUTTON, "shows": SHOWS}
ASK = "Approve, and from now on place this one again every month, you need no yes from me for it."
SAID = "place this one again every month"
DAY = 86400.0
# the same order as the browser plug-in hands it over from a window of its own: nothing of money in it, and under the plug-in's own line the page behind
OWN, FRAME = SHOWS[:3], SHOWS[-1]
PROMOS = [COSTS, "Most insurance plans accepted"]
WINDOW = [*OWN, paycards.BEHIND, *PROMOS, FRAME]
TURNED_DOWN = 'browser ordered nothing: 1 line about money on tab ABCDEF123456 (gardenshop.example) is not in shows, so the owner was not shown it.'


class Garden:
    """test_paycards' daemon, its room an owner room with the browser plug-in's tool, and a clock the test moves on."""

    def __init__(self, tmp_path, monkeypatch, **kind):
        self.y, self.room, self.ch = holding(tmp_path, **kind)
        self.file = tmp_path / "rooms" / "example-room" / "override.json"
        self.ahead, real = 0.0, time.time
        monkeypatch.setattr(time, "time", lambda: real() + self.ahead)

    def days(self, n):
        self.ahead += n * DAY

    def says(self, text, mid="m7", sender="owner"):
        """`text` the message of the running turn, as the room is sent it: the approval word in it is read by its hook."""
        self.room.busy, self.room.inflight = True, [Inbound(mid, sender, text, received=time.time())]
        call(self.y, {"hook_event_name": "UserPromptSubmit", "prompt": text})

    def order(self, use="", session="sid-g", tool=HANDS, **over):
        """The gate's answer to the order with `over` in place of its parts: {} lets it through."""
        ti = {k: v for k, v in {**ORDER, **over}.items() if v is not None}
        return call(self.y, {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, "session_id": session, "cwd": str(self.file.parent / "work"),
                             **({"tool_use_id": use} if use else {})})

    def ended(self, use, error=""):
        call(self.y, {"hook_event_name": "PostToolUseFailure" if error else "PostToolUse", "tool_name": HANDS, "tool_use_id": use, **({"error": error} if error else {})})

    def standing(self, said=SAID, what="", order=SHOP, frm="example-room"):
        """The room's `schedule` tool with action "standing": no `order` lists them."""
        return asyncio.run(self.y.tool_schedule(frm, {"action": "standing", "order": order, "said": said, "what": what}))

    def rows(self, n=1):
        return [(r["gate"], r["decision"], r["rule"]) for r in self.y.ledger.rows(n, "gates")]

    def kept(self):
        return json.loads(self.file.read_text())["orders"] if self.file.is_file() else []


@pytest.fixture
def g(tmp_path, monkeypatch):
    return Garden(tmp_path, monkeypatch)


@pytest.fixture
def given(g):
    """The order held, approved, placed and made standing by the owner's one message, and eight days gone since."""
    assert held(g.order())
    g.says(ASK)
    assert g.order() == {} and g.standing()["ok"]
    g.days(8)
    g.ch.notes.clear()
    return g


def kept_from(g, shows):
    """The order with `shows` held, approved, placed and made standing by the owner's one message, and eight days gone since: what was kept of money, the
    order's own lines and those of the page behind it."""
    assert held(g.order(shows=shows))
    g.says(ASK)
    assert g.order(shows=shows) == {} and g.standing()["ok"]
    g.days(8)
    g.ch.notes.clear()
    return g.kept()[0]["money"], g.kept()[0].get("behind", [])


def told(out):
    """What a held call tells the room's own session."""
    assert held(out)
    return out["hookSpecificOutput"]["permissionDecisionReason"]


def shown(g, n=1):
    """The cards the room was shown since, each a held order's."""
    assert len(g.ch.notes) == n and all(x.startswith(f"{W.WORKING} {W.HELD.format(what='money', word='approve')}") for x in g.ch.notes), g.ch.notes
    return True


# ---- the whole of it
def test_an_order_that_went_on_the_owners_word_goes_again_on_their_standing_word_with_no_card_and_waits_the_day_after(g):
    """The wall: the owner had said this order was to go on by itself, and each time a card stood there and waited for them. Held,
    approved and placed once, then kept on their own words, the same order goes eight days on with no card, one delivery fewer on its page
    and in another tab; the row of it names their message, and the day after the same call waits for the word again."""
    assert held(g.order()) and shown(g)
    g.says(ASK)
    assert g.order() == {} and g.rows() == [("approval", "release", "money-action")]
    assert g.standing() == {"ok": True, "line": W.ORDERS_ON.format(site=SHOP, label=BUTTON, word="approve", money=f"the page says: {COSTS} / Paid in store")}
    now = g.kept()
    assert now == [{"site": SHOP, "label": BUTTON, "money": MONEY, "day": now[0]["day"], "by": "m:m7"}] and now[0]["day"]
    g.days(8)
    g.ch.notes.clear()
    g.says("[a note set earlier is due] place the seedlings' order again", mid="n1", sender="yerk")
    later = {"tab": "0123456789AB", "shows": [*SHOWS[:2], "2 deliveries left", *SHOWS[3:]]}
    assert g.order(use="toolu_1", **later) == {} and g.ch.notes == []
    row = g.y.ledger.rows(1, "gates")[0]
    assert (row["gate"], row["decision"], row["rule"], row["tool"], row["tool_use_id"]) == ("approval", "standing", "money-action", HANDS, "toolu_1")
    assert row["detail"].startswith("money: ") and row["detail"].endswith("; on the owner's standing word, m:m7")
    went = g.y.ledger.rows(1, "approvals")[0]                      # what went is on file whole, as a card's call is, and its end beside it
    assert (went["call"], went["approved_by"], went["ended"]) == (gates.call_key(HANDS, {**ORDER, **later}), "standing", None)
    g.ended("toolu_1")
    assert g.y.ledger.rows(1, "approvals")[0]["ended"]
    g.days(1)
    assert held(g.order(**later)) and shown(g) and g.rows() == [("approval", "hold", "money-action")]


# ---- an order in a window of its own: the page behind it is named apart, and the word goes by the order's own lines
def test_an_order_in_a_window_of_its_own_goes_again_while_the_promos_on_the_page_behind_it_change(g):
    """The wall: the order said nothing of money, and the two lines its card quoted and its word was kept by were a shop's promos on the page behind
    its window, so one promo changed in the four weeks between two orders and the card stood there again."""
    assert held(g.order(shows=WINDOW))
    assert shown_in(g.ch.notes[0]).splitlines()[0] == f"an order on {SHOP}, no way of paying shown in the order itself"
    g.says(ASK)
    assert g.order(shows=WINDOW) == {}
    assert g.standing() == {"ok": True, "line": W.ORDERS_ON.format(site=SHOP, label=BUTTON, word="approve", money="no way of paying shown in the order itself")}
    assert g.kept()[0]["money"] == []
    g.ch.notes.clear()
    later = ["Tomato seedlings", "30 pack", "2 deliveries left", paycards.BEHIND, "Earn points on every plant", "Free bulbs with every tray in May"]
    for n, page in enumerate((later, [*later[:3], FRAME], [*later[:3], "4 more lines of this order are not shown here"], WINDOW)):    # with nothing behind, no such line
        g.days(8)
        assert g.order(use=f"toolu_{n}", shows=page) == {} and g.ch.notes == [], page
        row = g.y.ledger.rows(1, "gates")[0]
        assert (row["decision"], row["rule"], row["tool_use_id"]) == ("standing", "money-action", f"toolu_{n}") and row["detail"].endswith("standing word, m:m7")


@pytest.mark.parametrize("line", ["Total $45.00", "Orders are now charged to your account", "Billed monthly", "Price to be confirmed", "Save 20%", "Save $10",
                                  "Free shipping over $50", "Costs 45", "Co-insurance applies", "We take it from your savings account"])
def test_what_the_page_behind_says_of_a_price_or_a_way_of_paying_is_new_and_waits_for_the_word(g, line):
    assert kept_from(g, WINDOW) == ([], [])
    assert held(g.order(shows=[*WINDOW[:-1], line, FRAME])) and shown(g)
    assert g.order(shows=WINDOW) == {}


def test_a_price_on_the_page_behind_changed_by_one_digit_waits_for_the_word(g):
    page = [*WINDOW[:-1], "Total $45.00", FRAME]
    assert kept_from(g, page) == ([], ["Total $45.00"])
    for other in ("Total $46.00", "Total $45.01"):
        assert held(g.order(shows=[*WINDOW[:-1], other, FRAME])), other
    assert g.order(shows=[*OWN, paycards.BEHIND, "Total $45.00"]) == {}                            # the promos beside it gone: the same order


def test_another_name_under_billed_to_on_the_page_behind_waits_for_the_word(g):
    page = [*OWN, paycards.BEHIND, "Free bulbs in May", "Billed to", "The Example Garden Club"]
    assert kept_from(g, page) == ([], ["Billed to", "The Example Garden Club"])
    assert held(g.order(shows=[*page[:-1], "Sam Example"]))
    assert g.order(shows=[*OWN, paycards.BEHIND, "Billed to", "The Example Garden Club", "Earn points on every plant"]) == {}


@pytest.mark.parametrize("line", ["Free", "Earn points on every plant", "costs may apply", "Total $45.00"])
def test_any_line_about_money_new_or_gone_in_the_order_itself_waits_for_the_word_a_shops_talk_too(g, line):
    """In the order's own window nothing is talk: where "Free" stood, its going is the price that is not said. A line that stands on the page behind now is
    gone from the order, a price as well."""
    with_it = [*OWN, line, *WINDOW[3:]]
    assert kept_from(g, with_it) == ([line], [])
    assert held(g.order(shows=WINDOW))                                                             # gone
    assert held(g.order(shows=[*OWN, paycards.BEHIND, line, *PROMOS, FRAME]))                      # on the page behind now, and no more in the order
    assert g.order(shows=with_it) == {}
    g.days(8)
    g.says(ASK, mid="m8")
    assert held(g.order(shows=WINDOW, label="Place order"))                                        # and new: an order that had none of it
    g.says(ASK, mid="m9")
    assert g.order(shows=WINDOW, label="Place order") == {} and g.standing()["ok"]
    g.days(8)
    assert held(g.order(shows=with_it, label="Place order")) and g.order(shows=WINDOW, label="Place order") == {}


def test_a_word_kept_from_a_call_that_named_nothing_behind_goes_by_every_line_and_waits_for_one_that_does(g):
    """What an older plug-in handed over, or a page whose window is none: each line counts on that side, so the two are not the same order."""
    flat = [*OWN, *PROMOS, FRAME]
    assert kept_from(g, flat) == (PROMOS, [])
    assert held(g.order(shows=WINDOW)) and g.order(shows=flat) == {}
    g.days(8)
    for near in ("On the page behind it, not in the order:", f"{paycards.BEHIND} ", f" {paycards.BEHIND}", paycards.BEHIND[:-1]):   # a page's own words, and none of the plug-in's
        assert paycards.counted([*OWN, near, *PROMOS]) == (PROMOS, []), near
    assert paycards.counted([*OWN, paycards.BEHIND, "Free", paycards.BEHIND, "Gratis", "Total $1.00"]) == ([], ["Total $1.00"])  # the first of two: all under it is behind


def test_which_lines_of_the_page_behind_are_a_shops_talk():
    """Talk names no amount and no way of paying: only a promo's words, alone or in a sentence. Anything else about money is compared, and so is what a label
    names, whatever it says; a number alone goes with the line it stands under."""
    def under(*lines):
        own, behind = paycards.counted([paycards.BEHIND, *lines])
        assert own == []
        return behind
    for talk in ("Earn points on every plant", "Most insurance plans accepted", "costs may apply", COSTS, "Free", "Get free advice from a gardener.*", "Complimentary repotting", "Gratis",
                 "Savings all week", "Saving seeds", "Spring sale", "Sales end Friday", "Collect 20,000 points", "Rewards", "Discounts", "A discount for members", "Coupons", "Promo",
                 "Promotional tray", "Gift cards", "A gift card for a friend", "Insured growers", "Coverage", "Your plants are covered by the club", "Buy a tray", "Buying bulbs", "Purchases",
                 "Livraison gratuite", "Gratuit", "Le co\u00fbt peut changer", "Cout", "Rabais", "Sans frais", "Cost-free", "FREE", "Tips for dry spells", "Tip of the week",
                 "Spend less time weeding", "New in store", "Ask us in person", "Find your balance", "Points balance", "Premium bulbs", "Articles of interest", "Free trial", "Free shipping",
                 "Subscribe to our letter", "You can withdraw your consent at any time", "Add your health card", "Your loyalty card", "Take charge of your lawn", "Due to the frost we open late",
                 "Sold out", "Get a quote", "Financial help for new growers", "Money back"):
        assert paycards.about_money([talk]) == [talk] and under(talk) == [], talk
    for line in ("Orders are now charged to your account", "Billed monthly", "Price to be confirmed", "Save 20%", "Save $10", "Saved 5.00", "20% off bulbs", "Free shipping over $50", "Total $45.00",
                 "45 CAD", "CAD 45", "Free for 30 days, then 9 per month", "Costs 45", "Cost: 45", "Co\u00fbt : 45", "\u20ac", "Co-insurance", "coinsurance applies", "Pay less with points",
                 "Gratuity", "Frais de livraison", "From your savings account", "On your rewards account", "Buy now, pay later", "Cost", "Savings:", "Balance", "Balance due", "Your card will be used",
                 "Interest is charged from day 30", "Your trial ends and billing starts", "We take it from your balance and bill the rest", "Withdrawn from your account", "Pay in store",
                 "Amount due to be settled", "It is due to be taken on Friday", "Shipping fees apply", "Charging your account", "Insurance premiums", "You are subscribed", "Spend over your limit and a fee applies"):
        assert under(line) == [line], line
    for word in ("charge", "charged", "billed", "bill", "invoice", "pay", "paid", "prepaid", "payment", "fee", "deposit", "due", "owing", "credit", "debit", "refund", "tax", "card",
                 "cash", "cheque", "price", "total", "amount", "rent", "loan", "subscription", "voucher", "rebate", "settled", "deducted", "at pickup", "on file", "on your account", "to your account", "monthly", "net 30", "facture", "frais", "solde"):
        line = f"Free trays, {word}, and points"                                                     # one word of paying, whatever promo stands round it
        assert under(line) == [line], word
    assert under("Payment method", "Kite plan", "Free") == ["Payment method", "Kite plan"]
    assert under("Free with your order:", "a watering can") == ["Free with your order:", "a watering can"]
    assert under("Estimated total", "Free", "Points", "12,450") == ["Estimated total", "Free"]       # a balance of points is talk as its line is
    assert under("Points", "45", "CAD", "Total (2 trays)", "45", "00") == ["45", "CAD", "Total (2 trays)", "45", "00"]
    assert paycards.counted(["Billed to", paycards.BEHIND, "Kite plan", "45"]) == (["Billed to"], [])   # a line over the plug-in's own names nothing under it


# ---- held, as any order
@pytest.mark.parametrize("money", [[*MONEY, "Total $25.00"], [COSTS], [], [COSTS, "Paid in store", "Paid in store"], [COSTS, "Payment: 10% in store"]],
                         ids=["one more", "one less", "none left", "the same one twice", "another"])
def test_a_page_with_a_line_about_money_more_less_or_other_waits_for_the_word(given, money):
    assert held(given.order(shows=[*SHOWS[:3], *money, SHOWS[-1]])) and shown(given)
    assert given.order() == {}                                     # its own page still goes: a card shown takes nothing of the word


def test_a_price_changed_by_one_digit_waits_for_the_word_and_the_same_price_in_another_place_does_not(g):
    price = ["Tomato seedlings", "Subtotal $20.00", "Total $25.00"]
    assert held(g.order(shows=price))
    g.says(ASK)
    assert g.order(shows=price) == {} and g.standing()["ok"]
    g.days(8)
    for other in ("Total $26.00", "Total $25.01", "Total $2.500", "Total $125.00"):
        assert held(g.order(shows=[*price[:2], other])), other
    assert g.order(shows=["Total $25.00", "Tomato seedlings", "Subtotal $20.00"]) == {}


def test_who_pays_named_on_the_line_under_its_label_is_about_money_too(g):
    """A page that says "Billed to" and, under it, who: that second line holds no word of paying, and another name there is another payer."""
    page = ["Tomato seedlings", "Billed to", "The Example Garden Club"]
    assert held(g.order(shows=page))
    g.says(ASK)
    assert g.order(shows=page) == {} and g.standing()["ok"] and g.kept()[0]["money"] == page[1:]
    g.days(8)
    assert held(g.order(shows=[*page[:2], "Sam Example"])) and g.order(shows=page) == {}


def test_another_buttons_words_wait_for_the_word(given):
    for label in ("Place order", "Submit Order", "Submit order ", "Submit"):
        assert held(given.order(label=label)), label
    assert given.order() == {}


def test_another_site_a_subdomain_of_it_and_one_whose_name_ends_in_it_wait_for_the_word(given):
    for site in ("seedshop.example", f"eu.{SHOP}", f"www.{SHOP}", f"evil-{SHOP}", f"{SHOP}.evil.example", "shop.example", "example", SHOP.upper()):
        assert held(given.order(site=site)), site
    assert given.order() == {}


def test_a_call_that_is_no_plain_order_waits_for_the_word(given):
    """One no card can show in words (a line with a break in it, a mark that turns it round, a key more, a part that is missing) is shown raw."""
    for over in ({"shows": [*SHOWS[:2], "3 deliveries left\nno charge", *SHOWS[3:]]}, {"shows": [*SHOWS, "\u202e"]}, {"total": "$0.00"}, {"confirmed": True},
                 {"tab": None}, {"action": "Order"}, {"shows": " / ".join(SHOWS)}, {"shows": [*SHOWS, 7]}):
        given.ch.notes.clear()
        assert held(given.order(**over)) and shown(given), over
        assert shown_in(given.ch.notes[0]).startswith(f"{HANDS} {{"), over
    assert given.order() == {}


def test_a_workers_call_and_one_of_any_session_but_the_rooms_own_wait_or_are_refused(given, tmp_path):
    """The word is the room's own session's: a worker's gate knows none and places no order, and a call that comes from the room's folder
    under another session (a worker's, a copy's, one from before) is held."""
    for session in ("sid-worker", "", "SID-G"):
        assert held(given.order(session=session)) and given.rows() == [("approval", "hold", "money-action")], session
    spec = {"room": "example-room", "addon_tools": [HANDS], "gate": given.y.workers.room_gate("example-room")}
    out = gates.worker_check({"tool_name": HANDS, "tool_input": ORDER}, tmp_path, spec)
    assert "is an external action, and a worker never takes one" in out["hookSpecificOutput"]["permissionDecisionReason"]
    assert given.order() == {}


def test_a_room_with_people_places_none_on_it_whatever_its_override_says(given, tmp_path, monkeypatch):
    with_people = Garden(tmp_path / "other", monkeypatch, people=True)
    with_people.file.parent.mkdir(parents=True, exist_ok=True)
    with_people.file.write_text(json.dumps({"orders": given.kept()}))
    assert with_people.y.orders("example-room") == {} and held(with_people.order()) and shown(with_people)
    assert given.order() == {}


def test_an_installs_own_rule_that_names_the_call_holds_it_under_its_own_name(given):
    """The word lifts the built-in money rule's hold of an order and no other's, in a room that does without that rule for the rest too."""
    for off in ([], ["money-action"]):
        gated(given.y, {"external": {"shop-orders": {"tool": "^mcp__hands__", "action": "^order$", "what": "an order at a shop"}}, "gates_off": off})
        out = given.order()
        assert held(out) and given.rows() == [("approval", "hold", "shop-orders")], off
        assert out["hookSpecificOutput"]["permissionDecisionReason"].startswith("Held: an order at a shop")
    assert [r["approved_by"] for r in given.y.ledger.rows(2, "approvals")] == [None, None]        # held, so none went
    gated(given.y, {"gates_off": ["money-action"]})
    assert given.order() == {}


def test_taken_back_on_the_owners_words_it_waits_for_the_word_again(given):
    given.says("Ask me again before you order those seedlings.", mid="m9")
    assert given.standing(what="off") == {"ok": False, "line": W.PEOPLE_NOT_SAID}                  # the words of an earlier turn
    assert given.standing("ask me again before", what="off") == {"ok": True, "line": W.ORDERS_OFF.format(site=SHOP, word="approve")}
    assert given.kept() == [] and held(given.order()) and shown(given)
    assert given.standing("ask me again before", what="off") == {"ok": True, "line": W.ORDERS_OFF_SAME.format(site=SHOP, word="approve", orders="none")}


def test_a_row_of_the_override_that_does_not_read_whole_gives_nothing_and_is_never_a_crash(given):
    row = given.kept()[0]
    bad = [{**row, "money": "Paid in store"}, {**row, "money": [*MONEY, 7]}, {**row, "money": None}, {k: v for k, v in row.items() if k != "money"},
           {**row, "behind": "Total $45.00"}, {**row, "behind": [7]}, {**row, "behind": None}, {**row, "site": [SHOP]}, {**row, "label": [BUTTON]}, {**row, "label": ""}, {**row, "by": ["m:m7"]}, {k: v for k, v in row.items() if k != "by"}, [row], SHOP, 7, None]
    for orders in [*([x] for x in bad), {SHOP: row}, row, SHOP, 7, None]:
        given.file.write_text(json.dumps({"orders": orders}))
        assert held(given.order()), orders
        assert given.standing(order="") == {"ok": True, "line": W.STANDING_NOW.format(word="approve", rooms="none", orders="none")}, orders
    given.file.write_text(json.dumps({"orders": [*bad, row]}))                                     # one that reads stands beside them
    assert given.order() == {}
    given.file.write_text('{"orders": [')                                                          # a file that is no table: nothing is written over it
    given.days(8)
    assert held(given.order()) and given.standing() == {"ok": False, "line": W.OVERRIDE_UNREAD.format(room="example-room")}


# ---- once in seven days, whatever road the last one took
def test_seven_days_are_counted_from_the_last_order_on_it_on_a_card_or_on_the_word(g):
    assert held(g.order())
    g.says(ASK)
    assert g.order() == {} and g.standing()["ok"] and held(g.order())                               # the one just placed on a card counts
    g.days(6.9)
    assert held(g.order())
    g.days(0.2)
    assert g.order() == {} and held(g.order())                                                     # one on the word counts the same
    g.days(3)
    g.says("approve", mid="m8")
    assert held(g.order()) and held(g.order(shows=[*SHOWS, "Total $25.00"]))
    g.says("approve", mid="m9")                                                                    # another price, placed on a card
    assert g.order(shows=[*SHOWS, "Total $25.00"]) == {}
    g.days(6.9)
    assert held(g.order())
    g.days(0.2)
    assert g.order() == {}


def test_the_owners_word_on_a_card_places_it_once_and_the_standing_word_never_a_second_time_beside_it(given):
    """Shown on a card two days after one went, approved there, and let through once the seven days are over: on that card, and no more."""
    assert given.order() == {}
    given.days(6.995)
    assert held(given.order())
    given.says("approve", mid="m8")
    given.days(0.01)
    assert given.order() == {} and given.rows() == [("approval", "release", "money-action")]
    assert held(given.order())


def test_of_two_calls_at_one_moment_one_goes(given, monkeypatch):
    """The second call comes while the first one looks in the ledger for an order that went: it waits for the first one's row, and that holds it."""
    led, looking, came = given.y.ledger, threading.Event(), threading.Event()
    led._insert("approvals", {"room": "example-room", "rule": "x", "call": "mcp__other__tool {}", "approved": time.time(), "released": time.time()})   # a row to look at

    class Door:
        """The ledger's lock, which tells when the second call stands before it."""
        lock = led.lock

        def __enter__(self):
            if looking.is_set() and self.lock.locked():
                came.set()
            self.lock.acquire()

        def __exit__(self, *_):
            self.lock.release()
    look_and_write = led.order_again

    def order_again(*given_to):
        def look(call, error):
            if looking.is_set():                                   # the second one looks beside the first: nothing kept it out
                came.set()
            looking.set()
            assert came.wait(30), "the second call never came to the ledger"
            return same(call, error)
        *rest, same = given_to
        return look_and_write(*rest, look)
    monkeypatch.setattr(led, "lock", Door())
    monkeypatch.setattr(led, "order_again", order_again)

    def one(n):
        out, *_ = given.y.pre_tool("example-room", given.room, "sid-g", {"tool_name": HANDS, "tool_input": {**ORDER, "tab": f"TAB{n}"}, "tool_use_id": f"u{n}"})
        return held(out)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(one, 1)
        assert looking.wait(30), "the first call never looked in the ledger"
        second = pool.submit(one, 2)
        assert (first.result(30), second.result(30)) == (False, True)


def test_an_order_the_browser_turned_down_went_nowhere_and_one_that_may_have_gone_counts(given):
    """The browser plug-in reads the page again as it presses and presses nothing where that page says more than the call: the call made again with
    the page's own lines goes, since nothing was placed. A call that ran into its time limit, or ended with no word of what it did, may have been."""
    for n, error in enumerate((TURNED_DOWN, "browser refused: order needs shows, 1 to 14 lines of the page.",
                                 "browser could not run: reading the tab timed out.")):
        assert given.order(use=f"down-{n}") == {}
        given.ended(f"down-{n}", error)
    assert given.order(use="unsure") == {}
    given.ended("unsure", 'browser cannot say whether "Submit order" on tab ABCDEF123456 was pressed: the page did not answer.')
    assert held(given.order())
    for n, error in enumerate(('MCP server "hands" tool "browser" timed out after 60s', f"the shop says: {TURNED_DOWN}", "the shop says: browser could not run: x", "")):
        given.days(8)
        assert given.order(use=f"gone-{n}") == {}
        given.ended(f"gone-{n}", error)
        assert held(given.order()), error


def test_one_a_restart_cut_short_is_shown_on_a_card_that_says_it_may_have_gone(given):
    assert given.order(use="cut") == {}
    given.y.started = time.time() + 1                                                              # the daemon up again, that call never back
    assert held(given.order())
    assert "a restart cut it: it may have gone through already" in given.ch.notes[0]


# ---- why one that has the word waits all the same: the room's own text, never the card's
def test_a_held_order_that_has_the_word_tells_its_room_which_lines_about_money_are_new_and_which_are_gone(g):
    page = [*OWN, "Free", "Free", paycards.BEHIND, *PROMOS, "Total $45.00"]
    assert kept_from(g, page) == (["Free", "Free"], ["Total $45.00"])
    long = "Members pay for their trays at any time of the year, at home or in the garden, and a late one is charged to the account on file."
    past = " (on the page behind it)"
    for shows, what in (([*OWN, "Free", "Free", paycards.BEHIND, "Total $46.00"], f"new: Total $46.00{past}; gone: Total $45.00{past}"),
                        ([*OWN, "Free", paycards.BEHIND, "Total $45.00"], "gone: Free"),
                        ([*OWN, "Free", "Free", "Total $45.00"], f"new: Total $45.00; gone: Total $45.00{past}"),      # the same price, in the order itself now
                        ([*page, "Billed monthly", long], f"new: Billed monthly{past} / {W.line(long, 100)}{past}"),
                        (OWN, f"gone: Free / Free / Total $45.00{past}")):
        g.ch.notes.clear()
        why = f" The owner's standing word covers this order, but its page says other things of money now ({what})."
        assert told(g.order(shows=shows)).endswith(why), what
        assert shown(g) and "standing word" not in g.ch.notes[0] and "other things of money" not in g.ch.notes[0]
    assert W.ORDER_HINT.format(word="approve") not in told(g.order(shows=OWN))
    assert told(g.order(shows=OWN, label="Place order")).endswith(W.ORDER_HINT.format(word="approve"))      # a button that has no word: how one is kept, as ever
    here = told(g.order(shows=page, session="sid-worker"))                                         # not the room's own session, its page the same: neither reason, and no hint
    assert "standing word" not in here and "`schedule` action" not in here
    assert g.order(shows=page) == {}


def test_a_held_order_that_has_the_word_tells_its_room_when_the_last_one_went_or_may_have_or_is_yet_to_go(given):
    def why(how, at):
        return f" The owner's standing word covers this order, but once in 7 days at most, and one {how} ({W.day_clock(at)})."

    def last():
        return given.y.ledger._select("SELECT * FROM approvals WHERE released IS NOT NULL ORDER BY id DESC LIMIT 1", ())[0]["released"]
    now = datetime.fromtimestamp(time.time())
    given.days(1.5 - (now.hour * 3600 + now.minute * 60) / DAY)                                    # noon of the next day, so no midnight falls between two looks
    assert given.order(use="one") == {}
    given.ended("one")
    at = last()
    assert told(given.order()).endswith(why("went already", at)) and W.day_clock(at).count(" ") == 0    # today: the time alone
    given.days(2)
    assert told(given.order()).endswith(why("went already", at)) and W.day_clock(at).count(" ") == 2    # "Jan 2 09:00"
    assert all("standing word" not in note for note in given.ch.notes)
    given.says("approve", mid="m8")                                                                # that card's word, its own call yet to come
    row = given.y.ledger._select("SELECT * FROM approvals WHERE released IS NULL AND approved > 0", ())[0]
    assert told(given.order(tab="0123456789AB")).endswith(why("has its approve on a card and is yet to go", row["approved"]))
    assert given.order(use="two") == {}
    given.ended("two", 'browser cannot say whether "Submit order" on tab ABCDEF123456 was pressed: the page did not answer.')
    assert told(given.order()).endswith(why("may have gone already", last()))
    given.days(8)
    assert given.order(use="down") == {}
    given.ended("down", TURNED_DOWN)
    assert given.order() == {}                                                                     # one turned down holds nothing back, and is none to tell of


def test_an_order_of_another_button_on_that_site_holds_this_one_back_by_nothing(given):
    """Each site and button is an order of its own: two standing words there, and both go on one day."""
    assert held(given.order(label="Place order"))
    given.says(ASK, mid="m8")
    assert given.order(label="Place order") == {} and given.standing()["ok"] and len(given.kept()) == 2
    assert given.order() == {}                                                                     # the day the other one went
    given.days(8)
    assert given.order() == {} and given.order(label="Place order") == {} and held(given.order()) and held(given.order(label="Place order"))


# ---- given, refused and listed
def test_with_no_order_gone_on_that_site_on_the_owners_word_there_is_nothing_to_keep(g):
    """What is kept is the call their word let through, by the ledger: never one only held, one approved and not yet made, one on another
    site or one the room types."""
    none = {"ok": False, "line": W.ORDERS_NONE.format(site=SHOP, word="approve", sites="none")}
    g.says(ASK, mid="m1")
    assert g.standing() == none
    assert held(g.order()) and g.standing() == none                                                # shown, not approved
    g.says(ASK, mid="m2")
    assert g.standing() == none                                                                    # approved, not placed
    assert held(g.order(site=f"evil-{SHOP}"))
    g.says(ASK, mid="m3")
    assert g.order(site=f"evil-{SHOP}") == {}
    assert g.standing() == {"ok": False, "line": W.ORDERS_NONE.format(site=SHOP, word="approve", sites=f"evil-{SHOP}")}
    assert g.standing(order="example") == {"ok": False, "line": W.ORDERS_NONE.format(site="example", word="approve", sites=f"evil-{SHOP}")}
    assert held(g.order(total="$0.00"))                                                            # one shown raw is no order the word can know again
    g.says(ASK, mid="m4")
    assert g.order(total="$0.00") == {} and not g.standing()["ok"]
    assert g.kept() == [] and "place it there once on their approve first" in none["line"]


def test_an_order_that_went_in_another_room_on_the_owners_word_is_none_of_this_rooms_to_keep(g):
    assert held(g.order())
    g.says(ASK)
    assert g.order() == {}
    g.y.ledger.db.execute("UPDATE approvals SET room = 'another-room'")
    assert g.standing() == {"ok": False, "line": W.ORDERS_NONE.format(site=SHOP, word="approve", sites="none")} and g.kept() == []


def test_what_is_kept_is_the_newest_order_their_word_on_a_card_let_through_never_one_that_went_on_the_standing_word(given):
    price = [*SHOWS[:3], "Total $25.00"]
    assert held(given.order(shows=price))
    given.says("approve", mid="m8")
    assert given.order(shows=price) == {}                                                          # another price, on a card
    given.days(8)
    assert given.order() == {} and given.rows() == [("approval", "standing", "money-action")]      # the one kept, on the word
    given.says(ASK, mid="m9")
    assert given.standing()["ok"] and [(e["money"], e["by"]) for e in given.kept()] == [(["Total $25.00"], "m:m9")]


def test_words_that_are_not_the_owners_of_this_turn_keep_nothing(g):
    assert held(g.order())
    g.says(ASK)
    assert g.order() == {}
    for said in ("", "every month", "place every order you like", "no yes from you"):
        assert g.standing(said) == {"ok": False, "line": W.PEOPLE_NOT_SAID}, said
    g.says("thanks", mid="m8")
    assert g.standing() == {"ok": False, "line": W.PEOPLE_NOT_SAID}                                 # an earlier turn's
    g.says(ASK, mid="p1", sender="person")
    assert g.standing() == {"ok": False, "line": W.PEOPLE_NOT_SAID}
    assert g.kept() == [] and not g.file.exists()
    g.says(ASK, mid="m9")
    assert g.standing(what="maybe") == {"ok": False, "line": W.STANDING_ON_OFF} and g.standing(what="ON")["ok"]


def test_only_an_admin_room_that_answers_the_owner_alone_keeps_one(tmp_path, monkeypatch):
    """A sealed room, a room with people and a name that is no room keep none, asked for or written into their files by hand."""
    y, room = admin(tmp_path)
    room.busy, room.inflight = True, [Inbound("m1", "owner", ASK)]
    for frm in ("frozen-room", "family-room", "no-such-room", ""):
        out = asyncio.run(y.tool_schedule(frm, {"action": "standing", "order": SHOP, "said": SAID}))
        assert out == {"ok": False, "line": W.ORDERS_ADMIN}, frm
        (at := tmp_path / "state" / "rooms" / (frm or "none")).mkdir(parents=True, exist_ok=True)
        (at / "override.json").write_text(json.dumps({"orders": [{"site": SHOP, "label": BUTTON, "money": MONEY, "day": "Jan 2", "by": "m:m1"}]}))
        assert y.orders(frm) == {}, frm
    (tmp_path / "state" / "rooms" / "example-room" / "override.json").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "state" / "rooms" / "example-room" / "override.json").write_text((at / "override.json").read_text())
    assert list(y.orders("example-room")) == [(SHOP, BUTTON)]
    y.room_confs["example-room"]["sealed"] = True
    assert y.orders("example-room") == {}


def test_one_entry_a_site_and_button_the_newest_order_placed_there_and_the_rest_of_the_override_kept(g):
    """Given again after another price was placed on a card, the word is for that price; a second button there is an order of its own, and taken
    back by its site both go. What else the override holds stays, the standing word for jobs in it too, and the list names both kinds."""
    jobs = {"room": "example-room-2", "day": "Jan 2", "by": "m:m0"}
    g.y.room_confs["example-room-2"] = {**g.y.room_confs["example-room"]}
    g.file.parent.mkdir(parents=True, exist_ok=True)
    g.file.write_text(json.dumps({"effort": "high", "standing": [jobs]}))
    for n, over in enumerate(({}, {"shows": ["Basil seedlings", "Total $25.00"]}, {"label": "Place order", "shows": ["Basil seedlings"]})):
        assert held(g.order(**over))
        g.says(ASK, mid=f"m{n}")
        assert g.order(**over) == {}
        assert g.standing(order=f" {SHOP.upper()} ")["ok"]
        assert g.standing() == {"ok": True, "line": W.ORDERS_SAME.format(site=SHOP, label=over.get("label", BUTTON), word="approve")}
    assert [(e["label"], e["money"], e["by"]) for e in g.kept()] == [(BUTTON, ["Total $25.00"], "m:m1"), ("Place order", [], "m:m2")]
    day = g.kept()[0]["day"]
    both = "; ".join(W.ORDERS_ONE.format(site=SHOP, label=b, day=day) for b in (BUTTON, "Place order"))
    assert g.standing(order="") == {"ok": True, "line": W.STANDING_NOW.format(word="approve", rooms="example-room-2 (since Jan 2)", orders=both)}
    g.says("stop placing orders at that shop yourself", mid="m9")
    assert g.standing("stop placing orders", what="off", order="seedshop.example") == {
        "ok": True, "line": W.ORDERS_OFF_SAME.format(site="seedshop.example", word="approve", orders=both)}        # a name that is none of them: said
    assert g.standing("stop placing orders", what="off")["ok"]
    assert json.loads(g.file.read_text()) == {"effort": "high", "standing": [jobs], "orders": []}


def test_a_page_that_says_nothing_of_money_is_kept_as_that_and_a_price_on_it_waits(g):
    assert held(g.order(shows=["Basil seedlings"]))
    g.says(ASK)
    assert g.order(shows=["Basil seedlings"]) == {}
    assert g.standing() == {"ok": True, "line": W.ORDERS_ON.format(site=SHOP, label=BUTTON, word="approve", money=W.ORDER_SILENT)}
    assert g.kept()[0]["money"] == []
    g.days(8)
    assert held(g.order(shows=["Basil seedlings", "Total $5.00"])) and g.order(shows=["Basil seedlings", "Mint seedlings"]) == {}


def test_a_held_order_tells_an_admin_room_how_the_owners_standing_word_is_kept_and_no_other_hold_does(tmp_path, monkeypatch):
    hint = W.ORDER_HINT.format(word="approve")
    g, people = Garden(tmp_path / "own", monkeypatch), Garden(tmp_path / "with", monkeypatch, people=True)
    assert told(g.order()).endswith(hint) and hint.count(". ") == 0 and "`schedule` action \"standing\" with `order`" in hint
    for out in (people.order(), g.order(total="$0.00"), call(g.y, {"hook_event_name": "PreToolUse", "tool_name": HANDS, "tool_input": PAY})):
        assert hint not in told(out)
    assert all(hint not in note for note in [*g.ch.notes, *people.ch.notes])                        # the room's own, never on the owner's card


def test_a_room_asked_to_go_on_placing_an_order_by_itself_answers_from_the_entries(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for asked in ("can you place the same order again next month with no card?", "can you send that order each time by yourself?", "place this order each time yourself"):
        assert [e["key"] for e in abilities.asked(asked, y.memory)] == ["order-on-word"], asked
    for everyday in ("the order came yesterday, thanks", "put the list in order each time", "what did I order last time?"):
        assert abilities.asked(everyday, y.memory) == [], everyday
    table = abilities.manifest()
    told = next(x for x in abilities.explain("order-on-word", table["order-on-word"], table, y.memory) if x.startswith("- Each time with no card"))
    assert all(w in told for w in ("once an order has gone on their yes", "once in seven days at most", "line for line", "another button or another site", "(standing-word)"))
    assert "goes again with no card (`order-on-word`)" in table["standing-word"]["what"]
