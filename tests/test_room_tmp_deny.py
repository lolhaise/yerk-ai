"""Checks that a room handed a temp folder of its own (a room whose privacy is not owner, tests/test_room_tmp.py) keeps its shell's
network bridge in sight. Under blockReadsOutsideWorkingDirectories, which every such room runs with, Claude Code hides the home
from the shell and binds back its own temp root, <TMPDIR>/claude-<uid>, but not the bridge's socket beside it,
<TMPDIR>/claude-http-<16 hex>.sock, so the folder is re-opened to the shell read only (walls.bridge_seen), in the wall of a room
with people and in a room's sandbox with no wall alike, the room's conf left as it was; an owner room is handed no folder and
gets no such line. Then /tmp, where every session's shell output, the daemon's work folders and other units' private folders
stand, holds nothing of the room's, so a room with people's wall denies it, around the room's own folders as every door, only
when it is given that folder and the folder lies inside them (no wall ever hides a bridge under /tmp), and names what it denies
there and /tmp/claude, Claude Code's own default write path, in sandbox.credentials with mode deny, which Claude Code never binds
back. Two more doors are shut to such a shell beside /var/tmp, the cgroup tree and /var/backups; /var/lib and /var/cache are left.
An owner room's wall is as it was. Every room, person, folder and file here is made up; /tmp and /var/tmp are made-up
folders too (walls.TMP, walls.VAR_TMP), since the test's own folders may sit under the box's."""
import copy
import re
from pathlib import Path

from test_room_wall_doors import owner_room
from test_trusted_room import MOM, TOOLS, covered, layout

from yerk_ai import science, walls, workers
from yerk_ai.daemon import Yerkd

SOCKET = "claude-http-0123456789abcdef.sock"     # the bridge's name in TMPDIR: claude-http-, 16 hex, .sock


def made_tmp(tmp_path: Path, monkeypatch, *files: str) -> Path:
    """A made-up /tmp holding `files`, walls.TMP pointed at it, and walls.VAR_TMP at an absent folder."""
    t = tmp_path / "box" / "tmp"
    t.mkdir(parents=True)
    for f in files:
        (t / f).write_text("made up\n")
    monkeypatch.setattr(walls, "TMP", t, raising=False)
    monkeypatch.setattr(walls, "VAR_TMP", tmp_path / "absent-var-tmp", raising=False)
    return t.resolve()


def under(t: Path, entries: list[str]) -> list[str]:
    return [e for e in entries if Path(e).is_relative_to(t)]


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


def test_a_people_rooms_wall_given_its_own_temp_folder_denies_tmp_and_lays_no_write_read_or_edit_allow_under_it(tmp_path, monkeypatch):
    """[T1]: /tmp denied to the shell of a room with people that spec_for handed its folder, and nothing of the room's settings
    lies under it: no write path, no read re-opened, no Edit allow for the file tools."""
    home, private, state = layout(tmp_path, monkeypatch)
    assert getattr(walls, "TMP", None) == Path("/tmp"), "a room with people's wall names no /tmp"
    t = made_tmp(tmp_path, monkeypatch, "an-owner-rooms-output.txt")
    settings = Yerkd(private, state).spec_for("family-room").settings
    fs = settings["sandbox"]["filesystem"]
    assert str(t) in fs["denyRead"], f"a room with people's shell reads /tmp: {under(t, fs['denyRead'])}"
    edits = [m[1] for r in settings["permissions"]["allow"] if (m := re.fullmatch(r"(?:Edit|Write)\(/(/.*?)(?:/\*\*)?\)", r))]
    assert under(t, [*fs.get("allowWrite", []), *fs["allowRead"], *edits]) == [], "a write path, a read or an Edit allow lies under /tmp"


def test_a_people_wall_built_without_its_temp_folder_takes_no_tmp(tmp_path, monkeypatch):
    """[T2, the control]: a room with people's wall built with no folder given denies nothing of /tmp and names no credential."""
    home, private, state = layout(tmp_path, monkeypatch)
    t = made_tmp(tmp_path, monkeypatch)
    box = Yerkd(private, state).wall("family-room")
    assert under(t, box["filesystem"]["denyRead"]) == [] and "credentials" not in box, "a wall with no folder denies /tmp"


def test_a_people_wall_given_a_temp_folder_outside_the_rooms_own_folders_takes_no_tmp(tmp_path, monkeypatch):
    """[T2, the control]: given a folder that lies in /tmp and not in the room's own folders, the wall denies nothing of /tmp and
    names no credential: a bridge made there stays in the shell's sight."""
    home, private, state = layout(tmp_path, monkeypatch)
    t = made_tmp(tmp_path, monkeypatch)
    box = Yerkd(private, state).wall("family-room", t / "made-elsewhere")
    assert under(t, box["filesystem"]["denyRead"]) == [] and "credentials" not in box, "a wall given a folder not its own denies /tmp"


