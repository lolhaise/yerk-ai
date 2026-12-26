"""Checks the needs pipeline with [needs] at_once above 1 (pipeline.py): up to that many needs built, checked, fixed and read
cold side by side, each landed one at a time in order (the land line), its head caught up with main at its turn (a fold),
merges paused by a failed deploy, the need workers spread over the accounts, and the test slots (hold.py). GitHub is a fake
`github.api`, the deploy unit a fake systemd-run, the workers the fake units of test_pictures. Every room, need, account and
sha here is made up."""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_needs import need, ops
from test_needs_pipeline import GREEN, ID, SLUG, TOK, Deploys, Hub, commit, daemon_tree, end, git, role, row

from yerk_ai import cli, github, hold, jobs, needs, owndocs, pipeline, words, workers
from yerk_ai.config import REPO, head

NAMES = ("north-acct", "south-acct", "east-acct", "west-acct", "middle-acct")
SIX = [("example-room", "what does this poster say", "no reader", "read a poster aloud"),
       ("her-room", "how long is this trail", "no map tool", "measure a trail on a map"),
       ("example-room", "when does the bakery open", "no hours tool", "look up opening hours"),
       ("her-room", "what key is this song in", "no audio tool", "name the key of a song"),
       ("example-room", "how heavy is this parcel", "no scale", "weigh a parcel from a photo"),
       ("her-room", "which bus goes to the museum", "no transit tool", "plan a bus route")]


@pytest.fixture
def wide(tmp_path, monkeypatch):
    """The pipe of test_needs_pipeline at [needs] at_once 5, five made-up accounts, each week as `weeks` says (none: unread)."""
    y, rec = ops(tmp_path, "example-room", "her-room")
    y.conf["needs"] = {"repo": SLUG, "sensitive": [], "at_once": 5}
    hub, units = Hub(), Deploys()
    monkeypatch.setattr(github, "api", hub)
    monkeypatch.setattr(github, "token", lambda private: TOK)
    y.pipeline.units = units
    y.pipeline.tree = tmp_path / "no-checkout"
    y.workers.accounts[:] = [dataclasses.replace(y.workers.accounts[0], name=n, order=i) for i, n in enumerate(NAMES)]
    weeks: dict[str, float] = {}
    monkeypatch.setattr(y.jobs, "week", lambda a, now: {"pct": weeks[a.name], "resets": None} if a.name in weeks else None)
    return y, rec, hub, units, weeks


def filed(y, k: int) -> str:
    """The first k of SIX filed, each a need of its own: their day."""
    return [need(y, room, *ask) for room, *ask in SIX[:k]][0]["day"]


def account(y, wid: str) -> str:
    return y.ledger.worker_get(wid)["account"]


def on_pr(y, hub, day: str, n: int, pr: int, sha: str, green: bool = True, **more) -> None:
    """Need n on PR `pr` at `sha`: its row, its PR and its head's checks (all green, or none yet)."""
    asyncio.run(y.pipeline.set(row(y, day, n), {"state": "pr", "pr": pr, "head": sha, "branch": f"need-{day}-{n}", "since": time.time(),
                                                 "worker": "", **more}))
    hub.routes[("GET", f"/repos/{SLUG}/pulls/{pr}")] = (200, {"head": {"sha": sha}, "merged": False, "state": "open"})
    hub.routes[("GET", f"/repos/{SLUG}/commits/{sha}/status")] = (200, {"state": "success", "statuses": GREEN} if green
                                                                   else {"state": "pending", "statuses": []})
    hub.routes[("PUT", f"/repos/{SLUG}/pulls/{pr}/merge")] = (200, {"merged": True, "sha": head(REPO)})


def merges(hub) -> list[tuple[str, str]]:
    return [(c[1], c[2]["sha"]) for c in hub.calls if c[0] == "PUT"]


def ready(y, day: str, n: int, pr: int, sha: str, **more) -> None:
    asyncio.run(y.pipeline.set(row(y, day, n), {"state": "ready", "pr": pr, "head": sha, "read_head": sha, "worker": "", **more}))


def proven(y) -> None:
    """A proven deploy of the checkout's own head, which every merge here names: the need merged goes live on the next tick."""
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after=head(REPO), outcome="proven")


