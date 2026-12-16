"""Checks that a room with people's shell is shut out of every door its people's workers are shut out of. A worker started from
such a room runs in a unit that shuts each of workers.DOORS that is there (/run, the user's runtime folder, /mnt, /dev/shm, the
journals' /var/log, /dev/vsock, /dev/fuse, /dev/dxg) and has a /var/tmp of its own (PrivateTmp); the room's own shell runs under
Claude Code's sandbox with the daemon's wall as its settings (walls.wall), which lays / read only and hides each path it denies.
So the wall denies the same doors, read from DOORS each time it is built, and /var/tmp, and re-opens the resolver's file read
only when it lives under one of them; an owner room's wall is as it was. Every room, person, door and folder here is made up."""
import functools
from pathlib import Path

from test_trusted_room import covered, layout

from yerk_ai import science, walls, workers
from yerk_ai.daemon import Yerkd


def made_up(tmp_path: Path, *names: str) -> list[Path]:
    """Made-up doors under the test's own folder, each made but one whose name starts with "absent"."""
    out = [tmp_path / "box" / n for n in names]
    for d in out:
        if not d.name.startswith("absent"):
            d.mkdir(parents=True)
    return out


def owner_room(private: Path) -> None:
    """The made-up work room, an owner room, given a shell inside the daemon's wall."""
    rooms = private / "rooms.toml"
    rooms.write_text(rooms.read_text().replace("[rooms.work-room]\n", '[rooms.work-room]\nshell = "trusted"\n', 1))


def test_a_people_rooms_shell_is_denied_each_door_its_workers_units_shut_whether_or_not_it_is_there_and_var_tmp(tmp_path, monkeypatch):
    """[T1]: a room with people's wall, as its settings carry it to the room's start, denies its shell every door of DOORS, in
    DOORS' order, and /var/tmp (the unit's own, PrivateTmp) after them; a door that is not there is named all the same, by its
    own path: the wall is built once per process start and Claude Code reads each named deny again at every command, so a door
    that appears while the process runs is hidden from its next command, and one left out would stay open until it ends."""
    home, private, state = layout(tmp_path, monkeypatch)
    run, log, shm, absent, var_tmp = made_up(tmp_path, "run", "log", "shm", "absent-vsock", "var-tmp")
    assert getattr(walls, "VAR_TMP", None) == Path("/var/tmp"), "a room with people's wall names no /var/tmp, the unit's own by PrivateTmp"
    monkeypatch.setattr(workers, "DOORS", ((run, "empty"), (log, "gone"), (absent, "gone"), (shm, "own")))
    monkeypatch.setattr(walls, "VAR_TMP", var_tmp, raising=False)
    monkeypatch.setattr(walls, "TMP", tmp_path / "absent-tmp", raising=False)     # the test's folder may sit under the box's /tmp
    y = Yerkd(private, state)
    assert y.people("family-room"), "the road was not driven: the family room is not a room with people"
    deny = y.spec_for("family-room").settings["sandbox"]["filesystem"]["denyRead"]
    shut = [e for e in deny if Path(e).is_relative_to(tmp_path / "box")]
    assert shut == [str(run), str(log), str(absent), str(shm), str(var_tmp)], (f"a room with people's shell is not denied each door "
                                                                               f"its workers' units shut, there or not, then /var/tmp: {shut}")


def test_a_people_rooms_wall_reopens_the_resolver_file_when_it_lives_under_a_door_it_shuts(tmp_path, monkeypatch):
    """[T2]: the file that says where DNS is, a link to a file under a made-up /run (systemd-resolved's), re-opened read only
    (allowRead) by its real path in a room with people's wall, which shuts that /run, so the room's network names resolve;
    nothing else under the door is re-opened, and the link itself is not what is named."""
    home, private, state = layout(tmp_path, monkeypatch)
    (run,) = made_up(tmp_path, "run")
    real, conf = run / "resolve" / "stub-resolv.conf", tmp_path / "box" / "resolv.conf"
    real.parent.mkdir()
    real.write_text("# a made-up resolver file\n")
    conf.symlink_to(real)
    monkeypatch.setattr(workers, "DOORS", ((run, "empty"),))
    monkeypatch.setattr(walls, "VAR_TMP", tmp_path / "absent-var-tmp", raising=False)   # the test's folder may sit under the box's
    monkeypatch.setattr(workers, "resolver", functools.partial(workers.resolver, conf))     # the box's file, made up
    assert workers.resolver() == [real], "the road was not driven: the worker units would not bind the made-up file back"
    y = Yerkd(private, state)
    opened = [e for e in y.spec_for("family-room").settings["sandbox"]["filesystem"]["allowRead"] if Path(e).is_relative_to(tmp_path / "box")]
    assert opened == [str(real)], f"a room with people's wall does not re-open the resolver's file under the /run it shuts: {opened}"


