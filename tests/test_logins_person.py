"""Checks a person's own login, saved by their own word: /login, in a person's room's own channel, from a person the room
answers, saves a login they already have as that room's own, in the secrets no room reads, and writes it to the room's
browser.env, so the room's browser signs in with it by name and no room, reply or log line holds the password; the room's
process then closes, so its browser reads the file at the room's next turn. This is need 166. The wall the ask hit: a
person's room, offered a login its person already had for a site whose sign-in takes a password alone, had no way to take
it: the logins tool makes new logins with drawn passwords only, the form browser types no password, /login was the
owner's alone, and a password sent in a message stays in the chat. Every name, site, user and room here is a placeholder."""
import asyncio
import json
import logging
import stat
from types import SimpleNamespace as NS

import pytest
from test_logins import PASSWORD
from test_logins_own import y as own_y  # noqa: F401  (own_y: test_logins_own's daemon, an owner room and rooms answering 31 and 32)
from test_slash import FAKE, OWNER, STRANGER, Bot, Chan, It

from yerk_ai import logins, mcp_server, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd

ROOM, OWNERS = "person-room", "example-room"        # a person's room, and an owner room
ROOM_CH, WATCHED_CH, OWNER_CH = 51, 52, 11          # the person's room's own channel, the one it watches, the owner room's
PERSON, OTHER = 31, 32                              # the room's person, and one the owner room's channel lists
SITE = "social.example.com"
USER = "@".join(("member", "example.org"))          # an address, put together here: the repository holds none
NEW = "pw-Fake-8-placeholder"                       # the person's changed password
PICKED = "notes-9-placeholder"                       # a password a person picked


@pytest.fixture
def y(tmp_path, monkeypatch):
    """The example daemon with its owner room and a person's room, its private folder's secrets in the test's folder."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.private = tmp_path / "private"
    d.room_confs[ROOM] = {**d.room_confs[OWNERS], "privacy": "family", "people": [PERSON]}
    return d


def wire(y):
    """Both rooms behind the adapter, as run_discord wires them: the person's room in its own channel, watching another,
    answering its person; the owner room's channel listing one too, as only the adapter's map could."""
    chans = {ROOM: Chan(), OWNERS: Chan()}
    rooms = {n: y.add_room(n, c) for n, c in chans.items()}
    dc = DiscordChannel("token", OWNER, [], y.ledger, client=Bot({ROOM_CH: 1, WATCHED_CH: 1, OWNER_CH: 1}), daemon=y)
    dc.add_room(ROOM_CH, rooms[ROOM], WATCHED_CH, people=frozenset({PERSON}))
    dc.add_room(OWNER_CH, rooms[OWNERS], people=frozenset({OTHER}))
    return dc, rooms, chans


def slash(dc, who=PERSON, channel=ROOM_CH, command="login", **over):
    """/login as Discord hands it over, its four parts the command's options (name and user are its own here)."""
    it = It(command, user=who, channel=channel)
    options = {"name": "example", "site": f"https://www.{SITE}/login", "user": USER, "password": PASSWORD, **over}
    it.data["options"] = [{"name": k, "type": 3, "value": v} for k, v in options.items()]
    asyncio.run(dc.on_interaction(it))
    return it.said


def folder(tmp_path):
    return tmp_path / "private" / "secrets" / "rooms" / ROOM


