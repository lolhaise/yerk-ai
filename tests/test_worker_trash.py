"""Checks that a room puts parts of what its own ended worker kept in the trash. A worker's top folder holding a file named KEEP
outlives its run in the worker's record, in the state folder, as long as the record does, and on the workers' disk as long as its
ground: before this a room's plain `rm` of a part nobody needed any more was refused by its shell's gate, since a worker's folder is
Yerk AI's own, and no tool moved it either. Now the `worker` tool's "trash" moves each part the room names, for the room that
started the worker alone and once it has ended: the record's into the state folder's trash, where the sweep deletes it after the
trash's days, the ground's into that ground's own trash. A part the record held nothing of is in the ground's trash alone, which the
sweep empties a day after the worker's end, and the answer says so of it apart. Nothing else of a worker's folder goes that way, and
no link is followed.
A made-up bakery, its rooms, workers, files and folders the tests' own, under pytest's tmp_path; no disk is mounted."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import tomllib
from pathlib import Path

import pytest
from test_disk_deletes import bakery, put
from test_gates_per_room_2 import bash, gate, in_trash
from test_people_workers import people
from test_retention import DAY, NOW

from yerk_ai import abilities, mcp_server, owngit, retention, words, workers
from yerk_ai.config import REPO

WID = "ab12cd"
WHEN = words.KEPT_WHEN.format(built="1 day")
KEPT = {"proofs/KEEP": 0, "proofs/loaves/rye.bin": 40_000, "proofs/loaves/deep/oat.bin": 9_000, "proofs/crumbs/a.bin": 20_000, "proofs/sums.txt": 300}


def ended(y, at: Path | None = None, wid: str = WID, room: str = "own", finished: bool = True) -> tuple[Path, Path]:
    """A worker of `room` that ended an hour ago (or still runs), its record in the state folder and, with `at`, its ground on the
    workers' disk, where it made the folder it keeps, `proofs`, copied to its record as a worker's end copies it."""
    record = y.workers.conf.root / wid
    ground = at / wid if at else record
    put(record / "REPORT.md")
    (record / "worker.json").write_text(json.dumps({"id": wid, "audience": y.workers.answering(room), **({"ground": str(ground)} if at else {})}))
    for name, size in KEPT.items():
        put(ground / name, size)
    put(ground / "copy" / "menu.sqlite", 5_000)                                       # a folder it did not keep
    workers.keep_out(record)
    y.ledger.worker_add(id=wid, room=room, staging=str(record), started=NOW - 7200, finished=NOW - 3600 if finished else None,
                        exit="done" if finished else None)
    y.workers.clock = lambda: NOW
    return record, ground


def trash(y, room: str, *paths, wid: str = WID) -> dict:
    return asyncio.run(y.tool_worker(room, {"action": "trash", "id": wid, "paths": [str(p) for p in paths]}))


def tree(top: Path) -> list[str]:
    return sorted(str(p.relative_to(top)) for p in top.rglob("*") if p.is_symlink() or not p.is_dir())


def test_the_wall_a_plain_rm_of_a_part_of_what_a_worker_kept_is_refused_and_the_refusal_names_the_way(tmp_path, monkeypatch):
    """The wall this need met: a plain `rm` that names a part of a kept folder by its path is refused as Yerk AI's own, and still is,
    since a room's shell never writes a worker's folder. The refusal now ends with the tool that moves it."""
    y, at = bakery(tmp_path, monkeypatch)
    record, ground = ended(y, at)
    for p in (record / "proofs" / "loaves", record / "proofs" / "crumbs" / "a.bin", ground / "proofs" / "loaves", record / "proofs", record):
        got = gate(y, "own", *bash(f"rm -rf {p}"))
        assert (got.said, got.row, got.runs) == ("deny", ("trash", "deny"), None), p
        assert got.why == "Refused: " + words.DELETE_OWN.format(path=p) + words.KEPT_WAY and "\n" not in got.why, p
        assert "`worker` with action \"trash\", its `id` and `paths`" in got.why and p.exists(), p
    stray = put(y.workers.conf.root / "stray.bin")                                   # under the workers' root and in no worker's folder
    for p in (y.state / "ledger.sqlite", y.workers.conf.root, at, stray):             # Yerk AI's own that is in no worker's folder: as before
        assert gate(y, "own", *bash(f"rm -rf {p}")).why == "Refused: " + words.DELETE_OWN.format(path=p), p
    for p in (record / "proofs" / "gone.bin", at / "gone.bin"):                       # and any other refusal there: its own line alone
        assert gate(y, "own", *bash(f"rm {p}")).why == "Refused: " + words.DELETE_NOT_THERE.format(path=p), p
    kept = gate(y, "own2", *bash(f"rm -rf {record / 'proofs' / 'loaves'}"))           # the room that keeps the delete rule: as anywhere outside
    assert kept.said == "deny" and "outside the work folder" in kept.why and words.KEPT_WAY not in kept.why
    assert kept.why.endswith(words.DELETE_WAY)                                        # it is sent to the `delete` tool, whose refusal names the way
    for p in (record / "proofs" / "loaves", ground / "proofs" / "crumbs" / "a.bin", record):
        assert y.delete_refusal("own2", [str(p)]) == y.delete_refusal("own", [str(p)]) == words.DELETE_OWN.format(path=p) + words.KEPT_WAY, p
    assert y.delete_refusal("own2", [f"{record / 'proofs'}/"]).endswith(words.KEPT_WAY)      # named with a slash at its end: the same folder
    for p in (y.state / "ledger.sqlite", y.workers.conf.root, stray):
        assert y.delete_refusal("own2", [str(p)]) == words.DELETE_OWN.format(path=p), p
    assert in_trash(y, "own") == {} and tree(record / "proofs") == sorted(n.partition("/")[2] for n in KEPT)


def test_the_parts_a_room_names_of_its_ended_workers_kept_folder_go_to_the_state_folders_trash_and_the_rest_stays(tmp_path, monkeypatch):
    y, _ = bakery(tmp_path, monkeypatch, disk=False)
    record, _ = ended(y)
    out = trash(y, "own", "proofs/loaves", record / "proofs" / "crumbs" / "a.bin")    # inside the worker's folder, or its whole path
    went = y.state / "trash" / retention.day(NOW) / "workers" / WID
    assert out == {"ok": True, "trashed": ["proofs/loaves", "proofs/crumbs/a.bin"], "size": words.size(69_000),
                   "line": words.KEPT_TRASHED.format(n=2, size=words.size(69_000), days="7 days")}
    assert "the state folder's trash keeps them 7 days, then the sweep deletes them for good" in out["line"] and "workers' disk" not in out["line"]
    assert tree(went) == ["proofs/crumbs/a.bin", "proofs/loaves/deep/oat.bin", "proofs/loaves/rye.bin"]
    assert tree(record) == ["REPORT.md", "copy/menu.sqlite", "proofs/KEEP", "proofs/sums.txt", "worker.json"]
    assert (went / "proofs" / "loaves" / "rye.bin").stat().st_size == 40_000 and oct((y.state / "trash").stat().st_mode & 0o777) == "0o700"
    put(record / "proofs" / "loaves" / "rye.bin", 700)                                # made again, and trashed again the same day: beside the first
    assert trash(y, "own", "proofs/loaves")["ok"]
    assert sorted(p.name.partition(".")[0] for p in (went / "proofs").iterdir()) == ["crumbs", "loaves", "loaves"]
    assert trash(y, "own", "proofs")["trashed"] == ["proofs"] and not (record / "proofs").exists()    # the whole of it, its mark too
    whole = [p for p in went.iterdir() if p.name.startswith("proofs.")]              # beside the parts that went before it
    assert len(whole) == 1 and tree(whole[0]) == ["KEEP", "sums.txt"] and tree(record) == ["REPORT.md", "copy/menu.sqlite", "worker.json"]


def test_the_trashs_days_in_the_line_are_the_installs_own(tmp_path, monkeypatch):
    y, _ = bakery(tmp_path, monkeypatch, disk=False)
    ended(y)
    was = (y.private / "yerkd.toml").read_text()
    for days, part, said in ((2.5, "proofs/sums.txt", "keeps them 2.5 days, then"), (1, "proofs/crumbs", "keeps them 1 day, then")):
        (y.private / "yerkd.toml").write_text(f"{was}\n[retention]\ntrash = {days}\n")
        assert said in trash(y, "own", part)["line"], days


def test_a_part_goes_from_the_record_and_from_the_ground_each_into_its_own_disks_trash_and_no_later_copy_brings_it_back(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch)
    record, ground = ended(y, at)
    assert tree(record / "proofs") == tree(ground / "proofs")                         # as its end left them: the record's a copy
    put(ground / "proofs" / "late.bin", 800)                                          # written there after the copy: the ground's alone
    out = trash(y, "own", "proofs/loaves", ground / "proofs" / "late.bin")
    state_bin, ground_bin = y.state / "trash" / retention.day(NOW) / "workers" / WID, ground / ".trash" / retention.day(NOW)
    assert out["ok"] and out["trashed"] == ["proofs/loaves", "proofs/late.bin"] and out["size"] == words.size(49_000 + 800)   # each part's size once
    assert out["alone"] == ["proofs/late.bin"] and "ground" not in out and "moved" not in out
    assert out["line"] == (words.KEPT_TRASHED.format(n=1, size=words.size(49_000), days="7 days") + words.KEPT_GROUND + WHEN + "; "
                           + words.KEPT_ALONE.format(n=1, size="800 bytes") + WHEN)
    assert out["line"].count("1 of them") == 2 and "which the sweep empties once the worker has been ended 1 day, or sooner" in out["line"]
    assert tree(state_bin) == ["proofs/loaves/deep/oat.bin", "proofs/loaves/rye.bin"]
    assert tree(ground_bin) == ["proofs/late.bin", "proofs/loaves/deep/oat.bin", "proofs/loaves/rye.bin"]
    assert tree(record / "proofs") == tree(ground / "proofs") == ["KEEP", "crumbs/a.bin", "sums.txt"]
    assert str(at) not in "".join(tree(y.state / "trash")) and not list((y.state / "rooms" / "own" / "work").glob(".trash/*"))   # nothing copied between the disks
    workers.keep_out(record)                                                          # the sweep's copy before a ground goes: the folder is there already
    assert tree(record / "proofs") == ["KEEP", "crumbs/a.bin", "sums.txt"]
    assert trash(y, "own", record / "proofs")["trashed"] == ["proofs"]                # the whole folder, named in the record: the ground's goes too
    assert not (record / "proofs").exists() and not (ground / "proofs").exists() and (ground / "copy" / "menu.sqlite").is_file()
    workers.keep_out(record)
    assert not (record / "proofs").exists() and workers.kept_tops(ground) == [] == workers.kept_tops(record)


def test_a_part_that_goes_from_one_of_the_two_and_not_from_the_other_is_said_as_both(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch)
    record, ground = ended(y, at)
    (ground / "proofs" / "crumbs").rename(ground / "proofs" / "real")
    (ground / "proofs" / "crumbs").symlink_to(ground / "proofs" / "real", target_is_directory=True)   # on the ground alone, a link on the way
    out = trash(y, "own", "proofs/crumbs/a.bin")
    assert not out["ok"] and out["trashed"] == ["proofs/crumbs/a.bin"] and out["failed"] == [{"path": "proofs/crumbs/a.bin", "why": words.KEPT_LINK}]
    assert out["line"] == words.KEPT_TRASHED.format(n=1, size=words.size(20_000), days="7 days")             # the record's went, and only that is counted
    assert (ground / "proofs" / "real" / "a.bin").is_file() and not (record / "proofs" / "crumbs" / "a.bin").exists() and not (ground / ".trash").exists()


def test_a_part_on_the_workers_disk_alone_is_told_as_in_that_disks_trash_alone_and_the_sweep_takes_it_when_the_line_says(tmp_path, monkeypatch):
    """A part written into a kept folder on the ground after the end's copy is in no record: the ground's own trash is all that holds it
    once it is moved, and the sweep deletes that trash where it stands a day after the worker's end. The answer promises it no more."""
    y, at = bakery(tmp_path, monkeypatch)
    record, ground = ended(y, at)
    put(ground / "proofs" / "late.bin", 800)
    out = trash(y, "own", "proofs/late.bin")
    assert out == {"ok": True, "trashed": ["proofs/late.bin"], "size": "800 bytes", "alone": ["proofs/late.bin"],
                   "line": words.KEPT_ALONE.format(n=1, size="800 bytes") + WHEN}
    assert "state folder's trash" not in out["line"] and "days" not in out["line"] and "with no copy in the worker's record" in out["line"]
    assert "in that disk's own trash and nowhere else, which the sweep empties for good once the worker has been ended 1 day" in out["line"]
    assert not (y.state / "trash").exists() and tree(ground / ".trash") == [f"{retention.day(NOW)}/proofs/late.bin"]
    (proc := tmp_path / "proc" / "self" / "fd").mkdir(parents=True)
    r = retention.run(y.private, y.state, now=NOW + 0.5 * DAY, proc=proc.parents[1])  # ended under a day: the ground's trash stands
    assert "error" not in r and tree(ground / ".trash") == [f"{retention.day(NOW)}/proofs/late.bin"]
    r = retention.run(y.private, y.state, now=NOW + 1.5 * DAY, proc=proc.parents[1])  # over a day: gone where it stood, as the line said
    assert "error" not in r and r["kinds"]["built"][0] == 1 and not (ground / ".trash").exists() and not list(tmp_path.rglob("late.bin"))
    assert tree(record / "proofs") == tree(ground / "proofs") == sorted(n.partition("/")[2] for n in KEPT)


