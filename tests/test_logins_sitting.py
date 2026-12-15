"""Checks that a person's room types a login it just made, or its person just saved with /login, in the same sitting on a
box whose room browsers start from a launcher handed the room's name alone: `reads_logins = true` on the add-on's
rooms.toml table says it reads the room's browser.env when it starts, so a make and a person's /login start it again, as
a table naming the file does; the mark never reaches Claude Code, and a room made like another keeps it. When the browser
cannot start again, the login is still made, the why is Yerk's own words, never an exception's, and the room's process
closes as its turn ends. This is need 196's second half. The wall it hit: each person's room started its browser as
`run ROOM` or `run-chrome ROOM`, launchers that work the file's path out from the room's name, so no add-on named the
file and every make took the next-turn branch, a sign-up waiting a whole turn. Every name, site, user, room and id here
is a placeholder."""
import asyncio
import errno
import json

from test_logins_now import ROOM, SITE, USER, asked, browser_table, lines, make, y  # noqa: F401  (y: a person's room and the fake Claude Code)
from test_new_room import made, tool  # noqa: F401  (made: the new_room tool against a fake Discord)

from yerk_ai import engine, logins, mcp_server, words, workers
from yerk_ai.accounts import Account
from yerk_ai.config import REPO, ROOM_WORDS, rooms
from yerk_ai.engine import RoomProcess, RoomSpec

LAUNCHER = "/opt/room-browser/run"                   # a launcher that works the room's browser.env out from its name
PICKED = "pw-sitting-7-placeholder"                  # a password a person picked


def marked(room: str = ROOM, **more) -> dict:
    """A person's room's browser as this box starts one: the launcher, handed the room's name alone, and the mark."""
    return {"command": LAUNCHER, "args": [room], "reads_logins": True, **more}


class Broken:
    """The room's process's stdin once its reader is gone: each write fails as the system fails it (EPIPE)."""

    def __init__(self, real):
        self.real = real

    def write(self, data):
        raise BrokenPipeError(errno.EPIPE, "Broken pipe")

    flush = write

    def close(self):
        self.real.close()


def test_the_wall_a_launcher_handed_the_room_s_name_alone_starts_again_by_its_mark_and_the_login_types_now(y, tmp_path):  # noqa: F811
    """The wall, walked: the room's browser is the launcher with the room's name alone, its table marked; a make mid-turn
    has Claude Code start that add-on again (mcp_reconnect) and leaves the other alone, the line says the login types now,
    and the process stays the room's. Claude Code's own table holds no mark."""
    y.room_confs[ROOM]["mcp"] = {"browser": marked(), "notes": {"command": "notes-mcp", "args": ["--folder", "notes"]}}
    room = y.rooms[ROOM]
    room._start(y.accounts[0])
    rp, room.busy = room.rp, True                                    # a turn running
    try:
        got = make(y)
        assert got == {"ok": True, "name": "example-jobs", "site": SITE, "user": USER, "line": lines(), "restarted": True}
        assert [a for a in asked(tmp_path) if a["subtype"] == "mcp_reconnect"] == [{"subtype": "mcp_reconnect", "serverName": "browser"}]
        assert room.rp is rp and rp.alive() and not room.stale
    finally:
        room.busy = False
    given = json.loads((tmp_path / "rooms" / ROOM / "mcp.json").read_text())["mcpServers"]
    assert given["browser"] == {"command": LAUNCHER, "args": [ROOM], "env": {"YERK_TOLD_COST": "0"}} and y.room_confs[ROOM]["mcp"]["browser"]["reads_logins"] is True


def test_the_mark_counts_as_a_toml_true_on_a_stdio_table_beside_the_path_rule():
    """Either way counts: the mark on a stdio table (no type is stdio), or the file named. Only a TOML true is the mark, as
    hand's is: the string "true", a 1, a yes or a false is none. An http or sse table is never one, marked or not."""
    servers = {
        "marked": marked(),
        "named": browser_table(REPO / "private"),
        "both": {**browser_table(REPO / "private"), "reads_logins": True},
        "typed": marked(type="stdio"),
        "string": {"command": LAUNCHER, "args": [ROOM], "reads_logins": "true"},
        "one": {"command": LAUNCHER, "args": [ROOM], "reads_logins": 1},
        "yes": {"command": LAUNCHER, "args": [ROOM], "reads_logins": "yes"},
        "off": {"command": LAUNCHER, "args": [ROOM], "reads_logins": False},
        "plain": {"command": LAUNCHER, "args": [ROOM]},
        "http": {"type": "http", "url": "http://127.0.0.1:9/mcp", "reads_logins": True},
        "sse": {"type": "sse", "url": "http://127.0.0.1:9/sse", "command": LAUNCHER, "reads_logins": True},
    }
    assert logins.readers(ROOM, servers) == ["marked", "named", "both", "typed"]
    assert logins.readers(ROOM, {"far": {"type": "http", "url": "http://127.0.0.1:9/mcp", "reads_logins": "true"}}) == []