# D1, D2, D3: the road's count
def test_at_once_five_starts_five_builders_queues_the_sixth_as_the_road_is_full_and_starts_it_once_one_is_held(wide):
    y, rec, hub, units, weeks = wide
    weeks.update(dict.fromkeys(NAMES, 20))               # each account may take a second need worker: the road is the test
    day = filed(y, 5)
    assert [row(y, day, k)["state"] for k in range(1, 6)] == ["building"] * 5 and len(y.workers.launcher.calls) == 5
    assert need(y, *SIX[5])["n"] == 6
    assert row(y, day, 6)["state"] == "queued" and len(y.workers.launcher.calls) == 5
    assert rec.lines[-1] == words.NEED_QUEUED_FULL.format(n=6, room="her-room", ability=SIX[5][3], on=5)
    assert rec.lines[-1].endswith("; queued, the road is full (5 needs on it)") and "need 1" not in rec.lines[-1]
    asyncio.run(y.pipeline.stop(row(y, day, 2), "held", "a placeholder reason"))
    assert row(y, day, 6)["state"] == "building" and len(y.workers.launcher.calls) == 6
    assert rec.lines[-1] == words.NEED_STARTS.format(n=6, room="her-room", ability=SIX[5][3])


# D9: the accounts
def test_need_builders_go_one_an_account_by_the_week_none_past_week_stop_a_second_only_under_second_under(wide):
    y, rec, hub, units, weeks = wide
    y.conf["needs"]["at_once"] = 9                       # the road is not what stops a start here
    a, b, c, d = NAMES[:4]
    y.workers.accounts[:] = y.workers.accounts[:4]
    weeks.update({a: 10, b: 40, c: 95, d: 20})
    day = filed(y, 5)
    on = [account(y, row(y, day, k)["worker"]) for k in range(1, 6)]
    assert on[:3] == [a, d, b]                           # one an account first, the lowest week first; 95 is past week_stop
    assert on[3:] == [a, d] and c not in on               # then a second, each under second_under; never a third
    assert len(y.workers.launcher.calls) == 5 and words.NEED_NO_ACCOUNT not in rec.lines
    weeks.update({a: 95, b: 95, c: 95, d: 95})
    assert need(y, *SIX[5])["n"] == 6
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 6)["state"] == "queued" and len(y.workers.launcher.calls) == 5
    assert rec.lines.count(words.NEED_NO_ACCOUNT) == 1


def test_a_worker_of_no_need_starts_beside_a_needs_worker_on_its_account_and_a_third_need_worker_there_waits(wide):
    y, rec, hub, units, weeks = wide
    w, acct = y.workers, NAMES[0]
    first = asyncio.run(w.start("example-room", "build a placeholder", account=acct, more={"need": {"day": "2026-01-01", "n": 1}}))
    other = asyncio.run(w.start("example-room", "run a placeholder job", account=acct))
    assert "waiting" not in first and "waiting" not in other and len(w.launcher.calls) == 2
    second = asyncio.run(w.start("example-room", "read a placeholder", account=acct, more={"need": {"day": "2026-01-01", "n": 2}}))
    third = asyncio.run(w.start("example-room", "fix a placeholder", account=acct, more={"need": {"day": "2026-01-01", "n": 3}}))
    assert "waiting" not in second and third["waiting"] == words.WAITING_ACCOUNT and len(w.launcher.calls) == 3
    assert (w.busy(acct), w.busy(acct, True), w.needs_on(acct)) == (1, 2, 3)


# D4: the land line
def test_a_cold_reads_merge_while_another_need_holds_the_land_line_is_ready_and_merges_its_read_head_once_the_line_frees(wide):
    y, rec, hub, units, weeks = wide
    day = filed(y, 2)
    on_pr(y, hub, day, 1, 7, "a" * 40, green=False, landing=time.time())          # need 1 holds the line, its checks running
    on_pr(y, hub, day, 2, 8, "b" * 40)
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 2)["state"] == "reading" and role(y, row(y, day, 2)["worker"])["role"] == "read"
    end(y, row(y, day, 2)["worker"], "merge")
    r = row(y, day, 2)
    assert (r["state"], r["read_head"], merges(hub)) == ("ready", "b" * 40, [])
    assert rec.lines[-1] == words.NEED_READY.format(n=2, pr=8, sha="bbbbbbb", ahead=1)
    assert needs.said(r) == "PR 8 read cold at bbbbbbb, waiting its turn to land"
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 2)["state"] == "ready" and merges(hub) == []
    asyncio.run(y.pipeline.stop(row(y, day, 1), "held", "a placeholder reason"))    # the line passes on
    assert not row(y, day, 1)["landing"]
    asyncio.run(y.pipeline.tick())
    assert merges(hub) == [(f"/repos/{SLUG}/pulls/8/merge", "b" * 40)] and row(y, day, 2)["state"] == "merged"
    assert words.NEED_LANDING.format(n=2, pr=8) in rec.lines and not row(y, day, 2)["landing"]