def test_a_kept_folder_no_copy_of_which_is_in_the_record_goes_from_the_ground_alone_and_is_told_so(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch)
    record, ground = ended(y, at)
    shutil.rmtree(record / "proofs")                                                  # as where the end's copy failed, or has not run yet
    was = (y.private / "yerkd.toml").read_text()
    (y.private / "yerkd.toml").write_text(f"{was}\n[retention]\nbuilt = 3\n")          # the days of a ground's trash are the install's own
    out = trash(y, "own", "proofs/loaves", "proofs/sums.txt")
    assert out["ok"] and out["trashed"] == out["alone"] == ["proofs/loaves", "proofs/sums.txt"] and out["size"] == words.size(49_300)
    assert out["line"] == words.KEPT_ALONE.format(n=2, size=words.size(49_300)) + words.KEPT_WHEN.format(built="3 days")
    assert not (y.state / "trash").exists() and not (record / "proofs").exists()
    assert tree(ground / ".trash" / retention.day(NOW)) == ["proofs/loaves/deep/oat.bin", "proofs/loaves/rye.bin", "proofs/sums.txt"]


def test_what_the_record_does_not_let_go_stays_on_the_ground_too(tmp_path, monkeypatch):
    """The ground's own trash is emptied a day after the worker's end: a part whose copy in the record could not move is not sent there."""
    y, at = bakery(tmp_path, monkeypatch)
    record, ground = ended(y, at)
    (record / "proofs" / "crumbs").rename(record / "proofs" / "real")
    (record / "proofs" / "crumbs").symlink_to(record / "proofs" / "real", target_is_directory=True)   # in the record alone, a link on the way
    out = trash(y, "own", "proofs/crumbs/a.bin")
    assert out == {"ok": False, "trashed": [], "size": words.size(0), "failed": [{"path": "proofs/crumbs/a.bin", "why": words.KEPT_LINK}],
                   "line": words.KEPT_NONE}
    assert (ground / "proofs" / "crumbs" / "a.bin").is_file() and (record / "proofs" / "real" / "a.bin").is_file()
    assert not (ground / ".trash").exists() and not (y.state / "trash").exists()


