"""A script file (.ps1, .bat, .cmd, .vbs) that `send` posts goes to a room that answers the owner alone, under its own name and
byte for byte, and to no room with people, in words that say where one goes. The case behind it (need 205): a room asked
to hand the owner a script it had written was refused it in the owner's own room, since every room refused a script as it
refuses a program, and posted a renamed copy to be renamed back. A program (.exe, .msi, .dll and the rest of FORBIDDEN)
still goes to no room. Every room, person, file and line here is made up."""
from __future__ import annotations

import asyncio

import pytest
from test_discord import ROOM_CH, dc, plan_file, run  # noqa: F401  (the Discord adapter on a stand-in client: the module's fixture)
from test_people import start

from yerk_ai import words
from yerk_ai.channels.discord import FORBIDDEN, REDELIVERED, SCRIPTS
from yerk_ai.config import audience

SCRIPT = b"Write-Output 'the shelf is tidy'\r\n"            # a made-up script's bytes
WITH_PEOPLE = {"privacy": "family", "people": [31]}         # a room that answers a person besides the owner


def sent_from(y, name: str) -> dict:
    """`send` from her-room of a file `name` in its own work folder, as a call its session's token made."""
    work = y.state / "rooms" / "her-room" / "work"
    work.mkdir(parents=True, exist_ok=True)
    (f := work / name).write_bytes(SCRIPT)
    return asyncio.run(y.tool_send("her-room", "", str(f), "her-room", made=audience("her-room", y.room_confs["her-room"])))


def test_the_scripts_are_all_that_left_the_wall_and_a_program_is_never_one():
    assert FORBIDDEN | SCRIPTS == {".exe", ".bat", ".cmd", ".com", ".scr", ".msi", ".dll", ".ps1", ".vbs", ".jar", ".apk", ".lnk",
                                   ".reg", ".hta", ".cpl", ".pif"} and not FORBIDDEN & SCRIPTS


@pytest.mark.parametrize("ext", sorted(SCRIPTS))
def test_a_script_goes_under_its_own_name_byte_for_byte_to_a_room_that_answers_the_owner_alone(tmp_path, ext):
    """The wall the room met: its `send` of the script was refused in the owner's own room. Now it posts there as it is."""
    y, _, ch, _, _ = start(tmp_path, privacy="owner", listed="")
    out = sent_from(y, f"tidy{ext}")
    [m] = ch.sent
    assert out == {"ok": True, "message_ids": [str(m.id)]}, out
    assert (m.attachments[0].filename, m.attachments[0].data) == (f"tidy{ext}", SCRIPT)        # never a renamed copy
    assert [(r["file"], r["state"]) for r in y.ledger.deliveries("her-room")] == [(f"tidy{ext}", "sent")]


@pytest.mark.parametrize("ext", sorted(SCRIPTS))
def test_a_room_with_people_is_refused_a_script_in_words_that_say_where_one_goes(tmp_path, ext):
    y, _, ch, _, _ = start(tmp_path)                       # her-room: family, a person listed
    out = sent_from(y, f"tidy{ext}")
    why = words.file_why("script")
    assert out == {"ok": False, "error": f"tidy{ext} did not go out: {why}; the room was told"}, out
    assert [(m.content, m.attachments) for m in ch.sent] == [(f"{words.NOT_DONE} not sent: tidy{ext}\n{why}", [])]
    assert [(r["file"], r["state"], r["error"]) for r in y.ledger.deliveries("her-room") if r["kind"] == "file"] == [(f"tidy{ext}", "failed", why)]


@pytest.mark.parametrize("ext", sorted(FORBIDDEN))
def test_a_program_goes_to_no_room_the_owners_own_either(dc, tmp_path, ext):  # noqa: F811
    d, client, room = dc                                   # test-room: an owner's room, no people
    (f := tmp_path / f"tool{ext}").write_bytes(b"MZ made up")
    with pytest.raises(ValueError, match=f"this room does not take \\{ext} files"):
        run(d.send_file("test-room", f))
    assert client.chans[ROOM_CH].sent[-1].content == f"{words.NOT_DONE} not sent: tool{ext}\nthis room does not take {ext} files"


def test_who_the_room_answers_is_read_at_each_check_and_one_that_names_no_room_refuses(dc, tmp_path):  # noqa: F811
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    (f := tmp_path / "tidy.ps1").write_bytes(SCRIPT)
    (upper := tmp_path / "TIDY.PS1").write_bytes(SCRIPT)   # the type by its suffix, in any case
    (empty := tmp_path / "blank.ps1").write_bytes(b"")
    assert d.file_problem(ch, f, "test-room") is None and d.file_problem(ch, upper, "test-room") is None
    assert d.file_problem(ch, empty, "test-room") == words.file_why("empty")      # the other checks still run
    room.conf = WITH_PEOPLE                                # who it answers changed since: a room with people now
    assert d.file_problem(ch, f, "test-room") == d.file_problem(ch, upper, "test-room") == words.file_why("script")
    room.conf = {}
    assert d.file_problem(ch, f, "test-room") is None
    assert d.file_problem(ch, f) == d.file_problem(ch, f, "no-such-room") == words.file_why("script")


def test_a_script_a_crash_left_unposted_goes_again_only_to_a_room_that_answers_the_owner_alone(dc, tmp_path):  # noqa: F811
    d, client, room = dc
    ch = client.chans[ROOM_CH]
    plan_file(d, tmp_path, "t7-s1", name="tidy.ps1", data=SCRIPT)
    run(d.recover(ROOM_CH, room))
    [m] = ch.sent
    assert m.content == f"{REDELIVERED}\nthe report" and (m.attachments[0].filename, m.attachments[0].data) == ("tidy.ps1", SCRIPT)
    room.conf = WITH_PEOPLE                                # the next one's session made for the room with people
    d.ledger.delivery_plan("t8-s1:0", "test-room", "file", "the script", "6", file="tidy.ps1", size=len(SCRIPT), type="text/plain",
                           audience=audience("test-room", WITH_PEOPLE))
    (tmp_path / "rooms" / "test-room" / "outbox" / "20300101-000000-t8-s1-tidy.ps1").write_bytes(SCRIPT)
    run(d.recover(ROOM_CH, room))
    assert len(ch.sent) == 2 and ch.sent[-1].attachments == []
    assert ch.sent[-1].content == f"{words.NOT_DONE} {words.NOT_SENT_AGAIN.format(name='tidy.ps1', why=words.file_why('script'))}"
    assert d.ledger.deliveries("test-room", "failed")[0]["key"] == "t8-s1:0"
