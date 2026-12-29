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
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import anyio
import pytest
from discord.utils import time_snowflake
from test_discord import BOT, Chan, Msg
from test_new_room import ASK, MADE, NEWCOMER, made, tool, tree  # noqa: F401  (new_room on a fake Discord, setup's restart kept)
from test_standing_rooms import JOBS, ahead, word

import yerk_ai.channels.discord as dmod
from yerk_ai import engine, logins, memory, move, setup, walls, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE, RoomTable, audience, load_toml, people, room_id, rooms
from yerk_ai.daemon import Yerkd
from yerk_ai.engine import RoomProcess, Turn
from yerk_ai.room import Inbound, Room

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
    (tmp_path / "tmp" / "another-program").mkdir(parents=True)          # a walled room's shell is denied each entry of /tmp: a made-up one's,
    monkeypatch.setattr(walls, "TMP", tmp_path / "tmp")                 # where nobody comes and goes between a test's two looks
    monkeypatch.setattr(walls, "VAR_TMP", tmp_path / "absent-var-tmp")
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


# T3, the one that holds the list
@pytest.mark.parametrize("kind, more", [(PERSON, PLAIN), (PERSON, SHELL), (OWNED, 'page = true\nread = ["~/notes"]\n')], ids=["person", "walled", "owner"])
def test_a_room_served_while_yerkd_runs_is_kept_by_everything_exactly_as_a_fresh_start_on_the_same_files_keeps_it(box, kind, more):
    """Whatever either daemon keeps of any room, anywhere, is what the other keeps: never a list of tables a later build could
    outgrow. Then the parts by name, and the process the room would run on, its settings and its files whole."""
    y = box.start()
    was = {n: r.rp for n, r in y.rooms.items()}
    for n in (HOME, HERS):
        y.rooms[n].rp = was[n] = Process()
    box.add(block(kind=kind, more=more))
    assert serve(y) == ("served", words.NEW_ROOM_SERVED)
    assert {n: r.rp for n, r in y.rooms.items() if n != NEW} == was and not any(p.closed for p in was.values() if p), "a room's process was ended"
    for n in (HOME, HERS):
        y.rooms[n].rp = None
    served, ours = kept(y), spec(y, NEW)
    memory.INBOXES.clear()
    heard = memory.heard_record(box.state, "discord:24")
    fresh = box.start()
    again = kept(fresh)
    assert set(served) == set(again)
    for at in again:
        assert served[at] == again[at], at
        assert kind is OWNED or not any(names(again[at], r) for r in (HOME, HERS, WALLED)) or names(again[at], NEW), at   # a person's is in each
    assert {"yerkd.room_confs", "yerkd.read_dirs", "yerkd.scoped", "yerkd.listed", "yerkd.room_gates", "yerkd.people_paths", "yerkd.memory",
            "yerkd.rooms", "yerkd.channels", "yerkd.daily.rooms", "yerkd.jobs.room_confs", "yerkd.workers.room_confs",
            "yerkd.workers.people_paths", "yerkd.link.names", "yerkd.link.rooms", "yerkd.link.people", "yerkd.link.sites",
            "yerk_ai.memory.INBOXES"} <= set(served)
    assert y.no_room(HOME, "no-such") == fresh.no_room(HOME, "no-such") and NEW in y.no_room(HOME, "no-such")
    assert y.memory.scope.roots == fresh.memory.scope.roots and y.link.assistants == fresh.link.assistants == {OTHER_BOT}
    assert spec(fresh, NEW) == ours
    assert heard["first"]["audience"] == audience(NEW, y.room_confs[NEW]) and memory.heard_record(box.state, "discord:24") == heard
    assert box.asked == []


def test_a_message_in_a_served_room_s_channel_runs_a_turn_there_filed_as_its_own_and_no_one_else_is_answered(box):
    y = box.start()
    box.add(block())
    ch = box.chans[24]

    async def go():
        y.link.loop = asyncio.get_running_loop()
        await y.link.on_message(Msg(ch, 900, "said before it is served", author=NEW_PERSON))
        assert (await y.serve_new(NEW))[0] == "served"
        await y.link.on_message(Msg(ch, 901, "a stranger's line", author=HER))
        await y.link.on_message(Msg(ch, 902, "how is the fern", author=NEW_PERSON))
        await until(lambda: any("how is the fern" in m.content for m in ch.sent) and not y.rooms[NEW].busy, 30)
    asyncio.run(go())
    assert [r["message_id"] for r in y.ledger.inbound_open(NEW)] == [] and y.ledger.inbound_get("902")["state"] == "answered"
    assert y.ledger.inbound_get("900") is None and y.ledger.inbound_get("901") is None and not any(words.NOT_DONE in m.content for m in ch.sent)
    lines = [ln for p in y.memory.daily.glob("*.md") for ln in p.read_text().splitlines() if "how is the fern" in ln and "m:902" in ln]
    assert len(lines) == 1 and NEW in lines[0] and audience(NEW, y.room_confs[NEW]) in lines[0], lines


class Fresh(Chan):
    """A room's channel, its history read from a place on, as discord.py reads it: `places`, each place it was read from."""

    def __init__(self, cid):
        super().__init__(cid)
        self.places = []

    async def history(self, after=None, **kw):
        self.places.append(after.id)
        for m in [m for m in self.past if m.id > after.id]:
            yield m


def typed_before(box, ago):
    """A block for the new room on a channel made `ago` seconds ago, and what was typed there since: a stranger's line, then its person's."""
    cid, at = (time_snowflake(datetime.now(timezone.utc) - timedelta(seconds=s)) for s in (ago, ago / 2))
    box.chans[cid] = ch = Fresh(cid)
    ch.past = [Msg(ch, at, "a stranger's line", author=HER), Msg(ch, at + 1, "how is the fern", author=NEW_PERSON)]
    box.add(block().replace("discord:24", f"discord:{cid}"))
    return ch, *ch.past


def filed(y, text):
    return [ln for p in y.memory.daily.glob("*.md") for ln in p.read_text().splitlines() if text in ln]


@pytest.mark.parametrize("road", ["served", "a restart"])
def test_what_its_person_typed_before_a_new_room_was_served_is_answered_once_as_the_room_s_and_a_stranger_s_never(box, road):
    """The person is let into the channel some seconds before the room is served, and one who waits for it types at once. Read from the
    channel's own making on, as the room is served and by a restart's recovery alike; the same message come in live, or a reconnect's
    catch-up after it, is the one already answered."""
    y = box.start() if road == "served" else None
    ch, theirs, mine = typed_before(box, 40)
    y = y or box.start()

    async def go():
        y.link.loop = asyncio.get_running_loop()
        if road == "served":
            assert await y.serve_new(NEW) == ("served", words.NEW_ROOM_SERVED)
        else:
            await y.link.recover(ch.id, y.rooms[NEW])
        await y.link.on_message(mine)
        await until(lambda: any("how is the fern" in m.content for m in ch.sent) and not y.rooms[NEW].busy, 30)
        await y.link.catch_up(ch.id, y.rooms[NEW])
        assert not y.rooms[NEW].busy
    asyncio.run(go())
    assert ch.places == [ch.id, mine.id] and [m.content for m in ch.sent if "how is the fern" in m.content] == ["echo: how is the fern"]
    assert y.ledger.inbound_get(str(mine.id))["state"] == "answered" and y.ledger.inbound_get(str(theirs.id)) is None
    assert len(lines := [ln for ln in filed(y, "how is the fern") if f"m:{mine.id}" in ln]) == 1
    assert NEW in lines[0] and audience(NEW, y.room_confs[NEW]) in lines[0]