def test_a_config_that_does_not_read_moves_nothing_since_the_days_could_not_be_told(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch)
    record, ground = ended(y, at)
    before = tree(record), tree(ground)
    (y.private / "yerkd.toml").write_text((y.private / "yerkd.toml").read_text() + "\n[retention\n")
    out = trash(y, "own", "proofs/loaves")
    assert out["ok"] is False and out["error"].startswith("nothing was moved: ") and "yerkd.toml" in out["error"] and "trashed" not in out
    assert (tree(record), tree(ground)) == before and not (y.state / "trash").exists() and not (ground / ".trash").exists()


def test_the_sweep_deletes_what_went_to_the_trash_after_the_trashs_days(tmp_path, monkeypatch):
    y, _ = bakery(tmp_path, monkeypatch, disk=False)
    record, _ = ended(y)
    assert trash(y, "own", "proofs/loaves")["ok"]
    (proc := tmp_path / "proc" / "self" / "fd").mkdir(parents=True)
    went = y.state / "trash" / retention.day(NOW)
    r = retention.run(y.private, y.state, now=NOW + 6 * DAY, proc=proc.parents[1])
    assert "error" not in r and (went / "workers" / WID / "proofs" / "loaves" / "rye.bin").is_file()
    r = retention.run(y.private, y.state, now=NOW + 8 * DAY, proc=proc.parents[1])
    assert "error" not in r and r["kinds"]["trash"][0] == 1 and not went.exists() and (record / "proofs" / "sums.txt").is_file()


