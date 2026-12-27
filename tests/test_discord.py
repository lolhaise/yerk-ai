"""Checks the Discord adapter, the part that carries messages between Discord and the rooms,
against a fake client. The cases: who is answered, the ledger before anything runs, the card and
the split reply, keyed delivery and the crash redelivery, the one file path, attachment staging."""
import asyncio
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import aiohttp
import discord
import pytest
from discord.utils import time_snowflake

import yerk_ai.channels.discord as dmod
from yerk_ai import words
from yerk_ai.config import OWNER_AUDIENCE   # the test room's: an owner's room, as take stamps its rows
from yerk_ai.channels.discord import ACK, DONE, LIMIT, REDELIVERED, DiscordChannel
from yerk_ai.ledger import Ledger
from yerk_ai.room import Room as RealRoom
from yerk_ai.lifted.split import fence_state_after, split_message

ROOM_CH, OTHER_CH, OWNER, PERSON, HOOK, BOT = 11, 22, 7, 31, 55, 99     # PERSON: a user the test room lists in `people`


class Msg:
    def __init__(self, ch, mid, content="", author=OWNER, webhook_id=None, attachments=(), name=""):
        self.channel, self.id, self.content, self.webhook_id = ch, mid, content, webhook_id
        self.author, self.attachments, self.edits, self.deleted, self.file = NS(id=author), list(attachments), [], False, None
        if name:
            self.author.name = name

    async def edit(self, content):
        self.edits.append(content)

    async def delete(self):
        self.deleted = True


class Partial:
    def __init__(self, ch, mid):
        self.ch, self.mid = ch, mid

    async def add_reaction(self, e):
        self.ch.reactions.append((self.mid, "+", e))

    async def remove_reaction(self, e, who):
        self.ch.reactions.append((self.mid, "-", e))

    async def delete(self):
        self.ch.deleted.append(self.mid)


class Chan:
    def __init__(self, cid):
        self.id, self.sent, self.reactions, self.guild, self.n, self.old = cid, [], [], NS(filesize_limit=100), 1000, {}
        self.deleted, self.past, self.refuse, self.fail, self.nonces = [], [], None, [], []

    async def send(self, content=None, file=None, nonce=None):
        self.nonces.append(nonce)                                    # every attempt's, a failed one's too
        if self.fail and (e := self.fail.pop(0)) is not None:        # the next sends, in order: raised, or None to go through
            raise e
        if self.refuse and file is not None:                         # Discord refusing the file only
            raise self.refuse
        self.n += 1
        m = Msg(self, self.n, content or "", author=BOT)
        m.file, m.nonce = file, nonce
        if file is not None:
            m.attachments = [NS(filename=file.filename, size=os.fstat(file.fp.fileno()).st_size,
                                data=file.fp.read())]
        self.sent.append(m)
        return m

    def get_partial_message(self, mid):
        return Partial(self, mid)

    async def fetch_message(self, mid):
        return self.old[mid]

    async def history(self, limit=100, **kw):            # as discord.py's: at most `limit` messages, None for all
        for m in self.past[:limit]:
            yield m


class Client:
    def __init__(self):
        self.chans, self.user = {ROOM_CH: Chan(ROOM_CH), OTHER_CH: Chan(OTHER_CH)}, NS(id=BOT)

    def event(self, fn):
        return fn

    def get_channel(self, cid):
        return self.chans.get(cid)


class Room:
    name = "test-room"
    conf: dict = {}                              # an owner's room: privacy owner, no people

    def fits_kept(self, made):                   # who it answers, as a redelivery compares a row's audience with it
        return RealRoom.fits_kept(self, made)

    def __init__(self, tmp):
        self.got, self.tmp = [], tmp

    def submit(self, m):
        self.got.append(m)
        return "started"

    def inbox(self, mid):
        d = self.tmp / "inbox" / mid
        d.mkdir(parents=True, exist_ok=True)
        return d


class Attachment:
    def __init__(self, filename, data=b"x", content_type=None, fail=False):
        self.filename, self.data, self.content_type, self.fail = filename, data, content_type, fail
        self.size = len(data)

    async def save(self, dest):
        if self.fail:
            raise OSError("cdn said no")
        dest.write_bytes(self.data)


class Cut(Attachment):
    """A file whose download is cut off `cuts` times, then lands. The live error is a payload ended short: no
    HTTPException and no OSError."""
    def __init__(self, filename, data=b"x", cuts=1, error=None):
        super().__init__(filename, data)
        self.cuts, self.tries, self.error = cuts, 0, error or aiohttp.ClientPayloadError("Response payload is not completed")

    async def save(self, dest):
        self.tries += 1
        if self.tries <= self.cuts:
            raise self.error
        dest.write_bytes(self.data)


@pytest.fixture
def dc(tmp_path, monkeypatch):
    monkeypatch.setattr(dmod, "MIN_EDIT", 0.05)
    client = Client()
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path)
    room = Room(tmp_path)
    d.add_room(ROOM_CH, room, people=frozenset({PERSON}))
    return d, client, room


def run(coro):
    return asyncio.run(coro)


def test_split_stays_under_the_limit_and_never_inside_a_code_block():
    text = "intro\n```python\n" + "\n".join(f"x = {i}" for i in range(900)) + "\n```\noutro " + "word " * 300
    chunks = split_message(text, LIMIT)
    assert len(chunks) > 2 and all(len(c) <= LIMIT for c in chunks)
    assert all(not fence_state_after(c)[0] for c in chunks)          # every chunk closes what it opens
    assert chunks[1].startswith("```python\n")                        # a split fence reopens with its tag
    assert split_message("short", LIMIT) == ["short"]
    assert LIMIT + len(REDELIVERED) + 1 <= 2000                       # a labelled part still fits


def test_only_the_room_its_owner_its_people_and_its_webhook_are_answered(dc):
    """The sender gate: the owner in every room, a listed person in the room that lists them, the test webhook. A
    stranger, the bot itself, an unlisted webhook, another channel, and a listed person in a room that does not list
    them get no turn, no reaction and no ledger row."""
    d, client, room = dc
    room_ch, other = client.chans[ROOM_CH], client.chans[OTHER_CH]
    second = Room(room.tmp)                                            # a second room, listing nobody
    second.name = "second-room"
    d.add_room(OTHER_CH, second)
    run(d.on_message(Msg(Chan(33), 1, "hi")))                          # another channel: nothing at all
    run(d.on_message(Msg(room_ch, 2, "hi", author=12345)))             # a stranger
    run(d.on_message(Msg(room_ch, 3, "hi", author=BOT)))               # itself
    run(d.on_message(Msg(room_ch, 4, "hi", webhook_id=777)))           # an unlisted webhook
    run(d.on_message(Msg(other, 9, "hi", author=PERSON)))              # a listed person, in a room that does not list them
    assert room.got == second.got == [] and other.reactions == room_ch.reactions == [] and d.ledger.rows(5, "inbound") == []
    run(d.on_message(Msg(room_ch, 5, "from owner")))
    run(d.on_message(Msg(room_ch, 6, "from hook", webhook_id=HOOK)))
    run(d.on_message(Msg(room_ch, 7, "from a listed person", author=PERSON)))
    run(d.on_message(Msg(other, 8, "the owner, in a room that lists nobody")))    # the owner: every room, listed or not
    run(d.on_message(Msg(room_ch, 5, "from owner")))                   # a duplicate delivery
    assert [(m.id, m.sender) for m in room.got] == [("5", "owner"), ("6", "test-webhook"), ("7", "person")]
    assert [(m.id, m.sender) for m in second.got] == [("8", "owner")]
    assert {r["message_id"]: (r["sender"], r["state"]) for r in d.ledger.rows(5, "inbound")} == {
        "5": ("owner", "received"), "6": ("test-webhook", "received"), "7": ("person", "received"), "8": ("owner", "received")}
    assert room_ch.reactions == [(5, "+", ACK), (6, "+", ACK), (7, "+", ACK)] and other.reactions == [(8, "+", ACK)]


def test_a_listed_person_is_never_held_by_the_webhook_loop_guard(tmp_path):
    """The loop guard counts machine-sent messages: a webhook's burst past the cap is held, a listed person's runs
    like the owner's, since a person is not a script."""
    from yerk_ai.lifted.loopguard import LoopGuard
    client = Client()
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path,
                       guard=LoopGuard(max_events=2))
    room = Room(tmp_path)
    d.add_room(ROOM_CH, room, people=frozenset({PERSON}))
    ch = client.chans[ROOM_CH]
    for i in range(3):
        run(d.on_message(Msg(ch, 10 + i, f"person {i}", author=PERSON)))
        run(d.on_message(Msg(ch, 20 + i, f"hook {i}", webhook_id=HOOK)))
    assert [m.id for m in room.got] == ["10", "20", "11", "21", "12"]           # the third webhook message is held


def test_people_is_a_list_of_discord_user_ids_or_the_start_stops(tmp_path):
    """`people` in rooms.toml: ids (TOML integers, or digits in quotes) on a room whose privacy is family or shared; unset
    or empty is the owner only; anything else is refused when rooms.toml is read, with one plain line, so a typo never
    makes a room that answers nobody, and a listed person never talks to a room that reads the owner's whole memory."""
    from yerk_ai.config import people, rooms
    assert people("r", {}) == people("r", {"people": []}) == people("r", {"people": [], "privacy": "owner"}) == frozenset()
    assert people("r", {"people": [PERSON, "7"], "privacy": "family"}) == frozenset({PERSON, 7})    # an int, digits in quotes
    for bad in (str(PERSON), [0], [1, "x"], [1.5], [True]):                                           # one string is not a list
        with pytest.raises(SystemExit, match="people must be a list of Discord user ids"):
            people("r", {"people": bad, "privacy": "family"})
    for conf in ({"people": [7]}, {"people": [7], "privacy": "owner"}):
        with pytest.raises(SystemExit, match='people needs privacy = "family" or "shared"'):
            people("r", conf)
    for more in ({"tools": ["Read", "Bash"]}, {"read": ["/srv/notes"]}):              # a shell or a read folder: past the classes
        with pytest.raises(SystemExit, match='people needs tools without "Bash" and no `read`'):
            people("r", {"people": [7], "privacy": "family", **more})
    assert people("r", {"people": [7], "privacy": "family", "tools": ["Read", "Grep", "Glob"]}) == frozenset({7})
    (tmp_path / "rooms.toml").write_text('[rooms.a]\nchannel = "discord:1"\nprivacy = "family"\npeople = "7"\n')
    with pytest.raises(SystemExit, match="rooms.toml: a: people must be a list"):
        rooms(tmp_path)


