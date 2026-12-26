"""Checks that a login a person's room just made types in the same sitting: the make starts the room's browser again in its
live process, by Claude Code's own control request (mcp_reconnect), so the browser reads the room's browser.env as the make
left it and the room types the new login in the conversation that made it; when the browser cannot start again, the
process closes as the turn ends and the line says the login types from the room's next turn. This is need 196. The wall the
ask hit: a person's room made logins for site sign-ups and was told its browser reads its secrets only when it starts, so
it could finish none of those sign-ups in the conversation that made them, and each waited hours for the room's process to
close and start again. Every name, site, user and room here is a placeholder."""
import asyncio
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from yerk_ai import engine, logins, words
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomSpec
from fake_channel import ConsoleChannel
from helpers import Driven, ask

FAKE = Path(__file__).with_name("fake_claude.py")
OWNER, ROOM = "example-room", "person-room"
SITE = "jobs.example.com"
USER = "@".join(("applicant", "example.org"))       # an address, put together here: the repository holds none


def browser_table(private: Path, room: str = ROOM) -> dict:
    """A person's room's form browser as need 160's upgrade starts it: its browser.env as its secrets file."""
    return {"command": "npx", "args": ["@playwright/mcp", "--secrets", str(private / "secrets" / "rooms" / room / logins.ENV),
                                       "--image-responses", "omit"]}


@pytest.fixture
def y(tmp_path, monkeypatch):
    """The example daemon with its owner room and a person's room whose browser reads its browser.env, beside an add-on
    that reads no such file, each room behind a console channel; the room's process is the fake Claude Code's."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_ASKS", str(tmp_path / "asks.jsonl"))
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.private = tmp_path / "private"
    d.room_confs[ROOM] = {**d.room_confs[OWNER], "privacy": "family", "people": [31],
                          "mcp": {"browser": browser_table(d.private), "notes": {"command": "notes-mcp", "args": ["--folder", "notes"]}}}
    for room in (OWNER, ROOM):
        d.add_room(room, ConsoleChannel())
    yield d
    for room in d.rooms.values():
        if room.rp is not None:
            room.rp.close()


def until(test, timeout=15.0):
    end = time.monotonic() + timeout
    while not test():
        assert time.monotonic() < end, "never happened"
        time.sleep(0.02)


def asked(tmp_path) -> list[dict]:
    """Each control request the fake Claude Code was sent, in order."""
    f = tmp_path / "asks.jsonl"
    return [json.loads(x)["request"] for x in f.read_text().splitlines()] if f.is_file() else []


def make(y, name="example-jobs"):
    return asyncio.run(y.tool_logins(ROOM, "make", name=name, site=f"https://{SITE}/careers/apply?job=1", user=USER))


def lines(name="example-jobs", why=""):
    parts = {"name": name, "site": SITE, "user": USER, "user_env": logins.env(name, "user"), "password_env": logins.env(name, "password")}
    return words.LOGIN_MADE_NEXT.format(why=why, **parts) if why else words.LOGIN_MADE_NOW.format(**parts)


def test_the_wall_a_made_login_types_in_the_same_sitting_its_browser_started_again_mid_turn(y, tmp_path, monkeypatch):
    """The ask's wall, walked: a turn is running in the person's room when it makes a login; the room's browser, the add-on
    that names its browser.env, is started again in that same process by Claude Code's mcp_reconnect, after the file holds
    the login, and the other add-on is left alone. The line says the login types now, on pages opened again; the turn goes
    on to its own answer, the control answer never one of its events, and the process stays the room's, never closed."""
    monkeypatch.setenv("FAKE_CLAUDE_KEEP_ALIVE", "2")
    room = y.rooms[ROOM]
    room._start(y.accounts[0])
    rp, turn = room.rp, []
    running = threading.Thread(target=lambda: turn.append(ask(rp, "KEEP_ALIVE fill the sign-up form", timeout=20)))
    running.start()
    until(lambda: rp.keep_alive > 0)                                 # mid-turn: the turn is streaming
    made = make(y)
    running.join(20)
    assert made == {"ok": True, "name": "example-jobs", "site": SITE, "user": USER, "line": lines(), "restarted": True}
    assert [a for a in asked(tmp_path) if a["subtype"] == "mcp_reconnect"] == [{"subtype": "mcp_reconnect", "serverName": "browser"}]
    pw = json.loads((tmp_path / "private" / "secrets" / "rooms" / ROOM / "example-jobs.login").read_text())["password"]
    assert (tmp_path / "private" / "secrets" / "rooms" / ROOM / logins.ENV).read_text() == (
        f"EXAMPLE_JOBS_USER='{USER}'\nEXAMPLE_JOBS_PASSWORD='{pw}'\n")
    assert pw not in json.dumps(made)
    (t,) = turn
    assert (t.outcome, t.text) == ("ok", "echo: KEEP_ALIVE fill the sign-up form") and rp.answers.empty()
    assert room.rp is rp and rp.alive() and not room.stale


