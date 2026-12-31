"""Checks that a hidden worker's git is its own and that only its one branch comes back ([workers] git "own": owngit.py, workers.Systemd._own, Workers._back).
Its unit has a git folder made for it over each repository's .git, the one part of it that it writes; its stop step packs what it committed into a
bundle, inside its wall; and the daemon takes the one branch the worker's job is to hand back, or none, with a line that says why.

No unit runs here: `inside` puts a repository's .git where the unit's mounts would have the worker's, and the mounts are held as the launcher writes them.
Every repository, need and file is made up."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import shutil
import signal
import stat
import subprocess
from pathlib import Path

import pytest

from test_needs import ASK, need
from test_needs_pipeline import GREEN, SLUG, pipe, row, staged  # noqa: F401  (pipe: a fixture)
from test_pictures import Units

from yerk_ai import daemon, needs, owngit, pipeline, words, workers
from yerk_ai.accounts import Account, store_token
from yerk_ai.config import EXAMPLE_PRIVATE, YERKD_WORDS

NEED = {"day": "2026-01-02", "n": 1}
BRANCH = "need-2026-01-02-1"
RUNS = ("core.fsmonitor", "core.sshCommand", "core.pager", "alias.log", "alias.bundle", "alias.fetch", "credential.helper", "gpg.program", "uploadpack.packObjectsHook")


@pytest.fixture(autouse=True)
def plain_git(monkeypatch):
    """git by the made-up repositories' own config alone, never by the machine's."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("WHERE", raising=False)


def git(at: Path, *args: str, ok: bool = True) -> str:
    p = subprocess.run(["git", "-C", str(at), *args], capture_output=True, text=True)
    assert not ok or p.returncode == 0, (args, p.stderr)
    return p.stdout.strip()


def commit(tree: Path, name: str, text: str = "a made-up line\n") -> str:
    (tree / name).write_text(text)
    git(tree, "add", name)
    git(tree, "commit", "-q", "-m", f"adds {name}")
    return git(tree, "rev-parse", "HEAD")


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """A repository as an install's is, once for the file: main, another's branch, a tag, an origin with a HEAD, a name to commit under."""
    top = tmp_path_factory.mktemp("made")
    repo = top / "yerk-ai"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Example Builder")
    git(repo, "config", "user.email", "builder-placeholder")
    commit(repo, "a.txt")
    git(repo, "branch", "others")
    git(repo, "tag", "-a", "v1", "-m", "a made-up tag")
    subprocess.run(["git", "clone", "-q", "--bare", str(repo), str(top / "origin.git")], check=True, capture_output=True)
    git(repo, "remote", "add", "origin", str(top / "origin.git"))
    git(repo, "fetch", "-q", "origin")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    return repo


def copy(made: Path, to: Path) -> Path:
    shutil.copytree(made, to, symlinks=True)
    return to


def reading(repo: Path) -> dict[str, str]:
    """Every file of a repository's .git, by what it holds."""
    return {str(p.relative_to(repo / ".git")): hashlib.sha256(p.read_bytes()).hexdigest() for p in (repo / ".git").rglob("*") if p.is_file()}


def moved(was: dict[str, str], repo: Path) -> set[str]:
    """What of it differs now, a new pack as one name."""
    now = reading(repo)
    return {"a pack" if k.startswith("objects/pack/") else k for k in was.keys() | now.keys() if was.get(k) != now.get(k)}


def record(tmp_path: Path, wid: str = "abc123", **spec) -> Path:
    """A hidden worker's record as its launch leaves it."""
    (d := tmp_path / "workers" / wid).mkdir(parents=True)
    (d / "worker.json").write_text(json.dumps({"room": "r", "hidden": True, "git": "own", "need": NEED, **spec}))
    return d


@contextlib.contextmanager
def inside(d: Path, *repos: Path):
    """What the unit of the worker whose record is `d` sees, with no unit: over each repository's .git the worker's own folder, and the repository's
    objects where that folder looks for them. Whatever git runs meanwhile reads WHERE, which nothing out here has."""
    for repo in repos:
        own, live = owngit.at(d, repo), repo.with_name(f"{repo.name}.live")
        (repo / ".git").rename(live)
        (repo / ".git").symlink_to(own)
        owngit.objects(own).rmdir()
        owngit.objects(own).symlink_to(live / "objects")
    os.environ["WHERE"] = "unit"
    try:
        yield
    finally:
        del os.environ["WHERE"]
        for repo in repos:
            own, live = owngit.at(d, repo), repo.with_name(f"{repo.name}.live")
            (repo / ".git").unlink()
            live.rename(repo / ".git")
            owngit.objects(own).unlink()
            owngit.objects(own).mkdir()


def left(d: Path, repo: Path) -> Path:
    """The bundle its stop step leaves for `repo`."""
    return owngit.at(d, repo) / owngit.BACK


def built(tmp_path: Path, made: Path, *files: str, branch: str = BRANCH) -> tuple[Path, Path, str]:
    """A repository and the record of a worker that committed `files` on `branch` in its own git and ended: (repo, record, its head)."""
    repo, d = copy(made, tmp_path / "yerk-ai"), record(tmp_path)
    owngit.make(d, repo)
    with inside(d, repo):
        git(repo, "worktree", "add", "-q", str(d / "wt"), "-b", branch, "main")
        head = [commit(d / "wt", f) for f in files or ("b.txt",)][-1]
        assert owngit.pack(d) == []
    return repo, d, head


# the unit
def unit_of(tmp_path: Path, made: Path, **more) -> tuple[Path, Path, list[str]]:
    """A repository and a need's worker's unit, as the launcher writes its lines."""
    repo, d = copy(made, tmp_path / "yerk-ai"), record(tmp_path)
    s = workers.Systemd(tmp_path, (), workers.MEMORY_MAX, more.pop("home", "needs"), lambda: [(repo, "repo")], **more)
    return repo, d, s.sandbox(d, {})[1::2]