def test_each_new_line_at_its_widest_is_one_line_that_fits_a_rooms_line():
    n, ab, room, sha = words.NEED_OF.format(n=99999, day="2026-12-31"), "x" * 80, "r" * 64, "f" * 7
    said = [words.NEED_QUEUED_FULL.format(n=n, room=room, ability=ab, on=99), words.NEED_READY.format(n=n, pr=99999, sha=sha, ahead=99),
            words.NEED_LANDING.format(n=n, pr=99999), words.NEED_FOLDING.format(n=n, pr=99999), words.NEED_FOLDED.format(n=n, pr=99999),
            words.NEED_LINE_PAUSED.format(n=n), words.NEED_LINE_RESUMED, words.NEED_NO_ACCOUNT,
            words.HOLD_NO_SLOT.format(span=words.span(hold.WAIT_MINUTES * 60), code=hold.WAITED)]
    assert all(len(x) <= jobs.ALERT_MAX and "\n" not in x for x in said), [len(x) for x in said]
    assert said[0].endswith("; queued, the road is full (99 needs on it)") and said[1].endswith(", so it waits its turn to land, 99 ahead of it")


# D5, D6: the fold and the carry
@pytest.mark.parametrize("same", [True, False])
def test_a_ready_need_behind_main_is_folded_uncounted_and_merges_on_its_read_when_its_own_change_is_the_same(wide, tmp_path, same):
    y, rec, hub, units, weeks = wide
    day = filed(y, 1)
    tree = daemon_tree(y, tmp_path, {"yerk_ai/tool.py": "x = 1\n", "budgets.toml": "[code]\nlines = 10\n", "changes/README.md": "# changes\n"})
    wt = tmp_path / "builder-wt"
    sha = commit(tree, wt, f"need-{day}-1", {"yerk_ai/tool.py": "x = 1\ny = 2\n", (record := f"changes/need-{day}-1.md"): "- a placeholder block\n"})
    git(tree, *ID, "commit", "-q", "--allow-empty", "-m", "main moves")
    (tree / "budgets.toml").write_text("[code]\nlines = 12\n")
    git(tree, "add", "-A")
    git(tree, *ID, "commit", "-q", "-m", "main moves its papers")
    git(tree, "update-ref", "refs/remotes/origin/main", "main")
    on_pr(y, hub, day, 1, 7, sha)
    ready(y, day, 1, 7, sha)
    asyncio.run(y.pipeline.tick())                       # it takes the line; behind main: a fold
    r = row(y, day, 1)
    assert r["state"] == "folding" and role(y, r["worker"])["role"] == "fold" and int(r.get("fixes") or 0) == 0 and r["landing"]
    assert rec.lines[-1] == words.NEED_FOLDING.format(n=1, pr=7) and merges(hub) == []
    brief = Path(y.ledger.worker_get(r["worker"])["brief"]).read_text()
    assert words.NEED_FOLD in brief and "uv run yerk docs own" in brief and SIX[0][1] not in brief      # never the asks
    assert f"CHANGELOG.md and changes/ are main's, and the branch's own record is its one file, {record}" in brief and "keeps every block" not in brief
    git(wt, *ID, "merge", "-q", "--no-edit", "origin/main")
    (wt / record).write_text("- a placeholder block, its words mended in the fold\n")       # the need's record is no code: a paper
    if not same:                                         # the fold changed the need's own code too
        (wt / "yerk_ai" / "tool.py").write_text("x = 1\ny = 3\n")
    git(wt, "add", "-A")
    git(wt, *ID, "commit", "-q", "-m", "the fold")
    folded = git(wt, "rev-parse", "HEAD")
    end(y, r["worker"], f"fixed: {folded[:7]}")
    assert row(y, day, 1)["state"] == "pr" and rec.lines[-1] == words.NEED_FOLDED.format(n=1, pr=7)
    on_pr(y, hub, day, 1, 7, folded, landing=row(y, day, 1)["landing"])
    asyncio.run(y.pipeline.tick())
    if same:
        assert merges(hub) == [(f"/repos/{SLUG}/pulls/7/merge", folded)] and row(y, day, 1)["state"] == "merged"
        assert int(row(y, day, 1).get("fixes") or 0) == 0
    else:
        assert merges(hub) == [] and row(y, day, 1)["state"] == "reading" and role(y, row(y, day, 1)["worker"])["role"] == "read"


