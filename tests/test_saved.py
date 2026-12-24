"""Checks the `saved` tool and /saved: a card or a login the owner saved with /card or /login shown to the owner alone, never
through a room. Before it a room asked by the owner for a saved card's security code or a login's user name could do nothing:
it cannot read the secrets folder, and must not, since a value a room reads lands in its kept transcript. Now, only when every
message of the running turn is the owner's own, typed in Discord, in a room that is the owner's alone, the daemon posts an
offer in the room, a button and the kind, name and part, never a value; the owner's own tap is answered by a message only he
sees, deleted in minutes, and no direct message is ever sent (a room may read those). Every name, number and code here is
made up (4242... is the card networks' published test number)."""
import asyncio
import contextlib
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
from test_slash import FAKE, OTHER_CH, OWNER, PERSON, ROOM, ROOM_CH, STRANGER, It
from test_watch_video import gone

from yerk_ai import logins, mcp_server, paycards, words
from yerk_ai.accounts import Account
from yerk_ai.channels import discord as discord_adapter
from yerk_ai.channels.discord import OFFER_LIFE, OFFERS, DiscordChannel, commands
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import YERK_TOOLS, Yerkd
from yerk_ai.room import Inbound

NUMBER, EXPIRY, CVC, HOLDER, POSTAL = "4242424242424242", "08/29", "7319", "Sam Example", "A1A 1A1"
SITE, USER, PASSWORD = "example.com", "sam-example", "Plum-Kite-4471"
CARD = {"number": NUMBER, "expiry": EXPIRY, "cvc": CVC, "holder": HOLDER, "postal": POSTAL}
LOGIN = {"site": SITE, "user": USER, "password": PASSWORD}
POST, WEBHOOK = 606160616, 4040   # the first post's id on the fake client, a test webhook
QUIET, QUIET_CH = "example-quiet", 33   # another room on the same adapter, its own channel
ASK = "the code, please"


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
    assert y.saved_parts("plain", "holder") == "not shown: card plain holds no holder"


def test_a_part_of_the_other_kind_is_refused_with_the_kinds_parts_named(y):
    card(y)
    login(y)
    assert y.saved_parts("everyday", "password") == "not shown: a card has no part password; its parts: number, expiry, cvc, holder, postal"
    assert y.saved_parts("example.login", "cvc") == "not shown: a login has no part cvc; its parts: site, user, password"
    assert y.saved_parts("everyday", "pin") == "not shown: a card has no part pin; its parts: number, expiry, cvc, holder, postal"


def test_a_name_saved_as_both_kinds_needs_its_part_or_its_suffix(y):
    card(y, "example")
    login(y, "example")
    both = "not shown: example is saved as a card and as a login; name the part, or end the name in .card or .login"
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


class Client:
    """A discord.Client stand-in: the rooms' own channels, each post through the library's low-level send with its
    components, each edit of a post by its id with whether its button went (`view=None`); and each call a direct message
    needs (a user fetched or got, a direct-message channel opened, a send there), recorded so a test sees none was made.
    `fail`: what Discord's send raises; `refuse`: what an edit raises."""
    def __init__(self, fail=None):
        self.user, self.application_id, self.fail, self.posts, self.edits, self.dms = NS(id=99), 4242, fail, [], [], []
        self.refuse = None
        self.ids, self.gone = itertools.count(POST), set()
        self.http = NS(send_message=self._send, bulk_upsert_guild_commands=self._commands)
        self.chans = {cid: NS(id=cid, guild=NS(id=1), send=self._dm("send"), get_partial_message=lambda mid, cid=cid: NS(
            edit=lambda **kw: self._edit(cid, mid, **kw))) for cid in (ROOM_CH, QUIET_CH, OTHER_CH)}

    async def _send(self, cid, params):
        if self.fail:
            raise self.fail
        mid = next(self.ids)
        self.posts.append({"channel": cid, "id": mid, **params.payload})
        return {"id": str(mid), "channel_id": str(cid)}

    async def _edit(self, cid, mid, **kw):
        if mid in self.gone:
            raise gone("Message")
        if self.refuse:
            raise self.refuse
        self.edits.append((cid, mid, kw.get("content"), "button gone" if "view" in kw and kw["view"] is None else "button kept"))

    async def _commands(self, *a):
        pass

    def _dm(self, how):
        async def call(*a, **kw):
            self.dms.append((how, a, kw))
            return NS(id=1, send=self._dm("dm send"), create_dm=self._dm("create_dm"))
        return call

    def event(self, fn):
        return fn

    def get_channel(self, cid):
        return self.chans.get(cid)

    def get_user(self, uid):
        self.dms.append(("get_user", (uid,), {}))
        return NS(id=uid, create_dm=self._dm("create_dm"))

    async def fetch_user(self, uid):
        self.dms.append(("fetch_user", (uid,), {}))
        return NS(id=uid, create_dm=self._dm("create_dm"))


