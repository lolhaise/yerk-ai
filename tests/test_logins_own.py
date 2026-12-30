"""Checks a person's room's own logins: the `logins` tool in a room whose privacy is not owner lists and makes that room's
logins alone, kept apart from the owner's in the secrets no room reads, and writes them as the room's browser.env, so the
room's own browser types a login by its name and no one sees the password. This is need 160. The wall the ask hit: a
person's room, asked to open and sign in to site accounts for its own person, met `logins` refusing every room but the
owner's, so a password would have landed in chat. Every name, site, user and room here is a placeholder."""
import asyncio
import errno
import json
import stat
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_logins import PASSWORD
from test_pictures import picture
from test_slash import OWNER as DISCORD_OWNER, run_discord

from yerk_ai import doctor, logins, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from fake_channel import ConsoleChannel

OWNER, PERSON, OTHER = "example-room", "person-room", "second-person-room"
SITE = "jobs.example.com"
USER = "@".join(("applicant", "example.org"))       # an address, put together here: the repository holds none


@pytest.fixture
def y(tmp_path):
    """The example daemon with its owner room and two person's rooms, its private folder's secrets in the test's folder."""
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.private = tmp_path / "private"
    for room, who in ((PERSON, 31), (OTHER, 32)):
        d.room_confs[room] = {**d.room_confs[OWNER], "privacy": "family", "people": [who]}
    for room in (OWNER, PERSON, OTHER):
        d.add_room(room, ConsoleChannel())
    return d


def call(y, room, op="", **kw):
    return asyncio.run(y.tool_logins(room, op, **kw))


def kept(tmp_path, room, name="example"):
    return json.loads((tmp_path / "private" / "secrets" / "rooms" / room / f"{name}.login").read_text())


def test_the_wall_a_person_room_makes_its_own_login_and_its_browser_types_it_by_name_unseen(y, tmp_path):
    """The ask's wall, walked: the person's room, refused before, makes a login for a job site's sign-up; it is kept in the
    room's own folder in the secrets (0600 in 0700 folders), never beside the owner's, and the room's browser.env holds its
    two parts by name, the answer naming those names and never the password; the room's list has it, the owner's has not."""
    page = f"https://{SITE}/careers/apply?job=1"
    assert call(y, PERSON, site=page) == {"ok": True, "logins": [], "line": words.LOGINS_NONE_THERE_OWN.format(site=SITE)}
    made = call(y, PERSON, "make", name="example-jobs", site=page, user=USER)
    line = words.LOGIN_MADE_NEXT.format(name="example-jobs", site=SITE, user=USER, user_env="EXAMPLE_JOBS_USER",
                                        password_env="EXAMPLE_JOBS_PASSWORD", why=words.LOGIN_NO_READER)   # no add-on names its file
    assert made == {"ok": True, "name": "example-jobs", "site": SITE, "user": USER, "line": line, "restarted": False}
    login = kept(tmp_path, PERSON, "example-jobs")
    pw = login["password"]
    assert (login["site"], login["user"], login["made"]) == (SITE, USER, PERSON) and len(pw) == logins.SIZE
    folder = tmp_path / "private" / "secrets" / "rooms" / PERSON
    env = folder / logins.ENV
    assert env.read_text() == f"EXAMPLE_JOBS_USER='{USER}'\nEXAMPLE_JOBS_PASSWORD='{pw}'\n"
    for f in (folder / "example-jobs.login", env):
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
    for d in (folder, folder.parent, folder.parent.parent):
        assert stat.S_IMODE(d.stat().st_mode) == 0o700
    assert sorted(p.name for p in folder.iterdir()) == [logins.ENV, "example-jobs.login"]     # no temporary file beside them
    assert not (tmp_path / "private" / "secrets" / "example-jobs.login").exists()
    listed = call(y, PERSON)
    assert [(x["name"], x["site"], x["made"]) for x in listed["logins"]] == [("example-jobs", SITE, PERSON)]
    assert listed["line"] == words.LOGINS_LISTED_OWN.format(n=1, names=f"example-jobs ({SITE}: EXAMPLE_JOBS_USER, EXAMPLE_JOBS_PASSWORD)")
    assert pw not in json.dumps([made, listed]) and USER not in json.dumps(listed)
    assert call(y, OWNER)["logins"] == [] and logins.passwords(y.private) == (pw,)    # the `seen` refusal and the doctor see it