def test_a_message_live_the_moment_a_new_room_is_served_never_hides_the_one_typed_before_it(box, monkeypatch):
    """The read begins where the last message the room took stands: one that came in live ahead of it would leave the earlier one unread."""
    y = box.start()
    ch, _, mine = typed_before(box, 40)
    later, real = Msg(ch, mine.id + 1, "and the moss", author=NEW_PERSON), y.room_serve

    async def said(*a):                                                # a line of a start's, said as the room is served
        await asyncio.sleep(0.01)
        return "a made-up line"
    monkeypatch.setattr(y, "browsers", said)
    monkeypatch.setattr(y.jobs, "alert", said)
    monkeypatch.setattr(y, "room_serve", lambda *a: real(*a) or asyncio.ensure_future(y.link.on_message(later)) and None)

    async def go():
        y.link.loop = asyncio.get_running_loop()
        assert (await y.serve_new(NEW))[0] == "served"
        await until(lambda: all((y.ledger.inbound_get(str(m.id)) or {}).get("state") == "answered" for m in (mine, later)) and not y.rooms[NEW].busy, 30)
    asyncio.run(go())
    assert ch.places == [ch.id]


def test_a_channel_made_more_than_an_hour_ago_with_no_message_of_the_room_s_is_not_read(box):
    """It has no place to read from, as ever: what stands there was typed to whoever was there before."""
    y = box.start()
    ch, _, mine = typed_before(box, 3700)

    async def go():
        y.link.loop = asyncio.get_running_loop()
        assert (await y.serve_new(NEW))[0] == "served"
        await y.link.recover(ch.id, y.rooms[NEW])
    asyncio.run(go())
    assert ch.places == [] and y.ledger.inbound_get(str(mine.id)) is None and not y.rooms[NEW].busy


def test_a_read_of_what_was_typed_before_that_fails_is_a_log_line_and_the_room_stays_served(box, caplog):
    y = box.start()
    ch, _, mine = typed_before(box, 40)

    async def broken(after=None, **kw):
        ch.places.append(after.id)
        raise OSError(104, "a made-up fault")
        yield
    ch.history = broken

    async def go():
        y.link.loop = asyncio.get_running_loop()
        assert await y.serve_new(NEW) == ("served", words.NEW_ROOM_SERVED)
        await y.link.on_message(mine)                                  # and answers from here
        await until(lambda: any("how is the fern" in m.content for m in ch.sent) and not y.rooms[NEW].busy, 30)
    asyncio.run(go())
    assert ch.places == [ch.id] and NEW in y.link.names and NEW in y.room_confs and box.asked == []
    assert sum("typed there before it was served could not be read" in m for m in caplog.messages) == 1


# T4, what a start refuses
def spoiled(text, add, at=NEW):
    """`text` with `add` as the first lines of `at`'s own table."""
    return text.replace(f"[rooms.{at}]\n", f"[rooms.{at}]\n{add}", 1)


REFUSED = {
    "lists": lambda b: spoiled(block(more=PLAIN), "").replace('also = ["memory/extra"]', 'also = "memory/extra"'),
    "read": lambda b: block(kind=OWNED, more=f'read = ["{b.state}/rooms"]\n'),
    "mcp": lambda b: block(more=PLAIN + '[rooms.new-room.mcp.yerk-web]\ntype = "http"\nurl = "http://127.0.0.1:1/x"\n'),
    "also": lambda b: block(more=PLAIN).replace('"memory/extra"', '"memory/nowhere"'),
    "guard": lambda b: block(more=PLAIN).replace('"layers/new-room"', '"layers/her-room"'),
    "shared": lambda b: block(kind=OWNED, more='layer = "layers/her-room"\n'),
    "people": lambda b: block().replace('shell = "trusted"\n', 'shell = "trusted"\nallow = ["Edit(/x/**)"]\n'),
    "wall": lambda b: block(more=SHELL).replace('"layers/new-room"', '"layers"').replace("people = [41]\n", ""),
    "in a wall": lambda b: block(more=PLAIN).replace('"layers/new-room"', '"layers/walled-room/inner"'),
    "assistant": lambda b: block(more=PLAIN, who=OTHER_BOT),
    "watch": lambda b: block(kind=OWNED, more='watch = "discord:22"\n'),
    "toml": lambda b: "\n[rooms.new-room\n",
}


@pytest.mark.parametrize("why", REFUSED)
def test_a_block_the_start_refuses_is_refused_in_the_start_s_own_words_with_nothing_written_and_nothing_restarted(box, why):
    """Each is put to a real start too, whose line is the one the room hears, paths cut: a fault in the block itself, a layer an
    older room's people or wall refuse, a person who is one of the other assistants."""
    y = box.start()
    y.rooms[WALLED].rp = proc = Process()
    box.add(REFUSED[why](box))
    before, files = kept(y), tree(box.state)
    what, line = serve(y)
    assert what == "refused" and kept(y) == before and not proc.closed and box.asked == []
    assert {p: t for p, t in tree(box.state).items() if p.name != "ledger.sqlite-wal"} == {p: t for p, t in files.items() if p.name != "ledger.sqlite-wal"}
    if why == "toml":
        assert line == words.NEW_ROOM_UNREAD
        return
    with pytest.raises(SystemExit) as start:
        box.start()
    assert line == words.no_paths(str(start.value)) and str(box.home) not in line, line
    if why not in ("watch", "assistant"):              # the file's own reading and the adapter's: every other is room_checks'
        conf = load_toml(box.priv / "rooms.toml")["rooms"][NEW]
        with pytest.raises(SystemExit) as one:
            y.room_checks(NEW, conf, {**y.room_confs, NEW: conf})
        assert str(one.value) == str(start.value)


def test_a_block_is_judged_without_listing_any_room_s_wall_which_a_start_still_builds_whole(box, monkeypatch):
    """Every wall listed to be thrown away took seconds each on a home with hundreds of folders, and a large install has many."""
    listed, real = [], walls.around
    monkeypatch.setattr(walls, "around", lambda root, own: listed.append(root) or real(root, own))
    y = box.start()
    box.add(block())
    assert listed and not listed.clear() and y.judged(NEW)[1] == "" and listed == []


def test_a_name_rooms_toml_does_not_hold_is_refused_and_what_it_says_of_a_served_room_meanwhile_is_never_read(box):
    y = box.start()
    assert serve(y) == ("refused", words.NEW_ROOM_NOT_THERE)
    was = dict(y.room_confs[HERS])
    (box.priv / "rooms.toml").write_text((box.priv / "rooms.toml").read_text().replace(f"people = [{HER}]", "people = [33]") + block())
    assert serve(y)[0] == "served" and y.room_confs[HERS] == was and y.link.people[22] == {HER}


SPOILS = {"read": 'read = ["{state}/rooms"]\n', "mcp": 'mcp = {{ yerk-web = {{ type = "http", url = "http://127.0.0.1:1/x" }} }}\n'}


