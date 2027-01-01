"""Checks the needs pipeline (pipeline.py), which takes an ability a room filed as missing from build to live with no person. A filed
need goes built, checked, read cold, merged, deployed and live, one need at a time and the rest queued; [needs] auto off is the hand
road. GitHub is a fake `github.api` (routes to answers, every call recorded), the deploy unit a fake systemd-run, the workers the fake
units of test_pictures; no test reads the real token file, GitHub or systemd. Every value here is a placeholder (decision 22)."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest
from test_deploy import Fake, layer, repo
from test_needs import ASK, FLYER, listed, merges, need, ops, spoil, there, twins
from test_pictures import Rec
from test_slash import OWNER, run_discord

from yerk_ai import cli, deploy, git_askpass, github, hold, jobs, needs, pipeline, words, workers
from yerk_ai.config import EXAMPLE_PRIVATE, REPO, head

SLUG, TOK = "example-owner/example-repo", "tok-placeholder-0000"
GREEN = [{"context": f"ci/{c}", "state": "success", "description": "512 passed"} for c in "abcdefg"]


HOST_TMP = hold.OWN_TMP                                  # the daemon's own /tmp and /var/tmp, as shipped


def cut(path: str | Path) -> str:
    """A path as a refusal's why names it (hold.usable): cut to hold.NAMED columns, as words.line cuts."""
    return words.line(str(path), hold.NAMED)


@pytest.fixture(autouse=True)
def host_tmp(monkeypatch):
    """The test's temporary folder is under /tmp (or the gate's /var/tmp), which the daemon's unit reads as its own
    (hold.OWN_TMP): here the daemon is this process, sharing its writer's /tmp, so none is refused but where a test asks."""
    monkeypatch.setattr(hold, "OWN_TMP", ())


class Hub:
    """GitHub as a dict of (method, path) to (status, answer); every call kept, with its body."""

    def __init__(self) -> None:
        self.routes: dict[tuple[str, str], tuple[int, object]] = {}
        self.calls: list[tuple[str, str, object]] = []

    def __call__(self, method, path, tok, body=None):
        assert tok == TOK
        self.calls.append((method, path, body))
        return self.routes.get((method, path), (404, {"message": "Not Found"}))


class Deploys:
    """systemd-run for the deploy unit, recorded, nothing run."""

    def __init__(self) -> None:
        self.argv: list[list[str]] = []
        self.busy: set[str] = set()

    def start(self, argv):
        self.argv.append(argv)
        return ""

    def running(self):
        return set(self.busy)


@pytest.fixture
def pipe(tmp_path, monkeypatch):
    y, rec = ops(tmp_path, "example-room", "her-room")
    y.conf["needs"] = {"repo": SLUG, "sensitive": []}     # auto on, as by default; no wait (the heads here are no commits git
                                                          # could read): decision 40's road exactly, the risk tests' own below
    hub, units = Hub(), Deploys()
    monkeypatch.setattr(github, "api", hub)
    monkeypatch.setattr(github, "token", lambda private: TOK)
    y.pipeline.units = units
    y.pipeline.tree = tmp_path / "no-checkout"            # a need going live never deletes a branch in the checkout under test
    rooms = {r: Rec() for r in ("example-room", "her-room")}
    y.channels.update(rooms)
    return y, rec, hub, units, rooms


def end(y, wid: str, first: str, ok: bool = True) -> None:
    d = Path(y.ledger.worker_get(wid)["staging"])
    (d / "REPORT.md").write_text(first + "\n")
    (d / "exit.json").write_text(json.dumps({"result": "success" if ok else "exit-code", "code": "exited", "status": "0" if ok else "1"}))
    asyncio.run(y.workers.complete(wid))


def row(y, day: str, n: int = 1) -> dict:
    return needs.find(needs.load(y.state), day, n)


def role(y, wid: str) -> dict:
    return json.loads((Path(y.ledger.worker_get(wid)["staging"]) / "worker.json").read_text())["need"]


def to_pr(y, hub, day: str, sha: str = "a" * 40) -> dict:
    """Need 1 built on its branch, and its PR 7 seen at `sha`."""
    end(y, row(y, day)["worker"], f"branch need-{day}-1 at 1234567: it reads pictures")
    assert row(y, day)["state"] == "built"
    hub.routes[("GET", f"/repos/{SLUG}/pulls?head=example-owner:need-{day}-1&state=open")] = (200, [{"number": 7, "head": {"sha": sha}}])
    hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": sha}, "merged": False, "state": "open"})
    asyncio.run(y.pipeline.tick())
    return row(y, day)


def test_auto_starts_a_builder_queues_the_next_and_starts_it_once_the_first_is_live(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    assert row(y, day)["state"] == "building" and len(y.workers.launcher.calls) == 1
    assert rec.lines[0] == words.NEED_STARTS.format(n=1, room="example-room", ability=ASK[2])
    assert need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"] == 2
    assert row(y, day, 2)["state"] == "queued" and len(y.workers.launcher.calls) == 1
    assert rec.lines[-1] == words.NEED_QUEUED.format(n=2, room="her-room", ability="upload a video", behind=1)
    f = need(y, "her-room", *FLYER)                                   # across the wall: it rides need 1, no builder, no queue
    assert (f["n"], f["folded"], row(y, day, 3)["state"]) == (3, False, "riding") and len(y.workers.launcher.calls) == 1
    sha = head(REPO)
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after=sha, outcome="proven")
    asyncio.run(y.pipeline.set(row(y, day), {"state": "merged", "pr": 7, "merged_at": time.time() - 60, "merge": sha}))
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live" and row(y, day, 2)["state"] == "building" and row(y, day, 2)["worker"]
    assert units.argv == [] and row(y, day, 3)["state"] == "live"    # a proven deploy already holds the merge: no second deploy


@pytest.mark.parametrize(("tok", "auto", "starts"), [("", None, False), (TOK, None, True), ("", True, True), (TOK, False, False)])
def test_with_no_github_login_and_no_auto_key_a_filed_need_starts_no_builder_and_its_line_names_the_command(pipe, monkeypatch, tok, auto, starts):
    y, rec, hub, units, rooms = pipe
    monkeypatch.setattr(github, "token", lambda private: tok)
    if auto is not None:
        y.conf["needs"]["auto"] = auto
    day = need(y, "example-room", *ASK)["day"]
    if starts:
        assert row(y, day)["state"] == "building" and len(y.workers.launcher.calls) == 1
        assert rec.lines[0] == words.NEED_STARTS.format(n=1, room="example-room", ability=ASK[2])
        return
    assert row(y, day)["state"] == "filed" and y.workers.launcher.calls == []
    assert rec.lines == [words.NEED_FILED.format(n=1, room="example-room", ability=ASK[2], day=day)]
    assert rec.lines[0].endswith(f"; `yerk needs build {day} 1`")
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "filed" and y.workers.launcher.calls == [] and hub.calls == []


def test_auto_off_starts_nothing_and_the_line_carries_the_command(pipe):
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["auto"] = False
    day = need(y, "example-room", *ASK)["day"]
    assert row(y, day)["state"] == "filed" and y.workers.launcher.calls == []
    assert rec.lines == [words.NEED_FILED.format(n=1, room="example-room", ability=ASK[2], day=day)]
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "filed" and hub.calls == []


def test_the_tick_on_a_store_that_cannot_be_read_does_nothing_and_says_so_once_in_three_ticks(pipe):
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["auto"] = False                      # filed by the hand road: the first tick it reads queues and starts it
    day = need(y, "example-room", *ASK)["day"]
    good = (y.state / needs.STORE).read_bytes()
    was, lines = spoil(y, "not json"), len(rec.lines)
    y.conf["needs"]["auto"] = True
    y.pipeline.begin()                                   # the daemon's start: nothing queued from it, nothing written
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    said = rec.lines[lines:]
    assert len(said) == 1 and str(y.state / needs.STORE) in said[0] and said[0].startswith("needs: ")
    assert there(y) == was and y.workers.launcher.calls == []
    (y.state / needs.STORE).write_bytes(good)            # readable again: the tick goes on from it
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "building" and len(y.workers.launcher.calls) == 1


def test_a_step_whose_update_a_store_that_cannot_be_read_refused_reads_no_change(pipe):
    y, rec, hub, units, rooms = pipe
    r = row(y, need(y, "example-room", *ASK)["day"])
    spoil(y, "not json")
    assert asyncio.run(y.pipeline.set(r, {"state": "queued"}, "filed")) is None      # never the refusal's dict taken for the row


def test_the_tick_says_again_about_a_store_that_fails_once_more_after_it_read(pipe):
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["auto"] = False
    need(y, "example-room", *ASK)
    good, lines = (y.state / needs.STORE).read_bytes(), len(rec.lines)
    y.conf["needs"]["auto"] = True
    for spoiled in (True, True, False, True, True):           # two bad ticks say once, a good one forgets it, two more say once
        (y.state / needs.STORE).write_text('{"needs": []') if spoiled else (y.state / needs.STORE).write_bytes(good)
        y.workers.launcher.calls.clear()
        asyncio.run(y.pipeline.tick())
    said = [x for x in rec.lines[lines:] if x.startswith("needs: ") and "cannot be read" in x]
    assert len(said) == 2


def test_a_need_filed_before_the_pipeline_is_queued_on_a_tick_one_whose_build_came_back_is_not(pipe):
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["auto"] = False                      # before the pipeline: filed by the hand road, one built by hand and back
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", "post a reel", "no upload tool", "upload a video")
    end(y, asyncio.run(y.need_build({"day": day, "n": 2}))["id"], "no branch: the suite would not run", ok=False)
    need(y, "her-room", "what does this voice memo say", "no audio tool", "hear a voice memo")
    asyncio.run(y.pipeline.set(row(y, day, 3), {"state": "building", "worker": "w1"}))        # one in flight
    y.conf["needs"]["auto"] = True
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    picked = words.NEED_PICKED_UP.format(n=1, day=day, room="example-room", ability=ASK[2])
    assert row(y, day)["state"] == "queued" and rec.lines.count(picked) == 1 and len(y.workers.launcher.calls) == 1
    assert row(y, day, 2)["state"] == "filed" and row(y, day, 2)["last"]           # its build came back: a person's call
    asyncio.run(y.pipeline.stop(row(y, day, 3), "held", "a reason"))               # none in flight now: the queued one starts
    assert row(y, day)["state"] == "building" and row(y, day)["worker"] and len(y.workers.launcher.calls) == 2
    assert rec.lines[-1] == words.NEED_STARTS.format(n=1, room="example-room", ability=ASK[2]) and row(y, day, 2)["state"] == "filed"


def test_the_pipelines_lines_say_a_number_two_needs_hold_with_its_day_and_queued_behind_it_too(pipe):
    y, rec, hub, units, rooms = pipe
    twins(y)
    asyncio.run(y.pipeline.set(row(y, "2026-11-10", 81), {"state": "pr", "pr": 7}))           # in flight: a new need queues behind it
    f = need(y, "her-room", "what does this voice memo say", "no audio tool", "hear a voice memo")
    assert row(y, f["day"], f["n"])["state"] == "queued" and y.workers.launcher.calls == []
    assert rec.lines[-1] == words.NEED_QUEUED.format(n=f["n"], room="her-room", ability="hear a voice memo", behind="81 of 2026-11-10")
    asyncio.run(y.pipeline.stop(row(y, "2026-11-10", 81), "held", "a reason"))                # none in flight now: the queued one starts
    assert rec.lines[-2:] == [words.NEED_HELD.format(n="81 of 2026-11-10", ability="read a scanned PDF", why="a reason"),
                              words.NEED_STARTS.format(n=f["n"], room="her-room", ability="hear a voice memo")]


def test_built_pr_checks_pending_then_green_start_a_cold_read_and_its_merge_uses_the_heads_sha(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    builder = row(y, day)["worker"]
    r = to_pr(y, hub, day)
    assert (r["state"], r["pr"], r["head"]) == ("pr", 7, "a" * 40) and rec.lines[-1] == words.NEED_SEEN.format(n=1, pr=7)
    status = ("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")
    hub.routes[status] = (200, {"state": "success", "statuses": GREEN[:3]})            # three of seven in: wait
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr" and needs.said(row(y, day)) == "PR 7, checks 3 of 3 passed"
    hub.routes[status] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert r["state"] == "reading" and r["worker"] != builder and role(y, r["worker"])["role"] == "read"
    brief = (Path(y.ledger.worker_get(r["worker"])["staging"]) / "BRIEF.md").read_text()
    assert "exactly one of `merge`, `fix first: <why>`, `unsure: <why>`" in brief and "PR 7" in brief
    assert "The repository is public: a fixture taken from a real conversation" in brief and "or commit message is `fix first`." in brief
    hub.routes[("PUT", f"/repos/{SLUG}/pulls/7/merge")] = (200, {"merged": True, "sha": "c" * 40})
    end(y, r["worker"], "merge")
    assert hub.calls[-1] == ("PUT", f"/repos/{SLUG}/pulls/7/merge", {"sha": "a" * 40, "merge_method": "merge"})
    assert (row(y, day)["state"], row(y, day)["merge"]) == ("merged", "c" * 40) and rec.lines[-1] == words.NEED_MERGED.format(n=1, pr=7)


def test_red_checks_start_fix_workers_up_to_the_cap_then_held_with_the_contexts_named(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    for k, sha in ((1, "a" * 40), (2, "b" * 40), (3, "d" * 40)):
        hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": sha}, "merged": False, "state": "open"})
        hub.routes[("GET", f"/repos/{SLUG}/commits/{sha}/status")] = (200, {"state": "failure", "statuses": [
            *GREEN[:6], {"context": "ci/py3.14", "state": "failure", "description": "tests/test_x.py::test_y failed"}]})
        asyncio.run(y.pipeline.tick())
        r = row(y, day)
        if k == 3:
            break
        assert (r["state"], r["fixes"]) == ("fixing", k) and role(y, r["worker"])["role"] == "fix"
        assert needs.said(r) == f"fixing PR 7, fix {k} of 2, {r['worker']}"
        assert "ci/py3.14: failure (tests/test_x.py::test_y failed)" in (Path(y.ledger.worker_get(r["worker"])["staging"]) / "BRIEF.md").read_text()
        end(y, r["worker"], f"fixed: {sha[:7]}")
        assert row(y, day)["state"] == "pr"
    assert (r["state"], r["why"]) == ("held", "checks red after 2 fixes: ci/py3.14")
    assert rec.lines[-1] == words.NEED_HELD.format(n=1, ability=ASK[2], why="checks red after 2 fixes: ci/py3.14")


def test_checks_that_never_come_are_stuck_and_a_new_head_restarts_the_clock(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "pending", "statuses": GREEN[:2]})
    asyncio.run(y.pipeline.tick())                       # its first statuses seen: the checks clock starts (D3)
    y.pipeline.now = lambda: time.time() + 39 * 60
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr"
    y.pipeline.now = lambda: time.time() + 41 * 60
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "stuck" and row(y, day)["why"].startswith("checks never came: 2 of 7 in ")


def test_the_stuck_line_counts_the_final_checks_and_names_the_pending_ones(pipe):
    y, rec, hub, units, rooms = pipe                     # 2026-11-09: "7 of 7" said of seven posted, one still pending
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "pending", "statuses": [
        *GREEN[:5], {"context": "ci/f", "state": "pending"}, {"context": "ci/g", "state": "pending"}]})
    asyncio.run(y.pipeline.tick())                       # its first statuses seen: the checks clock starts (D3)
    y.pipeline.now = lambda: time.time() + 41 * 60
    asyncio.run(y.pipeline.tick())
    why = row(y, day)["why"]
    assert why.startswith("checks never came: 5 of 7 in ") and why.endswith(" on aaaaaaa, still pending: ci/f, ci/g")
    assert rec.lines[-1] == words.NEED_STUCK.format(n=1, ability=ASK[2], why=why)


def test_a_stuck_need_whose_checks_all_come_late_goes_back_to_pr_and_on_and_one_with_no_pr_stays(pipe):
    y, rec, hub, units, rooms = pipe                     # 2026-11-09: need 81 sat stuck with all seven green
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    status = ("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")
    hub.routes[status] = (200, {"state": "pending", "statuses": [*GREEN[:6], {"context": "ci/g", "state": "pending"}]})
    asyncio.run(y.pipeline.tick())                       # its first statuses seen: the checks clock starts (D3)
    y.pipeline.now = lambda: time.time() + 41 * 60
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())                       # one still pending: it stays stuck
    assert row(y, day)["state"] == "stuck"
    hub.routes[status] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr" and rec.lines[-1] == words.NEED_LATE.format(n=1, pr=7)
    asyncio.run(y.pipeline.tick())                       # the next tick as any other: green, the cold read
    assert row(y, day)["state"] == "reading" and role(y, row(y, day)["worker"])["role"] == "read"
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    asyncio.run(y.pipeline.set(row(y, day, n2), {"state": "stuck", "why": "no pull request seen"}))
    calls = len(hub.calls)
    asyncio.run(y.pipeline.tick())
    assert row(y, day, n2)["state"] == "stuck" and not [c for c in hub.calls[calls:] if "/status" in c[1]]


def test_a_stuck_need_whose_checks_came_late_waits_while_another_need_is_in_flight_and_comes_back_once_none_is(pipe, monkeypatch):
    y, rec, hub, units, rooms = pipe                     # two in flight edit the same lines of the same bookkeeping files
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    status = ("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")
    hub.routes[status] = (200, {"state": "pending", "statuses": GREEN[:6]})
    asyncio.run(y.pipeline.tick())                       # its first statuses seen: the checks clock starts (D3)
    y.pipeline.now = lambda: time.time() + 41 * 60
    asyncio.run(y.pipeline.tick())
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    assert row(y, day)["state"] == "stuck" and row(y, day, n2)["state"] == "queued"       # stuck on its checks: the queue stays shut (D4)
    assert asyncio.run(y.need_build({"day": day, "n": n2}))["ok"]                         # need 2 built by hand: in flight
    hub.routes[status] = (200, {"state": "success", "statuses": GREEN})
    said, calls = list(rec.lines), len(hub.calls)
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())                       # all in and green, need 2 in flight: it stays stuck and says nothing
    assert row(y, day)["state"] == "stuck" and rec.lines == said and not [c for c in hub.calls[calls:] if "/status" in c[1]]

    def built_meanwhile(method, path, tok, body=None):    # need 2 built again by hand while its checks are read
        if path.endswith("/status"):
            needs.update(y.memory, y.state, day, n2, {"state": "building", "worker": "w2"})
        return hub(method, path, tok, body)
    monkeypatch.setattr(github, "api", built_meanwhile)
    asyncio.run(y.pipeline.stop(row(y, day, n2), "held", "a reason"))
    assert row(y, day)["state"] == "stuck" and row(y, day, n2)["state"] == "building"
    monkeypatch.setattr(github, "api", hub)
    asyncio.run(y.pipeline.stop(row(y, day, n2), "held", "a reason"))     # the stop that finds the flight empty brings it back
    assert row(y, day)["state"] == "pr" and rec.lines[-1] == words.NEED_LATE.format(n=1, pr=7)


def test_a_builder_that_cannot_start_holds_its_need_with_why_and_the_next_queued_need_starts(pipe):
    y, rec, hub, units, rooms = pipe                     # a unit systemd refuses, then an account accounts.toml no longer has
    y.conf["needs"]["auto"] = False                      # three filed; the first in flight with no unit, two queued behind it
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", "post a reel", "no upload tool", "upload a video")
    need(y, "her-room", "what does this voice memo say", "no audio tool", "hear a voice memo")
    for k, st in ((1, {"state": "building", "worker": "w1"}), (2, {"state": "queued"}), (3, {"state": "queued"})):
        asyncio.run(y.pipeline.set(row(y, day, k), st))
    y.conf["needs"]["auto"] = True
    launcher = y.workers.launcher
    real = launcher.start

    def refuse(*a):
        launcher.start = real
        raise OSError("the unit was refused")
    launcher.start = refuse
    asyncio.run(y.pipeline.stop(row(y, day), "held", "a reason"))           # need 2's builder is refused, need 3's starts
    assert (row(y, day, 2)["state"], row(y, day, 2)["worker"]) == ("held", "")
    why = row(y, day, 2)["why"]
    assert why == words.NEED_NO_BUILDER.format(error="the unit did not start: the unit was refused")
    assert rec.lines[-2:] == [words.NEED_HELD.format(n=2, ability="upload a video", why=why),
                              words.NEED_STARTS.format(n=3, room="her-room", ability="hear a voice memo")]
    assert row(y, day, 3)["state"] == "building" and row(y, day, 3)["worker"]
    y.conf["needs"]["account"] = "gone"
    n4 = need(y, "example-room", "read this scan", "no ocr tool", "read a scanned page")["n"]
    asyncio.run(y.pipeline.stop(row(y, day, 3), "held", "a reason"))
    assert row(y, day, n4)["state"] == "held" and row(y, day, n4)["why"].startswith("its builder did not start: no account 'gone'")


def test_a_claim_whose_builder_never_answered_is_queued_when_the_daemon_starts_and_one_with_a_worker_is_left(tmp_path, monkeypatch):
    state, ask = tmp_path / "state", {"room": "example-room", "at": "12:00", "asked": "a", "tried": "b", "needed": "c", "mid": "m-1"}
    state.mkdir()                                        # the daemon died between need_build's claim and its start's answer
    (state / needs.STORE).write_text(json.dumps([{"day": "2026-11-10", "n": n, "ability": f"ability {n}", "asks": [ask],
                                                  "state": "building", "worker": w, "fixes": 0} for n, w in ((1, ""), (2, "w2"))]))
    run_discord(tmp_path, monkeypatch, f"owner = {OWNER}\n")      # yerkd's start as it runs, its connection and tasks at once
    assert [(r["state"], r["worker"]) for r in needs.load(state)] == [("queued", ""), ("building", "w2")]


