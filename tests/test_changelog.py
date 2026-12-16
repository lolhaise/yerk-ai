"""Checks `yerk changelog` (yerk_ai/changelog.py) and the folder it reads: a change writes its record as a file of its own,
changes/<branch>.md, so two branches never write at one place; the command prints each file under the day main took it, on top of
CHANGELOG.md's own blocks, and --gather moves the files main holds into CHANGELOG.md. Each test makes a small checkout of its own
with its own history. Every name, change and day in one is a placeholder."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from yerk_ai import changelog, cli, words
from yerk_ai.config import REPO

ID = ("-c", "user.name=Example Builder", "-c", "user.email=builder-placeholder", "-c", "commit.gpgsign=false")
TOP = "# Changelog\n\nOne entry per change, newest first.\nIf you run it, read down from the top.\n\n"
OLD = ("## 2026-01-06\n\n### kettle-2026-01-05 (the kettle says when it boils)\n\n- A line on the kettle.\n\n"
       "## 2026-01-03\n\n### lamp-2026-01-02 (the lamp dims)\n\n- A line on the lamp.\n- Another.\n")


def git(repo: Path, *args: str, day: str = "2026-01-01") -> str:
    """git in `repo`, its commit made on `day` at noon in a zone of its own, by an author whose own date is another day."""
    env = {**os.environ, "GIT_AUTHOR_DATE": "2025-12-25T12:00:00-05:00", "GIT_COMMITTER_DATE": f"{day}T12:00:00-05:00"}
    return subprocess.run(["git", "-C", str(repo), *ID, *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


def block(name: str, said: str = "an example") -> str:
    return f"### {name} ({said})\n\n- What {name} changed.\n- **Upgrading:** nothing to do.\n"


def write(repo: Path, name: str, text: str | None = None) -> None:
    (repo / "changes").mkdir(exist_ok=True)
    (repo / "changes" / f"{name}.md").write_text(block(name) if text is None else text)


def branch(repo: Path, name: str, start: str = "main", text: str | None = None) -> None:
    """A change as a builder leaves it: a branch off main that adds its own file, the commit made before main took any."""
    git(repo, "checkout", "-q", "-b", name, start)
    write(repo, name, text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"the {name} change")


def merge(repo: Path, name: str, day: str) -> None:
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", f"Merge {name}", name, day=day)


def take(repo: Path, name: str, day: str, squash: bool = False) -> None:
    """main takes a change on `day`, as a pull request's merge does: a merge commit on main's own line, or the change squashed into
    one commit there, and the branch gone after it."""
    branch(repo, name)
    if squash:
        git(repo, "checkout", "-q", "main")
        git(repo, "merge", "-q", "--squash", name)
        git(repo, "commit", "-q", "-m", f"the {name} change, squashed", day=day)
    else:
        merge(repo, name, day)
    git(repo, "branch", "-q", "-D", name)


@pytest.fixture
def repo(tmp_path) -> Path:
    """A checkout on main with a changelog of two days and the folder with its README alone."""
    at = tmp_path / "checkout"
    (at / "changes").mkdir(parents=True)
    (at / "CHANGELOG.md").write_text(TOP + OLD)
    (at / "changes" / "README.md").write_text("# changes\n\nWhat the folder is.\n")
    git(at, "init", "-q", "-b", "main")
    git(at, "add", "-A")
    git(at, "commit", "-q", "-m", "the first commit")
    return at


def files(repo: Path) -> list[str]:
    return sorted(p.name for p in (repo / "changes").iterdir())


def run(repo: Path, capsys, gather: bool = False, dry: bool = False) -> tuple[int, str]:
    code = changelog.main(gather, dry, repo)
    got = capsys.readouterr()
    return code, got.out + got.err


# the page
def test_the_newest_changes_stand_above_the_changelogs_own_each_under_the_day_main_took_it(repo, capsys):
    """The day is main's own commit's, never the branch's, the author's or the one in the name, and the order is by day: a name that
    sorts last was taken first here. CHANGELOG.md's own text follows its head, byte for byte, and nothing is written."""
    for name, day in (("zebra-2026-01-01", "2026-01-07"), ("apple-2026-01-01", "2026-01-09"), ("mango-2026-01-01", "2026-01-08")):
        take(repo, name, day, squash=name.startswith("mango"))
    code, said = run(repo, capsys)
    assert code == 0 and said == (f"## 2026-01-09\n\n{block('apple-2026-01-01')}\n## 2026-01-08\n\n{block('mango-2026-01-01')}\n"
                                  f"## 2026-01-07\n\n{block('zebra-2026-01-01')}\n{OLD}")
    assert (repo / "CHANGELOG.md").read_text() == TOP + OLD and git(repo, "status", "--porcelain") == ""