@pytest.mark.parametrize("why", ["read", "mcp", "guard", "wall"])
def test_a_room_made_with_such_a_block_is_put_back_and_the_line_says_why_and_what_is_left(made, tmp_path, monkeypatch, why):  # noqa: F811
    """Through the new_room tool: the block is out of rooms.toml and the layer in the trash, its channel left to delete by hand,
    nothing restarted, and a reminder another room booked meanwhile is kept, since a room not made takes back its own writes alone."""
    y, home, fake, changes, voice = made
    monkeypatch.setenv("HOME", str(tmp_path))                          # the walls are built around it, never the box's own
    y.link, real, meanwhile = y.channels["example-room"], move.add, '[jobs.fern]\nkind = "note"\n'
    before, toml, jobs = setup.texts(y.private), y.private / "rooms.toml", y.private / "jobs.toml"

    async def add(a, say):
        code = await real(a, say)
        text, lay = toml.read_text(), f'layer = "{(y.private / "tryout").resolve()}"'
        text = spoiled(text, SPOILS[why].format(state=y.state), "tryout-on-yerk") if why in SPOILS else text.replace(
            lay, f'layer = "{(y.private / "layers" / "her-room").resolve()}"' if why == "guard" else f'shell = "trusted"\nlayer = "{y.private}"')
        toml.write_text(text.replace(f"people = [{NEWCOMER}]\n", "") if why in ("read", "wall") else text)
        jobs.write_text(meanwhile)
        return code
    monkeypatch.setattr(move, "add", add)
    confs = {n: dict(c) for n, c in y.room_confs.items()}
    got = tool(y, voice=str(voice))
    reason = {"read": "reaches Yerk's own folders", "mcp": "could pass for Yerk's own tools", "guard": "people needs a `layer` of its own",
              "wall": "cannot wall"}[why]
    assert got["ok"] is False and reason in got["line"] and got["line"].startswith("not made: "), got
    said = got["line"].removeprefix("not made: Yerk would not start with it: ").split("\n")[0]
    assert got["line"] == words.NEW_ROOM_REFUSED.format(why=said, room="tryout-on-yerk", channel=words.PUT_BACK_CHANNEL["deleted"].format(
        room="tryout-on-yerk"))
    assert setup.texts(y.private) == {**before, "jobs.toml": meanwhile} and not (y.private / "tryout").exists()
    assert changes == [] and [c for c in fake.calls if c[0] == "delete_channel"] == [("delete_channel", MADE)]    # nobody wrote there
    assert y.room_confs == confs and "tryout-on-yerk" not in y.made and y.link.names == {"her-room": 11}


@pytest.mark.parametrize("then", ["written", "kept"])
def test_a_refused_room_s_channel_that_somebody_wrote_in_or_discord_will_not_delete_stays_and_the_line_says_so(made, monkeypatch, then):  # noqa: F811
    y, home, fake, changes, voice = made
    y.link, before = y.channels["example-room"], setup.texts(y.private)
    monkeypatch.setattr(y, "judged", lambda name: ({}, "a made-up reason"))
    read = fake.get_channel

    async def get_channel(cid):                                     # the made channel holds a message of somebody's
        return {**await read(cid), **({"last_message_id": "4242"} if then == "written" and cid == MADE else {})}

    async def refused(cid):
        raise move.discord.Forbidden(NS(status=403, reason="Forbidden"), "a placeholder refusal")
    fake.get_channel, fake.delete_channel = get_channel, refused if then == "kept" else fake.delete_channel
    got = tool(y, voice=str(voice))
    assert got == {"ok": False, "line": words.NEW_ROOM_REFUSED.format(why="a made-up reason", room="tryout-on-yerk", channel=words.PUT_BACK_CHANNEL[
        then].format(room="tryout-on-yerk"))} and changes == []
    assert setup.texts(y.private) == before and not (y.private / "tryout").exists()


def test_a_refused_room_that_could_not_be_put_back_is_said_so_since_yerk_will_not_start_on_what_is_left(made, monkeypatch):  # noqa: F811
    y, home, fake, changes, voice = made
    y.link = y.channels["example-room"]
    monkeypatch.setattr(y, "judged", lambda name: ({}, "a made-up reason"))

    def failing(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(setup, "put_back", failing)
    assert tool(y, voice=str(voice)) == {"ok": False, "line": words.NEW_ROOM_LEFT.format(why="a made-up reason", room="tryout-on-yerk")} and changes == []


# T5, the other rooms' walls first
def test_every_room_with_a_wall_gets_one_that_names_the_new_room_before_its_channel_is_answered(box, monkeypatch):
    """One room with a wall up and idle, one with none: the first's process has ended before the new room is in the adapter, and
    the next process of each is walled from the new room's layer and its folder. No owner room's process is touched."""
    (box.priv / "layers" / "second").mkdir()
    for f in ("persona.md", "rulebook.md"):
        shutil.copy(box.priv / f, box.priv / "layers" / "second" / f)
    box.add(block(more=SHELL, who=33).replace("new-room", "second").replace("discord:24", "discord:26"))
    y, order = box.start(), []
    y.rooms[WALLED].rp, y.rooms[HOME].rp = Process(lambda: order.append("closed")), (mine := Process())
    real = y.link.add_room
    monkeypatch.setattr(y.link, "add_room", lambda *a, **k: order.append("added") or real(*a, **k))
    theirs = [box.priv / "layers" / NEW, box.state / "rooms" / NEW]
    assert not denied(y, WALLED, theirs[1]) and not denied(y, "second", theirs[1])
    box.add(block())
    assert serve(y)[0] == "served" and order == ["closed", "added"] and not mine.closed
    assert y.rooms[WALLED].rp is None and y.rooms[WALLED].stale is False
    for n in (WALLED, "second"):
        assert all(denied(y, n, p) for p in theirs), n
    assert denied(y, NEW, box.priv / "layers" / WALLED) and denied(y, NEW, box.state / "rooms" / WALLED)


@pytest.mark.parametrize("begins", ["before", "meanwhile"])
def test_a_room_with_a_wall_in_the_middle_of_a_reply_leaves_the_new_one_to_the_restart_and_is_never_cut(box, monkeypatch, begins):
    """Whether the reply runs as the room is looked at or begins a moment later, as its wall is made: the reply goes on, every
    table is as it was, and where it ran already no other room's process is closed for nothing."""
    y = box.start()
    box.add(block())
    before, r, real = asit(y), y.rooms[WALLED], Room.respec
    r.rp = proc = Process()
    r.busy = begins == "before"
    with monkeypatch.context() as m:
        if begins == "meanwhile":
            m.setattr(Room, "respec", lambda self, *a: setattr(self, "busy", True) or real(self, *a))
        assert serve(y) == ("restart", words.NEW_ROOM_NOT_YET["reply"])
    assert not proc.closed and r.rp is proc and r.stale is (begins == "meanwhile")
    r.busy, r.stale, r.rp = False, False, None
    assert asit(y) == before


def test_the_tool_then_asks_for_the_restart_once_and_says_why_first(made, tmp_path, monkeypatch):  # noqa: F811
    y, home, fake, changes, voice = made
    monkeypatch.setenv("HOME", str(tmp_path))                          # the walls are built around it, never the box's own
    y.link, y.room_confs["her-room"]["shell"], y.rooms["her-room"].busy = y.channels["example-room"], "trusted", True
    got = tool(y, voice=str(voice))
    assert got["ok"] and got["line"].split("\n") == [words.NEW_ROOM_MADE.format(room="tryout-on-yerk", like="her-room", channel=MADE),
                                                    words.NEW_ROOM_NOT_YET["reply"], f"{words.DONE} restart waits"]
    assert [c["name"] for c in changes] == ["tryout-on-yerk"] and y.unserved("tryout-on-yerk") and "tryout-on-yerk" not in y.link.names


def test_the_rooms_with_a_wall_are_closed_all_at_once_off_the_loop_and_off_the_threads_the_hooks_run_on(box):
    """Three of them, each process's end waiting for the other two: closed one after another, the first would wait for good. Meanwhile
    the loop answers, and so does its one shared thread, where every room's gate runs."""
    for i, n in enumerate(("second", "third")):
        (box.priv / "layers" / n).mkdir()
        box.add(block(more=SHELL, who=33 + i).replace("new-room", n).replace("discord:24", f"discord:{26 + i}").replace('persona = "persona.md"\nrulebook = "rulebook.md"\n', ""))
    y, all_in, on = box.start(), threading.Barrier(4), []

    def ends():
        on.append(threading.current_thread())
        all_in.wait(10)
    for n in (WALLED, "second", "third"):
        y.rooms[n].rp = Process(ends)
    box.add(block())

    async def go():
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(1))
        task = asyncio.create_task(y.serve_new(NEW))
        await until(lambda: len(on) == 3)
        assert await asyncio.wait_for(asyncio.to_thread(lambda: "free"), 10) == "free" and NEW not in y.link.names and not task.done()
        threading.Thread(target=all_in.wait, args=(10,)).start()
        return await task
    assert asyncio.run(go())[0] == "served" and threading.main_thread() not in on and len(set(on)) == 3


