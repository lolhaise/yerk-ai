"""Checks that a room with people's shell is shut out of /mnt, whatever is mounted there. Its wall (Yerkd.wall) denies the owner's
files by their own paths under the home, and WSLg mounts the whole root disk a second time, read only, at /mnt/wslg/distro, with
the Windows drives at /mnt/<letter>: Claude Code's sandbox hides each denied path with a mount at that path and lays nothing on
a second mount, so the same files would be read there. The daemon's own worker units shut /mnt for that reason (workers.DOORS);
a room with people's wall denies it too, re-opening only the resolver's file when it lives there (workers.resolver), as the
worker units bind it back. An owner room's wall is as it was. The file tools of every room with people keep to its own folders
(blockReadsOutsideWorkingDirectories)."""
import functools
from pathlib import Path

import pytest
from test_trusted_room import covered, layout

from yerk_ai import walls, workers
from yerk_ai.daemon import Yerkd

SECOND = Path("/mnt/wslg/distro")      # WSLg's second mount of the root disk (findmnt: the same source as /)


@pytest.mark.parametrize("case", ["control", "wslg", "drive"])
def test_w21_a_people_rooms_shell_is_denied_the_owners_files_by_every_mount_they_sit_on(tmp_path, monkeypatch, case):
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    assert y.people("family-room"), "the road was not driven: the family room is not a room with people"
    fs = y.spec_for("family-room").settings["sandbox"]["filesystem"]
    deny, secret = fs["denyRead"], private.resolve() / "rooms.toml"
    assert covered(secret, deny), "the road was not driven: the private folder is not walled by its own path"
    where = {"control": secret, "wslg": SECOND / secret.relative_to("/"), "drive": Path("/mnt/c/Users")}[case]
    print(f"\nW21 {case}: {where} denied to the shell: {covered(where, deny)}; denyRead entries {len(deny)}, any under /mnt: "
          f"{any(e.startswith('/mnt') for e in deny)}")
    assert covered(where, deny), (f"a room with people's shell is not denied {where}: the owner's files there are the ones its "
                                  f"wall denies by their own path")


def test_an_owner_rooms_wall_names_no_mount(tmp_path, monkeypatch):
    """[owner]: an owner room whose shell runs inside the daemon's wall keeps that wall as it was: nothing under /mnt among its
    denies or its re-opens, the /mnt deny being a room with people's alone."""
    home, private, state = layout(tmp_path, monkeypatch)
    rooms = private / "rooms.toml"
    rooms.write_text(rooms.read_text().replace("[rooms.work-room]\n", '[rooms.work-room]\nshell = "trusted"\n', 1))
    y = Yerkd(private, state)
    assert y.owner("work-room") and not y.people("work-room"), "the road was not driven: the work room is not an owner room"
    fs = y.spec_for("work-room").settings["sandbox"]["filesystem"]
    assert covered(private.resolve() / "rooms.toml", fs["denyRead"]), "the road was not driven: the owner room's shell is not walled"
    named = [e for k in ("denyRead", "denyWrite", "allowRead") for e in fs.get(k, []) if Path(e).is_relative_to("/mnt")]
    assert named == [], f"an owner room's wall names /mnt, which only a room with people's shuts: {named}"


@pytest.mark.parametrize("case", ["under", "outside"])
def test_a_people_rooms_wall_reopens_the_resolver_file_when_it_lives_under_mnt(tmp_path, monkeypatch, case):
    """[resolver]: the file that says where DNS is, by its real path, re-opened read only (allowRead) inside a room with people's
    wall when it lives under the /mnt that wall shuts (a made-up one here, as WSL's sits at /mnt/wsl/resolv.conf), and nothing
    added when it lives under no door (a made-up /etc here; under another door, a made-up /run, tests/test_room_wall_doors.py).
    An owner room's wall, which shuts no /mnt, re-opens nothing for it."""
    home, private, state = layout(tmp_path, monkeypatch)
    mnt, run, conf = tmp_path / "mnt", tmp_path / "run", tmp_path / "resolv.conf"
    real = {"under": mnt / "wsl" / "resolv.conf", "outside": tmp_path / "etc" / "resolv.conf"}[case]
    real.parent.mkdir(parents=True)
    real.write_text("# a made-up resolver file\n")
    conf.symlink_to(real)
    monkeypatch.setattr(workers, "MNT", mnt, raising=False)
    monkeypatch.setattr(workers, "DOORS", ((run, "empty"), (mnt, "empty")))
    monkeypatch.setattr(walls, "VAR_TMP", tmp_path / "var-tmp", raising=False)   # the test's folder may sit under the box's /var/tmp
    monkeypatch.setattr(walls, "TMP", tmp_path / "absent-tmp", raising=False)     # or under its /tmp
    monkeypatch.setattr(workers, "resolver", functools.partial(workers.resolver, conf))     # the box's file, made up
    assert workers.resolver() == ([real] if case == "under" else []), "the road was not driven: the worker units bind the made-up file back or not"
    y = Yerkd(private, state)
    opened = y.spec_for("family-room").settings["sandbox"]["filesystem"]["allowRead"]
    assert (str(real) in opened) == (case == "under"), (f"a room with people's wall {'does not re-open' if case == 'under' else 're-opens'} "
                                                        f"the resolver's file {real}, its /mnt shut: {opened}")
    doors = [e for e in opened if Path(e).is_relative_to(mnt) or Path(e).is_relative_to(run)]
    assert doors == ([str(real)] if case == "under" else []), f"the wall re-opens more than the resolver's file: {doors}"
    owners = [e for e in y.wall("work-room")["filesystem"]["allowRead"] if Path(e).is_relative_to(mnt) or Path(e).is_relative_to(run)]
    assert owners == [], f"an owner room's wall, which shuts no /mnt, re-opens {owners}"


def test_every_room_with_people_keeps_its_file_tools_to_its_own_folders(tmp_path, monkeypatch):
    """The file tools (Read, Grep, Glob) of every room with people refuse a path outside its working directories, its own
    folders (blockReadsOutsideWorkingDirectories), so a second mount of the disk is outside them too; an owner room's are as
    they were."""
    home, private, state = layout(tmp_path, monkeypatch)
    rooms = private / "rooms.toml"
    text = rooms.read_text()
    hers = "[rooms.family-room]\n" + text.split("[rooms.family-room]\n", 1)[1].split("\n[rooms.", 1)[0]
    club = hers.replace("[rooms.family-room]", "[rooms.club-room]").replace("MOM_ID", "CLUB_ID").replace('layer = "mom"', 'layer = "club"')
    rooms.write_text(text + "\n" + club.replace("people = [31]", "people = [37]"))
    (private / "club").mkdir()
    y = Yerkd(private, state)
    assert sorted(n for n in y.room_confs if y.people(n)) == ["club-room", "family-room"], "the road was not driven: two rooms with people"
    for name in y.room_confs:
        perms = y.spec_for(name).settings["permissions"]
        if y.owner(name):
            assert "blockReadsOutsideWorkingDirectories" not in perms, name
        elif y.people(name):
            assert perms.get("blockReadsOutsideWorkingDirectories") is True, f"room {name}, a room with people, reads outside its own folders"
