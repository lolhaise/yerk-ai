"""Checks that nothing which changes what a room keeps of its own (its override: the people it answers, its model, fast mode, its live
page, the owner's standing words) writes back a copy it read before a wait, by the roads that wait: /fast, which asks Claude Code
itself, and the `people` tool, which asks Discord who wrote. And that one function writes that file (config.change_override), for
the daemon's loop and a room's own thread alike. Rooms, people and messages are placeholders."""
from __future__ import annotations

import ast
import asyncio
import json
import threading
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_discord import OWNER, ROOM_CH, Msg, run
from test_people import LISTED, NEWCOMER, asked, start, tool
from test_slash import It

import yerk_ai
from yerk_ai import config, words
from yerk_ai import daemon as dm
from yerk_ai import room as room_module
from yerk_ai.config import override, people

ROOM, THIRD = "her-room", 61
STOP, ADD = "stop answering the newcomer", "please answer the third one here too"


@pytest.fixture
def served(tmp_path):
    """The daemon with her-room on Fable 5.2 and the newcomer answered beside its own person, the adapter's commands on."""
    y, dc, ch, room, _ = start(tmp_path)
    dc.daemon = y
    assert asyncio.run(y.tool_settings(ROOM, "fable", "", by_owner=True))["ok"]
    asked(room)
    assert tool(y, "add", "501")["ok"] and people(ROOM, y.room_confs[ROOM]) == {LISTED, NEWCOMER}
    ch.old[506] = Msg(ch, 506, "and me?", author=THIRD, name="third")
    return y, dc, ch, room


def fast(dc, monkeypatch, meanwhile, state: str = "on") -> list[str]:
    """The owner's /fast on in her-room's channel; `meanwhile` runs while Claude Code is being asked. What the command answered."""
    asking, go = threading.Event(), threading.Event()

    def probe(account, model):
        asking.set()
        assert go.wait(20)
        return state, ""
    monkeypatch.setattr(dm, "fast_probe", probe)
    it = It("fast", user=OWNER, channel=ROOM_CH, fast="on")

    async def both() -> None:
        command = asyncio.ensure_future(dc.on_interaction(it))
        assert await asyncio.to_thread(asking.wait, 20)
        await meanwhile()
        go.set()
        await command
    asyncio.run(both())
    return [text for _, text, _ in it.said if text]


def test_a_person_dropped_while_fast_on_is_still_asking_stays_out_after_a_restart(served, tmp_path, monkeypatch):
    y, dc, ch, room = served
    asked(room, "stop answering the newcomer here")

    async def meanwhile():
        out = await y.tool_people(ROOM, "drop", "@newcomer", STOP)
        assert out == {"ok": True, "line": words.PEOPLE_DROPPED.format(who="@newcomer")}
        assert (await y.tool_settings(ROOM, "", "high", by_owner=True))["ok"]
    assert fast(dc, monkeypatch, meanwhile)[-1].endswith(words.FAST_ON_NEXT)
    y2, dc2, ch2, _, taken = start(tmp_path)                                     # the daemon comes back
    assert people(ROOM, y2.room_confs[ROOM]) == {LISTED}
    run(dc2.on_message(Msg(ch2, 700, "am I still here?", author=NEWCOMER, name="newcomer")))
    assert taken == []
    kept = override(tmp_path / "state", ROOM)
    assert (kept["people"], kept["effort"], kept["fast"]) == ([], "high", True)


def test_a_model_chosen_while_fast_on_is_still_asking_stands_and_fast_is_not_kept_on_it(served, tmp_path, monkeypatch):
    y, dc, *_ = served

    async def meanwhile():
        assert (await y.tool_settings(ROOM, "opus", "", by_owner=True))["ok"]
    said = fast(dc, monkeypatch, meanwhile)[-1]
    kept = override(tmp_path / "state", ROOM)
    assert kept["model"] == y.models["opus"] and "fast" not in kept and [p["id"] for p in kept["people"]] == [str(NEWCOMER)]
    assert said.endswith(words.FAST_ONLY.format(model=words.model_name(y.models["opus"])))