def on_discord(y, reveal=300.0, client=None, commands=True):
    """The example room on the Discord adapter, its state the test's own, its day log on, its interactions the daemon's."""
    client = client or Client()
    dc = DiscordChannel("token", OWNER, [WEBHOOK], y.ledger, client=client, state=y.state, capture=y.daily.capture,
                        daemon=y if commands else None, reveal=reveal)
    room = y.add_room(ROOM, dc)
    dc.add_room(ROOM_CH, room, OTHER_CH)
    dc.add_room(QUIET_CH, y.add_room(QUIET, dc))
    return dc, room, client


def turn(room, *msgs):
    """The room's running turn: each message (id, sender) written into it, as tests/test_gates.py sets one."""
    room.busy, room.inflight = True, [Inbound(mid, sender, ASK) for mid, sender in msgs]


@contextlib.contextmanager
def held(seconds):
    """The running loop's timers of `seconds`, held in the list this gives: each fires when the test calls it, so what stands before one
    and what it does are each looked at with no clock to lose to. Any other timer of the loop's (a sleep's) goes on as it was."""
    loop, timers = asyncio.get_running_loop(), []
    real = loop.call_later
    loop.call_later = lambda s, f, *a, **k: timers.append(f) if s == seconds else real(s, f, *a, **k)
    try:
        yield timers
    finally:
        loop.call_later = real


async def until(test, timeout=20):
    async with asyncio.timeout(timeout):
        while not test():
            await asyncio.sleep(0.01)


def saved(y, room=ROOM, name="", part=""):
    return asyncio.run(y.tool_saved(room, name, part))


def via_server(y, monkeypatch, room, **args):
    """The real tool: the MCP server's handler, its call bound to `room` as Guard binds a token's."""
    monkeypatch.setattr(mcp_server, "caller_room", lambda ctx: room)
    got = asyncio.run(mcp_server.build(y, y.port, y.hook).call_tool("saved", args))
    return json.loads((got[0] if isinstance(got, tuple) else got)[0].text)


def offers(y):
    f = y.state / "secrets" / OFFERS
    return json.loads(f.read_text()) if f.exists() else None


def buttons(post):
    return [b for row in post.get("components") or [] for b in row.get("components") or []]


def button(post):
    """The post's one button's custom_id."""
    (b,) = buttons(post)
    return b["custom_id"]


class Tap(It):
    """A tap on a button: a component interaction with its custom_id, its answer deletable while its token lives; an edit
    of the button's own post (edit_message) recorded as such."""
    def __init__(self, custom_id, user=OWNER, channel=ROOM_CH):
        super().__init__("", user=user, channel=channel)
        self.type, self.data = discord.InteractionType.component, {"custom_id": custom_id, "component_type": 2}
        self.response.edit_message = self._edit_message

    async def _edit_message(self, **kw):
        self.said.append(("edit_message", kw.get("content"), None))

    async def delete_original_response(self):
        self.said.append(("delete", "", None))


def tap(dc, custom_id, user=OWNER, channel=ROOM_CH, wait=0.0):
    it = Tap(custom_id, user, channel)

    async def go():
        await dc.on_interaction(it)
        await asyncio.sleep(wait)
    asyncio.run(go())
    return it.said


def offered(what, n="300"):
    return {"ok": True, "offered": f"offered to the owner by a button in this room, never shown here: {what}; he sees it alone when he taps, "
                                   f"within {n} seconds"}


def offer_text(what, n="300"):
    return f"{what}: tap the button to see it. Only you can, and the offer ends in {n} seconds."


CARD_SHOWN = ("everyday (card)\nnumber ||4242424242424242||\nexpiry ||08/29||\ncvc ||7319||\nholder ||Sam Example||\npostal ||A1A 1A1||\n"
              "this message is deleted in 300 seconds")
SPENT = f"{words.NOT_DONE} that offer is spent or ended; ask the room again"
SHOWN, ENDED = "card everyday (cvc): shown to you alone.", "card everyday (cvc): not shown, the offer ended. Ask again."


