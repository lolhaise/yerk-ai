"""Checks that no shell of a room with people can move its form browser's folder, work/browser, aside and put another at its name.
The web plug-in's form browser runs on work/browser/profile by its path, outside every wall, for the room and for the workers such
a room starts, so whoever moves that folder chooses the files it opens. The room's wall (walls.wall) pins it: work/browser is a
write path of its own (the sandbox's filesystem.allowWrite), which Claude Code binds as a mount of its own after the work folder's,
and a mount point is never renamed. The profile and its KEEP stay denied inside it, the rest of it stays the shell's to write, and
no other folder becomes a write path, whatever the room's table says. An owner room's wall and a people worker's shell are as they
were. Every room, person and folder here is made up."""
import shutil
from pathlib import Path

import pytest
from test_room_tmp_deny import made_tmp
from test_room_wall_doors import owner_room
from test_trusted_room import TOOLS, covered, layout

from yerk_ai import walls, workers
from yerk_ai.daemon import Yerkd

ROOM = "family-room"


@pytest.fixture(autouse=True)
def a_made_up_tmp(tmp_path, monkeypatch):
    """The /tmp these walls shut is a made-up one: the box's own holds the tests' folders, and a wall walks all of it around them."""
    made_tmp(tmp_path, monkeypatch)


def pinned(state: Path) -> Path:
    """The made-up room with people's browser folder, by the state folder's real path: what its wall names."""
    return state.resolve() / "rooms" / ROOM / "work" / "browser"


def table(y: Yerkd, room: str = ROOM) -> dict[str, list[str]]:
    """The filesystem table of a room's wall, as its process's settings carry it to Claude Code."""
    return y.spec_for(room).settings["sandbox"]["filesystem"]