def test_card_is_edited_then_replaced_by_the_split_reply(dc):
    d, client, _ = dc
    ch = client.chans[ROOM_CH]

    async def go():
        await d._open("test-room", "working on it", "turn")
        d.want["test-room"] = "Checking the file"
        await d._edit("test-room")                                     # the first edit goes at once
        for text in ("Checking the file\n⏳ read a.md", "Checking the file\n✅ read a.md"):
            d.want["test-room"] = text                                 # later edits coalesce: the latest wins
        await asyncio.gather(d._edit("test-room"), d._edit("test-room"))
        return await d._finish("test-room", "word " * 900, ["5"], DONE, key="t1")
    ids = run(go())
    card = ch.sent[0]
    assert card.edits == ["Checking the file", "Checking the file\n✅ read a.md"] and card.deleted
    assert len(ids) == 3 and all(len(m.content) <= LIMIT for m in ch.sent[1:])
    assert ch.reactions == [(5, "-", ACK), (5, "+", DONE)]
    edits = [r["sent"] for r in sorted(d.ledger.rows(10, "outbound"), key=lambda r: r["id"]) if r["kind"] == "progress-edit"]
    assert edits[1] - edits[0] >= dmod.MIN_EDIT * 0.9                 # spaced, however many were waiting
    kinds = [(r["kind"], r["message_id"]) for r in sorted(d.ledger.rows(10, "outbound"), key=lambda r: r["id"])]
    assert kinds[:3] == [("progress", str(card.id)), ("progress-edit", str(card.id)), ("progress-edit", str(card.id))]
    assert [k for k, _ in kinds[3:]] == ["reply"] * 3
    assert [r["key"] for r in d.ledger.deliveries("test-room", "sent")] == ["t1:0", "t1:1", "t1:2"]
    assert d.ledger.cards_open("test-room") == []


def test_an_edit_that_arrives_before_the_card_is_not_lost(dc):
    d, client, _ = dc
    d.want["test-room"] = "Reading the notes"                         # the stream beat the card's post
    run(d._open("test-room", "working on it", "turn"))
    assert client.chans[ROOM_CH].sent[0].edits == ["Reading the notes"]


def test_a_key_is_posted_once_however_often_it_is_delivered(dc):
    d, client, _ = dc
    first = run(d._finish("test-room", "hello", ["5"], DONE, key="t2"))
    again = run(d._finish("test-room", "hello", ["5"], DONE, key="t2"))     # a retry of the same turn
    assert first == again and len(client.chans[ROOM_CH].sent) == 1


def test_a_crash_before_the_post_redelivers_once_labelled(dc):
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    d.ledger.inbound_add("5", "test-room", str(ROOM_CH), "owner", 5, audience=OWNER_AUDIENCE)
    d.ledger.inbound_set("5", state="running", attempts=1)
    d.ledger.card_open("900", "test-room", "turn")                     # the card the old process left
    for i, part in enumerate(["part one", "part two"]):                 # planned, never posted
        d.ledger.delivery_plan(f"t3:{i}", "test-room", "reply", part, "5")
    tid = d.ledger.record(room="test-room", outcome="ok", turn_key="t3")
    run(d.recover(ROOM_CH, room))
    assert d.ledger.inbound_get("5")["turn_id"] == tid
    assert [m.content for m in ch.sent] == [f"{REDELIVERED}\npart one", f"{REDELIVERED}\npart two"]
    assert d.ledger.inbound_get("5")["state"] == "answered" and room.got == []      # answered, not run again
    assert ch.deleted == [900] and d.ledger.cards_open("test-room") == []
    run(d.recover(ROOM_CH, room))                                      # a second restart posts nothing
    assert len(ch.sent) == 2


def test_a_crash_after_the_post_finds_the_reply_and_posts_nothing(dc):
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    d.ledger.inbound_add("5", "test-room", str(ROOM_CH), "owner", 5, audience=OWNER_AUDIENCE)
    d.ledger.inbound_set("5", state="running", attempts=1)
    d.ledger.delivery_plan("t4:0", "test-room", "reply", "the answer", "5")
    ch.past = [Msg(ch, 777, "the answer", author=BOT)]                  # Discord took it; the ledger never heard
    run(d.recover(ROOM_CH, room))
    assert ch.sent == [] and d.ledger.deliveries("test-room")[0]["message_id"] == "777"
    assert d.ledger.inbound_get("5")["reply_ids"] == "777"


def test_recover_removes_a_card_the_old_process_posted_and_never_wrote_down_and_nothing_else(dc):
    """Seen live 2026-12-15: a message came in the second the daemon was stopped, its card was posted, and the process ended
    before the card's row was written. The next start answered the message under a card of its own, and "working on it" stood
    over the answer for good."""
    d, client, room = dc
    ch, card = client.chans[ROOM_CH], f"{words.WORKING} {words.START}"
    live = time_snowflake(datetime.now(timezone.utc) + timedelta(minutes=1))
    d.ledger.outbound(room="test-room", channel=str(ROOM_CH), kind="progress", message_id="703", chars=len(card))
    ch.past = [Msg(ch, live, card, author=BOT),                        # this process's own, its row not written yet
               Msg(ch, 705, card, author=12), Msg(ch, 704, f"{card} tonight, then dinner", author=BOT),
               Msg(ch, 703, card, author=BOT),                         # a card the ledger knows
               Msg(ch, 702, card, author=BOT)]                         # the one no row names
    run(d.recover(ROOM_CH, room))
    assert [m.id for m in ch.past if m.deleted] == []                  # no message was left open: nothing is looked for
    d.ledger.inbound_add("701", "test-room", str(ROOM_CH), "owner", 5, audience=OWNER_AUDIENCE)
    ch.old[701] = Msg(ch, 701, "hello", author=OWNER)
    run(d.recover(ROOM_CH, room))
    assert [m.id for m in ch.past if m.deleted] == [702] and [m.id for m in room.got] == ["701"]


def test_recover_leaves_the_card_a_turn_of_this_process_posted_and_still_removes_the_old_ones(dc):
    """Seen live: a message right after a restart opened its turn's card before recover ran on that room, and
    recover deleted it as the old process's; the turn's eight minutes of edits then went to a deleted message."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    d.ledger.card_open("900", "test-room", "turn")                     # the card the old process left

    async def go():
        await d._open("test-room", "working on it", "turn")            # the channel is there; recover has not run yet
        await d.recover(ROOM_CH, room)
        d.want["test-room"] = "Reading the notes"
        await d._edit("test-room")
    run(go())
    card = ch.sent[0]
    assert ch.deleted == [900] and not card.deleted and card.edits == ["Reading the notes"]
    assert [c["message_id"] for c in d.ledger.cards_open("test-room")] == [str(card.id)]      # open until its turn ends
    run(d._finish("test-room", "the answer", ["5"], DONE, key="t30"))
    assert card.deleted and d.ledger.cards_open("test-room") == [] and ch.sent[1].content == "the answer"


def test_an_edit_that_finds_its_card_deleted_forgets_it_logs_once_and_posts_no_other(dc, caplog):
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    run(d._open("test-room", "working on it", "turn"))
    card = ch.sent[0]

    async def gone(content):
        raise discord.NotFound(NS(status=404, reason="Not Found"), {"code": 10008, "message": "Unknown Message"})
    card.edit = gone

    async def go():
        for text in ("Reading the notes", "Reading the notes\n✅ read a.md"):
            d.want["test-room"] = text
            await d._edit("test-room")
    run(go())
    assert [m for m in caplog.messages if m.startswith("progress in test-room failed")] == [
        "progress in test-room failed: NotFound: 404 Not Found (error code: 10008): Unknown Message"]
    assert "test-room" not in d.cards and d.ledger.cards_open("test-room") == []
    run(d._finish("test-room", "the answer", ["5"], DONE, key="t31"))
    assert [m.content for m in ch.sent] == ["working on it", "the answer"] and not card.deleted


def lost():
    """What a reply's post raised, seen live in an owner's room, in the TLS read of Discord's answer."""
    return aiohttp.ClientOSError(1, "[SSL: SSLV3_ALERT_BAD_RECORD_MAC] ssl/tls alert bad record mac (_ssl.c:2711)")


def test_a_post_that_dies_on_the_way_back_is_retried_once_with_the_same_nonce(dc):
    """A post lost on the connection, no HTTPException, goes once more inside the turn under the same nonce: Discord
    answers a nonce it already took with that message (discord.py sends enforce_nonce), so the room gets one post."""
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    run(d._open("test-room", "working on it", "turn"))
    ch.fail = [lost()]
    ids = run(d._finish("test-room", "the answer", ["5"], DONE, key="t20"))
    card, reply = ch.sent
    assert ids == [str(reply.id)] and reply.content == "the answer" and ch.nonces == [None, dmod.nonce_for("t20:0"), dmod.nonce_for("t20:0")]
    [row] = d.ledger.deliveries("test-room")
    assert (row["state"], row["message_id"], row["attempts"]) == ("sent", str(reply.id), 2)
    assert card.deleted and d.ledger.cards_open("test-room") == [] and ch.reactions == [(5, "-", ACK), (5, "+", DONE)]


def test_a_post_discord_never_took_after_a_retry_fails_the_row_and_the_card_goes(dc):
    """Lost twice: DeliveryFailed, from the error; the row failed with it; the turn's card deleted and closed all the same,
    never left at its working line; nothing posted and no done mark."""
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    run(d._open("test-room", "working on it", "turn"))
    ch.fail = [lost(), lost()]
    with pytest.raises(dmod.DeliveryFailed) as raised:
        run(d._finish("test-room", "the answer", ["5"], DONE, key="t21"))
    assert isinstance(raised.value.__cause__, aiohttp.ClientOSError)
    [card], [row] = ch.sent, d.ledger.deliveries("test-room")
    assert (row["state"], row["attempts"], row["message_id"]) == ("failed", 2, None) and "SSLV3_ALERT_BAD_RECORD_MAC" in row["error"]
    assert card.deleted and card_hows(d) == {str(card.id): "delivery failed"} and ch.reactions == []


def test_a_failed_row_is_not_sent_again_by_the_turns_notice(dc):
    """room._end's notice comes on the turn's key, so its flush finds the reply's row (its own plan is ignored): a failed
    row is never posted again, and the room gets the notice's card alone, no reply under "not answered"."""
    d, client, _ = dc
    ch, card_up = client.chans[ROOM_CH], on_a_loop(d)
    card_up()
    ch.fail = [lost(), lost()]
    with pytest.raises(dmod.DeliveryFailed):
        d.reply("test-room", "the answer", ["5"], key="t22")
    owed = f"{words.NOT_DONE} {words.NOT_ANSWERED}\n{words.WHY['undelivered']}"
    assert d.notice("test-room", f"{words.NOT_DONE} {words.NOT_ANSWERED}", ["5"], card=owed, key="t22") == []
    working, notice = ch.sent
    assert working.deleted and notice.content == owed and "the answer" not in [m.content for m in ch.sent]
    assert [(r["key"], r["state"]) for r in d.ledger.deliveries("test-room")] == [("t22:0", "failed")]
    assert ch.reactions == [(5, "-", ACK), (5, "+", dmod.FAILED)]
    d.loop.call_soon_threadsafe(d.loop.stop)


