"""Checks [workers] scratch, a disk of its own for the work workers throw away: a new worker stands and writes in a folder of its own
there (its ground), while its record, all that a card, a relay, a room or a person reads of it, stays in its folder in the state
folder. Without the setting nothing changes; no worker is stopped by that disk, gone or full; its report and tasks are carried to the
record at each write, each minute, at its end and by its unit's own stop step; no other worker and no room's shell reaches its ground; a
delete there stays there; and the sweep keeps the clocks it has while the disk has room, takes what ended workers left there before
them when it has not, and is started by day for it. A made-up kitchen, its folders under pytest's own; no disk is mounted."""
import asyncio
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_people_workers import go, people
from test_retention import DAY, MIB, NOW, box, files, freed, left, project_dir, put, trashed
from test_trusted_room import layout
from test_worker_problem import CLEAN, LATE, daemon, until
from test_workers import Busy, Record, setup  # noqa: F401
from test_workers_home import _env, _home, _repo, _walled

from yerk_ai import cli, gates, needs, nolink, retention, walls, words, workers
from yerk_ai.accounts import Cooldowns
from yerk_ai.config import REPO, YERKD_WORDS
from yerk_ai.daemon import Yerkd

GONE = "the disk workers work on is not mounted, so this worker works on the root disk"
FULL = "the disk workers work on is nearly full, so this worker works on the root disk"
SHUT = "the disk workers work on takes no new folder, so this worker works on the root disk"
BRIEF = "Count the plates."


def disk(tmp_path, monkeypatch, there=True, free=0.5):
    """A stand-in for the disk: what lies under `at` is on it while `there`, `free` of its 1,000 MiB free, or with `size` (MiB) set what
    the files standing there leave of that; workers' grounds go in `scratch`."""
    d = NS(at=tmp_path / "plates", scratch=tmp_path / "plates" / "yerk", there=there, free=free, size=0)
    d.at.mkdir(exist_ok=True)

    def read(path):
        used = sum(p.lstat().st_size for p in d.at.rglob("*") if p.is_file() and not p.is_symlink()) / MIB
        free = d.size - used if d.size else 1000 * d.free
        return NS(f_frsize=MIB, f_blocks=d.size or 1000, f_bavail=round(free, 3), f_bfree=round(free, 3))
    monkeypatch.setattr(workers, "mount", lambda p: d.at if d.there and Path(p).is_relative_to(d.at) else None, raising=False)
    monkeypatch.setattr(workers.os, "statvfs", read)
    return d


def crew(s, d=None, launcher=None, home="open", per_account=10, conf=None, reach=None):
    """The daemon's workers for one owner's room, `kitchen`: on systemd's own launcher unless one is given, standing on the disk `d`,
    or with none on an install without the setting."""
    state = s.tmp / "state"
    set_ = workers.Settings(root=state / "workers", per_account=per_account, home=home, **({"scratch": d.scratch} if d else {}))
    return workers.Workers(s.ledger, set_, s.accounts, Cooldowns(None), {"kitchen": Busy()}, {"kitchen": s.chan}, {"kitchen": {"model": "m", **(conf or {})}},
                           launcher=launcher, state=state, reach=reach)


def units(monkeypatch, answer=lambda: 0):
    """Each systemd-run command line asked for, in order; none is run, `answer` is its exit."""
    lines = []

    def run(cmd, **kw):
        if cmd[0] != "systemd-run":
            return NS(returncode=0, stdout="", stderr="")
        lines.append(cmd)
        return NS(returncode=answer(), stdout="", stderr="systemd said no")
    monkeypatch.setattr(workers.subprocess, "run", run)
    return lines


def start(w, **more):
    out = asyncio.run(w.start("kitchen", BRIEF, **{"tasks": ["count", "stack"], **more}))
    assert out["ok"], out
    return out, Path(out["staging"])


def props(line):
    """The properties of a unit's command line, in order."""
    return [line[i + 1] for i, x in enumerate(line) if x == "-p"]


def stood(state, scratch, wid="ab12cd", **spec):
    """The record and the ground of a worker a start made on the disk: (record, ground)."""
    record, ground = state / "workers" / wid, scratch / wid
    record.mkdir(parents=True)
    ground.mkdir(parents=True)
    (record / "worker.json").write_text(json.dumps({"id": wid, "room": "kitchen", **spec, "ground": str(ground)}))
    return record, ground


# T1: without the setting, all as it was (the one test here that is green before it too)
def test_an_install_that_does_not_set_it_starts_its_workers_as_it_did_to_the_letter(setup, monkeypatch):  # noqa: F811
    lines = units(monkeypatch)
    w = crew(setup)
    out, d = start(w)
    wid, line = out["id"], lines[0]
    assert line[:9] == ["systemd-run", "--user", "--unit", f"yerk-worker-{wid}", "--collect", "--quiet", "--working-directory", str(d), "--description"]
    assert props(line)[:3] == ["RuntimeMaxSec=3900", f"StandardOutput=append:{d / 'stdout.jsonl'}", f"StandardError=append:{d / 'stderr.log'}"]
    assert props(line)[4:13] == ["KillMode=control-group", "TimeoutStopSec=20", "MemoryMax=4G", "MemorySwapMax=0", "OOMPolicy=continue", "TasksMax=1500", "PrivateUsers=yes",
                                 f"ReadOnlyPaths={d.parents[1]}", f"ReadWritePaths={d}"]
    assert sorted(p.name for p in d.iterdir()) == ["BRIEF.md", "PROMPT.md", "TASKS.md", "mcp.json", "settings.json", "worker.json"]
    prompt, spec = (d / "PROMPT.md").read_text(), json.loads((d / "worker.json").read_text())
    assert prompt.splitlines()[1:6] == [
        f"- Your folder is {d}. Write your files there unless the brief names another place.",
        f"- Keep {d / 'TASKS.md'} as your checklist: one \"- [ ] step\" line per step, ticked \"- [x]\" the moment it is done. The room's card shows these "
        "lines as you tick them.",
        f"- Write your report to {d / 'REPORT.md'}. Its first line is the one-line result; the card shows it.",
        "- Your last message is the deliverable: end with it, no tool call after it.", prompt.splitlines()[5]]
    assert prompt.splitlines()[5].startswith("- You have no room session and no subagents.")
    assert list(spec) == ["id", "room", "account", "model", "effort", "session_id", "claude", "tools", "permission_mode", "prompt", "report", "tasks", "cap",
                          "gate", "audience", "asked", "settings", "mcp_config"]
    assert list(out) == ["ok", "id", "unit", "room", "account", "model", "effort", "staging", "report", "tasks", "cap_minutes", "card"]
    said = re.sub(r"/[^\s\"',:=]*", "", json.dumps([line, spec, out]) + prompt)      # no path: where it all stands is the word of whoever runs this
    assert setup.ledger.problems() == [] and not {"ground", "scratch"} & set(re.findall(r"\w+", said))


def test_an_install_that_does_not_set_it_walls_its_hidden_units_and_its_rooms_as_it_did(tmp_path, monkeypatch):
    home, reach = _home(tmp_path / "unit", monkeypatch)
    state, keys, folder, hidden = _walled(home)
    s = workers.Systemd(state, hidden, workers.MEMORY_MAX, "hidden", reach)
    made = s.sandbox(folder, _env(home, keys))[1::2]
    assert made[:4] == ["PrivateUsers=yes", f"TemporaryFileSystem={home}:ro", f"BindPaths={folder}", f"BindReadOnlyPaths=-{keys / 'claude-two.token'}"]
    assert [r for r, _ in s.walls({"room": "r"}, folder, {})][0] == home and s._roots() == [home]
    _, private, rooms = layout(tmp_path / "rooms", monkeypatch)
    y = Yerkd(private, rooms)
    root = y.workers.conf.root.resolve()
    assert y.worktree_reads() == [f"Read(/{root}/*/wt/**)", f"Read(/{root}/*/*-wt/**)"] and y.worker_reads("example-room") == [f"Read(/{root}/*/**)"]
    for room in ("work-room", "family-room"):
        said = walls.walled(room, y.room_confs, y.private, y.state, y.memory.scope.roots, y.read_dirs, y.accounts)
        assert y.walled(room) == said and "None" not in map(str, said)


def test_an_install_that_does_not_set_it_reads_a_dry_run_as_it_did(tmp_path, capsys):
    priv, state, led = box(tmp_path)
    left(state, led, "aaaaaa", "copy")
    left(state, led, "bbbbbb", days=31.0)
    assert retention.main(priv, state, dry=True, now=NOW) == 0
    said = capsys.readouterr().out
    assert [x.split(":")[0] for x in said.splitlines()] == ["logs", "assembled", "transcripts", "ledger", "jobs", "workers", "pytest", "built", "scratch_workers",
                                                            "scratch", "trash", "scratch_trash", "inbox and KEEP folders"]
    assert "workers: 1 would be moved to the trash" in said and "scratch_workers: 1 would be deleted" in said


# T2: the setting, and where a folder is
def test_the_setting_is_read_and_one_that_is_relative_or_in_or_round_the_state_folder_stops_the_start(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    state = tmp_path / "state"
    (tmp_path / "plates").mkdir()
    (tmp_path / "way").symlink_to(tmp_path / "plates")
    assert workers.settings(state, {}).scratch is None and "scratch" in YERKD_WORDS["workers"]
    for said, read in ((str(tmp_path / "plates" / "yerk"), tmp_path / "plates" / "yerk"), ("~/plates", tmp_path / "home" / "plates"),
                       (str(tmp_path / "way" / "yerk"), tmp_path / "plates" / "yerk"), (str(tmp_path / "state2"), tmp_path / "state2")):
        assert workers.settings(state, {"scratch": said}).scratch == read, said
    (tmp_path / "in").symlink_to(state)
    for bad in ("", "plates/yerk", "./plates", "~nobody-here/plates", True, str(state), str(state / "workers"), str(tmp_path / "in" / "x"), str(tmp_path), "/"):
        with pytest.raises(SystemExit, match=r"^yerkd.toml: \[workers\] scratch must be an absolute folder outside the state folder and not around it, not "):
            workers.settings(state, {"scratch": bad})
    _, private, rooms = layout(tmp_path / "rooms", monkeypatch)
    with open(private / "yerkd.toml", "a") as f:
        f.write(f'[workers]\nscratch = "{tmp_path}/plates/yerk"\n')
    y = Yerkd(private, rooms)
    assert y.workers.conf.scratch == y.workers.launcher.scratch == tmp_path / "plates" / "yerk"


def test_a_folder_is_on_the_nearest_mount_above_it_and_on_none_where_a_write_lands_on_the_homes_disk(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "data" / "home"))
    at = {Path("/"), tmp_path / "plates", tmp_path / "plates" / "cups", tmp_path / "data"}
    monkeypatch.setattr(workers.os.path, "ismount", lambda p: Path(p) in at)
    assert workers.mount(tmp_path / "plates" / "yerk" / "ab12cd") == workers.mount(tmp_path / "plates") == tmp_path / "plates"
    assert workers.mount(tmp_path / "plates" / "cups" / "x") == tmp_path / "plates" / "cups"
    for root in (tmp_path / "elsewhere", tmp_path / "data" / "yerk", tmp_path / "data" / "home" / "x", Path("/")):   # the root's, or the home's own disk
        assert workers.mount(root) is None, root