def test_every_room_is_handed_the_saved_tool_with_its_words_whole_once(y):
    y.add_room(ROOM, ConsoleChannel())
    tools = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    said = " ".join(str(tools["saved"].description).split())          # as the model reads it, lines joined
    whole = ("Shows the owner a card or a login he saved himself with /card or /login, to him alone: it posts a button in this room, and "
             "when he taps it the detail appears where only he can see it and is gone in minutes. Call it when he asks for one's detail (a "
             "card's number, expiry or security code; a login's user or password), with its `name` and the `part` he asked for (empty: every "
             "part). It works only when every message of this turn is his own and this room is his alone; the answer says what was offered, "
             "never the value, so never type a value yourself. Asked for a saved secret, never say where it sits or that it exists without "
             "this tool's answer: \"nothing is saved under that name\" is an answer, and /card or /login saves one. With no `name`: what is "
             "saved, by name, a card's brand and last four, a login's site.")
    assert said == whole and said.count(whole) == 1
    assert list(tools["saved"].inputSchema["properties"]) == ["name", "part"] and tools["saved"].inputSchema.get("required", []) == []
    assert "mcp__yerk__saved" in YERK_TOOLS and "mcp__yerk__saved" in y.spec_for(ROOM).settings["permissions"]["allow"]


def test_the_owners_turn_posts_one_offer_with_one_button_in_the_rooms_own_channel_and_no_value(y, monkeypatch):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    assert via_server(y, monkeypatch, ROOM, name="everyday", part="cvc") == offered("card everyday (cvc)")
    (post,) = client.posts
    assert post["channel"] == ROOM_CH and post["content"] == offer_text("card everyday (cvc)") and post["allowed_mentions"]["parse"] == []
    (b,) = buttons(post)
    assert b["type"] == 2 and b["label"] == "Show it to me" and re.fullmatch(r"yerk-saved:[A-Za-z0-9_-]{20,}", b["custom_id"])
    assert client.dms == [] and client.edits == []
    (row,) = offers(y)
    assert row == {"token": b["custom_id"].removeprefix("yerk-saved:"), "room": ROOM, "kind": "card", "name": "everyday", "part": "cvc",
                   "parts": ["cvc"], "post": str(POST), "due": row["due"]}
    assert y.ledger.db.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0] == 0


def test_every_part_of_each_kind_is_offered_in_the_files_order_each_with_a_token_of_its_own(y):
    card(y)
    login(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"), ("1002", "owner"))
    assert saved(y, name="everyday") == offered("card everyday (number, expiry, cvc, holder, postal)")
    assert saved(y, name="example.login") == offered("login example (site, user, password)")
    assert saved(y, name="example", part="password") == offered("login example (password)")
    assert [p["content"] for p in client.posts] == [offer_text("card everyday (number, expiry, cvc, holder, postal)"),
                                                     offer_text("login example (site, user, password)"), offer_text("login example (password)")]
    assert len({button(p) for p in client.posts}) == 3 and [r["part"] for r in offers(y)] == ["", "", "password"]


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
TURNED = "; only a turn of the owner's own messages, typed in Discord, shows a saved secret"
WHY = {"person": "not shown: someone else's message is in this turn" + TURNED,
       "webhook": "not shown: a test webhook's message is in this turn" + TURNED,
       "harness": "not shown: Yerk's own message is in this turn, from a job, a note or a worker's report" + TURNED,
       "page": "not shown: a message from the room's page is in this turn" + TURNED,
       "empty": "not shown: no message is in this turn" + TURNED}


@pytest.mark.parametrize("case", list(REFUSED))
def test_a_turn_with_anyone_elses_message_or_none_opens_nothing_and_sends_nothing(y, monkeypatch, case):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, *REFUSED[case])
    seen = touched(monkeypatch)
    got = via_server(y, monkeypatch, ROOM, name="everyday", part="cvc")
    assert got == {"ok": False, "error": WHY[case.split()[-1]]}
    assert [p for p in seen if "secrets" in p] == [] and client.dms == [] and client.posts == []
    assert offers(y) is None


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
    assert got == {"ok": False, "error": {"family": "not shown: this room is not the owner's alone, so it never asks for a saved secret",
                                          "console": "not shown: this room is not on Discord, so no button reaches the owner from it",
                                          "install": "not shown: only a room asks for a saved secret, in a turn of the owner's own"}[case]}
    assert [p for p in seen if "secrets" in p] == [] and client.dms == [] and client.posts == []