def test_a_builders_line_that_cannot_be_posted_is_said_so_on_the_workers_row(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    wid = row(y, day)["worker"]
    to = y.ledger.worker_get(wid)["room"]

    async def down(room: str, text: str) -> list[str]:
        raise OSError("the channel is down")
    y.channels[to].notify = down
    end(y, wid, f"branch need-{day}-1 at 1234567: it reads pictures")
    assert y.ledger.worker_get(wid)["relay_note"] == "need build: its line could not be posted: the channel is down"


def test_a_workers_end_that_makes_no_line_says_so_on_its_row(pipe):
    y, rec, hub, units, rooms = pipe                     # each one's need moved on by a person meanwhile: no line to make
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    reader = row(y, day)["worker"]
    asyncio.run(y.pipeline.set(row(y, day), {"state": "live", "worker": ""}))     # merged and deployed by hand
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    builder = row(y, day, n2)["worker"]
    asyncio.run(y.pipeline.set(row(y, day, n2), {"state": "merged", "pr": 8}))    # yerk needs done
    said = list(rec.lines)
    end(y, reader, "merge")
    end(y, builder, f"branch need-{day}-{n2} at 1234567: it posts reels")
    assert rec.lines == said and row(y, day)["state"] == "live" and row(y, day, n2)["state"] == "merged"
    assert [y.ledger.worker_get(w)["relay_note"] for w in (reader, builder)] == ["need read: no line was made", "need build: no line was made"]


def kill(y, wid: str, signal: bool = False) -> None:
    """A worker's unit stopped from outside, a box shutdown: exited 143 after the TERM, or killed by it."""
    d = Path(y.ledger.worker_get(wid)["staging"])
    (d / "exit.json").write_text(json.dumps({"result": "signal", "code": "killed", "status": "TERM"} if signal else
                                            {"result": "exit-code", "code": "exited", "status": "143"}))
    asyncio.run(y.workers.complete(wid))


def test_a_fix_or_a_read_cut_off_by_a_stop_nobody_asked_for_is_no_verdict_and_the_next_tick_starts_it_again(pipe):
    y, rec, hub, units, rooms = pipe                     # seen live: need 83's fix died with the box and was held
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    status = ("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")
    hub.routes[status] = (200, {"state": "failure", "statuses": [*GREEN[:6], {"context": "ci/g", "state": "failure"}]})
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["fixes"]) == ("fixing", 1)
    kill(y, row(y, day)["worker"])
    r = row(y, day)
    assert (r["state"], r["worker"], r["fixes"]) == ("pr", "", 0)
    assert rec.lines[-1] == words.NEED_CUT.format(n=1, pr=7, what=words.NEED_CUT_WHAT["fix"])
    asyncio.run(y.pipeline.tick())                       # the same fix again, fix 1 of 2 again
    assert (row(y, day)["state"], row(y, day)["fixes"]) == ("fixing", 1)
    hub.routes[status] = (200, {"state": "success", "statuses": GREEN})
    end(y, row(y, day)["worker"], "fixed: abc1234")
    asyncio.run(y.pipeline.tick())
    kill(y, row(y, day)["worker"], signal=True)          # the cold read, killed by the TERM itself
    assert (row(y, day)["state"], row(y, day)["worker"], row(y, day)["fixes"]) == ("pr", "", 1)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "reading"
    wid = row(y, day)["worker"]
    y.ledger.worker_set(wid, stop_requested=time.time())  # a stop the owner asked for stays a stop
    kill(y, wid)
    assert (row(y, day)["state"], row(y, day)["why"]) == ("held", "the cold read gave no verdict: " + words.outcome("stopped")[1])


def test_a_cold_read_that_wrote_no_report_file_is_said_to_have_none_whatever_its_last_message_was(pipe):
    """A room is told a worker's last message as its report where it wrote no file; the pipeline reads the file alone, and says why there is no verdict."""
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "reading"
    d = Path(y.ledger.worker_get(wid := row(y, day)["worker"])["staging"])
    (d / "stdout.jsonl").write_text(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "merge"}) + "\n")
    (d / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
    asyncio.run(y.workers.complete(wid))
    assert (row(y, day)["state"], row(y, day)["why"]) == ("held", "the cold read gave no verdict: finished, no report")
    assert y.ledger.worker_get(wid)["result"] == "last message: merge"


def test_a_builder_cut_off_by_a_stop_nobody_asked_for_is_queued_uncounted_and_the_first_tick_after_starts_it(pipe):
    y, rec, hub, units, rooms = pipe                     # a box shutdown stops the daemon too, so a start at once is refused or cut off
    day = need(y, "example-room", *ASK)["day"]
    for signal in (False, True):                         # exited 143 after the TERM, then killed by it
        kill(y, row(y, day)["worker"], signal)
        r = row(y, day)
        assert (r["state"], r["worker"], int(r.get("fails") or 0), len(y.workers.launcher.calls)) == ("queued", "", 0, 1 + signal)
        assert rec.lines[-1] == words.NEED_CUT_BUILD.format(n=1, ability=ASK[2])
        asyncio.run(y.pipeline.tick())                   # the first tick after the restart: the queue starts it
        assert row(y, day)["state"] == "building" and row(y, day)["worker"] and len(y.workers.launcher.calls) == 2 + signal
        assert rec.lines[-1] == words.NEED_STARTS.format(n=1, room="example-room", ability=ASK[2])
    end(y, row(y, day)["worker"], "no branch: the suite would not run", ok=False)        # a real failure still counts
    assert int(row(y, day)["fails"]) == 1 and row(y, day)["state"] == "building"


def starve(y, wid: str, policy: str) -> None:
    """A worker that died for memory as the box showed it: under OOMPolicy=stop oom-kill, exited 143;
    under continue its main process killed with KILL, the unit's count of kills for memory in the record."""
    d = Path(y.ledger.worker_get(wid)["staging"])
    (d / "exit.json").write_text(json.dumps({"result": "oom-kill", "code": "exited", "status": "143"} if policy == "stop" else
                                            {"result": "signal", "code": "killed", "status": "KILL", "oom_kill": 1}))
    asyncio.run(y.workers.complete(wid))


@pytest.mark.parametrize("policy", ["stop", "continue"])
@pytest.mark.parametrize("role", ["fix", "read"])
def test_a_fix_or_a_read_that_died_for_memory_is_held_with_that_and_never_started_again(pipe, role, policy):
    y, rec, hub, units, rooms = pipe                     # seen live: need 87's fix ran out of memory and started again
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    red = [*GREEN[:6], {"context": "ci/g", "state": "failure"}]
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "failure", "statuses": red} if role == "fix"
                                                                       else {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == {"fix": "fixing", "read": "reading"}[role]
    starve(y, row(y, day)["worker"], policy)
    how, starts = words.outcome("died", why=words.DIED["oom-kill"])[1], len(y.workers.launcher.calls)
    r = row(y, day)
    assert (r["state"], r["worker"], r["why"]) == ("held", "", f"the fix worker {how}" if role == "fix" else f"the cold read gave no verdict: {how}")
    assert rec.lines[-1] == words.NEED_HELD.format(n=1, ability=ASK[2], why=r["why"])
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "held" and len(y.workers.launcher.calls) == starts


def test_a_builder_that_died_for_memory_is_reported_failed_with_it_held_and_never_built_again(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    how = words.outcome("died", why=words.DIED["oom-kill"])[1]
    for policy in ("stop", "continue"):
        starve(y, row(y, day)["worker"], policy)
        r, starts = row(y, day), len(y.workers.launcher.calls)
        assert (r["state"], r["worker"], r["why"], int(r.get("fails") or 0)) == ("held", "", f"its builder {how}", 0)
        assert rec.lines[-2:] == [words.NEED_FAILED.format(n=1, how=how, ability=ASK[2]),
                                  words.NEED_HELD.format(n=1, ability=ASK[2], why=r["why"])]
        asyncio.run(y.pipeline.tick())
        assert row(y, day)["state"] == "held" and len(y.workers.launcher.calls) == starts
        asyncio.run(y.need_build({"day": day, "n": 1}))  # a person builds it again (yerk needs build)


def test_the_cold_read_saying_fix_first_or_unsure(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    report = y.ledger.worker_get(reader := row(y, day)["worker"])["report"]
    end(y, reader, "fix first: the new tool has no test for an empty post, " + "and so on " * 30)     # longer than a first line is read
    r = row(y, day)
    brief = (Path(y.ledger.worker_get(r["worker"])["staging"]) / "BRIEF.md").read_text()
    assert (r["state"], r["fixes"]) == ("fixing", 1) and "the new tool has no test for an empty post" in brief
    assert Path(report).is_file() and f"Read the whole report before you change anything: {report}\nFix every finding in it" in brief
    end(y, r["worker"], "fixed: abc1234")
    asyncio.run(y.pipeline.tick())                       # the same head, still green: a cold read again
    assert row(y, day)["state"] == "reading"
    end(y, row(y, day)["worker"], "unsure: it changes the gates")
    assert (row(y, day)["state"], row(y, day)["why"]) == ("held", "the cold read was unsure: it changes the gates")


def test_merged_starts_one_deploy_unit_with_the_askpass_and_no_token_in_its_argv(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    units.busy = {"yerk-deploy-0a0a0a"}                  # a deploy running: none starts
    asyncio.run(y.pipeline.set(row(y, day), {"state": "merged", "pr": 7, "merged_at": time.time(), "merge": "c" * 40}))
    asyncio.run(y.pipeline.tick())
    assert units.argv == [] and row(y, day)["state"] == "merged"
    units.busy = set()
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    assert len(units.argv) == 1 and row(y, day)["state"] == "deploying" and rec.lines[-1] == words.NEED_DEPLOYING.format(n=1, pr=7)
    argv = units.argv[0]
    assert argv[:4] == ["systemd-run", "--user", "--unit", row(y, day)["unit"]] and row(y, day)["unit"].startswith("yerk-deploy-")
    assert f"--setenv=GIT_ASKPASS={y.state / 'askpass'}" in argv and "--setenv=GIT_TERMINAL_PROMPT=0" in argv
    assert f"--setenv=YERK_GITHUB_TOKEN_FILE={y.private / github.TOKEN}" in argv and not any(TOK in a for a in argv)
    assert argv[-6:] == ["deploy", "--private", str(y.private), "--state", str(y.state), "origin/main"] and argv[-7].endswith("/bin/yerk")
    assert argv[-12:-7] == ["--", "/bin/sh", "-c", 'git fetch --quiet origin && exec "$@"', "yerk-deploy"]
    assert "-m yerk_ai.git_askpass" in (y.state / "askpass").read_text() and TOK not in (y.state / "askpass").read_text()


def test_a_proven_deploy_holding_the_merge_is_live_one_line_a_room_and_a_failed_one_is_held(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    need(y, "her-room", *FLYER)
    need(y, "example-room", "what is in this other picture", "web_fetch again", "see a picture in a post")
    sha = head(REPO)
    asyncio.run(y.pipeline.set(row(y, day), {"state": "deploying", "pr": 7, "merged_at": time.time() - 60, "merge": sha,
                                             "deploy_at": time.time() - 30, "unit": "yerk-deploy-0b0b0b"}))
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after=sha, outcome="proven")
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live" and rec.lines.count(words.NEED_LIVE.format(n=1, ability=ASK[2])) == 1
    assert rooms["example-room"].lines == [words.NEED_LIVE_ROOM.format(n=1, ability=ASK[2])]
    assert rooms["her-room"].lines == [words.NEED_LIVE_ROOM.format(n=2, ability=FLYER[2])]   # its rider's, in its own words
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    assert n2 == 3
    asyncio.run(y.pipeline.set(row(y, day, n2), {"state": "deploying", "pr": 8, "merged_at": time.time() - 60, "merge": "e" * 40,
                                                 "deploy_at": time.time() - 30, "unit": "yerk-deploy-0c0c0c"}))
    y.ledger.deploy(kind="deploy", unit="yerkd", before=sha, after=sha, outcome="tests failed", note="the fast tests failed")
    asyncio.run(y.pipeline.tick())
    assert (row(y, day, n2)["state"], row(y, day, n2)["why"]) == ("held", "deploy failed: the fast tests failed")


def test_a_deploy_that_gave_up_waiting_for_quiet_is_merged_again_and_the_next_tick_deploys_again(pipe):
    y, rec, hub, units, rooms = pipe                     # 2026-11-09: three gave up, each need held with nothing failed
    day = need(y, "example-room", *ASK)["day"]
    asyncio.run(y.pipeline.set(row(y, day), {"state": "deploying", "pr": 7, "merged_at": time.time() - 60, "merge": "c" * 40,
                                             "deploy_at": time.time() - 30, "unit": "yerk-deploy-0b0b0b"}))
    y.ledger.deploy(kind="deploy", unit="", before="0" * 7, after="", outcome="gave up", note="never quiet in 1 h; a room has a turn")
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["unit"]) == ("merged", "") and units.argv == []
    assert rec.lines[-1] == words.NEED_DEPLOY_AGAIN.format(n=1, pr=7, why="never quiet in 1 h; a room has a turn")
    asyncio.run(y.pipeline.tick())                       # no deploy running: it deploys again, and the old row is not its
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying" and len(units.argv) == 1 and rec.lines[-1] == words.NEED_DEPLOYING.format(n=1, pr=7)


HAND, OWN_UNIT = "session-4.scope", "yerk-deploy-0b0b0b"


def shipping(y, sha: str, ago: float = 90.0) -> str:
    """Need 1, merged as `sha`, its own deploy's unit started `ago` seconds since."""
    day = need(y, "example-room", *ASK)["day"]
    asyncio.run(y.pipeline.set(row(y, day), {"state": "deploying", "pr": 7, "merged_at": time.time() - 100, "merge": sha, "deploy_at": time.time() - ago, "unit": OWN_UNIT}))
    return day


def deployed(y, ran: str | None, outcome: str, note: str = "", after: str = "") -> int:
    return y.ledger.deploy(kind="deploy", unit="yerkd", ran=ran, before="0" * 7, after=after, outcome=outcome, note=note)


@pytest.mark.parametrize("outcome", ["refused", "tests failed", "proof failed", "gave up"])
def test_a_deploy_by_hand_that_fails_while_a_need_s_own_unit_waits_for_its_hour_holds_nothing(pipe, outcome):
    """A need's deploy can wait hours for a customer's run. Every row since it began was taken for its own, so a deploy somebody ran by hand meanwhile, and that
    failed, held the need and paused the line, with the need's unit still on its way to live."""
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["at_once"] = 2                       # above 1 a failed deploy pauses the land line too
    sha = head(REPO)
    day, units.busy = shipping(y, sha), {OWN_UNIT}
    lines = len(rec.lines)
    deployed(y, HAND, outcome, "somebody's own mistake", after=sha)
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying" and rec.lines[lines:] == [] and not y.pipeline.paused()
    deployed(y, OWN_UNIT, "proven", after=sha)           # its hour came
    units.busy = set()
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live" and rec.lines[lines:] == [words.NEED_LIVE.format(n=1, ability=ASK[2])] and not y.pipeline.paused()


def test_a_need_s_own_failed_deploy_holds_it_once_its_unit_is_over_and_never_for_a_row_that_is_not_its_own(pipe):
    """Its own row, whoever else's came after it: held with its own why."""
    y, rec, hub, units, rooms = pipe
    day, units.busy = shipping(y, "e" * 40), {OWN_UNIT}
    deployed(y, OWN_UNIT, "tests failed", "the fast tests failed")
    deployed(y, HAND, "refused", "somebody's own mistake")
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying"           # its unit posts its card yet: at the next tick it is over
    units.busy = set()
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["why"]) == ("held", "deploy failed: the fast tests failed")


def test_a_need_s_own_deploy_that_gave_up_goes_again_whatever_one_by_hand_came_to(pipe):
    y, rec, hub, units, rooms = pipe
    day = shipping(y, "e" * 40)
    deployed(y, OWN_UNIT, "gave up", "the memory index is rebuilding")
    deployed(y, HAND, "tests failed", "somebody's own mistake")
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["unit"]) == ("merged", "")
    assert rec.lines[-1] == words.NEED_DEPLOY_AGAIN.format(n=1, pr=7, why="the memory index is rebuilding")


KILLED = "its unit ended before it wrote how it went"


@pytest.mark.parametrize("at_once", [1, 2])
def test_a_need_whose_deploy_was_killed_before_the_restart_goes_again_said_once_and_its_row_says_so(pipe, at_once):
    """A row left at `begun` was neither a failure nor a proof, so the need stood deploying for good: nothing asked for its deploy again."""
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["at_once"] = at_once
    day = shipping(y, "e" * 40)                          # a merge the running commit does not hold
    lines, rid = len(rec.lines), deployed(y, OWN_UNIT, "begun", after="e" * 40)
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["unit"], units.argv, y.pipeline.paused()) == ("merged", "", [], False)
    assert [(d["id"], d["outcome"], d["note"]) for d in y.ledger.deploys(0)] == [(rid, "killed", KILLED)]
    again = f"{words.WORKING} need 1: the deploy of PR 7 was killed and yerkd does not run what it brings, so it runs again"
    assert rec.lines[lines:] == [again]
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying" and len(units.argv) == 1 and rec.lines[lines:] == [again, words.NEED_DEPLOYING.format(n=1, pr=7)]


def test_a_killed_deploy_is_judged_by_the_commit_yerkd_runs_and_by_no_other(pipe, monkeypatch):
    """What was merged, and what the deploy was on its way to, both hold the merge: asked of either, the need would be live on the commit before it."""
    y, rec, hub, units, rooms = pipe
    y.commit, asked = "b" * 40, []
    monkeypatch.setattr(y.pipeline, "holds", lambda after, r: asked.append(after) or False)
    day, _ = shipping(y, "c" * 40), deployed(y, OWN_UNIT, "begun", after="c" * 40)
    asyncio.run(y.pipeline.tick())
    assert asked == ["b" * 40] and row(y, day)["state"] == "merged"


def test_a_killed_deploy_s_row_that_was_closed_as_yerkd_stopped_is_no_failure_at_the_next_start(pipe):
    """The row is closed first, so a stop right behind it leaves a need that is deploying beside a row that says killed."""
    y, rec, hub, units, rooms = pipe
    day = shipping(y, "e" * 40)
    deployed(y, OWN_UNIT, "killed", KILLED, after="e" * 40)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "merged" and rec.lines[-1] == words.NEED_DEPLOY_KILLED.format(n=1, pr=7)


def test_a_need_whose_deploy_was_killed_behind_the_restart_is_live_on_the_commit_that_runs(pipe):
    y, rec, hub, units, rooms = pipe
    sha = head(REPO)
    day, rid = shipping(y, sha), deployed(y, OWN_UNIT, "begun", after=sha)
    y.commit = sha                                       # what yerkd found itself on as it started
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live" and rec.lines[-1] == words.NEED_LIVE.format(n=1, ability=ASK[2])
    assert [(d["id"], d["outcome"]) for d in y.ledger.deploys(0)] == [(rid, "killed")]


@pytest.mark.parametrize("how", ["its unit runs", "nobody can say"])
def test_a_deploy_that_runs_yet_is_never_taken_for_a_killed_one(pipe, how):
    y, rec, hub, units, rooms = pipe
    sha = head(REPO)
    day = shipping(y, sha)
    y.commit = sha                                       # the restart came, and the proof goes on
    deployed(y, OWN_UNIT, "begun", after=sha)
    lines = len(rec.lines)
    if how == "its unit runs":
        units.busy = {OWN_UNIT}
    else:
        units.running = lambda *a: None
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying" and rec.lines[lines:] == [] and [d["outcome"] for d in y.ledger.deploys(0)] == ["begun"]


@pytest.mark.parametrize("at_once", [1, 2])
def test_a_need_whose_own_deploy_was_proven_on_a_commit_without_its_merge_goes_again_once(pipe, at_once):
    """What its deploy fetched was older than its merge. The row is no failure and holds nothing of the need, so it stood deploying for good. Said once and asked
    for anew; and one that comes to the same again is held, since each of them restarts yerkd."""
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["at_once"] = at_once
    day, sha = shipping(y, "e" * 40), head(REPO)         # a merge the deployed commit does not hold
    lines = len(rec.lines)
    deployed(y, OWN_UNIT, "proven", after=sha)
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["unit"], units.argv, y.pipeline.paused()) == ("merged", "", [], False)
    again = f"{words.WORKING} need 1: the deploy of PR 7 went to {sha[:7]}, which does not hold its merge, so it runs again"
    assert rec.lines[lines:] == [again]
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying" and len(units.argv) == 1 and rec.lines[lines:] == [again, words.NEED_DEPLOYING.format(n=1, pr=7)]
    deployed(y, row(y, day)["unit"], "proven", after=sha)
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["why"]) == ("held", "deploy failed: two deploys in a row went to a commit without its merge")
    assert len(units.argv) == 1 and rec.lines[-1] == words.NEED_HELD.format(n=1, ability=ASK[2], why=row(y, day)["why"])


def test_a_need_sent_again_is_live_with_the_deploy_that_brings_its_merge(pipe, monkeypatch):
    y, rec, hub, units, rooms = pipe
    sha = head(REPO)
    day = shipping(y, sha)
    monkeypatch.setattr(y.pipeline, "holds", lambda after, r: after == sha)
    deployed(y, OWN_UNIT, "proven", after="b" * 40)
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying" and len(units.argv) == 1
    deployed(y, row(y, day)["unit"], "proven", after=sha)
    lines = len(rec.lines)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live" and rec.lines[lines:] == [words.NEED_LIVE.format(n=1, ability=ASK[2])]


def test_another_need_behind_a_killed_deploy_goes_on_and_a_row_by_hand_is_left_as_it_is(pipe):
    """The row stopped every other need's deploy for two hours. One of a deploy by hand is not the need's to close: that one may run yet."""
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["at_once"] = 2
    sha = head(REPO)
    day = shipping(y, sha)
    y.commit = sha
    n = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    asyncio.run(y.pipeline.set(row(y, day, n), {"state": "merged", "pr": 8, "merged_at": time.time() - 90, "merge": "e" * 40, "unit": ""}))
    deployed(y, OWN_UNIT, "begun", after=sha)
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live" and row(y, day, n)["state"] == "deploying" and len(units.argv) == 1
    hand = deployed(y, HAND, "begun", after=sha)
    asyncio.run(y.pipeline.set(row(y, day, n), {"unit": "yerk-deploy-0d0d0d", "deploy_at": time.time() - 90}))
    asyncio.run(y.pipeline.tick())
    assert {d["id"]: d["outcome"] for d in y.ledger.deploys(0)}[hand] == "begun" and "no deploy row" in row(y, day, n)["why"]


@pytest.mark.parametrize(("ago", "state"), [(90.0, "held"), (30.0, "deploying")], ids=["past-a-minute", "in-its-first-minute"])
def test_a_need_s_unit_that_ended_with_no_row_is_held_as_that_with_a_row_by_hand_beside_it(pipe, ago, state):
    y, rec, hub, units, rooms = pipe
    day = shipping(y, "e" * 40, ago)
    deployed(y, HAND, "tests failed", "somebody's own mistake")
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == state
    assert row(y, day).get("why", "") == ("deploy failed: its unit ended with no deploy row (the fetch, or the unit itself)" if state == "held" else "")


def test_a_deploy_by_hand_that_holds_the_need_s_merge_makes_it_live_while_its_own_unit_waits(pipe):
    y, rec, hub, units, rooms = pipe
    sha = head(REPO)
    day, units.busy = shipping(y, sha), {OWN_UNIT}
    deployed(y, HAND, "proven", after=sha)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live"


def test_no_failed_row_is_read_while_nobody_can_say_whether_the_need_s_unit_runs(pipe):
    y, rec, hub, units, rooms = pipe
    day, units.running = shipping(y, "e" * 40), lambda *a: None
    deployed(y, OWN_UNIT, "tests failed", "the fast tests failed")
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying"


def test_a_unit_that_writes_its_last_row_and_ends_as_the_tick_looks_is_read_whole(pipe):
    """The units are asked first and the rows read after: the other way round a unit that ended between the two had written no row."""
    y, rec, hub, units, rooms = pipe
    day = shipping(y, "e" * 40)

    def running(*a):
        if not units.busy:
            units.busy.add("written")
            deployed(y, OWN_UNIT, "gave up", "the memory index is rebuilding")
        return set()
    units.running = running
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "merged" and rec.lines[-1] == words.NEED_DEPLOY_AGAIN.format(n=1, pr=7, why="the memory index is rebuilding")