# T6, serving that fails half way
@pytest.mark.parametrize("fault, line", [(OSError(5, "a made-up fault"), words.NEW_ROOM_NOT_YET["fault"]), (SystemExit("yerkd.toml: a made-up line"), "yerkd.toml: a made-up line")])
def test_a_room_whose_serving_fails_half_way_is_taken_back_whole_and_left_to_the_restart(box, monkeypatch, fault, line):
    y = box.start()
    box.add(block())
    before, real, proc = asit(y), y.room_serve, Process()

    def broken(name, conf, dc):
        real(name, conf, dc)
        y.rooms[name].rp = proc
        raise fault
    monkeypatch.setattr(y, "room_serve", broken)
    assert serve(y) == ("restart", line) and asit(y) == before and proc.closed
    monkeypatch.setattr(y, "room_serve", real)
    assert serve(y)[0] == "served"                                     # nothing left of the first try stands in its way


# T7, the tool
def test_the_tool_s_room_is_served_at_once_on_the_owner_s_words_and_on_their_standing_word_alike(made):  # noqa: F811
    y, home, fake, changes, voice = made
    y.link, turn = y.channels["example-room"], home.inflight
    got = tool(y, voice=str(voice))
    assert got == {"ok": True, "line": words.NEW_ROOM_MADE.format(room="tryout-on-yerk", like="her-room", channel=MADE) + "\n" + words.NEW_ROOM_SERVED}
    assert changes == [] and home.busy and home.inflight is turn and not home.stale, "the asking room's own turn was cut"
    assert y.link.names["tryout-on-yerk"] == int(MADE) and y.link.people[int(MADE)] == {NEWCOMER} and not y.made and not y.unserved("tryout-on-yerk")
    home.inflight = [Inbound("m-4", "owner", JOBS)]
    assert asyncio.run(y.tool_schedule("example-room", {"action": "standing", "room": "her-room", "said": "book the example jobs"}))["ok"]
    word(y, home)

    async def create(guild, kind, **kw):
        return {"id": "78"}
    fake.create_channel = create
    got = ahead(y, home, voice)
    assert got == {"ok": True, "line": words.NEW_ROOM_MADE.format(room="spare-one-on-yerk", like="her-room", channel="78") + words.MAKES_SENDER
                   + words.NEW_ROOM_JOBS.format(word="approve", like="her-room") + "\n" + words.NEW_ROOM_SERVED}
    assert changes == [] and "restart serves" not in got["line"] and "spare-one-on-yerk" in y.rooms and y.senders("example-room")
    book = {"action": "add", "name": "fern", "kind": "note", "when": "2099-01-03 10:00", "what": "Water the example fern.", "room": "spare-one-on-yerk"}
    assert y.unserved("#spare-one-on-yerk") == "" and "spare-one-on-yerk" in y.standing("example-room") and book["room"] in y.jobs.room_confs


@pytest.mark.parametrize("how", ["the MCP server's", "a task's"])
def test_a_call_cancelled_while_its_room_is_being_served_still_ends_with_the_room_served_and_the_lock_held_until_then(made, monkeypatch, how):  # noqa: F811
    """The turn that asked stopped with its call in flight: cut half way, the room would stand in rooms.toml with no channel answered
    and no restart asked, for good. The MCP server's cancel comes again at every turn of the loop, and is waited out, never spun on."""
    y, home, fake, changes, voice = made
    y.link, real, held, go_on = y.channels["example-room"], y.rewall, threading.Event(), threading.Event()
    waits, shield, got = [], asyncio.shield, []
    monkeypatch.setattr(asyncio, "shield", lambda t: waits.append(t) or shield(t))

    async def slow():
        held.set()
        await asyncio.to_thread(go_on.wait, 10)
        return await real()
    monkeypatch.setattr(y, "rewall", slow)

    async def called(scope):
        with scope:
            got.append(await y.tool_new_room("example-room", "tryout", str(NEWCOMER), str(voice), "Someone who tries the room out.", ASK))

    async def go():
        call = asyncio.create_task(called(scope := anyio.CancelScope()))
        await until(held.is_set)
        (call if how == "a task's" else scope).cancel()
        for _ in range(50):
            await asyncio.sleep(0)
        assert y.rooms_lock.locked() and not call.done() and "tryout-on-yerk" not in y.link.names and len(waits) <= 2
        go_on.set()
        await call
    asyncio.run(go())
    assert got[0]["line"].endswith(words.NEW_ROOM_SERVED) and "tryout-on-yerk" in y.link.names and not y.rooms_lock.locked()


def test_two_rooms_made_at_once_are_each_served_by_a_wall_that_names_the_other(made, tmp_path, monkeypatch):  # noqa: F811
    y, home, fake, changes, voice = made
    monkeypatch.setenv("HOME", str(tmp_path))
    toml, ids = y.private / "rooms.toml", iter(("78", "79"))
    toml.write_text(toml.read_text().replace('tools = ["Read"]\nprivacy = "family"', 'tools = ["Read", "Bash"]\nshell = "trusted"\nprivacy = "family"'))
    y.link = y.channels["example-room"]

    async def create(guild, kind, **kw):
        await asyncio.sleep(0.01)
        return {"id": next(ids)}
    fake.create_channel = create

    async def both():
        return await asyncio.gather(*(y.tool_new_room("example-room", n, str(NEWCOMER + i), str(voice), "Someone who tries the room out.", ASK)
                                      for i, n in enumerate(("alpha", "beta"))))
    assert all(r["line"].endswith(words.NEW_ROOM_SERVED) for r in asyncio.run(both())) and changes == []
    for mine, other in (("alpha", "beta"), ("beta", "alpha")):
        assert denied(y, f"{mine}-on-yerk", y.private / other) and denied(y, f"{mine}-on-yerk", y.state / "rooms" / f"{other}-on-yerk")


