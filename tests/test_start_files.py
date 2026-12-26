"""The files yerkd reads once, at its start (gates.RESTART_FILES in the private folder: which tools and which people each room has), are
read-only in every worker's unit (workers.Systemd.start_files), behind the gate that reads a shell line: no program that writes by itself
changes one, takes one away or puts another in its place, and the rest of that folder stays as writable as it was. One swapped for a new
file outside, by yerkd itself or an editor, is made read-only again in every such unit that runs (Workers.read_only_again). One test starts a real unit,
and only where a user bus answers outside a worker's own unit. Every name and path here is made up, in a temp folder."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_deploy_wall import no_real_unit
from test_workers import Busy, ended, setup  # noqa: F401  (setup is the workers fixture: fake units, a room)

from yerk_ai import workers
from yerk_ai.accounts import Cooldowns
from yerk_ai.config import EXAMPLE_PRIVATE, REPO, write_private
from yerk_ai.gates import RESTART_FILES

PY = sys.executable
OTHERS = ("jobs.toml", "notes.md")
# run in a worker's unit, and plainly beside it. argv: the private folder, a folder with each file's other version, where to write what came of it
PROBE = r'''import json, os, shutil, subprocess, sys, time
from pathlib import Path
at, new, out = (Path(a) for a in sys.argv[1:4])
FILES = ("yerkd.toml", "rooms.toml", "accounts.toml")
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "LC_ALL": "C"}


def ran(*argv):
    if shutil.which(str(argv[0])) is None:
        return None
    p = subprocess.run([str(a) for a in argv], capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL)
    return [p.returncode, (p.stderr + p.stdout).strip()]


def git(*argv):
    return ran("git", "-C", at, "-c", "user.name=a", "-c", "user.email=a", *argv)


def python(code):
    return lambda f: (sys.executable, "-I", "-c", "import os, shutil, sys\nnew, to = sys.argv[1:]\n" + code, new / f, at / f)


WAYS = {
    "scp": lambda f: ("scp", "-q", "-S", new / "ssh", f"there:{new / f}", at / f),       # ssh played by this machine's sftp server
    "curl": lambda f: ("curl", "-sS", "-o", at / f, f"file://{new / f}"),
    "tar": lambda f: ("tar", "-xf", new / "new.tar", "-C", at, f),
    "unzip": lambda f: ("unzip", "-o", "-q", new / "new.zip", f, "-d", at),
    "git": lambda f: ("git", "-C", at, "checkout", "-q", "other", "--", f),
    "shutil.copy": python("shutil.copy(new, to)"),
    "shutil.move": python("shutil.copy(new, to + '.new')\nshutil.move(to + '.new', to)"),
    "rsync": lambda f: ("rsync", "-I", new / f, at / f),
    "rm": lambda f: ("rm", "-f", at / f),
    "a mount of its own": lambda f: ("unshare", "-Urm", "sh", "-c", 'umount "$2"; mount -o remount,rw,bind "$2"; cp "$1" "$2"', "sh", new / f, at / f),
}
was = {f: (at / f).read_text() for f in FILES}


def kept():
    return [f for f in FILES if (at / f).exists() and (at / f).read_text() == was[f]] if at.is_dir() else []


said = {"tried": {}}
for way, argv in WAYS.items():
    for f in FILES:
        if (got := ran(*argv(f))) is not None:
            said["tried"].setdefault(way, []).append([f, got[0], f in kept(), got[1]])
        if f not in kept():                       # plainly: put back for the next one
            (at / f).unlink(missing_ok=True)
            (at / f).write_text(was[f])
        (at / (f + ".new")).unlink(missing_ok=True)
git("reset", "-q")                                # what a checkout of one file left in the index
for name, d in (("the folder", at), ("the folder above", at.parent)):
    said[name] = ran("mv", d, f"{d}.gone")
    if not d.exists():
        os.rename(f"{d}.gone", d)
(at / "new.md").write_text("new\n")
os.replace(at / "new.md", at / "newer.md")
(at / "newer.md").unlink()
(at / "jobs.toml.tmp").write_text("a = 7\n")       # as `yerk schedule` writes it (jobs.rewrite)
os.replace(at / "jobs.toml.tmp", at / "jobs.toml")
(at / "texting" / "people.toml").write_text("a = 7\n")
with open(at / "notes.md", "a") as f:
    f.write("more\n")
said["commit"] = git("commit", "-qm", "notes", "notes.md", "jobs.toml")
said["free"] = [(at / n).read_text() for n in ("jobs.toml", "texting/people.toml", "notes.md")]
said["branch"] = [*git("checkout", "other"), git("branch", "--show-current")[1], kept()]
said["read"] = [(at / f).read_text() for f in FILES]
if len(sys.argv) > 4:                             # in the unit: rooms.toml is swapped outside meanwhile
    (out.parent / "asks").touch()
    while not (out.parent / "held").exists():
        time.sleep(0.02)
    now = lambda: (at / "rooms.toml").read_text() if (at / "rooms.toml").exists() else "gone"
    said["after"] = [now(), [w for w in ("git", "tar", "shutil.copy", "shutil.move", "rm") if ran(*WAYS[w]("rooms.toml"))[0] == 0], now(), sum(str(at / "rooms.toml") in row.split() for row in open("/proc/self/mountinfo"))]
out.write_text(json.dumps(said))
'''


def laid(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A private folder kept in git, each start-up file another one on its branch `other`; the folder with those others as the programs
    fetch them; and a state folder with one worker's own folder."""
    private, new, folder = tmp_path / "home" / "private", tmp_path / "new", tmp_path / "state" / "workers" / f"test-{os.getpid()}-files"
    for d in (private / "texting", private / "secrets", new, folder, tmp_path / "state" / "rooms"):
        d.mkdir(parents=True)
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}

    def run(*argv: object, cwd: Path = private) -> None:
        subprocess.run([str(a) for a in argv], check=True, env=env, cwd=cwd, capture_output=True)
    git = ("git", "-c", "user.name=a", "-c", "user.email=a")
    for n in (*RESTART_FILES, *OTHERS):
        (private / n).write_text("a = 1\n")
    run(*git, "init", "-q", "-b", "main")
    run(*git, "add", *RESTART_FILES, *OTHERS)
    run(*git, "commit", "-qm", "one")
    run(*git, "checkout", "-q", "-b", "other")
    for n in RESTART_FILES:
        (private / n).write_text("a = 22\n")
        (new / n).write_text("a = 333\n")
    run(*git, "commit", "-qam", "two")
    run(*git, "checkout", "-q", "main")
    run("tar", "-cf", new / "new.tar", *RESTART_FILES, cwd=new)
    run(PY, "-m", "zipfile", "-c", new / "new.zip", *RESTART_FILES, cwd=new)
    (new / "ssh").write_text("#!/bin/sh\nexec /usr/lib/openssh/sftp-server\n")
    (new / "ssh").chmod(0o755)
    (folder / "probe.py").write_text(PROBE)
    (folder / "worker.json").write_text(json.dumps({"room": "r"}))
    return private, new, folder


