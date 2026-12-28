"""Checks that a room is told what really became of what it sent. Two cases are behind it. A room sent four files from four folders, all under
one name, two of them the same size to the byte: the second of the two was taken for the first, never posted, and the tool answered `ok` with
the first one's message. And a text or an email that had gone was told as an error once the ledger's row after it could not be written, so the
room said it had failed and asked for a yes to send again what its reader already had. A file is in the room already only when the same message
put the same bytes there, and the answer says so in words; what went out is said to have gone, its answer unchanged but for a note that its
record is missing. The ledger's fault here is SQLite's own: another connection takes the file's one write lock right after the act, so every row
yerkd writes from then on fails as it does live (at once here, never after its five seconds). Stand-ins for Discord, the Mac and Gmail: nothing
leaves the machine, and every name, number and sentence is a placeholder."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import sqlite3
from pathlib import Path
from types import SimpleNamespace as NS

import discord
import pytest

import test_ask
import test_ask_there
import test_config_tool
import test_deletes
import test_emails
import test_saved
import test_texting_discord
import test_texts
import test_texts_many
from test_config_tool import box  # noqa: F401  (a yerkd whose config tool makes a webhook on a stand-in Discord)
from test_discord import BOT, DONE, OTHER_CH, OWNER, ROOM_CH, Chan, Client, Msg
from test_gates import human_turn
from test_side import Live, stand_in  # noqa: F401  (stand_in: Claude Code's stand-in, for the whole turns below)
from yerk_ai import deletes, emails, pictures, texts, voice_note, words, workers
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE, audience
from yerk_ai.daemon import Yerkd
from yerk_ai.ledger import Ledger
from yerk_ai.room import Inbound, OtherAudience

ROOM, QUIET = "example-room", "example-quiet"
SAID = "The placeholder hall opens at ten."          # words that go out, and never into the log


class Writer:
    """Another writer of the ledger's file: from `take` on it holds the one write lock, so each row of yerkd's is `database is locked`."""

    def __init__(self, ledger: Ledger):
        ledger.db.execute("PRAGMA busy_timeout=0")
        path = ledger.db.execute("PRAGMA database_list").fetchone()[2]
        self.db, self.held = sqlite3.connect(path, isolation_level=None, check_same_thread=False), False

    def take(self) -> None:
        if not self.held:
            self.db.execute("BEGIN IMMEDIATE")
            self.held = True

    def free(self) -> None:
        if self.held:
            self.db.execute("ROLLBACK")
            self.held = False


class Desk:
    """A yerkd with two rooms on the real Discord adapter over its stand-in client, the first in a turn that answers message m1."""

    def __init__(self, tmp_path: Path):
        self.y, self.client = Yerkd(EXAMPLE_PRIVATE, tmp_path), Client()
        self.dc = DiscordChannel("token", OWNER, [], self.y.ledger, client=self.client, state=tmp_path, capture=self.y.daily.capture)
        self.room = self.y.add_room(ROOM, self.dc)
        self.dc.add_room(ROOM_CH, self.room)
        self.dc.add_room(OTHER_CH, self.y.add_room(QUIET, self.dc))
        self.ch, self.quiet, self.voiced = self.client.chans[ROOM_CH], self.client.chans[OTHER_CH], list[int]()
        self.work, self.writer = tmp_path / "rooms" / ROOM / "work", Writer(self.y.ledger)
        human_turn(self.room)

        async def send_message(channel_id: int, *, params: object) -> dict:       # the voice form, as Discord answers it
            self.voiced.append(channel_id)
            return {"id": str(4000 + len(self.voiced)), "flags": 8192}
        self.client.http = NS(send_message=send_message)

    def file(self, folder: str, data: bytes, name: str = "letter.png") -> str:
        (d := self.work / folder).mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(data)
        return str(d / name)

    def voice(self) -> str:
        ogg = Path(self.file("voice", b"OggS" + bytes(range(40)), "hello.ogg"))
        voice_note.sidecar(ogg).write_text(json.dumps({"bytes": ogg.stat().st_size, "duration": 1.5,
                                                       "waveform": base64.b64encode(bytes(range(0, 64, 4))).decode()}))
        return str(ogg)

    def made(self) -> str:
        return audience(ROOM, self.y.room_confs[ROOM])

    def send(self, text: str = "", file: str = "", to: str = ROOM) -> dict:
        return asyncio.run(self.y.tool_send(to, text, file, ROOM, made=self.made()))

    def unsend(self, *mids: str, text: str = "") -> dict:
        for m in self.ch.sent:                                # as Discord would give each back, by its id
            self.ch.old[m.id] = m
        return asyncio.run(self.y.tool_unsend(ROOM, list(mids), text, made=self.made()))

    def at(self, point: str, do, nth: int = 1) -> None:
        """`do` at the adapter's `nth` step right after (or before) a post."""
        seen: list[int] = []

        async def pause(p: str) -> None:
            if p == point:
                seen.append(1)
                if len(seen) == nth:
                    do()
        self.dc._debug_pause = pause

    def copies(self) -> list[Path]:
        return sorted((self.work.parent / "outbox").iterdir())

    def day(self) -> str:
        return "".join(p.read_text() for p in self.y.memory.daily.glob("*.md"))