def test_no_new_worker_stands_on_a_disk_that_is_not_mounted_or_under_15_percent_free(tmp_path, monkeypatch):
    d = disk(tmp_path, monkeypatch)
    for free, why in ((0.9, ""), (0.15, ""), (0.149, "the disk workers work on is nearly full"), (0.0, "the disk workers work on is nearly full")):
        d.free = free
        assert workers.barred(d.scratch) == why, free
    d.there = False
    assert workers.barred(d.scratch) == "the disk workers work on is not mounted"
    d.there = True

    def went(path):                                                                # between the look at the mount and the look at its blocks
        raise OSError(2, "No such file or directory")
    monkeypatch.setattr(workers.os, "statvfs", went)
    assert workers.barred(d.scratch) == "the disk workers work on is not mounted"


# T3: a start with it
def test_a_worker_stands_on_the_disk_and_its_record_stays_in_the_state_folder(setup, tmp_path, monkeypatch):  # noqa: F811
    d, lines = disk(tmp_path, monkeypatch), units(monkeypatch)
    hands = {"mcp": {"hands": {"command": "/opt/hands"}}, "allow": ["mcp__hands"], "worker_addons": ["hands"]}
    out, record = start(crew(setup, d, conf=hands))
    ground, line, spec = d.scratch / out["id"], lines[0], json.loads((record / "worker.json").read_text())
    assert record == tmp_path / "state" / "workers" / out["id"] and out["ground"] == spec["ground"] == str(ground)
    assert [stat.S_IMODE(p.stat().st_mode) for p in (d.scratch, ground)] == [0o700, 0o700]
    assert line[line.index("--working-directory") + 1] == str(ground) and props(line).count(f"AssertPathIsMountPoint={d.at}") == 1
    assert line[-2:] == ["run", str(record / "worker.json")] and f"StandardOutput=append:{record / 'stdout.jsonl'}" in props(line)
    assert f"post {record}" in next(p for p in props(line) if p.startswith("ExecStopPost="))
    assert sorted(p.name for p in ground.iterdir()) == ["BRIEF.md", "TASKS.md"]                      # no gate file, no stream
    assert (ground / "TASKS.md").read_text() == (record / "TASKS.md").read_text() == "- [ ] count\n- [ ] stack\n"
    assert (ground / "BRIEF.md").read_text() == (record / "BRIEF.md").read_text() == BRIEF
    assert sorted(p.name for p in record.iterdir()) == ["BRIEF.md", "PROMPT.md", "TASKS.md", "ground", "mcp.json", "settings.json", "worker.json"]
    assert (record / "ground").is_symlink() and (record / "ground").resolve() == ground
    prompt = (record / "PROMPT.md").read_text()
    assert prompt.count(str(ground)) == 3 and prompt.splitlines()[1:5] == [
        f"- Your folder is {ground}. Write your files there unless the brief names another place.",
        f"- Keep {ground / 'TASKS.md'} as your checklist: one \"- [ ] step\" line per step, ticked \"- [x]\" the moment it is done. The room's card shows these "
        "lines as you tick them.",
        f"- Write your report to {ground / 'REPORT.md'}. Its first line is the one-line result; the card shows it.",
        "- Your folder is on a disk for work that is thrown away: what must outlive it goes in the report, or in a folder inside it that holds a "
        "file named KEEP (one at your folder's own top keeps nothing). "
        "If a write there says \"No space left on device\", empty a big file of yours with `truncate -s 0 FILE` (a deleted one keeps its space for a day), or "
        f"write the report to {record / 'REPORT.md'} and end."]
    row = setup.ledger.worker_get(out["id"])
    for said in (row, spec, out):
        assert (said["report"], said["tasks"]) == (str(record / "REPORT.md"), str(record / "TASKS.md"))
    assert row["staging"] == str(record) and row["brief"] == str(record / "BRIEF.md")
    served = json.loads((record / "mcp.json").read_text())["mcpServers"]
    assert served["yerk"]["env"]["YERK_WORK_DIR"] == str(record) and served["hands"]["env"]["YERK_WORK_DIR"] == str(ground)   # its add-ons work where it does
    assert str(ground) not in (record / "settings.json").read_text()                                 # its hooks read its record


# T4: no worker is stopped by this disk
def as_said(out, line, record):
    """A start's command line, prompt and worker.json, its own id and its session's taken out."""
    texts = [json.dumps(line), (record / "PROMPT.md").read_text(), (record / "worker.json").read_text()]
    sid = json.loads(texts[2])["session_id"]
    return [t.replace(out["id"], "ID").replace(sid, "SESSION") for t in texts]


@pytest.mark.parametrize("how", ["gone", "full", "shut"])
def test_a_worker_starts_on_the_root_as_without_the_setting_when_the_disk_is_gone_full_or_takes_no_folder(setup, tmp_path, monkeypatch, how):  # noqa: F811
    d, lines = disk(tmp_path, monkeypatch, there=how != "gone", free=0.1 if how == "full" else 0.5), units(monkeypatch)
    hands = {"mcp": {"hands": {"command": "/opt/hands"}}, "allow": ["mcp__hands"], "worker_addons": ["hands"]}
    if how == "shut":                                                                # it is mounted and has room, and yet a folder cannot be made there
        d.scratch.write_text("a file where the folder would be")
    was = as_said(*(lambda o: (o[0], lines[-1], o[1]))(start(crew(setup, conf=hands))))
    out, record = start(crew(setup, d, conf=hands), addons=["hands"])
    now = as_said(out, lines[-1], record)
    now[2] = now[2].replace('"addons": [\n   "hands"\n  ]', '"addons": []')         # what this start asked for by name
    assert now == was and "ground" not in out and not os.path.lexists(record / "ground")
    assert json.loads((record / "mcp.json").read_text())["mcpServers"]["hands"]["env"]["YERK_WORK_DIR"] == str(record)
    assert (record / "problems.jsonl").read_text().count("\n") == 1 and not d.scratch.is_dir()
    [r] = setup.ledger.problems(worker=out["id"])                                     # read as its row went in, not at its end
    assert (r["kind"], r["what"]) == ("other", {"gone": GONE, "full": FULL, "shut": SHUT}[how])


def test_a_hidden_worker_on_the_root_still_sees_nothing_of_a_disk_that_is_full(setup, tmp_path, monkeypatch):  # noqa: F811
    d, lines = disk(tmp_path, monkeypatch, free=0.1), units(monkeypatch)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    start(crew(setup, home="hidden"))
    start(crew(setup, d, home="hidden"))
    d.there = False
    start(crew(setup, d, home="hidden"))
    plain, full, gone = ([p for p in props(line) if p.startswith("TemporaryFileSystem=")] for line in lines)
    assert [p for p in full if p not in plain] == [f"TemporaryFileSystem={d.at}:ro"] and gone == plain
    assert not any(str(d.at) in p for p in props(lines[1]) if not p.startswith("TemporaryFileSystem="))


@pytest.mark.parametrize("why", [GONE, FULL])
def test_why_a_worker_works_on_the_root_is_one_post_counted_for_two_such_workers(tmp_path, monkeypatch, why):
    d = daemon(tmp_path, monkeypatch)
    plates = disk(tmp_path, monkeypatch, there=why == FULL, free=0.1)
    d.w.conf.scratch = plates.scratch

    async def two():
        d.w.begin(asyncio.get_running_loop())
        a, b = [await d.w.start("den", BRIEF) for _ in range(2)]
        await until(lambda: d.chan.edits)
        return a["id"], b["id"]
    a, b = asyncio.run(two())
    assert d.chan.notified == [("machine", f"{words.WORKING} A worker of den reported a problem (other): {why}. Worker {a}; its report will say more.")]
    assert len(d.chan.edits) == 1 and "\n2 times since " in d.chan.edits[0][2]
    assert [(r["worker"], r["kind"], r["what"]) for r in d.ledger.problems()] == [(a, "other", why), (b, "other", why)]


def test_a_worker_whose_disk_went_while_it_waited_in_line_did_not_start_and_its_card_says_why(setup, tmp_path, monkeypatch):  # noqa: F811
    d, lines = disk(tmp_path, monkeypatch), units(monkeypatch)
    w = crew(setup, d, per_account=1)
    w.week = None

    async def line():
        first, second = await w.start("kitchen", BRIEF, account="one"), await w.start("kitchen", BRIEF, account="one", stay=True)
        assert second["waiting"] and len(lines) == 1 and Path(second["ground"]).is_dir()
        d.there = False
        (Path(first["staging"]) / "exit.json").write_text(json.dumps(CLEAN))
        await w.complete(first["id"])
        return second["id"]
    wid = asyncio.run(line())
    row = setup.ledger.worker_get(wid)
    assert (row["exit"], row["exit_detail"]) == ("did not start", "the disk workers work on is not mounted") and len(lines) == 1    # systemd never asked
    text = next(t for k, t, _, _ in setup.chan.settled if k == f"worker:{wid}")
    assert text.splitlines()[:2] == [f"{words.NOT_DONE} worker did not start", "the disk workers work on is not mounted"]
    assert all(words.width(x) <= words.PHONE for x in text.splitlines())


def test_a_unit_whose_disk_went_as_it_started_says_so_and_any_other_failed_start_says_what_systemd_said(setup, tmp_path, monkeypatch):  # noqa: F811
    d = disk(tmp_path, monkeypatch)

    def went():
        d.there = False
        return 1
    units(monkeypatch, went)
    out = asyncio.run(crew(setup, d).start("kitchen", BRIEF))
    assert out["error"] == "the unit did not start: the disk workers work on is not mounted"
    d.there = True
    units(monkeypatch, lambda: 1)
    out = asyncio.run(crew(setup, d).start("kitchen", BRIEF))
    assert out["error"] == "the unit did not start: systemd-run exited 1: systemd said no"
    asked = []                                                                       # a deploy's check waits for its unit, and there one that did not
    workers.checked(["true"], tmp_path, tmp_path, tmp_path / "private", tmp_path / "state",    # start for an assertion ends 0: it never has one
                    run=lambda cmd, **kw: asked.append(cmd) or NS(returncode=0, stdout="", stderr=""))
    assert len(asked) == 1 and "--wait" in asked[0] and "AssertPath" not in " ".join(asked[0])


