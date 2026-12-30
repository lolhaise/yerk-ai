"""Checks a login a person saved with /login in their own room (need 166) against the room's people as they change: its
browser types it only while the room answers that person alone, at a start and when the owner adds or drops someone with
the people tool, and the room's browser file is never written over whole: only that login's lines leave or come back,
every other line kept byte for byte and in its order, and the file is not written at all when nothing changes. A password
a person picks may be any text of theirs, so it is looked for in their own room alone, never in another room's `seen`
nor in the doctor's check and scrub of the owner's memory. Every name, site, user, password and room here is a placeholder."""
import asyncio
import errno
import json
import os
import threading
import time

import pytest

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
    assert asyncio.run(y.login_save(PERSON, "example", SITE, USER, PICKED, person=31))["ok"]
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


def test_finding_again_refuses_a_link_in_the_rooms_folders_place(y, tmp_path):  # noqa: F811
    """Fix 3's again read and wrote through own(...) / ENV, so a link in a room folder's place was followed and the
    linked folder's browser.env written; it takes its folder from folders() now, as browser does: refused, never followed."""
    there = tmp_path / "elsewhere"
    there.mkdir()
    (there / "example.login").write_text(json.dumps({"site": SITE, "user": "reader", "password": PICKED, "saved": "2026-12-10", "by": 31}))
    (there / "browser.env").write_bytes(b"A=1\nEXAMPLE_PASSWORD='notes-9-placeholder'\n")
    top = logins.folders(y.private, "") / "rooms"
    top.mkdir(mode=0o700, exist_ok=True)
    (top / "linked-room").symlink_to(there)
    before = (there / "browser.env").read_bytes()
    try:
        logins.again(y.private, "linked-room", lambda: None)
    except OSError:
        pass
    assert (there / "browser.env").read_bytes() == before   # red on f5e0279d: written through the link (fix 2 refused it)


def saved_lines(y, tmp_path):  # noqa: F811
    assert asyncio.run(y.login_save(PERSON, "example", SITE, USER, PICKED, person=31))["ok"]
    env = tmp_path / "private" / "secrets" / "rooms" / PERSON / logins.ENV
    theirs = env.read_bytes()
    assert theirs.startswith(b"EXAMPLE_USER=") and PICKED.encode() in theirs
    return env, theirs


def test_judge_a_second_line_of_a_persons_key_is_dropped_while_typed(y, tmp_path):  # noqa: F811
    """L07-dup-kept: again keeps the first line of a person's key in its place and drops a later one."""
    env, theirs = saved_lines(y, tmp_path)
    pw = [x for x in theirs.splitlines(keepends=True) if x.startswith(b"EXAMPLE_PASSWORD=")][0]
    env.write_bytes(theirs + b"H=1\n" + pw)
    assert logins.again(y.private, PERSON, lambda: 31) == (True, [])
    assert env.read_bytes() == theirs + b"H=1\n"


def test_judge_a_persons_line_holding_another_value_is_rewritten_in_its_place(y, tmp_path):  # noqa: F811
    """L08-stale-value: a person's key line whose value is not the saved login's is rewritten, in its place."""
    env, theirs = saved_lines(y, tmp_path)
    user, pw = theirs.splitlines(keepends=True)
    env.write_bytes(b"A=1\n" + user + b"EXAMPLE_PASSWORD='an-old-placeholder-7'\n" + b"B=2\n")
    assert logins.again(y.private, PERSON, lambda: 31) == (True, [])
    assert env.read_bytes() == b"A=1\n" + user + pw + b"B=2\n"


def test_judge_a_last_line_with_no_end_is_kept_and_ended_before_a_login_put_back(y, tmp_path):  # noqa: F811
    """L09-noend-glued: the hand-written last line with no line end gets its one \\n, never glued to the login's line."""
    env, theirs = saved_lines(y, tmp_path)
    env.write_bytes(b"Z_LAST='by hand'")
    assert logins.again(y.private, PERSON, lambda: 31) == (True, [])
    assert env.read_bytes() == b"Z_LAST='by hand'\n" + theirs


def test_judge_hand_written_crlf_lines_are_kept_byte_for_byte(y, tmp_path):  # noqa: F811
    """L06-crlf-hand: a hand-written line ending in CRLF keeps its CR, typed or held back."""
    env, theirs = saved_lines(y, tmp_path)
    env.write_bytes(b"A=1\r\n" + theirs + b"B=2\r\n")
    assert logins.again(y.private, PERSON, lambda: None) == (True, ["example"])
    assert env.read_bytes() == b"A=1\r\nB=2\r\n"
    assert logins.again(y.private, PERSON, lambda: 31) == (True, [])
    assert env.read_bytes() == b"A=1\r\nB=2\r\n" + theirs