def test_the_parts_after_a_failed_one_are_never_posted(dc):
    """A long reply whose second part is lost twice: the first stands, the second and third are failed, so the turn's
    notice posts its card and never the rest of a reply without its middle."""
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    ch.fail = [None, lost(), lost()]
    with pytest.raises(dmod.DeliveryFailed):
        run(d._finish("test-room", "word " * 900, ["5"], DONE, key="t24"))
    assert [(r["key"], r["state"]) for r in d.ledger.deliveries("test-room")] == [("t24:0", "sent"), ("t24:1", "failed"), ("t24:2", "failed")]
    run(d._finish("test-room", "not answered", ["5"], dmod.FAILED, kind="notice", card="the owed card", key="t24", instead=True))
    assert [m.content.split()[0] for m in ch.sent] == ["word", "the"] and len(ch.nonces) == 4


def test_a_definitive_http_error_still_fails_at_once(dc):
    """Discord's own answer (an HTTPException: it said no, nothing was lost) is not asked again: one attempt, the row failed
    with Discord's words, the error raised as it came; the card goes as on any failed delivery."""
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    run(d._open("test-room", "working on it", "turn"))
    ch.fail = [discord.Forbidden(NS(status=403, reason="Forbidden"), {"code": 50013, "message": "Missing Permissions"})]
    with pytest.raises(discord.Forbidden):
        run(d._finish("test-room", "the answer", ["5"], DONE, key="t23"))
    [card], [row] = ch.sent, d.ledger.deliveries("test-room")
    assert ch.nonces == [None, dmod.nonce_for("t23:0")]
    assert (row["state"], row["attempts"]) == ("failed", 1) and "Missing Permissions" in row["error"]
    assert card.deleted and d.ledger.cards_open("test-room") == [] and ch.reactions == []


def test_open_messages_run_again_once_then_give_up_visibly(dc):
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    for mid, state, attempts in (("1", "received", 0), ("2", "running", 1), ("3", "running", 2)):
        d.ledger.inbound_add(mid, "test-room", str(ROOM_CH), "owner", 5, audience=OWNER_AUDIENCE)
        d.ledger.inbound_set(mid, state=state, attempts=attempts)
        ch.old[int(mid)] = Msg(ch, int(mid), f"message {mid}")
    run(d.recover(ROOM_CH, room))
    assert [(m.id, m.text) for m in room.got] == [("1", "message 1"), ("2", "message 2\n[redelivered after a restart]")]
    assert d.ledger.inbound_get("3")["state"] == "abandoned" and "not answered" in ch.sent[0].content


def test_a_message_sent_during_the_outage_is_run(dc):
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    d.ledger.inbound_add("1", "test-room", str(ROOM_CH), "owner", 5, audience=OWNER_AUDIENCE)
    d.ledger.inbound_set("1", state="answered")
    ch.past = [Msg(ch, 2, "sent while down")]
    run(d.recover(ROOM_CH, room))
    assert [(m.id, m.text) for m in room.got] == [("2", "sent while down")]


def test_a_message_sent_during_the_outage_is_filed_once_before_it_runs(tmp_path):
    """recover's history read files each message as on_message does, then takes it: one line however often it is
    read (filed live before a crash, then read again by two restarts); from a watched channel, the owner's only."""
    from datetime import datetime, timezone

    from yerk_ai.memory import MARK, DailyLog
    log = DailyLog(tmp_path / "daily", timezone.utc)
    client = Client()
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path,
                       capture=log.capture)
    room = Room(tmp_path)
    d.add_room(ROOM_CH, room, watch=OTHER_CH)
    own, watched = client.chans[ROOM_CH], client.chans[OTHER_CH]
    for ch, mid in ((own, "1"), (watched, "2")):                       # the last message each channel ledgered
        d.ledger.inbound_add(mid, "test-room", str(ch.id), "owner", 5, audience=OWNER_AUDIENCE)
        d.ledger.inbound_set(mid, state="answered")
    own.past = [Msg(own, 10, "the owner, while it was down"), Msg(own, 11, "someone else", author=12345)]
    watched.past = [Msg(watched, 20, "the owner, in the watched channel"),
                    Msg(watched, 21, "the other side's answer", author=12345)]
    for m in own.past + watched.past:
        m.created_at = datetime(2026, 10, 19, 12, 0, tzinfo=timezone.utc)
    d.file("test-room", own.past[0])                                  # filed live, then a crash before its ledger row
    for _ in range(2):                                                 # two restarts read the same history
        for cid in (ROOM_CH, OTHER_CH):
            run(d.recover(cid, room))
        for mid in ("10", "20"):
            d.ledger.inbound_set(mid, state="answered")
    text = "".join(p.read_text() for p in (tmp_path / "daily").glob("*.md"))
    assert MARK.findall(text) == ["10", "11", "20"] and "the other side's answer" not in text
    sent = words.SENT_THERE.format(who=words.OTHER_ASSISTANT, channel=OTHER_CH, quiet=words.NO_REPLY)   # read there: marked
    assert [(m.id, m.text) for m in room.got] == [("10", "the owner, while it was down"),
                                                  ("20", f"{sent}\nthe owner, in the watched channel")]


def test_a_busy_watched_channel_never_pushes_the_owners_missed_messages_past_the_cap(tmp_path):
    """After a restart the history read is capped on the owner's missed messages, 50, not on every message: in a
    watched channel where the other side answered 60 times after the last message the room ledgered, the owner's 50
    that follow are still filed and run, in order, and a 51st is not (the cap still holds)."""
    from datetime import datetime, timezone

    from yerk_ai.memory import MARK, DailyLog
    log = DailyLog(tmp_path / "daily", timezone.utc)
    client = Client()
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path,
                       capture=log.capture)
    room = Room(tmp_path)
    d.add_room(ROOM_CH, room, watch=OTHER_CH)
    watched = client.chans[OTHER_CH]
    d.ledger.inbound_add("1", "test-room", str(OTHER_CH), "owner", 5)   # the last message it ledgered there
    d.ledger.inbound_set("1", state="answered")
    watched.past = ([Msg(watched, 100 + i, f"the other side's answer {i}", author=12345) for i in range(60)]
                    + [Msg(watched, 200 + i, f"the owner's message {i}") for i in range(51)])
    for m in watched.past:
        m.created_at = datetime(2026, 10, 19, 12, 0, tzinfo=timezone.utc)
    run(d.recover(OTHER_CH, room))
    assert [m.id for m in room.got] == [str(200 + i) for i in range(50)]
    text = "".join(p.read_text() for p in (tmp_path / "daily").glob("*.md"))
    assert MARK.findall(text) == [str(200 + i) for i in range(50)]


def test_a_channel_it_cannot_read_never_stops_the_other_rooms_recovery(tmp_path, caplog):
    """on_ready with the first room's channel answering 403 (the bot cannot see it): that room is passed over with
    one line naming it and its channel, the next room still runs what was sent while it was down, and the steps
    after recovery (the workers' and the jobs' reattach) still run."""
    client = Client()
    del client.chans[ROOM_CH]                                          # not in the cache, so fetched: Discord says 403

    async def fetch_channel(cid):
        raise discord.Forbidden(NS(status=403, reason="Forbidden"), {"code": 50001, "message": "Missing Access"})
    client.fetch_channel = fetch_channel
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path)
    first, second = Room(tmp_path), Room(tmp_path)
    second.name = "second-room"
    d.add_room(ROOM_CH, first)
    d.add_room(OTHER_CH, second)
    d.ledger.inbound_add("1", "second-room", str(OTHER_CH), "owner", 5)
    d.ledger.inbound_set("1", state="answered")
    client.chans[OTHER_CH].past = [Msg(client.chans[OTHER_CH], 2, "sent while down")]
    ran = []

    async def reattach():
        ran.append("reattach")
    d.after_recover.append(reattach)
    with caplog.at_level("WARNING", logger="yerk.discord"):
        run(d.on_ready())
    assert [(m.id, m.text) for m in second.got] == [("2", "sent while down")] and ran == ["reattach"]
    assert [r.getMessage() for r in caplog.records] == [f"room test-room: channel {ROOM_CH} not recovered after the "
                                                        "restart: Forbidden: 403 Forbidden (error code: 50001): Missing Access"]


def test_a_network_error_in_one_channels_recovery_never_stops_the_other_rooms(tmp_path, caplog):
    """Cold read 33 W1: discord.py 2.6.4 re-raises an OSError unwrapped (only a connection reset is retried), and a
    sqlite error or a bad ledger id is no HTTPException either, so the per-channel guard takes any Exception: the
    next room still runs what was sent while it was down, and the steps after recovery still run."""
    client = Client()
    del client.chans[ROOM_CH]

    async def fetch_channel(cid):
        raise OSError(101, "Network is unreachable")
    client.fetch_channel = fetch_channel
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path)
    first, second = Room(tmp_path), Room(tmp_path)
    second.name = "second-room"
    d.add_room(ROOM_CH, first)
    d.add_room(OTHER_CH, second)
    d.ledger.inbound_add("1", "second-room", str(OTHER_CH), "owner", 5)
    d.ledger.inbound_set("1", state="answered")
    client.chans[OTHER_CH].past = [Msg(client.chans[OTHER_CH], 2, "sent while down")]
    ran = []

    async def reattach():
        ran.append("reattach")
    d.after_recover.append(reattach)
    with caplog.at_level("WARNING", logger="yerk.discord"):
        run(d.on_ready())
    assert [(g.id, g.text) for g in second.got] == [("2", "sent while down")] and ran == ["reattach"]
    assert [r.getMessage() for r in caplog.records] == [f"room test-room: channel {ROOM_CH} not recovered after the "
                                                        "restart: OSError: [Errno 101] Network is unreachable"]


def opened(d, ch, *mids, attempts=0):
    """Messages a restart left open in `ch`, each readable there; sent by a made-up person, in made-up words."""
    for mid in mids:
        d.ledger.inbound_add(str(mid), "test-room", str(ch.id), "Pat Placeholder", 5, audience=OWNER_AUDIENCE)
        d.ledger.inbound_set(str(mid), state="received", attempts=attempts)
        ch.old[mid] = Msg(ch, mid, f"the words of message {mid}")


def flaky(ch, mid, *errors):
    """Reading message `mid` in `ch` raises `errors` in turn, then reads it as before."""
    read, left = ch.fetch_message, list(errors)

    async def fetch_message(m):
        if m == mid and left:
            raise left.pop(0)
        return await read(m)
    ch.fetch_message = fetch_message


def unsaid(caplog):
    """No log line holds a message's words or its sender's name."""
    return not any("the words of" in r.getMessage() or "Placeholder" in r.getMessage() for r in caplog.records)