def test_a_hidden_unit_writes_nothing_of_a_repositorys_git_but_a_folder_of_its_own_in_its_place(tmp_path, made):
    repo, d, props = unit_of(tmp_path, made)
    own, dot = owngit.at(d, repo), repo / ".git"
    was = reading(repo)
    assert [p for p in props if str(repo) in p.partition("=")[2]] == [
        f"BindReadOnlyPaths={repo}", f"BindPaths={own}:{dot}", f"BindReadOnlyPaths={dot / 'objects'}:{owngit.objects(own)}"]
    assert [p for p in props if p.startswith("BindPaths=") and ".git" in p] == [f"BindPaths={own}:{dot}"]        # the one part it writes
    # what the daemon goes by, and what a stop step's mounts are made from again, stands in a folder the unit cannot write
    assert f"ReadOnlyPaths={d / owngit.GITS}" in props and own.parent == d / owngit.GITS and stat.S_IMODE((d / owngit.GITS).stat().st_mode) == 0o700
    assert (own / "objects" / "info" / "alternates").read_text() == f"{owngit.objects(own)}\n"
    assert not any(p.is_file() for p in (own / "objects").rglob("*") if p.name != "alternates") and list(owngit.objects(own).iterdir()) == []
    assert moved(was, repo) == set() and not (dot / "FETCH_HEAD.lock").exists()


def test_a_git_folder_no_unit_writes_is_there_for_a_hidden_worker_that_is_shown_no_repository_too(tmp_path):
    # its end reads what stands in it (owngit.take), so what stands in it is never the worker's
    d = record(tmp_path)
    props = workers.Systemd(tmp_path, (), workers.MEMORY_MAX, "needs", list).sandbox(d, {})[1::2]
    assert f"ReadOnlyPaths={d / owngit.GITS}" in props and list((d / owngit.GITS).iterdir()) == []


@pytest.mark.parametrize("how", ["shared", "open", "people"])
def test_shared_an_open_unit_and_a_room_with_peoples_worker_are_as_they_were_with_no_git_folder(tmp_path, made, how):
    if how == "people":
        repo, d = copy(made, tmp_path / "yerk-ai"), record(tmp_path, people=True)
        props = workers.Systemd(tmp_path, (), workers.MEMORY_MAX, "hidden", lambda: [(repo, "repo")]).sandbox(d, {})[1::2]
        assert not any(str(repo) in p for p in props)
    else:
        repo, d, props = unit_of(tmp_path, made, **({"git": "shared"} if how == "shared" else {"home": "open"}))
        binds = [f"BindPaths={repo / '.git' / n}" for n in (*workers.GIT_RW, *(["worktrees"] if how == "open" else []))]
        assert [p for p in props if p.startswith("BindPaths=") and ".git" in p] == binds
    assert not (d / owngit.GITS).exists() and not any(owngit.GITS == Path(p.partition("=")[2]).name for p in props)


def test_the_git_setting_reads_and_a_misspelt_one_stops_yerkd(tmp_path):
    assert workers.settings(tmp_path, {}).git == "own" == workers.Systemd().git
    assert [workers.settings(tmp_path, {"git": g}).git for g in workers.GITS] == ["own", "shared"] and "git" in YERKD_WORDS["workers"]
    for bad in ("Own", "", "private"):
        with pytest.raises(SystemExit, match=r"^yerkd.toml: \[workers\] git must be one of own, shared, not "):
            workers.settings(tmp_path, {"git": bad})
    for git_ in workers.GITS:                                         # and the daemon hands it to its launcher
        (tmp_path / git_).mkdir()
        (private := tmp_path / git_ / "private").symlink_to(EXAMPLE_PRIVATE)
        conf = workers.settings(tmp_path / git_, {"git": git_})
        w = workers.Workers(None, conf, [], None, {}, {}, {}, state=tmp_path / git_, private=private)  # type: ignore[arg-type]
        assert w.launcher.git == git_


# the folder
def test_its_git_folder_has_the_refs_as_they_stand_and_of_the_config_only_what_a_commit_and_a_fetch_need(tmp_path, made):
    repo, d = copy(made, tmp_path / "yerk-ai"), record(tmp_path)
    for key in RUNS:
        git(repo, "config", key, "/a/made-up/program")
    for key, value in (("core.hooksPath", "/a/made-up/folder"), ("http.extraHeader", "a made-up login"), ("include.path", "/a/made-up/config"),
                       ("url.x.insteadOf", "y"), ("branch.main.remote", "origin"), ("remote.other.url", "/elsewhere")):
        git(repo, "config", key, value)
    git(repo, "config", "user.name", 'Example "B" \\ Builder')
    (repo / ".git" / "hooks").mkdir(exist_ok=True)
    (repo / ".git" / "hooks" / "post-commit").write_text("#!/bin/sh\n")
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "exclude").write_text("kept-out.txt\n")
    was, refs = reading(repo), git(repo, "for-each-ref")
    own = owngit.make(d, repo)
    assert moved(was, repo) == set() and owngit.make(d, repo) == own
    assert sorted(set(git(d, "config", "--file", str(own / "config"), "--name-only", "--list").splitlines())) == sorted([
        "core.bare", "core.filemode", "core.logallrefupdates", "core.repositoryformatversion", "remote.origin.fetch", "remote.origin.url", "user.email", "user.name"])
    assert not (own / "hooks").exists() and "made-up" not in (own / "config").read_text()
    with inside(d, repo):
        assert git(repo, "for-each-ref") == refs and git(repo, "symbolic-ref", "refs/remotes/origin/HEAD") == "refs/remotes/origin/main"
        assert git(repo, "symbolic-ref", "HEAD") == "refs/heads/main" and git(repo, "config", "user.name") == 'Example "B" \\ Builder'
        assert git(repo, "status", "--porcelain") == "" and git(repo, "worktree", "list").count("\n") == 0       # the checkout as it is, no file "deleted"
        (repo / "kept-out.txt").write_text("not for a commit\n")
        assert git(repo, "status", "--porcelain") == ""
        assert git(repo, "fsck", "--full", "--no-dangling") == ""