def test_judge_a_persons_line_written_indented_or_exported_leaves_while_the_room_answers_two(y, tmp_path):  # noqa: F811
    """L01-blanks and L02-export: a person's key line with blanks before it or `export ` is still theirs: out for two."""
    env, theirs = saved_lines(y, tmp_path)
    user, pw = theirs.splitlines(keepends=True)
    env.write_bytes(b"A=1\n  " + user + b"export " + pw)
    assert logins.again(y.private, PERSON, lambda: None) == (True, ["example"])
    assert env.read_bytes() == b"A=1\n"


def test_judge_a_blank_line_and_a_comment_by_hand_are_kept_in_their_place(y, tmp_path):  # noqa: F811
    """L13-blank-dropped: a blank line written by hand stays, held back or typed."""
    env, theirs = saved_lines(y, tmp_path)
    env.write_bytes(b"A=1\n\n# EXAMPLE_PASSWORD is the person's\n" + theirs + b"\nB=2\n")
    assert logins.again(y.private, PERSON, lambda: None) == (True, ["example"])
    assert env.read_bytes() == b"A=1\n\n# EXAMPLE_PASSWORD is the person's\n\nB=2\n"


def test_judge_a_failed_move_leaves_no_temporary_file_behind(y, tmp_path, monkeypatch):  # noqa: F811
    """L17-tmp-left: the temporary file (the passwords) of a browser.env written is removed when the move over it fails."""
    env, theirs = saved_lines(y, tmp_path)

    def refused(a, b):
        raise OSError(errno.EIO, "refused")
    monkeypatch.setattr(os, "replace", refused)
    with pytest.raises(OSError):
        logins.browser(y.private, PERSON)
    assert sorted(p.name for p in env.parent.iterdir()) == ["browser.env", "example.login"]


def test_the_people_tool_adding_a_second_person_takes_a_persons_login_out_of_the_file_the_rooms_browser_reads_next(tmp_path, monkeypatch):
    """A person saved a login in a room answering them alone, then the owner had the room answer a second person: the
    login stayed in browser.env, so the room's browser typed that person's own password for the newcomer, unsaid. Now
    the add takes its lines out of the file (a line written there by hand kept byte for byte) and closes the room's
    process, so its browser starts on that file; the drop puts them back, and the process closes again."""
    d, dc, ch, room, taken = start(tmp_path)                 # her-room answers its listed person alone
    assert asyncio.run(d.login_save("her-room", "example", SITE, USER, PICKED, person=31))["ok"]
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


def saved(y, tmp_path):  # noqa: F811
    assert asyncio.run(y.login_save(PERSON, "example", SITE, USER, PICKED, person=31))["ok"]
    return tmp_path / "private" / "secrets" / "rooms" / PERSON / logins.ENV


def add(y):  # noqa: F811
    y.room_confs[PERSON]["people"] = [31, 32]
    return y.relogin(PERSON)


def test_finding_a_make_racing_the_people_tools_add_never_types_a_persons_login_for_two(y, tmp_path, monkeypatch):  # noqa: F811
    """The daemon read who the room answers on its loop, before make's thread took the room's lock: the people tool's add
    in between left the person's login typed for two people right after its line said it is held back. browser reads it
    under the lock now."""
    env, real = saved(y, tmp_path), logins.make

    def make_after_the_add(*a, **kw):
        assert "example" in add(y)                       # the owner is told it is held back
        return real(*a, **kw)
    monkeypatch.setattr(logins, "make", make_after_the_add)
    assert asyncio.run(y.tool_logins(PERSON, "make", "made", "jobs.example.com", "member", 16, True))["ok"]
    assert PICKED.encode() not in env.read_bytes()       # red on f5e0279d: typed for two people


def test_finding_a_login_racing_the_people_tools_add_never_types_it_for_two(y, tmp_path, monkeypatch):  # noqa: F811
    """A person's /login whose save the add came before wrote the file whole with the room's person read before: that
    login and every other of theirs typed for two people. Refused under the lock now."""
    env, real = saved(y, tmp_path), logins.save

    def save_after_the_add(*a, **kw):
        add(y)
        return real(*a, **kw)
    monkeypatch.setattr(logins, "save", save_after_the_add)
    asyncio.run(y.login_save(PERSON, "second", SITE, USER, "notes-9-second", person=31))
    assert b"notes-9-second" not in env.read_bytes()     # red on f5e0279d: typed for two people


