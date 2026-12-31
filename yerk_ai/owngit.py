"""A hidden worker's git is its own ([workers] git "own"): what its unit has in place of a repository's .git, and how its one branch comes back.

- `make`, before its unit starts: a git folder for each repository the unit is shown, in its record: the refs as they stand, HEAD, an index and a config of
  a few lines; no object (the repository's are read through an alternate, shown read-only beside it) and no hook. The unit has it over the .git.
- `pack`, its unit's own stop step, behind its wall: the branch its job is to hand back, or every one with commits its start had not, in one bundle a repository.
- `take`, the daemon at its end: one branch, the one its job is to hand back, from a copy of that bundle; else one line that says why not.
Git out here never runs in a folder the unit wrote, nor by a config or a hook of one: it reads the copy, and writes the repository only once a dry run of the
very same fetch, its objects set aside, went through."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

from . import nolink, words
from .config import kept_json, write_private

GITS = "git"                       # in a worker's record, read-only in its unit: per repository NAME, its git folder, the unit's to write by the .git it is
                                   # bound over; NAME.objects, where the unit sees the repository's; NAME.json, what it was made of; NAME.bundle, one refused
BACK = "yerk-back.bundle"          # what the stop step leaves in a git folder
MOST, HEAD_MOST = 200 << 20, 1 << 20    # bytes: the largest bundle taken, and the most its head, the names in it, may be
PACK_MOST, TAKE_MOST = 12.0, 120.0      # seconds: all a stop step's bundles may take, inside the unit's TimeoutStopSec; and one git of a take's
# the lines of a repository's own config its copy is written with: what a commit, a merge and a fetch need. Never all of it: a config names programs git
# runs and may hold a login. Its refs are written as files, so never the name of another store for them
KEPT = re.compile(r"core\.(?:repositoryformatversion|filemode)|extensions\.(?!refstorage$).+|user\.(?:name|email)"
                  r"|remote\.origin\.(?:url|fetch|promisor|partialclonefilter)")
FETCH = ("-c", "core.hooksPath=/dev/null", "-c", "transfer.fsckObjects=true", "-c", "fetch.fsckObjects=true", "fetch", "--no-tags", "--no-write-fetch-head",
         "--no-prune", "--no-recurse-submodules", "--no-auto-maintenance")


def git(repo: Path, *args: str, env: dict[str, str] | None = None, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    """git in `repo`, its words in English whatever the box speaks; one that could not run answers 127 with why."""
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
                              env={**os.environ, "LC_ALL": "C", **(env or {})})
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess([], 127, "", f"git did not run: {type(e).__name__}")


def at(folder: Path, repo: Path) -> Path:
    """The git folder of `repo` in the record `folder`: by the repository's name, and by its path, since two may share a name."""
    return folder / GITS / f"{repo.name}-{hashlib.sha256(str(repo).encode()).hexdigest()[:6]}"


def objects(own: Path) -> Path:
    """Where the unit sees the repository's own objects, read-only: an empty folder out here, so no git out here reads `own` whole."""
    return own.with_name(f"{own.name}.objects")


def setting(key: str, value: str) -> str:
    """One line of a git config under its section's: `key` as `git config --list` gives it."""
    section, _, name = key.rpartition(".")
    top, _, sub = section.partition(".")
    quoted = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f"[{top}" + f' "{sub}"' * bool(sub) + f']\n\t{name} = "{quoted}"\n'