def test_only_the_room_that_started_a_worker_trashes_its_kept_folders_and_only_once_it_has_ended(tmp_path, monkeypatch):
    y, _ = bakery(tmp_path, monkeypatch, disk=False)
    record, _ = ended(y)
    running, _ = ended(y, wid="cd34ef", finished=False)
    before = tree(y.workers.conf.root)
    assert trash(y, "own2", "proofs/loaves") == {"ok": False, "line": words.KEPT_OWN.format(id=WID)}           # another room of the owner's
    assert trash(y, "fam", "proofs/loaves") == {"ok": False, "line": words.WORKERS_OWNER_ONLY}                 # a room that runs no workers: as its every call
    assert trash(y, "own", "proofs/loaves", wid="cd34ef") == {"ok": False, "line": words.KEPT_RUNNING.format(id="cd34ef")}
    assert trash(y, "own", "proofs/loaves", wid="000000") == {"ok": False, "error": "no worker '000000'"}
    assert trash(y, "own") == {"ok": False, "line": words.KEPT_NO_PATHS}
    (record / "worker.json").write_text(json.dumps({"id": WID, "audience": "somebody-else"}))                  # started when its room answered others
    assert trash(y, "own", "proofs/loaves") == {"ok": False, "line": words.WORKER_HELD.format(id=WID)}         # as its report: nothing of it is named
    assert tree(y.workers.conf.root) == before and not (y.state / "trash").exists()
    assert "trash" in asyncio.run(y.tool_worker("own", {"action": "bake"}))["error"]                           # the actions, named to a wrong one


