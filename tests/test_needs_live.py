"""Checks the live rule for a need a person merged (pipeline.by_hand, Pipeline.holds). `yerk needs done DAY N PR` records the
pull request's merge on the need's row, its full sha and that commit's own committer time (GitHub's merge commit, else the
newest of origin/main's made since the need was filed), or says none was found and writes nothing; a row with no merge (one
`done` recorded before) is live only on a deploy whose history holds a merge of its number made since its filing; a row
with its merge is judged by ancestry alone. This repository's history holds older pull requests of the same numbers, so a
number alone names no merge. The history here is a throwaway repository of empty commits, GitHub the fake `github.api` of
test_needs_pipeline. Every value here is a placeholder (decision 22)."""
from __future__ import annotations

import asyncio
import os
import subprocess
import time
from pathlib import Path

from test_needs import ASK, ops
from test_needs_pipeline import SLUG, pipe, row  # noqa: F401

from yerk_ai import cli, github, needs, pipeline, words
from yerk_ai.config import EXAMPLE_PRIVATE

DAY = 86400.0
ID = ("-c", "user.name=Example Builder", "-c", "user.email=builder-placeholder", "-c", "commit.gpgsign=false")


def git(repo: Path, *args: str, at: float | None = None) -> str:
    env = None if at is None else {**os.environ, "GIT_AUTHOR_DATE": f"@{int(at)} +0000", "GIT_COMMITTER_DATE": f"@{int(at)} +0000"}
    return subprocess.run(["git", *ID, "-C", str(repo), *args], capture_output=True, text=True, check=True, env=env).stdout.strip()


def history(tmp_path: Path, monkeypatch) -> Path:
    """A throwaway checkout the pipeline reads (pipeline.REPO), its origin the fake GitHub's repository."""
    repo = tmp_path / "checkout"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    git(repo, "remote", "add", "origin", f"https://github.com/{SLUG}.git")
    monkeypatch.setattr(pipeline, "REPO", repo)
    return repo


def commit(repo: Path, message: str, at: float, *parents: str) -> str:
    """An empty commit of `message` on `parents`, made at `at` (its author's and its committer's time): its full sha."""
    tree = subprocess.run(["git", "-C", str(repo), "mktree"], input="", capture_output=True, text=True, check=True).stdout.strip()
    return git(repo, "commit-tree", *(x for p in parents for x in ("-p", p)), "-m", message, tree, at=at)