def make(folder: Path, repo: Path) -> Path:
    """The worker's own git folder for `repo`, made before its unit starts: the heads, remotes and tags as they stand in one packed-refs, HEAD, an index of
    HEAD's files (without one `git status` in the checkout calls each of them deleted), and KEPT's lines of its config. OSError when git cannot
    read the repository: no worker starts on half of one."""
    own, dot = at(folder, repo), repo / ".git"
    if (made := own.with_name(f"{own.name}.json")).is_file():
        return own

    def read(*args: str, may: tuple[int, ...] = (0,)) -> str:
        if (p := git(repo, *args)).returncode not in may:
            raise OSError(f"git could not read {repo.name}: {words.line(p.stderr or 'no reason given', 160)}")
        return p.stdout
    refs = [x.split(" ") for x in read("for-each-ref", "--format=%(objectname) %(refname) %(symref)", "refs/heads", "refs/remotes", "refs/tags").splitlines()]
    conf = [x.partition("\n") for x in read("config", "--local", "--null", "--list").split("\0") if x]
    head = read("symbolic-ref", "-q", "HEAD", may=(0, 1)).strip()
    for d in (own / "objects" / "info", own / "refs", own / "info", objects(own)):
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
    (own / "objects" / "info" / "alternates").write_text(f"{objects(own)}\n")
    (own / "HEAD").write_text(f"ref: {head}\n" if head else read("rev-parse", "HEAD"))
    (own / "config").write_text(setting("core.bare", "false") + setting("core.logallrefupdates", "true")
                                + "".join(setting(k, v if eq else "true") for k, eq, v in conf if KEPT.fullmatch(k)))
    (own / "packed-refs").write_text("# pack-refs with: sorted \n" + "".join(
        f"{sha} {ref}\n" for sha, ref, to in sorted(refs, key=lambda r: os.fsencode(r[1])) if not to))
    for _, ref, to in refs:
        if to:                                           # origin/HEAD names a branch, and only a file of its own can say so
            (own / ref).parent.mkdir(parents=True, exist_ok=True)
            (own / ref).write_text(f"ref: {to}\n")
    for f in ("info/exclude", "shallow"):                # what a commit leaves out, and where a shallow clone's history ends
        if (dot / f).is_file():
            shutil.copyfile(dot / f, own / f)
    if refs:                                             # unborn, HEAD has no files; an index split in two would write the other half in the live .git
        git(repo, "-c", "core.splitIndex=false", "read-tree", "HEAD", env={"GIT_INDEX_FILE": str(own / "index")})
    write_private(made, json.dumps({"repo": str(repo), "from": sorted({r[0] for r in refs})}))
    return own


def pack(folder: Path, names: Sequence[str] = ()) -> list[str]:
    """The stop step's, in the unit: for each repository the branch its job is to hand back (`names`), or where that has no commit the start had not, every one
    that has, against all it started from, in one bundle, BACK, under a temporary name first. The git folders whose bundle could not be made, all of them in
    PACK_MOST seconds. Never raises: the exit is written after it."""
    lost, end = [], time.monotonic() + PACK_MOST
    for f in sorted((folder / GITS).glob("*.json")):
        try:
            repo = Path(str((made := kept_json(f))["repo"]))
            part = (dot := repo / ".git") / f"{BACK}.part"
            for old in (part, dot / BACK):
                old.unlink(missing_ok=True)
            # its own alone first, so that one it made or moved on the way costs it nothing; every one only for the daemon to refuse by name
            for what in ([f"refs/heads/{n}" for n in names], ["--branches"]):
                # what the worker left in its config runs in here alone; git's words to a file, since a program of it that lives on would hold a pipe open
                with tempfile.TemporaryFile() as said:
                    # --ignore-missing: a name it never made, a file it left under refs/heads that is no ref, or a start the repository has lost since, would end it
                    p = subprocess.run(["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "bundle", "create", "--quiet", str(part), "--ignore-missing",
                                        *what, "--not", *made["from"]], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=said,
                                       env={**os.environ, "LC_ALL": "C"}, timeout=max(0.1, end - time.monotonic()))
                    why = os.pread(said.fileno(), 1 << 16, 0).decode(errors="replace")
                if p.returncode == 0:
                    part.rename(dot / BACK)
                    break
                if "empty bundle" not in why:            # git's words for branches with no commit the start had not: nothing to hand back
                    raise OSError(why)
        except Exception as e:
            print(f"what it committed could not be packed up, {f.stem}: {type(e).__name__}: {words.line(str(e), 300)}", file=sys.stderr, flush=True)
            lost.append(f.stem)
    return lost


def copied(own: Path, to: Path) -> str:
    """The bundle a unit left in `own`, copied to `to`, which no unit can write: "" when it was, or was not there; else why not, `to` then not there."""
    try:
        up = nolink.pinned(own, make=False)
        try:
            # one open and its descriptor, never a look and then an open
            fd = os.open(BACK, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=up)
        finally:
            os.close(up)
    except FileNotFoundError:
        return ""
    except OSError:
        return words.GIT_NO_FILE
    try:
        if not stat.S_ISREG((st := os.fstat(fd)).st_mode):
            return words.GIT_NO_FILE
        if st.st_size > MOST:
            return words.GIT_BIG.format(mb=MOST >> 20)
        with open(to, "wb") as out:
            while (b := os.read(fd, min(1 << 20, st.st_size - out.tell()))):       # what was measured and no more, were it still written
                out.write(b)
        return ""
    finally:
        os.close(fd)


