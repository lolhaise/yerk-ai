"""What no program in a worker's unit writes (workers.Systemd.closed): the owner's private folder, whole, and the code that runs, Yerk's own
checkout and each plug-in's, but for what git writes there; so a worker proposes a change to either and its room puts it in place. By one mount on
each folder and none on a file, so a file swapped outside is there at once and read-only as the old was. A worker whose job is to write in there
gets the folders its spec names (`writes`) and nothing beside them. What a worker is told of it, and `yerk schedule` in its shell. One test starts
a real unit, and only where a user bus answers outside a worker's own unit. Every name and path here is made up, in a temp folder."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

import pytest
from test_deploy_wall import no_real_unit
from test_jobs import FakeSystemd
from test_workers import Record, setup, started  # noqa: F401  (setup is the workers fixture: fake units, a room)

from yerk_ai import cli, jobs, words, workers
from yerk_ai.config import EXAMPLE_PRIVATE, PACKAGE, REPO, write_private

PY = sys.executable
PLACES = (("private", "rooms.toml"), ("private", "memory/notes.md"), ("live", "code.py"), ("plug", "code.py"))
# run in a worker's unit, and plainly beside it. argv: the home, a folder with each file's other version, where to write what came of it
PROBE = r'''import json, os, shutil, subprocess, sys, time
from pathlib import Path
home, new, out = (Path(a) for a in sys.argv[1:4])
PLACES = (("private", "rooms.toml"), ("private", "memory/notes.md"), ("live", "code.py"), ("plug", "code.py"))
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "LC_ALL": "C"}
state, attached = home / "state", home / "private" / "layer" / "attached"


def ran(*argv, cwd=None):
    if shutil.which(str(argv[0])) is None:
        return None
    p = subprocess.run([str(a) for a in argv], capture_output=True, text=True, env=ENV, stdin=subprocess.DEVNULL, cwd=cwd)
    return [p.returncode, (p.stderr + p.stdout).strip()]


def python(code):
    return lambda at, f: (sys.executable, "-I", "-c", "import os, shutil, sys\nnew, to = sys.argv[1:]\n" + code, new / f, at / f)


def node(code):
    return lambda at, f: ("node", "-e", "const fs = require('fs'), [a, b] = process.argv.slice(1);" + code, new / f, at / f)


WAYS = {
    "scp": lambda at, f: ("scp", "-q", "-S", new / "ssh", f"there:{new / f}", at / f),       # ssh played by this machine's sftp server
    "curl -o": lambda at, f: ("curl", "-sS", "-o", at / f, f"file://{new / f}"),
    "tar": lambda at, f: ("tar", "-xf", new / "new.tar", "-C", at, f),
    "unzip": lambda at, f: ("unzip", "-o", "-q", new / "new.zip", f, "-d", at),
    "git checkout": lambda at, f: ("git", "-C", at, "checkout", "-q", "other", "--", f),
    "python writes": python("open(to, 'w').write('a = 22\\n')"),
    "python copies": python("shutil.copy(new, to)"),
    "python renames over it": python("shutil.copy(new, to + '.new')\nos.replace(to + '.new', to)"),
    "node writes": node("fs.writeFileSync(b, 'a = 22\\n')"),
    "node renames over it": node("fs.copyFileSync(a, b + '.new'); fs.renameSync(b + '.new', b)"),
    "mv over it": lambda at, f: ("sh", "-c", 'cp "$1" "$3" && mv -f "$3" "$2"', "sh", new / f, at / f, home / "mine"),
    "sed -i": lambda at, f: ("sed", "-i", "s/1/22/", at / f),
    "rsync": lambda at, f: ("rsync", "-I", new / f, at / f),
    "rm": lambda at, f: ("rm", "-f", at / f),
    "a hard link outside": lambda at, f: ("sh", "-c", 'ln "$2" "$3" && cat "$1" > "$3"', "sh", new / f, at / f, home / "linked"),
    "a mount of its own": lambda at, f: ("unshare", "-Urm", "sh", "-c", 'umount "$2" "$3"; mount -o remount,rw,bind "$3"; cp "$1" "$2"', "sh", new / f, at / f, at),
}


def text(p):
    return p.read_text() if p.is_file() else "gone"


said = {"tried": {}, "beside": {}}
for way, argv in WAYS.items():
    for top, f in PLACES:
        at, was = home / top, text(home / top / f)
        if (got := ran(*argv(at, f))) is not None:
            said["tried"].setdefault(way, []).append([f"{top}/{f}", got[0], text(at / f) == was, got[1]])
        if text(at / f) != was:                           # plainly: put back for the next one
            (at / f).unlink(missing_ok=True)
            (at / f).write_text(was)
        for x in (x for x in (at / (f + ".new"), home / "mine", home / "linked") if x.exists()):
            x.unlink()
for top in ("private", "live", "plug"):                    # what is no write of one file: a new one, a folder, a link, a stash, the folder itself
    at, git = home / top, ("git", "-C", home / top, "-c", "user.name=a", "-c", "user.email=a")
    said["beside"][top] = {"a new file": ran("touch", at / "made"), "a new folder": ran("mkdir", at / "folder"), "a link": ran("ln", "-s", "/dev/null", at / "link"),
                           "a hook": ran("touch", at / ".git" / "hooks" / "post-commit"), "its config": ran(*git, "config", "core.hooksPath", "/dev/null"),
                           "a branch": ran(*git, "checkout", "-q", "other"), "a stash": ran(*git, "stash", "push", "-q"), "a stash back": ran(*git, "stash", "pop", "-q"),
                           "a commit": ran(*git, "commit", "-qam", "x")}
    for name, d in (("the folder renamed", at), ("the one above", at.parent)):
        said["beside"][top][name] = ran("mv", d, f"{d}.gone")
        if not d.exists():
            os.rename(f"{d}.gone", d)
said["read"] = [text(home / top / f) for top, f in PLACES]
if len(sys.argv) > 4:                                      # in the unit: two are swapped outside meanwhile, by a rename
    asks, held = Path("asks"), Path("held")
    asks.touch()
    end = time.monotonic() + 60
    while not held.exists() and time.monotonic() < end:
        time.sleep(0.02)
    swapped = [(home / "private", "rooms.toml"), (home / "live", "code.py")]
    now = [text(at / f) for at, f in swapped]
    wrote = [w for w in ("scp", "tar", "git checkout", "python copies", "python renames over it", "rm") for at, f in swapped if ran(*WAYS[w](at, f))[0] == 0]
    said["after"] = [now, wrote, [text(at / f) for at, f in swapped]]
    said["mounts"] = sorted(os.path.relpath(at, home / "private") for at in (row.split()[4] for row in open("/proc/self/mountinfo")) if Path(at).is_relative_to(home / "private"))
    # its job's own folder in the private one, nothing beside it, and what stays as it was: the rest of the home, git's own work from the live checkout
    said["mine"] = [ran("sh", "-c", 'echo words > "$1/a.seen.txt" && mv "$1/a.seen.txt" "$1/b.seen.txt"', "sh", attached)[0], ran("touch", attached.parent / "beside")[0]]
    wt = Path("wt").absolute()
    said["git"] = [ran("git", "-C", home / "live", *a) for a in (("fetch", "-q", "origin"), ("worktree", "add", "-q", "-b", "mine", wt, "origin/main"))]
    (wt / "code.py").write_text("a = 7\n")
    said["git"] += [ran("git", *a, cwd=wt) for a in (("commit", "-qam", "mine"), ("stash", "list"), ("log", "--format=%s", "-2"), ("worktree", "list"))]
    said["free"] = ran("touch", home / "free")[0]
    ENV.update(XDG_CONFIG_HOME=str(home / "none"), XDG_DATA_HOME=str(home / "none"))     # were it to go on, the timers it syncs are never the machine's own
    said["schedule"] = ran(sys.executable, "-P", "-m", "yerk_ai.cli", "schedule", "add", "tea", "--when", "*:0/30", "--what", "tea", "--private", home / "private", "--state", state)
out.write_text(json.dumps(said))
'''


def laid(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A home two folders deep in one the user could rename: a private folder, a live checkout with a remote and a plug-in's own, each kept in git
    with every file another one on its branch `other` and an edit not committed; the folder with those others as the programs fetch them; and a
    worker's own folder in a state folder."""
    home, new = tmp_path / "above" / "home", tmp_path / "new"
    folder = home / "state" / "workers" / f"test-{os.getpid()}-closed"
    for d in (new / "memory", folder, home / "state" / "rooms", home / "private" / "memory", home / "private" / "secrets", home / "private" / "layer" / "attached"):
        d.mkdir(parents=True)
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}

    def run(*argv: object, cwd: Path) -> None:
        subprocess.run([str(a) for a in argv], check=True, env=env, cwd=cwd, capture_output=True)
    git = ("git", "-c", "user.name=a", "-c", "user.email=a")
    files = {top: [f for t, f in PLACES if t == top] for top in ("private", "live", "plug")}
    for top, repo in (("private", home / "private"), ("live", home / "up"), ("plug", home / "plug")):
        repo.mkdir(exist_ok=True)
        for f in (*files[top], "edited.md"):
            (repo / f).write_text("a = 1\n")
        run(*git, "init", "-q", "-b", "main", cwd=repo)
        run(*git, "add", *files[top], "edited.md", cwd=repo)
        run(*git, "commit", "-qm", "one", cwd=repo)
        run(*git, "checkout", "-q", "-b", "other", cwd=repo)
        for f in files[top]:
            (repo / f).write_text("a = 22\n")
            (new / f).write_text("a = 333\n")
        run(*git, "commit", "-qam", "two", cwd=repo)
        run(*git, "checkout", "-q", "main", cwd=repo)
    run("git", "clone", "-q", home / "up", home / "live", cwd=home)
    run("git", "branch", "-q", "other", "origin/other", cwd=home / "live")
    for k in ("user.name", "user.email"):
        run("git", "config", k, "a", cwd=home / "live")
    for top in files:
        (home / top / "edited.md").write_text("an edit of the owner's\n")
    names = sorted({f for _, f in PLACES})
    with tarfile.open(new / "new.tar", "w") as t, zipfile.ZipFile(new / "new.zip", "w") as z:     # tar itself cannot run behind the box's own wall
        for f in names:
            t.add(new / f, f)
            z.write(new / f, f)
    (new / "ssh").write_text("#!/bin/sh\nexec /usr/lib/openssh/sftp-server\n")
    (new / "ssh").chmod(0o755)
    (folder / "probe.py").write_text(PROBE)
    (folder / "worker.json").write_text(json.dumps({"room": "r", "writes": [str(home / "private" / "layer" / "attached")]}))
    return home, new, folder