@pytest.mark.parametrize("how", ["there", "gone", "full", "shut"])
def test_a_room_with_peoples_worker_stands_on_the_disk_and_with_it_gone_full_or_shut_on_the_root_which_is_said_as_an_owners_is(tmp_path, monkeypatch, how):
    p = people(tmp_path, monkeypatch)
    d = disk(tmp_path, monkeypatch, there=how != "gone", free=0.1 if how == "full" else 0.5)
    if how == "shut":
        d.scratch.write_text("a file where the folder would be")
    p.y.workers.conf.scratch = p.units.scratch = d.scratch
    conf, hands = p.y.room_confs["family-room"], {"hands": {"command": "/opt/hands"}}
    p.y.room_confs["family-room"] = {**conf, "allow": [*conf.get("allow", []), "mcp__hands"], "mcp": hands, "worker_addons": ["hands"]}
    out, owners = go(p.y.tool_worker("family-room", {"action": "start", "brief": BRIEF, "tasks": ["count"]}), p.y.tool_worker("work-room", {"action": "start", "brief": BRIEF}))
    record, there, why = Path(out["staging"]), how == "there", {"gone": GONE, "full": FULL, "shut": SHUT}.get(how)
    assert out["ok"] and owners["ok"] and record.parent == p.state / "workers" and p.units.calls[0]["cwd"] == record
    stands = Path(out.get("ground", record))
    assert (stands == d.scratch / out["id"]) == ("ground" in out) == ("ground" in owners) == there == (d.scratch / out["id"]).is_dir()
    assert json.loads((record / "worker.json").read_text()).get("ground", str(record)) == str(stands)
    assert (str(d.at) in (record / "PROMPT.md").read_text()) == there and f"- Your folder is {stands}." in (record / "PROMPT.md").read_text()
    table = json.loads((record / "addons.json").read_text())["servers"]["hands"]
    assert table["env"]["YERK_WORK_DIR"] == str(stands / "work") and stat.S_IMODE((stands / "work").stat().st_mode) == 0o700     # its add-ons work where it does
    said = p.y.ledger.problems()                                                      # the daemon's own words, none of the worker's: one problem, counted twice
    assert [(r["worker"], r["kind"], r["what"]) for r in said] == ([] if there else [(out["id"], "other", why), (owners["id"], "other", why)])
    assert len({r["first"] for r in said}) == (0 if there else 1) and (record / "problems.jsonl").exists() != there


# T5: its report and its tasks reach its record
def later(*files):
    """Once this returns, a file changed from here on has a later time than each of these (the file system's clock ticks coarsely)."""
    probe, last = files[0].parent / ".tick", max((p.lstat().st_ctime_ns for p in files if os.path.lexists(p)), default=0)
    while True:
        probe.write_text("")
        if probe.lstat().st_ctime_ns > last:
            return probe.unlink()


def swap(path, text):
    """`text` written over the file as `sed -i` does: a new file renamed onto its name."""
    (new := path.with_name(".new")).write_text(text)
    os.replace(new, path)


def test_a_report_is_copied_to_the_record_when_it_is_there_not_empty_another_and_changed_later(tmp_path):
    record, ground = stood(tmp_path / "state", tmp_path / "plates")
    mine, said = ground / "REPORT.md", record / "REPORT.md"

    def carried(want):
        workers.carry(record)
        assert (said.read_text() if said.exists() else None) == want
        later(mine, said)
    carried(None)                                                                    # no report yet
    mine.write_text("one")
    carried("one")
    mine.write_text("")                                                              # emptied by a write that found no space
    carried("one")
    mine.write_text("two")
    carried("two")
    (ground / "older").write_text("three")
    later(ground / "older")
    mine.write_text("between")
    carried("between")
    os.replace(ground / "older", mine)                                               # written before that one, put at its name after it
    carried("three")
    said.write_text("last words, the disk full")                                     # the record written after the ground
    carried("last words, the disk full")
    mine.unlink()
    mine.symlink_to("/etc/hostname")                                                 # a link the worker planted there
    carried("last words, the disk full")
    mine.unlink()
    os.mkfifo(mine)
    carried("last words, the disk full")
    mine.unlink()
    mine.write_text("forty")
    later(mine)
    said.write_text("")                                                              # a record a power cut left empty, later as it is
    carried("forty")
    assert not (record / "TASKS.md").exists()
    (ground / "TASKS.md").write_text("- [x] count\n")                                # its other living file, by the same rule
    workers.carry(record)
    assert (record / "TASKS.md").read_text() == "- [x] count\n" and sorted(p.name for p in record.iterdir()) == ["REPORT.md", "TASKS.md", "worker.json"]


def test_a_link_at_the_records_name_is_replaced_and_a_worker_with_no_ground_is_left_as_it_is(tmp_path):
    record, ground = stood(tmp_path / "state", tmp_path / "plates")
    (elsewhere := tmp_path / "elsewhere.md").write_text("somebody's own")
    (record / "REPORT.md").symlink_to(elsewhere)
    (ground / "REPORT.md").write_text("counted")
    workers.carry(record)
    assert not (record / "REPORT.md").is_symlink() and (record / "REPORT.md").read_text() == "counted" and elsewhere.read_text() == "somebody's own"
    (record / "worker.json").write_text(json.dumps({"id": "ab12cd"}))
    (ground / "REPORT.md").write_text("counted again")
    assert workers.ground(record) == record and workers.carry(record) is None and (record / "REPORT.md").read_text() == "counted"
    for odd in ("plates", 7, None, ["x"]):                                            # no whole path: its record is where it stands
        (record / "worker.json").write_text(json.dumps({"ground": odd}))
        assert workers.ground(record) == record, odd


def test_a_line_written_while_the_copy_before_it_is_made_is_copied_too(tmp_path, monkeypatch):
    """The copy is made after the line, so by the two times alone the record would be the later one, and the line, a worker's last,
    would never reach it: what this carry wrote itself never wins over the ground."""
    record, ground = stood(tmp_path / "state", tmp_path / "plates")
    (ground / "REPORT.md").write_text("one\n")
    real, more = nolink.Folder.write, ["two\n", "three\n"]

    def write(self, name, data):
        if more:
            with open(ground / name, "a") as f:
                f.write(more.pop(0))
            later(ground / name)
        return real(self, name, data)
    monkeypatch.setattr(nolink.Folder, "write", write)
    workers.carry(record)
    assert (record / "REPORT.md").read_text() == "one\ntwo\nthree\n"
    assert (ground / "REPORT.md").lstat().st_ctime_ns < (record / "REPORT.md").lstat().st_ctime_ns
    more += ["x\n"] * 10**6                                                           # a worker that writes without end holds nobody for ever
    workers.carry(record)
    assert (record / "REPORT.md").read_text().startswith("one\ntwo\nthree\n")


def cards(s, wid):
    return [t for k, t, _ in s.chan.cards if k == f"worker:{wid}"]


def test_a_tick_and_a_report_reach_the_record_and_the_card_as_they_are_written_there(setup, tmp_path, monkeypatch):  # noqa: F811
    d = disk(tmp_path, monkeypatch)

    async def go():
        w = crew(setup, d, launcher=Record(tmp_path / "state"))
        w.begin(asyncio.get_running_loop())
        out = await w.start("kitchen", BRIEF, tasks=["count", "stack"])
        ground, record = Path(out["ground"]), Path(out["staging"])
        assert set(w.watch.dirs.values()) == {ground, record}
        swap(ground / "TASKS.md", "- [x] count\n- [ ] stack\n")
        await until(lambda: "1 of 2 done" in cards(setup, out["id"])[-1])
        with open(ground / "REPORT.md", "a") as f:
            f.write("Forty plates.\n")
        await until(lambda: (record / "REPORT.md").exists())
        assert (record / "TASKS.md").read_text() == "- [x] count\n- [ ] stack\n" and (record / "REPORT.md").read_text() == "Forty plates.\n"
        (record / "exit.json").write_text(json.dumps(CLEAN))
        await until(lambda: setup.ledger.worker_get(out["id"])["finished"])
        assert w.watch.dirs == {} and w.carries == {}
        return setup.ledger.worker_get(out["id"])
    row = asyncio.run(go())
    assert (row["exit"], row["result"]) == ("done", "Forty plates.")


def test_one_copy_of_a_workers_files_runs_at_a_time_and_one_waits_at_most(setup, tmp_path, monkeypatch):  # noqa: F811
    d, held, runs, most = disk(tmp_path, monkeypatch), threading.Event(), [], []

    def carry(folder):
        runs.append(folder)
        most.append(len(runs) - len(done))
        assert held.wait(20)
        done.append(folder)
    done = []
    monkeypatch.setattr(workers, "carry", carry)

    async def go():
        w = crew(setup, d, launcher=Record(tmp_path / "state"))
        out = await w.start("kitchen", BRIEF)
        ground = Path(out["ground"])
        for _ in range(3):
            w._changed(ground, "TASKS.md")
        await until(lambda: runs)
        for name in ("TASKS.md", "REPORT.md") * 20:                                  # a worker that writes on while its disk is slow
            w._changed(ground, name)
        await asyncio.sleep(0)
        held.set()
        await until(lambda: len(done) == 2 and len(w.tasks) == 0)
    asyncio.run(go())
    assert len(runs) == 2 and max(most) == 1


def test_with_no_watch_the_minutes_pass_brings_its_files_and_a_copy_that_fails_is_one_line_and_no_cards_end(setup, tmp_path, monkeypatch, caplog):  # noqa: F811
    d = disk(tmp_path, monkeypatch)

    async def go():
        w = crew(setup, d, launcher=Record(tmp_path / "state"))
        out = await w.start("kitchen", BRIEF, tasks=["count"])
        (Path(out["ground"]) / "REPORT.md").write_text("Forty plates.\n")
        swap(Path(out["ground"]) / "TASKS.md", "- [x] count\n")
        await w.reconcile()
        assert "1 of 1 done" in cards(setup, out["id"])[-1] and (Path(out["staging"]) / "REPORT.md").read_text() == "Forty plates.\n"

        def fails(folder):
            raise OSError(28, "No space left on device")
        monkeypatch.setattr(workers, "carry", fails)
        n = len(cards(setup, out["id"]))
        await w.reconcile()
        await w.reconcile()
        assert len(cards(setup, out["id"])) == n + 2                                  # its card goes on
        await w.complete(out["id"], lost=True)
        return out["id"]
    wid = asyncio.run(go())
    assert setup.ledger.worker_get(wid)["exit"] == "lost"
    assert [r.getMessage() for r in caplog.records if "not copied" in r.getMessage()] == [
        f"worker {wid}: its report and its tasks were not copied from its ground (OSError: [Errno 28] No space left on device)"]


def test_a_card_is_not_shown_running_again_when_its_worker_ends_while_its_files_are_copied(setup, tmp_path, monkeypatch):  # noqa: F811
    d, real = disk(tmp_path, monkeypatch), workers.carry

    async def go():
        w = crew(setup, d, launcher=Record(tmp_path / "state"))
        out, loop = await w.start("kitchen", BRIEF), asyncio.get_running_loop()

        def carry(folder):
            monkeypatch.setattr(workers, "carry", real)
            asyncio.run_coroutine_threadsafe(ends(), loop).result(20)

        async def ends():
            w.live.pop(out["id"])                                                     # as its end takes it out of the live ones
        monkeypatch.setattr(workers, "carry", carry)
        n = len(cards(setup, out["id"]))
        await w.reconcile()
        assert len(cards(setup, out["id"])) == n
    asyncio.run(go())