@pytest.mark.parametrize("ran", [OWN_UNIT, HAND])
def test_a_deploy_says_in_every_row_the_unit_it_ran_in_and_the_need_knows_its_own_by_it(pipe, tmp_path, monkeypatch, ran):
    """The deploy itself, on a scratch tree with a stand-in unit, once in the need's own unit and once in a terminal: refused before anything is looked at, and
    once its restart failed the proof and was rolled back."""
    y, rec, hub, units, rooms = pipe
    monkeypatch.setattr(deploy.scope, "group", lambda pid="self": f"/user.slice/app.slice/{ran}" + ".service" * (ran == OWN_UNIT))
    (y.state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    (sub := tmp_path / "deploys").mkdir()
    tree, ids = repo(sub)
    priv, _ = layer(sub, tree, wait_rooms="no-list", proof_seconds=0)
    day, f = shipping(y, "e" * 40), Fake(tree, connected=lambda commit: commit != ids[1])

    def deploys():
        return deploy.run(priv, y.state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=lambda s: None)
    assert deploys() == 1 and [(d["outcome"], d["ran"]) for d in y.ledger.deploys(0)] == [("refused", ran)]
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "held" and ("no deploy row" in row(y, day)["why"]) == (ran == HAND)
    (priv / "yerkd.toml").write_text((priv / "yerkd.toml").read_text().replace('"no-list"', "[]"))
    assert deploys() == 1
    assert [(d["kind"], d["outcome"], d["ran"]) for d in y.ledger.deploys(0)][1:] == [("deploy", "proof failed", ran), ("rollback", "proven", ran)]


def test_a_need_whose_deploy_waited_for_a_room_and_then_past_the_cap_for_a_rebuild_deploys_again_as_today(pipe, tmp_path, monkeypatch):
    """The deploy itself, on a scratch tree with a stand-in unit, writes the row the pipeline reads: with [deploy] wait_rooms set, a turn
    waited out and then a rebuild past cap_minutes, it is the row a rebuild alone leaves, to the letter, so the need is merged again."""
    y, rec, hub, units, rooms = pipe
    monkeypatch.setattr(deploy.scope, "group", lambda pid="self": f"/app.slice/{OWN_UNIT}.service")      # run in the need's own unit
    day, left = need(y, "example-room", *ASK)["day"], []
    (y.state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    for names in ({}, {"wait_rooms": ["example-*"]}):
        (sub := tmp_path / f"deploy{len(left)}").mkdir()
        tree, ids = repo(sub)
        priv, _ = layer(sub, tree, cap_minutes=0.002, **names)
        f, looks = Fake(tree), []
        f.busy, f.rebuilding = bool(names), not names

        def sleep(_s, f=f, looks=looks):                 # the turn ends at the third look, as a rebuild begins that never does
            looks.append(time.sleep(0.01))
            if len(looks) == 3:
                f.busy, f.rebuilding = False, True
        asyncio.run(y.pipeline.set(row(y, day), {"state": "deploying", "pr": 7, "merged_at": time.time() - 60, "merge": "c" * 40,
                                                 "deploy_at": time.time(), "unit": "yerk-deploy-0b0b0b"}))
        assert deploy.run(priv, y.state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=sleep) == 1
        assert f.restarts == [] and len(looks) > 3
        left.append({k: v for k, v in y.ledger.deploys(0)[-1].items() if k not in ("id", "at", "before", "after")})
        asyncio.run(y.pipeline.tick())
        assert (row(y, day)["state"], row(y, day)["unit"], units.argv) == ("merged", "", [])
        assert rec.lines[-1] == words.NEED_DEPLOY_AGAIN.format(n=1, pr=7, why=words.line(left[-1]["note"], 160))
    assert left[0] == left[1] and left[0]["outcome"] == "gave up"
    assert left[0]["note"] == f"{words.PLAIN} waited 0 s and gave up; {words.PLAIN} {words.REBUILDING}; {words.PLAIN} fast tests skipped"


def test_a_rooms_live_line_waits_out_its_turn_and_neither_the_machine_rooms_line_nor_the_next_need_waits(pipe, monkeypatch):
    """Seen live: need 74's line came into a busy room five seconds into a turn and read as its answer."""
    y, rec, hub, units, rooms = pipe
    monkeypatch.setattr(pipeline, "LIVE_POLL", 0.01)
    day = need(y, "example-room", *ASK)["day"]
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]     # queued behind need 1
    y.rooms["example-room"].busy = y.rooms["her-room"].busy = True

    async def go():
        await y.pipeline.live(row(y, day))
        assert words.NEED_LIVE.format(n=1, ability=ASK[2]) in rec.lines and row(y, day, n2)["state"] == "building"
        await asyncio.sleep(0.2)
        assert rooms["example-room"].lines == []                              # its turn still runs
        y.rooms["example-room"].busy = False
        await asyncio.sleep(0.2)
        assert rooms["example-room"].lines == [words.NEED_LIVE_ROOM.format(n=1, ability=ASK[2])]
        monkeypatch.setattr(pipeline, "LIVE_CAP", 0.05)
        await y.pipeline.live(row(y, day, n2))
        await asyncio.sleep(0.2)
        assert rooms["her-room"].lines == [words.NEED_LIVE_ROOM.format(n=n2, ability="upload a video")]     # at the cap, in its turn
    asyncio.run(go())

def test_no_token_skips_github_says_so_once_and_done_still_closes_it_by_hand(pipe, monkeypatch, capsys):
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["auto"] = True                       # no GitHub login: a builder starts only with auto set
    monkeypatch.setattr(github, "token", lambda private: "")
    day = need(y, "example-room", *ASK)["day"]
    end(y, row(y, day)["worker"], f"branch need-{day}-1 at 1234567: it reads pictures")
    asyncio.run(y.pipeline.tick())
    asyncio.run(y.pipeline.tick())
    assert hub.calls == [] and rec.lines.count(words.NEED_NO_TOKEN.format(n=1)) == 1 and row(y, day)["state"] == "built"
    merges(monkeypatch)
    assert cli.main(["needs", "done", day, "1", "7", "--state", str(y.state), "--private", str(EXAMPLE_PRIVATE)]) == 0
    assert capsys.readouterr().out.strip() == f"need 1 of {day}: merged, PR 7"
    asyncio.run(y.pipeline.tick())
    assert units.argv == [] and row(y, day)["state"] == "merged"        # no token, no fetch: a person deploys, live follows


ID = ("-c", "user.name=Example Builder", "-c", "user.email=builder-placeholder", "-c", "commit.gpgsign=false")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def attach(y, tmp_path: Path) -> Path:
    """A plug-in kept in a local git repository of its own, on main, that example-room runs as an mcp server, beside Yerk's
    own web plug-in (in Yerk's checkout, so never a plug-in repository of its own)."""
    p = tmp_path / "example-plugin"
    p.mkdir()
    git(p, "init", "-q", "-b", "main")
    (p / "server.mjs").write_text("export const gate = 'the address';\n")
    git(p, "add", ".")
    git(p, *ID, "commit", "-q", "-m", "baseline")
    y.room_confs["example-room"]["mcp"] = {
        "example-plugin": {"type": "stdio", "command": "/usr/bin/node", "args": [str(p / "server.mjs")]},
        "web": {"type": "stdio", "command": "/usr/bin/node", "args": [str(REPO / "plugins" / "web" / "server.mjs")]}}
    return p


def commit_on(p: Path, wt: Path, branch: str, text: str) -> str:
    """A worker's commit on `branch` in the plug-in's repository, in a worktree of its own: the checkout the rooms run untouched."""
    if not wt.exists():
        git(p, "worktree", "add", "-q", str(wt), *(["-b", branch, "main"] if not git(p, "branch", "--list", branch) else [branch]))
    (wt / "server.mjs").write_text(text)
    git(wt, *ID, "commit", "-q", "-am", "the page decides")
    return git(wt, "rev-parse", "HEAD")


def staged(y, wid: str) -> str:
    return (Path(y.ledger.worker_get(wid)["staging"]) / "BRIEF.md").read_text()


def test_a_need_workers_clean_worktrees_go_when_it_ends_their_branches_kept_and_one_with_changes_stays_said_on_its_row(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe                     # 2026-11-10: 207 worker worktrees of the live repository, none removed
    repo = tmp_path / "scratch-repo"                     # made here, never the live one
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / ".gitignore").write_text(".venv/\n")
    git(repo, "add", ".")
    git(repo, *ID, "commit", "-q", "-m", "baseline")
    day = need(y, "example-room", *ASK)["day"]
    builder = row(y, day)["worker"]
    d = Path(y.ledger.worker_get(builder)["staging"])
    git(repo, "worktree", "add", "-q", str(d / "wt"), "-b", f"need-{day}-1")
    (d / "wt" / ".venv").mkdir()                         # ignored: it goes with its worktree
    git(repo, "worktree", "add", "-q", str(d / "other-wt"), "-b", "other")
    (d / "other-wt" / "new.txt").write_text("not committed\n")
    to_pr(y, hub, day)
    assert not (d / "wt").exists() and (d / "other-wt" / "new.txt").is_file()
    assert git(repo, "branch", "--list", f"need-{day}-1") and str(d / "wt") not in git(repo, "worktree", "list")
    assert y.ledger.worker_get(builder)["relay_note"] == "; ".join([
        words.LINE_POSTED.format(what="need build"), words.WORKTREE_KEPT.format(name="other-wt", why=words.WORKTREE_CHANGES)])
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    reader = row(y, day)["worker"]
    r = Path(y.ledger.worker_get(reader)["staging"])
    git(repo, "worktree", "add", "-q", str(r / "wt"), f"need-{day}-1")
    end(y, reader, "unsure: it changes the gates")       # a cold read's worktree goes the same way
    assert not (r / "wt").exists() and y.ledger.worker_get(reader)["relay_note"] == "need read: its line went to the machine room"


def test_a_plugin_kept_in_its_own_git_repository_is_named_in_the_builders_brief_from_the_rooms_mcp_tables(pipe, tmp_path):
    """need 36 (2026-11-02): a browser gate in a plug-in's own repository came back twice, since the builder only ever edited
    Yerk's repo and described the rest as out of reach; the brief now names each add-on whose code is a git repository of
    its own, where the fix is built on a branch of the need's name. Yerk's own web plug-in is not one."""
    y, rec, hub, units, rooms = pipe
    p = attach(y, tmp_path)
    assert needs.plugins(y.room_confs, REPO) == {"example-plugin": {"repo": str(p.resolve()), "base": "main"}}
    day = need(y, "example-room", *ASK)["day"]
    brief = staged(y, row(y, day)["worker"])
    assert "\n## Plug-ins\n" in brief and f"`example-plugin` at {p.resolve()} (its rooms run its main)" in brief
    assert f"worktree add <your folder>/<plug-in>-wt -b need-{day}-1 <its base>`" in brief and "\N{EM DASH}" not in brief
    assert "never described in abilities.toml as out of reach" in brief and brief.index("## Plug-ins") < brief.index("## What done")
    assert "Yerk's branch still carries the abilities entry, its file under changes/ and a budgets.toml line" in brief
    assert "## Plug-ins" not in needs.brief(row(y, day), REPO)                     # no plug-in repository: the brief as before


def test_a_fix_built_in_a_plugins_repository_rides_the_pr_through_the_fix_and_the_read_and_the_merge_lands_it(pipe, tmp_path):
    """The wall itself: the fix lives in the plug-in (its gate read the page's address alone). The builder's branch there is
    found when it ends, a fix worker is pointed at it, the cold read reads its newest head, and the merge fast-forwards the
    plug-in's main, the checkout its rooms run, to exactly that head."""
    y, rec, hub, units, rooms = pipe
    p, wt, branch = attach(y, tmp_path), tmp_path / "worker-plugin-wt", f"need-{need(y, 'example-room', *ASK)['day']}-1"
    day = branch[5:-2]
    sha = commit_on(p, wt, branch, "export const gate = 'the page marks';\n")
    r = to_pr(y, hub, day)
    assert r["plugins"] == {"example-plugin": {"repo": str(p.resolve()), "base": "main", "branch": branch, "head": sha}}
    assert words.NEED_BRANCH.format(n=1, branch=branch, ability=ASK[2]) + words.NEED_PLUGIN.format(names="example-plugin") in rec.lines
    assert needs.said(r) == f"PR 7, and the example-plugin plug-in's branch at {sha[:7]}"
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    end(y, row(y, day)["worker"], "fix first: the gate still calls a look-alike a payment page")
    fixer = row(y, day)["worker"]
    assert f"`example-plugin` at {p.resolve()} (its rooms run its main; its branch `{branch}` is at {sha[:7]}, so build on it)" in staged(y, fixer)
    sha2 = commit_on(p, wt, branch, "export const gate = 'the page marks, a look-alike on confirmed';\n")
    end(y, fixer, f"fixed: {sha2[:7]}")
    asyncio.run(y.pipeline.tick())                       # the same Yerk head, still green: read again, at the plug-in's new head
    r = row(y, day)
    assert r["state"] == "reading" and r["plugins"]["example-plugin"]["head"] == sha2
    read = staged(y, r["worker"])
    assert f"`git -C {p.resolve()} diff main...{sha2}`" in read and "fast-forwards its main to that sha" in read
    hub.routes[("PUT", f"/repos/{SLUG}/pulls/7/merge")] = (200, {"merged": True, "sha": "c" * 40})
    end(y, r["worker"], "merge")
    assert hub.calls[-1] == ("PUT", f"/repos/{SLUG}/pulls/7/merge", {"sha": "a" * 40, "merge_method": "merge"})
    assert git(p, "rev-parse", "main") == sha2 and "a look-alike on confirmed" in (p / "server.mjs").read_text()
    assert row(y, day)["state"] == "merged" and rec.lines[-1] == words.NEED_MERGED.format(n=1, pr=7) + words.NEED_LANDED.format(
        names="example-plugin")


def test_a_plugin_branch_that_cannot_land_holds_the_need_and_nothing_is_merged(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    p, wt = attach(y, tmp_path), tmp_path / "worker-plugin-wt"
    day = need(y, "example-room", *ASK)["day"]
    sha = commit_on(p, wt, f"need-{day}-1", "export const gate = 'the page marks';\n")
    to_pr(y, hub, day)
    plug = row(y, day)["plugins"]["example-plugin"]
    (p / "server.mjs").write_text("a change by hand\n")                         # each why in words, nothing landed
    assert needs.land("example-plugin", plug, dry=True) == "the example-plugin plug-in did not land: its checkout has changes not committed"
    git(p, "checkout", "-q", "--", "server.mjs")
    assert needs.land("example-plugin", {**plug, "head": "0" * 40}) == (
        f"the example-plugin plug-in did not land: its branch need-{day}-1 moved off 0000000")
    assert needs.land("example-plugin", plug, dry=True) == "" and git(p, "rev-parse", "main") != sha
    (p / "notes.md").write_text("main moved on\n")                               # its main moved after the branch was made
    git(p, "add", "notes.md")
    git(p, *ID, "commit", "-q", "-m", "a commit on main")
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    hub.routes[("PUT", f"/repos/{SLUG}/pulls/7/merge")] = (200, {"merged": True, "sha": "c" * 40})
    asyncio.run(y.pipeline.tick())
    end(y, row(y, day)["worker"], "merge")
    why = f"the cold read said merge; the example-plugin plug-in did not land: its main moved since need-{day}-1 was made, so it is no fast-forward"
    assert (row(y, day)["state"], row(y, day)["why"]) == ("held", why) and not [c for c in hub.calls if c[0] == "PUT"]
    assert rec.lines[-1] == words.NEED_HELD.format(n=1, ability=ASK[2], why=why) and not git(p, "branch", "--contains", sha, "main")


def test_done_by_hand_lands_the_needs_plugin_branch_too(pipe, tmp_path, monkeypatch, capsys):
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["auto"] = True                       # no GitHub login: a builder starts only with auto set
    monkeypatch.setattr(github, "token", lambda private: "")
    p = attach(y, tmp_path)
    day = need(y, "example-room", *ASK)["day"]
    sha = commit_on(p, tmp_path / "worker-plugin-wt", f"need-{day}-1", "export const gate = 'the page marks';\n")
    end(y, row(y, day)["worker"], f"branch need-{day}-1 at 1234567: it reads pictures")
    capsys.readouterr()
    merges(monkeypatch)
    assert cli.main(["needs", "done", day, "1", "7", "--state", str(y.state), "--private", str(EXAMPLE_PRIVATE)]) == 0
    assert capsys.readouterr().out == f"need 1 of {day}: merged, PR 7\nthe example-plugin plug-in landed\n"
    assert git(p, "rev-parse", "main") == sha and "the page marks" in (p / "server.mjs").read_text()


def shipped(y, tmp_path: Path, branch: str, merged: bool = True) -> Path:
    """The checkout a need's merge leaves: on main, the need's branch there with a finished worker's worktree still on it,
    merged as GitHub merges, by a merge commit (or, `merged` False, not)."""
    tree = tmp_path / "checkout"
    tree.mkdir()
    git(tree, "init", "-q", "-b", "main")
    (tree / "server.mjs").write_text("baseline\n")
    git(tree, "add", ".")
    git(tree, *ID, "commit", "-q", "-m", "baseline")
    commit_on(tree, tmp_path / "worker-wt", branch, "the need\n")
    if merged:
        git(tree, *ID, "merge", "-q", "--no-ff", "--no-edit", branch)
    y.pipeline.tree = tree
    return tree


def test_live_drops_the_needs_branch_here_then_on_github_and_frees_the_worktrees_its_workers_left_on_it(pipe, tmp_path, monkeypatch):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    branch, wt, wt2 = f"need-{day}-1", tmp_path / "worker-wt", tmp_path / "fixer-wt"
    tree = shipped(y, tmp_path, branch)
    git(tree, "worktree", "add", "-q", "--force", str(wt2), branch)    # a fix worker on the same branch: git takes it with --force
    git(tree, "worktree", "add", "-q", str(tmp_path / "next-wt"), "-b", f"{branch}0", "main")    # the next need's builder, a name this one starts
    sha, route, here = git(tree, "rev-parse", branch), f"/repos/{SLUG}/git/refs/heads/{branch}", []
    hub.routes[("DELETE", route)] = (204, None)

    def spy(method, path, tok, body=None):
        here.append(git(tree, "branch", "--list", branch))             # what the checkout has when GitHub is called
        return hub(method, path, tok, body)
    monkeypatch.setattr(github, "api", spy)
    asyncio.run(y.pipeline.live(row(y, day)))
    assert here == [""] and hub.calls == [("DELETE", route, None)]     # gone here first, and GitHub's once
    assert row(y, day)["state"] == "live" and rec.lines[-1] == words.NEED_LIVE.format(n=1, ability=ASK[2])
    for w in (wt, wt2):                                                # each detached where it stood, its files as they were
        assert git(w, "rev-parse", "HEAD") == sha and (w / "server.mjs").read_text() == "the need\n"
        assert subprocess.run(["git", "-C", str(w), "symbolic-ref", "-q", "HEAD"]).returncode == 1
    assert git(tmp_path / "next-wt", "symbolic-ref", "--short", "HEAD") == f"{branch}0"


def linked(tree) -> dict[str, list[str]]:
    """git's records of the linked worktrees, each folder's lines after its first."""
    return {(x := b.splitlines())[0].removeprefix("worktree "): x[1:] for b in git(tree, "worktree", "list", "--porcelain").split("\n\n")[1:]}


def test_a_live_need_s_branch_goes_when_the_folder_of_its_worktree_is_gone_and_no_other_record_with_it(pipe, tmp_path):
    """The sweep takes a finished worker's folder, and git keeps the worktree on record: the detach there failed, and the branch stayed for good. Its record goes,
    of a builder's and a fixer's both; one of another branch whose folder is not there now (its disk not mounted) stays, and so does one that stands."""
    y, rec, hub, units, rooms = pipe
    branch, gone, fixer, away = "need-2026-01-02-1", tmp_path / "worker-wt", tmp_path / "ground" / "wt", tmp_path / "disk" / "wt"
    tree = shipped(y, tmp_path, branch)
    git(tree, "worktree", "add", "-q", "--force", str(fixer), branch)
    git(tree, "worktree", "add", "-q", str(away), "-b", "another", "main")
    git(tree, "worktree", "add", "-q", str(tmp_path / "next-wt"), "-b", f"{branch}0", "main")
    for d in (gone, fixer.parent, away.parent):
        shutil.move(d, tmp_path / f"was-{d.name}")
    assert pipeline.drop_local(tree, branch) == "" and git(tree, "branch", "--list", branch) == ""
    assert set(linked(tree)) == {str(away), str(tmp_path / "next-wt")} and git(tree, "branch", "--list", "another")
    shutil.move(tmp_path / "was-disk", away.parent)
    assert git(away, "symbolic-ref", "--short", "HEAD") == "another"      # its disk is there again: a worktree as it was


def test_a_worktree_that_stands_is_detached_with_its_changed_file_beside_one_that_is_gone(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    branch, stands, gone = "need-2026-01-02-1", tmp_path / "worker-wt", tmp_path / "fixer-wt"
    tree = shipped(y, tmp_path, branch)
    git(tree, "worktree", "add", "-q", "--force", str(gone), branch)
    shutil.move(gone, tmp_path / "was")
    (stands / "server.mjs").write_text("changed, in no commit\n")
    (stands / "new.txt").write_text("nor is this\n")
    assert pipeline.drop_local(tree, branch) == "" and git(tree, "branch", "--list", branch) == ""
    assert (stands / "server.mjs").read_text() == "changed, in no commit\n" and (stands / "new.txt").read_text() == "nor is this\n"
    assert set(linked(tree)) == {str(stands)} and "detached" in linked(tree)[str(stands)]


@pytest.mark.parametrize("there", [True, False], ids=["its-folder-there", "its-folder-gone"])
def test_a_locked_worktree_s_record_is_never_taken_out(pipe, tmp_path, there):
    """A lock says that a folder which is not there comes back, a disk that is only away: the branch then stays, and why is said. With the folder there, it is
    detached as any other and its lock stands."""
    y, rec, hub, units, rooms = pipe
    branch, wt = "need-2026-01-02-1", tmp_path / "worker-wt"
    tree = shipped(y, tmp_path, branch)
    git(tree, "worktree", "lock", "--reason", "on a disk that comes and goes", str(wt))
    if not there:
        shutil.move(wt, tmp_path / "was")
    why = pipeline.drop_local(tree, branch)
    assert "locked on a disk that comes and goes" in linked(tree)[str(wt)] and bool(git(tree, "branch", "--list", branch)) != there
    assert why == "" if there else str(wt) in why


@pytest.mark.parametrize("now", ["no-git-file", "an-empty-git-folder", "another-repository", "in-no-repository"])
def test_a_worktree_s_folder_that_lost_its_git_never_detaches_the_checkout_around_it(pipe, tmp_path, caplog, now):
    """Git walks up from such a folder: the checkout around it was detached, the main one here, and the need's branch stayed. The folder is left where it lies, said
    in the log, and its record goes as one's whose folder is gone; a whole worktree beside it is detached as ever."""
    y, rec, hub, units, rooms = pipe
    branch, at = "need-2026-01-02-1", (tmp_path if now == "in-no-repository" else tmp_path / "checkout") / "inner-wt"
    tree = shipped(y, tmp_path, branch)
    git(tree, "worktree", "add", "-q", "--force", str(at), branch)
    (at / "new.txt").write_text("in no commit\n")
    shutil.move(at / ".git", tmp_path / "its.git")
    if now == "an-empty-git-folder":
        (at / ".git").mkdir()
    elif now == "another-repository":
        git(at, "init", "-q", "-b", "theirs")
        git(at, *ID, "commit", "-q", "--allow-empty", "-m", "a")
    with caplog.at_level("INFO", logger="yerk.needs"):
        why = pipeline.drop_local(tree, branch)
    assert [(git(d, "status", "--branch", "--porcelain").splitlines()[0]) for d in (tree, *[at] * (now == "another-repository"))] == [
        "## main", *["## theirs"] * (now == "another-repository")]
    assert why == git(tree, "branch", "--list", branch) == ""
    assert sorted(p.name for p in at.iterdir() if p.name != ".git") == ["new.txt", "server.mjs"] and (at / "new.txt").read_text() == "in no commit\n"
    assert set(linked(tree)) == {str(tmp_path / "worker-wt")} and "detached" in linked(tree)[str(tmp_path / "worker-wt")]
    assert [r.getMessage() for r in caplog.records] == [
        f"needs: the folder {at} has no .git of {tree} any more: left where it lies, its record as a worktree taken out"]


@pytest.mark.parametrize("why", ["locked", "git-gives-no-answer"])
def test_the_record_of_a_folder_that_may_be_a_worktree_still_is_kept_and_the_branch_with_it(pipe, tmp_path, why):
    """A lock is somebody's word that it comes back; and a .git git cannot follow may be mended: neither record is taken out, and why the branch stays is said."""
    y, rec, hub, units, rooms = pipe
    branch, at = "need-2026-01-02-1", tmp_path / "checkout" / "inner-wt"
    tree = shipped(y, tmp_path, branch)
    git(tree, "worktree", "add", "-q", "--force", str(at), branch)
    if why == "locked":
        git(tree, "worktree", "lock", str(at))
        (at / ".git").unlink()
    else:
        (at / ".git").write_text(f"gitdir: {tmp_path}/nowhere\n")
    assert str(at) in pipeline.drop_local(tree, branch) and git(tree, "branch", "--list", branch)
    assert str(at) in linked(tree) and git(tree, "symbolic-ref", "--short", "HEAD") == "main"


SETUP = "add `mcp__SERVER__example_tool` to the allow of each room that is to use it; the room's next process start lists the tool."


@pytest.mark.parametrize("note, said", [
    ("### b (what a person notices)\n\n- What it changed.\n\n**Upgrading:** add `mcp__SERVER__example_tool` to the\nallow of each room that is to use it; the room's next\n"
     "process start lists the tool.\n\nA later paragraph.\n", SETUP),
    ("### b (what a person notices)\n\n- What it changed.\n- **Upgrading:** copy the unit again:\n  - and reload it.\n- A later bullet.\n", "copy the unit again: - and reload it."),
    ("### b (what a person notices)\n\n- What it changed.\n", ""),
    ("### b (what a person notices)\n\n- **Upgrading:** nothing to set: the next start serves it.\n", ""),
    ("### b (what a person notices)\n\n**Upgrading:** Nothing to do.\n", ""),
    ("### b (what a person notices)\n\n- **Upgrading:** none: no install acts.\n", ""),
    ("### b (what a person notices)\n\n- **Upgrading:** " + "name the key in it, " * 14 + "then restart yerkd.\n", "name the key in it, " * 14 + "then restart yerkd."),
    ("### b (what a person notices)\n\n- **Upgrading:** " + "name the key in the room's table " * 12 + "\n", ("name the key in the room's table " * 12).strip())])
def test_a_need_that_goes_live_says_in_the_machine_room_what_an_install_must_set_up(pipe, tmp_path, note, said):
    """A new tool went live whose changes/ file said to add it to each room's allow, and nobody was told. The paragraph is read at the merge's
    own commit, so a file main took since, or README.md's own words on such a paragraph, is never this need's; whole up to 300 characters in
    the line, and whole on the need's record. No other room's line changes."""
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    tree = daemon_tree(y, tmp_path, {"changes/README.md": "**Upgrading:** only where an install must act.\n", "changes/older.md": "**Upgrading:** set another key.\n"})
    commit(tree, tmp_path / "wt", f"need-{day}-1", {"changes/README.md": "**Upgrading:** where an install must act.\n", f"changes/need-{day}-1.md": note, "x.py": "x\n"})
    git(tree, *ID, "merge", "-q", "--no-ff", "--no-edit", f"need-{day}-1")
    merge = git(tree, "rev-parse", "HEAD")
    commit(tree, tmp_path / "wt2", "later", {f"changes/need-{day}-1.md": "**Upgrading:** never this need's.\n", "changes/later.md": "**Upgrading:** a later one's.\n"})
    git(tree, *ID, "merge", "-q", "--no-ff", "--no-edit", "-X", "theirs", "later")
    asyncio.run(y.pipeline.set(row(y, day), {"state": "deploying", "pr": 7, "merge": merge}))
    asyncio.run(y.pipeline.live(row(y, day)))
    line = words.NEED_LIVE.format(n=1, ability=ASK[2])
    second = said if len(said) <= 300 else rec.lines[-1].split("\nto set up: ")[1]             # 299 in one of these, 395 in the last
    assert rec.lines[-1] == (f"{line}\nto set up: {second}" if said else line) and row(y, day)["state"] == "live"
    assert len(second) <= 300 and (second == said or second.endswith("...") and said.startswith(second[:-3]))
    assert row(y, day).get("upgrading") == (said or None) and rooms["example-room"].lines == [words.NEED_LIVE_ROOM.format(n=1, ability=ASK[2])]


@pytest.mark.parametrize("merge", ["c" * 40, "", "--output=x"])
def test_a_merge_git_cannot_read_costs_a_need_one_log_line_and_never_its_live(pipe, tmp_path, caplog, merge):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    daemon_tree(y, tmp_path)
    asyncio.run(y.pipeline.set(row(y, day), {"state": "deploying", "pr": 7, "merge": merge}))
    asyncio.run(y.pipeline.live(row(y, day)))
    assert row(y, day)["state"] == "live" and "upgrading" not in row(y, day) and rec.lines[-1] == words.NEED_LIVE.format(n=1, ability=ASK[2])
    assert len([m for m in caplog.messages if "what its change says to set up was not read: " in m]) == 1


def test_a_branch_head_does_not_hold_stays_with_its_worktree_and_github_is_not_called(pipe, tmp_path, caplog):
    y, rec, hub, units, rooms = pipe
    caplog.set_level("INFO", logger="yerk.needs")
    day = need(y, "example-room", *ASK)["day"]
    branch = f"need-{day}-1"
    tree = shipped(y, tmp_path, branch, merged=False)
    asyncio.run(y.pipeline.live(row(y, day)))
    assert git(tree, "branch", "--list", branch) and git(tmp_path / "worker-wt", "symbolic-ref", "--short", "HEAD") == branch
    assert f"needs: branch {branch} stays: its HEAD does not hold it" in caplog.messages and hub.calls == []
    assert row(y, day)["state"] == "live" and rec.lines[-1] == words.NEED_LIVE.format(n=1, ability=ASK[2])


def test_git_refusing_the_delete_keeps_githubs_too_and_the_main_checkout_is_never_detached(pipe, tmp_path, caplog):
    y, rec, hub, units, rooms = pipe
    caplog.set_level("INFO", logger="yerk.needs")
    day = need(y, "example-room", *ASK)["day"]
    branch = f"need-{day}-1"
    tree = shipped(y, tmp_path, branch)
    git(tree, "checkout", "-q", "--ignore-other-worktrees", branch)     # the checkout itself on the need's branch: -d refuses
    asyncio.run(y.pipeline.live(row(y, day)))
    assert git(tree, "symbolic-ref", "--short", "HEAD") == branch and git(tree, "branch", "--list", branch) and hub.calls == []
    assert any(m.startswith(f"needs: branch {branch} stays: ") for m in caplog.messages) and row(y, day)["state"] == "live"


def test_a_plugin_branch_goes_in_its_own_repository_and_never_on_github(pipe, tmp_path, caplog):
    y, rec, hub, units, rooms = pipe
    caplog.set_level("INFO", logger="yerk.needs")
    p = attach(y, tmp_path)
    day = need(y, "example-room", *ASK)["day"]
    branch = f"need-{day}-1"
    sha = commit_on(p, tmp_path / "worker-plugin-wt", branch, "export const gate = 'the page marks';\n")
    plugs = asyncio.run(y.pipeline.heads(row(y, day)))
    assert needs.land("example-plugin", plugs["example-plugin"]) == ""
    asyncio.run(y.pipeline.set(row(y, day), {"plugins": plugs}))
    tree = shipped(y, tmp_path, branch)
    asyncio.run(y.pipeline.live(row(y, day)))
    assert not git(p, "branch", "--list", branch) and git(p, "rev-parse", "main") == sha and not git(tree, "branch", "--list", branch)
    assert hub.calls == [("DELETE", f"/repos/{SLUG}/git/refs/heads/{branch}", None)]       # Yerk's own alone
    assert f"needs: branch {branch} on GitHub: GitHub said 404: Not Found" in caplog.messages and row(y, day)["state"] == "live"


def test_the_hand_road_reaches_the_same_drop_and_with_no_token_github_is_never_called(pipe, tmp_path, monkeypatch, caplog):
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["auto"] = True                       # no GitHub login: a builder starts only with auto set
    caplog.set_level("INFO", logger="yerk.needs")
    monkeypatch.setattr(github, "token", lambda private: "")
    day = need(y, "example-room", *ASK)["day"]
    tree = shipped(y, tmp_path, f"need-{day}-1")
    end(y, row(y, day)["worker"], f"branch need-{day}-1 at 1234567: it reads pictures")
    merges(monkeypatch)
    assert cli.main(["needs", "done", day, "1", "7", "--state", str(y.state), "--private", str(EXAMPLE_PRIVATE)]) == 0
    sha = head(REPO)
    asyncio.run(y.pipeline.set(row(y, day), {"merge": sha}))
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after=sha, outcome="proven")
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live" and not git(tree, "branch", "--list", f"need-{day}-1") and hub.calls == []
    assert not [m for m in caplog.messages if "branches:" in m]         # the fake GitHub refuses an empty token: never asked, no error


def test_an_error_in_the_drop_is_one_log_line_and_the_need_is_live_with_its_lines(pipe, tmp_path, monkeypatch, caplog):
    y, rec, hub, units, rooms = pipe
    caplog.set_level("INFO", logger="yerk.needs")
    day = need(y, "example-room", *ASK)["day"]
    shipped(y, tmp_path, f"need-{day}-1")
    monkeypatch.setattr(github, "api", lambda *a, **k: 1 / 0)
    asyncio.run(y.pipeline.live(row(y, day)))
    assert [m for m in caplog.messages if "branches:" in m] == ["needs: need 1's branches: ZeroDivisionError('division by zero')"]
    assert row(y, day)["state"] == "live" and rec.lines[-1] == words.NEED_LIVE.format(n=1, ability=ASK[2])
    assert rooms["example-room"].lines == [words.NEED_LIVE_ROOM.format(n=1, ability=ASK[2])]


def test_the_list_words_every_state(tmp_path, capsys):
    base = {"day": "2026-10-31", "ability": "see a picture", "asks": [{}], "pr": 7, "worker": "w1", "branch": "need-x",
            "fixes": 1, "fix_cap": 2, "why": "a reason"}
    said = {s: needs.said({**base, "n": i, "state": s}) for i, s in enumerate(
        ["filed", "queued", "building", "built", "pr", "fixing", "reading", "held", "stuck", "merged", "deploying", "live"], 1)}
    assert said == {"filed": "filed", "queued": "queued behind a need in flight, a need waiting on its checks or the machine's hold; it starts by itself",
                    "building": "building w1", "built": "built on branch need-x", "pr": "PR 7", "fixing": "fixing PR 7, fix 1 of 2, w1",
                    "reading": "cold read of PR 7, w1", "held": "held: a reason", "stuck": "stuck: a reason", "merged": "merged, PR 7",
                    "deploying": "merged, PR 7, deploying", "live": "live, PR 7"}
    (tmp_path / needs.STORE).write_text(json.dumps([{**base, "n": i, "state": s} for i, s in enumerate(said, 1)]))
    assert [x.split(": see")[0].split(" ", 2)[2] for x in listed(tmp_path, capsys)] == [
        *[v for s, v in said.items() if s not in ("merged", "live")], said["merged"], said["live"]]


def test_the_askpass_answers_the_username_and_the_password_and_nothing_else(tmp_path, monkeypatch, capsys):
    f = tmp_path / "token"
    f.write_text(TOK + "\n")
    assert git_askpass.answer("Username for 'https://github.com': ", str(f)) == "x-access-token"
    assert git_askpass.answer("Password for 'https://github.com': ", str(f)) == TOK
    assert git_askpass.answer("Are you sure you want to continue connecting (yes/no)? ", str(f)) == ""
    assert git_askpass.answer("Password for 'https://github.com': ", str(tmp_path / "missing")) == ""
    for host, said in (("github.com", TOK), ("example.org", "")):     # the user put together here: test_scrub reads x@y.z as an email
        assert git_askpass.answer(f"Password for 'https://{'@'.join(['x-access-token', host])}': ", str(f)) == said
    assert git_askpass.answer("Password for 'https://github.com/owner/repo.git': ", str(f)) == TOK
    assert git_askpass.answer("Username for 'https://example.org': ", str(f)) == ""
    assert git_askpass.answer("Password for 'https://github.com.example.org': ", str(f)) == ""
    monkeypatch.setenv("YERK_GITHUB_TOKEN_FILE", str(f))
    assert git_askpass.main(["Password for 'https://github.com': "]) == 0 and capsys.readouterr().out == TOK + "\n"
    assert git_askpass.main(["Host key? "]) == 1 and capsys.readouterr().out == ""


def test_github_reads_its_answers_and_says_a_refused_merge_in_words(monkeypatch):
    hub = Hub()
    monkeypatch.setattr(github, "api", hub)
    hub.routes[("GET", f"/repos/{SLUG}/pulls?head=example-owner:b&state=open")] = (200, [])
    assert github.pr_for(SLUG, "b", TOK) == {"ok": True, "number": 0}
    hub.routes[("PUT", f"/repos/{SLUG}/pulls/7/merge")] = (409, {"message": "Head branch was modified. Review and try the merge again."})
    assert github.merge(SLUG, 7, "a" * 40, TOK) == {"ok": False, "code": 409, "error": "GitHub said 409: Head branch was modified. Review and try the merge again."}
    assert github.slug(REPO, "o/n") == "o/n" and github.SLUG.search("ssh://github.com:o/n.git")[1] == "o/n"
    assert github.SLUG.search("https://github.com/o/n.git")[1] == "o/n"


# the deeper check (2026-11-17): a need whose change touches the [needs] sensitive list waits before it merges
@pytest.fixture
def risk(pipe):
    """The pipe with the default list in force ([needs] sensitive not set), as an install has it, and nothing rehearsed ([needs]
    rehearse_minutes 0): the hold after the cold read exactly as it was, to the line. The rehearsal's own tests are
    test_needs_rehearsal.py."""
    del pipe[0].conf["needs"]["sensitive"]
    pipe[0].conf["needs"]["rehearse_minutes"] = 0
    return pipe


def daemon_tree(y, tmp_path: Path, base: dict[str, str] | None = None) -> Path:
    """The daemon's own tree, a scratch one made here: main with `base` committed and origin/main where the box's fetch keeps
    it. A builder's branch is a branch of this tree, so the pipeline reads a need's change here with git, no network."""
    tree = tmp_path / "daemon-tree"
    for name, text in {"README.md": "baseline\n", **(base or {})}.items():
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(text)
    git(tree, "init", "-q", "-b", "main")
    git(tree, "add", ".")
    git(tree, *ID, "commit", "-q", "-m", "baseline")
    git(tree, "update-ref", "refs/remotes/origin/main", "main")
    y.pipeline.tree = tree
    return tree


def commit(tree: Path, wt: Path, branch: str, changes: dict[str, str]) -> str:
    """A worker's commit on `branch`, in its own worktree of the daemon's tree, each path in `changes` written."""
    if not wt.exists():
        git(tree, "worktree", "add", "-q", str(wt), "-b", branch, "main")
    for name, text in changes.items():
        (wt / name).parent.mkdir(parents=True, exist_ok=True)
        (wt / name).write_text(text)
    git(wt, "add", "-A")
    git(wt, *ID, "commit", "-q", "-m", "the need")
    return git(wt, "rev-parse", "HEAD")


def to_read(y, hub, day: str, sha: str) -> None:
    """PR 7 seen at `sha`, its seven checks green, its cold read running, and GitHub ready to merge it."""
    to_pr(y, hub, day, sha)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{sha}/status")] = (200, {"state": "success", "statuses": GREEN})
    hub.routes[("PUT", f"/repos/{SLUG}/pulls/7/merge")] = (200, {"merged": True, "sha": "c" * 40})
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "reading"


def risky(y, hub, tmp_path: Path, changes: dict[str, str], base: dict[str, str] | None = None) -> tuple[str, str]:
    """Need 1 built with `changes` on its branch of the daemon's tree and read cold at that head: its day, and the head."""
    day = need(y, "example-room", *ASK)["day"]
    sha = commit(daemon_tree(y, tmp_path, base), tmp_path / "builder-wt", f"need-{day}-1", changes)
    to_read(y, hub, day, sha)
    return day, sha


def puts(hub) -> list:
    return [c for c in hub.calls if c[0] == "PUT"]


def flat(why: str) -> str:
    return " ".join(why.splitlines())


def test_risk_a_a_change_on_the_list_is_held_after_merge_and_nothing_is_merged_landed_or_deployed(risk, tmp_path, capsys):
    """risk (a): a need whose head changes a listed path, the cold read saying merge: held, the why naming the path, the
    row's own field holding it, github.merge never called and nothing landed or deployed; `yerk needs list` shows the why."""
    y, rec, hub, units, rooms = risk
    day, sha = risky(y, hub, tmp_path, {"yerk_ai/emails.py": "the email goes out\n", "README.md": "a word\n"})
    end(y, row(y, day)["worker"], "merge")
    r = row(y, day)
    assert r["state"] == "held" and puts(hub) == [] and units.argv == [] and git(y.pipeline.tree, "rev-parse", "main") != sha
    assert r["deeper"] == {"head": sha, "paths": ["yerk_ai/emails.py"], "plugins": []}
    assert flat(r["why"]) == words.NEED_DEEPER.format(what="yerk_ai/emails.py") and r["why"] == pipeline.deeper_why(r["deeper"])
    assert rec.lines[-1] == words.NEED_HELD.format(n=1, ability=ASK[2], why=r["why"])
    capsys.readouterr()
    assert listed(y.state, capsys) == [f"{day} 1 held: {flat(r['why'])}: {ASK[2]} (asked 1 time)"]


def test_risk_b_a_change_off_the_list_merges_exactly_as_on_main(risk, tmp_path):
    """risk (b): a need whose head changes only paths off the list merges as on main, pinned: the same GitHub calls, the
    merge at the head's sha, the same row with no field of the wait, the same line."""
    y, rec, hub, units, rooms = risk
    day, sha = risky(y, hub, tmp_path, {"README.md": "a word\n", "yerk_ai/texts.py": "a text\n", "docs/GUIDE.md": "a page\n"})
    end(y, row(y, day)["worker"], "merge")
    r = row(y, day)
    assert [c[:2] for c in hub.calls] == [("GET", f"/repos/{SLUG}/pulls?head=example-owner:need-{day}-1&state=open"),
                                          ("GET", f"/repos/{SLUG}/pulls/7"), ("GET", f"/repos/{SLUG}/commits/{sha}/status"),
                                          ("PUT", f"/repos/{SLUG}/pulls/7/merge")]
    assert hub.calls[-1][2] == {"sha": sha, "merge_method": "merge"} and "deeper" not in r
    assert (r["state"], r["merge"], r["worker"]) == ("merged", "c" * 40, "") and rec.lines[-1] == words.NEED_MERGED.format(n=1, pr=7)


def test_risk_c_an_empty_list_is_decision_40s_road_and_reads_nothing(risk, tmp_path):
    """risk (c): [needs] sensitive = [] turns the wait off: the need of (a) merges as on main, and nothing is read (a tree git
    cannot read would hold it otherwise)."""
    y, rec, hub, units, rooms = risk
    y.conf["needs"]["sensitive"] = []
    day, sha = risky(y, hub, tmp_path, {"yerk_ai/emails.py": "the email goes out\n", "README.md": "a word\n"})
    y.pipeline.tree = tmp_path / "no-checkout"
    end(y, row(y, day)["worker"], "merge")
    assert puts(hub) == [("PUT", f"/repos/{SLUG}/pulls/7/merge", {"sha": sha, "merge_method": "merge"})] and "deeper" not in row(y, day)
    assert row(y, day)["state"] == "merged" and rec.lines[-1] == words.NEED_MERGED.format(n=1, pr=7)


@pytest.mark.parametrize("path, waits", [("yerk_ai/gates.py", False), ("docs/GUIDE.md", True)])
def test_risk_d_a_list_in_yerkd_toml_replaces_the_default_whole(risk, tmp_path, path, waits):
    """risk (d): a list in yerkd.toml's [needs] replaces the default: a default path no longer stops, a configured one does;
    and yerkd.toml.example writes the default out as it is."""
    y, rec, hub, units, rooms = risk
    y.conf["needs"] |= tomllib.loads('[needs]\nsensitive = ["docs/", "plugin:example-plugin"]\n')["needs"]
    day, sha = risky(y, hub, tmp_path, {path: "a change\n"})
    end(y, row(y, day)["worker"], "merge")
    assert (row(y, day)["state"], len(puts(hub))) == (("held", 0) if waits else ("merged", 1))
    assert row(y, day).get("deeper") == ({"head": sha, "paths": [path], "plugins": []} if waits else None)
    assert tomllib.loads((REPO / "yerkd.toml.example").read_text())["needs"]["sensitive"] == list(pipeline.SENSITIVE)


@pytest.mark.parametrize("how", ["a head the tree lacks", "no origin/main"])
def test_risk_e_a_change_git_cannot_read_is_held_and_said_so(risk, tmp_path, how):
    """risk (e): the changed paths cannot be read (the PR's head is no commit of the daemon's tree, or the tree has no
    origin/main): held, never merged as a safe change, the why saying git could not read it in git's own words."""
    y, rec, hub, units, rooms = risk
    day = need(y, "example-room", *ASK)["day"]
    tree = daemon_tree(y, tmp_path)
    sha = commit(tree, tmp_path / "builder-wt", f"need-{day}-1", {"README.md": "a word\n"}) if how == "no origin/main" else "b" * 40
    if how == "no origin/main":
        git(tree, "update-ref", "-d", "refs/remotes/origin/main")
    to_read(y, hub, day, sha)
    end(y, row(y, day)["worker"], "merge")
    r = row(y, day)
    assert r["state"] == "held" and puts(hub) == [] and r["deeper"]["unread"] and r["deeper"] == {
        "head": sha, "paths": [], "plugins": [], "unread": r["deeper"]["unread"]}
    assert flat(r["why"]) == words.NEED_DEEPER_UNREAD.format(why=r["deeper"]["unread"]) and sha not in r["why"]
    assert all(words.width(x) <= words.PHONE for x in r["why"].splitlines()), r["why"]


def test_risk_f_a_branch_in_a_listed_plugin_is_held_and_nothing_lands(risk, tmp_path):
    """risk (f): a need with a branch in a listed plug-in (hands, by its server's name in the rooms' mcp tables) is held,
    though its own change is off the list, and the plug-in's base never moves."""
    y, rec, hub, units, rooms = risk
    p, mcp = attach(y, tmp_path), y.room_confs["example-room"]["mcp"]
    mcp["hands"] = mcp.pop("example-plugin")
    day = need(y, "example-room", *ASK)["day"]
    plug = commit_on(p, tmp_path / "worker-plugin-wt", f"need-{day}-1", "export const gate = 'the page marks';\n")
    to_read(y, hub, day, sha := commit(daemon_tree(y, tmp_path), tmp_path / "builder-wt", f"need-{day}-1", {"README.md": "a word\n"}))
    assert row(y, day)["plugins"]["hands"]["head"] == plug
    end(y, row(y, day)["worker"], "merge")
    r = row(y, day)
    assert r["state"] == "held" and puts(hub) == [] and git(p, "rev-parse", "main") != plug
    assert r["deeper"] == {"head": sha, "paths": [], "plugins": ["hands"]}
    assert flat(r["why"]) == words.NEED_DEEPER.format(what=words.NEED_DEEPER_PLUGIN.format(name="hands"))


def test_risk_g_a_folder_takes_each_file_below_it_and_an_entry_never_a_longer_name(risk, tmp_path):
    """risk (g): a folder entry takes a file below it at any depth, and an entry never takes a longer name that only starts
    with it: yerk_ai/accounts.py does not catch yerk_ai/accounts.py.bak, units/ (or units, written with no slash) does not
    catch units_old/x, plugin:hands no hands-old plug-in."""
    y, rec, hub, units, rooms = risk
    tree = daemon_tree(y, tmp_path)
    alike = {"yerk_ai/accounts.py.bak": "x\n", "units_old/x": "x\n", "yerk_ai/texting_old.py": "x\n", ".github.bak/x": "x\n", "uv.lock.old": "x\n"}
    sha = commit(tree, tmp_path / "builder-wt", "need-x", alike)
    for entries in (pipeline.SENSITIVE, ["units", "yerk_ai/accounts.py", "plugin:hands"]):
        y.conf["needs"]["sensitive"] = entries
        assert y.pipeline.waits({"head": sha, "plugins": {"hands-old": {}}}) == {}
    below = commit(tree, tmp_path / "builder-wt", "need-x", {"units/deep/yerk-new.service": "x\n", "yerk_ai/texting/new.py": "x\n"})
    assert y.pipeline.waits({"head": below}) == {"head": below, "paths": ["units/deep/yerk-new.service"], "plugins": []}
    y.conf["needs"]["sensitive"] = pipeline.SENSITIVE
    assert y.pipeline.waits({"head": below})["paths"] == ["units/deep/yerk-new.service", "yerk_ai/texting/new.py"]


def test_risk_h_a_person_releases_it_the_hand_road_way_and_it_deploys_and_goes_live(risk, tmp_path, capsys, monkeypatch):
    """risk (h): the need of (a), then a person merges its PR and runs `yerk needs done DAY N PR`: it goes on to the deploy
    and live as any held need does, that road unchanged."""
    y, rec, hub, units, rooms = risk
    day, sha = risky(y, hub, tmp_path, {"yerk_ai/emails.py": "the email goes out\n"})
    end(y, row(y, day)["worker"], "merge")
    assert row(y, day)["state"] == "held" and row(y, day)["deeper"]["paths"] == ["yerk_ai/emails.py"]
    capsys.readouterr()
    merges(monkeypatch)
    assert cli.main(["needs", "done", day, "1", "7", "--state", str(y.state), "--private", str(EXAMPLE_PRIVATE)]) == 0
    assert capsys.readouterr().out.strip() == f"need 1 of {day}: merged, PR 7"
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "deploying" and len(units.argv) == 1 and rec.lines[-1] == words.NEED_DEPLOYING.format(n=1, pr=7)
    done = head(REPO)                                    # the deployed commit holds the merge, as the hand road's own test has it
    asyncio.run(y.pipeline.set(row(y, day), {"merge": done}))
    y.ledger.deploy(kind="deploy", unit="yerkd", before="0" * 7, after=done, outcome="proven")
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "live" and rec.lines.count(words.NEED_LIVE.format(n=1, ability=ASK[2])) == 1 and puts(hub) == []
    assert rooms["example-room"].lines == [words.NEED_LIVE_ROOM.format(n=1, ability=ASK[2])]


def test_risk_i_a_pr_that_loosens_the_list_in_its_own_tree_is_judged_by_the_running_one(risk, tmp_path):
    """risk (i): a pull request whose tree takes yerk_ai/gates.py off the default list (and the example's list to none) and
    changes it is judged by the running daemon's list, never its own, and held: the list's own file is on it too."""
    y, rec, hub, units, rooms = risk
    own = (REPO / "yerk_ai" / "pipeline.py").read_text()
    loose = own.replace('"yerk_ai/gates.py", ', "", 1)
    assert '"yerk_ai/gates.py"' in own and '"yerk_ai/gates.py"' not in loose and "yerk_ai/gates.py" in pipeline.SENSITIVE
    day, sha = risky(y, hub, tmp_path, {"yerk_ai/pipeline.py": loose, "yerk_ai/gates.py": "no hold\n", "yerkd.toml.example": "[needs]\nsensitive = []\n"},
                     base={"yerk_ai/pipeline.py": own, "yerk_ai/gates.py": "the holds\n"})
    end(y, row(y, day)["worker"], "merge")
    assert row(y, day)["state"] == "held" and puts(hub) == []
    assert row(y, day)["deeper"] == {"head": sha, "paths": ["yerk_ai/gates.py", "yerk_ai/pipeline.py"], "plugins": []}


def test_risk_j_many_paths_name_the_first_three_and_how_many_more_on_lines_at_phone_width(risk, tmp_path):
    """risk (j): a change touching many listed paths: the why names the first three and how many more, each of its lines at
    phone width (STYLE.md) and the whole line under the machine room's cut; the row holds every path."""
    y, rec, hub, units, rooms = risk
    many = [".github/workflows/tests.yml", "pyproject.toml", "units/yerkd.service", "uv.lock", "yerk_ai/accounts.py",
            "yerk_ai/deploy.py", "yerk_ai/texting/sender.py"]
    day, sha = risky(y, hub, tmp_path, {p: "a change\n" for p in many})
    end(y, row(y, day)["worker"], "merge")
    r = row(y, day)
    assert r["state"] == "held" and r["deeper"]["paths"] == many and puts(hub) == []
    assert flat(r["why"]) == words.NEED_DEEPER.format(what=".github/workflows/tests.yml, pyproject.toml, units/yerkd.service and 4 more")
    assert len(r["why"].splitlines()) > 1 and all(words.width(x) <= words.PHONE for x in r["why"].splitlines()), r["why"]
    said = words.NEED_HELD.format(n=1, ability=ASK[2], why=r["why"])
    assert rec.lines[-1] == said and len(said) <= jobs.ALERT_MAX


def test_risk_k_a_fix_workers_later_commit_on_the_list_stops_it_too(risk, tmp_path):
    """risk (k): the tier comes from the change, on the final head at the merge, whoever made it: the builder's commit is
    off the list, the cold read says fix first, the fix worker's commit touches a listed path, and that head's read saying
    merge holds it."""
    y, rec, hub, units, rooms = risk
    day, first = risky(y, hub, tmp_path, {"README.md": "a word\n"})
    end(y, row(y, day)["worker"], "fix first: the word is wrong")
    assert row(y, day)["state"] == "fixing" and role(y, fixer := row(y, day)["worker"])["role"] == "fix"
    sha = commit(y.pipeline.tree, tmp_path / "builder-wt", f"need-{day}-1", {"yerk_ai/hooks.py": "the fix\n"})
    end(y, fixer, f"fixed: {sha[:7]}")
    hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": sha}, "merged": False, "state": "open"})
    hub.routes[("GET", f"/repos/{SLUG}/commits/{sha}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["head"]) == ("reading", sha)
    end(y, row(y, day)["worker"], "merge")
    assert row(y, day)["state"] == "held" and row(y, day)["deeper"] == {"head": sha, "paths": ["yerk_ai/hooks.py"], "plugins": []}
    assert puts(hub) == []


def test_risk_l_any_other_stop_clears_the_field_so_the_held_needs_with_one_are_those_that_wait(risk, tmp_path):
    """risk (l): a program finds the needs that wait for the deeper check by the field alone: a later stop of another kind
    clears it (a deploy that failed after a person released it), and a stop of a need that never had one writes none."""
    y, rec, hub, units, rooms = risk
    day, sha = risky(y, hub, tmp_path, {"yerk_ai/emails.py": "the email goes out\n"})
    end(y, row(y, day)["worker"], "merge")
    assert [(r["day"], r["n"]) for r in needs.load(y.state) if r.get("state") == "held" and r.get("deeper")] == [(day, 1)]
    asyncio.run(y.pipeline.stop(row(y, day), "held", "deploy failed: the fast tests failed"))
    assert (row(y, day)["state"], row(y, day)["deeper"], row(y, day)["why"]) == ("held", {}, "deploy failed: the fast tests failed")
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    asyncio.run(y.pipeline.stop(row(y, day, n2), "stuck", "a reason"))
    assert row(y, day, n2)["state"] == "stuck" and "deeper" not in row(y, day, n2)


@pytest.mark.parametrize("value", ["yerk_ai/gates.py", False, 0])
def test_risk_m_a_sensitive_that_is_no_list_is_the_default_list_never_no_list(risk, tmp_path, value):
    """risk (m): [needs] sensitive written as something that is no list (one path as a string, false) is the default list, the
    strict side: a mistyped line never turns the wait off, only [] does."""
    y, rec, hub, units, rooms = risk
    y.conf["needs"]["sensitive"] = value
    day, sha = risky(y, hub, tmp_path, {"yerk_ai/emails.py": "the email goes out\n"})
    end(y, row(y, day)["worker"], "merge")
    assert row(y, day)["state"] == "held" and puts(hub) == [] and row(y, day)["deeper"]["paths"] == ["yerk_ai/emails.py"]


def test_risk_n_a_listed_file_moved_off_its_path_is_still_seen(risk, tmp_path):
    """risk (n): a change that moves a listed file to another name (git calls it a rename and names only the new path) is read
    with both its paths, so the old, listed one holds it."""
    y, rec, hub, units, rooms = risk
    day = need(y, "example-room", *ASK)["day"]
    tree = daemon_tree(y, tmp_path, {"yerk_ai/gates.py": "".join(f"line {i} of the gate\n" for i in range(40))})
    wt = tmp_path / "builder-wt"
    git(tree, "worktree", "add", "-q", str(wt), "-b", f"need-{day}-1", "main")
    git(wt, "mv", "yerk_ai/gates.py", "yerk_ai/doors.py")
    git(wt, *ID, "commit", "-q", "-m", "the need")
    to_read(y, hub, day, git(wt, "rev-parse", "HEAD"))
    end(y, row(y, day)["worker"], "merge")
    assert row(y, day)["state"] == "held" and puts(hub) == [] and row(y, day)["deeper"]["paths"] == ["yerk_ai/gates.py"]


def test_risk_o_main_moving_on_a_listed_path_never_holds_a_change_that_leaves_it_alone(risk, tmp_path):
    """risk (o): the change is read against its merge base with origin/main, never main's tip: main moving on with a listed
    path after the branch was cut (another merge) is no part of this need's change, so it merges."""
    y, rec, hub, units, rooms = risk
    day = need(y, "example-room", *ASK)["day"]
    tree = daemon_tree(y, tmp_path, {"yerk_ai/gates.py": "the gate\n"})
    sha = commit(tree, tmp_path / "builder-wt", f"need-{day}-1", {"README.md": "a word\n"})
    (tree / "yerk_ai" / "gates.py").write_text("the gate, changed on main since\n")
    git(tree, "add", "-A")
    git(tree, *ID, "commit", "-q", "-m", "main moves on")
    git(tree, "update-ref", "refs/remotes/origin/main", "main")
    to_read(y, hub, day, sha)
    end(y, row(y, day)["worker"], "merge")
    assert row(y, day)["state"] == "merged" and "deeper" not in row(y, day) and puts(hub)[-1][2]["sha"] == sha


@pytest.mark.parametrize("head", ["", "main", "--no-index"])
def test_risk_p_a_head_that_is_no_sha_waits_and_is_never_handed_to_git(risk, tmp_path, head):
    """risk (p): a row whose head is no sha (none, a branch's name, something shaped like an option) is never handed to git:
    the need waits, said as a change that could not be read, never read as the tree's own HEAD and taken as safe."""
    y, rec, hub, units, rooms = risk
    daemon_tree(y, tmp_path, {"yerk_ai/gates.py": "the gate\n"})
    assert y.pipeline.waits({"head": head, "plugins": {}}) == {"head": head, "paths": [], "plugins": [],
                                                              "unread": "its PR's head is no commit"}


# [needs] hold (hold.py): while the machine's own file says it is in use, the pipeline starts nothing of its own; the hand
# road is never held, and each waiting step starts on the first tick after the hold ends
def machine(tmp_path: Path) -> Path:
    """[needs] hold's folder in a test: one of its own beside the test's temporary folder, which is the test daemon's state
    folder (a hold inside the state folder is refused, hold.usable)."""
    return tmp_path.with_name(tmp_path.name + "-machine")


def hold_on(y, tmp_path: Path, at: float | None = None) -> Path:
    """The machine held: [needs] hold a file in a folder of its own beside the test's, written at `at` (the pipeline's now)."""
    f = machine(tmp_path) / "hold"
    f.parent.mkdir(exist_ok=True)
    f.write_text(f"{int(y.pipeline.now() if at is None else at)}\nin use\n")
    y.conf["needs"]["hold"] = str(f)
    return f


def test_hold_a_new_need_is_queued_a_queued_one_waits_at_a_stop_and_each_tick_and_both_start_on_the_first_tick_after(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    f = hold_on(y, tmp_path)
    day = need(y, "example-room", *ASK)["day"]
    assert row(y, day)["state"] == "queued" and y.workers.launcher.calls == []
    assert rec.lines[-1] == words.NEED_QUEUED_HELD.format(n=1, room="example-room", ability=ASK[2])
    for _ in range(2):
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "queued" and y.workers.launcher.calls == []
    f.unlink()
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "building" and len(y.workers.launcher.calls) == 1
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    f = hold_on(y, tmp_path)
    asyncio.run(y.pipeline.stop(row(y, day), "held", "a reason"))          # the stop's own next(): held, need 2 waits
    asyncio.run(y.pipeline.tick())
    assert row(y, day, n2)["state"] == "queued" and not row(y, day, n2).get("worker")
    f.write_text(f"{int(time.time()) - 601}\nin use\n")                     # stale: the writer stopped, the hold ended
    asyncio.run(y.pipeline.tick())
    assert row(y, day, n2)["state"] == "building" and row(y, day, n2)["worker"]


def test_hold_a_failed_builders_second_start_is_queued_and_starts_on_the_first_tick_after(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]           # building before the hold: it goes on
    f = hold_on(y, tmp_path)
    end(y, row(y, day)["worker"], "no branch: the suite would not run", ok=False)
    r = row(y, day)
    assert (r["state"], int(r["fails"]), len(y.workers.launcher.calls)) == ("queued", 1, 1)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "queued" and len(y.workers.launcher.calls) == 1
    f.unlink()
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], int(r["fails"]), len(y.workers.launcher.calls)) == ("building", 1, 2)
    end(y, r["worker"], "no branch: the suite would not run", ok=False)   # its second failure counts: stuck, as ever
    assert row(y, day)["state"] == "stuck"


@pytest.mark.parametrize("red", [False, True])
def test_hold_green_checks_get_no_cold_read_and_red_ones_no_fix_until_the_first_tick_after(pipe, tmp_path, red):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "failure", "statuses": [
        *GREEN[:6], {"context": "ci/g", "state": "failure"}]} if red else {"state": "success", "statuses": GREEN})
    f = hold_on(y, tmp_path)
    for _ in range(2):
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr" and len(y.workers.launcher.calls) == 1 and int(row(y, day).get("fixes") or 0) == 0
    f.unlink()
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert r["state"] == ("fixing" if red else "reading") and role(y, r["worker"])["role"] == ("fix" if red else "read")


def test_hold_a_cold_reads_fix_first_is_owed_and_its_fix_starts_on_the_first_tick_after(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "reading"             # the read started before the hold goes on to its end
    f = hold_on(y, tmp_path)
    end(y, reader := row(y, day)["worker"], "fix first: the new tool has no test for an empty post")
    asyncio.run(y.pipeline.tick())
    r, starts = row(y, day), len(y.workers.launcher.calls)
    assert (r["state"], r["worker"], int(r.get("fixes") or 0), starts) == ("pr", "", 0, 2)          # owed on its PR, never fixing
    assert r["owed"] == [needs.findings("the new tool has no test for an empty post", str(y.ledger.worker_get(reader)["report"])), "the cold read said fix first after 0 fixes: the new tool has no test for an empty post"]
    f.unlink()
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["fixes"], len(y.workers.launcher.calls)) == ("fixing", 1, 3) and role(y, r["worker"])["role"] == "fix"
    assert "the new tool has no test for an empty post" in (Path(y.ledger.worker_get(r["worker"])["staging"]) / "BRIEF.md").read_text()
    asyncio.run(y.pipeline.tick())
    assert len(y.workers.launcher.calls) == 3            # owed once: started once


def test_hold_a_merged_need_does_not_deploy_until_the_first_tick_after(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    asyncio.run(y.pipeline.set(row(y, day), {"state": "merged", "pr": 7, "merged_at": time.time(), "merge": "c" * 40}))
    f = hold_on(y, tmp_path)
    for _ in range(2):
        asyncio.run(y.pipeline.tick())
    assert units.argv == [] and row(y, day)["state"] == "merged"
    f.unlink()
    asyncio.run(y.pipeline.tick())
    assert len(units.argv) == 1 and row(y, day)["state"] == "deploying"


def test_hold_the_hand_road_is_never_held(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    hold_on(y, tmp_path)
    day = need(y, "example-room", *ASK)["day"]
    assert row(y, day)["state"] == "queued" and y.workers.launcher.calls == []
    got = asyncio.run(y.need_build({"day": day, "n": 1}))  # yerk needs build DAY N
    assert got["ok"] and row(y, day)["state"] == "building" and len(y.workers.launcher.calls) == 1


def test_hold_its_beginning_and_its_end_are_said_once_each_across_ticks_and_a_daemon_restart(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe

    def restart() -> None:                               # a fresh pipeline on the same state folder
        fresh = pipeline.Pipeline(y)
        fresh.units, fresh.tree = units, y.pipeline.tree
        y.pipeline = fresh
    f = hold_on(y, tmp_path)
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    restart()
    for _ in range(2):
        hold_on(y, tmp_path)                             # its writer keeps it fresh
        asyncio.run(y.pipeline.tick())
    assert rec.lines.count(words.NEED_HOLD_BEGIN) == 1 and words.NEED_HOLD_END not in rec.lines
    f.unlink()
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    restart()
    asyncio.run(y.pipeline.tick())
    assert rec.lines.count(words.NEED_HOLD_BEGIN) == 1 and rec.lines.count(words.NEED_HOLD_END) == 1
    assert rec.lines.index(words.NEED_HOLD_BEGIN) < rec.lines.index(words.NEED_HOLD_END)
    y.conf["needs"]["hold"] = ""                         # no hold set: nothing said, nothing kept
    asyncio.run(y.pipeline.tick())
    assert rec.lines.count(words.NEED_HOLD_END) == 1 and not y.pipeline.held()


def test_hold_set_the_builders_and_the_fix_workers_briefs_run_their_tests_through_the_waiter_and_the_unit_sees_its_folder(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    f = hold_on(y, tmp_path, at=time.time() - 3600)      # set, and stale: nothing held, the briefs name it all the same
    cmd = needs.waiter(y.conf["needs"], REPO)
    assert f"-m yerk_ai.hold --file {f} --minutes 10 --wait 15" in cmd
    day = need(y, "example-room", *ASK)["day"]
    assert needs.waits(cmd) in staged(y, row(y, day)["worker"])
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "failure", "statuses": [
        *GREEN[:6], {"context": "ci/g", "state": "failure"}]})
    asyncio.run(y.pipeline.tick())
    assert role(y, row(y, day)["worker"])["role"] == "fix" and needs.waits(cmd) in staged(y, row(y, day)["worker"])
    from yerk_ai.daemon import Yerkd
    (tmp_path / "d").mkdir()
    d = Yerkd(EXAMPLE_PRIVATE, tmp_path / "d")           # the daemon's own launcher reads [needs] hold at each start
    mine = {"need": {"day": day, "n": 1}}
    assert d.workers.launcher.hold() == "" and d.workers.launcher.shown(mine) == []
    d.conf.setdefault("needs", {})["hold"] = str(f)
    assert d.workers.launcher.shown(mine) == [f"BindReadOnlyPaths=-{f.parent}"] and d.workers.launcher.shown({"room": "r"}) == []
    d.conf["needs"]["hold"] = str(d.state / "x.hold")    # the daemon's own reading refuses its state folder
    assert d.workers.launcher.hold() == "" and d.workers.launcher.shown(mine) == []


# D3: two clocks a head, each in time not held: REACH from the first tick that saw the head to its first status, CHECKS from
# that status to all in and final; a new head starts both
def at(y, t: float) -> None:
    y.pipeline.now = lambda: t


def test_clocks_no_status_past_checks_minutes_is_not_stuck_the_first_pending_starts_the_checks_clock_and_a_new_head_both(pipe):
    y, rec, hub, units, rooms = pipe
    day, t0 = need(y, "example-room", *ASK)["day"], time.time()
    at(y, t0)
    to_pr(y, hub, day)
    status = ("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")
    hub.routes[status] = (200, {"state": "pending", "statuses": []})          # the box has not reached the head
    for minute in (41, 200):
        at(y, t0 + minute * 60)
        asyncio.run(y.pipeline.tick())
        assert row(y, day)["state"] == "pr" and not row(y, day)["reached"]
    hub.routes[status] = (200, {"state": "pending", "statuses": [{"context": "ci/a", "state": "pending"}]})
    at(y, t0 + 201 * 60)
    asyncio.run(y.pipeline.tick())                       # its first pending status: the checks clock starts here
    assert (row(y, day)["state"], row(y, day)["reached"]) == ("pr", t0 + 201 * 60)
    at(y, t0 + 241 * 60)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr"
    at(y, t0 + 241 * 60 + 1)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["why"] == "checks never came: 0 of 7 in 40 min on aaaaaaa, still pending: ci/a"
    assert row(y, day)["state"] == "stuck"


def test_clocks_a_new_head_starts_both_again(pipe):
    y, rec, hub, units, rooms = pipe
    day, t0 = need(y, "example-room", *ASK)["day"], time.time()
    at(y, t0)
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "pending", "statuses": GREEN[:2]})
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["reached"] == t0
    hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": "b" * 40}, "merged": False, "state": "open"})
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'b' * 40}/status")] = (200, {"state": "pending", "statuses": []})
    at(y, t0 + 30 * 60)
    asyncio.run(y.pipeline.tick())                       # a fix commit: seen now, not reached
    r = row(y, day)
    assert (r["head"], r["seen"], r["reached"], r["checks"]) == ("b" * 40, t0 + 30 * 60, 0, {})
    at(y, t0 + 30 * 60 + 240 * 60)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr"


