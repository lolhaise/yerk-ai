"""Checks the `saved` tool and /saved: a card or a login the owner saved with /card or /login sent to the owner alone, never
through a room. Before it a room asked by the owner for a saved card's security code or a login's user name could do nothing:
it cannot read the secrets folder, and must not, since a value a room reads lands in its kept transcript. Now the daemon reads
the file by its name and part and sends the value by direct message to the owner's own Discord account, only when every
message of the running turn is the owner's own, typed in Discord, in a room that is the owner's alone; the room's answer
names what was sent, never the value. Every name, number and code here is made up (4242... is the card networks' published
test number)."""
import asyncio
import itertools
import json
import logging
import os
import pathlib
import re
import stat
from types import SimpleNamespace as NS

import discord
import pytest
from fake_channel import ConsoleChannel
from test_slash import FAKE, OTHER_CH, OWNER, ROOM, ROOM_CH, STRANGER, It
from test_watch_video import gone

from yerk_ai import logins, mcp_server, paycards, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import REVEALS, DiscordChannel, commands
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import YERK_TOOLS, Yerkd
from yerk_ai.room import Inbound

NUMBER, EXPIRY, CVC, HOLDER, POSTAL = "4242424242424242", "08/29", "7319", "Sam Example", "A1A 1A1"
SITE, USER, PASSWORD = "example.com", "sam-example", "Plum-Kite-4471"
CARD = {"number": NUMBER, "expiry": EXPIRY, "cvc": CVC, "holder": HOLDER, "postal": POSTAL}
LOGIN = {"site": SITE, "user": USER, "password": PASSWORD}
DM, FIRST, WEBHOOK = 515051505, 880188018, 4040   # the owner's direct-message channel, its first message, a test webhook
ASK = "the code, please"
SHUT = discord.Forbidden(NS(status=403, reason="Forbidden"), {"code": 50007, "message": "Cannot send messages to this user"})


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


class Inbox:
    """The owner's direct-message channel on the fake client: each message sent and each deleted, by id; `fail` on a send."""
    def __init__(self, fail=None):
        self.id, self.fail, self.sent, self.deleted, self.ids = DM, fail, {}, [], itertools.count(FIRST)

    async def send(self, content=None, **kw):
        if self.fail:
            raise self.fail
        mid = next(self.ids)
        self.sent[mid] = content
        return NS(id=mid)


class Client:
    """A discord.Client stand-in: the room's own channel, which records any post, and the owner as a user fetched (none in
    its cache) whose direct-message channel is `inbox`; any other user is Discord's 404. A message is deleted by its
    channel's id and its own, as after a restart; one already gone is Discord's 404."""
    def __init__(self, inbox):
        self.user, self.inbox, self.posts, self.fetched = NS(id=99), inbox, [], []
        self.room = NS(id=ROOM_CH, guild=NS(id=1), send=self._post)

    async def _post(self, *a, **kw):
        self.posts.append((a, kw))

    def event(self, fn):
        return fn

    def get_channel(self, cid):
        return self.room if cid == ROOM_CH else None

    def get_user(self, uid):
        return None

    async def fetch_user(self, uid):
        self.fetched.append(uid)
        if uid != OWNER:
            raise gone("User")
        return NS(id=uid, create_dm=self._dm)

    async def _dm(self):
        return self.inbox

    def get_partial_messageable(self, cid):
        return NS(get_partial_message=lambda mid: NS(delete=lambda: self._delete(cid, mid)))

    async def _delete(self, cid, mid):
        if cid != self.inbox.id or mid not in self.inbox.sent or mid in self.inbox.deleted:
            raise gone("Message")
        self.inbox.deleted.append(mid)


def on_discord(y, inbox=None, reveal=300.0):
    """The example room on the Discord adapter, its state the test's own, its day log on."""
    client = Client(inbox or Inbox())
    dc = DiscordChannel("token", OWNER, [WEBHOOK], y.ledger, client=client, state=y.state, capture=y.daily.capture, reveal=reveal)
    room = y.add_room(ROOM, dc)
    dc.add_room(ROOM_CH, room)
    return dc, room, client


def turn(room, *msgs):
    """The room's running turn: each message (id, sender) written into it, as tests/test_gates.py sets one."""
    room.busy, room.inflight = True, [Inbound(mid, sender, ASK) for mid, sender in msgs]


def saved(y, room=ROOM, name="", part=""):
    return asyncio.run(y.tool_saved(room, name, part))


