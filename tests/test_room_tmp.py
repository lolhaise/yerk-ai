"""Checks that a room with people keeps Claude Code's temp root and its shell's network bridge in a folder of its own,
<state>/rooms/<name>/tmp, out of the /tmp every Claude Code session of the user shares (the owner rooms' shell output among
them). Claude Code 2.1.321 makes its per-user temp root under CLAUDE_CODE_TMPDIR, else the system's temp folder (TMPDIR); hands
a sandboxed command a TMPDIR under the system's temp folder when that root passes 44 bytes; and makes its bridge socket under
TMPDIR, claude-http- with 16 hex, with claude-socks- beside it only when the settings name a SOCKS proxy port of their own, each
a path Linux binds within 108 bytes. So the daemon makes the folder beside work/ (which the shell writes), hands it as both
variables, says a folder too long for the longer socket at each start, refuses a new room whose name would make it so, and
empties each such folder at its own start. Every room, person, state folder and file here is made up."""
import logging
import os
import shutil
import stat
import tempfile
from pathlib import Path

import pytest
from test_new_room import made, tool, tree  # noqa: F401  (new_room on a fake Discord, setup's restart kept)
from test_people import install
from test_trusted_room import covered, layout

from yerk_ai import daemon, science, walls, words
from yerk_ai.config import rooms
from yerk_ai.daemon import Yerkd


def test_a_room_with_people_and_a_shell_is_handed_a_temp_folder_of_its_own_as_tmpdir_and_claude_code_tmpdir(tmp_path, monkeypatch):
    """[T1]: both variables the room's own folder, resolved: a real folder, 0700, inside its folder in the state folder (its
    wall's own, walls.owned) and not inside work/, which its shell writes."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    assert y.people("family-room"), "the road was not driven: the family room is not a room with people"
    env, rdir = y.spec_for("family-room").env, state / "rooms" / "family-room"
    tmp = (rdir / "tmp").resolve()
    assert env.get("TMPDIR") == env.get("CLAUDE_CODE_TMPDIR") == str(tmp), "not handed its own temp folder as both"
    assert tmp.is_dir() and not (rdir / "tmp").is_symlink() and stat.S_IMODE(tmp.stat().st_mode) == 0o700
    assert tmp.is_relative_to(walls.owned("family-room", y.room_confs, private, state)[1]) and not tmp.is_relative_to((rdir / "work").resolve())


def test_a_link_at_a_people_rooms_temp_folder_is_taken_out_never_followed_and_a_folder_made_in_its_place(tmp_path, monkeypatch):
    """[T2]: a link at the folder's name to a folder elsewhere: the room gets a real folder there, the target holds what it held."""
    home, private, state = layout(tmp_path, monkeypatch)
    (elsewhere := tmp_path / "elsewhere").mkdir()
    (elsewhere / "marker").write_text("not the room's\n")
    (state / "rooms" / "family-room").mkdir(parents=True)
    (at := state / "rooms" / "family-room" / "tmp").symlink_to(elsewhere)
    Yerkd(private, state).spec_for("family-room")
    assert at.is_dir() and not at.is_symlink(), "a link at the room's temp folder was followed or left"
    assert [p.name for p in elsewhere.iterdir()] == ["marker"] and (elsewhere / "marker").read_text() == "not the room's\n"


def test_a_plain_file_at_a_people_rooms_temp_folder_refuses_its_start_in_one_line_and_is_left_as_it_was(tmp_path, monkeypatch):
    """[T3]: no process on a temp folder that is none, as a browser folder that is none refuses it."""
    home, private, state = layout(tmp_path, monkeypatch)
    (state / "rooms" / "family-room").mkdir(parents=True)
    (at := state / "rooms" / "family-room" / "tmp").write_text("a made-up file\n")
    with pytest.raises(NotADirectoryError) as refused:
        Yerkd(private, state).spec_for("family-room")
    assert str(refused.value) == words.ROOM_TMP_NOT_FOLDER == "something that is not a folder stands where this room keeps its temp folder"
    assert at.read_text() == "a made-up file\n"