# T8, what a wall always is, and what it waits for
@pytest.mark.parametrize("person, spelled", [
    (True, ""), (True, "[rooms.new-room.sandbox]\nenabled = true\n"), (True, "[rooms.new-room.sandbox]\nautoAllowBashIfSandboxed = false\n"),
    (True, '[rooms.new-room.sandbox.filesystem]\ndenyRead = ["/srv/x"]\ndenyWrite = ["/srv/y"]\n'),
    (True, "[rooms.new-room.sandbox.network]\nstrictAllowlist = true\nallowedDomains = []\n"), (False, 'layer = "layers/new-room"\n')])
def test_a_room_with_a_wall_never_starts_with_its_sandbox_off_or_a_command_allowed_outside_it(box, person, spelled):
    """What a close leaves of a room's process rests on it: inside the sandbox nothing a shell started outlives its command or the
    close, so no process on an older wall is left once every one is closed. However the room's table spells it, served or started."""
    y = box.start()
    box.add((block() if person else block(kind=OWNED, more='shell = "trusted"\n')) + spelled)
    assert serve(y)[0] == "served"
    for d in (y, box.start()):
        sandbox = d.spec_for(NEW).settings["sandbox"]
        assert (sandbox["enabled"], sandbox["allowUnsandboxedCommands"], sandbox["failIfUnavailable"]) == (True, False, True) and "excludedCommands" not in sandbox


@pytest.mark.parametrize("spelled", ["enabled = false\n", "allowUnsandboxedCommands = true\n", "failIfUnavailable = false\n", 'excludedCommands = ["docker"]\n'])
def test_a_room_with_a_wall_whose_table_would_turn_its_sandbox_off_is_refused_running_as_at_a_start(box, spelled):
    y = box.start()
    box.add(block() + "[rooms.new-room.sandbox]\n" + spelled)
    what, line = serve(y)
    with pytest.raises(SystemExit) as start:
        box.start()
    assert (what, line) == ("refused", words.no_paths(str(start.value))) and "needs the daemon's wall whole" in line


def test_the_close_a_serving_asks_is_waited_for_before_the_new_room_is_answered(box):
    y, gate, began = box.start(), threading.Event(), threading.Event()
    r = y.rooms[WALLED]
    r.rp = slow = Process(lambda: began.set() or gate.wait(10))
    box.add(block())

    async def go():
        task = asyncio.create_task(y.serve_new(NEW))
        await until(lambda: began.is_set() and NEW in y.room_confs)
        for _ in range(20):
            await asyncio.sleep(0.005)
        assert not task.done() and NEW not in y.link.names and NEW not in y.rooms
        gate.set()
        return await task
    assert asyncio.run(go())[0] == "served" and slow.closed and r.rp is None


def test_a_process_that_will_not_close_leaves_the_new_room_to_the_restart(box):
    y = box.start()

    def broken():
        raise OSError(5, "a made-up fault")
    before = asit(y)
    y.rooms[WALLED].rp = Process(broken)
    box.add(block())
    assert serve(y) == ("restart", words.NEW_ROOM_NOT_YET["close"]) and asit(y) == before


# T9, no process of a room from before the new one is up, or can still come up, as the new one is answered
MANY = 20                                             # seconds a test's own gate stands at most


def late(monkeypatch, rp, how="close"):
    """`rp`'s end (`how`) made to last until the gate opens, its process up meanwhile. A close is asked for real and finds the process
    stopped by a signal, as a shell running in the background keeps a real one up to 15 s; an end_now, which kills after 5 s, is itself
    held. Whether it was asked, and the gate."""
    asked, gate, real = threading.Event(), threading.Event(), getattr(rp, how)
    if how == "close":
        rp.proc.send_signal(signal.SIGSTOP)

    def end(*a, **k):
        asked.set()
        if how != "close":
            gate.wait(MANY)
        return real(*a, **k)
    monkeypatch.setattr(rp, how, end)
    return asked, NS(set=lambda: rp.proc.send_signal(signal.SIGCONT)) if how == "close" else gate


def running(rp):
    """Whether the operating system has a process of `rp`'s: never Yerk's own word for it."""
    return rp.proc is not None and rp.proc.poll() is None


def started(y, name=WALLED):
    """Room `name` with its process up, a real one (the fake Claude Code), as a turn's start leaves it."""
    r = y.rooms[name]
    r._start(r._account())
    assert running(r.rp)
    return r, r.rp


def beside(r, monkeypatch):
    """One more process of `r`'s up, the room's own now, while an older one still closes: a start waits for that close 30 s at most
    (Room._start), here not at all."""
    with monkeypatch.context() as m:
        m.setattr(r.exited, "wait", lambda most: False)
        r._start(r._account(), fresh=True)
    return r.rp


def forked(r):
    """A copy of the room's session made as a turn's end in its band makes one (Room._ended): its thread starts it."""
    with r.lock:
        r._fork_off()
    assert r.fork is not None
    return r.fork


def ended(r, thread="precompact"):
    """The copy's own thread is over: nothing of it starts after this."""
    end = time.monotonic() + MANY
    while any(t.name == f"{thread}-{r.name}" for t in threading.enumerate()):
        assert time.monotonic() < end, "never over"
        time.sleep(0.005)


def answered(y, monkeypatch, *procs):
    """Which of `procs` were up at the moment the new room's channel was answered: a row of them for each room put in the adapter."""
    rows, real = [], y.link.add_room
    monkeypatch.setattr(y.link, "add_room", lambda *a, **k: rows.append([running(p) for p in procs]) or real(*a, **k))
    return rows


async def waits(task, most=0.5):
    """Whether a serving is still not over after a time the whole of one fits in many times."""
    return not (await asyncio.wait({task}, timeout=most))[0]


def walled_from(box, settings):
    """Whether a process launched with `settings` keeps its shell from the new room's layer and its folder."""
    fs = settings["sandbox"]["filesystem"]
    return all(any(p.resolve().is_relative_to(Path(e)) for e in fs[k]) for p in (box.priv / "layers" / NEW, box.state / "rooms" / NEW)
               for k in ("denyRead", "denyWrite"))


def on_disk(box):
    """What the walled room's next process is launched with, and every other settings file in its folder."""
    folder = box.state / "rooms" / WALLED
    return json.loads((folder / "settings.json").read_text()), sorted(p.name for p in folder.glob("settings-*"))


def held_start(monkeypatch, at):
    """The next copy's start held until the gate opens: "before" its launch, or "inside" it, its settings not written yet."""
    began, gate, settings, write = threading.Event(), threading.Event(), RoomProcess.launch_settings, engine.write_private

    def hold(mine):
        if mine and not began.is_set():
            began.set()
            gate.wait(MANY)
    if at == "before":
        monkeypatch.setattr(RoomProcess, "launch_settings", lambda self: hold(self.fork_of) or settings(self))
    else:
        monkeypatch.setattr(engine, "write_private", lambda path, *a: hold(path.name.startswith("settings")) or write(path, *a))
    return began, gate