def test_a_file_whose_day_the_changelog_has_joins_that_day_on_top_and_one_between_two_days_gets_its_own_place(repo, capsys):
    take(repo, "stove", "2026-01-04")                          # no heading of its own there: between the two it has
    take(repo, "clock", "2026-01-06")                          # that day's heading is there: never a second one
    want = OLD.replace("## 2026-01-06\n\n", f"## 2026-01-06\n\n{block('clock')}\n").replace("## 2026-01-03", f"## 2026-01-04\n\n{block('stove')}\n## 2026-01-03")
    assert run(repo, capsys) == (0, want) and want.count("## 2026-01-06\n") == 1
    take(repo, "attic", "2026-01-02")                          # older than every heading there: after the last
    assert run(repo, capsys) == (0, f"{want}\n## 2026-01-02\n\n{block('attic')}")


def test_two_files_of_one_day_keep_the_order_main_took_them_the_later_one_on_top(repo, capsys):
    for name in ("bell", "arch", "coin"):                      # an order neither the names nor a file's own time gives
        take(repo, name, "2026-01-08")
    for n, name in enumerate(("coin", "arch", "bell")):
        os.utime(repo / "changes" / f"{name}.md", (n, n))
    want = f"## 2026-01-08\n\n{block('coin')}\n{block('arch')}\n{block('bell')}\n{OLD}"
    assert run(repo, capsys) == (0, want)
    assert run(repo, capsys, gather=True)[0] == 0 and (repo / "CHANGELOG.md").read_text() == TOP + want


def test_a_file_not_on_main_yet_stands_first_under_no_day_and_is_never_gathered(repo, capsys):
    """One a branch committed, and one its builder has only written: on main, as the remote has it, neither is there."""
    take(repo, "clock", "2026-01-08")
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    branch(repo, "stove")
    write(repo, "mop")
    code, said = run(repo, capsys)
    assert code == 0 and said == f"{block('mop')}\n{block('stove')}\n## 2026-01-08\n\n{block('clock')}\n{OLD}"
    git(repo, "branch", "-f", "main", "stove")                  # a main of this checkout's own, past the remote's: the remote's says
    assert run(repo, capsys)[1] == said
    code, told = run(repo, capsys, gather=True)
    assert code == 0 and files(repo) == ["README.md", "mop.md", "stove.md"]
    assert (repo / "CHANGELOG.md").read_text() == f"{TOP}## 2026-01-08\n\n{block('clock')}\n{OLD}"
    assert [x for x in told.splitlines() if "not on main yet" in x] == [words.CHANGELOG_STAYS.format(file=f"changes/{n}.md") for n in ("mop", "stove")]


def test_a_name_used_again_after_its_gathering_is_a_new_change_and_a_checkout_behind_main_reads_its_own(repo, capsys):
    """Two trees main's newest commit alone would misread. A branch writes a file of a name main took and gathered before: not main's
    yet. A checkout that fetched a main which has since gathered a file it still holds: main took that one, on its day."""
    take(repo, "clock", "2026-01-08")
    behind = git(repo, "rev-parse", "HEAD")
    assert run(repo, capsys, gather=True)[0] == 0
    git(repo, "commit", "-q", "-am", "the gathering", day="2026-01-09")
    git(repo, "update-ref", "refs/remotes/origin/main", "main")
    branch(repo, "clock", text=block("clock", "its second change"))
    assert run(repo, capsys)[1].startswith(f"{block('clock', 'its second change')}\n## 2026-01-08\n\n{block('clock')}\n")
    assert "nothing to gather" in run(repo, capsys, gather=True)[1] and files(repo) == ["README.md", "clock.md"]
    git(repo, "checkout", "-q", "--detach", behind)
    assert run(repo, capsys) == (0, f"## 2026-01-08\n\n{block('clock')}\n{OLD}")


def test_a_file_that_comes_as_one_like_it_goes_is_mains_from_that_day_too(repo, capsys):
    """git calls such a pair a rename, which adds no file: a gathering that writes its own record as it takes another's away."""
    take(repo, "clock", "2026-01-08")
    git(repo, "mv", "changes/clock.md", "changes/fan.md")
    git(repo, "commit", "-q", "-m", "one goes and one comes", day="2026-01-09")
    assert run(repo, capsys) == (0, f"## 2026-01-09\n\n{block('clock')}\n{OLD}")