def via_server(y, monkeypatch, room, **args):
    """The real tool: the MCP server's handler, its call bound to `room` as Guard binds a token's."""
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: room)
    got = asyncio.run(mcp_server.build(y, y.port, y.hook).call_tool("saved", args))
    return json.loads((got[0] if isinstance(got, tuple) else got)[0].text)


def pending(y):
    f = y.state / "secrets" / REVEALS
    return json.loads(f.read_text()) if f.exists() else None


def sent_line(what, gone="deleted there in 300 seconds"):
    return f"sent to the owner's Discord direct messages, never to this room: {what}; {gone}"


CARD_DM = ("everyday (card)\nnumber ||4242424242424242||\nexpiry ||08/29||\ncvc ||7319||\nholder ||Sam Example||\npostal ||A1A 1A1||\n"
           "this message is deleted in 300 seconds")
LOGIN_DM = "example (login)\nsite ||example.com||\nuser ||sam-example||\npassword ||Plum-Kite-4471||\nthis message is deleted in 300 seconds"


def test_every_room_is_handed_the_saved_tool_with_its_words_whole_once(y):
    y.add_room(ROOM, ConsoleChannel())
    tools = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    said = " ".join(str(tools["saved"].description).split())          # as the model reads it, lines joined
    whole = ("Sends the owner a card or a login he saved himself with /card or /login to his own Discord direct messages, never to this "
             "room. Call it when he asks for one's detail (a card's number, expiry or security code; a login's user or password), with its "
             "`name` and the `part` he asked for (empty: every part). It goes only when every message of this turn is his own and this room "
             "is his alone; the answer says what was sent, never the value, so never type a value yourself. Asked for a saved secret, never "
             "say where it sits or that it exists without this tool's answer: \"nothing is saved under that name\" is an answer, and /card or "
             "/login saves one. With no `name`: what is saved, by name, a card's brand and last four, a login's site.")
    assert said == whole and said.count(whole) == 1
    assert list(tools["saved"].inputSchema["properties"]) == ["name", "part"] and tools["saved"].inputSchema.get("required", []) == []
    assert "mcp__yerk__saved" in YERK_TOOLS and "mcp__yerk__saved" in y.spec_for(ROOM).settings["permissions"]["allow"]


def test_the_owners_own_discord_message_sends_one_part_to_the_owners_direct_messages_and_none_to_the_room(y, monkeypatch):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    got = via_server(y, monkeypatch, ROOM, name="everyday", part="cvc")
    assert got == {"ok": True, "sent": sent_line("card everyday (cvc)")}
    assert client.fetched == [OWNER] and list(client.inbox.sent.values()) == ["everyday (card)\ncvc ||7319||\nthis message is deleted in 300 seconds"]
    assert client.posts == [] and y.ledger.db.execute("SELECT COUNT(*) FROM outbound").fetchone()[0] == 0
    assert y.ledger.db.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0] == 0


def test_every_part_of_each_kind_goes_in_the_files_order_for_two_owner_messages(y):
    card(y)
    login(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"), ("1002", "owner"))
    assert saved(y, name="everyday") == {"ok": True, "sent": sent_line("card everyday (number, expiry, cvc, holder, postal)")}
    assert saved(y, name="example.login") == {"ok": True, "sent": sent_line("login example (site, user, password)")}
    assert saved(y, name="example", part="password") == {"ok": True, "sent": sent_line("login example (password)")}
    assert list(client.inbox.sent.values()) == [CARD_DM, LOGIN_DM, "example (login)\npassword ||Plum-Kite-4471||\nthis message is deleted in 300 seconds"]
    assert client.posts == []


REFUSED = {
    "person": [("1001", "person")],
    "webhook": [("1001", "test-webhook")],
    "harness": [("job-1", "yerk")],
    "page": [("page-example-room-1", "owner")],
    "owner then person": [("1001", "owner"), ("1002", "person")],
    "owner then webhook": [("1001", "owner"), ("1002", "test-webhook")],
    "owner then harness": [("1001", "owner"), ("relay-1", "yerk")],
    "owner then page": [("1001", "owner"), ("page-example-room-2", "owner")],
    "empty": [],
}
TURNED = "; only a turn of the owner's own messages, typed in Discord, sends a saved secret"
WHY = {"person": "not sent: someone else's message is in this turn" + TURNED,
       "webhook": "not sent: a test webhook's message is in this turn" + TURNED,
       "harness": "not sent: Yerk's own message is in this turn, from a job, a note or a worker's report" + TURNED,
       "page": "not sent: a message from the room's page is in this turn" + TURNED,
       "empty": "not sent: no message is in this turn" + TURNED}


@pytest.mark.parametrize("case", list(REFUSED))
def test_a_turn_with_anyone_elses_message_or_none_opens_nothing_and_sends_nothing(y, monkeypatch, case):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, *REFUSED[case])
    seen = touched(monkeypatch)
    got = via_server(y, monkeypatch, ROOM, name="everyday", part="cvc")
    assert got == {"ok": False, "error": WHY[case.split()[-1]]}
    assert [p for p in seen if "secrets" in p] == [] and client.fetched == [] and client.inbox.sent == {} and client.posts == []
    assert pending(y) is None


