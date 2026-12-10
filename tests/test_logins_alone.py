"""Checks a login a person saved with /login in their own room (need 166) against the room's people as they change: its
browser types it only while the room answers that person alone, at a start and when the owner adds or drops someone with
the people tool, and the room's browser file is never written over whole: only that login's lines leave or come back,
every other line kept byte for byte and in its order, and the file is not written at all when nothing changes. A password
a person picks may be any text of theirs, so it is looked for in their own room alone, never in another room's `seen`
nor in the doctor's check and scrub of the owner's memory. Every name, site, user, password and room here is a placeholder."""
import asyncio
import os
import time

from test_logins_own import OTHER, OWNER, PERSON, y  # noqa: F401  (y: the fixture, a person's room answering 31)
from test_people import asked, start, tool
from test_pictures import picture

from yerk_ai import doctor, logins, memory, words

SITE = "notes.example.net"
USER = "@".join(("reader", "example.org"))          # an address, put together here: the repository holds none
PICKED = "notes-9-placeholder"                       # a password a person picked: ordinary text in any other room
TOP = b"# kept by hand, as it is\nZ_TOKEN='kept-as-written'\n"
LAST = b'  A_NOTE = "spaced, and kept"\n'
PAST = 1_700_000_000 * 10 ** 9                       # a file time in ns, long before the test's own


def test_a_start_changes_only_a_persons_login_lines_and_never_writes_the_file_when_nothing_changes(y, tmp_path):  # noqa: F811
    """The start (Yerkd.browsers) wrote a person's room's browser.env whole from its saved logins, so a line written there
    by hand was lost at every restart. Now a start with the room answering two people takes the person's login out, a
    hand-written line around it kept byte for byte and in its order; a start with the room back to that person alone
    puts it back at the end, the hand-written lines untouched; and a start that changes nothing leaves the file as it was,
    never written again."""
    assert asyncio.run(y.login_save(PERSON, "example", SITE, USER, PICKED, person=True))["ok"]
    env = tmp_path / "private" / "secrets" / "rooms" / PERSON / logins.ENV
    theirs = env.read_bytes()
    assert PICKED.encode() in theirs and theirs.startswith(b"EXAMPLE_USER=")
    env.write_bytes(TOP + theirs + LAST)

    def started(people):
        y.room_confs[PERSON]["people"] = people
        os.utime(env, ns=(PAST, PAST))
        was = env.stat().st_ino
        assert asyncio.run(y.browsers()) == ""
        return env.read_bytes(), env.stat().st_mtime_ns == PAST and env.stat().st_ino == was

    assert started([31, 32]) == (TOP + LAST, False)          # two people: its lines out, the rest as written
    assert started([31, 32]) == (TOP + LAST, True)           # nothing to change: not written
    assert started([31]) == (TOP + LAST + theirs, False)     # that person alone again: back, after the rest
    assert started([31]) == (TOP + LAST + theirs, True)


def test_the_people_tool_adding_a_second_person_takes_a_persons_login_out_of_the_file_the_rooms_browser_reads_next(tmp_path, monkeypatch):
    """A person saved a login in a room answering them alone, then the owner had the room answer a second person: the
    login stayed in browser.env, so the room's browser typed that person's own password for the newcomer, unsaid. Now
    the add takes its lines out of the file (a line written there by hand kept byte for byte) and closes the room's
    process, so its browser starts on that file; the drop puts them back, and the process closes again."""
    d, dc, ch, room, taken = start(tmp_path)                 # her-room answers its listed person alone
    assert asyncio.run(d.login_save("her-room", "example", SITE, USER, PICKED, person=True))["ok"]
    env = tmp_path / "private" / "secrets" / "rooms" / "her-room" / logins.ENV
    theirs = env.read_bytes()
    assert PICKED.encode() in theirs
    env.write_bytes(TOP + theirs)
    closed: list[str] = []
    monkeypatch.setattr(room, "respec", lambda why="": closed.append(why) or True)
    asked(room)
    assert tool(d, "add", "501")["ok"]
    assert env.read_bytes() == TOP and closed                # no line of it in the next file its browser reads
    asked(room, "stop answering the newcomer here")
    assert tool(d, "drop", "@newcomer", "stop answering the newcomer")["ok"]
    assert env.read_bytes() == TOP + theirs and len(closed) == 2


def test_a_password_a_person_picked_is_refused_by_seen_in_their_own_room_alone_and_never_flagged_in_the_owners_memory(y, tmp_path):  # noqa: F811
    """A person's own password may be any text of theirs: it joined the values every room's `seen` refuses and the
    doctor marks red in the owner's memory, and its scrub rewrote the owner's own line. Now the `seen` tool refuses it in
    that person's room alone, another person's room and an owner room file the same words, and the doctor neither
    flags nor scrubs it in the owner's day log."""
    assert asyncio.run(y.login_save(PERSON, "example", SITE, USER, PICKED, person=True))["ok"]
    text = f"the list is in {PICKED} for now"
    for room, refused in ((PERSON, True), (OTHER, False), (OWNER, False)):
        r = asyncio.run(y.tool_seen(room, str(picture(tmp_path, room, "m-1")), text, "a list"))
        assert (r == {"ok": False, "error": words.SEEN_SECRET.format(n=1, part="text", kind=doctor.SAVED)}) is refused, (room, r)
        assert r["ok"] is not refused, (room, r)
    m = memory.settings(y.private, y.state)
    m.daily.mkdir(parents=True, exist_ok=True)
    (day := m.daily / "2026-12-10.md").write_text(f"- 09:00 owner: {text}\n")
    before = day.read_bytes()
    assert not [f for f in doctor.leaked(y.private, m, time.time()) if f.name == day.name]
    doctor.scrub(y.private, y.state)
    assert day.read_bytes() == before
