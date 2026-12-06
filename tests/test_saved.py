"""Checks the `saved` tool and /saved: a card or a login the owner saved with /card or /login sent to the owner alone, never
through a room. Before it a room asked by the owner for a saved card's security code or a login's user name could do nothing:
it cannot read the secrets folder, and must not, since a value a room reads lands in its kept transcript. Now the daemon reads
the file by its name and part and sends the value by direct message to the owner's own Discord account, only when every
message of the running turn is the owner's own, typed in Discord, in a room that is the owner's alone; the room's answer
names what was sent, never the value. Every name, number and code here is made up (4242... is the card networks' published
test number)."""
import os
import pathlib

import pytest
from test_slash import FAKE

from yerk_ai import logins, paycards, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd

NUMBER, EXPIRY, CVC, HOLDER, POSTAL = "4242424242424242", "08/29", "7319", "Sam Example", "A1A 1A1"
SITE, USER, PASSWORD = "example.com", "sam-example", "Plum-Kite-4471"
CARD = {"number": NUMBER, "expiry": EXPIRY, "cvc": CVC, "holder": HOLDER, "postal": POSTAL}
LOGIN = {"site": SITE, "user": USER, "password": PASSWORD}


@pytest.fixture
def y(tmp_path, monkeypatch):
    """test_slash's daemon, its private folder's secrets in the test's own folder, never the example layer's."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.private = tmp_path / "private"
    return d


def card(y, name="everyday", holder=HOLDER, postal=POSTAL):
    assert paycards.save(y.private, name, NUMBER, EXPIRY, CVC, holder, postal)["ok"]


def login(y, name="example"):
    assert logins.save(y.private, name, SITE, USER, PASSWORD)["ok"]


def touched(monkeypatch):
    """Every path opened, stat'ed or listed from here on, as the os module is asked for it."""
    seen = []
    for fn in ("open", "stat", "lstat", "scandir", "listdir"):
        def rec(*a, _real=getattr(os, fn), **kw):
            seen.append(str(a[0]) if a else "")
            return _real(*a, **kw)
        monkeypatch.setattr(os, fn, rec)
    return seen


def test_a_card_and_a_login_are_read_by_name_and_part_in_the_order_save_writes_them(y):
    card(y)
    login(y)
    assert paycards.parts(y.private, " Everyday.card ") == CARD and logins.parts(y.private, "EXAMPLE.login") == LOGIN
    assert y.saved_parts("everyday", "") == ("card", "everyday", CARD)
    assert y.saved_parts(" Everyday.CARD ", "CVC") == ("card", "everyday", {"cvc": CVC})
    assert y.saved_parts("example", "user") == ("login", "example", {"user": USER})
    assert y.saved_parts("example.login", "") == ("login", "example", LOGIN)
    assert paycards.parts(y.private, "example") is None and logins.parts(y.private, "everyday") is None


def test_an_empty_holder_or_postal_is_left_out_and_one_asked_for_is_said_empty(y):
    card(y, "plain", holder="", postal="")
    assert y.saved_parts("plain", "") == ("card", "plain", {"number": NUMBER, "expiry": EXPIRY, "cvc": CVC})
    assert y.saved_parts("plain", "holder") == "not sent: card plain holds no holder"


def test_a_part_of_the_other_kind_is_refused_with_the_kinds_parts_named(y):
    card(y)
    login(y)
    assert y.saved_parts("everyday", "password") == "not sent: a card has no part password; its parts: number, expiry, cvc, holder, postal"
    assert y.saved_parts("example.login", "cvc") == "not sent: a login has no part cvc; its parts: site, user, password"
    assert y.saved_parts("everyday", "pin") == "not sent: a card has no part pin; its parts: number, expiry, cvc, holder, postal"


def test_a_name_saved_as_both_kinds_needs_its_part_or_its_suffix(y):
    card(y, "example")
    login(y, "example")
    both = "not sent: example is saved as a card and as a login; name the part, or end the name in .card or .login"
    assert y.saved_parts("example", "") == both and y.saved_parts("example", "pin") == both
    assert y.saved_parts("example", "cvc") == ("card", "example", {"cvc": CVC})
    assert y.saved_parts("example", "password") == ("login", "example", {"password": PASSWORD})
    assert y.saved_parts("example.card", "") == ("card", "example", CARD)
    assert y.saved_parts("example.login", "") == ("login", "example", LOGIN)


@pytest.mark.parametrize("name", ["../x", "a/b", "x.token", "../x.card", "x.token.login", "", "nobody", "everyday."])
def test_a_name_off_the_rule_or_of_no_file_is_nothing_saved_and_no_other_file_is_touched(y, monkeypatch, name):
    card(y)
    (y.private / "secrets" / "x.token").write_text("a token that is never read\n")
    (y.private / "x").write_text("{}")
    seen = touched(monkeypatch)
    none = "nothing is saved under that name; the owner saves a card with /card and a login with /login"
    assert y.saved_parts(name, "") == none and y.saved_parts(name, "cvc") == none
    assert [p for p in seen if not p.endswith((".card", ".login"))] == []      # never x.token, never a listing


def test_a_link_a_folder_or_a_file_of_another_shape_named_as_a_card_is_nothing_saved(y, tmp_path):
    card(y)
    secrets = y.private / "secrets"
    (secrets / "linked.card").symlink_to(secrets / "everyday.card")
    (secrets / "folder.card").mkdir()
    (secrets / "shaped.card").write_text('{"number": "4242424242424242"}\n')
    (secrets / "listed.login").write_text('["example.com", "sam-example", "Plum-Kite-4471"]\n')
    (secrets / "numbered.card").write_text('{"number": 4242424242424242, "expiry": "08/29", "cvc": "7319", "holder": "", "postal": ""}\n')
    for name in ("linked", "folder", "shaped", "listed", "numbered", "linked.card", "listed.login"):
        assert y.saved_parts(name, "") == words.SAVED_NONE, name
    assert paycards.parts(y.private, "linked") is None and logins.parts(y.private, "listed") is None


def test_a_link_swapped_in_after_the_look_is_still_never_followed(y, monkeypatch):
    """O_NOFOLLOW: the open itself refuses a link, so one put in between the look and the open reads nothing."""
    card(y)
    login(y)
    secrets = y.private / "secrets"
    (secrets / "swapped.card").symlink_to(secrets / "everyday.card")
    (secrets / "swapped.login").symlink_to(secrets / "example.login")
    monkeypatch.setattr(pathlib.Path, "is_symlink", lambda self: False)
    assert paycards.parts(y.private, "swapped") is None and logins.parts(y.private, "swapped") is None
    assert y.saved_parts("swapped", "") == words.SAVED_NONE
