"""Checks that the file tools of every room that is not the owner's are denied its own browser profile and KEEP, as the daemon's wall
denies them to a room with people's shell. Write and Edit, which room_tools gives every room with people that reads files, shell
or none, run outside the sandbox, which covers shell commands only, and the web plug-in's form browser runs on that profile by its
path, as the owner, outside every wall. Claude Code reads a deny before an allow, so the two denies beat the room's own Edit allow
on its work folder; what the room puts beside the profile (a file for a form) and its Read of the profile stay as they were, and an
owner room's deny list is as it was."""
from pathlib import Path

from test_trusted_room import layout

from yerk_ai.daemon import Yerkd

NO_SHELL = 'tools = ["Read", "Grep", "Glob"]\n'      # the family room as a person's room is made: no shell, so no wall of the daemon's


def ruled(rule: str) -> Path:
    """The path an Edit rule in spec_for's form names: `Edit(/<absolute path>/**)` or `Edit(/<absolute path>)`."""
    return Path(rule.removeprefix("Edit(/").removesuffix(")").removesuffix("/**"))


def test_a_people_rooms_file_tools_are_denied_its_own_browser_profile_and_keep_after_its_read_denies(tmp_path, monkeypatch):
    """A room with people and a trusted shell: its deny list is never_read's and sign_ins' Read rules as they were, then the
    profile's Edit deny and KEEP's, in that order, each on the resolved state folder's path."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    deny = y.spec_for("family-room").settings["permissions"]["deny"]
    root = state.resolve()
    assert deny == [*y.never_read(), *y.sign_ins("family-room"), f"Edit(/{root}/rooms/family-room/work/browser/profile/**)",
                    f"Edit(/{root}/rooms/family-room/work/browser/KEEP)"]


def test_the_file_tools_denies_spell_the_walls_own_profile_and_keep_under_the_rooms_work_folder_allow(tmp_path, monkeypatch):
    """One spelling: the two Edit denies name the very paths the wall denies the room's shell (its sandbox's denyWrite), and
    both lie under the folder of the room's own Edit allow on its work folder, the allow they narrow."""
    home, private, state = layout(tmp_path, monkeypatch)
    settings = Yerkd(private, state).spec_for("family-room").settings
    walled = settings["sandbox"]["filesystem"]["denyWrite"]
    [profile] = [e for e in walled if e.endswith("/browser/profile")]
    [keep] = [e for e in walled if e.endswith("/browser/KEEP")]
    assert settings["permissions"]["deny"][-2:] == [f"Edit(/{profile}/**)", f"Edit(/{keep})"]
    work = (state / "rooms" / "family-room" / "work").resolve()
    assert f"Edit(/{work}/**)" in settings["permissions"]["allow"]
    assert Path(profile).is_relative_to(work) and Path(keep).is_relative_to(work)


def test_a_room_with_people_and_no_shell_gets_write_and_edit_and_the_same_two_denies_with_no_sandbox(tmp_path, monkeypatch):
    """A person's room made with Read, Grep and Glob and no shell is not the trusted kind and has no sandbox, and room_tools
    gives it Write and Edit all the same: its file tools get the same two denies, after the same Read rules."""
    home, private, state = layout(tmp_path, monkeypatch, mom=NO_SHELL)
    y = Yerkd(private, state)
    spec = y.spec_for("family-room")
    root = state.resolve()
    assert spec.tools == ["Read", "Grep", "Glob", "Write", "Edit"] and "sandbox" not in spec.settings and not y.people("family-room")
    assert spec.settings["permissions"]["deny"] == [*y.never_read(), *y.sign_ins("family-room"),
                                                    f"Edit(/{root}/rooms/family-room/work/browser/profile/**)",
                                                    f"Edit(/{root}/rooms/family-room/work/browser/KEEP)"]


def test_an_owner_rooms_deny_list_is_as_it_was_with_no_edit_rule_in_it(tmp_path, monkeypatch):
    """Control: an owner room's deny list is never_read's and sign_ins' Read rules alone, no Edit rule among them."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    deny = y.spec_for("work-room").settings["permissions"]["deny"]
    assert deny == [*y.never_read(), *y.sign_ins("work-room")] and [r for r in deny if r.startswith("Edit(")] == []


def test_a_state_folder_reached_through_a_link_gives_both_denies_its_resolved_path_under_the_resolved_allow(tmp_path, monkeypatch):
    """The install's state folder handed to the daemon by a link's path: both denies name the folder the link reaches, as the
    room's Edit allow on its work folder does, so the deny and the allow it narrows are one spelling of one place."""
    home, private, state = layout(tmp_path, monkeypatch)
    real = tmp_path / "a-made-up-disk" / "yerk-state"
    real.mkdir(parents=True)
    state.rmdir()
    state.symlink_to(real, target_is_directory=True)
    perms = Yerkd(private, state).spec_for("family-room").settings["permissions"]
    work = real.resolve() / "rooms" / "family-room" / "work"
    assert state.is_symlink() and not work.is_relative_to(state)
    assert perms["deny"][-2:] == [f"Edit(/{work}/browser/profile/**)", f"Edit(/{work}/browser/KEEP)"]
    assert f"Edit(/{work}/**)" in perms["allow"]


def test_a_people_rooms_upload_beside_its_profile_stays_under_its_work_folder_allow_and_under_no_deny(tmp_path, monkeypatch):
    """Control, the room keeps working: its Edit allow on its work folder is as it was, and a file it puts beside the profile
    for a form lies under that allow's folder and under neither Edit deny's path, so its Write and Edit still write it."""
    home, private, state = layout(tmp_path, monkeypatch)
    perms = Yerkd(private, state).spec_for("family-room").settings["permissions"]
    work = (state / "rooms" / "family-room" / "work").resolve()
    upload = work / "browser" / "uploads" / "permit.pdf"
    assert f"Edit(/{work}/**)" in perms["allow"] and upload.is_relative_to(work)
    assert [r for r in perms["deny"] if r.startswith("Edit(") and upload.is_relative_to(ruled(r))] == []


def test_a_room_with_people_whose_privacy_is_shared_gets_the_same_two_denies(tmp_path, monkeypatch):
    """privacy = "shared", the other kind a room with people takes: the same two denies, after the same Read rules."""
    home, private, state = layout(tmp_path, monkeypatch)
    rooms = private / "rooms.toml"
    head, family = rooms.read_text().split("[rooms.family-room]\n")
    rooms.write_text(head + "[rooms.family-room]\n" + family.replace('privacy = "family"', 'privacy = "shared"'))
    y = Yerkd(private, state)
    root = state.resolve()
    assert y.room_confs["family-room"]["privacy"] == "shared"
    assert y.spec_for("family-room").settings["permissions"]["deny"] == [*y.never_read(), *y.sign_ins("family-room"),
                                                                       f"Edit(/{root}/rooms/family-room/work/browser/profile/**)",
                                                                       f"Edit(/{root}/rooms/family-room/work/browser/KEEP)"]