@pytest.mark.parametrize("reach", [None, 60])
def test_clocks_no_status_for_reach_minutes_is_stuck_with_the_line_that_the_checks_never_reached_the_head(pipe, reach):
    y, rec, hub, units, rooms = pipe
    if reach:
        y.conf["needs"]["reach_minutes"] = reach
    day, t0, m = need(y, "example-room", *ASK)["day"], time.time(), reach or 240
    at(y, t0)
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "pending", "statuses": []})
    at(y, t0 + m * 60)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr"
    at(y, t0 + m * 60 + 1)
    asyncio.run(y.pipeline.tick())
    why = words.NEED_REACH_NEVER.format(head="aaaaaaa", span=words.span(m * 60 + 1))
    assert (row(y, day)["state"], row(y, day)["why"]) == ("stuck", why)
    assert rec.lines[-1] == words.NEED_STUCK.format(n=1, ability=ASK[2], why=why)
    assert words.NEED_REACH_NEVER.format(head="aaaaaaa", span="4 h 0 min") == "checks never reached its head: no status on aaaaaaa in 4 h 0 min"


def held_for(y, tmp_path: Path, start: float, minutes: int) -> None:
    """A hold of `minutes` from `start`, each tick in it seeing the file its writer keeps fresh; the tick after sees it gone."""
    for m in range(0, minutes, 10):
        at(y, start + m * 60)
        hold_on(y, tmp_path)
        asyncio.run(y.pipeline.tick())
    (machine(tmp_path) / "hold").unlink()
    at(y, start + minutes * 60)
    asyncio.run(y.pipeline.tick())


