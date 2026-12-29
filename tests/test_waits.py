"""The timed waits' shadow on Yerk's side: the one key that turns it on in a room's browser table (settle = "log"), refused in words when it says
anything else, the file the daemon hands the hand proxy for it, and `yerk waits`, which adds the lines up. What the proxy asks the browser and what a
line holds are plugins/web/test/settle.test.mjs and settle-engine.test.mjs."""
import json

import pytest
from test_trusted_room import layout

from yerk_ai import cli, erase, mcp_server, waits, workers
from yerk_ai.config import REPO, rooms, write_private
from yerk_ai.daemon import Yerkd

PROXY = str(REPO / "plugins" / "web" / "hand-proxy.mjs")
BROWSER = {"type": "stdio", "command": "/opt/a-browser/run", "args": ["guest-01"], "tick": True}
NOW = 1_790_000_000.0


def test_the_settle_key_is_log_or_no_line_at_all_and_any_other_value_stops_the_start_in_one_line(tmp_path):
    """Any word but "log", true and an empty one among them, in a room of either kind or in [defaults], is refused with the room, the server and
    what to write; a table with none, or with "log", reads as it is written."""
    table = '[rooms.guest-01]\nchannel = "1"\nprivacy = "{kind}"\n[rooms.guest-01.mcp.browser]\ncommand = "x"\ntick = true\n{line}'
    for kind in ("owner", "family"):
        got = rooms(tmp_path, table.format(kind=kind, line='settle = "log"\n'))
        assert got["guest-01"]["mcp"]["browser"] == {"command": "x", "tick": True, "settle": "log"}
        assert "settle" not in rooms(tmp_path, table.format(kind=kind, line=""))["guest-01"]["mcp"]["browser"]
        for said, shown in (('"on"', "'on'"), ("true", "True"), ("false", "False"), ('""', "''"), ('"LOG"', "'LOG'"), ("1", "1"), ('["log"]', "['log']")):
            with pytest.raises(SystemExit) as e:
                rooms(tmp_path, table.format(kind=kind, line=f"settle = {said}\n"))
            assert str(e.value) == f'rooms.toml: guest-01: mcp.browser settle must be "log", like settle = "log" (with no such line it is off), not {shown}', said
    with pytest.raises(SystemExit) as e:
        rooms(tmp_path, '[defaults.mcp.browser]\ncommand = "x"\nsettle = "end"\n')
    assert str(e.value) == 'rooms.toml: [defaults] mcp.browser settle must be "log", like settle = "log" (with no such line it is off), not \'end\''


def test_a_browser_table_with_settle_hands_the_proxy_the_rooms_file_and_with_none_its_line_is_as_it_was(tmp_path):
    """The proxy gets --settle and the file beside --no-hand; a table without the key, or with no tick and no hand, where no proxy runs, gets
    nothing of it; the key never reaches Claude Code, nor a worker's copy of the server."""
    file = waits.file(tmp_path, "guest-01")
    assert file == tmp_path / "waits" / "guest-01.jsonl"
    on = {**BROWSER, "settle": "log"}
    assert mcp_server.handed(on, waits=file)["args"] == [PROXY, "--no-hand", "--settle", str(file), "--", "/opt/a-browser/run", "guest-01"]
    assert mcp_server.handed({**on, "hand": True}, tmp_path, file)["args"][:5] == [PROXY, "--private", str(tmp_path), "--settle", str(file)]
    assert mcp_server.handed(BROWSER, waits=file)["args"] == [PROXY, "--no-hand", "--", "/opt/a-browser/run", "guest-01"]
    bare = {"type": "stdio", "command": "/opt/a-browser/run", "args": ["guest-01"]}
    assert mcp_server.handed({**bare, "settle": "log"}, waits=file) == bare
    assert not any("settle" in mcp_server.handed(t, waits=file) for t in (on, {**bare, "settle": "log"}))
    given = workers.room_addons({"mcp": {"browser": on}, "allow": ["mcp__browser__browser_click"]}, ["mcp__browser__browser_click"], "abc123", tmp_path)
    assert not isinstance(given, str) and "settle" not in given[0]["browser"] and given[0]["browser"]["command"] == "/opt/a-browser/run"