# D7: merges in order, one deploy at a time
def test_a_ready_need_waits_while_the_one_ahead_deploys_and_two_ready_needs_merge_in_their_order_the_first_rooms_first(wide):
    y, rec, hub, units, weeks = wide
    day = filed(y, 4)
    asyncio.run(y.pipeline.set(row(y, day, 1), {"state": "deploying", "pr": 7, "merged_at": time.time() - 60, "merge": head(REPO),
                                                 "unit": "yerk-deploy-ex", "deploy_at": time.time() - 30}))
    units.busy = {"yerk-deploy-ex"}
    on_pr(y, hub, day, 2, 8, "b" * 40)
    ready(y, day, 2, 8, "b" * 40, landing=time.time())   # it holds the line, the one ahead deploying
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 2)["state"] == "ready" and merges(hub) == []
    units.busy = set()
    proven(y)
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 1)["state"] == "live" and row(y, day, 2)["state"] == "merged"
    assert merges(hub) == [(f"/repos/{SLUG}/pulls/8/merge", "b" * 40)]
    y.conf["needs"]["first"] = ["her-room"]
    proven(y)
    asyncio.run(y.pipeline.tick())                       # need 2 live: the line is free
    on_pr(y, hub, day, 3, 9, "c" * 40)
    on_pr(y, hub, day, 4, 10, "d" * 40)
    ready(y, day, 3, 9, "c" * 40)
    ready(y, day, 4, 10, "d" * 40)
    asyncio.run(y.pipeline.tick())
    assert merges(hub)[1:] == [(f"/repos/{SLUG}/pulls/10/merge", "d" * 40)] and row(y, day, 3)["state"] == "ready"
    proven(y)
    asyncio.run(y.pipeline.tick())
    assert merges(hub)[1:] == [(f"/repos/{SLUG}/pulls/10/merge", "d" * 40), (f"/repos/{SLUG}/pulls/9/merge", "c" * 40)]


def test_a_failed_deploy_pauses_merges_not_builds_and_yerk_needs_resume_lets_the_merge_go(wide, capsys):
    y, rec, hub, units, weeks = wide
    day = filed(y, 3)
    asyncio.run(y.pipeline.set(row(y, day, 1), {"state": "deploying", "pr": 7, "merged_at": time.time() - 60, "merge": "e" * 40,
                                                 "unit": "yerk-deploy-ex", "deploy_at": time.time() - 30}))
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after="e" * 7, outcome="failed", note="a placeholder failure")
    on_pr(y, hub, day, 2, 8, "b" * 40)
    ready(y, day, 2, 8, "b" * 40)
    asyncio.run(y.pipeline.set(row(y, day, 3), {"state": "queued", "worker": ""}))
    calls = len(y.workers.launcher.calls)
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 1)["state"] == "held" and rec.lines.count(words.NEED_LINE_PAUSED.format(n=1)) == 1
    assert row(y, day, 2)["state"] == "ready" and merges(hub) == []
    assert row(y, day, 3)["state"] == "building" and len(y.workers.launcher.calls) == calls + 1
    asyncio.run(y.pipeline.tick())
    assert merges(hub) == [] and rec.lines.count(words.NEED_LINE_PAUSED.format(n=1)) == 1
    assert cli.main(["needs", "resume", "--state", str(y.state)]) == 0
    assert capsys.readouterr().out.strip() == words.NEED_LINE_RESUMED
    asyncio.run(y.pipeline.tick())
    assert merges(hub) == [(f"/repos/{SLUG}/pulls/8/merge", "b" * 40)] and words.NEED_LINE_RESUMED in rec.lines


# D8: nothing waits on a stuck need
def test_a_need_stuck_on_its_checks_shuts_nothing_and_goes_back_to_pr_while_others_are_in_flight(wide):
    y, rec, hub, units, weeks = wide
    day = filed(y, 2)
    on_pr(y, hub, day, 1, 7, "a" * 40, green=False)
    asyncio.run(y.pipeline.stop(row(y, day, 1), "stuck", words.NEED_REACH_NEVER.format(head="aaaaaaa", span="4 h"), on="reach"))
    asyncio.run(y.pipeline.set(row(y, day, 2), {"state": "queued", "worker": ""}))
    assert pipeline.waiting(row(y, day, 1))
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 2)["state"] == "building"
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 1)["state"] == "pr" and not row(y, day, 1).get("owed") and row(y, day, 2)["state"] == "building"
    assert words.NEED_LATE.format(n=1, pr=7) in rec.lines


