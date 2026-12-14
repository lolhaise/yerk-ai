"""Checks the turn-down of a need (need 201): the owner, told a room filed a need, said not to build it, and the room had no
way to. The worker tool's stop ended the builder, but the pipeline read that stop as a failed build and started the builder
again; `yerk needs` had no way to turn a need down. Now `turn_down`, in an owner's room on the owner's own words of the
turn (and `yerk needs decline` on the box), declines it: its worker stopped, nothing of the pipeline's ever starting it
again, a filing of the same ability counted on it and never built, and the owner's word taking it back. Every value here
is a placeholder (decision 22)."""
from __future__ import annotations

import asyncio
import json
import time

import pytest
from test_needs import ASK, FLYER, listed, need, ops, twins
from test_needs_pipeline import SLUG, end, pipe, row, to_pr  # noqa: F401

from yerk_ai import cli, mcp_server, needs, words
from yerk_ai.daemon import OWNER_TOOLS
from yerk_ai.room import Inbound

SAID = "please do not build that one"


def owner_says(y, room: str = "example-room", text: str = SAID, sender: str = "owner") -> None:
    """`room`'s running turn holds one message of `sender`'s, as owner_said reads it."""
    y.rooms[room].busy, y.rooms[room].inflight = True, [Inbound("m-9", sender, text)]


def down(y, need: str, said: str = SAID, why: str = "", back: bool = False, room: str = "example-room") -> dict:
    return asyncio.run(y.tool_turn_down(room, need, said, why, back))


def test_an_owners_stop_of_a_builder_starts_it_again_and_a_turn_down_stops_it_for_good(pipe):  # noqa: F811
    """The wall: the worker tool's stop is read as a failed build, so the builder starts once more. Turned down, the
    builder is stopped, its end starts nothing, and no tick, no queue and no pickup builds it again."""
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    first = row(y, day)["worker"]
    assert asyncio.run(y.workers.stop(first))["ok"]
    end(y, first, "no branch: stopped", ok=False)
    assert row(y, day)["state"] == "building" and row(y, day)["worker"] != first        # the wall the room hit
    second = row(y, day)["worker"]
    owner_says(y)
    got = down(y, "1", why="the room's own chat covers it")
    line = words.NEED_DOWN.format(n=1, ability=ASK[2]) + words.NEED_DOWN_STOPPED.format(what="builder")
    assert got == {"ok": True, "line": line} and rec.lines[-1] == line
    r = row(y, day)
    assert (r["state"], r["worker"], r["why"], r["by"]) == (needs.DOWN, "", "the room's own chat covers it", "m:m-9")
    assert y.ledger.worker_get(second)["stop_requested"]
    end(y, second, "no branch: stopped", ok=False)                    # its end, stopped by the turn-down: nothing starts
    for step in (y.pipeline.tick, y.pipeline.next, y.pipeline.pickup):
        asyncio.run(step())
    assert row(y, day)["state"] == needs.DOWN and len(y.workers.launcher.calls) == 2
    assert needs.said(row(y, day)) == "turned down by the owner: the room's own chat covers it"
    assert rec.lines[-1] == line                                      # no line of a failed build after it


def test_the_same_ability_filed_again_is_counted_on_the_turned_down_need_and_never_built(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    owner_says(y)
    assert down(y, "1")["ok"]
    again = need(y, "her-room", *FLYER)                               # the same ability, from another room
    assert (again["n"], again["count"], again["folded"], again["down"]) == (1, 2, True, True)
    assert again["state"] == "turned down by the owner" and len(y.workers.launcher.calls) == 1
    assert again["next"] == words.FILED_NEXT.format(clause=words.NEED_DOWN_CLAUSE)
    assert row(y, day)["state"] == needs.DOWN
    fresh = need(y, "example-room", "post a reel", "no upload tool", "upload a video")    # another ability still builds
    assert (fresh["n"], fresh["down"], row(y, day, 2)["state"]) == (2, False, "building")


def test_a_cold_read_in_flight_is_stopped_and_its_merge_verdict_merges_nothing(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": [
        {"context": f"ci/{c}", "state": "success", "description": "passed"} for c in "abcdefg"]})
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "reading"
    reader = row(y, day)["worker"]
    owner_says(y)
    got = down(y, f"1 of {day}")
    assert got["line"] == (words.NEED_DOWN.format(n=1, ability=ASK[2]) + words.NEED_DOWN_STOPPED.format(what="cold read")
                           + words.NEED_DOWN_PR.format(pr=7))
    end(y, reader, "merge")
    assert row(y, day)["state"] == needs.DOWN and not [c for c in hub.calls if c[0] == "PUT"]
    assert y.ledger.worker_get(reader)["relay_note"] == words.LINE_NONE.format(what="need read")


