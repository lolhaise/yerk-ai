"""Checks `yerk deploy`, which moves the running yerkd onto new code, restarts it at once and rolls back if
the proof after fails. The cases: the deploy itself (what holds the restart, the proof, the rollback, the ledger rows, the
card), the move onto units/yerkd.service, READY=1 only once the port listens, the stall row's hold, dead turns found
from the message, the card that cuts the name and never the fact, job alerts to the machine room, and the upgrade drill.
systemd, the channel and the daemon's /status are fakes; git is a real repository in tmp_path. Layer 7, run 2."""
import asyncio
import atexit
import calendar
import contextlib
import functools
import json
import logging
import os
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from yerk_ai import backup, beat, deploy, gates, jobs, ledger, memindex, memory, morning, status, words, workers
from yerk_ai.accounts import Cooldowns, load_accounts
from yerk_ai.config import EXAMPLE_PRIVATE, INDEX_HEADER, REPO, audience, budgets, load_toml, private_dir
from yerk_ai.daemon import Yerkd
from yerk_ai.ledger import Ledger
from yerk_ai.texting import intake

NOW = 1792303200.0
NAP = 0.01
LAYOUT = "MIGRATIONS = [" + ", ".join(f"({n}, {what!r}, None)" for n, what, _ in ledger.MIGRATIONS) + "]\n"   # the code's own


def nap(_s):
    time.sleep(NAP)


@pytest.fixture(autouse=True)
def no_unit(monkeypatch):
    """No test here starts a real unit: a deploy's check that reaches the wall's own run (workers.checked) fails the test,
    so each one that runs the checks gives the deploy its Fake's stand-in (wall=f.wall)."""
    def refused(*_a, **_k):
        raise AssertionError("a deploy test reached the real wall: give it wall=")
    monkeypatch.setattr(workers, "checked", refused)
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")          # half of what a tree's own fast tests, a pytest of one line, took to start


def noon(monkeypatch):
    """The wall clock pinned: from here on it reads local noon of a fixed day and runs at its real pace, so deploy rows
    written now and a morning diff read a minute later fall on one day at any hour. Unpinned, a run in a day's last
    minute had the diff name its row 'Wed 23:59', too wide for the phone, so the line dropped the time the test wants."""
    off = time.mktime((2026, 10, 21, 12, 0, 0, 0, 0, -1)) - time.time()
    monkeypatch.setattr(time, "time", lambda real=time.time: real() + off)


BUILT = {}                                             # each `files` a test asked for: the folder its repository was built in, and its commits


def repo(tmp_path, files=None):
    """Three commits in a row, each with `files` (name: text) too, as the deploy's checks find only what a commit holds, and a
    yerk_ai/ledger.py whose MIGRATIONS end at the code's own layout (a deploy that changes no layout); a bare origin whose
    main is the second; the tree on main at the first, one behind origin/main, as the merge lane leaves the daemon's checkout.
    Its twenty calls of git run once a process for the same `files`, and each test has a copy of both that is its own to write."""
    if (key := json.dumps(files)) not in BUILT:
        at = Path(tempfile.mkdtemp(prefix="deploy-repo-"))
        atexit.register(lambda mine: os.getpid() == mine and shutil.rmtree(at, ignore_errors=True), os.getpid())     # never as a forked child ends
        BUILT[key] = at, build(at, files)
    at, ids = BUILT[key]
    for name in ("tree", "origin.git"):
        shutil.copytree(at / name, tmp_path / name, symlinks=True)
    conf = tmp_path / "tree" / ".git" / "config"
    conf.write_text(conf.read_text().replace(str(at / "origin.git"), str(tmp_path / "origin.git")))
    git(tmp_path / "tree", "update-index", "-q", "--refresh")          # the index knows its files by their inodes too: these are the copy's
    return tmp_path / "tree", list(ids)


def build(tmp_path, files):
    """repo's tree and its origin, made with git in `tmp_path`: the three commits."""
    t = tmp_path / "tree"
    t.mkdir()
    files = {"yerk_ai/ledger.py": LAYOUT, **(files or {})}

    def g(*a):
        return subprocess.run(["git", "-C", str(t), "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *a],
                              check=True, capture_output=True, text=True).stdout.strip()
    g("init", "-q", "-b", "main")
    for name, text in (files or {}).items():
        (t / name).parent.mkdir(parents=True, exist_ok=True)
        (t / name).write_text(text)
        g("add", name)
    ids = []
    for i in range(3):
        (t / "f.txt").write_text(f"{i}\n")
        g("add", "f.txt")
        g("-c", "user.email=nobody", "-c", "user.name=t", "commit", "-qm", f"c{i}")
        ids.append(g("rev-parse", "HEAD"))
    g("init", "-q", "--bare", str(tmp_path / "origin.git"))
    g("remote", "add", "origin", str(tmp_path / "origin.git"))
    g("push", "-q", "origin", f"{ids[1]}:refs/heads/main")
    g("fetch", "-q", "origin")
    g("branch", "-q", "--set-upstream-to=origin/main", "main")
    g("reset", "-q", "--hard", ids[0])
    return ids


def git(tree, *a):
    return subprocess.run(["git", "-C", str(tree), "-c", "core.hooksPath=/dev/null", *a], capture_output=True, text=True)


def where(tree):
    """(the branch checked out, "" when detached; the commit)"""
    return git(tree, "symbolic-ref", "-q", "--short", "HEAD").stdout.strip(), git(tree, "rev-parse", "HEAD").stdout.strip()


def whole(tree, base):
    """A commit on `base` that holds this checkout's own files as the scrub test walks them, the tree put back on `base`: a
    target whose fast tests are the real ones (the checks find only what a commit holds)."""
    skip = shutil.ignore_patterns(".git", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache",
                                  ".hypothesis", ".tox", "node_modules", "build", "dist")
    shutil.copytree(REPO, tree, ignore=skip, dirs_exist_ok=True)
    git(tree, "add", "-A")
    git(tree, "-c", "user.email=nobody", "-c", "user.name=t", "-c", "commit.gpgsign=false", "commit", "-qm", "whole")
    sha = git(tree, "rev-parse", "HEAD").stdout.strip()
    git(tree, "reset", "-q", "--hard", base)
    return sha


def layer(tmp_path, tree, **deploy_conf):
    priv, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, priv)
    state.mkdir()
    rt = priv / "rooms.toml"
    rt.write_text(rt.read_text().replace("[rooms.example-quiet]\n", "[rooms.example-quiet]\nrole = \"machine\"\n"))
    conf = {"tree": str(tree), "unit": "yerkd-fake", "proof_seconds": 0.3, "cap_minutes": 0.005, **deploy_conf}
    (priv / "yerkd.toml").write_text("[deploy]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in conf.items()))
    (state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    return priv, state


class Fake:
    """systemd and the daemon's /status: a restart loads the tree's commit, as a real one does."""
    def __init__(self, tree, connected=lambda commit: True):
        self.tree, self.connected, self.unit = tree, connected, "yerkd-fake"
        self.commit, self.restarts, self.busy, self.checks = deploy.head(tree), [], False, []
        self.rebuilding = False            # a full memory index rebuild runs: the one thing that holds a restart

    def wall(self, argv, **k):
        """The wall's stand-in: each check's command and folder kept, the check run as a plain child (deploy.plain)."""
        self.checks.append((list(argv), k["cwd"]))
        return deploy.plain(argv, **k)

    def restart(self):
        self.commit = deploy.head(self.tree)
        self.restarts.append(self.commit)
        return True

    def active(self):
        return True

    def show(self, prop):
        return ""

    def ask(self, state):
        return {"rooms": [{"room": "example-room", "busy": self.busy, "waiting": 0, "since": None}],
                "commit": self.commit, "connected": self.connected(self.commit), "rebuilding": self.rebuilding}


def rows(state):
    return [(r["kind"], r["before"], r["after"], r["outcome"], r["cut"])
            for r in sorted(Ledger(state / "ledger.sqlite").rows(10, "deploys"), key=lambda r: r["id"])]


def test_a_deploy_that_fast_forwards_restarts_proves_and_ledgers_it(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f, posts = Fake(tree), []
    code = deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask,
                      post=lambda p: posts.append(p["machine"]) or {"ok": True}, sleep=nap)
    out = capsys.readouterr().out.splitlines()
    assert code == 0 and deploy.head(tree) == ids[1] and f.restarts == [ids[1]]
    assert out == [f"{words.DONE} deployed {ids[1][:7]}", f"{words.PLAIN} fast tests skipped",
                   f"{words.DONE} yerkd up", f"{words.DONE} channel connected", f"{words.DONE} status answers",
                   f"{words.DONE} running {ids[1][:7]}", f"{words.DONE} rooms served: 1 of 1", f"{words.PLAIN} no turn cut"]
    assert rows(state) == [("deploy", ids[0], ids[1], "proven", 0)]
    assert posts == [{"room": "example-quiet", "text": "\n".join(out), "key": posts[0]["key"]}]   # the machine room
    assert where(tree) == ("main", ids[1])                                 # the branch moved, nothing detached


def test_a_planted_failing_proof_rolls_back_the_same_way_and_the_card_says_both(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f = Fake(tree, connected=lambda commit: commit != ids[2])          # the planted commit never connects
    code = deploy.run(priv, state, ids[2], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap)
    out = capsys.readouterr().out.splitlines()
    assert code == 1 and deploy.head(tree) == ids[0] and f.restarts == [ids[2], ids[0]]
    assert out[0] == f"{words.NOT_DONE} {ids[2][:7]} failed its proof" and f"{words.NOT_DONE} channel connected" in out
    back = out.index(f"{words.DONE} rolled back to {ids[0][:7]}")
    assert f"{words.DONE} channel connected" in out[back:] and f"{words.DONE} running {ids[0][:7]}" in out[back:]
    assert rows(state) == [("deploy", ids[0], ids[2], "proof failed", 0), ("rollback", ids[2], ids[0], "proven", 0)]
    assert all(words.width(x) <= words.PHONE for x in out)


def test_a_deploy_restarts_at_once_while_a_turn_runs_and_a_person_wrote_this_second_and_counts_the_turn_it_cut(tmp_path, capsys):
    """Nobody waits for a restart and it waits for nobody: a turn running (two messages in it) and a message a second old, and the
    deploy goes straight from its checks to the restart, with no sleep; the card says one turn was cut, the one that was running.
    The room whose message was only left open long before is none of it."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f, led, slept = Fake(tree), Ledger(state / "ledger.sqlite"), []
    f.busy = True
    for mid in ("m1", "m2"):                                                 # a person, just now, and a fold
        led.inbound_add(mid, "example-room", "discord", "owner", 2)
        led.inbound_set(mid, state="running", received=time.time() - 1)
    led.inbound_add("left", "example-quiet", "discord", "owner", 2)
    led.inbound_set("left", state="running", received=time.time() - 1800)
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=slept.append) == 0
    out = capsys.readouterr().out.splitlines()
    assert f.restarts == [ids[1]] and deploy.head(tree) == ids[1] and slept == []
    assert out[0] == f"{words.DONE} deployed {ids[1][:7]}" and f"{words.PLAIN} turns cut: 1, each picked up again where it was" in out
    assert rows(state) == [("deploy", ids[0], ids[1], "proven", 1)]


def test_no_message_either_way_holds_a_restart_however_new(tmp_path):
    """A person's message this second and the room's own post this second: the restart may go now, as it may with a turn running and
    messages waiting, and the rooms in a turn are handed back, so what it cuts is counted."""
    state = tmp_path / "state"
    state.mkdir()
    (state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    led = Ledger(state / "ledger.sqlite")
    led.inbound_add("m1", "example-room", "discord", "owner", 2)
    led.outbound(room="example-room", channel="1", kind="reply", message_id="r1", chars=9, sent=time.time())

    def ask(busy, waiting):
        return lambda _s: {"rooms": [{"room": "example-room", "busy": busy, "waiting": waiting, "since": None},
                                     {"room": "example-quiet", "busy": False, "waiting": 0, "since": None}]}
    for busy, waiting, want in ((False, 0, set()), (True, 0, {"example-room"}), (False, 2, {"example-room"})):
        turns: set[str] = set()
        assert deploy.quiet(state, ask(busy, waiting), turns=turns) == (True, "") and turns == want


def copying(f, *ages):
    """The Fake's /status with its room's `copy`, the next of `ages` at each ask and the last one kept: seconds into a copy
    in flight, None once it is taken or dropped, "no key" for a row from a yerkd older than the key."""
    left = list(ages)

    def ask(state):
        age = left.pop(0) if len(left) > 1 else left[0]
        s = Fake.ask(f, state)
        return {**s, "rooms": [r if age == "no key" else {**r, "copy": age} for r in s["rooms"]]}
    return ask


TODAY = [f"{words.PLAIN} fast tests skipped", f"{words.DONE} yerkd up", f"{words.DONE} channel connected",
         f"{words.DONE} status answers"]                 # a deploy's card under its first line, to the running line


def test_a_rooms_copy_holds_no_restart_however_young_and_the_one_dropped_is_named(tmp_path):
    """A room's copy (its compaction off to the side) is dropped by a restart and made again once its room nears its line: it holds
    none, at any age, and each one in flight is a card line with its room and its time. One taken or dropped (null) and a row with
    no `copy` (a yerkd older than the key) are no line. What holds a restart is a full memory index rebuild, with any turn or copy
    beside it, and a yerkd that runs and gives no status, which may be rebuilding: never a rollback's, which goes blind."""
    state = tmp_path / "state"
    state.mkdir()
    (state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    f, over = Fake(tmp_path), []
    f.commit = ""
    for age, said in ((30.0, "30 s"), (299.6, "5 min"), (400.0, "7 min")):
        assert deploy.quiet(state, copying(f, age), over=over) == (True, "")
        assert over == [f"{words.NOT_DONE} example-room's copy dropped, {said} in"]
        over.clear()
    for ended in (None, "no key"):
        assert deploy.quiet(state, copying(f, ended), over=over) == (True, "") and over == []
    f.busy = f.rebuilding = True
    for blind in (False, True):                           # a daemon that answers: a rollback waits its rebuild out too
        assert deploy.quiet(state, copying(f, 30.0), blind_ok=blind, over=over) == (False, f"{words.PLAIN} {words.REBUILDING}")
        assert over == []
    dead = f"{words.PLAIN} {words.NOT_ANSWERING_WHY}"
    assert deploy.quiet(state, lambda _s: None, over=over) == (False, dead) and over == []
    assert deploy.quiet(state, lambda _s: None, blind_ok=True, over=over) == (True, dead) and over == []


def test_each_room_s_copy_the_restart_goes_over_gets_its_own_line(tmp_path):
    """Found by the judge's breaks: every copy test had one room, so a check that read the first row alone passed them all.
    Here two rooms have one in flight, or only the second: each is a card line of its own under its own name."""
    state = tmp_path / "state"
    state.mkdir()
    (state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    f, over = Fake(tmp_path), []
    f.commit = ""

    def two(first, second):
        def ask(state):
            s = Fake.ask(f, state)
            return {**s, "rooms": [{**s["rooms"][0], "copy": first}, {**s["rooms"][0], "room": "quiet-room", "copy": second}]}
        return ask
    assert deploy.quiet(state, two(None, 30.0), over=over) == (True, "")
    assert over == [f"{words.NOT_DONE} quiet-room's copy dropped, 30 s in"]
    over.clear()
    assert deploy.quiet(state, two(400.0, 420.0), over=over) == (True, "")
    assert over == [f"{words.NOT_DONE} example-room's copy dropped, {words.span(400.0)} in",
                    f"{words.NOT_DONE} quiet-room's copy dropped, {words.span(420.0)} in"]


def test_a_deploy_restarts_over_a_copy_at_once_and_names_it_on_the_card_and_a_left_over_copy_seconds_changes_nothing(tmp_path, capsys):
    """A copy 30 s in, or 400: the deploy goes straight to the restart and its card names the room and how long the copy had been
    going; with none in flight the card is as ever, to the line. `quiet_seconds` and `copy_seconds` left in yerkd.toml from before
    are read by nothing."""
    for n, (conf, age, said) in enumerate((({}, 30.0, "30 s"), ({}, 400.0, "7 min"), ({"copy_seconds": 300, "quiet_seconds": 240}, 30.0, "30 s"),
                                           ({}, None, ""))):
        (sub := tmp_path / f"at-{n}").mkdir()
        tree, ids = repo(sub)
        priv, state = layer(sub, tree, **conf)
        Ledger(state / "ledger.sqlite").outbound(room="example-room", channel="1", kind="reply", message_id="r1", chars=9)   # a second ago
        f, slept = Fake(tree), []
        f.ask = copying(f, age, age, None)                # gone after the restart, as the restart drops it
        assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=slept.append) == 0
        out = capsys.readouterr().out.splitlines()
        assert out == [f"{words.DONE} deployed {ids[1][:7]}", *TODAY, f"{words.DONE} running {ids[1][:7]}",
                       f"{words.DONE} rooms served: 1 of 1", f"{words.PLAIN} no turn cut",
                       *([f"{words.NOT_DONE} example-room's copy dropped, {said} in"] if said else [])]
        assert f.restarts == [ids[1]] and rows(state) == [("deploy", ids[0], ids[1], "proven", 0)] and slept == []


def test_a_rollback_after_a_failed_proof_is_held_by_no_copy_a_dead_daemon_cannot_say(tmp_path, capsys):
    """The planted commit never answers /status: its proof fails and the rollback goes at once, as before, though the
    daemon before it had a copy in flight (past the bound, restarted over: the card names it once, in the deploy's lines)."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f = Fake(tree)
    before = copying(f, 400.0)
    f.ask = lambda st: None if f.commit == ids[2] else before(st)
    assert deploy.run(priv, state, ids[2], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out = capsys.readouterr().out.splitlines()
    assert f.restarts == [ids[2], ids[0]] and deploy.head(tree) == ids[0]
    assert rows(state) == [("deploy", ids[0], ids[2], "proof failed", 0), ("rollback", ids[2], ids[0], "proven", 0)]
    back = out.index(f"{words.DONE} rolled back to {ids[0][:7]}")
    assert out[:back].count(f"{words.NOT_DONE} example-room's copy dropped, 7 min in") == 1
    assert not [x for x in out[back:] if "copy" in x]


def test_it_refuses_what_does_not_fast_forward_and_a_tree_with_changes(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f = Fake(tree)
    f.commit = ids[2]                                                    # the daemon runs the newest
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed",
                                                    f"{words.PLAIN} {ids[1][:7]} is not ahead of {ids[2][:7]}"]
    f.commit = ids[0]
    (tree / "f.txt").write_text("changed\n")
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines()[1] == f"{words.PLAIN} the daemon's tree has changes"
    assert f.restarts == [] and [r[3] for r in rows(state)] == ["refused", "refused"]


def test_a_person_s_turn_left_open_by_the_restart_is_counted_as_cut(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f, led = Fake(tree), Ledger(state / "ledger.sqlite")
    real = f.restart

    def restart():                     # a message lands and is taken between the last look and the stop
        led.inbound_add("m2", "example-room", "discord", "owner", 2)
        led.inbound_set("m2", state="running", received=time.time() - 1)
        return real()
    f.restart = restart
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    assert f"{words.PLAIN} turns cut: 1, each picked up again where it was" in capsys.readouterr().out.splitlines()
    assert rows(state) == [("deploy", ids[0], ids[1], "proven", 1)]


def test_the_fast_tests_run_in_the_tree_and_a_failure_deploys_nothing(tmp_path, capsys):
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    assert open('f.txt').read() != '1\\n'\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    f = Fake(tree)
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=f.wall) == 1
    assert capsys.readouterr().out.splitlines()[1] == f"{words.PLAIN} the fast tests failed"
    assert f.restarts == [] and deploy.head(tree) == ids[0]
    assert deploy.run(priv, state, ids[2], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=f.wall) == 0
    out = capsys.readouterr().out.splitlines()                         # the real recall check, in the tree: this layer has no index
    assert f"{words.DONE} fast tests passed" in out and f"{words.PLAIN} recall: not checked, no index" in out


def test_each_installed_add_on_s_fast_tests_run_beside_the_core_s_and_one_failing_deploys_nothing(tmp_path, capsys):
    """addons-1 (2026-10-24): an add-on installed under the state folder brings its own fast tests, and the deploy runs
    them after the core's, in its folder, on the tree under test; one failing refuses the deploy with the add-on named."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    (a := state / "addons" / "hi" / "tests").mkdir(parents=True)
    (a.parent / "addon.toml").write_text('[abilities.hi]\nversion = "1"\n[abilities.hi.install]\ntests = ["tests"]\n')
    (a / "test_hi.py").write_text("def test_hi():\n    assert False, 'hi is broken'\n")
    f = Fake(tree)
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=f.wall) == 1
    assert capsys.readouterr().out.splitlines()[1:3] == [f"{words.PLAIN} the fast tests of add-on hi failed", f"{words.PLAIN} hi is broken"]
    assert f.restarts == [] and deploy.head(tree) == ids[0]
    (a / "test_hi.py").write_text("def test_hi():\n    pass\n")
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=f.wall) == 0
    assert f"{words.DONE} fast tests passed" in capsys.readouterr().out.splitlines()


def test_the_fast_tests_read_the_layer_deployed_for_and_the_card_names_the_room_and_part(tmp_path, capsys, monkeypatch):
    """The fast tests run with the deploy's --private and --state, so the real-layer budget test is the gate (it skipped
    without YERK_PRIVATE, so a room over budget passed). A planted over-budget part fails the deploy's own fast tests
    (FAST, this checkout's own, committed in the target: whole), the card names the room and the part, and nothing restarts."""
    monkeypatch.delenv("YERK_PRIVATE", raising=False)
    monkeypatch.delenv("YERK_STATE", raising=False)
    tree, ids = repo(tmp_path)
    target = whole(tree, ids[0])
    priv, state = layer(tmp_path, tree)
    (priv / "memory" / "rules.md").write_text("- a job: " + "x" * 17000 + "\n")       # every room's rules part past its budget
    envs, run = [], subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: envs.append(k.get("env")) or run(*a, **k))
    f = Fake(tree)
    assert deploy.run(priv, state, target, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=f.wall) == 1
    out = capsys.readouterr().out.splitlines()
    rules = budgets()["session_start"]["appended"]["rules"]
    assert out[1] == f"{words.PLAIN} the fast tests failed" and re.fullmatch(rf"- example-room rules: 17,\d{{3}} >(?: {rules:,})?\.\.\.", out[2])
    assert all(words.width(x) <= words.PHONE for x in out) and f.restarts == [] and deploy.head(tree) == ids[0]
    assert [(e["YERK_PRIVATE"], e["YERK_STATE"]) for e in envs if e] == [(str(priv), str(state))]
    assert rows(state) == [("deploy", ids[0], target, "tests failed", 0)]


def test_the_move_onto_the_unit_file_keeps_the_command_folder_and_environment_and_can_go_back(tmp_path, monkeypatch):
    calls = []
    shown = {"WorkingDirectory": "/code", "Type": "notify", "WatchdogUSec": "30s"}
    bus = {"ExecStart": 'a(sasbttttuii) 1 "/v/bin/python" 5 "/v/bin/python" "-m" "yerk_ai.daemon" "--state" "/s" '
                        'false 0 0 0 0 0 0 0\n',                      # as busctl prints them
           "Environment": r'as 5 "YERK_PRIVATE=/p" "PATH=/v/bin:/mnt/c/Program Files/x" "PCT=50%off" "DOLLAR=a$b" '
                          r'"BS=a\\b"' + "\n"}

    class Unit(deploy.Systemd):
        def busctl(self, prop):
            return bus[prop]

        def ctl(self, *args):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, shown.get(args[2], "") if args[0] == "show" else "", "")
    u = Unit("yerkd-fake")
    was = u.move(deploy.REPO, tmp_path / "units")
    path = tmp_path / "units" / "yerkd-fake.service"
    text = path.read_text()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and "Type=notify" in text and "WatchdogSec=30" in text
    assert "MemoryMax=" in text and "WorkingDirectory=/code\n" in text
    assert [x for x in text.splitlines() if x.startswith("Environment=")] == [   # % a specifier, \\ and " escapes
        'Environment="YERK_PRIVATE=/p"', 'Environment="PATH=/v/bin:/mnt/c/Program Files/x"', 'Environment="PCT=50%%off"',
        'Environment="DOLLAR=a$b"', 'Environment="BS=a\\\\b"']
    assert "ExecStart=/v/bin/python -m yerk_ai.daemon --state /s\n" in text and "YERK_STATE=%h" not in text
    assert [c[0] for c in calls if c[0] != "show"] == ["stop", "daemon-reload", "start"]
    ran = []
    monkeypatch.setattr(deploy.subprocess, "run", lambda cmd, **k: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    assert u.back(was) and not path.exists() and (tmp_path / "units" / "yerkd-fake.service.failed").exists()
    assert [c[0] for c in calls if c[0] != "show"][3:] == ["stop", "daemon-reload", "reset-failed"]   # then systemd-run
    assert ran[0][:3] == ["systemd-run", "--user", "--unit=yerkd-fake"] and ran[0][-5:] == \
        ["/v/bin/python", "-m", "yerk_ai.daemon", "--state", "/s"]
    assert {"--setenv=PATH=/v/bin:/mnt/c/Program Files/x", "--setenv=PCT=50%off", "--setenv=DOLLAR=a$b",
            "--setenv=BS=a\\b"} <= set(ran[0])
    assert ran[0][ran[0].index("Type=notify") - 1] == "-p" and ran[0][ran[0].index("WatchdogSec=30s") - 1] == "-p"


def test_a_deploy_moves_the_branch_forward_a_rollback_moves_it_back_and_the_next_pull_still_works(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f, ok = Fake(tree, connected=lambda commit: commit != ids[2]), (lambda p: {"ok": True})   # the next merge fails
    assert deploy.run(priv, state, "origin/main", tests=False, sd=f, ask=f.ask, post=ok, sleep=nap) == 0
    assert where(tree) == ("main", ids[1]) and "Your branch is up to date with 'origin/main'" in git(tree, "status").stdout
    assert git(tree, "pull", "-q", "--ff-only").returncode == 0
    git(tree, "push", "-q", "origin", f"{ids[2]}:refs/heads/main")             # the merge lane's next merge, pulled
    assert git(tree, "pull", "-q", "--ff-only").returncode == 0 and where(tree) == ("main", ids[2])
    capsys.readouterr()
    assert deploy.run(priv, state, tests=False, sd=f, ask=f.ask, post=ok, sleep=nap) == 1
    out = capsys.readouterr().out.splitlines()
    assert where(tree) == ("main", ids[1]) and f.commit == ids[1]
    assert out[-3:] == [f"- main moved back to {ids[1][:7]}", "- origin/main is 1 ahead",
                        f"- a pull brings {ids[2][:7]} back to the tree"] and all(words.width(x) <= words.PHONE for x in out)
    assert "Your branch is behind 'origin/main' by 1 commit" in git(tree, "status").stdout
    assert git(tree, "pull", "-q", "--ff-only").returncode == 0 and where(tree) == ("main", ids[2])
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=ok, sleep=nap) == 1   # behind main
    assert capsys.readouterr().out.splitlines()[1] == f"- {ids[1][:7]} is not ahead of main"
    assert where(tree) == ("main", ids[2]) and len(f.restarts) == 3                   # refused: as it was found
    git(tree, "checkout", "-q", "--detach", ids[1])                                   # found detached: kept detached
    f.connected = lambda commit: True
    assert deploy.run(priv, state, ids[2], tests=False, sd=f, ask=f.ask, post=ok, sleep=nap) == 0
    assert where(tree) == ("", ids[2]) and capsys.readouterr().out.splitlines()[-1] == f"- detached at {ids[2][:7]}"


def test_every_way_out_that_deploys_nothing_leaves_the_branch_where_it_was(tmp_path, capsys):
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    assert open('f.txt').read() != '1\\n'\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    f = Fake(tree)
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=f.wall) == 1   # tests fail
    assert where(tree) == ("main", ids[0])
    f.rebuilding = True
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert where(tree) == ("main", ids[0]) and f.restarts == []                       # gave up at the cap
    assert "Your branch is behind 'origin/main' by 1 commit" in git(tree, "status").stdout