def test_an_owner_rooms_wall_names_no_door_and_is_as_it_was(tmp_path, monkeypatch):
    """[T3, the control]: an owner room whose shell runs inside the daemon's wall keeps that wall as it was: its denied reads
    are its own table's and the walled folders, its re-opened reads the owner's Python libraries and the rooms' data-science
    Python, and no door of DOORS (made-up or the box's), no /var/tmp and no resolver file is among them."""
    home, private, state = layout(tmp_path, monkeypatch)
    owner_room(private)
    run, log = made_up(tmp_path, "run", "log")
    real, conf = run / "resolv.conf", tmp_path / "box" / "resolv.conf"
    real.write_text("# a made-up resolver file\n")
    conf.symlink_to(real)
    box = [d for d, _ in workers.DOORS]
    monkeypatch.setattr(workers, "DOORS", ((run, "empty"), (log, "gone")))
    monkeypatch.setattr(workers, "resolver", functools.partial(workers.resolver, conf))
    y = Yerkd(private, state)
    assert y.owner("work-room") and not y.people("work-room"), "the road was not driven: the work room is not an owner room"
    fs = y.wall("work-room")["filesystem"]
    table = dict(y.room_confs["work-room"].get("sandbox") or {}).get("filesystem", {})
    assert fs["denyRead"] == list(dict.fromkeys([*table.get("denyRead", []), *map(str, y.walled("work-room"))])), \
        f"an owner room's denied reads are not its table's and the walled folders alone: {fs['denyRead']}"
    assert fs["allowRead"] == [str(p) for p in [*walls.site_packages(), *science.reads(state)]], \
        f"an owner room's re-opened reads are not the Python libraries alone: {fs['allowRead']}"
    doors = [*box, Path("/var/tmp"), Path("/tmp")]      # by their own names: the test's folders may sit under one of them
    named = [e for k in ("denyRead", "denyWrite", "allowRead") for e in fs.get(k, []) if Path(e) in doors or Path(e).is_relative_to(tmp_path / "box")]
    assert named == [], f"an owner room's wall names a door only a room with people's shuts: {named}"


def test_a_people_rooms_wall_reads_its_doors_from_doors_itself_each_time_it_is_built(tmp_path, monkeypatch):
    """[T4]: the people wall holds every path of the box's own workers.DOORS that is there, and a door added to DOORS is in the
    next wall built, with nothing else changed: one list feeding a people room's workers' units and its shell, never a copy."""
    home, private, state = layout(tmp_path, monkeypatch)
    monkeypatch.setattr(walls, "VAR_TMP", tmp_path / "absent-var-tmp", raising=False)   # the test's folder may sit under the box's
    y = Yerkd(private, state)
    assert y.people("family-room"), "the road was not driven: the family room is not a room with people"
    there = [str(d) for d, _ in workers.DOORS if d.exists()]
    assert there, "the road was not driven: no door of DOORS is there on this box"
    deny = y.wall("family-room")["filesystem"]["denyRead"]
    assert [e for e in deny if e in there] == there, f"a room with people's wall misses a door of DOORS that is there: {there}, {deny}"
    run, added = made_up(tmp_path, "run", "added")
    monkeypatch.setattr(workers, "DOORS", ((run, "empty"),))
    before = y.wall("family-room")["filesystem"]["denyRead"]
    assert str(run) in before and str(added) not in before, f"the road was not driven: the made-up door is not read: {before}"
    monkeypatch.setattr(workers, "DOORS", ((run, "empty"), (added, "gone")))
    after = y.wall("family-room")["filesystem"]["denyRead"]
    at = before.index(str(run)) + 1
    assert after == [*before[:at], str(added), *before[at:]], f"a door added to DOORS is not in the next people wall, or more changed: {before} then {after}"