def test_the_file_holds_the_login_before_its_browser_starts_again_and_no_make_waits_on_the_restart(tmp_path):
    """make's restart comes once the login and its browser.env are both written and the room's lock is let go, so the
    browser starts on the file with the login in it, and another make in the room never waits out a restart."""
    seen: list[tuple[str, bool]] = []
    env = tmp_path / "private" / "secrets" / "rooms" / ROOM / logins.ENV

    def restart() -> str:
        seen.append((env.read_text(), logins.lock(tmp_path / "private", ROOM).locked()))
        return ""
    made = logins.make(tmp_path / "private", "example", SITE, USER, ROOM, mine=ROOM, restart=restart)
    assert made["restarted"] is True and made["line"] == lines("example")
    (text, locked), = seen
    assert "EXAMPLE_PASSWORD=" in text and "EXAMPLE_USER=" in text and not locked
    assert "restarted" not in logins.make(tmp_path / "private", "example", SITE, USER, OWNER)     # an owner room's: no browser.env


def test_a_browser_that_does_not_come_back_leaves_the_login_to_the_next_turn_and_the_process_closes_as_the_turn_ends(y, tmp_path, monkeypatch):
    """Claude Code's own error (the add-on died at its new start) or no answer at all: the line says why, in Yerk's own words,
    and keeps the room from typing the login or sending a sign-up in this turn, and the running turn keeps its process,
    which closes at its end (stale), so the next message or job starts the browser on the file."""
    room = y.rooms[ROOM]
    monkeypatch.setattr(engine, "RECONNECT_WAIT", 1.0)
    for how, why, name in (("fail", words.RESTART_REFUSED, "example-jobs"), ("silent", words.RESTART_SILENT, "example-board")):
        monkeypatch.setenv("FAKE_CLAUDE_RECONNECT", how)
        if room.rp is not None:
            room.rp.close()
        room.rp, room.stale = None, False
        room._start(y.accounts[0])                                   # a process launched with the fake's answer set
        room.busy = True                                             # a turn running
        try:
            made = make(y, name)
            assert made == {"ok": True, "name": name, "site": SITE, "user": USER, "line": lines(name, why), "restarted": False}
            assert room.stale is True and room.rp is not None and room.rp.alive()     # closed at the turn's end, never under it
        finally:
            room.busy = False


def test_a_room_whose_add_ons_name_no_browser_file_restarts_none_and_hears_the_next_turn(y, tmp_path):
    """A person's room whose add-ons name no browser.env of its own (one names another room's): no add-on is started again,
    and the line says why, the login typing from the room's next turn; a room whose process had ended says that."""
    y.room_confs[ROOM]["mcp"] = {"browser": browser_table(y.private, "second-person-room")}
    assert make(y)["line"] == lines(why=words.LOGIN_NO_READER) and asked(tmp_path) == []
    y.room_confs[ROOM]["mcp"] = {"browser": browser_table(y.private)}
    assert make(y, "example-board")["line"] == lines("example-board", words.ROOM_NOT_RUNNING)      # no process: none asked
    assert asked(tmp_path) == []