def test_a_room_with_people_and_no_shell_is_handed_the_folder_and_both_variables_and_no_sandbox(tmp_path, monkeypatch):
    """[T4]: its process writes under the temp root too (a session's files), so it is handed the folder as a shell room is."""
    home, private, state = layout(tmp_path, monkeypatch, mom="")
    spec = Yerkd(private, state).spec_for("family-room")
    tmp = (state / "rooms" / "family-room" / "tmp").resolve()
    assert spec.env == {"TMPDIR": str(tmp), "CLAUDE_CODE_TMPDIR": str(tmp)} and tmp.is_dir(), sorted(spec.env)
    assert "sandbox" not in spec.settings


def test_an_owner_rooms_spec_is_as_main_builds_it_with_no_temp_folder_and_no_temp_variable(tmp_path, monkeypatch):
    """[T5], the control: an owner room with a shell has PATH alone, one with none nothing, and neither gets a folder."""
    home, private, state = layout(tmp_path, monkeypatch)
    monkeypatch.setenv("PATH", "/usr/local/bin:/usr/bin:/bin")
    y = Yerkd(private, state)
    assert y.spec_for("work-room").env == {"PATH": science.path_for(state, "/usr/local/bin:/usr/bin:/bin")}
    assert y.spec_for("example-room").env == {}
    assert not (state / "rooms" / "work-room" / "tmp").exists() and not (state / "rooms" / "example-room" / "tmp").exists()


def test_a_people_rooms_temp_folder_past_the_sockets_length_is_said_in_one_line_at_its_start_and_still_handed(tmp_path, monkeypatch, caplog):
    """[T6]: the test's own folder is deep enough that the longer bridge socket would pass the 108 bytes Linux binds: one warning
    line with the bytes, the room still handed its own folder as both variables, never /tmp and never a refusal."""
    home, private, state = layout(tmp_path, monkeypatch)
    tmp = str((state / "rooms" / "family-room" / "tmp").resolve())
    n = len(os.fsencode(tmp))
    assert walls.SOCKET_MAX == 108 and n + len("/claude-socks-0123456789abcdef.sock") > walls.SOCKET_MAX, "the road was not driven"
    caplog.set_level(logging.WARNING)
    env = Yerkd(private, state).spec_for("family-room").env
    said = [r.getMessage() for r in caplog.records if "temp folder" in r.getMessage()]
    assert said == [f"room family-room: its temp folder's path is {n} bytes, past the {walls.TMP_MAX} its shell's network sockets fit under, so its "
                    "shell will not start until the room's name is shorter"], said
    assert env["TMPDIR"] == env["CLAUDE_CODE_TMPDIR"] == tmp


def test_each_rooms_temp_folder_is_emptied_at_the_daemons_start_with_no_link_followed_and_never_at_a_process_start(tmp_path, monkeypatch):
    """[T7]: the function main calls right after claim empties each room's temp folder (a file, a folder, a link to a file
    outside), unlinks a link at a temp folder's own name and passes a room folder that is a link, following none; a process
    start (spec_for) leaves what the room's process put there."""
    home, private, state = layout(tmp_path, monkeypatch)
    (outside := tmp_path / "outside" / "tmp").mkdir(parents=True)
    (outside / "held").write_text("not the room's\n")
    (tmp := state / "rooms" / "family-room" / "tmp" / "folder").mkdir(parents=True)
    (tmp / "inner").write_text("made-up\n")
    (tmp / "link").symlink_to(outside)
    (tmp.parent / "file").write_text("made-up\n")
    (tmp.parent / "link").symlink_to(outside / "held")
    (state / "rooms" / "other-room").mkdir()
    (state / "rooms" / "other-room" / "tmp").symlink_to(outside)
    (state / "rooms" / "linked-room").symlink_to(outside.parent)
    calls: list[str] = []
    monkeypatch.setattr(daemon, "claim", lambda s: calls.append("claim"))
    monkeypatch.setattr(walls, "tmp_emptied", lambda s, real=walls.tmp_emptied: calls.append("emptied") or real(s))
    def started(*a, **k):
        calls.append("daemon")
        raise SystemExit(0)
    monkeypatch.setattr(daemon, "Yerkd", started)
    with pytest.raises(SystemExit):
        daemon.main(["--private", str(private), "--state", str(state)])
    assert calls == ["claim", "emptied", "daemon"] and list(tmp.parent.iterdir()) == []
    assert not os.path.lexists(state / "rooms" / "other-room" / "tmp") and [p.name for p in outside.iterdir()] == ["held"]
    assert (outside / "held").read_text() == "not the room's\n"
    (tmp.parent / "put").write_text("made by the room's own process\n")
    Yerkd(private, state).spec_for("family-room")
    assert (tmp.parent / "put").read_text() == "made by the room's own process\n"