def test_the_wall_a_person_saves_their_own_login_in_their_room_and_its_browser_signs_in_with_it_by_name_unseen(y, tmp_path, caplog):
    """The ask's wall, walked: the person types /login in their own room; the login is the room's own (0600 in 0700
    folders), never beside the owner's, its browser.env holds its two parts by name, and the answer, seen by the person
    alone, names the login, its site and its user, never the password. The room's process closes, so its browser starts
    again on the file; no turn ran, nothing reached either channel and no log line holds the password."""
    dc, rooms, chans = wire(y)
    caplog.set_level(logging.DEBUG)
    closed: list[bool] = []
    rooms[ROOM].rp = NS(close=lambda: closed.append(True), session_id="s-1")     # the room's process, its browser with it
    said = slash(dc)
    line = words.LOGIN_SAVED_OWN.format(name="example", site=SITE, user=USER) + "\n" + words.LOGIN_OWN_NEXT
    assert said == [("message", f"{words.DONE} {line}", True)]
    kept = json.loads((folder(tmp_path) / "example.login").read_text())
    assert (kept["site"], kept["user"], kept["password"]) == (SITE, USER, PASSWORD) and "made" not in kept
    env = folder(tmp_path) / logins.ENV
    assert env.read_text() == f"EXAMPLE_USER='{USER}'\nEXAMPLE_PASSWORD='{PASSWORD}'\n"
    for f in (folder(tmp_path) / "example.login", env):
        assert stat.S_IMODE(f.stat().st_mode) == 0o600
    for d in (folder(tmp_path), folder(tmp_path).parent, folder(tmp_path).parent.parent):
        assert stat.S_IMODE(d.stat().st_mode) == 0o700
    assert sorted(p.name for p in folder(tmp_path).iterdir()) == [logins.ENV, "example.login"]    # no temporary file beside them
    assert not (tmp_path / "private" / "secrets" / "example.login").exists()                       # never the owner's
    assert closed == [True] and rooms[ROOM].rp is None and not rooms[ROOM].stale
    assert not rooms[ROOM].busy and all(c.replies == [] and c.notified == [] for c in chans.values())
    assert PASSWORD not in json.dumps(said) and PASSWORD not in caplog.text and "Fake-7" not in caplog.text
    listed = asyncio.run(y.tool_logins(ROOM))
    assert [(x["name"], x["site"], x["made"]) for x in listed["logins"]] == [("example", SITE, "")]
    assert listed["line"] == words.LOGINS_LISTED_OWN.format(n=1, names=f"example ({SITE}: EXAMPLE_USER, EXAMPLE_PASSWORD)")
    assert PASSWORD not in json.dumps(listed) and USER not in json.dumps(listed)
    assert asyncio.run(y.tool_logins(OWNERS))["logins"] == [] and logins.passwords(y.private) == ()     # the owner's seen and doctor
    assert logins.passwords(y.private, ROOM) == (PASSWORD,)                                         # its own room's seen


def test_the_same_name_again_is_the_persons_new_password_and_a_running_turn_keeps_its_process_until_its_end(y, tmp_path):
    """A changed password: the same name saved again replaces the room's own login and its browser.env line, as the owner's
    /login replaces theirs. With a turn running, the process is not closed under it: it closes at the turn's end (stale), and
    the answer says the browser has the login once that answer is done."""
    dc, rooms, _ = wire(y)
    assert slash(dc)[0][1].startswith(words.DONE)
    rooms[ROOM].busy = True                              # a turn running
    try:
        said = slash(dc, password=NEW)
        assert rooms[ROOM].stale is True
    finally:
        rooms[ROOM].busy = False
    line = words.LOGIN_REPLACED_OWN.format(name="example", site=SITE, user=USER) + "\n" + words.LOGIN_OWN_AFTER
    assert said == [("message", f"{words.DONE} {line}", True)]
    assert json.loads((folder(tmp_path) / "example.login").read_text())["password"] == NEW
    assert (folder(tmp_path) / logins.ENV).read_text() == f"EXAMPLE_USER='{USER}'\nEXAMPLE_PASSWORD='{NEW}'\n"
    assert logins.passwords(y.private, ROOM) == (NEW,)


def test_only_a_person_the_room_answers_in_its_own_channel_saves_one_and_every_other_command_stays_the_owners(y, tmp_path):
    """Who and where: someone the room does not answer, a person in an owner room's channel (whose logins are the owner's),
    the person in the channel the room watches and anyone outside a room are refused as before, nothing written. Every
    other command stays the owner's alone, and the owner's own /login in the person's room saves the owner's login, as
    before, never the room's."""
    dc, _, _ = wire(y)
    cases = [({"who": STRANGER}, words.NOT_OWNER), ({"who": OTHER}, words.NOT_OWNER), ({"who": OTHER, "channel": OWNER_CH}, words.NOT_OWNER),
             ({"channel": WATCHED_CH}, words.WATCHED.format(room=ROOM, own=ROOM_CH)), ({"channel": 99}, words.NOT_OWNER)]
    for kw, why in cases:
        assert slash(dc, **kw) == [("message", f"{words.NOT_DONE} {why}", True)], kw
    for command in ("card", "saved", "model", "effort", "fast", "new", "stop", "status", "setup"):
        assert slash(dc, command=command) == [("message", f"{words.NOT_DONE} {words.NOT_OWNER}", True)], command
    assert not (tmp_path / "private" / "secrets").exists()
    said = slash(dc, who=OWNER)
    assert said == [("message", f"{words.DONE} " + words.LOGIN_SAVED.format(name="example", site=SITE, user=USER), True)]
    assert (tmp_path / "private" / "secrets" / "example.login").exists() and not folder(tmp_path).exists()


