"""Checks that each of your own rooms runs every room of the install with its own tools (need 184). The case behind it: a room
told to run every room had its `schedule` call for another room refused, since a room booked jobs and started workers for
itself only, and another room's own files (its persona, rulebook and voice, its layer) sat outside its Read; the room then
took the step with the owner's command line instead. An owner room that is not sealed now books any kind of job and starts a
worker for any room, a room with people's worker running behind that room's walls as a timed job for it does, and reads
every other room's own files, read only. A sealed room and a room whose privacy is not owner keep to their own."""
import asyncio
import json
from pathlib import Path

from test_jobs import FakeSystemd
from test_people_workers import BROWSER, go, people
from test_room_scope import install
from test_room_work_read import opened
from test_trusted_room import layout
from test_worker_folder_read import reads
from test_workers import Busy

from yerk_ai import abilities, jobs, workers
from yerk_ai import words as W
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd


def test_an_owner_room_books_every_kind_of_job_for_another_room_and_a_sealed_one_books_for_itself_only(tmp_path):
    """The wall: an owner room's `schedule` add naming another room was refused with the own-room line, so a watch meant to
    tell a person's room its new mail was booked from the owner's command line. An owner room that is not sealed now books
    a script watch, an agent job and a note for any room, each written for that room, and removes them; a sealed owner room
    and a room with people still book for themselves only, and nothing of theirs is written."""
    y = install(tmp_path, sealed=True, family=True)
    y.jobs.units = FakeSystemd(tmp_path / "units")
    path = y.jobs.path

    def ask(caller, **req):
        return asyncio.run(y.tool_schedule(caller, req))
    watch = {"action": "add", "name": "inbox-watch", "kind": "script", "when": "*:0/5", "what": "echo a new letter",
             "deliver": "tell", "wakes": 2, "room": "family-room"}
    out = ask("example-room", **watch)
    assert out["ok"] and out["room"] == "family-room", out
    job = jobs.load(path)[0]["inbox-watch"]
    assert (job.kind, job.room, job.deliver) == ("script", "family-room", "tell")
    for kind, what in (("agent", "Sort the example shelf."), ("note", "Remind them the example parcel comes today.")):
        assert ask("live-room", action="add", name=f"for-them-{kind}", kind=kind, when="2099-01-03 10:00", what=what, room="family-room")["ok"], kind
    assert {n: j.room for n, j in jobs.load(path)[0].items() if n.startswith("for-them")} == {"for-them-agent": "family-room",
                                                                                            "for-them-note": "family-room"}
    assert ask("example-room", action="add", name="theirs", kind="note", when="2099-01-03 10:00", what="Water the example fern.",
               room="live-room")["ok"] and jobs.load(path)[0]["theirs"].room == "live-room"          # another owner room's too
    assert ask("example-room", action="remove", name="inbox-watch")["ok"] and "inbox-watch" not in jobs.load(path)[0]
    for room in ("example-room", "family-room"):                     # a sealed owner room: its own room only, as before
        assert ask("frozen-room", **{**watch, "name": "x", "room": room}) == {"ok": False, "line": W.WORKER_OWN_ROOM.format(room=room)}
    assert ask("family-room", **{**watch, "name": "x", "kind": "note", "room": "example-room"}) == {"ok": False, "line": W.JOBS_OWNER_ONLY}
    assert ask("frozen-room", **{**watch, "name": "own", "room": "frozen-room"})["ok"]
    assert "[jobs.x]" not in path.read_text()
    assert ask("example-room", **{**watch, "name": "x", "room": "no-such-room"}) == {
        "ok": False, "error": f"no room 'no-such-room'; rooms: {', '.join(y.room_confs)}"}