@pytest.mark.parametrize("at", ["before", "inside"])
def test_a_copy_still_starting_when_a_room_is_made_never_comes_up_on_the_wall_from_before_it(box, monkeypatch, at):
    """A turn's end, a quiet room's compaction or `yerk room freshen` makes a copy on the live process's own wall, and a new room can be
    made in the moment it takes to start. Not launched yet, it never is, and its settings are written nowhere; caught in the middle
    of its launch, it is up for a moment, and the new room is answered only once it has ended."""
    y = box.start()
    r, live = started(y)
    was = on_disk(box)
    began, gate = held_start(monkeypatch, at)
    copy = forked(r)
    assert began.wait(MANY) and copy.proc is None and not walled_from(box, copy.spec.settings)
    box.add(block())
    rows = answered(y, monkeypatch, live, copy)

    async def go():
        task = asyncio.create_task(y.serve_new(NEW))
        if at == "inside":
            await until(lambda: not running(live))
            assert await waits(task) and NEW not in y.link.names and not running(live)
            gate.set()
        return await asyncio.wait_for(task, MANY)
    try:
        assert asyncio.run(go())[0] == "served" and rows == [[False, False]]
    finally:
        gate.set()
    ended(r)
    assert (copy.proc is None) is (at == "before") and not running(copy), "a process came up on the older wall once the room was answered"
    assert on_disk(box) == was == (live.spec.settings, [])             # the older file, untouched by the copy, and nothing of the copy's left
    engine.SessionLock(box.state / "locks" / f"{copy.session_id}.lock").acquire().release()     # what it took is free


def test_a_copy_already_up_has_ended_before_a_new_room_is_answered_however_long_that_takes(box, monkeypatch, end_compaction):
    y = box.start()
    r, live = started(y)
    copy = forked(r)
    began, gate = late(monkeypatch, copy, "end_now")
    box.add(block())
    rows = answered(y, monkeypatch, live, copy)

    async def go():
        await until(lambda: running(copy))
        task = asyncio.create_task(y.serve_new(NEW))
        await until(began.is_set)
        await until(lambda: not running(live))
        assert await waits(task) and NEW not in y.link.names and running(copy) and not running(live)
        gate.set()
        return await asyncio.wait_for(task, MANY)
    try:
        assert asyncio.run(go())[0] == "served" and rows == [[False, False]]
    finally:
        gate.set()
    ended(r)


def compacted():
    """A copy's compaction, over."""
    t = Turn(started=time.time())
    t.ended, t.outcome, t.compacted, t.context = time.time(), "ok", {}, 10
    return t


def way_back(r, a):
    """A room moved to a new session goes back (`yerk room freshen ROOM --back`)."""
    (r.state / "rooms" / r.name / "moved.json").write_text(json.dumps({
        "from": "an-older-session", "from_transcript": "", "from_account": "one", "copy": "a-copy", "copy_transcript": "", "to": a.session_id,
        "at": time.time(), "from_audience": a.spec.audience}))
    assert r.back()[0]


def in_fast_mode(r, a):
    """A copy taken by a room that runs in fast mode: launched without it, it closes at once (_take, _took)."""
    r.ran = NS(fast=True, model=sorted(engine.FAST_MODELS)[0])
    with r.lock:
        took = r._take(a, compacted(), time.time())
    r._took(*took)


def moved_on(r, a, copy=False):
    """A copy that goes on, on today's start (_today, _took): the process it was made from closes in a thread of its own, and the copy's
    closes at once, since the start is taken by its next."""
    other = NS(fork_of="a-session", session_id="a-copy", record=lambda *a, **k: None, close=lambda: None)
    r.rp = None
    r.exited.clear()
    r._took(a if copy else other, compacted(), time.time(), None if copy else a, 0, 0, 0, True, 5)


def replaced(r, a):
    """A copy taken: the process it was made from closes in a thread of its own (_take, _took)."""
    copy = Process()
    copy.adopt, copy.session_id, copy.fork_of, copy.record = (lambda: None), "a-copy", "a-session", lambda *a, **k: None
    with r.lock:
        took = r._take(copy, compacted(), time.time())
    r._took(*took)


CLOSERS = {                                           # who ends it: how it is asked, and which of its ends that comes down to
    "the reaper": (lambda r, a: r.reap_idle(None, True), "close"),
    "a change of its settings": (lambda r, a: r.respec("a made-up change"), "close"),
    "a copy taken in fast mode": (in_fast_mode, "close"),
    "a move": (moved_on, "close"),
    "the way back": (way_back, "close"),
    "who it answers changed": (lambda r, a: r._new_audience(), "close"),
    "a copy taken": (replaced, "close"),
    "a copy dropped": (lambda r, a: setattr(r, "rp", None) or r._dropped(a, None, time.time(), "a made-up reason"), "end_now"),
    "a copy moved": (lambda r, a: moved_on(r, a, copy=True), "close"),
}


@pytest.mark.parametrize("who", CLOSERS)
def test_whoever_ends_a_process_from_before_a_new_room_it_has_ended_before_that_one_is_answered(box, monkeypatch, who):
    """Each of them ends one late, as a shell in the background holds it, while the close this serving asks, of a process the room
    started since, ends first: the new room waits for the last of the two."""
    y = box.start()
    r, older = started(y)
    if who == "the reaper":                                            # of a copy the room took: its process as any other from then on
        older = forked(r)
        ended(r)
        assert r.rp is older
    ask, how = CLOSERS[who]
    began, gate = late(monkeypatch, older, how)
    threading.Thread(target=ask, args=(r, older), daemon=True).start()
    assert began.wait(MANY) and r.rp is not older
    newer = beside(r, monkeypatch)
    if who == "a copy taken":                                          # a second one, the process it took the place of closed first
        replaced(r, newer)
    box.add(block())
    rows = answered(y, monkeypatch, older, newer)

    async def go():
        if who == "the way back":                                      # the room is held meanwhile, as in a reply
            assert await y.serve_new(NEW) == ("restart", words.NEW_ROOM_NOT_YET["reply"]) and running(older) and NEW not in y.link.names
            gate.set()
            await until(lambda: not r.busy)
            return await y.serve_new(NEW)
        task = asyncio.create_task(y.serve_new(NEW))
        await until(lambda: not running(newer))
        assert await waits(task) and NEW not in y.link.names and running(older)
        gate.set()
        return await asyncio.wait_for(task, MANY)
    try:
        assert asyncio.run(go())[0] == "served" and rows == [[False, False]]
    finally:
        gate.set()


@pytest.mark.parametrize("fast", [False, True], ids=["taken", "taken in fast mode"])
def test_a_copy_taken_while_the_reaper_closes_the_process_it_was_made_from_leaves_the_new_room_waiting_for_that_one(box, monkeypatch, fast):
    """The reaper's minute copies a quiet room and then closes its process: the copy, compacted meanwhile, is the room's next process,
    or with fast mode on closes at once. Its own close, or this serving's of it, ends first, and said so for both."""
    y = box.start()
    r, older = started(y)
    read, compacts = RoomProcess.read_turn, threading.Event()
    monkeypatch.setattr(RoomProcess, "read_turn", lambda self, *a, **k: (self.fork_of and compacts.wait(MANY)) and None or read(self, *a, **k))
    copy = forked(r)
    began, gate = late(monkeypatch, older)
    threading.Thread(target=r.reap_idle, args=(None, True), daemon=True).start()
    assert began.wait(MANY) and r.rp is None and not r.exited.is_set()
    r.ran = NS(fast=fast, model=sorted(engine.FAST_MODELS)[0])
    compacts.set()
    ended(r)                                                            # taken
    assert (r.rp is None and not running(copy)) if fast else (r.rp is copy and running(copy))
    box.add(block())
    rows = answered(y, monkeypatch, older, copy)

    async def go():
        task = asyncio.create_task(y.serve_new(NEW))
        await until(lambda: not running(copy))
        assert await waits(task) and NEW not in y.link.names and running(older)
        gate.set()
        return await asyncio.wait_for(task, MANY)
    try:
        assert asyncio.run(go())[0] == "served" and rows == [[False, False]]
    finally:
        gate.set()


