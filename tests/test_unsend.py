"""Checks the unsend tool, which takes back a post of Yerk's own from the calling room's own channel through yerkd's Discord
bot: deleted, or with `text` edited to read that instead. Before it (need 147 of 2026-12-04), a room asked to take back
posts it had made found no way: its Discord reach only read, `send` only posted and `delete` removed files, never messages.
Discord's own word decides whose a message is and the ledger's that it is the room's own reply or send, so a person's message,
one in another channel, a card still open and the code's own posts in the room's name (a gate's hold notice, the held call's
file, a texting card) are each said in words and left alone; the day log keeps the words taken out and files what became of each post under its id. Every
id, name and sentence here is a placeholder."""
from __future__ import annotations

import asyncio
import itertools
import uuid
from types import SimpleNamespace as NS
from typing import Any

import aiohttp
import discord
import pytest

import test_paste
from fake_channel import ConsoleChannel
from test_watch_video import FAR, NEAR, OWN, SERVER, Gateway, Shelf, link
from yerk_ai import gates, mcp_server, shape, words
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE, audience
from yerk_ai.daemon import UNSEND_MOST, YERK_TOOLS, Yerkd

TOOL = "mcp__yerk__unsend"
BOT, OWNER = 99, 7          # the fake gateway's bot user, and the owner


class Post:
    """A message on a fake channel: who wrote it, its words, what was done to it, and an error Discord gives instead."""
    def __init__(self, shelf: Shelf, mid: int, author: int, content: str, fail: Exception | None = None) -> None:
        self.shelf, self.id, self.author, self.content, self.fail, self.edits = shelf, mid, NS(id=author), content, fail, list[str]()

    async def edit(self, content: str) -> None:
        if self.fail:
            raise self.fail
        self.edits.append(content)
        self.content = content

    async def delete(self) -> None:
        if self.fail:
            raise self.fail
        del self.shelf.msgs[self.id]


def on_discord(tmp_path: Any) -> tuple[Yerkd, dict[int, Shelf]]:
    """The example room on the Discord adapter, its own channel OWN and NEAR the one it watches, its day log on."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    shelves = {OWN: Shelf(OWN, SERVER), NEAR: Shelf(NEAR, SERVER)}
    d = DiscordChannel("token", OWNER, [], y.ledger, client=Gateway(*shelves.values()), state=tmp_path, capture=y.daily.capture)
    d.add_room(OWN, y.add_room("example-room", d), NEAR)
    return y, shelves


def post(y: Yerkd, shelf: Shelf, mid: int, text: str, author: int = BOT, fail: Exception | None = None, key: str = "",
         kind: str = "reply") -> Post:
    """A message in `shelf`'s channel; the bot's own is a part of a reply of the room's own (or `kind` under `key`), ledgered and
    filed in the day log as the adapter's _deliver ledgers and files each part it posts."""
    shelf.msgs[mid] = p = Post(shelf, mid, author, text, fail)
    if author == BOT:
        key = key or f"{uuid.uuid4().hex[:12]}:0"
        y.ledger.delivery_plan(key, "example-room", kind, text)
        y.ledger.delivery_set(key, state="sent", message_id=str(mid))
        y.daily.capture("example-room", str(mid), "yerk", text)
    return p


def sends(shelf: Shelf, first: int = 9001) -> None:
    """The fake channel takes a post as Discord does, so the adapter's own paths post in it: the bot's message, a new id."""
    ids = itertools.count(first)

    async def send(content: str | None = None, nonce: Any = None, **_: Any) -> Post:
        mid = next(ids)
        shelf.msgs[mid] = p = Post(shelf, mid, BOT, content or "")
        return p
    shelf.send = send  # type: ignore[attr-defined]


def unsend(y: Yerkd, messages: list[str], text: str = "", room: str = "example-room") -> dict[str, Any]:
    return asyncio.run(y.tool_unsend(room, messages, text, made=audience(room, y.room_confs.get(room, {}))))


def day_lines(y: Yerkd, mid: int) -> list[str]:
    return [ln for f in sorted(y.memory.daily.glob("*.md")) for ln in f.read_text().splitlines() if f"[m:{mid}" in ln]