# D10: the order key
def test_a_first_rooms_queued_need_starts_first_and_lands_first(wide):
    y, rec, hub, units, weeks = wide
    y.conf["needs"].update({"at_once": 2, "first": ["her-room"]})
    day = filed(y, 4)                                    # 1 and 2 build; 3 (example-room) and 4 (her-room) queued
    assert [row(y, day, k)["state"] for k in range(1, 5)] == ["building", "building", "queued", "queued"]
    asyncio.run(y.pipeline.stop(row(y, day, 1), "held", "a placeholder reason"))
    assert row(y, day, 4)["state"] == "building" and row(y, day, 3)["state"] == "queued"
    asyncio.run(y.pipeline.stop(row(y, day, 2), "held", "a placeholder reason"))
    assert row(y, day, 3)["state"] == "building"
    for n, pr in ((3, 9), (4, 10)):
        on_pr(y, hub, day, n, pr, f"{n}" * 40)
        ready(y, day, n, pr, f"{n}" * 40)
    asyncio.run(y.pipeline.tick())
    assert merges(hub) == [(f"/repos/{SLUG}/pulls/10/merge", "4" * 40)] and row(y, day, 3)["state"] == "ready"


# D13: the reach clock
def test_three_heads_with_no_status_the_third_is_not_stuck_at_reach_minutes_and_is_at_three_times_it(wide):
    y, rec, hub, units, weeks = wide
    day = filed(y, 3)
    asyncio.run(y.pipeline.tick())                       # the hold's record written: the clocks count on it
    t0 = time.time()
    for n in (1, 2, 3):
        on_pr(y, hub, day, n, 6 + n, f"{n}" * 40, green=False)
        asyncio.run(y.pipeline.set(row(y, day, n), {"seen": t0 + n, "reached": 0, "checks": {}, "clocked": f"{n}" * 40,
                                                     "epoch": y.pipeline.kept()["epoch"]}))
    reach = pipeline.REACH * 60
    y.pipeline.now = lambda: t0 + 3 + reach + 60
    asyncio.run(y.pipeline.tick())
    assert [row(y, day, n)["state"] for n in (1, 2, 3)] == ["stuck", "pr", "pr"]
    y.pipeline.now = lambda: t0 + 3 + 2 * reach + 60
    asyncio.run(y.pipeline.tick())
    assert [row(y, day, n)["state"] for n in (2, 3)] == ["stuck", "pr"]
    y.pipeline.now = lambda: t0 + 3 + 3 * reach + 60
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 3)["state"] == "stuck" and row(y, day, 3)["on"] == "reach"


# D12: the line file
def test_the_line_file_holds_the_land_head_first_then_the_ready_heads_in_order_only_pr_and_head_at_0600(wide):
    y, rec, hub, units, weeks = wide
    day = filed(y, 3)
    on_pr(y, hub, day, 3, 9, "c" * 40, green=False, landing=time.time())          # it holds the line, its checks running
    for n, pr in ((2, 8), (1, 7)):
        on_pr(y, hub, day, n, pr, f"{n}" * 40)
        ready(y, day, n, pr, f"{n}" * 40)
    asyncio.run(y.pipeline.tick())
    f = y.state / pipeline.LINE
    assert json.loads(f.read_text()) == [{"pr": 9, "head": "c" * 40}, {"pr": 7, "head": "1" * 40}, {"pr": 8, "head": "2" * 40}]
    assert oct(f.stat().st_mode & 0o777) == "0o600"
    assert {f"docs/{n}" for n in owndocs.pages()} <= set(pipeline.PAPERS)


def test_the_fold_words_name_the_papers_two_branches_still_meet_on():
    """A change's record is a file of its own, so a fold's conflicts are in abilities.toml's lines, GUIDE's sentences and the dated
    notes of budgets.toml: never CHANGELOG.md, which no branch edits."""
    assert "conflict in abilities.toml's lines, in docs/GUIDE.md's sentences and in budgets.toml's dated notes, a figure both sides wrote" in words.NEED_FOLD
    assert "CHANGELOG" not in words.NEED_FOLD and {"CHANGELOG.md", "changes"} <= set(pipeline.PAPERS)