def test_a_room_with_people_trashes_parts_of_its_own_workers_kept_folder_and_is_told_of_no_other_rooms_worker(tmp_path, monkeypatch):
    y = people(tmp_path, monkeypatch).y
    record, _ = ended(y, room="family-room")
    theirs, _ = ended(y, wid="cd34ef", room="work-room")
    assert trash(y, "family-room", "proofs/loaves", wid="cd34ef") == {"ok": False, "error": "no worker 'cd34ef'"}     # as its stop and its report of one
    assert trash(y, "work-room", "proofs/loaves") == {"ok": False, "line": words.KEPT_OWN.format(id=WID)}
    out = trash(y, "family-room", "proofs/loaves")
    assert out["ok"] and out["trashed"] == ["proofs/loaves"] and not (record / "proofs" / "loaves").exists()
    assert tree(y.state / "trash" / retention.day(NOW) / "workers") == [f"{WID}/proofs/loaves/deep/oat.bin", f"{WID}/proofs/loaves/rye.bin"]
    assert (theirs / "proofs" / "loaves" / "rye.bin").is_file()


def test_nothing_but_a_kept_folder_or_a_part_of_one_goes_and_no_link_is_followed(tmp_path, monkeypatch):
    y, _ = bakery(tmp_path, monkeypatch, disk=False)
    record, _ = ended(y)
    elsewhere = put(tmp_path / "elsewhere" / "menu.txt").parent
    put(record / owngit.GITS / "KEEP", 0)                                             # the record's own git, which Yerk AI marks
    put(record / owngit.GITS / "shop.bundle")
    put(record / ".cache" / "KEEP", 0)
    put(record / ".cache" / "x.bin")
    put(record / "linked" / "x.bin")
    (record / "linked" / "KEEP").symlink_to(record / "proofs" / "KEEP")               # a mark that is a link marks nothing
    (record / "away").symlink_to(elsewhere, target_is_directory=True)                 # a top folder that is a link
    (record / "proofs" / "out").symlink_to(elsewhere, target_is_directory=True)       # a link inside what it kept
    before = tree(record)
    no = ["REPORT.md", "worker.json", "copy", "copy/menu.sqlite", f"{owngit.GITS}/shop.bundle", owngit.GITS, ".cache/x.bin", "linked/x.bin",
          "away/menu.txt", "proofs/../REPORT.md", "../proofs", str(elsewhere / "menu.txt"), str(y.state / "ledger.sqlite"), str(record), "/", ""]
    out = trash(y, "own", *no)
    assert not out["ok"] and out["trashed"] == [] and out["line"] == words.KEPT_NONE and [f["path"] for f in out["failed"]] == no
    for f in out["failed"]:
        assert f["why"] == words.KEPT_NOT_KEPT.format(path=words.line(f["path"], 200), id=WID, kept="proofs"), f
    assert tree(record) == before and not (y.state / "trash").exists()
    out = trash(y, "own", "proofs/out/menu.txt", "proofs/gone.bin", "proofs/sums.txt")       # one call: what can go goes, the rest is said
    assert not out["ok"] and out["trashed"] == ["proofs/sums.txt"] and out["line"] == words.KEPT_TRASHED.format(n=1, size="300 bytes", days="7 days")
    assert out["failed"] == [{"path": "proofs/out/menu.txt", "why": words.KEPT_LINK},
                             {"path": "proofs/gone.bin", "why": words.DELETE_NOT_THERE.format(path="proofs/gone.bin")}]
    assert (elsewhere / "menu.txt").is_file() and (record / "proofs" / "out").is_symlink()
    assert trash(y, "own", "proofs/out")["trashed"] == ["proofs/out"]                 # the link by its own name: moved as a link
    went = y.state / "trash" / retention.day(NOW) / "workers" / WID / "proofs"
    assert (went / "out").is_symlink() and os.readlink(went / "out") == str(elsewhere) and (elsewhere / "menu.txt").is_file()
    assert not os.path.lexists(record / "proofs" / "out")