def test_the_owners_tap_is_a_new_message_he_alone_sees_deleted_in_time_and_the_post_loses_its_button(y, caplog):
    caplog.set_level(logging.INFO)
    card(y)
    dc, room, client = on_discord(y, reveal=0.05)
    turn(room, ("1001", "owner"))
    saved(y, name="everyday", part="cvc")
    assert tap(dc, button(client.posts[0]), wait=0.3) == [
        ("message", "everyday (card)\ncvc ||7319||\nthis message is deleted in 0.05 seconds", True), ("delete", "", None)]
    assert client.edits == [(ROOM_CH, POST, SHOWN, "button gone")] and offers(y) is None and client.dms == []
    assert "saved: the tap's answer, taken back" in journal(caplog)


def test_reveal_seconds_0_keeps_the_taps_answer_and_a_wait_past_the_tokens_life_says_it_stays(y, caplog):
    card(y)
    dc, room, client = on_discord(y, reveal=0)
    turn(room, ("1001", "owner"))
    saved(y, name="everyday", part="cvc")
    assert tap(dc, button(client.posts[0]), wait=0.1) == [("message", "everyday (card)\ncvc ||7319||\nthis message stays until you delete it", True)]
    dc.reveal_s = 901
    saved(y, name="everyday")
    assert tap(dc, button(client.posts[1]), wait=0.1) == [("message", CARD_SHOWN.replace("is deleted in 300 seconds", "stays until you delete it"), True)]
    assert journal(caplog)[-1] == "saved: the tap's answer stays: [discord] reveal_seconds 901 is past its token's 900 s"
    assert [e[2:] for e in client.edits] == [(SHOWN, "button gone"), ("card everyday (number, expiry, cvc, holder, postal): shown to you alone.",
                                                                       "button gone")]


def test_anyone_elses_tap_is_refused_opens_nothing_and_the_offer_still_answers_the_owner(y, monkeypatch):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    saved(y, name="everyday", part="cvc")
    seen = touched(monkeypatch)
    assert tap(dc, button(client.posts[0]), user=STRANGER) == [("message", f"{words.NOT_DONE} only the owner can use this", True)]
    assert tap(dc, button(client.posts[0]), user=PERSON) == [("message", f"{words.NOT_DONE} only the owner can use this", True)]
    assert [p for p in seen if str(y.private) in p] == [] and client.edits == [] and "spent" not in offers(y)[0]
    assert tap(dc, button(client.posts[0])) == [("message", "everyday (card)\ncvc ||7319||\nthis message is deleted in 300 seconds", True)]
    assert [p for p in seen if str(y.private) in p] != [] and client.edits == [(ROOM_CH, POST, SHOWN, "button gone")]


MISPLACED = {"other room": (QUIET_CH, f"{ROOM} answers in <#{ROOM_CH}>, not here"), "watched": (OTHER_CH, f"{ROOM} answers in <#{ROOM_CH}>, not here"),
             "no room": (999, "this channel is not a Yerk room")}


@pytest.mark.parametrize("case", ["second", "late", "forged", "unknown", "other room", "watched", "no room"])
def test_a_spent_late_forged_or_misplaced_tap_is_refused_and_opens_nothing(y, monkeypatch, case):
    card(y)
    dc, room, client = on_discord(y)
    now = [1000.0]
    dc.clock = lambda: now[0]
    turn(room, ("1001", "owner"))
    saved(y, name="everyday", part="cvc")
    cid, channel, line = button(client.posts[0]), ROOM_CH, SPENT
    if case == "second":
        assert tap(dc, cid)[0][1].startswith("everyday (card)\ncvc ||7319||")
    if case == "late":
        now[0] = 1300.0
    if case in ("forged", "unknown"):
        cid = {"forged": cid[:-1] + ("A" if cid[-1] != "A" else "B"), "unknown": "yerk-saved:word"}[case]
    if case in MISPLACED:
        channel, line = MISPLACED[case][0], f"{words.NOT_DONE} {MISPLACED[case][1]}"
    seen = touched(monkeypatch)
    assert tap(dc, cid, channel=channel) == [("message", line, True)]
    assert [p for p in seen if str(y.private) in p] == []
    if case in MISPLACED:                                          # still the owner's, where it was posted
        assert "spent" not in offers(y)[0] and tap(dc, button(client.posts[0]))[0][1].startswith("everyday (card)\ncvc ||7319||")


def test_a_custom_id_of_anything_else_is_not_answered_at_all(y):
    dc, room, client = on_discord(y)
    assert tap(dc, "another-button") == [] and tap(dc, "") == []