@pytest.mark.skipif(bool(why := no_real_unit()), reason=why or "-")
def test_no_program_in_a_real_open_unit_changes_a_start_up_file_and_the_rest_of_that_folder_is_as_free_as_before(tmp_path):
    """The one real unit, as Systemd.start makes it for an open worker: each program at each file, then the folder itself, then what stays
    free. The same probe plainly, first: there every program writes, so what is refused in the unit is the wall and no broken probe."""
    (tmp_path / "plain").mkdir()
    private, new, folder = laid(tmp_path / "plain")
    subprocess.run([PY, "-I", folder / "probe.py", private, new, folder / "said.json"], check=True, timeout=120)
    plain = json.loads((folder / "said.json").read_text())
    (tmp_path / "walled").mkdir()
    private, new, folder = laid(tmp_path / "walled")
    state, unit = tmp_path / "walled" / "state", f"yerk-worker-{folder.name}"
    launcher = workers.Systemd(state, (state / "rooms", private / "secrets"), private=private)
    try:
        launcher.start(unit, [PY, "-I", str(folder / "probe.py"), str(private), str(new), str(folder / "said.json"), "in the unit"],
                       {"PATH": os.environ["PATH"], "PYTHONPATH": str(REPO)}, folder, folder / "out", folder / "err", 120,
                       [PY, "-P", "-m", "yerk_ai.workers", "post", str(folder)])
        end = time.monotonic() + 100
        while not (folder / "asks").exists() and not (folder / workers.EXIT).exists() and time.monotonic() < end:
            time.sleep(0.05)
        held = [(private / n).read_text() for n in RESTART_FILES]
        write_private(private / "rooms.toml", "a = 4444\n")     # yerkd's own write, outside: a rename, which takes the mount off with the old file
        for _ in range(2):                                      # the second finds each read-only still, and mounts nothing on it
            launcher.read_only_again(unit)
        (folder / "held").touch()
        while not (folder / workers.EXIT).exists() and time.monotonic() < end:
            time.sleep(0.1)
        assert (folder / "said.json").exists(), (folder / "err").read_text()[-900:]
    finally:
        workers.systemctl("stop", f"{unit}.service", timeout=60)
    said = json.loads((folder / "said.json").read_text())
    assert {"git", "tar", "shutil.copy", "shutil.move", "rm"} <= set(said["tried"]) == set(plain["tried"])
    for way, rows in plain["tried"].items():                    # plainly each one writes (a mount of its own over nothing, with a word on stderr)
        assert [(f, code, kept) for f, code, kept, _ in rows] == [(f, 0, False) for f in RESTART_FILES], (way, rows)
    for way, rows in said["tried"].items():
        assert [(f, code != 0, kept) for f, code, kept, _ in rows] == [(f, True, True) for f in RESTART_FILES], (way, rows)
    for name in ("the folder", "the folder above"):             # renamed, it would leave the three names free
        assert plain[name][0] == 0 and said[name][0] != 0 and "busy" in said[name][1], said[name]
    assert said["read"] == held == ["a = 1\n"] * 3
    assert said["after"] == ["a = 4444\n", [], "a = 4444\n", 1] and (private / "rooms.toml").read_text() == "a = 4444\n"
    assert said["free"] == plain["free"] == ["a = 7\n", "a = 7\n", "a = 1\nmore\n"] and said["commit"] == plain["commit"] == [0, ""]
    code, words, on, kept = said["branch"]                      # git says it could not, and is on the branch: the three as they were
    assert (code, on, kept) == (0, "other", list(RESTART_FILES)) and "unable to unlink old 'rooms.toml': Device or resource busy" in words
    assert plain["branch"][2:] == ["other", []]