def test_a_lost_worker_is_settled_once_from_what_its_ground_holds(setup, tmp_path, monkeypatch):  # noqa: F811
    d, told = disk(tmp_path, monkeypatch), []

    async def hook(row, end):
        told.append((row["id"], end["exit"], end["result"], end["has_report"]))
        return True

    async def go():
        w = crew(setup, d, launcher=Record(tmp_path / "state"))
        w.hooks[:] = [hook]
        out = await w.start("kitchen", BRIEF, tasks=["count"])
        (Path(out["ground"]) / "REPORT.md").write_text("Forty plates.\n")             # only there: the power went before any copy
        await asyncio.gather(*(w.complete(out["id"], lost=True) for _ in range(3)))
        return out
    out = asyncio.run(go())
    assert told == [(out["id"], "lost", "Forty plates.", True)] and (Path(out["staging"]) / "REPORT.md").read_text() == "Forty plates.\n"
    assert workers.report(setup.ledger, out["id"])["text"] == "Forty plates.\n"


def test_the_units_stop_step_copies_the_last_words_before_it_writes_the_exit_and_writes_it_whatever_the_copy_meets(tmp_path, monkeypatch, capsys):
    record, ground = stood(tmp_path / "state", tmp_path / "plates")
    (ground / "REPORT.md").write_text("Forty plates.\n")
    seen, real = [], workers.carry
    monkeypatch.setattr(workers, "carry", lambda folder: seen.append((record / "exit.json").exists()) or real(folder))
    monkeypatch.setenv("SERVICE_RESULT", "timeout")
    assert workers.post(record) == 0 and seen == [False]
    assert (record / "REPORT.md").read_text() == "Forty plates.\n" and json.loads((record / "exit.json").read_text())["result"] == "timeout"

    def fails(folder):
        raise OSError(5, "Input/output error")
    monkeypatch.setattr(workers, "carry", fails)
    (record / "exit.json").unlink()
    assert workers.post(record) == 0 and json.loads((record / "exit.json").read_text())["result"] == "timeout"
    assert "not copied from its ground (OSError: [Errno 5] Input/output error)" in capsys.readouterr().err


# T6: what a worker makes in its ground ends nothing and files nothing
def test_an_exit_record_and_a_problems_file_a_worker_makes_in_its_ground_say_nothing(setup, tmp_path, monkeypatch):  # noqa: F811
    d = disk(tmp_path, monkeypatch)

    async def go():
        w = crew(setup, d, launcher=Record(tmp_path / "state"))
        w.begin(asyncio.get_running_loop())
        out = await w.start("kitchen", BRIEF, tasks=["count"])
        ground, record = Path(out["ground"]), Path(out["staging"])
        (ground / "exit.json").write_text(json.dumps(LATE))
        (ground / "problems.jsonl").write_text(json.dumps({"at": 0, "kind": "tool", "what": "the stove is cold"}) + "\n")
        (ground / "REPORT.md").write_text("Forty plates.\n")                          # written last, so once it is there the two were seen
        await until(lambda: (record / "REPORT.md").exists())
        await w.reconcile()
        assert list(w.live) == [out["id"]] and not (record / "exit.json").exists()
        return setup.ledger.worker_get(out["id"])
    row = asyncio.run(go())
    assert row["finished"] is None and setup.ledger.problems() == [] and setup.chan.settled == []


# T7: a re-attach
def test_a_worker_whose_ground_is_gone_keeps_none_after_it_from_its_re_attach(setup, tmp_path, monkeypatch, caplog):  # noqa: F811
    d, record_ = disk(tmp_path, monkeypatch), Record(tmp_path / "state")

    async def before():
        return [await crew(setup, d, launcher=record_).start("kitchen", BRIEF, tasks=["count"]) for _ in range(2)]
    a, b = asyncio.run(before())
    shutil.rmtree(a["ground"])
    swap(Path(b["ground"]) / "TASKS.md", "- [x] count\n")                             # ticked while no daemon ran
    record_.running = lambda: {a["unit"], b["unit"]}
    setup.chan.cards.clear()

    async def after():
        w = crew(setup, None, launcher=record_)                                       # and the setting taken out since
        w.begin(asyncio.get_running_loop())
        await w.reattach()
        assert set(w.live) == {a["id"], b["id"]} and Path(b["ground"]) in w.watch.dirs.values()
        assert "0 of 1 done" in cards(setup, a["id"])[0] and "1 of 1 done" in cards(setup, b["id"])[0]      # in its card from the first
        (Path(b["ground"]) / "REPORT.md").write_text("Forty plates.\n")
        await until(lambda: (Path(b["staging"]) / "REPORT.md").exists())
    asyncio.run(after())
    assert [r.getMessage().split(" (")[0] for r in caplog.records if "not watched" in r.getMessage()] == [
        f"worker {a['id']}: its folder on the workers' disk is not watched"]


# T8: KEEP
def test_a_folder_with_keep_is_in_the_record_after_the_end_and_nothing_else_of_the_ground_is(setup, tmp_path, monkeypatch, caplog):  # noqa: F811
    d = disk(tmp_path, monkeypatch)

    async def go():
        w = crew(setup, d, launcher=Record(tmp_path / "state"))
        out = await w.start("kitchen", BRIEF)
        ground, record = Path(out["ground"]), Path(out["staging"])
        for name in ("cups", "bowls", "pans", "there", "ground"):
            put(ground / name / "deep" / "count.txt", name)
        for name in ("cups", "there", "ground"):
            (ground / name / "KEEP").write_text("")
        (ground / "bowls" / "KEEP").symlink_to(ground / "cups" / "KEEP")              # no file of its own
        (ground / "way").symlink_to(ground / "cups")                                  # a link to one that is kept
        (ground / "cups" / "door").symlink_to("/etc")
        os.mkfifo(ground / "cups" / "deep" / "pipe")
        monkeypatch.chdir(ground / "cups")                                            # a socket's name holds 108 bytes at most
        with socket.socket(socket.AF_UNIX) as s:
            s.bind("plug")
        (ground / "cups" / "deep").chmod(0o500)
        put(record / "there" / "mine.txt", "the record's own")                        # one of that name there already
        (record / "exit.json").write_text(json.dumps(CLEAN))
        await w.complete(out["id"])
        return ground, record
    ground, record = asyncio.run(go())
    (ground / "cups" / "deep").chmod(0o700)
    assert sorted(p.name for p in record.iterdir() if p.is_dir()) == ["cups", "ground", "there"]
    assert sorted(str(p.relative_to(record / "cups")) for p in (record / "cups").rglob("*")) == ["KEEP", "deep", "deep/count.txt", "door"]
    assert os.readlink(record / "cups" / "door") == "/etc" and stat.S_IMODE((record / "cups" / "deep").stat().st_mode) == 0o500
    assert [p.name for p in (record / "there").iterdir()] == ["mine.txt"]
    assert not (record / "ground").is_symlink() and (record / "ground" / "deep" / "count.txt").read_text() == "ground"     # one named as the record's own link
    assert not [r for r in caplog.records if "it keeps" in r.getMessage()] and not list(record.glob(".keep-*"))


def test_a_folder_that_will_not_be_copied_keeps_no_other_from_the_record_and_is_one_log_line(setup, tmp_path, monkeypatch, caplog):  # noqa: F811
    d = disk(tmp_path, monkeypatch)

    async def go():
        w = crew(setup, d, launcher=Record(tmp_path / "state"))
        out = await w.start("kitchen", BRIEF)
        ground, record = Path(out["ground"]), Path(out["staging"])
        for name in ("a", "b"):
            put(ground / name / "in" / "count.txt", name)
            (ground / name / "KEEP").write_text("")
        (ground / "a" / "in" / "count.txt").chmod(0)                                  # it cannot be read
        await w.complete(out["id"], lost=True)
        return out["id"], record
    wid, record = asyncio.run(go())
    assert sorted(p.name for p in record.iterdir() if p.is_dir() and not p.is_symlink()) == ["b"] and not list(record.glob(".keep-*"))
    assert [r.getMessage().split(" (")[0] for r in caplog.records if "it keeps" in r.getMessage()] == [
        f"worker {wid}: a folder it keeps was not copied from its ground"]


# T9: the walls of a worker's unit
def test_a_worker_writes_its_own_ground_alone_and_a_hidden_one_reads_no_other_but_its_needs(tmp_path, monkeypatch):
    home, reach = _home(tmp_path, monkeypatch)
    state, keys, folder, hidden = _walled(home)
    d, env = disk(tmp_path, monkeypatch), _env(home, keys)
    ground = d.scratch / folder.name
    ground.mkdir(parents=True)
    _, kin = stood(state, d.scratch, "b11111")
    stood(state, d.scratch, "d33333")                                                # another room's
    (state / "workers" / "c22222").mkdir()                                            # the need's too, from before the setting: its record alone
    (state / "needs.json").write_text(json.dumps([{"day": "2026-11-24", "n": 7, "workers": ["b11111", "c22222", folder.name]}]))

    def of_disk(kind, spec, scratch=d.scratch):
        (folder / "worker.json").write_text(json.dumps({"room": "r", **spec}))
        return [p for p in workers.Systemd(state, hidden, workers.MEMORY_MAX, kind, reach, None, scratch).sandbox(folder, env)[1::2] if str(d.at) in p]
    mine, need = {"ground": str(ground)}, {"need": {"day": "2026-11-24", "n": 7, "role": "read"}}
    shut, own = f"TemporaryFileSystem={d.at}:ro", f"BindPaths={ground}"
    for scratch in (d.scratch, None):                                                 # and with the setting taken out while it waited in line
        assert of_disk("open", mine, scratch) == [f"ReadOnlyPaths={d.scratch}", f"ReadWritePaths={ground}"]
        assert of_disk("hidden", mine, scratch) == [shut, own]
        assert of_disk("hidden", {**mine, **need}, scratch) == [shut, own, f"BindReadOnlyPaths={kin}"]
    assert of_disk("open", {}) == [] and of_disk("hidden", {}) == [shut]               # one that works on the root: a hidden one sees none of the disk
    d.there = False
    assert of_disk("hidden", {}) == []
    s = workers.Systemd(state, hidden, workers.MEMORY_MAX, "hidden", reach, None, d.scratch)
    d.there = True
    paths = [str(ground / "notes.md"), str(d.scratch / "d33333" / "REPORT.md"), str(kin / "REPORT.md"), str(d.at)]
    assert s.unseen("r", "", "", paths, mine, folder) == [paths[1], paths[2], paths[3]] and s.unseen("r", "", "", paths, {**mine, **need}, folder) == [
        paths[1], paths[3]]
    d.at = home / "plates"                                                            # a disk mounted in the home goes with the home
    (at := d.at / "yerk" / folder.name).mkdir(parents=True)
    assert of_disk("hidden", {"ground": str(at)}, d.at / "yerk") == [f"BindPaths={at}"]