def test_an_owner_rooms_worker_for_another_room_starts_there_and_one_for_a_room_with_people_behind_its_walls(tmp_path, monkeypatch):
    """A worker an owner room starts for another owner room runs as that room's, its card and result there. One for a room
    with people is that room's own people worker, as a timed job's run for it is: its layer alone, hidden, its cap at most
    the people cap, one at a time; an account, a model, a brief file or an add-on not that room's own named for it is refused
    in a line naming the room, and so is a second while one runs. A sealed owner room still starts for itself only."""
    p = people(tmp_path, monkeypatch)
    p.y.workers.conf.per_account = 5
    p.y.rooms["example-room"] = Busy()                                # live, as the fixture's two rooms are
    there, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "Tidy the example notes.", "room": "example-room"}))
    assert there["ok"] and there["room"] == "example-room", there
    assert not json.loads((Path(there["staging"]) / "worker.json").read_text()).get("people")
    theirs, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "Sort the recipes.", "room": "family-room", "cap_minutes": 600}))
    assert theirs["ok"] and theirs["room"] == "family-room", theirs
    spec = json.loads((Path(theirs["staging"]) / "worker.json").read_text())
    assert spec["people"] is True and spec["layer"] == str((p.private / "mom").resolve()) and spec["hidden"] is True
    assert spec["cap"] == workers.PEOPLE_CAP * 60 and theirs["cap_minutes"] == workers.PEOPLE_CAP
    for named in ({"account": p.y.accounts[0].name}, {"model": "m"}, {"brief_file": "/x"}):
        out, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "x", "room": "family-room", **named}))
        assert out == {"ok": False, "line": W.WORKER_THERE_ASKS.format(room="family-room")}, named
    out, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "x", "room": "family-room", "addons": ["web"]}))
    assert out == {"ok": False, "line": W.WORKER_THERE_ADDON.format(room="family-room", addons="none", name="web")}
    again, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "x", "room": "family-room"}))
    assert again == {"ok": False, "line": W.WORKER_THERE_ONE.format(room="family-room", id=theirs["id"])}
    p.y.room_confs["example-quiet"]["sealed"] = True
    sealed, = go(p.y.tool_worker("example-quiet", {"action": "start", "brief": "x", "room": "work-room"}))
    assert sealed == {"ok": False, "line": W.WORKER_OWN_ROOM.format(room="work-room")}
    assert len(p.units.calls) == 2


def own_and_other(confs, *names):
    """Each named room's table gives two add-ons (`browser` and `web`), and its worker add-ons name `browser` alone."""
    for name in names:
        conf = confs[name]
        confs[name] = {**conf, "allow": [*conf.get("allow", []), "mcp__browser", "mcp__web"], "mcp": {"browser": BROWSER, "web": BROWSER},
                       "worker_addons": ["browser"]}


def test_a_worker_for_a_room_with_people_takes_that_rooms_own_add_ons_and_one_not_its_own_is_refused_naming_the_room(tmp_path, monkeypatch):
    """need 184's cold read: an owner room's worker for a room with people refused every add-on, though that room's own start
    names its own. It now takes what that room's own start takes: one of its own worker add-ons starts it, served from outside
    its unit as that room's own worker's are; one the room's table gives outside its worker add-ons is refused in one line
    naming the room, and nothing is started or served."""
    p = people(tmp_path, monkeypatch)
    own_and_other(p.y.room_confs, "family-room")
    out, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "Sort the recipes.", "room": "family-room", "addons": ["web"]}))
    assert out == {"ok": False, "line": W.WORKER_THERE_ADDON.format(room="family-room", addons="mcp__browser", name="web")}
    assert p.units.calls == [] and p.units.served == []
    out, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "Sort the recipes.", "room": "family-room", "addons": ["browser"]}))
    assert out["ok"] and out["room"] == "family-room", out
    assert set(json.loads((Path(out["staging"]) / "mcp.json").read_text())["mcpServers"]) == {"browser", "yerk"} and len(p.units.served) == 1


def test_an_agent_job_for_a_room_with_people_takes_what_that_rooms_own_start_takes_and_the_rest_is_refused_at_booking(tmp_path):
    """need 184's cold read: an agent job an owner room booked for a room with people took an account, a model and any add-on
    of that room's table, each failing or dropped only at its fire, while a worker started for it refused them. Both ways in
    now take what that room's own start takes: one of its own add-ons is booked; an account, a model or an add-on not its own
    is refused at the booking in one line naming the room, and nothing is written to the jobs file. An agent job for another
    owner room takes the same fields as before."""
    y = install(tmp_path, family=True)
    y.jobs.units = FakeSystemd(tmp_path / "units")
    path, model = y.jobs.path, next(iter(y.workers.models))             # a model on the install's list
    rooms = y.private / "rooms.toml"                                   # each sync reads the add-ons there again
    text = rooms.read_text()
    for name in ("family-room", "example-room"):
        text = text.replace(f"[rooms.{name}]\n", f'[rooms.{name}]\nallow = ["mcp__browser", "mcp__web"]\nworker_addons = ["browser"]\n')
        text += "".join(f'\n[rooms.{name}.mcp.{s}]\ntype = "stdio"\ncommand = "{BROWSER["command"]}"\n' for s in ("browser", "web"))
    rooms.write_text(text)
    y.room_confs.update(jobs.room_confs(y.private) or {})

    def book(room, **more):
        return asyncio.run(y.tool_schedule("live-room", {"action": "add", "name": f"sort-{room}", "kind": "agent", "when": "2099-01-03 10:00",
                                                         "what": "Sort the example shelf.", "room": room, **more}))
    asks = W.JOB_THERE_ASKS.format(room="family-room")
    for more, line in (({"account": "example"}, asks), ({"model": model}, asks),
                       ({"addons": ["web"]}, W.WORKER_THERE_ADDON.format(room="family-room", addons="mcp__browser", name="web"))):
        assert book("family-room", **more) == {"ok": False, "line": line}, more
        assert "sort-family-room" not in (path.read_text() if path.is_file() else ""), more
    assert book("family-room", addons=["browser"])["ok"] and jobs.load(path)[0]["sort-family-room"].addons == ("browser",)
    assert book("example-room", account="example", model=model, addons=["web"])["ok"]
    job = jobs.load(path)[0]["sort-example-room"]
    assert (job.room, job.account, job.model, job.addons) == ("example-room", "example", model, ("web",))