def test_after_the_move_the_proof_checks_the_unit_runs_from_its_file(tmp_path):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f = Fake(tree)
    props = {"FragmentPath": "/run/user/1000/systemd/transient/yerkd-fake.service", "Type": "simple"}
    f.show = lambda prop: props.get(prop, "")                       # a transient unit still loaded
    ok, lines = deploy.prove(state, f, f.ask, {"example-room"}, ids[0], 0, nap, "/u/yerkd-fake.service")
    assert not ok and lines[-1] == f"{words.NOT_DONE} unit runs from its file"
    props.update(FragmentPath="/u/yerkd-fake.service", Type="notify")
    ok, lines = deploy.prove(state, f, f.ask, {"example-room"}, ids[0], 0, nap, "/u/yerkd-fake.service")
    assert ok and lines[-1] == f"{words.DONE} unit runs from its file"


def test_a_rollback_goes_while_a_person_writes_and_one_a_rebuild_holds_to_the_cap_says_why_and_leaves_the_tree_on_what_runs(tmp_path, capsys):
    for rebuild in (False, True):
        (sub := tmp_path / str(rebuild)).mkdir()
        tree, ids = repo(sub)
        priv, state = layer(sub, tree)
        f = Fake(tree, connected=lambda commit, bad=ids[1]: commit != bad)      # the planted commit never connects
        real = f.restart

        def restart(f=f, real=real, rebuild=rebuild, state=state):              # a person writes while it runs, and its turn with it;
            led, f.busy = Ledger(state / "ledger.sqlite"), True                 # or a memory index rebuild begins
            led.inbound_add(f"m{len(f.restarts)}", "example-room", "discord", "owner", 2)
            f.rebuilding = rebuild
            return real()
        f.restart = restart
        code = deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap)
        out = capsys.readouterr().out.splitlines()
        if not rebuild:                                                        # the rollback waits for no turn and no message
            assert code == 1 and f.restarts == [ids[1], ids[0]] and where(tree) == ("main", ids[0])
            assert f"{words.DONE} rolled back to {ids[0][:7]}" in out
            assert rows(state) == [("deploy", ids[0], ids[1], "proof failed", 1), ("rollback", ids[1], ids[0], "proven", 1)]
            continue
        assert code == 2 and f.restarts == [ids[1]] and where(tree) == ("main", ids[1])   # 2: what runs is a commit no proof
        never = out.index(f"{words.NOT_DONE} rollback to {ids[0][:7]} never ran")          # passed, the tree on it
        assert out[never + 1:] == [f"{words.PLAIN} waited {words.span(0.3)} and gave up", f"{words.PLAIN} {words.REBUILDING}"]
        assert not [x for x in out if "rollback" in x and "failed its proof" in x]
        # m0 landed during the restart's own call and is still open after it: a turn the restart left open (fix 6)
        assert rows(state) == [("deploy", ids[0], ids[1], "proof failed", 1), ("rollback", ids[1], ids[0], "gave up", 0)]


def test_no_restart_while_the_memory_index_rebuilds_and_status_says_so(tmp_path, capsys):
    proc = tmp_path / "proc"
    (proc / "4242").mkdir(parents=True)
    (proc / "4242" / "cmdline").write_bytes(b"/v/bin/python\x00-m\x00yerk_ai.memindex\x00--rebuild\x00")
    (tmp_path / "ystate").mkdir()
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path / "ystate")
    y.rebuild_running = functools.partial(gates.rebuild_running, proc)   # a planted rebuild, as the restart gate reads
    assert asyncio.run(y.status_now({}))["rebuilding"] is True
    (proc / "4242" / "cmdline").write_bytes(b"/v/bin/python\x00-m\x00yerk_ai.memindex\x00")
    assert asyncio.run(y.status_now({}))["rebuilding"] is False
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f = Fake(tree)
    plain = f.ask
    f.ask = lambda st: {**plain(st), "rebuilding": True}
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[:3] == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} waited {words.span(0.3)} and gave up",
                       f"{words.PLAIN} {words.REBUILDING}"]
    assert f.restarts == [] and where(tree) == ("main", ids[0]) and [r[3] for r in rows(state)] == ["gave up"]


def planted_proc(tmp_path, cgroup, cmdline=b"/v/bin/python\x00-m\x00yerk_ai.daemon\x00--console\x00r\x00"):
    """A /proc with this process's pid (the one yerkd.json names in `layer`) in `cgroup`."""
    p = tmp_path / "proc" / str(os.getpid())
    p.mkdir(parents=True, exist_ok=True)
    (p / "cgroup").write_text(cgroup)
    (p / "cmdline").write_bytes(cmdline)
    return tmp_path / "proc"


def test_with_no_deploy_unit_the_unit_comes_from_the_pid_and_the_card_names_it(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree, unit="")                       # no [deploy] unit, as tonight
    f, made = Fake(tree), []
    f.show = lambda prop: str(os.getpid()) if prop == "MainPID" else ""   # yerkd is the unit's main process

    def make(name):
        made.append(name)
        f.unit = name
        return f
    uid = os.getuid()
    manager = f"/user.slice/user-{uid}.slice/user" + chr(64) + f"{uid}.service"   # spelled out: test_scrub reads x@y.z as an email
    leaf = f"0::{manager}/app.slice/yerkd-found.service\n"
    proc = planted_proc(tmp_path, f"4:memory:{manager}\n" + leaf)     # a hybrid v1 line above the unit: skipped
    code = deploy.run(priv, state, ids[1], tests=False, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, proc=proc,
                      systemd=make)
    out = capsys.readouterr().out.splitlines()
    assert code == 0 and made == ["yerkd-found"] * 2 and out[1] == f"{words.PLAIN} unit yerkd-found, from its pid"   # its MainPID, then the deploy
    assert f.restarts == [ids[1]] and Ledger(state / "ledger.sqlite").rows(1, "deploys")[0]["unit"] == "yerkd-found"
    for cgroup, cmdline in (("0::/user.slice/user-1000.slice/session-2.scope\n", None),          # a terminal's
                            (leaf, b"/usr/bin/sleep\x00infinity\x00")):                          # a reused pid
        proc = planted_proc(tmp_path, cgroup, *([cmdline] if cmdline else []))
        assert deploy.run(priv, state, ids[2], tests=False, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap,
                          proc=proc, systemd=make) == 1
        assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed",
                                                        f"{words.PLAIN} no unit found: set [deploy] unit"]
    assert made == ["yerkd-found"] * 2 and f.restarts == [ids[1]] and where(tree) == ("main", ids[1])   # nothing touched
    assert [(r[3], r[0]) for r in rows(state)][1:] == [("refused", "deploy")] * 2


class Unit(deploy.Systemd):
    """systemd for `--unit`: the bus as busctl prints it, a stop that stops, a start that loads the
    tree's commit from the file, back() that puts the transient unit back; `fault` is the step that
    fails once ("argv": the bus has no such unit, as tonight; else a systemctl verb that times out)."""
    def __init__(self, tree, home, fault=""):
        super().__init__("yerkd-fake")
        self.tree, self.home, self.fault, self.up, self.file, self.log = tree, home, fault, True, "", []
        self.commit = deploy.head(tree)

    def busctl(self, prop):
        return "" if self.fault == "argv" else {
            "ExecStart": 'a(sasbttttuii) 1 "/v/bin/python" 3 "/v/bin/python" "-m" "yerk_ai.daemon" false 0 0 0 0 0 0 0\n',
            "Environment": 'as 1 "YERK_STATE=/s"\n'}[prop]

    def ctl(self, *args):
        self.log.append(args[0])
        if self.fault == args[0]:
            self.fault = ""
            raise subprocess.TimeoutExpired(["systemctl", *args], 180)
        if args[0] == "stop":
            self.up = False
        if args[0] in ("start", "restart"):
            self.up, self.commit = True, deploy.head(self.tree)
            self.file = str(self.home / "yerkd-fake.service") if args[0] == "start" else self.file
        shown = {"FragmentPath": self.file, "Type": "notify" if self.file else "simple", "WorkingDirectory": "/code"}
        out = shown.get(args[2], "") if args[0] == "show" else ("active" if self.up else "inactive")
        return subprocess.CompletedProcess(args, 0, out, "")

    def back(self, was):
        self.log.append("back")
        os.rename(was["file"], was["file"] + ".failed")
        self.up, self.commit, self.file = True, deploy.head(self.tree), ""
        return True

    def ask(self, state):
        return {"rooms": [{"room": "example-room", "busy": False, "waiting": 0, "since": None}], "commit": self.commit,
                "connected": True} if self.up else None


def test_a_fault_before_the_stop_refuses_and_one_after_it_or_in_the_proof_rolls_back(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    (tree / "units").mkdir()                                           # untracked: the tree stays clean
    shutil.copy(deploy.REPO / "units" / "yerkd.service", tree / "units")
    home, ok = tmp_path / "units", (lambda p: {"ok": True})
    u = Unit(tree, home, "argv")                                       # tonight's IndexError, before any stop
    assert deploy.run(priv, state, ids[1], tests=False, unit_file=True, sd=u, ask=u.ask, post=ok, sleep=nap, home=home) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} IndexError in argv",
                                                    f"{words.PLAIN} nothing was stopped", f"{words.PLAIN} fast tests skipped"]
    assert "stop" not in u.log and (u.up, u.commit) == (True, ids[0]) and where(tree) == ("main", ids[0])
    assert rows(state)[-1] == ("deploy", ids[0], ids[1], "fault", 0) and not list(home.glob("*.service"))
    u = Unit(tree, home, "daemon-reload")                              # the move, after its stop
    assert deploy.run(priv, state, ids[1], tests=False, unit_file=True, sd=u, ask=u.ask, post=ok, sleep=nap, home=home) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[:3] == [f"{words.NOT_DONE} {ids[1][:7]} broke off, not proven", f"{words.PLAIN} fast tests skipped",
                       f"{words.NOT_DONE} TimeoutExpired in ctl"] and f"{words.DONE} rolled back to {ids[0][:7]}" in out
    assert u.log.count("back") == 1 and (u.up, u.commit, u.file) == (True, ids[0], "") and where(tree) == ("main", ids[0])
    assert rows(state)[-2:] == [("deploy", ids[0], ids[1], "fault", None), ("rollback", ids[1], ids[0], "proven", 0)]   # not counted
    u = Unit(tree, home, "is-active")                                  # the proof, after the move
    assert deploy.run(priv, state, ids[1], tests=False, unit_file=True, sd=u, ask=u.ask, post=ok, sleep=nap, home=home) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[2] == f"{words.NOT_DONE} TimeoutExpired in ctl" and f"{words.DONE} running {ids[0][:7]}" in out
    assert u.log.count("back") == 1 and (u.up, u.commit) == (True, ids[0]) and where(tree) == ("main", ids[0])
    assert rows(state)[-2:] == [("deploy", ids[0], ids[1], "fault", 0), ("rollback", ids[1], ids[0], "proven", 0)]
    f = Fake(tree)                                                     # a plain restart that raises: maybe stopped
    real, calls = f.restart, []

    def restart():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("the bus did not answer")
        return real()
    f.restart = restart
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=ok, sleep=nap) == 1
    assert f"{words.NOT_DONE} OSError in restart" in capsys.readouterr().out.splitlines()
    assert f.commit == ids[0] and rows(state)[-2:] == [("deploy", ids[0], ids[1], "fault", None),   # not counted
                                                       ("rollback", ids[1], ids[0], "proven", 0)]


def test_a_row_left_open_long_before_the_deploy_is_not_a_turn_it_cut(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    led, f = Ledger(state / "ledger.sqlite"), Fake(tree)
    led.inbound_add("left", "example-quiet", "discord", "owner", 2)      # a crash's leftover, 30 min old
    led.inbound_set("left", state="running", received=time.time() - 1800)
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    assert f"{words.PLAIN} no turn cut" in capsys.readouterr().out.splitlines()
    assert rows(state) == [("deploy", ids[0], ids[1], "proven", 0)]


def test_a_failed_rollback_exits_2_and_the_morning_diff_names_every_deploy_not_proven(tmp_path, capsys, monkeypatch):
    noon(monkeypatch)                                                  # the diff a minute on stays on the rows' day
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f = Fake(tree, connected=lambda commit: False)                     # neither commit ever connects
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": False}, sleep=nap) == 2
    assert f"{words.NOT_DONE} rollback to {ids[0][:7]} failed its proof" in capsys.readouterr().out.splitlines()
    led, accounts, cool = Ledger(state / "ledger.sqlite"), load_accounts(priv / "accounts.toml"), Cooldowns(state / "c.json")
    led.deploy(kind="deploy", unit="u", before=ids[0], after=ids[2], outcome="proven", cut=0)
    live, now = {"units": [], "started": time.time() - 86400}, time.time() + 60
    lines, stamp = morning.build(priv, state, accounts, cool, led, live, now)
    at = [words.clock(float(d["at"]), now) for d in led.deploys(0)]
    want = [f"{words.NOT_DONE} deploy {ids[1][:7]}: proof failed, {at[0]}",
            f"{words.NOT_DONE} rollback {ids[0][:7]}: proof failed, {at[1]}"]
    assert [x for x in lines if " deploy " in x or " rollback " in x] == want and lines[1:3] == want   # new: on top
    assert lines[0] == f"{words.NOT_DONE} morning: 3 new since the last diff" and all(words.width(x) <= words.PHONE for x in want)   # no curate run yet; a doctor never run is none
    (state / "morning").mkdir()
    (state / "morning" / "last.json").write_text(json.dumps(stamp))
    again, _ = morning.build(priv, state, accounts, cool, led, live, now + 60)
    assert again[0] == f"{words.PLAIN} morning: nothing new, 3 known" and sum(x in want for x in again) == 2   # said once
    later, _ = morning.build(priv, state, accounts, cool, led, live, now + 86400)
    assert not [x for x in later if " rollback " in x]                                    # the last 24 hours only


def test_a_unit_whose_main_process_is_not_yerkd_is_refused_and_a_named_unit_wins_over_the_pid(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree, unit="")
    f, made, main = Fake(tree), [], {"pid": "1"}                       # the host unit's own program: a tmux, a gateway
    f.show = lambda prop: main["pid"] if prop == "MainPID" else ""

    def make(name):
        made.append(name)
        f.unit = name
        return f
    uid, ok = os.getuid(), (lambda p: {"ok": True})
    manager = f"/user.slice/user-{uid}.slice/user" + chr(64) + f"{uid}.service"
    proc = planted_proc(tmp_path, f"0::{manager}/app.slice/host.service\n")      # yerkd started inside it
    assert deploy.run(priv, state, ids[1], tests=False, ask=f.ask, post=ok, sleep=nap, proc=proc, systemd=make) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed",
                                                    f"{words.PLAIN} no unit found: set [deploy] unit"]
    assert made == ["host"] and f.restarts == [] and where(tree) == ("main", ids[0])   # its MainPID asked, nothing restarted
    main["pid"] = str(os.getpid())                                     # yerkd the main process, of the system manager's unit
    proc = planted_proc(tmp_path, "0::/system.slice/host.service\n")
    assert deploy.run(priv, state, ids[1], tests=False, ask=f.ask, post=ok, sleep=nap, proc=proc, systemd=make) == 1
    assert capsys.readouterr().out.splitlines()[1] == f"{words.PLAIN} no unit found: set [deploy] unit"
    assert made == ["host"] and f.restarts == []
    conf = priv / "yerkd.toml"                                         # a named unit, the pid in another findable one
    conf.write_text(conf.read_text().replace('unit = ""', 'unit = "yerkd-named"'))
    proc = planted_proc(tmp_path, f"0::{manager}/app.slice/yerkd-other.service\n")
    assert deploy.run(priv, state, ids[1], tests=False, ask=f.ask, post=ok, sleep=nap, proc=proc, systemd=make) == 0
    out = capsys.readouterr().out.splitlines()
    assert made == ["host", "yerkd-named"] and f.restarts == [ids[1]] and not [x for x in out if "from its pid" in x]
    assert Ledger(state / "ledger.sqlite").rows(1, "deploys")[0]["unit"] == "yerkd-named"


