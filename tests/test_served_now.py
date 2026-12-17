"""Checks that a room made while Yerk runs is served at once, with nothing restarted and nobody's reply cut, and only with every
wall, setting and tool a restart would give it. The case behind it: an owner room's `new_room` tool made the room and then
restarted yerkd, which cut every room's running reply, the asking room's own first of all. Now the room is taken by the very
steps a start takes (Yerkd.room_checks, room_take, room_serve), every room with a wall gets one that names the new room before
anybody in it says a word, a block a start would refuse is put back with nothing restarted, and whatever cannot be done that way
is left to the restart, every table as it was. The test that holds the list compares the daemon that served the room with a
fresh start on the same files by everything either keeps of a room, so a table a later change adds for each room and forgets
here turns it red. Every room, person, id and file here is made up."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import shutil
import sys
import time
from collections import deque
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_discord import BOT, Chan
from test_new_room import ASK, MADE, NEWCOMER, made, tool, tree  # noqa: F401  (new_room on a fake Discord, setup's restart kept)

import yerk_ai.channels.discord as dmod
from yerk_ai import memory, setup, walls, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE, RoomTable, audience, people, room_id, rooms
from yerk_ai.daemon import Yerkd
from yerk_ai.room import Room

FAKE = Path(__file__).with_name("fake_claude.py")
OWNER, HER, HIS, NEW_PERSON, OTHER_BOT, SITE = 7, 31, 32, 41, 51, 61
HOME, HERS, WALLED, NEW = "example-room", "her-room", "walled-room", "new-room"
CHANNEL = {HOME: 21, HERS: 22, WALLED: 23, NEW: 24}
HEAD = '\n[rooms.{name}]\nchannel = "discord:{ch}"\nmodel = "claude-fable-5-1"\ntimezone = "UTC"\npersona = "persona.md"\nrulebook = "rulebook.md"\n'
OWNED = HEAD + 'privacy = "owner"\ntools = ["Read", "Grep", "Glob"]\n'
PERSON = HEAD + 'privacy = "family"\nsealed = true\npeople = [{who}]\nlayer = "layers/{name}"\nalso = ["memory/extra"]\n'
PLAIN, SHELL = 'tools = ["Read"]\n', 'tools = ["Read", "Grep", "Glob", "Bash", "Write"]\nshell = "trusted"\n'


def block(name=NEW, kind=PERSON, more=SHELL, who=NEW_PERSON):
    return (kind + more).format(name=name, ch=CHANNEL[name], who=who)


@pytest.fixture
def box(tmp_path, monkeypatch):
    """An install in a home of its own: an owner room with a `read` folder, a person's sealed room with an `also` and a site's
    webhook, and a person's room with a wall; `start()` is yerkd's own start on it (__init__, then run_discord as it runs), its
    connection, its server and its long tasks at once, and `add(text)` writes a block at the end of rooms.toml."""
    home, inboxes = tmp_path / "home", dict(memory.INBOXES)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setattr(dmod, "MIN_EDIT", 0.05)
    priv, state = home / "private", home / "state"
    shutil.copytree(EXAMPLE_PRIVATE, priv)
    (priv / "memory" / "extra").mkdir()
    (home / "notes").mkdir()
    for name in (HERS, WALLED, NEW):
        (lay := priv / "layers" / name).mkdir(parents=True)
        for f in ("persona.md", "rulebook.md"):
            shutil.copy(priv / f, lay / f)
    (priv / "rooms.toml").write_text((OWNED.format(name=HOME, ch=CHANNEL[HOME]) + f'read = ["{home}/notes"]\n')
                                     + block(HERS, more=PLAIN, who=HER) + block(WALLED, more=SHELL, who=HIS))
    (priv / "discord.token").write_text("not-a-token\n")
    (priv / "yerkd.toml").write_text(f'[discord]\ntoken_file = "discord.token"\nowner = {OWNER}\n\n[http]\nport = 45991\n\n'
                                     f'[memory]\nalso = ["memory/extra"]\n\n[watch]\nassistants = [{OTHER_BOT}]\n')
    (state / "rooms" / HERS).mkdir(parents=True)
    (state / "rooms" / HERS / "override.json").write_text(json.dumps({"sites": [{"id": str(SITE), "name": "a-page"}]}))
    chans, asked, ran = {c: Chan(c) for c in CHANNEL.values()}, [], []

    async def at_once(*a, **kw):
        return None
    monkeypatch.setattr(dmod.discord, "Client", lambda **kw: NS(user=NS(id=BOT), event=lambda fn: fn, get_channel=chans.get))
    monkeypatch.setattr(DiscordChannel, "start", at_once)
    monkeypatch.setattr(setup, "restarting", lambda private, folder, change, by_hand: asked.append(change) or f"{words.DONE} restart asked")

    def start():
        y = Yerkd(priv, state, only_account=Account("one", tmp_path / "cfg1"))
        for name in ("serve_http", "reap", "keep_meters"):
            monkeypatch.setattr(y, name, at_once)
        monkeypatch.setattr(y.beat, "tick", at_once)
        monkeypatch.setattr(y.workers, "begin", lambda loop: None)
        asyncio.run(y.run_discord())
        ran.append(y)
        return y

    def add(text):
        (priv / "rooms.toml").write_text((priv / "rooms.toml").read_text() + text)
    memory.INBOXES.clear()
    BEFORE.clear()
    BEFORE.update(modules())
    yield NS(priv=priv, state=state, home=home, chans=chans, start=start, add=add, asked=asked)
    for r in (r for y in ran for r in y.rooms.values()):
        r.shutdown()
    memory.INBOXES.clear()
    memory.INBOXES.update(inboxes)


def serve(y, name=NEW):
    return asyncio.run(y.serve_new(name))


# what two daemons keep of a room, compared by everything
TIMES = ("last_active", "turn_began", "runs")        # a room's clock, and the count its copies are judged stale by (Room._drop_fork)


def shape(x):
    """A value two daemons can be compared by: tables, sets and dataclasses by what they hold, a room by every attribute but its
    clock, any other object by its kind."""
    if isinstance(x, (str, int, float, bytes, type(None))):
        return x
    if isinstance(x, dict):
        return {str(k): shape(v) for k, v in x.items()}
    if isinstance(x, (set, frozenset)):
        return sorted(map(str, x))
    if isinstance(x, (list, tuple, deque)):
        return [shape(v) for v in x]
    if isinstance(x, Room):
        return {k: shape(v) for k, v in vars(x).items() if k not in TIMES}
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return {f.name: shape(getattr(x, f.name)) for f in dataclasses.fields(x)}
    return str(x) if isinstance(x, Path) else type(x).__name__


def names(x, room):
    """Whether a value holds `room`, as a key or a member at any depth: its name, its channel, or a path through its folder."""
    if isinstance(x, dict):
        return any(names(k, room) or names(v, room) for k, v in x.items())
    if isinstance(x, (list, tuple, set, frozenset, deque)):
        return any(names(v, room) for v in x)
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return any(names(getattr(x, f.name), room) for f in dataclasses.fields(x))
    if isinstance(x, Room):
        return x.name == room
    return x in (room, CHANNEL[room], str(CHANNEL[room]), f"discord:{CHANNEL[room]}") if not isinstance(x, Path) and "/" not in str(x) \
        else f"/{room}/" in f"{x}/"


def held(y):
    """The daemon and every object of Yerk's it holds at any depth (its adapter, its jobs, its workers, its day's log, its page),
    each once, by where it hangs; a room is a value of the tables it is in."""
    out, todo = {}, [("yerkd", y)]
    while todo:
        at, o = todo.pop(0)
        if not any(o is x for x in out.values()):
            out[at] = o
            todo += [(f"{at}.{k}", v) for k, v in vars(o).items()
                     if type(v).__module__.split(".")[0] == "yerk_ai" and hasattr(v, "__dict__") and not isinstance(v, Room)]
    return out


BEFORE = {}                                           # the modules' tables as the test found them, other tests' reads in them (box)


def modules():
    """Every table of a module of Yerk's that holds a room: its place to its shape."""
    at = {f"{m.__name__}.{k}": v for n, m in sorted(sys.modules.items()) if n.split(".")[0] == "yerk_ai" and m is not None
          for k, v in list(vars(m).items()) if isinstance(v, (dict, set, list)) and not k.startswith("__")}
    return {k: shape(v) for k, v in at.items() if any(names(v, r) for r in CHANNEL)}