def test_at_once_one_writes_no_line_file_and_a_cold_reads_merge_merges_at_once(wide):
    y, rec, hub, units, weeks = wide
    y.conf["needs"]["at_once"] = 1
    day = filed(y, 1)
    on_pr(y, hub, day, 1, 7, "a" * 40)
    asyncio.run(y.pipeline.tick())
    end(y, row(y, day, 1)["worker"], "merge")
    assert merges(hub) == [(f"/repos/{SLUG}/pulls/7/merge", "a" * 40)] and not (y.state / pipeline.LINE).exists()



def lined(y, hub) -> tuple[str, Path]:
    """Need 3 holds the land line with its checks running, needs 1 and 2 ready: the line file after one tick."""
    day = filed(y, 3)
    on_pr(y, hub, day, 3, 9, "c" * 40, green=False, landing=time.time())
    for n, pr in ((1, 7), (2, 8)):
        on_pr(y, hub, day, n, pr, f"{n}" * 40)
        ready(y, day, n, pr, f"{n}" * 40)
    asyncio.run(y.pipeline.tick())
    return day, y.state / pipeline.LINE


def test_a_line_that_stands_still_is_written_again_on_every_tick_the_same_bytes_its_time_fresh(wide):
    y, rec, hub, units, weeks = wide
    day, f = lined(y, hub)
    text = f.read_bytes()
    old = time.time() - 11 * 60                          # the line has stood still eleven minutes
    os.utime(f, (old, old))
    asyncio.run(y.pipeline.tick())
    assert abs(time.time() - f.stat().st_mtime) < 60 and f.read_bytes() == text
    assert [x["pr"] for x in json.loads(text)] == [9, 7, 8] and oct(f.stat().st_mode & 0o777) == "0o600"


def test_the_line_file_written_at_five_is_removed_at_the_first_tick_at_at_once_one_never_left_with_its_heads(wide):
    y, rec, hub, units, weeks = wide
    day, f = lined(y, hub)
    assert f.exists()
    y.conf["needs"]["at_once"] = 1                       # lowered while need 3 holds the line and two are ready
    asyncio.run(y.pipeline.tick())
    assert not f.exists()
    asyncio.run(y.pipeline.tick())
    assert not f.exists()


def test_at_five_with_no_need_landing_and_none_ready_the_line_file_is_removed_never_left_holding_none(wide):
    y, rec, hub, units, weeks = wide
    day, f = lined(y, hub)
    assert [x["pr"] for x in json.loads(f.read_text())] == [9, 7, 8]
    for n in (1, 2, 3):                                  # each off the line: no need landing and none ready
        asyncio.run(y.pipeline.stop(row(y, day, n), "held", "a placeholder reason"))
    asyncio.run(y.pipeline.tick())
    assert not f.exists()
    asyncio.run(y.pipeline.tick())
    assert not f.exists()


# a ready need's pull request merged by a person
def test_a_ready_need_a_person_merged_is_merged_within_a_tick_deploys_once_the_one_ahead_is_live_and_goes_live_never_held(wide, monkeypatch):
    y, rec, hub, units, weeks = wide
    day = filed(y, 3)
    monkeypatch.setattr(y.pipeline, "holds", lambda after, r: after == r.get("merge"))     # a deploy holds the merge it names
    asyncio.run(y.pipeline.set(row(y, day, 1), {"state": "deploying", "pr": 7, "merged_at": time.time() - 60, "merge": "1" * 40,
                                                 "unit": "yerk-deploy-ex", "deploy_at": time.time() - 30}))
    units.busy = {"yerk-deploy-ex"}
    for n, pr in ((2, 8), (3, 9)):
        on_pr(y, hub, day, n, pr, f"{n}" * 40)
        ready(y, day, n, pr, f"{n}" * 40)
    hub.routes[("GET", f"/repos/{SLUG}/pulls/8")] = (200, {"head": {"sha": "2" * 40}, "merged": True, "state": "closed",
                                                          "merge_commit_sha": "f" * 40})
    hub.routes[("PUT", f"/repos/{SLUG}/pulls/8/merge")] = (405, {"message": "Pull Request is not mergeable"})
    asyncio.run(y.pipeline.tick())
    r2 = row(y, day, 2)
    assert r2["state"] == "merged" and r2["merge"] == "f" * 40 and r2.get("merged_at") and not r2.get("landing")
    assert rec.lines.count(words.NEED_MERGED.format(n=needs.called(y.state, r2), pr=8)) == 1 and row(y, day, 3)["state"] == "ready"
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 2)["state"] == "merged" and units.argv == []                # one deploy at a time: the one ahead runs
    units.busy = set()
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after="1" * 40, outcome="proven")
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 1)["state"] == "live" and row(y, day, 2)["state"] == "deploying" and len(units.argv) == 1
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after="f" * 40, outcome="proven")
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 2)["state"] == "live" and not row(y, day, 2).get("why")
    assert not [c for c in hub.calls if c[0] == "PUT" and c[1].endswith("/8/merge")]