@pytest.mark.parametrize("op, there", [("add", "author"), ("site", "site")])
def test_a_person_dropped_while_discord_is_asked_who_wrote_stays_dropped(served, tmp_path, op, there):
    """The `people` tool's own wait: a second person (or a site) added by a message, the first dropped before Discord says whose it is."""
    y, dc, ch, room = served

    async def go():
        asking, on, read = asyncio.Event(), asyncio.Event(), getattr(dc, there)

        async def slow(*a):
            asking.set()
            await on.wait()
            return await read(*a) if op == "add" else (77, "help-desk")
        setattr(dc, there, slow)
        if op == "site":
            y.joined(ROOM, [{"id": "88", "name": "old-desk", "day": "Jan 1", "by": "m:1"}], "sites")
        asked(room, ADD)
        adding = asyncio.ensure_future(y.tool_people(ROOM, op, "506", ADD))
        await asyncio.wait_for(asking.wait(), 20)
        asked(room, "stop answering the newcomer and the old desk")
        assert (await y.tool_people(ROOM, "drop", "@newcomer" if op == "add" else "@old-desk", "stop answering the newcomer and the old desk"))["ok"]
        on.set()
        assert (await adding)["ok"]
    asyncio.run(go())
    kept = override(tmp_path / "state", ROOM)
    assert [p["id"] for p in kept["people" if op == "add" else "sites"]] == [str(THIRD) if op == "add" else "77"]
    y2, *_ = start(tmp_path)
    assert people(ROOM, y2.room_confs[ROOM]) == ({LISTED, THIRD} if op == "add" else {LISTED, NEWCOMER})


def test_a_rooms_own_thread_and_the_loop_change_it_at_once_and_neither_loses_the_others_change(tmp_path):
    def count(key: str) -> None:
        for _ in range(60):
            config.change_override(tmp_path, ROOM, lambda over: over.update({key: over.get(key, 0) + 1}))
    threads = [threading.Thread(target=count, args=(k,)) for k in "abcd"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert override(tmp_path, ROOM) == dict.fromkeys("abcd", 60)
    f = tmp_path / "rooms" / ROOM / "override.json"
    was = f.stat().st_mtime_ns, f.stat().st_ino
    config.change_override(tmp_path, ROOM, lambda over: over.pop("none", None))
    assert (f.stat().st_mtime_ns, f.stat().st_ino) == was                        # nothing changed, nothing written
    config.change_override(tmp_path, "no-such-room", lambda over: over.pop("none", None))
    assert not (tmp_path / "rooms" / "no-such-room").exists()


def test_a_model_not_found_is_dropped_by_the_rooms_thread_and_one_chosen_at_that_moment_stands(tmp_path, monkeypatch):
    config.change_override(tmp_path, ROOM, lambda over: over.update(model="gone-1", fast=True, effort="high"))
    room = NS(state=tmp_path, name=ROOM, conf={"model": "usual-1"}, rp=NS(spec=NS(model="gone-1")))
    drop, fault = room_module.Room._off_model, NS(source="type:model_not_found")
    real = room_module.fast_on

    def chosen_meanwhile(state, name):                     # the owner's /model lands on the loop between the thread's look and its change
        config.change_override(state, name, lambda over: over.update(model="chosen-1"))
        return real(state, name)
    monkeypatch.setattr(room_module, "fast_on", chosen_meanwhile)
    drop(room, fault)
    assert override(tmp_path, ROOM) == {"model": "chosen-1", "fast": True, "effort": "high"}
    monkeypatch.setattr(room_module, "fast_on", real)
    config.change_override(tmp_path, ROOM, lambda over: over.update(model="gone-1"))
    assert drop(room, fault).endswith(words.FAST_OFF) and override(tmp_path, ROOM) == {"effort": "high"}


def test_no_other_line_of_the_package_writes_a_rooms_override(tmp_path):
    """Read off the package's syntax: each call that names the file and could write it."""
    writers = []
    for p, text in ((p, p.read_text()) for p in sorted(Path(yerk_ai.__file__).parent.rglob("*.py"))):
        for n in ast.walk(ast.parse(text)) if "override.json" in text else ():
            if isinstance(n, ast.Call) and "override.json" in ast.unparse(n):
                called = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
                if called in ("write_private", "write_text", "write_bytes", "open", "replace", "rename", "copy", "copyfile", "move"):
                    writers.append(p.name)
    assert writers == ["config.py"]
    (d := tmp_path / "rooms" / ROOM).mkdir(parents=True)
    (d / "override.json").write_text(json.dumps({"sites": [1], "people": [2]}))
    config.change_override(tmp_path, ROOM, lambda over: over.pop("people"))
    assert json.loads((d / "override.json").read_text()) == {"sites": [1]} and oct((d / "override.json").stat().st_mode & 0o777) == "0o600"
