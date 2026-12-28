"""Checks that a room is told what really became of what it sent. The case behind it: a room sent four files from four folders, all under one name,
two of them the same size to the byte: the second of the two was taken for the first, never posted, and the tool answered `ok` with the first one's
message. A file is in the room already only when the same message put the same bytes there, and the answer says so in words. A stand-in for
Discord: nothing leaves the machine, and every name and sentence is a placeholder."""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from test_discord import OTHER_CH, OWNER, ROOM_CH, Client
from test_gates import human_turn
from yerk_ai import voice_note, words
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE, audience
from yerk_ai.daemon import Yerkd
from yerk_ai.room import Inbound

ROOM, QUIET = "example-room", "example-quiet"
SAID = "The placeholder hall opens at ten."          # words that go out, and never into the log


class Desk:
    """A yerkd with two rooms on the real Discord adapter over its stand-in client, the first in a turn that answers message m1."""

    def __init__(self, tmp_path: Path):
        self.y, self.client = Yerkd(EXAMPLE_PRIVATE, tmp_path), Client()
        self.dc = DiscordChannel("token", OWNER, [], self.y.ledger, client=self.client, state=tmp_path, capture=self.y.daily.capture)
        self.room = self.y.add_room(ROOM, self.dc)
        self.dc.add_room(ROOM_CH, self.room)
        self.dc.add_room(OTHER_CH, self.y.add_room(QUIET, self.dc))
        self.ch, self.quiet, self.voiced = self.client.chans[ROOM_CH], self.client.chans[OTHER_CH], list[int]()
        self.work = tmp_path / "rooms" / ROOM / "work"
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

    def copies(self) -> list[Path]:
        return sorted((self.work.parent / "outbox").iterdir())


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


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