@pytest.mark.parametrize("copy_is", ["up, its end slow", "in the middle of its launch"])
def test_a_message_right_after_the_new_wall_is_asked_for_runs_on_it_and_neither_holds_the_new_room_up_nor_is_ended(box, monkeypatch, end_compaction, copy_is):
    """Its process started after the ask, so its wall names the new room: only those from before are waited for. And what a copy of before
    writes as it is launched is never what that process is launched with."""
    y, ch = box.start(), box.chans[CHANNEL[WALLED]]
    r, first = started(y)
    if copy_is.startswith("up"):
        copy = forked(r)
        began, gate = late(monkeypatch, copy, "end_now")
    else:
        began, gate = held_start(monkeypatch, "inside")
        copy = forked(r)
    box.add(block())

    async def go():
        y.link.loop = asyncio.get_running_loop()
        await until(lambda: running(copy) if copy_is.startswith("up") else began.is_set())
        task = asyncio.create_task(y.serve_new(NEW))
        await until(lambda: r.fork is None and not running(first) and began.is_set())
        await y.link.on_message(Msg(ch, 950, "how is the fern", author=HIS))
        await until(lambda: any("how is the fern" in m.content for m in ch.sent) and not r.busy, 30)
        assert not task.done() and NEW not in y.link.names
        rows = answered(y, monkeypatch, first, copy, r.rp)
        gate.set()
        return await asyncio.wait_for(task, MANY), rows
    try:
        got, rows = asyncio.run(go())
    finally:
        gate.set()
    ended(r)
    assert got[0] == "served" and rows == [[False, False, True]] and running(r.rp) and not running(copy)
    assert walled_from(box, r.rp.spec.settings) and on_disk(box) == (r.rp.spec.settings, [])


def test_a_process_that_has_not_ended_when_the_wait_is_over_leaves_the_new_room_to_the_restart(box, monkeypatch):
    """Its close came back and the operating system still has it: the line says a room's process did not close, and every table is as it was."""
    y, gone = box.start(), Room.gone
    r, stuck = started(y)
    monkeypatch.setattr(stuck, "close", lambda *a: None)
    monkeypatch.setattr(Room, "gone", lambda self, *a: gone(self, *a, 0.3))        # the wait, its 60 s cut short
    assert r.reap_idle(None, True) and r.rp is None
    before = asit(y)
    box.add(block())
    try:
        assert serve(y) == ("restart", words.NEW_ROOM_NOT_YET["close"]) and asit(y) == before and running(stuck)
    finally:
        RoomProcess.close(stuck)
    assert serve(y)[0] == "served"