def test_each_room_keeps_to_its_own_logins_the_owners_and_another_persons_never_listed_made_over_or_typed(y, tmp_path):
    """The owner's login, a person's and a second person's of one name stay three logins: each room lists its own, a make
    of a name taken in that room alone is refused, and each person's browser.env holds that room's login only."""
    assert logins.save(y.private, "example", SITE, USER, PASSWORD)["ok"]
    assert call(y, PERSON, "make", name="example", site=SITE, user=USER)["ok"]
    assert call(y, OTHER, "make", name="example", site=SITE, user=USER)["ok"]
    assert call(y, PERSON, "make", name="example", site=SITE, user=USER) == {"ok": False, "line": words.LOGIN_TAKEN.format(name="example")}
    assert [x["made"] for x in call(y, OWNER)["logins"]] == [""]
    assert [x["made"] for x in call(y, PERSON)["logins"]] == [PERSON] and [x["made"] for x in call(y, OTHER)["logins"]] == [OTHER]
    mine, theirs = kept(tmp_path, PERSON)["password"], kept(tmp_path, OTHER)["password"]
    assert len({PASSWORD, mine, theirs}) == 3 and json.loads((tmp_path / "private" / "secrets" / "example.login").read_text())["password"] == PASSWORD
    for room, pw, not_pw in ((PERSON, mine, theirs), (OTHER, theirs, mine)):
        text = (tmp_path / "private" / "secrets" / "rooms" / room / logins.ENV).read_text()
        assert pw in text and not_pw not in text and PASSWORD not in text
    assert set(logins.passwords(y.private)) == {PASSWORD, mine, theirs}


def test_the_secrets_file_carries_each_value_unchanged_and_a_link_in_the_rooms_place_takes_nothing(y, tmp_path):
    """A value is quoted by the first quote it does not hold, so dotenv reads it back as it is; one no quote can carry is
    left out with its login. A link where a room's folder goes is refused, nothing written through it."""
    assert [logins.dotenv(v) for v in ("a#b c", "it's", "it's \"x\"", "a'b\"c`d")] == ["'a#b c'", '"it\'s"', "`it's \"x\"`", None]
    assert logins.dotenv("it's a\\b") == "`it's a\\b`" and logins.env("a-b-2", "password") == "A_B_2_PASSWORD"
    (tmp_path / "elsewhere").mkdir()
    rooms = tmp_path / "private" / "secrets" / "rooms"
    rooms.mkdir(parents=True)
    (rooms / PERSON).symlink_to(tmp_path / "elsewhere")
    assert call(y, PERSON, "make", name="example", site=SITE, user=USER) == {"ok": False, "line": words.LOGIN_UNWRITTEN}
    assert list((tmp_path / "elsewhere").iterdir()) == [] and logins.rooms(y.private) == []


def test_a_room_whose_name_breaks_the_login_name_rule_has_its_passwords_looked_for_by_the_seen_tool_and_the_doctor(y, tmp_path):
    """A room's name is rooms.toml's, never held to the login-name rule: a person's room named with capitals, an underscore,
    a dot, a space, past 41 characters or with a dot first keeps its logins in a folder of that name, and each password
    there is one the doctor looks for and the seen tool refuses. Before, passwords read only folders whose name kept the
    rule, so these were never looked for."""
    names = ("Person_Room", "person.room", "Person Room", "p" * 45, ".person-room")
    for i, room in enumerate(names):
        y.room_confs[room], y.rooms[room] = {**y.room_confs[PERSON], "people": [40 + i]}, y.rooms[PERSON]
        assert call(y, room, "make", name="example", site=SITE, user=USER)["ok"], room
    made = {kept(tmp_path, room)["password"] for room in names}
    assert len(made) == len(names) and logins.rooms(y.private) == sorted(names)
    assert set(logins.passwords(y.private)) == made and made <= set(doctor.kept(y.private))
    pic = picture(tmp_path, PERSON, "m-1")
    for pw in made:
        r = asyncio.run(y.tool_seen(PERSON, str(pic), f"EX-42\nthe note says {pw}", "a note"))
        assert r == {"ok": False, "error": words.SEEN_SECRET.format(n=2, part="text", kind=doctor.SAVED)}
    assert not pic.with_name("photo.seen.txt").exists()


def test_a_room_whose_name_is_no_folder_of_its_own_keeps_no_logins_and_never_reaches_the_owners(y, tmp_path):
    """A person's room named "", "." or "..", or with a slash or a NUL in it, would have listed and made logins in the
    owner's own folder, loose in secrets/rooms or inside another room's folder, where passwords never looks: its every call
    is refused, nothing is written, and logins.own names no path for it."""
    assert logins.save(y.private, "example", SITE, USER, PASSWORD)["ok"]
    assert call(y, PERSON, "make", name="example", site=SITE, user=USER)["ok"]
    files = sorted((tmp_path / "private").rglob("*"))
    for room in ("", ".", "..", f"{PERSON}/x", "../secrets", "a\0b"):
        y.room_confs[room], y.rooms[room] = {**y.room_confs[PERSON], "people": [41]}, y.rooms[PERSON]
        for op in ("", "make"):
            assert call(y, room, op, name="example-two", site=SITE, user=USER) == {"ok": False, "line": words.LOGINS_ROOM_NAME}, room
        if room:
            with pytest.raises(ValueError):
                logins.own(y.private, room)
    assert sorted((tmp_path / "private").rglob("*")) == files and [x["made"] for x in call(y, OWNER)["logins"]] == [""]


