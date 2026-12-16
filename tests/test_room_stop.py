"""Checks a room's running turn stopped from the box (`yerk room stop ROOM`, /control's `stop`): it ends exactly as /stop ends one, at
once and for good; with no turn running, or no such room, nothing is touched; and it opens with the install's secret alone, so no
worker and no room, one with people least of all, stops another room's turn."""
import asyncio
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from test_people_workers import go, people
from test_slash import ROOM, Chan, say, starts, wait

from yerk_ai import cli, mcp_server, words, workers
from yerk_ai.accounts import Account
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.room import Inbound

FAKE = Path(__file__).with_name("fake_claude.py")
REFUSED = {"ok": False, "error": "the worker secret reads memory only (recall, read_memory)"}      # /control's answer to a worker


@pytest.fixture(autouse=True)
def fake(tmp_path, monkeypatch):
    """The stand-in for Claude Code, each start of it on file, and no recall pack on a session's first message."""
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    monkeypatch.setattr("yerk_ai.daemon.Yerkd.first_pack", lambda self, room: "")


@pytest.fixture
def y(tmp_path):
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path, only_account=Account("one", tmp_path / "cfg1"))
    d.accounts.append(Account("two", tmp_path / "cfg2"))        # one a turn could hop to
    yield d
    for room in d.rooms.values():
        room.shutdown()                                         # a turn still hanging ends with the test


def control(y, payload, secret=None):
    """One POST to /control through the HTTP app (the Guard and the token check), under the install's secret or `secret`."""
    with TestClient(mcp_server.app(mcp_server.build(y, y.port, y.hook, y.control), y.check())) as c:
        r = c.post("/control", json=payload, headers={mcp_server.HEADER: secret or y.secret})
    return r.status_code, r.json()


def hanging(tmp_path, room):
    """Waits for the room's turn to hang in the stand-in (up: a stop before its first line leaves no row); its process."""
    wait(lambda: room.reading and room.rp is not None)
    wait(lambda: (tmp_path / "argv.jsonl").exists() and bool(starts(tmp_path)))
    return room.rp


def kept(y):
    """What a stop with nothing to stop leaves as it was: every room's folder (each file's name and bytes), the session table, and
    how many rows each of the ledger's tables holds."""
    files = {str(p.relative_to(y.state)): p.read_bytes() if p.is_file() else None for p in (y.state / "rooms").rglob("*")}
    tables = [r["name"] for r in y.ledger._select("SELECT name FROM sqlite_master WHERE type = 'table'", ())]
    return files, (y.state / "sessions.json").read_bytes(), {t: y.ledger._select(f"SELECT count(*) AS n FROM {t}", ())[0]["n"] for t in tables}


def test_a_stop_from_the_box_ends_the_running_turn_now_and_for_good(y, tmp_path):
    room = y.add_room(ROOM, chan := Chan())
    say(y, room, "1", "HANG build the thing")
    rp, t = hanging(tmp_path, room), time.time()
    assert control(y, {"stop": ROOM}) == (200, {"ok": True, "room": ROOM, "running": True, "line": words.STOP_DONE})
    wait(lambda: not room.busy)
    assert rp.proc.poll() is not None and time.time() - t < 10   # ended now, not at the fake's 60 s answer
    assert len(starts(tmp_path)) == 1                            # never rerun, hopped or retried fresh
    assert y.ledger.inbound_get("1")["state"] == "stopped" and words.STOPPED in chan.cards[-1]
    assert [r["outcome"] for r in y.ledger.rows()] == ["stopped"] and y.ledger.inbound_open(ROOM) == []   # a restart runs nothing again
    say(y, room, "2", "hello again")                             # the room goes on, on the same session
    wait(lambda: not room.busy)
    assert chan.replies[-1] == "echo: hello again" and room.rp.session_id == rp.session_id


def test_a_stop_from_the_box_with_no_turn_running_says_so_and_changes_nothing(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    say(y, room, "1", "hello")
    wait(lambda: not room.busy)
    rp, before = room.rp, kept(y)
    assert control(y, {"stop": ROOM}) == (200, {"ok": False, "room": ROOM, "running": False, "line": words.NOTHING_TO_STOP})
    assert kept(y) == before and before[2]["turns"] == 1
    assert room.rp is rp and rp.alive() and not (room.busy or room.stopped or room.halt.is_set())


def test_a_stop_from_the_box_for_a_room_that_is_not_there_names_it_and_touches_none(y, tmp_path):
    room = y.add_room(ROOM, Chan())
    say(y, room, "1", "HANG build the thing")
    rp, before = hanging(tmp_path, room), kept(y)
    assert control(y, {"stop": "no-such-room"}) == (200, {"ok": False, "line": "no room named no-such-room"})
    assert kept(y) == before and list(y.rooms) == [ROOM]
    assert room.busy and room.rp is rp and rp.alive() and not room.stopped        # the one room's turn runs on


def test_no_worker_and_no_room_with_people_stops_another_rooms_turn(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)                            # an owner's room, and one with people and the trusted shell
    y, chan, theirs = p.y, Chan(), "made-up-token-of-the-family-rooms-process"
    y.workers.conf.yerk_tools = ["recall", "read_memory"]
    out, = go(y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes."}))
    token = (Path(out["staging"]) / workers.MEMORY_TOKEN).read_text()
    y.sessions.bind("family-room", "sid-family", "a0", token=theirs)
    assert y.check()("/control", token) == {"kind": "worker", "room": "family-room"} and y.check()("/hook", theirs)["room"] == "family-room"
    room = y.add_room("work-room", chan)
    y.ledger.inbound_add("1", "work-room", "console", "owner", 4)
    room.submit(Inbound("1", "owner", "HANG build the thing"))
    try:
        rp = hanging(tmp_path, room)
        for payload in ({"stop": "work-room"}, {"freshen": "work-room", "back": True, "if_unanswered": True}):
            for secret, status in ((y.worker_secret, 200), (token, 200), (theirs, 401)):
                code, said = control(y, payload, secret)
                assert code == status and (said == REFUSED if status == 200 else not said["ok"]), (payload, said)
                assert room.busy and room.rp is rp and rp.alive() and not room.stopped, payload
                assert y.ledger.inbound_get("1")["state"] == "running" and y.ledger.rows() == []
        assert control(y, {"stop": "work-room"})[1]["line"] == words.STOP_DONE        # the control: the install's secret stops it
        wait(lambda: not room.busy)
        assert y.ledger.inbound_get("1")["state"] == "stopped" and not rp.alive()
    finally:
        room.shutdown()


def test_the_stop_command_prints_the_line_and_its_exit_says_whether_a_turn_was_stopped(y, tmp_path, monkeypatch, capsys):
    sent = []
    monkeypatch.setattr(cli, "_control", lambda state, payload, timeout=60: sent.append((payload, timeout)) or asyncio.run(y.control(payload)))
    room = y.add_room(ROOM, Chan())
    say(y, room, "1", "HANG build the thing")
    hanging(tmp_path, room)
    for name, code, line in ((ROOM, 0, words.STOP_DONE), (ROOM, 1, words.NOTHING_TO_STOP), ("no-such-room", 1, "no room named no-such-room")):
        assert cli.main(["room", "stop", name, "--state", str(tmp_path)]) == code
        assert capsys.readouterr().out == line + "\n" and sent.pop() == ({"stop": name}, 60)
        wait(lambda: not room.busy)
    assert y.ledger.inbound_get("1")["state"] == "stopped"