def test_a_door_that_holds_a_people_rooms_own_folders_is_denied_around_them(tmp_path, monkeypatch):
    """[T5]: a door that holds the room's own folders (a made-up one holding the whole made-up home, as a box whose folders sit
    under /var/tmp has it) is denied around them, as the wall walks the home: an entry beside them denied, the door itself
    not, and nothing of the room's own folders, its layer and its folder in the state folder, covered."""
    home, private, state = layout(tmp_path, monkeypatch)
    (beside,) = made_up(tmp_path, "beside")
    monkeypatch.setattr(workers, "DOORS", ((tmp_path, "gone"),))
    monkeypatch.setattr(walls, "VAR_TMP", tmp_path / "absent-var-tmp", raising=False)
    y = Yerkd(private, state)
    deny = y.wall("family-room")["filesystem"]["denyRead"]
    mine = [p for p in (private / "mom", state / "rooms" / "family-room") if covered(p.resolve(), deny)]
    assert mine == [], f"a door that holds a room with people's own folders denies them to its shell: {mine}"
    assert str(tmp_path / "box") in deny and str(tmp_path) not in deny, f"the door is not denied around the room's own folders: {deny}"


def test_a_door_that_is_a_link_holding_a_people_rooms_own_folders_is_denied_around_them_by_its_real_path(tmp_path, monkeypatch):
    """[T6]: a door that is a link to a folder holding the whole made-up home: read by its real path, as the sandbox lays each
    deny, nothing of the room's own folders is covered and an entry beside them is denied."""
    real = tmp_path / "real-door"
    real.mkdir()
    home, private, state = layout(real, monkeypatch)
    (link := tmp_path / "door-link").symlink_to(real)
    (beside := real / "beside").mkdir()
    monkeypatch.setattr(workers, "DOORS", ((link, "gone"),))
    monkeypatch.setattr(walls, "VAR_TMP", tmp_path / "absent-var-tmp", raising=False)
    y = Yerkd(private, state)
    assert y.people("family-room"), "the road was not driven: the family room is not a room with people"
    deny = [str(Path(e).resolve()) for e in y.wall("family-room")["filesystem"]["denyRead"]]
    mine = [p for p in (private / "mom", state / "rooms" / "family-room") if covered(p.resolve(), deny)]
    assert mine == [], f"a door that is a link denies a room with people its own folders: {mine}"
    assert str(beside.resolve()) in deny, f"the door is not denied around the room's own folders: {deny}"


def test_the_resolver_file_under_a_door_that_is_a_link_is_reopened_by_its_real_path(tmp_path, monkeypatch):
    """[T7]: the resolver's file under a made-up /run that DOORS names through a link: re-opened read only by its real path."""
    home, private, state = layout(tmp_path, monkeypatch)
    real_run, link_run = tmp_path / "box" / "real-run", tmp_path / "box" / "run-link"
    (real_run / "resolve").mkdir(parents=True)
    link_run.symlink_to(real_run)
    real, conf = real_run / "resolve" / "stub-resolv.conf", tmp_path / "box" / "resolv.conf"
    real.write_text("# a made-up resolver file\n")
    conf.symlink_to(real)
    monkeypatch.setattr(workers, "DOORS", ((link_run, "empty"),))
    monkeypatch.setattr(walls, "VAR_TMP", tmp_path / "absent-var-tmp", raising=False)
    monkeypatch.setattr(workers, "resolver", functools.partial(workers.resolver, conf))
    fs = Yerkd(private, state).wall("family-room")["filesystem"]
    opened = [e for e in fs["allowRead"] if Path(e).is_relative_to(tmp_path / "box")]
    assert opened == [str(real)], f"the resolver under a door that is a link is not re-opened: {opened}"


def test_a_door_that_is_a_link_is_named_by_its_real_path_as_the_sandbox_lays_it(tmp_path, monkeypatch):
    """[T8]: the deny the settings carry for a door that is a link is the door's real path, where the sandbox hides it."""
    home, private, state = layout(tmp_path, monkeypatch)
    real_run, link_run = tmp_path / "box" / "real-run", tmp_path / "box" / "run-link"
    real_run.mkdir(parents=True)
    link_run.symlink_to(real_run)
    monkeypatch.setattr(workers, "DOORS", ((link_run, "empty"),))
    monkeypatch.setattr(walls, "VAR_TMP", tmp_path / "absent-var-tmp", raising=False)
    deny = Yerkd(private, state).wall("family-room")["filesystem"]["denyRead"]
    shut = [e for e in deny if Path(e).is_relative_to(tmp_path / "box")]
    assert shut == [str(real_run)], f"a door that is a link is not named by its real path: {shut}"
