"""Checks texting's holds: a drafted text that may not go on its own is one card in your texting room, and nowhere else;
your reply `send` releases exactly that card's text (queued; dry: would send), `edit` makes a new card, `skip` drops it,
your own text withdraws it, a newer burst edits it in place, and past `hold_hours` it cannot go. Built in run 5; nothing
here reaches the Mac or Discord: the card room is the tests' fake."""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any

import discord

from fake_channel import ConsoleChannel
from test_discord import ACK, OTHER_CH, OWNER, PERSON, ROOM_CH, Client, Msg, Room
from test_texting_link import A1, B1, stamp
from yerk_ai import gates, texts, words
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.ledger import Ledger
from yerk_ai.texting import holds, intake
from yerk_ai.texting.people import load

LIST = (f'[owner]\nname = "Sam"\n\n[people.alex]\nfirst = "Alex"\nhandles = ["{A1}"]\nsheet = "people/alex.toml"\nrelease = {{rel}}\n\n'
        f'[people.beta]\nfirst = "Beta"\nhandles = ["{B1}"]\nsheet = "people/beta.toml"\n')
SHEET = 'open = []\nreacts = ["love"]\n\n[voice]\ncard = "short, lower case"\n'
SAID = {"g-1": "wait you moved??", "g-2": "and who is the new girl", "g-9": "ok", "g-b": "gym tonight?"}


class Card:
    """The card room: each post (a new id) and each edit, by message id."""

    def __init__(self) -> None:
        self.posts: list[tuple[str, str, str]] = []
        self.edits: list[tuple[str, str, str]] = []

    async def show(self, room: str, text: str, mid: str = "") -> str:
        if mid:
            self.edits.append((room, mid, text))
            return mid
        self.posts.append((room, str(100 + len(self.posts)), text))
        return self.posts[-1][1]


async def thread(key: str) -> list[dict[str, Any]]:
    return [{"guid": g, "is_from_me": False, "text": t} for g, t in SAID.items()]


def setup(tmp_path: Path, mode: str = "live", release: bool = False, out: bool = True, to: str = "owner-room") -> tuple[holds.Holds, Ledger, Card]:
    priv = tmp_path / "private" / "texting"
    (priv / "people").mkdir(parents=True)
    (tmp_path / "state" / "texting").mkdir(parents=True)
    for f, text in ((priv / "people.toml", LIST.replace("{rel}", "true" if release else "false")),
                    (priv / "people" / "alex.toml", SHEET), (priv / "people" / "beta.toml", SHEET)):
        f.write_text(text)
        os.chmod(f, 0o600)
    led, card = Ledger(tmp_path / "ledger.sqlite"), Card()
    return holds.Holds({"mode": mode}, priv / "people.toml", tmp_path / "state", led, to, thread, card.show, out=out), led, card


def decided(led: Ledger, person: str = "alex", guid: str = "g-1", decision: str = "held", state: str = "decided",
            parts: tuple[str, ...] = ("yes, last week",), reason: str = "dating, your call", ago: float = 60) -> int:
    led.inbound_add(guid, "texting", f"imessage:{person}", person, len(SAID[guid]), created=time.time() - ago)
    return led.texting_add(person=person, handle=A1 if person == "alex" else B1, inbound=guid, decision=decision, parts=json.dumps(list(parts)),
                           react="", reply_to="", statements="[]", state=state, reason=reason if decision == "held" else "", mode="dry")


def row(led: Ledger, rid: int) -> dict[str, Any]:
    return led.texting_get(rid) or {}


def gates_rows(led: Ledger) -> list[tuple[str, str]]:
    return [(r["gate"], r["decision"]) for r in reversed(led.rows(50, "gates"))]


class Rec(ConsoleChannel):
    def __init__(self) -> None:
        super().__init__()
        self.got: list[tuple[str, str]] = []

    async def send_text(self, room: str, text: str, key: str | None = None, inbound: str = "") -> list[str]:
        self.got.append((room, text))
        return [f"m{len(self.got)}"]

    async def notify(self, room: str, text: str) -> list[str]:
        self.got.append((room, text))
        return [f"m{len(self.got)}"]

    async def edit_post(self, room: str, mid: str, text: str) -> None:
        self.got.append((room, f"edit {mid}: {text}"))