def kept(y):
    """Every attribute of a daemon and of each object it holds that holds a room, and every module's table of them a daemon has
    filled since the test began: its place to its shape."""
    return {f"{what}.{k}": shape(v) for what, o in held(y).items() for k, v in vars(o).items() if any(names(v, r) for r in CHANNEL)} | {
        k: v for k, v in modules().items() if v != BEFORE.get(k)}


def asit(y):
    """kept, but for the locks a login's write takes, each made once and kept for good, since one may be held (logins.LOCKS)."""
    return {k: v for k, v in kept(y).items() if k != "yerk_ai.logins.LOCKS"}


def spec(y, name):
    """A room's process as it would start now, whole, and the files it is handed, its one-time token aside."""
    s = y.spec_for(name)
    files = {f: (y.state / "rooms" / name / f).read_text().replace(s.token, "TOKEN") for f in ("context.md", "hook-header", "mcp.json")}
    return json.loads(json.dumps(shape(s)).replace(s.token, "TOKEN")), files


class Process:
    """A room's Claude Code that takes a message no more: how it ends is the test's (`ends`, run in its close)."""
    session_id, spec, evidence = "a-session", None, None

    def __init__(self, ends=lambda: None):
        self.ends, self.closed = ends, False

    def alive(self):
        return not self.closed

    def end_now(self):
        self.closed = True

    def close(self, grace=15.0):
        self.ends()
        self.closed = True


async def until(there, most=10.0):
    end = time.monotonic() + most
    while not there():
        assert time.monotonic() < end, "never came"
        await asyncio.sleep(0.005)