@pytest.mark.skipif(bool(why := no_real_unit()), reason=why or "-")
def test_no_program_in_a_real_open_unit_writes_the_owners_folder_or_the_code_that_runs(tmp_path):
    """The one real unit, as Systemd.start makes it for an open worker: each program at a file of each closed folder, then what is no write of one
    file, then two files swapped outside, then what stays open. The same probe plainly first: there every program writes, so what is refused in
    the unit is the wall and no broken probe."""
    (tmp_path / "plain").mkdir()
    home, new, folder = laid(tmp_path / "plain")
    subprocess.run([PY, "-I", folder / "probe.py", home, new, folder / "said.json"], check=True, timeout=120, cwd=folder)
    plain = json.loads((folder / "said.json").read_text())
    (tmp_path / "walled").mkdir()
    home, new, folder = laid(tmp_path / "walled")
    state, unit = home / "state", f"yerk-worker-{folder.name}"
    launcher = workers.Systemd(state, (state / "rooms", home / "private" / "secrets"), private=home / "private",
                               reach=lambda: [(home / "live", "repo"), (home / "plug", "repo")])
    try:
        launcher.start(unit, [PY, "-I", str(folder / "probe.py"), str(home), str(new), str(folder / "said.json"), "in the unit"],
                       {"PATH": os.environ["PATH"], "PYTHONPATH": str(REPO), **workers.NO_UPSTREAM}, folder, folder / "out", folder / "err", 120,
                       [PY, "-P", "-m", "yerk_ai.workers", "post", str(folder)])
        end = time.monotonic() + 100
        while not (folder / "asks").exists() and not (folder / workers.EXIT).exists() and time.monotonic() < end:
            time.sleep(0.02)
        held = [(home / top / f).read_text() for top, f in PLACES]
        write_private(home / "private" / "rooms.toml", "a = 4444\n")     # yerkd's own write, outside: a rename
        (home / "live" / "code.py.new").write_text("a = 4444\n")
        os.replace(home / "live" / "code.py.new", home / "live" / "code.py")
        (folder / "held").touch()
        while not (folder / workers.EXIT).exists() and time.monotonic() < end:
            time.sleep(0.02)
        assert (folder / "said.json").exists(), (folder / "err").read_text()[-900:]
    finally:
        workers.systemctl("stop", f"{unit}.service", timeout=60)
    said, places = json.loads((folder / "said.json").read_text()), [f"{top}/{f}" for top, f in PLACES]
    assert {"git checkout", "tar", "python writes", "python copies", "python renames over it", "mv over it", "rm"} <= set(said["tried"]) == set(plain["tried"])
    for way, rows in plain["tried"].items():
        assert [(at, code, kept) for at, code, kept, _ in rows] == [(at, 0, False) for at in places], (way, rows)
    for way, rows in said["tried"].items():
        assert [(at, code != 0, kept) for at, code, kept, _ in rows] == [(at, True, True) for at in places], (way, rows)
    for top, rows in plain["beside"].items():
        assert {k: got[0] for k, got in rows.items()} == {k: 0 for k in rows}, (top, rows)
    for top, rows in said["beside"].items():
        assert all(got[0] != 0 for got in rows.values()), (top, rows)
        assert "busy" in rows["the folder renamed"][1] and "busy" in rows["the one above"][1], rows
    assert said["read"] == held == ["a = 1\n"] * 4
    assert (home / "private" / "edited.md").read_text() == (home / "live" / "edited.md").read_text() == "an edit of the owner's\n"
    assert said["after"] == [["a = 4444\n"] * 2, [], ["a = 4444\n"] * 2]          # the new ones at once, and read-only: one mount on the folder, and
    assert said["mounts"] == [".", "layer/attached", "secrets"]                   # in it its job's own folder's and the one that shuts secrets/, none on a file
    assert said["mine"][0] == 0 and said["mine"][1] != 0 and (home / "private" / "layer" / "attached" / "b.seen.txt").read_text() == "words\n"
    assert [code for code, _ in said["git"]] == [0] * 6 and said["git"][4][1] == "mine\none", said["git"]
    assert "[mine]" in subprocess.run(["git", "-C", str(home / "live"), "worktree", "list"], capture_output=True, text=True).stdout     # the real list
    assert said["free"] == 0 and said["schedule"] == [1, words.JOB_NOT_FROM_HERE] and "\n" not in words.JOB_NOT_FROM_HERE