def test_two_branches_off_one_main_merge_with_no_conflict_and_the_page_has_both(repo, capsys):
    """Why the folder is there: the same two changes written into CHANGELOG.md, each under the day's heading, do conflict."""
    for name in ("stove", "clock"):
        branch(repo, name)
    for name, day in (("stove", "2026-01-08"), ("clock", "2026-01-09")):
        merge(repo, name, day)                                 # a conflict would raise: plain `git merge`
    assert git(repo, "status", "--porcelain") == ""
    assert run(repo, capsys) == (0, f"## 2026-01-09\n\n{block('clock')}\n## 2026-01-08\n\n{block('stove')}\n{OLD}")
    for name in ("old-a", "old-b"):                            # the control: the way it was
        git(repo, "checkout", "-q", "-b", name, "main")
        (repo / "CHANGELOG.md").write_text(f"{TOP}## 2026-01-10\n\n{block(name)}\n{OLD}")
        git(repo, "commit", "-q", "-am", f"the {name} change")
    merge(repo, "old-a", "2026-01-10")
    with pytest.raises(subprocess.CalledProcessError):
        merge(repo, "old-b", "2026-01-10")
    assert git(repo, "diff", "--name-only", "--diff-filter=U") == "CHANGELOG.md"


# the gathering
def test_gather_moves_each_file_main_holds_into_the_changelog_and_a_second_one_moves_nothing(repo, capsys):
    for name, day in (("stove", "2026-01-04"), ("clock", "2026-01-06"), ("fan", "2026-01-08"), ("mop", "2026-01-08")):
        take(repo, name, day)
    page = run(repo, capsys)[1]
    code, told = run(repo, capsys, gather=True)
    assert code == 0 and (repo / "CHANGELOG.md").read_text() == TOP + page and files(repo) == ["README.md"]      # the page, as printed
    assert told.splitlines() == [f"{words.DONE} 4 changes gathered into CHANGELOG.md", "changes/mop.md: under 2026-01-08",
                                 "changes/fan.md: under 2026-01-08", "changes/clock.md: under 2026-01-06", "changes/stove.md: under 2026-01-04"]
    assert all(x in (repo / "CHANGELOG.md").read_text() for x in OLD.split("\n\n"))                              # no block of its own moved
    for _ in ("before its commit", "after it"):
        assert run(repo, capsys, gather=True) == (0, f"{words.NOTHING} {words.CHANGELOG_NONE}\n")
        assert (repo / "CHANGELOG.md").read_text() == TOP + page and files(repo) == ["README.md"]
        git(repo, "commit", "-q", "--allow-empty", "-am", "the gathering", day="2026-01-09")
    assert run(repo, capsys) == (0, page)                                                                        # the page reads the same


def test_the_dry_run_says_what_it_would_move_and_writes_nothing(repo, capsys):
    take(repo, "clock", "2026-01-08")
    branch(repo, "stove")
    for gather in (True, False):                               # --dry-run alone is the gathering's
        code, told = run(repo, capsys, gather=gather, dry=True)
        assert code == 0 and told.splitlines() == [f"{words.WORKING} 1 change would be gathered into CHANGELOG.md; nothing written",
                                                   "changes/clock.md: under 2026-01-08", "changes/stove.md: stays, not on main yet"]
    assert (repo / "CHANGELOG.md").read_text() == TOP + OLD and files(repo) == ["README.md", "clock.md", "stove.md"]
    assert git(repo, "status", "--porcelain") == ""


@pytest.mark.parametrize("dry", [False, True])
def test_outside_a_git_checkout_it_gathers_nothing_and_says_why_in_one_line_and_still_prints(repo, capsys, dry):
    """A release unpacked: the files are there and no day is known. A folder inside another repository is no checkout of its own."""
    take(repo, "clock", "2026-01-08")
    shutil.rmtree(repo / ".git")
    for where in ("no repository", "inside another"):
        if where == "inside another":
            git(repo.parent, "init", "-q", "-b", "main")
            git(repo.parent, "add", "-A")
            git(repo.parent, "commit", "-q", "-m", "a checkout kept in another")
        code, told = run(repo, capsys, gather=True, dry=dry)
        assert code == 1 and told == f"{words.NOT_DONE} {words.CHANGELOG_NO_GIT}\n" and told.count("\n") == 1, where
        assert (repo / "CHANGELOG.md").read_text() == TOP + OLD and files(repo) == ["README.md", "clock.md"], where
        assert run(repo, capsys) == (0, f"{block('clock')}\n{OLD}"), where