def test_claude_code_is_never_given_the_mark_and_a_table_with_hand_too_still_runs_behind_the_hand_proxy(tmp_path):
    """The mark is Yerk's own word: the room's --mcp-config holds none, a table that says hand = true too still runs behind
    the hand proxy, and a worker's copy of the server holds neither key; the rooms.toml tables keep it for readers, and
    the mcp key's words, which docs/settings.md and the doctor read, name it."""
    servers = {"browser": marked(hand=True, timeout=120000), "plain": marked(),
               "far": {"type": "http", "url": "http://127.0.0.1:1/mcp", "reads_logins": True}}
    priv = tmp_path / "private"
    got = json.loads(mcp_server.room_config("http://127.0.0.1:1/mcp", ROOM, tmp_path / "m.json", "t", servers, priv).read_text())["mcpServers"]
    proxy = str(REPO / "plugins" / "web" / "hand-proxy.mjs")
    assert got["browser"]["command"] == "node" and got["browser"]["args"] == [proxy, "--private", str(priv), "--", LAUNCHER, ROOM]
    assert got["plain"] == {"command": LAUNCHER, "args": [ROOM]} and got["far"] == {"type": "http", "url": "http://127.0.0.1:1/mcp"}
    assert not any(k in t for t in got.values() for k in ("reads_logins", "hand"))
    assert mcp_server.handed({"command": LAUNCHER, "reads_logins": "true"}) == {"command": LAUNCHER}
    given = workers.room_addons({"mcp": servers, "allow": ["mcp__browser__browser_click"]}, ["mcp__browser__browser_click"], "abc123", tmp_path)
    assert not isinstance(given, str) and given[0]["browser"]["command"] == LAUNCHER
    assert "reads_logins" not in given[0]["browser"] and "hand" not in given[0]["browser"]
    assert servers["browser"]["reads_logins"] is True and logins.readers(ROOM, servers) == ["browser", "plain"]
    assert "reads_logins = true" in ROOM_WORDS["mcp"] and f"- `mcp`: {ROOM_WORDS['mcp']}\n" in (REPO / "docs" / "settings.md").read_text()


def test_a_room_made_like_another_keeps_the_mark_and_a_make_there_starts_its_browser_again(made):  # noqa: F811
    """A room made like a person's room whose browser is the launcher with the mark: the new room's table names its own
    room to the launcher (renamed) and keeps the mark and hand as they were, so its browser is one readers names."""
    d, home, fake, changes, voice = made
    toml = d.private / "rooms.toml"
    toml.write_text(toml.read_text() + f'\n[rooms.her-room.mcp.browser]\ncommand = "{LAUNCHER}"\nargs = ["her-room"]\n'
                    'hand = true\nreads_logins = true\n')
    assert tool(d, voice=str(voice))["ok"]
    table = rooms(d.private)["tryout-on-yerk"]["mcp"]
    assert table["browser"] == {"command": LAUNCHER, "args": ["tryout-on-yerk"], "hand": True, "reads_logins": True}
    assert "[rooms.tryout-on-yerk.mcp.browser]" in toml.read_text() and logins.readers("tryout-on-yerk", table) == ["browser"]


def test_a_restart_that_raises_still_answers_the_made_login_with_the_next_turn_line(tmp_path):
    """The login and its browser.env are written before the restart: one that raises is one that did not come back, so
    make answers the login made, typing from the next turn, never an error a retry would meet as a name taken for a
    login the room was never told it has. A retry of the name is then told it is taken, as the room was told it has it."""
    private = tmp_path / "private"
    for n, fault in enumerate((OSError(errno.EPIPE, "Broken pipe"), KeyError(ROOM), RuntimeError("a fault"))):
        def restart(fault=fault):
            raise fault
        name = f"example-{n}"
        got = logins.make(private, name, SITE, USER, ROOM, mine=ROOM, restart=restart)
        assert got == {"ok": True, "name": name, "site": SITE, "user": USER, "line": lines(name, words.RESTART_FAILED), "restarted": False}
        assert logins.read(logins.path(private, name, ROOM)) and f"{logins.env(name, 'password')}=" in (
            private / "secrets" / "rooms" / ROOM / logins.ENV).read_text()
        assert not any(w in got["line"] for w in ("Errno", "Broken pipe", "OSError", "KeyError", "RuntimeError", "a fault")), fault
        assert logins.make(private, name, SITE, USER, ROOM, mine=ROOM, restart=restart)["line"] == words.LOGIN_TAKEN.format(name=name)


