"""Checks that an owner room administers the rooms rooms.toml names in its `administers` with its own tools: its schedule and worker
tools set jobs and workers for them, its send posts into them with no approve, and its Read, Grep, Glob, Write and Edit reach their
layer and work folder. The case behind it: an owner room asked to book a timed watch for a person's room it runs had the schedule
tool refuse it (a room books for itself only), could not open that sealed room's files, and waited on an approve for each send
into it, so the watch was booked from the owner's command line instead. A room with no `administers`, a room whose privacy is not
owner and a sealed room keep the walls they had."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_people_workers import go, people
from test_room_work_read import opened, work_files
from test_trusted_room import layout
from test_worker_folder_read import reads
from test_workers import Record

from yerk_ai import gates, workers
from yerk_ai import words as W
from yerk_ai.config import rooms
from yerk_ai.daemon import Yerkd

WATCH = {"action": "add", "name": "hourly-check", "when": "hourly", "what": "date", "kind": "script", "deliver": "tell"}


def edits(path: Path, rules: list[str]) -> bool:
    """An Edit rule as reads() reads a Read one: the folder and every file under it."""
    return reads(path, [f"Read({r[len('Edit('):]}" for r in rules if r.startswith("Edit(/")])


def written(path: Path, perms: dict) -> bool:
    """Claude Code's answer for a Write or an Edit of `path`: an allow rule reaches it and no deny does."""
    return edits(path, perms["allow"]) and not edits(path, perms["deny"])


def admin(tmp_path, monkeypatch, names: tuple[str, ...] = ("family-room",)):
    """The scratch home of the trusted-room checks, its owner room work-room administering `names`, and a recording job runner."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    y.room_confs["work-room"]["administers"] = list(names)
    y.workers.launcher = Record()
    y.workers.conf.per_account = 5
    for name in y.room_confs:
        y.rooms.setdefault(name, NS())
    jobs = []

    async def handle(caller, req):
        jobs.append((caller, req))
        return {"ok": True}
    y.jobs.handle = handle
    return y, private, state, jobs


def test_an_owner_room_books_jobs_and_starts_workers_for_the_rooms_it_administers(tmp_path, monkeypatch):
    """The wall: the schedule tool refused a watch for another room, a room starting workers for itself only. A room it
    administers takes the same add and the same start a room makes for itself; any room it does not still gets the line,
    and so does every room once the key is gone. A people room's own call keeps to its own room, as before."""
    y, private, state, jobs = admin(tmp_path, monkeypatch)

    async def go():
        return {"job": await y.tool_schedule("work-room", {**WATCH, "room": "family-room"}),
                "worker": await y.tool_worker("work-room", {"action": "start", "brief": "tidy the room's notes", "room": "family-room"}),
                "not listed": await y.tool_schedule("work-room", {**WATCH, "room": "example-room"}),
                "not listed worker": await y.tool_worker("work-room", {"action": "start", "brief": "x", "room": "example-room"}),
                "theirs": await y.tool_worker("family-room", {"action": "start", "brief": "x", "room": "work-room"})}
    out = asyncio.run(go())
    assert out["job"] == {"ok": True} and jobs == [("work-room", {**WATCH, "room": "family-room"})]
    assert out["worker"].get("line") != W.WORKER_OWN_ROOM.format(room="family-room")   # past the wall; its walled start: below
    assert out["not listed"] == out["not listed worker"] == {"ok": False, "line": W.WORKER_OWN_ROOM.format(room="example-room")}
    assert out["theirs"] == {"ok": False, "line": W.WORKER_OWN_ROOM.format(room="work-room")}
    assert y.administered("work-room") == ["family-room"] and y.administered("family-room") == y.administered("example-room") == []
    y.room_confs["work-room"].pop("administers")
    assert asyncio.run(y.tool_schedule("work-room", {**WATCH, "room": "family-room"})) == {
        "ok": False, "line": W.WORKER_OWN_ROOM.format(room="family-room")} and len(jobs) == 1