def test_a_people_rooms_wall_whose_state_folder_sits_in_tmp_keeps_its_own_folders_and_denies_every_other_entry(tmp_path, monkeypatch):
    """[T3]: an install whose state folder sits in /tmp: /tmp denied around the room's own folders, each other entry of it by
    name, whatever it is, and nothing the room's own is, holds or lies in."""
    home, private, _ = layout(tmp_path, monkeypatch)
    t = made_tmp(tmp_path, monkeypatch, "an-owner-rooms-output.txt", "made-session.sock")
    (t / "claude-4242" / "made-project" / "tasks").mkdir(parents=True)
    (state := t / "yerk-state").mkdir()
    y = Yerkd(private, state)
    fs = y.spec_for("family-room").settings["sandbox"]["filesystem"]
    assert str(t) not in fs["denyRead"], "the folder holding the room's own was denied whole"
    for e in sorted(t.iterdir()):
        if e != state:
            assert str(e) in fs["denyRead"], e
    for p in (*walls.owned("family-room", y.room_confs, private, state), state / "rooms" / "family-room" / "tmp", state / "rooms" / "family-room" / "work"):
        assert not covered(p.resolve(), fs["denyRead"]), p


def test_what_a_people_wall_denies_of_tmp_and_tmp_claude_are_named_credential_denies_and_an_owner_rooms_wall_names_none(tmp_path, monkeypatch):
    """[T4]: Claude Code binds its default write path /tmp/claude back inside a denied /tmp when something stands there, and
    never a path named in sandbox.credentials with mode deny: /tmp and /tmp/claude are named so, pinned whole, with nothing at
    /tmp/claude; an owner room's wall names no credential."""
    home, private, state = layout(tmp_path, monkeypatch)
    owner_room(private)
    t = made_tmp(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    assert y.spec_for("family-room").settings["sandbox"]["credentials"] == {"files": [{"path": str(t), "mode": "deny"},
                                                                                     {"path": str(t / "claude"), "mode": "deny"}]}
    assert "credentials" not in y.wall("work-room") and "credentials" not in y.spec_for("work-room").settings["sandbox"]


def test_a_people_wall_whose_state_folder_sits_in_tmp_names_each_entry_it_denies_there_and_tmp_claude_and_none_of_its_own(tmp_path, monkeypatch):
    """[T4]: denied entry by entry, each entry it denies is a credential deny, and /tmp/claude by name, nothing standing there
    (a folder made later is in no list), once each; none is, holds or lies in one of the room's own folders."""
    home, private, _ = layout(tmp_path, monkeypatch)
    t = made_tmp(tmp_path, monkeypatch, "an-owner-rooms-output.txt")
    (state := t / "yerk-state").mkdir()
    (state / "rooms" / "work-room" / "work").mkdir(parents=True)               # another room's folder, there
    y = Yerkd(private, state)
    box = y.spec_for("family-room").settings["sandbox"]
    named, own = [Path(f["path"]) for f in box["credentials"]["files"]], walls.owned("family-room", y.room_confs, private, state)
    assert {f["mode"] for f in box["credentials"]["files"]} == {"deny"} and len(named) == len(set(named))
    assert not (t / "claude").exists() and set(named) == {*walls.around(t, own), t / "claude"}, named
    assert {t / "an-owner-rooms-output.txt", state / "rooms" / "work-room"} <= set(named) and set(named) - {t / "claude"} <= {*map(Path, box["filesystem"]["denyRead"])}
    assert [p for p in named for o in own if p.is_relative_to(o) or o.is_relative_to(p)] == [], "a credential deny takes the room's own"


def test_a_people_wall_whose_state_folder_sits_under_tmp_claude_names_no_folder_that_holds_the_rooms_own(tmp_path, monkeypatch):
    """[T4]: a state folder under /tmp/claude itself: that folder holds the room's own, so it is no credential deny (the room's
    shell would lose its own files); every other entry beside it, and in /tmp, is one."""
    home, private, _ = layout(tmp_path, monkeypatch)
    t = made_tmp(tmp_path, monkeypatch, "an-owner-rooms-output.txt")
    (state := t / "claude" / "yerk-state").mkdir(parents=True)
    (t / "claude" / "another-rooms-output.txt").write_text("made up\n")
    y = Yerkd(private, state)
    named = [Path(f["path"]) for f in y.spec_for("family-room").settings["sandbox"]["credentials"]["files"]]
    own = walls.owned("family-room", y.room_confs, private, state)
    assert [p for p in named for o in own if p.is_relative_to(o) or o.is_relative_to(p)] == [], "a credential deny takes the room's own"
    assert t / "claude" not in named and {t / "an-owner-rooms-output.txt", t / "claude" / "another-rooms-output.txt"} <= set(named), named


def test_an_owner_rooms_wall_and_settings_are_as_they_were(tmp_path, monkeypatch):
    """[T5, the control]: an owner room whose shell runs inside the daemon's wall: its sandbox is main's, its table's and the
    walled folders, its outbox, the Python libraries; no temp folder, no /tmp, no credential."""
    home, private, state = layout(tmp_path, monkeypatch)
    owner_room(private)
    made_tmp(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    spec, table = y.spec_for("work-room"), dict(y.room_confs["work-room"].get("sandbox") or {})
    own, walled = table.get("filesystem", {}), [str(p) for p in y.walled("work-room")]
    was = {**table, **walls.WALL, "autoAllowBashIfSandboxed": table.get("autoAllowBashIfSandboxed", True),
           "filesystem": {**own, "denyRead": list(dict.fromkeys([*own.get("denyRead", []), *walled])),
                          "denyWrite": list(dict.fromkeys([*own.get("denyWrite", []), *walled, str((state / "rooms" / "work-room" / "outbox").resolve())])),
                          "allowRead": [str(p) for p in [*walls.site_packages(), *science.reads(state)]]}}
    assert spec.settings["sandbox"] == was and y.wall("work-room") == was, "an owner room's wall is not as it was"
    assert not {"TMPDIR", "CLAUDE_CODE_TMPDIR"} & set(spec.env) and "blockReadsOutsideWorkingDirectories" not in spec.settings["permissions"]


def test_a_people_rooms_bridge_stays_in_its_shells_sight_under_the_deny_and_a_folder_not_its_own_takes_no_deny(tmp_path, monkeypatch):
    """[T6]: the bridge's socket in the room's TMPDIR lies under no read deny and no credential deny of its wall and under a read
    it re-opens, while that wall denies /tmp; a wall handed a folder from outside the room's own folders, in /tmp, denies none."""
    home, private, state = layout(tmp_path, monkeypatch)
    t = made_tmp(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    spec = y.spec_for("family-room")
    fs, sock = spec.settings["sandbox"]["filesystem"], Path(spec.env["TMPDIR"]) / SOCKET
    sock.write_text("")                                                          # a made-up socket file
    creds = [f["path"] for f in spec.settings["sandbox"].get("credentials", {}).get("files", [])]
    assert not covered(sock, fs["denyRead"]) and not covered(sock, creds), "the room's own bridge is hidden from its shell"
    assert covered(sock, fs["allowRead"]) and str(t) in fs["denyRead"], "the bridge is not re-opened, or /tmp is not denied"
    box = y.wall("family-room", t / "made-elsewhere")
    assert under(t, box["filesystem"]["denyRead"]) == [] and "credentials" not in box, "a folder not its own took the deny"
    assert not covered(t / "made-elsewhere" / SOCKET, box["filesystem"]["denyRead"]), "a bridge there is hidden"


def test_a_people_rooms_wall_denies_the_cgroup_tree_and_an_owner_rooms_does_not(tmp_path, monkeypatch):
    """[T7]: /sys/fs/cgroup, whose names are the services that run now, is denied to a room with people's shell; an owner
    room's wall names it nowhere."""
    home, private, state = layout(tmp_path, monkeypatch)
    owner_room(private)
    made_tmp(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    assert "/sys/fs/cgroup" in y.wall("family-room")["filesystem"]["denyRead"], "a room with people's shell reads the cgroup tree"
    assert "/sys/fs/cgroup" not in [e for v in y.wall("work-room")["filesystem"].values() for e in v], "an owner room's wall names the cgroup tree"


def test_a_people_rooms_wall_reads_both_from_the_one_list_its_workers_units_shut_in_that_lists_order(tmp_path, monkeypatch):
    """They were two doors of the wall's own beside a hidden worker's DOORS, so a worker saw what the shell did not (Dec 17)."""
    home, private, state = layout(tmp_path, monkeypatch)
    t = made_tmp(tmp_path, monkeypatch)
    denied = Yerkd(private, state).wall("family-room", t / "made-elsewhere")["filesystem"]["denyRead"]
    doors = [str(Path(d).resolve()) for d, _ in workers.DOORS]
    assert [d for d in denied if d in doors] == list(dict.fromkeys(doors)) and {"/sys/fs/cgroup", "/var/backups"} < set(doors)
    assert denied.index(doors[-1]) < denied.index(str(walls.VAR_TMP.resolve())) and not hasattr(walls, "HOST_DOORS")


def test_a_people_rooms_wall_denies_var_backups_and_neither_wall_names_var_lib_or_var_cache(tmp_path, monkeypatch):
    """[T8]: /var/backups, the box's package state of the last days, is denied to a room with people's shell and not named in an
    owner room's wall; neither names /var/lib (TeX's formats) or /var/cache (the fonts' cache), which their tools read."""
    home, private, state = layout(tmp_path, monkeypatch)
    owner_room(private)
    made_tmp(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    people, owner = y.wall("family-room")["filesystem"], y.wall("work-room")["filesystem"]
    assert "/var/backups" in people["denyRead"], "a room with people's shell reads /var/backups"
    assert "/var/backups" not in [e for v in owner.values() for e in v], "an owner room's wall names /var/backups"
    named = {e for fs in (people, owner) for v in fs.values() for e in v}
    assert not {"/var/lib", "/var/cache"} & named, "a wall names /var/lib or /var/cache"