def test_a_card_line_or_notice_goes_only_to_an_owner_room_without_people_and_a_persons_room_is_sent_nothing(tmp_path: Path) -> None:
    """J25: a person's room named as `report` (live) or as `dry_report` (dry) is refused at the start and is sent nothing: no
    card, no edit, no word's answer, no missed list. The owner room named the same way gets them."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.room_confs["owner-room"] = dict(y.room_confs["example-room"])
    y.room_confs["person-room"] = {**y.room_confs["example-room"], "privacy": "family", "people": [31]}
    y.room_confs["quiet-room"] = {**y.room_confs["example-room"], "privacy": "family"}
    chans = {n: Rec() for n in ("owner-room", "person-room", "quiet-room")}
    for n, ch in chans.items():
        y.add_room(n, ch)

    async def go(conf: dict[str, Any]) -> str:
        y.conf["texting"] = conf
        y.texting()                                   # the reply list is not there: off, but the room is settled first
        h, led, _ = setup(tmp_path / f"run{len(list(tmp_path.glob('run*')))}", mode=conf["mode"], to=y.texting_to)
        h.show = y.texting_show
        decided(led)
        await h.tick()
        for room in chans:
            await y.texting_show(room, "a card")
            await y.texting_show(room, "an edit", "m1")
            await y.texting_post(room, "missed: 1 text")
        return y.texting_to
    for refused in ("person-room", "quiet-room"):
        assert asyncio.run(go({"mode": "live", "report": refused})) == ""
        assert asyncio.run(go({"mode": "dry", "report": "owner-room", "dry_report": refused})) == ""
    assert asyncio.run(go({"mode": "dry", "report": "owner-room"})) == ""      # dry with no dry_report: nowhere, not report
    assert chans["person-room"].got == chans["quiet-room"].got == chans["owner-room"].got == []
    assert asyncio.run(go({"mode": "live", "report": "owner-room"})) == "owner-room"
    got = [t for _, t in chans["owner-room"].got]
    assert got[0].startswith("📱 Alex · ") and got[0].split("\n")[0].endswith(" · held") and got[1:] == ["a card", "edit m1: an edit", "missed: 1 text"]
    assert chans["person-room"].got == chans["quiet-room"].got == []


def test_the_card_reads_in_one_look_on_a_phone() -> None:
    r = {"decision": "reply", "parts": json.dumps(["yes, last week", "come by"]), "react": ""}
    text = holds.card("Alex", "09:17", [holds.quote("x" * 400), holds.quote("two\nlines")], r, False)
    assert text.split("\n") == ["📱 Alex · 09:17 · held", "> " + "x" * 297 + "...", "> two lines", "draft:", "yes, last week", "come by",
                                "reply: send · edit <text> · skip"]                 # no line saying why it waits: the ledger keeps that
    tap = holds.card("Alex", "09:17", ["> ok"], {"decision": "react", "react": "love", "parts": "[]"}, True)
    assert tap.split("\n")[0] == "DRY Alex · 09:17 · held" and "draft: a love tapback" in tap
    for line in (text.split("\n")[0], tap.split("\n")[0], words.TEXTING_CARD_WORDS, words.TEXTING_CARD_DRAFT,
                 words.TEXTING_CARD_TAPBACK.format(react="love"), words.TEXTING_CARD_TAPPED.format(react="love"),
                 *(words.TEXTING_CARD.format(mark=m, first="Alex", at="09:17", state=s.format(at="09:23"))
                   for s in words.TEXTING_SHOWS.values() for m in words.TEXTING_CARD_MARK.values())):
        assert words.width(line) <= words.PHONE, line
    assert holds.restate(text, "skipped") == "📱 Alex · 09:17 · skipped" and words.TEXTING_CARD_WORDS not in holds.restate(text, "x")
    assert holds.restate(text, "sent 09:20", ["yes, last week", "come by"]).split("\n") == ["📱 Alex · 09:17 · sent 09:20", "yes, last week", "come by"]


def test_a_card_once_answered_is_one_line_and_only_a_send_keeps_the_texts_that_went(tmp_path: Path) -> None:
    """A card that is answered no longer needs reading: its first line with the state, and under it only the texts that went,
    are going or may have gone. Their texts, a draft that did not go and any line a card stored before this change (one saying
    why it waited) are off it; the thread and the ledger keep them."""
    row_ = {"decision": "reply", "parts": json.dumps(["yes, last week", "come by"]), "react": ""}
    for state in ("queued", "would-send", "sent", "unseen"):
        assert holds.went({**row_, "state": state}) == ["yes, last week", "come by"], state
    for state in ("held", "skipped", "withdrawn", "expired", "superseded", "cancelled", "dropped", "deciding", "decided"):
        assert holds.went({**row_, "state": state}) == [], state
    assert holds.went({"decision": "react", "react": "love", "parts": "[]", "state": "sent"}) == ["a love tapback"]
    old = "📱 Alex · 09:17 · held\n> wait you moved??\ndraft:\nyes, last week\nwhy: dating, your call\nreply: send · edit <text> · skip"
    assert holds.restate(old, "answered by you 09:18") == "📱 Alex · 09:17 · answered by you 09:18"
    assert holds.restate(old, "sent 09:20", ["yes, last week"]) == "📱 Alex · 09:17 · sent 09:20\nyes, last week"
    h, led, card = setup(tmp_path)
    a, b = decided(led), decided(led, "beta", "g-b", parts=("not tonight",))
    asyncio.run(h.tick())
    assert all("why" not in text for _, _, text in card.posts)
    assert asyncio.run(h.word("owner-room", "owner", "skip", "100")) is True
    assert card.edits[-1][1:] == ("100", card.posts[0][2].split("\n")[0].replace(" · held", " · skipped")) and row(led, a)["state"] == "skipped"
    assert asyncio.run(h.word("owner-room", "owner", "send", "101")) is True
    assert card.edits[-1][1:] == ("101", card.posts[1][2].split("\n")[0].replace(" · held", " · sending") + "\nnot tonight")
    assert row(led, b)["shown"] == card.edits[-1][2]


def test_a_held_decision_and_a_release_ready_one_with_release_off_get_one_card_and_hold_and_a_none_gets_nothing(tmp_path: Path) -> None:
    h, led, card = setup(tmp_path)
    a = decided(led)
    b = decided(led, "beta", "g-b", decision="reply", state="release-ready", parts=("can't tonight",))
    n = decided(led, "alex", "g-9", decision="none")
    asyncio.run(h.tick())
    asyncio.run(h.tick())                                                     # a second pass posts nothing more
    assert [(room, mid) for room, mid, _ in card.posts] == [("owner-room", "100"), ("owner-room", "101")] and card.edits == []
    assert card.posts[0][2].split("\n")[1:] == ["> wait you moved??", "draft:", "yes, last week", "reply: send · edit <text> · skip"]
    assert card.posts[1][2].split("\n")[-1] == words.TEXTING_CARD_WORDS and all("why" not in text for _, _, text in card.posts)
    assert row(led, a)["reason"] == "dating, your call"                     # why it waits is kept, and off the card
    holds_ = led._select("SELECT * FROM approvals ORDER BY id", ())
    assert [(x["room"], x["rule"], x["what"], x["call"]) for x in holds_] == [
        ("owner-room", "text-thread", "a text to Alex", gates.call_key(texts.TOOL, {"to": A1, "parts": ["yes, last week"]})),
        ("owner-room", "text-thread", "a text to Beta", gates.call_key(texts.TOOL, {"to": B1, "parts": ["can't tonight"]}))]
    assert [(row(led, x)["state"], row(led, x)["card"]) for x in (a, b, n)] == [("held", "100"), ("held", "101"), ("decided", None)]


def test_a_reply_send_releases_exactly_that_cards_text_once_and_approve_reads_as_send(tmp_path: Path) -> None:
    h, led, card = setup(tmp_path)
    a, b = decided(led), decided(led, "beta", "g-b", parts=("not tonight",))
    asyncio.run(h.tick())
    assert asyncio.run(h.word("owner-room", "owner", "send", "101")) is True          # Beta's card, by reply
    assert (row(led, a)["state"], row(led, b)["state"]) == ("held", "queued")
    assert gates_rows(led)[-2:] == [("approval", "approved"), ("text", "queued")]
    assert card.edits == [("owner-room", "101", card.posts[1][2].split("\n")[0].replace(" · held", " · sending") + "\nnot tonight")]
    hold = led.approval(int(row(led, b)["approval_id"])) or {}
    assert hold["approved_by"] == "owner" and hold["released"] and hold["call"] == holds.key(row(led, b))
    assert asyncio.run(h.word("owner-room", "owner", "send", "101")) is True          # again: said once, nothing more
    assert card.posts[-1][2] == "nothing sent: that card is sending" and row(led, b)["state"] == "queued"
    assert asyncio.run(h.word("owner-room", "owner", "Approve.", "100")) is True      # the approval word on a card is send
    assert row(led, a)["state"] == "queued"
    assert asyncio.run(h.word("owner-room", "owner", "why this?", "100")) is False   # any other reply: an ordinary message
    assert asyncio.run(h.word("owner-room", "owner", "send", "999")) is False        # a reply to a message that is no card
    assert asyncio.run(h.word("owner-room", "person", "send", "100")) is False       # not the owner
    assert asyncio.run(h.word("other-room", "owner", "send", "100")) is False        # not the card room


def test_send_never_releases_a_row_that_is_not_the_text_its_card_showed(tmp_path: Path) -> None:
    """The hold is keyed by the exact texts the card showed: a row that changed under its card is not sent on that card's word."""
    h, led, card = setup(tmp_path)
    a = decided(led)
    asyncio.run(h.tick())
    led.texting_set(a, parts=json.dumps(["a text the card never showed"]))
    assert asyncio.run(h.word("owner-room", "owner", "send", "100")) is True
    assert row(led, a)["state"] == "held" and ("text", "queued") not in gates_rows(led)
    assert card.posts[-1][2] == words.TEXTING_MOVED and not (led.approval(int(row(led, a)["approval_id"])) or {})["released"]