@pytest.mark.parametrize("clock", ["reach", "checks"])
def test_clocks_time_held_counts_toward_neither_a_hold_in_the_middle_moves_the_stuck_later_by_its_length(pipe, tmp_path, clock):
    y, rec, hub, units, rooms = pipe
    day, t0 = need(y, "example-room", *ASK)["day"], time.time()
    at(y, t0)
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "pending", "statuses": GREEN[:2] if clock == "checks" else []})
    asyncio.run(y.pipeline.tick())
    held_for(y, tmp_path, t0 + 10 * 60, 30)
    bound = (40 if clock == "checks" else 240) * 60
    at(y, t0 + bound + 1)                                # past the bound by the wall clock, inside it by the time not held
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr"
    at(y, t0 + bound + 30 * 60)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr"
    at(y, t0 + bound + 30 * 60 + 1)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "stuck" and row(y, day)["why"].startswith(
        "checks never came: 2 of 7 in 40 min " if clock == "checks" else "checks never reached its head: no status on aaaaaaa in 4 h 0 min")
    assert rec.lines.count(words.NEED_HOLD_BEGIN) == 1 and rec.lines.count(words.NEED_HOLD_END) == 1


# D4: a need waiting on its checks keeps the queue shut, and a stuck need with final checks goes first
def stuck_on_checks(y, hub, statuses: list | None = None) -> str:
    """Need 1 at PR 7, its head's first statuses seen, then stuck on its checks 41 minutes on; the clock back to now after."""
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "pending", "statuses": GREEN[:2] if statuses is None else statuses})
    asyncio.run(y.pipeline.tick())
    y.pipeline.now = lambda: time.time() + 41 * 60
    asyncio.run(y.pipeline.tick())
    y.pipeline.now = time.time
    assert row(y, day)["state"] == "stuck" and pipeline.waiting(row(y, day))
    return day