def test_finding_a_login_whose_await_the_add_falls_in_is_refused_or_typed_once_the_person_is_alone(y, tmp_path):  # noqa: F811
    """The add during /login's wait for the room's browser file saved the login with no one's id, never typed, while the
    person was told the room's browser signs in with it. Refused under the lock now."""
    env, real = saved(y, tmp_path), y.browsers

    async def add_meanwhile(names=None):
        add(y)
        return await real(names)
    y.browsers = add_meanwhile
    r = asyncio.run(y.login_save(PERSON, "late", SITE, USER, "notes-9-late", person=31))
    y.browsers = real
    y.room_confs[PERSON]["people"] = [31]
    y.relogin(PERSON)
    late = json.loads((env.parent / "late.login").read_text()) if (env.parent / "late.login").exists() else None
    assert not r["ok"] or b"notes-9-late" in env.read_bytes(), (r, late)   # red on f5e0279d: saved with by None, never typed


def test_a_persons_login_is_theirs_and_refused_once_the_room_answers_someone_else_alone_before_it_is_written(y, tmp_path):  # noqa: F811
    """A person's /login was stamped with whoever the room answered when it was written, never the one who typed it: a room
    that went from that person alone to another person alone during the save kept the first one's own password as the
    other's, typed for them. Now it is the typing person's (the id the channel passes), and the room answering anyone
    but them alone, read under the room's lock, refuses it: nothing saved, the refusal line, no line of it in the file."""
    env, real = tmp_path / "private" / "secrets" / "rooms" / PERSON / logins.ENV, y.browsers

    async def another_meanwhile(names=None):
        y.room_confs[PERSON]["people"] = [32]            # the room answers another person alone, before the write
        return await real(names)
    y.browsers = another_meanwhile
    r = asyncio.run(y.login_save(PERSON, "stamped", SITE, USER, "notes-9-stamped", person=31))
    y.browsers = real
    assert r == {"ok": False, "line": words.LOGIN_OWN_SHARED}
    assert not list(env.parent.glob("*.login"))
    assert b"STAMPED_" not in env.read_bytes() and b"notes-9-stamped" not in env.read_bytes()


def test_judge_a_people_change_in_a_room_with_no_persons_login_closes_no_process(tmp_path, monkeypatch):
    """L11-changed-always: the people tool closes a person's room's process only when its browser file changed."""
    d, dc, ch, room, taken = start(tmp_path)
    env = tmp_path / "private" / "secrets" / "rooms" / "her-room" / logins.ENV
    env.parent.mkdir(parents=True, exist_ok=True)
    env.write_bytes(b"A=1\n")
    closed: list[str] = []
    monkeypatch.setattr(room, "respec", lambda why="": closed.append(why) or True)
    asked(room)
    assert tool(d, "add", "501")["ok"]
    assert env.read_bytes() == b"A=1\n" and closed == []


def test_judge_a_browser_file_the_people_tool_cannot_write_is_said(tmp_path, monkeypatch):
    """Y08-unwritten-unsaid: the people tool's line says the file was not written again, so the owner restarts yerkd."""
    d, dc, ch, room, taken = start(tmp_path)

    def refused(*a):
        raise OSError(errno.EIO, "refused")
    monkeypatch.setattr(logins, "again", refused)
    asked(room)
    r = tool(d, "add", "501")
    assert r["ok"] and r["line"].endswith(words.PEOPLE_LOGINS_UNWRITTEN), r


def test_a_password_a_person_picked_is_refused_by_seen_in_their_own_room_alone_and_never_flagged_in_the_owners_memory(y, tmp_path):  # noqa: F811
    """A person's own password may be any text of theirs: it joined the values every room's `seen` refuses and the
    doctor marks red in the owner's memory, and its scrub rewrote the owner's own line. Now the `seen` tool refuses it in
    that person's room alone, another person's room and an owner room file the same words, and the doctor neither
    flags nor scrubs it in the owner's day log."""
    assert asyncio.run(y.login_save(PERSON, "example", SITE, USER, PICKED, person=31))["ok"]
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


# a person's login and the room's lock: who the room answers is read under the lock, and the login stamped with who typed it
def test_a_relogin_that_reaches_the_lock_last_reads_who_the_room_answers_then(y, tmp_path, monkeypatch):  # noqa: F811
    """The people tool's relogin read who the room answers before again took the room's lock. Two
    people changes in a row (a drop leaving the person alone, then an add), the first one's relogin reaching the lock
    after the second's, wrote the person's login back while the room answers two people. Read under the lock, as the
    file is written, it never is."""
    env = saved(y, tmp_path)                             # the room answers 31 alone: 31's login typed
    y.room_confs[PERSON]["people"] = [31, 32]
    y.relogin(PERSON)
    assert PICKED.encode() not in env.read_bytes()       # held back while the room answers two
    real, held, go = logins.lock, threading.Event(), threading.Event()
    first: list[int] = []

    def slow(private, room):
        if not first:                                    # the first relogin: on its way to the lock, held there
            first.append(1)
            held.set()
            go.wait(60)
        return real(private, room)
    monkeypatch.setattr(logins, "lock", slow)
    y.room_confs[PERSON]["people"] = [31]                # the drop: the room answers 31 alone
    t = threading.Thread(target=y.relogin, args=(PERSON,))
    t.start()
    assert held.wait(30)
    y.room_confs[PERSON]["people"] = [31, 33]            # the add: two people again, its relogin first to the lock
    y.relogin(PERSON)
    go.set()
    t.join(30)
    assert not t.is_alive()
    assert PICKED.encode() not in env.read_bytes()       # never typed while the room answers two people