def test_a_fault_in_the_wait_or_the_open_rows_read_refuses_and_puts_the_tree_back(tmp_path, capsys, monkeypatch):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f = Fake(tree)
    for at, name in ((deploy, "quiet"), (Ledger, "inbound_open")):     # the wait's look, then settle's own read
        real, once = getattr(at, name), []

        def locked(*a, real=real, once=once, **k):
            if not once:
                once.append(1)
                raise sqlite3.OperationalError("database is locked")
            return real(*a, **k)
        with monkeypatch.context() as m:
            m.setattr(at, name, locked)
            assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
        assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed",
                                                        f"{words.PLAIN} OperationalError in locked",
                                                        f"{words.PLAIN} nothing was stopped", f"{words.PLAIN} fast tests skipped"]
        assert once and f.restarts == [] and where(tree) == ("main", ids[0])          # the checkout put back
    assert rows(state) == [("deploy", ids[0], ids[1], "fault", 0)] * 2


def test_ctrl_c_in_the_wait_stops_nothing_and_in_the_proof_rolls_back_then_exits_130(tmp_path, capsys, monkeypatch):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f = Fake(tree)
    f.rebuilding = True                                                # the index rebuilds: Ctrl-C lands in the wait

    def ctrl_c(_s):
        raise KeyboardInterrupt
    try:
        code = deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=ctrl_c)
    except KeyboardInterrupt:
        code = "a traceback"
    assert code == 130 and f.restarts == [] and where(tree) == ("main", ids[0])
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} KeyboardInterrupt in ctrl_c",
                                                    f"{words.PLAIN} nothing was stopped", f"{words.PLAIN} fast tests skipped"]
    f.rebuilding, real, calls = False, deploy.prove, []

    def prove(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise KeyboardInterrupt                                    # after the restart, before any check
        return real(*a, **k)
    monkeypatch.setattr(deploy, "prove", prove)
    try:
        code = deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap)
    except KeyboardInterrupt:
        code = "a traceback"
    out = capsys.readouterr().out.splitlines()
    assert code == 130 and f.restarts == [ids[1], ids[0]] and f.commit == ids[0] and where(tree) == ("main", ids[0])
    assert out[:4] == [f"{words.NOT_DONE} {ids[1][:7]} broke off, not proven", f"{words.PLAIN} fast tests skipped",
                       f"{words.NOT_DONE} KeyboardInterrupt in prove", f"{words.PLAIN} no turn cut"]
    assert f"{words.DONE} rolled back to {ids[0][:7]}" in out
    assert rows(state)[-2:] == [("deploy", ids[0], ids[1], "fault", 0), ("rollback", ids[1], ids[0], "proven", 0)]


def test_sigterm_or_sighup_in_the_proof_rolls_back_as_ctrl_c_does_and_the_handlers_come_back(tmp_path, capsys):
    for sig in (signal.SIGTERM, signal.SIGHUP):
        (tmp_path / sig.name).mkdir()
        tree, ids = repo(tmp_path / sig.name)
        priv, state = layer(tmp_path / sig.name, tree)
        f, hits, sent = Fake(tree), [], []
        plain = f.ask

        def ask(st, f=f, plain=plain, sent=sent, sig=sig):            # the first check after the restart: the signal
            if f.restarts and not sent:
                sent.append(sig)
                os.kill(os.getpid(), sig)
            return plain(st)
        f.ask = ask

        def mine(*a, hits=hits):                                       # the test's own: the old code left it the signal
            hits.append(a)
        before = signal.signal(sig, mine)
        try:
            code = deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap)
            assert signal.getsignal(sig) is mine                       # put back after the deploy
        finally:
            signal.signal(sig, before)
        out = capsys.readouterr().out.splitlines()
        assert sent == [sig] and hits == [] and code == 130 and f.restarts == [ids[1], ids[0]] and f.commit == ids[0]
        assert out[2].startswith(f"{words.NOT_DONE} {sig.name} in ") and f"{words.DONE} rolled back to {ids[0][:7]}" in out
        assert rows(state) == [("deploy", ids[0], ids[1], "fault", 0), ("rollback", ids[1], ids[0], "proven", 0)]


def test_the_row_is_written_before_the_restart_so_a_sigkill_there_leaves_one_the_morning_diff_names(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f, seen = Fake(tree), []
    led, accounts, cool = Ledger(state / "ledger.sqlite"), load_accounts(priv / "accounts.toml"), Cooldowns(state / "c.json")
    live, real = {"units": [], "started": time.time() - 86400}, f.restart

    def restart():                                                     # a SIGKILL here leaves what the ledger holds now
        seen.append((rows(state), morning.build(priv, state, accounts, cool, led, live, time.time() + 60)[0]))
        return real()
    f.restart = restart
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    (during, diff), = seen
    assert during == [("deploy", ids[0], ids[1], "begun", None)]
    assert [x for x in diff if x.startswith(f"{words.NOT_DONE} deploy {ids[1][:7]}: begun")]
    assert rows(state) == [("deploy", ids[0], ids[1], "proven", 0)]                # the same row, set after the proof


def test_a_row_that_cannot_be_written_never_skips_the_rollback_and_a_deploy_without_one_never_restarts(
        tmp_path, capsys, monkeypatch):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f, real, lock = Fake(tree, connected=lambda commit: commit != ids[1]), Ledger.deploy, {"outcome": "proof failed"}

    def deploy_row(self, *a, **k):                                     # the ledger locked when that row is written
        if k.get("outcome") == lock["outcome"]:
            raise sqlite3.OperationalError("database is locked")
        return real(self, *a, **k)
    monkeypatch.setattr(Ledger, "deploy", deploy_row)
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    got = capsys.readouterr()
    out = got.out.splitlines()
    assert f.restarts == [ids[1], ids[0]] and f.commit == ids[0] and where(tree) == ("main", ids[0])   # rolled back
    assert f"{words.NOT_DONE} deploy outcome not in the ledger" in out and f"{words.DONE} rolled back to {ids[0][:7]}" in out
    assert got.err.splitlines() == ["deploy: the deploy row was not written: OperationalError in deploy_row"]
    assert rows(state) == [("deploy", ids[0], ids[1], "begun", None), ("rollback", ids[1], ids[0], "proven", 0)]
    lock["outcome"] = "begun"                                          # no row before the restart: no restart
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed",
                                                    f"{words.PLAIN} OperationalError in deploy_row",
                                                    f"{words.PLAIN} nothing was stopped", f"{words.PLAIN} fast tests skipped"]
    assert f.restarts == [ids[1], ids[0]] and where(tree) == ("main", ids[0]) and rows(state)[-1][3] == "fault"


def test_when_the_restart_or_the_cut_count_raised_the_card_says_the_cut_was_not_counted(tmp_path, capsys, monkeypatch):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f = Fake(tree)
    real, calls = f.restart, []

    def restart():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("the bus did not answer")
        return real()
    f.restart = restart
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[2:4] == [f"{words.NOT_DONE} OSError in restart", f"{words.NOT_DONE} turns cut: not counted"]
    assert out.count(f"{words.PLAIN} no turn cut") == 1 and out.index(f"{words.PLAIN} no turn cut") > 4   # the rollback's
    assert rows(state) == [("deploy", ids[0], ids[1], "fault", None), ("rollback", ids[1], ids[0], "proven", 0)]
    real_cut, counts = deploy.cut, []

    def cut(*a, **k):                                                  # the ledger locked when the cut is counted
        counts.append(1)
        if len(counts) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real_cut(*a, **k)
    monkeypatch.setattr(deploy, "cut", cut)
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[2:4] == [f"{words.NOT_DONE} OperationalError in cut", f"{words.NOT_DONE} turns cut: not counted"]
    assert rows(state)[-2:] == [("deploy", ids[0], ids[1], "fault", None), ("rollback", ids[1], ids[0], "proven", 0)]


def test_the_morning_names_no_deploy_for_the_turns_it_cut_and_a_cut_message_with_no_answer_as_a_dead_turn(tmp_path, monkeypatch):
    """A reply a restart cut is picked up again, so a proven deploy that cut two is no row, its two messages answered; one of them
    still open twenty minutes on is a dead turn, its row saying how many a restart cut, whole in two phone lines. One not proven
    is red as it was, with no word of what it cut."""
    noon(monkeypatch)                                                  # the diff a minute on stays on the rows' day
    priv, state, accounts, cool = dead_layer(tmp_path)
    led, live = Ledger(state / "ledger.sqlite"), {"units": [], "started": time.time() - 86400}

    def diff(now):
        lines, stamp = morning.build(priv, state, accounts, cool, led, live, now)
        assert all(words.width(x) <= words.PHONE for line in lines for x in line.split("\n"))
        return ([x for x in lines if " deploy " in x or " rollback " in x or "dead turns" in x],
                [x for x in stamp["findings"] if x.startswith(("dead", "deploy"))])
    for mid in ("m1", "m2"):                                           # the one turn of each of two messages, cut at the stop
        message(led, mid, time.time() - 30, state="running")
        assert led.cut("example-room", f"k-{mid}", "s1", time.time() - 20, {mid: 0}) == 1
    led.deploy(kind="deploy", unit="u", before="a" * 40, after="b" * 40, outcome="proven", cut=2)   # its card may be lost
    for mid in ("m1", "m2"):                                           # taken up again at the next start, and answered
        tid = led.record(room="example-room", outcome="ok", turn_key=f"n-{mid}", inbound=mid)
        led.inbound_set(mid, state="answered", cut_turn=None, turn_id=tid)
        led.delivery_plan(f"n-{mid}:0", "example-room", "reply", "hi", mid)
        led.delivery_set(f"n-{mid}:0", state="sent", message_id=f"r-{mid}")
    assert diff(time.time() + 60) == ([f"{words.PLAIN} dead turns: none in 24h"], [])
    at = time.time() - 1200                                            # one no start took up, open twenty minutes on
    message(led, "m3", at, state="running")
    assert led.cut("example-room", "k-m3", "s1", at + 5, {"m3": 0}) == 1
    when = words.clock(at, time.time())
    dead = f"{words.NOT_DONE} dead turns: 1, example-room,\nlast {when}, 1 cut by a restart"
    assert diff(time.time()) == ([dead], ["dead m3"])
    message(led, "m4", at + 60, room="a-room-with-a-name-past-any-line", state="failed")      # one more, cut by nothing
    assert diff(time.time())[0] == [f"{words.NOT_DONE} dead turns: 2, 2 rooms,\nlast {words.clock(at + 60, time.time())}, 1 cut by a restart"]
    led.inbound_set("m3", room="a-room-with-a-name-past-any-line")     # a long name gives way on the first line, the clause never
    assert diff(time.time())[0] == [f"{words.NOT_DONE} dead turns: 2, a-room-with-a-na...,\nlast {words.clock(at + 60, time.time())}, 1 cut by a restart"]
    for mid in ("m3", "m4"):
        led.inbound_set(mid, state="ignored")
    led.deploy(kind="deploy", unit="u", before="b" * 40, after="c" * 40, outcome="proof failed", cut=1)
    led.deploy(kind="rollback", unit="u", before="c" * 40, after="b" * 40, outcome="proven", cut=0)  # clean: not named
    now = time.time() + 60
    at = words.clock(float(led.deploys(0)[1]["at"]), now)
    assert diff(now)[0] == [f"{words.NOT_DONE} deploy ccccccc: proof failed, {at}", f"{words.PLAIN} dead turns: none in 24h"]