def test_the_offer_is_spent_in_its_file_before_the_private_folder_is_read(y, monkeypatch):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    saved(y, name="everyday", part="cvc")
    at_read = []

    def fails(*a):
        at_read.append(offers(y)[0].get("spent"))
        raise OSError("the reader fails")
    monkeypatch.setattr(y, "saved_parts", fails)
    assert tap(dc, button(client.posts[0])) == [("message", f"{words.NOT_DONE} {words.NOT_RUN}", True)]
    assert at_read == [True] and client.edits == [(ROOM_CH, POST, ENDED, "button gone")]
    monkeypatch.undo()
    assert tap(dc, button(client.posts[0])) == [("message", SPENT, True)] and at_read == [True]


def test_two_taps_at_once_are_answered_once_and_a_post_edit_discord_refuses_leaves_the_offer_spent(y):
    card(y)
    dc, room, client = on_discord(y, reveal=0)
    now = [1000.0]
    dc.clock = lambda: now[0]
    turn(room, ("1001", "owner"))
    saved(y, name="everyday", part="cvc")
    one, two = Tap(button(client.posts[0])), Tap(button(client.posts[0]))

    async def both():
        await asyncio.gather(dc.on_interaction(one), dc.on_interaction(two))
    asyncio.run(both())
    kept = "everyday (card)\ncvc ||7319||\nthis message stays until you delete it"
    assert [one.said, two.said] == [[("message", kept, True)], [("message", SPENT, True)]] and offers(y) is None
    client.refuse = discord.HTTPException(NS(status=500, reason="Server Error"), "boom")
    saved(y, name="everyday", part="cvc")
    assert tap(dc, button(client.posts[1])) == [("message", kept, True)] and offers(y)[0]["spent"] is True
    assert tap(dc, button(client.posts[1])) == [("message", SPENT, True)]
    client.refuse, now[0] = None, 1300.0
    asyncio.run(dc.lapse())
    assert client.edits == [(ROOM_CH, POST, SHOWN, "button gone"), (ROOM_CH, POST + 1, ENDED, "button gone")] and offers(y) is None
    assert sorted(g[2] for g in gates(y)) == ["offered", "offered", "refused", "refused", "shown", "shown"]   # tapped: never lapsed


def test_a_secret_gone_by_the_tap_is_said_nothing_saved_and_the_offer_is_spent(y):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    saved(y, name="everyday", part="cvc")
    (y.private / "secrets" / "everyday.card").unlink()
    assert tap(dc, button(client.posts[0])) == [("message", f"{words.NOT_DONE} {words.SAVED_NONE}", True)]
    assert client.edits == [(ROOM_CH, POST, ENDED, "button gone")] and offers(y) is None
    assert tap(dc, button(client.posts[0])) == [("message", SPENT, True)]


def test_a_restart_between_the_post_and_the_tap_answers_the_owners_tap_once_from_the_file_alone(y):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    saved(y, name="everyday", part="cvc")
    fresh = Client()                                               # a new process: no object of the first is left
    again = DiscordChannel("token", OWNER, [], y.ledger, client=fresh, state=y.state, daemon=y, reveal=0)
    again.add_room(ROOM_CH, room)
    assert tap(again, button(client.posts[0])) == [("message", "everyday (card)\ncvc ||7319||\nthis message stays until you delete it", True)]
    assert tap(again, button(client.posts[0])) == [("message", SPENT, True)]
    assert fresh.edits == [(ROOM_CH, POST, SHOWN, "button gone")] and client.edits == [] and offers(y) is None


def test_at_the_start_an_offer_past_due_loses_its_button_and_a_live_one_ends_at_its_own_due(y):
    (y.state / "secrets").mkdir(mode=0o700, exist_ok=True)
    row = {"token": "word", "room": ROOM, "kind": "card", "name": "everyday", "part": "cvc", "parts": ["cvc"], "post": str(POST), "due": 10.0}
    rows = [row, {**row, "token": "other", "post": str(POST + 1), "due": 11.0}, {**row, "token": "third", "post": str(POST + 2), "due": 1300.0}]
    (y.state / "secrets" / OFFERS).write_text(json.dumps(rows))
    client, after, now = Client(), [], [1100.0]
    client.gone.add(POST + 1)                                      # deleted by hand meanwhile: ended all the same
    dc = DiscordChannel("token", OWNER, [], y.ledger, client=client, state=y.state, daemon=y)
    dc.names[ROOM], dc.clock = ROOM_CH, lambda: now[0]

    async def then():
        after.append("the next start-up step")
    dc.after_recover.append(then)

    async def start():
        with held(200.0) as timers:                                # the live one's own, to its own due
            await dc.on_ready()
            left, now[0] = offers(y), 1300.0
            timers.pop()()
            await until(lambda: len(client.edits) == 2 and offers(y) is None)
        assert timers == []
        return left
    assert asyncio.run(start()) == rows[2:] and after == ["the next start-up step"]
    assert client.edits == [(ROOM_CH, POST, ENDED, "button gone"), (ROOM_CH, POST + 2, ENDED, "button gone")] and offers(y) is None