def test_only_the_owners_words_in_an_owners_room_turn_a_need_down(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    assert down(y, "1", room="her-room") == {"ok": False, "line": words.NEED_DOWN_OWNER_ONLY}
    assert "mcp__yerk__turn_down" in OWNER_TOOLS and "mcp__yerk__turn_down" not in y.spec_for("her-room").settings["permissions"]["allow"]
    assert "mcp__yerk__turn_down" in y.spec_for("example-room").settings["permissions"]["allow"]
    assert down(y, "1") == {"ok": False, "line": words.PEOPLE_NOT_SAID}                  # no turn running
    owner_says(y, sender="person")
    assert down(y, "1") == {"ok": False, "line": words.PEOPLE_NOT_SAID}                  # a person's words order nothing
    owner_says(y)
    assert down(y, "1", said="do not") == {"ok": False, "line": words.PEOPLE_NOT_SAID}   # under three words
    assert row(y, day)["state"] == "building"
    tools = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}
    assert list(tools["turn_down"].inputSchema["properties"]) == ["need", "said", "why", "back"]


def test_a_need_is_named_as_the_lines_say_it_and_a_number_two_days_hold_needs_its_day(tmp_path):
    y, rec = ops(tmp_path, "example-room", "her-room")
    twins(y)
    rows = needs.load(y.state)
    assert needs.named(rows, "82")["n"] == 82 and needs.named(rows, "need #82")["day"] == "2026-11-10"
    assert needs.named(rows, "81") is None and needs.named(rows, "81 of 2026-11-10")["state"] == "held"
    assert needs.named(rows, "2026-11-09 81")["state"] == "live" and needs.named(rows, "the one with pictures") is None
    owner_says(y)
    assert down(y, "81") == {"ok": False, "line": words.NEED_DOWN_WHICH.format(need="81")}
    assert down(y, "81 of 2026-11-09") == {"ok": False, "line": words.NEED_DOWN_LATE.format(n="81 of 2026-11-09", state="live, PR 40")}
    assert down(y, "81 of 2026-11-10")["ok"] and needs.find(needs.load(y.state), "2026-11-10", 81)["state"] == needs.DOWN
    assert rec.lines[-1] == words.NEED_DOWN.format(n="81 of 2026-11-10", ability="read a scanned PDF")
    assert down(y, "2026-11-10 81") == {"ok": True, "line": words.NEED_DOWN_ALREADY.format(n="81 of 2026-11-10", ability="read a scanned PDF")}
    assert len(rec.lines) == 1


def test_the_owners_word_takes_a_turn_down_back_and_it_is_built_in_its_turn(pipe):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    owner_says(y)
    assert down(y, "1", back=True) == {"ok": False, "line": words.NEED_DOWN_NOT.format(n=1, state=needs.said(row(y, day)))}
    builder = row(y, day)["worker"]
    assert down(y, "1")["ok"] and len(y.workers.launcher.calls) == 1
    end(y, builder, "no branch: stopped", ok=False)
    got = down(y, "1", back=True)
    assert got == {"ok": True, "line": words.NEED_BACK.format(n=1, ability=ASK[2], then=words.NEED_BACK_THEN[0])}
    r = row(y, day)
    assert (r["state"], r["back"], r["fails"], len(y.workers.launcher.calls)) == ("building", "m:m-9", 0, 2)