def test_with_no_status_before_the_deploy_the_proof_wants_every_room_in_rooms_toml(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    rt = priv / "rooms.toml"
    rt.write_text(rt.read_text().replace("discord:CHANNEL_ID", "discord:1001", 1).replace("discord:CHANNEL_ID", "discord:1002"))
    (state / "yerkd.json").write_text(json.dumps({"pid": 2 ** 30, "port": 1}))     # stopped: nothing answers
    f = Fake(tree)
    real = f.restart

    def restart():                                                    # a start writes its pid, as yerkd does
        (state / "yerkd.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
        return real()
    f.restart = restart
    serves = lambda commit: ["example-room"] + ([] if commit == ids[1] else ["example-quiet"])   # noqa: E731
    f.ask = lambda st: {"rooms": [{"room": r, "busy": False, "waiting": 0, "since": None} for r in serves(f.commit)],
                        "commit": f.commit, "connected": True}
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out = capsys.readouterr().out.splitlines()                        # ids[1] serves one room fewer
    assert out[0] == f"{words.NOT_DONE} {ids[1][:7]} failed its proof" and f"{words.NOT_DONE} rooms served: 1 of 2" in out
    assert f"{words.DONE} rooms served: 2 of 2" in out and f.commit == ids[0]


def test_t3_the_finder_reads_the_units_name_wherever_it_stands_in_the_path(tmp_path):
    """yerkd sits in a group under its unit's (units/yerkd.service, DelegateSubgroup=daemon), and in the unit's own on an older
    systemd: the unit is the first service under this user's manager, its path's last part or not. A yerkd a system unit runs, or one
    in a terminal of its own, is in no unit of theirs, and systemd is asked nothing."""
    (tmp_path / "yerkd.json").write_text(json.dumps({"pid": os.getpid()}))
    uid, asked = os.getuid(), []
    app = f"/user.slice/user-{uid}.slice/user" + chr(64) + f"{uid}.service/app.slice"

    def found(path, pid=os.getpid()):
        asked.clear()
        return deploy.unit_of(tmp_path, planted_proc(tmp_path, f"0::{path}\n"), lambda u: asked.append(u) or str(pid)), list(asked)
    for path in (f"{app}/yerkd-test.service/daemon", f"{app}/yerkd-test.service", f"{app}/a.slice/yerkd-test.service/daemon",
                 f"{app}/yerkd-test.service/room-b.service"):
        assert found(path) == ("yerkd-test", ["yerkd-test"]), path
        assert found(path, 1) == ("", ["yerkd-test"]), path              # a child of the unit's own program: never that unit
    for path in ("/system.slice/yerkd-test.service/daemon", f"{app}/yerkd-test.scope", f"{app}/.service", "/"):
        assert found(path) == ("", []), path


def test_t5_the_unit_hands_yerkd_a_memory_group_of_its_own_and_no_line_on_the_unit_slows_it_with_its_rooms():
    text = (deploy.REPO / "units" / "yerkd.service").read_text()
    said = dict(x.split("=", 1) for x in text.splitlines() if "=" in x and not x.startswith("#"))
    assert (said.get("Delegate"), said.get("DelegateSubgroup"), said.get("OOMPolicy")) == ("memory pids", "daemon", "continue")
    assert "MemoryHigh" not in said and (said["MemoryMax"], said["WatchdogSec"]) == ("8G", "30")
    from yerk_ai import cgroups
    assert cgroups.DAEMON == said["DelegateSubgroup"]                    # the name yerkd knows its own group by


def test_2t4_the_unit_starts_yerkd_under_every_room_in_the_kernels_order_of_a_kill():
    """At the unit's own ceiling the kernel takes a process of a room's, whose steps are 200 and 300 (cgroups.JOIN and COMMAND), and
    not yerkd with every room: systemd would start it at 200, where the largest goes, and that was yerkd."""
    text = (deploy.REPO / "units" / "yerkd.service").read_text()
    assert re.findall(r"(?m)^OOMScoreAdjust=(.*)$", text) == ["100"]
    assert text.index("[Service]") < text.index("\nOOMScoreAdjust=") < text.index("[Install]")


def test_a_rooms_own_ceiling_is_far_above_an_open_rooms_need_and_met_before_the_units():
    """The lines a room gets with nothing set (cgroups.LIMITS): none that slows it, a ceiling well above what one open at rest holds;
    and one room at its ceiling is half the unit's at most, the hard one, for a leak only."""
    from yerk_ai import cgroups
    text = (deploy.REPO / "units" / "yerkd.service").read_text()
    unit = {"K": 1 << 10, "M": 1 << 20, "G": 1 << 30}

    def size(key):
        v = re.search(rf"(?m)^{key}=(\d+)([KMG])$", text)
        return int(v[1]) * unit[v[2]] if v else 0
    room = cgroups.limits({})
    assert "memory.high" not in room and "MemoryHigh" not in re.findall(r"(?m)^(\w+)=", text)
    assert room["memory.max"] >= ((100 + 5 * 307) << 20) + (1 << 30)   # over what yerkd and five open rooms were read at, for one room
    assert size("MemoryMax") >= 2 * room["memory.max"] > 0             # the hard ceiling is for a leak only


def test_ready_goes_out_only_once_the_port_listens(tmp_path):
    sent, flag = [], {"up": False}
    b = beat.Beat(Ledger(tmp_path / "l.sqlite"), tmp_path / "stalls", send=lambda m: sent.append((time.monotonic(), m)) or True)

    async def go():
        t0 = time.monotonic()
        ticker = asyncio.create_task(b.tick(lambda: flag["up"]))
        await asyncio.sleep(0.3)
        flag["up"], flag["at"] = True, time.monotonic()
        await asyncio.sleep(0.2)
        ticker.cancel()
        return t0
    asyncio.run(go())
    assert [m for _, m in sent] == ["READY=1"] and sent[0][0] >= flag["at"]


def test_the_stall_row_says_how_long_the_loop_was_held_and_one_log_line_says_it(tmp_path, caplog):
    """A hold under beat.LIMIT leaves a line with its length, no dump and no row; one past it, held until the beat has taken
    its dump, one row that says how long and a line with the length and where the loop was. Each hold starts once the beat's
    probe is out and each figure lies between instants read around it: no fixed wait, no bound on a real duration."""
    dumps = tmp_path / "stalls"
    dumps.mkdir()                                         # where the beat writes its dump, read by os.listdir alone
    b = beat.Beat(Ledger(tmp_path / "l.sqlite"), dumps)

    def said():
        return [r.getMessage() for r in caplog.records if r.getMessage().startswith("stall:")]

    def waited(cond, what):                               # on the loop's thread, never yielding: no probe of the box's own
        end = time.monotonic() + 20                       # is ever held between the test's holds, and none is answered
        while not cond():
            assert time.monotonic() < end, f"no {what} in 20 s"
            time.sleep(0.001)

    async def answered(a0):                               # seconds since the probe, read once the loop has answered it
        end = time.monotonic() + 20
        await asyncio.sleep(0)                            # one pass of the loop: the probe's answer runs in it
        while b.asked == a0:                              # more only if the beat's thread had not queued it yet
            assert time.monotonic() < end, "the probe was never answered"
            await asyncio.sleep(0.001)
        return time.monotonic() - a0

    async def go():
        ticker = asyncio.create_task(b.tick())
        await asyncio.sleep(0)                            # one pass: the tick has sent its probe and started the watch
        for _ in range(5):                                # a hold under the limit: a log line, no dump, no row
            waited(lambda: b.asked, "probe out")          # a hold starts once a probe is out: the instant the beat counts from
            a0, n, r = b.asked, len(said()), len(b.ledger.stalls(0))
            time.sleep(0.4)
            lo = time.monotonic() - a0
            hi = await answered(a0)
            waited(lambda: len(said()) > n, "line for the short hold")
            if hi < beat.LIMIT:                           # else the box itself held it that long: not the case under test
                break
        else:
            pytest.fail(f"5 short holds of 0.4 s, each lasted past beat.LIMIT ({beat.LIMIT} s): none was the case under test")
        waited(lambda: b.asked, "probe out")              # a hold past the limit: until the dump, 50 ms past LIMIT at least
        a1, n1, r1, d = b.asked, len(said()), len(b.ledger.stalls(0)), str(dumps)
        k, end, seen = len(os.listdir(d)), time.monotonic() + 20, (0.0, 0.0)
        while (not seen[0] or time.monotonic() - a1 < beat.LIMIT + 0.05) and time.monotonic() < end:   # C calls in go
            if not seen[0] and len(os.listdir(d)) > k:    # the dump, first seen: how far into the hold, and the time of day
                seen = (time.monotonic() - a1, time.time())
            time.sleep(0.005)
        lo1 = time.monotonic() - a1
        hi1 = await answered(a1)
        waited(lambda: len(said()) > n1 and len(b.ledger.stalls(0)) > r1, "line and row for the long hold")
        waited(lambda: b.asked, "probe out")              # out only once the pass that said the hold has written all it writes
        lines, rows_ = said()[n:], b.ledger.stalls(0)[r:]
        for _ in range(5):                                # said once: a probe answered at once after it leaves no line and no row
            a2, n2, r2 = b.asked, len(said()), len(b.ledger.stalls(0))
            quick = await answered(a2)
            waited(lambda: b.asked not in (0.0, a2), "probe out")   # the next one: the pass over that answer has ended
            if quick < beat.STALL:                        # else the box itself held it past STALL: a line of its own, not the case
                break
        else:
            pytest.fail(f"5 probes answered at once, each took past beat.STALL ({beat.STALL} s): none was the case under test")
        again = (len(said()) - n2, len(b.ledger.stalls(0)) - r2)
        ticker.cancel()
        return (lo, hi), (lo1, hi1), lines, rows_, seen, again
    with caplog.at_level(logging.WARNING, logger="yerk.beat"):
        (lo, hi), (lo1, hi1), lines, rows_, seen, again = asyncio.run(go())
    ms = [int(x.split(" for ")[1].split()[0]) for x in lines]
    assert len(lines) == 2 and len(rows_) == 1, (lines, rows_)                   # from the short hold on: two lines, one row
    assert lo * 1000 - 0.5 <= ms[0] <= hi * 1000 + 0.5 and lines[0] == f"stall: the event loop was blocked for {ms[0]} ms", (lo, hi, lines)
    assert lo1 * 1000 - 0.5 <= ms[1] <= hi1 * 1000 + 0.5, (lo1, hi1, lines)           # and the whole line, where the loop was:
    assert re.fullmatch(r"stall: the event loop was blocked for \d+ ms, in test_deploy\.py:\d+ in go", lines[1]), lines
    assert beat.LIMIT < rows_[0]["seconds"] and lo1 - 0.005 <= rows_[0]["seconds"] <= hi1 + 0.005, (lo1, hi1, rows_)
    assert seen[0] > beat.LIMIT, seen                                            # the dump: never there before the limit
    assert rows_[0]["began"] <= seen[1] - beat.LIMIT + 0.001, (seen, rows_)      # began: the probe's instant, not the dump's
    assert again == (0, 0), again                                                # and what was held is said once


def test_the_card_cuts_the_name_and_never_the_fact():
    room, now = "a-very-long-room-name-for-the-card-39ch", 10000.0
    assert len(room) == 39
    s = {"at": now, "running": True, "rooms": [{"room": room, "busy": True, "waiting": 12, "since": now - 900}],
         "units": [{"name": room, "rss_mb": 312.4, "cpu_pct": 1.25}], "workers": [],
         "jobs": [{"name": "a-job-with-a-very-long-name-indeed-yes", "next": now + 1800}],
         "accounts": [{"name": "account-number-0-with-long-name-here", "meter": {"five_hour": {"pct": 91}, "at": now - 7200},
                       "rests_until": None}], "stalls": []}
    lines = status.card(s)
    assert all(words.width(x) <= words.PHONE for x in lines), lines
    assert any(x.startswith(f"{words.NOT_DONE} a-very-") and x.endswith("...: busy 15 min, 12 waiting") for x in lines)
    assert any(x.endswith(": 312 MB, 1.2% cpu") for x in lines) and any(x.endswith(": in 30 min") for x in lines)
    assert any(x.startswith(f"{words.WORKING} account-") and x.endswith(f"... 5h {words.WARN}91%") for x in lines)
    assert any(x.endswith(f": last reading {words.ago(7200)}") for x in lines) and lines[0] == "- yerkd running: 1 room"


def dead_layer(tmp_path):
    priv, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, priv)
    state.mkdir()
    rt = priv / "rooms.toml"
    rt.write_text(rt.read_text().replace("[rooms.example-quiet]\n", "[rooms.example-quiet]\nrole = \"machine\"\n"))
    return priv, state, load_accounts(priv / "accounts.toml"), Cooldowns(state / "cooldowns.json")


def message(led, mid, at, room="example-room", sender="owner", state="answered"):
    led.inbound_add(mid, room, "discord", sender, 2)
    led.inbound_set(mid, received=at, state=state)


def test_dead_turns_are_found_from_the_message_and_a_changed_set_alerts_once(tmp_path):
    priv, state, accounts, cool = dead_layer(tmp_path)
    led, t = Ledger(state / "ledger.sqlite"), NOW - 3600
    message(led, "a", t)                                              # answered: a reply part under its turn's key
    tid = led.record(room="example-room", outcome="ok", turn_key="k1", inbound="a")
    led.inbound_set("a", turn_id=tid)
    led.delivery_plan("k1:0", "example-room", "reply", "hi", "a")
    led.delivery_set("k1:0", state="sent", message_id="r1")
    message(led, "b", t + 60)                                         # a visible notice for it, no turn
    led.outbound(room="example-room", channel="c", kind="notice", message_id="n1", chars=5, inbound="b")
    message(led, "c", t + 120, state="failed")                        # a turn that posted nothing
    led.inbound_set("c", turn_id=led.record(room="example-room", outcome="failed", turn_key="k2", inbound="c"))
    message(led, "d", t + 180, room="example-quiet", state="received")   # never taken
    message(led, "e", t + 240, sender="yerk")                        # the harness's own
    message(led, "f", t + 300, state="ignored")                      # deleted by its sender
    message(led, "g", NOW - 60, state="running")                     # still inside its ten minutes
    message(led, "h", NOW - 2 * 86400)                               # older than a day
    led.outbound(room="example-room", channel="c", kind="progress", message_id="p1", chars=5, inbound="c")
    assert [d["message_id"] for d in led.dead_turns(NOW - 86400, NOW - 600)] == ["c", "d"]
    live = {"units": [], "started": NOW - 3 * 86400}
    lines, stamp = morning.build(priv, state, accounts, cool, led, live, NOW)
    want = f"{words.NOT_DONE} dead turns: 2, 2 rooms, last {words.clock(t + 180, NOW)}"
    assert want in lines and lines[0] == f"{words.NOT_DONE} morning: 2 new since the last diff"   # no curate run yet; a doctor never run is none
    (state / "morning").mkdir()
    (state / "morning" / "last.json").write_text(json.dumps(stamp))
    again, stamp = morning.build(priv, state, accounts, cool, led, live, NOW + 60)
    assert again[0] == f"{words.PLAIN} morning: nothing new, 2 known"   # the same set: said once
    message(led, "i", NOW - 900)
    third, _ = morning.build(priv, state, accounts, cool, led, live, NOW + 120)
    assert third[0] == f"{words.NOT_DONE} morning: 1 new since the last diff"
    blind, _ = morning.build(priv, state, accounts, cool, Ledger(tmp_path / "empty.sqlite"), None, NOW)
    assert f"{words.NOT_DONE} dead turns: unknown, no yerkd answers" in blind   # blind, never clean
    clean, _ = morning.build(priv, state, accounts, cool, Ledger(tmp_path / "empty.sqlite"), live, NOW)
    assert f"{words.PLAIN} dead turns: none in 24h" in clean


SAT_MORNING, HOUR = float(calendar.timegm((2026, 11, 28, 6, 30, 0))), 3600.0     # Sat Nov 28, the diff's 06:30


@pytest.fixture
def utc():
    """The box's zone pinned to UTC for a test: a time the diff says is one text on every box."""
    was = os.environ.get("TZ")
    os.environ["TZ"] = "UTC0"
    time.tzset()
    yield
    os.environ.pop("TZ") if was is None else os.environ.update(TZ=was)
    time.tzset()


def job_rows(led, job, *runs):
    """A job's ended runs, oldest first: (seconds before the Saturday diff, result)."""
    for ago, result in runs:
        t = SAT_MORNING - ago
        led.job_run_add(job=job, kind="script", room="example-room", planned=t - 5, fired=t - 5, ended=t, result=result)


def delivered(state, stamp):
    (state / "morning").mkdir(exist_ok=True)
    (state / "morning" / "last.json").write_text(json.dumps(stamp))


LONG = "example-job-with-a-longer-name"                                # 30 characters: the name gives, never the time
FAILING_JOBS = ('[jobs.flaky]\nkind = "script"\nschedule = "*:30"\ntz = "UTC"\nroom = "example-room"\ncommand = "false"\n'
                f'[jobs.{LONG}]\nkind = "script"\nschedule = "*:30"\ntz = "UTC"\nroom = "example-room"\ncommand = "false"\n')


def test_the_morning_diff_lists_each_failing_job_new_its_first_morning_known_after_and_new_again_for_a_new_streak(tmp_path, utc):
    priv, state, accounts, cool = dead_layer(tmp_path)
    (priv / "jobs.toml").write_text(FAILING_JOBS)
    led, live = Ledger(state / "ledger.sqlite"), {"units": [], "started": SAT_MORNING - 3 * 86400}
    job_rows(led, "flaky", (3 * HOUR, "nothing"), (2 * HOUR, "exit 3"), (HOUR, "exit 3"))
    job_rows(led, LONG, (30 * HOUR, "exit 3"))
    rows = [f"{words.NOT_DONE} flaky failing since 04:30", f"{words.NOT_DONE} example-jo... failing since Fri 00:30"]
    assert words.width(rows[1]) == words.PHONE
    lines, stamp = morning.build(priv, state, accounts, cool, led, live, SAT_MORNING)
    assert lines[:4] == [f"{words.NOT_DONE} morning: 3 new since the last diff", *rows, f"{words.NOT_DONE} curate: unknown, no run in 24h"]
    delivered(state, stamp)
    job_rows(led, "flaky", (-23 * HOUR, "exit 3"))                     # failed again the next night: the same streak
    sunday, stamp = morning.build(priv, state, accounts, cool, led, live, SAT_MORNING + 86400)
    known = [f"{words.NOT_DONE} flaky failing since Sat 04:30", rows[1]]
    assert sunday[0] == f"{words.PLAIN} morning: nothing new, 3 known" and [x for x in sunday if " failing since " in x] == known
    delivered(state, stamp)
    job_rows(led, "flaky", (-86400 - 600, "nothing"), (-86400 - 1200, "exit 3"))   # a good run, then a new failure: new again
    monday, _ = morning.build(priv, state, accounts, cool, led, live, SAT_MORNING + 2 * 86400)
    assert monday[:2] == [f"{words.NOT_DONE} morning: 1 new since the last diff", f"{words.NOT_DONE} flaky failing since Sun 06:50"]
    assert monday[2:].count(rows[1]) == 1 and stamp["findings"].count(f"job flaky failing {int(SAT_MORNING - 2 * HOUR)}") == 1


def test_an_install_with_no_failing_job_has_the_diff_it_had_before_line_for_line(tmp_path, utc):
    """Its jobs are fine; a one-shot whose run failed and a job gone from the jobs file are no row. The lines are main's for
    this tree; the two session start sizes alone are masked, their numbers holding the temp folder's path."""
    priv, state, accounts, cool = dead_layer(tmp_path)
    with open(priv / "jobs.toml", "a") as f:
        f.write('[jobs.once]\nkind = "script"\nat = "2026-11-27 09:00"\ntz = "UTC"\nroom = "example-room"\ncommand = "false"\n')
    led = Ledger(state / "ledger.sqlite")
    job_rows(led, "example-inbox-check", (3 * HOUR, "exit 3"), (HOUR, "nothing"))
    job_rows(led, "once", (20 * HOUR, "exit 3"))
    job_rows(led, "gone", (HOUR, "exit 3"))
    lines, stamp = morning.build(priv, state, accounts, cool, led, {"units": [], "started": SAT_MORNING - 3 * 86400}, SAT_MORNING)
    sizes = re.compile(r"^(- example-(room|quiet): )[\d,]+, [\d,]+ left$")
    assert [sizes.sub(r"\1N, N left", x) for x in lines] == [
        "🔴 morning: 1 new since the last diff",
        "🔴 curate: unknown, no run in 24h",
        "- example-room: N, N left",
        "- example-quiet: N, N left",
        "- yesterday: 0 messages answered",
        "- stalls yesterday: none",
        "- dead turns: none in 24h",
        "- shadow flags: none",
        "- calls yesterday: none",
        "- doctor: not run yet, runs each night",
        "- one: no reading yet",
        "- two: no reading yet"]
    assert stamp["findings"] == ["unknown curate"]


def test_a_text_in_a_watched_chat_is_never_a_dead_turn_nor_a_turn_a_restart_cut(tmp_path):
    led, t = Ledger(tmp_path / "ledger.sqlite"), NOW - 3600
    message(led, "t1", t, room=intake.ROOM, sender="alex", state="decided")         # theirs: it gets a decision, never a turn
    message(led, "t2", t + 30, room=intake.ROOM, state="filed")                     # the owner's own text in that thread
    message(led, "t3", t + 60, room=intake.ROOM, sender="alex", state="received")   # a burst a stop left open
    message(led, "d", t + 90, room="example-quiet", state="received")               # a room's message nobody took
    assert [d["message_id"] for d in led.dead_turns(NOW - 86400, NOW - 600)] == ["d"]
    assert [r["message_id"] for r in led.inbound_open()] == ["d"] and deploy.cut(led, set(), NOW) == 1
    assert [r["message_id"] for r in led.inbound_open(intake.ROOM)] == ["t3"]       # the intake still finds its own


def test_a_job_failure_alerts_the_machine_room_before_the_ops_room(tmp_path):
    said = []
    ch = SimpleNamespace(notify=lambda room, line, key: asyncio.sleep(0, [said.append(room) or "m1"]), post_check=lambda room, key, fits: None)
    confs = {"work": {}, "ops": {}, "machine": {"role": "machine"}}
    j = jobs.Jobs(tmp_path, tmp_path, Ledger(tmp_path / "l.sqlite"), {"ops_room": "ops"}, {}, {n: ch for n in confs},
                  confs, {}, SimpleNamespace(hooks=[], launches=[], answering=lambda room: audience(room, confs.get(room, {}))))   # who each answers
    asyncio.run(j.alert(None, "job x: failed", 0, "work"))
    del confs["machine"]
    asyncio.run(j.alert(None, "job x: failed", 0, "work"))
    assert said == ["machine", "ops"]



def test_a_deploy_restarts_yerk_index_after_yerkd_and_the_running_line_wants_both_on_the_commit(tmp_path, capsys):
    """yerk-index ran an older mentions.py than yerkd for about four hours on 2026-10-20: a deploy never restarted it. Its
    unit now comes from its pid (index.json), it restarts right after yerkd, and the running line holds only once it runs
    the commit too; an index that comes back on the old code fails the proof, and the rollback restarts both again."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    (ix := state / "memory" / "index.json").parent.mkdir()
    ix.write_text(json.dumps({"pid": os.getpid(), "commit": ids[0]}))
    uid = os.getuid()
    manager = f"/user.slice/user-{uid}.slice/user" + chr(64) + f"{uid}.service"
    proc = planted_proc(tmp_path, f"0::{manager}/app.slice/yerk-index.service\n", b"/v/bin/python\x00-m\x00yerk_ai.memindex\x00")
    order, takes, made, f = [], [True], [], Fake(tree)
    f.restart = lambda: order.append("yerkd") or Fake.restart(f)

    class Index(Fake):
        def restart(self):
            order.append("yerk-index")
            if takes[0]:                                 # else it comes back on the code it ran before
                ix.write_text(json.dumps({"pid": os.getpid(), "commit": deploy.head(tree)}))
            return True

        def show(self, prop):
            return str(os.getpid()) if prop == "MainPID" else ""
    run = functools.partial(deploy.run, priv, state, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap,
                            proc=proc, systemd=lambda name: made.append(name) or Index(tree))
    assert run(ids[1]) == 0 and order == ["yerkd", "yerk-index"] and set(made) == {"yerk-index"}
    assert f"{words.DONE} running {ids[1][:7]}" in capsys.readouterr().out.splitlines()
    takes[0], order[:] = False, []
    assert run(ids[2]) == 1 and order == ["yerkd", "yerk-index"] * 2 and deploy.head(tree) == ids[1]
    out = capsys.readouterr().out.splitlines()
    assert f"{words.NOT_DONE} running {ids[2][:7]}" in out and f"{words.DONE} rolled back to {ids[1][:7]}" in out
    assert [r[3] for r in rows(state)] == ["proven", "proof failed", "proven"]


def package(tmp_path):
    """A repository of one commit holding the package as it is here and its lock file: what yerk-index starts from."""
    t = tmp_path / "tree"
    shutil.copytree(REPO / "yerk_ai", t / "yerk_ai", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(REPO / "uv.lock", t / "uv.lock")
    git(t, "init", "-q", "-b", "main")
    git(t, "add", "-A")
    git(t, "-c", "user.email=nobody", "-c", "user.name=t", "-c", "commit.gpgsign=false", "commit", "-qm", "c0")
    return t


def edited(tree, name, old, new):
    """The commit that follows the checkout's with `old` made `new` in the package's `name`; the tree is put back where it was."""
    f, at = tree / "yerk_ai" / name, deploy.head(tree)
    assert old in (text := f.read_text())
    f.write_text(text.replace(old, new, 1))
    git(tree, "add", "-u")
    git(tree, "-c", "user.email=nobody", "-c", "user.name=t", "-c", "commit.gpgsign=false", "commit", "-qm", name)
    sha = deploy.head(tree)
    git(tree, "reset", "-q", "--hard", at)
    return sha


class RealIndex(Fake):
    """yerk-index itself as its unit runs it, out of the tree: a restart ends it and starts it on the files there then."""
    def __init__(self, tree, priv, state, proc):
        super().__init__(tree)
        self.priv, self.state, self.proc, self.p, self.starts = priv, state, proc, None, 0
        self.restart()

    def restart(self):
        self.stop()
        env = {k: v for k, v in os.environ.items() if k not in ("YERK_PRIVATE", "YERK_STATE", "PYTHONPATH")}
        self.p = subprocess.Popen([sys.executable, "-m", "yerk_ai.memindex", "--private", str(self.priv), "--state", str(self.state), "--interval", "0.2"],
                                  cwd=self.tree, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.starts += 1
        (d := self.proc / str(self.p.pid)).mkdir(parents=True)           # its line in a /proc of the test's own
        uid = os.getuid()
        (d / "cgroup").write_text(f"0::/user.slice/user-{uid}.slice/user" + chr(64) + f"{uid}.service/app.slice/yerk-index.service\n")
        (d / "cmdline").write_bytes(b"/v/bin/python\x00-m\x00yerk_ai.memindex\x00")
        return True

    def stop(self):
        if self.p is not None:                           # killed: a stop it takes would end its wait first, a second each time
            self.p.kill()
            self.p.wait(timeout=30)

    def show(self, prop):
        return str(self.p.pid) if prop == "MainPID" else ""

    def answers(self):
        """(its pid, the commit it says it runs), once its own port answered under its own token."""
        end, st = time.monotonic() + 30, {}
        while (st.get("pid") != self.p.pid or not st.get("port")) and time.monotonic() < end:
            time.sleep(NAP)
            with contextlib.suppress(OSError, ValueError):
                st = json.loads((self.state / "memory" / "index.json").read_text())
        req = urllib.request.Request(f"http://127.0.0.1:{st['port']}/status", headers={INDEX_HEADER: st["token"]})
        with urllib.request.urlopen(req, timeout=10) as r:
            assert r.status == 200 and "vectors" in json.loads(r.read())
        return st["pid"], st["commit"], st.get("runs")


def test_a_deploy_that_moves_nothing_yerk_index_runs_on_leaves_it_up_answering_and_proves_it_on_its_own_commit(tmp_path, capsys):
    """Every one of the last 136 deploys restarted the index, which then read its vectors again for 22 to 25 s while every room's
    recall was keywords alone; 13 of them had moved anything it runs on. The real process on a repository of its own: a deploy
    of the same commit, of a text of words.py it never reads, of another module and of a comment in memory.py each leave it up,
    its port answering, and a deploy that fails its proof and rolls back leaves it up too."""
    tree = package(tmp_path)
    priv, state = layer(tmp_path, tree, proof_seconds=30)
    bad: list[str] = []
    f, ix = Fake(tree, connected=lambda commit: commit not in bad), RealIndex(tree, priv, state, tmp_path / "proc")
    run = functools.partial(deploy.run, priv, state, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap,
                            proc=tmp_path / "proc", systemd=lambda name: ix)
    try:
        up = ix.answers()
        assert up[1] == deploy.head(tree)
        for moved in (None, ("words.py", "retention failed: ", "the sweep failed: "), ("daemon.py", "import asyncio\n", "import asyncio\nMOVED = 1\n"),
                      ("memory.py", "import contextvars\n", "# why this is so\n\nimport contextvars\n")):
            want = edited(tree, *moved) if moved else deploy.head(tree)
            assert run(want) == 0 and f.commit == deploy.head(tree) == want, moved
            assert (ix.starts, ix.answers()) == (1, up), moved
            assert f"{words.DONE} running {want[:7]}" in capsys.readouterr().out.splitlines()
        (conf := priv / "yerkd.toml").write_text(conf.read_text().replace("proof_seconds = 30", "proof_seconds = 0.3"))
        held = deploy.head(tree)
        bad.append(edited(tree, "daemon.py", "MOVED = 1\n", "MOVED = 2\n"))             # its yerkd never connects
        assert run(bad[0]) == 1 and deploy.head(tree) == held and (ix.starts, ix.answers()) == (1, up)
        assert f"{words.DONE} rolled back to {held[:7]}" in capsys.readouterr().out.splitlines()
        assert up[2] == memindex.runs_on(tree, priv, state)                             # what it said at its start, and would say now
    finally:
        ix.stop()


def test_a_deploy_that_moves_what_yerk_index_runs_on_starts_it_again_on_the_new_commit(tmp_path):
    """A module it loads, its own, a text of words.py it reads, a function of config.py it calls and [memory] in yerkd.toml."""
    tree = package(tmp_path)
    priv, state = layer(tmp_path, tree, proof_seconds=30)
    f, ix = Fake(tree), RealIndex(tree, priv, state, tmp_path / "proc")
    try:
        seen = [ix.answers()]
        for n, (name, old, new) in enumerate((
                ("mentions.py", "MATCH_MAX = 6\n", "MATCH_MAX = 7\n"), ("memindex.py", "CHUNK_MAX = 900", "CHUNK_MAX = 901"),
                ("words.py", "no open dated line this room may read", "no dated line open that this room may read"),
                ("config.py", "def load_toml(path: Path)", "def load_toml(path: Path, moved: int = 0)"),
                ("daemon.py", "import asyncio\n", "import asyncio\nMOVED = 1\n")), 2):
            if name == "daemon.py":                                                      # nothing of the code: its settings
                with (priv / "yerkd.toml").open("a") as y:
                    y.write("\n[memory]\ninterval = 3.0\n")
            want = edited(tree, name, old, new)
            assert deploy.run(priv, state, want, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, proc=tmp_path / "proc",
                              systemd=lambda name: ix) == 0, name
            pid, commit, runs = ix.answers()
            assert ix.starts == n and commit == want == deploy.head(tree) and pid not in [x[0] for x in seen], name
            assert runs == memindex.runs_on(tree, priv, state) and runs not in [x[2] for x in seen], name
            seen.append((pid, commit, runs))
    finally:
        ix.stop()


def on_paper(tmp_path):
    """What runs_on reads, in folders of the test's own: the ten modules and the lock file, a private layer and a state folder."""
    for name in (*memindex.WHOLE, *memindex.PARTS):
        (to := tmp_path / "tree" / "yerk_ai" / f"{name}.py").parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / "yerk_ai" / f"{name}.py", to)
    shutil.copy(REPO / "uv.lock", tmp_path / "tree" / "uv.lock")
    priv, state = layer(tmp_path, tmp_path / "tree")
    return tmp_path / "tree", priv, state


@pytest.mark.parametrize("where, old, new, same", [
    ("tree/yerk_ai/due.py", "import json\n", "\n\n# a comment, and every line under it moved\nimport json\n", True),
    ("tree/yerk_ai/words.py", '"""The words a user reads', '"""The words any user reads', True),
    ("tree/yerk_ai/config.py", "def toml_value(v: Any)", "def toml_value(v: Any, moved: int = 0)", True),       # none of them calls it
    ("tree/yerk_ai/hidden.py", "import json\n", "import json\nMOVED = 1\n", False),
    ("tree/yerk_ai/words.py", "on the example layer: pass --private", "on the example layer, pass --private", False),   # config.private_dir says it
    ("tree/yerk_ai/words.py", "nah+|nope", "nah+|nuh|nope", False),          # dialect(), which the module calls and nothing it reads names
    ("tree/yerk_ai/words.py", "import unicodedata\n", "import unicodedata as unicodedata\n", False),                # what width() rests on
    ("tree/uv.lock", "version = 1\n", "version = 2\n", False),
    ("private/rooms.toml", "[rooms.example-quiet]\n", "[rooms.another]\nchannel = \"77\"\n\n[rooms.example-quiet]\n", False),   # a new room's inbox
    ("private/rooms.toml", 'tools = ["Read"]\nprivacy = "owner"', 'tools = ["Read"]\nprivacy = "family"', False),                       # its uploads' class
    ("private/yerkd.toml", "[deploy]\n", "[memory]\nexclude = [\"old/*\"]\n\n[deploy]\n", False),
    ("private/yerkd.toml", "[deploy]\n", "[needs]\nat_once = 2\n\n[deploy]\n", True)],
    ids=["a-comment", "a-docstring", "a-function-unused", "a-module-it-loads", "what-a-name-in-use-rests-on", "what-a-bare-call-sets", "an-import",
         "the-lock", "a-room", "a-rooms-privacy", "its-settings", "other-settings"])