def test_a_brief_that_names_its_own_ground_is_not_told_that_its_unit_hides_it_and_one_that_names_anothers_is(setup, tmp_path, monkeypatch):  # noqa: F811
    d = disk(tmp_path, monkeypatch)
    units(monkeypatch)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    real, ids = workers.uuid.uuid4, [NS(hex="ab12cd" + "0" * 26)]
    monkeypatch.setattr(workers.uuid, "uuid4", lambda: ids.pop() if ids else real())
    out = asyncio.run(crew(setup, d, home="hidden").start("kitchen", f"Read {d.scratch}/ab12cd/notes.md and {d.scratch}/ffffff/notes.md."))
    assert out["ok"] and out["id"] == "ab12cd" and out["unseen"] == [f"{d.scratch}/ffffff/notes.md"], out


def test_a_people_rooms_unit_gets_its_own_ground_of_the_disk_back_and_no_other(tmp_path, monkeypatch):
    p, d = people(tmp_path, monkeypatch), disk(tmp_path, monkeypatch)
    p.y.workers.conf.scratch = p.units.scratch = d.scratch
    stood(p.state, d.scratch, "b11111", room="family-room", people=True)                                 # its own room's, and yet not its
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": f"Read {d.scratch}/b11111/REPORT.md."}))
    made = p.units.sandbox(Path(out["staging"]), p.units.calls[0]["env"])[1::2]
    assert [x for x in made if str(d.at) in x] == [f"TemporaryFileSystem={d.at}:ro", f"BindPaths={d.scratch / out['id']}"]
    assert out["unseen"] == [f"{d.scratch}/b11111/REPORT.md"]


# T10: the rooms' shells
def test_no_trusted_rooms_shell_reads_or_writes_the_disk_mounted_or_not(tmp_path, monkeypatch):
    _, private, state = layout(tmp_path, monkeypatch)
    d, conf = disk(tmp_path, monkeypatch), (private / "yerkd.toml").read_text()
    (private / "yerkd.toml").write_text(f'{conf}[workers]\nscratch = "{d.scratch}"\n')
    (private / "rooms.toml").write_text((private / "rooms.toml").read_text().replace("[rooms.work-room]\n", '[rooms.work-room]\nshell = "trusted"\n', 1))
    y = Yerkd(private, state)
    (state / "workers").mkdir()
    for there, shut in ((True, d.at), (False, d.scratch)):
        d.there = there
        for room in ("work-room", "family-room"):
            fs = y.spec_for(room).settings["sandbox"]["filesystem"]
            for deny in ("denyRead", "denyWrite"):                                    # a room with people's: the system's temp folders are shut too, where these lie
                assert str(shut) in fs[deny] and (room != "work-room" or [p for p in fs[deny] if str(d.at) in p] == [str(shut)]), (room, deny)
                assert any((state / "workers").is_relative_to(p) for p in fs[deny]), (room, deny)       # as the records' folder is
    (private / "yerkd.toml").write_text(f'{conf}[workers]\nscratch = "{private}/mom/plates"\n')     # in a room's own folder: no start, as for any other
    with pytest.raises(SystemExit, match=r"^room family-room: shell = \"trusted\" cannot wall .*/mom/plates: it is inside the room's own folders$"):
        Yerkd(private, state)


# T11: a delete stays on the disk
def test_a_delete_in_the_ground_goes_to_its_own_trash_there_and_one_anywhere_else_is_refused(tmp_path):
    record, ground = stood(tmp_path / "state", tmp_path / "plates", gate={"trash": ["trash"]})
    spec = json.loads((record / "worker.json").read_text())
    for f in ("a.db", "b.db", "pans/c.txt", "pans/lid/d.txt"):
        put(ground / f)
    put(record / "old.md")
    put(tmp_path / "elsewhere" / "e.txt")

    def asked(command, cwd=ground, tool="Bash", **ti):
        payload = {"tool_name": tool, "tool_input": {"command": command, **ti} if tool == "Bash" else ti, **({"cwd": str(cwd)} if cwd else {})}
        h = gates.worker_check(payload, record, spec).get("hookSpecificOutput") or {}
        return h.get("permissionDecision"), str(h.get("permissionDecisionReason", "")), (h.get("updatedInput") or {})
    for command, cwd in (("rm a.db", ground), ("trash b.db", None), ("rm -rf lid", ground / "pans")):
        said, _, new = asked(command, cwd, description="tidy up")
        assert said != "deny" and new["description"] == "tidy up" and new["command"].startswith(f"mkdir -p -- {ground}/.trash/"), command
        subprocess.run(["/bin/sh", "-c", new["command"]], cwd=cwd or ground, check=True)
    assert sorted(str(p.relative_to(ground)) for p in ground.rglob("*") if p.is_file() and ".trash" not in p.parts) == ["pans/c.txt"]
    assert sorted("/".join(p.relative_to(ground / ".trash").parts[2:]) for p in (ground / ".trash").rglob("*") if p.is_file()) == ["a.db", "b.db", "pans/lid/d.txt"]
    for command in (f"rm {record}/old.md", f"rm -rf {record}", f"rm {tmp_path}/elsewhere/e.txt", "rm -rf ..", f"rm -rf {ground}", "rm -rf .trash",
                    f"rm {ground}/.trash/x", "cd .. && rm x"):
        assert asked(command)[0] == "deny", command
    assert "outside the work folder" in asked(f"rm {record}/old.md")[1]
    assert "worker.json is this worker's own gate file" in asked("", tool="Write", file_path=str(record / "worker.json"), content="{}")[1]     # still its record's
    assert asked("", tool="Write", file_path=str(ground / "worker.json"), content="{}")[0] is None      # one of that name in the ground is a file like any other
    assert asked(f"echo {{}} > {record}/worker.json")[0] == "deny" and asked("echo {} > notes.json")[0] is None
    (record / "worker.json").write_text(json.dumps(plain := {k: v for k, v in spec.items() if k != "ground"}))      # with no ground: the trash command, as ever
    out = gates.worker_check({"tool_name": "Bash", "tool_input": {"command": "rm old.md"}}, record, plain)
    assert out["hookSpecificOutput"]["updatedInput"]["command"] == "trash -- old.md"


# T12: who reads a worker's work
def in_ground(tmp_path, monkeypatch, **spec):
    """A repository, and a worker's record and ground with a worktree of it, `wt`, in the ground."""
    home, repo, record, git = _repo(tmp_path, monkeypatch)
    ground = tmp_path / "plates" / "yerk" / record.name
    ground.mkdir(parents=True)
    (record / "worker.json").write_text(json.dumps({"room": "kitchen", **spec, "ground": str(ground)}))
    git("worktree", "add", "-q", str(ground / "wt"), "-b", "stack", cwd=repo)
    return repo, record, ground, git


def test_the_report_names_the_worktree_in_the_ground_and_its_branch_and_the_tidy_takes_a_clean_one(setup, tmp_path, monkeypatch, capsys):  # noqa: F811
    repo, record, ground, git = in_ground(tmp_path, monkeypatch)
    wt = ground / "wt"
    put(record / "REPORT.md", "Forty plates.\n")
    put(ground / "REPORT.md", "not carried yet\n")
    setup.ledger.worker_add(id=record.name, room="kitchen", account="one", unit="u", model="m", staging=str(record), report=str(record / "REPORT.md"),
                            tasks=str(record / "TASKS.md"), cap=60.0, started=0.0)
    r = workers.report(setup.ledger, record.name)
    assert (r["staging"], r["ground"], r["text"], r["worktrees"]) == (str(record), str(ground), "Forty plates.\n", [str(wt)])
    assert [(b["branch"], b["repo"], b["not_committed"]) for b in r["branches"]] == [("stack", str(repo), 0)]
    monkeypatch.setattr("yerk_ai.ledger.Ledger", lambda path: setup.ledger)
    assert cli.main(["worker", "report", record.name, "--state", str(tmp_path)]) == 0
    assert f"\nfolder: {record}\nground: {ground}\nunit: u, still running\n\nForty plates.\n" in capsys.readouterr().out
    put(wt / "new.txt")
    assert needs.tidy(record) == [words.WORKTREE_KEPT.format(name="wt", why=words.WORKTREE_CHANGES)] and wt.is_dir()
    (wt / "new.txt").unlink()
    assert needs.tidy(record) == [] and not wt.exists() and "stack" in git("branch", cwd=repo).stdout


def test_no_git_runs_on_what_a_hidden_worker_left_in_its_ground(setup, tmp_path, monkeypatch):  # noqa: F811
    repo, record, ground, git = in_ground(tmp_path, monkeypatch, hidden=True)
    git("worktree", "add", "-q", str(record / "wt"), "-b", "second", cwd=repo)          # and in its record, which it writes too
    setup.ledger.worker_add(id=record.name, room="kitchen", account="one", unit="u", model="m", staging=str(record), report=str(record / "REPORT.md"),
                            tasks=str(record / "TASKS.md"), cap=60.0, started=0.0)
    (stand_in := tmp_path / "bin" / "git").parent.mkdir()
    stand_in.write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/ran\nexit 1\n')
    stand_in.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stand_in.parent}:{os.environ['PATH']}")
    assert subprocess.run(["git", "status"]).returncode == 1 and (tmp_path / "ran").read_text() == "status\n"    # the stand-in is the git that would run
    (tmp_path / "ran").unlink()
    r = workers.report(setup.ledger, record.name)
    assert r["worktrees"] == [str(ground / "wt")] and "no record of it" in r["branches"][0]["error"]
    assert needs.tidy(record) == [] and not (tmp_path / "ran").exists()
    for at in (ground, record):
        assert (at / "wt" / workers.UNIT_GIT).is_file() and not (at / "wt" / ".git").exists() and (at / "wt" / "a.txt").is_file()


def test_a_git_file_in_a_ground_that_names_a_repository_made_in_a_record_or_another_ground_is_no_linked_worktree(tmp_path, monkeypatch):
    repo, record, ground, git = in_ground(tmp_path, monkeypatch)
    wt, beside = ground / "wt", record / "wt"                                            # and one in its record, which it writes too
    git("worktree", "add", "-q", str(beside), "-b", "second", cwd=repo)
    good = {t: (t / ".git").read_text() for t in (wt, beside)}
    assert all(workers.linked(t, record) for t in (wt, beside)) and workers.branch(wt, record=record)["branch"] == "stack" and workers.linked(beside)
    ran = tmp_path / "ran"
    (program := tmp_path / "program").write_text(f"#!/bin/sh\ntouch {ran}\nexit 1\n")
    program.chmod(0o755)
    for own in (record / "made", ground / "made", record.parent / "ffffff" / "made", ground.parent / "ffffff" / "made"):
        git("init", "-q", "-b", "main", str(own), cwd=repo)
        with open(own / ".git" / "config", "a") as f:
            f.write(f"[core]\n\tfsmonitor = {program}\n")                                # what git out here would run on any status
        for t in (wt, beside):
            for f, text in (("HEAD", "ref: refs/heads/main\n"), ("commondir", "../..\n"), ("gitdir", f"{t / '.git'}\n")):
                put(own / ".git" / "worktrees" / t.parts[-3] / f, text)
            (t / ".git").write_text(f"gitdir: {own / '.git' / 'worktrees' / t.parts[-3]}\n")
            assert not workers.linked(t, record) and "no record of it" in workers.branch(t, record=record)["error"], (own, t)
        assert not workers.linked(beside) and needs.tidy(record) == [] and wt.is_dir() and beside.is_dir() and not ran.exists(), own
    for t, text in good.items():
        (t / ".git").write_text(text)
    assert needs.tidy(record) == [] and not wt.exists() and not beside.exists()          # its repository's own: taken as ever