@pytest.mark.parametrize("how", ["no main", "one commit of it"])
def test_a_checkout_without_mains_history_gathers_nothing_and_says_why(repo, tmp_path, capsys, how):
    """A CI's own checkout of one commit has no main, and a clone cut at its newest commit has one that seems to add every file that
    day: no day is guessed from either."""
    take(repo, "clock", "2026-01-08")
    take(repo, "fan", "2026-01-09")
    (repo / "changes" / "fan.md").unlink()
    git(repo, "commit", "-q", "-am", "a later commit", day="2026-01-10")
    if how == "no main":
        git(repo, "checkout", "-q", "--detach")
        git(repo, "branch", "-D", "main")
    else:
        git(tmp_path, "clone", "-q", "--depth", "1", f"file://{repo}", "cut-short")
        repo = tmp_path / "cut-short"
    assert run(repo, capsys, gather=True) == (1, f"{words.NOT_DONE} {words.CHANGELOG_NO_MAIN}\n")
    assert files(repo) == ["README.md", "clock.md"] and run(repo, capsys) == (0, f"{block('clock')}\n{OLD}")


# the command
def test_yerk_changelog_prints_this_checkouts_page_and_its_flags_reach_the_gathering(monkeypatch, repo, capsys):
    assert cli.main(["changelog"]) == 0
    said = capsys.readouterr().out
    text = (REPO / "CHANGELOG.md").read_text()
    assert said.endswith(text[text.index("\n## "):].rpartition("\n## ")[2]) and not said.startswith("# Changelog")
    take(repo, "clock", "2026-01-08")
    monkeypatch.setattr(changelog, "REPO", repo)
    assert cli.main(["changelog", "--gather", "--dry-run"]) == 0 and files(repo) == ["README.md", "clock.md"]
    assert cli.main(["changelog", "--gather"]) == 0 and files(repo) == ["README.md"]
    (repo / "CHANGELOG.md").unlink()                            # a package installed with no checkout beside it
    capsys.readouterr()
    assert cli.main(["changelog"]) == 1 and capsys.readouterr().err == f"{words.NOT_DONE} {words.CHANGELOG_NO_FILE}\n"


def test_a_reader_that_stops_early_ends_the_page_with_no_traceback():
    """`yerk changelog | head`: the page is longer than a pipe holds, so the rest of it meets a closed one."""
    p = subprocess.Popen([sys.executable, "-m", "yerk_ai.cli", "changelog"], cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert p.stdout and p.stderr and p.stdout.readline()
    p.stdout.close()
    said = p.stderr.read()
    p.stderr.close()
    assert (p.wait(timeout=60), said) == (0, b"")


# the folder in this repository
def misshapen(name: str, text: str) -> list[str]:
    """What a file under changes/ has that a block of CHANGELOG.md has not, so the gathered page would read wrong."""
    first, _, rest = text.partition("\n")
    return [why for why, bad in (("its first line is not `### <its name> (<what a person notices>)`", not re.fullmatch(rf"### {re.escape(name)} \(.+\)", first)),
                                 ("a heading of its own (a day is the gathering's)", re.search(r"^#{1,3} ", rest, re.M)),
                                 ("no bullet", not re.search(r"^- ", rest, re.M)), ("it does not end with one newline", not re.search(r"[^\n]\n\Z", text))) if bad]


def test_each_file_under_changes_is_one_changes_block_under_its_own_name():
    folder = REPO / "changes"
    found = {p.name: p.read_text() for p in sorted(folder.iterdir())}
    assert "README.md" in found and all(n.endswith(".md") for n in found), sorted(found)
    assert {n: bad for n, t in found.items() if n != "README.md" and (bad := misshapen(n.removesuffix(".md"), t))} == {}
    assert misshapen("clock", block("clock")) == []              # the check itself, on planted files
    assert len(misshapen("clock", f"## 2026-01-08\n\n{block('clock')}")) == 2 and len(misshapen("clock", block("stove"))) == 1
    assert len(misshapen("clock", "### clock (an example)\n\n## 2026-01-08\n")) == 2 and len(misshapen("clock", "")) == 3


def test_the_changelogs_head_and_the_contributors_page_point_at_the_folder():
    head = (REPO / "CHANGELOG.md").read_text().split("\n## ", 1)[0]
    said = " ".join(head.split())
    assert said.startswith("# Changelog One entry per merge to main, newest first: the date, the pull request, and what a person running Yerk AI notices. "
                           "The newest changes are one file each under `changes/` until they are gathered here; `yerk changelog` prints them with this page. ")
    assert "changes/README.md" in (REPO / "CONTRIBUTING.md").read_text()
    about = (REPO / "changes" / "README.md").read_text()
    assert len([x for x in about.splitlines() if x.strip() and not x.startswith("#")]) == 3
    assert all(x in about for x in ("`<branch>.md`", "`### <branch> (<what a person notices>)`", "`yerk changelog`", "`yerk changelog --gather`"))