def test_a_direct_save_in_a_room_with_no_reader_or_no_one_who_typed_it_is_refused(y, tmp_path):  # noqa: F811
    """Save in a person's room with no reader, or with no `by`, is refused
    under the lock (LOGIN_OWN_SHARED), nothing written: never a login kept with no `by`, nor one never typed."""
    from yerk_ai import words
    for by, alone in ((31, None), (None, lambda: 31), (None, lambda: None)):
        r = logins.save(y.private, "direct", SITE, USER, "notes-9-direct", PERSON, by, alone)
        assert r == {"ok": False, "line": words.LOGIN_OWN_SHARED}, (by, alone)
        assert not (tmp_path / "private" / "secrets" / "rooms" / PERSON / "direct.login").exists()


def test_a_login_whose_room_answers_two_or_none_under_the_lock_is_refused_never_saved(y, tmp_path):  # noqa: F811
    """A person's /login is saved only while the room answers that person alone at the moment it is
    written; a room that answers two people, or no one, by then refuses it with nothing written (a test that
    accepts a login saved and typed later never tells the two apart)."""
    import asyncio

    from yerk_ai import words
    real = y.browsers
    for people in ([31, 32], []):
        y.room_confs[PERSON]["people"] = [31]

        async def changed_meanwhile(names=None, people=people):
            y.room_confs[PERSON]["people"] = people
            return await real(names)
        y.browsers = changed_meanwhile
        r = asyncio.run(y.login_save(PERSON, "late", SITE, USER, "notes-9-late", person=31))
        y.browsers = real
        assert r == {"ok": False, "line": words.LOGIN_OWN_SHARED}, people
        assert not (tmp_path / "private" / "secrets" / "rooms" / PERSON / "late.login").exists(), people


def test_a_persons_login_is_stamped_with_who_typed_it_never_with_who_the_room_answered_before_the_lock(y, tmp_path):  # noqa: F811
    """The login keeps the id of the one who typed /login. A reader whose answer before the room's
    lock is another person's (the room changed just before the lock) never stamps the login with that other person."""
    def reader():
        return 31 if logins.lock(y.private, PERSON).locked() else 32
    r = logins.save(y.private, "stamped", SITE, USER, "notes-9-stamped", PERSON, 31, reader)
    import json
    assert r["ok"], r
    assert json.loads((tmp_path / "private" / "secrets" / "rooms" / PERSON / "stamped.login").read_text())["by"] == 31


def test_again_never_reads_through_a_link_standing_at_browser_env(y, tmp_path):  # noqa: F811
    """A link standing at a person's room's browser.env is left as it is by the start and the
    people tool: never read through (another file's lines copied into the room's browser file) nor written."""
    env = saved(y, tmp_path)
    there = tmp_path / "elsewhere.env"
    there.write_bytes(b"OTHER_ROOMS_PASSWORD='not-this-rooms'\n")
    env.unlink()
    env.symlink_to(there)
    for people in ([31, 32], [31]):
        y.room_confs[PERSON]["people"] = people
        logins.again(y.private, PERSON, lambda: y.alone(PERSON))
        assert env.is_symlink() and there.read_bytes() == b"OTHER_ROOMS_PASSWORD='not-this-rooms'\n", people


def test_the_refusal_says_a_login_is_kept_only_where_the_room_answers_you_alone_whoever_it_answers(y, tmp_path):  # noqa: F811
    """Refused where the room answers no one, someone else alone, or more than one person: one line, true in each of the three,
    at a phone's width by line."""
    for alone in (lambda: None, lambda: 32):                # no one; another person alone
        r = logins.save(y.private, "direct", SITE, USER, "notes-9-direct", PERSON, 31, alone)
        assert r == {"ok": False, "line": words.LOGIN_OWN_SHARED}
    y.room_confs[PERSON]["people"] = [31, 32]               # more than one person
    assert asyncio.run(y.login_save(PERSON, "late", SITE, USER, "notes-9-late", person=31)) == {"ok": False, "line": words.LOGIN_OWN_SHARED}
    said = " ".join(words.LOGIN_OWN_SHARED.split())
    assert said.startswith("not saved: a login is kept only in a room that answers you alone") and "more than one" not in said
    assert all(words.width(x) <= words.PHONE for x in f"{words.NOT_DONE} {words.LOGIN_OWN_SHARED}".splitlines())
