"""Checks a room whose rooms.toml says `needs = false` (a room whose people should never start a build): its session gets no `need` tool (off its allow, in its deny), and the tool refuses it at the call and files
nothing; a room without the key and an owner room keep the tool as they had it."""
import asyncio

from test_trusted_room import layout

from yerk_ai import words
from yerk_ai.daemon import Yerkd

NEED = "mcp__yerk__need"
NO_SHELL = 'tools = ["Read", "Grep", "Glob"]\n'      # a person's room as one is made: no shell


def test_a_room_with_needs_false_has_no_need_tool_allowed_and_has_it_denied(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL + "needs = false\n")
    p = Yerkd(private, state).spec_for("family-room").settings["permissions"]
    assert NEED not in p["allow"] and p["deny"][-1] == NEED


def test_a_room_without_the_key_and_an_owner_room_keep_the_need_tool(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL)
    y = Yerkd(private, state)
    for room in ("family-room", "work-room"):
        p = y.spec_for(room).settings["permissions"]
        assert NEED in p["allow"] and NEED not in p["deny"], room


def test_the_need_tool_refuses_a_room_with_needs_false_and_files_nothing(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL + "needs = false\n")
    y = Yerkd(private, state)
    r = asyncio.run(y.tool_need("family-room", "book a table", "no booking tool here", "a booking tool"))
    assert r == {"ok": False, "error": getattr(words, "NEED_OFF", "the refusal's words")}
    assert not (state / "needs.json").exists() or "booking tool" not in (state / "needs.json").read_text()