def test_a_message_whose_read_fails_once_is_tried_again_after_the_catch_up_with_nothing_said(dc, caplog):
    """One open message's read back hits a dropped connection. The next one is still handed over and the
    catch-up still runs; the failed one is then tried once more and handed over, unmarked, with no notice."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1, 2)
    flaky(ch, 1, aiohttp.ServerDisconnectedError())
    ch.past = [Msg(ch, 9, "sent while down")]
    with caplog.at_level("DEBUG"):
        run(d.recover(ROOM_CH, room))
    assert [(m.id, m.text) for m in room.got] == [("2", "the words of message 2"), ("9", "sent while down"),
                                                  ("1", "the words of message 1")]
    assert ch.sent == [] and d.ledger.deliveries("test-room") == [] and d.ledger.inbound_get("1")["note"] is None
    assert [r.getMessage() for r in caplog.records if r.levelname == "WARNING"] == [
        f"room test-room: message 1 in channel {ROOM_CH} not recovered, tried again after the catch-up: "
        "ServerDisconnectedError: Server disconnected"]
    assert unsaid(caplog)


def test_a_message_whose_read_fails_twice_is_said_in_the_room_for_it_then_ended(dc, caplog):
    """A 503, then a timeout. One notice for that message, then it is ended with the type in its note; the others
    are handed over and the catch-up runs."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1, 2)
    flaky(ch, 1, discord.DiscordServerError(NS(status=503, reason="Service Unavailable"), "upstream"), asyncio.TimeoutError())
    ch.past = [Msg(ch, 9, "sent while down")]
    with caplog.at_level("DEBUG"):
        run(d.recover(ROOM_CH, room))
    assert [(m.id, m.text) for m in room.got] == [("2", "the words of message 2"), ("9", "sent while down")]
    assert [m.content for m in ch.sent] == [f"{words.NOT_DONE} {words.NOT_READ_BACK}"]
    assert [(r["kind"], r["inbound"], r["state"]) for r in d.ledger.deliveries("test-room")] == [("notice", "1", "sent")]
    row = d.ledger.inbound_get("1")
    assert (row["state"], row["note"]) == ("abandoned", "not read back after a restart (TimeoutError)")
    assert [r.getMessage() for r in caplog.records if r.levelname == "WARNING"][-1] == (
        f"room test-room: message 1 in channel {ROOM_CH} not read back after the restart, said in the room and ended: TimeoutError")
    assert unsaid(caplog)
    for mid in ("2", "9"):                                             # answered by the room
        d.ledger.inbound_set(mid, state="answered")
    run(d.recover(ROOM_CH, room))                                      # ended: the next start says nothing more
    assert len(ch.sent) == 1 and len(room.got) == 2


def test_a_message_whose_notice_cannot_be_posted_stays_open_for_the_next_start(dc, caplog):
    """Read twice in vain and Discord refusing the notice too: nothing is ended unsaid. The message stays open as it
    was, and the next start reads it back and hands it over."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1)
    flaky(ch, 1, OSError(104, "Connection reset by peer"), OSError(104, "Connection reset by peer"))
    ch.fail = [discord.HTTPException(NS(status=500, reason="Internal Server Error"), "down")]
    with caplog.at_level("DEBUG"):
        run(d.recover(ROOM_CH, room))
    row = d.ledger.inbound_get("1")
    assert (row["state"], row["note"], row["attempts"]) == ("received", None, 0) and ch.sent == [] and room.got == []
    assert [r.getMessage() for r in caplog.records if r.levelname == "WARNING"][-1].startswith(
        f"room test-room: message 1 in channel {ROOM_CH} left open for the next start, its notice not posted: HTTPException: ")
    assert unsaid(caplog)
    run(d.recover(ROOM_CH, room))                                      # the next start
    assert [(m.id, m.text) for m in room.got] == [("1", "the words of message 1")] and ch.sent == []


def test_a_timeout_with_no_text_is_named_by_its_type_in_the_warning(tmp_path, caplog):
    """The warning on a channel not recovered once ended at its colon, a timeout's text being empty."""
    client = Client()
    del client.chans[ROOM_CH]

    async def fetch_channel(cid):
        raise asyncio.TimeoutError()
    client.fetch_channel = fetch_channel
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path)
    d.add_room(ROOM_CH, Room(tmp_path))
    with caplog.at_level("WARNING", logger="yerk.discord"):
        run(d.on_ready())
    assert caplog.messages == [f"room test-room: channel {ROOM_CH} not recovered after the restart: TimeoutError"]


def test_a_fault_of_staging_that_stage_does_not_catch_takes_the_failed_reads_road(dc, caplog):
    """A file Discord refuses, and one whose download is cut off, are stage's to say; what stage does not catch is the
    message's step that fails: tried again after the catch-up, then said and ended. The next message is handed over."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1, 2)

    class Odd(Attachment):
        async def save(self, dest):
            raise RuntimeError("no fault stage knows")
    ch.old[1].attachments = [Odd("photo.png")]
    with caplog.at_level("DEBUG"):
        run(d.recover(ROOM_CH, room))
    assert [m.id for m in room.got] == ["2"] and [m.content for m in ch.sent] == [f"{words.NOT_DONE} {words.NOT_READ_BACK}"]
    row = d.ledger.inbound_get("1")
    assert (row["state"], row["note"]) == ("abandoned", "not read back after a restart (RuntimeError)")
    assert unsaid(caplog)


def test_a_save_cut_off_at_a_restart_is_a_missing_file_and_the_message_is_handed_over(dc, caplog):
    """The restart's road through the same staging: a payload cut short on both fetches was the message's end (said as not
    read back). It is a missing file with its own notice, and the message is handed to the room with the next one."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1, 2)
    ch.old[1].attachments = [cut := Cut("photo.png", cuts=9)]
    with caplog.at_level("DEBUG"):
        run(d.recover(ROOM_CH, room))
    assert [m.id for m in room.got] == ["1", "2"] and cut.tries == 2 and [f["ok"] for f in room.got[0].files] == [False]
    assert [m.content for m in ch.sent] == [f"{words.NOT_DONE} {words.NOT_FETCHED.format(name='photo.png')}"]
    row = d.ledger.inbound_get("1")
    assert (row["state"], row["note"]) == ("received", None) and unsaid(caplog)


def test_old_cards_and_a_redelivery_that_fail_never_stop_the_messages_or_the_catch_up(dc, caplog, monkeypatch):
    """The card clean-up and the redelivery before the messages each fail: one line each, the messages are still
    walked and the catch-up still runs."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1)
    ch.past = [Msg(ch, 9, "sent while down")]

    def cards_open(room):
        raise ValueError("bad card row")

    async def redeliver(ch, room):
        raise aiohttp.ClientConnectionError()
    monkeypatch.setattr(d.ledger, "cards_open", cards_open)
    monkeypatch.setattr(d, "redeliver", redeliver)
    with caplog.at_level("WARNING", logger="yerk.discord"):
        run(d.recover(ROOM_CH, room))
    assert [(m.id, m.text) for m in room.got] == [("1", "the words of message 1"), ("9", "sent while down")]
    assert caplog.messages == [f"room test-room: channel {ROOM_CH}: old cards not removed after the restart: ValueError: bad card row",
                               f"room test-room: channel {ROOM_CH}: replies a crash left not redelivered: ClientConnectionError"]


def test_a_catch_up_that_fails_still_lets_the_second_tries_run_then_reaches_the_caller(dc, monkeypatch):
    """The catch-up's failure is on_ready's to say, as before, once the messages it left are tried again."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1)
    flaky(ch, 1, aiohttp.ServerDisconnectedError())

    async def catch_up(cid, room):
        raise discord.Forbidden(NS(status=403, reason="Forbidden"), {"code": 50001, "message": "Missing Access"})
    monkeypatch.setattr(d, "catch_up", catch_up)
    with pytest.raises(discord.Forbidden):
        run(d.recover(ROOM_CH, room))
    assert [m.id for m in room.got] == ["1"] and ch.sent == []


def test_a_message_ended_between_its_two_tries_is_left_as_it_was(dc, monkeypatch):
    """The second try reads the message's row again: one ended meanwhile (here while the catch-up ran) is neither
    handed over nor said nor ended a second time."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1)
    flaky(ch, 1, aiohttp.ServerDisconnectedError())
    caught = d.catch_up

    async def catch_up(cid, room):
        d.ledger.inbound_set("1", state="ignored", note="deleted by its sender before it ran")
        await caught(cid, room)
    monkeypatch.setattr(d, "catch_up", catch_up)
    run(d.recover(ROOM_CH, room))
    assert room.got == [] and ch.sent == [] and d.ledger.inbound_get("1")["note"] == "deleted by its sender before it ran"


def test_a_deleted_message_and_one_run_twice_end_as_they_always_have(dc):
    """Pinned: a message deleted is ended unsaid at its first read, never tried again; one run twice already is ended
    with the two-attempt notice. Neither has the new notice."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1)
    opened(d, ch, 2, attempts=2)
    gone = discord.NotFound(NS(status=404, reason="Not Found"), {"code": 10008, "message": "Unknown Message"})
    flaky(ch, 1, gone, gone)
    run(d.recover(ROOM_CH, room))
    assert [(r["state"], r["note"]) for r in map(d.ledger.inbound_get, ("1", "2"))] == [
        ("abandoned", "message deleted"), ("abandoned", "redelivered once already")]
    assert [m.content for m in ch.sent] == [f"{words.NOT_DONE} {words.NOT_RUN_AGAIN}"] and room.got == []


def test_a_failed_read_is_no_attempt_and_the_restart_mark_follows_attempts_only(dc):
    """attempts counts the turns a message started: a read that failed raises it nowhere. On its second try a message
    with none on record goes unmarked, and one with an attempt already carries the mark as always."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1)
    opened(d, ch, 2, attempts=1)
    for mid in (1, 2):
        flaky(ch, mid, aiohttp.ServerDisconnectedError())
    run(d.recover(ROOM_CH, room))
    assert [(m.id, m.text, m.attempt) for m in room.got] == [
        ("1", "the words of message 1", 0), ("2", "the words of message 2\n[redelivered after a restart]", 1)]
    assert [d.ledger.inbound_get(mid)["attempts"] for mid in ("1", "2")] == [0, 1]


def test_a_cancellation_inside_a_messages_step_ends_the_recovery(dc):
    """Only Exception is caught: the start's own cancel still ends the recovery, nothing tried again, nothing said."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    opened(d, ch, 1, 2)
    flaky(ch, 1, asyncio.CancelledError())
    ch.past = [Msg(ch, 9, "sent while down")]
    with pytest.raises(asyncio.CancelledError):
        run(d.recover(ROOM_CH, room))
    assert room.got == [] and ch.sent == [] and [r["message_id"] for r in d.ledger.inbound_open("test-room")] == ["1", "2"]