def test_a_persons_login_is_refused_as_the_owners_is_and_a_room_with_no_folder_of_its_own_keeps_none(y, tmp_path):
    """The owner's refusals hold for a person's /login (a bad name, a site that is no host, an empty or multi-line part, a
    link in its place), nothing written; and the daemon saves none for a room that is the owner's or whose name is no
    folder of its own, whoever asks."""
    dc, _, _ = wire(y)
    bad = [({"name": "Bad Name"}, words.LOGIN_NAME), ({"site": "localhost"}, words.LOGIN_SITE), ({"password": ""}, words.LOGIN_EMPTY),
           ({"password": "a\nb"}, words.LOGIN_EMPTY), ({"user": " "}, words.LOGIN_EMPTY)]
    for over, line in bad:
        assert slash(dc, **over) == [("message", f"{words.NOT_DONE} {line}", True)], over
    assert not list(folder(tmp_path).glob("*.login"))
    (folder(tmp_path) / "example.login").symlink_to(tmp_path / "elsewhere")
    assert slash(dc) == [("message", f"{words.NOT_DONE} " + words.LOGIN_LINK.format(name="example"), True)]
    assert not (tmp_path / "elsewhere").exists()
    for room in ("..", f"{ROOM}/x", OWNERS, "no-such-room"):
        if room not in (OWNERS, "no-such-room"):
            y.room_confs[room], y.rooms[room] = dict(y.room_confs[ROOM]), y.rooms[ROOM]
        r = asyncio.run(y.login_save(room, "example-two", SITE, USER, PASSWORD, person=PERSON))
        assert r == {"ok": False, "line": words.LOGIN_OWN_ROOM}, room
    assert not list((tmp_path / "private").rglob("example-two*"))


def test_a_browser_file_that_cannot_take_it_leaves_the_rooms_logins_as_they_were(y, tmp_path, monkeypatch):
    """The login and its browser.env, or neither, as a make's: a folder at browser.env refuses it, nothing written beside
    it; a browser.env that cannot be written puts a replaced login back as it was and takes a new one back out, the person
    told not saved; when taking it back out fails too, the answer says it is kept and its browser file not."""
    dc, _, _ = wire(y)
    (folder(tmp_path) / logins.ENV).mkdir(parents=True)
    assert slash(dc) == [("message", f"{words.NOT_DONE} {words.LOGIN_OWN_FOLDER}", True)]
    assert sorted(p.name for p in folder(tmp_path).iterdir()) == [logins.ENV]
    (folder(tmp_path) / logins.ENV).rmdir()
    assert slash(dc)[0][1].startswith(words.DONE)
    real, refusals = logins.browser, []

    def standin(private, room, alone=None):
        if not refusals:
            return real(private, room, alone)
        if refusals.pop(0) == "locked":
            folder(tmp_path).chmod(0o500)                # the folder takes no removal now
        raise OSError(28, "no space left on the device")
    monkeypatch.setattr(logins, "browser", standin)
    refusals.append("full")
    assert slash(dc, password=NEW) == [("message", f"{words.NOT_DONE} {words.LOGIN_OWN_UNWRITTEN}", True)]
    assert json.loads((folder(tmp_path) / "example.login").read_text())["password"] == PASSWORD     # put back as it was
    refusals.append("full")
    assert slash(dc, name="example-two") == [("message", f"{words.NOT_DONE} {words.LOGIN_OWN_UNWRITTEN}", True)]
    assert not (folder(tmp_path) / "example-two.login").exists()                                       # taken back out
    assert (folder(tmp_path) / logins.ENV).read_text() == f"EXAMPLE_USER='{USER}'\nEXAMPLE_PASSWORD='{PASSWORD}'\n"
    refusals.append("locked")
    try:
        half = slash(dc, name="example-three")
    finally:
        folder(tmp_path).chmod(0o700)
    assert half == [("message", f"{words.NOT_DONE} " + words.LOGIN_OWN_HALF.format(name="example-three"), True)]
    assert sorted(p.name for p in folder(tmp_path).glob("*.login")) == ["example-three.login", "example.login"]