def test_the_add_ons_that_read_a_rooms_browser_file_are_those_naming_it(tmp_path):
    """The file named as an arg, after = in one, in a container's bind of it, in an env value or in a shell command's words,
    under any private folder, is read; another room's, a name that only starts like it, a folder of that name and an http
    add-on are not, nor a table of another shape."""
    p = f"/srv/private/secrets/rooms/{ROOM}/browser.env"
    servers = {
        "arg": {"command": "npx", "args": ["@playwright/mcp", "--secrets", p]},
        "equals": {"command": "npx", "args": [f"--secrets={p}"]},
        "bound": {"command": "docker", "args": ["run", "-i", "--rm", "-v", f"{p}:/run/browser.env:ro", "browser-image"]},
        "env": {"command": "browser-mcp", "env": {"SECRETS_FILE": p}},
        "shell": {"command": "sh", "args": ["-c", f"exec browser-mcp --secrets {p} --headless"]},
        "relative": {"command": "browser-mcp", "args": ["--secrets", f"secrets/rooms/{ROOM}/browser.env"], "type": "stdio"},
        "other-room": {"command": "npx", "args": ["--secrets", "/srv/private/secrets/rooms/second-person-room/browser.env"]},
        "longer": {"command": "npx", "args": ["--secrets", p + ".old"]},
        "folder": {"command": "npx", "args": ["--folder", f"/srv/private/secrets/rooms/{ROOM}"]},
        "prefix": {"command": "npx", "args": ["--secrets", f"/srv/private/mysecrets/rooms/{ROOM}/browser.env"]},
        "http": {"type": "http", "url": "http://127.0.0.1:9/mcp", "headers": {"x-file": p}},
        "odd": "not a table",
    }
    assert logins.readers(ROOM, servers) == ["arg", "equals", "bound", "env", "shell", "relative"]
    assert logins.readers("Person Room", {"spaced": {"command": "npx", "args": ["--secrets", "/p/secrets/rooms/Person Room/browser.env"]}}) == ["spaced"]
    assert logins.readers(ROOM, None) == [] and logins.readers(ROOM, ["arg"]) == []


def test_a_copy_compacting_off_to_the_side_is_dropped_as_its_browser_holds_the_old_file(y):
    """A copy of the session compacting beside the live one runs its add-ons on the file as it was when it started, so it
    would bring back a browser without the login when taken: the restart drops it, as a settings change does."""
    room, ended, restarted = y.rooms[ROOM], threading.Event(), []
    room.rp = NS(alive=lambda: True, reconnect=lambda s: restarted.append(s) or "", session_id="s-1")
    room.fork = NS(end_now=ended.set)
    assert room.reconnect(["browser", "second"], "a login was made") == ""
    assert restarted == ["browser", "second"] and room.fork is None and room.dropped == "a login was made" and ended.wait(5)
    room.rp = None


