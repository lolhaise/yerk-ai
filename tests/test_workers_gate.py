"""Checks that a worker's tool calls pass the same gates (the approval rules) as a room's, with deletes held to
its own folder: the hook workers.py writes into a worker's settings, and what gates.worker_check answers. Every
folder is under pytest's tmp_path and the file to delete is delete-target; nothing here deletes anything."""

from __future__ import annotations

import asyncio
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from test_workers import Busy, Units, ended, setup  # noqa: F401  (setup is the workers fixture)
from yerk_ai import gates, workers


@pytest.fixture
def worker(tmp_path: Path) -> tuple[Path, dict, Path]:
    folder = tmp_path / "workers" / "w1"
    folder.mkdir(parents=True)
    (folder / "delete-target").write_text("x")
    (tmp_path / "workers" / "delete-target").write_text("x")
    private = tmp_path / "private"
    private.mkdir()
    spec = {"room": "r", "gate": {"trash": ["trash"], "private": str(private)}}
    (folder / "worker.json").write_text(json.dumps(spec))
    return folder, spec, private


def ask(folder: Path, spec: dict, tool: str, **ti: str) -> dict:
    return gates.worker_check({"tool_name": tool, "tool_input": ti, "cwd": str(folder)}, folder, spec)


def denied(out: dict) -> str:
    """The reason when the hook says deny, else ""."""
    h = out.get("hookSpecificOutput") or {}
    return str(h.get("permissionDecisionReason", "")) if h.get("permissionDecision") == "deny" else ""


def test_a_plain_delete_in_the_workers_folder_goes_to_the_trash(worker) -> None:
    folder, spec, _ = worker
    out = ask(folder, spec, "Bash", command="rm delete-target", description="tidy up")
    assert out["hookSpecificOutput"]["updatedInput"] == {"command": "trash -- delete-target", "description": "tidy up"}


@pytest.mark.parametrize("command", ["rm ../delete-target", "cd .. && rm delete-target", "timeout 5 rm -r ..",
                                     "taskset -c 1 ls", "rm *", "echo 'open"])
def test_what_the_room_gate_refuses_the_worker_gate_refuses(worker, command: str) -> None:
    folder, spec, _ = worker
    assert denied(ask(folder, spec, "Bash", command=command))


@pytest.mark.parametrize("command", ["git push origin main", "gh pr create -t x -b y", "npm publish"])
def test_an_external_action_is_refused_never_held(worker, command: str) -> None:
    folder, spec, _ = worker
    why = denied(ask(folder, spec, "Bash", command=command))
    assert "external action" in why and "never takes one" in why


def test_a_write_to_yerks_config_or_a_restart_of_it_is_refused(worker) -> None:
    folder, spec, private = worker
    assert "rooms.toml" in denied(ask(folder, spec, "Write", file_path=str(private / "rooms.toml"), content="x"))
    assert "restart" in denied(ask(folder, spec, "Bash", command="systemctl --user restart yerkd"))


@pytest.mark.parametrize(("tool", "ti"), [("Bash", {"command": "ls -la"}), ("Bash", {"command": "python -m pytest -q"}),
                                          ("Bash", {"command": "grep -rn 'rm -rf' ."}), ("Read", {"file_path": "notes.md"}),
                                          ("Write", {"file_path": "notes.md", "content": "x"}),
                                          ("WebFetch", {"url": "https://example.com", "prompt": "read it"})])
def test_ordinary_calls_pass_untouched(worker, tool: str, ti: dict) -> None:
    folder, spec, _ = worker
    assert gates.worker_check({"tool_name": tool, "tool_input": ti, "cwd": str(folder)}, folder, spec) == {}


def test_the_hook_fails_closed_on_a_call_it_cannot_read(worker, monkeypatch, capsys) -> None:
    folder, _, _ = worker
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json"))
    assert gates.worker_hook(folder) == 0
    assert denied(json.loads(capsys.readouterr().out))