def test_the_start_up_files_are_read_only_in_an_open_unit_and_their_folder_a_mount_of_its_own(tmp_path):
    """Each file by its name, jobs.toml and the texting files not among them; the folder, and each one above it that could be renamed."""
    home = tmp_path / "home"
    private, state = home / "deep" / "private", home / "state"
    folder = state / "workers" / "abc123"
    for d in (private, folder):
        d.mkdir(parents=True)
    for n in (*RESTART_FILES, *OTHERS):
        (private / n).write_text("a = 1\n")
    was = {p.name: p.stat().st_mtime_ns for p in private.iterdir()}
    before = workers.Systemd(state).sandbox(folder, {})[1::2]
    props = workers.Systemd(state, private=private).sandbox(folder, {})[1::2]
    mine = [p for p in props if p not in before]
    assert [p for p in mine if not p.startswith("BindPaths=")] == [f"ReadOnlyPaths=-{private / n}" for n in RESTART_FILES]
    assert mine[:3] == [f"BindPaths={d}" for d in (private, private.parent, home)]     # never a ReadWritePaths: under another one systemd drops it
    assert all(os.access(Path(p.removeprefix("BindPaths=")).parent, os.W_OK) for p in mine if p.startswith("BindPaths="))
    assert [p for p in props if p in before] == before          # the rest of the unit as it was
    assert {p.name: p.stat().st_mtime_ns for p in private.iterdir()} == was
    # an open unit's worker with no private folder given (a tool that asks only what runs), and one whose folder is gone: nothing more
    assert workers.Systemd(state, private=home / "gone").sandbox(folder, {})[1::2] == before