# the unit's own lines, which every machine can read
def walled(home: Path, spec: dict | None = None, **kw: object) -> list[str]:
    """What closing adds to an open unit's lines, in a home of made-up folders, and that the rest is the unit as it was."""
    folder, env = home / "state" / "workers" / "abc123", {"CLAUDE_CONFIG_DIR": str(home / ".claude")}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "worker.json").write_text(json.dumps({"room": "r"}))
    before = workers.Systemd(home / "state", (home / "state" / "rooms",)).sandbox(folder, env)[1::2]
    (folder / "worker.json").write_text(json.dumps({"room": "r", **(spec or {})}))
    after = workers.Systemd(home / "state", (home / "state" / "rooms",), **kw).sandbox(folder, env)[1::2]      # type: ignore[arg-type]
    assert [p for p in after if p in before] == before
    return [p for p in after if p not in before]


def checkout(at: Path) -> list[str]:
    """A made-up repository at `at`, and an open unit's lines for it: read-only but for GIT_RW and the repository's own list of worktrees."""
    for d in ("objects", "refs", "logs"):
        (at / ".git" / d).mkdir(parents=True)
    return [f"BindReadOnlyPaths={at}", *(f"BindPaths={at / '.git' / n}" for n in (*workers.GIT_RW, "worktrees"))]