def test_a_restart_that_raises_in_the_daemon_closes_the_room_as_its_turn_ends(y, monkeypatch):  # noqa: F811
    """The next-turn line promises the room's process closes as its turn ends: when starting the browser again raises in
    the daemon, the process is still marked to close then, never under the running turn, and the make answers."""
    room = y.rooms[ROOM]
    room._start(y.accounts[0])

    def broken(names, why):
        raise OSError(errno.EIO, "Input/output error")
    monkeypatch.setattr(room, "reconnect", broken)
    rp, room.busy = room.rp, True                                    # a turn running
    try:
        got = make(y)
        assert got["ok"] and got["line"] == lines(why=words.RESTART_FAILED) and got["restarted"] is False
        assert room.stale is True and room.rp is rp and rp.alive()
    finally:
        room.busy = False


def test_a_restart_failing_on_a_broken_pipe_says_why_in_yerk_s_words_never_the_exception_s(y):  # noqa: F811
    """Seen in a room: "not asked: [Errno 32] Broken pipe". The ask that could not reach the room's process now reads as
    Yerk's own line, as does each other way the restart fails; no error number, exception class or its text reaches it."""
    room = y.rooms[ROOM]
    room._start(y.accounts[0])
    rp = room.rp
    rp.proc.stdin, room.busy = Broken(rp.proc.stdin), True           # its reader gone, a turn running
    try:
        got = make(y)
    finally:
        room.busy = False
    assert got["ok"] and not any(w in got["line"] for w in ("Errno", "Broken pipe", "BrokenPipeError", "OSError", "not asked"))
    assert got["line"] == lines(why=words.RESTART_UNASKED) and got["restarted"] is False and room.stale is True


def test_each_way_the_mcp_reconnect_fails_answers_its_own_line_from_the_fixed_set(tmp_path):
    """RoomProcess.reconnect's why, a line of words.RESTART_WHYS a way: Claude Code's error answer, no answer in time, the
    process gone, the ask not written; a why that is no line of the set, from any restart, reaches the room as the failed
    line, never as its text."""
    got = logins.make(tmp_path / "private", "example", SITE, USER, ROOM, mine=ROOM, restart=lambda: "not asked: [Errno 32] Broken pipe")
    assert "Errno" not in got["line"] and "not asked" not in got["line"]
    rp = RoomProcess(RoomSpec(room="r1", model="m", cwd=tmp_path, tools=["Read"]), Account("one", tmp_path / "cfg"), tmp_path)
    rp.control = lambda kind, request, wait: (None, "not asked: [Errno 32] Broken pipe")
    assert "Errno" not in rp.reconnect("browser") and got["line"] == lines("example", words.RESTART_FAILED)
    for answer, want in ((({"subtype": "success"}, ""), ""), (({"subtype": "error", "error": "Connection closed"}, ""), words.RESTART_REFUSED),
                         ((None, "no answer in 60 s"), words.RESTART_SILENT), ((None, "the process ended"), words.RESTART_ENDED),
                         ((None, "not asked: [Errno 32] Broken pipe"), words.RESTART_UNASKED)):
        rp.control = lambda kind, request, wait, answer=answer: answer
        assert rp.reconnect("browser") == want, answer
        assert want == "" or want in words.RESTART_WHYS


def test_a_make_handed_no_restart_promises_no_close_no_one_then_makes(tmp_path):
    """No caller of Yerk's makes a person's room's login with no restart (tool_logins hands browser_again), but one that
    does gets a line that is true: nothing started the browser again and nothing closes the room's process, so it says
    neither, and keeps the room from typing it until the room has started again."""
    got = logins.make(tmp_path / "private", "example", SITE, USER, ROOM, mine=ROOM)
    parts = {"name": "example", "site": SITE, "user": USER, "user_env": "EXAMPLE_USER", "password_env": "EXAMPLE_PASSWORD"}
    assert not any(w in got["line"] for w in ("closes as this turn ends", "next message or job starts it", "started again just now"))
    assert got == {"ok": True, "name": "example", "site": SITE, "user": USER, "line": words.LOGIN_MADE_LATER.format(**parts), "restarted": False}