@pytest.mark.parametrize("case", ["family", "console", "install"])
def test_a_shared_room_a_room_off_discord_and_the_installs_own_secret_are_refused(y, monkeypatch, case):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    if case == "family":
        monkeypatch.setitem(y.room_confs[ROOM], "privacy", "family")
    if case == "console":
        turn(y.add_room("example-quiet", ConsoleChannel()), ("1001", "owner"))
    seen = touched(monkeypatch)
    got = via_server(y, monkeypatch, {"family": ROOM, "console": "example-quiet", "install": ""}[case], name="everyday")
    assert got == {"ok": False, "error": {"family": "not sent: this room is not the owner's alone, so it never asks for a saved secret",
                                          "console": "not sent: this room is not on Discord, so no direct message reaches the owner from it",
                                          "install": "not sent: only a room asks for a saved secret, in a turn of the owner's own"}[case]}
    assert [p for p in seen if "secrets" in p] == [] and client.fetched == [] and client.inbox.sent == {}


def test_the_message_is_taken_back_at_its_due_time_on_the_clock_and_not_before(y):
    card(y)
    dc, room, client = on_discord(y)
    now = [1000.0]
    dc.clock = lambda: now[0]
    turn(room, ("1001", "owner"))
    assert saved(y, name="everyday", part="cvc")["ok"]
    f = y.state / "secrets" / REVEALS
    assert stat.S_IMODE(f.stat().st_mode) == 0o600 and stat.S_IMODE(f.parent.stat().st_mode) == 0o700
    assert pending(y) == [{"channel": DM, "message": FIRST, "due": 1300.0, "what": "card everyday"}]
    now[0] = 1299.0
    asyncio.run(dc.sweep())
    assert client.inbox.deleted == [] and len(pending(y)) == 1
    now[0] = 1300.0
    asyncio.run(dc.sweep())
    assert client.inbox.deleted == [FIRST] and pending(y) is None and not f.exists()


def test_its_own_timer_takes_it_back_on_the_loop(y):
    card(y)
    dc, room, client = on_discord(y, reveal=0.05)
    turn(room, ("1001", "owner"))

    async def go():
        got = await y.tool_saved(ROOM, "everyday", "cvc")
        assert client.inbox.deleted == [] and len(pending(y)) == 1
        await asyncio.sleep(0.4)
        return got
    assert asyncio.run(go()) == {"ok": True, "sent": sent_line("card everyday (cvc)", "deleted there in 0.05 seconds")}
    assert client.inbox.deleted == [FIRST] and pending(y) is None


def test_reveal_seconds_0_keeps_the_message_and_leaves_nothing_pending(y):
    card(y)
    dc, room, client = on_discord(y, reveal=0)
    turn(room, ("1001", "owner"))
    assert saved(y, name="everyday", part="cvc") == {"ok": True, "sent": sent_line("card everyday (cvc)", "kept there until the owner deletes it")}
    assert list(client.inbox.sent.values()) == ["everyday (card)\ncvc ||7319||\nthis message stays until you delete it"]
    dc.clock = lambda: 10.0 ** 12
    asyncio.run(dc.sweep())
    assert client.inbox.deleted == [] and pending(y) is None


def test_a_row_past_due_is_taken_back_at_the_next_start_and_one_already_gone_counts_as_taken(y):
    inbox = Inbox()
    inbox.sent = {FIRST: "a message the last process sent", FIRST + 1: "another"}
    (y.state / "secrets").mkdir(mode=0o700, exist_ok=True)
    rows = [{"channel": DM, "message": FIRST, "due": 10.0, "what": "card everyday"},
            {"channel": DM, "message": FIRST + 7, "due": 11.0, "what": "login example"},
            {"channel": None, "message": FIRST + 3, "due": 12.0, "what": "card broken"},
            {"channel": DM, "message": FIRST + 1, "due": 10.0 ** 12, "what": "card spare"}]
    (y.state / "secrets" / REVEALS).write_text(json.dumps(rows))
    dc, after = DiscordChannel("token", OWNER, [], y.ledger, client=Client(inbox), state=y.state), []

    async def then():
        after.append("the next start-up step")
    dc.after_recover.append(then)
    asyncio.run(dc.on_ready())
    assert inbox.deleted == [FIRST] and pending(y) == rows[2:] and after == ["the next start-up step"]