def test_its_own_timer_ends_the_offer_at_its_due_and_its_file_is_private_and_holds_no_value(y):
    card(y)
    dc, room, client = on_discord(y)
    turn(room, ("1001", "owner"))
    f, now = y.state / "secrets" / OFFERS, [1000.0]
    dc.clock = lambda: now[0]

    async def go():
        with held(OFFER_LIFE) as timers:
            got = await y.tool_saved(ROOM, "everyday", "")
            assert client.edits == [] and len(offers(y)) == len(timers) == 1
            assert stat.S_IMODE(f.stat().st_mode) == 0o600 and stat.S_IMODE(f.parent.stat().st_mode) == 0o700
            assert not [v for v in CARD.values() if v in f.read_text()]
            now[0] += OFFER_LIFE
            timers.pop()()
            await until(lambda: client.edits and not f.exists())
        return got
    assert asyncio.run(go()) == offered("card everyday (number, expiry, cvc, holder, postal)")
    assert client.posts[0]["content"] == offer_text("card everyday (number, expiry, cvc, holder, postal)")
    assert client.edits == [(ROOM_CH, POST, "card everyday (number, expiry, cvc, holder, postal): not shown, the offer ended. Ask again.",
                             "button gone")] and offers(y) is None and not f.exists()


def test_a_post_discord_refuses_a_lost_connection_or_no_tap_to_answer_is_said_and_keeps_no_row(y):
    card(y)
    for fail, why in [(discord.HTTPException(NS(status=500, reason="Server Error"), "boom"), "Discord refused the offer's post (500)"),
                      (OSError("cut"), "Discord did not answer"), (None, "[discord] commands is off, so no tap on a button is answered here")]:
        y.rooms.clear()
        dc, room, client = on_discord(y, client=Client(fail), commands=fail is not None)
        turn(room, ("1001", "owner"))
        assert saved(y, name="everyday", part="cvc") == {"ok": False, "error": (
            f"not shown: {why}; /saved in this room shows it to the owner alone")}
        assert client.posts == client.edits == client.dms == [] and offers(y) is None


