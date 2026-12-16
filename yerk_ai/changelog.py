"""`yerk changelog`: what each change to Yerk AI changed, as one page, newest first. A change writes its record as a file of its
own, changes/<branch>.md (changes/README.md), so two branches never write at one place; this puts each one under the day main took
it, on top of CHANGELOG.md's own blocks. `--gather` writes that page into CHANGELOG.md and removes the files, to be committed as a
change of its own. The day is git's (`taken`); a file not on main yet stands first, under no day, and is never gathered."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from . import words
from .config import REPO
from .needs import git

PAGE, FOLDER = "CHANGELOG.md", "changes"
MAIN = ("refs/remotes/origin/main", "refs/heads/main")     # main as the remote has it, else this checkout's own
DAY = re.compile(r"^(?=## \d{4}-\d\d-\d\d$)", re.M)         # where each day of the page starts


def taken(repo: Path) -> dict[str, str]:
    """Each file under changes/ that main holds, with the day main took it, the newest first: the date of the commit on main's own
    line (its first parents) that added it. Main is read up to the last commit of it this tree holds, so a checkout behind the main
    it fetched reads its own, and a name written again after its gathering is a new change. LookupError, saying why, where git has
    no such history: no checkout, no main, or a clone cut short, whose oldest commit seems to add every file."""
    if not (repo / ".git").exists():                        # a release unpacked, or a folder inside another repository
        raise LookupError(words.CHANGELOG_NO_GIT)
    at = next((m for m in MAIN if git(repo, "rev-parse", "-q", "--verify", m).returncode == 0), "")
    base = git(repo, "merge-base", at, "HEAD").stdout.strip() if at else ""
    if not base or git(repo, "rev-parse", "--is-shallow-repository").stdout.strip() != "false":
        raise LookupError(words.CHANGELOG_NO_MAIN)
    log = git(repo, "-c", "log.showSignature=false", "log", "-z", "--first-parent", "--diff-merges=first-parent", "--no-renames",
              "--diff-filter=AD", "--name-status", "--format=%x01%cs", base, "--", FOLDER)
    if log.returncode:                                      # its time gone, say: no file is then called new
        raise LookupError(words.CHANGELOG_NO_MAIN)
    days: dict[str, str] = {}
    for commit in log.stdout.split("\x01")[1:]:
        day, *rest = commit.split("\0")
        for what, path in zip(rest[::2], rest[1::2]):
            days.setdefault(path, day if what.strip() == "A" else "")          # the newest of its commits: added, or gathered
    return {path: day for path, day in days.items() if day}


def placed(text: str, blocks: list[tuple[str, str]]) -> list[str]:
    """CHANGELOG.md's `text` as its head and then its days, with each (day, block) of `blocks`, the newest first, on top of that
    day's own; a day the text has no heading for gets one, in its place by date."""
    parts = [p.strip("\n") for p in DAY.split(text)]
    for day, block in reversed(blocks):
        i = next((i for i, p in enumerate(parts) if i and p[3:13] <= day), len(parts))
        if parts[i:] and parts[i][3:13] == day:
            parts[i] = f"{parts[i][:13]}\n\n{block}{parts[i][13:]}"
        else:
            parts.insert(i, f"## {day}\n\n{block}")
    return parts


def main(gather: bool = False, dry: bool = False, repo: Path | None = None) -> int:
    """The page printed, or with `gather` written and its files removed, a line each; `dry` says what that would move and writes
    nothing. Exit 1, in one line why, where there is no changelog or, for a gathering, no main to read the days from."""
    repo = repo or REPO
    if not (repo / PAGE).is_file():
        print(f"{words.NOT_DONE} {words.CHANGELOG_NO_FILE}", file=sys.stderr)
        return 1
    files = {f"{FOLDER}/{p.name}": p.read_text().strip("\n") for p in sorted((repo / FOLDER).glob("*.md")) if p.name != "README.md"}
    try:
        days, why = taken(repo), ""
    except LookupError as e:
        days, why = {}, str(e)
    ours, new = {f: d for f, d in days.items() if f in files}, [f for f in files if f not in days]
    parts = placed((repo / PAGE).read_text(), [(d, files[f]) for f, d in ours.items()])
    if not (gather or dry):
        try:
            print("\n\n".join([*(files[f] for f in new), *parts[1:]]), flush=True)
        except BrokenPipeError:                             # `| head`, or a pager left early: nobody reads the rest
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())     # nor does Python's flush at its end say so
        return 0
    if why:
        print(f"{words.NOT_DONE} {why}", file=sys.stderr)
        return 1
    if ours and not dry:
        (repo / PAGE).write_text("\n\n".join(parts) + "\n")
        for f in ours:
            (repo / f).unlink()
    n = f"{len(ours)} change{'s' * (len(ours) != 1)}"
    print(f"{words.NOTHING} {words.CHANGELOG_NONE}" if not ours else f"{words.WORKING} {words.CHANGELOG_WOULD.format(n=n)}" if dry
          else f"{words.DONE} {words.CHANGELOG_GATHERED.format(n=n)}")
    print("".join(f"{words.CHANGELOG_UNDER.format(file=f, day=d)}\n" for f, d in ours.items())
          + "".join(f"{words.CHANGELOG_STAYS.format(file=f)}\n" for f in new), end="")
    return 0