def test_a_direct_message_discord_refuses_is_said_and_leaves_nothing_pending_or_posted(y):
    card(y)
    dc, room, client = on_discord(y, inbox=Inbox(fail=SHUT))
    turn(room, ("1001", "owner"))
    assert saved(y, name="everyday", part="cvc") == {"ok": False, "error": (
        "not sent: Discord refused the direct message: the owner's direct messages from server members are off, or the bot is "
        "blocked; /saved in this room shows it to the owner alone, with no direct message")}
    assert client.posts == [] and pending(y) is None and y.ledger.db.execute("SELECT COUNT(*) FROM outbound").fetchone()[0] == 0


def every_text(y):
    """Each text cell of every ledger table."""
    tables = [r[0] for r in y.ledger.db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'")]
    return [v for t in tables for row in y.ledger.db.execute(f"SELECT * FROM {t}") for v in row if isinstance(v, str)]


def test_no_value_and_no_id_of_the_direct_message_is_in_the_answer_the_journal_the_ledger_or_the_day_log(y, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    card(y)
    login(y)
    dc, room, client = on_discord(y)
    now = [1000.0]
    dc.clock = lambda: now[0]
    turn(room, ("1001", "owner"))
    answers = [via_server(y, monkeypatch, ROOM, name=n) for n in ("everyday", "example")]
    now[0] = 2000.0
    asyncio.run(dc.sweep())
    assert client.inbox.deleted == [FIRST, FIRST + 1] and all(a["ok"] for a in answers)
    values = [*CARD.values(), *LOGIN.values()]
    values.remove(SITE)                                            # the site is no secret: the list names it (D6)
    days = [f.read_text() for f in sorted(y.memory.daily.glob("*.md"))]
    journal = [r.getMessage() + (r.exc_text or "") for r in caplog.records]
    where = {"answer": [json.dumps(answers)], "journal": journal, "ledger": every_text(y), "day log": days,
             "room": [repr(client.posts)]}
    for name, texts in where.items():          # each value whole, at its edges: a 4-digit code inside a hex id is no value
        assert not [v for v in values for t in texts if re.search(rf"(?<![0-9A-Za-z]){re.escape(v)}(?![0-9A-Za-z])", t)], name
        assert not [t for t in texts if "||" in t], name
    for name in ("answer", "journal", "ledger"):
        assert not [t for t in where[name] for i in (DM, FIRST, FIRST + 1) if str(i) in t], name


def gates(y):
    return [tuple(r) for r in y.ledger.db.execute("SELECT room, gate, decision, tool, rule, detail FROM gates WHERE gate = 'saved' ORDER BY id")]


def journal(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("saved: ")]


def test_each_call_is_counted_by_one_journal_line_and_one_gates_row_never_a_value(y, caplog):
    caplog.set_level(logging.INFO)
    card(y)
    dc, room, client = on_discord(y)
    now = [1000.0]
    dc.clock = lambda: now[0]
    turn(room, ("1001", "owner"))
    assert saved(y, name="everyday", part="cvc")["ok"]
    client.inbox.fail = SHUT
    failed = saved(y, name="everyday")["error"]
    turn(room, ("1001", "owner"), ("1002", "person"))
    saved(y, name="everyday", part="cvc")
    saved(y, room="", name="everyday")
    now[0] = 1300.0
    asyncio.run(dc.sweep())
    tool, person, alone = "mcp__yerk__saved", WHY["person"], "not sent: only a room asks for a saved secret, in a turn of the owner's own"
    assert journal(caplog) == [
        "saved: example-room, card everyday (cvc), sent to the owner",
        f"saved: example-room, card everyday (number, expiry, cvc, holder, postal), {failed}",
        f"saved: example-room, refused: {person}",
        f"saved: no room, refused: {alone}",
        "saved: card everyday, taken back"]
    assert gates(y) == [
        (ROOM, "saved", "sent", tool, "", "card everyday (cvc)"),
        (ROOM, "saved", "failed", tool, failed, "card everyday (number, expiry, cvc, holder, postal)"),
        (ROOM, "saved", "refused", tool, person, "everyday (cvc)"),
        ("", "saved", "refused", tool, alone, "everyday (every part)"),
        ("", "saved", "taken back", "", "", "card everyday")]


def test_with_no_name_the_room_hears_what_is_saved_by_name_and_never_a_value(y, caplog):
    caplog.set_level(logging.INFO)
    card(y)
    login(y)
    secrets = y.private / "secrets"
    (secrets / "x.token").write_text("a token that is never read\n")
    (secrets / "linked.card").symlink_to(secrets / "everyday.card")
    (secrets / "shaped.login").write_text('{"site": "example.com"}\n')
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    assert saved(y) == saved(y, part="cvc") == {"ok": True, "saved": ["card everyday: Visa ending 4242", "login example: example.com"]}
    assert client.inbox.sent == {} and client.fetched == []
    assert journal(caplog)[-1] == "saved: example-room, the list" and gates(y)[-1] == (ROOM, "saved", "listed", "mcp__yerk__saved", "", "2 saved")
    turn(room, ("1001", "person"))
    assert saved(y) == {"ok": False, "error": WHY["person"]}


def test_with_nothing_saved_the_list_says_how_to_save_one(y):
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    assert saved(y) == {"ok": True, "saved": [], "line": "nothing is saved yet; the owner saves a card with /card and a login with /login"}


class Asked(It):
    """test_slash's interaction, whose answer can be deleted while its token lives."""
    async def delete_original_response(self):
        self.said.append(("delete", "", None))


def ask(dc, user=OWNER, channel=ROOM_CH, wait=0.3, **options):
    it = Asked("saved", user=user, channel=channel)
    it.data["options"] = [{"name": k, "type": 3, "value": v} for k, v in options.items()]

    async def go():
        await dc.on_interaction(it)
        await asyncio.sleep(wait)
    asyncio.run(go())
    return it.said


def by_slash(y, reveal=0.05):
    client = Client(Inbox())
    dc = DiscordChannel("token", OWNER, [], y.ledger, client=client, state=y.state, daemon=y, reveal=reveal)
    dc.add_room(ROOM_CH, y.add_room(ROOM, dc), OTHER_CH)
    return dc, client


def test_saved_is_registered_with_a_name_and_a_part():
    assert next(c for c in commands() if c["name"] == "saved") == {
        "type": 1, "name": "saved", "description": "a card's or a login's detail you saved, seen by you alone", "options": [
            {"type": 3, "name": "name", "description": "the name you saved it under, such as everyday", "required": True},
            {"type": 3, "name": "part", "description": "one part, such as cvc or password; leave it out for every part", "required": False}]}


def test_slash_saved_shows_the_owner_alone_the_parts_then_deletes_them_and_sends_nothing(y, caplog):
    caplog.set_level(logging.INFO)
    card(y)
    dc, client = by_slash(y)
    assert ask(dc, name="everyday", part="cvc") == [
        ("message", "everyday (card)\ncvc ||7319||\nthis message is deleted in 0.05 seconds", True), ("delete", "", None)]
    assert client.inbox.sent == {} and client.fetched == [] and client.posts == [] and pending(y) is None
    assert journal(caplog) == ["saved: example-room, card everyday (cvc), shown to the owner by /saved", "saved: /saved's answer, taken back"]
    assert gates(y) == [(ROOM, "saved", "sent", "/saved", "", "card everyday (cvc)")]
    dc.reveal_s = 300.0
    assert ask(dc, name="everyday") == [("message", CARD_DM, True)]                  # not before its time


def test_slash_saved_past_the_tokens_life_deletes_nothing_and_says_so(y, caplog):
    card(y)
    dc, client = by_slash(y, reveal=901)
    assert ask(dc, name="everyday", part="cvc") == [
        ("message", "everyday (card)\ncvc ||7319||\nthis message stays until you delete it", True)]
    assert journal(caplog)[-1] == "saved: /saved's answer stays: [discord] reveal_seconds 901 is past its token's 900 s"


def test_slash_saved_by_anyone_else_or_anywhere_else_is_refused_as_every_command_is(y, caplog):
    caplog.set_level(logging.INFO)
    card(y)
    dc, client = by_slash(y)
    no = words.NOT_DONE
    assert ask(dc, user=STRANGER, name="everyday") == [("message", f"{no} only the owner can use this", True)]
    assert ask(dc, channel=OTHER_CH, name="everyday") == [("message", f"{no} {ROOM} answers in <#{ROOM_CH}>, not here", True)]
    assert ask(dc, channel=999, name="everyday") == [("message", f"{no} this channel is not a Yerk room", True)]
    assert ask(dc, name="nobody") == [("message", f"{no} {words.SAVED_NONE}", True), ("delete", "", None)]
    assert gates(y) == [(ROOM, "saved", "refused", "/saved", words.SAVED_NONE, "nobody (every part)")]
    assert client.inbox.sent == {} and journal(caplog)[0] == f"saved: example-room, refused: {words.SAVED_NONE}"