# T13: what an owner's room may open of it
def test_an_owner_room_reads_a_workers_ground_as_its_folder_and_a_sealed_one_its_worktrees_alone(tmp_path, monkeypatch):
    _, private, state = layout(tmp_path, monkeypatch)
    rooms = private / "rooms.toml"
    rooms.write_text(rooms.read_text().replace("[rooms.example-quiet]\n", "[rooms.example-quiet]\nsealed = true\n", 1))
    d, conf = disk(tmp_path, monkeypatch), (private / "yerkd.toml").read_text()
    (private / "yerkd.toml").write_text(f'{conf}[workers]\nscratch = "{d.scratch}"\n')
    y = Yerkd(private, state)
    root = y.workers.conf.root.resolve()
    trees = [f"Read(/{r}/*/{w}/**)" for r in (root, d.scratch) for w in ("wt", "*-wt")]
    assert y.worktree_reads() == trees == y.worker_reads("example-quiet")
    assert y.worker_reads("example-room") == [f"Read(/{root}/*/**)", f"Read(/{d.scratch}/*/**)"]
    assert set(y.worker_reads("example-room")) <= set(y.spec_for("example-room").settings["permissions"]["allow"])
    sealed = y.spec_for("example-quiet").settings["permissions"]["allow"]
    assert set(trees) <= set(sealed) and f"Read(/{d.scratch}/*/**)" not in sealed
    assert not any(str(d.at) in r for r in y.spec_for("family-room").settings["permissions"]["allow"])      # a room with people: none of it
    for scratch in (private, private / "main", private.parent):                          # the same refusals as the workers' root's own
        y.workers.conf.scratch = scratch
        assert y.worktree_reads() == trees[:2] and y.worker_reads("example-room") == [f"Read(/{root}/*/**)"], scratch


# T14: the sweep
def worked(state, scratch, led, wid, *folders, days=4.0, room="the-box", exit="done", finished=None):
    """A worker that stood on the disk and ended `days` days ago: its record's four files, and `folders` in its ground, 2 MiB each."""
    record, ground = left(state, led, wid, days=days, room=room, exit=exit), scratch / wid
    (record / "worker.json").write_text(json.dumps({"id": wid, "ground": str(ground)}))
    put(ground / "REPORT.md", "r" * 3, days=days)
    for name in folders:
        put(ground / name / "out" / "data.bin", "d" * 2 * MIB, days=days)
    return record, ground


@pytest.fixture
def proc(tmp_path):
    """A process list with nobody in it: a sweep copies KEEP folders after it has read who holds what, and on a busy machine a new
    file's inode may be one another process held a moment before."""
    (at := tmp_path / "proc" / "self" / "fd").mkdir(parents=True)
    return at.parents[1]


def test_the_sweep_reads_todays_clocks_off_the_ground_and_deletes_there(tmp_path, monkeypatch, proc):
    priv, state, led = box(tmp_path)
    d = disk(tmp_path, monkeypatch)
    record, ground = worked(state, d.scratch, led, "aaaaaa", "copy", "wt", "kept", days=1.5)
    bin_ = put(ground / ".trash" / "2026-10-19" / "1-a" / "node_modules" / "x.js", "x" * 9000).parents[3]
    put(bin_ / "2026-10-19" / "2-b" / "pytest-of-cook" / "f.txt", "f" * 9000)
    cache, tested = put(ground / "wt" / "__pycache__" / "a.pyc", "a" * 9000).parent, put(ground / "copy" / "pytest-of-cook" / "g.txt", "g").parent
    put(ground / "wt" / ".git", "gitdir: /repo/.git/worktrees/wt\n")
    put(ground / "kept" / "KEEP")
    put(record / "wt" / "__pycache__" / "mine.pyc", "m" * 9000)                           # the record is no longer where it works: it waits its 30 days
    runs = worked(state, d.scratch, led, "bbbbbb", "copy", days=40)[1]
    led.worker_set("bbbbbb", finished=None)                                               # still running
    cut = worked(state, d.scratch, led, "cccccc", "copy", exit="timed out")[1]
    before, built, pytests = files(tmp_path), freed(bin_, cache), freed(tested)
    dry = retention.run(priv, state, dry=True, now=NOW, proc=proc)
    assert files(tmp_path) == before and dry["kinds"] == {"built": [2, built], "pytest": [1, pytests]}    # its bin once, with the trees in it
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert r["kinds"] == dry["kinds"] and "error" not in r and not bin_.exists() and not cache.exists() and not tested.exists()
    assert sorted(p.name for p in ground.iterdir()) == ["REPORT.md", "copy", "kept", "wt"] and (record / "wt" / "__pycache__").is_dir()
    was = freed(ground / "copy")
    r = retention.run(priv, state, now=NOW + 2 * DAY, proc=proc)                                      # three and a half days: its big folders
    assert r["kinds"] == {"scratch_workers": [1, was]} and sorted(p.name for p in ground.iterdir()) == ["REPORT.md", "kept", "wt"]
    assert (runs / "copy").is_dir() and (cut / "copy").is_dir() and trashed(state) == [] and "error" not in r


def test_at_30_days_the_ground_is_deleted_where_it_stands_with_its_keep_folders_in_the_record_first_and_then_the_record_moves(tmp_path, monkeypatch, capsys, proc):
    priv, state, led = box(tmp_path)
    d, projects = disk(tmp_path, monkeypatch), tmp_path / "home" / ".claude" / "projects"
    (priv / "yerkd.toml").write_text(f'[workers]\nscratch = "{d.scratch}"\n')
    record, ground = worked(state, d.scratch, led, "aaaaaa", "copy", "kept", days=31)
    put(ground / "kept" / "KEEP")
    put(ground / ".trash" / "2026-09-20" / "1-a" / "x", "x" * 5000)
    runs = worked(state, d.scratch, led, "bbbbbb", "copy", days=40)[1]
    led.worker_set("bbbbbb", finished=None)
    theirs = [put(projects / project_dir(p.resolve()) / "s.jsonl", "s") for p in (record, ground, runs)]
    before, nbytes, copied = files(tmp_path), freed(ground), retention.size(retention.tree(ground / "kept"))
    assert retention.main(priv, state, dry=True, now=NOW, proc=proc) == 0 and files(tmp_path) == before
    said = capsys.readouterr().out
    assert f"ground: 1 would be deleted, {words.size(nbytes)}\n" in said and "workers: 3 would be moved to the trash" in said and "built: 0 would be" in said
    (fd := proc / "4242" / "fd" / "3").parent.mkdir(parents=True)
    fd.symlink_to(ground / "copy" / "out" / "data.bin")                                       # a process holds a file of it: both stay
    r = retention.run(priv, state, now=NOW, proc=proc)
    fd.unlink()
    assert ground.is_dir() and record.is_dir() and "ground" not in r["kinds"] and "workers" not in r["kinds"] and (record / "kept" / "KEEP").is_file()
    assert retention.main(priv, state, now=NOW, proc=proc) == 0
    assert f"ground: 1 deleted, {words.size(nbytes)}\n" in capsys.readouterr().out
    gone = state / "trash" / retention.day(NOW)
    assert not ground.exists() and not record.exists() and d.scratch.is_dir() and (runs / "copy").is_dir()
    assert sorted(p.name for p in (gone / "workers" / "aaaaaa").iterdir()) == ["BRIEF.md", "REPORT.md", "TASKS.md", "kept", "stdout.jsonl", "worker.json"]
    assert not any("copy" in p or ".trash" in p for p in trashed(state)) and retention.size(retention.tree(gone / "workers" / "aaaaaa" / "kept")) == copied
    assert [p.exists() for p in theirs] == [False, False, True] and sorted(p.name for p in (gone / "projects").iterdir()) == sorted(
        project_dir(p.resolve()) for p in (record, ground))
    kinds = json.loads((state / retention.LAST).read_text())["kinds"]
    assert kinds["ground"] == [1, nbytes] and kinds["workers"][0] == 3 and "ground" not in retention.DAYS
    assert f"ground {words.size(nbytes)} deleted" in retention.line(state, NOW)[1]


def test_a_ground_whose_keep_folder_will_not_be_copied_stays_with_its_record_and_is_said_after_the_rest_went(tmp_path, monkeypatch, proc):
    priv, state, led = box(tmp_path)
    d = disk(tmp_path, monkeypatch)
    record, ground = worked(state, d.scratch, led, "aaaaaa", "kept", days=31)
    put(ground / "kept" / "KEEP")
    (ground / "kept" / "out" / "data.bin").chmod(0)                                         # it cannot be read
    other = worked(state, d.scratch, led, "bbbbbb", "copy", days=31)
    put(other[1] / "shut" / "KEEP").parent.chmod(0)                                         # a folder it left shut: its KEEP is seen once it is opened
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert ground.is_dir() and record.is_dir() and not other[0].exists() and not other[1].exists() and r["kinds"]["ground"][0] == 1
    assert "Permission denied" in r["error"] and str(tmp_path) not in r["why"]
    assert (state / "trash" / retention.day(NOW) / "workers" / "bbbbbb" / "shut" / "KEEP").is_file()
    (ground / "kept" / "out" / "data.bin").chmod(0o600)
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert "error" not in r and not ground.exists() and not record.exists()
    assert (state / "trash" / retention.day(NOW) / "workers" / "aaaaaa" / "kept" / "out" / "data.bin").stat().st_size == 2 * MIB


def test_a_record_waits_while_the_disk_is_not_mounted_and_goes_when_the_ground_or_the_setting_is_gone(tmp_path, monkeypatch, proc):
    priv, state, led = box(tmp_path)
    d = disk(tmp_path, monkeypatch)
    (priv / "yerkd.toml").write_text(f'[workers]\nscratch = "{d.scratch}"\n')
    (a, ga), (b, gb), (c, gc) = (worked(state, d.scratch, led, w, "copy", days=31) for w in ("aaaaaa", "bbbbbb", "cccccc"))
    away = d.at.rename(tmp_path / "away")                                                    # not mounted: nothing where the grounds were
    d.there = False
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert all(p.is_dir() for p in (a, b, c)) and "error" not in r and "workers" not in r["kinds"]
    away.rename(d.at)
    d.there = True
    shutil.rmtree(ga)                                                                        # somebody took it: gone
    (b / "worker.json").write_text(json.dumps({"id": "bbbbbb", "ground": str(d.scratch)}))      # a ground of no worker's name is never deleted
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert not a.exists() and b.is_dir() and gb.is_dir() and not c.exists() and not gc.exists() and "is not a folder of its own" in r["error"]
    (b / "worker.json").write_text(json.dumps({"id": "bbbbbb", "ground": str(gb)}))
    d.at.rename(tmp_path / "away")
    d.there = False
    (priv / "yerkd.toml").write_text("")                                                     # and the setting taken out with the disk: nothing to wait for
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert not b.exists() and "error" not in r and r["kinds"]["workers"][0] == 1


