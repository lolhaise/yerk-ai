"""Checks the one Yerk AI tool every worker has, `problem`: what its server writes in the worker's own folder and answers, what a
worker is given for it and what it is not (no secret, no port), and the daemon's half: the line read off that folder, masked again,
said once in the machine room and counted there, kept in the ledger and listed by the doctor; a room with people's words stay home.
Every room, folder and key here is made up, each key a canary built from pieces."""
import asyncio
import json
import os
import re
import threading
import time
from pathlib import Path

import pytest
from test_doctor import tree  # noqa: F401
from test_people_workers import people
from test_workers import FAKE, TOKEN_ONE, Busy, Record, Units, ended, setup  # noqa: F401

from yerk_ai import gates, mcp_server, workers

PROBLEM = ("Call this when the brief or the machine looks broken: a file the brief names is missing, a credential fails, a tool fails with no "
           "error or returns what cannot be right. Name what is broken in one line; never include a secret value, a token or any file's "
           "contents. It records the problem for the owner and returns at once. Nobody will answer during this run, so go on with what you can "
           "and put it in your report too.")
ACK = '"Recorded for the owner. Nobody will answer during this run: go on with what you can, and name it in your report."'
KEYS = ("sk-" + "ant-" + "x" * 30, "AKIA" + "A" * 16)                          # two canaries, each in the shape of its kind of key
TAG = "\U000e0041"                                                             # a character no screen shows
SPLIT = tuple(k[:12] + TAG + k[12:] for k in KEYS)


def served(monkeypatch, folder, tools=()):
    monkeypatch.setenv("YERK_WORK_DIR", str(folder))
    return mcp_server.worker_server(Path("/nonexistent-state"), "den", list(tools))


def said(srv, **args):
    """The tool's answer to one call, as the model reads it."""
    content = asyncio.run(srv.call_tool("problem", args))[0]
    return "\n".join(c.text for c in content)


def filed(folder):
    return [json.loads(x) for x in (Path(folder) / "problems.jsonl").read_text().splitlines()]


# T1 to T3: the tool
def test_a_workers_server_serves_problem_alone_or_with_the_two_it_is_given_under_its_own_words_and_answers_every_call_the_same(tmp_path, monkeypatch):
    srv = served(monkeypatch, tmp_path)
    tool, = asyncio.run(srv.list_tools())
    assert (tool.name, tool.description, mcp_server.PROBLEM) == ("problem", PROBLEM, PROBLEM)
    assert tool.inputSchema["required"] == ["what"] and tool.inputSchema["properties"]["kind"]["default"] == "other"
    assert re.findall(r"\w+", tool.inputSchema["properties"]["kind"]["description"].replace(" or ", " ")) == list(workers.PROBLEM_KINDS)
    both = served(monkeypatch, tmp_path, ["recall", "read_memory", "send", "worker"])
    assert sorted(t.name for t in asyncio.run(both.list_tools())) == ["problem", "read_memory", "recall"]
    before = int(time.time())
    assert said(srv, what="the notes file is not there", kind="file") == said(srv, what="a tool answers nothing") == ACK == mcp_server.json_out(
        mcp_server.PROBLEM_ACK)
    one, two = filed(tmp_path)
    assert [set(one), set(two)] == [{"at", "kind", "what"}] * 2 and type(one["at"]) is int and before <= one["at"] <= two["at"] <= time.time()
    assert (one["kind"], one["what"], two["kind"], two["what"]) == ("file", "the notes file is not there", "other", "a tool answers nothing")
    assert (tmp_path / "problems.jsonl").stat().st_mode & 0o777 == 0o600
    monkeypatch.delenv("YERK_WORK_DIR")                                          # a start by hand: today's tools
    assert [t.name for t in asyncio.run(mcp_server.worker_server(tmp_path, "den", ["recall"]).list_tools())] == ["recall"]
    assert asyncio.run(mcp_server.worker_server(tmp_path, "den", []).list_tools()) == []


@pytest.mark.parametrize("left", ["a link", "a FIFO", "a folder", "no folder"])
def test_a_write_that_fails_answers_the_same_at_once_and_follows_no_link_the_workers_shell_left(tmp_path, monkeypatch, capfd, left):
    work, other = tmp_path / "w", tmp_path / "other.txt"
    if left != "no folder":
        work.mkdir()
    other.write_text("as it was\n")
    if left == "a link":
        (work / "problems.jsonl").symlink_to(other)
    elif left == "a FIFO":
        os.mkfifo(work / "problems.jsonl")
    elif left == "a folder":
        (work / "problems.jsonl").mkdir()
    srv, got = served(monkeypatch, work), []
    call = threading.Thread(target=lambda: got.append(said(srv, what="the brief's folder is gone")), daemon=True)
    call.start()
    call.join(5)
    if held := call.is_alive():                                                  # a write that waits let go by a reader, so the run never hangs
        os.close(os.open(work / "problems.jsonl", os.O_RDONLY | os.O_NONBLOCK))
        call.join(5)
    assert not held and got == [ACK]
    out, err = capfd.readouterr()
    assert other.read_text() == "as it was\n" and out == "" and "problem: not written (" in err and "the brief's folder" not in err