def test_without_auto_a_turn_down_taken_back_is_filed_for_its_command(tmp_path):
    y, rec = ops(tmp_path, "example-room")
    day = need(y, "example-room", *ASK)["day"]
    owner_says(y)
    assert down(y, "1")["ok"] and down(y, "1", back=True)["line"] == words.NEED_BACK.format(
        n=1, ability=ASK[2], then=words.NEED_BACK_THEN[1].format(day=day, n=1))
    assert needs.find(needs.load(y.state), day, 1)["state"] == "filed" and y.workers.launcher.calls == []


def test_no_step_of_the_pipeline_changes_a_turned_down_need_and_the_owners_own_commands_still_do(tmp_path, capsys):
    """A step that raced the turn-down (an update with no check of its own) changes nothing; `yerk needs build` is the
    owner's own word and builds it, and `yerk needs done` records a person's merge. List shows it after the open ones."""
    y, rec = ops(tmp_path, "example-room")
    day = need(y, "example-room", *ASK)["day"]
    assert need(y, "example-room", *FLYER[:2], "upload a video")["n"] == 2
    got, was = needs.turn_down(y.memory, y.state, day, 1, {"why": "", "by": "", "down_at": time.time()})
    assert (got["state"], was["state"]) == (needs.DOWN, "filed")
    assert needs.update(y.memory, y.state, day, 1, {"state": "reading", "worker": "w-1"}) is None
    assert row(y, day)["state"] == needs.DOWN and "\nSTATE: turned down by the owner, asked 1 time\n" in (
        y.memory.root / needs.FOLDER / f"{day}.md").read_text()
    assert [x.split(" ", 2)[1] for x in listed(tmp_path, capsys)] == ["2", "1"]
    assert asyncio.run(y.need_build({"day": day, "n": 1}))["ok"] is False          # the pipeline's own road: never
    assert asyncio.run(y.need_build({"day": day, "n": 1}, hand=True))["ok"] and row(y, day)["state"] == "building"
    needs.turn_down(y.memory, y.state, day, 1, {})
    assert cli.main(["needs", "done", day, "1", "9", "--state", str(tmp_path), "--private", str(y.private)]) == 0
    assert row(y, day)["state"] == "merged"


def test_yerk_needs_decline_goes_through_the_daemon_which_stops_the_builder(pipe, monkeypatch, capsys):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    builder = row(y, day)["worker"]
    sent: list[dict] = []
    monkeypatch.setattr(cli, "_control", lambda state, payload, timeout=60: sent.append(payload) or asyncio.run(y.control(payload)))
    assert cli.main(["needs", "decline", day, "1", "--why", "not wanted", "--state", str(y.state)]) == 0
    assert sent == [{"needs": {"action": "decline", "day": day, "n": 1, "why": "not wanted"}}]
    assert capsys.readouterr().out == words.NEED_DOWN.format(n=1, ability=ASK[2]) + words.NEED_DOWN_STOPPED.format(what="builder") + "\n"
    assert (row(y, day)["state"], row(y, day)["why"], row(y, day)["by"]) == (needs.DOWN, "not wanted", "")
    assert y.ledger.worker_get(builder)["stop_requested"]
    assert cli.main(["needs", "decline", day, "9", "--state", str(y.state)]) == 1
    assert capsys.readouterr().out == words.NEED_NONE.format(day=day, n=9) + "\n"


@pytest.mark.parametrize("state", ["merged", "deploying", "live"])
def test_a_merged_need_is_a_reverts_never_a_turn_downs(tmp_path, state):
    y, rec = ops(tmp_path, "example-room")
    day = need(y, "example-room", *ASK)["day"]
    needs.update(y.memory, y.state, day, 1, {"state": state, "pr": 5})
    owner_says(y)
    assert down(y, "1") == {"ok": False, "line": words.NEED_DOWN_LATE.format(n=1, state=needs.said(row(y, day)))}
    assert row(y, day)["state"] == state and json.loads((y.state / needs.STORE).read_text())[0]["state"] == state
