"""Checks a room whose rooms.toml block names its Yerk tools (`yerk_tools`): its session is allowed those alone and denied the rest, the server
lists its session those alone, so no other tool's description reaches its model, and answers a call of any other without reaching the tool; the
key never adds a tool the room has not without it, a wrong name stops the start with one line, and a room without the key is as it was."""
import asyncio
import json
import shutil
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from test_trusted_room import layout
from test_workers import Busy, Record, setup, started  # noqa: F401  (the workers on a launcher that only records: the module's fixture)

from yerk_ai import config, mcp_server, words
from yerk_ai import setup as setup_
from yerk_ai.accounts import load_accounts
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import OWNER_TOOLS, YERK_TOOLS, Yerkd

OWN = "mcp__yerk__"
NO_SHELL = 'tools = ["Read", "Grep", "Glob"]\n'      # a person's room as one is made: no shell
NAMED = ["send", "recall", "hold"]
EVERY = {t.removeprefix(OWN) for t in YERK_TOOLS}


def served(y):
    """The server behind its guard, as a room's process reaches it: who calls is read off the call's token (Yerkd.check)."""
    return TestClient(mcp_server.app(mcp_server.build(y, y.port, y.hook, y.control), y.check()), base_url=f"http://127.0.0.1:{y.port}")


def asked(c, token, method, **params):
    r = c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
               headers={"x-yerk-secret": token, "accept": "application/json, text/event-stream"})
    assert r.status_code == 200, (r.status_code, r.text[:300])
    return r.json()["result"], len(r.text)


def test_a_room_whose_block_names_its_tools_is_allowed_those_alone_and_denied_every_other(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL + f"yerk_tools = {json.dumps(NAMED)}\n")
    y = Yerkd(private, state)
    p = y.spec_for("family-room").settings["permissions"]
    assert [t for t in p["allow"] if t.startswith(OWN)] == [OWN + "send", OWN + "hold", OWN + "recall"]        # in the server's order
    assert {t for t in p["deny"] if t.startswith(OWN)} == set(YERK_TOOLS) - {OWN + t for t in NAMED}
    theirs = y.spec_for("work-room").settings["permissions"]       # a room without the key: every tool, none denied, as before
    assert {t for t in theirs["allow"] if t.startswith(OWN)} == set(YERK_TOOLS) and not [t for t in theirs["deny"] if t.startswith(OWN)]


def test_the_server_lists_such_a_rooms_session_its_named_tools_alone_and_every_other_caller_all_of_them(tmp_path, monkeypatch):
    """The wall: a room's allow decides which calls run, never which tools its model is told of, and the server listed every
    session all of them. The list is now cut by the room the asking token is bound to, so what is not named is never sent."""
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL + f"yerk_tools = {json.dumps(NAMED)}\n")
    y = Yerkd(private, state)
    y.sessions.bind("family-room", "sid-f", "a0", token="token-of-the-family-room")
    y.sessions.bind("work-room", "sid-w", "a0", token="token-of-the-work-room")
    with served(y) as c:
        hers, small = asked(c, "token-of-the-family-room", "tools/list")
        his, whole = asked(c, "token-of-the-work-room", "tools/list")
        install, _ = asked(c, y.secret, "tools/list")
    assert {t["name"] for t in hers["tools"]} == set(NAMED) and all(t["description"] for t in hers["tools"])
    assert {t["name"] for t in his["tools"]} == {t["name"] for t in install["tools"]} == EVERY
    assert small < whole / 4, (small, whole)            # three tools' words against all of them
    assert {t.name for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())} == EVERY      # no request: the docs' own read


def test_a_call_of_a_tool_the_block_does_not_name_is_refused_before_the_tool_and_a_named_one_runs(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL + f"yerk_tools = {json.dumps(NAMED)}\n")
    y, reached = Yerkd(private, state), []

    async def tool(room, *a, **k):
        reached.append(room)
        return {"ok": True}
    y.tool_hold = y.tool_need = y.tool_settings = tool
    y.sessions.bind("family-room", "sid-f", "a0", token="token-of-the-family-room")
    y.sessions.bind("work-room", "sid-w", "a0", token="token-of-the-work-room")
    need = {"name": "need", "arguments": {"asked": "book a table", "tried": "no booking tool here", "needed": "a booking tool"}}
    with served(y) as c:
        ran, _ = asked(c, "token-of-the-family-room", "tools/call", name="hold", arguments={"wait_for": "the kettle", "reason": "it is on"})
        assert json.loads(ran["content"][0]["text"]) == {"ok": True} and reached == ["family-room"]
        for call in (need, {"name": "need", "arguments": {}}, {"name": "settings", "arguments": {}}, {"name": "no_such_tool", "arguments": {}}):
            no, _ = asked(c, "token-of-the-family-room", "tools/call", **call)
            assert no["isError"] and no["content"][0]["text"] == words.TOOL_OFF.format(tool=call["name"]), call
        assert reached == ["family-room"]                # none reached its tool, and one called wrongly is told nothing of what it takes
        filed, _ = asked(c, "token-of-the-work-room", "tools/call", **need)        # a room without the key calls it as before
    assert json.loads(filed["content"][0]["text"]) == {"ok": True} and reached == ["family-room", "work-room"]
    assert "one of this room's tools" in words.TOOL_OFF and "\u2014" not in words.TOOL_OFF