def test_files_take_one_path_checked_with_the_id_recorded(dc, tmp_path, monkeypatch):
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    monkeypatch.setattr(dmod, "BOT_UPLOAD", 100)                      # a room that takes 100 bytes
    small, big, exe = tmp_path / "a.txt", tmp_path / "b.txt", tmp_path / "c.exe"
    small.write_text("x" * 10)
    big.write_text("x" * 500)
    exe.write_text("MZ")
    ids = run(d.send_file("test-room", small, "caption", key="t5-s1"))
    assert ids == [str(ch.sent[0].id)]
    row = d.ledger.deliveries("test-room", "sent")[0]
    assert (row["key"], row["kind"], row["file"], row["message_id"], row["size"]) == ("t5-s1:0", "file", "a.txt", ids[0], 10)
    assert len(list((tmp_path / "rooms" / "test-room" / "outbox").glob("*-t5-s1-a.txt"))) == 1   # sent from a snapshot
    for path, why in ((big, "it is 500 bytes and this room takes 100 bytes"), (exe, "this room does not take .exe files"),
                      (tmp_path / "gone.txt", "there is no such file")):
        with pytest.raises(ValueError, match=why):
            run(d.send_file("test-room", path))
        assert ch.sent[-1].content == f"{words.NOT_DONE} not sent: {path.name}\n{why}"
    failed = [r for r in d.ledger.deliveries("test-room", "failed") if r["kind"] == "file"]
    assert sorted(r["file"] for r in failed) == ["b.txt", "c.exe", "gone.txt"]


def test_attachments_are_staged_and_a_missing_one_is_said_out_loud(dc):
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    files = [Attachment("photo one.png", b"\x89PNG" + b"0" * 20, "image/png"), Attachment("bad.pdf", fail=True)]
    run(d.on_message(Msg(ch, 5, "look", attachments=files)))
    [got] = room.got
    staged = room.tmp / "inbox" / "5" / "photo one.png"
    assert staged.read_bytes().startswith(b"\x89PNG") and f"saved at {staged}" in got.text
    assert "bad.pdf: could not be fetched (OSError: cdn said no)" in got.text
    assert [f["ok"] for f in got.files] == [True, False] and got.files[0]["type"] == "image/png"
    rows = d.ledger._select("SELECT * FROM attachments WHERE message_id = ? ORDER BY id", ("5",))
    assert [(r["name"], r["state"], r["size"]) for r in rows] == [("photo one.png", "staged", 24), ("bad.pdf", "missing", 1)]
    assert ch.sent[0].content == f"{words.NOT_DONE} could not fetch bad.pdf\nsend it again"


@pytest.mark.parametrize("error", [aiohttp.ClientPayloadError("Response payload is not completed"), asyncio.TimeoutError(),
                                   aiohttp.ServerDisconnectedError()])
def test_a_download_cut_off_once_is_fetched_once_more_and_nothing_is_said(dc, error):
    """The live shape: five pictures in one message, the third's payload ended short after 30 s. That error is no
    HTTPException and no OSError, so it left stage, take and on_message: no turn, no notice, the row left `received`. A
    download cut off or timed out is fetched once more; landing then, the message runs with every file and no notice."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    files = [Attachment("one.png", b"1" * 10), Attachment("two.png", b"2" * 20), Cut("three.png", b"3" * 30, error=error),
             Attachment("four.png", b"4" * 40), Attachment("five.png", b"5" * 50)]
    run(d.on_message(Msg(ch, 5, "look", attachments=files)))
    [got] = room.got
    assert [f["ok"] for f in got.files] == [True] * 5 and files[2].tries == 2 and ch.sent == []
    assert (room.tmp / "inbox" / "5" / "three.png").read_bytes() == b"3" * 30
    rows = d.ledger._select("SELECT * FROM attachments WHERE message_id = ? ORDER BY id", ("5",))
    assert [(r["name"], r["state"]) for r in rows] == [(f"{n}.png", "staged") for n in ("one", "two", "three", "four", "five")]


def test_a_download_cut_off_twice_is_a_missing_file_and_the_message_still_runs(dc):
    """Cut off on the second fetch too: a missing file like any other, with its ledger row and its notice, and the message
    runs with the files that did land. Fetched twice, never a third time."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    files = [Attachment("one.png", b"1" * 10), Cut("three.png", b"3" * 30, cuts=9), Attachment("five.png", b"5" * 50)]
    run(d.on_message(Msg(ch, 5, "look", attachments=files)))
    [got] = room.got
    assert [f["ok"] for f in got.files] == [True, False, True] and files[1].tries == 2
    assert "three.png: could not be fetched (ClientPayloadError: Response payload is not completed)" in got.text
    assert f"saved at {room.tmp / 'inbox' / '5' / 'five.png'}" in got.text
    rows = d.ledger._select("SELECT * FROM attachments WHERE message_id = ? ORDER BY id", ("5",))
    assert [(r["name"], r["state"]) for r in rows] == [("one.png", "staged"), ("three.png", "missing"), ("five.png", "staged")]
    assert [m.content for m in ch.sent] == [f"{words.NOT_DONE} {words.NOT_FETCHED.format(name='three.png')}"]


@pytest.mark.parametrize("error", [discord.NotFound(NS(status=404, reason="Not Found"), "asset not found"),
                                   OSError(28, "No space left on device")])
def test_a_file_discord_refuses_or_the_disk_cannot_take_is_not_fetched_again(dc, error):
    """Only a download cut off or timed out is fetched once more. Discord's own answer is not asked again, and a disk that
    cannot take the file is not handed it twice: a missing file at once, as before."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    files = [Cut("bad.pdf", cuts=9, error=error), Attachment("one.png", b"1" * 10)]
    run(d.on_message(Msg(ch, 5, "look", attachments=files)))
    [got] = room.got
    assert [f["ok"] for f in got.files] == [False, True] and files[0].tries == 1
    assert [m.content for m in ch.sent] == [f"{words.NOT_DONE} {words.NOT_FETCHED.format(name='bad.pdf')}"]


def test_a_fault_of_the_staging_itself_never_loses_the_message(dc, caplog, monkeypatch):
    """stage raising what is no file's fault to say (here the ledger refusing the file's row): the message still runs, each
    file named as not fetched with why, one log line carries the fault's class, and the next message is not held."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]

    def attachment(**row):
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(d.ledger, "attachment", attachment)
    with caplog.at_level("WARNING", logger="yerk.discord"):
        run(d.on_message(Msg(ch, 5, "the words of message 5", attachments=[Attachment("photo.png", b"p" * 12)])))
        run(d.on_message(Msg(ch, 6, "after it")))
    assert [m.id for m in room.got] == ["5", "6"] and [f["ok"] for f in room.got[0].files] == [False] and ch.sent == []
    assert "photo.png: could not be fetched (OperationalError: database or disk is full)" in room.got[0].text
    assert caplog.messages == ["room test-room: the files of message 5 not staged, it runs without them: "
                               "OperationalError: database or disk is full"] and unsaid(caplog)


def test_a_reaction_that_dies_on_the_connection_never_holds_the_message(dc, caplog, monkeypatch):
    """The "heard you" reaction is a signal. Its post dying on the connection is no HTTPException, so it left _react, take
    and on_message with the message unrun and nothing said. The message runs, with one log line."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]

    async def add_reaction(self, e):
        raise aiohttp.ServerDisconnectedError()
    monkeypatch.setattr(Partial, "add_reaction", add_reaction)
    with caplog.at_level("WARNING", logger="yerk.discord"):
        run(d.on_message(Msg(ch, 5, "the words of message 5")))
    assert [m.id for m in room.got] == ["5"] and ch.sent == [] and ch.reactions == []
    assert caplog.messages == ["reaction on 5 failed: ServerDisconnectedError: Server disconnected"] and unsaid(caplog)


DROPS = [aiohttp.ServerDisconnectedError(), asyncio.TimeoutError(), OSError(101, "Network is unreachable")]


def cut(thing, name, error, times=99):
    """`thing`'s method `name` dies on the connection the next `times` calls, then does what it did."""
    was, left = getattr(thing, name), [times]

    async def call(*a, **k):
        if left[0] > 0:
            left[0] -= 1
            raise error
        return await was(*a, **k)
    setattr(thing, name, call)


@pytest.mark.parametrize("drop", DROPS, ids=lambda e: type(e).__name__)
def test_a_reply_that_is_in_the_room_stands_whatever_dies_on_the_connection_after_it(dc, monkeypatch, drop):
    """The reply was posted; then its working card's delete, or its done mark, hit a dropped connection, no HTTPException: it left
    _finish, the room called the turn crashed, and "the harness failed" stood under an answer the person could read."""
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    run(d._open("test-room", "working on it", "turn"))
    cut(d.cards["test-room"], "delete", drop)

    async def add_reaction(self, e):
        raise drop
    monkeypatch.setattr(Partial, "add_reaction", add_reaction)
    ids = run(d._finish("test-room", "the answer", ["5"], DONE, key="t30"))
    assert ids == [str(ch.sent[-1].id)] and ch.sent[-1].content == "the answer"
    assert [(r["state"], r["message_id"]) for r in d.ledger.deliveries("test-room")] == [("sent", ids[0])]
    assert [c["message_id"] for c in d.ledger.cards_open("test-room")] == [str(ch.sent[0].id)]    # its card stands: the next start takes it


def test_a_silent_turns_card_lost_on_the_connection_is_still_heard_of(dc):
    """The near miss: a card that was to be the post itself, with nothing else in the room. That one is the turn's to hear of."""
    d, client, _ = dc
    run(d._open("test-room", "working on it", "turn"))
    cut(d.cards["test-room"], "edit", aiohttp.ServerDisconnectedError())
    with pytest.raises(aiohttp.ServerDisconnectedError):
        run(d._finish("test-room", "", ["5"], DONE, kind="silent", card="nothing to add", key="t31", instead=True))


@pytest.mark.parametrize("drop", DROPS, ids=lambda e: type(e).__name__)
def test_a_file_whose_post_dies_on_the_connection_goes_once_more_under_its_nonce_then_is_said(dc, tmp_path, drop):
    """It raised past send_file with the row left pending and the room told nothing. Now as a reply's: once more under the same nonce,
    which Discord answers with the message it took; dead twice, the notice every other miss has."""
    d, client, _ = dc
    ch, f = client.chans[ROOM_CH], tmp_path / "rooms" / "test-room" / "work" / "report.pdf"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"%PDF-1.4 drill")
    ch.fail = [drop]
    assert run(d.send_file("test-room", f, "the report", key="t32-s1")) == [str(ch.sent[0].id)]
    assert len(ch.sent) == 1 and ch.nonces == [dmod.nonce_for("t32-s1:0")] * 2
    ch.fail = [drop, drop]
    with pytest.raises(ValueError, match="report.pdf did not go out"):
        run(d.send_file("test-room", f, "the report", key="t33-s1"))
    assert [r["state"] for r in d.ledger.deliveries("test-room") if r["key"] == "t33-s1:0"] == ["failed"]
    assert ch.sent[-1].content.startswith(words.NOT_DONE) and "report.pdf" in ch.sent[-1].content