def test_a_land_turns_merge_refused_on_a_pull_request_a_person_merged_takes_the_merged_road_never_held(wide, monkeypatch):
    y, rec, hub, units, weeks = wide
    day = filed(y, 2)
    on_pr(y, hub, day, 2, 8, "b" * 40)
    ready(y, day, 2, 8, "b" * 40, landing=time.time())   # it holds the line, nothing ahead of it
    hub.routes[("PUT", f"/repos/{SLUG}/pulls/8/merge")] = (405, {"message": "Pull Request is not mergeable"})

    def raced(method, path, tok, body=None):             # a person merged it a moment before the land turn's merge reached GitHub
        if method == "PUT":
            hub.routes[("GET", f"/repos/{SLUG}/pulls/8")] = (200, {"head": {"sha": "b" * 40}, "merged": True, "state": "closed",
                                                                  "merge_commit_sha": "f" * 40})
        return hub(method, path, tok, body)

    monkeypatch.setattr(github, "api", raced)
    asyncio.run(y.pipeline.tick())
    r2 = row(y, day, 2)
    assert merges(hub) == [(f"/repos/{SLUG}/pulls/8/merge", "b" * 40)]
    assert r2["state"] == "merged" and r2["merge"] == "f" * 40 and not r2.get("landing") and not r2.get("why")
    assert rec.lines.count(words.NEED_MERGED.format(n=needs.called(y.state, r2), pr=8)) == 1


# a pause never outlives its road and never blocks in silence
def test_a_pause_left_by_a_deploy_that_failed_at_five_is_cleared_at_one_said_once_and_at_five_again_the_next_ready_need_merges(wide):
    y, rec, hub, units, weeks = wide
    day = filed(y, 3)
    asyncio.run(y.pipeline.set(row(y, day, 1), {"state": "deploying", "pr": 7, "merged_at": time.time() - 60, "merge": "e" * 40,
                                                 "unit": "yerk-deploy-ex", "deploy_at": time.time() - 30}))
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after="e" * 7, outcome="failed", note="a placeholder failure")
    asyncio.run(y.pipeline.tick())
    assert row(y, day, 1)["state"] == "held" and y.pipeline.paused()
    y.conf["needs"]["at_once"] = 1
    asyncio.run(y.pipeline.tick())
    assert not y.pipeline.paused() and rec.lines.count(words.NEED_LINE_RESUMED) == 1
    asyncio.run(y.pipeline.tick())
    assert rec.lines.count(words.NEED_LINE_RESUMED) == 1 and row(y, day, 1)["state"] == "held"
    y.conf["needs"]["at_once"] = 5                       # raised again: a ready need lands in its turn
    on_pr(y, hub, day, 2, 8, "b" * 40)
    ready(y, day, 2, 8, "b" * 40)
    asyncio.run(y.pipeline.tick())
    assert merges(hub) == [(f"/repos/{SLUG}/pulls/8/merge", "b" * 40)] and row(y, day, 2)["state"] == "merged"
    assert rec.lines.count(words.NEED_LINE_RESUMED) == 1


def test_a_need_that_takes_the_line_while_it_is_paused_is_told_once_with_its_own_number_and_does_not_merge(wide):
    y, rec, hub, units, weeks = wide
    day = filed(y, 2)
    asyncio.run(y.pipeline.set(row(y, day, 1), {"state": "deploying", "pr": 7, "merged_at": time.time() - 60, "merge": "e" * 40,
                                                 "unit": "yerk-deploy-ex", "deploy_at": time.time() - 30}))
    asyncio.run(y.pipeline.failed(row(y, day, 1), "deploy failed: a placeholder"))
    assert y.pipeline.paused()
    on_pr(y, hub, day, 2, 8, "b" * 40)
    ready(y, day, 2, 8, "b" * 40)
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    two = needs.called(y.state, row(y, day, 2))
    assert row(y, day, 2)["landing"] and rec.lines.count(words.NEED_LANDING.format(n=two, pr=8)) == 1
    assert rec.lines.count(words.NEED_LINE_PAUSED.format(n=two)) == 1 and merges(hub) == [] and row(y, day, 2)["state"] == "ready"
    assert rec.lines.count(words.NEED_LINE_PAUSED.format(n=needs.called(y.state, row(y, day, 1)))) == 1