# the disk nearly full: the sweep does not wait for its days
def early(tmp_path, monkeypatch, **more):
    """box() with the setting on, its disk's size read off what stands there (disk's `size`)."""
    priv, state, led = box(tmp_path)
    d = disk(tmp_path, monkeypatch, **more)
    (priv / "yerkd.toml").write_text(f'[workers]\nscratch = "{d.scratch}"\n')
    return priv, state, led, d


def tops(ground):
    return sorted(p.name for p in ground.iterdir()) if ground.exists() else None


def test_with_the_disk_nearly_full_ended_workers_give_theirs_back_in_order_until_40_percent_is_free_and_a_running_one_nothing(tmp_path, monkeypatch, proc):
    priv, state, led, d = early(tmp_path, monkeypatch)
    ran = {"cccccc": (0.5, "the-box", "timed out"), "aaaaaa": (0.4, "room-a", "done"), "bbbbbb": (0.3, "the-box", "done"), "dddddd": (0.6, "the-box", "done")}
    made = {w: worked(state, d.scratch, led, w, "copy", "wt", days=days, room=room, exit=how) for w, (days, room, how) in ran.items()}   # not one of today's days is over
    led.worker_set("dddddd", finished=None, exit=None)                                                # this one still runs
    for w, (record, _) in made.items():
        led.worker_set(w, report=str(record / "REPORT.md"))
    reported = lambda: [w for w in made if "ground" in workers.report(led, w)]  # noqa: E731
    assert reported() == list(made)
    for _, ground in made.values():                                                                   # 6 MiB each: its bin, a copy, a worktree; and a script
        put(ground / ".trash" / "2026-10-20" / "1-a" / "old.bin", "o" * 2 * MIB)
        put(ground / "wt" / ".git", "gitdir: /repo/.git/worktrees/wt\n")
        put(ground / "scripts" / "judge.py", "print(1)\n")
    (rec_a, a), (_, b), (rec_c, c), (_, runs) = (made[w] for w in ("aaaaaa", "bbbbbb", "cccccc", "dddddd"))
    put(a / "notes" / "KEEP")
    put(a / "notes" / "__pycache__" / "n.pyc", "n" * 9000)
    put(c / "copy" / "pytest-of-cook" / "t.txt", "t" * 9000)
    whole, before = ["REPORT.md", "copy", "scripts", "wt"], files(runs)

    def swept(size):
        d.size = size
        r = retention.run(priv, state, now=NOW, proc=proc)
        assert "error" not in r and files(runs) == before and trashed(state) == [], r                    # the running one's, whatever the disk
        return {k: n for k, (n, _) in r["kinds"].items()}
    assert swept(28) == {"built": 4, "pytest": 1, "scratch_workers": 1}                                  # 24 stood there: 18 with every bin gone, then 16 of 28
    assert (tops(a), tops(b), tops(c)) == (["REPORT.md", "notes", "scripts", "wt"], whole, whole) and not (c / "copy" / "pytest-of-cook").exists()
    assert tops(rec_a / "notes") == ["KEEP", "__pycache__"] and tops(a / "notes") == ["KEEP"]             # in its record first, whole, what its run built in it too
    assert swept(21) == {"scratch_workers": 1, "ground": 1}                                              # the younger clean one's copy, then the older one's ground
    assert (tops(a), tops(b), tops(c)) == (None, ["REPORT.md", "scripts", "wt"], whole)                  # and the one that was cut, the first of all to end, has all of its
    (fd := proc / "4242" / "fd" / "3").parent.mkdir(parents=True)
    fd.symlink_to(b / "scripts" / "judge.py")                                                            # a process reads the clean one's: passed over, the next goes
    assert swept(14) == {"ground": 1} and (tops(b), tops(c)) == (["REPORT.md", "scripts", "wt"], None)
    fd.unlink()
    assert swept(10) == {"ground": 1} and tops(b) is None
    assert swept(7) == {} and sorted(p.name for p in d.scratch.iterdir()) == ["dddddd"]                  # full with what runs: nothing more to take
    assert all(p.is_dir() and (p / "REPORT.md").is_file() for p, _ in made.values()) and (rec_c / "worker.json").is_file()     # every record waits its 30 days
    assert reported() == ["dddddd"]                                                                      # and a report names no folder that is gone


def test_a_ground_whose_keep_folder_will_not_be_copied_loses_nothing_early_and_the_next_one_does(tmp_path, monkeypatch, proc):
    priv, state, led, d = early(tmp_path, monkeypatch)
    (rec_a, a), (_, b) = (worked(state, d.scratch, led, w, "copy", days=days) for w, days in (("aaaaaa", 0.4), ("bbbbbb", 0.3)))
    for ground in (a, b):
        put(ground / "copy" / "node_modules" / "x.js", "x" * 9000)
    put(a / "notes" / "KEEP").parent.joinpath("sums.db").write_text("1")
    (a / "notes" / "sums.db").chmod(0)                                                                   # it cannot be read
    before, d.size = files(a), 5                                                                         # 4 MiB stand there: the older one's first in every kind
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert files(a) == before and tops(b) == ["REPORT.md"] and not (rec_a / "notes").exists() and "Permission denied" in r["error"]
    assert {k: n for k, (n, _) in r["kinds"].items()} == {"built": 1, "scratch_workers": 1}
    (a / "notes" / "sums.db").chmod(0o600)
    d.size = 2.6
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert "error" not in r and tops(a) == ["REPORT.md", "notes"] and (rec_a / "notes" / "sums.db").read_text() == "1"


def taken(monkeypatch, log, at_first=lambda: None):
    """Each tree the sweep deletes, by its name, and whether the log of the room at rest stood yet; `at_first` runs as the first goes."""
    seen, real = [], retention.shutil.rmtree

    def rmtree(path, *a, **k):
        if not seen:
            at_first()
        seen.append((str(path), log.is_file()))
        return real(path, *a, **k)
    monkeypatch.setattr(retention.shutil, "rmtree", rmtree)
    return seen


@pytest.mark.parametrize("free, first", [(0.249, True), (0.25, False)], ids=["low as it starts", "with room"])
def test_a_sweep_that_starts_on_a_full_workers_disk_frees_that_disk_first_and_then_does_the_rest(tmp_path, monkeypatch, proc, free, first):
    """It is started for that disk, and that disk's part came near its end: on a slow one the sweep was cut at its limit with nothing of it done."""
    priv, state, led, d = early(tmp_path, monkeypatch, free=free)
    log = put(state / "logs" / "room-a.jsonl", "a line\n", days=1)
    past, runs = (worked(state, d.scratch, led, w, "copy", days=days)[1] for w, days in (("aaaaaa", 31), ("bbbbbb", 40)))
    led.worker_set("bbbbbb", finished=None, exit=None)                                                   # this one still runs
    alone = left(state, led, "cccccc", days=31)                                                          # and one with no ground
    before, seen = files(runs), taken(monkeypatch, log)
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert "error" not in r and seen == [("aaaaaa", first)] and files(runs) == before
    assert {k: n for k, (n, _) in r["kinds"].items()} == {"ground": 1, "workers": 2, "logs": 1} and not any(p.exists() for p in (past, alone, log))


@pytest.mark.parametrize("how", ["a process writes in it", "its room is in a turn"])
def test_a_room_that_starts_as_the_disk_is_freed_keeps_the_log_it_writes(tmp_path, monkeypatch, proc, how):
    """That disk's part takes minutes, and who is at rest is looked at behind it."""
    priv, state, led, d = early(tmp_path, monkeypatch, free=0.01)
    log = put(state / "logs" / "room-a.jsonl", "a line\n", days=1)
    worked(state, d.scratch, led, "aaaaaa", "copy", days=31)

    def starts():
        if how == "its room is in a turn":
            led.inbound_add("m10", "room-a", "discord:1", "owner", 5)
        else:
            (fd := proc / "4242" / "fd" / "3").parent.mkdir(parents=True)
            fd.symlink_to(log)
    seen = taken(monkeypatch, log, starts)
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert "error" not in r and seen == [("aaaaaa", True)] and log.read_text() == "a line\n" and "logs" not in r["kinds"]


def test_a_record_that_will_not_move_costs_the_disk_s_part_and_the_rest_of_the_sweep_nothing(tmp_path, monkeypatch, proc):
    """That part comes first now, so a fault in it would keep the logs from being packed."""
    priv, state, led, d = early(tmp_path, monkeypatch, free=0.01)
    log = put(state / "logs" / "room-a.jsonl", "a line\n", days=1)
    grounds = [worked(state, d.scratch, led, w, "copy", days=days)[1] for w, days in (("aaaaaa", 33), ("bbbbbb", 32))]
    real = retention.shutil.move

    def move(src, dst):
        if Path(src).name == "aaaaaa":
            raise PermissionError(13, "Permission denied", str(src))
        return real(src, dst)
    monkeypatch.setattr(retention.shutil, "move", move)
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert "Permission denied" in r["error"] and r["kinds"]["logs"][0] == 1 and r["kinds"]["ground"][0] == 2
    assert not log.exists() and not any(g.exists() for g in grounds) and not (state / "workers" / "bbbbbb").exists()


CUT = """
import os, shutil, signal, sys
from pathlib import Path
from types import SimpleNamespace as NS
from yerk_ai import retention, workers
priv, state, at, proc = map(Path, sys.argv[1:5])
workers.mount = lambda p: at if Path(p).is_relative_to(at) else None
workers.os.statvfs = lambda p: NS(f_frsize=1, f_blocks=100, f_bavail=1, f_bfree=1)
real, seen = shutil.rmtree, []


def rmtree(path, *a, **k):
    seen.append(path)
    if len(seen) == 2:
        os.kill(os.getpid(), signal.SIGTERM)         # as systemd ends it at its limit, or a person stops it
    return real(path, *a, **k)


shutil.rmtree = rmtree
sys.exit(retention.main(priv, state, now=float(sys.argv[5]), proc=proc))
"""