def test_a_word_in_a_channel_the_card_room_only_watches_is_never_read_as_his_word(tmp_path: Path) -> None:
    """Through the Discord adapter: the owner's reply `send` to a card, and a bare `send`, typed in a channel the card room
    watches leave the card held and are not filed as a word; the same reply in the room's own channel sends it."""
    h, led, _ = setup(tmp_path / "t", to="test-room")
    a = decided(led)
    client = Client()
    d = DiscordChannel("token", OWNER, [], led, client=client, state=tmp_path, word=h.word)
    d.add_room(ROOM_CH, Room(tmp_path), watch=OTHER_CH)
    asyncio.run(h.tick())

    def reply(ch: Any, mid: int) -> Msg:
        m = Msg(ch, mid, "send")
        m.type, m.reference = discord.MessageType.reply, NS(message_id=100, resolved=None)
        return m
    for m in (reply(client.chans[OTHER_CH], 7), Msg(client.chans[OTHER_CH], 8, "send")):
        asyncio.run(d.on_message(m))
    assert row(led, a)["state"] == "held" and all((led.inbound_get(i) or {}).get("state") != "filed" for i in ("7", "8"))
    asyncio.run(d.on_message(reply(client.chans[ROOM_CH], 9)))
    assert row(led, a)["state"] == "queued" and (led.inbound_get("9") or {})["state"] == "filed"


def test_dry_cards_go_marked_and_send_only_says_it_would(tmp_path: Path) -> None:
    h, led, card = setup(tmp_path, mode="dry", to="dry-room")
    a = decided(led)
    asyncio.run(h.tick())
    assert card.posts[0][0] == "dry-room" and card.posts[0][2].startswith("DRY Alex · ")
    assert asyncio.run(h.word("dry-room", "owner", "send", "100")) is True
    assert row(led, a)["state"] == "would-send" and card.edits[-1][2].split("\n")[0].endswith(" · would send")
    day = next((tmp_path / "state" / "texting" / "dry").iterdir()).read_text().splitlines()
    assert json.loads(day[-1])["state"] == "would-send" and json.loads(day[-1])["by"] == "word"


def test_a_bare_send_or_skip_resolves_a_card_only_when_it_is_the_one_hold_open_and_nothing_else_is(tmp_path: Path) -> None:
    h, led, card = setup(tmp_path)
    a, b = decided(led), decided(led, "beta", "g-b", parts=("not tonight",))
    asyncio.run(h.tick())
    later = time.time() + 5                                                           # his message's own time, after both cards
    assert asyncio.run(h.word("owner-room", "owner", "send", None, later)) is False  # two text holds open: an ordinary message
    assert asyncio.run(h.word("owner-room", "owner", "skip", None)) is False         # skip too
    assert asyncio.run(h.word("owner-room", "owner", "skip", "101")) is True
    assert row(led, b)["state"] == "skipped" and card.edits[-1][2].split("\n")[0].endswith(" · skipped")
    gid = led.gate(room="owner-room", gate="approval", decision="hold", tool="Bash", rule="public-post", detail="")
    led.hold_add("owner-room", "public-post", "a public post", gid, call="git push origin main")
    for other in ("send", "ok send it", "skip"):                                     # another hold is open in the room
        assert asyncio.run(h.word("owner-room", "owner", other, None, later)) is False, other
    led._update("approvals", "rule", "public-post", {"approved": time.time()})
    for other in ("approve", "edit hi", "skip it"):                                  # no word with no reply (need 103 takes a send said)
        assert asyncio.run(h.word("owner-room", "owner", other, None, later)) is False, other
    assert asyncio.run(h.word("owner-room", "owner", "send", None)) is False         # its own time unknown: never a send
    assert row(led, a)["state"] == "held"
    assert asyncio.run(h.word("owner-room", "owner", " SEND ", None, later)) is True  # exactly the word, the one hold left
    assert row(led, a)["state"] == "queued"