def test_the_room_hears_the_way_in_its_logins_tool_and_its_list_and_the_person_reads_each_answer_at_phone_width(y):
    """The room meets the way where it looks: the `logins` tool's own words, before any call, and the list's line for a site
    with no login of the room's both say a login the person has is theirs to save with /login in their room, never in a
    message. The person's every answer reads state first at phone width, with no em dash."""
    wire(y)
    tools = asyncio.run(mcp_server.build(object(), 0, None).list_tools())
    said = next(t.description for t in tools if t.name == "logins")
    assert "A login a person already has is theirs to save with /login in their own room, never in a message." in " ".join(said.split())
    r = asyncio.run(y.tool_logins(ROOM, site=f"https://{SITE}/login"))
    assert r == {"ok": True, "logins": [], "line": words.LOGINS_NONE_THERE_OWN.format(site=SITE)}
    assert all("/login in this room" in x and "never for a password in a message" in x for x in (r["line"], words.LOGINS_NONE_OWN))
    parts = {"name": "example", "site": "example.com", "user": "member"}
    answers = [f"{words.DONE} " + words.LOGIN_SAVED_OWN.format(**parts) + "\n" + words.LOGIN_OWN_NEXT,
               f"{words.DONE} " + words.LOGIN_REPLACED_OWN.format(**parts) + "\n" + words.LOGIN_OWN_AFTER,
               *(f"{words.NOT_DONE} {x}" for x in (words.LOGIN_OWN_ROOM, words.LOGIN_OWN_FOLDER, words.LOGIN_OWN_UNWRITTEN,
                                                    words.LOGIN_OWN_HALF.format(name="example")))]
    for text in answers:
        assert all(words.width(x) <= words.PHONE for x in text.splitlines()) and "—" not in text, text


def test_a_value_its_browser_file_cannot_carry_and_a_room_of_several_people_are_refused_before_anything_is_written(y, tmp_path):
    """A user or a password holding ' ` and " (or ' ` and a backslash) has no dotenv line that carries it (logins.dotenv), so
    the room's browser could never type it: refused in its own words, nothing kept, browser.env as it was, never a "saved"
    whose browser signs in with nothing. A room answering more than one person would have its browser type one person's
    login for any of them: a person's /login there is refused too, nothing written."""
    dc, rooms, _ = wire(y)
    for over in ({"password": "Ab1'x`y\"z-placeholder"}, {"password": "Ab1'x`y\\z-placeholder"}, {"user": "me'`\"x"}):
        assert slash(dc, **over) == [("message", f"{words.NOT_DONE} {words.LOGIN_OWN_QUOTES}", True)], over
    assert not list(folder(tmp_path).glob("*.login")) and (folder(tmp_path) / logins.ENV).read_text() == ""
    r = logins.save(y.private, "example", SITE, USER, "Ab1'x`y\"z-placeholder", room=ROOM)
    assert r == {"ok": False, "line": words.LOGIN_OWN_QUOTES} and not list(folder(tmp_path).glob("*.login"))
    y.room_confs[ROOM]["people"] = [PERSON, OTHER]
    dc.answer(ROOM, frozenset({PERSON, OTHER}))
    assert slash(dc) == [("message", f"{words.NOT_DONE} {words.LOGIN_OWN_SHARED}", True)]
    assert slash(dc, who=OTHER) == [("message", f"{words.NOT_DONE} {words.LOGIN_OWN_SHARED}", True)]
    assert not list(folder(tmp_path).glob("*.login"))
    for text in (words.LOGIN_OWN_QUOTES, words.LOGIN_OWN_SHARED):
        assert all(words.width(x) <= words.PHONE for x in f"{words.NOT_DONE} {text}".splitlines()) and "—" not in text, text