def test_a_worker_it_starts_for_a_room_with_people_it_administers_runs_behind_that_rooms_walls(tmp_path, monkeypatch):
    """A worker started for a room with people it administers is that room's own people worker, as a timed agent job's run
    for that room is: its layer alone, hidden, the people cap at most, one at a time, never the owner's model, account or
    add-ons. An account, a model, a brief file or add-ons named for it are refused in a line naming the room, and so is a
    second while one runs; a room with people and no walls of its own gets no worker at all."""
    p = people(tmp_path, monkeypatch)
    p.y.workers.conf.per_account = 5
    p.y.room_confs["work-room"]["administers"] = ["family-room"]
    theirs, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "Sort the recipes.", "room": "family-room", "cap_minutes": 600}))
    assert theirs["ok"] and theirs["room"] == "family-room", theirs
    spec = json.loads((Path(theirs["staging"]) / "worker.json").read_text())
    assert spec["people"] is True and spec["layer"] == str((p.private / "mom").resolve()) and spec["hidden"] is True
    assert spec["cap"] == workers.PEOPLE_CAP * 60 and theirs["cap_minutes"] == workers.PEOPLE_CAP
    for named in ({"account": p.y.accounts[0].name}, {"model": "m"}, {"brief_file": "/x"}, {"addons": ["web"]}):
        out, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "x", "room": "family-room", **named}))
        assert out == {"ok": False, "line": W.WORKER_THERE_ASKS.format(room="family-room")}, named
    again, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "x", "room": "family-room"}))
    assert again == {"ok": False, "line": W.WORKER_THERE_ONE.format(room="family-room", id=theirs["id"])}
    assert len(p.units.calls) == 1
    q = people(tmp_path / "open", monkeypatch, mom='tools = ["Read", "Grep", "Glob"]\n')
    q.y.room_confs["work-room"]["administers"] = ["family-room"]
    out, = go(q.y.tool_worker("work-room", {"action": "start", "brief": "x", "room": "family-room"}))
    assert out == {"ok": False, "line": W.WORKER_THERE_NO_WALLS.format(room="family-room")} and q.units.calls == []


def test_a_sealed_owner_room_and_a_room_that_is_not_the_owners_administer_none(tmp_path, monkeypatch):
    """The start refuses the key on them; one set on a running table anyway opens nothing, the line as before."""
    y, private, state, jobs = admin(tmp_path, monkeypatch)
    y.room_confs["work-room"]["sealed"] = True
    y.room_confs["family-room"]["administers"] = ["example-room"]
    assert y.administered("work-room") == y.administered("family-room") == [] and y.admin_files("work-room") == []
    assert asyncio.run(y.tool_schedule("work-room", {**WATCH, "room": "family-room"})) == {
        "ok": False, "line": W.WORKER_OWN_ROOM.format(room="family-room")} and jobs == []


def test_a_send_into_a_room_it_administers_goes_with_no_approve_and_any_other_still_holds(tmp_path, monkeypatch):
    """The wall: a send into another room waited for the owner's approve each time. Into a room it administers the gate lets
    it go, by the room's name or its channel; into any other room, from a room that is not the owner's or a sealed one, the
    send-elsewhere rule holds it as before."""
    y, private, state, jobs = admin(tmp_path, monkeypatch)
    s, send = gates.Settings(trash=("trash",), external=dict(gates.EXTERNAL)), "mcp__yerk__send"
    channel = str(y.room_confs["family-room"]["channel"])
    for to in ("family-room", channel, channel.partition(":")[2]):
        assert gates.external_hit(send, {"room": to, "text": "a note"}, "work-room", s, y.room_confs) is None, to
    held = gates.external_hit(send, {"room": "example-room", "text": "a note"}, "work-room", s, y.room_confs)
    assert held is not None and held[0] == "send-elsewhere"
    y.room_confs["family-room"]["administers"] = ["work-room"]
    assert gates.external_hit(send, {"room": "work-room", "text": "a note"}, "family-room", s, y.room_confs)[0] == "send-elsewhere"
    y.room_confs["work-room"]["sealed"] = True
    assert gates.external_hit(send, {"room": "family-room", "text": "a note"}, "work-room", s, y.room_confs)[0] == "send-elsewhere"