@pytest.fixture
def desk(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    d = Desk(tmp_path)
    yield d
    d.writer.db.close()


def told(caplog, *tools: str, room: str = ROOM) -> None:
    """The log's error lines: one for each of `tools`, with the room, the tool and the fault; and none of the words that went, in any line."""
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == [
        f"room {room}: {tool}: its row in the ledger was not written: OperationalError: database is locked" for tool in tools]
    assert SAID not in caplog.text


# the same file is the same bytes

def test_two_files_of_one_name_and_one_size_with_other_bytes_are_both_posted_in_one_turn(desk):
    """The case: four files under one name from four folders, two of them the same size. Each is posted, and each answer names its own message."""
    four = [b"the first letter", b"a longer second letter", b"the third letter", b"the last, and longest, letter"]
    assert len(four[0]) == len(four[2])
    out = [desk.send(f"letter {i}", desk.file(f"to-{i}", data)) for i, data in enumerate(four)]
    assert [m.attachments[0].data for m in desk.ch.sent] == four
    assert out == [{"ok": True, "message_ids": [str(m.id)]} for m in desk.ch.sent] and len({o["message_ids"][0] for o in out}) == 4
    long = bytes(3 << 19)                                                          # two long ones, the same but for the last byte
    ids = [desk.send("", desk.file(f"long-{b}", long + bytes([b])))["message_ids"] for b in (1, 2)]
    assert len(desk.ch.sent) == 6 and ids[0] != ids[1]


@pytest.mark.parametrize("caption", ["", SAID])
def test_the_same_bytes_twice_in_one_turn_are_one_post_and_the_answer_says_which_message_holds_them(desk, caption):
    """A real repeat is still not posted, from another folder too; the answer names the message that holds it, says it was not posted again and,
    when words came with it, that they were not posted either: a room that reads only `ok` would think its words are up."""
    long = "a-" + "long-" * 22 + "name.png"                                       # as wide as a file's name is said (safe_name)
    first = desk.send("", desk.file("a", b"the one letter", name=long))
    again = desk.send(caption, desk.file("b", b"the one letter", name=long))
    [m] = desk.ch.sent
    note = f"{m.attachments[0].filename} is in the room already, the same file byte for byte, as message {m.id}, so it was not posted again"
    if caption:
        note += "; the words with it were not posted either, so send them alone if the room should read them"
    assert first == {"ok": True, "message_ids": [str(m.id)]} and again == {"ok": True, "message_ids": [str(m.id)], "note": note}
    assert len(m.attachments[0].filename) == 120 and m.content == ""
    desk.room.inflight = [Inbound("m2", "owner", "send it once more")]             # the next message's own turn: asked for again, posted again
    assert "note" not in desk.send("", desk.file("b", b"the one letter", name=long)) and len(desk.ch.sent) == 2


def test_a_voice_note_sent_twice_is_one_voice_message_and_the_words_after_it_go(desk):
    """Words beside a voice note are a post of their own, so they go though the note does not; nothing is said of how the note went this time."""
    ogg = desk.voice()
    assert desk.send("", ogg) == {"ok": True, "message_ids": ["4001"], "voice_message": True}
    out = desk.send(SAID, ogg)
    assert out == {"ok": True, "message_ids": ["4001", str(desk.ch.sent[0].id)], "note": words.SEND_THERE.format(name="hello.ogg", id="4001")}
    assert desk.voiced == [ROOM_CH] and [m.content for m in desk.ch.sent] == [SAID]


@pytest.mark.parametrize("lost", ["gone", "unreadable"])
def test_a_file_with_no_outbox_copy_to_read_is_posted(desk, lost):
    """The copy is what the bytes are read against: with none there to read the file is not known to be in the room, so it goes."""
    path = desk.file("a", b"the one letter")
    desk.send("", path)
    [copy] = desk.copies()
    copy.unlink()
    if lost == "unreadable":
        copy.mkdir()
    out = desk.send("", path)
    assert len(desk.ch.sent) == 2 and out == {"ok": True, "message_ids": [str(desk.ch.sent[1].id)]}


def test_a_file_this_message_put_in_another_room_goes_here_too(desk):
    """In the room already means this room: the same file for two rooms in one turn is a post in each."""
    path = desk.file("a", b"the one letter")
    out = [desk.send("", path), desk.send("", path, to=QUIET)]
    assert len(desk.ch.sent) == len(desk.quiet.sent) == 1
    assert out == [{"ok": True, "message_ids": [str(c.sent[0].id)]} for c in (desk.ch, desk.quiet)]


def test_a_file_taken_back_and_sent_again_is_posted_again(desk):
    """Its row stays, and the message it was in is gone: sent once more with other words, it goes."""
    path = desk.file("a", b"the one letter")
    [mid] = desk.send("the wrong words", path)["message_ids"]
    assert desk.unsend(mid)["deleted"] == [mid]
    out = desk.send(SAID, path)
    assert [(m.content, m.deleted) for m in desk.ch.sent] == [("the wrong words", True), (SAID, False)]
    assert out == {"ok": True, "message_ids": [str(desk.ch.sent[1].id)]}


# what went out is said to have gone

POSTS = {"a file": lambda d: d.send("", d.file("a", b"a letter")), "a file and its words": lambda d: d.send(SAID, d.file("a", b"a letter")),
         "a text post": lambda d: d.send(SAID), "a text post in three parts": lambda d: d.send(f"{SAID} " * 130),
         "a voice note": lambda d: d.send("", d.voice()), "a send to another room": lambda d: d.send(SAID, to=QUIET),
         "a text post in a room with its page on": lambda d: d.y.channels.update({ROOM: d.y.page.mirror(d.dc)}) or d.send(SAID)}


@pytest.mark.parametrize("kind", POSTS)
def test_a_post_whose_row_could_not_be_written_is_said_to_have_gone(desk, caplog, kind):
    desk.at("after-post", desk.writer.take)
    out = POSTS[kind](desk)
    ids = [str(m.id) for m in (*desk.ch.sent, *desk.quiet.sent)] + [str(4000 + len(desk.voiced))] * len(desk.voiced)
    assert len(ids) == (3 if "three" in kind else 1)
    assert out == {"ok": True, "message_ids": ids, **({"voice_message": True} if desk.voiced else {}), "note": words.NO_RECORD}
    told(caplog, "send", room=QUIET if "another" in kind else ROOM)
    assert all(f"[m:{i}]" in desk.day() for i in ids)                              # the day's log has it all the same: what a later turn reads


def test_a_file_gone_from_its_folder_once_it_was_posted_is_a_file_that_went(desk, caplog):
    path = desk.file("a", b"a letter")
    desk.at("after-post", Path(path).unlink)
    assert desk.send(SAID, path) == {"ok": True, "message_ids": [str(desk.ch.sent[0].id)]}
    told(caplog)
    assert "letter.png, image/png, 8 bytes" in desk.day()


def test_a_voice_note_that_went_is_said_so_when_the_words_after_it_did_not(desk, caplog):
    """The words are a post of their own, and their row before it stops them: the answer is their failure, and says the note is up."""
    desk.at("after-post", desk.writer.take)
    out = desk.send(SAID, desk.voice())
    assert out == {"ok": False, "message_ids": ["4001"], "error": words.VOICE_ALONE.format(id="4001", why="database is locked"),
                   "note": words.NO_RECORD}
    assert desk.voiced == [ROOM_CH] and desk.ch.sent == []
    told(caplog, "send")
    desk.writer.free()
    desk.at("after-post", lambda: None)
    desk.ch.fail = [discord.HTTPException(NS(status=400, reason="Bad Request"), {"code": 50035, "message": "Invalid Form Body"})]
    out = desk.send(SAID, desk.file("b", b"OggS" + bytes(range(40)), "other.ogg") and desk.voice())    # the words refused by Discord: the same
    assert not out["ok"] and out["message_ids"] == ["4002"] and out["error"].startswith("the voice note went out, as message 4002, and the words")


def test_a_picture_that_was_posted_says_its_missing_record_too(desk, caplog, monkeypatch):
    def lend(prompt, model, own, into, at, name) -> dict:
        into.write("made.png", b"\x89PNG example")
        return {"ok": True, "how": "generate", "model": model, "name": "made.png", "size": 12, "usd": None, "error": ""}
    monkeypatch.setattr(pictures, "lend", lend)
    desk.at("after-post", desk.writer.take)
    out = asyncio.run(desk.y.tool_picture(ROOM, SAID, made=desk.made()))
    assert (out["ok"], out["message_ids"], out["note"]) == (True, [str(desk.ch.sent[0].id)], words.NO_RECORD)
    told(caplog, "send")


@pytest.mark.parametrize("text", ["", SAID])
def test_a_post_taken_back_whose_row_could_not_be_written_is_said_to_be_gone(desk, caplog, text):
    [a], [b] = desk.send("one post")["message_ids"], desk.send("another post")["message_ids"]
    for m in desk.ch.sent:
        real = m.edit if text else m.delete

        async def act(*a, _real=real, **k):
            await _real(*a, **k)
            desk.writer.take()
        setattr(m, "edit" if text else "delete", act)
    out = desk.unsend(a, b, text=text)
    assert out == {"ok": True, "edited" if text else "deleted": [a, b], "not_taken_back": [], "next": words.UNSEND_NEXT, "note": words.NO_RECORD}
    assert [m.edits if text else m.deleted for m in desk.ch.sent] == [[SAID] if text else True] * 2
    told(caplog, "unsend")                                                        # one line for the call, however many it took back
    assert desk.day().count(SAID if text else words.UNSENT) == 2


def by_texts(tmp_path, monkeypatch, caplog, nth: int, ti: dict, answer: dict | None = None) -> tuple[Yerkd, Writer, dict, list[str]]:
    """The text call `ti` held, released on the owner's word and made, the Mac's stand-in answering each text (with `answer`, or as gone) and the
    ledger's file taken by another writer as the `nth` goes: the daemon, that writer, the tool's answer and who was texted."""
    y, room, _, _ = test_texts.setup(tmp_path)
    writer, went = Writer(y.ledger), list[str]()

    async def send(conf: dict, to: str, text: str) -> dict:
        went.append(texts.who(to))
        if len(went) == nth:
            writer.take()
        return dict(answer or {"ok": True, "to": texts.who(to), "guid": f"GUID-{len(went)}"})
    monkeypatch.setattr(texts, "send", send)
    assert test_texts.held(test_texts.pre(y, ti))
    test_texts.word(y, room)
    assert test_texts.pre(y, ti) == {}                                             # the owner's yes, spent by this one call
    caplog.clear()                                                                 # the gate's own lines quote the call it lets go: read from here on
    return y, writer, test_texts_many.many(y, ti), went


A, B, C = ({**t, "text": SAID} for t in (test_texts_many.A, test_texts_many.B, test_texts_many.C))
TO = [texts.handle(t["to"]) for t in (A, B, C)]


def test_a_text_that_went_whose_row_could_not_be_written_is_said_to_have_gone(tmp_path, monkeypatch, caplog):
    """The case: the text is on its reader's phone and the yes for it is spent, so an error here is a second text asked for."""
    caplog.set_level(logging.INFO)
    ti = {"to": A["to"], "text": SAID}
    y, writer, out, went = by_texts(tmp_path, monkeypatch, caplog, 1, ti)
    assert out == {"ok": True, "to": TO[0], "guid": "GUID-1", "note": words.NO_RECORD} and went == TO[:1]
    told(caplog, "text")
    writer.db.close()


@pytest.mark.parametrize("nth, of", [(1, 2), (2, 2), (2, 3)])
def test_a_list_of_texts_stops_at_one_whose_row_could_not_be_written_and_names_each(tmp_path, monkeypatch, caplog, nth, of):
    """The row is how a later turn knows what went, so nothing follows a text that has none: the answer names each that went and each that did not,
    and never says the one it stopped at did not go."""
    caplog.set_level(logging.INFO)
    ti = {"many": [A, B, C][:of]}
    y, writer, out, went = by_texts(tmp_path, monkeypatch, caplog, nth, ti)
    assert went == TO[:nth]
    gone = [{"name": t["name"], "to": to, "ok": True, "guid": f"GUID-{i}"} for i, (t, to) in enumerate(zip((A, B, C)[:nth], TO), 1)]
    gone[-1]["note"] = words.NO_RECORD
    rest = [{"name": t["name"], "to": to, "ok": False, "maybe_sent": False, "error": words.TEXT_MANY_UNSENT} for t, to in list(zip((A, B, C), TO))[nth:of]]
    assert out == {"ok": nth == of, "maybe_sent": False, "sent": nth, "of": of, "texts": gone + rest, "note": words.NO_RECORD,
                   **({} if nth == of else {"error": words.TEXT_MANY_UNWRITTEN.format(sent=nth, n=of)})}
    told(caplog, "text")
    writer.free()
    assert [r["decision"] for r in y.ledger.rows(9, "gates") if r["gate"] == "text"] == ["sent"] * (nth - 1)
    writer.db.close()


@pytest.fixture
def gmail(monkeypatch):
    monkeypatch.setattr(emails, "SMTP", test_emails.Gmail)
    test_emails.Gmail.log, test_emails.Gmail.mode = [], "ok"
    return test_emails.Gmail


def by_email(tmp_path, monkeypatch, caplog, gmail) -> tuple[Writer, dict]:
    """An email held, released on the owner's word and made, the ledger's file taken by another writer as Gmail's stand-in is handed it."""
    y, room, _, mail = test_emails.setup(tmp_path)
    mail, writer = {**mail, "text": SAID}, Writer(y.ledger)
    assert test_emails.held(test_emails.pre(y, mail))
    test_emails.word(y, room)
    assert test_emails.pre(y, mail) == {}
    real = gmail.send_message
    monkeypatch.setattr(gmail, "send_message", lambda self, msg: (writer.take(), real(self, msg))[1])
    caplog.clear()
    return writer, test_emails.email(y, mail)


def test_an_email_that_went_whose_row_could_not_be_written_is_said_to_have_gone(tmp_path, monkeypatch, caplog, gmail):
    caplog.set_level(logging.INFO)
    writer, out = by_email(tmp_path, monkeypatch, caplog, gmail)
    assert (out["ok"], out["to"], out["note"]) == (True, [test_emails.TO], words.NO_RECORD) and len(test_emails.sent()) == 1
    told(caplog, "email")
    writer.db.close()


def test_a_delete_that_ran_whose_row_could_not_be_written_is_said_to_have_run(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    y, room, _, junk = test_deletes.setup(tmp_path)
    ti, writer, real = {"paths": [str(junk["dump"])]}, Writer(y.ledger), deletes.run
    assert test_deletes.denied(test_deletes.pre(y, ti)).startswith("Held: ")
    test_deletes.word(y, room)
    assert test_deletes.pre(y, ti) == {}
    monkeypatch.setattr(deletes, "run", lambda *a: (real(*a), writer.take())[0])
    out = test_deletes.delete(y, ti["paths"])
    assert (out["ok"], out["deleted"], out["note"]) == (True, ti["paths"], words.NO_RECORD) and not junk["dump"].exists()
    told(caplog, "delete")
    writer.db.close()


@pytest.mark.parametrize("where", ["ask", "note"])
def test_an_ask_that_was_posted_whose_row_could_not_be_written_is_said_to_be_there_and_still_waits(tmp_path, monkeypatch, caplog, where):
    """Posted under the assistant's mention, it is answered whatever became of its row; an ask's hold is open for that answer all the same."""
    caplog.set_level(logging.INFO)
    if where == "ask":
        dc, _, _, there = test_ask.asking(tmp_path)
    else:
        dc, _, s = test_ask_there.there(tmp_path)
        there = s.garden
    writer, real = Writer(dc.ledger), there.send

    async def send(*a, **k):
        m = await real(*a, **k)
        writer.take()
        return m
    monkeypatch.setattr(there, "send", send)

    async def go() -> dict:
        dc.loop = asyncio.get_running_loop()
        return await (dc.ask(test_ask.ROOM, SAID) if where == "ask" else dc.note(test_ask.ROOM, SAID, "Garden Club"))
    out = asyncio.run(go())
    assert (out["message"], out["note"]) == (str(there.sent[0].id), words.NO_RECORD) and len(there.sent) == 1
    assert (test_ask.ROOM in dc.held) == (where == "ask") and dc.asking == set()
    told(caplog, "ask", room=test_ask.ROOM)
    writer.db.close()


def test_a_post_edited_by_its_id_whose_row_could_not_be_written_reads_so_and_is_not_posted_anew(desk, caplog):
    """A job's alert said again is its post edited, and posted anew when the edit fails: an edit that went is no failure."""
    [mid] = desk.send("an alert")["message_ids"]

    async def edit(content: str) -> None:
        desk.ch.sent[0].edits.append(content)
        desk.writer.take()
    desk.ch.get_partial_message = lambda m: NS(edit=edit)
    asyncio.run(desk.dc.edit_post(ROOM, mid, SAID))
    assert desk.ch.sent[0].edits == [SAID]
    told(caplog, "edit")


def taking(writer: Writer, act):
    """`act`, a stand-in's own coroutine, and then the ledger's file taken by the other writer."""
    async def acted(*a, **k):
        got = await act(*a, **k)
        writer.take()
        return got
    return acted


def test_a_saved_cards_offer_and_the_owners_tap_go_on_past_rows_that_could_not_be_written(tmp_path, caplog):
    """Its button is up, so the room is told so; the owner's tap shows the card, and the button goes, whatever became of the count."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.private = tmp_path / "private"
    test_saved.card(y)
    dc, room, client = test_saved.on_discord(y)
    test_saved.turn(room, ("1001", "owner"))
    writer = Writer(y.ledger)
    client.http.send_message = taking(writer, client.http.send_message)
    assert test_saved.saved(y, name="everyday", part="cvc") == {**test_saved.offered("card everyday (cvc)"), "note": words.NO_RECORD}
    told(caplog, "saved")
    assert test_saved.tap(dc, test_saved.button(client.posts[0]))[0][1].startswith("everyday (card)\ncvc")
    assert client.edits == [(ROOM_CH, test_saved.POST, test_saved.SHOWN, "button gone")] and test_saved.offers(y) is None
    writer.db.close()


def test_a_webhook_made_whose_row_could_not_be_written_is_said_to_be_made(box, caplog):  # noqa: F811
    """Made on Discord and kept: told as an error, the room would ask for it again and hear that it is there."""
    writer = Writer(box.y.ledger)
    box.fake.create_webhook = taking(writer, box.fake.create_webhook)
    got = test_config_tool.config(box, "test-sender-make", to="her-room", name="tryout")
    assert got["ok"] and got["line"].startswith("made: webhook tryout") and got["note"] == words.NO_RECORD and len(box.fake.made) == 1
    told(caplog, "config")
    writer.db.close()


def test_a_naming_card_whose_row_could_not_be_written_is_shown_and_answered(tmp_path, caplog):
    y, _, _, _, _, chans = test_texting_discord.on(tmp_path)
    writer, ch = Writer(y.ledger), chans["owner-room"]
    ch.send_text = taking(writer, ch.send_text)
    got = asyncio.run(y.control({"discord": {"key": "alex", "first": "Alex", "id": test_texting_discord.C1}}))
    assert (got["ok"], got["note"], len(ch.posts)) == (True, words.NO_RECORD, 1) and list(y.discord_asked) == ["card-1"]
    told(caplog, "texting", room="owner-room")
    writer.db.close()


def test_a_workers_card_whose_row_could_not_be_written_never_stops_the_worker(desk, caplog, monkeypatch):
    """Its start and the telling of its end go on after the card: the card's id is on its row in hand, for the next try."""
    y, row = desk.y, {"id": "w1", "room": ROOM, "tasks": "", "card": None}
    monkeypatch.setattr(workers, "uncarded", lambda r: False)
    monkeypatch.setattr(workers, "card_text", lambda *a, **k: "one step")
    monkeypatch.setattr(y.workers, "withheld", lambda r: "")
    y.workers.channels[ROOM] = desk.dc
    desk.ch.send = taking(desk.writer, desk.ch.send)
    asyncio.run(y.workers._show(row))
    assert row["card"] == str(desk.ch.sent[0].id)
    told(caplog, "card", "card")                                                   # the card's own rows, then the worker's


def test_a_card_whose_rows_could_not_be_written_is_the_rooms_card_all_the_same(desk, caplog):
    """A worker's card keeps its id, so its next step is an edit and never a second card; the setup card's next group follows the first; a quiet
    turn's kept card is its end, never `not answered` for a row."""
    desk.ch.send = taking(desk.writer, desk.ch.send)
    mid = asyncio.run(desk.dc.worker_card(ROOM, "worker:1", "one step"))
    assert mid == str(desk.ch.sent[0].id) == asyncio.run(desk.dc.worker_card(ROOM, "worker:1", "two steps", mid)) and len(desk.ch.sent) == 1
    asyncio.run(desk.dc._setup_post(ROOM, SAID, []))
    asyncio.run(desk.dc._setup_post(ROOM, SAID, []))
    assert desk.voiced == [ROOM_CH] * 2                                            # the low-level post, as the setup card is made
    quiet = f"{words.DONE} {words.QUIET}"
    assert asyncio.run(desk.dc._finish(ROOM, "", ["5"], DONE, kind="silent", card=quiet, key="t9", instead=True)) == [str(desk.ch.sent[1].id)]
    assert desk.ch.sent[1].edits == [quiet]


async def in_a_thread(d) -> None:                                    # the one line in a thread no room reads yet
    (there := Chan(44)).parent_id = ROOM_CH
    there.send = taking(d.writer, there.send)
    await d.dc.on_message(Msg(there, 5, "words in a thread", name="owner_handle"))
    assert [m.content for m in there.sent] == [words.THREAD_UNREAD]


async def words_that_waited(d) -> None:                              # they came before the turn's card did, and are shown on it
    d.ch.send, d.dc.want[ROOM] = taking(d.writer, d.ch.send), "Checking the file"
    await d.dc._open(ROOM, "working on it", "turn")
    assert d.ch.sent[0].edits == ["Checking the file"]


async def a_workers_card_settled(d) -> None:
    mid = await d.dc.worker_card(ROOM, "worker:1", "one step")
    d.writer.take()
    assert await d.dc.worker_settle(ROOM, "worker:1", "done", "settled: done") == mid and d.ch.sent[0].edits == ["done"]


async def the_setup_cards_edit(d) -> None:
    edits: list[str] = []

    async def edit(content: str, view: object) -> None:
        edits.append(content)
    d.ch.get_partial_message = lambda mid: NS(edit=taking(d.writer, edit))
    d.dc.daemon = NS(setup_groups=lambda: [("mail", [("a line", "gmail", "on")])])
    await d.dc._setup_edit(ROOM, "gmail", NS(message=NS(id=7)))
    assert edits == [f"{words.SUB}mail\na line"]


async def the_old_quiet_card(d) -> None:                             # taken down as the next one stands
    quiet, kept = f"{words.DONE} {words.QUIET}", list[str]()
    for key in ("t1", "t2"):
        await d.dc._open(ROOM, "working on it", "turn")
        if key == "t2":
            d.ch.sent[1].edit = taking(d.writer, d.ch.sent[1].edit)
        kept += await d.dc._finish(ROOM, "", ["5"], DONE, kind="silent", card=quiet, key=key, instead=True)
    assert d.ch.deleted == [int(kept[0])] and kept == [str(m.id) for m in d.ch.sent]


@pytest.mark.parametrize("step", [in_a_thread, words_that_waited, a_workers_card_settled, the_setup_cards_edit, the_old_quiet_card], ids=lambda f: f.__name__)
def test_every_other_post_and_edit_goes_on_past_a_row_that_could_not_be_written(desk, caplog, step):
    """No tool waits on these, and none ends halfway for its row: what each was to do after it is done, and nothing is raised."""
    asyncio.run(step(desk))
    assert {r.levelno for r in caplog.records if "its row in the ledger was not written" in r.getMessage()} == {logging.ERROR}


def test_each_offer_past_its_time_ends_though_no_row_could_be_written(tmp_path):
    """A count that cannot be written for the first leaves the next one's button up no longer than its own."""
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.private = tmp_path / "private"
    test_saved.card(y)
    dc, room, client = test_saved.on_discord(y)
    test_saved.turn(room, ("1001", "owner"))
    for part in ("cvc", "number"):
        assert test_saved.saved(y, name="everyday", part=part)["ok"]
    writer, dc.clock = Writer(y.ledger), lambda: 4e9
    writer.take()
    asyncio.run(dc.lapse())
    assert [e[-1] for e in client.edits] == ["button gone"] * 2 and test_saved.offers(y) is None
    writer.db.close()


def test_an_alert_that_was_posted_whose_runs_row_could_not_be_written_ends_as_any_alert(desk, caplog):
    """What asks for an alert goes on after it (a need just filed, a job's failed run): the alert is up, and its row is a record."""
    desk.at("after-post", desk.writer.take)
    ids = asyncio.run(desk.y.jobs.alert(None, SAID, 0, ROOM))
    assert ids == [str(m.id) for c in (desk.ch, desk.quiet) for m in c.sent] and len(ids) == 1
    said = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(said) == 2 and ": notice: " in said[0] and ": alert: " in said[1] and SAID not in caplog.text


# before the send, and a send that fails

@pytest.mark.parametrize("kind", POSTS)
def test_a_row_that_cannot_be_written_before_the_send_stops_it(desk, caplog, kind):
    """No row, no post, as ever: a restart in the middle would not know of it."""
    desk.writer.take()
    with pytest.raises(sqlite3.OperationalError, match="database is locked"):
        POSTS[kind](desk)
    assert desk.ch.sent == desk.quiet.sent == desk.voiced == []
    told(caplog)


NO = discord.HTTPException(NS(status=403, reason="Forbidden"), {"code": 50013, "message": "Missing Permissions"})


@pytest.mark.parametrize("why, lost", [("lost on the connection twice", [OSError("the line dropped"), OSError("the line dropped")]),
                                       ("refused by Discord", [NO])])
@pytest.mark.parametrize("kind", ["a text post", "a file and its words"])
def test_a_post_that_failed_reads_as_failed_when_its_rows_cannot_be_written_either(desk, caplog, kind, why, lost):
    """The guard stands round the rows, never round the post: what did not go is an error, and never `ok` with a note."""
    desk.ch.fail = list(lost)
    desk.at("before-post", desk.writer.take)
    try:
        out = POSTS[kind](desk)
    except (discord.HTTPException, sqlite3.OperationalError) as e:                 # the tool's error to the room, as a refused post is on main
        out = {"ok": False, "error": str(e)}
    assert not out["ok"] and out["error"] and "note" not in out and desk.ch.sent == []
    if kind == "a text post":
        assert ("the line dropped" if "twice" in why else "Missing Permissions") in out["error"]     # the post's own fault, not its row's
        told(caplog, "send")


def test_a_file_that_failed_is_said_so_in_its_room_when_only_its_own_rows_could_not_be_written(desk, caplog):
    """The ledger let go again after one row: the room gets the notice with the file's own reason, and the tool the same."""
    desk.ch.fail = [NO]
    desk.at("before-post", desk.writer.take)
    real = desk.y.ledger._update

    def update(*a) -> None:
        try:
            real(*a)
        except sqlite3.OperationalError:
            desk.at("before-post", lambda: None)
            desk.writer.free()
            raise
    desk.y.ledger._update = update
    out = desk.send(SAID, desk.file("a", b"a letter"))
    [notice] = desk.ch.sent
    why = words.file_why("refused")
    assert notice.content == f"{words.NOT_DONE} not sent: letter.png\n{why}"
    assert out == {"ok": False, "error": f"letter.png did not go out: {why}; the room was told"}
    told(caplog, "send")


@pytest.mark.parametrize("kind", ["a text post", "a file and its words", "a reply"])
def test_words_held_back_from_who_the_room_answers_now_stay_so_when_their_row_could_not_be_written(desk, caplog, kind):
    """Who the room answers changed as they went out: they are held back and said to be, whatever becomes of the row that says it. Told as the
    ledger's fault a reply ended its turn as a crash, and the crash's own notice, under the same key, posted the words that were held."""
    desk.at("before-post", desk.writer.take)
    if kind == "a reply":
        desk.dc.post_check(ROOM, "t1", lambda: False)
        with pytest.raises(OtherAudience):
            asyncio.run(desk.dc._finish(ROOM, SAID, ["5"], DONE, key="t1"))
    else:
        desk.room.fits_kept = lambda made: lambda: False
        assert POSTS[kind](desk) == {"ok": False, "error": words.POST_OTHERS}
    assert desk.ch.sent == []
    told(caplog, "reply" if kind == "a reply" else "send")


def test_a_text_that_failed_reads_as_failed_when_its_row_cannot_be_written_either(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    no = {"ok": False, "maybe_sent": False, "error": words.TEXT_NOT_SENT.format(why=words.TEXT_AWAY)}
    (tmp_path / "one").mkdir()
    (tmp_path / "many").mkdir()
    _, writer, out, went = by_texts(tmp_path / "one", monkeypatch, caplog, 1, {"to": A["to"], "text": SAID}, no)
    assert out == {**no, "note": words.NO_RECORD} and went == TO[:1]
    told(caplog, "text")
    writer.db.close()
    _, writer, out, went = by_texts(tmp_path / "many", monkeypatch, caplog, 1, {"many": [A, B]}, no)
    assert (out["ok"], out["sent"], out["error"], out["note"]) == (False, 0, words.TEXT_MANY_SOME.format(sent=0, n=2), words.NO_RECORD) and went == TO[:1]
    assert [t["error"] for t in out["texts"]] == [no["error"], words.TEXT_MANY_STOPPED]
    told(caplog, "text")
    writer.db.close()


def test_an_email_that_failed_reads_as_failed_when_its_row_cannot_be_written_either(tmp_path, monkeypatch, caplog, gmail):
    caplog.set_level(logging.INFO)
    gmail.mode = "refuse"
    writer, out = by_email(tmp_path, monkeypatch, caplog, gmail)
    assert out == {"ok": False, "maybe_sent": False, "error": words.EMAIL_NOT_SENT.format(why=words.EMAIL_REFUSED), "note": words.NO_RECORD}
    told(caplog, "email")
    writer.db.close()


@pytest.mark.parametrize("what", ["text", "email"])
def test_a_send_that_breaks_is_never_taken_for_a_row_that_did(tmp_path, monkeypatch, gmail, what):
    """An OSError of the send's own is the tool's error, though it is one of the faults a row's guard takes: nothing went, so nothing says it did."""
    def broken(*a: object) -> dict:
        raise OSError("no way out of the box")

    async def away(*a: object) -> dict:
        return broken()
    y, room, _, *rest = (test_texts if what == "text" else test_emails).setup(tmp_path)
    ti = {"to": A["to"], "text": SAID} if what == "text" else rest[0]
    mod = test_texts if what == "text" else test_emails
    mod.pre(y, ti)
    mod.word(y, room)
    assert mod.pre(y, ti) == {}
    monkeypatch.setattr(*((texts, "send", away) if what == "text" else (emails, "send", broken)))
    with pytest.raises(OSError, match="no way out"):
        test_texts.text(y, ti) if what == "text" else test_emails.email(y, ti)
    assert [r for r in y.ledger.rows(9, "gates") if r["gate"] == what] == []


def test_a_post_discord_would_not_take_back_is_said_to_stand(desk, caplog):
    [mid] = desk.send("a post")["message_ids"]

    async def delete() -> None:
        desk.writer.take()
        raise OSError("the line dropped")
    desk.ch.sent[0].delete = delete
    assert desk.unsend(mid) == {"ok": False, "error": words.WATCH_DISCORD_DOWN}
    told(caplog)


def test_the_guard_takes_the_ledgers_own_faults_and_no_other(tmp_path):
    """sqlite3's errors and the disk's; a bug in what writes the row is no missing record, and is heard."""
    ledger, notes = Ledger(tmp_path / "l.sqlite"), list[str]()
    for fault in (sqlite3.OperationalError("database or disk is full"), sqlite3.DatabaseError("malformed"), OSError(28, "No space left on device")):
        with ledger.went(ROOM, "send", notes):
            raise fault
    assert notes == [words.NO_RECORD]
    for bug in (ValueError("no such column"), KeyError("ids"), RuntimeError("closed")):
        with pytest.raises(type(bug)), ledger.went(ROOM, "send", notes):
            raise bug
    ledger.close()


# a turn's own reply

def test_a_reply_whose_rows_could_not_be_written_is_up_whole_and_its_turn_goes_on(desk, caplog):
    """Its parts go one after another, its card goes and its message is marked, each once: before, the first part's row ended the turn there."""
    desk.at("after-post", desk.writer.take)

    async def go() -> list[str]:
        await desk.dc._open(ROOM, "working on it", "turn")
        return await desk.dc._finish(ROOM, "word " * 600, ["5"], DONE, key="t1")
    ids = asyncio.run(go())
    card, *parts = desk.ch.sent
    assert ids == [str(m.id) for m in parts] and len(parts) == 2 and card.deleted
    assert [(m, e) for m, sign, e in desk.ch.reactions if sign == "+"] == [(5, DONE)]
    told(caplog, "reply", "card")


@pytest.fixture
def live(tmp_path):
    one = Live(tmp_path)
    yield one
    one.close()


@pytest.mark.parametrize("held", ["for one row", "to the turn's end"])
def test_a_reply_is_never_posted_twice_for_a_row_that_could_not_be_written(live, caplog, held):
    """A whole turn, the ledger's file taken by another writer as its reply goes up. Let go again after one row, the turn ends answered: the reply
    stands alone, where a line under it said the message was not answered. Held to the end, the message's own row is not written either and it stays
    open; the next start finds the reply in the room by its words and ends the message as answered, with nothing posted again."""
    writer, ledger, real = Writer(live.y.ledger), live.y.ledger, live.y.ledger._update

    async def pause(point: str) -> None:
        if point == "after-post":
            writer.take()

    def update(*a) -> None:
        try:
            real(*a)
        except sqlite3.OperationalError:
            if held == "for one row":
                live.dc._debug_pause = calm
                writer.free()
            raise

    async def calm(point: str) -> None:
        pass
    live.dc._debug_pause, ledger._update = pause, update
    live.say("601", "the question")
    live.idle()
    replies = [m for m in live.ch.sent if "the question" in m.content and not m.deleted]
    writer.free()
    live.dc._debug_pause, ledger._update = calm, real
    assert len(replies) == 1 and not any(words.NOT_ANSWERED in m.content for m in live.ch.sent), live.posts()
    state = live.row("601")["state"]
    assert state == ("answered" if held == "for one row" else "running")
    live.on_loop(restart(live, replies[0]))                                        # the next start
    assert live.row("601")["state"] == "answered" and [m for m in live.ch.sent if "the question" in m.content] == replies
    assert [r["state"] for r in ledger.deliveries(ROOM) if r["kind"] == "reply"] == ["sent"]
    writer.db.close()


async def restart(live, reply) -> None:
    """What a start does in the room's channel with its reply standing there."""
    live.ch.past = [Msg(live.ch, reply.id, reply.content, author=BOT)]
    live.ch.old[601] = Msg(live.ch, 601, "the question")
    await live.dc.recover(ROOM_CH, live.room)