def test_a_card_with_no_draft_only_asks_and_his_send_on_it_sends_nothing(tmp_path: Path) -> None:
    """A hold with no draft (a plan: the owner's answer is the text) shows no draft line and offers edit and skip alone. Until
    2026-11-16 it offered send too, and the owner's send queued a row with no text, which stopped the sender for everyone. Their send
    on one, as a reply or bare, sends nothing and says so; their edit makes the draft, and that card sends."""
    h, led, card = setup(tmp_path)
    a = decided(led, parts=(), reason="dinner friday or saturday?")
    asyncio.run(h.tick())
    mid, lines = card.posts[0][1], card.posts[0][2].split("\n")
    assert lines[0].endswith(" · held") and "draft:" not in lines and lines[1:] == ["> wait you moved??", "reply: edit <text> · skip"]
    assert row(led, a)["reason"] == "dinner friday or saturday?"            # the question stays in the ledger, off the card
    assert words.width(words.TEXTING_CARD_ASKS) <= words.PHONE and words.TEXTING_CARD_ASKS not in holds.restate(card.posts[0][2], "skipped")
    for ref in (mid, None):
        assert asyncio.run(h.word("owner-room", "owner", "send", ref, time.time() + 5)) is True and card.posts[-1][2] == words.TEXTING_NO_DRAFT
    assert row(led, a)["state"] == "held" and ("text", "queued") not in gates_rows(led)
    assert led._select("SELECT * FROM approvals WHERE released IS NOT NULL", ()) == []
    assert asyncio.run(h.word("owner-room", "owner", "edit saturday works", mid)) is True
    new = max(led.texting_rows("alex", "held"), key=lambda x: int(x["id"]))
    assert json.loads(new["parts"]) == ["saturday works"] and (new["shown"] or "").split("\n")[-1] == words.TEXTING_CARD_WORDS


def test_edit_makes_a_new_card_and_hold_from_his_words_shows_the_code_check_and_sends_nothing(tmp_path: Path) -> None:
    h, led, card = setup(tmp_path)
    a = decided(led)
    asyncio.run(h.tick())
    assert asyncio.run(h.word("owner-room", "owner", "edit", "100")) is True
    assert card.posts[-1][2] == words.TEXTING_EDIT_EMPTY and row(led, a)["state"] == "held"
    assert asyncio.run(h.word("owner-room", "owner", "edit yes, and her name is Beta, they are dating", "100")) is True
    new = led.texting_last("alex") or {}
    assert row(led, a)["state"] == "superseded" and new["state"] == "held" and json.loads(new["parts"]) == ["yes, and her name is Beta, they are dating"]
    assert card.posts[-1][1] == new["card"] != "100" and card.posts[-1][2].split("\n")[1:4] == ["> wait you moved??", "draft:", json.loads(new["parts"])[0]]
    assert "why" not in card.posts[-1][2] and json.loads(new["verdict"])["precheck"] == "dating, your call"     # kept, off the card
    assert card.edits[-1][1] == "100" and card.edits[-1][2].split("\n")[0].endswith(" · replaced by your edit")
    assert [x["state"] for x in led._select("SELECT state FROM texting", ())].count("queued") == 0 and json.loads(new["verdict"])["by"] == "owner"
    assert asyncio.run(h.word("owner-room", "owner", "send", "100")) is True          # the old card: says so, sends nothing
    assert card.posts[-1][2] == "nothing sent: that card is replaced by your edit"
    assert asyncio.run(h.word("owner-room", "owner", "send", new["card"])) is True
    assert row(led, int(new["id"]))["state"] == "queued"
    c = decided(led, guid="g-9")
    asyncio.run(h.tick())
    assert asyncio.run(h.word("owner-room", "owner", "edit see you then", row(led, c)["card"])) is True     # words the code finds nothing in
    assert card.posts[-1][2].split("\n")[-2:] == ["see you then", words.TEXTING_CARD_WORDS]


def test_his_own_text_withdraws_the_card_edits_it_and_posts_nothing_new(tmp_path: Path) -> None:
    h, led, card = setup(tmp_path)
    took = intake.Intake({"mode": "live"}, load(tmp_path / "private" / "texting" / "people.toml"), led, lambda *a, **k: True)
    took.withdraw = h.withdraw
    a = decided(led, ago=120)
    asyncio.run(h.tick())
    p = took.people.people["alex"]
    took.take(p, {"guid": "g-own", "is_from_me": True, "text": "yes, moved", "created_at": stamp(0)})
    asyncio.run(h.tick())
    assert row(led, a)["state"] == "withdrawn" and len(card.posts) == 1
    assert card.edits[-1][2].startswith("📱 Alex · ") and " · answered by you " in card.edits[-1][2] and "\n" not in card.edits[-1][2]
    assert asyncio.run(h.word("owner-room", "owner", "send", "100")) is True and row(led, a)["state"] == "withdrawn"
    assert card.posts[-1][2].startswith("nothing sent: that card is answered by you ")
    b = decided(led, guid="g-2")                                             # their next text: decided afresh, a new card
    asyncio.run(h.tick())
    assert row(led, b)["state"] == "held" and row(led, b)["card"] == card.posts[-1][1] != "100"


