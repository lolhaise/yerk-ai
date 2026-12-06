"""Checks the `logins` tool: an owner's room lists the saved site logins by name and site, and makes a new one for an
account it opens, its password drawn by the daemon and written where /login writes one, so the browser plug-in types it by
name and no room sees it. This is need 151. The wall the ask hit: a sign-up wanted a new password and a sign-in a saved
login, and the room may not choose, type or see a password, could not tell whether a login was saved, and had no way to
save a new one. Every name, site, user and room here is a placeholder."""
import asyncio
import json
import logging
import re
import stat
from datetime import date

import pytest
from test_logins import PASSWORD, secret

from yerk_ai import logins, mcp_server, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import YERK_TOOLS, Yerkd
from fake_channel import ConsoleChannel

ROOM, SITE = "example-room", "library.example.com"
USER = "@".join(("reader", "example.org"))          # an address, put together here: the repository holds none


@pytest.fixture
def y(tmp_path):
    """The example daemon with its owner room, its private folder's secrets in the test's own folder."""
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.private = tmp_path / "private"
    d.add_room(ROOM, ConsoleChannel())
    return d


def call(y, op="", room=ROOM, **kw):
    return asyncio.run(y.tool_logins(room, op, **kw))


def password(tmp_path, name="example"):
    return json.loads(secret(tmp_path, name).read_text())["password"]


class Sixteenth(date):
    """A month's 16th, the day the listing's `saved` date holds the digits of a drawn password's length."""
    @classmethod
    def today(cls):
        return cls(2026, 12, 16)


@pytest.mark.parametrize("day", [date, Sixteenth], ids=["today", "a-16th"])
def test_the_wall_a_room_finds_no_login_for_the_page_makes_one_and_never_sees_its_password(y, tmp_path, caplog, monkeypatch, day):
    """The ask's wall, walked: the room asks whether a login is saved for the sign-up page (none), makes one, and finds it
    listed by name and site; the password is in the file the browser plug-in reads, 0600 in a 0700 folder, and in no
    answer, no log line and no listing, nor is its length, and the listing names no user, the owner's alone (`saved`). Walked today and on a 16th: the `saved` day is the file's own
    date, so the length is looked for in the listing's other fields, which are pinned whole, and never in that date."""
    monkeypatch.setattr(logins, "date", day)
    caplog.set_level(logging.DEBUG)
    page = f"https://{SITE}/account/new?step=1"
    assert call(y, site=page) == {"ok": True, "logins": [], "line": words.LOGINS_NONE_THERE.format(site=SITE)}
    made = call(y, "make", name="example", site=page, user=USER)
    assert made == {"ok": True, "name": "example", "site": SITE, "user": USER, "line": words.LOGIN_MADE.format(name="example", site=SITE, user=USER)}
    f, pw = secret(tmp_path), password(tmp_path)
    kept = json.loads(f.read_text())
    assert (kept["site"], kept["user"], kept["made"]) == (SITE, USER, ROOM) and len(pw) == logins.SIZE
    assert stat.S_IMODE(f.stat().st_mode) == 0o600 and stat.S_IMODE(f.parent.stat().st_mode) == 0o700
    assert [p.name for p in f.parent.iterdir()] == ["example.login"]               # no temporary file left beside it
    listed = call(y, site=f"https://www.{SITE}/signin")
    assert listed["logins"] == [{"name": "example", "site": SITE, "saved": kept["saved"], "made": ROOM}]
    assert listed["line"] == words.LOGINS_LISTED.format(n=1, names=f"example ({SITE})")
    said = json.dumps([made, listed]) + caplog.text
    shown = json.dumps([{k: v for k, v in e.items() if k != "saved"} for e in listed["logins"]])   # a date's digits hold any length
    assert pw not in said and pw[:6] not in said and str(len(pw)) not in shown and USER not in json.dumps(listed)
    assert logins.passwords(y.private) == (pw,)               # the `seen` refusal and the doctor's secrets check look for it too
    assert (y.private / "secrets").resolve() in y.secrets_at()[0]               # the wall stands: every room's Read denies it


def test_a_drawn_password_has_each_kind_a_letter_first_no_run_of_three_and_none_of_the_look_alikes():
    """What sites ask of a password: both cases, a digit and a symbol (or none, when a site takes letters and digits only),
    a letter first and no symbol last, no character three times running; and l, o, 0, 1, I and O never, for the owner who
    reads it off the file. Drawn anew each time."""
    lower, upper, digits, symbols = (set(k) for k in logins.KINDS)
    for size, sym in ((logins.SIZE, True), (logins.FEWEST, True), (logins.LONGEST, True), (logins.FEWEST, False), (20, False)):
        for _ in range(200):
            pw = logins.drawn(size, sym)
            kinds = [lower, upper, digits, *([symbols] if sym else [])]
            assert len(pw) == size and all(set(pw) & k for k in kinds) and set(pw) <= set().union(*kinds), pw
            assert pw[0].isalpha() and pw[-1].isalnum() and not re.search(r"(.)\1\1", pw) and not set(pw) & set("lo01IO"), pw
    assert len({logins.drawn() for _ in range(50)}) == 50


