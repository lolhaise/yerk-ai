"""Checks that a room clears away what its own trials left on the workers' disk ([workers] scratch). Before it (need 222 of
2026-12-26) the delete tool counted that whole disk as Yerk AI's own, since the workers' folders stand there, and a plain `rm`
there was refused by the shell's gate: the big copies a room's trials had put beside the workers' folders could be taken away by
nobody but the owner's own hand. Now only a worker's folder there, what is in one and the folder they stand in are Yerk AI's:
what else stands there goes for good by the delete tool, on the same hold as any delete outside the work folder, and a plain
`rm` there is never moved into a room's trash, which is on another disk. A made-up bakery, its rooms, files and folders the
tests' own, under pytest's tmp_path; no disk is mounted."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from test_gates import Rec
from test_gates_per_room_2 import bash, delete, family, gate, in_trash, run

from yerk_ai import abilities, deletes, gates, mcp_server, retention, words
from yerk_ai.daemon import Yerkd


def bakery(tmp_path: Path, monkeypatch, disk: bool = True) -> tuple[Yerkd, Path]:
    """The daemon with own (its list drops delete-outside), own2 (its own gates_off = []: it keeps the rule) and fam (a room with
    people) served, a home of the test's own, and with `disk` the workers' disk set: the folder shelf/yerk, on no mount."""
    (home := tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(home))
    at = (tmp_path / "shelf" / "yerk").resolve()
    y, *_ = family(tmp_path / "yerk", extra={"own2": "gates_off = []\n"}, gate=f'[workers]\nscratch = "{at}"\n' if disk else "")
    for room in ("own", "own2", "fam"):
        y.add_room(room, Rec())
        (y.state / "rooms" / room / "work").mkdir(parents=True, exist_ok=True)
    return y, at


def put(p: Path, size: int = 1000) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"m" * size)
    return p


def left(at: Path) -> dict[str, Path]:
    """What stands on the workers' disk: three trials' copies of a menu's database beside the workers' folders (a file at its top,
    a trial's folder with two, one three folders down) and a worker's folder with a copy of its own."""
    return {"top": put(at / "menu-before-proofing.sqlite", 300_000), "folder": put(at / "ovens" / "menu.sqlite", 200_000).parent,
            "second": put(at / "ovens" / "menu-new.sqlite", 100_000), "deep": put(at / "tasting" / "round-2" / "db" / "menu.sqlite", 50_000),
            "worker": put(at / "ab12cd" / "copy" / "menu.sqlite", 70_000).parents[1]}


def test_only_a_workers_folder_and_the_folder_they_stand_in_are_yerks_own_on_that_disk(tmp_path):
    at = tmp_path / "shelf" / "yerk"
    for p in (at, at.parent, tmp_path, at / "ab12cd", at / "ab12cd" / "copy", at / "ab12cd" / "copy" / "menu.sqlite", at / "000000", at / "facade" / "x"):
        assert deletes.ground(p, at) and not deletes.ground(p, None), p             # no such disk: nothing there is a worker's
    for p in (at / "ovens", at / "ovens" / "menu.sqlite", at / "ovens" / "ab12cd", at / "ab12c", at / "ab12cde", at / "AB12CD", at / "ab12cg",
              at / "ab12cd.sqlite", at / ".trash", at.parent / "old", at.parent / "ab12cd", at.with_name("yerk-2") / "ab12cd"):
        assert not deletes.ground(p, at), p
    for name in ("ab12cd", "000000", "facade", "ovens", "ab12c", "ab12cde", "AB12CD", "menu-before-proofing.sqlite"):
        assert deletes.ground(at / name, at) == bool(retention.WID.fullmatch(name)), name    # one reading with the sweep's: a name it would clear


def test_the_wall_a_trials_copies_on_the_workers_disk_were_refused_as_yerks_own_and_now_go_for_good_on_the_word(tmp_path, monkeypatch):
    """The need's own calls: the delete tool with the whole paths of what the room's trials left there. Each was refused, "is
    Yerk AI's own or holds it", before the owner was asked; now the call is held with every path shown, and his word runs it."""
    y, at = bakery(tmp_path, monkeypatch)
    f = left(at)
    paths = [str(f[k]) for k in ("top", "folder", "deep")]
    took = sum(deletes.on_disk(Path(p)) for p in paths)
    assert y.workers_disk() == at and y.delete_refusal("own2", paths) == "" and at not in y.own_paths()
    got = gate(y, "own2", deletes.TOOL, {"paths": paths})                             # the room that keeps the rule: held, each path whole
    assert got.row == ("approval", "hold") and got.why.startswith("Held: a delete for good")
    assert f"{f['top']} (a file, {words.size(deletes.on_disk(f['top']))})\n{f['folder']} (a folder)\n{f['deep']} (a file, " in got.line
    assert delete(y, "own2", *paths) == {"ok": False, "error": words.DELETE_NOT_RELEASED} and all(Path(p).exists() for p in paths)
    y.released.add(("own2", gates.call_key(deletes.TOOL, {"paths": paths})))          # the owner's word: that call, once
    assert delete(y, "own2", *paths) == {"ok": True, "deleted": paths, "freed": words.size(took)}
    assert not any(Path(p).exists() for p in paths) and not f["second"].exists()      # for good: the trial's folder whole, in no trash
    assert (f["worker"] / "copy" / "menu.sqlite").is_file() and (at / "tasting" / "round-2" / "db").is_dir() and in_trash(y, "own2") == {}
    row = y.ledger.rows(1, "gates")[0]
    assert (row["room"], row["gate"], row["decision"], row["rule"]) == ("own2", "delete", "deleted", "delete-outside")
    assert row["detail"].startswith(f"3 of 3, {words.size(took)} freed: {f['top']}")


def test_a_room_whose_list_drops_the_rule_clears_its_trials_copies_there_at_once(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch)
    f = left(at)
    took = deletes.on_disk(f["folder"])
    assert gate(y, "own", deletes.TOOL, {"paths": [str(f["folder"])]}).row is None    # no hold, nothing shown
    assert delete(y, "own", f["folder"]) == {"ok": True, "deleted": [str(f["folder"])], "freed": words.size(took)}
    assert not f["folder"].exists() and f["top"].exists() and f["worker"].is_dir()


def test_no_delete_takes_a_workers_folder_there_what_is_in_one_or_a_list_that_names_one(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch)
    f = left(at)
    named = put(at / "facade" / "menu.sqlite").parent                                 # a trial's folder named as a worker's id is: kept too
    assert "a worker's folder on the workers' disk" in words.DELETE_OWN
    for room in ("own", "own2"):
        for p in (f["worker"], f["worker"] / "copy", f["worker"] / "copy" / "menu.sqlite", named, named / "menu.sqlite", at, at.parent):
            way = words.KEPT_WAY * (at in p.parents)                                  # a worker's folder or what is in one: the way a part it kept goes
            said = words.NOT_DELETED.format(why=words.DELETE_OWN.format(path=p) + way)
            got = gate(y, room, deletes.TOOL, {"paths": [str(p)]})
            assert (got.said, got.why, got.row) == ("deny", said, ("delete", "deny")), (room, p)      # before the owner is asked
            assert delete(y, room, p) == {"ok": False, "error": said} and p.exists(), (room, p)
        both = [f["top"], f["worker"] / "copy"]                                       # one of two is a worker's: neither goes
        assert delete(y, room, *both)["error"] == words.NOT_DELETED.format(why=words.DELETE_OWN.format(path=both[1]) + words.KEPT_WAY)
        assert all(p.exists() for p in both)
    y.released.add(("own2", gates.call_key(deletes.TOOL, {"paths": [str(f["worker"])]})))     # a word he never gave, past a failed hook: still none
    assert not delete(y, "own2", f["worker"])["ok"] and (f["worker"] / "copy" / "menu.sqlite").is_file()
    no = words.NOT_DELETED.format(why=words.DELETE_OWNER_ROOMS)                       # and a room with people deletes nothing there
    assert gate(y, "fam", deletes.TOOL, {"paths": [str(f["top"])]}).why == no and delete(y, "fam", f["top"])["error"] == no and f["top"].exists()


def test_the_delete_asks_again_itself_so_a_workers_folder_stays_past_a_gate_that_let_it_through(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch)
    f = left(at)
    took = deletes.on_disk(f["top"])
    monkeypatch.setattr(y, "delete_refusal", lambda room, paths: "")                  # a first check that named nothing
    assert delete(y, "own", f["top"], f["worker"]) == {"ok": False, "deleted": [str(f["top"])], "freed": words.size(took), "failed": [
        {"path": str(f["worker"]), "why": words.DELETE_OWN.format(path=f["worker"])}]}
    assert (f["worker"] / "copy" / "menu.sqlite").is_file() and not f["top"].exists()
    row = y.ledger.rows(1, "gates")[0]
    assert (row["gate"], row["decision"]) == ("delete", "partly") and row["detail"].startswith(f"1 of 2, {words.size(took)} freed: ")


def test_a_folder_put_where_a_trials_copy_stood_between_the_ask_and_the_delete_is_checked_again(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch)
    f = left(at)
    paths = [str(f["top"]), str(at / "0a1b2c")]
    r = deletes.run(paths, y.own_paths(), Path.home(), y.keep, at)                    # the second is not there yet: named, never made
    assert r["deleted"] == [paths[0]] and r["failed"] == [{"path": paths[1], "why": words.DELETE_NOT_THERE.format(path=paths[1])}]
    put(at / "0a1b2c" / "BRIEF.md")                                                   # a worker's folder now stands at that name
    r = deletes.run([paths[1]], y.own_paths(), Path.home(), y.keep, at)
    assert r == {"ok": False, "deleted": [], "freed": words.size(0), "failed": [{"path": paths[1], "why": words.DELETE_OWN.format(path=paths[1])}]}
    assert (at / "0a1b2c" / "BRIEF.md").is_file()
    assert deletes.run([paths[1]], y.own_paths(), Path.home(), y.keep)["ok"] and not (at / "0a1b2c").exists()   # the check is the disk's: told none, it goes


def test_the_wall_a_plain_rm_there_is_refused_with_the_tool_named_and_never_moved_into_a_rooms_trash(tmp_path, monkeypatch):
    """The need's other call, `rm` of a trial's copy on the workers' disk: refused in both kinds of owner room, and the refusal
    names the delete tool. In a room without the rule a plain delete outside the work folder is moved into the room's own
    trash; from that disk the move would copy the file onto the work folder's disk, so there it never is."""
    y, at = bakery(tmp_path, monkeypatch)
    f = left(at)
    for c, p in ((f"rm {f['top']}", f["top"]), (f"rm -rf {f['folder']}", f["folder"]), (f"rm -f {f['deep']}", f["deep"]), (f"unlink {f['second']}", f["second"])):
        got = gate(y, "own", *bash(c))
        assert (got.said, got.why, got.row) == ("deny", "Refused: " + words.DELETE_DISK.format(path=p), ("trash", "deny")), c
        assert "`delete`" in got.why and "for good, at once" in got.why and got.runs is None and p.exists(), c
        kept = gate(y, "own2", *bash(c))                                              # the room that keeps the rule: as anywhere outside
        assert kept.said == "deny" and "outside the work folder" in kept.why and kept.why.endswith(words.DELETE_WAY) and p.exists(), c
    got = gate(y, "own", *bash(f"rm {f['top']} {f['second']}"), cwd=at)               # by a name alone, from a shell standing there
    assert got.why == "Refused: " + words.DELETE_DISK.format(path=f["top"])
    assert gate(y, "own", *bash("rm menu.sqlite"), cwd=f["folder"]).why == "Refused: " + words.DELETE_DISK.format(path=f["folder"] / "menu.sqlite")
    for p in (f["worker"], f["worker"] / "copy" / "menu.sqlite", at):                 # a worker's is refused as Yerk AI's own, as before,
        way = words.KEPT_WAY * (p != at)                                              # and with the way a part of what a worker kept goes
        assert gate(y, "own", *bash(f"rm -rf {p}")).why == "Refused: " + words.DELETE_OWN.format(path=p) + way, p
    assert gate(y, "own", *bash(f"rm {at}/gone.sqlite")).why == "Refused: " + words.DELETE_NOT_THERE.format(path=at / "gone.sqlite")
    assert in_trash(y, "own") == {} and in_trash(y, "own2") == {} and all(p.exists() for p in f.values())
    beside = put(at.parent / "old" / "list.txt")                                      # beside that folder: moved into the trash, as before
    run(y, "own", gate(y, "own", *bash(f"rm {beside}")))
    assert not beside.exists() and list(in_trash(y, "own")) == [f"outside{beside}"]


def test_an_install_without_the_workers_disk_deletes_and_moves_as_before(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch, disk=False)
    f = left(at)
    assert y.workers_disk() is None
    assert y.delete_refusal("own", [str(f["worker"]), str(at), str(f["top"])]) == ""  # a folder like any other: no worker stands there
    assert y.trash_refusal(str(f["top"])) == "" and y.trash_refusal(str(y.state / "ledger.sqlite")) == words.DELETE_OWN.format(path=y.state / "ledger.sqlite")
    run(y, "own", gate(y, "own", *bash(f"rm {f['top']}")))
    assert not f["top"].exists() and list(in_trash(y, "own")) == [f"outside{f['top']}"]


def test_every_owner_room_is_told_the_way_by_the_tool_and_by_the_ability(tmp_path, monkeypatch):
    y, _ = bakery(tmp_path, monkeypatch)
    tool = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}["delete"]
    said = " ".join(str(tool.description).split())
    assert "your own trials left on the workers' disk go this way too" in said and "never a worker's folder there" in said
    ab = abilities.manifest()["disk-deletes"]
    assert ab["state"] == "built" and "`[workers] scratch`" in ab["what"] and "six hex digits" in " ".join(ab["how"])
    assert retention.WID.pattern == "[0-9a-f]{6}"                                     # the entry's own words for a worker's folder


@pytest.mark.parametrize("room, why", [("own", words.DELETE_DISK), ("own2", "outside the work folder")])
def test_the_refusal_of_a_plain_rm_there_reads_as_one_line_a_room_can_act_on(tmp_path, monkeypatch, room, why):
    y, at = bakery(tmp_path, monkeypatch)
    f = left(at)
    got = gate(y, room, *bash(f"rm {f['top']}"))
    assert got.why.startswith("Refused: ") and why.format(path=f["top"]) in got.why and "\n" not in got.why and "`delete`" in got.why
