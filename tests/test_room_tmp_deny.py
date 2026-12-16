"""Checks that a room handed a temp folder of its own (a room whose privacy is not owner, tests/test_room_tmp.py) keeps its shell's
network bridge in sight. Under blockReadsOutsideWorkingDirectories, which every such room runs with, Claude Code hides the home
from the shell and binds back its own temp root, <TMPDIR>/claude-<uid>, but not the bridge's socket beside it,
<TMPDIR>/claude-http-<16 hex>.sock, so the folder is re-opened to the shell read only (walls.bridge_seen), in the wall of a room
with people and in a room's sandbox with no wall alike, the room's conf left as it was; an owner room is handed no folder and
gets no such line. Every room, person, folder and file here is made up."""
import copy
from pathlib import Path

from test_trusted_room import MOM, TOOLS, layout

from yerk_ai import walls
from yerk_ai.daemon import Yerkd


def test_a_people_rooms_shell_sees_its_temp_folder_read_only_once_and_last_and_an_owner_room_gets_no_such_line(tmp_path, monkeypatch):
    """[T0]: a room with people's wall re-opens its temp folder, the one its TMPDIR names, after everything the wall re-opens,
    once; an owner room with a shell is handed no folder and its sandbox names none."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    assert y.people("family-room") and y.owner("work-room"), "the road was not driven: no room with people beside an owner room"
    spec = y.spec_for("family-room")
    tmp, allow = spec.env["TMPDIR"], spec.settings["sandbox"]["filesystem"]["allowRead"]
    assert tmp == str((state / "rooms" / "family-room" / "tmp").resolve()), "the road was not driven: not handed its own folder"
    assert allow[-1] == tmp and allow.count(tmp) == 1, f"a room with people's shell does not see its bridge's folder, once and last: {allow}"
    owner = y.spec_for("work-room")
    named = [e for e in (owner.settings.get("sandbox") or {}).get("filesystem", {}).get("allowRead", []) if Path(e).is_relative_to(state)]
    assert "sandbox" in owner.settings and "TMPDIR" not in owner.env and named == [], f"an owner room's sandbox names a temp folder: {named}"


def test_a_room_whose_privacy_is_not_owner_and_whose_shell_has_no_wall_sees_its_temp_folder_its_conf_as_it_was(tmp_path, monkeypatch):
    """[T0]: a room with privacy family, no people, a shell and no shell = "trusted" has no wall, and is handed the folder and the
    block all the same: its sandbox, the default one, names the folder and nothing else; given a sandbox table of its own, the
    folder comes after the table's own read, once at every start, and the table is the same after."""
    home, private, state = layout(tmp_path, monkeypatch, mom=f"tools = {TOOLS}\n")
    rooms = private / "rooms.toml"
    rooms.write_text(rooms.read_text().replace(f"people = [{MOM}]\n", ""))
    y = Yerkd(private, state)
    assert not y.owner("family-room") and not y.people("family-room"), "the road was not driven: the family room is an owner room or walled"
    spec, tmp = y.spec_for("family-room"), str((state / "rooms" / "family-room" / "tmp").resolve())
    assert spec.env["TMPDIR"] == tmp and spec.settings["permissions"]["blockReadsOutsideWorkingDirectories"] is True
    assert spec.settings["sandbox"] == {**walls.SANDBOX, "filesystem": {"allowRead": [tmp]}}, f"its sandbox: {spec.settings['sandbox']}"
    rooms.write_text(rooms.read_text() + '[rooms.family-room.sandbox]\nenabled = true\n'
                                          '[rooms.family-room.sandbox.filesystem]\nallowRead = ["/srv/made-up-share"]\n')
    y = Yerkd(private, state)
    before = copy.deepcopy(y.room_confs["family-room"])
    for _ in range(2):          # a second start: the folder still once, so nothing was laid into the room's own table
        allow = y.spec_for("family-room").settings["sandbox"]["filesystem"]["allowRead"]
        assert allow == ["/srv/made-up-share", tmp], f"the folder is not after the table's own read, once: {allow}"
    assert y.room_confs["family-room"] == before, "the room's conf changed"


def test_a_room_with_people_and_no_shell_gets_no_sandbox_at_all(tmp_path, monkeypatch):
    """[T0]: a room with people and no shell is handed the folder (its own Claude Code's files go there) and gets no sandbox."""
    home, private, state = layout(tmp_path, monkeypatch, mom="")
    spec = Yerkd(private, state).spec_for("family-room")
    assert spec.env["TMPDIR"] == str((state / "rooms" / "family-room" / "tmp").resolve()), "the road was not driven: no folder handed"
    assert "sandbox" not in spec.settings, f"a room with no shell got a sandbox: {spec.settings.get('sandbox')}"