@pytest.mark.parametrize("kind", ["sha256", "reftable", "shallow", "detached", "no commit yet"])
def test_a_repository_of_another_format_hands_back_its_branch_all_the_same(tmp_path, kind):
    repo, d = tmp_path / "yerk-ai", record(tmp_path)
    form = {"sha256": ["--object-format=sha256"], "reftable": ["--ref-format=reftable"]}.get(kind, [])
    if subprocess.run(["git", "init", "-q", "-b", "main", *form, str(repo)], capture_output=True).returncode:
        pytest.skip("this git makes no such repository")
    git(repo, "config", "user.name", "Example Builder")
    git(repo, "config", "user.email", "builder-placeholder")
    if kind != "no commit yet":
        commit(repo, "a.txt")
    if kind == "shallow":
        commit(repo, "b.txt")
        repo = tmp_path / "clone" / "yerk-ai"
        git(tmp_path, "clone", "-q", "--depth", "1", f"file://{tmp_path / 'yerk-ai'}", str(repo))
        git(repo, "config", "user.name", "Example Builder")
        git(repo, "config", "user.email", "builder-placeholder")
    if kind == "detached":
        git(repo, "checkout", "-q", "--detach")
    own = owngit.make(d, repo)
    assert ("extensions.objectformat" in git(d, "config", "--file", str(own / "config"), "--list")) == (kind == "sha256")
    with inside(d, repo):
        assert git(repo, "status", "--porcelain") == "" and "refstorage" not in (own / "config").read_text()
        new = ["--orphan", "-b", BRANCH, str(d / "wt")] if kind == "no commit yet" else ["-b", BRANCH, str(d / "wt"), "HEAD"]
        git(repo, "worktree", "add", "-q", *new)
        head = commit(d / "wt", "c.txt")
        assert owngit.pack(d) == []
    assert owngit.take(d, {BRANCH}, []) == ([], {str(repo): head}) and git(repo, "rev-parse", BRANCH) == head


def test_a_repository_git_cannot_read_starts_no_worker_on_half_of_it(tmp_path, made):
    repo, d = copy(made, tmp_path / "yerk-ai"), record(tmp_path)
    (repo / ".git" / "config").write_text("[core\n")
    with pytest.raises(OSError, match="^git could not read yerk-ai: "):
        owngit.make(d, repo)
    assert not owngit.at(d, repo).exists()


# what comes back
def test_whatever_it_tidies_moves_deletes_or_leaves_in_its_git_the_repository_has_its_one_branch_more_and_nothing_else(tmp_path, made):
    repo, d = copy(made, tmp_path / "yerk-ai"), record(tmp_path)
    (extra := tmp_path / "extra").mkdir()                             # another's commit no ref holds, and a file only staged: what a prune takes first
    git(repo, "worktree", "add", "-q", "--detach", str(extra / "t"), "main")
    loose = commit(extra / "t", "loose.txt")
    (extra / "t" / "staged.txt").write_text("staged alone\n")
    git(extra / "t", "add", "staged.txt")
    git(tmp_path, "clone", "-q", str(made.parent / "origin.git"), str(tmp_path / "ahead"))
    git(tmp_path / "ahead", "config", "user.name", "Another")
    git(tmp_path / "ahead", "config", "user.email", "another-placeholder")
    ahead = commit(tmp_path / "ahead", "newer.txt")
    git(repo, "config", "remote.origin.url", str(tmp_path / "ahead"))
    was, wts = reading(repo), git(repo, "worktree", "list")
    owngit.make(d, repo)
    with inside(d, repo):
        wt = d / "wt"
        git(repo, "worktree", "add", "-q", str(wt), "-b", BRANCH, "main")
        commit(wt, "b.txt")
        git(repo, "fetch", "-q", "origin")
        git(wt, "merge", "-q", "--no-edit", "origin/main")
        git(wt, "config", "user.name", "Somebody Else")
        head = commit(wt, "c.txt")
        git(wt, "tag", "scratch")
        git(repo, "branch", "-q", "-D", "others")
        git(repo, "branch", "tidied", "main")                         # one at an old commit has nothing to bring
        git(repo, "update-ref", "refs/remotes/origin/main", head)
        for tidying in (("gc", "--quiet", "--prune=now"), ("prune", "--expire=now"), ("repack", "-adq"), ("worktree", "prune")):
            git(repo, *tidying)
        (repo / ".git" / "refs" / "heads" / "notes.txt").write_text("no ref at all\n")
        assert owngit.pack(d) == []
    assert owngit.take(d, {BRANCH}, []) == ([], {str(repo): head})
    assert moved(was, repo) == {f"refs/heads/{BRANCH}", f"logs/refs/heads/{BRANCH}", "a pack"} and git(repo, "worktree", "list") == wts
    assert git(repo, "rev-parse", BRANCH) == head and git(repo, "merge-base", "--is-ancestor", ahead, BRANCH) == ""
    assert git(repo, "cat-file", "-t", loose) == "commit" and git(extra / "t", "status", "--porcelain") == "A  staged.txt"
    assert git(repo, "fsck", "--full", "--no-dangling") == "" and git(repo, "tag") == "v1" and not list((d / owngit.GITS).glob("*.bundle"))


def test_a_fix_moves_the_branch_on_and_a_second_worker_beside_it_brings_its_own(tmp_path, made):
    repo, first, head = built(tmp_path, made)
    assert owngit.take(first, {BRANCH}, []) == ([], {str(repo): head})
    fix, other = record(tmp_path, "fix001"), record(tmp_path, "two002")
    for d, args in ((fix, (BRANCH,)), (other, ("-b", "need-2026-01-02-2", "main"))):         # both start before either ends
        owngit.make(d, repo)
        with inside(d, repo):
            git(repo, "worktree", "add", "-q", str(d / "wt"), *args)
            commit(d / "wt", f"{d.name}.txt")
            assert owngit.pack(d) == []

    async def both():
        return await asyncio.gather(*(asyncio.to_thread(owngit.take, d, {b}, []) for d, b in ((fix, BRANCH), (other, "need-2026-01-02-2"))))
    (no, one), (none, two) = asyncio.run(both())
    assert no == none == [] and git(repo, "rev-parse", BRANCH, "need-2026-01-02-2").split() == [one[str(repo)], two[str(repo)]]
    assert git(repo, "log", "--format=%s", f"main..{BRANCH}").splitlines() == ["adds fix001.txt", "adds b.txt"]
    assert owngit.take(fix, {BRANCH}, []) == ([], {str(repo): one[str(repo)]})                # taken once more, as after a stop of yerkd: nothing changes