def test_a_people_rooms_wall_names_its_browser_folder_and_no_other_as_a_write_path_of_its_own(tmp_path, monkeypatch):
    """[T1]: the wall of a room with people and a trusted shell names one write path, its browser folder."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    assert y.people(ROOM), "the road was not driven: the family room is not a room with people"
    allow = table(y).get("allowWrite")
    assert allow == [f"{state.resolve()}/rooms/family-room/work/browser"], f"its browser folder is not its wall's one write path: {allow}"


def test_an_owner_rooms_wall_names_no_write_path(tmp_path, monkeypatch):
    """[T2, the control]: an owner room whose shell runs inside the daemon's wall has no form browser's folder to pin: its wall
    has no write path at all, as the wall is built and as its process gets it."""
    home, private, state = layout(tmp_path, monkeypatch)
    owner_room(private)
    y = Yerkd(private, state)
    assert y.owner("work-room") and not y.people("work-room"), "the road was not driven: the work room is not an owner room"
    fs = table(y, "work-room")
    assert covered(private.resolve() / "rooms.toml", fs["denyWrite"]), "the road was not driven: the owner room's shell is not walled"
    assert "allowWrite" not in fs and "allowWrite" not in y.wall("work-room")["filesystem"], "an owner room's wall names a write path"


def test_the_write_path_and_the_denies_in_it_are_the_real_paths_when_the_state_folder_is_reached_through_a_link(tmp_path, monkeypatch):
    """[T3]: an install whose state folder is a link: Claude Code compares real paths and passes by a write path that is a link
    to elsewhere, so the wall names the browser folder by its real path, and the profile and KEEP it denies lie inside it."""
    home, private, state = layout(tmp_path, monkeypatch)
    link = tmp_path / "state-by-a-link"
    link.symlink_to(state)
    fs = table(Yerkd(private, link))
    allow, inside = fs.get("allowWrite"), [e for e in fs["denyWrite"] if "browser" in Path(e).parts]
    assert allow == [str(pinned(state))], f"the write path is not the browser folder by its real path: {allow}"
    assert inside == [str(pinned(state) / "profile"), str(pinned(state) / "KEEP")] and all(Path(e).is_relative_to(allow[0]) for e in inside), inside


def test_the_browser_folder_and_a_new_file_in_it_are_the_shells_to_write_and_the_profile_and_keep_are_not(tmp_path, monkeypatch):
    """[T4]: the write path takes nothing from the denies and the denies take no more than they did: the profile and KEEP stay
    in denyWrite, which wins inside it, and the folder and a file for a form put in it lie in the write path and under no deny."""
    home, private, state = layout(tmp_path, monkeypatch)
    fs, browser = table(Yerkd(private, state)), pinned(state)
    for p in (browser / "profile", browser / "KEEP"):
        assert str(p) in fs["denyWrite"], f"{p} is no longer denied the shell's writes"
    for p in (browser, browser / "uploads" / "permit.pdf"):
        assert covered(p, fs.get("allowWrite", [])), f"{p} lies in no write path of the wall"
        assert not covered(p, fs["denyWrite"]) and not covered(p, fs["denyRead"]), f"{p} is denied the shell"


def test_a_people_workers_shell_has_its_rooms_work_folder_as_its_one_write_path_and_its_browser_folder_shut(tmp_path, monkeypatch):
    """[T5, the control]: a worker started from a room with people keeps the wall it had: its shell writes the room's work folder,
    its browser folder denied first, then the room's own denies, and the browser folder is no write path of a worker's."""
    home, private, state = layout(tmp_path, monkeypatch, mom=f'shell = "trusted"\ntools = {TOOLS}\n'
                                  '[rooms.family-room.sandbox.filesystem]\ndenyWrite = ["~/example-keep"]\n')
    work = pinned(state).parent
    fs = workers.walled_shell(Yerkd(private, state).room_confs[ROOM], "", work)["filesystem"]
    assert fs["denyWrite"] == [str(work / "browser"), "~/example-keep"], fs["denyWrite"]
    assert fs["allowWrite"] == [str(work)] and not [p for p in fs["allowWrite"] if "browser" in Path(p).parts], fs["allowWrite"]


@pytest.mark.parametrize("case", ["removed", "linked"])
def test_the_write_path_is_a_real_folder_with_the_profile_and_keep_in_it_whatever_stood_at_its_name(tmp_path, monkeypatch, case):
    """[T6]: Claude Code passes by a write path that is not there, so the folder is made before the wall is handed on: one removed
    by hand is there again at the next start, and a link at its name is taken out, what it leads to left as it was. The wall
    never names where such a link leads, even built while it stands there."""
    home, private, state = layout(tmp_path, monkeypatch)
    y, browser, elsewhere = Yerkd(private, state), pinned(state), tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "marker").write_text("not the room's\n")
    if case == "removed":
        y.spec_for(ROOM)
        assert (browser / "profile").is_dir(), "the road was not driven: no browser folder was there to remove"
        shutil.rmtree(browser)
    else:
        browser.parent.mkdir(parents=True, exist_ok=True)
        browser.symlink_to(elsewhere)
    built = y.wall(ROOM)["filesystem"]
    assert built.get("allowWrite") == [str(browser)], "the wall names another folder than the one at its name"
    assert {str(browser / "profile"), str(browser / "KEEP")} <= set(built["denyWrite"]), "the denies in it follow the link"
    allow = table(y).get("allowWrite")
    assert allow == [str(browser)], f"its browser folder is not its wall's one write path: {allow}"
    assert browser.is_dir() and not browser.is_symlink(), "the write path is not a real folder: Claude Code passes it by"
    assert (browser / "profile").is_dir() and not (browser / "profile").is_symlink(), "no real profile folder in the write path"
    assert (browser / "KEEP").is_file() and not (browser / "KEEP").is_symlink(), "no real KEEP in the write path"
    assert {x.name: x.read_text() for x in elsewhere.iterdir()} == {"marker": "not the room's\n"}, "the link was followed"


def test_a_write_path_in_a_rooms_own_table_never_reaches_the_wall_of_a_room_with_people(tmp_path, monkeypatch):
    """[T7]: config.unwalled refuses a table's allowWrite before any wall is built, and the wall does not lean on that: handed a
    room whose table names a folder to write, it names its browser folder alone, and the room's table is as it was."""
    home, private, state = layout(tmp_path, monkeypatch)
    y, own = Yerkd(private, state), {"filesystem": {"allowWrite": [str(tmp_path / "made-elsewhere")]}}
    confs = {**y.room_confs, ROOM: {**y.room_confs[ROOM], "sandbox": own}}
    box = walls.wall(ROOM, confs, state, y.walled(ROOM), True, walls.owned(ROOM, y.room_confs, private, state))
    allow = box["filesystem"]["allowWrite"]
    assert allow == [str(pinned(state))], f"the table's write path was handed on: {allow}"
    assert own == {"filesystem": {"allowWrite": [str(tmp_path / "made-elsewhere")]}}, "the room's own table was changed"
