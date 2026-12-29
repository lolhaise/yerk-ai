"""Checks a trusted room, one that answers other people and has shell = "trusted": it runs the tools your own rooms get, its shell inside
a wall the daemon builds itself from what it knows (Yerkd.walled, Yerkd.wall), and a rooms.toml that would undo the wall stops the start
with one line. A people room without the key is as it was, and the refusal lines a people room can hit name no person (2026-10-21)."""
import json
import re
import shutil
from pathlib import Path

import pytest

from yerk_ai import walls, words, workers
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd

MOM = 31        # the one person of the family room; a stand-in, since a real id (17 to 20 digits) never goes in this repository
TOOLS = '["Read", "Grep", "Glob", "Bash", "Write", "Edit"]'


def layout(tmp_path, monkeypatch, mom: str = f'shell = "trusted"\ntools = {TOOLS}\n', accounts: tuple[str, ...] = ("~/.claude-acct2", "~/.claude-acct4")):
    """A scratch home shaped like the box's: the private folder with an owner layer (`main`) and hers (`mom`), the state folder
    under ~/.local/state, the box's workspace (a memory root) and its staging (an owner room's `read` folder), two account
    folders with transcripts, and the owner's Python user site-packages. `mom` is the end of her room's table."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    private, state = home / "yerk-private", home / ".local" / "state" / "yerk"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    state.mkdir(parents=True)
    box, staging = home / ".openclaw" / "workspaces" / "helper" / "memory", home / "staging" / "work"
    for d in (box, staging, private / "main", private / "mom", private / "imports" / "texts", home / ".local" / "lib" / "python3.14" / "site-packages"):
        d.mkdir(parents=True)
    (box / "2026-10-21.md").write_text("# 2026-10-21\n\n- an owner line\n")
    (private / "accounts.toml").write_text("[accounts]\n" + "".join(f'a{i} = {{ config_dir = "{c}", order = {i} }}\n' for i, c in enumerate(accounts)))
    for c in accounts:
        (Path(c).expanduser() / "projects" / "-some-other-room").mkdir(parents=True, exist_ok=True)
    (private / "yerkd.toml").write_text(f'[memory]\nroot = "memory"\nalso = {json.dumps([str(box)])}\n')
    base = (private / "rooms.toml").read_text()
    block = base.split("[rooms.example-room]\n", 1)[1].split("\n[rooms.", 1)[0]
    owner = block.replace("CHANNEL_ID", "WORK_ID").replace('tools = ["Read", "Grep", "Glob"]', 'tools = ["Read", "Grep", "Glob", "Bash"]')
    hers = "".join(x + "\n" for x in block.replace("CHANNEL_ID", "MOM_ID").replace('privacy = "owner"', 'privacy = "family"').splitlines()
                   if not x.startswith(("tools", "thinking_panel")))
    (private / "rooms.toml").write_text(base + f'\n[rooms.work-room]\n{owner}layer = "main"\nread = {json.dumps([str(staging)])}\n'
                                        f'\n[rooms.family-room]\n{hers}people = [{MOM}]\nlayer = "mom"\n{mom}')
    return home, private, state


def covered(path: Path, entries: list[str]) -> bool:
    return any(path == Path(e) or path.is_relative_to(Path(e)) for e in entries)


def test_a_people_rooms_wall_shuts_its_browser_profile_and_keep_to_writes_made_before_its_first_process(tmp_path, monkeypatch):
    """The web plug-in's form browser runs on work/browser/profile by its path, outside the wall, for its whole run, so a room
    with people's shell sees that profile and the KEEP beside it read-only (denyWrite), the daemon making the folder and the
    profile 0700 and KEEP 0600 before the room's first process: a link put there before is taken out, its target untouched.
    The rest of the work folder stays the room's; an owner room's wall shuts no browser folder."""
    home, private, state = layout(tmp_path, monkeypatch)
    work, elsewhere = state / "rooms" / "family-room" / "work", tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "marker").write_text("not the room's\n")
    work.mkdir(parents=True)
    (work / "browser").symlink_to(elsewhere)
    y = Yerkd(private, state)
    fs = y.spec_for("family-room").settings["sandbox"]["filesystem"]
    browser = work.resolve() / "browser"
    for p in (browser / "profile", browser / "KEEP"):
        assert str(p) in fs["denyWrite"] and not covered(p, fs["denyRead"]), p
    for p in (browser, browser / "profile"):
        assert p.is_dir() and not p.is_symlink() and p.stat().st_mode & 0o777 == 0o700, p
    keep = browser / "KEEP"
    assert keep.is_file() and not keep.is_symlink() and keep.stat().st_mode & 0o777 == 0o600
    assert [x.name for x in elsewhere.iterdir()] == ["marker"]
    assert not covered(work.resolve() / "notes.md", fs["denyWrite"])
    assert not any("/browser" in e for e in y.wall("work-room")["filesystem"]["denyWrite"])


def test_a_people_rooms_shell_writes_its_browser_folder_but_the_profile_and_keep(tmp_path, monkeypatch):
    """need-2026-12-09-164: a room whose browser sees the room's browser folder alone (a container with that folder mounted)
    puts a file on a form only from inside it, and with the whole folder denied writes its shell met a read-only file system
    copying a new file in, so the file never reached the form. Only the profile and KEEP are denied now, so a file copied
    into a folder of its own there, and what the browser saved beside it, are the shell's to write; a link the shell left at
    the profile or at KEEP while the folder was open is taken out, its target untouched, and a real profile and KEEP stay
    as they were."""
    home, private, state = layout(tmp_path, monkeypatch)
    browser, elsewhere = state / "rooms" / "family-room" / "work" / "browser", tmp_path / "elsewhere"
    for d in (elsewhere, browser / "uploads", browser / "out"):
        d.mkdir(parents=True)
    (elsewhere / "marker").write_text("not the room's\n")
    (browser / "profile").symlink_to(elsewhere)
    (browser / "KEEP").symlink_to(elsewhere / "marker")
    y = Yerkd(private, state)
    fs = y.spec_for("family-room").settings["sandbox"]["filesystem"]
    real = browser.resolve()
    for p in (real, real / "uploads" / "permit.pdf", real / "out" / "page.png", real / "a-new-folder"):
        assert not covered(p, fs["denyWrite"]) and not covered(p, fs["denyRead"]), p
    assert covered(real / "profile" / "Default" / "Cookies", fs["denyWrite"]) and covered(real / "KEEP", fs["denyWrite"])
    assert not (browser / "profile").is_symlink() and (browser / "profile").is_dir()
    assert not (browser / "KEEP").is_symlink() and (browser / "KEEP").is_file()
    assert sorted(x.name for x in elsewhere.iterdir()) == ["marker"] and (elsewhere / "marker").read_text() == "not the room's\n"
    (browser / "profile" / "Local State").write_text("{}\n")
    (browser / "KEEP").write_text("kept by hand\n")
    y.spec_for("family-room")
    assert (browser / "profile" / "Local State").read_text() == "{}\n" and (browser / "KEEP").read_text() == "kept by hand\n"


def test_a_plain_file_at_the_browser_profiles_name_never_stops_a_people_rooms_start(tmp_path, monkeypatch):
    """A plain file where the profile folder goes is left as it is and denied writes like the folder: the room still
    starts, and the web plug-in refuses to run its browser on it with its own line (nolink: not a plain folder)."""
    home, private, state = layout(tmp_path, monkeypatch)
    browser = state / "rooms" / "family-room" / "work" / "browser"
    browser.mkdir(parents=True)
    (browser / "profile").write_text("not a folder\n")
    fs = Yerkd(private, state).spec_for("family-room").settings["sandbox"]["filesystem"]
    assert (browser / "profile").read_text() == "not a folder\n" and str(browser.resolve() / "profile") in fs["denyWrite"]
    assert (browser / "KEEP").is_file()


def test_a_trusted_people_room_starts_with_the_owner_tools_and_its_shell_inside_the_daemons_wall(tmp_path, monkeypatch):
    # this machine's own resolver file kept out of the wall read here: the one a wall re-opens is test_room_wall_doors.py's, made up
    monkeypatch.setattr(workers, "resolver", lambda *a, **k: [])
    home, private, state = layout(tmp_path, monkeypatch, mom=f'shell = "trusted"\ntools = {TOOLS}\n'
                                  '[rooms.family-room.sandbox.filesystem]\ndenyRead = ["/srv/elsewhere"]\n'
                                  '[rooms.family-room.sandbox.network]\nstrictAllowlist = true\nallowedDomains = []\n')
    y = Yerkd(private, state)
    spec, mine = y.spec_for("family-room"), state / "rooms" / "family-room"
    box, fs = spec.settings["sandbox"], spec.settings["sandbox"]["filesystem"]
    assert spec.tools == json.loads(TOOLS)
    assert box["enabled"] is True and box["autoAllowBashIfSandboxed"] is True
    assert box["allowUnsandboxedCommands"] is False and box["failIfUnavailable"] is True          # no retry outside it, no start without it
    assert box["network"] == {"strictAllowlist": True, "allowedDomains": []}                       # its own web allowlist
    walled = [private / "main", private / "memory", private / "imports", private / "rooms.toml", private / "accounts.toml",
              private / "yerkd.toml", state / "ledger.sqlite", state / "secrets", state / "rooms" / "work-room",
              state / "rooms" / "example-room", home / ".openclaw", home / "staging", home / ".claude-acct2" / "projects",
              home / ".claude-acct4" / "projects"]
    for p in walled:
        assert covered(p.resolve(), fs["denyRead"]) and covered(p.resolve(), fs["denyWrite"]), p
    assert "/srv/elsewhere" in fs["denyRead"]                                                      # its own deny, kept
    for p in (private / "mom", mine / "work", mine / "work" / "inbox", mine / "outbox"):           # its layer, work and attachments
        assert not covered(p.resolve(), fs["denyRead"]), p
    for p in (private / "mom", mine / "work"):
        assert not covered(p.resolve(), fs["denyWrite"]), p
    assert covered((mine / "outbox").resolve(), fs["denyWrite"])                                   # what went out stays as it went
    assert fs["allowRead"] == [str((home / ".local" / "lib" / "python3.14" / "site-packages").resolve()), str((mine / "tmp").resolve())]   # its bridge's folder last
    allow = spec.settings["permissions"]["allow"]
    assert [r for r in allow if r.startswith(("Edit", "Write"))] == [f"Edit(/{(private / 'mom').resolve()}/**)", f"Edit(/{(mine / 'work').resolve()}/**)"]
    assert spec.add_dirs == [(private / "mom").resolve(), (mine / "outbox").resolve()]
    assert spec.settings["permissions"]["blockReadsOutsideWorkingDirectories"] is True
    assert "sandbox" in y.spec_for("work-room").settings and "allowRead" not in y.spec_for("work-room").settings["sandbox"].get("filesystem", {})


def test_a_trusted_rooms_wall_takes_the_whole_home_but_its_own_folders(tmp_path, monkeypatch):
    """Live 2026-11-03: a wall of the roots the daemon knew left the rest of the home open to the shell (a private key, every
    account's token file, the backups, the shell history). The home is walled around the room's own folders now."""
    # this machine's own resolver file kept out of the wall read here: the one a wall re-opens is test_room_wall_doors.py's, made up
    monkeypatch.setattr(workers, "resolver", lambda *a, **k: [])
    home, private, state = layout(tmp_path, monkeypatch)
    strays = [home / ".ssh" / "id", home / ".claude-x" / ".credentials.json", home / "backups" / "a.tar", home / ".bash_history"]
    for f in strays:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x\n")
    fs = Yerkd(private, state).spec_for("family-room").settings["sandbox"]["filesystem"]
    for p in strays:
        assert covered(p.resolve(), fs["denyRead"]) and covered(p.resolve(), fs["denyWrite"]), p
    for p in (private / "mom", state / "rooms" / "family-room"):                                   # its layer and its state
        assert not covered(p.resolve(), fs["denyRead"]), p
    assert covered((private / "main").resolve(), fs["denyRead"])                                    # a sibling room's layer
    site = (home / ".local" / "lib" / "python3.14" / "site-packages").resolve()
    assert covered(site, fs["denyRead"]) and fs["allowRead"] == [str(site), str((state / "rooms" / "family-room" / "tmp").resolve())]   # walled, re-opened read only; its temp folder too


def test_a_trusted_room_whose_layer_sits_in_the_home_itself_keeps_it(tmp_path, monkeypatch):
    """A layer at ~/notes: the home is walked around it, never denied whole; the private folder it left is walled whole."""
    home, private, state = layout(tmp_path, monkeypatch)
    (private / "rooms.toml").write_text((private / "rooms.toml").read_text().replace('layer = "mom"', f'layer = "{home / "notes"}"'))
    (home / "notes").mkdir()
    (home / ".bash_history").write_text("x\n")
    walled = [str(p) for p in Yerkd(private, state).walled("family-room")]
    for p in (home / "notes", state / "rooms" / "family-room"):
        assert not covered(p.resolve(), walled), p
    for p in (private, home / ".bash_history", home / ".openclaw", home / "staging", home / ".local" / "lib"):
        assert covered(p.resolve(), walled), p


def test_the_walls_denies_are_each_once_and_a_parents_deny_takes_its_childrens(tmp_path, monkeypatch):
    """projects/ under an account folder is a root of its own and the account folder an entry of the home: one deny, the
    folder's. The private and state folders, walked as roots and again as entries of the home, give each deny once."""
    home, private, state = layout(tmp_path, monkeypatch)
    walled = Yerkd(private, state).walled("family-room")
    assert len(walled) == len(set(walled)) and (private / "main").resolve() in walled
    assert not [(p, q) for p in walled for q in walled if p != q and p.is_relative_to(q)]
    for acct in (home / ".claude-acct2", home / ".claude-acct4"):
        assert acct.resolve() in walled and acct.resolve() / "projects" not in walled


@pytest.mark.parametrize("mom,line", [
    (f'shell = "trusted"\ntools = {TOOLS}\n[rooms.family-room.sandbox]\nenabled = false\n', "its sandbox sets enabled"),
    (f'shell = "trusted"\ntools = {TOOLS}\n[rooms.family-room.sandbox]\nallowUnsandboxedCommands = true\n', "its sandbox sets allowUnsandboxedCommands"),
    (f'shell = "trusted"\ntools = {TOOLS}\n[rooms.family-room.sandbox]\nexcludedCommands = ["python3 *"]\n', "its sandbox sets excludedCommands"),
    (f'shell = "trusted"\ntools = {TOOLS}\n[rooms.family-room.sandbox.filesystem]\nallowRead = ["~/.openclaw"]\n', "its sandbox sets filesystem.allowRead"),
    (f'shell = "trusted"\ntools = {TOOLS}\n[rooms.family-room.sandbox.filesystem]\nallowWrite = ["~/.config"]\n', "its sandbox sets filesystem.allowWrite"),
    (f'shell = "trusted"\ntools = {TOOLS}\nallow = ["Edit"]\n', "allow names Edit"),
    (f'shell = "trusted"\ntools = {TOOLS}\nallow = ["Write(//home/**)"]\n', "allow names Write"),
])
def test_a_trusted_room_whose_rooms_toml_would_undo_the_wall_is_refused_with_one_line(tmp_path, monkeypatch, mom, line):
    _, private, state = layout(tmp_path, monkeypatch, mom=mom)
    with pytest.raises(SystemExit, match=re.escape('family-room: shell = "trusted" needs the daemon\'s wall whole: ' + line)):
        Yerkd(private, state)


def test_a_wall_the_daemon_cannot_build_stops_the_start(tmp_path, monkeypatch):
    """An account folder inside her layer would put every room's transcripts where her shell reads and writes."""
    _, private, state = layout(tmp_path, monkeypatch, accounts=("~/.claude-acct2", "~/yerk-private/mom/.claude"))
    with pytest.raises(SystemExit, match=r"room family-room: shell = \"trusted\" cannot wall .*projects: it is inside the room's own folders"):
        Yerkd(private, state)


def test_a_people_room_without_the_key_is_as_it_was(tmp_path, monkeypatch):
    _, private, state = layout(tmp_path, monkeypatch, mom='tools = ["Read", "Grep", "Glob"]\n')
    y = Yerkd(private, state)
    spec = y.spec_for("family-room")
    assert "sandbox" not in spec.settings and spec.add_dirs == [(private / "mom").resolve()]
    work = (state / "rooms" / "family-room" / "work").resolve()      # its work folder only, as every room's (need 38 of 2026-11-02)
    assert [r for r in spec.settings["permissions"]["allow"] if r.startswith(("Edit", "Write"))] == [f"Edit(/{work}/**)"]
    for i, (mom, line) in enumerate(((f"tools = {TOOLS}\n", 'people needs tools without "Bash" and no `read`'),
                                     (f'shell = "yes"\ntools = {TOOLS}\n', 'shell must be "trusted" or unset'),
                                     (f'shell = "trusted"\ntools = {TOOLS}\nread = ["~/notes"]\n', 'people needs tools without "Bash" and no `read`'))):
        _, private, state = layout(tmp_path / f"case{i}", monkeypatch, mom=mom)
        with pytest.raises(SystemExit, match=re.escape(line)):
            Yerkd(private, state)


def test_the_lines_a_people_room_can_hit_say_what_it_can_do_and_name_no_person():
    for line in (words.WORKERS_OWNER_ONLY, words.JOBS_OWNER_ONLY, words.RULES_OWNER_ONLY, words.OWNER_ONLY, words.WORKER_HERE_ACCOUNT,
                 words.WORKER_HERE_MODEL, words.WORKER_HERE_BRIEF, words.WORKER_HERE_ONE, words.WORKER_HERE_ADDON):
        assert "this room" in line, line
        assert not re.search(r"\b(owner|owner's|admin|main|ask|turn (?:it|that) on|switch)\b", line, re.I), line


def test_a_wall_goes_by_where_a_link_leads_and_names_none_that_leads_to_the_rooms_own(tmp_path):
    """walls.around resolves a link and nothing else: denied under its own name it would leave the place it leads to open."""
    for d in ("elsewhere", "top/own/in", "top/plain"):
        (tmp_path / d).mkdir(parents=True)
    for name, to in (("away", "elsewhere"), ("back", "top"), ("mine", "top/own/in")):
        (tmp_path / "top" / name).symlink_to(tmp_path / to)
    assert walls.around(tmp_path / "top", [tmp_path / "top" / "own"]) == [tmp_path / "elsewhere", tmp_path / "top" / "plain"]