def test_a_ground_that_is_not_its_workers_own_folder_is_not_touched(tmp_path, monkeypatch):
    y, at = bakery(tmp_path, monkeypatch)
    record, _ = ended(y)
    for name, size in KEPT.items():
        put(at / "ovens" / name, size)
    (record / "worker.json").write_text(json.dumps({"id": WID, "ground": str(at / "ovens")}))     # a record that names another folder as its ground
    assert workers.ground(record) == at / "ovens"
    out = trash(y, "own", "proofs/loaves")
    assert out["ok"] and out["line"] == words.KEPT_TRASHED.format(n=1, size=words.size(49_000), days="7 days")
    assert (at / "ovens" / "proofs" / "loaves" / "rye.bin").is_file() and not (at / "ovens" / ".trash").exists()


@pytest.mark.parametrize("room", ["own", "fam"])
def test_every_room_is_told_the_way_by_the_tool_and_by_the_ability(tmp_path, monkeypatch, room):
    y, _ = bakery(tmp_path, monkeypatch)
    tool = {t.name: t for t in asyncio.run(mcp_server.build(y, y.port, y.hook).list_tools())}["worker"]
    said = " ".join(str(tool.description).split())
    assert ("\"trash\": by `id`, `paths` of your own ended worker's kept folders (a top folder of its own holding a file named KEEP, or a part of "
            "one, as a path inside its folder) moved to the trash, where your shell's `rm` is refused.") in said
    assert list(tool.inputSchema["properties"])[-1] == "paths"
    ab, tab = abilities.manifest()["worker-trash"], tomllib.loads((REPO / "abilities.toml").read_text())
    assert ab["state"] == "built" and "`worker` tool's \"trash\"" in ab["what"] and f"a file named {retention.KEEP}" in ab["what"]
    assert "worker-trash" in tab["menu"]["core"]["abilities"] and gate(y, room, "mcp__yerk__worker", {"action": "trash", "id": WID, "paths": ["proofs"]}).row is None