def test_what_yerk_index_runs_on_moves_with_its_code_its_lock_and_its_settings_alone(tmp_path, where, old, new, same):
    tree, priv, state = on_paper(tmp_path)
    was, text = memindex.runs_on(tree, priv, state), (f := tmp_path / where).read_text()
    assert re.fullmatch(r"[0-9a-f]{12}", was) and old in text
    f.write_text(text.replace(old, new, 1))
    assert f.suffix != ".toml" or load_toml(f)                                           # a rooms.toml that does not parse would move it too
    now = memindex.runs_on(tree, priv, state)
    assert re.fullmatch(r"[0-9a-f]{12}", now) and (now == was) == same


@pytest.mark.parametrize("where, text", [("tree/yerk_ai/due.py", None), ("tree/yerk_ai/words.py", "def f(:\n"), ("tree/uv.lock", None),
                                         ("private/yerkd.toml", "[memory\n"), ("private/yerkd.toml", "[memory]\ntimezone = \"Nowhere/Town\"\n"),
                                         ("private/yerkd.toml", "memory = 3\n")],
                         ids=["a-module-gone", "a-module-that-does-not-parse", "no-lock", "settings-that-do-not-parse", "no-such-zone", "no-table"])
def test_what_does_not_read_is_never_the_same_as_what_yerk_index_said(tmp_path, where, text):
    """A deploy asks between its restart and its proof, so nothing is raised there; and an index that said nothing is restarted."""
    tree, priv, state = on_paper(tmp_path)
    f = tmp_path / where
    f.unlink() if text is None else f.write_text(text)
    assert memindex.runs_on(tree, priv, state) == ""
    (state / "memory").mkdir(exist_ok=True)
    (state / "memory" / "index.json").write_text(json.dumps({"pid": os.getpid(), "commit": "c" * 40, "runs": ""}))
    assert deploy.indexed(state) == "c" * 40 and deploy.stays(state, priv, tree) == ""


def test_with_no_private_given_the_fast_tests_read_the_layer_on_the_daemon_s_command_line_and_a_given_one_wins(
        tmp_path, capsys, monkeypatch):
    """No --private and no $YERK_PRIVATE was the example layer, so two of the lane's deploys ran its
    question set against the live index in the fast tests and refused: the private and state folders are now the ones on
    the command line of the unit the pid is in (`--private P` under its folder, `--state=S`), the card says so and goes
    to that layer's machine room, and a --private given is never replaced."""
    monkeypatch.delenv("YERK_PRIVATE", raising=False)
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])     # the daemon's: its [deploy] unit, a machine room
    lane = tmp_path / "lane"                                           # the deploy's own state folder, the daemon's pid file in it
    lane.mkdir()
    (lane / "yerkd.json").write_text((state / "yerkd.json").read_text())
    f, made, posts = Fake(tree), [], []
    f.show = lambda prop: {"MainPID": str(os.getpid()), "WorkingDirectory": str(tmp_path)}.get(prop, "")
    f.argv = lambda: made.append("argv") or ["/v/bin/python", "-m", "yerk_ai.daemon", "--private", "private", f"--state={state}"]

    def make(name):
        made.append(name)
        f.unit = name
        return f

    def post(p):
        posts.append(p["machine"]["room"])
        return {"ok": True}
    uid = os.getuid()
    manager = f"/user.slice/user-{uid}.slice/user" + chr(64) + f"{uid}.service"
    proc = planted_proc(tmp_path, f"0::{manager}/app.slice/yerkd-test.service\n")
    envs, run = [], subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: envs.append(k.get("env")) or run(*a, **k))
    assert deploy.run(private_dir(), lane, ids[1], ask=f.ask, post=post, sleep=nap, proc=proc, systemd=make, wall=f.wall) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[:3] == [f"{words.DONE} deployed {ids[1][:7]}", f"{words.PLAIN} private folder: the daemon's", f"{words.DONE} fast tests passed"]
    assert [(e["YERK_PRIVATE"], e["YERK_STATE"]) for e in envs if e] == [(str(priv), str(state))]
    assert made == ["yerkd-test", "yerkd-test", "argv", "yerkd-fake"] and posts == ["example-quiet"]   # its [deploy] unit, its machine room
    assert rows(state) == [("deploy", ids[0], ids[1], "proven", 0)] and not (lane / "ledger.sqlite").exists()
    other = tmp_path / "given"                                         # a --private given: the unit's command is never read
    shutil.copytree(priv, other)
    envs[:], made[:] = [], []
    assert deploy.run(other, state, ids[2], ask=f.ask, post=post, sleep=nap, proc=proc, systemd=make, wall=f.wall) == 0
    out = capsys.readouterr().out.splitlines()
    assert [(e["YERK_PRIVATE"], e["YERK_STATE"]) for e in envs if e] == [(str(other), str(state))]
    assert made == ["yerkd-fake"] and not [x for x in out if "private layer" in x]


def test_with_no_private_given_and_none_on_the_unit_s_command_line_the_deploy_refuses_and_touches_nothing(tmp_path, capsys, monkeypatch):
    """The example layer is for tests and the README, never a deploy: with no --private and no $YERK_PRIVATE, no unit found
    (a yerkd in a terminal) or a unit whose command carries no --private (units/yerkd.service sets its layer in
    Environment=) is one line, before the checkout, the tests or systemd are touched, and the card is the terminal's."""
    monkeypatch.delenv("YERK_PRIVATE", raising=False)
    tree, ids = repo(tmp_path)
    _, state = layer(tmp_path, tree)
    f, posts = Fake(tree), []
    f.show = lambda prop: str(os.getpid()) if prop == "MainPID" else ""
    f.argv = lambda: ["/v/bin/yerkd"]
    uid = os.getuid()
    manager = f"/user.slice/user-{uid}.slice/user" + chr(64) + f"{uid}.service"
    for cgroup in ("0::/user.slice/user-1000.slice/session-2.scope\n", f"0::{manager}/app.slice/yerkd-test.service\n"):
        proc = planted_proc(tmp_path, cgroup)
        assert deploy.run(private_dir(), state, ids[1], ask=f.ask, post=lambda p: posts.append(p) or {"ok": True}, sleep=nap, wall=f.wall,
                          proc=proc, systemd=lambda name: f) == 1
        assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} no private folder: pass --private"]
    assert f.restarts == [] and posts == [] and where(tree) == ("main", ids[0]) and [r[3] for r in rows(state)] == ["refused"] * 2


def test_the_recall_step_searches_each_control_on_the_exact_half_and_a_miss_there_once_more_with_the_meaning_half(tmp_path):
    """memory.controls, `yerk deploy`'s recall step: a control the exact half finds is one search, with the meaning half off;
    one it misses is searched once more as a room's recall searches, meaning half and all, and is a hit through it; one
    neither finds is missed. The scored questions are not its business, and with no index or no controls it holds nothing."""
    s = memory.settings(tmp_path / "private", tmp_path / "state", {"timezone": "UTC"})
    s.index_db.parent.mkdir(parents=True)
    s.index_db.write_text("")                                          # an index there; the fake search never opens it
    qs = [{"id": f"ctrl-{i}", "q": f"where is example thing {i}", "answer_tokens": [f"example{i}"], "control": True} for i in range(13)]
    (qfile := tmp_path / "questions.json").write_text(json.dumps({"questions": [*qs, {"id": "q-1", "q": "a scored one", "answer_tokens": ["x"]}]}))
    calls: list = []

    def search(meaning_only=(), nowhere=()):
        def find(_s, query, k, deadline_s=5.0, wide=True, wait=5.0):
            cid = "ctrl-" + query.rsplit(" ", 1)[1]
            calls.append((cid, wide))
            hit = cid not in nowhere and (wide or cid not in meaning_only)
            return {"ok": True, "hits": [{"path": "/x/memory/notes.md", "text": f"example{cid[5:]} is here" if hit else "else"}]}
        return find
    assert memory.controls(s, qfile, find=search()) == {"of": 13, "hit": 13, "meaning": [], "missed": [], "none": ""}
    assert calls == [(f"ctrl-{i}", False) for i in range(13)]          # the exact half alone, once each
    calls.clear()
    assert memory.controls(s, qfile, find=search(meaning_only={"ctrl-3"})) == {"of": 13, "hit": 13, "meaning": ["ctrl-3"], "missed": [], "none": ""}
    assert len(calls) == 14 and [c for c in calls if c[1]] == [("ctrl-3", True)]     # the retry: once, and for that control only
    calls.clear()
    r = memory.controls(s, qfile, find=search(nowhere={"ctrl-5"}))
    assert (r["hit"], r["meaning"], r["missed"], calls.count(("ctrl-5", True)), len(calls)) == (12, [], ["ctrl-5"], 1, 14)
    calls.clear()
    assert memory.controls(s, tmp_path / "none.json", find=search())["none"] == "no controls"
    s.index_db.unlink()
    assert memory.controls(s, qfile, find=search()) == {"of": 13, "hit": 0, "meaning": [], "missed": [], "none": "no index"} and calls == []


def test_a_deploy_holds_the_live_controls_after_the_fast_tests_and_one_missed_restarts_nothing(tmp_path, capsys):
    """After the fast tests and before the restart the deploy runs the layer's controls in the tree (`yerk recall-bench
    --controls`, its check): the card says how many hit and how many only through the meaning half, or names the ones
    missed, and then nothing restarts and the tree goes back; a check that never ran holds nothing. --no-tests skips it too."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    f, seen, ok = Fake(tree), [], lambda p: {"ok": True}

    def check(r):
        return lambda *a: seen.append(a) or r
    miss = {"of": 13, "hit": 12, "meaning": [], "missed": ["ctrl-example"], "none": ""}
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=ok, sleep=nap, wall=f.wall, check=check(miss)) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.DONE} fast tests passed",
                                                    f"{words.PLAIN} recall: 12 of 13 hit", f"{words.PLAIN} missed: ctrl-example"]
    copy = state / "deploy-check" / str(os.getpid())                  # the controls run on the target's copy
    assert seen == [(copy, priv, state)] and f.restarts == [] and where(tree) == ("main", ids[0])
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=ok, sleep=nap, wall=f.wall, check=check({"broke": True})) == 1
    assert capsys.readouterr().out.splitlines()[2:] == [f"{words.PLAIN} the recall check did not run"] and f.restarts == []
    held = {"of": 13, "hit": 13, "meaning": ["ctrl-a", "ctrl-b", "ctrl-c"], "missed": [], "none": ""}
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=ok, sleep=nap, wall=f.wall, check=check(held)) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[1:3] == [f"{words.DONE} fast tests passed", f"{words.DONE} recall: 13 of 13 hit (3 by meaning)"] and f.restarts == [ids[1]]
    assert all(words.width(x) <= words.PHONE for x in out)
    assert deploy.run(priv, state, ids[2], tests=False, sd=f, ask=f.ask, post=ok, sleep=nap, check=check(miss)) == 0 and len(seen) == 3
    assert [r[3] for r in rows(state)] == ["recall failed", "recall failed", "proven", "proven"]


def test_a_proven_deploy_installs_and_turns_on_each_timer_in_units_the_box_does_not_have(tmp_path, capsys):
    """quiet-doctor (2026-10-24): yerk-curate.timer sat in units/ and was never copied, so the night's curation never ran
    on the box. A proven deploy copies each timer systemd calls not-found, with its service, into the user's unit folder
    (0600), reloads once and turns it on, a card line each; one already there, on or off, is left as it is."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    (tree / "units").mkdir()                                           # untracked: the tree stays clean
    for name in ("yerk-curate.timer", "yerk-curate.service", "yerk-doctor.timer", "yerk-doctor.service"):
        shutil.copy(deploy.REPO / "units" / name, tree / "units")
    home, calls, f = tmp_path / "user-units", [], Fake(tree)
    states = {"yerk-curate.timer": "not-found", "yerk-doctor.timer": "disabled"}

    def ctl(*a, **k):
        calls.append(a)
        return subprocess.CompletedProcess(a, 0, "".join(f"{states[t]}\n" for t in a[1:]) if a[0] == "is-enabled" else "", "")
    code = deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, home=home, ctl=ctl)
    assert code == 0 and capsys.readouterr().out.splitlines()[-1] == f"{words.DONE} yerk-curate.timer installed, on"
    assert sorted(p.name for p in home.iterdir()) == ["yerk-curate.service", "yerk-curate.timer"]
    assert (home / "yerk-curate.timer").read_bytes() == (deploy.REPO / "units" / "yerk-curate.timer").read_bytes()
    assert stat.S_IMODE((home / "yerk-curate.service").stat().st_mode) == 0o600
    assert calls == [("is-enabled", "yerk-curate.timer", "yerk-doctor.timer"), ("daemon-reload",), ("enable", "--now", "yerk-curate.timer")]
    states["yerk-curate.timer"], calls[:] = "enabled", []
    assert deploy.timers(tree, home, ctl) == [] and calls == [("is-enabled", "yerk-curate.timer", "yerk-doctor.timer")]
    states["yerk-curate.timer"] = "not-found"                            # an enable that fails is red on the card
    assert deploy.timers(tree, tmp_path / "other", lambda *a, **k: subprocess.CompletedProcess(
        a, 1 if a[0] == "enable" else 0, "not-found\nenabled\n" if a[0] == "is-enabled" else "", "")) == [f"{words.NOT_DONE} yerk-curate.timer not enabled"]


# the step behind the wall (deploy.step, workers.checked): the core's fast tests, each add-on's and the recall controls
def ran(f):
    """Each check the stand-in saw: (its command, its folder)."""
    return [(argv, cwd) for argv, cwd in f.checks]


def addon(state, test="def test_hi():\n    pass\n"):
    (a := state / "addons" / "hi" / "tests").mkdir(parents=True)
    (a.parent / "addon.toml").write_text('[abilities.hi]\nversion = "1"\n[abilities.hi.install]\ntests = ["tests"]\n')
    (a / "test_hi.py").write_text(test)
    return a.parent


def test_the_core_s_tests_an_add_on_s_and_the_controls_each_run_once_through_the_wall_with_today_s_command(tmp_path, capsys, monkeypatch):
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    folder, f = addon(state), Fake(tree)
    controls = '{"of": 2, "hit": 2, "meaning": [], "missed": [], "none": ""}\n'
    seen = []

    def wall(argv, **k):
        seen.append((argv, k))
        return subprocess.CompletedProcess(argv, 0, controls if "recall-bench" in argv else "1 passed\n", "")
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=wall) == 0
    py, copy = deploy.sys.executable, state / "deploy-check" / str(os.getpid())   # the target's copy, never the checkout
    assert [(a, k["cwd"]) for a, k in seen] == [([py, "-m", "pytest", "-q", "-x", "--tb=line", "tests/test_x.py"], copy),
                                               ([py, "-m", "pytest", "-q", "-x", "--tb=line", "tests"], folder),
                                               ([py, "-m", "yerk_ai.cli", "recall-bench", "--controls", "--private", str(priv), "--state", str(state)], copy)]
    assert all((k["tree"], k["private"], k["state"]) == (copy, priv, state) for _, k in seen) and seen[2][1]["timeout"] == 180
    assert capsys.readouterr().out.splitlines()[:3] == [f"{words.DONE} deployed {ids[1][:7]}", f"{words.DONE} fast tests passed",
                                                        f"{words.DONE} recall: 2 of 2 hit"]
    seen.clear()                                                      # with no stand-in, the wall's own run (workers.checked)
    monkeypatch.setattr(workers, "checked", wall)
    assert deploy.run(priv, state, ids[2], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0 and len(seen) == 3


def test_a_check_that_fails_behind_the_wall_deploys_nothing_and_the_card_is_today_s(tmp_path, capsys):
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    addon(state)
    f = Fake(tree)

    def wall(fails):
        def go(argv, **k):
            failed = fails in argv
            return subprocess.CompletedProcess(argv, int(failed), f"{k['cwd']}/t.py:2: AssertionError: {fails} is broken\n" if failed else "", "")
        return go
    for fails, said in [("tests/test_x.py", "the fast tests failed"), ("tests", "the fast tests of add-on hi failed")]:
        assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=wall(fails)) == 1
        assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} {said}",
                                                        f"{words.PLAIN} {fails} is broken"]
        assert f.restarts == [] and where(tree) == ("main", ids[0])
    assert [r[3] for r in rows(state)] == ["tests failed", "tests failed"]


def test_wall_false_runs_the_three_plainly_and_the_card_says_so(tmp_path, capsys):
    """[deploy] wall = false: the checks as before the wall, children of the deploy (the wall's own run is refused in this
    file, so a walled one fails the test), and a line on the card, on a pass and on a failure."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    assert open('f.txt').read() != '1\\n'\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"], wall=False)
    f = Fake(tree)
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} the fast tests failed"] and out[-1] == f"{words.PLAIN} {words.WALL_OFF}"
    assert deploy.run(priv, state, ids[2], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[1:4] == [f"{words.DONE} fast tests passed", f"{words.PLAIN} {words.WALL_OFF}", f"{words.PLAIN} recall: not checked, no index"]
    assert all(words.width(x) <= words.PHONE for x in out)


def test_a_wall_that_cannot_be_built_deploys_nothing_and_names_the_setting(tmp_path, capsys):
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    f = Fake(tree)

    def wall(at):
        def go(argv, **k):
            if at in argv:
                raise workers.NoWall("systemd-run exited 1: Failed to connect to bus: No medium found /run/user/1000/bus")
            return subprocess.CompletedProcess(argv, 0, "", "")
        return go
    for at in ("tests/test_x.py", "recall-bench"):                     # the tests' unit, or the controls'
        assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=wall(at)) == 1
        out = capsys.readouterr().out.splitlines()
        assert out[:2] == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} {words.NO_WALL}"]
        assert out[2].startswith(f"{words.PLAIN} systemd-run exited 1: Failed") and "/" not in out[2] and len(out) == 3
        assert f.restarts == [] and where(tree) == ("main", ids[0])
    assert [r[3] for r in rows(state)] == ["no wall", "no wall"]


def test_the_live_index_is_held_open_while_the_checks_run(tmp_path, capsys):
    """Behind the wall the state folder is read-only and a WAL index's reader there needs its -shm, which a closed index has
    not: the deploy holds the index open read-only out here meanwhile, and closes it after."""
    from yerk_ai import memindex
    tree, ids = repo(tmp_path)
    (tree / "tests").mkdir()
    (tree / "tests" / "test_x.py").write_text("def test_x():\n    pass\n")
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    s = memory.settings(priv, state)
    idx = memindex.Index(s.index_db, s.scope)
    idx.sync()
    idx.close()
    shm = Path(str(memindex.live(s.index_db)) + "-shm")
    assert not shm.exists()
    held = []

    def wall(argv, **k):
        held.append(shm.exists())
        return subprocess.CompletedProcess(argv, 0, '{"of": 0, "hit": 0, "meaning": [], "missed": [], "none": "no controls"}\n', "")
    f = Fake(tree)
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=wall) == 0
    assert held == [True, True]


def test_the_hold_says_the_pid_it_saw_the_index_alive_under_and_takes_it_back(tmp_path, monkeypatch):
    """A walled check cannot see yerk-index's pid (its process list is its own), so the deploy's hold says it in
    YERK_INDEX_SEEN while the checks run: only a pid alive out here, gone again after, a caller's own value put back."""
    (state := tmp_path / "state" / "memory").mkdir(parents=True)
    monkeypatch.delenv(memory.INDEX_SEEN, raising=False)
    with deploy.index_held(state.parent):                              # no status file: nothing said
        assert memory.INDEX_SEEN not in os.environ
    (state / "index.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    with deploy.index_held(state.parent):
        assert os.environ[memory.INDEX_SEEN] == str(os.getpid())
    assert memory.INDEX_SEEN not in os.environ
    gone = subprocess.Popen([deploy.sys.executable, "-c", "pass"])
    gone.wait()
    (state / "index.json").write_text(json.dumps({"pid": gone.pid, "port": 1}))
    with deploy.index_held(state.parent):                              # a pid that is gone: never vouched for
        assert memory.INDEX_SEEN not in os.environ
    monkeypatch.setenv(memory.INDEX_SEEN, "7")                         # one its caller set: as it was, after
    (state / "index.json").write_text(json.dumps({"pid": os.getpid(), "port": 1}))
    with deploy.index_held(state.parent):
        assert os.environ[memory.INDEX_SEEN] == str(os.getpid())
    assert os.environ[memory.INDEX_SEEN] == "7"


def test_the_walled_tests_are_given_each_room_s_newest_transcript_and_nothing_else_of_the_home(tmp_path):
    """The budget test reads Claude Code's parts as each room last sent them, from its newest transcript, in an account's
    folder in the home the wall hides: unread, each part counts at its line and nothing is measured. The deploy names
    those files for its tests' run, and only a file that lies in an account's projects folder."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    acct = tmp_path / "acct"
    (priv / "accounts.toml").write_text(f'[accounts.one]\nconfig_dir = "{acct}"\n')
    (said := acct / "projects" / "p" / "s.jsonl").parent.mkdir(parents=True)
    said.write_text("{}\n")
    (key := acct / ".credentials.json").write_text("not a key\n")     # the account's own login, beside its projects folder
    (state / "sessions.json").write_text(json.dumps({"example-room": {"transcript": str(said)}, "example-quiet": {"transcript": str(key)}}))
    assert deploy.transcripts(priv, state) == [said]                   # never a file outside an account's projects folder
    (said.parent / "link.jsonl").symlink_to(key)                       # nor one in it that leads out
    (state / "sessions.json").write_text(json.dumps({"example-room": {"transcript": str(said)}, "example-quiet": {"transcript": str(said.parent / "link.jsonl")}}))
    assert deploy.transcripts(priv, state) == [said]
    f, seen = Fake(tree), []

    def wall(argv, **k):
        seen.append((argv, k.get("reads")))
        return f.wall(argv, **k)
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=wall) == 0
    assert [r for a, r in seen if "pytest" in a] == [[said]] and [r for a, r in seen if "recall-bench" in a] == [None]
    (state / "sessions.json").unlink()
    assert deploy.transcripts(priv, state) == [] and deploy.transcripts(tmp_path / "none", state) == []


def test_check_runs_the_step_alone_and_touches_nothing(tmp_path, capsys, monkeypatch):
    """`yerk deploy --check`: the step as a deploy runs it, on the checkout as it stands; nothing moved or restarted, no
    ledger row; 0 when all held, 1 when not."""
    tree, ids = repo(tmp_path)
    (tree / "tests").mkdir()
    (tree / "tests" / "test_x.py").write_text("def test_x():\n    assert open('f.txt').read() != '1\\n'\n")
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    f = Fake(tree)
    f.argv = lambda: ["/v/bin/yerkd"]                                  # a unit's command with no --private in it
    assert deploy.check_step(priv, state, sd=f, wall=f.wall) == 0
    assert capsys.readouterr().out.splitlines() == [f"{words.DONE} fast tests passed", f"{words.PLAIN} recall: not checked, no index"]
    assert [a[-1] for a, _ in ran(f)] == ["tests/test_x.py", str(state)] and ran(f)[0][1] == tree
    (tree / "f.txt").write_text("1\n")                                 # the checkout as it stands: a failing test
    assert deploy.check_step(priv, state, sd=f, wall=f.wall) == 1
    assert capsys.readouterr().out.splitlines()[0] == f"{words.PLAIN} the fast tests failed"
    assert f.restarts == [] and where(tree) == ("main", ids[0]) and (tree / "f.txt").read_text() == "1\n"
    assert not (state / "ledger.sqlite").exists() and len(f.checks) == 3
    assert deploy.check_step(EXAMPLE_PRIVATE, state, sd=f, wall=f.wall) == 1 and len(f.checks) == 3   # the example layer: refused
    assert capsys.readouterr().out.splitlines() == [f"{words.PLAIN} no private folder: pass --private"]
    from yerk_ai import cli
    got = []
    monkeypatch.setattr(deploy, "check_step", lambda p, s: got.append((p, s)) or 0)
    assert cli.main(["deploy", "--check", "--private", str(priv), "--state", str(state)]) == 0 and got == [(priv, state)]


def test_the_checks_run_on_a_copy_of_the_target_under_the_state_folder_and_never_in_the_checkout(tmp_path, capsys):
    """Build 10, D1: the core's tests, each add-on's and the controls get `git archive` of the target read into
    <state>/deploy-check/<pid>/ (0700) as their tree: the target's files, none the checkout has uncommitted, no .git. It is
    gone after a pass, a failed test and a Ctrl-C there. Beside it for as long, the running commit's, which the recall ratchet asks."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    folder, f, seen, ok = addon(state), Fake(tree), [], (lambda p: {"ok": True})
    (tree / "loose.txt").write_text("never committed\n")              # untracked: the tree stays clean
    copy, runs = (state / "deploy-check" / f"{os.getpid()}{x}" for x in ("", deploy.RUNNING))

    def look(at):
        assert (runs / "f.txt").read_text() == "0\n" and stat.S_IMODE(runs.stat().st_mode) == 0o700       # the commit that runs now
        return {"tree": at, "f": (at / "f.txt").read_text(), "loose": (at / "loose.txt").exists(), "git": (at / ".git").exists(),
                "mode": stat.S_IMODE(at.stat().st_mode), "checkout": where(tree)}

    def wall(code=0):
        def go(argv, **k):
            if code == 130:
                raise KeyboardInterrupt
            seen.append((look(k["tree"]), k["cwd"]))
            return subprocess.CompletedProcess(argv, code, "", "")
        return go

    def check(at, p, s):
        seen.append((look(at), at))
        return {"of": 1, "hit": 1, "meaning": [], "missed": [], "none": ""}
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=ok, sleep=nap, wall=wall(1), check=check) == 1
    assert seen == [({"tree": copy, "f": "1\n", "loose": False, "git": False, "mode": 0o700, "checkout": ("main", ids[0])}, copy)]
    assert not copy.exists()
    with pytest.raises(KeyboardInterrupt):
        deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=ok, sleep=nap, wall=wall(130), check=check)
    assert not copy.exists() and not runs.exists() and f.restarts == []
    seen.clear()
    assert deploy.run(priv, state, ids[2], sd=f, ask=f.ask, post=ok, sleep=nap, wall=wall(), check=check) == 0
    want = {"tree": copy, "f": "2\n", "loose": False, "git": False, "mode": 0o700, "checkout": ("main", ids[0])}   # the target's
    assert seen == [(want, copy), (want, folder), (want, copy)] and copy.parent.parent == state and not copy.exists() and not runs.exists()
    assert (tree / "loose.txt").exists() and f.restarts == [ids[2]]