def test_an_old_card_a_dropped_connection_keeps_never_holds_the_others(dc, monkeypatch, caplog):
    """After a restart the old process's cards go. One whose delete died on the connection ended the sweep, so the rest stood at "working
    on it"; it alone stays, its row open for the next start."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    for mid in ("901", "902"):
        d.ledger.card_open(mid, "test-room", "turn")
    was = Partial.delete

    async def delete(self):
        if self.mid == 901:
            raise aiohttp.ServerDisconnectedError()
        await was(self)
    monkeypatch.setattr(Partial, "delete", delete)
    with caplog.at_level("WARNING", logger="yerk.discord"):
        run(d.recover(ROOM_CH, room))
    assert ch.deleted == [902] and [c["message_id"] for c in d.ledger.cards_open("test-room")] == ["901"]
    assert caplog.messages == ["room test-room: old card 901 not removed after the restart: ServerDisconnectedError: Server disconnected"]


def test_a_message_whose_handing_over_raises_is_said_in_the_room_and_ended(dc, caplog):
    """Anything raised past the files (here the room's own submit): said under the message and ended, as a restart's
    failed read is, and the next message is not held behind it. Its notice refused too: it stays open as it was for the
    next start, never ended unsaid."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    handed = room.submit

    def submit(m):
        if m.id != "6":
            raise RuntimeError("can't start new thread")
        return handed(m)
    room.submit = submit
    with caplog.at_level("WARNING", logger="yerk.discord"):
        run(d.on_message(Msg(ch, 5, "the words of message 5")))
        run(d.on_message(Msg(ch, 6, "after it")))
    assert [m.id for m in room.got] == ["6"] and [m.content for m in ch.sent] == [f"{words.NOT_DONE} {words.NOT_TAKEN}"]
    assert [(r["kind"], r["inbound"], r["state"]) for r in d.ledger.deliveries("test-room")] == [("notice", "5", "sent")]
    row = d.ledger.inbound_get("5")
    assert (row["state"], row["note"]) == ("abandoned", "not taken (RuntimeError)")
    assert caplog.messages == ["room test-room: message 5 not taken: RuntimeError: can't start new thread"] and unsaid(caplog)
    ch.fail = [discord.HTTPException(NS(status=500, reason="Internal Server Error"), "down")]
    run(d.on_message(Msg(ch, 7, "the words of message 7")))
    row = d.ledger.inbound_get("7")
    assert (row["state"], row["note"]) == ("received", None) and len(ch.sent) == 1 and [m.id for m in room.got] == ["6"]
    assert d.order == {}                                               # the room's order chain is let go either way


@pytest.mark.parametrize("at", ["the reaction", "the download"])
def test_a_take_cancelled_part_way_says_nothing_and_stays_open(dc, monkeypatch, at):
    """The daemon stopping while a message is taken (its reaction posting, a file coming down) cancels the take, and no
    guard of take's reads that as a fault: nothing is posted, the row stays open for the next start to hand over, and
    the room's order chain is let go."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]

    class Slow(Attachment):
        async def save(self, dest):
            await asyncio.sleep(30)

    async def add_reaction(self, e):
        await asyncio.sleep(30)
    if at == "the reaction":
        monkeypatch.setattr(Partial, "add_reaction", add_reaction)

    async def stopped():
        taking = asyncio.ensure_future(d.on_message(Msg(ch, 5, "the words of message 5", attachments=[Slow("photo.png")])))
        await asyncio.sleep(0.05)
        taking.cancel()
        with pytest.raises(asyncio.CancelledError):
            await taking
    run(stopped())
    row = d.ledger.inbound_get("5")
    assert (row["state"], row["note"]) == ("received", None) and room.got == [] and ch.sent == [] and d.order == {}


def test_a_days_log_that_raises_never_loses_the_message(tmp_path, caplog):
    """The day's log is a record: its write raising what is no OSError left on_message before the message was taken, with
    no ledger row. The message is taken and runs, with one log line."""
    client = Client()

    def capture(room, mid, role, text, files, when=None, edited=False, who=""):
        raise ValueError("surrogates not allowed")
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path, capture=capture)
    room = Room(tmp_path)
    d.add_room(ROOM_CH, room)
    with caplog.at_level("WARNING", logger="yerk.discord"):
        run(d.on_message(Msg(client.chans[ROOM_CH], 5, "the words of message 5")))
    assert [m.id for m in room.got] == ["5"] and d.ledger.inbound_get("5")["state"] == "received"
    assert caplog.messages == ["room test-room: message 5 not filed in the day's log: ValueError: surrogates not allowed"]
    assert unsaid(caplog)


def test_two_attachments_with_one_name_in_one_message_are_both_staged(dc):
    """The live shape: two pasted screenshots in one message, both named image.png by
    Discord (one webp, one png); the second was staged over the first in inbox/<message>/ and the room read one. The
    second takes a numbered name, the message names both, and the ledger has both paths."""
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    files = [Attachment("image.png", b"\x89PNG" + b"1" * 20, "image/png"), Attachment("image.png", b"RIFF" + b"2" * 30, "image/webp")]
    run(d.on_message(Msg(ch, 6, "two shots", attachments=files)))
    [got] = room.got
    first, second = room.tmp / "inbox" / "6" / "image.png", room.tmp / "inbox" / "6" / "1-image.png"
    assert first.read_bytes().startswith(b"\x89PNG") and second.read_bytes().startswith(b"RIFF")
    assert [f["path"] for f in got.files] == [str(first), str(second)] and f"saved at {second}" in got.text
    rows = d.ledger._select("SELECT * FROM attachments WHERE message_id = ? ORDER BY id", ("6",))
    assert [(r["name"], r["path"]) for r in rows] == [("image.png", str(first)), ("image.png", str(second))]


def test_two_names_that_stage_as_one_name_are_both_kept(dc):
    """safe_name makes a#.png and a!.png both a_.png: the second is numbered like a repeated name, never staged over it."""
    d, client, room = dc
    files = [Attachment("a#.png", b"1" * 10), Attachment("a!.png", b"2" * 20), Attachment("a#.png", b"3" * 30)]
    run(d.on_message(Msg(client.chans[ROOM_CH], 7, "three", attachments=files)))
    [got] = room.got
    inbox = room.tmp / "inbox" / "7"
    assert [f["path"] for f in got.files] == [str(inbox / "a_.png"), str(inbox / "1-a_.png"), str(inbox / "2-a_.png")]
    assert [(inbox / n).read_bytes()[:1] for n in ("a_.png", "1-a_.png", "2-a_.png")] == [b"1", b"2", b"3"]


def test_a_failed_turn_keeps_its_card_saying_what_was_owed(dc):
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    run(d._open("test-room", "working on it", "turn"))
    ids = run(d._finish("test-room", "No reply", ["5"], dmod.FAILED, kind="notice", card="❌ No reply to \"hi\": auth",
                        key="t6", instead=True))
    card = ch.sent[0]
    assert ids == [str(card.id)] and not card.deleted and card.edits == ["❌ No reply to \"hi\": auth"]
    assert len(ch.sent) == 1 and d.ledger.deliveries("test-room", "sent")[0]["key"] == "t6:0"


def test_a_silent_turn_keeps_its_card_saying_so_posts_nothing_and_is_ledgered_silent(dc):
    """watch-note: a final of exactly NO_REPLY (room.py) comes to the channel as `silent`: nothing is posted, the turn's card is
    kept with the line it is handed, the message gets its done mark, and the part's row is kind silent with the card's id; with
    no card up, that line is the one post (the card the turn never got), never the reply text."""
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    d.loop, line = loop, f"{words.DONE} {words.QUIET}"
    asyncio.run_coroutine_threadsafe(d._open("test-room", "working on it", "turn"), loop).result(5)
    ids = d.silent("test-room", ["5"], line, key="t7")
    card = ch.sent[0]
    assert ids == [str(card.id)] and len(ch.sent) == 1 and card.edits == [line] and not card.deleted
    assert ch.reactions == [(5, "-", ACK), (5, "+", DONE)] and d.ledger.cards_open("test-room") == []
    assert [(r["key"], r["kind"], r["state"], r["message_id"]) for r in d.ledger.deliveries("test-room")] == [
        ("t7:0", "silent", "sent", str(card.id))]
    assert d.silent("test-room", ["6"], line, key="t8") == [str(ch.sent[1].id)] and [m.content for m in ch.sent] == ["working on it", line]
    loop.call_soon_threadsafe(loop.stop)


def on_a_loop(d):
    """`d` on a loop of its own, as the daemon runs it (silent and reply wait on it from a room's thread); returns the
    call that opens a turn's card there."""
    d.loop = asyncio.new_event_loop()
    threading.Thread(target=d.loop.run_forever, daemon=True).start()
    return lambda: asyncio.run_coroutine_threadsafe(d._open("test-room", "working on it", "turn"), d.loop).result(5)


def card_hows(d):
    return {r["message_id"]: r["how"] for r in d.ledger._select("SELECT message_id, how FROM cards", ())}


def test_a_quiet_card_goes_when_the_next_one_stands(dc):
    """quiet-card: two watched messages in a row, each read with nothing to add, leave one quiet line in the room, the
    newest. The one before goes once the new one stands (deleted, its card row closed as superseded); both turns' rows
    stay as they were, kind silent and sent. Its first line is what counts: a quiet card shows its rows under it."""
    d, client, _ = dc
    ch, line, card_up = client.chans[ROOM_CH], f"{words.DONE} {words.QUIET}", on_a_loop(d)
    card_up()
    d.silent("test-room", ["5"], f"{line}\n{words.DONE} filing a note", key="t7")
    [kept] = d.ledger.deliveries("test-room")
    card_up()
    assert d.silent("test-room", ["6"], line, key="t8") == [str(ch.sent[1].id)]
    first, second = ch.sent
    assert ch.deleted == [first.id] and second.edits == [line] and not second.deleted
    assert card_hows(d) == {str(first.id): "superseded by the next quiet card", str(second.id): f"kept: {line}"}
    assert d.ledger.deliveries("test-room")[0] == kept                # the first turn's row, as it was
    assert [(r["key"], r["kind"], r["state"], r["message_id"]) for r in d.ledger.deliveries("test-room")] == [
        ("t7:0", "silent", "sent", str(first.id)), ("t8:0", "silent", "sent", str(second.id))]
    assert ch.reactions[-2:] == [(6, "-", ACK), (6, "+", DONE)]
    d.loop.call_soon_threadsafe(d.loop.stop)


def test_a_quiet_card_stays_once_the_room_said_anything_after_it(dc):
    """quiet-card: a reply between two quiet lines makes the older one history, and so does a card kept to say a turn
    went unanswered (a card-note too, its first line not the quiet one): nothing is deleted but the turn's own card the
    reply replaced, as before."""
    d, client, _ = dc
    ch, line, card_up = client.chans[ROOM_CH], f"{words.DONE} {words.QUIET}", on_a_loop(d)
    card_up()
    d.silent("test-room", ["5"], line, key="t7")
    card_up()
    d.reply("test-room", "an answer", ["6"], key="t8")
    card_up()
    d.silent("test-room", ["7"], line, key="t9")
    quiet, working, answer, last = ch.sent
    assert ch.deleted == [] and working.deleted and answer.content == "an answer" and last.edits == [line]
    card_up()
    d.notice("test-room", "No reply", ["8"], card=f"{words.NOT_DONE} {words.NOT_ANSWERED}", key="t10")
    card_up()
    d.silent("test-room", ["9"], line, key="t11")
    assert ch.deleted == [] and len(ch.sent) == 6 and not quiet.deleted and not last.deleted
    assert card_hows(d)[str(quiet.id)] == card_hows(d)[str(last.id)] == f"kept: {line}"
    d.loop.call_soon_threadsafe(d.loop.stop)


def test_a_quiet_card_from_before_a_restart_goes_when_the_next_one_stands(dc, tmp_path):
    """quiet-card: the line before is read from the ledger, never from memory: a new adapter over the same ledger and
    client (a restart) leaves the closed quiet card standing at its start, then deletes it once its own stands."""
    d, client, room = dc
    ch, line, card_up = client.chans[ROOM_CH], f"{words.DONE} {words.QUIET}", on_a_loop(d)
    card_up()
    d.silent("test-room", ["5"], line, key="t7")
    d.loop.call_soon_threadsafe(d.loop.stop)
    again = DiscordChannel("token", OWNER, [HOOK], d.ledger, client=client, state=tmp_path)
    again.add_room(ROOM_CH, room, people=frozenset({PERSON}))
    run(again.recover(ROOM_CH, room))
    assert ch.deleted == []                                            # a start removes open cards only
    card_up = on_a_loop(again)
    card_up()
    assert again.silent("test-room", ["6"], line, key="t8") == [str(ch.sent[1].id)]
    before, after = ch.sent
    assert ch.deleted == [before.id] and after.edits == [line]
    assert card_hows(d) == {str(before.id): "superseded by the next quiet card", str(after.id): f"kept: {line}"}
    again.loop.call_soon_threadsafe(again.loop.stop)


def test_a_quiet_card_already_gone_still_closes_and_one_that_will_not_go_stays_kept(dc, monkeypatch):
    """quiet-card: the delete answering NotFound (the line was removed first) ends the turn clean and closes the older
    card's row as superseded; any other refusal is a warning, the turn ends clean all the same, and the card that could
    not go keeps its row as kept, since it still stands."""
    d, client, _ = dc
    ch, line, card_up = client.chans[ROOM_CH], f"{words.DONE} {words.QUIET}", on_a_loop(d)
    answers = [discord.NotFound(NS(status=404, reason="Not Found"), {"code": 10008, "message": "Unknown Message"}),
               discord.Forbidden(NS(status=403, reason="Forbidden"), {"code": 50013, "message": "Missing Permissions"})]

    async def refused(self):
        raise answers.pop(0)
    monkeypatch.setattr(Partial, "delete", refused)
    for n in (5, 6, 7):
        card_up()
        assert d.silent("test-room", [str(n)], line, key=f"t{n}") == [str(ch.sent[-1].id)]
        assert ch.reactions[-2:] == [(n, "-", ACK), (n, "+", DONE)]
    first, second, third = ch.sent
    assert answers == [] and card_hows(d) == {str(first.id): "superseded by the next quiet card",
                                              str(second.id): f"kept: {line}", str(third.id): f"kept: {line}"}
    assert [(r["kind"], r["state"]) for r in d.ledger.deliveries("test-room")] == [("silent", "sent")] * 3
    d.loop.call_soon_threadsafe(d.loop.stop)


def plan_file(d, tmp_path, key, name="report.pdf", data=b"%PDF-1.4 drill", inbound="5", snapshot=True):
    """A file send a crash cut short: its row planned and, unless told not to, its outbox snapshot."""
    d.ledger.delivery_plan(f"{key}:0", "test-room", "file", "the report", inbound, file=name, size=len(data),
                           type="application/pdf")
    if snapshot:
        outbox = tmp_path / "rooms" / "test-room" / "outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        (outbox / f"20261017-231500-{key}-{name}").write_bytes(data)


def test_a_file_a_crash_left_unposted_is_sent_once_from_its_snapshot_labelled(dc, tmp_path):
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    plan_file(d, tmp_path, "t7-s1")
    run(d.recover(ROOM_CH, room))
    [m] = ch.sent
    assert m.content == f"{REDELIVERED}\nthe report" and m.attachments[0].filename == "report.pdf"
    assert m.attachments[0].data == b"%PDF-1.4 drill" and m.nonce == "t7-s1:0"     # the snapshot, keyed
    row = d.ledger.deliveries("test-room")[0]
    assert (row["state"], row["message_id"], row["note"]) == ("sent", str(m.id), REDELIVERED)
    run(d.recover(ROOM_CH, room))                                      # a second restart sends nothing
    assert len(ch.sent) == 1


def test_a_file_discord_took_before_the_crash_is_found_by_name_and_size_not_sent_again(dc, tmp_path):
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    plan_file(d, tmp_path, "t8-s1")
    plan_file(d, tmp_path, "t8-s2")                                    # the same file sent twice in one turn
    d.ledger.delivery_plan("t0:0", "test-room", "reply", "older", "4")
    d.ledger.delivery_set("t0:0", state="sent", message_id="776")
    posted = Msg(ch, 777, "the report", author=BOT)
    posted.attachments = [NS(filename="report.pdf", size=len(b"%PDF-1.4 drill"))]
    claimed = Msg(ch, 776, "the report", author=BOT)                   # another delivery's message: not this one
    claimed.attachments = [NS(filename="report.pdf", size=len(b"%PDF-1.4 drill"))]
    ch.past = [claimed, posted]
    run(d.recover(ROOM_CH, room))
    rows = {r["key"]: r for r in d.ledger.deliveries("test-room")}
    assert (rows["t8-s1:0"]["message_id"], rows["t8-s1:0"]["note"]) == ("777", "found in the room after a restart")
    assert [m.content for m in ch.sent] == [f"{REDELIVERED}\nthe report"]         # only the second goes again
    assert rows["t8-s2:0"]["message_id"] == str(ch.sent[0].id)


def test_a_file_whose_snapshot_is_gone_is_said_out_loud(dc, tmp_path):
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    plan_file(d, tmp_path, "t9-s1", snapshot=False)
    run(d.recover(ROOM_CH, room))
    [m] = ch.sent
    assert m.attachments == [] and m.content.startswith(f"{words.NOT_DONE} not resent: report.pdf\n")
    assert "its saved copy is gone" in m.content
    assert d.ledger.deliveries("test-room", "failed")[0]["key"] == "t9-s1:0"


def test_a_message_run_again_is_told_its_file_is_in_the_room_and_the_file_is_not_sent_twice(dc, tmp_path):
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    d.ledger.inbound_add("5", "test-room", str(ROOM_CH), "owner", 5, audience=OWNER_AUDIENCE)
    d.ledger.inbound_set("5", state="running", attempts=1)
    ch.old[5] = Msg(ch, 5, "send me the report")
    plan_file(d, tmp_path, "t10-s1")
    run(d.recover(ROOM_CH, room))
    sent_id = str(ch.sent[0].id)
    [again] = room.got
    assert again.text.endswith(f"[already in the room from before the restart, not to be sent again: "
                               f"file report.pdf (message {sent_id})]")
    src = tmp_path / "report.pdf"
    src.write_bytes(b"%PDF-1.4 drill")
    ids = run(d.send_file("test-room", src, "the report", key="t11-s1", inbound="5"))   # the run again sends it
    assert ids == [sent_id] and len(ch.sent) == 1


def test_the_upload_limit_is_what_the_bot_was_measured_to_send(dc, tmp_path):
    """The source of the number: the live probe of 2026-10-17 (20,971,520 bytes sent through the
    bot, 20,971,521 refused 413 / 40005), not discord.py's boost table (10,485,760 at tier 1)."""
    d, client, _ = dc
    ch = client.chans[ROOM_CH]
    assert dmod.BOT_UPLOAD == 20_971_520
    ch.guild = NS(filesize_limit=discord.Guild._PREMIUM_GUILD_LIMITS[1].filesize)
    assert ch.guild.filesize_limit == 10_485_760 and dmod.upload_limit(ch) == 20_971_520
    assert dmod.upload_limit(NS(guild=NS(filesize_limit=52_428_800))) == 52_428_800     # a tier 2 guild: the table
    over, edge = tmp_path / "over.bin", tmp_path / "edge.bin"
    with open(over, "wb") as f:
        f.truncate(20_971_521)
    with open(edge, "wb") as f:
        f.truncate(20_971_520)
    assert d.file_problem(ch, edge) is None
    assert d.file_problem(ch, over) == "it is 20,971,521 bytes and this room takes 20,971,520 bytes"
    small = tmp_path / "small.txt"
    small.write_text("x")
    ch.refuse = discord.HTTPException(NS(status=413, reason="Payload Too Large"),
                                      {"code": 40005, "message": "Request entity too large"})
    with pytest.raises(ValueError, match="too large"):
        run(d.send_file("test-room", small, key="t12-s1"))
    [notice] = ch.sent
    assert notice.content == f"{words.NOT_DONE} not sent: small.txt\nDiscord said too large (limit 20 MB)"
    assert "413" not in notice.content and "40005" not in notice.content          # the status code is the log's


def test_every_message_in_the_room_is_filed_in_the_days_log_once(tmp_path, monkeypatch):
    from datetime import timezone

    from yerk_ai.memory import DailyLog
    monkeypatch.setattr(dmod, "MIN_EDIT", 0.05)
    log = DailyLog(tmp_path / "memory" / "daily", timezone.utc)
    client = Client()
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path,
                       capture=log.capture)
    room = Room(tmp_path)
    d.add_room(ROOM_CH, room, people=frozenset({PERSON}))
    ch = client.chans[ROOM_CH]
    run(d.on_message(Msg(ch, 31, "a longer line from the owner", name="owner_handle")))
    run(d.on_message(Msg(ch, 32, "", webhook_id=HOOK, attachments=[Attachment("photo.png", b"x" * 1234, "image/png")])))
    run(d.on_message(Msg(ch, 33, "k")))
    run(d.on_message(Msg(ch, 34, "a person who is not the owner", author=12345)))
    run(d.on_message(Msg(ch, 36, "a listed person, named by handle as the owner is", author=PERSON, name="mom_handle")))
    run(d.on_message(Msg(ch, 35, "the bot's own post, filed where it is sent", author=BOT)))
    run(d.on_message(Msg(ch, 31, "a longer line from the owner")))                 # delivered twice
    run(d.send_text("test-room", "a reply from Yerk"))
    text = "".join(p.read_text() for p in (tmp_path / "memory" / "daily").glob("*.md"))
    lines = [x for x in text.splitlines() if x.startswith("- ")]
    assert [x.split(": ", 1)[0].split(" ", 2)[2] for x in lines] == [
        "test-room owner@owner_handle", "test-room test-webhook", "test-room owner", "test-room other",
        "test-room person@mom_handle", "test-room yerk"]
    assert text.count("[m:31]") == 1 and "[m:35]" not in text and [m.id for m in room.got] == ["31", "32", "33", "36"]
    assert "(attachment only) [c:private] [m:32]\n  - attachment: photo.png, image/png, 1,234 bytes" in text
    assert " owner: k [c:private] [m:33]" in text and " yerk: a reply from Yerk [c:private] [m:" in text


