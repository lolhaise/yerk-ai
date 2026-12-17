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
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace as NS

import anyio
import pytest
from test_discord import BOT, Chan, Msg
from test_new_room import ASK, MADE, NEWCOMER, made, tool, tree  # noqa: F401  (new_room on a fake Discord, setup's restart kept)
from test_standing_rooms import JOBS, ahead, word

import yerk_ai.channels.discord as dmod
from yerk_ai import logins, memory, move, setup, walls, words
from yerk_ai.accounts import Account
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE, RoomTable, audience, load_toml, people, room_id, rooms
from yerk_ai.daemon import Yerkd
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
    assert got["line"] == words.NEW_ROOM_REFUSED.format(why=said, room="tryout-on-yerk")
    assert setup.texts(y.private) == {**before, "jobs.toml": meanwhile} and not (y.private / "tryout").exists()
    assert changes == [] and not [c for c in fake.calls if c[0] == "delete_channel"]
    assert y.room_confs == confs and "tryout-on-yerk" not in y.made and y.link.names == {"her-room": 11}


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
    before, r = asit(y), y.rooms[WALLED]
    r.rp = proc = Process()
    if begins == "before":
        r.busy = True
    else:
        real = r.respec
        monkeypatch.setattr(r, "respec", lambda why: setattr(r, "busy", True) or real(why))
    assert serve(y) == ("restart", words.NEW_ROOM_NOT_YET["reply"]) and not proc.closed and r.rp is proc and r.stale is (begins == "meanwhile")
    r.busy, r.stale, r.rp = False, False, None
    vars(r).pop("respec", None)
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


@pytest.mark.parametrize("ending", ["its own", "the reaper's", "a copy's"])
def test_a_process_that_ends_late_is_waited_for_before_the_new_room_is_answered(box, ending):
    """The close this serving asked, one the minute's reaper had begun just before, and the one of the process a compacted copy took
    the place of, which closes off the room's path: each runs on an older wall until it has ended."""
    y, gate, began = box.start(), threading.Event(), threading.Event()
    r = y.rooms[WALLED]
    slow = Process(lambda: began.set() or gate.wait(10))
    if ending == "a copy's":
        r.rp, took = Process(), threading.Thread(target=r._old_gone, args=(slow, r.replaced))
        r.replaced.clear()
        took.start()
    else:
        r.rp = slow
        if ending == "the reaper's":
            threading.Thread(target=r.reap_idle, args=(None, True)).start()
            began.wait(10)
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


def test_a_copy_taken_clears_the_wait_for_the_process_it_replaced_until_that_one_has_ended(box):
    """Room._take and _took themselves, whose old process closes in a thread of its own."""
    y, gate = box.start(), threading.Event()
    r, old, copy = y.rooms[WALLED], Process(lambda: gate.wait(10)), Process()
    copy.adopt, copy.session_id, copy.fork_of, copy.record = (lambda: None), "a-copy", "a-session", lambda *a, **k: None
    turn = NS(context=10, ended=time.time(), outcome="ok", compacted=1)
    r.rp = old
    with r.lock:
        took = r._take(copy, turn, time.time())
    assert r.rp is copy and not r.gone(0.01)
    r._took(*took)
    assert not r.gone(0.01)
    gate.set()
    assert r.gone(10) and old.closed


def test_a_process_that_will_not_close_leaves_the_new_room_to_the_restart(box):
    y = box.start()

    def broken():
        raise OSError(5, "a made-up fault")
    before = asit(y)
    y.rooms[WALLED].rp = Process(broken)
    box.add(block())
    assert serve(y) == ("restart", words.NEW_ROOM_NOT_YET["close"]) and asit(y) == before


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
    assert caught == [HOME, HERS, WALLED] and seen == []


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