class Launch:
    """The os module as workers.run sees it: its exec recorded with what the folder held then, its stdin left alone (the test run's
    own capture needs os.dup2 as it is)."""

    def __init__(self):
        self.ran = []

    def __getattr__(self, name):
        return getattr(os, name)

    def dup2(self, fd, onto):
        os.close(fd)

    def execvpe(self, file, argv, env):
        self.ran.append(argv)


def launched(monkeypatch, folder, account):
    """The argv of each claude workers.run execs for the worker in `folder`."""
    seen = Launch()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(account.config_dir))
    monkeypatch.setenv("YERK_TOKEN_FILE", str(account.token_file))
    with monkeypatch.context() as m:
        m.setattr(workers, "os", seen)
        workers.run(folder / "worker.json")
    return seen.ran


# T4 and T5: what a worker is given
@pytest.mark.parametrize("tools", [[], ["recall", "read_memory"]])
def test_every_worker_has_the_server_and_the_tool_and_its_unit_binds_a_secret_only_for_the_read_only_tools(setup, monkeypatch, tools):  # noqa: F811
    s = setup
    state = s.tmp / "state"
    (state / "workers").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(s.tmp))
    key = state / "worker-secret"
    key.write_text("made-up\n")
    (state / "yerkd.json").write_text(json.dumps({"port": 9, "worker_secret_file": str(key)}))
    w = s.make({"r": Busy()}, launcher=Record(state), yerk_tools=tools)
    out = asyncio.run(w.start("r", "look"))
    folder = Path(out["staging"])
    spec = json.loads((folder / "worker.json").read_text())
    yerk = json.loads((folder / "mcp.json").read_text())["mcpServers"]["yerk"]
    assert yerk["env"]["YERK_WORK_DIR"] == str(folder) and yerk["args"][-1] == ",".join(tools) and spec.get("yerk_tools", []) == tools
    for more in ({}, {"need": {"day": "2026-12-09", "n": 1}}, {"people": True}):           # a room's, a need's, a room with people's
        bound = {p.name for p, _ in w.launcher.back({**spec, **more}, folder, {})}
        assert ({"yerkd.json"} <= bound) == bool(tools) and ("worker-secret" in bound) == (bool(tools) and "people" not in more), more
    argv, = launched(monkeypatch, folder, s.accounts[0])
    assert argv[argv.index("--mcp-config") + 1] == str(folder / "mcp.json")
    assert argv[argv.index("--allowedTools") + 1] == ",".join(["mcp__yerk__problem", *(f"mcp__yerk__{t}" for t in tools)])


@pytest.mark.parametrize("more", [{}, {"people": True, "token_file": "/nonexistent/claude-one.token"}, {"yerk_tools": ["recall"]}])
def test_a_workers_gate_lets_problem_through_for_every_worker_and_no_other_tool_of_yerks_it_was_not_given(tmp_path, more):
    spec = {"room": "den", "gate": {}, **more}

    def asked(tool, **ti):
        return gates.worker_check({"tool_name": tool, "tool_input": ti, "cwd": str(tmp_path)}, tmp_path, spec)
    assert asked("mcp__yerk__problem", what="a file is missing", kind="file") == {}
    assert (asked("mcp__yerk__recall", query="x") == {}) == ("yerk_tools" in more)
    for tool in ("send", "schedule", "worker", "hold", "problems", "problem__x"):
        got = asked(f"mcp__yerk__{tool}", text="x")["hookSpecificOutput"]
        assert got["permissionDecision"] == "deny" and "not one of this worker's tools" in got["permissionDecisionReason"], tool
    assert gates.ALWAYS == ("problem",)


def test_a_people_rooms_own_hidden_worker_has_the_tool_and_no_secret_for_it(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    out = asyncio.run(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes."}))
    folder = Path(out["staging"])
    spec = json.loads((folder / "worker.json").read_text())
    yerk = json.loads((folder / "mcp.json").read_text())["mcpServers"]["yerk"]
    assert spec["people"] is True and yerk["args"][-4:] == ["worker", str(p.state), "family-room", ""] and not (folder / "memory.token").exists()
    assert yerk["env"] == {"PYTHONPATH": str(p.repo), "YERK_WORK_DIR": str(folder)}
    bound = [q for q, _ in p.units.back(spec, folder, p.units.calls[0]["env"])]
    assert folder in bound and p.repo in bound and p.state / "yerkd.json" not in bound and p.y.worker_secret_file not in bound
    assert gates.worker_check({"tool_name": "mcp__yerk__problem", "tool_input": {"what": "x"}, "cwd": str(folder)}, folder, spec) == {}