def test_a_newer_burst_edits_the_open_card_in_place_and_send_releases_the_new_draft(tmp_path: Path) -> None:
    h, led, card = setup(tmp_path)
    a = decided(led)
    asyncio.run(h.tick())
    b = decided(led, guid="g-2", parts=("yes, last week", "and that is not for text"))
    asyncio.run(h.tick())
    assert len(card.posts) == 1 and card.edits[-1][1] == "100"
    assert card.edits[-1][2].split("\n")[1:6] == ["> wait you moved??", "> and who is the new girl", "draft:", "yes, last week", "and that is not for text"]
    assert (row(led, a)["state"], row(led, b)["state"], row(led, b)["card"], row(led, b)["inbound"]) == ("superseded", "held", "100", "g-1,g-2")
    assert asyncio.run(h.word("owner-room", "owner", "send", "100")) is True
    assert row(led, b)["state"] == "queued" and row(led, a)["state"] == "superseded"
    released = led._select("SELECT * FROM approvals WHERE released IS NOT NULL", ())
    assert [x["call"] for x in released] == [holds.key(row(led, b))]


def test_a_hold_past_hold_hours_expires_and_can_no_longer_be_released(tmp_path: Path) -> None:
    h, led, card = setup(tmp_path)
    a, b = decided(led), decided(led, "beta", "g-b", parts=("not tonight",))
    asyncio.run(h.tick())
    led._update("approvals", "id", int(row(led, a)["approval_id"]), {"held": time.time() - 7 * 3600})
    led._update("approvals", "id", int(row(led, b)["approval_id"]), {"held": time.time() - 7 * 3600})
    assert asyncio.run(h.word("owner-room", "owner", "send", "101")) is True          # a word before the pass sweeps it
    assert row(led, b)["state"] == "expired" and card.posts[-1][2] == "nothing sent: that card is expired, not sent"
    asyncio.run(h.tick())
    assert row(led, a)["state"] == "expired" and card.edits[-1][2].split("\n")[0].endswith(" · expired, not sent")
    assert asyncio.run(h.word("owner-room", "owner", "send", "100")) is True and row(led, a)["state"] == "expired"
    assert led._select("SELECT * FROM approvals WHERE released IS NOT NULL", ()) == []


def test_standing_release_writes_the_standing_row_first_and_only_live_with_text_out_on(tmp_path: Path) -> None:
    h, led, card = setup(tmp_path / "live", release=True)
    a = decided(led, decision="reply", state="release-ready")
    asyncio.run(h.tick())
    assert row(led, a)["state"] == "queued" and card.posts == [] and gates_rows(led) == [("text", "standing"), ("text", "queued")]
    h, led, card = setup(tmp_path / "off", release=True, out=False)              # text-out off: nothing goes on its own
    a = decided(led, decision="reply", state="release-ready")
    asyncio.run(h.tick())
    assert row(led, a)["state"] == "held" and len(card.posts) == 1
    assert asyncio.run(h.word("owner-room", "owner", "send", "100")) is True
    assert row(led, a)["state"] == "held" and card.posts[-1][2] == words.TEXTING_OUT_OFF
    h, led, card = setup(tmp_path / "dry", mode="dry", release=True)
    a = decided(led, decision="reply", state="release-ready")
    asyncio.run(h.tick())
    assert row(led, a)["state"] == "would-send" and card.posts == [] and ("text", "standing") not in gates_rows(led)
    day = next((tmp_path / "dry" / "state" / "texting" / "dry").iterdir()).read_text().splitlines()
    assert json.loads(day[-1])["standing"] is True


def test_a_word_in_the_card_room_is_consumed_and_every_other_room_and_message_starts_a_turn_as_before(tmp_path: Path) -> None:
    """Through the Discord adapter: the owner's reply `send` to a card in the card room's own channel is filed (no turn, no ack)
    and releases it; an ordinary message, a reply to an ordinary message and a bare `send` in another room each start a turn
    as before, and so does a person's `send` in the card room."""
    h, led, _ = setup(tmp_path / "t", to="test-room")
    a = decided(led)
    client = Client()
    d = DiscordChannel("token", OWNER, [], led, client=client, state=tmp_path, word=h.word)
    room, other = Room(tmp_path), Room(tmp_path)
    other.name = "other-room"
    d.add_room(ROOM_CH, room, people=frozenset({PERSON}))
    d.add_room(22, other)
    asyncio.run(h.tick())

    def reply(ch: Any, mid: int, text: str, to: int, author: int = OWNER) -> Msg:
        m = Msg(ch, mid, text, author=author)
        m.type, m.reference = discord.MessageType.reply, NS(message_id=to, resolved=None)
        return m
    ours, theirs = client.chans[ROOM_CH], client.chans[22]
    for m in (Msg(theirs, 1, "hello"), reply(theirs, 2, "send", 1), Msg(theirs, 3, "send"), reply(ours, 4, "send", 100, author=PERSON)):
        asyncio.run(d.on_message(m))
    assert [(m.id, m.sender) for m in other.got] == [("1", "owner"), ("2", "owner"), ("3", "owner")]
    assert [(m.id, m.sender) for m in room.got] == [("4", "person")] and row(led, a)["state"] == "held"
    asyncio.run(d.on_message(reply(ours, 5, "send", 100)))
    assert [m.id for m in room.got] == ["4"] and row(led, a)["state"] == "queued"
    assert (led.inbound_get("5") or {})["state"] == "filed" and (5, "+", ACK) not in ours.reactions

    async def broken(*a: Any) -> bool:
        raise RuntimeError("the ledger could not be read")
    d.word = broken                               # a word that cannot be read: the message is an ordinary one, never lost
    asyncio.run(d.on_message(Msg(ours, 6, "send")))
    assert [m.id for m in room.got] == ["4", "6"]


# ---- need 103, rebuilt on main (2026-12-14): his plain send said in the card room, with no reply, releases the one card it picks ----

NAMES = frozenset({"alex", "beta"})
SENDS = ("send it", "ok send it", "yes send", "Send.", "SEND IT", "OK SEND IT", "looks good, send it", "Looks right. OK, SEND it",
         "go ahead and send it", "send it, thanks", "ok send it now please", "yes, send it!", "just send it")