def test_a_room_with_people_and_no_walls_of_its_own_gets_no_worker_from_an_owner_room(tmp_path, monkeypatch):
    """With no trusted shell a room with people has no walls of its own for a worker, so a timed job for it is held; an owner
    room's start for it gets none either, in one line, and no unit is made."""
    q = people(tmp_path, monkeypatch, mom='tools = ["Read", "Grep", "Glob"]\n')
    out, = go(q.y.tool_worker("work-room", {"action": "start", "brief": "Sort the recipes.", "room": "family-room"}))
    assert out == {"ok": False, "line": W.WORKER_THERE_NO_WALLS.format(room="family-room")} and q.units.calls == []


def test_an_owner_rooms_read_reaches_every_other_rooms_own_files_read_only(tmp_path, monkeypatch):
    """Each other room's layer opens whole when it is a folder of its own; one whose layer is the private folder itself opens
    only the persona, rulebook and voice files rooms.toml names, so the rest of the private folder stays shut to a room whose
    own layer is narrower. Rules only, never an added folder, the secrets' denies kept; nothing inside the asker's own layer,
    which it reads already; none for a room with people."""
    home, private, state = layout(tmp_path, monkeypatch)
    for f in ("mom/persona.md", "mom/rulebook.md", "mom/rooms/example-room.md", "mom/notes/later.md"):
        (private / f).parent.mkdir(parents=True, exist_ok=True)
        (private / f).write_text("a line of the room's own\n")
    y = Yerkd(private, state)
    p = private.resolve()
    assert y.layer_reads("work-room") == [f"Read(/{p / 'persona.md'})", f"Read(/{p / 'rulebook.md'})", f"Read(/{p / 'rooms' / 'example-room.md'})",
                                          f"Read(/{p / 'rooms' / 'example-quiet.md'})", f"Read(/{p / 'mom'}/**)"]
    spec = y.spec_for("work-room")
    perms = spec.settings["permissions"]
    assert set(y.layer_reads("work-room")) <= set(perms["allow"]) and not any(Path(d).resolve().is_relative_to(p / "mom") for d in spec.add_dirs)
    assert all(opened(p / f, perms) for f in ("mom/persona.md", "mom/notes/later.md", "persona.md", "rooms/example-quiet.md"))
    assert not any(opened(p / f, perms) for f in ("rooms.toml", "yerkd.toml", "accounts.toml", "secrets/discord.token"))
    assert y.layer_reads("example-room") == []                      # its own layer is the private folder: all of it already
    assert y.layer_reads("family-room") == [] and not reads(p / "persona.md", y.spec_for("family-room").settings["permissions"]["allow"])
    y.room_confs["example-quiet"]["sealed"] = True
    assert y.layer_reads("example-quiet") == [] and y.room_reads("example-quiet") == []


def test_a_layer_that_is_or_holds_the_home_or_state_folder_opens_only_the_files_named_outside_the_state_folder(tmp_path, monkeypatch):
    """A layer is a folder of its own only when it neither is nor holds the private, state or home folder nor sits in the state
    folder: one that does opens its named files alone, and none of those that lie in the state folder."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    for layer in (str(home), str(home / ".local"), str(state / "rooms" / "family-room")):
        y.room_confs["family-room"]["layer"] = layer
        rules = y.layer_reads("work-room")
        assert not any(r.startswith(f"Read(/{Path(layer).resolve()}/**") for r in rules), layer
        named = [f"Read(/{(Path(layer) / f).resolve()})" for f in ("persona.md", "rulebook.md", "rooms/example-room.md")]
        assert all((r in rules) is not Path(layer).resolve().is_relative_to(state.resolve()) for r in named), (layer, rules)


def test_a_room_asked_whether_it_runs_another_room_answers_from_the_entry(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    for asked in ("do you have admin over every room?", "can you book a job for another room?", "read another room's rulebook"):
        assert [e["key"] for e in abilities.asked(asked, y.memory)] == ["room-admin"], asked