# what does not
def forge(kind: str, repo: Path, d: Path) -> tuple[str, str]:
    """The bundle of `d` made over as `kind`, as a worker that writes its own could leave it: (why it is refused, the branch asked for)."""
    at = left(d, repo)
    if kind in ("two heads", "a tag", "another name", "no fast-forward", "an object fsck refuses", "commits the repository lacks"):
        with inside(d, repo):
            wt, args = d / "wt", [BRANCH]
            if kind == "two heads":
                git(wt, "branch", "stray")
                args = [BRANCH, "stray"]
            elif kind == "a tag":
                git(wt, "tag", "-a", "v2", "-m", "a tag")
                args = [BRANCH, "v2"]
            elif kind == "another name":
                git(wt, "branch", "-m", "stray")
                args = ["stray"]
            elif kind == "no fast-forward":
                git(wt, "commit", "-q", "--amend", "-m", "made over")
            elif kind == "an object fsck refuses":
                raw = f"tree {git(wt, 'rev-parse', 'HEAD^{tree}')}\nparent {git(wt, 'rev-parse', 'HEAD')}\nauthor nobody 1 +0000\ncommitter nobody 1 +0000\n\nx\n"
                bad = subprocess.run(["git", "-C", str(wt), "hash-object", "-t", "commit", "-w", "--stdin", "--literally"], input=raw, capture_output=True,
                                     text=True, check=True).stdout.strip()
                git(wt, "update-ref", f"refs/heads/{BRANCH}", bad)
            missing = commit(wt, "more.txt") if kind == "commits the repository lacks" else ""
            if missing:
                commit(wt, "last.txt")
            git(repo, "bundle", "create", "--quiet", str(at), *args, "--not", missing or "main")
    elif kind == "damaged":
        b = at.read_bytes()
        at.write_bytes(b[:(i := b.index(b"PACK") + 40)] + bytes([b[i] ^ 255]) + b[i + 1:])
    elif kind == "no bundle":
        at.write_text("not a bundle\n")
    elif kind in ("a file as its head", "a filter", "a hole in its pack"):                         # written by hand: git makes none so
        with inside(d, repo):
            commit(d / "wt", "own.txt", "a text the repository has nowhere\n")
            head, tree, file = (git(d / "wt", "rev-parse", x) for x in ("HEAD", "HEAD^{tree}", "HEAD:own.txt"))
            names = "".join(f"{x}\n" for x in (head, tree, git(d / "wt", "rev-parse", "HEAD~1"), git(d / "wt", "rev-parse", "HEAD~1^{tree}"),
                                               *([] if kind == "a hole in its pack" else [file])))
            pack = subprocess.run(["git", "-C", str(d / "wt"), "pack-objects", "--stdout", "-q"], input=names.encode(), capture_output=True, check=True).stdout
        first = "# v3 git bundle\n@object-format=sha1\n@filter=blob:none\n" if kind == "a filter" else "# v2 git bundle\n"
        at.write_bytes(f"{first}-{git(repo, 'rev-parse', 'main')} x\n{file if kind == 'a file as its head' else head} refs/heads/{BRANCH}\n\n".encode() + pack)
    elif kind in ("a link", "a folder", "a pipe"):
        real = at.rename(d / "real.bundle")
        at.symlink_to(real) if kind == "a link" else at.mkdir() if kind == "a folder" else os.mkfifo(at)
    return {"two heads": words.GIT_HEADS.format(heads=f"{BRANCH} and stray", want=BRANCH), "a tag": words.GIT_HEADS.format(heads=f"{BRANCH} and refs/tags/v2", want=BRANCH),
            "another name": words.GIT_HEADS.format(heads="stray", want=BRANCH), "no fast-forward": words.GIT_NO_FORWARD,
            "over the size": words.GIT_BIG.format(mb=0), "no bundle": words.GIT_NO_BUNDLE, "a filter": words.GIT_NO_BUNDLE}.get(kind, words.GIT_NO_FILE if kind in ("a link", "a folder", "a pipe") else "git refused it: "), BRANCH


@pytest.mark.parametrize("kind", ["no fast-forward", "another name", "two heads", "a tag", "damaged", "no bundle", "over the size", "an object fsck refuses",
                                  "commits the repository lacks", "a file as its head", "a filter", "a hole in its pack", "a link", "a folder", "a pipe"])
def test_a_bundle_that_is_not_the_one_branch_and_sound_is_refused_in_a_line_with_nothing_of_the_repository_changed(tmp_path, made, monkeypatch, kind):
    repo, d, head = built(tmp_path, made)
    if kind == "no fast-forward":                                     # the branch is there already, and what comes is not it with commits on top
        assert owngit.take(d, {BRANCH}, [])[0] == []
        (owngit.at(d, repo) / "HEAD.unit").rename(owngit.at(d, repo) / "HEAD")
    why, want = forge(kind, repo, d)
    if kind == "over the size":
        monkeypatch.setattr(owngit, "MOST", left(d, repo).stat().st_size - 1)
    was = reading(repo)
    lines, came = owngit.take(d, {want}, [])
    before, after = words.GIT_REFUSED.format(repo="yerk-ai", why="|").split("|")
    assert len(lines) == 1 and lines[0].startswith(before + why) and lines[0].endswith(after) and "\n" not in lines[0] and str(tmp_path) not in lines[0]
    assert lines[0] == before + why + after or why == "git refused it: ", lines
    assert came == {} and moved(was, repo) == set()                   # its objects among it, where a plain fetch would have left them
    assert git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{BRANCH}", ok=False) == (head if kind == "no fast-forward" else "")
    kept = owngit.at(d, repo).with_name(f"{owngit.at(d, repo).name}.bundle")
    assert os.path.lexists(left(d, repo)) and kept.is_file() == (why not in (words.GIT_NO_FILE, words.GIT_BIG.format(mb=0)))      # to be read by a person
    assert not [p for p in (d / owngit.GITS).iterdir() if p.name.startswith(".aside-")]
    from yerk_ai.retention import spent                               # nor does the sweep take it before the record goes
    (d / owngit.GITS / "big").write_bytes(b"x" * (2 << 20))
    assert not spent(d / owngit.GITS, [])
    (d / owngit.GITS / "KEEP").unlink()
    assert spent(d / owngit.GITS, [])