def test_the_daemon_gives_each_rooms_browser_its_own_file_in_the_state_folder(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    for name, table in (("work-room", {**BROWSER, "settle": "log"}), ("example-room", BROWSER)):
        y.room_confs[name] = {**y.room_confs[name], "mcp": {"browser": table}}
        y.spec_for(name)
    args = {n: json.loads((state / "rooms" / n / "mcp.json").read_text())["mcpServers"]["browser"]["args"] for n in ("work-room", "example-room")}
    at = args["work-room"].index("--settle")
    assert args["work-room"][at + 1:at + 3] == [str(state / "waits" / "work-room.jsonl"), "--"] and "--settle" not in args["example-room"]


def line(ago: float, asked: float, taken: float, *ends: float | None, **more) -> str:
    seen = {"first": 0.1, "last": 0.2, "quiet": [[0.2, taken]], "begun": 0, "open": 0, "before": 0, "navs": 0, "ends": dict(zip(waits.RESTS, ends))}
    return json.dumps({"at": int(NOW - ago * 86400), "asked": asked, "taken": taken, **(seen if ends else {}), **more}) + "\n"


def lines_of(state):
    """guest-01: three waits read (3, 5 and 60 s asked, the last let run 30), one no look could read, one from before the week, and a line a crash
    cut short; guest-02: one that would have run full at every rest."""
    waits.file(state, "guest-01").parent.mkdir(parents=True)
    write_private(waits.file(state, "guest-01"), line(9, 3, 3.01, 1, 1, 1) + line(1, 3, 3.01, 1, 1.2, 1.5) + line(1, 5, 5.02, 2, None, None)
                  + line(2, 60, 30, 6, 6.2, None) + line(3, 4, 4.01, late=1) + '{"at": 17')
    write_private(waits.file(state, "guest-02"), line(0.5, 6, 6.01, None, None, None))


def test_yerk_waits_prints_per_room_and_in_all_the_waits_the_minutes_asked_and_saved_and_how_many_would_have_run_full(tmp_path, monkeypatch, capsys):
    """Saved: guest-01 at 0.5 s 2 + 3 + 24 = 29 s, at 0.7 s 1.8 + 23.8 = 25.6 s, at 1 s 1.5 s; a wait the server let run 30 s of its 60 saves from
    30; one no look read counts as a wait and never as one that would have run full."""
    lines_of(tmp_path)
    monkeypatch.setattr(waits.time, "time", lambda: NOW)
    assert cli.main(["waits", "--state", str(tmp_path)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "timed browser waits, the last 7 days: what they would give back if each ended once its page had changed and come to rest",
        "                   minutes  minutes saved, a rest of      would have run full      not",
        "room        waits    asked     0.5 s     0.7 s     1.0 s   0.5 s   0.7 s   1.0 s  read",
        "guest-01        4      1.2       0.5       0.4       0.0       0       1       2     1",
        "guest-02        1      0.1       0.0       0.0       0.0       1       1       1     0",
        "all             5      1.3       0.5       0.4       0.0       1       2       3     1"]
    got = waits.added(waits.read(waits.file(tmp_path, "guest-01"), NOW - 7 * 86400))
    assert [round(got["saved"][x] * 60, 2) for x in waits.RESTS] == [29, 25.6, 1.5]
    assert cli.main(["waits", "--days", "10", "--state", str(tmp_path)]) == 0
    assert "guest-01        5 " in capsys.readouterr().out                   # the line from nine days back
    assert cli.main(["waits", "--days", "0.1", "--state", str(tmp_path)]) == 0
    none = "no timed browser wait on record in the last 0.1 days: a room's browser writes them with settle = \"log\" beside tick in its table\n"
    assert capsys.readouterr().out == none
    assert cli.main(["waits", "--state", str(tmp_path / "new")]) == 0 and "in the last 7 days" in capsys.readouterr().out


def test_a_rooms_erase_takes_its_waits_and_no_other_rooms(tmp_path):
    lines_of(tmp_path / "state")
    c = erase.Case(tmp_path, tmp_path / "state", "guest-01", {"channel": "1"})
    assert (erase.logs(c, False), erase.logs(c, True), erase.logs(c, False)) == (1, 1, 0)
    assert not waits.file(tmp_path / "state", "guest-01").exists() and waits.file(tmp_path / "state", "guest-02").exists()