@pytest.mark.parametrize("other", ["held", "stuck"])
def test_queue_a_need_stuck_on_its_checks_keeps_it_shut_at_a_stop_and_a_tick_and_one_held_or_stuck_otherwise_does_not(pipe, other):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    assert row(y, day, n2)["state"] == "queued" and rec.lines[-1] == words.NEED_QUEUED.format(n=2, room="her-room", ability="upload a video", behind=1)
    n3 = need(y, "her-room", "what does this voice memo say", "no audio tool", "hear a voice memo")["n"]
    assert asyncio.run(y.need_build({"day": day, "n": n2}))["ok"]         # need 2 by hand, then stopped: its stop starts none
    asyncio.run(y.pipeline.stop(row(y, day, n2), "held", "a reason"))
    asyncio.run(y.pipeline.tick())
    assert row(y, day, n3)["state"] == "queued" and not row(y, day, n3).get("worker")
    if other == "held":                                  # a person's: its stop starts the queued one
        asyncio.run(y.pipeline.stop(row(y, day), "held", "a person decides"))
    else:                                                # stuck for another reason: the tick starts it
        asyncio.run(y.pipeline.set(row(y, day), {"why": "its builder failed twice, last: it exited 1", "on": ""}))
        assert row(y, day)["state"] == "stuck" and not pipeline.waiting(row(y, day))
        asyncio.run(y.pipeline.tick())
    assert row(y, day, n3)["state"] == "building" and row(y, day, n3)["worker"]


def test_queue_a_need_stuck_because_the_checks_never_reached_it_or_stuck_so_before_the_field_keeps_it_shut_too(pipe):
    y, rec, hub, units, rooms = pipe
    day, t0 = need(y, "example-room", *ASK)["day"], time.time()
    at(y, t0)
    to_pr(y, hub, day)
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "pending", "statuses": []})
    at(y, t0 + 241 * 60)
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["on"]) == ("stuck", "reach") and pipeline.waiting(row(y, day))
    at(y, time.time())
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    assert row(y, day, n2)["state"] == "queued"
    old = {"state": "stuck", "why": "checks never came: 0 of 7 in 1 h 31 min on aaaaaaa"}      # stuck before `on` was kept
    assert pipeline.waiting(old) and not pipeline.waiting({**old, "on": ""}) and not pipeline.waiting({**old, "state": "held"})
    assert not pipeline.waiting({"state": "stuck", "why": "no pull request seen from need-x in 20 min"})
    asyncio.run(y.pipeline.stop(row(y, day), "stuck", "its builder failed twice, last: it exited 1"))   # any other stop clears it
    assert row(y, day)["on"] == "" and not pipeline.waiting(row(y, day)) and row(y, day, n2)["state"] == "building"


def test_queue_late_revives_a_stuck_need_that_is_the_only_one_in_flight(pipe):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    assert [(r["day"], r["n"]) for r in y.pipeline.flight(starting=True)] == [(day, 1)] and y.pipeline.flight() == []
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr" and rec.lines[-1] == words.NEED_LATE.format(n=1, pr=7)


@pytest.mark.parametrize("where", ["stop", "tick"])
def test_queue_a_stuck_need_with_final_checks_is_taken_up_before_a_queued_need_at_a_stop_and_in_a_tick(pipe, where):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    n3 = need(y, "her-room", "what does this voice memo say", "no audio tool", "hear a voice memo")["n"]
    assert asyncio.run(y.need_build({"day": day, "n": n2}))["ok"]         # need 2 in flight by hand
    hub.routes[("GET", f"/repos/{SLUG}/commits/{'a' * 40}/status")] = (200, {"state": "success", "statuses": GREEN})
    if where == "stop":
        asyncio.run(y.pipeline.stop(row(y, day, n2), "held", "a reason"))
    else:                                                # need 2 stopped inside the tick, after need 1's row was passed
        asyncio.run(y.pipeline.set(row(y, day, n2), {"state": "pr", "pr": 8, "head": "e" * 40, "fixes": 2, "fix_cap": 2}))
        hub.routes[("GET", f"/repos/{SLUG}/pulls/8")] = (200, {"head": {"sha": "e" * 40}, "merged": False, "state": "open"})
        hub.routes[("GET", f"/repos/{SLUG}/commits/{'e' * 40}/status")] = (200, {"state": "failure", "statuses": [
            *GREEN[:6], {"context": "ci/g", "state": "failure"}]})
        asyncio.run(y.pipeline.tick())
        assert row(y, day, n2)["state"] == "held"
    assert row(y, day)["state"] == "pr" and rec.lines[-1] == words.NEED_LATE.format(n=1, pr=7)
    assert row(y, day, n3)["state"] == "queued" and not row(y, day, n3).get("worker")


# D5: a need taken up again whose head does not hold origin/main gets main folded in before its cold read
@pytest.mark.parametrize("moved, spent", [(True, False), (False, False), (True, True)])
def test_fold_a_revived_head_without_main_gets_the_fold_worker_first_and_one_with_main_goes_to_its_cold_read(pipe, tmp_path, moved, spent):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    tree = daemon_tree(y, tmp_path)
    sha = commit(tree, tmp_path / "builder-wt", f"need-{day}-1", {"yerk_ai/new_tool.py": "x = 1\n"})
    to_pr(y, hub, day, sha)
    status = ("GET", f"/repos/{SLUG}/commits/{sha}/status")
    hub.routes[status] = (200, {"state": "pending", "statuses": GREEN[:2]})
    asyncio.run(y.pipeline.tick())
    y.pipeline.now = lambda: time.time() + 41 * 60
    asyncio.run(y.pipeline.tick())
    y.pipeline.now = time.time
    assert row(y, day)["state"] == "stuck"
    if moved:                                            # another need merged while it waited: main moved on
        (tree / "CHANGELOG.md").write_text("another need\n")
        git(tree, "add", ".")
        git(tree, *ID, "commit", "-q", "-m", "another need")
        git(tree, "update-ref", "refs/remotes/origin/main", "main")
    if spent:
        asyncio.run(y.pipeline.set(row(y, day), {"fixes": 2}))
    hub.routes[status] = (200, {"state": "success", "statuses": GREEN})
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    if spent:
        assert (r["state"], r["why"]) == ("held", words.NEED_FOLD_HELD) == ("held", "its head does not hold origin/main, and its fixes are spent")
    elif moved:
        assert (r["state"], r["fixes"]) == ("fixing", 1) and role(y, r["worker"])["role"] == "fix"
        assert words.NEED_FOLD in staged(y, r["worker"]) and rec.lines[-2] == words.NEED_LATE.format(n=1, pr=7)
        assert rec.lines[-1].startswith(words.NEED_FIXING.format(n=1, pr=7, k=1, cap=2, why="")[:-1])
    else:
        assert r["state"] == "pr" and not r.get("fixes") and rec.lines[-1] == words.NEED_LATE.format(n=1, pr=7)
        asyncio.run(y.pipeline.tick())
        assert row(y, day)["state"] == "reading" and role(y, row(y, day)["worker"])["role"] == "read"


# fix round 1: a [needs] hold path that cannot be safe holds nothing, binds nothing and prints no waiter, said once
REFUSED = ["the state folder", "the state's workers", "a room's folder", "the private secrets", "a hidden path elsewhere",
           "under /tmp", "a space", "a quote", "relative"]       # a folder holding more than the hold still holds: fix round 3


@pytest.mark.parametrize("where", REFUSED)
def test_hold_a_refused_path_holds_nothing_binds_nothing_prints_no_waiter_and_is_said_once_across_ticks_and_a_restart(pipe, tmp_path, where, monkeypatch):
    y, rec, hub, units, rooms = pipe
    own, apart = "one of the daemon's own", tmp_path.with_name(f"{tmp_path.name}-apart")   # beside the state folder, not in it
    if where == "a hidden path elsewhere":               # one outside the state and private folders: refused by the pipeline itself
        y.hidden = (*y.hidden, apart)
    if where == "under /tmp":
        monkeypatch.setattr(hold, "OWN_TMP", HOST_TMP)
    path, why = {"the state folder": (y.state / "x.hold", f"its folder {cut(y.state)} is {own}"),
                 "the state's workers": (y.state / "workers" / "x.hold", f"its folder {cut(y.state / 'workers')} is inside {own}"),
                 "a room's folder": (y.state / "rooms" / "example-room" / "x.hold", f"its folder {cut(y.state / 'rooms' / 'example-room')} is inside {own}"),
                 "the private secrets": (y.private / "secrets" / "x.hold", f"its folder {cut(y.private / 'secrets')} is one no worker sees"),
                 "a hidden path elsewhere": (apart / "in" / "x.hold", f"its folder {cut(apart / 'in')} is inside one no worker sees"),
                 "under /tmp": (Path("/tmp/yerk-hold-never-made/hold"), "its folder /tmp/yerk-hold-never-made is in /tmp, and the daemon has a /tmp of its own (PrivateTmp)"),
                 "a space": (tmp_path / "ma chine" / "hold", "it holds a space, a quote, a backslash, a colon or a comma"),
                 "a quote": (tmp_path / "it's" / "hold", "it holds a space, a quote, a backslash, a colon or a comma"),
                 "relative": (Path("machine/hold"), "it is not an absolute path")}[where]
    if path.is_absolute() and where not in ("under /tmp", "the private secrets"):   # a fresh hold there: were it read, every start would wait
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{int(y.pipeline.now())}\nin use\n")
    y.conf["needs"]["hold"] = str(path)
    line = words.NEED_HOLD_REFUSED.format(path=str(path), why=why)
    if len(line) > jobs.ALERT_MAX:                       # a long temporary folder: the path cut to fit, the why whole
        line = words.NEED_HOLD_REFUSED.format(path=words.line(str(path), jobs.ALERT_MAX - len(words.NEED_HOLD_REFUSED.format(path="", why=why))), why=why)
    assert line.startswith(f"{words.NOT_DONE} [needs] hold ") and line.endswith(f" is not used, so nothing waits on it and no worker sees it: {why}")
    assert len(line) <= jobs.ALERT_MAX and pipeline.refusal(str(path), why) == line
    assert y.pipeline.hold() == "" and not y.pipeline.held() and y.pipeline.waiter() == ""
    day = need(y, "example-room", *ASK)["day"]
    assert row(y, day)["state"] == "building" and len(y.workers.launcher.calls) == 1
    assert "yerk_ai.hold" not in staged(y, row(y, day)["worker"])
    folder = Path(y.ledger.worker_get(row(y, day)["worker"])["staging"])
    for home in ("open", "needs"):                       # the unit as with no hold set at all
        env = {"YERK_TOKEN_FILE": str(tmp_path / "token")}
        assert (workers.Systemd(y.state, y.hidden, workers.MEMORY_MAX, home, list, y.pipeline.hold).sandbox(folder, env)
                == workers.Systemd(y.state, y.hidden, workers.MEMORY_MAX, home, list).sandbox(folder, env))
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    fresh = pipeline.Pipeline(y)                         # a daemon restart: a fresh pipeline on the same state
    fresh.units, fresh.tree = units, y.pipeline.tree
    y.pipeline = fresh
    for _ in range(2):
        asyncio.run(y.pipeline.tick())
    assert rec.lines.count(line) == 1 and words.NEED_HOLD_BEGIN not in rec.lines
    y.conf["needs"]["hold"] = ""                         # unset, then refused again: said again, once
    asyncio.run(y.pipeline.tick())
    y.conf["needs"]["hold"] = str(path)
    for _ in range(2):
        asyncio.run(y.pipeline.tick())
    assert rec.lines.count(line) == 2


def test_hold_a_refusals_line_keeps_its_why_whole_at_its_widest_and_fits_a_rooms_line():
    head, tail = f"{words.NOT_DONE} [needs] hold ", " is not used, so nothing waits on it and no worker sees it: "
    raw, why = "a/" * 200 + "hold", "it is not an absolute path"
    line = pipeline.refusal(raw, why)
    assert line == head + raw[:jobs.ALERT_MAX - len(head + tail + why) - 3] + "..." + tail + why and len(line) == jobs.ALERT_MAX
    long = "/" + "b" * 400                               # the widest why: two paths, each cut to hold.NAMED
    wide = f"its folder {words.line(long, hold.NAMED)} holds {words.line('c' * 400, hold.NAMED)}, which no worker sees"
    assert wide == f"its folder /{'b' * 46}... holds {'c' * 47}..., which no worker sees"
    line = pipeline.refusal(long + "/x.hold", wide)
    assert line == head + long[:jobs.ALERT_MAX - len(head + tail + wide) - 3] + "..." + tail + wide and len(line) == jobs.ALERT_MAX
    assert pipeline.refusal("/m/hold", why) == head + "/m/hold" + tail + why      # short: whole
    marks = "/" + "a\u0301" * 150                        # 150 columns in 301 characters: cut to the room's characters too
    line = pipeline.refusal(marks, why)
    assert line == head + marks[:jobs.ALERT_MAX - len(head + tail + why) - 3] + "..." + tail + why and len(line) == jobs.ALERT_MAX


def test_hold_a_usable_path_still_holds_and_reaches_the_builders_brief_and_a_needs_unit(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    f = hold_on(y, tmp_path)
    assert y.pipeline.hold() == str(f) and y.pipeline.held() and y.pipeline.waiter() == needs.waiter(y.conf["needs"], REPO) != ""
    asyncio.run(y.pipeline.tick())
    assert not [x for x in rec.lines if "is not used" in x]
    f.unlink()
    day = need(y, "example-room", *ASK)["day"]
    assert y.pipeline.waiter() in staged(y, row(y, day)["worker"])
    folder = Path(y.ledger.worker_get(row(y, day)["worker"])["staging"])
    unit = workers.Systemd(y.state, y.hidden, workers.MEMORY_MAX, "needs", list, y.pipeline.hold)
    assert f"BindReadOnlyPaths=-{f.parent}" in unit.sandbox(folder, {"YERK_TOKEN_FILE": str(tmp_path / "token")})


# fix round 1: the hold's record (KEPT) lost or unreadable never moves a clock; `turn` never raises
def statuses(hub, given: list, sha: str = "a" * 40) -> None:
    hub.routes[("GET", f"/repos/{SLUG}/commits/{sha}/status")] = (200, {"state": "pending", "statuses": given})


@pytest.mark.parametrize("how", ["kept", "unlink", "garbled", "a list", "a wrong type", "a wrong held", "a folder"])
def test_hold_a_lost_or_unreadable_record_makes_no_need_stuck_and_its_clocks_start_again_once_one_is_read(pipe, how):
    y, rec, hub, units, rooms = pipe
    kept = y.state / pipeline.KEPT
    kept.write_text(json.dumps({"held": False, "since": 0, "total": 5 * 3600, "epoch": "e1"}))     # five hours held before
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, [])
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr" and row(y, day)["epoch"] == "e1"
    if how == "unlink":
        kept.unlink()
    elif how in ("garbled", "a list", "a wrong type", "a wrong held"):
        kept.write_text({"garbled": "{", "a list": "[]", "a wrong type": json.dumps({"held": False, "since": "x", "total": 1}),
                         "a wrong held": json.dumps({"held": "no", "since": 0, "total": 1, "epoch": "e1"})}[how])
    elif how == "a folder":
        kept.unlink()
        kept.mkdir()
    for _ in range(2):
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr" and not [x for x in rec.lines if "stuck" in x]
    gone = how != "kept"                                 # a folder: the record kept in memory, written anew there
    assert (row(y, day)["epoch"] != "e1") == gone
    assert (json.loads(kept.read_text())["total"] == 0) == gone if how != "a folder" else (kept.is_dir() and y.pipeline.kept()["total"] == 0)
    y.pipeline.now = lambda: time.time() + 239 * 60      # its clock counts again, from the tick that read a record
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr"
    y.pipeline.now = lambda: time.time() + 241 * 60
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert r["state"] == "stuck" and r["on"] == "reach" and r["why"].startswith("checks never reached its head: no status on aaaaaaa in 4 h ")
    assert words.NEED_HOLD_BEGIN not in rec.lines and words.NEED_HOLD_END not in rec.lines
    assert [x for x in rec.lines if "record of the hold" in x] == {
        "kept": [], "unlink": [], "a folder": [words.NEED_HOLD_UNKEPT.format(name=pipeline.KEPT, why="Is a directory")]}.get(
        how, [words.NEED_HOLD_UNREAD.format(name=pipeline.KEPT)])


def test_hold_a_folder_at_the_records_path_while_held_turn_does_not_raise_is_told_once_starts_nothing_and_the_ticks_go_on(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    (y.state / pipeline.KEPT).mkdir()
    f = hold_on(y, tmp_path)
    assert asyncio.run(y.pipeline.turn()) is True
    day = need(y, "example-room", *ASK)["day"]
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "queued" and y.workers.launcher.calls == [] and words.NEED_HOLD_BEGIN not in rec.lines
    f.unlink()
    assert asyncio.run(y.pipeline.turn()) is False
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "building" and len(y.workers.launcher.calls) == 1
    assert words.NEED_HOLD_BEGIN not in rec.lines and words.NEED_HOLD_END not in rec.lines
    assert [x for x in rec.lines if "record of the hold" in x] == [words.NEED_HOLD_UNKEPT.format(name=pipeline.KEPT, why="Is a directory")]


def test_hold_a_record_lost_while_held_says_no_second_beginning_and_the_end_once(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, [])
    f = hold_on(y, tmp_path)
    asyncio.run(y.pipeline.tick())
    assert rec.lines.count(words.NEED_HOLD_BEGIN) == 1
    (y.state / pipeline.KEPT).unlink()
    for _ in range(2):
        hold_on(y, tmp_path)
        asyncio.run(y.pipeline.tick())
    assert rec.lines.count(words.NEED_HOLD_BEGIN) == 1 and row(y, day)["state"] == "pr"
    f.unlink()
    for _ in range(2):
        asyncio.run(y.pipeline.tick())
    assert rec.lines.count(words.NEED_HOLD_BEGIN) == 1 and rec.lines.count(words.NEED_HOLD_END) == 1


def test_hold_a_fresh_install_with_no_record_counts_a_held_total_of_zero_and_says_a_hold_that_begins(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    assert not (y.state / pipeline.KEPT).exists()
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, [])
    assert json.loads((y.state / pipeline.KEPT).read_text())["total"] == 0 and row(y, day)["epoch"]
    y.pipeline.now = lambda: time.time() + 241 * 60
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "stuck" and row(y, day)["on"] == "reach"
    y.pipeline.now = time.time
    hold_on(y, tmp_path)
    asyncio.run(y.pipeline.tick())
    assert rec.lines.count(words.NEED_HOLD_BEGIN) == 1


# fix round 1: an owed step (a cold read's fix first while held, a fold late decides on) is PR again with `owed`, in one write
def test_fold_a_hold_that_begins_while_late_reads_the_checks_keeps_the_fold_owed_and_starts_it_after_never_the_cold_read(pipe, tmp_path, monkeypatch):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    monkeypatch.setattr(y.pipeline, "behind", lambda r: True)          # main moved while it waited
    statuses(hub, GREEN)

    def api(method, path, tok, body=None):                            # the machine is held while the checks are read
        if path.endswith("/status") and row(y, day)["state"] == "stuck":
            hold_on(y, tmp_path)
        return hub(method, path, tok, body)
    monkeypatch.setattr(github, "api", api)
    starts = len(y.workers.launcher.calls)
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["worker"], r["owed"], len(y.workers.launcher.calls)) == ("pr", "", [words.NEED_FOLD, words.NEED_FOLD_HELD], starts)
    for _ in range(2):                                   # held: neither the fold nor a cold read starts
        hold_on(y, tmp_path)
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr" and len(y.workers.launcher.calls) == starts
    (machine(tmp_path) / "hold").unlink()
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["fixes"], r["owed"], role(y, r["worker"])["role"]) == ("fixing", 1, [], "fix") and words.NEED_FOLD in staged(y, r["worker"])
    asyncio.run(y.pipeline.tick())
    assert len(y.workers.launcher.calls) == starts + 1   # owed once: started once