def test_a_persons_own_login_is_typed_only_while_the_room_answers_them_alone(y, tmp_path):
    """A person's login stayed in browser.env when the owner later had the room answer someone else too, or instead, so its
    browser typed that person's own password for them, unsaid. Now browser.env holds it back from then on (the people
    tool's line names it, a make leaves it out, a start with rooms.toml's people does too) and types it again once the
    room answers that person alone; a login the room made stays typed for whoever it answers."""
    wire(y)
    env = tmp_path / "private" / "secrets" / "rooms" / ROOM / logins.ENV
    assert asyncio.run(y.login_save(ROOM, "example", SITE, USER, PASSWORD, person=PERSON))["ok"]
    assert asyncio.run(y.tool_logins(ROOM, "make", "made", "jobs.example.com", "member", 16, True))["ok"]
    assert PASSWORD in env.read_text() and "MADE_PASSWORD" in env.read_text()
    for now in ([PERSON, OTHER], [OTHER]):                   # a second person added, then another in the person's place
        y.room_confs[ROOM]["people"] = now
        line = y.relogin(ROOM)
        assert PASSWORD not in env.read_text() and "EXAMPLE_" not in env.read_text() and "MADE_PASSWORD" in env.read_text()
        assert line == words.PEOPLE_LOGINS_HELD.format(names="example") and PASSWORD not in line
        assert asyncio.run(y.tool_logins(ROOM, "make", f"made-{len(now)}", "jobs.example.com", "member", 16, True))["ok"]
        assert PASSWORD not in env.read_text()
    y.room_confs[ROOM]["people"] = [PERSON]                  # that person alone again: typed again, nothing held
    assert y.relogin(ROOM) == "" and PASSWORD in env.read_text()
    y.room_confs[ROOM]["people"] = [PERSON, OTHER]           # rooms.toml lists a second one at a start, before any process
    assert asyncio.run(y.browsers()) == "" and PASSWORD not in env.read_text() and "MADE_PASSWORD" in env.read_text()
    assert not asyncio.run(y.login_save(ROOM, "example", SITE, USER, NEW, person=PERSON))["ok"]     # and no save meanwhile
    assert json.loads((env.parent / "example.login").read_text())["by"] == PERSON


def test_judge_a_make_in_a_room_answering_two_never_types_a_persons_login(own_y, tmp_path):  # noqa: F811
    """Y09-make-first-person: a make while the room answers two people leaves the person's login out of browser.env,
    whichever of the two the room's set of people lists first (OTHER's person, 32, comes first beside 33 or 31)."""
    from test_logins_own import OTHER
    y = own_y
    assert asyncio.run(y.login_save(OTHER, "example", SITE, USER, PICKED, person=32))["ok"]
    env = tmp_path / "private" / "secrets" / "rooms" / OTHER / logins.ENV
    for i, newcomer in enumerate((33, 31)):
        y.room_confs[OTHER]["people"] = [32, newcomer]
        y.relogin(OTHER)
        assert asyncio.run(y.tool_logins(OTHER, "make", f"made-{i}", "jobs.example.com", "member", 16, True))["ok"]
        assert PICKED.encode() not in env.read_bytes(), newcomer


def test_a_password_a_person_picks_is_looked_for_in_their_room_alone_never_in_the_owners(y, tmp_path):
    """A person's own password may be any text of theirs, an address's start or a date: it joined the values every room's
    `seen` refuses and the doctor marks red in the owner's memory (and its scrub rewrites). Now it is looked for in that
    person's room alone; the owner's own and a drawn one are looked for everywhere, as before."""
    from yerk_ai import doctor
    wire(y)
    assert asyncio.run(y.login_save(ROOM, "common", SITE, USER, "https://www", person=PERSON))["ok"]
    assert asyncio.run(y.tool_logins(ROOM, "make", "made", "jobs.example.com", "member", 16, True))["ok"]
    drawn = json.loads((tmp_path / "private" / "secrets" / "rooms" / ROOM / "made.login").read_text())["password"]
    line = {"text": "the page is at https://www.example.org/a", "shows": "a page"}
    assert doctor.first_secret(line, doctor.kept(y.private)) is None
    assert doctor.first_secret(line, doctor.kept(y.private, OWNERS)) is None
    assert doctor.first_secret(line, doctor.kept(y.private, ROOM)) == ("text", 1, "saved password")
    assert drawn in doctor.kept(y.private) and drawn in doctor.kept(y.private, ROOM)
    day = tmp_path / "day.md"
    day.write_text("- 2026-12-10 09:00 owner: read https://www.example.org/a later\n")
    assert doctor.scan(day, None, doctor.kept(y.private)) == []


def test_judge_the_owners_own_saved_password_is_looked_for_in_every_room(own_y, tmp_path):  # noqa: F811
    """L21-owner-pw-not-in-person-rooms: the owner's own /login password stays in every room's seen refusal, a person's
    room's too, as on main."""
    from test_logins_own import OTHER, OWNER, PERSON
    y = own_y
    owner_pw = "Owner-Placeholder-77!"
    assert logins.save(y.private, "owners", "example.com", "someone", owner_pw)["ok"]
    for room in (OWNER, PERSON, OTHER):
        assert owner_pw in doctor_kept(y, room), room


def doctor_kept(y, room):
    from yerk_ai import doctor
    return doctor.kept(y.private, "" if y.owner(room) else room)
