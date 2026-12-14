"""Checks that one of your rooms can read another room's work files (Read, Grep and Glob), read only, so it can check a figure there.
The case behind it (need 165): a room asked to put a figure another room had counted on a document had its Read of that room's file
refused, and the `read` setting could not open it, since a `read` folder inside Yerk's state folder stops the start; so the figure went
on the other room's word. The daemon writes one rule a room into every unsealed owner room's settings, each other room's work folder
whole, with that room's browser sign-ins denied; a sealed room and a room whose privacy is not owner keep to their own folders."""
from pathlib import Path

import pytest
from test_trusted_room import layout
from test_worker_folder_read import reads

from yerk_ai import abilities, context, hooks, shape
from yerk_ai.config import EXAMPLE_PRIVATE, budgets
from yerk_ai.daemon import Yerkd

FILES = ("notes/counts.md", "drafts/summary.txt", "inbox/sheet.csv", "browser/forms/letter.pdf")   # placeholder work files


def work_files(work: Path, names: tuple[str, ...] = FILES) -> list[Path]:
    """A room's work folder as its turns leave it: a few files of its own, in folders and at the top."""
    out = []
    for f in names:
        (work / f).parent.mkdir(parents=True, exist_ok=True)
        (work / f).write_text("a count, written by the room\n")
        out.append((work / f).resolve())
    return out


def opened(path: Path, perms: dict) -> bool:
    """Claude Code's answer for a Read of `path`: an allow rule reaches it and no deny does (a deny beats an allow)."""
    return reads(path, perms["allow"]) and not reads(path, perms["deny"])


def test_an_owner_rooms_read_grep_and_glob_reach_another_rooms_work_files_read_only(tmp_path, monkeypatch):
    """The wall: no rule of an owner room's reached another room's work folder, so its Read there waited on a yes nobody
    was at the keyboard to give. Every owner room, with a shell or without, now carries a rule for each other room's work
    folder: the folder and every file in it, one written after the room's process starts too; the rest of that room's
    folder (its token files, its context, its outbox) and of the state folder never, the secrets' denies kept, and never as
    an --add-dir or in the sandbox, so the shell writes none of it."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    rooms = (state / "rooms").resolve()
    for name in ("work-room", "example-room", "example-quiet"):
        spec = y.spec_for(name)
        perms, others = spec.settings["permissions"], [n for n in y.room_confs if n != name]
        assert y.room_reads(name) == [f"Read(/{rooms / n / 'work'}/**)" for n in others] and set(y.room_reads(name)) <= set(perms["allow"]), name
        assert perms["deny"] == [*y.never_read(), *y.sign_ins(name)] and "blockReadsOutsideWorkingDirectories" not in perms, name
        for n in others:
            assert all(opened(f, perms) for f in work_files(state / "rooms" / n / "work")), (name, n)
            assert reads((rooms / n / "work"), perms["allow"]), (name, n)                         # a Glob or a Grep of the folder
            for p in (rooms / n / "hook-header", rooms / n / "mcp.json", rooms / n / "context.md", rooms / n / "outbox" / "x.md"):
                assert not reads(p, y.room_reads(name)), (name, p)
        assert not reads(rooms / name / "work" / "notes" / "counts.md", y.room_reads(name)), name    # its own: its cwd already
        for p in (state / "secrets" / "yerk-http.secret", state / "ledger.sqlite", state / "trash" / "x", rooms, private / "rooms.toml"):
            assert not reads(p.resolve(), y.room_reads(name)), (name, p)
        assert not any(a.is_relative_to(rooms) for a in spec.add_dirs) and str(rooms / "example-room" / "work") not in str(spec.settings.get("sandbox")), name
    later = work_files(state / "rooms" / "family-room" / "work", ("later/new.md",))[0]          # written after the process started
    assert opened(later, y.spec_for("example-room").settings["permissions"])


def test_another_rooms_browser_sign_ins_stay_unread_and_the_rest_of_its_browser_folder_open(tmp_path, monkeypatch):
    """The web plug-in's form browser keeps a room's sign-ins in work/browser/profile: each room the rule opens has that
    profile denied, its Read tool's and its shell's, while a file put in `browser` for a form stays open. The room with
    people's own deny list has no Read rule on its own profile, so its shell still reads it (need 164); its file tools
    are denied writes there and on KEEP, as its shell is."""
    home, private, state = layout(tmp_path, monkeypatch)
    y = Yerkd(private, state)
    y.spec_for("family-room")                                         # makes its browser folder, its profile and KEEP
    profile = (state / "rooms" / "family-room" / "work" / "browser" / "profile").resolve()
    (profile / "Default").mkdir()
    (cookies := profile / "Default" / "Cookies").write_text("a sign-in\n")
    perms = y.spec_for("work-room").settings["permissions"]
    assert f"Read(/{profile}/**)" in y.sign_ins("work-room") and len(y.sign_ins("work-room")) == len(y.room_reads("work-room"))
    assert reads(cookies, perms["allow"]) and reads(cookies, perms["deny"]) and not opened(cookies, perms) and not opened(profile, perms)
    assert opened(profile.parent / "KEEP", perms) and opened(work_files(profile.parent.parent, ("browser/forms/letter.pdf",))[0], perms)
    own = [f"Edit(/{profile}/**)", f"Edit(/{profile.parent / 'KEEP'})"]
    assert y.spec_for("family-room").settings["permissions"]["deny"] == [*y.never_read(), *own] and y.sign_ins("family-room") == []


def test_a_sealed_owner_room_and_a_room_with_people_read_no_other_rooms_work(tmp_path, monkeypatch):
    """A sealed room reads only its own room's lines, and another room's work folder carries that room's, so it gets no
    rule; a room whose privacy is not owner, its shell trusted or no shell at all, keeps to its own folders. The unsealed
    owner room beside them reads both their work folders."""
    for sub, mom in (("trusted", None), ("no-shell", "")):
        home, private, state = layout(tmp_path / sub, monkeypatch, **({} if mom is None else {"mom": mom}))
        rooms = private / "rooms.toml"
        rooms.write_text(rooms.read_text().replace("[rooms.example-quiet]\n", "[rooms.example-quiet]\nsealed = true\n", 1))
        y = Yerkd(private, state)
        files = {n: work_files(state / "rooms" / n / "work") for n in y.room_confs}
        for name in ("example-quiet", "family-room"):
            perms, work = y.spec_for(name).settings["permissions"], (state / "rooms" / name / "work").resolve()
            own = [] if name == "example-quiet" else [f"Edit(/{work}/browser/profile/**)", f"Edit(/{work}/browser/KEEP)"]   # its file tools write neither
            assert y.room_reads(name) == [] and y.sign_ins(name) == [] and perms["deny"] == [*y.never_read(), *own], (sub, name)
            assert not any(opened(f, perms) for n, fs in files.items() if n != name for f in fs), (sub, name)
        assert y.spec_for("family-room").settings["permissions"]["blockReadsOutsideWorkingDirectories"] is True, sub
        owner = y.spec_for("example-room").settings["permissions"]
        assert all(opened(f, owner) for n in ("example-quiet", "family-room") for f in files[n]), sub


def test_a_work_folder_a_link_takes_out_of_its_room_gets_no_rule(tmp_path, monkeypatch):
    """A rule names a work folder by where it is: one that is a link to another place gets none, so a rule never opens the
    place it points at; every other room's still does."""
    home, private, state = layout(tmp_path, monkeypatch)
    elsewhere = tmp_path / "elsewhere"
    work_files(elsewhere)
    (state / "rooms" / "example-quiet").mkdir(parents=True)
    (state / "rooms" / "example-quiet" / "work").symlink_to(elsewhere)
    y = Yerkd(private, state)
    rules = y.room_reads("example-room")
    assert rules == [f"Read(/{(state / 'rooms').resolve() / n / 'work'}/**)" for n in ("work-room", "family-room")]
    assert not any(reads(f.resolve(), rules) for f in elsewhere.rglob("*"))