def test_every_room_is_handed_the_unsend_tool_where_the_room_of_the_need_had_no_way(tmp_path):
    """The wall: the room's Discord reach read only, `send` posted only and `delete` took files, so a post stayed up."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", ConsoleChannel())
    tools = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    said = " ".join(str(tools["unsend"].description).split())          # as the model reads it, lines joined
    assert list(tools["unsend"].inputSchema["properties"]) == ["messages", "text"] and tools["unsend"].inputSchema["required"] == ["messages"]
    assert all(x in said for x in ("Takes back messages this room posted in its own channel", "deleted, or with `text` edited",
                                   "as `send` returned it or the [m:] of its day-log line, or its link",
                                   "never a person's message or another channel's"))
    assert TOOL in YERK_TOOLS and TOOL in y.spec_for("example-room").settings["permissions"]["allow"]
    assert gates.external_hit(TOOL, {"messages": ["501"]}, "example-room", y.gates) is None   # its own posts, its own channel: no gate


def test_posts_of_the_rooms_own_go_by_their_ids_and_the_day_log_keeps_their_words(tmp_path):
    """Posts of the room's own, by an id and by a link, are taken back and gone from the channel; their words stay a record."""
    y, shelves = on_discord(tmp_path)
    post(y, shelves[OWN], 501, "The placeholder plot turn is in the second act.")
    post(y, shelves[OWN], 502, "And the placeholder ending follows from it.")
    r = unsend(y, ["501", link(OWN, 502)])
    assert r == {"ok": True, "deleted": ["501", "502"], "not_taken_back": [], "next": words.UNSEND_NEXT}
    assert shelves[OWN].msgs == {} and shelves[OWN].asked == [501, 502]
    rows = y.ledger._select("SELECT kind, message_id, channel, room FROM outbound ORDER BY id", ())
    assert rows == [{"kind": "unsend", "message_id": m, "channel": str(OWN), "room": "example-room"} for m in ("501", "502")]
    first, gone = day_lines(y, 501)                                    # the words stay a record; what became of them beside
    assert "The placeholder plot turn is in the second act." in first and words.UNSENT in gone and "[m:501.e" in gone
    assert unsend(y, ["501"]) == {"ok": False, "error": words.UNSEND_NOT_FOUND}            # gone already: said, nothing more
    assert len(day_lines(y, 501)) == 2


def test_with_text_a_post_is_edited_to_read_it_and_its_old_words_stay_in_the_day_log(tmp_path):
    y, shelves = on_discord(tmp_path)
    p = post(y, shelves[OWN], 601, "The meeting moved to the north office, and the placeholder code is 4242.")
    r = unsend(y, ["[m:601]"], "  The meeting moved to the north office.  ")
    assert r == {"ok": True, "edited": ["601"], "not_taken_back": [], "next": words.UNSEND_NEXT}
    assert p.edits == ["The meeting moved to the north office."] and 601 in shelves[OWN].msgs
    assert y.ledger._select("SELECT kind, body FROM outbound", ()) == [{"kind": "unsend-edit", "body": "The meeting moved to the north office."}]
    old, new = day_lines(y, 601)
    assert "placeholder code is 4242" in old and "(edited) The meeting moved to the north office." in new


def test_a_persons_message_another_channels_and_an_open_card_are_left_alone_and_the_rest_still_go(tmp_path):
    y, shelves = on_discord(tmp_path)
    person = post(y, shelves[OWN], 701, "A person's own placeholder words.", author=OWNER)
    post(y, shelves[OWN], 702, "A reply of the room's own.")
    post(y, shelves[OWN], 703, "🟠 working on it")
    y.ledger.card_open("703", "example-room", "turn")
    shelves[NEAR].msgs[704] = Post(shelves[NEAR], 704, BOT, "a post in the channel the room watches")
    r = unsend(y, ["701", "702", "703", link(NEAR, 704), "705"])
    assert r == {"ok": True, "deleted": ["702"], "next": words.UNSEND_NEXT, "not_taken_back": [
        {"message": "701", "why": words.UNSEND_NOT_OURS}, {"message": "703", "why": words.UNSEND_CARD},
        {"message": link(NEAR, 704), "why": words.UNSEND_NOT_HERE}, {"message": "705", "why": words.UNSEND_NOT_FOUND}]}
    assert sorted(shelves[OWN].msgs) == [701, 703] and person.edits == [] and 704 in shelves[NEAR].msgs
    assert shelves[NEAR].asked == [] and shelves[OWN].asked == [701, 702, 705]       # another channel's and a card: never read
    assert unsend(y, ["701"], "an edit of a person's words") == {"ok": False, "error": words.UNSEND_NOT_OURS} and person.edits == []