def denied(y, name, path):
    """Whether `name`'s wall, built now, keeps its shell from `path` for reads and writes."""
    fs = y.spec_for(name).settings["sandbox"]["filesystem"]
    return all(any(path.resolve().is_relative_to(Path(e)) for e in fs[k]) for k in ("denyRead", "denyWrite"))


# T1, the premise
def test_a_wall_built_before_a_room_is_added_covers_neither_its_layer_nor_its_folder_and_one_built_after_covers_both(box):
    y = box.start()
    theirs = [box.priv / "layers" / "late-room", box.state / "rooms" / "late-room"]
    confs, look = dict(y.room_confs), lambda c: [str(p) for p in walls.walled(WALLED, c, box.priv, box.state, y.memory.scope.roots, y.read_dirs, y.accounts)]
    before = look(confs)
    for p in theirs:
        p.mkdir(parents=True)
    after = look({**confs, "late-room": {**confs[HERS], "channel": "discord:25", "layer": "layers/late-room"}})
    for p in theirs:
        assert not any(p.resolve().is_relative_to(Path(e)) for e in before), p
        assert any(p.resolve().is_relative_to(Path(e)) for e in after), p


# T2, the one road of a start
def test_a_start_writes_for_each_room_what_it_always_has_in_the_tables_its_jobs_and_workers_hold(box):
    """Each table beside the line that made it whole at the start before the room methods were one room's each."""
    y, confs = box.start(), rooms(box.priv)
    assert y.room_confs == confs and list(y.room_confs) == list(confs) == [HOME, HERS, WALLED]
    assert y.read_dirs == {n: [(box.state / "rooms" / n / "work" / Path(x).expanduser()).resolve() for x in c.get("read", [])] for n, c in confs.items()}
    assert y.memory == memory.settings(box.priv, box.state, dict(y.conf["memory"]))
    assert y.scoped == {n: y.memory.only(box.priv, n, c["also"]) for n, c in confs.items() if "also" in c} and set(y.scoped) == {HERS, WALLED}
    assert y.listed == {n: people(n, c) for n, c in confs.items()}
    assert y.daily.rooms == {n: (room_id(n, c), memory.room_class(c)) for n, c in confs.items()}
    assert set(y.room_gates) == set(confs) and all(g.trash == y.gates.trash for g in y.room_gates.values())
    assert y.people_paths == {n: y.own_files(n) for n in (HERS, WALLED)}
    assert {k.parts[-3]: v for k, v in memory.INBOXES.items()} == {HOME: ("private", ""), HERS: ("room", "discord:22"), WALLED: ("room", "discord:23")}
    assert [memory.heard_record(box.state, room_id(n, c))["first"]["audience"] for n, c in confs.items()] == [audience(n, c) for n, c in confs.items()]
    assert y.jobs.room_confs is y.workers.room_confs is y.room_confs and y.workers.people_paths is y.people_paths
    assert y.jobs.rooms is y.workers.rooms is y.rooms and y.jobs.channels is y.workers.channels is y.channels
    assert y.link.names == {HOME: 21, HERS: 22, WALLED: 23} and y.link.sites == {21: frozenset(), 22: frozenset({SITE}), 23: frozenset()}


@pytest.mark.parametrize("more", [PLAIN, SHELL])
def test_a_room_taken_and_served_then_dropped_leaves_every_table_as_it_was(box, more):
    y = box.start()
    before, conf = kept(y), dict(rooms(box.priv, text=block(more=more))[NEW])
    tables = [y.room_confs, y.read_dirs, y.scoped, y.listed, y.room_gates, y.people_paths, y.daily.rooms, y.rooms, y.channels, memory.INBOXES]
    y.room_take(NEW, conf)
    assert all(NEW in t for t in tables[:-3]) and kept(y) != before
    y.room_serve(NEW, conf, y.link)
    y.rooms[NEW].rp = proc = Process()
    assert NEW in y.link.names and y.link.rooms[24] is y.rooms[NEW] and y.link.people[24] == {NEW_PERSON} and 24 in y.link.sites
    y.room_drop(NEW)
    assert kept(y) == before and proc.closed
    assert y.jobs.room_confs is y.room_confs and y.workers.rooms is y.rooms and tables[0] is y.room_confs, "a table was made new"


def test_the_rooms_tables_are_read_by_other_threads_while_one_is_added():
    """A loop over each reads what it held as the loop began, whole, whatever is added or goes meanwhile."""
    t = RoomTable({"a": 1, "b": 2})
    got = [(k, t.__setitem__(k + "x", 0)) for k in t] + [(k, t.pop("a", None)) for k, _ in t.items()]
    assert [k for k, _ in got] == ["a", "b", "a", "b", "ax", "bx"] and t == {"b": 2, "ax": 0, "bx": 0} and {**t} == dict(t) == t
    assert sorted(t) == ["ax", "b", "bx"] and json.loads(json.dumps(t)) == t and list(t.values()) == [2, 0, 0]
    assert isinstance(memory.INBOXES, RoomTable)