def test_make_never_writes_over_a_login_and_refuses_a_bad_name_site_user_or_length_writing_nothing(y, tmp_path):
    """The owner's own login is theirs to replace, with /login alone: make of a saved name is refused and the file is as it
    was, and so is a link in its place, its target untouched. A bad name, a site that is no host, an empty or multi-line
    user and a length out of 8 to 64 are each one line, and nothing is written."""
    assert logins.save(y.private, "example", SITE, USER, PASSWORD)["ok"]
    before = secret(tmp_path).read_text()
    assert call(y, "make", name="Example", site=SITE, user=USER) == {"ok": False, "line": words.LOGIN_TAKEN.format(name="example")}
    assert secret(tmp_path).read_text() == before and password(tmp_path) == PASSWORD
    secret(tmp_path, "linked").symlink_to(tmp_path / "elsewhere")
    assert call(y, "make", name="linked", site=SITE, user=USER)["line"] == words.LOGIN_TAKEN.format(name="linked")
    assert not (tmp_path / "elsewhere").exists()
    bad = [({"name": "Bad Name"}, words.LOGIN_NAME), ({"name": "../x"}, words.LOGIN_NAME), ({"site": "localhost"}, words.LOGIN_SITE),
           ({"site": ""}, words.LOGIN_SITE), ({"user": " "}, words.LOGIN_MAKE_USER), ({"user": "a\nb"}, words.LOGIN_MAKE_USER),
           ({"length": 7}, words.LOGIN_MAKE_SIZE.format(fewest=8, longest=64)), ({"length": 65}, words.LOGIN_MAKE_SIZE.format(fewest=8, longest=64))]
    for over, line in bad:
        assert call(y, "make", **{"name": "example-two", "site": SITE, "user": USER, **over}) == {"ok": False, "line": line}, over
    assert sorted(p.name for p in (y.private / "secrets").iterdir()) == ["example.login", "linked.login"]


def test_the_list_names_every_saved_login_never_a_password_and_keeps_to_a_pages_site_when_given_one(y, tmp_path):
    """No op lists the owner's own and the made ones alike, a made one naming its room, never a user; with a page, only the logins the
    browser types there (the page on the login's site or a subdomain of it). None saved, or a page that is no host, is a line."""
    assert call(y) == {"ok": True, "logins": [], "line": words.LOGINS_NONE}
    assert call(y, site="not a site") == {"ok": False, "line": words.LOGIN_SITE}
    assert logins.save(y.private, "example", "example.com", USER, PASSWORD)["ok"]
    assert call(y, "make", name="example-library", site=SITE, user=USER, length=24, symbols=False)["ok"]
    assert re.fullmatch(r"[a-zA-Z0-9]{24}", password(tmp_path, "example-library"))
    every = call(y, "list")
    assert [(x["name"], x["site"], x["made"]) for x in every["logins"]] == [("example", "example.com", ""), ("example-library", SITE, ROOM)]
    assert PASSWORD not in json.dumps(every) and password(tmp_path, "example-library") not in json.dumps(every) and USER not in json.dumps(every)
    assert [x["name"] for x in call(y, site=f"https://{SITE}/x")["logins"]] == ["example", "example-library"]   # a subdomain
    assert [x["name"] for x in call(y, site="example.com")["logins"]] == ["example"]
    assert call(y, site="other.example.net")["logins"] == [] and call(y, site="notexample.com")["logins"] == []


def test_only_an_owners_room_lists_or_makes_a_login_and_an_unknown_op_is_one_line(y, tmp_path):
    assert logins.save(y.private, "example", SITE, USER, PASSWORD)["ok"]
    assert call(y, "drop", name="example") == {"ok": False, "line": words.LOGINS_OPS} and secret(tmp_path).exists()
    y.room_confs[ROOM] = {**y.room_confs[ROOM], "privacy": "family", "people": [31]}
    for op in ("", "make"):
        assert call(y, op, name="example-two", site=SITE, user=USER) == {"ok": False, "line": words.LOGINS_OWNER_ROOMS}
        assert call(y, op, room="no-such-room", name="example-two", site=SITE, user=USER) == {"ok": False, "line": words.LOGINS_OWNER_ROOMS}
    assert not secret(tmp_path, "example-two").exists()


def test_every_room_is_handed_the_tool_and_its_entry_takes_the_six_parts(y):
    assert "mcp__yerk__logins" in YERK_TOOLS and "mcp__yerk__logins" in y.spec_for(ROOM).settings["permissions"]["allow"]
    tools = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    assert list(tools["logins"].inputSchema["properties"]) == ["op", "name", "site", "user", "length", "symbols"]
    said = " ".join(str(tools["logins"].description).split())
    assert "never see a password" in said and "`make`" in said and "browser's type" in said