def test_an_edits_words_meet_the_rules_a_sends_do_so_an_old_block_is_turned_back_once(tmp_path):
    """An edit posts new words, so it is no way around the paste rule: a block the room posted two days ago is turned back once,
    its shadow row written, as `send` turns it back; the room's next call goes."""
    y, shelves = on_discord(tmp_path)
    p = post(y, shelves[OWN], 801, "A short placeholder line.")
    day = test_paste.posted(y, "example-room", test_paste.PLAN, 2)
    assert unsend(y, ["801"], test_paste.AGAIN) == {"ok": False, "error": words.PASTE.format(when=f"{day} at 19:22")}
    assert p.edits == [] and y.ledger._select("SELECT rule, room FROM shadow", ()) == [{"rule": "paste", "room": "example-room"}]
    assert unsend(y, ["801"], test_paste.AGAIN)["edited"] == ["801"] and p.edits == [test_paste.AGAIN.strip()]


def test_each_miss_is_said_in_words_and_nothing_is_touched(tmp_path):
    y, shelves = on_discord(tmp_path)
    p = post(y, shelves[OWN], 901, "A placeholder line.")
    assert unsend(y, []) == unsend(y, ["  "]) == {"ok": False, "error": words.UNSEND_NOTHING}
    assert unsend(y, [str(n) for n in range(1, UNSEND_MOST + 2)]) == {"ok": False, "error": words.UNSEND_MANY.format(n=UNSEND_MOST)}
    for given in ("not an id", "https://example.org/a/b", "12ab", "1" * 21):
        assert unsend(y, ["901", given]) == {"ok": False, "error": words.UNSEND_NOT_MESSAGE.format(given=given)}, given
    assert unsend(y, ["901"], "x" * 2001) == {"ok": False, "error": words.UNSEND_TOO_LONG.format(n=2001)}
    assert unsend(y, ["901"], room="no-such-room") == {"ok": False, "error": words.UNSEND_NO_ROOM.format(room="no-such-room")}
    assert shelves[OWN].asked == [] and 901 in shelves[OWN].msgs and p.edits == []
    refused = discord.Forbidden(NS(status=403, reason="Forbidden"), {"code": 50013, "message": "Missing Permissions"})
    for fail, why in ((refused, words.UNSEND_REFUSED.format(why="Missing Permissions")),
                      (aiohttp.ClientConnectionError("reset"), words.WATCH_DISCORD_DOWN)):
        post(y, shelves[OWN], 902, "Another placeholder line.", fail=fail)
        assert unsend(y, ["902"]) == {"ok": False, "error": why}
        assert 902 in shelves[OWN].msgs
    assert y.ledger._select("SELECT kind FROM outbound", ()) == []
    y.add_room("example-room", ConsoleChannel())
    assert unsend(y, ["901"]) == {"ok": False, "error": words.WATCH_NO_DISCORD}


def test_a_gates_hold_notice_its_held_file_and_a_texting_card_are_the_codes_posts_and_stay_as_the_owner_saw_them(tmp_path):
    """The daemon posts in a room's channel through the same bot: a gate's hold notice shows the exact text the approval word
    releases (gates.py: so nobody is asked for a yes on words they have not read), a held call too long to show follows it as
    a file, and a texting card shows the draft the owner's word sends. None of them is the room's words, so none is edited or
    deleted, or the owner's yes could go to words the owner never saw; the room's own send beside them still goes."""
    y, shelves = on_discord(tmp_path)
    sends(shelves[OWN])
    d, own = y.channels["example-room"], shelves[OWN].msgs
    exact = "to: a placeholder address\nsubject: a placeholder subject\nthe placeholder body the approval word releases"
    held = tmp_path / "held.txt"
    held.write_text(exact)
    asyncio.run(y._notice("example-room", gates.held("an email", "mcp__yerk__email", y.gates.word, exact=exact)[1], held))
    notice, file = sorted(own)
    [card] = asyncio.run(d.send_text("example-room", "a placeholder person: a draft\n> the draft the owner's word sends"))
    [mine] = asyncio.run(y.tool_send("example-room", "A placeholder line of the room's own.", "", "example-room", made=audience("example-room", y.room_confs["example-room"])))["message_ids"]
    shown = {m: own[m].content for m in (notice, file, int(card))}
    assert exact in shown[notice] and words.HELD_FILE in shown[file]
    r = unsend(y, [str(notice), str(file), card], "a placeholder email to a friend, subject: hello")
    assert r == {"ok": False, "edited": [], "not_taken_back": [{"message": m, "why": words.UNSEND_NOT_SAID}
                                                               for m in (str(notice), str(file), card)]}
    assert {m: own[m].content for m in shown} == shown and all(own[m].edits == [] for m in shown)
    assert unsend(y, [str(notice)]) == {"ok": False, "error": words.UNSEND_NOT_SAID} and notice in own
    assert unsend(y, [card, mine])["deleted"] == [mine] and sorted(own) == sorted(shown)
    assert [r["kind"] for r in y.ledger._select("SELECT kind FROM outbound WHERE kind LIKE 'unsend%'", ())] == ["unsend"]