NOT_SENDS = ("don't send it", "dont send it", "do not send it", "not yet", "wait", "hold it", "hold on", "hold off", "no", "nope",
             "did it send?", "send it?", "send?", "is it sent", "sent?", "resend it", "sending it now", "send it later", "send it tomorrow",
             "send it tonight", "send it when they reply", "send it if they ask", "send it once I am back", "send me the log",
             "send it to me", "can you send it", "you can send it", "I will send it", "send them", "send both", "send all of them",
             "send it and the email", "send it but change the time", "ok send it. wait.", "ok send it\nhold on", "send it. not yet",
             "Send it! Actually no", "ok send it, wait", "send it. send it.", "send it to", "send it (the short one)", "send: no",
             "send it :)", "looks good", "ok", "approve", "skip it", "edit see you then", "")
APOSTROPHE_AND_QUOTE_SENDS = ("don't send'em yet", "what does 'send' do?", "Do NOT 'send' it", "don't send' it", "'send' it", "send' it",
                              "'send it'", "send'em", "SEND'EM", "ok send'em", "send’em", "‘send’ it", "“send” it",
                              '"send" it', "`send` it", "don’t send it", "DON'T SEND IT", "ok 'send'", "send it'")


def shown(tmp_path: Path, *who: tuple[str, str, tuple[str, ...]], mode: str = "live", to: str = "owner-room") -> tuple[holds.Holds, Ledger, Card, list[int], float]:
    """Cards held and shown, one a (person, guid, parts); and a time after every one of them showed (his message's own)."""
    h, led, card = setup(tmp_path, mode=mode, to=to)
    ids = [decided(led, k, g, parts=parts) for k, g, parts in who]
    asyncio.run(h.tick())
    return h, led, card, ids, max(float(row(led, i)["shown_at"]) for i in ids) + 5


def released(led: Ledger) -> list[dict[str, Any]]:
    return led._select("SELECT * FROM approvals WHERE released IS NOT NULL", ())


def test_his_plain_send_said_with_no_reply_releases_the_one_card_waiting_once_and_only_after_it_showed(tmp_path: Path) -> None:
    """In the card room, his plain send with no reply ("send it", "ok send it", "yes send") sends the one card waiting, once, on the
    card's own path: approved by id, released for the key of its texts, queued, the card edited to say sending (never sent). A
    message whose own time is at or before the card's, or unknown, and a card never stamped as shown send nothing."""
    for i, said in enumerate(SENDS):
        h, led, card, (a,), later = shown(tmp_path / str(i), ("alex", "g-1", ("yes, last week",)))
        at = float(row(led, a)["shown_at"])
        assert asyncio.run(h.word("owner-room", "owner", said, None, at)) is False, said           # written as it showed: not after
        assert asyncio.run(h.word("owner-room", "owner", said, None, at - 60)) is False, said      # written before it showed
        assert asyncio.run(h.word("owner-room", "owner", said, None)) is False, said               # its own time unknown
        assert row(led, a)["state"] == "held" and released(led) == [], said
        assert asyncio.run(h.word("owner-room", "owner", said, None, later)) is True, said
        assert row(led, a)["state"] == "queued" and ("approval", "approved") in gates_rows(led) and len(released(led)) == 1, said
        assert card.edits[-1][2].split("\n")[0].endswith(" · sending") and len(card.posts) == 1, said
        assert asyncio.run(h.word("owner-room", "owner", said, None, later + 1)) is False, said    # nothing waits now: the room's
        assert len(released(led)) == 1 and len(card.posts) == 1, said
    h, led, _, (a,), later = shown(tmp_path / "unstamped", ("alex", "g-1", ("yes, last week",)))
    led.texting_set(a, shown_at=None)                                                             # shown before this build
    assert asyncio.run(h.word("owner-room", "owner", "ok send it", None, later)) is False and row(led, a)["state"] == "held"
    assert asyncio.run(h.word("owner-room", "owner", "send", "100")) is True and row(led, a)["state"] == "queued"   # a reply still does


def test_nothing_but_a_plain_send_releases_a_card_no_question_negation_delay_or_retraction(tmp_path: Path) -> None:
    """When in doubt it is no release: a question, a negation, a put-off, a send turned on him, two things, a retraction in the
    same message with no send in it ("ok send it. wait.", the third cold read's note 3), each leaves the card held and is the
    room's to answer; holds.release reads none of them as a send and every SENDS form as one with no name."""
    h, led, _, (a,), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)))
    for said in NOT_SENDS:
        assert holds.release(said, NAMES) is None, said
        assert asyncio.run(h.word("owner-room", "owner", said, None, later)) is False, said
    assert row(led, a)["state"] == "held" and released(led) == [] and ("text", "queued") not in gates_rows(led)
    assert all(holds.release(said, NAMES) == set() for said in SENDS)


def test_a_send_touching_an_apostrophe_or_a_quote_is_read_and_never_releases_a_card(tmp_path: Path) -> None:
    """The third cold read of need 103 (at 1a84321): a message whose send touched an ASCII apostrophe ("don't send'em yet",
    "what does 'send' do?") never reached the check that reads it, so the card was queued, 4 of 4. Every form of the word is
    read now, whatever touches it: an apostrophe on either side, a quote, a curly quote, a mark, a capital."""
    h, led, _, (a,), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)))
    for said in APOSTROPHE_AND_QUOTE_SENDS:
        assert holds.release(said, NAMES) is None, said
        assert asyncio.run(h.word("owner-room", "owner", said, None, later)) is False, said
    assert row(led, a)["state"] == "held" and released(led) == []
    assert holds.release("send beta’s", NAMES) == holds.release("send beta's", NAMES) == {"beta"}   # an apostrophe inside a name's