def test_a_watched_channel_is_named_from_the_clients_cache(dc):
    """F2-13: the status card's watched channel by name: the cached channel's name for a `watch` ref, "" for a channel
    the client has no name for and for another service's ref, so the card says the id; nothing is fetched."""
    d, client, room = dc
    client.chans[OTHER_CH].name = "watched"
    assert d.channel_name(f"discord:{OTHER_CH}") == "watched"
    assert [d.channel_name(x) for x in (f"discord:{ROOM_CH}", "discord:999", "discord:", "imessage:1")] == ["", "", "", ""]


THREAD, LONE, NO_ROOM, OTHER_AI, A_BOT = 44, 66, 33, 88, 77   # a thread under the room's channel, one under a channel no room has


def threaded(tmp_path, people=frozenset({PERSON})):
    """The room's own channel (a person listed) with a thread under it, a channel no room has with a thread of its own, the day's
    log kept and another assistant known. A thread is a channel whose `parent_id` is the channel it was opened in."""
    from datetime import timezone

    from yerk_ai.memory import DailyLog
    client = Client()
    d = DiscordChannel("token", OWNER, [HOOK], Ledger(tmp_path / "l.sqlite"), client=client, state=tmp_path,
                       capture=DailyLog(tmp_path / "daily", timezone.utc).capture, assistants=frozenset({OTHER_AI}))
    room = Room(tmp_path)
    d.add_room(ROOM_CH, room, people=people)
    there, lone = Chan(THREAD), Chan(LONE)
    there.parent_id, lone.parent_id = ROOM_CH, NO_ROOM
    return d, client, room, there, lone