def test_a_copy_a_killed_deploy_left_is_swept_by_the_next_and_no_tests_or_no_copy_runs_none(tmp_path, capsys, monkeypatch):
    """A folder under deploy-check/ named for a dead pid goes at the next deploy's start, a live pid's stays; --no-tests makes
    no copy; one that cannot be made deploys nothing, moves nothing and never runs a check in the checkout."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    f, ok = Fake(tree), (lambda p: {"ok": True})
    (p := subprocess.Popen(["true"])).wait()
    dead, alive = state / "deploy-check" / str(p.pid), state / "deploy-check" / str(os.getppid())
    for d in (dead, alive):
        (d / "tests").mkdir(parents=True)
        (d / "tests" / "left.py").write_text("")
    made, real = [], deploy.copied
    monkeypatch.setattr(deploy, "copied", lambda *a: made.append(a) or real(*a))
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=ok, sleep=nap) == 0
    assert not dead.exists() and (alive / "tests" / "left.py").exists() and made == []
    git(tree, "reset", "-q", "--hard", ids[0])
    f.commit, f.restarts, reflog = ids[0], [], git(tree, "reflog").stdout
    (state / "deploy-check").rename(state / "kept")
    (state / "deploy-check").write_text("")                           # no folder can be made there
    capsys.readouterr()
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=ok, sleep=nap, wall=f.wall) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} no copy of {ids[1][:7]} to test",
                                                    f"{words.PLAIN} FileExistsError in copied"]
    (state / "deploy-check").unlink()
    real_run = subprocess.run

    def archive(a, **k):                                               # git refuses it: no such commit
        return real_run(["git", "-C", str(tree), "archive", "0" * 40] if "archive" in a else a, **k)
    monkeypatch.setattr(deploy.subprocess, "run", archive)
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=ok, sleep=nap, wall=f.wall) == 1
    assert capsys.readouterr().out.splitlines()[1:] == [f"{words.PLAIN} no copy of {ids[1][:7]} to test",
                                                        f"{words.PLAIN} CalledProcessError in archive"]
    assert f.checks == [] and f.restarts == [] and where(tree) == ("main", ids[0]) and git(tree, "reflog").stdout == reflog
    assert [r[3] for r in rows(state)][-2:] == ["no copy", "no copy"] and not (state / "deploy-check" / str(os.getpid())).exists()


def test_the_checkout_moves_onto_the_target_only_at_the_restart_after_the_wait_and_the_row(tmp_path, capsys):
    """Build 10, D2: at every poll of the wait the daemon's checkout is on the commit it was found on, and it is on the
    target when the unit restarts, after the row says "begun"; the move onto the unit file reads the target's unit text."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f, polls, ok = Fake(tree), [], (lambda p: {"ok": True})

    def asked(st):
        polls.append((where(tree), len(f.restarts)))
        f.rebuilding = len(polls) < 4                                 # the first polls see a rebuild: the wait goes round
        return Fake.ask(f, st)
    real = f.restart

    def restart():
        polls.append(("restart", where(tree), [r[3] for r in rows(state)]))
        return real()
    f.restart = restart
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=asked, post=ok, sleep=nap) == 0
    waited = [p for p in polls if p[0] != "restart" and p[1] == 0]
    assert len(waited) >= 4 and {p[0] for p in waited} == {("main", ids[0])}
    assert ("restart", ("main", ids[1]), ["begun"]) in polls and f.restarts == [ids[1]]
    unit = (deploy.REPO / "units" / "yerkd.service").read_text()
    (tree / "units").mkdir()
    for text in (unit, unit + "# the target's unit\n"):              # the found commit's file, then the target's
        (tree / "units" / "yerkd.service").write_text(text)
        git(tree, "add", "units/yerkd.service")
        git(tree, "-c", "user.email=nobody", "-c", "user.name=t", "-c", "commit.gpgsign=false", "commit", "-qm", "unit")
    target = git(tree, "rev-parse", "HEAD").stdout.strip()
    git(tree, "reset", "-q", "--hard", "HEAD~1")
    home = tmp_path / "units"
    u = Unit(tree, home)
    assert deploy.run(priv, state, target, tests=False, unit_file=True, sd=u, ask=u.ask, post=ok, sleep=nap, home=home) == 0
    assert "# the target's unit\n" in (home / "yerkd-fake.service").read_text() and where(tree) == ("main", target)


def test_every_way_out_before_the_restart_leaves_the_checkout_s_own_log_as_it_was(tmp_path, capsys, monkeypatch):
    """A failed check, a wait that gives up at the cap, a fault and a Ctrl-C in the wait: the checkout never moved, so its
    reflog has no new line. A tracked file changed in the wait refuses at the restart with today's words, a branch moved in
    it with the new line, each with no restart and the row "refused"; a fault in the move itself stops nothing, and one in the
    restart after the move takes the way back."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    f, ok = Fake(tree), (lambda p: {"ok": True})
    log = git(tree, "reflog").stdout

    def raises(e):
        def sleep(_s):
            raise e
        return sleep
    fails = lambda argv, **k: subprocess.CompletedProcess(argv, 1, "", "")       # noqa: E731
    assert deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=ok, sleep=nap, wall=fails) == 1
    f.rebuilding = True
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=ok, sleep=nap) == 1
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=ok, sleep=raises(OSError("the bus"))) == 1
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=ok, sleep=raises(KeyboardInterrupt())) == 130
    assert git(tree, "reflog").stdout == log and f.restarts == [] and where(tree) == ("main", ids[0])
    assert [r[3] for r in rows(state)] == ["tests failed", "gave up", "fault", "fault"]
    capsys.readouterr()
    for change, said in [(lambda: (tree / "f.txt").write_text("changed\n"), words.DIRTY),
                         (lambda: git(tree, "merge", "-q", "--ff-only", ids[1]), words.TREE_MOVED)]:
        def sleep(_s, change=change):
            change()
            f.rebuilding = False
        f.rebuilding = True
        assert deploy.run(priv, state, ids[2], tests=False, sd=f, ask=f.ask, post=ok, sleep=sleep) == 1
        assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} {said}",
                                                        f"{words.PLAIN} fast tests skipped"]
        assert f.restarts == [] and rows(state)[-1] == ("deploy", ids[0], ids[2], "refused", 0)
        assert (tree / "f.txt").read_text() in ("changed\n", "1\n")       # each change kept as it was made
        git(tree, "checkout", "-q", "--", "f.txt")
    assert where(tree) == ("main", ids[1])                            # the moved branch never moved back
    git(tree, "reset", "-q", "--hard", ids[0])
    real = deploy.move

    def stuck(tree_, on, commit):
        raise subprocess.CalledProcessError(128, ["git", "merge"])
    monkeypatch.setattr(deploy, "move", stuck)
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=ok, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} CalledProcessError in stuck",
                                                    f"{words.PLAIN} nothing was stopped", f"{words.PLAIN} fast tests skipped"]
    assert f.restarts == [] and where(tree) == ("main", ids[0]) and rows(state)[-1][3] == "fault"
    monkeypatch.setattr(deploy, "move", real)
    f.restart = lambda: (_ for _ in ()).throw(OSError("the bus did not answer")) if not f.restarts.append("x") and len(f.restarts) == 1 \
        else Fake.restart(f)
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=ok, sleep=nap) == 1
    assert f"{words.DONE} rolled back to {ids[0][:7]}" in capsys.readouterr().out.splitlines() and where(tree) == ("main", ids[0])
    assert rows(state)[-2:] == [("deploy", ids[0], ids[1], "fault", None), ("rollback", ids[1], ids[0], "proven", 0)]


def test_a_checkout_switched_in_the_wait_to_another_branch_on_the_same_commit_is_refused_at_the_restart(tmp_path, capsys):
    """The look at the restart minds the branch as well as the commit: the move would fast-forward whatever is checked out
    then, a branch the deploy never looked at."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f, ok = Fake(tree), (lambda p: {"ok": True})

    def sleep(_s):
        git(tree, "checkout", "-q", "-b", "side")                      # another branch, on the commit it was found on
        f.rebuilding = False
    f.rebuilding = True
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=ok, sleep=sleep) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} {words.TREE_MOVED}",
                                                    f"{words.PLAIN} fast tests skipped"]
    assert f.restarts == [] and where(tree) == ("side", ids[0]) and git(tree, "rev-parse", "main").stdout.strip() == ids[0]
    assert rows(state)[-1] == ("deploy", ids[0], ids[1], "refused", 0)


def test_a_deploy_to_the_commit_the_checkout_is_already_on_still_runs_its_checks_on_a_copy(tmp_path, capsys):
    """`yerk deploy` with no commit named, a restart with its proof: the commit is the checkout's own, and its checks run all
    the same, on a copy; one failing restarts nothing."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    assert open('f.txt').read() != '1\\n'\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    git(tree, "merge", "-q", "--ff-only", ids[1])                      # the checkout on the commit whose test fails
    f, ok, copy = Fake(tree), (lambda p: {"ok": True}), state / "deploy-check" / str(os.getpid())
    assert deploy.run(priv, state, sd=f, ask=f.ask, post=ok, sleep=nap, wall=f.wall) == 1
    assert capsys.readouterr().out.splitlines()[:2] == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} the fast tests failed"]
    assert [cwd for _, cwd in f.checks] == [copy] and f.restarts == [] and where(tree) == ("main", ids[1])
    git(tree, "merge", "-q", "--ff-only", ids[2])
    f.commit, log = ids[2], git(tree, "reflog").stdout
    assert deploy.run(priv, state, sd=f, ask=f.ask, post=ok, sleep=nap, wall=f.wall) == 0
    assert [cwd for _, cwd in f.checks[1:]] == [copy, copy] and f.restarts == [ids[2]] and not copy.exists()
    assert where(tree) == ("main", ids[2]) and git(tree, "reflog").stdout == log     # a move onto itself is none
    assert [r[1:4] for r in rows(state)] == [(ids[1], ids[1], "tests failed"), (ids[2], ids[2], "proven")]


def test_the_copy_is_gone_before_the_wait_and_a_target_named_by_its_branch_is_the_one_copied(tmp_path, capsys):
    """The checks' copy does not outlive them: no poll of the wait and no restart sees it. Named by a branch, the target is
    still the commit copied, never the checkout's own; the folder that holds the copies is the owner's alone."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    f, ok, seen, copy = Fake(tree), (lambda p: {"ok": True}), [], state / "deploy-check" / str(os.getpid())

    def wall(argv, **k):
        seen.append(("check", (k["tree"] / "f.txt").read_text(), k["tree"] == copy, stat.S_IMODE(copy.parent.stat().st_mode)))
        return subprocess.CompletedProcess(argv, 0, "", "")

    def asked(st):
        seen.append(("poll", copy.exists(), where(tree), len(f.restarts)))
        f.rebuilding = sum(s[0] == "poll" for s in seen) < 4           # the first polls see a rebuild: the wait goes round
        return Fake.ask(f, st)
    real = f.restart

    def restart():
        seen.append(("restart", copy.exists(), where(tree)))
        return real()
    f.restart = restart
    held = lambda at, p, s: {"of": 1, "hit": 1, "meaning": [], "missed": [], "none": ""}       # noqa: E731
    assert deploy.run(priv, state, "origin/main", sd=f, ask=asked, post=ok, sleep=nap, wall=wall, check=held) == 0
    assert [s for s in seen if s[0] == "check"] == [("check", "1\n", True, 0o700)]      # origin/main's file, not the checkout's
    waited = [s for s in seen[seen.index(("check", "1\n", True, 0o700)) + 1:] if s[0] == "poll" and s[3] == 0]      # after the checks
    assert len(waited) >= 3 and {s[1:3] for s in waited} == {(False, ("main", ids[0]))}
    assert ("restart", False, ("main", ids[1])) in seen and f.restarts == [ids[1]]


def test_the_sweep_never_removes_what_a_link_under_deploy_check_leads_to(tmp_path, capsys):
    """A dead pid's name that is a link out of the state folder: whatever the sweep does with the link, the folder it leads
    to and its files stay."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    f, away = Fake(tree), tmp_path / "away"
    (p := subprocess.Popen(["true"])).wait()
    (away / "kept").mkdir(parents=True)
    (away / "kept" / "file.txt").write_text("someone's\n")
    (state / "deploy-check").mkdir()
    (state / "deploy-check" / str(p.pid)).symlink_to(away)
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    assert (away / "kept" / "file.txt").read_text() == "someone's\n"


def test_a_sigterm_or_sighup_in_the_checks_ends_the_deploy_as_a_ctrl_c_there_does_and_the_copy_is_gone(tmp_path, capsys):
    """A stopped unit or a closed terminal while the checks run: the signal is a Ctrl-C there, so a check's own unit is
    stopped by its run and the copy is removed; the checkout never moved, nothing restarts, the handlers come back."""
    for sig in (signal.SIGTERM, signal.SIGHUP):
        (tmp_path / sig.name).mkdir()
        tree, ids = repo(tmp_path / sig.name, {"tests/test_x.py": "def test_x():\n    pass\n"})
        priv, state = layer(tmp_path / sig.name, tree, tests=["tests/test_x.py"])
        f, hits, copy = Fake(tree), [], state / "deploy-check" / str(os.getpid())

        def wall(argv, sig=sig, copy=copy, **k):
            assert copy.is_dir()
            os.kill(os.getpid(), sig)
            return subprocess.CompletedProcess(argv, 0, "", "")

        def mine(*a, hits=hits):                                       # the test's own: an uncaught signal would reach it
            hits.append(a)
        before = signal.signal(sig, mine)
        try:
            with pytest.raises(KeyboardInterrupt):
                deploy.run(priv, state, ids[1], sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=wall)
            assert signal.getsignal(sig) is mine                       # put back after the checks
        finally:
            signal.signal(sig, before)
        assert hits == [] and not copy.exists() and f.restarts == [] and where(tree) == ("main", ids[0])


def test_a_target_that_tracks_a_link_out_of_its_own_folder_cannot_be_copied_and_deploys_nothing(tmp_path, capsys):
    """The copy is the target's own files and nothing else: a tracked link that leads out of it is refused by the archive's
    reader (tarfile's data filter), so nothing is copied, checked or deployed, and the card names the fault."""
    tree, ids = repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
    priv, state = layer(tmp_path, tree, tests=["tests/test_x.py"])
    (tmp_path / "outside").mkdir()
    (tree / "out").symlink_to(tmp_path / "outside")
    git(tree, "add", "out")
    git(tree, "-c", "user.email=nobody", "-c", "user.name=t", "-c", "commit.gpgsign=false", "commit", "-qm", "a link out")
    target = git(tree, "rev-parse", "HEAD").stdout.strip()
    git(tree, "reset", "-q", "--hard", ids[0])
    f = Fake(tree)
    assert deploy.run(priv, state, target, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap, wall=f.wall) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} no copy of {target[:7]} to test",
                                                    f"{words.PLAIN} AbsoluteLinkError in copied"]
    assert f.checks == [] and f.restarts == [] and where(tree) == ("main", ids[0]) and rows(state)[-1][3] == "no copy"
    assert not (state / "deploy-check" / str(os.getpid())).exists()


# A deploy that changes the ledger's layout (build 13): the target's number read, never run; a sound copy kept before the
# checkout moves; no old build restarted onto a ledger it cannot open; `yerk deploy --ledger-back`, the way back.

def layout(*ns):
    """A yerk_ai/ledger.py whose MIGRATIONS lead with `ns`."""
    return "MIGRATIONS = [" + ", ".join(f"({n}, 'step {n}', None)" for n in ns) + "]\n"


def at_layout(tree, base, text):
    """A commit on `base` whose yerk_ai/ledger.py is `text` (None: the file gone), the tree put back on `base`."""
    p = tree / "yerk_ai" / "ledger.py"
    p.unlink() if text is None else p.write_text(text)
    git(tree, "add", "-A", "yerk_ai")
    git(tree, "-c", "user.email=nobody", "-c", "user.name=t", "-c", "commit.gpgsign=false", "commit", "-qm", "layout")
    sha = git(tree, "rev-parse", "HEAD").stdout.strip()
    git(tree, "reset", "-q", "--hard", base)
    return sha


def raw(db, sql, *args):
    """A query on a database file as it stands (read-only, never migrated): what this code's Ledger() refuses to open."""
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def counts(db):
    names = [r[0] for r in raw(db, "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'")]
    return {t: raw(db, f'SELECT count(*) FROM "{t}"')[0][0] for t in names}


def deploys(db):
    return [tuple(r) for r in raw(db, "SELECT kind, before, after, outcome, cut, note FROM deploys ORDER BY id")]


def filled(state):
    """The layer's ledger as this code makes it, at its layout, a few rows in it that hold no restart."""
    Ledger(state / "ledger.sqlite").close()
    con = sqlite3.connect(state / "ledger.sqlite")
    con.executescript("INSERT INTO turns DEFAULT VALUES; INSERT INTO turns DEFAULT VALUES; INSERT INTO health DEFAULT VALUES;")
    con.commit()
    con.close()