def test_one_message_sends_one_card_the_one_his_words_pick_and_two_waiting_with_no_name_send_none(tmp_path: Path) -> None:
    """Two cards waiting: his send naming none sends neither (the room asks which); his send naming one (a first name or key on
    the reply list, as the send's object: "send Beta's", "ok send it to alex") sends that card alone; two names, a name that is
    on no card, or a name only beside the send send nothing."""
    h, led, _, (a, b), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)), ("beta", "g-b", ("not tonight",)))
    for said in ("send it", "ok send it", "yes send", "send alex's and beta's", "send alex's. send beta's.", "Beta, send it",
                 "send it, beta", "send it to Gamma", "send the other one"):
        assert asyncio.run(h.word("owner-room", "owner", said, None, later)) is False, said
    assert (row(led, a)["state"], row(led, b)["state"], released(led)) == ("held", "held", [])
    assert asyncio.run(h.word("owner-room", "owner", "Send Beta’s", None, later)) is True
    assert (row(led, a)["state"], row(led, b)["state"], len(released(led))) == ("held", "queued", 1)
    assert asyncio.run(h.word("owner-room", "owner", "send beta's", None, later + 1)) is False     # Beta's is gone: no other goes
    assert row(led, a)["state"] == "held"
    assert asyncio.run(h.word("owner-room", "owner", "ok send it to alex", None, later + 2)) is True
    assert (row(led, a)["state"], len(released(led))) == ("queued", 2)


def test_a_first_name_that_is_a_word_picks_a_card_only_as_the_sends_object(tmp_path: Path) -> None:
    """The third cold read's note 5: a first name that is a common word (May) matched anywhere in his words picked that card.
    It picks only as the send's object ("send May's", "send it to may"); beside it ("yes send, may as well") it is no word of a
    list, so nothing goes."""
    h, led, _, (a, b), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)), ("beta", "g-b", ("not tonight",)))
    (tmp_path / "private" / "texting" / "people.toml").write_text(LIST.replace("{rel}", "false").replace('first = "Beta"', 'first = "May"'))
    for said in ("yes send, may as well", "may send it", "send it, may", "send it may be"):
        assert asyncio.run(h.word("owner-room", "owner", said, None, later)) is False, said
    assert (row(led, a)["state"], row(led, b)["state"]) == ("held", "held")
    assert asyncio.run(h.word("owner-room", "owner", "send it to may", None, later)) is True
    assert (row(led, a)["state"], row(led, b)["state"]) == ("held", "queued")


def test_a_card_that_only_asks_is_not_one_his_send_could_mean_while_a_card_has_a_draft(tmp_path: Path) -> None:
    """The third cold read's note 6: a card with no draft (it only asks) counted as a card waiting, so his "ok send it" with one
    draft card and one asking card was refused as whose. The card with the draft goes; the asking one stays held. With only
    the asking card his send sends nothing and says so, as before."""
    h, led, card, (a, b), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)), ("beta", "g-b", ()))
    assert asyncio.run(h.word("owner-room", "owner", "ok send it", None, later)) is True
    assert (row(led, a)["state"], row(led, b)["state"], len(released(led))) == ("queued", "held", 1)
    assert asyncio.run(h.word("owner-room", "owner", "ok send it", None, later + 1)) is True and card.posts[-1][2] == words.TEXTING_NO_DRAFT
    assert row(led, b)["state"] == "held" and len(released(led)) == 1


def test_a_send_said_anywhere_but_the_room_its_card_shows_in_sends_nothing(tmp_path: Path) -> None:
    """The third cold read's note 4: in dry mode with dry_report not report, cards showed in dry_report but a send said in report
    released them. A send is read only in the room the card shows in (dry: the DRY card room), and from the owner alone."""
    h, led, card, (a,), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)), mode="dry", to="dry-room")
    assert card.posts[0][0] == "dry-room"
    for room, sender in (("owner-room", "owner"), ("example-room", "owner"), ("dry-room", "person")):
        assert asyncio.run(h.word(room, sender, "ok send it", None, later)) is False, (room, sender)
    assert row(led, a)["state"] == "held"
    assert asyncio.run(h.word("dry-room", "owner", "ok send it", None, later)) is True and row(led, a)["state"] == "would-send"


def test_a_reply_list_that_does_not_load_sends_nothing_and_leaves_nothing_behind(tmp_path: Path) -> None:
    """The third cold read's note 1: a claim taken before the release and kept when it raised made every later send say the
    card had already gone. Nothing is claimed now: a reply list that does not load reads no send, the card stays held, and
    once it loads his next send sends it; nothing says sent before the row does (note 2): the card says sending."""
    h, led, card, (a,), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)))
    f = tmp_path / "private" / "texting" / "people.toml"
    good = f.read_text()
    f.write_text("[people.alex\nfirst = ")
    assert asyncio.run(h.word("owner-room", "owner", "ok send it", None, later)) is False
    assert row(led, a)["state"] == "held" and released(led) == [] and card.edits == []
    f.write_text(good)
    assert asyncio.run(h.word("owner-room", "owner", "ok send it", None, later + 1)) is True and row(led, a)["state"] == "queued"
    assert card.edits[-1][2].split("\n")[0].endswith(" · sending") and not any("sent" in e[2].split("\n")[0] for e in card.edits)


def test_a_send_said_is_read_only_in_an_owner_room_with_no_people_as_it_stands_now(tmp_path: Path) -> None:
    """Owner rooms only, through the daemon's hook: a room with people in it, or a room no longer the owner's, never has a word
    on a text card read, though it was the card room when texting started; a person's room never does."""
    from test_texting_people import daemon
    y, _, _, _ = daemon(tmp_path)
    h, led, _, (a,), later = shown(tmp_path / "h", ("alex", "g-1", ("yes, last week",)))
    y.holds = h
    y.room_confs["owner-room"] = {**y.room_confs["owner-room"], "people": [31]}
    assert asyncio.run(y.texting_word("owner-room", "owner", "ok send it", None, made=later)) is False
    y.room_confs["owner-room"] = {**y.room_confs["owner-room"], "people": [], "privacy": "family"}
    assert asyncio.run(y.texting_word("owner-room", "owner", "ok send it", None, made=later)) is False
    assert asyncio.run(y.texting_word("person-room", "owner", "ok send it", None, made=later)) is False
    assert row(led, a)["state"] == "held"
    y.room_confs["owner-room"] = {**y.room_confs["owner-room"], "privacy": "owner"}
    assert asyncio.run(y.texting_word("owner-room", "owner", "ok send it", None, made=later)) is True and row(led, a)["state"] == "queued"