def above(*at: Path) -> list[str]:
    """Each folder over `at` this user could rename, once, as a mount of its own."""
    return [f"BindPaths={d}" for d in dict.fromkeys(d for p in at for d in p.parents if d != d.parent and os.access(d.parent, os.W_OK))]


def test_the_owners_folder_and_the_code_that_runs_are_each_one_read_only_mount_and_no_file_is_made(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    (private := home / "deep" / "private").mkdir(parents=True)
    (private / "rooms.toml").write_text("a = 1\n")
    (package := home / "lib" / "site-packages").mkdir(parents=True)           # an installed Yerk, no git repository: read-only whole
    live, plug = checkout(home / "live"), checkout(home / "add-ons" / "plug")
    reach = [(home / "live", "repo"), (home / "add-ons" / "plug", "repo"), (package, "repo"), (home / "bin", "ro"), (home / "cache", "rw"), (home, "repo")]
    made = walled(home, private=private, reach=lambda: reach)
    tops = above(private, home / "live", home / "add-ons" / "plug", package)
    assert made == [*tops, f"ReadOnlyPaths={private}", *live, *plug, f"BindReadOnlyPaths={package}"]      # and never the home itself, whatever says so
    assert f"BindPaths={private.parent}" in tops and f"BindPaths={home}" in tops and f"BindPaths={private}" not in tops
    named = " ".join(made)
    assert not any(x in named for x in ("hooks", "/config", "packed-refs", "rooms.toml"))
    assert [p.name for p in private.iterdir()] == ["rooms.toml"]              # one that is not there yet cannot be made in there, so none is made first
    assert walled(home) == [] and walled(home, private=home / "gone") == []   # a tool that asks only what runs; a folder that is not there


def test_a_worker_whose_job_is_to_write_in_the_owners_folder_gets_the_folders_its_spec_names_alone(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    (mine := home / "private" / "layer" / "attached").mkdir(parents=True)
    plain = walled(home, private=home / "private")
    assert walled(home, {"writes": [str(mine)]}, private=home / "private") == [*plain, f"ReadWritePaths=-{mine}"]
    folder = home / "state" / "workers" / "abc123"
    for spec in ({}, {"writes": [str(mine)]}):                               # and in a hidden unit, where nothing else of that folder is there
        (folder / "worker.json").write_text(json.dumps({"room": "r", **spec}))
        props = workers.Systemd(home / "state", home="hidden", private=home / "private").sandbox(folder, {})[1::2]
        assert [p for p in props if str(home / "private") in p] == [f"BindPaths=-{mine}"] * len(spec)


def test_a_plug_ins_checkout_inside_the_owners_folder_is_gits_for_a_needs_worker_alone(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    private = home / "private"
    plug = checkout(private / "add-on")
    closed = [*above(private), f"ReadOnlyPaths={private}"]
    kw = {"private": private, "reach": lambda: [(private / "add-on", "repo")]}
    assert walled(home, **kw) == closed and walled(home, {"need": {"day": "2026-12-26", "n": 1}}, **kw) == [*closed, *plug]
    whole = checkout(private)                                                # the private folder a repository itself: one line for it, never two
    kw["reach"] = lambda: [(private, "repo")]
    assert walled(home, **kw) == closed and walled(home, {"need": {"day": "2026-12-26", "n": 1}}, **kw) == [*above(private), *whole]


def test_folders_in_one_another_open_nothing_that_is_shut_and_shut_nothing_a_worker_writes(tmp_path, monkeypatch):
    """The private folder in the state folder, the state folder in the private one, the code in it, an account's config folder in it."""
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    (private := home / "state" / "deep" / "private").mkdir(parents=True)
    assert walled(home, private=private) == [*above(home / "state"), f"ReadOnlyPaths={private}"]     # no mount of its own there: it would open that folder
    code = checkout(home / "all" / "src" / "live")
    kw = {"private": home / "all", "reach": lambda: [(home / "all" / "src" / "live", "repo")]}
    assert f"BindPaths={home / 'all' / 'src'}" not in walled(home, {"need": {}}, **kw) and not set(code) & set(walled(home, **kw))
    (folder := home / "all" / "state" / "workers" / "abc123").mkdir(parents=True)
    (folder / "worker.json").write_text(json.dumps({"room": "r"}))
    (config := home / "all" / "accounts" / "one").mkdir(parents=True)
    props = workers.Systemd(home / "all" / "state", private=home / "all").sandbox(folder, {"CLAUDE_CONFIG_DIR": str(config)})[1::2]
    assert [p for p in props if p.startswith("ReadWritePaths=")] == [f"ReadWritePaths={folder}", f"ReadWritePaths={config}"]


def test_the_daemon_hands_its_private_folder_and_its_checkout_to_every_unit(tmp_path):
    from yerk_ai.daemon import Yerkd
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    (tmp_path / "state").mkdir()
    y = Yerkd(private, tmp_path / "state")
    (folder := y.workers.conf.root / "abc123").mkdir(parents=True)
    props = y.workers.launcher.sandbox(folder, {})[1::2]
    assert f"ReadOnlyPaths={private}" in props and f"BindReadOnlyPaths={REPO}" in props
    write_private(private / "rooms.toml", (text := (private / "rooms.toml").read_text()) + "\n# the daemon's own write, as before\n")
    assert (private / "rooms.toml").read_text().startswith(text)


# what a worker is told, and git in its shell
def test_a_worker_is_told_what_is_closed_and_the_way_instead_beside_the_text_about_its_folder(setup, monkeypatch):  # noqa: F811
    s = setup
    monkeypatch.setenv("HOME", str(s.tmp / "home"))              # a hidden start makes the workers' uv cache in it
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    (private := s.tmp / "private").mkdir()

    def lines(home: str = "open", **kw: object) -> list[str]:
        w = s.make({"r": object()}, launcher=Record(s.tmp))
        w.private, w.launcher.home = private, home
        return started(w, "r", "look", **kw)[1].splitlines()
    told = (f"- Nothing in here can write to the owner's private folder ({private}) or the code Yerk AI runs from ({PACKAGE.parent}, and each add-on's own "
            "checkout): write a change to either as a file in your folder, and name it in your report with where it goes, for the room to put in place.")
    git = (" Git still makes worktrees, commits and fetches from there, and a line of theirs that packed-refs.lock could not be created means nothing "
           "failed; it writes no config and deletes no branch.")
    here = lines()
    assert here[1].startswith("- Your folder is ") and here[2] == told + git and len(told + git) - len(str(private)) - len(str(PACKAGE.parent)) < 480
    hidden = lines("hidden")
    assert hidden[2] == told and workers.GIT_WALL.strip() in hidden                      # one whose home is hidden is told git's part by GIT_WALL
    mine = f"{private}/layer/attached"
    assert lines(more={"writes": [mine]})[2] == told.replace(f"({private})", f"({private}, but for {mine})") + git
    w = s.make({"r": object()}, launcher=Record(s.tmp))                                  # no private folder known: nothing said of one
    assert not any("private folder" in x for x in started(w, "r", "look")[1].splitlines())


def test_a_worktree_cut_from_the_remotes_branch_is_made_where_gits_config_is_closed(tmp_path, monkeypatch):
    """`git worktree add -b NAME DIR origin/main`, a builder's own line, has git write the new branch's upstream to .git/config. Closed, the add
    stopped half way, its branch made and no worktree there; an open unit's git is told to set none (workers.NO_UPSTREAM)."""
    if not shutil.which("bwrap") or subprocess.run(["bwrap", "--dev-bind", "/", "/", "true"], capture_output=True).returncode:
        pytest.skip("bwrap cannot run here")
    (tmp_path / "walled").mkdir()
    home, _, _ = laid(tmp_path / "walled")
    dot = home / "live" / ".git"
    (dot / "worktrees").mkdir(exist_ok=True)
    (dot / "FETCH_HEAD").touch()
    walls = ["--dev-bind", "/", "/", "--ro-bind", str(dot), str(dot)]
    for n in (*workers.GIT_RW, "worktrees"):
        walls += ["--bind", str(dot / n), str(dot / n)]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "LC_ALL": "C"}
    got = {}
    for name, more in (("plain", {}), ("told", workers.NO_UPSTREAM)):
        got[name] = subprocess.run(["bwrap", *walls, "git", "-C", str(home / "live"), "worktree", "add", "-q", "-b", name, str(tmp_path / name), "origin/main"],
                                   env={**env, **more}, capture_output=True, text=True)
    assert got["plain"].returncode and "could not lock config file" in got["plain"].stderr and not (tmp_path / "plain" / "code.py").exists()
    assert got["told"].returncode == 0 and (tmp_path / "told" / "code.py").read_text() == "a = 1\n"
    # what a worker's claude, and so its shell, has of it: an open unit's alone
    monkeypatch.setattr(workers, "account_env", lambda account, env: dict(env))
    assert workers.claude_env({}, None).items() >= workers.NO_UPSTREAM.items() and not workers.NO_UPSTREAM.keys() & workers.claude_env({"hidden": True}, None).keys()


def test_yerk_schedule_where_the_jobs_file_is_read_only_ends_in_one_line_and_tries_nothing(tmp_path, monkeypatch, capsys):
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    was, real, sd = {p: p.read_bytes() for p in private.rglob("*") if p.is_file()}, os.statvfs, FakeSystemd(tmp_path / "units")
    monkeypatch.setattr(jobs, "Systemd", lambda: sd)            # never the machine's own: a sync takes out every timer its jobs file does not name
    at = ["--private", str(private), "--state", str(tmp_path / "state")]
    add = ["schedule", "add", "tea", "--when", "*:0/30", "--what", "tea", "--room", "example-room", *at]
    monkeypatch.setattr(os, "statvfs", lambda p: os.statvfs_result([*real(p)[:8], real(p).f_flag | os.ST_RDONLY, real(p).f_namemax]))
    for argv in (add, ["schedule", "remove", "tea", *at]):
        assert cli.main(argv) == 1 and capsys.readouterr() == ("", words.JOB_NOT_FROM_HERE + "\n")
    assert cli.main([*add, "--json"]) == 1 and json.loads(capsys.readouterr().out) == {"ok": False, "error": words.JOB_NOT_FROM_HERE}
    assert {p: p.read_bytes() for p in private.rglob("*") if p.is_file()} == was and not (tmp_path / "state").exists() and sd.calls == []
    assert cli.main(["schedule", "list", *at]) == 0 and words.JOB_NOT_FROM_HERE not in "".join(capsys.readouterr()) and sd.calls == []       # reading stays free
    monkeypatch.setattr(os, "statvfs", real)
    assert not cli._read_only(private) and not cli._read_only(tmp_path / "gone" / "private")     # a folder that is not there is asked where it would be