def test_a_branch_that_moves_between_the_dry_run_and_the_fetch_is_refused_by_git_itself(tmp_path, made, monkeypatch):
    repo, d, head = built(tmp_path, made)
    ours, real = commit(repo, "ours.txt"), owngit.git                 # on main: no commit of the worker's branch

    def meanwhile(at, *args, **k):
        if "fetch" in args and "--dry-run" not in args:
            git(repo, "update-ref", f"refs/heads/{BRANCH}", ours)     # somebody's own branch of that name, made just now
        return real(at, *args, **k)
    monkeypatch.setattr(owngit, "git", meanwhile)
    assert owngit.take(d, {BRANCH}, []) == ([words.GIT_REFUSED.format(repo="yerk-ai", why=words.GIT_NO_FORWARD)], {})
    assert git(repo, "rev-parse", BRANCH) == ours != head


def test_the_fetch_brings_no_tag_writes_no_fetch_head_and_runs_no_hook_of_the_repository(tmp_path, made):
    repo, d, head = built(tmp_path, made)
    with inside(d, repo):
        git(d / "wt", "tag", "beside", head)                          # git takes a tag along with the commit it is on
        git(repo, "bundle", "create", "--quiet", str(left(d, repo)), BRANCH, "beside", "--not", "main")
    (repo / ".git" / "hooks").mkdir(exist_ok=True)
    (hook := repo / ".git" / "hooks" / "reference-transaction").write_text(f"#!/bin/sh\ntouch {tmp_path}/ran\n")
    hook.chmod(0o755)
    was = reading(repo)
    p = owngit.git(repo, *owngit.FETCH, str(left(d, repo)), f"refs/heads/{BRANCH}:refs/heads/{BRANCH}")
    assert p.returncode == 0 and git(repo, "rev-parse", BRANCH) == head and git(repo, "tag") == "v1"
    assert not (tmp_path / "ran").exists() and moved(was, repo) == {f"refs/heads/{BRANCH}", f"logs/refs/heads/{BRANCH}", "a pack"}      # FETCH_HEAD as it was


def test_nothing_a_worker_leaves_in_its_git_folder_runs_out_here(tmp_path, made, monkeypatch):
    repo, d = copy(made, tmp_path / "yerk-ai"), record(tmp_path)
    ran = tmp_path / "ran"
    (program := tmp_path / "program").write_text(f'#!/bin/sh\necho "${{WHERE:-out here}}" >> {ran}\n')
    program.chmod(0o755)
    own = owngit.make(d, repo)
    with inside(d, repo):
        git(repo, "worktree", "add", "-q", str(d / "wt"), "-b", BRANCH, "main")
        head = commit(d / "wt", "b.txt")
        (own / "hooks").mkdir()
        for hook in ("reference-transaction", "post-commit", "post-checkout", "pre-auto-gc", "post-index-change"):
            shutil.copy(program, own / "hooks" / hook)
        for key in RUNS:
            git(repo, "config", key, f"!{program}" if key.startswith(("alias", "credential")) else str(program))
        git(d / "wt", "status")
        assert owngit.pack(d) == []
    assert set(ran.read_text().split("\n")) == {"unit", ""}                                    # they do run, in there
    ran.unlink()
    (shim := tmp_path / "bin" / "git").parent.mkdir()                 # each git the daemon runs from here on, by its folder and its words
    shim.write_text(f'#!/bin/sh\necho "$PWD $GIT_DIR $*" >> {tmp_path}/called\nexec {shutil.which("git")} "$@"\n')
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", f"{shim.parent}:{os.environ['PATH']}")
    assert owngit.take(d, {BRANCH}, []) == ([], {str(repo): head})
    assert needs.tidy(d) == [] and "no record of it" in workers.branch(d / "wt")["error"]
    called = [Path(x) for x in (tmp_path / "called").read_text().split()]
    assert repo in called and not [p for p in called if any(p.is_relative_to(at) for at in (own, d / "wt"))]     # never one in a folder the unit wrote
    # nor by git a person runs in its record: what is there is no repository to git
    assert not (own / "HEAD").exists() and "not a git repository" in subprocess.run(["git", "-C", str(own), "status"], capture_output=True, text=True).stderr
    assert not ran.exists()


# the stop step
def ending(d: Path, monkeypatch, result: str = "success") -> dict:
    """The worker's stop step, as systemd runs it, and the exit it wrote."""
    monkeypatch.setenv("SERVICE_RESULT", result)
    monkeypatch.setenv("EXIT_CODE", "exited")
    monkeypatch.setenv("EXIT_STATUS", "0" if result == "success" else "143")
    assert workers.post(d) == 0
    return json.loads((d / workers.EXIT).read_text())


@pytest.mark.parametrize("how", ["hangs", "fails", "its record is spoiled"])
def test_the_stop_step_writes_the_exit_whatever_its_git_does_and_says_what_it_could_not_pack_up(tmp_path, made, monkeypatch, how):
    repo, d = copy(made, tmp_path / "yerk-ai"), record(tmp_path)
    own = owngit.make(d, repo)
    (stand_in := tmp_path / "bin" / "git").parent.mkdir()
    # a program that lives on and holds what it was given open, as one a worker's config names could
    stand_in.write_text(f"#!/bin/sh\nsleep 300 &\necho $! > {tmp_path}/lives\nwait\n" if how == "hangs" else "#!/bin/sh\necho no >&2\nexit 1\n")
    stand_in.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stand_in.parent}:{os.environ['PATH']}")
    monkeypatch.setattr(owngit, "PACK_MOST", 0.5 if how == "hangs" else 30.0)
    was = (made_of := own.with_name(f"{own.name}.json")).read_text()
    if how == "its record is spoiled":
        made_of.write_text("{}")
    x = ending(d, monkeypatch)
    if how == "hangs":                                                # it lived on, and the exit did not wait for it
        os.kill(int((tmp_path / "lives").read_text()), signal.SIGKILL)
    assert x["result"] == "success" and x["git"] == [own.name]
    made_of.write_text(was)
    assert owngit.take(d, {BRANCH}, x["git"]) == ([words.GIT_REFUSED.format(repo="yerk-ai", why=words.GIT_UNPACKED)], {})