def test_a_people_rooms_wall_denies_neither_its_temp_folder_nor_a_folder_above_it_so_its_bridge_sockets_stay_reachable(tmp_path, monkeypatch):
    """[T8]: the sockets Claude Code binds before the wall's denies sit in the room's TMPDIR, so no deny's tmpfs may cover it."""
    home, private, state = layout(tmp_path, monkeypatch)
    spec = Yerkd(private, state).spec_for("family-room")
    assert "TMPDIR" in spec.env, "the room has no temp folder of its own"
    tmp, fs = Path(spec.env["TMPDIR"]), spec.settings["sandbox"]["filesystem"]
    real = [str(Path(e).resolve()) for e in [*fs["denyRead"], *fs["denyWrite"]]]
    assert tmp.is_dir() and not covered(tmp, real), "the room's temp folder is under a deny: its bridge would be hidden"


def test_a_state_folder_reached_through_a_link_hands_a_people_room_its_temp_folder_by_its_resolved_path(tmp_path, monkeypatch):
    """[T9]: an install whose state folder is a link to the real one: both variables the room's folder by its real path, the
    one Claude Code binds its sockets under and tmp_name_max counts, never the path through the link."""
    home, private, state = layout(tmp_path, monkeypatch)
    state.rename(elsewhere := tmp_path / "state-elsewhere")
    state.symlink_to(elsewhere)
    tmp = str((elsewhere / "rooms" / "family-room" / "tmp").resolve())
    assert state.is_symlink() and tmp != str(state / "rooms" / "family-room" / "tmp"), "the road was not driven: no link on the way"
    env = Yerkd(private, state).spec_for("family-room").env
    assert env["TMPDIR"] == env["CLAUDE_CODE_TMPDIR"] == tmp, env.get("TMPDIR")


def test_a_temp_folder_swapped_for_a_link_once_it_is_opened_is_emptied_through_the_folder_held_open_and_nothing_outside(tmp_path, monkeypatch):
    """[T10]: right after the emptying lists the room's open `tmp` (os.listdir stood in for), the folder is moved aside and a
    link to a folder outside put at its name, the outside one holding an entry of the same name: the entries go from the folder
    held open, and the folder outside is left whole."""
    (at := tmp_path / "state" / "rooms" / "family-room" / "tmp").mkdir(parents=True)
    (at / "folder").mkdir()
    (at / "folder" / "inner").write_text("made-up\n")
    (outside := tmp_path / "outside").mkdir()
    (outside / "folder").mkdir()
    (outside / "folder" / "held").write_text("not the room's\n")
    aside, listdir, seen = at.with_name("tmp-aside"), os.listdir, []

    def listed(fd):
        names = listdir(fd)
        if not seen:             # the folder open and listed, nothing of it removed yet: its name now a link to the one outside
            at.rename(aside)
            at.symlink_to(outside)
            seen.append(names)
        return names

    with monkeypatch.context() as m:
        m.setattr(os, "listdir", listed)
        walls.tmp_emptied(tmp_path / "state")
    assert seen == [["folder"]], "the road was not driven: the room's folder was not swapped once listed"
    assert [p.name for p in outside.iterdir()] == ["folder"] and (outside / "folder" / "held").read_text() == "not the room's\n"
    assert list(aside.iterdir()) == [], "the room's own entry was not removed through the folder held open"