class Newer(Fake):
    """A daemon whose start on a tree with a newer layout migrates the ledger as Ledger.migrate does (the number written
    last; `to` forces one), then runs `sql`, the rows its start writes; its connection stays open, as a running daemon's does
    (the -wal and -shm stay). stop and start as the way back calls them, each in `log` with what was in place then."""
    def __init__(self, tree, state, bad=(), sql="", migrates=True, to=None):
        super().__init__(tree, connected=lambda commit: commit not in bad)
        self.state, self.sql, self.migrates, self.to, self.log, self.cons = state, sql, migrates, to, [], []

    def placed(self):
        files = sorted(p.name for p in self.state.iterdir() if p.name.startswith("ledger.sqlite"))
        return files, raw(self.state / "ledger.sqlite", "PRAGMA user_version")[0][0] if "ledger.sqlite" in files else None

    def restart(self):
        super().restart()
        n = self.to or deploy.schema(self.tree, "HEAD")
        if self.migrates and n and n > ledger.MIGRATIONS[-1][0]:
            con = sqlite3.connect(self.state / "ledger.sqlite", isolation_level=None)
            con.executescript(f"PRAGMA user_version = {n};" + self.sql)
            self.cons.append(con)
        self.log.append(("restart", self.commit))
        return True

    def stop(self):
        self.log.append(("stop", *self.placed()))
        return True

    def start(self):
        self.log.append(("start", *self.placed()))
        self.commit = deploy.head(self.tree)
        self.restarts.append(self.commit)
        return True


def hms(state):
    return time.strftime("%H:%M:%S", time.localtime(json.loads((state / "deploy-ledger" / "before.json").read_text())["at"]))


def test_schema_reads_the_targets_migrations_by_ast_and_never_runs_the_file(tmp_path):
    tree, ids = repo(tmp_path)
    real = at_layout(tree, ids[0], (REPO / "yerk_ai" / "ledger.py").read_text())
    assert deploy.schema(tree, real) == 3 == ledger.MIGRATIONS[-1][0] and deploy.schema(tree, ids[0]) == 3
    marker = tmp_path / "ran"
    cases = {"MIGRATIONS: list = [(1, 'a', f), (7, 'b', g), (3, 'c', h)]\n": 7,      # the highest, not the first nor the last
             "X = [(9, 'a', f)]\n": None,                                            # no MIGRATIONS
             "MIGRATIONS = list([(1, 'a', f)])\n": None, "MIGRATIONS = build()\n": None,   # built by a call
             "MIGRATIONS = [(ONE, 'a', f), (3, 'b', g)]\n": None, "MIGRATIONS = [('4', 'a', f)]\n": None,
             "MIGRATIONS = [(True, 'a', f)]\n": None, "MIGRATIONS = [(4.0, 'a', f)]\n": None,
             "MIGRATIONS = [(1, 'a', f), 2]\n": None, "MIGRATIONS = []\n": None,
             "MIGRATIONS = [(1, 'a', f)]\nMIGRATIONS += [(9, 'b', g)]\n": None,        # changed after it is set
             "MIGRATIONS = [(1, 'a', f)]\nMIGRATIONS.append((9, 'b', g))\n": None, "def (:\n": None,
             f"import pathlib\npathlib.Path({str(marker)!r}).write_text('ran')\nraise SystemExit(3)\n"
             "MIGRATIONS = [(1, 'a', f), (5, 'b', g)]\n": 5}                          # an import would write the marker
    assert {text: deploy.schema(tree, at_layout(tree, ids[0], text)) for text in cases} == cases and not marker.exists()
    assert deploy.schema(tree, at_layout(tree, ids[0], None)) is None and deploy.schema(tree, "0" * 40) is None


def test_a_target_at_the_ledgers_layout_keeps_no_copy_and_its_card_is_todays(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    target = at_layout(tree, ids[0], (REPO / "yerk_ai" / "ledger.py").read_text())   # the real file: 3, as the ledger
    f = Fake(tree)
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"{words.DONE} deployed {target[:7]}", f"{words.PLAIN} fast tests skipped", f"{words.DONE} yerkd up",
        f"{words.DONE} channel connected", f"{words.DONE} status answers", f"{words.DONE} running {target[:7]}",
        f"{words.DONE} rooms served: 1 of 1", f"{words.PLAIN} no turn cut"]
    assert not (state / "deploy-ledger").exists() and rows(state) == [("deploy", ids[0], target, "proven", 0)]


def test_a_target_below_the_ledgers_layout_is_refused_before_anything_moves(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    target, f = at_layout(tree, ids[0], layout(1, 2)), Fake(tree)
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} ledger is layout 3, this build 2"]
    assert f.restarts == [] and where(tree) == ("main", ids[0]) and not (state / "deploy-ledger").exists()
    assert rows(state) == [("deploy", ids[0], target, "refused", 0)]


@pytest.mark.parametrize("text, line, to", [(layout(1, 3, 4), "ledger layout 3 to 4: copy kept", 4),
                                            (None, "ledger layout unread: copy kept", None)])
def test_a_target_above_the_ledgers_layout_keeps_a_sound_copy_before_the_checkout_moves(tmp_path, capsys, monkeypatch, text, line, to):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)
    target, d, seen = at_layout(tree, ids[0], text), state / "deploy-ledger", {}
    f, real_keep, real_sound = Newer(tree, state, to=4 if to is None else None), deploy.keep, backup.sound

    def keep(*a, **k):
        seen["copied on"] = where(tree)
        return real_keep(*a, **k)

    def sound(db, name):                              # the old daemon writes a row while the copy is checked
        con = sqlite3.connect(state / "ledger.sqlite")
        con.execute("INSERT INTO turns DEFAULT VALUES")
        con.commit()
        con.close()
        return real_sound(db, name)

    def restart():                                    # what the disk holds when the restart comes
        seen.update(modes=[stat.S_IMODE(p.stat().st_mode) for p in (d, d / "before.sqlite", d / "before.json")],
                    files=sorted(p.name for p in d.iterdir()), facts=json.loads((d / "before.json").read_text()),
                    copy=counts(d / "before.sqlite"), restarted_on=where(tree))
        return Newer.restart(f)
    monkeypatch.setattr(deploy, "keep", keep)
    monkeypatch.setattr(backup, "sound", sound)
    f.restart = restart
    had = counts(state / "ledger.sqlite")
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"{words.DONE} deployed {target[:7]}", f"{words.PLAIN} {line}", f"{words.PLAIN} fast tests skipped",
        f"{words.DONE} yerkd up", f"{words.DONE} channel connected", f"{words.DONE} status answers",
        f"{words.DONE} running {target[:7]}", f"{words.DONE} rooms served: 1 of 1", f"{words.PLAIN} no turn cut"]
    assert seen["copied on"] == ("main", ids[0]) and seen["restarted_on"] == ("main", target)   # copied before the move
    assert seen["modes"] == [0o700, 0o600, 0o600] and seen["files"] == ["before.json", "before.sqlite"]
    assert seen["copy"] == {**had, "deploys": 1}                     # the ledger as it was, the deploy's begun row in it
    facts = seen.pop("facts")
    want_marks = {t: raw(d / "before.sqlite", f'SELECT coalesce(max(rowid), 0) FROM "{t}"')[0][0] for t in had}
    assert facts == {"at": pytest.approx(time.time(), abs=60), "version": 3, "to": to, "target": target, "before": ids[0],
                     "on": "main", "unit": "yerkd-fake", "marks": want_marks}
    assert want_marks["turns"] == 2 and counts(state / "ledger.sqlite")["turns"] == 3   # the row the copy missed is not marked
    shutil.copy(d / "before.sqlite", tmp_path / "opened.sqlite")
    assert Ledger(tmp_path / "opened.sqlite").version() == 3          # it opens as a ledger, at the old number
    assert (d / "before.sqlite").exists()                             # the deploy that made it keeps it


@pytest.mark.parametrize("how, why", [("unwritable", "PermissionError in keep"), ("unsound", "Unsound in unsound")])
def test_a_ledger_copy_that_cannot_be_made_or_is_not_sound_moves_nothing_and_keeps_the_older_copy(tmp_path, capsys, monkeypatch, how, why):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    d = state / "deploy-ledger"
    d.mkdir(mode=0o700)
    (d / "before.sqlite").write_bytes(b"an older copy")
    (d / "before.json").write_text('{"older": true}')
    old = {p.name: p.read_bytes() for p in d.iterdir()}

    def unsound(db, name):
        raise backup.Unsound("not ok")
    monkeypatch.setattr(backup, "sound", unsound) if how == "unsound" else d.chmod(0o500)
    target, f = at_layout(tree, ids[0], layout(1, 3, 4)), Newer(tree, state)
    try:
        code = deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap)
    finally:
        d.chmod(0o700)
    assert code == 1 and capsys.readouterr().out.splitlines() == [
        f"{words.NOT_DONE} not deployed", f"{words.PLAIN} no copy of the ledger was made", f"{words.PLAIN} {why}",
        f"{words.PLAIN} fast tests skipped"]
    assert f.restarts == [] and where(tree) == ("main", ids[0]) and {p.name: p.read_bytes() for p in d.iterdir()} == old
    assert rows(state) == [("deploy", ids[0], target, "refused", 0)]


@pytest.mark.parametrize("sql", ["", "INSERT INTO deploys DEFAULT VALUES; INSERT INTO deploys DEFAULT VALUES;",
                                 "CREATE TABLE newer (x);"])         # the deploys rows and an empty new table count nothing
def test_a_failed_proof_on_a_risen_ledger_with_nothing_since_the_copy_puts_the_copy_and_the_commit_back(tmp_path, capsys, monkeypatch, sql):
    noon(monkeypatch)
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)
    target = at_layout(tree, ids[0], layout(1, 3, 4))
    f = Newer(tree, state, bad={target}, sql=sql)
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out, at = capsys.readouterr().out.splitlines(), hms(state)
    assert out == [f"{words.NOT_DONE} {target[:7]} failed its proof", f"{words.PLAIN} ledger layout 3 to 4: copy kept",
                   f"{words.PLAIN} fast tests skipped", f"{words.DONE} yerkd up", f"{words.NOT_DONE} channel connected",
                   f"{words.DONE} status answers", f"{words.DONE} running {target[:7]}", f"{words.DONE} rooms served: 1 of 1",
                   f"{words.PLAIN} no turn cut", f"{words.DONE} rolled back to {ids[0][:7]}",
                   f"{words.PLAIN} ledger back to its {at} copy", f"{words.PLAIN} newer ledger set aside in trash",
                   f"{words.PLAIN} main moved back to {ids[0][:7]}", f"{words.PLAIN} origin/main is 1 ahead"]
    aside = list((state / "trash").glob("*/deploy-ledger-*"))
    assert len(aside) == 1 and sorted(p.name for p in aside[0].iterdir()) == ["ledger.sqlite", "ledger.sqlite-shm", "ledger.sqlite-wal"]
    assert raw(aside[0] / "ledger.sqlite", "PRAGMA user_version") == [(4,)]          # the newer ledger, whole, set aside
    assert raw(state / "ledger.sqlite", "PRAGMA user_version") == [(3,)] and not (state / "ledger.sqlite.back").exists()
    assert counts(state / "ledger.sqlite") == counts(state / "deploy-ledger" / "before.sqlite") | {"deploys": 2}
    assert where(tree) == ("main", ids[0]) and f.commit == ids[0]
    newer = ["ledger.sqlite", "ledger.sqlite-shm", "ledger.sqlite-wal"]
    assert f.log == [("restart", target), ("stop", newer, 4), ("start", ["ledger.sqlite"], 3)]   # stopped before a file moved
    assert deploys(state / "ledger.sqlite") == [("deploy", ids[0], target, "proof failed", 0, None),
                                                ("rollback", target, ids[0], "proven", None, "ledger back to its copy; 0 rows since the copy")]


@pytest.mark.parametrize("sql, said", [
    ("INSERT INTO turns DEFAULT VALUES;", ["1 row since the {at} copy", "most in turns: 1"]),
    ("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 123455) INSERT INTO message_links (tbl) "
     "SELECT 'x' FROM c; INSERT INTO turns DEFAULT VALUES;", ["123,456 rows since the {at} copy", "most in message_links: 123,455"]),
    ("DROP TABLE tamper;", ["rows since the {at} copy: unknown"]),                       # a table of the copy gone
    ("CREATE TABLE newer (x); INSERT INTO newer VALUES (1);", ["rows since the {at} copy: unknown"])])   # a new one with a row
def test_a_failed_proof_on_a_risen_ledger_with_rows_since_the_copy_moves_and_stops_nothing(tmp_path, capsys, monkeypatch, sql, said):
    noon(monkeypatch)
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)
    target = at_layout(tree, ids[0], layout(1, 3, 4))
    f = Newer(tree, state, bad={target}, sql=sql)
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 2
    out, at = capsys.readouterr().out.splitlines(), hms(state)
    assert out == [f"{words.NOT_DONE} {target[:7]} failed its proof", f"{words.PLAIN} ledger layout 3 to 4: copy kept",
                   f"{words.PLAIN} fast tests skipped", f"{words.DONE} yerkd up", f"{words.NOT_DONE} channel connected",
                   f"{words.DONE} status answers", f"{words.DONE} running {target[:7]}", f"{words.DONE} rooms served: 1 of 1",
                   f"{words.PLAIN} no turn cut", f"{words.NOT_DONE} rollback to {ids[0][:7]} never ran",
                   f"{words.PLAIN} old build cannot open the ledger", *[f"{words.PLAIN} {x.format(at=at)}" for x in said],
                   f"{words.PLAIN} `yerk deploy --ledger-back` undoes it"]
    assert all(words.width(x) <= words.PHONE and words.line(x) == x for x in out)
    assert f.log == [("restart", target)] and f.restarts == [target] and where(tree) == ("main", target)
    assert raw(state / "ledger.sqlite", "PRAGMA user_version") == [(4,)] and not (state / "trash").exists()
    note = said[0].split(" since")[0].replace(",", "") + " since the copy" if "unknown" not in said[0] else "rows since the copy unknown"
    assert deploys(state / "ledger.sqlite")[-1] == ("rollback", target, ids[0], "ledger kept", 0, note.replace("1 row ", "1 rows "))


def test_a_risen_ledger_with_no_copy_kept_stops_nothing_and_says_so(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)
    d = state / "deploy-ledger"                                       # a copy an earlier deploy kept, nothing written since it
    d.mkdir(mode=0o700)
    shutil.copy(state / "ledger.sqlite", d / "before.sqlite")
    (d / "before.json").write_text(json.dumps({"at": time.time(), "version": 3, "to": 4, "target": ids[0], "before": ids[0],
                                               "on": "main", "unit": "yerkd-fake", "marks": deploy.marks(d / "before.sqlite")}))
    target = at_layout(tree, ids[0], LAYOUT + "# the same layout read, a newer one run\n")
    f = Newer(tree, state, bad={target}, to=4)
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 2
    out = capsys.readouterr().out.splitlines()
    assert out[-3:] == [f"{words.NOT_DONE} rollback to {ids[0][:7]} never ran", f"{words.PLAIN} old build cannot open the ledger",
                        f"{words.PLAIN} no ledger copy is kept"]
    assert f.log == [("restart", target)] and where(tree) == ("main", target) and not (state / "trash").exists()
    assert deploys(state / "ledger.sqlite")[-1] == ("rollback", target, ids[0], "ledger kept", 0, "no copy kept")


def test_ledger_back_on_the_example_layer_is_refused_as_a_deploy_is(tmp_path, capsys, monkeypatch):
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch)
    capsys.readouterr()
    was = snapshot(state, tree)
    assert deploy.ledger_back(EXAMPLE_PRIVATE, state, force=True, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap,
                              systemd=lambda u: f, proc=tmp_path / "no-proc") == 1     # no daemon found to take the layer from
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} no private folder: pass --private"]
    assert snapshot(state, tree) == was and f.log == [("restart", target)]


def test_a_failed_proof_on_a_ledger_whose_number_did_not_rise_rolls_back_as_today(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    plain = at_layout(tree, ids[0], LAYOUT + "# the same layout\n")
    risen = at_layout(tree, ids[0], layout(1, 3, 4))
    f = Newer(tree, state, bad={plain, risen}, migrates=False)       # the new build never got as far as its migration
    assert deploy.run(priv, state, plain, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    today = capsys.readouterr().out.splitlines()
    assert today == [f"{words.NOT_DONE} {plain[:7]} failed its proof", f"{words.PLAIN} fast tests skipped", f"{words.DONE} yerkd up",
                     f"{words.NOT_DONE} channel connected", f"{words.DONE} status answers", f"{words.DONE} running {plain[:7]}",
                     f"{words.DONE} rooms served: 1 of 1", f"{words.PLAIN} no turn cut", f"{words.DONE} rolled back to {ids[0][:7]}",
                     f"{words.DONE} yerkd up", f"{words.DONE} channel connected", f"{words.DONE} status answers",
                     f"{words.DONE} running {ids[0][:7]}", f"{words.DONE} rooms served: 1 of 1", f"{words.PLAIN} no turn cut",
                     f"{words.PLAIN} main moved back to {ids[0][:7]}", f"{words.PLAIN} origin/main is 1 ahead"]
    assert deploy.run(priv, state, risen, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out = [x.replace(risen[:7], plain[:7]) for x in capsys.readouterr().out.splitlines()]
    assert out == [today[0], f"{words.PLAIN} ledger layout 3 to 4: copy kept", *today[1:]]      # its card, the copy said
    assert f.log == [("restart", plain), ("restart", ids[0]), ("restart", risen), ("restart", ids[0])] and where(tree) == ("main", ids[0])
    assert rows(state)[-2:] == [("deploy", ids[0], risen, "proof failed", 0), ("rollback", risen, ids[0], "proven", 0)]


def kept_ledger(tmp_path, monkeypatch, sql="INSERT INTO turns DEFAULT VALUES;", bad=()):
    """A deploy that raised the layout and failed its proof with `sql` written since the copy: the ledger kept, the tree and
    the daemon on the target. Returns what --ledger-back is given, and the deploy's commits."""
    noon(monkeypatch)
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)
    target = at_layout(tree, ids[0], layout(1, 3, 4))
    f = Newer(tree, state, bad={target, *bad}, sql=sql)
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 2
    return priv, state, tree, f, ids, target


def snapshot(state, tree):
    """Every file of the state folder byte for byte but a -shm (SQLite's shared index, which each reader writes by design),
    and where the checkout is."""
    return {str(p.relative_to(state)): p.read_bytes() for p in sorted(state.rglob("*")) if p.is_file() and not p.name.endswith("-shm")}, where(tree)


def test_ledger_back_is_refused_with_no_copy_kept_or_the_tree_elsewhere(tmp_path, capsys, monkeypatch):
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch)
    capsys.readouterr()
    git(tree, "reset", "-q", "--hard", ids[1])                       # the tree on neither the copy's target nor its before
    was = snapshot(state, tree)
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} the daemon's tree moved in the wait"]
    assert snapshot(state, tree) == was and f.log == [("restart", target)]
    git(tree, "reset", "-q", "--hard", target)
    (tree / "f.txt").write_text("changed\n")                         # a tracked file changed: the move back would fail
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} the daemon's tree has changes"]
    assert snapshot(state, tree)[0] == was[0] and f.log == [("restart", target)]
    git(tree, "checkout", "-q", "--", "f.txt")
    (state / "deploy-ledger" / "before.json").unlink()
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} no ledger copy is kept"] and f.log == [("restart", target)]


def test_ledger_back_with_rows_since_does_nothing_without_force_and_dry_run_changes_nothing(tmp_path, capsys, monkeypatch):
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch)
    capsys.readouterr()
    was, at = snapshot(state, tree), hms(state)
    assert deploy.ledger_back(priv, state, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.PLAIN} 1 row since the {at} copy", f"{words.PLAIN} most in turns: 1",
                                                    f"{words.NOT_DONE} nothing changed without --force"]
    assert deploy.ledger_back(priv, state, dry=True, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    assert capsys.readouterr().out.splitlines() == [f"{words.PLAIN} 1 row since the {at} copy", f"{words.PLAIN} most in turns: 1",
                                                    f"{words.PLAIN} would put the {at} copy back"]
    assert snapshot(state, tree) == was and f.log == [("restart", target)]
    con = sqlite3.connect(state / "ledger.sqlite")
    con.execute("DROP TABLE tamper")                                 # a count it cannot make is no zero either
    con.close()
    assert deploy.ledger_back(priv, state, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.PLAIN} rows since the {at} copy: unknown",
                                                    f"{words.NOT_DONE} nothing changed without --force"]
    assert f.log == [("restart", target)] and where(tree) == ("main", target)


@pytest.mark.parametrize("proven", [True, False])
def test_ledger_back_with_force_puts_the_copy_and_the_commit_back_and_ledgers_it(tmp_path, capsys, monkeypatch, proven):
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch, bad=() if proven else ("x",))
    capsys.readouterr()
    copy, at = (state / "deploy-ledger" / "before.sqlite").read_bytes(), hms(state)
    if not proven:
        f.connected = lambda commit: False                           # the old build fails its proof too
    code = deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap)
    out = capsys.readouterr().out.splitlines()
    proof = [f"{words.DONE} yerkd up", f"{words.NOT_DONE} channel connected", f"{words.DONE} status answers",
             f"{words.DONE} running {ids[0][:7]}", f"{words.DONE} rooms served: 1 of 1"]
    assert out == [f"{words.PLAIN} 1 row since the {at} copy", f"{words.PLAIN} most in turns: 1",
                   f"{words.DONE} rolled back to {ids[0][:7]}" if proven else f"{words.NOT_DONE} rollback to {ids[0][:7]} failed its proof",
                   f"{words.PLAIN} ledger back to its {at} copy", f"{words.PLAIN} newer ledger set aside in trash",
                   *([] if proven else proof), f"{words.PLAIN} main moved back to {ids[0][:7]}", f"{words.PLAIN} origin/main is 1 ahead"]
    assert code == (1 if proven else 2) and where(tree) == ("main", ids[0])
    assert raw(state / "ledger.sqlite", "PRAGMA user_version") == [(3,)] and (state / "deploy-ledger" / "before.sqlite").read_bytes() == copy
    newer = ["ledger.sqlite", "ledger.sqlite-shm", "ledger.sqlite-wal"]
    assert f.log == [("restart", target), ("stop", newer, 4), ("start", ["ledger.sqlite"], 3)]
    aside = list((state / "trash").glob("*/deploy-ledger-*"))
    assert len(aside) == 1 and raw(aside[0] / "ledger.sqlite", "SELECT count(*) FROM turns") == [(3,)]   # its row, set aside
    assert deploys(state / "ledger.sqlite")[-1] == ("rollback", target, ids[0], "proven" if proven else "proof failed", None,
                                                    "ledger back to its copy; 1 rows since the copy")