def test_the_read_setting_still_never_reaches_the_state_folder(tmp_path, monkeypatch):
    """The way the room tried first stays shut: `read` naming another room's work folder stops the start, since a `read`
    folder is an --add-dir, which the sandbox opens to the room's shell for writing; the read rule is the read-only way."""
    home, private, state = layout(tmp_path, monkeypatch)
    rooms = private / "rooms.toml"
    rooms.write_text(rooms.read_text().replace("[rooms.example-room]\n", f'[rooms.example-room]\nread = ["{state / "rooms" / "work-room" / "work"}"]\n', 1))
    with pytest.raises(SystemExit, match="reaches Yerk's own folders"):
        Yerkd(private, state)


def test_every_room_is_told_another_rooms_work_files_are_open_in_the_mechanics():
    """A rule is no use to a room that does not know it: the line says where another room's work files are, who reads
    them and what for, inside the mechanics' budget and the rule-shape check."""
    text = context.MECHANICS.read_text()
    line = next(x for x in text.splitlines() if "`rooms/<name>/work/`" in x)
    assert all(w in line for w in ("Another room's work files", "owner room's Read and Grep", "(a sealed room's: none)", "check its figures"))
    assert shape.offenses(line) == []
    assert context.chars(text.strip().replace(context.CODE, "x" * 130)) <= budgets()["session_start"]["appended"]["mechanics"]


def test_a_room_asked_whether_it_can_read_another_rooms_files_answers_from_the_entry(tmp_path):
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    found = abilities.asked("can you read another room's work files?", y.memory)
    assert [e["key"] for e in found] == ["room-files"] and "Read, Grep and Glob" in found[0]["text"]
    assert hooks.render_recall(found, [], int(y.budgets["per_message"]["on_hit"]["recall"]))