def test_its_file_tools_read_and_write_the_layer_and_work_folder_of_a_room_it_administers(tmp_path, monkeypatch):
    """The wall: a sealed room's files (its voice, its persona, its rulebook, in a layer of its own) were shut to the room
    running it. Its Read, Grep, Glob, Write and Edit now reach that layer and that room's work folder, a file made after the
    process started too; that room's browser sign-ins, the secrets, the rest of the private folder and every room it does not
    administer stay as they were, and nothing of it is an --add-dir its shell could write."""
    y, private, state, jobs = admin(tmp_path, monkeypatch)
    lay, work = (private / "mom").resolve(), (state / "rooms" / "family-room" / "work")
    (lay / "rooms").mkdir()
    voice = lay / "rooms" / "family-room.md"
    voice.write_text("# how this room talks\n")
    spec = y.spec_for("work-room")
    perms = spec.settings["permissions"]
    files = [voice, lay / "persona.md", *work_files(work)]
    assert y.admin_files("work-room") == [lay, work.resolve()]
    assert all(opened(f, perms) and written(f, perms) for f in files)
    later = work_files(work, ("later/new.md",))[0]
    assert opened(later, perms) and written(later, perms)
    profile = work.resolve() / "browser" / "profile" / "Default" / "Cookies"
    assert not opened(profile, perms) and not written(profile, perms)
    for p in (private / "rooms.toml", private / "yerkd.toml", private / "main" / "persona.md", private / "secrets" / "discord.token",
              state / "rooms" / "example-room" / "work" / "notes.md", state / "rooms" / "family-room" / "mcp.json"):
        assert not written(p.resolve(), perms), p
    assert not opened((private / "secrets" / "discord.token").resolve(), perms)
    assert not any(a.is_relative_to(lay) or a.is_relative_to(work.resolve()) for a in spec.add_dirs)
    assert str(lay) not in str(spec.settings.get("sandbox"))
    y.room_confs["work-room"].pop("administers")
    assert not any(written(f, y.spec_for("work-room").settings["permissions"]) for f in files)


def test_a_layer_shared_with_another_room_or_holding_the_private_folder_is_never_opened(tmp_path, monkeypatch):
    """A room it administers whose layer is the private folder itself (an owner room with no `layer`), or one another room
    shares, gets its work folder alone: a rule on that layer would open rooms.toml, the memory or another room's files."""
    y, private, state, jobs = admin(tmp_path, monkeypatch, ("example-room", "family-room"))
    y.room_confs["example-room"].pop("layer", None)
    y.room_confs["example-quiet"]["layer"] = "mom"
    rs = (state / "rooms").resolve()
    assert y.admin_files("work-room") == [rs / "example-room" / "work", rs / "family-room" / "work"]
    perms = y.spec_for("work-room").settings["permissions"]
    assert not written((private / "rooms.toml").resolve(), perms) and not written((private / "mom" / "persona.md").resolve(), perms)


@pytest.mark.parametrize("value, why", [
    ('"family-room"', "must be a list of room names"),
    ('["nobody-room"]', "names nobody-room, which is no room in rooms.toml"),
    ('["work-room"]', "names work-room, which is the room itself"),
])
def test_the_start_refuses_an_administers_of_another_shape(tmp_path, monkeypatch, value, why):
    home, private, state = layout(tmp_path, monkeypatch)
    text = (private / "rooms.toml").read_text().replace('layer = "main"\n', f'layer = "main"\nadministers = {value}\n', 1)
    with pytest.raises(SystemExit, match=why):
        rooms(private, text)


def test_the_start_takes_it_on_an_owner_room_and_refuses_it_on_any_other(tmp_path, monkeypatch):
    home, private, state = layout(tmp_path, monkeypatch)
    base = (private / "rooms.toml").read_text()
    good = base.replace('layer = "main"\n', 'layer = "main"\nadministers = ["family-room"]\n', 1)
    assert rooms(private, good)["work-room"]["administers"] == ["family-room"]
    for extra in ('administers = ["work-room"]\n', 'sealed = true\nadministers = ["work-room"]\n'):
        bad = base.replace('layer = "mom"\n', f'layer = "mom"\n{extra}', 1)
        with pytest.raises(SystemExit, match="administers needs an owner room that is not sealed"):
            rooms(private, bad)
    sealed = base.replace('layer = "main"\n', 'layer = "main"\nsealed = true\nadministers = ["family-room"]\n', 1)
    with pytest.raises(SystemExit, match="administers needs an owner room that is not sealed"):
        rooms(private, sealed)
    with pytest.raises(SystemExit, match="which is no room"):          # a name is a name: no pattern is read
        rooms(private, base.replace('layer = "main"\n', 'layer = "main"\nadministers = ["family-*"]\n', 1))


def test_a_room_made_like_one_that_administers_others_administers_none(tmp_path, monkeypatch):
    """`yerk room add` makes an owner room like another one; what that room administers is its own and never copied, so a new
    room is given the key by hand or not at all."""
    from yerk_ai.config import REPO, load_toml
    from yerk_ai.move import block_of
    t = load_toml(REPO / "examples" / "rooms" / "owner.toml")
    like = {"channel": "discord:1", "privacy": "owner", "model": "m", "administers": ["family-room"]}
    block = block_of(t, like, {"name": "new-on-yerk", "channel": "2"})
    assert "administers" not in block and block["model"] == "m"