def refusal(p: subprocess.CompletedProcess[str]) -> str:
    """Why git refused a fetch, in one line: that it is no fast-forward, else git's own first complaint, no path in it."""
    if "(non-fast-forward)" in p.stderr:
        return words.GIT_NO_FORWARD
    said = [x.partition(": ")[2].rstrip(":") for x in p.stderr.splitlines() if x.startswith(("error: ", "fatal: "))]
    return words.GIT_SAID.format(said=words.line(words.no_paths(said[0] if said else p.stderr or "no reason given"), 120))


def fetched(repo: Path, bundle: Path, want: set[str]) -> tuple[str, str]:
    """(the head of the one branch `bundle` holds, once it is `repo`'s own; "") or ("", why it is not). First its heads: one, and one of `want`. Then the fetch
    twice, the first a dry run whose objects go to a folder thrown away, so of a bundle that is refused nothing reaches the repository."""
    with open(bundle, "rb") as f:                        # its head ends at the first empty line: one with no end is never listed whole
        head, end, _ = f.read(HEAD_MOST).partition(b"\n\n")
    if not end or any(x.startswith(b"@") and not x.startswith(b"@object-format=") for x in head.split(b"\n")):     # a filter: a pack that may have holes
        return "", words.GIT_NO_BUNDLE
    listed = git(repo, "bundle", "list-heads", str(bundle))
    if listed.returncode:
        return "", refusal(listed)
    heads = [x.split(" ", 1) for x in listed.stdout.splitlines()]
    if len(heads) != 1 or heads[0][1] not in {f"refs/heads/{b}" for b in want}:
        return "", words.GIT_HEADS.format(heads=words.few([h[-1].removeprefix("refs/heads/") for h in heads]) if heads else "nothing",
                                          want=" or ".join(sorted(want)) or "a branch its report names")
    sha, ref = heads[0]
    fetch = (*FETCH, str(bundle), f"{ref}:{ref}")
    with tempfile.TemporaryDirectory(dir=bundle.parent, prefix=".aside-") as aside:
        env = {"GIT_OBJECT_DIRECTORY": aside, "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(repo / ".git" / "objects")}
        # that its head is a commit is asked too: a dry run writes no ref, and so does not say
        for args, there in (((*fetch, "--dry-run"), env), (("cat-file", "-e", f"{sha}^{{commit}}"), env), (fetch, {})):
            if (p := git(repo, *args, env=there, timeout=TAKE_MOST)).returncode:
                return "", refusal(p)
    return sha, ""


def take(folder: Path, want: set[str] | None, lost: list[str] | None) -> tuple[list[str], dict[str, str]]:
    """The worker whose record is `folder` is over: from each repository's bundle the one branch, one of `want`, brought into it (fetched). (A line for each that
    did not come, its bundle kept in the record; {repository: the head that came}.) `want` None, a cold read's: nothing of it is looked at. `lost`: the git
    folders its stop step could not pack up; None, it never ran. The folders then read as none, so no git a person runs in one goes by its config."""
    lines, came = [], dict[str, str]()
    for f in sorted((folder / GITS).glob("*.json")):
        repo, own, bundle = Path(str(kept_json(f)["repo"])), f.with_suffix(""), f.with_suffix(".bundle")
        if want is not None:
            unpacked = own.name in lost if lost is not None else not os.path.lexists(own / BACK)
            why = words.GIT_UNPACKED if unpacked else copied(own, bundle)
            sha, why = fetched(repo, bundle, want) if not why and bundle.is_file() else ("", why)
            if sha:
                came[str(repo)] = sha
            if why:
                lines.append(words.GIT_REFUSED.format(repo=repo.name, why=why))
                (folder / GITS / "KEEP").touch()         # the sweep's word for a folder that keeps as long as the record (retention.spent)
            else:
                bundle.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            (own / "HEAD").rename(own / "HEAD.unit")
    return lines, came