def test_a_hidden_unit_holds_them_too_should_anything_bind_that_folder_back(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    private, state = home / "private", home / "state"
    folder = state / "workers" / "abc123"
    folder.mkdir(parents=True)
    private.mkdir()
    (folder / "worker.json").write_text(json.dumps({"room": "r"}))
    props = workers.Systemd(state, home="hidden", private=private).sandbox(folder, {})[1::2]
    assert [p for p in props if str(private) in p] == [f"ReadOnlyPaths=-{private / n}" for n in RESTART_FILES]
    assert not list(private.iterdir())                          # nothing is made for a unit that does not see that folder


def test_one_that_is_not_there_yet_is_made_empty_so_that_no_program_can_make_it(tmp_path):
    private, state = tmp_path / "private", tmp_path / "state"
    (folder := state / "workers" / "abc123").mkdir(parents=True)
    private.mkdir()
    (private / "rooms.toml").write_text("a = 1\n")
    kept = tmp_path / "kept"
    kept.mkdir()
    (private / "accounts.toml").symlink_to(kept / "accounts.toml")              # a link that leads to nothing yet
    props = workers.Systemd(state, private=private).sandbox(folder, {})[1::2]
    assert [f"ReadOnlyPaths=-{private / n}" in props for n in RESTART_FILES] == [True] * 3
    assert (private / "yerkd.toml").read_bytes() == b"" and (private / "yerkd.toml").stat().st_mode & 0o777 == 0o600    # reads as none
    assert (kept / "accounts.toml").read_bytes() == b"" and (private / "rooms.toml").read_text() == "a = 1\n"
    # never in the example layer that ships with Yerk AI, which has no yerkd.toml: a reader's checkout stays as it is
    was = sorted(p.name for p in EXAMPLE_PRIVATE.iterdir())
    workers.Systemd(state, private=EXAMPLE_PRIVATE).sandbox(folder, {})
    assert sorted(p.name for p in EXAMPLE_PRIVATE.iterdir()) == was and "yerkd.toml" not in was


def test_a_private_folder_inside_the_state_folder_stays_read_only_whole(tmp_path):
    """A mount of its own there would open what the unit shuts."""
    state = tmp_path / "state"
    (private := state / "private").mkdir(parents=True)
    (folder := state / "workers" / "abc123").mkdir(parents=True)
    assert workers.Systemd(state, private=private).sandbox(folder, {}) == workers.Systemd(state).sandbox(folder, {})


def test_a_start_up_file_swapped_outside_is_read_only_again_in_each_open_unit_that_runs_and_in_no_other(setup, monkeypatch, caplog):  # noqa: F811
    """yerkd's own write swaps the file (write_private), and the mount each unit had on the old one goes with it. A file beside them says
    nothing, a worker still in line has no unit yet, and one the home is hidden from never saw the folder."""
    s, held = setup, []
    (private := s.tmp / "private").mkdir()
    for n in (*RESTART_FILES, *OTHERS):
        (private / n).write_text("a = 1\n")
    monkeypatch.setattr(s.units, "read_only_again", lambda unit: held.append(unit))

    async def seen(n: int) -> list[str]:
        end = time.monotonic() + 20
        while len(held) < n and time.monotonic() < end:
            await asyncio.sleep(0.01)
        await asyncio.gather(*w.tasks - {asyncio.current_task(), *keep})
        out, held[:] = held[:], []
        return out

    async def run():
        nonlocal w, keep
        w.begin(asyncio.get_running_loop())
        keep = set(w.tasks)                                     # the loop's own rounds, which never end
        runs = [await w.start("r", "FAKE sleep=30", account=a, stay=True) for a in ("one", "two")]
        waits = await w.start("r", "FAKE", account="one", stay=True)
        await asyncio.gather(*w.tasks - keep)
        spec = Path(runs[1]["staging"]) / "worker.json"
        spec.write_text(json.dumps({**json.loads(spec.read_text()), "people": True}))
        for n in OTHERS:
            write_private(private / n, "a = 2\n")
        for n in RESTART_FILES:
            write_private(private / n, "a = 2\n")
        first = await seen(3)
        monkeypatch.setattr(s.units, "read_only_again", lambda unit: held.append(unit) or (_ for _ in ()).throw(OSError("no bus")))
        write_private(private / "rooms.toml", "a = 3\n")
        failed = await seen(1)
        await w.reattach()                                      # a start of yerkd: one swapped while it was down
        again = await seen(1)
        for x in (waits, *runs):
            await w.stop(x["id"])
            await ended(s.ledger, x["id"], relay=False)
        return runs, first, failed, again
    w = workers.Workers(s.ledger, workers.Settings(root=s.tmp / "workers", per_account=1), s.accounts, Cooldowns(None), {"r": Busy()}, {"r": s.chan},
                        {"r": {"model": "m"}}, launcher=s.units, private=private)
    keep: set = set()
    runs, first, failed, again = asyncio.run(run())
    assert first == [runs[0]["unit"]] * 3 and failed == again == [runs[0]["unit"]]
    assert sum("could not be made read-only again in its unit (no bus)" in m for m in caplog.messages) == 2


def test_what_makes_it_read_only_again_enters_the_units_main_process_from_a_unit_of_its_own(monkeypatch, tmp_path):
    ran, pid = [], ["4242"]
    monkeypatch.setattr(workers, "systemctl", lambda *a, **k: subprocess.CompletedProcess(a, 0, f"{pid[0]}\n", ""))
    monkeypatch.setattr(workers.subprocess, "run", lambda cmd, **k: ran.append(cmd) or subprocess.CompletedProcess(cmd, code, "", "no such process\n"))
    launcher, code = workers.Systemd(tmp_path, private=tmp_path / "private"), 0
    launcher.read_only_again("yerk-worker-abc123")
    cut = ran[0].index(PY)
    assert ran[0][:2] == ["systemd-run", "--user"] and {"--wait", "--collect"} <= set(ran[0][:cut])
    assert ran[0][cut:] == [PY, "-I", "-S", "-c", workers.READ_ONLY, "4242", *(str(tmp_path / "private" / n) for n in RESTART_FILES)]
    compile(workers.READ_ONLY, "READ_ONLY", "exec")
    assert "$" not in workers.READ_ONLY                              # systemd rewrites one in a command's arguments
    code = 1
    with pytest.raises(OSError, match="systemd-run exited 1: no such process"):
        launcher.read_only_again("yerk-worker-abc123")
    pid[0], ran[:] = "0", []                                    # it ended meanwhile
    launcher.read_only_again("yerk-worker-abc123")
    workers.Systemd(tmp_path).read_only_again("yerk-worker-abc123")
    assert ran == []


def test_the_daemon_hands_its_private_folder_to_the_unit(tmp_path):
    from yerk_ai.daemon import Yerkd
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (tmp_path / "state").mkdir()
    y = Yerkd(private, tmp_path / "state")
    (folder := y.workers.conf.root / "abc123").mkdir(parents=True)
    props = y.workers.launcher.sandbox(folder, {})[1::2]
    assert [f"ReadOnlyPaths=-{private / n}" in props for n in RESTART_FILES] == [True] * 3 and f"BindPaths={private}" in props
    write_private(private / "rooms.toml", (text := (private / "rooms.toml").read_text()) + "\n# the daemon's own write, as before\n")
    assert (private / "rooms.toml").read_text().startswith(text)