def test_an_edit_of_his_older_message_into_a_send_never_releases_a_card(tmp_path: Path) -> None:
    """Through discord.py's own parsers: his message edited into "ok send it" runs as an edited message and sends nothing, and so
    does a send written before the card showed (its own time on Discord); his new "ok send it" written after it sends it."""
    from datetime import datetime, timezone

    from test_owner import PILOT, FakeRoom, Parsed, payload
    h, led, _, (a,), later = shown(tmp_path / "t", ("alex", "g-1", ("yes, last week",)), to="test-room")
    client = Client()
    client.user = NS(id=PILOT)
    d = DiscordChannel("token", OWNER, [], led, client=client, state=tmp_path, word=h.word)
    room, p = FakeRoom(tmp_path), Parsed()
    d.add_room(ROOM_CH, room)

    def made(s: float) -> int:
        return discord.utils.time_snowflake(datetime.fromtimestamp(later + s, timezone.utc))
    asyncio.run(d.on_message(p.create(payload(made(-3600), "ok send it"))))      # written an hour before the card showed
    asyncio.run(d.on_message(p.create(payload(made(1), "looks good"))))
    asyncio.run(d.on_raw_message_edit(p.update(payload(made(1), "ok send it", edited_timestamp="2026-12-14T12:00:00.000000+00:00"))))
    assert [m.text for m in room.got] == ["ok send it", "looks good", "[an earlier message was edited; it now reads:]\nok send it"]
    assert row(led, a)["state"] == "held" and released(led) == []
    asyncio.run(d.on_message(p.create(payload(made(2), "ok send it"))))
    assert len(room.got) == 3 and row(led, a)["state"] == "queued" and (led.inbound_get(str(made(2))) or {})["state"] == "filed"


def test_a_reply_on_a_card_is_read_whole_and_sends_only_on_a_plain_send_of_that_card(tmp_path: Path) -> None:
    """A reply to a card whose first word was send released it whatever came after, so "send it later", "send it?" or "send me
    the log first" queued the text. A reply is read whole now, as a send said with no reply is: a plain release of that card
    sends it ("ok send it" too), anything else is the room's; a reply written before the card showed its draft (a newer
    burst edited it in place) sends nothing. The approval word, skip and edit are read as before."""
    h, led, card, (a, b), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)), ("beta", "g-b", ("not tonight",)))
    for said in ("send it later", "send it?", "send me the log first", "send it, but not yet", "send it to beta", "send'em",
                 "send it if they ask", "send “it”", "send it. wait", "Send them both"):
        assert asyncio.run(h.word("owner-room", "owner", said, "100", later)) is False, said
    assert asyncio.run(h.word("owner-room", "owner", "ok send it", "100", float(row(led, a)["shown_at"]) - 1)) is False
    assert (row(led, a)["state"], row(led, b)["state"], released(led)) == ("held", "held", [])
    assert asyncio.run(h.word("owner-room", "owner", "looks good, send it", "100", later)) is True
    assert (row(led, a)["state"], row(led, b)["state"]) == ("queued", "held")
    assert asyncio.run(h.word("owner-room", "owner", "yes send Beta's", "101")) is True     # its own time unknown: as before
    assert row(led, b)["state"] == "queued" and len(released(led)) == 2


def test_his_send_with_thanks_after_it_still_releases_and_thanks_never_carries_a_no_or_stands_for_the_object(tmp_path: Path) -> None:
    """A plain send with thanks after its object, in the same clause or a sentence of its own, is still his release ("send it
    thanks", "send it. thanks", "ok send it, thank you"); thanks with anything else after it is none, a sentence of thanks
    is none on its own, and thanks is never the send's object ("send thanks" might mean a message of thanks)."""
    for said in ("send it thanks", "send it. thanks", "ok send it, thank you", "send it thank you", "yes send it. thanks!",
                 "send it please thanks", "Send it, thanks."):
        assert holds.release(said, NAMES) == set(), said
    for said in ("send it. thanks but wait", "send it thanks no", "send thanks", "send you it", "thanks", "thank you",
                 "send it. thank you, wait", "send it thanks. no", "send it, thanks, not yet", "send it thanks later"):
        assert holds.release(said, NAMES) is None, said
    h, led, _, (a,), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)))
    assert asyncio.run(h.word("owner-room", "owner", "send it thanks", None, later)) is True and row(led, a)["state"] == "queued"


def test_a_clause_before_his_send_that_is_not_assent_makes_it_no_release() -> None:
    """Before the send only assent ("ok, send it", "looks good, send it"); a clause that is anything else ("no, send it",
    "wait, send it", "hold on, send it") leaves it the room's to answer."""
    for said in ("no, send it", "wait, send it", "hold on, send it", "not yet, send it", "nah, send it"):
        assert holds.release(said, NAMES) is None, said
    for said in ("ok, send it", "yes, send it", "looks good, send it"):
        assert holds.release(said, NAMES) == set(), said


def test_two_names_in_his_send_pick_no_card_even_while_only_one_of_them_has_one(tmp_path: Path) -> None:
    """Two names are no plain pick: "send alex beta" sends nothing, also while only Alex has a card waiting; "send alex" does."""
    h, led, _, (a,), later = shown(tmp_path, ("alex", "g-1", ("yes, last week",)))
    assert holds.release("send alex beta", NAMES) == {"alex", "beta"}
    assert asyncio.run(h.word("owner-room", "owner", "send alex beta", None, later)) is False and row(led, a)["state"] == "held"
    assert asyncio.run(h.word("owner-room", "owner", "send alex", None, later)) is True and row(led, a)["state"] == "queued"