def test_a_worker_whose_unit_is_gone_with_no_exit_is_said_to_have_left_its_commits_and_one_that_never_started_is_not(road):
    y, rec, hub, repo, plug = road
    y.conf["needs"]["auto"] = False
    day = need(y, "example-room", *ASK)["day"]
    asyncio.run(y.need_build({"day": day, "n": 1}))
    wid = row(y, day)["worker"]
    asyncio.run(y.workers.complete(wid, lost=True))
    end = y.ledger.worker_get(wid)
    assert end["exit"] == "lost" and end["exit_detail"].split("; its branch")[1:] == [
        words.GIT_REFUSED.format(repo=r, why=words.GIT_UNPACKED).removeprefix("its branch") for r in ("plug", "yerk-ai")]
    asyncio.run(y.need_build({"day": day, "n": 1}))
    wid = row(y, day)["worker"]
    asyncio.run(y.workers.complete(wid, failed="systemd-run exited 1"))
    assert y.ledger.worker_get(wid)["exit_detail"] == "systemd-run exited 1"


def test_a_cold_read_hands_back_nothing_whatever_it_committed_and_a_worker_with_no_git_of_its_own_packs_none(tmp_path, made, monkeypatch):
    repo, d, head = built(tmp_path, made)
    assert left(d, repo).is_file() and owngit.take(d, None, []) == ([], {})                    # one it made itself is not looked at
    assert git(repo, "branch", "--list", BRANCH) == "" and needs.branches(tmp_path, {**NEED, "role": "read"}) is None
    calls: list[list[str]] = []
    monkeypatch.setattr(owngit, "pack", lambda folder, names: calls.append(names) or [])
    for spec, packs in (({"git": "own", "need": {**NEED, "role": "read"}}, 0), ({"git": "own", "need": NEED}, 1), ({"git": "own", "need": {**NEED, "role": "fix"}}, 1),
                        ({"git": "own"}, 1), ({"need": NEED}, 0), ({}, 0)):
        calls.clear()
        (d / "worker.json").write_text(json.dumps({"room": "r", **spec}))
        assert "git" not in ending(d, monkeypatch) and calls == [[BRANCH] if "need" in spec else []] * packs, spec


# the daemon
class Walled(Units):
    """The stand-in launcher with the home hidden from a need's workers: a start makes what the real one makes before the unit, and runs nothing."""

    def __init__(self, y, git: str) -> None:
        super().__init__()
        self.state, self.hidden, self.home, self.git, self.reach = y.state, y.hidden, "needs", git, y.worker_reach

    def start(self, unit, argv, env, cwd, out, err, cap, post) -> None:
        super().start(unit, argv, env, cwd, out, err, cap, post)
        self.sandbox(Path(cwd), env)


@pytest.fixture
def road(pipe, tmp_path, made, monkeypatch, request):  # noqa: F811
    """The pipeline over a made-up Yerk checkout and a plug-in's, a need's workers hidden, their git `own` unless a test asks: (y, the machine room, the
    stand-in GitHub, the checkout, the plug-in's)."""
    y, rec, hub, _, _ = pipe
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))      # a hidden start makes the workers' uv cache, never in this machine's home
    repo, plug = copy(made, tmp_path / "code" / "yerk-ai"), copy(made, tmp_path / "code" / "plug")
    monkeypatch.setattr(daemon, "REPO", repo)
    monkeypatch.setattr(pipeline, "REPO", repo)
    y.pipeline.tree = repo
    y.room_confs["example-room"]["mcp"] = {"plug": {"type": "stdio", "command": "/usr/bin/node", "args": [str(plug / "a.txt")]}}
    acct = Account("one", tmp_path / "acct", token_file=tmp_path / "acct" / "one.token")
    store_token(acct, "sk-" + "ant-oat01-" + "One" * 30)
    y.accounts[:] = [acct]
    y.workers.accounts[:] = [acct]
    y.workers.launcher = Walled(y, getattr(request, "param", "own"))
    return y, rec, hub, repo, plug


def works(y, wid: str, repos: tuple[Path, ...], does, first: str, monkeypatch, result: str = "success") -> str:
    """What worker `wid` does in its unit (`does`, given its folder, its answer what `first` is filled with), its stop step, and the daemon's settle of it."""
    d = Path(y.ledger.worker_get(wid)["staging"])
    own = json.loads((d / "worker.json").read_text()).get("git") == "own"
    with inside(d, *repos) if own else contextlib.nullcontext():
        sha = does(d)
        (d / "REPORT.md").write_text(first.format(sha=str(sha)[:7]) + "\n")
        ending(d, monkeypatch, result)
    asyncio.run(y.workers.complete(wid))
    return sha


def on(repo: Path, branch: str, name: str, tree: str = "wt"):
    """A worker's commit of `name` on `branch`, in a worktree of its own."""
    def does(d: Path) -> str:
        there = git(repo, "branch", "--list", branch)
        # -f: a shared unit's list of worktrees is its own too, and here it is the repository's, with the worktree of the worker before
        git(repo, "worktree", "add", "-q", "-f", str(d / tree), *([branch] if there else ["-b", branch, "main"]))
        return commit(d / tree, name)
    return does