def test_a_sweep_that_is_cut_says_what_had_gone_and_fails_and_the_next_one_goes_on(tmp_path, monkeypatch, proc):
    """systemd ended it at its limit, and all it had taken by then was said nowhere: the counts were its last lines."""
    priv, state, led, d = early(tmp_path, monkeypatch, free=0.01)
    a, b, c = (worked(state, d.scratch, led, w, "copy", days=days)[1] for w, days in (("aaaaaa", 33), ("bbbbbb", 32), ("cccccc", 31)))
    p = subprocess.run([sys.executable, "-c", CUT, *map(str, (priv, state, d.at, proc, NOW))], cwd=REPO, capture_output=True, text=True, timeout=60)
    one = [x for x in (a, b, c) if not x.exists()]
    assert p.returncode == 1 and p.stderr == "retention failed: stopped by SIGTERM, the rest of the sweep not done\n" and len(one) == 1
    assert [x.split(",")[0] for x in p.stdout.splitlines()] == ["ground: 1 deleted", "workers: 1 moved to the trash"], p.stdout
    kept = json.loads((state / retention.LAST).read_text())
    assert (kept["why"], kept["kinds"]["ground"][0]) == ("stopped partway", 1)
    assert retention.line(state, NOW)[1] == f"{words.NOT_DONE} retention failed: stopped partway"
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert "error" not in r and r["kinds"]["ground"][0] == 2 and not any(x.exists() for x in (a, b, c))
    assert "\nTimeoutStartSec=3600\n" in (REPO / "units" / "yerk-retention.service").read_text()


@pytest.mark.parametrize("why", ["a quarter is free", "not mounted", "not set"])
def test_while_the_disk_has_room_or_is_not_there_nothing_goes_before_its_days(tmp_path, monkeypatch, proc, why):
    priv, state, led, d = early(tmp_path, monkeypatch, there=why != "not mounted", free=0.25 if why == "a quarter is free" else 0.01)
    if why == "not set":
        (priv / "yerkd.toml").write_text("")
    _, ground = worked(state, d.scratch, led, "aaaaaa", "copy", days=0.5)
    put(ground / ".trash" / "2026-10-20" / "1-a" / "old.bin", "o" * MIB)
    before = files(ground)
    r = retention.run(priv, state, now=NOW, proc=proc)
    assert "error" not in r and r["kinds"] == {} and files(ground) == before
    d.there, d.free = True, 0.249                                                                        # and with a little less, it goes
    (priv / "yerkd.toml").write_text(f'[workers]\nscratch = "{d.scratch}"\n')
    assert retention.run(priv, state, now=NOW, proc=proc)["kinds"]["ground"][0] == 1 and not ground.exists()


def test_a_ground_whose_record_is_gone_goes_a_day_after_its_last_change_and_no_other_name_there_ever_does(tmp_path, monkeypatch, proc):
    priv, state, led, d = early(tmp_path, monkeypatch)
    gone, theirs = d.scratch / "0a1b2c", tmp_path / "theirs"
    put(gone / "copy" / "data.bin", "d" * 9000)
    os.utime(gone, (0, 0))                                                                               # put there with its old times: a day from now on all the same
    others = [put(d.scratch / x / "f").parent for x in ("notes", "0a1b2", "0a1b2c3", "0A1B2D", "0a1b2c.old", "0a1b2g")]
    put(theirs / "f")
    (d.scratch / "aaaaa1").symlink_to(theirs)
    put(d.scratch / "aaaaa2")                                                                            # a file so named
    record, kept = worked(state, d.scratch, led, "aaaaa3", days=0)                                       # its record is there
    elsewhere, moved = worked(tmp_path / "before", d.scratch, led, "aaaaa4", days=0)                     # or where its row says, [workers] root another since
    _, runs = worked(state, d.scratch, led, "aaaaa5", days=0)                                            # one still running whose record somebody took
    shutil.rmtree(state / "workers" / "aaaaa5")
    led.worker_set("aaaaa5", finished=None, exit=None)
    now = time.time()
    for w in ("aaaaa3", "aaaaa4"):
        led.worker_set(w, finished=now)
    there = sorted(p.name for p in d.scratch.iterdir())
    assert "ground" not in retention.run(priv, state, now=now + 0.9 * DAY, proc=proc)["kinds"] and sorted(p.name for p in d.scratch.iterdir()) == there
    assert retention.run(priv, state, dry=True, now=now + 1.1 * DAY, proc=proc)["kinds"]["ground"] == [1, freed(gone)] and gone.is_dir()
    d.there = False
    assert "ground" not in retention.run(priv, state, now=now + 1.1 * DAY, proc=proc)["kinds"] and gone.is_dir()     # not mounted: what is there is not that disk's
    d.there = True
    r = retention.run(priv, state, now=now + 1.1 * DAY, proc=proc)
    assert "error" not in r and r["kinds"]["ground"][0] == 1 and sorted(p.name for p in d.scratch.iterdir()) == [x for x in there if x != "0a1b2c"]
    assert all((p / "f").is_file() for p in (*others, theirs)) and all((p / "REPORT.md").is_file() for p in (kept, moved, runs, record, elsewhere))


def test_a_dry_run_ends_with_how_full_the_workers_disk_is_and_whether_more_would_go_and_without_the_setting_says_nothing_of_it(tmp_path, monkeypatch, capsys, proc):
    priv, state, led, d = early(tmp_path, monkeypatch, free=0.25)
    _, ground = worked(state, d.scratch, led, "aaaaaa", "copy", days=4)                                  # its copy's three days are over: 2 of the 1,000 MiB

    def said(dry=True):
        assert retention.main(priv, state, dry=dry, now=NOW, proc=proc) == 0
        return capsys.readouterr().out.splitlines()
    room = "nothing there would go before its days"
    more = "what ended workers left there would go before its days, until 40% is free"
    assert said()[-1] == f"workers' disk: 750 MB of 1000 MB used, 25% or more free: {room}"
    d.free = 0.249                                                                                       # 249 and the 2 its days give back
    assert (days := said())[-2:] == ["inbox and KEEP folders: 300 bytes, kept", f"workers' disk: 751 MB of 1000 MB used, 25% or more free: {room}"]
    d.free, before = 0.247, files(tmp_path)                                                              # the lines above it stay what its days take: how much more
    assert said() == [*days[:-1], f"workers' disk: 753 MB of 1000 MB used, under 25% free: {more}"] and files(tmp_path) == before    # hangs on each delete
    assert "scratch_workers: 1 would be deleted, 2 MB" in days and not any(x.startswith("ground") for x in days)
    d.there = False
    assert said()[-1] == "workers' disk: not mounted: nothing there would go"
    d.there = True
    assert not [x for x in said(dry=False) if "disk" in x] and not ground.exists()                       # a run says what went, and no more than that
    (priv / "yerkd.toml").write_text("")
    assert said()[-1] == "inbox and KEEP folders: 300 bytes, kept" and "disk" not in json.loads((state / retention.LAST).read_text())


# who starts it: a worker's start
def test_a_start_with_the_disk_under_a_quarter_free_starts_the_installs_sweep_once_in_ten_minutes(setup, tmp_path, monkeypatch):  # noqa: F811
    d, lines, asked = disk(tmp_path, monkeypatch, free=0.25), units(monkeypatch), []
    monkeypatch.setattr(workers, "systemctl", lambda *a, check="", **kw: asked.append((*a, threading.get_ident())))
    sweep = ("start", "--no-block", "yerk-retention.service")

    async def started(w, n=1, **more):
        outs = await asyncio.gather(*(w.start("kitchen", BRIEF, **more) for _ in range(n)))
        await asyncio.gather(*list(w.tasks))                                                             # each look it asked for, to its end
        assert all(o["ok"] for o in outs), outs
        return outs, [x[:-1] for x in asked]

    async def run():
        w = crew(setup, d)
        assert (await started(w))[1] == []                                                               # a quarter is free
        d.free = 0.249
        assert (await started(w, 2))[1] == [sweep] and asked[0][-1] != threading.get_ident()              # two at once: one asks, and off the loop
        assert (await started(w))[1] == [sweep]
        w.swept -= workers.SWEEP_AGAIN - 5
        assert (await started(w))[1] == [sweep]                                                           # nine minutes and a half later
        w.swept -= 5
        assert (await started(w))[1] == [sweep] * 2                                                       # ten
        d.free = 0.1
        asked.clear()
        outs, said = await started(crew(setup, d))
        assert said == [sweep] and "ground" not in outs[0]                                                # on the root, the disk nearly full: that look too
        asked.clear()
        outs, said = await started(crew(setup, d, per_account=0))
        assert said == [sweep] and outs[0]["waiting"]                                                     # in line
        asked.clear()
        d.there = False
        assert (await started(crew(setup, d)))[1] == []                                                   # not mounted
        d.there = True
        monkeypatch.setattr(workers, "mount", lambda p: d.at)
        assert (await started(crew(setup)))[1] == []                                                      # no such setting, whatever disk the rest is on
    asyncio.run(run())
    assert workers.SWEEP_AGAIN == 600 and len(lines) == 9


def test_a_sweep_that_will_not_start_is_one_log_line_and_the_worker_runs(setup, tmp_path, monkeypatch, caplog):  # noqa: F811
    d = disk(tmp_path, monkeypatch, free=0.2)
    units(monkeypatch)

    def none(*a, check="", **kw):
        raise OSError(f"systemctl --user {check} exited 5: Unit yerk-retention.service not found.")
    monkeypatch.setattr(workers, "systemctl", none)

    async def run():
        w = crew(setup, d)
        outs = [await w.start("kitchen", BRIEF) for _ in range(2)]
        await asyncio.gather(*list(w.tasks))
        return w, outs
    w, outs = asyncio.run(run())
    assert all(o["ok"] and o["id"] in w.live and Path(o["ground"]).is_dir() for o in outs)
    assert [r.getMessage() for r in caplog.records if "sweep" in r.getMessage()] == [
        "workers: under 25% of the workers' disk is free, and its sweep could not be started (OSError: systemctl --user start yerk-retention.service "
        "exited 5: Unit yerk-retention.service not found.)"]


# the delete tool
def test_no_delete_takes_a_workers_ground_or_the_folder_they_are_in_whoever_asks(tmp_path, monkeypatch):
    _, private, state = layout(tmp_path, monkeypatch)
    conf, scratch = (private / "yerkd.toml").read_text(), tmp_path / "plates" / "yerk"
    ground = put(scratch / "ab12cd" / "copy" / "data.bin").parents[1]
    beside, asked = put(tmp_path / "plates" / "old" / "x").parent, [ground, ground / "copy" / "data.bin", scratch, scratch.parent]
    for said in ("", f'[workers]\nscratch = "{scratch}"\n'):
        (private / "yerkd.toml").write_text(conf + said)
        y = Yerkd(private, state)
        for p in asked:
            way = words.KEPT_WAY * (scratch in p.parents)                                                  # a worker's folder or what is in one
            assert y.delete_refusal("work-room", [str(p)]) == (words.DELETE_OWN.format(path=p) + way if said else ""), p
        assert y.delete_refusal("work-room", [str(beside)]) == ""                                          # what is beside it on that disk is the owner's to delete
    y.gates.external.pop("delete-outside", None)                                                          # and one that asks nobody deletes none either
    y.rooms["work-room"] = NS(rp=None, turn_key="")
    r = asyncio.run(y.tool_delete("work-room", [str(ground)]))
    assert not r["ok"] and words.DELETE_OWN.format(path=ground) in json.dumps(r) and (ground / "copy" / "data.bin").is_file()