def test_the_hook_command_as_written_runs_with_claudes_bare_environment(worker) -> None:
    folder, _, _ = worker
    cmd = json.loads(workers.gate_settings(folder).read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    payload = {"tool_name": "Bash", "tool_input": {"command": "rm ../delete-target"}, "cwd": str(folder)}
    r = subprocess.run(["sh", "-c", cmd], input=json.dumps(payload), capture_output=True, text=True, cwd=folder,
                       env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")}, timeout=60)
    assert r.returncode == 0 and "outside the work folder" in denied(json.loads(r.stdout))
    assert (folder.parent / "delete-target").exists()


def test_a_worker_is_launched_with_the_gate_hook_on_every_tool_call(setup) -> None:  # noqa: F811
    s = setup

    async def go():
        w = s.make({"r": Busy()})
        w.gate = {"trash": ["trash"], "private": str(s.tmp / "private")}
        w.begin(asyncio.get_running_loop())
        out = await w.start("r", 'FAKE report="gated"', account="one")
        return out, await ended(s.ledger, out["id"], relay="waiting")
    out, row = asyncio.run(go())
    folder = Path(out["staging"])
    hook = json.loads((folder / "settings.json").read_text())["hooks"]["PreToolUse"][0]
    assert hook["matcher"] == "*" and hook["hooks"][0]["type"] == "command"
    assert hook["hooks"][0]["command"].endswith(f"-m yerk_ai.gates worker-hook {folder}")
    argv = json.loads((folder / "fake-record.json").read_text())["argv"]
    assert argv[argv.index("--settings") + 1] == str(folder / "settings.json")
    assert json.loads((folder / "worker.json").read_text())["gate"]["trash"] == ["trash"]
    assert "pass Yerk AI's gates" in (folder / "PROMPT.md").read_text() and row["exit"] == "done"


class Still(Units):
    """The launcher with its unit never run: a start leaves its folder written and nothing running."""

    def start(self, unit, argv, env, cwd, out, err, cap, post):
        self.calls.append({"unit": unit})


@pytest.mark.parametrize(("own", "room", "want"), [(400000, 0, 400000), (50000, 300000, 100000), (2000000, 300000, 1000000),
                                                   (None, 300000, 300000), (0, 300000, None), (None, 0, None), (None, None, None)])
def test_a_workers_settings_carry_its_compaction_window_beside_the_same_gate(setup, own, room, want) -> None:  # noqa: F811
    """Claude Code 2.1.334 compacts a -p run on a 1M model near 400K tokens unless its settings say a window: a worker's
    --settings says [workers] compact_window, clamped as a room's is, else the window of the room it starts for (the
    daemon's `window`); 0, or no window anywhere, writes no key and the file as a one-argument gate_settings writes it."""
    s = setup

    async def go():
        w = s.make({"r": Busy()}, launcher=Still())
        w.conf.compact_window, w.window = own, None if room is None else {"r": room}.__getitem__
        return await w.start("r", "a brief", account="one")
    folder = Path(asyncio.run(go())["staging"])
    text = (folder / "settings.json").read_text()
    got, plain = json.loads(text), workers.gate_settings(folder).read_text()
    assert got.get("autoCompactWindow") == want and sorted(got) == (["autoCompactWindow", "hooks"] if want else ["hooks"])
    assert got["hooks"] == json.loads(plain)["hooks"] and (want or text == plain)
    assert json.loads((folder / "worker.json").read_text())["settings"] == str(folder / "settings.json")


def test_a_workers_window_comes_from_the_room_it_starts_for_by_way_of_the_daemon(tmp_path) -> None:
    """[workers] compact_window unset: the room's rooms.toml compact_window, else budgets.toml [session]'s, both clamped;
    with it set, that number for every room; with the daemon's own budgets file untouched (a copy of the example layer)."""
    import shutil

    from yerk_ai.config import EXAMPLE_PRIVATE
    from yerk_ai.daemon import Yerkd
    private, state = tmp_path / "private", tmp_path / "state"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    state.mkdir()
    base = (private / "rooms.toml").read_text()
    (private / "rooms.toml").write_text(base.replace("[rooms.example-room]\n", "[rooms.example-room]\ncompact_window = 2000000\n", 1))
    y = Yerkd(private, state)
    y.budgets = {**y.budgets, "session": {**y.budgets.get("session", {}), "compact_window": 300000}}
    assert y.workers.conf.compact_window is None and y.workers.window is not None
    assert (y.workers.window("example-room"), y.workers.window("example-quiet"), y.workers.window("no-such-room")) == (1000000, 300000, 0)
    assert workers.settings(state, {"compact_window": 50000}).compact_window == 50000
    assert workers.settings(state, {"compact_window": 0}).compact_window == 0 and workers.settings(state, {}).compact_window is None


def test_an_addon_tool_the_worker_was_given_runs_and_any_other_mcp_tool_is_refused(worker) -> None:
    """Need 83 of 2026-11-10: a worker may drive the room's browser when its start gave it the tool, and nothing else."""
    folder, spec, _ = worker
    spec = {**spec, "addon_tools": ["mcp__hands__browser"], "yerk_tools": ["recall"]}
    assert ask(folder, spec, "mcp__hands__browser", action="open", url="https://example.com/") == {}
    assert ask(folder, spec, "mcp__hands__browser", action="fields", tab="ABCDEF123456", confirmed="false") == {}
    assert ask(folder, spec, "mcp__yerk__recall", query="the form") == {}
    for tool in ("mcp__hands__desktop", "mcp__hands__browser_x", "mcp__yerk__send", "mcp__other__browser"):
        assert "not one of this worker's tools" in denied(ask(folder, spec, tool, action="open")), tool


@pytest.mark.parametrize("confirmed", [True, "true", "yes"])
def test_an_addon_call_that_carries_the_owners_word_is_refused_in_a_worker(worker, confirmed) -> None:
    folder, spec, _ = worker
    spec = {**spec, "addon_tools": ["mcp__hands"]}
    out = gates.worker_check({"tool_name": "mcp__hands__browser", "cwd": str(folder),
                              "tool_input": {"action": "click", "tab": "ABCDEF123456", "label": "Get my quote", "confirmed": confirmed}},
                             folder, spec)
    assert "acts on the owner's word" in denied(out) and "Leave that step ready" in denied(out)


def test_an_add_on_the_room_gives_every_worker_is_one_of_its_tools_and_the_owners_word_on_it_is_still_refused(setup) -> None:  # noqa: F811
    """A room's worker_addons pass the gate as a named add-on does (`given`); a call on one that carries `confirmed` is
    refused all the same, and a Yerk AI tool the worker was not given stays refused."""
    s = setup

    async def go():
        w = s.make({"r": Busy()})
        w.room_confs["r"] = {"model": "m", "allow": ["mcp__mailbox__search", "mcp__mailbox__archive"],
                             "worker_addons": ["mailbox"], "mcp": {"mailbox": {"type": "stdio", "command": "mailbox"}}}
        w.begin(asyncio.get_running_loop())
        out = await w.start("r", 'FAKE report="x"', account="one")
        await ended(s.ledger, out["id"], relay="waiting")
        return out
    folder = Path(asyncio.run(go())["staging"])
    spec = json.loads((folder / "worker.json").read_text())
    assert gates.given("mcp__mailbox__search", spec) and gates.given("mcp__mailbox__archive", spec)
    call = lambda tool, **ti: gates.worker_check({"tool_name": tool, "tool_input": ti, "cwd": str(folder)}, folder, spec)  # noqa: E731
    assert call("mcp__mailbox__search", query="from:clinic") == {}
    assert "acts on the owner's word" in denied(call("mcp__mailbox__archive", id="1", confirmed="true"))
    assert "not one of this worker's tools" in denied(call("mcp__yerk__send", text="hi"))