@pytest.mark.parametrize("road", workers.GITS, indirect=True)
def test_a_need_from_its_build_to_its_merge_with_its_workers_git_their_own_and_with_it_shared(road, monkeypatch):
    y, rec, hub, repo, plug = road
    own = y.workers.launcher.git == "own"
    day = need(y, "example-room", *ASK)["day"]
    branch, live = f"need-{day}-1", {r: reading(r) for r in (repo, plug)}

    def builds(d: Path) -> str:
        on(plug, branch, "gate.txt", "plug-wt")(d)
        return on(repo, branch, "reads.txt")(d)
    sha = works(y, row(y, day)["worker"], (repo, plug), builds, f"branch {branch} at {{sha}}: it reads pictures", monkeypatch)
    r = row(y, day)
    # the need reads both branches where every worker and the box's sync look for them, so they are there before it reads
    assert (r["state"], r["branch"], git(repo, "rev-parse", branch)) == ("built", branch, sha)
    assert r["plugins"] == {"plug": {"repo": str(plug), "base": "main", "branch": branch, "head": git(plug, "rev-parse", branch)}}
    if own:
        for at in (repo, plug):
            assert moved(live[at], at) == {f"refs/heads/{branch}", f"logs/refs/heads/{branch}", "a pack"}

    def shown(head: str) -> None:                                     # GitHub, once the box's sync has pushed `head`
        hub.routes[("GET", f"/repos/{SLUG}/pulls?head=example-owner:{branch}&state=open")] = (200, [{"number": 7, "head": {"sha": head}}])
        hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": head}, "merged": False, "state": "open"})
        hub.routes[("GET", f"/repos/{SLUG}/commits/{head}/status")] = (200, {"state": "success", "statuses": GREEN})
    shown(sha)
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    reader = row(y, day)["worker"]
    assert row(y, day)["state"] == "reading"
    works(y, reader, (repo, plug), on(repo, "scratch", "notes.txt") if own else lambda d: "", "fix first: the page is read twice", monkeypatch)
    assert git(repo, "branch", "--list", "scratch") == "" and row(y, day)["state"] == "fixing"           # a cold read hands back nothing
    fixer = row(y, day)["worker"]
    assert f"its branch `{branch}` is at" in staged(y, fixer)
    sha2 = works(y, fixer, (repo, plug), on(repo, branch, "once.txt"), "fixed: {sha}", monkeypatch)
    assert git(repo, "log", "--format=%H", f"main..{branch}").splitlines() == [sha2, sha] and row(y, day)["state"] == "pr"
    if own:                                                           # pushed only from here on: the old head's checks are no verdict on the fix
        starts = len(y.workers.launcher.calls)
        asyncio.run(y.pipeline.tick())
        assert row(y, day)["state"] == "pr" and len(y.workers.launcher.calls) == starts
    shown(sha2)
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["head"]) == ("reading", sha2)
    hub.routes[("PUT", f"/repos/{SLUG}/pulls/7/merge")] = (200, {"merged": True, "sha": "c" * 40})
    works(y, row(y, day)["worker"], (repo, plug), lambda d: "", "merge", monkeypatch)
    assert hub.calls[-1] == ("PUT", f"/repos/{SLUG}/pulls/7/merge", {"sha": sha2, "merge_method": "merge"})
    assert row(y, day)["state"] == "merged" and git(plug, "rev-parse", "main") == git(plug, "rev-parse", branch)


@pytest.mark.parametrize("result", ["success", "timeout", "oom-kill"])
def test_a_builders_branch_comes_back_alone_however_it_ended_and_whatever_else_it_made_or_moved(road, monkeypatch, result):
    y, rec, hub, repo, plug = road
    y.conf["needs"]["auto"] = False
    day = need(y, "example-room", *ASK)["day"]
    asyncio.run(y.need_build({"day": day, "n": 1}))
    branch, builder, was, real = f"need-{day}-1", row(y, day)["worker"], reading(repo), owngit.pack

    def packs(folder: Path, names: list[str]) -> list[str]:
        assert not (folder / workers.EXIT).exists()                   # the daemon looks for the pack from the moment the exit is there
        return real(folder, names)
    monkeypatch.setattr(owngit, "pack", packs)

    def builds(d: Path) -> str:
        on(repo, "stray", "s.txt", "stray-wt")(d)
        sha = on(repo, branch, "b.txt")(d)
        git(repo, "update-ref", "refs/heads/main", git(repo, "rev-parse", "stray"))      # its own main, with a commit the start had not
        return sha
    sha = works(y, builder, (repo, plug), builds, f"branch {branch} at {{sha}}: it reads pictures", monkeypatch, result)
    assert git(repo, "rev-parse", branch) == sha and moved(was, repo) == {f"refs/heads/{branch}", f"logs/refs/heads/{branch}", "a pack"}
    assert "did not come back" not in y.ledger.worker_get(builder)["exit_detail"] and owngit.PACK_MOST < 20       # the unit's TimeoutStopSec


def test_a_fix_whose_head_never_reaches_github_is_waited_for_twenty_minutes_and_no_longer(road, monkeypatch):
    y, rec, hub, repo, plug = road
    day = need(y, "example-room", *ASK)["day"]
    branch, old = f"need-{day}-1", "a" * 40
    works(y, row(y, day)["worker"], (repo, plug), on(repo, branch, "b.txt"), f"branch {branch} at {{sha}}: it", monkeypatch)
    at = [y.pipeline.now()]
    monkeypatch.setattr(y.pipeline, "now", lambda: at[0])
    needs.update(y.memory, y.state, day, 1, {"state": "pr", "pr": 7, "head": old, "since": at[0], "came": ["b" * 40, at[0]], **y.pipeline.start(at[0], old)})
    hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": old}, "merged": False, "state": "open"})
    hub.routes[("GET", f"/repos/{SLUG}/commits/{old}/status")] = (200, {"state": "success", "statuses": GREEN})
    for later, state in ((pipeline.NO_PR - 1, "pr"), (2, "reading")):
        at[0] += later
        asyncio.run(y.pipeline.tick())
        assert row(y, day)["state"] == state


def test_a_builder_whose_branch_does_not_come_back_built_nothing_and_a_fix_whose_does_not_holds_the_need_each_saying_why(road, monkeypatch):
    y, rec, hub, repo, plug = road
    y.conf["needs"]["auto"] = False
    day = need(y, "example-room", *ASK)["day"]
    asyncio.run(y.need_build({"day": day, "n": 1}))
    branch, builder = f"need-{day}-1", row(y, day)["worker"]

    was = reading(repo)
    works(y, builder, (repo, plug), on(repo, "stray", "s.txt"), f"branch {branch} at {{sha}}: it reads pictures", monkeypatch)
    why = words.GIT_REFUSED.format(repo="yerk-ai", why=words.GIT_HEADS.format(heads="stray", want=branch))
    note = y.ledger.worker_get(builder)
    assert note["relay_note"].endswith(f"; {why}") and note["exit_detail"].endswith(f"; {why}") and moved(was, repo) == set()
    how = row(y, day)["last"].removeprefix(f"{builder}: ")
    assert row(y, day)["state"] == "filed" and how == f"{words.outcome('partly', ticked=0, rows=len(needs.TASKS))[1]}; {why}"
    assert rec.lines[-1] == words.NEED_FAILED.format(n=1, how=how, ability=ASK[2])
    # a fix that made a pushed commit over
    head = commit_live(repo, branch)
    needs.update(y.memory, y.state, day, 1, {"state": "pr", "pr": 7, "branch": branch, "head": head})
    asyncio.run(y.pipeline.fix(row(y, day), "- ci/a: failure (one red)", "held"))
    fixer = row(y, day)["worker"]

    def over(d: Path) -> str:
        git(repo, "worktree", "add", "-q", str(d / "wt"), branch)
        git(d / "wt", "commit", "-q", "--amend", "-m", "made over")
        return git(d / "wt", "rev-parse", "HEAD")
    works(y, fixer, (repo, plug), over, "fixed: {sha}", monkeypatch)
    why = words.GIT_REFUSED.format(repo="yerk-ai", why=words.GIT_NO_FORWARD)
    assert (row(y, day)["state"], row(y, day)["why"]) == ("held", f"the fix worker could not: {why}") and git(repo, "rev-parse", branch) == head
    assert y.ledger.worker_get(fixer)["relay_note"].endswith(f"; {why}")