def test_fold_a_raise_inside_fix_leaves_the_fold_owed_and_the_next_tick_starts_it(pipe, monkeypatch):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    monkeypatch.setattr(y.pipeline, "behind", lambda r: True)
    statuses(hub, GREEN)
    calls = {"n": 0}

    def plugins(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("a plug-in's repository could not be read")
        return {}
    monkeypatch.setattr(needs, "plugins", plugins)
    starts = len(y.workers.launcher.calls)
    asyncio.run(y.pipeline.tick())                       # the tick catches it: the fold stays owed on its PR
    r = row(y, day)
    assert (r["state"], r["worker"], r["owed"], len(y.workers.launcher.calls)) == ("pr", "", [words.NEED_FOLD, words.NEED_FOLD_HELD], starts)
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["fixes"], role(y, r["worker"])["role"]) == ("fixing", 1, "fix") and words.NEED_FOLD in staged(y, r["worker"])
    assert len(y.workers.launcher.calls) == starts + 1


def test_hold_an_owed_fix_starts_once_after_a_daemon_restart_and_its_row_never_reads_as_fixing(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, GREEN)
    asyncio.run(y.pipeline.tick())
    f = hold_on(y, tmp_path)
    end(y, row(y, day)["worker"], "fix first: the new tool has no test for an empty post")
    r = row(y, day)
    assert (r["state"], r["worker"], bool(r["owed"])) == ("pr", "", True) and r["state"] in needs.FLIGHT
    fresh = pipeline.Pipeline(y)                         # a daemon restart: a fresh pipeline on the same state
    fresh.units, fresh.tree = units, y.pipeline.tree
    y.pipeline = fresh
    y.pipeline.begin()
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr" and row(y, day)["owed"]
    f.unlink()
    n = len(y.workers.launcher.calls)
    for _ in range(2):
        asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["fixes"], r["owed"], len(y.workers.launcher.calls) - n) == ("fixing", 1, [], 1)


def test_fold_with_the_fixes_spent_the_owed_fold_is_cleared_by_the_hold_for_a_person(pipe, monkeypatch):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    needs.update(y.memory, y.state, day, 1, {"fixes": 2})
    monkeypatch.setattr(y.pipeline, "behind", lambda r: True)
    statuses(hub, GREEN)
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["why"], r.get("owed") or []) == ("held", words.NEED_FOLD_HELD, [])


def test_fold_a_fix_whose_start_is_under_way_is_not_started_again_by_a_tick_or_a_second_call(pipe, monkeypatch):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    needs.update(y.memory, y.state, day, 1, {"state": "pr", "owed": [words.NEED_FOLD, words.NEED_FOLD_HELD]})
    statuses(hub, GREEN)
    starts = len(y.workers.launcher.calls)
    y.pipeline.fixing.add((day, 1))                     # late's own start of it, awaiting
    asyncio.run(y.pipeline.fix(row(y, day), words.NEED_FOLD, words.NEED_FOLD_HELD))
    asyncio.run(y.pipeline.tick())
    assert len(y.workers.launcher.calls) == starts and row(y, day)["state"] == "pr" and row(y, day)["owed"]
    y.pipeline.fixing.clear()
    asyncio.run(y.pipeline.tick())
    assert len(y.workers.launcher.calls) == starts + 1 and row(y, day)["state"] == "fixing" and not y.pipeline.fixing


# fix round 1: the hold's reader never raises; a first line of thousands of digits holds nothing and stops nothing
def test_hold_a_first_line_of_thousands_of_digits_holds_nothing_and_the_filing_and_the_ticks_go_on(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    f = hold_on(y, tmp_path)
    f.write_text("1" * 5000 + "\nin use\n")
    assert y.pipeline.held() is False and asyncio.run(y.pipeline.turn()) is False
    day = need(y, "example-room", *ASK)["day"]
    assert row(y, day)["state"] == "building" and len(y.workers.launcher.calls) == 1
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    asyncio.run(y.pipeline.stop(row(y, day), "held", "a reason"))
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day, n2)["state"]) == ("held", "building") and words.NEED_HOLD_BEGIN not in rec.lines
    p = subprocess.run([sys.executable, "-m", "yerk_ai.hold", "--file", str(f), "--wait", "0", "--", sys.executable, "-c", "raise SystemExit(4)"],
                       capture_output=True, text=True, timeout=60)
    assert (p.returncode, p.stderr) == (4, "")          # the waiter runs the command: no traceback, no 75


# fix round 1: a need waiting on its checks keeps the queue shut for at most [needs] reach_minutes, not held, after its stuck
def test_queue_a_need_waiting_on_checks_that_never_all_come_lets_the_queue_go_past_reach_minutes_once_said_and_late_still_takes_it(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub, [dict(s) for s in GREEN[:5]])      # five final and green of [needs] contexts 7
    at = row(y, day)["stuck_at"]
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    assert row(y, day, n2)["state"] == "queued"
    base = time.time()
    f = hold_on(y, tmp_path, base + 100 * 60)            # held from minute 100 to 400: not counted toward the bound
    for m in (100, 200, 300, 400):
        y.pipeline.now = lambda m=m: base + m * 60
        hold_on(y, tmp_path, base + m * 60)
        asyncio.run(y.pipeline.tick())
    f.unlink()
    for m in (420, 600):                                 # not held since its stuck: 59 min before the hold, 180 after, 239
        y.pipeline.now = lambda m=m: base + m * 60
        asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day)["on"], row(y, day, n2)["state"]) == ("stuck", "checks", "queued") and row(y, day)["stuck_at"] == at
    let = [x for x in rec.lines if "no longer keeps the queue shut" in x]
    assert let == []
    for m in (602, 700):                                 # 241 min: past [needs] reach_minutes
        y.pipeline.now = lambda m=m: base + m * 60
        asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["on"], row(y, day, n2)["state"]) == ("stuck", "", "building")
    let = [x for x in rec.lines if "no longer keeps the queue shut" in x]
    assert len(let) == 1 and let[0] == words.NEED_LET_GO.format(n=1, span=let[0].split("all in ")[1].split(" after")[0], why=r["why"])
    assert let[0].startswith(f"{words.WORKING} need 1 no longer keeps the queue shut: its checks are still not all in 4 h ")
    assert let[0].endswith(" after it was stuck, so the next need may start; it goes on by itself once they come\n" + r["why"])
    y.pipeline.now = time.time
    statuses(hub, GREEN)                                 # its checks come: late takes it up once need 2 is out of flight
    asyncio.run(y.pipeline.stop(row(y, day, n2), "held", "a reason"))
    assert row(y, day)["state"] in ("pr", "reading")


def test_queue_a_need_stuck_on_its_checks_before_the_bound_counts_from_the_first_tick_that_sees_it(pipe):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    needs.update(y.memory, y.state, day, 1, {"stuck_at": None})          # as a row stuck before the bound
    rows = needs.load(y.state)
    for r in rows:
        r.pop("stuck_at", None)
    (y.state / needs.STORE).write_text(json.dumps(rows))
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    base = time.time()
    y.pipeline.now = lambda: base + 10 * 60
    asyncio.run(y.pipeline.tick())
    assert "stuck_at" in row(y, day) and row(y, day, n2)["state"] == "queued"
    y.pipeline.now = lambda: base + 249 * 60
    asyncio.run(y.pipeline.tick())
    assert row(y, day, n2)["state"] == "queued"
    y.pipeline.now = lambda: base + 251 * 60
    asyncio.run(y.pipeline.tick())
    assert row(y, day, n2)["state"] == "building" and row(y, day)["on"] == ""


# fix round 1: the two live breaks of the cold read get their tests, and the words say what is true
def test_revive_with_auto_off_a_stuck_need_whose_checks_came_is_still_taken_up(pipe):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    y.conf["needs"]["auto"] = False
    statuses(hub, GREEN)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] in ("pr", "reading") and words.NEED_LATE.format(n=1, pr=7) in rec.lines


def test_checks_a_row_from_before_the_two_clocks_with_statuses_keeps_its_since(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    rows = needs.load(y.state)
    base = time.time()
    for r in rows:                                       # as the daemon before this build left it: since, and statuses seen
        if r["n"] == 1:
            for x in ("seen", "reached", "epoch", "clocked"):
                r.pop(x, None)
            r.update({"since": base - 39 * 60, "checks": {"ci/a": ["pending", ""]}})
    (y.state / needs.STORE).write_text(json.dumps(rows))
    statuses(hub, [{"context": "ci/a", "state": "pending"}])
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr" and row(y, day)["seen"] == row(y, day)["reached"] == base - 39 * 60
    y.pipeline.now = lambda: base + 2 * 60               # 41 min after its since: stuck on its checks, counted from the since
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "stuck" and row(y, day)["why"].startswith("checks never came: 0 of 7 in 41 min on aaaaaaa")


def test_the_list_says_an_owed_fix_as_owed_and_a_fixing_one_with_the_cap_its_fix_started_with(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["fix_cap"] = 5
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, GREEN)
    asyncio.run(y.pipeline.tick())
    f = hold_on(y, tmp_path)
    end(y, row(y, day)["worker"], "fix first: the new tool has no test for an empty post")
    assert needs.said(row(y, day)) == "PR 7, checks 7 of 7 passed, a fix owed: it starts on the first tick the machine is not held"
    f.unlink()
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert needs.said(r) == f"fixing PR 7, fix 1 of 5, {r['worker']}"
    assert needs.said({**r, "fix_cap": None}) == f"fixing PR 7, fix 1, {r['worker']}"


def test_fold_with_the_fixes_spent_no_goes_on_line_comes_before_the_held_line(pipe, monkeypatch):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    needs.update(y.memory, y.state, day, 1, {"fixes": 2})
    monkeypatch.setattr(y.pipeline, "behind", lambda r: True)
    statuses(hub, GREEN)
    asyncio.run(y.pipeline.tick())
    assert words.NEED_LATE.format(n=1, pr=7) not in rec.lines
    assert rec.lines[-1] == words.NEED_HELD.format(n=1, ability=ASK[2], why=words.NEED_FOLD_HELD)


# fix round 2: the let-go line is true (G6), the clocks belong to a head (G4), a cold read waits on the hold (G11), and the
# live breaks of fix round 1 (R1, R2, R6, R7; R11 is the refused-path test's "a hidden path elsewhere")
def letgo(rec) -> list[str]:
    return [x for x in rec.lines if "no longer keeps the queue shut" in x]


def test_queue_a_need_whose_checks_all_come_in_the_tick_it_would_be_let_go_is_taken_up_by_late_and_never_let_go(pipe):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    statuses(hub, GREEN)                                 # all seven in and green, the tick its bound passes
    y.pipeline.now = lambda: time.time() + (41 + 245) * 60
    n = len(rec.lines)
    asyncio.run(y.pipeline.tick())
    assert rec.lines[n:] == [words.NEED_LATE.format(n=1, pr=7)] and row(y, day)["state"] == "pr" and letgo(rec) == []


def test_queue_a_let_go_line_names_the_need_that_still_keeps_the_queue_shut_and_that_ones_own_says_it_opens(pipe):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    s1 = float(row(y, day)["stuck_at"])
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    needs.update(y.memory, y.state, day, n2, {"state": "stuck", "on": "checks", "pr": 8, "head": "c" * 40, "worker": "",
                                              "why": "checks never came: 2 of 7 in 41 min on ccccccc",
                                              "stuck_at": s1 + 120 * 60, "epoch": row(y, day)["epoch"]})
    n3 = need(y, "example-room", "make a gif", "no gif tool", "make gifs")["n"]
    base = time.time()
    y.pipeline.now = lambda: base + (41 + 245) * 60      # past need 1's bound, not need 2's
    asyncio.run(y.pipeline.tick())
    r1, let = row(y, day), letgo(rec)
    assert (r1["on"], row(y, day, n2)["on"], row(y, day, n3)["state"]) == ("", "checks", "queued") and len(let) == 1
    span = let[0].split("all in ")[1].split(" after")[0]
    assert let[0] == words.NEED_LET_GO_BEHIND.format(n=1, span=span, other=n2, why=r1["why"])
    assert let[0] == (f"{words.WORKING} need 1 no longer keeps the queue shut: its checks are still not all in {span} after it was stuck, "
                      f"but need {n2} still keeps it shut, so nothing starts yet; it goes on by itself once they come\n{r1['why']}")
    y.pipeline.now = lambda: base + (41 + 245 + 125) * 60     # past need 2's: its own line says the queue opens
    asyncio.run(y.pipeline.tick())
    let = letgo(rec)
    assert len(let) == 2 and let[1].startswith(f"{words.WORKING} need {n2} no longer keeps the queue shut")
    assert let[1].endswith(" after it was stuck, so the next need may start; it goes on by itself once they come\n"
                           "checks never came: 2 of 7 in 41 min on ccccccc") and row(y, day, n3)["state"] == "building"


def test_clocks_a_head_moved_by_a_daemon_that_keeps_no_clocks_starts_both_again(pipe):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    assert row(y, day)["clocked"] == "a" * 40
    statuses(hub, GREEN[:2])
    asyncio.run(y.pipeline.tick())
    base = time.time()
    y.pipeline.now = lambda: base + 30 * 60
    asyncio.run(y.pipeline.tick())
    b = "b" * 40                                         # rolled back: main's own checked moves the head (head, since, checks only)
    needs.update(y.memory, y.state, day, 1, {"head": b, "since": base + 60 * 60, "checks": {}})
    hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": b}, "merged": False, "state": "open"})
    statuses(hub, GREEN[:1], sha=b)
    n = len(rec.lines)
    y.pipeline.now = lambda: base + 61 * 60              # forward again, a minute after main saw head b
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["clocked"], r["seen"], rec.lines[n:]) == ("pr", b, r["seen"], []) and r["seen"] >= base + 61 * 60 - 5
    y.pipeline.now = lambda: base + (61 + 39) * 60       # 39 min on head b's own clocks: still not stuck
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "pr"
    y.pipeline.now = lambda: base + (61 + 42) * 60       # past checks_minutes on head b's own clocks: stuck
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "stuck" and row(y, day)["why"].startswith("checks never came: 1 of 7 in 4")


@pytest.mark.parametrize("hold", ["set", "none", "refused"])
def test_hold_a_cold_reads_brief_runs_its_tests_through_the_waiter_and_none_with_no_hold_or_a_refused_one(pipe, tmp_path, hold):
    y, rec, hub, units, rooms = pipe
    if hold == "set":
        hold_on(y, tmp_path, at=time.time() - 3600)      # set, and stale: nothing held, the brief names it all the same
    elif hold == "refused":
        y.conf["needs"]["hold"] = str(y.state / "x.hold")
    cmd = needs.waiter(y.conf["needs"], REPO)
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, GREEN)
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert r["state"] == "reading" and role(y, r["worker"])["role"] == "read"
    text = staged(y, r["worker"])
    if hold == "set":
        assert cmd and f"\n{needs.waits(cmd)}\nYour REPORT.md's first line is exactly one of `merge`" in text
    else:
        assert cmd == "" and "yerk_ai.hold" not in text and "\n\nYour REPORT.md's first line is exactly one of `merge`" in text


def test_hold_a_refused_path_changed_to_another_refused_path_with_the_same_why_is_said_again_once_each(pipe):
    y, rec, hub, units, rooms = pipe
    said = []
    for p in ("machine/hold", "other/hold", "other/hold", "restart", "other/hold", "~/x.hold", "machine/hold"):
        if p == "restart":                               # a daemon restart: a fresh pipeline on the same state
            old = y.pipeline
            y.pipeline = pipeline.Pipeline(y)
            y.pipeline.units, y.pipeline.tree = old.units, old.tree
            continue
        y.conf["needs"]["hold"] = p
        n = len(rec.lines)
        asyncio.run(y.pipeline.tick())
        said.append(rec.lines[n:])
    why = "it is not an absolute path"                   # the same why each time: the path is what changed
    assert said == [[pipeline.refusal("machine/hold", why)], [pipeline.refusal("other/hold", why)], [], [],
                    [pipeline.refusal("~/x.hold", why)], [pipeline.refusal("machine/hold", why)]]


def test_queue_a_record_written_anew_restarts_a_waiting_needs_count_so_held_time_before_never_lets_it_go_at_once(pipe):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    kept = json.loads((y.state / pipeline.KEPT).read_text())
    now = time.time()                                    # five hours held before, and stuck a minute ago in that record's time
    (y.state / pipeline.KEPT).write_text(json.dumps({**kept, "total": 5 * 3600.0}))
    needs.update(y.memory, y.state, day, 1, {"stuck_at": now - 5 * 3600 - 60})
    (y.state / pipeline.KEPT).unlink()                   # lost: written anew, its total 0 and another epoch
    asyncio.run(y.pipeline.tick())
    r, k = row(y, day), json.loads((y.state / pipeline.KEPT).read_text())
    assert (r["state"], r["on"], r["epoch"], k["total"], letgo(rec)) == ("stuck", "checks", k["epoch"], 0.0, [])
    assert k["epoch"] != kept["epoch"] and r["stuck_at"] >= now - 5
    y.pipeline.now = lambda: now + 241 * 60              # its bound, counted from the new record
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["on"] == "" and len(letgo(rec)) == 1


@pytest.mark.parametrize("total", ["Infinity", "-Infinity", "NaN"])
def test_clocks_a_record_whose_total_is_no_finite_number_counts_nothing_and_is_written_anew(pipe, total):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, [])                                    # no status: the reach clock runs
    kept = json.loads((y.state / pipeline.KEPT).read_text())
    (y.state / pipeline.KEPT).write_text(json.dumps({**kept, "total": 0.5}).replace('"total": 0.5', f'"total": {total}'))
    assert json.loads((y.state / pipeline.KEPT).read_text())["total"] != 0 and y.pipeline.kept() is None
    asyncio.run(y.pipeline.tick())                       # unreadable: written anew, the row's clocks start again on it
    assert y.pipeline.kept()["total"] == 0.0 and row(y, day)["state"] == "pr"
    base = time.time()
    y.pipeline.now = lambda: base + 241 * 60             # past [needs] reach_minutes on the new record: stuck
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "stuck" and row(y, day)["why"].startswith("checks never reached its head: no status on aaaaaaa in 4 h")


@pytest.mark.parametrize("cap, made", [(1, 0), (1, 1), (3, 2), (3, 3)])
def test_fold_late_says_its_line_while_the_cap_leaves_a_fix_and_once_spent_only_the_held_line(pipe, tmp_path, cap, made):
    y, rec, hub, units, rooms = pipe
    y.conf["needs"]["fix_cap"] = cap
    day = need(y, "example-room", *ASK)["day"]
    tree = daemon_tree(y, tmp_path)
    sha = commit(tree, tmp_path / "builder-wt", f"need-{day}-1", {"yerk_ai/new_tool.py": "x = 1\n"})
    to_pr(y, hub, day, sha)
    status = ("GET", f"/repos/{SLUG}/commits/{sha}/status")
    hub.routes[status] = (200, {"state": "pending", "statuses": GREEN[:2]})
    asyncio.run(y.pipeline.tick())
    y.pipeline.now = lambda: time.time() + 41 * 60
    asyncio.run(y.pipeline.tick())
    y.pipeline.now = time.time
    assert row(y, day)["state"] == "stuck"
    (tree / "CHANGELOG.md").write_text("another need\n")    # main moved while it waited: a fold is owed
    git(tree, "add", ".")
    git(tree, *ID, "commit", "-q", "-m", "another need")
    git(tree, "update-ref", "refs/remotes/origin/main", "main")
    asyncio.run(y.pipeline.set(row(y, day), {"fixes": made}))
    hub.routes[status] = (200, {"state": "success", "statuses": GREEN})
    n = len(rec.lines)
    asyncio.run(y.pipeline.tick())
    r, late = row(y, day), words.NEED_LATE.format(n=1, pr=7)
    if made < cap:
        assert (r["state"], r["fixes"], rec.lines[n]) == ("fixing", made + 1, late)
        assert rec.lines[n + 1].startswith(words.NEED_FIXING.format(n=1, pr=7, k=made + 1, cap=cap, why="")[:-1])
    else:
        assert (r["state"], r["why"]) == ("held", words.NEED_FOLD_HELD) and late not in rec.lines[n:]


# fix round 2: a record that cannot be written or read (G3, G5, G8): kept in memory, told once
def told(rec) -> list[str]:
    return [x for x in rec.lines if "record of the hold" in x]


def test_hold_a_record_that_cannot_be_written_while_held_keeps_the_clocks_still_and_is_told_once(pipe, tmp_path, monkeypatch):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, [])                                    # no status: the reach clock runs
    asyncio.run(y.pipeline.tick())
    real = pipeline.write_private

    def full(p, text, *a, **k):
        if Path(p).name == pipeline.KEPT:
            raise OSError(28, "No space left on device")
        return real(p, text, *a, **k)
    monkeypatch.setattr(pipeline, "write_private", full)
    base = time.time()
    for m in (1, 120, 241, 250):                         # held the whole time, the record never written
        y.pipeline.now = lambda m=m: base + m * 60
        hold_on(y, tmp_path)
        asyncio.run(y.pipeline.tick())
    assert y.pipeline.held() and row(y, day)["state"] == "pr" and words.NEED_HOLD_BEGIN not in rec.lines
    assert told(rec) == [words.NEED_HOLD_UNKEPT.format(name=pipeline.KEPT, why="No space left on device")]
    assert told(rec)[0] == (f"{words.NOT_DONE} the needs pipeline's record of the hold (needs-hold.json in the state folder) cannot be "
                            "written: No space left on device; until it can, the pipeline keeps it in memory, so a hold still stops "
                            "the checks clocks")
    monkeypatch.setattr(pipeline, "write_private", real)     # room again: the record written at the next tick, still held
    asyncio.run(y.pipeline.tick())
    assert (json.loads((y.state / pipeline.KEPT).read_text())["held"], y.pipeline.mem) == (True, None)
    (machine(tmp_path) / "hold").unlink()                # the hold ends: its time still not counted
    y.pipeline.now = lambda: base + 251 * 60
    asyncio.run(y.pipeline.tick())
    k = json.loads((y.state / pipeline.KEPT).read_text())
    assert (k["held"], k["total"] >= 250 * 60 - 5, row(y, day)["state"], y.pipeline.mem) == (False, True, "pr", None)
    y.pipeline.now = lambda: base + (251 + 240) * 60     # a hold begun while it could not be written started its clocks again
    asyncio.run(y.pipeline.tick())                       # (fix round 3): 240 min not held since, the minute before it not counted
    assert row(y, day)["state"] == "pr" and len(told(rec)) == 1
    y.pipeline.now = lambda: base + (251 + 241) * 60     # 241: stuck, the hold's 250 min never counted
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "stuck" and row(y, day)["why"].startswith("checks never reached its head: no status on aaaaaaa in 4 h 1 min")