def test_a_reconnect_is_answered_between_turns_and_mid_turn_and_two_asks_at_once_each_get_their_own(tmp_path, monkeypatch):
    """RoomProcess.reconnect as Claude Code answers it: "" for an add-on its --mcp-config names, Yerk's line for its error
    on one it does not; asked while a turn streams it never takes the turn's events; and a size and a reconnect asked at
    once each get their own answer, one ask at a time, never the other's."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_CONTEXT", "5000")
    monkeypatch.setenv("FAKE_CLAUDE_KEEP_ALIVE", "1.5")
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"browser": {"command": "npx", "args": []}}}))
    spec = RoomSpec(room="r1", model="m", cwd=tmp_path, tools=["Read"], mcp_config=cfg)
    with Driven(spec, Account("one", tmp_path / "cfg"), tmp_path) as rp:
        rp.start()
        assert rp.reconnect("browser") == "" and rp.reconnect("nowhere") == words.RESTART_REFUSED     # its own words in the log
        turn = []
        running = threading.Thread(target=lambda: turn.append(rp.ask("KEEP_ALIVE a long step", timeout=20)))
        running.start()
        until(lambda: rp.keep_alive > 0)
        assert rp.reconnect("browser") == ""
        running.join(20)
        assert (turn[0].outcome, turn[0].text) == ("ok", "echo: KEEP_ALIVE a long step")
        for _ in range(5):
            got: dict[str, object] = {}
            both = [threading.Thread(target=lambda: got.update(size=rp.size())),
                    threading.Thread(target=lambda: got.update(again=rp.reconnect("browser")))]
            for t in both:
                t.start()
            for t in both:
                t.join(30)
            assert got == {"size": 5000, "again": ""}


def test_a_browser_started_by_a_script_that_names_no_file_leaves_the_login_to_the_next_turn_and_the_process_closes_as_the_turn_ends(y, tmp_path):
    """A browser started by a script of its own, handed the room's name alone, names no browser.env, so no add-on is started
    again and the line says the login types from the room's next turn: that turn must come on the file, so the make marks
    the room's process to close as its running turn ends (stale), never under it, where before it waited for the idle
    close; with no turn running the process closes at once."""
    y.room_confs[ROOM]["mcp"] = {"browser": {"command": "/opt/room-browser/run", "args": [ROOM]}}
    room = y.rooms[ROOM]
    room._start(y.accounts[0])
    rp, room.busy = room.rp, True                                    # a turn running
    try:
        made = make(y)
        assert made["line"] == lines(why=words.LOGIN_NO_READER) and made["restarted"] is False and asked(tmp_path) == []
        assert room.stale is True and room.rp is rp and rp.alive()   # closed at the turn's end, never under it
    finally:
        room.busy = False
    assert make(y, "example-board")["line"] == lines("example-board", words.LOGIN_NO_READER)      # no turn running: closed now
    assert room.rp is None and not rp.alive() and room.stale is False and asked(tmp_path) == []


def test_an_http_add_on_is_never_a_reader_whatever_its_table_names():
    """An add-on Claude Code starts no process for reads no file at a start of its own: one whose table names the room's
    browser.env in an arg or an env value, as a stdio one would, is still none of the file's readers, nor is an sse one."""
    p = f"/srv/private/secrets/rooms/{ROOM}/browser.env"
    assert logins.readers(ROOM, {"http": {"type": "http", "url": "http://127.0.0.1:9/mcp", "args": ["--secrets", p], "env": {"SECRETS_FILE": p}}}) == []
    assert logins.readers(ROOM, {"sse": {"type": "sse", "url": "http://127.0.0.1:9/sse", "args": [p]}}) == []
    assert logins.readers(ROOM, {"stdio": {"type": "stdio", "command": "browser-mcp", "args": ["--secrets", p]}}) == ["stdio"]


def test_an_ask_waits_while_another_holds_the_process(tmp_path, monkeypatch):
    """One control request at a time, held here and not left to a race: while one ask has the process, a reconnect asked
    beside it writes nothing and waits; let go, it is asked and answered. Two asks in flight at once would each drop the
    other's answer as not its own, and both would run out their waits."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_ASKS", str(tmp_path / "asks.jsonl"))
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"mcpServers": {"browser": {"command": "npx", "args": []}}}))
    spec = RoomSpec(room="r1", model="m", cwd=tmp_path, tools=["Read"], mcp_config=cfg)
    with Driven(spec, Account("one", tmp_path / "cfg"), tmp_path) as rp:
        rp.start()
        got: list[str] = []
        with rp._ask_lock:                                           # another ask has the process
            waiting = threading.Thread(target=lambda: got.append(rp.reconnect("browser")))
            waiting.start()
            waiting.join(0.5)
            assert waiting.is_alive() and got == [] and asked(tmp_path) == []      # nothing written meanwhile
        waiting.join(20)
        assert got == [""] and [a["subtype"] for a in asked(tmp_path)] == ["mcp_reconnect"]