def filed(y) -> tuple[str, float]:
    """Need 1, filed ten days ago on a minute: its day and that time."""
    base = (time.time() // 60) * 60 - 10 * DAY
    return needs.file(y.memory, y.state, "example-room", "m-1", *ASK, now=base, mine=y.owner)["day"], base


def done(y, day: str) -> int:
    return cli.main(["needs", "done", day, "1", "7", "--state", str(y.state), "--private", str(EXAMPLE_PRIVATE)])


def test_done_records_the_merge_made_since_the_filing_with_its_own_time_never_an_older_pull_request_of_its_number(tmp_path, monkeypatch, capsys):
    """No token: origin/main's history, where PR 7's number holds an older merge too. The newest merge of it made since the
    need was filed is recorded, its full sha and its committer time, never the command's time."""
    y, rec = ops(tmp_path)
    monkeypatch.setattr(github, "token", lambda private: "")
    day, base = filed(y)
    repo = history(tmp_path, monkeypatch)
    old = commit(repo, "Merge pull request #7 from example-owner/older-work\n\nan older pull request of the same number", base - 20 * DAY)
    mine = commit(repo, "Merge pull request #7 from example-owner/need-work\n\nsee a picture in a post", base + DAY, old)
    git(repo, "update-ref", "refs/remotes/origin/main", commit(repo, "a later change (#9)", base + 2 * DAY, mine))
    assert done(y, day) == 0 and capsys.readouterr().out == f"need 1 of {day}: merged, PR 7\n"
    r = row(y, day)
    assert (r["state"], r["pr"], r["merge"], r["merged_at"]) == ("merged", 7, mine, base + DAY) and len(mine) == 40


def test_done_finding_only_an_older_pull_requests_merge_of_its_number_says_so_and_writes_nothing(tmp_path, monkeypatch, capsys):
    y, rec = ops(tmp_path)
    monkeypatch.setattr(github, "token", lambda private: "")
    day, base = filed(y)
    repo = history(tmp_path, monkeypatch)
    old = commit(repo, "the older work (#7)", base - 20 * DAY)
    git(repo, "update-ref", "refs/remotes/origin/main", commit(repo, "Merge pull request #8 from example-owner/other", base + DAY, old))
    was, page = (y.state / needs.STORE).read_bytes(), (y.memory.root / needs.FOLDER / f"{day}.md").read_text()
    assert done(y, day) == 1
    assert capsys.readouterr().err == words.NEED_DONE_NONE.format(n=1, day=day, pr=7) + "\n"
    assert (y.state / needs.STORE).read_bytes() == was and (y.memory.root / needs.FOLDER / f"{day}.md").read_text() == page
    assert row(y, day)["state"] == "filed"


def test_done_takes_githubs_merge_commit_first_with_that_commits_own_time(pipe, tmp_path, monkeypatch, capsys):  # noqa: F811
    """GitHub's answer for PR 7 (the call the tick makes, `github.pull`) names its merge commit, here one a rebase made with no
    number line: it is recorded with its committer time, though origin/main holds a later commit naming the number."""
    y, rec, hub, units, rooms = pipe
    day, base = filed(y)
    repo = history(tmp_path, monkeypatch)
    landed = commit(repo, "the change itself, rebased", base + DAY)
    git(repo, "update-ref", "refs/remotes/origin/main", commit(repo, "Merge pull request #7 from example-owner/again", base + 2 * DAY, landed))
    hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": "a" * 40}, "merged": True, "merge_commit_sha": landed})
    assert done(y, day) == 0 and capsys.readouterr().out == f"need 1 of {day}: merged, PR 7\n"
    assert hub.calls == [("GET", f"/repos/{SLUG}/pulls/7", None)]
    assert (row(y, day)["merge"], row(y, day)["merged_at"]) == (landed, base + DAY)


def test_done_whose_github_merge_this_checkout_lacks_says_so_and_writes_nothing(pipe, tmp_path, monkeypatch, capsys):  # noqa: F811
    y, rec, hub, units, rooms = pipe
    day, base = filed(y)
    repo = history(tmp_path, monkeypatch)
    git(repo, "update-ref", "refs/remotes/origin/main", commit(repo, "Merge pull request #7 from example-owner/need-work", base + DAY))
    hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": "a" * 40}, "merged": True, "merge_commit_sha": "f" * 40})
    was = (y.state / needs.STORE).read_bytes()
    assert done(y, day) == 1
    assert capsys.readouterr().err == words.NEED_DONE_UNSEEN.format(n=1, day=day, pr=7, sha="f" * 7) + "\n"
    assert (y.state / needs.STORE).read_bytes() == was


def test_done_records_a_persons_merge_of_a_need_turned_down_with_its_sha_and_time(tmp_path, monkeypatch, capsys):
    """A need the owner turned down (needs.DOWN) and then merged by a person: `done`'s update holds for any row, so the
    merge is on the row; a step of the pipeline still changes such a need only where its own check says so."""
    y, rec = ops(tmp_path)
    monkeypatch.setattr(github, "token", lambda private: "")
    day, base = filed(y)
    assert needs.turn_down(y.memory, y.state, day, 1, {"why": "", "by": "", "down_at": time.time()})[0]["state"] == needs.DOWN
    repo = history(tmp_path, monkeypatch)
    git(repo, "update-ref", "refs/remotes/origin/main", mine := commit(repo, "a picture reader (#7)", base + DAY))
    assert done(y, day) == 0 and capsys.readouterr().out == f"need 1 of {day}: merged, PR 7\n"
    assert (row(y, day)["state"], row(y, day)["merge"], row(y, day)["merged_at"]) == ("merged", mine, base + DAY)


def test_a_deploy_of_the_merge_made_before_done_is_seen_and_nothing_is_deployed_again(pipe, tmp_path, monkeypatch):  # noqa: F811
    """The merge deployed and proven before a person ran `done`: its row's time is the merge's, so the deploy is read and
    the need is live on it; with the command's time the deploy went unseen and the same commit was deployed again."""
    y, rec, hub, units, rooms = pipe
    day, base = filed(y)
    repo = history(tmp_path, monkeypatch)
    git(repo, "update-ref", "refs/remotes/origin/main", mine := commit(repo, "Merge pull request #7 from example-owner/need-work", base + DAY))
    hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": "a" * 40}, "merged": True, "merge_commit_sha": mine})
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after=mine, outcome="proven", at=time.time() - 3600)
    assert done(y, day) == 0
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live" and units.argv == []


def test_a_need_merged_by_hand_with_no_sha_is_live_only_on_a_deploy_holding_a_merge_of_its_number_made_since_its_filing(pipe, tmp_path, monkeypatch):  # noqa: F811
    """A row `done` marked merged before it recorded the merge: no sha, the number alone. The first proven deploy holds an
    older pull request's merge of that number and not this need's: not live there. The next holds its own: live."""
    y, rec, hub, units, rooms = pipe
    day, base = filed(y)
    repo = history(tmp_path, monkeypatch)
    old = commit(repo, "Merge pull request #7 from example-owner/older-work", base - 20 * DAY)
    lacks = commit(repo, "another change", base + DAY, old)
    holds = commit(repo, "Merge pull request #7 from example-owner/need-work", base + 2 * DAY, lacks)
    asyncio.run(y.pipeline.set(row(y, day), {"state": "merged", "pr": 7, "merged_at": time.time() - 60}))
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after=lacks, outcome="proven")
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying" and "merge" not in row(y, day)
    y.ledger.deploy(kind="deploy", unit="yerkd", before=lacks, after=holds, outcome="proven")
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live"


def test_with_its_merge_on_the_row_holds_judges_by_ancestry_alone_never_by_its_number(pipe, tmp_path, monkeypatch):  # noqa: F811
    """Its merge here is a rebased commit with no number line; another line of history, made since its filing, names its
    number. A deploy holding the merge holds it; one holding only the number's line does not."""
    y, rec, hub, units, rooms = pipe
    day, base = filed(y)
    repo = history(tmp_path, monkeypatch)
    start = commit(repo, "the start", base - DAY)
    mine = commit(repo, "the change itself, rebased", base + DAY, start)
    later = commit(repo, "a later change", base + 3 * DAY, mine)
    named = commit(repo, "Merge pull request #7 from example-owner/need-work", base + 2 * DAY, start)
    r = {**row(y, day), "state": "merged", "pr": 7, "merge": mine}
    assert [y.pipeline.holds(x, r) for x in (mine, later, named, start)] == [True, True, False, False]