def test_the_longest_room_name_a_state_folder_leaves_within_the_sockets_length_is_read_from_its_path():
    """[T-L1]: <state>/rooms/<name>/tmp within 73 bytes: a state folder of 29 bytes leaves 33, one of 62 none, a longer one
    below zero."""
    assert walls.TMP_MAX == 73
    assert [walls.tmp_name_max(Path("/" + "s" * k)) for k in (28, 61, 75)] == [33, 0, -14]


@pytest.fixture
def short(tmp_path, request):
    """new_room's harness on a state folder short enough for a name to fit: a link from the harness's own state folder to one
    the test makes in the system's temp folder, or in /tmp when that one is too long to leave a name (a Claude Code shell's own
    temp folder can be), removed at the end; skipped, saying why, where neither can be made short enough."""
    for where in (None, "/tmp"):
        try:
            root = Path(tempfile.mkdtemp(prefix="yk", dir=where))
        except OSError:
            continue
        if walls.tmp_name_max(root) >= len("a-on-yerk"):
            break
        root.rmdir()
    else:
        pytest.skip("neither the system's temp folder nor /tmp takes a state folder short enough for a room's name to fit")
    try:
        priv, state = install(tmp_path)
        state.rmdir()
        state.symlink_to(root)
        yield request.getfixturevalue("made")
    finally:
        shutil.rmtree(root)


def test_a_new_room_whose_temp_folder_would_pass_the_sockets_length_is_refused_before_anything_is_made(short):
    """[T-L2]: the longest name whose temp folder fits is made; one character more is refused in one line, nothing made."""
    y, home, fake, changes, voice = short
    most = walls.tmp_name_max(y.state)
    assert 9 <= most <= 53, f"the road was not driven: a state folder leaving {most}"
    kept, over, fits = tree(y.private), "a" * (most - 7), "a" * (most - 8)
    assert tool(y, name=over, voice=str(voice)) == {"ok": False, "line": (
        f"not made: {over}-on-yerk is too long a name for this box, where a room's shell keeps its network sockets in a folder "
        f"named for the room; the part before -on-yerk may have {most - 8} characters at most")}
    assert fake.calls == [] and changes == [] and tree(y.private) == kept and not (y.private / over).exists()
    assert f"{over}-on-yerk" not in rooms(y.private) and not (y.state / "rooms" / f"{over}-on-yerk").exists()
    assert tool(y, name=fits, voice=str(voice))["ok"] and f"{fits}-on-yerk" in rooms(y.private)


def test_a_long_new_room_name_is_made_where_the_state_folder_leaves_no_name_short_enough(made):  # noqa: F811
    """[T-L3], the control: on a state folder as long as the suite's, where no name would fit, no name is refused for it."""
    y, home, fake, changes, voice = made
    assert len(os.fsencode(y.state.resolve())) + len("/rooms/a-on-yerk/tmp") > walls.TMP_MAX, "the road was not driven: a name fits there"
    long = "a-long-made-up-name-for-a-tryout"
    assert tool(y, name=long, voice=str(voice))["ok"] and f"{long}-on-yerk" in rooms(y.private)


def test_a_copy_s_settings_file_a_kill_left_is_swept_at_the_start_and_the_room_s_own_settings_kept(tmp_path):
    """A compaction copy's settings-<session id>.json, left by a daemon killed while the copy ran, goes where the start empties the
    rooms' temp folders; the room's own settings.json stays, and a link of a copy's name is unlinked, never followed."""
    state, outside = tmp_path / "state", tmp_path / "outside.json"
    (room := state / "rooms" / "example-room").mkdir(parents=True)
    outside.write_text("not the room's\n")
    (room / "settings-0f1e2d3c-4b5a-4968-8776-655443322110.json").write_text("{}")         # made-up session ids
    (room / "settings-1a2b3c4d-5e6f-4a1b-8c2d-3e4f5a6b7c8d.json").symlink_to(outside)
    (room / "settings.json").write_text('{"model": "made-up"}\n')
    (room / "settings-notes.json").write_text("not a copy's\n")
    walls.tmp_emptied(state)
    assert sorted(p.name for p in room.iterdir()) == ["settings-notes.json", "settings.json"] and outside.read_text() == "not the room's\n"
    assert (room / "settings.json").read_text() == '{"model": "made-up"}\n'