def every_text(y):
    """Each text cell of every ledger table."""
    tables = [r[0] for r in y.ledger.db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'")]
    return [v for t in tables for row in y.ledger.db.execute(f"SELECT * FROM {t}") for v in row if isinstance(v, str)]


def test_no_value_and_no_token_is_in_the_post_the_answer_the_journal_the_ledger_or_the_day_log(y, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    card(y)
    login(y)
    dc, room, client = on_discord(y, reveal=0)
    now = [1000.0]
    dc.clock = lambda: now[0]
    turn(room, ("1001", "owner"))
    answers = [via_server(y, monkeypatch, ROOM, name=n) for n in ("everyday", "example")]
    tokens = [button(p).removeprefix("yerk-saved:") for p in client.posts]
    shown = tap(dc, button(client.posts[0]))
    tap(dc, button(client.posts[0]), user=STRANGER)
    now[0] = 2000.0
    asyncio.run(dc.lapse())
    assert len(client.edits) == 2 and all(a["ok"] for a in answers) and shown[0][1] == CARD_SHOWN.replace("is deleted in 300 seconds", "stays until you delete it")
    values = [*CARD.values(), *LOGIN.values()]
    values.remove(SITE)                                            # the site is no secret: the list names it (D6)
    days = [f.read_text() for f in sorted(y.memory.daily.glob("*.md"))]
    journal = [r.getMessage() + (r.exc_text or "") for r in caplog.records]
    where = {"answer": [json.dumps(answers)], "journal": journal, "ledger": every_text(y), "day log": days,
             "post": [repr(client.posts)], "edits": [repr(client.edits)]}
    for name, texts in where.items():          # each value whole, at its edges: a 4-digit code inside a hex id is no value
        assert not [v for v in values for t in texts if re.search(rf"(?<![0-9A-Za-z]){re.escape(v)}(?![0-9A-Za-z])", t)], name
        assert not [t for t in texts if "||" in t], name
    where["post"] = [p["content"] for p in client.posts]
    for name in ("answer", "journal", "ledger", "day log", "post", "edits"):
        assert not [t for t in where[name] for k in tokens if k in t], name


def gates(y):
    return [tuple(r) for r in y.ledger.db.execute("SELECT room, gate, decision, tool, rule, detail FROM gates WHERE gate = 'saved' ORDER BY id")]


def journal(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("saved: ")]


def test_each_call_tap_and_end_is_counted_by_one_journal_line_and_one_gates_row_never_a_value(y, caplog):
    caplog.set_level(logging.INFO)
    card(y)
    login(y)
    dc, room, client = on_discord(y, reveal=0)
    now = [1000.0]
    dc.clock = lambda: now[0]
    turn(room, ("1001", "owner"))
    assert saved(y, name="everyday", part="cvc")["ok"]
    client.fail = OSError("cut")
    failed = saved(y, name="everyday")["error"]
    client.fail = None
    assert saved(y, name="example", part="user")["ok"]
    turn(room, ("1001", "owner"), ("1002", "person"))
    saved(y, name="everyday", part="cvc")
    saved(y, room="", name="everyday")
    tap(dc, button(client.posts[0]), user=STRANGER)
    tap(dc, button(client.posts[0]))
    tap(dc, button(client.posts[0]))
    tap(dc, "yerk-saved:word", channel=999)
    now[0] = 1300.0
    asyncio.run(dc.lapse())
    tool, person, alone = "mcp__yerk__saved", WHY["person"], "not shown: only a room asks for a saved secret, in a turn of the owner's own"
    spent = "that offer is spent or ended; ask the room again"
    assert journal(caplog) == [
        "saved: example-room, card everyday (cvc), offered to the owner",
        f"saved: example-room, card everyday (number, expiry, cvc, holder, postal), {failed}",
        "saved: example-room, login example (user), offered to the owner",
        f"saved: example-room, refused: {person}",
        f"saved: no room, refused: {alone}",
        "saved: example-room, card everyday (cvc), a tap refused: only the owner can use this",
        "saved: example-room, card everyday (cvc), shown to the owner by a tap",
        f"saved: example-room, an offer not on file, a tap refused: {spent}",
        "saved: no room, an offer not on file, a tap refused: this channel is not a Yerk room",
        "saved: example-room, login example (user), the offer ended untapped"]
    assert gates(y) == [
        (ROOM, "saved", "offered", tool, "", "card everyday (cvc)"),
        (ROOM, "saved", "failed", tool, failed, "card everyday (number, expiry, cvc, holder, postal)"),
        (ROOM, "saved", "offered", tool, "", "login example (user)"),
        (ROOM, "saved", "refused", tool, person, "everyday (cvc)"),
        ("", "saved", "refused", tool, alone, "everyday (every part)"),
        (ROOM, "saved", "refused", "button", "only the owner can use this", "card everyday (cvc)"),
        (ROOM, "saved", "shown", "button", "", "card everyday (cvc)"),
        (ROOM, "saved", "refused", "button", spent, "an offer not on file"),
        ("", "saved", "refused", "button", "this channel is not a Yerk room", "an offer not on file"),
        (ROOM, "saved", "lapsed", tool, "", "login example (user)")]


def test_a_tap_with_nothing_to_show_is_counted_refused_and_never_lapsed(y, caplog, monkeypatch):
    caplog.set_level(logging.INFO)
    card(y)
    dc, room, client = on_discord(y, reveal=0)
    turn(room, ("1001", "owner"))
    saved(y, name="everyday", part="cvc")
    saved(y, name="everyday", part="cvc")
    (y.private / "secrets" / "everyday.card").rename(y.private / "secrets" / "kept")
    tap(dc, button(client.posts[0]))
    monkeypatch.setattr(y, "saved_parts", lambda *a: 1 / 0)
    tap(dc, button(client.posts[1]))
    dc.clock = lambda: 10.0 ** 12
    asyncio.run(dc.lapse())
    assert gates(y)[2:] == [(ROOM, "saved", "refused", "button", words.SAVED_NONE, "card everyday (cvc)"),
                            (ROOM, "saved", "refused", "button", "that did not run; the daemon's log says why", "card everyday (cvc)")]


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
    assert client.posts == [] and client.dms == []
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
    client = Client()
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
    assert client.dms == [] and client.posts == [] and offers(y) is None
    assert journal(caplog) == ["saved: example-room, card everyday (cvc), shown to the owner by /saved", "saved: /saved's answer, taken back"]
    assert gates(y) == [(ROOM, "saved", "sent", "/saved", "", "card everyday (cvc)")]
    dc.reveal_s = 300.0
    assert ask(dc, name="everyday") == [("message", CARD_SHOWN, True)]               # not before its time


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
    assert client.dms == [] and journal(caplog)[0] == f"saved: example-room, refused: {words.SAVED_NONE}"


@pytest.mark.parametrize("first", [("41", "person"), ("42", "test-webhook"), ("43", "yerk"), ("page-example-room-1", "owner")])
def test_anyone_elses_message_BEFORE_the_owners_refuses_the_turn(y, monkeypatch, first):
    """saved_refusal reads every message of the running turn, not its last alone: a person's, a test webhook's, the daemon's
    own, or the owner's not typed in Discord (an id of no digits), ahead of the owner's own message refuses the turn; nothing
    of secrets/ is opened, nothing is posted and no offer is kept."""
    card(y)
    dc, room, client = on_discord(y)
    turn(room, first, ("44", "owner"))
    seen = touched(monkeypatch)
    got = saved(y, name="everyday", part="cvc")
    assert got["ok"] is False and got["error"].startswith("not shown: ")
    assert [p for p in seen if "secrets" in p] == [] and client.posts == [] and offers(y) is None


def test_a_tap_by_a_person_the_room_answers_or_by_its_test_sender_is_refused_and_opens_nothing(y, monkeypatch):
    """_tap answers the owner alone, not anyone the room answers: a tap by one of the room's people or by a test sender is
    refused with NOT_OWNER, ephemeral, and opens nothing of secrets/ but OFFERS; the offer still answers the owner's own tap
    after."""
    card(y)
    dc, room, client = on_discord(y)
    dc.add_room(ROOM_CH, room, OTHER_CH, frozenset({PERSON}))      # PERSON is answered in this room
    turn(room, ("45", "owner"))
    assert saved(y, name="everyday", part="cvc")["ok"] is True
    seen = touched(monkeypatch)
    for who in (PERSON, WEBHOOK):
        assert tap(dc, button(client.posts[0]), user=who) == [("message", f"{words.NOT_DONE} {words.NOT_OWNER}", True)]
    assert [p for p in seen if "secrets" in p and not p.endswith("offers.json")] == []
    got = tap(dc, button(client.posts[0]), wait=0.05)
    assert got[0][0] == "message" and "||7319||" in got[0][1] and got[0][2] is True


def test_a_card_shaped_file_beside_secrets_is_never_read_by_a_name_that_climbs_out(y, monkeypatch):
    """The name rule holds in saved_parts and in both readers (paycards.parts, logins.parts): a file of a card's shape and one
    of a login's, x.card and x.login, beside secrets/ are never read by a name that climbs out of it (plain, with its suffix,
    its slash encoded, behind ./), and no path holding .. is opened."""
    card(y)
    for kind in ("card", "login"):
        body = CARD if kind == "card" else LOGIN
        (y.private / f"x.{kind}").write_text(json.dumps(body) + "\n")
    seen = touched(monkeypatch)
    for name in ("../x", "../x.card", "../x.login", "..%2fx", "./../x"):
        assert y.saved_parts(name, "") == words.SAVED_NONE, name
    assert [p for p in seen if ".." in p] == []


def test_a_tap_answered_late_defers_as_a_new_message_only_the_owner_sees(y, monkeypatch):
    """A tap whose read still runs after QUICK takes _answer's slow road: defer(ephemeral=True, thinking=True), the one defer
    of a button that is a NEW message only the tapper sees (without thinking it is an update of the post itself, whose original
    response is the post), then the parts by the followup, ephemeral."""
    card(y)
    dc, room, client = on_discord(y)
    turn(room, ("46", "owner"))
    assert saved(y, name="everyday", part="cvc")["ok"] is True
    async def still_running(fs, timeout=None):              # the read past QUICK: _answer defers first
        return set(), set(fs)
    monkeypatch.setattr(discord_adapter.asyncio, "wait", still_running)
    it = Tap(button(client.posts[0]))
    deferred = []

    async def defer(**kw):
        deferred.append(kw)
    it.response.defer = defer

    async def go():
        await dc.on_interaction(it)
        await asyncio.sleep(0.05)
    asyncio.run(go())
    assert deferred == [{"ephemeral": True, "thinking": True}]
    assert [(h, e) for h, _, e in it.said] == [("followup", True)] and "||7319||" in it.said[0][1]