def said_lines(y, monkeypatch):
    """The machine room's lines, kept as jobs.alert would post them."""
    out: list[str] = []

    async def alert(job, line, run_id, room=""):
        out.append(line)
        return []
    monkeypatch.setattr(y.jobs, "alert", alert)
    return out


def test_a_browser_file_that_is_a_folder_refuses_the_make_with_its_why_and_the_same_make_succeeds_once_it_is_gone(y, tmp_path, monkeypatch):
    """Need 160's second cold read, F1 and F2: browser.env made a folder (a container's bind of a missing file makes one).
    Before, the login was written, the folder refused browser.env, and the line said not saved while the login stayed on
    disk, so the retry was refused as taken. Now the make writes no login beside it and says why, the list stays empty, the
    machine room hears it once, and once the folder is gone the same make succeeds."""
    told = said_lines(y, monkeypatch)
    env = tmp_path / "private" / "secrets" / "rooms" / PERSON / logins.ENV
    env.mkdir(parents=True)
    for _ in range(2):
        assert call(y, PERSON, "make", name="example", site=SITE, user=USER) == {"ok": False, "line": words.LOGIN_BROWSER_FOLDER}
    assert sorted(p.name for p in env.parent.iterdir()) == [logins.ENV] and call(y, PERSON)["logins"] == []
    assert told == [f"{words.WORKING} " + words.BROWSER_FOLDER.format(rooms=PERSON)] and logins.passwords(y.private) == ()
    env.rmdir()
    made = call(y, PERSON, "make", name="example", site=SITE, user=USER)
    assert made["ok"] and f"EXAMPLE_PASSWORD='{kept(tmp_path, PERSON)['password']}'" in env.read_text()
    assert [x["name"] for x in call(y, PERSON)["logins"]] == ["example"] and len(told) == 1


def test_a_browser_file_that_cannot_be_written_takes_the_login_back_out_or_says_it_is_saved_without_one(y, tmp_path, monkeypatch):
    """A make is the login and its browser.env, or neither: when the file cannot be written (a full disk stood in), the
    login just written is taken back out, the line says not saved and why, nothing is listed or looked for, and the retry
    makes it. When taking it back fails too (its folder refusing the removal), the line says exactly that: kept, its
    browser file not, and what fixes it; the next make writes browser.env with both."""
    real, folder = logins.browser, tmp_path / "private" / "secrets" / "rooms" / PERSON
    refusals = ["full"]

    def standin(private, room, alone=None):
        if not refusals:
            return real(private, room, alone)
        if refusals.pop(0) == "locked":
            folder.chmod(0o500)                         # the folder takes no removal now
        raise OSError(errno.ENOSPC, "no space left on the device")
    monkeypatch.setattr(logins, "browser", standin)
    assert call(y, PERSON, "make", name="example", site=SITE, user=USER) == {"ok": False, "line": words.LOGIN_BROWSER_UNWRITTEN}
    assert not list(folder.glob("*.login")) and call(y, PERSON)["logins"] == [] and logins.passwords(y.private) == ()
    assert call(y, PERSON, "make", name="example", site=SITE, user=USER)["ok"]
    refusals.append("locked")
    try:
        half = call(y, PERSON, "make", name="example-two", site=SITE, user=USER)
    finally:
        folder.chmod(0o700)
    assert half == {"ok": False, "name": "example-two", "line": words.LOGIN_HALF.format(name="example-two")}
    assert "EXAMPLE_TWO_PASSWORD" not in (folder / logins.ENV).read_text() and (folder / "example-two.login").exists()
    assert call(y, PERSON, "make", name="example-three", site=SITE, user=USER)["ok"]
    text = (folder / logins.ENV).read_text()
    assert all(f"{n}_PASSWORD='{kept(tmp_path, PERSON, n.lower().replace('_', '-'))['password']}'" in text
               for n in ("EXAMPLE", "EXAMPLE_TWO", "EXAMPLE_THREE"))