# D11: the test slots
@pytest.fixture
def waiter():
    """Starts the waiter on a command, in a group of its own: each still running as the test ends, or fails, ends with it. It looks for a
    free slot each 0.1 s, where a need's worker looks each 5."""
    groups: list[subprocess.Popen] = []
    quick = "import sys\nfrom yerk_ai import hold\nhold.SLOT_LOOK = 0.1\nsys.exit(hold.main(sys.argv[1:]))"

    def start(d: Path, *more: str, command: list[str], wait: str = "1") -> subprocess.Popen:
        groups.append(subprocess.Popen([sys.executable, "-P", "-c", quick, "--slots", str(d), "--of", "3", "--wait", wait, *more, "--",
                                        *command], env={**os.environ, "PYTHONPATH": str(REPO)}, start_new_session=True))
        return groups[-1]
    yield start
    for p in groups:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(p.pid, signal.SIGKILL)
        p.wait(5)


def until(test, seconds: float = 20.0) -> bool:
    end_at = time.monotonic() + seconds
    while not test():
        if time.monotonic() > end_at:
            return False
        time.sleep(0.05)
    return True


def test_the_waiter_takes_a_test_slot_two_road_commands_at_once_the_kept_one_in_slot_0_and_none_free_is_exit_75(tmp_path, capsys, waiter):
    d, go = tmp_path / "slots", tmp_path / "go"
    d.mkdir()
    hold_on = [sys.executable, "-c", "import pathlib, sys, time\npathlib.Path(sys.argv[1]).touch()\n"
               "while not pathlib.Path(sys.argv[2]).exists(): time.sleep(0.05)", ]
    road = [waiter(d, command=[*hold_on, str(tmp_path / f"ran-{i}"), str(go)]) for i in (1, 2)]
    assert until(lambda: all((tmp_path / f"ran-{i}").exists() for i in (1, 2)))           # two road commands at once
    third = waiter(d, command=[sys.executable, "-c", "import pathlib, sys; pathlib.Path(sys.argv[1]).touch()", str(tmp_path / "ran-3")],
                   wait="5")
    kept = subprocess.run([sys.executable, "-P", "-m", "yerk_ai.hold", "--slots", str(d), "--of", "3", "--wait", "0", "--kept", "--",
                           sys.executable, "-c", "print('kept ran')"], env={**os.environ, "PYTHONPATH": str(REPO)},
                          capture_output=True, text=True, timeout=60)
    assert kept.returncode == 0 and kept.stdout.strip() == "kept ran"                    # slot 0, beside the two
    time.sleep(0.5)
    assert not (tmp_path / "ran-3").exists() and third.poll() is None                    # the third road one waits
    looks: list[float] = []
    clock = iter([0.0, 0.0, 30.0, 61.0])                 # its start, the hold's read, a look with 30 s left, past --wait
    assert hold.main(["--slots", str(d), "--of", "3", "--wait", "1", "--", sys.executable, "-c",
                      f"open({str(tmp_path / 'never')!r}, 'w')"], sleep=looks.append, clock=lambda: next(clock)) == hold.WAITED
    assert not (tmp_path / "never").exists() and looks == [hold.SLOT_LOOK] == [5.0]
    assert capsys.readouterr().out == words.HOLD_NO_SLOT.format(span=words.span(60), code=hold.WAITED) + "\n"
    go.touch()                                           # the road ones end: the third runs
    assert all(p.wait(timeout=30) == 0 for p in road) and third.wait(timeout=30) == 0 and (tmp_path / "ran-3").exists()


def test_the_waiter_hands_the_slots_when_test_slots_is_set_and_slot_0_to_the_landing_needs_workers(wide):
    y, rec, hub, units, weeks = wide
    assert y.pipeline.waiter() == ""
    y.conf["needs"]["test_slots"] = 3
    road, kept = y.pipeline.waiter(), y.pipeline.waiter({"landing": 1.0})
    d = y.state / hold.SLOTS
    assert road.endswith(f"--wait 15 --slots {d} --of 3") and kept.endswith(f"--slots {d} --of 3 --kept")
    assert sorted(p.name for p in d.iterdir()) == ["slot-0", "slot-1", "slot-2"]
    spec = {"need": {"day": "2026-01-01", "n": 1}}
    assert f"BindReadOnlyPaths=-{d}" in workers.Systemd(state=y.state).shown(spec)
    assert workers.Systemd(state=y.state).shown({}) == []