def test_the_room_s_list_of_its_processes_holds_none_that_has_ended_after_twenty_turns_copies_and_closes(box, monkeypatch):
    y = box.start()
    r, starts, real = y.rooms[WALLED], [], RoomProcess.start
    monkeypatch.setattr(RoomProcess, "start", lambda self, **k: starts.append(self) or real(self, **k))

    async def go():
        y.link.loop = asyncio.get_running_loop()
        for n in range(20):
            assert r.submit(Inbound(f"9{n:02}", "person", f"turn {n}")) == "started"
            await until(lambda: not r.busy, 30)
            assert running(r.rp) and r.rp in r.procs and len(r.procs) <= 2, n
            if n % 5 == 2:
                assert forked(r) in r.procs                            # taken as it ends, the process before it closing
                await until(lambda: r.fork is None and r.rp is starts[-1], 30)
            elif n % 5 == 4:
                (r.respec if n % 2 else lambda: r.reap_idle(None, True))()
    asyncio.run(go())
    assert len(starts) == 8 and r.rp is None
    ended(r, "precompact-old")
    assert not r.reap_idle() and r.procs == [] and not any(running(p) for p in starts)
    monkeypatch.setattr(RoomProcess, "launch_settings", lambda self: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        r._start(r._account())                                          # a start that failed can start nothing later
    assert len(starts) == 9 and not r.reap_idle() and r.procs == []


def test_the_second_process_one_start_makes_is_on_the_list_as_the_first_was(box, monkeypatch):
    """A start whose own /fast on had no answer closes that process and runs on another (Room._start)."""
    y = box.start()
    r, starts, real = y.rooms[WALLED], [], RoomProcess.start

    def start(self, **k):
        starts.append(self)
        assert self in r.procs
        got = real(self, **k)
        self.fast_lost = len(starts) == 1
        return got
    monkeypatch.setattr(RoomProcess, "start", start)
    r.fast_told = True                                                  # its line about fast mode is said already
    r._start(r._account())
    assert len(starts) == 2 and not running(starts[0]) and r.rp is starts[1] and r.procs == [r.rp]


# what else a start does for a room, and what may stand in its way
def test_a_loop_over_the_rooms_that_waits_half_way_goes_on_when_one_is_served_meanwhile(box, monkeypatch):
    """The reaper's and a reconnect's catch-up each wait inside a loop over the rooms: a room added in between would end the first,
    and yerkd with it, and leave the rooms after it in the second unread."""
    y, seen = box.start(), []
    box.add(block())
    monkeypatch.setattr(dmod, "log", NS(info=lambda *a: None, warning=lambda *a: seen.append(a), exception=lambda *a: seen.append(a)))
    reaped, caught, half = [], [], asyncio.Event()
    for n, r in y.rooms.items():
        r.idle_compact, r.moved_sweep = (lambda: None), (lambda n=n: reaped.append(n))
        r.reap_idle = lambda n=n: time.sleep(0.01)

    async def catch_up(cid, room):
        caught.append(room.name)
        if room.name != NEW:                                           # the new one's own, as it is served
            half.set()
            await served.wait()
    y.link.catch_up, y.link.recovered, served = catch_up, True, asyncio.Event()

    async def go():
        reaper, ready = asyncio.create_task(Yerkd.reap(y, 0.01)), asyncio.create_task(y.link.on_ready())     # the reaper as it runs
        await until(lambda: reaped and half.is_set())
        assert (await y.serve_new(NEW))[0] == "served"
        served.set()
        await ready
        n = len(reaped)
        await until(lambda: len(reaped) > n + 4)
        assert not reaper.done(), reaper
        reaper.cancel()
    asyncio.run(go())
    assert caught == [HOME, NEW, HERS, WALLED] and seen == []


def test_the_rooms_tables_are_read_by_other_threads_while_one_is_added():
    """A loop over each reads what it held as the loop began, whole, whatever is added or goes meanwhile."""
    t = RoomTable({"a": 1, "b": 2})
    got = [(k, t.__setitem__(k + "x", 0)) for k in t] + [(k, t.pop("a", None)) for k, _ in t.items()]
    assert [k for k, _ in got] == ["a", "b", "a", "b", "ax", "bx"] and t == {"b": 2, "ax": 0, "bx": 0} and {**t} == dict(t) == t
    assert sorted(t) == ["ax", "b", "bx"] and json.loads(json.dumps(t)) == t and list(t.values()) == [2, 0, 0]
    assert isinstance(memory.INBOXES, RoomTable)


def test_a_person_s_room_has_its_browser_s_file_before_its_first_process_and_nothing_an_older_room_of_its_name_left_open(box):
    """What a start does ahead of any room's process (Yerkd.browsers, walls.tmp_emptied): its browser add-on stops on a missing file; a
    login an older person of that name saved is not typed for this one, and that room's temp folder is empty."""
    y, at = box.start(), logins.folders(box.priv, NEW)
    logins.save(box.priv, "a-shop", "https://shop.example", "her", "a-made-up-pass", room=NEW, by=99, alone=lambda: 99)
    assert "a-made-up-pass" in (at / logins.ENV).read_text()
    (tmp := box.state / "rooms" / NEW / "tmp" / "old").mkdir(parents=True)
    (tmp / "shell-output").write_text("an older person's\n")
    box.add(block())
    assert serve(y)[0] == "served"
    assert (at / logins.ENV).is_file() and "a-made-up-pass" not in (at / logins.ENV).read_text() and not tmp.exists()


def test_yerk_status_names_a_served_room_and_the_start_s_time_stays_the_start_s(box):
    y = box.start()
    was = json.loads((box.state / "yerkd.json").read_text())
    box.add(block())
    assert serve(y)[0] == "served" and json.loads((box.state / "yerkd.json").read_text()) == {**was, "rooms": sorted([*was["rooms"], NEW])}


def test_a_room_made_while_a_restart_is_on_its_way_joins_it_as_it_always_has(made):  # noqa: F811
    """A change whose restart fails its proof is put back with rooms.toml as it was before that change, a room served meanwhile
    gone with it and nobody told: so it joins that restart's list."""
    y, home, fake, changes, voice = made
    y.link = y.channels["example-room"]
    setup.keep_waits(y.state, {"unit": "a-unit", "changes": [{"name": "voice", "op": "on"}]})
    got = tool(y, voice=str(voice))
    assert got["ok"] and got["line"].split("\n")[1:] == [words.NEW_ROOM_NOT_YET["waits"], f"{words.DONE} restart waits"] and len(changes) == 1
    assert "tryout-on-yerk" not in y.room_confs and "tryout-on-yerk" not in y.link.names


def systemd_says(monkeypatch, word):
    """What `systemctl is-active` prints of the waiting run's unit; every other word asked of it fails the test. The units asked about."""
    units = []

    def ctl(self, *args):
        units.append(args)
        return subprocess.CompletedProcess(args, 0, word and f"{word}\n", "")
    monkeypatch.setattr(setup.deploy.Systemd, "ctl", ctl)
    return units


def left_behind(b, *rooms):
    """The record of a restart that waits, asked for in each of `rooms` ("" at the terminal)."""
    setup.keep_waits(b.state, {"unit": "yerkd-standin", "last": 1.0, "asked": {r: 1.0 for r in rooms if r},
                               "changes": [{"name": f"c{i}", "op": "on", **({"room": r} if r else {})} for i, r in enumerate(rooms)]})


@pytest.mark.parametrize("word", ["inactive", "failed", "unknown"])
def test_a_waiting_restart_that_a_machine_took_down_with_it_is_closed_at_the_start_and_the_next_new_room_is_served_live(box, monkeypatch, word):
    """The machine went down in the wait: the record stood for good with nothing waiting, and every new room was told that a restart was needed. This start has read
    what its changes wrote, so the room that asked is told so, once however often it asked, and the next start says nothing more."""
    units = systemd_says(monkeypatch, word)
    left_behind(box, HOME, "", HOME)
    y = box.start()
    assert units == [("is-active", "yerk-setup-restart")] and setup.waits(box.state) == {}
    line = f"{words.DONE} yerkd has started again since: what this room asked for is in, and nothing waits for a restart any more"
    assert setup.told_lines(box.state) == [{"room": HOME, "line": line}]
    box.add(block())
    assert serve(y)[0] == "served" and box.asked == []
    said = []

    async def notify(room, text):
        said.append((room, text))
        return ["1"]
    y.link.notify = notify
    asyncio.run(y.say_told(wait=0.0, every=0.01))
    assert said == [(HOME, line)] and setup.told_lines(box.state) == []
    y = box.start()
    assert setup.told_lines(box.state) == [] and len(units) == 1


@pytest.mark.parametrize("word", ["active", "activating", "deactivating", ""], ids=["active", "activating", "deactivating", "no-answer"])
def test_a_restart_that_waits_yet_keeps_its_record_through_any_number_of_other_starts(box, monkeypatch, word):
    """Its unit runs, or systemd says nothing of it, which is no word that it is gone: nothing is told, and a new room joins it."""
    systemd_says(monkeypatch, word)
    left_behind(box, HOME)
    was = (box.state / setup.WAITS).read_bytes()
    for _ in range(3):
        y = box.start()
        assert (box.state / setup.WAITS).read_bytes() == was and setup.told_lines(box.state) == []
    box.add(block())
    assert serve(y) == ("restart", words.NEW_ROOM_NOT_YET["waits"])


def test_a_record_that_cannot_be_closed_never_keeps_yerkd_from_its_start(box, monkeypatch, caplog):
    left_behind(box, HOME)

    def ctl(self, *args):
        raise subprocess.TimeoutExpired("systemctl", 180)
    monkeypatch.setattr(setup.deploy.Systemd, "ctl", ctl)
    y = box.start()
    assert y.link is not None and setup.waits(box.state)["changes"] and "could not be closed" in caplog.text


def test_nothing_is_served_once_yerkd_is_stopping_whenever_the_stop_comes(box, monkeypatch):
    y = box.start()
    box.add(block())
    before, real = asit(y), y.rewall

    async def stopped():
        y.stopping.set()
        return await real()
    monkeypatch.setattr(y, "rewall", stopped)
    assert serve(y) == ("restart", words.NEW_ROOM_NOT_YET["stopping"]) and asit(y) == before       # as its walls were made
    assert serve(y) == ("restart", words.NEW_ROOM_NOT_YET["stopping"]) and asit(y) == before       # and ahead of it


def test_a_room_on_a_channel_another_one_has_or_a_name_still_served_is_left_to_the_restart(box):
    y = box.start()
    toml = (box.priv / "rooms.toml").read_text()
    for text, line in ((block().replace("discord:24", "discord:22"), "channel"), (block().replace("discord:24", "a-console"), "channel")):
        (box.priv / "rooms.toml").write_text(toml + text)
        before = asit(y)
        assert serve(y) == ("restart", words.NEW_ROOM_NOT_YET[line]) and asit(y) == before
    assert serve(y, HERS) == ("restart", words.NEW_ROOM_NOT_YET["there"]) and asit(y) == before


def test_a_room_made_by_an_older_person_s_name_with_people_the_owner_added_by_asking_answers_them_as_at_a_start(box):
    y = box.start()
    (box.state / "rooms" / NEW).mkdir(parents=True)
    (box.state / "rooms" / NEW / "override.json").write_text(json.dumps({"people": [{"id": "77", "name": "a-friend"}]}))
    box.add(block())
    assert serve(y)[0] == "served" and y.link.people[24] == {NEW_PERSON, 77} and y.room_confs[NEW]["people"] == [NEW_PERSON, 77]
    assert y.listed[NEW] == {NEW_PERSON} and y.rooms[NEW].conf is y.room_confs[NEW]