def test_the_daemons_start_makes_each_person_rooms_browser_file_before_any_browser_and_never_writes_over_one(tmp_path, monkeypatch):
    """yerkd's start as it runs: the person's room gets its browser.env, an empty 0600 file in its 0700 folder, before any
    room's process (so before its browser, which stops on a missing file); an owner room gets none, a file already there
    is never written over, a folder there is said once in the machine room and named by the doctor."""
    d, _ = run_discord(tmp_path, monkeypatch, f"owner = {DISCORD_OWNER}\n")
    room, owner = next(n for n in d.rooms if not d.owner(n)), [n for n in d.room_confs if d.owner(n)]
    folder = d.private / "secrets" / "rooms" / room
    env = folder / logins.ENV
    assert env.read_text() == "" and stat.S_IMODE(env.stat().st_mode) == 0o600
    assert all(stat.S_IMODE(f.stat().st_mode) == 0o700 for f in (folder, folder.parent))
    assert owner and logins.rooms(d.private) == [room] and not (d.private / "secrets" / logins.ENV).exists()
    assert all(r.rp is None for r in d.rooms.values())             # no room's process yet, so no browser either
    env.write_text("KEPT='as it was'\n")
    assert asyncio.run(d.browsers()) == "" and env.read_text() == "KEPT='as it was'\n"
    env.unlink()
    env.mkdir()
    line = f"{words.WORKING} " + words.BROWSER_FOLDER.format(rooms=room)
    assert asyncio.run(d.browsers()) == line and asyncio.run(d.browsers()) == ""     # once
    doc = [x for x in doctor.run(d.private, d.state, dry=True) if "browser.env" in x]
    assert doc == [f"{words.NOT_DONE} " + words.BROWSER_FOLDER_DOCTOR.format(room=room)]


def test_two_makes_at_once_in_one_room_both_end_in_its_browser_file(y, tmp_path, monkeypatch):
    """Two makes in one room whose browser.env writes would cross: the first's write held open (a stand-in for a slow disk)
    after it read the room's logins, the second made meanwhile. Under the room's one lock the second waits and writes the
    file from both; without it the first's write landed last and left the second's login out of the file."""
    real, held, second_done = logins.dotenv, threading.Event(), threading.Event()

    def slow(value):
        if not held.is_set():                            # the first make's write, held open until the second ran or 1.5 s
            held.set()
            second_done.wait(1.5)
        return real(value)
    monkeypatch.setattr(logins, "dotenv", slow)

    def second():
        held.wait(30)
        try:
            return logins.make(y.private, "second", SITE, USER, PERSON, mine=PERSON)
        finally:
            second_done.set()
    with ThreadPoolExecutor(2) as pool:
        first, other = pool.submit(logins.make, y.private, "first", SITE, USER, PERSON, mine=PERSON), pool.submit(second)
        assert first.result(60)["ok"] and other.result(60)["ok"]
    text = (tmp_path / "private" / "secrets" / "rooms" / PERSON / logins.ENV).read_text()
    assert [x.split("=", 1)[0] for x in text.splitlines()] == ["FIRST_USER", "FIRST_PASSWORD", "SECOND_USER", "SECOND_PASSWORD"]


def test_a_made_logins_line_whose_browser_did_not_start_again_says_it_types_from_the_next_turn_never_in_this_one():
    """Need 160's second cold read, F3: the browser reads browser.env at its own start alone; the old line had the room type
    it and stop if the name came out, after which a sign-up could go out with the name as its password. Since need 196 a
    make starts the browser again (test_logins_now); when it could not, the process closes as the turn ends, and the line
    keeps the room from typing it in this one. The whole line, pinned at its widest: the longest name the rule takes, a
    host of 253 characters and a user of the most characters a user takes."""
    name, host = "n" * 41, ".".join(["h" * 63] * 3 + ["h" * 53, "example"])
    user, u, pw = "u" * logins.MOST, "N" * 41 + "_USER", "N" * 41 + "_PASSWORD"
    assert len(host) == 253 and logins.site(host) == host and logins.NAME.fullmatch(name)
    line = words.LOGIN_MADE_NEXT.format(name=name, site=host, user=user, user_env=u, password_env=pw, why=words.LOGIN_NO_READER)
    assert line == (
        f"login {name} made for {host}, user {user}, kept in this room's own secrets: its password is new, and no list, "
        f"card or file of Yerk's holds it. This room's browser reads its secrets only when it starts, and it did not start "
        f"again with this login now (none of this room's add-ons is known to read its browser.env), so it types this login from this "
        f"room's next turn, never in this one: this room's process closes as this turn ends, and the next message or job "
        f"starts it again with the login. So do not type it now and send no sign-up with it now: finish the sign-up then, "
        f"typing {pw} as the text into each password field of {host}'s own form, its confirm field too, and {u} into the "
        f"user field. The browser types the value in its place wherever you ask, so type it only there; it blanks the "
        f"value's exact text in what it says back, not a page's own copies, so on that page read its text, never a "
        f"screenshot, a script's result or a request's details.")
    assert len(line) == 2070 and "seen by no one" not in line and "in no reply" not in line and "\n" not in line