def test_the_key_never_adds_a_tool_the_room_has_not_without_it_and_an_empty_list_gives_none(tmp_path, monkeypatch):
    """An owner's rooms' tool, need under needs = false and picture where pictures are off stay off whatever the block names;
    a name is taken bare or as Claude Code shows it."""
    block = NO_SHELL + 'needs = false\nyerk_tools = ["setup", "new_room", "need", "picture", "mcp__yerk__remember", "seen"]\n'
    home, private, state = layout(tmp_path, monkeypatch, mom=block)
    y = Yerkd(private, state)
    assert y.yerk_tools("family-room") == [OWN + "remember", OWN + "seen"] and y.only_tools("family-room") == {"remember", "seen"}
    assert y.only_tools("work-room") is None and set(y.yerk_tools("work-room")) == set(YERK_TOOLS)          # an owner room without the key
    assert not set(OWNER_TOOLS) & set(y.yerk_tools("family-room"))
    (private / "rooms.toml").write_text((private / "rooms.toml").read_text().replace(block, NO_SHELL + "yerk_tools = []\n"))
    none = Yerkd(private, state)
    assert none.yerk_tools("family-room") == [] and none.only_tools("family-room") == set()
    assert not [t for t in none.spec_for("family-room").settings["permissions"]["allow"] if t.startswith(OWN)]


def test_a_name_that_is_no_yerk_tool_or_a_value_that_is_no_list_stops_the_start_with_one_line(tmp_path):
    private, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    state.mkdir()
    base = (private / "rooms.toml").read_text()
    for toml, line in (('["send", "recal"]', "room example-room: yerk_tools names 'recal', which is no tool of Yerk AI's own; docs/tools.md lists them"),
                       ('["Read"]', "room example-room: yerk_tools names 'Read', which is no tool of Yerk AI's own; docs/tools.md lists them"),
                       ("[7]", "room example-room: yerk_tools names 7, which is no tool of Yerk AI's own; docs/tools.md lists them"),
                       ('"send"', 'room example-room: yerk_tools must be a list of tool names, like yerk_tools = ["send", "recall"], not \'send\'')):
        (private / "rooms.toml").write_text(base.replace("[rooms.example-room]\n", f"[rooms.example-room]\nyerk_tools = {toml}\n", 1))
        with pytest.raises(SystemExit) as e:
            Yerkd(private, state)
        assert str(e.value) == line
        looked = Yerkd.refuses(private, state, setup_.read(private / "yerkd.toml"), load_accounts(private / "accounts.toml"), config.rooms(private))
        assert looked == ("rooms.toml", line)            # the look at the files before a restart ends on the same line
    (private / "rooms.toml").write_text(base.replace("[rooms.example-room]\n", '[rooms.example-room]\nyerk_tools = ["send", "mcp__yerk__recall"]\n', 1))
    assert Yerkd(private, state).only_tools("example-room") == {"send", "recall"}


def test_a_worker_from_such_a_room_reads_memory_with_the_tools_its_block_names_alone(setup):  # noqa: F811
    """The install gives every worker recall and read_memory; a room whose block names recall alone starts a worker with that
    one, told it and no other, and a room without the key starts one with both."""
    s = setup
    w = s.make({"r": Busy(), "q": Busy()}, launcher=Record(s.tmp), yerk_tools=["recall", "read_memory"])
    w.room_confs["r"]["yerk_tools"] = ["send", "mcp__yerk__recall"]
    out, prompt = started(w, "r", "look")
    spec = json.loads((Path(out["staging"]) / "worker.json").read_text())
    assert spec["yerk_tools"] == ["recall"] and "mcp__yerk__recall" in prompt and "mcp__yerk__read_memory" not in prompt
    other, _ = started(w, "q", "look")
    assert json.loads((Path(other["staging"]) / "worker.json").read_text())["yerk_tools"] == ["recall", "read_memory"]


def test_the_key_is_one_the_doctor_knows_and_the_settings_page_describes():
    assert "yerk_tools" in config.ROOM_KEYS and "`yerk_tools`: the only tools of Yerk AI's own" in (config.REPO / "docs" / "settings.md").read_text()