def commit_live(repo: Path, branch: str) -> str:
    """A commit on `branch` in the repository itself, as an earlier worker's that came back."""
    git(repo, "worktree", "add", "-q", str(repo.parent / "earlier"), "-b", branch, "main")
    sha = commit(repo.parent / "earlier", "earlier.txt")
    git(repo, "worktree", "remove", str(repo.parent / "earlier"))
    return sha


def test_a_workers_end_goes_by_whose_git_it_was_started_with_and_never_by_a_folder_it_made(road, monkeypatch):
    y, rec, hub, repo, plug = road
    day = need(y, "example-room", *ASK)["day"]
    wid = row(y, day)["worker"]
    y.workers.launcher.git = "shared"                                 # the setting changed under a worker that runs: its own git still hands back
    sha = works(y, wid, (repo, plug), on(repo, f"need-{day}-1", "b.txt"), f"branch need-{day}-1 at {{sha}}: it", monkeypatch)
    assert git(repo, "rev-parse", f"need-{day}-1") == sha
    # an open or a shared worker's folder is its own to write: a record of a git folder in it names any repository it likes
    d = record(y.state, "f0f0f0", need={"day": day, "n": 1})
    forged = {k: v for k, v in json.loads((d / "worker.json").read_text()).items() if k != "git"}
    (d / "worker.json").write_text(json.dumps(forged))
    monkeypatch.setattr(owngit, "take", lambda *a: pytest.fail("a folder the worker wrote was read"))
    y.ledger.worker_add(id="f0f0f0", room="ops-room", account="one", unit="u", model="m", staging=str(d), report=str(d / "REPORT.md"), tasks=str(d / "TASKS.md"),
                        cap=60.0, started=0.0)
    ending(d, monkeypatch)
    asyncio.run(y.workers.complete("f0f0f0"))
    assert y.ledger.worker_get("f0f0f0")["exit"] == "no report" or y.ledger.worker_get("f0f0f0")["finished"]


def test_two_who_settle_one_worker_at_once_take_its_branch_once_and_a_fault_in_the_take_is_a_line_and_no_lost_end(road, monkeypatch):
    y, rec, hub, repo, plug = road
    y.conf["needs"]["auto"] = False
    day = need(y, "example-room", *ASK)["day"]
    asyncio.run(y.need_build({"day": day, "n": 1}))
    wid, takes, real = row(y, day)["worker"], [], owngit.take
    monkeypatch.setattr(owngit, "take", lambda *a: takes.append(a[1]) or real(*a))
    d = Path(y.ledger.worker_get(wid)["staging"])
    with inside(d, repo, plug):
        on(repo, f"need-{day}-1", "b.txt")(d)
        (d / "REPORT.md").write_text(f"branch need-{day}-1 at 1234567: it\n")
        ending(d, monkeypatch)

    async def twice():
        await asyncio.gather(y.workers.complete(wid), y.workers.complete(wid))
    asyncio.run(twice())
    assert takes == [{f"need-{day}-1"}] and row(y, day)["state"] == "built" and y.workers.backs == {}
    needs.update(y.memory, y.state, day, 1, {"state": "filed", "worker": ""})
    asyncio.run(y.need_build({"day": day, "n": 1}))
    monkeypatch.setattr(owngit, "take", lambda *a: 1 // 0)
    works(y, row(y, day)["worker"], (repo, plug), lambda d: "", f"branch need-{day}-1 at 1234567: it", monkeypatch)
    assert row(y, day)["state"] == "filed" and "an error (ZeroDivisionError)" in row(y, day)["last"]


def test_a_hidden_worker_that_is_no_needs_hands_back_the_branch_its_reports_first_line_names(road, monkeypatch, tmp_path):
    y, rec, hub, repo, plug = road
    y.workers.launcher.home = "hidden"
    for first, comes in (("branch tidy-shelf at {sha}: the shelf", True), ("no branch: it was tidy", False), ("the shelf is tidy", False)):
        out = asyncio.run(y.workers.start("example-room", "Tidy the made-up shelf.", card=False))     # no card: no relay turn asks a room's process
        name = f"tidy-shelf-{out['id']}"
        sha = works(y, out["id"], (repo, plug), on(repo, name, f"{name}.txt"), first.replace("tidy-shelf", name), monkeypatch)
        assert (git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{name}", ok=False) == sha) is comes, first
        why = words.GIT_REFUSED.format(repo="yerk-ai", why=words.GIT_HEADS.format(heads=name, want="a branch its report names"))
        assert (why in y.ledger.worker_get(out["id"])["exit_detail"]) is not comes
        if not comes:                                                 # its room is told so with its report, whose first line may say otherwise
            r = y.ledger.worker_get(out["id"])
            assert why in workers.relay_text(r, {**workers.ending(r, {}, "done", ""), "git": [why]}, 1500).splitlines()[0]


@pytest.mark.parametrize("road", workers.GITS, indirect=True)
def test_a_hidden_worker_is_told_whose_git_it_has_and_which_branch_goes_back(road):
    y, rec, hub, repo, plug = road
    day = need(y, "example-room", *ASK)["day"]
    said = (Path(y.ledger.worker_get(row(y, day)["worker"])["staging"]) / "PROMPT.md").read_text()
    own = y.workers.launcher.git == "own"
    assert (said.count(workers.GIT_WALL), said.count(workers.GIT_SHARED), "packed-refs" in said) == (int(own), int(not own), not own)
    assert len(workers.GIT_WALL) < 600 and workers.GIT_WALL.startswith("- Git works in here") and "one branch of each goes back" in workers.GIT_WALL