def test_hold_a_refused_path_first_seen_while_the_record_cannot_be_read_is_said_once(pipe):
    y, rec, hub, units, rooms = pipe
    asyncio.run(y.pipeline.tick())                       # a first record
    (y.state / pipeline.KEPT).write_text("{")            # garbled
    y.conf["needs"]["hold"] = "machine/hold"             # refused: not absolute
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert [x for x in rec.lines if "is not used" in x] == [pipeline.refusal("machine/hold", "it is not an absolute path")]
    assert told(rec) == [words.NEED_HOLD_UNREAD.format(name=pipeline.KEPT)] == [
        f"{words.WORKING} the needs pipeline's record of the hold (needs-hold.json in the state folder) could not be read, so it "
        "was written anew and each need's checks clocks start again"]


def test_queue_a_folder_at_the_records_path_still_lets_a_need_waiting_on_its_checks_go_after_reach_minutes(pipe):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub, [dict(s) for s in GREEN[:5]])
    (y.state / pipeline.KEPT).unlink()
    (y.state / pipeline.KEPT).mkdir()
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    assert row(y, day, n2)["state"] == "queued"
    base = time.time()
    for m in (1, 120, 239):
        y.pipeline.now = lambda m=m: base + m * 60
        asyncio.run(y.pipeline.tick())
    assert row(y, day, n2)["state"] == "queued" and letgo(rec) == []
    y.pipeline.now = lambda: base + 245 * 60             # its bound, counted from the record kept in memory
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["on"], row(y, day, n2)["state"], len(letgo(rec))) == ("", "building", 1)
    assert told(rec) == [words.NEED_HOLD_UNKEPT.format(name=pipeline.KEPT, why="Is a directory")] and (y.state / pipeline.KEPT).is_dir()


def test_hold_a_refused_path_first_seen_while_the_record_cannot_be_written_is_said_once(pipe, monkeypatch):
    y, rec, hub, units, rooms = pipe
    asyncio.run(y.pipeline.tick())                       # a first record
    real = pipeline.write_private

    def full(p, text, *a, **k):
        if Path(p).name == pipeline.KEPT:
            raise OSError(28, "No space left on device")
        return real(p, text, *a, **k)
    monkeypatch.setattr(pipeline, "write_private", full)
    y.conf["needs"]["hold"] = "machine/hold"             # refused: not absolute
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    assert [x for x in rec.lines if "is not used" in x] == [pipeline.refusal("machine/hold", "it is not an absolute path")]
    assert told(rec) == [words.NEED_HOLD_UNKEPT.format(name=pipeline.KEPT, why="No space left on device")]


# fix round 3: a stray file in the hold's folder never ends a hold its file says is on, and a tick lists that folder once
MORE = "holds more than the hold file and its writer's temporary files"


def unshown(f: Path, why: str = "") -> str:
    """The line that says the hold's folder is not shown to a worker (NEED_HOLD_UNSHOWN), the path cut to fit as the
    refusal's is."""
    why = why or f"its folder {cut(f.parent)} {MORE}"
    line = words.NEED_HOLD_UNSHOWN.format(path=str(f), why=why)
    if len(line) > jobs.ALERT_MAX:
        line = words.NEED_HOLD_UNSHOWN.format(path=words.line(str(f), jobs.ALERT_MAX - len(words.NEED_HOLD_UNSHOWN.format(path="", why=why))), why=why)
    assert line.startswith(f"{words.NOT_DONE} [needs] hold ") and "is not used" not in line and len(line) <= jobs.ALERT_MAX
    assert line.endswith(" is still read for the pipeline's own starts, but a need worker started now is not shown it and runs "
                         f"its tests without waiting on it: {why}")
    return line


def test_hold_a_writers_temp_file_in_its_folder_at_one_tick_keeps_the_hold_starts_nothing_and_is_said_once(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    f = hold_on(y, tmp_path)
    asyncio.run(y.pipeline.tick())
    day = need(y, "example-room", *ASK)["day"]
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "queued" and y.workers.launcher.calls == []
    n = len(rec.lines)
    (f.parent / "tmpk2j9x_qa").write_text("1")           # a writer's mkstemp beside the hold, then its rename
    for _ in range(2):
        hold_on(y, tmp_path)
        asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "queued" and y.workers.launcher.calls == [] and y.pipeline.held()
    assert rec.lines[n:] == [unshown(f)]                 # no end and no beginning: one line, said once
    (f.parent / "tmpk2j9x_qa").unlink()
    hold_on(y, tmp_path)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "queued" and rec.lines[n:] == [unshown(f)]
    assert json.loads((y.state / pipeline.KEPT).read_text())["unshown"] == ""
    f.unlink()                                           # the hold ends: the builder starts, the waiter in its brief
    asyncio.run(y.pipeline.tick())
    wait = y.pipeline.waiter()
    assert row(y, day)["state"] == "building" and wait and wait in staged(y, row(y, day)["worker"])


def test_hold_a_folder_holding_a_stray_file_shows_nothing_to_a_worker_and_no_waiter_while_the_pipeline_still_holds(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    f = hold_on(y, tmp_path)
    (f.parent / "id_key").write_text("a key\n")
    assert y.pipeline.held() and y.pipeline.hold() == str(f) and y.pipeline.refused() == "" and y.pipeline.waiter() == ""
    day = need(y, "example-room", *ASK)["day"]
    assert row(y, day)["state"] == "queued" and y.workers.launcher.calls == []
    assert asyncio.run(y.need_build({"day": day, "n": 1}))["ok"]         # the hand road, never held: no waiter, no bind
    assert "yerk_ai.hold" not in staged(y, row(y, day)["worker"])
    folder = Path(y.ledger.worker_get(row(y, day)["worker"])["staging"])
    for home in ("open", "needs"):
        env = {"YERK_TOKEN_FILE": str(tmp_path / "token")}
        assert (workers.Systemd(y.state, y.hidden, workers.MEMORY_MAX, home, list, y.pipeline.hold).sandbox(folder, env)
                == workers.Systemd(y.state, y.hidden, workers.MEMORY_MAX, home, list).sandbox(folder, env))
    for _ in range(3):
        asyncio.run(y.pipeline.tick())
    fresh = pipeline.Pipeline(y)                         # a daemon restart: said once all the same
    fresh.units, fresh.tree = units, y.pipeline.tree
    y.pipeline = fresh
    asyncio.run(y.pipeline.tick())
    assert rec.lines.count(unshown(f)) == 1 and rec.lines.count(words.NEED_HOLD_BEGIN) == 1 and words.NEED_HOLD_END not in rec.lines
    assert not [x for x in rec.lines if "is not used" in x]


def test_hold_a_tick_lists_the_holds_folder_once_so_its_hold_its_waiter_and_its_bind_agree(pipe, tmp_path, monkeypatch):
    y, rec, hub, units, rooms = pipe
    f = hold_on(y, tmp_path)
    asyncio.run(y.pipeline.tick())
    real, calls = os.listdir, []

    def first(p="."):                                    # a writer's temp file seen by the tick's first listing only
        got = real(p)
        if os.path.normpath(str(p)) == os.path.normpath(str(f.parent)):
            calls.append(1)
            return got + ["tmpk2j9x_qa"] if len(calls) == 1 else got
        return got

    n = len(rec.lines)
    with monkeypatch.context() as m:
        m.setattr(hold.os, "listdir", first)
        hold_on(y, tmp_path)
        asyncio.run(y.pipeline.tick())
    assert len(calls) == 1 and json.loads((y.state / pipeline.KEPT).read_text())["held"] is True
    assert rec.lines[n:] == [unshown(f)]                 # never "the hold ended" while the file is fresh
    day = need(y, "example-room", *ASK)["day"]
    assert row(y, day)["state"] == "queued"
    f.unlink()                                           # the hold ends: a tick that starts its builder, the same shape
    binds, seen, start = [], workers.Systemd(y.state, y.hidden, workers.MEMORY_MAX, "open", list, y.pipeline.hold), y.workers.launcher.start

    def started(*a, **k):                                # the unit's bind, read where the launcher reads it
        binds.append(seen.shown({"need": {"day": day, "n": 1}}))
        return start(*a, **k)

    calls.clear()
    with monkeypatch.context() as m:
        m.setattr(hold.os, "listdir", first)
        m.setattr(y.workers.launcher, "start", started)
        asyncio.run(y.pipeline.tick())
    assert len(calls) == 1 and row(y, day)["state"] == "building" and binds == [[]]
    assert "yerk_ai.hold" not in staged(y, row(y, day)["worker"])


# fix round 3: a row with no `seen` on a record that has lived starts its clocks on the record's clock, late, never early
def test_clocks_a_row_with_no_seen_on_a_record_that_has_lived_start_when_first_counted_never_days_early(pipe, monkeypatch):
    y, rec, hub, units, rooms = pipe
    (y.state / pipeline.KEPT).write_text(json.dumps({"held": False, "since": 0, "total": 3 * 86400.0, "epoch": "e0000000000a", "refused": ""}))
    day = need(y, "example-room", *ASK)["day"]
    with monkeypatch.context() as m:                     # main's checked: head and since, no clocks (a rollback and forward)
        m.setattr(pipeline.Pipeline, "start", lambda self, now, head: {})
        to_pr(y, hub, day)
    assert "seen" not in row(y, day)
    statuses(hub, [])                                    # the box never reaches its head
    base = time.time()
    for h, state in ((1, "pr"), (4.9, "pr"), (5.1, "stuck")):
        y.pipeline.now = lambda h=h: base + h * 3600
        asyncio.run(y.pipeline.tick())
        assert row(y, day)["state"] == state, h
        if h == 1:                                       # counted from this tick: the record's clock, three days behind
            assert row(y, day)["seen"] == y.pipeline.run(base + 3600, y.pipeline.kept()) == base + 3600 - 3 * 86400
    assert row(y, day)["why"] == words.NEED_REACH_NEVER.format(head="aaaaaaa", span=words.span(4.1 * 3600)) and row(y, day)["on"] == "reach"


# fix round 3: a need whose checks are all in is never let go, whether or not another need is in flight
def two_waiting(y, hub) -> tuple[str, int]:
    """Need 1 stuck on its checks (stuck_on_checks), need 2 the same on PR 8 with the same stuck_at and epoch, as every waiting
    need gets when the record is written anew, so their bounds pass in one tick."""
    day = stuck_on_checks(y, hub)
    r1 = row(y, day)
    n2 = need(y, "her-room", "post a reel", "no upload tool", "upload a video")["n"]
    needs.update(y.memory, y.state, day, n2, {"state": "stuck", "on": "checks", "pr": 8, "head": "c" * 40, "worker": "",
                                              "why": "checks never came: 2 of 7 in 41 min on ccccccc",
                                              "stuck_at": float(r1["stuck_at"]), "epoch": r1["epoch"]})
    return day, n2


def test_queue_two_needs_waiting_both_with_their_checks_all_in_past_their_bound_in_one_tick_neither_is_let_go(pipe):
    y, rec, hub, units, rooms = pipe
    day, n2 = two_waiting(y, hub)
    statuses(hub, GREEN)                                 # both heads: seven of seven, final
    statuses(hub, GREEN, sha="c" * 40)
    n, base = len(rec.lines), time.time()
    y.pipeline.now = lambda: base + (41 + 245) * 60
    asyncio.run(y.pipeline.tick())
    a, b = row(y, day), row(y, day, n2)
    assert (a["state"], b["state"], b["on"]) == ("pr", "stuck", "checks") and letgo(rec) == []
    assert rec.lines[n:] == [words.NEED_LATE.format(n=1, pr=7)]
    asyncio.run(y.pipeline.tick())                       # need 1 still in flight: need 2 waits, never let go
    assert row(y, day, n2)["state"] == "stuck" and letgo(rec) == []
    asyncio.run(y.pipeline.stop(row(y, day), "held", "a reason"))     # need 1 leaves flight: need 2 goes on, said as late says it
    assert row(y, day, n2)["state"] == "pr" and words.NEED_LATE.format(n=2, pr=8) in rec.lines and letgo(rec) == []


def test_queue_two_needs_waiting_past_their_bound_with_the_second_ones_checks_not_all_in_it_is_let_go_behind_the_first(pipe):
    y, rec, hub, units, rooms = pipe
    day, n2 = two_waiting(y, hub)
    statuses(hub, GREEN)
    statuses(hub, GREEN[:6], sha="c" * 40)               # need 2: six of seven
    y.pipeline.now = lambda: time.time() + (41 + 245) * 60
    asyncio.run(y.pipeline.tick())
    assert (row(y, day)["state"], row(y, day, n2)["state"], row(y, day, n2)["on"]) == ("pr", "stuck", "")
    assert len(letgo(rec)) == 1 and letgo(rec)[0].startswith(words.NEED_LET_GO_BEHIND.split("{n}")[0] + "2 ")


# fix round 3: a why's paths are cut to characters as well as columns, so the room's line keeps the why whole
ZERO = {"one combining acute a letter (a Mac's NFD)": "é", "three combining acutes a letter": "á́́",
        "backticks": "`", "VS16 after each heart": "❤️"}


@pytest.mark.parametrize("name", list(ZERO))
def test_hold_a_why_naming_zero_column_characters_fits_a_rooms_line_with_the_why_whole(tmp_path, name):
    c = ZERO[name] * (240 // len(ZERO[name].encode()))    # a name of 240 bytes, near the file system's own bound
    folder = "/srv/" + "/".join([c] * 3)
    why = hold.usable(folder + "/hold", (), [folder + "/" + "/".join([c] * 3) + "/secrets"])    # the widest why: two paths
    cuts = why.removeprefix("its folder ").removesuffix(", which no worker sees").split(" holds ")
    assert [len(x) for x in cuts] == [hold.NAMED, hold.NAMED] and all(x.endswith("...") for x in cuts)
    d = tmp_path.joinpath(c, c, c)
    d.mkdir(parents=True)
    (d / "hold").write_text("1\n")
    (d / "tmpk2j9x_qa").write_text("1")
    apart = hold.alone(str(d / "hold"))
    assert apart.endswith(" holds more than the hold file and its writer's temporary files")
    for line, w in ((pipeline.refusal(folder + "/hold", why), why), (pipeline.refusal(str(d / "hold"), apart, words.NEED_HOLD_UNSHOWN), apart)):
        assert len(line) <= jobs.ALERT_MAX and line[:jobs.ALERT_MAX].endswith(w), name


def test_hold_a_why_cuts_a_path_to_named_columns_and_characters_at_both_edges():
    assert hold.named("/" + "b" * 400) == "/" + "b" * 46 + "..." and hold.named("/" + "b" * 49) == "/" + "b" * 49
    assert hold.named("/" + "`" * 300) == "/" + "`" * 46 + "..." and hold.named("/" + "`" * 49) == "/" + "`" * 49
    assert hold.named("/" + "\u4f7f" * 30) == "/" + "\u4f7f" * 23 + "..."          # wide: cut by columns, as before


# fix round 3: the live breaks of fix round 2 (RF1, TS1, RB2; RL3 is the two waiting needs' test above)
def test_hold_a_refused_path_holding_a_newline_or_a_tab_is_said_on_one_line_and_cut_by_its_columns():
    why = "it holds a space, a quote, a backslash, a colon or a comma"
    for raw in ("/srv/ma\nchine/hold", "/srv/ma\tchine/hold", "/srv/ma\r\n\tchine/hold"):
        line = pipeline.refusal(raw, why)
        assert hold.usable(raw) == why and line == words.NEED_HOLD_REFUSED.format(path="/srv/ma chine/hold", why=why), repr(raw)
        assert not set(line) & set("\n\r\t")
    room = jobs.ALERT_MAX - len(words.NEED_HOLD_REFUSED.format(path="", why=why))
    wide = "/" + "\u4f7f" * room                         # two columns a character: cut at the room's columns, not characters
    line = pipeline.refusal(wide, why)
    assert line == words.NEED_HOLD_REFUSED.format(path="/" + "\u4f7f" * ((room - 4) // 2) + "...", why=why)
    assert len(line) < jobs.ALERT_MAX and words.width(line.partition(" [needs] hold ")[2].partition(" is not used")[0]) <= room


def test_hold_two_unreadable_records_in_one_run_say_the_unread_line_once_and_a_new_run_once_more(pipe):
    y, rec, hub, units, rooms = pipe
    kept, unread = y.state / pipeline.KEPT, words.NEED_HOLD_UNREAD.format(name=pipeline.KEPT)
    asyncio.run(y.pipeline.tick())
    for _ in range(2):
        kept.write_text("{garbled")
        asyncio.run(y.pipeline.tick())
        assert json.loads(kept.read_text())["held"] is False           # written anew each time
    assert rec.lines.count(unread) == 1
    fresh = pipeline.Pipeline(y)                         # a daemon restart: a new run says it once more
    fresh.units, fresh.tree = units, y.pipeline.tree
    y.pipeline = fresh
    for _ in range(2):
        kept.write_text("[]")
        asyncio.run(y.pipeline.tick())
    assert rec.lines.count(unread) == 2


def test_hold_a_path_refused_only_by_the_daemons_hidden_paths_puts_no_waiter_in_a_cold_reads_brief(pipe, tmp_path):
    y, rec, hub, units, rooms = pipe
    apart = tmp_path.with_name(f"{tmp_path.name}-apart")
    y.hidden = (*y.hidden, apart)                        # hidden from every worker; needs.waiter alone does not know it
    f = apart / "in" / "hold"
    f.parent.mkdir(parents=True)
    y.conf["needs"]["hold"] = str(f)
    assert needs.waiter(y.conf["needs"], REPO) != "" and y.pipeline.waiter() == ""
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, GREEN)
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "reading" and role(y, row(y, day)["worker"])["role"] == "read"
    assert "yerk_ai.hold" not in staged(y, row(y, day)["worker"])


# fix round 3: a restart while the record cannot be written never counts the hold's time as time not held
def test_clocks_a_restart_while_the_record_cannot_be_written_never_counts_the_holds_time_as_not_held(pipe, tmp_path, monkeypatch):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, [])                                    # the reach clock runs
    base = time.time()
    y.pipeline.now = lambda: base
    asyncio.run(y.pipeline.tick())
    real = pipeline.write_private

    def full(p, text, *a, **k):                          # a full disk for the record alone: the old file stays, readable
        if Path(p).name == pipeline.KEPT:
            raise OSError(28, "No space left on device")
        return real(p, text, *a, **k)

    monkeypatch.setattr(pipeline, "write_private", full)
    f = machine(tmp_path) / "hold"
    for t in range(10, 211, 10):                         # held from minute 10 to minute 210, its writer keeping it fresh
        y.pipeline.now = lambda t=t: base + t * 60
        hold_on(y, tmp_path, at=base + t * 60)
        asyncio.run(y.pipeline.tick())
    f.unlink()                                           # the hold ends, the disk still full
    y.pipeline.now = lambda: base + 211 * 60
    asyncio.run(y.pipeline.tick())
    old, mem = json.loads((y.state / pipeline.KEPT).read_text()), dict(y.pipeline.mem or {})
    assert (old["total"], mem["held"]) == (0, False) and mem["total"] >= 200 * 60 and mem["epoch"] != old["epoch"]
    assert row(y, day)["epoch"] == mem["epoch"] and row(y, day)["state"] == "pr"
    fresh = pipeline.Pipeline(y)                         # a daemon restart: it reads the old file, its epoch none of the rows'
    fresh.units, fresh.tree = units, y.pipeline.tree
    y.pipeline = fresh
    for t, state in ((215, "pr"), (454, "pr"), (456, "stuck")):      # 240 minutes not held, counted from its first tick
        y.pipeline.now = lambda t=t: base + t * 60
        asyncio.run(y.pipeline.tick())
        assert row(y, day)["state"] == state, t
    assert row(y, day)["why"] == words.NEED_REACH_NEVER.format(head="aaaaaaa", span=words.span(241 * 60))


def test_clocks_a_record_that_cannot_be_written_while_not_held_keeps_its_epoch_and_no_clock_starts_again(pipe, monkeypatch):
    y, rec, hub, units, rooms = pipe
    day = need(y, "example-room", *ASK)["day"]
    to_pr(y, hub, day)
    statuses(hub, [])
    asyncio.run(y.pipeline.tick())
    epoch, seen = row(y, day)["epoch"], row(y, day)["seen"]

    def full(p, text, *a, **k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(pipeline, "write_private", full)
    y.conf["needs"]["hold"] = "relative/hold"            # a refusal: the record changes, not held, and cannot be written
    asyncio.run(y.pipeline.tick())
    assert y.pipeline.mem is not None and y.pipeline.mem["epoch"] == epoch and (row(y, day)["epoch"], row(y, day)["seen"]) == (epoch, seen)


# fix round 3: a waiting need whose pull request a person merged takes the merged road at its bound, never a let-go
def test_queue_a_waiting_need_whose_pr_a_person_merged_is_merged_at_its_bound_and_never_let_go(pipe):
    y, rec, hub, units, rooms = pipe
    day = stuck_on_checks(y, hub)
    hub.routes[("GET", f"/repos/{SLUG}/pulls/7")] = (200, {"head": {"sha": "a" * 40}, "merged": True, "state": "closed",
                                                          "merge_commit_sha": "e" * 40})
    n, base, asked = len(rec.lines), time.time(), len(hub.calls)
    y.pipeline.now = lambda: base + 2 * 3600             # inside its bound: it waits, its PR not read
    asyncio.run(y.pipeline.tick())
    assert row(y, day)["state"] == "stuck" and not [c for c in hub.calls[asked:] if c[1] == f"/repos/{SLUG}/pulls/7"]
    y.pipeline.now = lambda: base + (41 + 245) * 60      # past it
    asyncio.run(y.pipeline.tick())
    r = row(y, day)
    assert (r["state"], r["merge"], r["on"]) == ("merged", "e" * 40, "") and r["merged_at"] == base + (41 + 245) * 60
    assert rec.lines[n:] == [words.NEED_MERGED.format(n=1, pr=7)] and letgo(rec) == []