@pytest.mark.parametrize("cut", ["stop", "beside", "set_aside"])
def test_a_way_back_cut_at_any_step_never_starts_the_unit_and_a_second_run_finishes_it(tmp_path, capsys, monkeypatch, cut):
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch)
    capsys.readouterr()
    copy, spare = state / "deploy-ledger" / "before.sqlite", state / "ledger.sqlite.back"
    real = {"stop": f.stop, "beside": deploy.beside, "set_aside": deploy.set_aside}

    def cut_after(*a):
        real[cut](*a)
        raise KeyboardInterrupt(cut)
    monkeypatch.setattr(*(f, "stop", cut_after) if cut == "stop" else (deploy, cut, cut_after))
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 2
    assert capsys.readouterr().out.splitlines()[-2:] == [f"{words.NOT_DONE} KeyboardInterrupt in cut_after",
                                                         f"{words.PLAIN} `yerk deploy --ledger-back` undoes it"]
    assert [x[0] for x in f.log] == ["restart", "stop"]                                     # never started
    assert (state / "ledger.sqlite").exists() or spare.read_bytes() == copy.read_bytes()    # never empty with no whole .back
    assert (state / "ledger.sqlite").exists() == (cut != "set_aside")
    monkeypatch.setattr(f, "stop", real["stop"])
    monkeypatch.setattr(deploy, "beside", real["beside"])
    monkeypatch.setattr(deploy, "set_aside", real["set_aside"])
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert raw(state / "ledger.sqlite", "PRAGMA user_version") == [(3,)] and where(tree) == ("main", ids[0])
    assert f.log[-1] == ("start", ["ledger.sqlite"], 3) and f.commit == ids[0] and not spare.exists()
    aside = [p for d in (state / "trash").glob("*/deploy-ledger-*") for p in d.iterdir()]
    assert sorted(p.name for p in aside if not p.name.endswith("sqlite") or raw(p, "PRAGMA user_version") == [(4,)]) == [
        "ledger.sqlite", "ledger.sqlite-shm", "ledger.sqlite-wal"]                          # the newer ledger whole, set aside


def test_a_kept_copy_goes_after_the_next_proven_deploy_and_not_after_the_one_that_made_it_or_one_not_proven(tmp_path, capsys):
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    t1 = at_layout(tree, ids[0], layout(1, 3, 4))
    t2, t3 = at_layout(tree, t1, LAYOUT + "# 2\n"), at_layout(tree, t1, LAYOUT + "# 3\n")
    git(tree, "reset", "-q", "--hard", ids[0])
    f, kept = Newer(tree, state, bad={t2}, migrates=False), state / "deploy-ledger" / "before.sqlite"
    assert deploy.run(priv, state, t1, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0 and kept.exists()
    assert deploy.run(priv, state, t2, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1 and kept.exists()
    assert deploy.run(priv, state, ids[2], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1 and kept.exists()
    assert deploy.run(priv, state, t3, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    assert not (state / "deploy-ledger").exists()


def test_since_counts_rows_above_each_mark_but_the_deploys_and_is_unknown_when_it_cannot_count(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    filled(state)
    marks = deploy.marks(state / "ledger.sqlite")
    assert marks["turns"] == 2 and marks["health"] == 1 and marks["deploys"] == 0 and deploy.since(state, marks)[0] == 0

    def run_sql(sql):
        con = sqlite3.connect(state / "ledger.sqlite")
        con.executescript(sql)
        con.close()
    run_sql("INSERT INTO deploys DEFAULT VALUES; CREATE TABLE empty (x);")
    assert deploy.since(state, marks)[0] == 0                                               # the deploy's own, an empty table
    run_sql("INSERT INTO health DEFAULT VALUES; INSERT INTO turns DEFAULT VALUES; INSERT INTO turns DEFAULT VALUES;")
    assert deploy.since(state, marks) == (3, "turns", 2)
    assert deploy.since(state, {**marks, "gone": 0}) is None                                # a table of the copy gone
    run_sql("INSERT INTO empty VALUES (1);")
    assert deploy.since(state, marks) is None                                               # a new table with a row
    assert deploy.since(tmp_path, marks) is None and not (tmp_path / "ledger.sqlite").exists()   # no ledger in place


def test_every_new_card_line_is_whole_at_its_widest_value(tmp_path, capsys, monkeypatch):
    noon(monkeypatch)
    now = time.time()
    t = time.strftime("%H:%M:%S", time.localtime(now))
    facts = {"at": now}
    assert deploy.said(facts, (1_234_567, "message_links", 1_234_567)) == [
        f"{words.PLAIN} 1,234,567 rows since the {t} copy", f"{words.PLAIN} most in message_links: 1,234,567"]
    assert deploy.said(facts, None) == [f"{words.PLAIN} rows since the {t} copy: unknown"]
    assert deploy.said(facts, (1, "turns", 1)) == [f"{words.PLAIN} 1 row since the {t} copy", f"{words.PLAIN} most in turns: 1"]
    assert deploy.said(facts, (0, "attachments", 0)) == [f"{words.PLAIN} 0 rows since the {t} copy"]
    day = now - 86400
    assert deploy.stamp(day) == f"{time.strftime('%b', time.localtime(day))} {time.localtime(day).tm_mday}" == "Oct 20"
    widest = [*deploy.said(facts, (1_234_567, "message_links", 1_234_567)), *deploy.said(facts, None),
              f"{words.PLAIN} {words.LEDGER_HOW}", f"{words.PLAIN} {words.LEDGER_AHEAD}", f"{words.NOT_DONE} {words.NO_KEPT}",
              f"{words.PLAIN} {words.LEDGER_BACK.format(at=t)}", f"{words.PLAIN} {words.LEDGER_ASIDE}",
              f"{words.PLAIN} {words.WOULD_BACK.format(at=t)}", f"{words.NOT_DONE} {words.NOT_FORCED}",
              f"{words.PLAIN} {words.NO_LEDGER_COPY}", f"{words.PLAIN} {words.LEDGER_COPY_UNREAD}"]
    assert [words.width(x) for x in widest] == [40, 34, 39, 37, 34, 25, 34, 33, 34, 34, 32, 33]
    assert all(words.line(x) == x for x in widest)
    steps = [(n, f"step {n}", lambda db: None) for n in range(1, 13)]   # the ledger at 12, two digits each side, so the
    monkeypatch.setattr(ledger, "MIGRATIONS", steps)                    # comparison is with the ledger's number, not deploy's own
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    older, newer = at_layout(tree, ids[0], layout(1, 11)), at_layout(tree, ids[0], layout(1, 12, 13))
    f = Newer(tree, state, migrates=False)
    assert deploy.run(priv, state, older, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines()[1] == f"{words.PLAIN} ledger is layout 12, this build 11"
    assert deploy.run(priv, state, newer, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    assert capsys.readouterr().out.splitlines()[1] == f"{words.PLAIN} ledger layout 12 to 13: copy kept"
    assert words.width(f"{words.PLAIN} ledger is layout 12, this build 11") == 36 and words.width(f"{words.PLAIN} ledger layout 12 to 13: copy kept") == 35


# The deeper check's own (build 13): three edges closed on top of the build, then the breaks of mine that lived.

def test_rows_since_the_copy_are_unknown_when_a_table_ends_below_its_mark(tmp_path, capsys, monkeypatch):
    """Rows since the copy are counted by rowid above each table's mark. A migration that rebuilds a table under its own name
    renumbers its rows, and an emptied table starts again at 1: rows written after that sit at or below the mark and would
    count as none, and the way back by itself would set them aside. A table that ends below its mark makes the count unknown."""
    noon(monkeypatch)
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)

    def run_sql(sql):
        con = sqlite3.connect(state / "ledger.sqlite")
        con.executescript(sql)
        con.close()
    run_sql("".join(f"INSERT INTO cards (message_id) VALUES ('m{i}');" for i in range(10)) + "DELETE FROM cards WHERE message_id < 'm4';")
    marks = deploy.marks(state / "ledger.sqlite")
    assert (marks["cards"], marks["turns"]) == (10, 2) and deploy.since(state, marks)[0] == 0      # six rows, the highest at 10
    rebuilt = "CREATE TABLE c2 AS SELECT * FROM cards; DROP TABLE cards; ALTER TABLE c2 RENAME TO cards; INSERT INTO cards (message_id) VALUES ('n1');"
    target = at_layout(tree, ids[0], layout(1, 3, 4))
    f = Newer(tree, state, bad={target}, sql=rebuilt)                  # the migration rebuilds cards, the new daemon writes a row
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 2
    out, at = capsys.readouterr().out.splitlines(), hms(state)
    assert raw(state / "ledger.sqlite", "SELECT max(rowid), count(*) FROM cards") == [(7, 7)]       # the new row at 7, below the mark
    assert out[-4:] == [f"{words.NOT_DONE} rollback to {ids[0][:7]} never ran", f"{words.PLAIN} old build cannot open the ledger",
                        f"{words.PLAIN} rows since the {at} copy: unknown", f"{words.PLAIN} `yerk deploy --ledger-back` undoes it"]
    assert f.log == [("restart", target)] and where(tree) == ("main", target) and not (state / "trash").exists()
    assert deploys(state / "ledger.sqlite")[-1] == ("rollback", target, ids[0], "ledger kept", 0, "rows since the copy unknown")
    assert deploy.since(state, {**marks, "cards": 7})[0] == 0          # a table that ends AT its mark counts as before
    run_sql("DELETE FROM turns; INSERT INTO turns DEFAULT VALUES;")    # emptied, one row written: it ends at 1, below its 2
    assert deploy.since(state, {**marks, "cards": 7}) is None


def test_a_copy_cut_before_its_facts_are_written_leaves_no_older_facts_beside_it(tmp_path, capsys, monkeypatch):
    """keep() renames the new copy over the older one and then writes its facts. Cut between the two (or the facts not
    writable), the older deploy's facts stood beside the new copy: --ledger-back would count rows against the wrong marks and
    move the checkout to the wrong commit. The older facts go just before the rename, so no copy is kept then."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)
    d = state / "deploy-ledger"
    d.mkdir(mode=0o700)
    shutil.copy(state / "ledger.sqlite", d / "before.sqlite")           # a copy an earlier deploy kept, and its facts
    (d / "before.json").write_text(json.dumps({"at": time.time() - 3600, "version": 3, "to": 4, "target": ids[0], "before": ids[0],
                                               "on": "main", "unit": "yerkd-fake", "marks": deploy.marks(d / "before.sqlite")}))
    assert deploy.kept(state)["marks"]["turns"] == 2
    con = sqlite3.connect(state / "ledger.sqlite")
    con.execute("INSERT INTO turns DEFAULT VALUES")                    # the ledger moved on since that copy
    con.commit()
    con.close()

    def cut(path, text):
        raise OSError("cut")
    monkeypatch.setattr(deploy, "write_private", cut)
    target, f = at_layout(tree, ids[0], layout(1, 3, 4)), Newer(tree, state)
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} no copy of the ledger was made",
                                                    f"{words.PLAIN} OSError in cut", f"{words.PLAIN} fast tests skipped"]
    assert f.restarts == [] and where(tree) == ("main", ids[0])
    assert sorted(p.name for p in d.iterdir()) == ["before.sqlite"] and raw(d / "before.sqlite", "SELECT count(*) FROM turns") == [(3,)]
    assert deploy.kept(state) is None                                  # the new copy, and no facts of the older one beside it
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} no ledger copy is kept"] and f.log == []


def test_a_deploys_table_the_migration_changed_does_not_stop_the_way_back(tmp_path, capsys, monkeypatch):
    """Before the way back by itself the deploy reads its own row in the migrated ledger. A migration that changed a column it
    reads made that read raise out of run after the failed proof: no card, no way back, the tree left on the target. The way
    back runs all the same; the deploy's row stays begun in the restored ledger, and the card says its outcome is not there."""
    noon(monkeypatch)
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)
    target = at_layout(tree, ids[0], layout(1, 3, 4))
    f = Newer(tree, state, bad={target}, sql="ALTER TABLE deploys RENAME COLUMN proof TO proofs;")
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out, at = capsys.readouterr().out.splitlines(), hms(state)
    assert out == [f"{words.NOT_DONE} {target[:7]} failed its proof", f"{words.PLAIN} ledger layout 3 to 4: copy kept",
                   f"{words.PLAIN} fast tests skipped", f"{words.DONE} yerkd up", f"{words.NOT_DONE} channel connected",
                   f"{words.DONE} status answers", f"{words.DONE} running {target[:7]}", f"{words.DONE} rooms served: 1 of 1",
                   f"{words.PLAIN} no turn cut", f"{words.NOT_DONE} deploy outcome not in the ledger", f"{words.DONE} rolled back to {ids[0][:7]}",
                   f"{words.PLAIN} ledger back to its {at} copy", f"{words.PLAIN} newer ledger set aside in trash",
                   f"{words.PLAIN} main moved back to {ids[0][:7]}", f"{words.PLAIN} origin/main is 1 ahead"]
    newer = ["ledger.sqlite", "ledger.sqlite-shm", "ledger.sqlite-wal"]
    assert f.log == [("restart", target), ("stop", newer, 4), ("start", ["ledger.sqlite"], 3)] and where(tree) == ("main", ids[0])
    assert deploys(state / "ledger.sqlite") == [("deploy", ids[0], target, "begun", None, None),
                                                ("rollback", target, ids[0], "proven", None, "ledger back to its copy; 0 rows since the copy")]



def test_schema_reads_no_number_out_of_a_comment_a_string_or_another_list_of_the_targets_file(tmp_path):
    """The target's layout is the MIGRATIONS list itself, read as syntax: a higher number in a comment, in a string, or in a
    list of another name is never it, on whatever line the word MIGRATIONS stands."""
    tree, ids = repo(tmp_path)
    text = ('# MIGRATIONS will end at (9, "nine", f) one day\nNOTE = "MIGRATIONS = [(8, \'eight\', f)]"\n'
            "OLD_MIGRATIONS = [(7, 'seven', f)]\nMIGRATIONS = [(1, 'a', f), (4, 'b', g)]  # MIGRATIONS (6, later)\n")
    assert deploy.schema(tree, at_layout(tree, ids[0], text)) == 4



def test_a_copy_that_came_out_damaged_stops_the_deploy_whatever_the_ledger_in_place_says(tmp_path, capsys, monkeypatch):
    """SQLite's check is run on the copy just made, before it takes its name: a check of the ledger in place would pass a
    copy that did not come out whole. Here the copy is damaged after it is written and the ledger in place is sound."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)
    d, real = state / "deploy-ledger", backup.sound

    def sound(db, name):
        with (d / "before.sqlite.part").open("r+b") as fh:           # the first page's own tree and the next page, overwritten
            fh.seek(100)
            fh.write(b"\xff" * 8000)
        return real(db, name)
    monkeypatch.setattr(backup, "sound", sound)
    target, f = at_layout(tree, ids[0], layout(1, 3, 4)), Newer(tree, state)
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} not deployed", f"{words.PLAIN} no copy of the ledger was made",
                                                    f"{words.PLAIN} Unsound in sound", f"{words.PLAIN} fast tests skipped"]
    assert f.restarts == [] and where(tree) == ("main", ids[0]) and list(d.iterdir()) == []
    assert raw(state / "ledger.sqlite", "PRAGMA integrity_check") == [("ok",)]



def test_the_ledger_put_back_is_private_and_so_is_the_folder_the_newer_one_went_to(tmp_path, capsys, monkeypatch):
    """The copy goes back in place 0600 from the moment it is made beside the ledger, and the newer ledger (every row since)
    is set aside in a folder of its own that is 0700, whatever the umask."""
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch)
    old = os.umask(0o022)
    try:
        assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    finally:
        os.umask(old)
    aside = list((state / "trash").glob("*/deploy-ledger-*"))
    assert stat.S_IMODE((state / "ledger.sqlite").stat().st_mode) == 0o600 and not (state / "ledger.sqlite.back").exists()
    assert len(aside) == 1 and stat.S_IMODE(aside[0].stat().st_mode) == 0o700



def test_a_deploy_that_changes_no_layout_never_copies_the_ledger(tmp_path, monkeypatch):
    """Nothing of a layout change runs on a deploy without one, proven or rolled back: the copy is never made, not even one
    removed again before the deploy ends (a copy of the whole ledger on every deploy would otherwise pass unseen)."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    calls: list = []
    monkeypatch.setattr(deploy, "keep", lambda *a, **k: calls.append(a) or {})
    f = Fake(tree, connected=lambda commit: commit != ids[2])
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 0
    assert deploy.run(priv, state, ids[2], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert calls == [] and not (state / "deploy-ledger").exists() and f.restarts == [ids[1], ids[2], ids[1]]



def test_a_spare_that_is_not_the_kept_copy_is_never_put_in_place(tmp_path, capsys, monkeypatch):
    """A way back cut after the newer ledger was set aside leaves ledger.sqlite.back beside an empty place. The next run
    renames it in only when it is the kept copy byte for byte; one cut short while it was written is copied again."""
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch)
    copy, spare = state / "deploy-ledger" / "before.sqlite", state / "ledger.sqlite.back"
    for con in f.cons:
        con.close()
    for name in ("ledger.sqlite", "ledger.sqlite-wal", "ledger.sqlite-shm"):
        (state / name).unlink(missing_ok=True)
    spare.write_bytes(copy.read_bytes()[:4096])                        # a .back cut short, and no ledger in place
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert raw(state / "ledger.sqlite", "PRAGMA integrity_check") == [("ok",)] and raw(state / "ledger.sqlite", "PRAGMA user_version") == [(3,)]
    assert counts(state / "ledger.sqlite") == counts(copy) | {"deploys": 2} and not spare.exists()
    assert f.log[-1] == ("start", ["ledger.sqlite"], 3) and where(tree) == ("main", ids[0])



def test_a_way_back_cut_after_the_checkout_moved_is_finished_by_the_next_run(tmp_path, capsys, monkeypatch):
    """Cut between the checkout's move back and the unit's start, the copy is in place, the tree is on the commit before and
    the unit is stopped: the next run takes the tree on that commit as its own and starts the unit."""
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch)
    real = deploy.move

    def cut(*a):
        real(*a)
        raise KeyboardInterrupt("move")
    monkeypatch.setattr(deploy, "move", cut)
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 2
    assert where(tree) == ("main", ids[0]) and [x[0] for x in f.log] == ["restart", "stop"]      # the tree back, never started
    assert raw(state / "ledger.sqlite", "PRAGMA user_version") == [(3,)]
    monkeypatch.setattr(deploy, "move", real)
    capsys.readouterr()
    assert deploy.ledger_back(priv, state, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1   # nothing since: no --force
    assert capsys.readouterr().out.splitlines()[1] == f"{words.DONE} rolled back to {ids[0][:7]}"
    assert f.log[-1] == ("start", ["ledger.sqlite"], 3) and f.commit == ids[0] and where(tree) == ("main", ids[0])



def test_a_unit_that_does_not_stop_has_no_file_moved_under_it(tmp_path, capsys, monkeypatch):
    """The way back moves the ledger's files only once the unit is stopped: a stop that fails ends it there, exit 2, with
    every file and the checkout as they were."""
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch)
    capsys.readouterr()
    was = snapshot(state, tree)
    monkeypatch.setattr(f, "stop", lambda: False)
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 2
    assert capsys.readouterr().out.splitlines()[-2:] == [f"{words.NOT_DONE} OSError in way_back", f"{words.PLAIN} `yerk deploy --ledger-back` undoes it"]
    assert snapshot(state, tree) == was and f.log == [("restart", target)]



def test_a_way_back_by_itself_whose_own_proof_fails_ends_two(tmp_path, capsys, monkeypatch):
    """The copy and the commit before are put back by the deploy itself and the old build then fails its proof too: the
    ledger is restored all the same, the row says proof failed, and the deploy exits 2, not a rollback's 1."""
    noon(monkeypatch)
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)
    filled(state)
    target = at_layout(tree, ids[0], layout(1, 3, 4))
    f = Newer(tree, state, bad={target, ids[0]})                       # neither build connects
    assert deploy.run(priv, state, target, tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 2
    out, at = capsys.readouterr().out.splitlines(), hms(state)
    assert f"{words.NOT_DONE} rollback to {ids[0][:7]} failed its proof" in out and f"{words.PLAIN} ledger back to its {at} copy" in out
    assert raw(state / "ledger.sqlite", "PRAGMA user_version") == [(3,)] and where(tree) == ("main", ids[0])
    assert deploys(state / "ledger.sqlite")[-1][:4] == ("rollback", target, ids[0], "proof failed")



def test_facts_whose_copy_is_gone_are_no_kept_copy(tmp_path, capsys, monkeypatch):
    """before.json without before.sqlite beside it is no copy: --ledger-back says so before it stops anything (taking the
    facts alone, it stopped the unit and then found nothing to put back)."""
    priv, state, tree, f, ids, target = kept_ledger(tmp_path, monkeypatch)
    capsys.readouterr()
    (state / "deploy-ledger" / "before.sqlite").unlink()
    was = snapshot(state, tree)
    assert deploy.kept(state) is None
    assert deploy.ledger_back(priv, state, force=True, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    assert capsys.readouterr().out.splitlines() == [f"{words.NOT_DONE} no ledger copy is kept"]
    assert snapshot(state, tree) == was and f.log == [("restart", target)]



def test_a_daemon_that_came_back_on_another_commit_fails_its_proof(tmp_path, capsys):
    """The proof wants the daemon on the commit it was deployed to. One that came back up, connected and serving, on the
    commit before (the restart did not take the new tree) is not proven: the card says which commit is not running, and
    the deploy rolls back."""
    tree, ids = repo(tmp_path)
    priv, state = layer(tmp_path, tree)

    class Stuck(Fake):
        def restart(self):                             # up again, on the code it ran before
            self.restarts.append(deploy.head(self.tree))
            return True
    f = Stuck(tree)
    assert deploy.run(priv, state, ids[1], tests=False, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=nap) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"{words.NOT_DONE} {ids[1][:7]} failed its proof" and f"{words.NOT_DONE} running {ids[1][:7]}" in out
    assert f"{words.DONE} rolled back to {ids[0][:7]}" in out and f"{words.DONE} running {ids[0][:7]}" in out and where(tree) == ("main", ids[0])
    assert rows(state) == [("deploy", ids[0], ids[1], "proof failed", 0), ("rollback", ids[1], ids[0], "proven", 0)]