def test_the_now_line_says_every_page_closed_a_person_s_tab_ended_and_earlier_sign_ins_may_need_doing_again(tmp_path):
    """What a restart is proven to lose, said where it is true: every page closed, one blank tab left, a tab on a person's
    screen ended first with what was typed in it; and, as the launcher's shape is no table of Yerk's, plainly that a site
    signed in to earlier in this conversation may need signing in again, a fresh browser's sign-ins being gone. A person's
    own /login says so too, at phone width."""
    line = logins.make(tmp_path / "private", "example", SITE, USER, ROOM, mine=ROOM, restart=lambda: "")["line"]
    assert line == lines("example")
    for said in ("closed every page it had open and left one blank tab", "a tab it had put on a person's screen ended first",
                 "what was typed in it emptied", "a fresh browser", "a site signed in to earlier in this conversation may need signing in again"):
        assert said in line, said
    assert "may need signing in again" in words.LOGIN_OWN_NOW.replace("\n", " ") and "pages closed" in words.LOGIN_OWN_NOW.replace("\n", " ")
    assert all(words.width(x) <= words.PHONE for x in words.LOGIN_OWN_NOW.splitlines())


def test_a_person_s_own_login_starts_the_marked_browser_again_and_says_it_signs_in_now(y, tmp_path):  # noqa: F811
    """Need 166's /login, the person's own login saved as the room's, takes a make's restart: the marked browser is
    started again in the live process, which stays the room's, and the answer the person alone sees says it signs in
    now, its pages closed. Before, the process closed and the login waited for the person's next message."""
    y.room_confs[ROOM]["mcp"] = {"browser": marked()}
    room = y.rooms[ROOM]
    room._start(y.accounts[0])
    rp = room.rp
    got = asyncio.run(y.login_save(ROOM, "example", SITE, USER, PICKED, person=31))
    assert [a for a in asked(tmp_path) if a["subtype"] == "mcp_reconnect"] == [{"subtype": "mcp_reconnect", "serverName": "browser"}]
    assert got["ok"] and got.get("restarted") is True
    assert got["line"] == words.LOGIN_SAVED_OWN.format(name="example", site=SITE, user=USER) + "\n" + words.LOGIN_OWN_NOW
    assert room.rp is rp and rp.alive() and not room.stale and PICKED not in json.dumps(got)
    assert f"EXAMPLE_PASSWORD='{PICKED}'" in (tmp_path / "private" / "secrets" / "rooms" / ROOM / logins.ENV).read_text()


def test_a_person_s_own_login_whose_browser_does_not_come_back_signs_in_once_the_answer_is_done(y, tmp_path, monkeypatch):  # noqa: F811
    """The same restart's other branch for /login: Claude Code's error mid-turn leaves the process to close at the turn's
    end (stale), and the answer says the browser signs in once the room's answer now is done."""
    monkeypatch.setenv("FAKE_CLAUDE_RECONNECT", "fail")
    y.room_confs[ROOM]["mcp"] = {"browser": marked()}
    room = y.rooms[ROOM]
    room._start(y.accounts[0])
    rp, room.busy = room.rp, True                                    # a turn running
    try:
        got = asyncio.run(y.login_save(ROOM, "example", SITE, USER, PICKED, person=31))
        assert asked(tmp_path) == [{"subtype": "mcp_reconnect", "serverName": "browser"}]
        assert got["ok"] and got.get("restarted") is False and room.stale is True and room.rp is rp and rp.alive()
    finally:
        room.busy = False
    assert got["line"] == words.LOGIN_SAVED_OWN.format(name="example", site=SITE, user=USER) + "\n" + words.LOGIN_OWN_AFTER


def test_yerk_reads_the_restart_s_answer_alone_success_now_and_anything_else_the_next_turn(y, tmp_path, monkeypatch):  # noqa: F811
    """What Yerk can see is Claude Code's answer to mcp_reconnect, and it does with that alone: success, the line says now
    and the process stays; an error or no answer, the next-turn line and the process closes as the turn ends. That Claude
    Code waits for the old server's end before the new start was seen three times of three on this box, never proven, and
    Yerk does not look at the browser after: a new start that met a Chrome the old end then stopped answers success all
    the same (REPORT of need 196's second half)."""
    monkeypatch.setattr(engine, "RECONNECT_WAIT", 1.0)
    y.room_confs[ROOM]["mcp"] = {"browser": marked()}
    room = y.rooms[ROOM]
    for n, how in enumerate(("", "fail", "silent")):
        why = "" if not how else words.RESTART_REFUSED if how == "fail" else words.RESTART_SILENT
        monkeypatch.setenv("FAKE_CLAUDE_RECONNECT", how)
        if room.rp is not None:
            room.rp.close()
        room.rp, room.stale = None, False
        room._start(y.accounts[0])
        rp, room.busy = room.rp, True
        try:
            got = make(y, f"example-{n}")
        finally:
            room.busy = False
        assert got["line"] == lines(f"example-{n}", why) and got["restarted"] is (not why), how
        assert room.stale is bool(why) and room.rp is rp and rp.alive(), how