def day(tmp_path):
    return "".join(p.read_text() for p in (tmp_path / "daily").glob("*.md"))


def marks(text):
    """The message ids a day's log files, in its order."""
    from yerk_ai.memory import MARK
    return MARK.findall(text)


def test_a_message_in_a_thread_under_the_rooms_channel_gets_its_row_and_one_line_and_no_turn(tmp_path):
    """No thread is read yet, and nothing is silent: the owner's message in a thread under the room's channel is ledgered in
    the room's name, filed and never run, with a note saying why; it is in the day's log as one in the room's own channel is;
    the thread gets one line saying so, with its outbound row, so the morning's dead turns never count it. No turn starts,
    nothing is posted or reacted in the room's own channel."""
    d, client, room, there, lone = threaded(tmp_path)
    run(d.on_message(Msg(there, 5, "the words of message 5", name="owner_handle")))
    row = d.ledger.inbound_get("5")
    assert {k: row[k] for k in ("room", "channel", "sender", "state", "note", "audience")} == {
        "room": "test-room", "channel": str(THREAD), "sender": "owner", "state": "filed",
        "note": "came in a thread, not run: threads are not read yet", "audience": OWNER_AUDIENCE}
    assert [m.content for m in there.sent] == ["I don't read threads yet. Ask in the channel itself and I'll answer there."]
    assert there.sent[0].content == words.THREAD_UNREAD
    [out] = d.ledger.rows(5, "outbound")
    assert {k: out[k] for k in ("room", "channel", "kind", "message_id", "body", "inbound", "error")} == {
        "room": "test-room", "channel": str(THREAD), "kind": "thread", "message_id": str(there.sent[0].id),
        "body": words.THREAD_UNREAD, "inbound": "5", "error": None}
    assert room.got == [] and client.chans[ROOM_CH].sent == client.chans[ROOM_CH].reactions == there.reactions == []
    assert " test-room owner@owner_handle: the words of message 5 [c:private] [m:5]" in day(tmp_path)
    assert d.ledger.dead_turns(0, row["received"] + 1) == []          # the line is a visible post for it: no dead turn


def test_a_second_message_in_that_thread_gets_its_row_and_no_second_line(tmp_path):
    """Said once a thread for the process's life: a second message there, the owner's or a listed person's, is ledgered and
    filed with no second line; a message delivered twice is one row; another thread under the room's channel is told once
    of its own."""
    d, client, room, there, lone = threaded(tmp_path)
    second = Chan(45)
    second.parent_id = ROOM_CH
    for m in (Msg(there, 5, "the words of message 5"), Msg(there, 6, "the words of message 6"),
              Msg(there, 7, "the words of message 7", author=PERSON, name="person_handle"), Msg(there, 6, "the words of message 6"),
              Msg(second, 8, "the words of message 8")):
        run(d.on_message(m))
    assert {r["message_id"]: (r["channel"], r["sender"], r["state"]) for r in d.ledger.rows(9, "inbound")} == {
        "5": (str(THREAD), "owner", "filed"), "6": (str(THREAD), "owner", "filed"), "7": (str(THREAD), "person", "filed"),
        "8": ("45", "owner", "filed")}
    assert [m.content for m in there.sent] == [m.content for m in second.sent] == [words.THREAD_UNREAD]
    assert [(r["channel"], r["inbound"]) for r in d.ledger.rows(9, "outbound")][::-1] == [(str(THREAD), "5"), ("45", "8")]
    assert room.got == [] and client.chans[ROOM_CH].sent == []
    assert marks(day(tmp_path)) == ["5", "6", "7", "8"] and " test-room person@person_handle: the words of message 7 " in day(tmp_path)


def test_a_thread_under_a_channel_no_room_has_gets_no_row_and_no_line(tmp_path):
    """A thread is a room's only when the channel it was opened in is the room's: the owner's and a listed person's messages in
    a thread under any other channel are no room's, with no row, no line and nothing filed, as on main; the same message in a
    thread under the room's channel is the room's."""
    d, client, room, there, lone = threaded(tmp_path)
    run(d.on_message(Msg(lone, 5, "the words of message 5")))
    run(d.on_message(Msg(lone, 6, "the words of message 6", author=PERSON)))
    assert d.ledger.rows(9, "inbound") == [] and lone.sent == [] and d.ledger.rows(9, "outbound") == [] and day(tmp_path) == ""
    run(d.on_message(Msg(there, 7, "the words of message 7")))
    assert [r["message_id"] for r in d.ledger.rows(9, "inbound")] == ["7"] and [m.content for m in there.sent] == [words.THREAD_UNREAD]
    assert lone.sent == [] and room.got == [] and marks(day(tmp_path)) == ["7"]


def test_a_bots_another_assistants_or_its_own_message_in_a_thread_gets_no_row_and_no_line(tmp_path):
    """No thread starts a loop: in a thread under the room's channel, Yerk AI's own post (its line among them), another
    assistant's, a bot's and a webhook's (a test sender's too) get no row, no line and no turn, even an assistant and a bot the
    room lists among its people, as its own channel never answers another assistant; a stranger's gets none either. The owner's
    message after them is the one that gets its row and the line."""
    d, client, room, there, lone = threaded(tmp_path, people=frozenset({PERSON, OTHER_AI, A_BOT}))
    bot = Msg(there, 3, "the words of message 3", author=A_BOT)
    bot.author.bot = True
    for m in (Msg(there, 1, "I don't read threads yet. Ask in the channel itself and I'll answer there.", author=BOT),
              Msg(there, 2, "the words of message 2", author=OTHER_AI), bot,
              Msg(there, 4, "the words of message 4", webhook_id=HOOK), Msg(there, 9, "the words of message 9", author=12345)):
        run(d.on_message(m))
    assert d.ledger.rows(9, "inbound") == [] and there.sent == [] and d.ledger.rows(9, "outbound") == [] and day(tmp_path) == ""
    run(d.on_message(Msg(there, 5, "the words of message 5")))
    assert [(r["message_id"], r["state"]) for r in d.ledger.rows(9, "inbound")] == [("5", "filed")]
    assert [m.content for m in there.sent] == [words.THREAD_UNREAD] and room.got == [] and marks(day(tmp_path)) == ["5"]


def test_a_message_in_the_rooms_own_channel_is_filed_and_taken_as_before(tmp_path):
    """The guard: the room's own channel is the same with threads beside it. The owner's messages there are filed, ledgered
    received, reacted to and run in order, with no line about threads, before and after one in a thread under it."""
    d, client, room, there, lone = threaded(tmp_path)
    own = client.chans[ROOM_CH]
    for m in (Msg(own, 5, "the words of message 5"), Msg(there, 6, "the words of message 6"), Msg(own, 7, "the words of message 7")):
        run(d.on_message(m))
    assert [(m.id, m.sender, m.text) for m in room.got] == [("5", "owner", "the words of message 5"), ("7", "owner", "the words of message 7")]
    assert {r["message_id"]: (r["sender"], r["state"], r["audience"]) for r in d.ledger.rows(9, "inbound") if r["channel"] == str(ROOM_CH)} == {
        "5": ("owner", "received", OWNER_AUDIENCE), "7": ("owner", "received", OWNER_AUDIENCE)}
    assert own.reactions == [(5, "+", ACK), (7, "+", ACK)] and own.sent == []
    assert all(f" test-room owner: the words of message {n} [c:private] [m:{n}]\n" in day(tmp_path) for n in (5, 7))


def test_a_thread_under_the_channel_the_room_watches_gets_no_row_and_no_line(tmp_path):
    """A watched channel is read as the room's own and never written to, and a thread under it is not the room's at all: the
    owner's and a listed person's messages there get no row, no line and nothing filed, while the owner's message in a thread
    under the room's own channel still gets its row and its line."""
    d, client, room, there, lone = threaded(tmp_path)
    d.add_room(ROOM_CH, room, watch=OTHER_CH, people=frozenset({PERSON}))   # the room watches another channel, its person listed there
    watched = Chan(46)
    watched.parent_id = OTHER_CH
    run(d.on_message(Msg(watched, 5, "the words of message 5")))
    run(d.on_message(Msg(watched, 6, "the words of message 6", author=PERSON)))
    assert d.ledger.rows(9, "inbound") == [] and watched.sent == [] and d.ledger.rows(9, "outbound") == [] and day(tmp_path) == ""
    assert room.got == [] and client.chans[OTHER_CH].sent == client.chans[ROOM_CH].sent == []
    run(d.on_message(Msg(there, 7, "the words of message 7")))
    assert [(r["message_id"], r["channel"], r["state"]) for r in d.ledger.rows(9, "inbound")] == [("7", str(THREAD), "filed")]
    assert [m.content for m in there.sent] == [words.THREAD_UNREAD] and watched.sent == [] and room.got == []
    assert marks(day(tmp_path)) == ["7"]