def two_rooms(tmp_path: Any) -> tuple[Yerkd, dict[int, Shelf], Any, Any]:
    """Both example rooms on one Discord adapter, each in its own channel (OWN and FAR), a post taken as Discord takes one."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    shelves = {OWN: Shelf(OWN, SERVER), FAR: Shelf(FAR, SERVER)}
    d = DiscordChannel("token", OWNER, [], y.ledger, client=Gateway(*shelves.values()), state=tmp_path, capture=y.daily.capture)
    here, there = y.add_room("example-room", d), y.add_room("example-quiet", d)
    d.add_room(OWN, here)
    d.add_room(FAR, there)
    sends(shelves[OWN])
    sends(shelves[FAR], 9501)
    return y, shelves, here, there


def test_a_send_another_room_made_here_is_that_rooms_and_stays_while_the_rooms_own_sends_go(tmp_path):
    """The deeper check: `send` files a post under the room it lands in and keys it by the turn of the room that sent it, so
    a post another room made in this room's channel read as this room's own send, and this room could delete it or rewrite
    it at a word from whoever writes there. A send keyed by another room's turn is refused as a post that is not the room's,
    with `text` and without, and left as it was posted: while that turn still runs (a running turn has no row yet; the
    adapter's own rooms say whose it is) and once it is over (the turns table says). The room that sent it does not reach
    it either: by its id it looks in its own channel, and by its link the channel is not its own. The room's own sends
    still go: of the turn it is in, of a turn long over, a file, and a voice note's words."""
    y, shelves, here, there = two_rooms(tmp_path)
    own, theirs_turn, said = shelves[OWN].msgs, "b" * 12, "A placeholder line from the other room."
    there.busy, there.turn_key = True, theirs_turn                     # example-quiet in a turn, as Room._turn has it
    [theirs] = asyncio.run(y.tool_send("example-room", said, "", "example-quiet", made=audience("example-quiet", y.room_confs["example-quiet"])))["message_ids"]
    [row] = y.ledger._select("SELECT key, room, kind FROM deliveries WHERE message_id = ?", (theirs,))
    assert row == {"key": f"{theirs_turn}-s1:0", "room": "example-room", "kind": "send"}    # filed here, keyed by the turn there
    for text in ("", "a rewrite of the other room's words"):           # while that turn runs: no row says whose it is yet
        assert unsend(y, [theirs], text) == {"ok": False, "error": words.UNSEND_NOT_SAID}
    y.ledger.record(room="example-quiet", inbound="", outcome="ok", turn_key=theirs_turn)
    there.busy, there.turn_key = False, ""                             # and once it is over: its row says
    for text in ("", "a rewrite of the other room's words"):
        assert unsend(y, [theirs], text) == {"ok": False, "error": words.UNSEND_NOT_SAID}
    assert own[int(theirs)].content == said and own[int(theirs)].edits == []
    assert unsend(y, [theirs], room="example-quiet") == {"ok": False, "error": words.UNSEND_NOT_FOUND}
    assert unsend(y, [link(OWN, int(theirs))], "other words", room="example-quiet") == {"ok": False, "error": words.UNSEND_NOT_HERE}
    assert own[int(theirs)].content == said and own[int(theirs)].edits == [] and shelves[FAR].asked == [int(theirs)]
    here.busy, here.turn_key = True, "a" * 12                          # the room's own: of the turn it is in
    [now] = asyncio.run(y.tool_send("example-room", "A placeholder line of its own.", "", "example-room", made=audience("example-room", y.room_confs["example-room"])))["message_ids"]
    y.ledger.record(room="example-room", inbound="", outcome="ok", turn_key="c" * 12)       # of a turn long over, a file, a note's words
    post(y, shelves[OWN], 811, "An older placeholder line.", key=f"{'c' * 12}-s4:0", kind="send")
    post(y, shelves[OWN], 812, "", key=f"{'c' * 12}-s5:0", kind="file")
    post(y, shelves[OWN], 813, "The words beside a voice note.", key=f"{'c' * 12}-s6-t:0", kind="send")
    assert unsend(y, [now, "811", "812", "813", theirs]) == {"ok": True, "deleted": [now, "811", "812", "813"], "next": words.UNSEND_NEXT,
                                                             "not_taken_back": [{"message": theirs, "why": words.UNSEND_NOT_SAID}]}
    assert sorted(own) == [int(theirs)]
    day = test_paste.posted(y, "example-room", test_paste.PLAN, 2)    # send's own rules across rooms: this room's old block, the sender's bounce
    assert asyncio.run(y.tool_send("example-room", test_paste.AGAIN, "", "example-quiet", made=audience("example-quiet", y.room_confs["example-quiet"]))) == {"ok": False, "error": words.PASTE.format(when=f"{day} at 19:22")}
    assert y.ledger._select("SELECT rule, room FROM shadow", ()) == [{"rule": "paste", "room": "example-quiet"}]


def test_twenty_go_in_one_call_and_a_day_log_edits_id_names_its_message(tmp_path):
    """The deeper check's small ends: the most a call takes is taken (twenty, where twenty-one are refused whole), and the id
    an edited post has in the day log, its [m:] with the edit's mark, names the post itself."""
    y, shelves = on_discord(tmp_path)
    for mid in range(1001, 1001 + UNSEND_MOST):
        post(y, shelves[OWN], mid, f"A placeholder line, number {mid}.")
    assert unsend(y, ["1001"], "The same line, edited.")["edited"] == ["1001"]
    [mark] = [ln.split("[m:")[1].split("]")[0] for ln in day_lines(y, 1001) if "[m:1001.e" in ln]
    r = unsend(y, [f"[m:{mark}]"] + [str(mid) for mid in range(1002, 1001 + UNSEND_MOST)])
    assert r["ok"] and len(r["deleted"]) == UNSEND_MOST and r["not_taken_back"] == [] and shelves[OWN].msgs == {}


def test_the_ledgers_last_word_and_discords_are_kept_to(tmp_path):
    """The deeper check's breaks that no test caught, each post left as it was: a kept quiet card (a turn with nothing to say
    keeps its card, kind silent, under the turn's own key) is the code's; a part the ledger never marked sent is not said to
    have gone out; a part filed under another room is that room's; a post Discord loses between the read and the delete is
    said gone, not refused; and with no bot user known, nobody's message passes for the bot's own."""
    y, shelves = on_discord(tmp_path)
    own = shelves[OWN].msgs
    post(y, shelves[OWN], 1101, f"{words.DONE} {words.QUIET}", key=f"{'d' * 12}:0", kind="silent")
    for mid, key, room, state in ((1102, f"{'e' * 12}:0", "example-room", "failed"), (1103, f"{'f' * 12}:0", "example-quiet", "sent")):
        own[mid] = Post(shelves[OWN], mid, BOT, "A placeholder part.")
        y.ledger.delivery_plan(key, room, "reply", "A placeholder part.")
        y.ledger.delivery_set(key, state=state, message_id=str(mid))
    for text in ("", "a rewrite"):
        assert unsend(y, ["1101", "1102", "1103"], text)["not_taken_back"] == [{"message": m, "why": words.UNSEND_NOT_SAID}
                                                                             for m in ("1101", "1102", "1103")]
    assert sorted(own) == [1101, 1102, 1103] and all(own[m].edits == [] for m in own)
    lost = discord.NotFound(NS(status=404, reason="Not Found"), {"code": 10008, "message": "Unknown Message"})
    post(y, shelves[OWN], 1104, "A line Discord loses between the read and the delete.", fail=lost)
    assert unsend(y, ["1104"]) == {"ok": False, "error": words.UNSEND_NOT_FOUND}
    post(y, shelves[OWN], 1105, "A person's own placeholder words.", author=OWNER)
    y.channels["example-room"].client.user = None
    assert unsend(y, ["1105"]) == {"ok": False, "error": words.UNSEND_NOT_OURS} and 1105 in own


@pytest.mark.parametrize("said", [words.UNSEND_NO_ROOM, words.UNSEND_NOTHING, words.UNSEND_MANY, words.UNSEND_NOT_MESSAGE,
                                  words.UNSEND_TOO_LONG, words.UNSEND_NOT_HERE, words.UNSEND_NOT_FOUND, words.UNSEND_NOT_OURS,
                                  words.UNSEND_CARD, words.UNSEND_NOT_SAID, words.UNSEND_REFUSED, words.UNSENT, words.UNSEND_NEXT])
def test_the_words_are_in_the_prompting_guides_shape_with_no_path_and_no_em_dash(said):
    assert shape.offenses(said) == [] and words.no_paths(said) == said and "—" not in said
