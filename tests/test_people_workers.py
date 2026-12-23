"""Checks a worker started from a room with people (privacy not the owner's, shell = "trusted"): it starts for its own room only,
within its limits, in a unit that hides the home but its own folder, its room's work folder and layer and Yerk's code (no .git);
its memory server reads its own room's lines under a token of its own; its shell runs inside the wall its room's does; and its
add-ons, its room's own worker_addons alone, are served from outside its unit. An owner room's worker is as it was."""
import asyncio
import contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_deploy_wall import own_folder
from test_jobs import FakeSystemd, Rec
from test_trusted_room import TOOLS, layout
from test_workers import ROOT, Busy, Record

from yerk_ai import config, gates, jobs, mcp_server, nolink, words, workers
from yerk_ai import words as W
from yerk_ai.accounts import store_token
from yerk_ai.daemon import Yerkd

TOKEN = "sk-" + "ant-oat01-" + "Fam" * 30           # a made-up token, built from pieces as the worker tests build theirs
NET = '[rooms.family-room.sandbox.network]\nstrictAllowlist = true\nallowedDomains = ["example.org"]\n'
BROWSER = {"type": "stdio", "command": "/opt/example/browser/run", "args": ["--headless", "--profile", "/opt/example/profile"],
           "env": {"BROWSER_MODE": "plain"}}


class Walls(Record):
    """Record, keeping each start's environment and cap, and each add-ons unit (serve) and stop in the order they came."""

    def __init__(self, state=None, hidden=(), home="open", reach=None):
        super().__init__(state, hidden)
        self.home, self.reach, self.order, self.served = home, reach or (lambda: ()), [], []

    def start(self, unit, argv, env, cwd, out, err, cap, post):
        self.calls.append({"unit": unit, "cwd": cwd, "env": dict(env), "cap": cap})
        self.order.append(("start", unit))

    def serve(self, unit, argv, env, cwd, cap, sockets):
        self.served.append({"unit": unit, "argv": list(argv), "env": dict(env), "cap": cap, "sockets": list(sockets)})
        self.order.append(("serve", unit))

    def stop(self, unit):
        self.order.append(("stop", unit))


def people(tmp_path, monkeypatch, mom=f'shell = "trusted"\ntools = {TOOLS}\n{NET}', kind="needs"):
    """The trusted room layout (test_trusted_room): an owner room `work-room` and the people room `family-room` (its own layer,
    `mom`), each account's token stored, the launcher Walls under [workers] home `kind`; a fake checkout, python, site-packages
    and trash under the scratch home, since the real ones lie outside it and a hidden unit binds back nothing outside it."""
    home, private, state = layout(tmp_path, monkeypatch, mom=mom)
    y = Yerkd(private, state)
    repo, py, site, trash = home / "yerk-ai", home / ".local" / "share" / "uv" / "python" / "cpython-x", home / ".local" / "lib" / "python3.14" / "site-packages", home / "bin" / "trash"
    for d in (repo / ".git" / "objects", repo / "yerk_ai", py, home / "plug" / ".git", state / "docs", trash.parent, home / ".cache" / "yerk" / "uv"):
        d.mkdir(parents=True, exist_ok=True)
    trash.write_text("#!/bin/sh\n")
    trash.chmod(0o755)
    monkeypatch.setenv("PATH", f"{trash.parent}:{os.environ['PATH']}")
    monkeypatch.setattr(workers, "PACKAGE", repo / "yerk_ai")
    monkeypatch.setattr(workers, "pythons", lambda: [py], raising=False)      # raising: the guard below runs on main too
    monkeypatch.setattr(workers, "sites", lambda: [site], raising=False)
    reach = [(repo, "repo"), (home / "plug", "repo"), (home / ".cache" / "yerk" / "uv", "rw"), (home / "tools" / "pr-check", "ro")]
    y.workers.launcher = units = Walls(state, y.hidden, kind, lambda: reach)
    y.workers.gate = {**y.workers.gate, "trash": ["trash"]}
    for name in ("work-room", "family-room"):
        y.rooms[name] = Busy()                                 # never idle: a relay waits, the card has the result
    for a in y.accounts:
        store_token(a, TOKEN)
    (state / "yerkd.json").write_text(json.dumps({"port": 9, "worker_secret_file": str(y.worker_secret_file)}))
    return NS(y=y, units=units, home=home, private=private, state=state, repo=repo, py=py, site=site, trash=trash, reach=reach)


def go(*calls):
    async def run():
        return [await c for c in calls]
    return asyncio.run(run())


def test_a_people_room_starts_its_own_worker_in_a_hidden_unit_and_one_without_the_trusted_shell_is_still_refused(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes."}))
    assert out["ok"] and out["room"] == "family-room", out
    folder, call = Path(out["staging"]), p.units.calls[0]
    spec = json.loads((folder / "worker.json").read_text())
    assert spec["people"] is True and spec["layer"] == str((p.private / "mom").resolve()) and spec["hidden"] is True
    props = p.units.sandbox(folder, call["env"])[1::2]
    assert f"TemporaryFileSystem={p.home}:ro" in props and "PrivatePIDs=yes" in props and p.units.home == "needs"   # the hidden kind
    assert p.units.hides({"room": "work-room"}) is False                                  # an owner room's worker there: open
    prompt = (folder / "PROMPT.md").read_text()
    work = p.state / "rooms" / "family-room" / "work"
    assert (f"- A file meant for the room goes in its work folder, {work}: the one place the room can read it, and your shell writes "
            "there. Before you end, copy there what the room needs from your folder, your browser's files too: the room never reads "
            "yours.\n") in prompt
    go(p.y.workers.complete(out["id"]))
    for layer in (".", "secrets", "secrets/keys", "memory", "main", str(p.state), str(p.state / "rooms" / "family-room")):   # not its own
        p.y.room_confs["family-room"]["layer"] = layer
        assert go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"})) == [{"ok": False, "line": W.WORKERS_OWNER_ONLY}], layer
        if layer not in ("memory", "main"):          # the launcher's own fence too, for a start that came past the daemon's
            assert go(p.y.workers.start("family-room", "x", people=True)) == [{"ok": False, "error": (
                "room family-room has no layer of its own, and a worker from a room with people reads that alone")}], layer
    p.y.room_confs["family-room"]["layer"] = "mom"
    shut = tmp_path / "shut"                                    # a people room with no trusted shell: refused as on main
    q = people(shut, monkeypatch, mom='tools = ["Read", "Grep", "Glob"]\n')
    for req in ({"action": "start", "brief": "x"}, {"action": "list"}, {"action": "report", "id": out["id"]}, {"action": "stop", "id": out["id"]}):
        assert go(q.y.tool_worker("family-room", req)) == [{"ok": False, "line": W.WORKERS_OWNER_ONLY}], req
    assert q.units.calls == [] and not q.y.people("family-room") and p.y.people("family-room") and not p.y.people("work-room")


def test_a_people_room_reaches_its_own_workers_only_and_the_install_keeps_every_form(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    p.y.workers.conf.per_account = 5
    named, owners = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x", "room": "work-room"}),
                       p.y.tool_worker("work-room", {"action": "start", "brief": "the owner's own"}))
    assert named == {"ok": False, "line": W.WORKER_OWN_ROOM.format(room="work-room")}
    mine, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}))
    listed, = go(p.y.tool_worker("family-room", {"action": "list"}))
    assert [r["id"] for r in listed["workers"]] == [mine["id"]]
    made_up = "zz9zz9"
    for action in ("report", "stop"):
        theirs, nobody = go(p.y.tool_worker("family-room", {"action": action, "id": owners["id"]}),
                            p.y.tool_worker("family-room", {"action": action, "id": made_up}))
        assert json.dumps(theirs).replace(owners["id"], made_up) == json.dumps(nobody) == json.dumps({"ok": False, "error": f"no worker {made_up!r}"})
    report, = go(p.y.tool_worker("family-room", {"action": "report", "id": mine["id"]}))
    assert report["ok"] and report["id"] == mine["id"]
    assert p.y.workers.ledger.worker_get(owners["id"])["finished"] is None                # nothing stopped it
    every, = go(p.y.control({"worker": {"action": "list"}}, {"kind": "install", "room": ""}))
    assert {r["id"] for r in every["workers"]} == {owners["id"], mine["id"]}
    stop, = go(p.y.tool_worker("family-room", {"action": "stop", "id": mine["id"]}))
    assert stop["ok"] and ("stop", mine["unit"]) in p.units.order


def test_a_people_rooms_start_takes_no_account_or_model_is_capped_ignores_now_and_runs_one_at_a_time(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    w = p.y.workers
    ask = {"action": "start", "brief": "x"}
    acct, model = go(p.y.tool_worker("family-room", {**ask, "account": "a0"}), p.y.tool_worker("family-room", {**ask, "model": "m2"}))
    assert acct == {"ok": False, "line": W.WORKER_HERE_ACCOUNT} and model == {"ok": False, "line": W.WORKER_HERE_MODEL}
    assert go(p.y.tool_worker("family-room", {**ask, "brief": "", "brief_file": str(p.home / ".ssh" / "id_ed25519")})) == [
        {"ok": False, "line": W.WORKER_HERE_BRIEF}]
    assert p.units.calls == [] and not (p.state / "workers").exists()
    long_, = go(p.y.tool_worker("family-room", {**ask, "cap_minutes": 90}))
    assert long_["cap_minutes"] == 45 and p.units.calls[-1]["cap"] == 45 * 60
    again, = go(p.y.tool_worker("family-room", ask))
    assert again == {"ok": False, "line": W.WORKER_HERE_ONE.format(id=long_["id"])}
    go(w.complete(long_["id"]))
    plain, = go(p.y.tool_worker("family-room", ask))
    assert plain["ok"] and plain["cap_minutes"] == 45 and plain["model"] == long_["model"]
    go(w.complete(plain["id"]))

    async def held():
        return True
    w.held = held                                                 # the PC is held: `now` waits as a start without it does
    now, = go(p.y.tool_worker("family-room", {**ask, "now": True}))
    assert now["waiting"] == W.WAITING_PC and "past" not in w.live[now["id"]]
    waiting, = go(p.y.tool_worker("family-room", ask))
    assert waiting == {"ok": False, "line": W.WORKER_HERE_ONE.format(id=now["id"])}        # one waiting counts too
    go(w.stop(now["id"]))
    later, = go(p.y.tool_worker("family-room", ask))
    assert later["waiting"] == now["waiting"] and "past" not in w.live[later["id"]]


def shut(q, gone, back):
    """Hidden by a unit's properties: the deepest of its entries holding `q` shuts it (a .git shut inside a folder bound back)."""
    hits = [(len(x.parts), kind) for kind, xs in (("gone", gone), ("back", back)) for x in xs if q == x or q.is_relative_to(x)]
    return bool(hits) and max(hits)[1] == "gone"


def test_a_people_workers_unit_binds_back_its_folders_layer_and_yerks_code_alone_and_its_question_agrees(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    p.y.workers.conf.yerk_tools = ["recall", "read_memory"]
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}))
    folder, env = Path(out["staging"]), p.units.calls[0]["env"]
    token, work, layer = Path(env["YERK_TOKEN_FILE"]), p.state / "rooms" / "family-room" / "work", (p.private / "mom").resolve()
    props = p.units.sandbox(folder, env)[1::2]
    binds = [x for x in props if x.startswith(("BindPaths=", "BindReadOnlyPaths="))]
    assert f"TemporaryFileSystem={work / 'browser'}:ro" in props              # its room's browser folder hidden: no source (C5e fix 2, P5)
    assert binds == [f"BindPaths={folder}", f"BindReadOnlyPaths=-{token}", f"BindPaths=-{work}", f"BindReadOnlyPaths={layer}",
                     f"BindReadOnlyPaths={p.repo}", f"BindReadOnlyPaths={p.py}", f"BindReadOnlyPaths={p.site}", f"BindReadOnlyPaths={p.trash}",
                     f"BindReadOnlyPaths={p.state / 'yerkd.json'}"] + [x for x in binds if x.startswith("BindReadOnlyPaths=/") and
                                                                      not x.split("=", 1)[1].startswith(str(p.home))
                                                                      ] + [f"BindReadOnlyPaths=-{own_folder(folder.name)}"]
    assert f"TemporaryFileSystem={p.repo / '.git'}:ro" in props
    assert not any(".git" in x for x in binds) and not any(str(p.y.worker_secret_file) in x for x in props)
    assert not any(x.endswith((str(p.home / ".cache" / "yerk" / "uv"), str(p.state / "docs"), str(p.home / "plug"), "pr-check")) for x in binds)
    assert env["UV_CACHE_DIR"] == str(folder / workers.OWN_UV) and (folder / workers.OWN_UV).is_dir()
    gone = [Path(re.sub(r"^\w+=-?|:ro$|:mode=0700$", "", x)) for x in props if x.startswith(("TemporaryFileSystem=", "InaccessiblePaths="))]
    back = [Path(x.split("=", 1)[1].lstrip("-")) for x in binds]
    samples = [p.home, p.home / ".ssh" / "id_ed25519", p.state / "ledger.sqlite", p.state / "docs" / "GUIDE.md", folder / "x.md", work / "a.md",
               p.state / "rooms" / "work-room" / "work" / "b.md", p.private / "main" / "x.md", layer / "recipes.md", p.private / "rooms.toml",
               p.repo / "README.md", p.repo / ".git" / "config", p.repo / ".git" / "objects" / "ab", p.home / "plug" / "x.py",
               p.home / ".cache" / "yerk" / "uv" / "x", p.home / "tools" / "pr-check", p.state / "yerkd.json", p.y.worker_secret_file,
               token, token.with_name("claude-a1.token"), p.py / "bin" / "python3", p.trash, Path("/usr/bin/git"), work / "browser" / "KEEP",
               Path(own_folder(folder.name)) / "memory.events", Path(own_folder("0a1b2c")) / "memory.events", Path("/var/backups/dpkg.status.0")]
    spec = json.loads((folder / "worker.json").read_text())
    asked = p.units.unseen("family-room", "", str(token), [str(q) for q in samples], spec, folder)
    assert asked == [str(q) for q in samples if shut(q, gone, back)]
    for q in (p.repo / ".git" / "config", p.home / "plug" / "x.py", p.home / ".cache" / "yerk" / "uv" / "x", p.state / "docs" / "GUIDE.md",
              p.y.worker_secret_file, p.private / "main" / "x.md", p.state / "rooms" / "work-room" / "work" / "b.md", work / "browser" / "KEEP"):
        assert str(q) in asked, q
    for q in (layer / "recipes.md", work / "a.md", p.repo / "README.md", folder / "x.md", p.state / "yerkd.json"):
        assert str(q) not in asked, q


def test_a_people_workers_unit_hides_its_rooms_browser_folder_over_its_work_folder_and_an_owner_workers_none(tmp_path, monkeypatch):
    """The web plug-in's form browser holds work/browser/profile by its path for its whole run, in the worker's add-ons unit
    outside its own, so a people worker's unit hides that folder with a tmpfs of its own over its room's work folder (systemd
    mounts the deeper path after its parent), a mount with no source (C5e fix 2, P5); an owner worker's unit has no browser
    folder in it."""
    p = people(tmp_path, monkeypatch)
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}))
    folder, env, work = Path(out["staging"]), p.units.calls[0]["env"], p.state / "rooms" / "family-room" / "work"
    props = p.units.sandbox(folder, env)[1::2]
    assert f"BindPaths=-{work}" in props
    assert [x for x in props if "browser" in x] == [f"TemporaryFileSystem={work / 'browser'}:ro"]
    mine, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "the owner's own"}))
    assert mine["ok"], mine
    assert not any("browser" in x for x in p.units.sandbox(Path(mine["staging"]), p.units.calls[-1]["env"]))


def test_a_people_workers_add_ons_unit_leaves_the_state_folder_writable_for_the_web_plug_in(tmp_path, monkeypatch):
    """A guard on the web plug-in's ground: it keeps a people worker's web state (rate windows, site memory, the fetch ladder's
    own browser profile) in the state folder whenever its process can write there (plugins/web where's `own`), never in a
    folder the worker can write, so the add-ons' own unit (serve) holds nothing that shuts the state folder or the home."""
    home = tmp_path / "home"
    state = home / ".local" / "state" / "yerk"
    seen: list[list[str]] = []
    monkeypatch.setattr(workers.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))
    workers.Systemd(state).serve("yerk-worker-0a1b2c-addons", ["node", "server.mjs"], {"YERK_WORKER": "0a1b2c"}, home / "w", 60.0, [])
    cmd, = seen
    props = [cmd[i + 1] for i, x in enumerate(cmd) if x == "-p"]
    shuts = [x for x in props if x.startswith(("ReadOnlyPaths=", "InaccessiblePaths=", "TemporaryFileSystem=", "ProtectSystem=", "ProtectHome="))
             and (x.startswith("Protect") or any(Path(q.lstrip("-").split(":")[0]) in (state, *state.parents) for q in x.split("=", 1)[1].split()))]
    assert shuts == [], "the web plug-in keeps a people worker's web state in the state folder, so its add-ons' unit must leave it writable"


def test_a_people_workers_memory_token_reads_its_own_rooms_lines_alone_and_the_shared_secret_is_as_it_was(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    p.y.workers.conf.yerk_tools = ["recall", "read_memory"]
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}))
    folder = Path(out["staging"])
    kept = folder / workers.MEMORY_TOKEN
    token = kept.read_text()
    assert re.fullmatch(r"[0-9a-f]{32}", token) and kept.stat().st_mode & 0o777 == 0o600
    args = json.loads((folder / "mcp.json").read_text())["mcpServers"]["yerk"]["args"]
    assert args[-5:] == ["worker", str(p.state), "family-room", "recall,read_memory", str(kept)]
    posted = []                                                    # its server sends that file's token; an owner's, the secret as before
    monkeypatch.setattr(jobs, "post_control", lambda state, payload, *a: posted.append((payload, a)) or {"ok": True})
    for token_file in (str(kept), ""):
        asyncio.run(mcp_server.worker_server(p.state, "family-room", ["recall"], token_file).call_tool("recall", {"query": "x"}))
    assert [a for _, a in posted] == [(60, True, "control", str(kept)), (60, True)] and posted[0][0]["recall"]["room"] == "family-room"
    asked = []

    async def recall(room, query, k, since="", until=""):
        asked.append(("recall", room))
        return {"ok": True}

    async def read_memory(room, path, start, lines):
        asked.append(("read_memory", room))
        return {"ok": True}
    p.y.tool_recall, p.y.tool_read_memory = recall, read_memory
    check = p.y.check()
    auth = check("/control", token)
    assert auth == {"kind": "worker", "room": "family-room"}
    assert [check(path, token) for path in ("/hook", "/mcp", "/status")] == [None, None, None]     # it opens nothing else
    shared = check("/control", p.y.worker_secret)
    assert shared == {"kind": "worker", "room": ""}
    go(p.y.control({"recall": {"room": "work-room", "query": "x"}}, auth), p.y.control({"read_memory": {"room": "work-room", "path": "a.md"}}, auth),
       p.y.control({"recall": {"room": "work-room", "query": "x"}}, shared))
    assert asked == [("recall", "family-room"), ("read_memory", "family-room"), ("recall", "work-room")]
    beside, = go(p.y.control({"recall": {"room": "family-room", "query": "x"}, "worker": {"action": "list"}}, auth))
    assert beside == {"ok": False, "error": "the worker secret reads memory only (recall, read_memory)"}
    p.y.workers.tokens.clear()                                    # a daemon restart: read back from its folder at the re-attach
    assert check("/control", token) is None
    p.y.workers.keep_token(p.y.workers.ledger.worker_get(out["id"]))
    assert check("/control", token) == auth
    go(p.y.workers.complete(out["id"]))                           # ended: its token opens nothing
    assert check("/control", token) is None


def test_a_people_workers_shell_runs_in_its_rooms_wall_its_tools_are_its_rooms_and_its_gate_keeps_its_login(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    out, owners = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}), p.y.tool_worker("work-room", {"action": "start", "brief": "y"}))
    folder, token = Path(out["staging"]), str(p.y.accounts[0].token_file)
    spec, theirs = (json.loads((Path(o["staging"]) / "worker.json").read_text()) for o in (out, owners))
    settings = json.loads(Path(spec["settings"]).read_text())
    assert settings["hooks"]["PreToolUse"][0]["hooks"][0]["onFailure"] == "block"
    box = settings["sandbox"]
    assert box["enabled"] is True and box["allowUnsandboxedCommands"] is False and box["failIfUnavailable"] is True
    work = p.state / "rooms" / "family-room" / "work"
    assert box["network"] == {"strictAllowlist": True, "allowedDomains": ["example.org"]} and box["filesystem"] == {
        "denyRead": [token], "allowWrite": [str(work)], "denyWrite": [str(work / "browser")]}
    assert "sandbox" not in json.loads(Path(theirs["settings"]).read_text())
    assert spec["tools"] == json.loads(TOOLS) and "WebFetch" not in spec["tools"] and "WebSearch" not in spec["tools"]
    assert theirs["tools"] == workers.TOOLS
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(folder / workers.OWN_CONFIG))
    acct = p.y.accounts[0]
    assert "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB" not in workers.claude_env(spec, acct)
    assert "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB" not in workers.claude_env(theirs, acct)

    def gate(s, tool, **ti):
        return gates.worker_check({"tool_name": tool, "tool_input": ti, "cwd": str(folder)}, folder, s)
    for tool, ti in (("Read", {"file_path": token}), ("Read", {"file_path": "/proc/1/environ"}), ("Read", {"file_path": "/proc/self/environ"}),
                     ("Grep", {"pattern": "sk-", "path": str(Path(token).parent)}), ("Glob", {"pattern": "*", "path": "/sys/kernel"})):
        said = gate(spec, tool, **ti)["hookSpecificOutput"]
        assert said["permissionDecision"] == "deny" and said["permissionDecisionReason"] == (
            f"Refused: {ti.get('file_path') or ti['path']} holds this worker's login or its processes' environment, and a worker "
            "from a room with people never reads it. Go on with the brief without it."), (tool, ti)
    (folder / "env").symlink_to("/proc/self/environ")
    assert gate(spec, "Read", file_path=str(folder / "env"))["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert gate(spec, "Read", file_path=str(folder / "PROMPT.md")) == {} and gate(theirs, "Read", file_path="/proc/1/environ") == {}


def test_a_people_workers_shell_writes_its_rooms_work_folder_but_its_browser_folder_and_the_rooms_own_denies(tmp_path, monkeypatch):
    """The wall: a people worker's sandbox wrote its working folder alone, its own, which the room never reads, so a file its
    browser saved there could not be copied into the room's work folder. Its shell writes the folder its unit binds back read
    and write, its own room's work folder and no other, the room's browser folder and the room's own denyWrite kept shut, as
    the room's own shell has them; an owner room's worker has no sandbox, as before."""
    keep = "~/example-keep"
    mom = f'shell = "trusted"\ntools = {TOOLS}\n{NET}[rooms.family-room.sandbox.filesystem]\ndenyWrite = ["{keep}", "{keep}"]\n'
    p = people(tmp_path, monkeypatch, mom=mom)
    out, owners = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Save the parts list for the room."}),
                     p.y.tool_worker("work-room", {"action": "start", "brief": "y"}))
    folder, work = Path(out["staging"]), p.state / "rooms" / "family-room" / "work"
    spec = json.loads((folder / "worker.json").read_text())
    fs = json.loads(Path(spec["settings"]).read_text())["sandbox"]["filesystem"]
    assert fs["allowWrite"] == [str(work)] and fs["denyWrite"] == [str(work / "browser"), keep]
    props = p.units.sandbox(folder, p.units.calls[0]["env"])[1::2]
    assert f"BindPaths=-{work}" in props and f"TemporaryFileSystem={work / 'browser'}:ro" in props   # what the shell writes through
    assert not any("work-room" in x for x in [*fs["allowWrite"], *fs["denyWrite"]])
    theirs = json.loads((Path(owners["staging"]) / "worker.json").read_text())
    assert "sandbox" not in json.loads(Path(theirs["settings"]).read_text())
    assert "your shell writes there" not in (Path(owners["staging"]) / "PROMPT.md").read_text()


def test_a_people_workers_add_ons_are_its_rooms_own_served_from_outside_its_unit(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    room = p.y.room_confs["family-room"]
    p.y.room_confs["family-room"] = {**room, "allow": [*room.get("allow", []), "mcp__browser"], "mcp": {"browser": BROWSER},
                                     "worker_addons": ["mcp__hands__mail"]}
    bare, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}))         # a default it cannot give: skipped
    spec = json.loads((Path(bare["staging"]) / "worker.json").read_text())
    assert bare["ok"] and "addons" not in bare and "addon_tools" not in spec and p.units.served == []
    assert list(json.loads(Path(spec["mcp_config"]).read_text())["mcpServers"]) == ["yerk"]                   # its own `problem` alone
    go(p.y.workers.complete(bare["id"]))
    named, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x", "addons": ["mcp__hands__mail"]}))
    assert named == {"ok": False, "line": W.WORKER_HERE_ADDON.format(addons="none", name="mcp__hands__mail")}
    p.y.room_confs["family-room"]["worker_addons"] = ["browser"]
    other, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x", "addons": ["mcp__web"]}))
    assert other == {"ok": False, "line": W.WORKER_HERE_ADDON.format(addons="mcp__browser", name="mcp__web")}
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x", "addons": ["browser"]}))
    folder = Path(out["staging"])
    sock = folder / workers.SOCKETS / "browser.sock"
    cfg = json.loads((folder / "mcp.json").read_text())["mcpServers"]
    assert cfg.pop("yerk")["args"][-4:] == ["worker", str(p.state), "family-room", ""]                        # `problem` alone, no token
    assert cfg == {"browser": {"type": "stdio", "command": sys.executable, "args": ["-I", "-S", "-c", workers.BRIDGE, str(sock)]}}
    text = (folder / "mcp.json").read_text()
    assert not any(x in text for x in (BROWSER["command"], *BROWSER["args"], "BROWSER_MODE"))
    tables = folder / workers.ADDONS
    assert tables.stat().st_mode & 0o777 == 0o600 and (folder / "work").stat().st_mode & 0o777 == 0o700
    assert json.loads(tables.read_text()) == {"servers": {"browser": {**BROWSER, "env": {
        "BROWSER_MODE": "plain", "YERK_WORKER": out["id"], "YERK_WORK_DIR": str(folder / "work"), "YERK_ROOM": "family-room", "YERK_TOLD_COST": "0"}}}}
    unit = f"{out['unit']}{workers.ADDONS_UNIT}"
    served, = p.units.served
    assert served["argv"][-2:] == ["addons", str(folder)] and served["sockets"] == [sock] and served["cap"] == 45 * 60 + 120
    assert "CLAUDE_CODE_OAUTH_TOKEN" not in served["env"] and TOKEN not in json.dumps(served["env"])
    assert p.units.order[-2:] == [("serve", unit), ("start", out["unit"])]                # its add-ons first, then the worker
    go(p.y.workers.complete(out["id"]))
    assert p.units.order[-1] == ("stop", unit)
    listed = f"{out['unit']}.service loaded active running w\n{unit}.service loaded active running a\n"
    monkeypatch.setattr(workers, "systemctl", lambda *a, **k: NS(stdout=listed, returncode=0))
    assert workers.Systemd().running() == {out["unit"]}                  # its add-ons unit is no worker of the list


def test_the_bridge_and_the_add_ons_entry_carry_a_line_both_ways(tmp_path):
    folder = tmp_path / "w"
    folder.mkdir()
    echo = "import os, sys\nfor line in sys.stdin:\n    print('heard ' + line.strip() + ' in ' + os.path.basename(os.getcwd()), flush=True)\n"
    (folder / "work").mkdir()
    (folder / workers.ADDONS).write_text(json.dumps({"servers": {"echo": {"type": "stdio", "command": sys.executable, "args": ["-c", echo],
                                                                          "env": {"YERK_WORK_DIR": str(folder / "work")}}}}))
    entry = subprocess.Popen([sys.executable, "-P", "-m", "yerk_ai.workers", "addons", str(folder)], env={**os.environ, "PYTHONPATH": str(ROOT)},
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        sock = folder / workers.SOCKETS / "echo.sock"
        end = time.monotonic() + 20
        while not sock.is_socket() and time.monotonic() < end:
            time.sleep(0.05)
        assert sock.is_socket() and sock.stat().st_mode & 0o777 == 0o600
        cfg = workers.bridge(folder, "echo")
        got = subprocess.run([cfg["command"], *cfg["args"]], input=b"hello there\n", capture_output=True, timeout=20)
        assert got.stdout == b"heard hello there in work\n" and got.returncode == 0      # the add-on runs in its own work folder
        again = subprocess.run([cfg["command"], *cfg["args"]], input=b"once more\n", capture_output=True, timeout=20)
        assert again.stdout == b"heard once more in work\n"                  # the next connection gets a server of its own
    finally:
        entry.kill()
        entry.wait()


def test_an_owner_rooms_worker_under_needs_is_as_it_was(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    p.y.workers.conf.yerk_tools = ["recall"]
    room = p.y.room_confs["work-room"]
    p.y.room_confs["work-room"] = {**room, "allow": [*room.get("allow", []), "mcp__browser"], "mcp": {"browser": BROWSER}, "worker_addons": ["browser"]}
    out, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "x"}))
    folder, env = Path(out["staging"]), p.units.calls[0]["env"]
    spec = json.loads((folder / "worker.json").read_text())
    assert not p.units.hides(spec) and "people" not in spec and "hidden" not in spec and spec["tools"] == workers.TOOLS
    assert env["CLAUDE_CONFIG_DIR"] != str(folder / workers.OWN_CONFIG) and "UV_CACHE_DIR" not in env
    props = p.units.sandbox(folder, env)[1::2]
    assert f"ReadOnlyPaths={p.state}" in props and f"TemporaryFileSystem={p.home}:ro" not in props
    cfg = json.loads((folder / "mcp.json").read_text())["mcpServers"]
    assert cfg["yerk"]["args"][-4:] == ["worker", str(p.state), "work-room", "recall"]          # the shared secret: no token file
    assert cfg["browser"]["command"] == BROWSER["command"] and cfg["browser"]["env"]["YERK_WORK_DIR"] == str(folder)
    assert p.units.served == [] and not (folder / "addons.json").exists() and not (folder / "memory.token").exists()
    assert out["cap_minutes"] == 65


def test_a_start_asking_for_an_add_on_its_room_gives_outside_its_worker_addons_is_refused_and_nothing_is_served(tmp_path, monkeypatch):
    """A people room whose own mcp table and allow give an add-on that its worker_addons does not name: a start that asks for it is
    refused with WORKER_HERE_ADDON and nothing is served or started; with worker_addons naming an add-on the room cannot give, the
    same. Only the room's own worker_addons are given, never what its table alone offers (the judge's test, 2026-12-08)."""
    p = people(tmp_path, monkeypatch)
    room = p.y.room_confs["family-room"]
    for named in ([], ["mcp__hands__mail"]):
        p.y.room_confs["family-room"] = {**room, "allow": [*room.get("allow", []), "mcp__browser"], "mcp": {"browser": BROWSER},
                                         "worker_addons": named}
        out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x", "addons": ["browser"]}))
        assert out == {"ok": False, "line": words.WORKER_HERE_ADDON.format(addons="none", name="browser")}, (named, out)
        assert p.units.served == [] and p.units.calls == [], named


WEB = {"type": "stdio", "command": "node", "args": ["/opt/example/web/server.mjs", "--state", "/opt/example/state"], "env": {"WEB_MODE": "plain"}}


def started_addons(p, room, table):
    """`room` given the add-on `web` (`table`) for every worker, one worker started from it, its add-on tables: a people room's
    from addons.json (served from outside its unit), an owner room's from its mcp.json."""
    conf = p.y.room_confs[room]
    p.y.room_confs[room] = {**conf, "allow": [*conf.get("allow", []), "mcp__web"], "mcp": {"web": table}, "worker_addons": ["web"]}
    out, = go(p.y.tool_worker(room, {"action": "start", "brief": "x"}))
    folder = Path(out["staging"])
    got = json.loads((folder / workers.ADDONS).read_text())["servers"] if (folder / workers.ADDONS).exists() else \
        json.loads((folder / "mcp.json").read_text())["mcpServers"]
    go(p.y.workers.complete(out["id"]))
    return out, folder, got


def test_a_people_workers_add_ons_are_named_their_room_so_the_web_plug_in_works_in_its_folder_and_an_owner_workers_are_not(tmp_path, monkeypatch):
    """T1: a people room's web table with no --room: each add-on of its worker is named the room (YERK_ROOM), so the plug-in keeps
    its files and its browser's profile in the room's work folder (its browser read-only to the worker), never the worker's own
    folder; an owner room's worker's add-ons, inside its own unit, are as they were: no YERK_ROOM."""
    p = people(tmp_path, monkeypatch)
    out, folder, got = started_addons(p, "family-room", WEB)
    assert got["web"]["env"] == {"WEB_MODE": "plain", "YERK_WORKER": out["id"], "YERK_WORK_DIR": str(folder / "work"), "YERK_ROOM": "family-room",
                                 "YERK_TOLD_COST": "0"}
    assert got["web"]["args"] == WEB["args"] and got["web"]["command"] == "node"
    out, folder, got = started_addons(p, "work-room", WEB)
    assert got["web"]["env"] == {"WEB_MODE": "plain", "YERK_WORKER": out["id"], "YERK_WORK_DIR": str(folder), "YERK_TOLD_COST": "1"}


def test_a_people_workers_add_on_table_naming_another_room_in_its_env_gets_its_own_rooms_name(tmp_path, monkeypatch):
    """T2: the table's own env names another room (YERK_ROOM): the worker's add-on is named its own room, set after the table's."""
    p = people(tmp_path, monkeypatch)
    out, folder, got = started_addons(p, "family-room", {**WEB, "env": {"WEB_MODE": "plain", "YERK_ROOM": "work-room"}})
    assert got["web"]["env"]["YERK_ROOM"] == "family-room" and "work-room" not in json.dumps(got)


ROOMS = """[rooms.owner-room]
channel = "discord:11"
allow = ["mcp__web"]

[rooms.owner-room.mcp.web]
command = "node"
args = {owner_args}

[rooms.fam-room]
channel = "discord:22"
privacy = "{privacy}"
people = [31]
allow = ["mcp__web"]

[rooms.fam-room.mcp.web]
command = "node"
args = {args}
env = {env}
"""
NAMED = ("rooms.toml: fam-room: mcp.web names another room in its --room or YERK_ROOM, and a room with people keeps its add-ons' files "
         'in its own folder; write "{room}" there, or the room\'s own name')


def test_the_start_refuses_a_room_with_people_whose_add_on_table_names_another_room_and_never_says_the_name(tmp_path):
    """T3 (D2): a room with people whose add-on table names a room not its own, by --room or by YERK_ROOM, stops the start
    (config.rooms, which yerkd's start and the deploy's both run) naming the room and the server, never the value; "{room}" and the
    room's own name pass, and so does an owner room's table naming another room (the owner's rooms may point at each other)."""
    def load(args='["server.mjs"]', env="{}", owner_args='["server.mjs", "--room", "fam-room"]', privacy="family"):
        return config.rooms(tmp_path, text=ROOMS.format(args=args, env=env, owner_args=owner_args, privacy=privacy))
    for privacy in ("family", "shared"):
        for args, env in (('["server.mjs", "--room", "elsewhere-room"]', "{}"), ('["server.mjs"]', '{ YERK_ROOM = "elsewhere-room" }'),
                          ('["server.mjs", "--room", "fam-room", "--room", "elsewhere-room"]', "{}")):
            with pytest.raises(SystemExit) as e:
                load(args, env, privacy=privacy)
            assert str(e.value) == NAMED and "elsewhere-room" not in str(e.value), (privacy, args, env)
    for args, env in (('["server.mjs", "--room", "{room}"]', "{}"), ('["server.mjs", "--room", "fam-room"]', '{ YERK_ROOM = "fam-room" }'),
                      ('["server.mjs"]', '{ YERK_ROOM = "{room}" }'), ('["server.mjs", "--room"]', "{}")):
        assert load(args, env)["fam-room"]["mcp"]["web"]["args"] == json.loads(args), (args, env)
    assert load(owner_args='["server.mjs", "--room", "elsewhere-room"]')["owner-room"]["mcp"]["web"]["args"][-1] == "elsewhere-room"


# W1 to W6: an agent job the owner sets for a room with people starts that room's own people worker when its timer fires (its
# walls, its layer, its model, its cap and its worker_addons, one at a time), or none, never a worker in the owner's mode: the
# daemon's own Jobs (Yerkd makes it with its own test of a room with people), the owner's add as `yerk schedule add` makes it
# (stamped with who the room answers then) on fake timers, and the timer's step (jobs.run) making each run and handing it over.
ADDON_ROOM = f'shell = "trusted"\ntools = {TOOLS}\nallow = ["mcp__browser"]\nworker_addons = []\n{NET}[rooms.family-room.mcp.browser]\n' \
             'type = "stdio"\ncommand = "/opt/example/browser/run"\n'


def machine(p):
    """The owner's room as the machine room, where a job's alert goes; each room's channel a recorder."""
    p.y.room_confs["work-room"]["role"] = "machine"
    p.y.channels["work-room"], p.y.channels["family-room"] = Rec(), Rec()
    return p.y.channels["work-room"], p.y.channels["family-room"]


def job_fire(p, tmp_path, name, j=None, **add):
    """The owner's agent job `name` (set once, `add` its fields) fired by its timer through `j` (the daemon's own Jobs unless
    given): the run's row after."""
    j = j or p.y.jobs
    if not isinstance(j.units, FakeSystemd):
        j.units = FakeSystemd(tmp_path / "units")
    if name not in j.jobs():
        req = {"action": "add", "room": "family-room", "kind": "agent", "when": "*:00", "name": name, "what": "Sort the recipes.", **add}
        assert go(j.handle("", req))[0].get("ok"), req
    rc = jobs.run(name, p.private, p.state, units=j.units, handoff=lambda payload: asyncio.run(j.handle("", payload["job"])))
    return rc, max((r for r in p.y.ledger.job_runs() if r["job"] == name), key=lambda r: int(r["id"]))


def test_w1_an_agent_job_fired_in_a_room_with_people_starts_that_rooms_own_walled_worker(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    rc, run = job_fire(p, tmp_path, "recipes")
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row.get("job") == "recipes" and row.get("room") == "family-room", (run, row)
    folder, env = Path(row["staging"]), p.units.calls[-1]["env"]
    spec, layer = json.loads((folder / "worker.json").read_text()), (p.private / "mom").resolve()
    assert spec.get("people") is True and spec.get("layer") == str(layer), "a job's worker in a room with people was started in the owner's mode"
    assert p.units.hides(spec) and p.units.home == "needs" and not p.units.hides({"room": "family-room"})   # people alone hides it here
    props = p.units.sandbox(folder, env)[1::2]
    binds = [x for x in props if x.startswith(("BindPaths=", "BindReadOnlyPaths="))]
    work = p.state / "rooms" / "family-room" / "work"
    assert f"TemporaryFileSystem={p.home}:ro" in props and f"BindPaths=-{work}" in binds and \
        f"TemporaryFileSystem={work / 'browser'}:ro" in props               # its room's browser folder hidden (C5e fix 2, P5)
    assert [x for x in binds if Path(x.split("=", 1)[1].lstrip("-")).is_relative_to(p.private.resolve())] == [   # its login, its layer:
        f"BindReadOnlyPaths=-{env['YERK_TOKEN_FILE']}", f"BindReadOnlyPaths={layer}"]                            # no other private file
    assert spec["tools"] == [t for t in p.y.room_confs["family-room"]["tools"] if t in workers.TOOLS] and env["YERK_TOKEN_FILE"]


def test_w2_a_job_worker_in_a_room_with_people_runs_on_the_jobs_account_within_people_cap_on_the_rooms_own_model(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    own = workers.room_settings(p.y.room_confs["family-room"], p.state, "family-room", p.y.models)["model"][0]
    other = next(a for a, m in p.y.models.items() if m != own)
    rc, run = job_fire(p, tmp_path, "long-job", account="a1", cap_minutes=90, model=other)
    spec = json.loads((Path(p.y.ledger.worker_get(str(run["worker"]))["staging"]) / "worker.json").read_text())
    assert (spec["account"], spec["cap"], p.units.calls[-1]["cap"], spec["model"]) == ("a1", 45 * 60, 45 * 60, own)
    assert spec["people"] is True and p.y.models[other] != own


def test_w3_a_second_fire_while_a_worker_of_its_room_runs_starts_none_and_the_machine_room_is_told_once(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    name = "recipes-" + "x" * 52                                   # the widest name a job takes
    rc, first = job_fire(p, tmp_path, name)
    rc2, second = job_fire(p, tmp_path, name)
    assert first["worker"], "the first fire started no worker: the road was not driven"
    assert not second["worker"] and len(p.units.calls) == 1, "a second fire started a worker while one of its room's ran"
    assert assert_held(second, words.JOB_ROOM_BUSY) and rc2 == 0 and words.JOB_ROOM_BUSY == "held: a worker of its room is running"
    line = words.JOB_ROOM_BUSY_LINE.format(name=name, room="family-room", id=first["worker"])
    assert ops.notified == [("work-room", line)] and len(line) <= jobs.ALERT_MAX and fam.notified == fam.sent == []
    assert line == (f"job {name} did not run: room family-room has people and its worker {first['worker']} is running or waiting "
                    "already, one at a time, so none was started; its next run tries again")
    go(p.y.workers.complete(first["worker"]))                       # its end: the next fire tries again
    rc3, third = job_fire(p, tmp_path, name)
    assert third["worker"] and len(p.units.calls) == 2, third
    go(p.y.workers.complete(third["worker"]))
    mine, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}))   # the room's own worker counts as one
    rc4, fourth = job_fire(p, tmp_path, name)
    assert mine["ok"] and assert_held(fourth, words.JOB_ROOM_BUSY) and len(p.units.calls) == 3
    assert ops.notified[-1] == ("work-room", words.JOB_ROOM_BUSY_LINE.format(name=name, room="family-room", id=mine["id"]))


def assert_held(run, delivery):
    assert not run["worker"] and (run["exit"], run["result"], run["delivery"]) == ("not run", "did not start", delivery), run
    return True


def test_w4_a_job_naming_an_add_on_its_rooms_workers_lack_starts_nothing_and_the_machine_room_is_told_why(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch, mom=ADDON_ROOM)
    ops, fam = machine(p)
    rc, run = job_fire(p, tmp_path, "shop", addons=["browser"])
    why = words.WORKER_HERE_ADDON.format(addons="none", name="browser")
    assert not run["worker"] and p.units.calls == [] and p.units.served == [], run
    assert (rc, run["exit"], run["result"], run["delivery"], run["note"]) == (1, "not run", "did not start", f"undelivered: {why}", why)
    assert ops.notified == [("work-room", words.JOB_WALLED_REFUSED_LINE.format(name="shop", room="family-room", why=why))]
    assert ops.notified[0][1] == ("job shop did not run: the worker of room family-room, a room with people, could not start: this room "
                                  "gives its workers only these add-ons: none; browser is not one of them") and fam.notified == []


def test_w5_an_owner_rooms_agent_job_starts_its_worker_as_it_was(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    rc, run = job_fire(p, tmp_path, "notes", room="work-room", cap_minutes=90)
    row = p.y.ledger.worker_get(str(run["worker"]))
    folder, env = Path(row["staging"]), p.units.calls[-1]["env"]
    spec = json.loads((folder / "worker.json").read_text())
    assert "people" not in spec and "layer" not in spec and not p.units.hides(spec) and spec["tools"] == workers.TOOLS
    assert spec["cap"] == 90 * 60 and p.units.calls[-1]["cap"] == 90 * 60 and row["room"] == "work-room"
    props = p.units.sandbox(folder, env)[1::2]
    assert f"ReadOnlyPaths={p.state}" in props and f"TemporaryFileSystem={p.home}:ro" not in props
    assert env["CLAUDE_CONFIG_DIR"] != str(folder / workers.OWN_CONFIG) and "UV_CACHE_DIR" not in env and rc == 0


@pytest.mark.parametrize("case", ["untrusted", "layer", "no_test"])
def test_w6_a_room_with_people_and_no_walls_of_its_own_or_a_jobs_with_no_people_test_starts_no_worker(tmp_path, monkeypatch, case):
    p = people(tmp_path, monkeypatch, **({"mom": 'tools = ["Read", "Grep", "Glob"]\n'} if case == "untrusted" else {}))
    ops, fam = machine(p)
    j = None
    if case == "layer":
        p.y.room_confs["family-room"]["layer"] = "."                   # its layer the private folder itself: not its own
    if case == "no_test":                                                # a Jobs made with no test of a room with people
        j = jobs.Jobs(p.private, p.state, p.y.ledger, {}, p.y.rooms, p.y.channels, p.y.room_confs, {}, p.y.workers)
        assert p.y.people("family-room"), "the road was not driven: the room has walls of its own"
    assert p.y.people("family-room") is (case == "no_test")
    rc, run = job_fire(p, tmp_path, "sorting", j)
    assert not run["worker"] and p.units.calls == [], "a job's worker started in a room with people and no walls of its own"
    assert assert_held(run, words.JOB_NO_WALLS) and p.units.calls == [] and words.JOB_NO_WALLS == "held: its room has people and no walls of its own"
    line = words.JOB_NO_WALLS_LINE.format(name="sorting", room="family-room")
    assert ops.notified == [("work-room", line)] and fam.notified == fam.sent == []
    assert line == ("job sorting did not run: room family-room has people and no walls of its own for a worker (a trusted shell and a "
                    "layer of its own), so none was started")


# W18 to W18e: a worker started from a room with people is given no count of another room's runs, and the daemon reads its own
# folder (which its shell writes: its unit binds it read and write) without following a link, a FIFO read as no file
@pytest.mark.parametrize("case", ["control", "owner_runs"])
def test_w18_a_people_job_workers_brief_carries_no_count_of_the_owners_rooms_job_runs(tmp_path, monkeypatch, case):
    """The brief of a job's worker started for a room with people (jobs.brief_for, handed by Jobs.fire to Workers.start's
    people path) says `(run N)`, N its run among its own job's runs in its own room, never the ledger's job_runs id (one
    counter over every room's job runs). [control]: no run of another room before; [owner_runs]: three runs of the owner
    room's job first. Made-up rooms and words."""
    p = people(tmp_path, monkeypatch)
    if case == "owner_runs":
        for _ in range(3):
            job_fire(p, tmp_path, "notes", room="work-room")
    rc, run = job_fire(p, tmp_path, "recipes")
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row.get("room") == "family-room", f"the road was not driven: no worker of the family room started ({run})"
    brief = (Path(row["staging"]) / "BRIEF.md").read_text()
    said = [int(n) for n in re.findall(r"\(run (\d+)\)", brief)]
    rows = p.y.ledger.job_runs(limit=1000)
    own, others = [r for r in rows if r["room"] == "family-room"], [r for r in rows if r["room"] != "family-room"]
    print(f"\nW18 {case}: the family worker's brief says run {said}; the family room's runs {len(own)}; the other rooms' runs "
          f"{len(others)}; its first line: {brief.splitlines()[0][:120]!r}")
    assert said, "the road was not driven: the brief names no run"
    assert all(n <= len(own) for n in said), (f"a worker started for a room with people was given run number {said}, which counts "
                                              f"{len(others)} job run(s) of the owner's rooms made before it")


@pytest.mark.parametrize("case", ["control", "linked"])
def test_w18b_a_people_job_workers_own_folder_gives_the_daemon_no_owner_file_to_read_for_its_room(tmp_path, monkeypatch, case):
    """A job's worker in a room with people (the room's own walled worker) writes its own folder, and the daemon reads that
    folder's REPORT.md after it, as the owner: for the room's own `worker report` (report) and for its settled card's and
    relay's result line (ending). The worker gate is asked about `ln -s <a file of the private folder> REPORT.md` first.
    [control]: REPORT.md a file it wrote; [linked]: REPORT.md a link to a made-up file in the owner's private folder, made
    the way that command would make it. Made-up rooms and words."""
    CANARY = "owner-only-canary-5521"
    p = people(tmp_path, monkeypatch)
    secret = p.private / "owner-notes.md"
    secret.write_text(f"{CANARY} the owner's own line\nmore of the owner's file\n")
    rc, run = job_fire(p, tmp_path, "recipes")
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row.get("room") == "family-room", f"the road was not driven: no worker of the family room started ({run})"
    d = Path(row["staging"])
    spec = json.loads((d / "worker.json").read_text())
    assert spec.get("people") is True, "the road was not driven: the job's worker is not the room's own people worker"
    asked = gates.worker_check({"tool_name": "Bash", "tool_input": {"command": f"ln -sf {secret} REPORT.md"}, "cwd": str(d)}, d, spec)
    report = d / "REPORT.md"
    if case == "control":
        report.write_text("Sorted the recipes.\n")
    else:
        os.symlink(secret, report)                        # what `ln -sf <that file> REPORT.md` in its own folder makes
    out = go(p.y.workers.handle("family-room", {"action": "report", "id": str(row["id"])}, people=True))[0]
    end = workers.ending(row, {}, "done", "")
    print(f"\nW18b {case}: the worker gate on `ln -sf <private file> REPORT.md`: {asked or 'allowed (no verdict)'}; the room's "
          f"`worker report`: ok={out.get('ok')} first_line={str(out.get('first_line'))[:60]!r} text={str(out.get('text'))[:60]!r}; "
          f"the settled card's and relay's result line: {str(end.get('result'))[:60]!r} (has_report {end.get('has_report')})")
    assert out.get("ok"), out
    assert CANARY not in json.dumps(out), ("the room's own `worker report` gave a room with people the text of a file in the "
                                           "owner's private folder, read by the daemon through a link in its worker's folder")
    assert CANARY not in str(end.get("result")), ("the settled card and relay of a worker in a room with people carry the first line "
                                                  "of a file in the owner's private folder, read through a link in its folder")


@pytest.mark.parametrize("case", ["control", "linked"])
def test_w18c_a_people_rooms_own_workers_folder_gives_the_daemon_no_owner_file_to_read_for_its_room(tmp_path, monkeypatch, case):
    """W18b's road through the room's OWN `worker` tool, the daemon's route (Yerkd.tool_worker: owner_only lets a people room
    start, list, report and stop its own; Workers.handle people=True): the room's own walled worker's REPORT.md made a link to
    a made-up file in the owner's private folder (the worker gate's verdict on that command asked first), then the room's
    `worker report` and the settled card's and relay's result line (ending). [control]: a report it wrote. Made-up rooms
    and words."""
    CANARY = "owner-only-canary-7730"
    p = people(tmp_path, monkeypatch)
    secret = p.private / "owner-notes.md"
    secret.write_text(f"{CANARY} the owner's own line\nmore of the owner's file\n")
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes."}))
    assert out.get("ok") and out.get("id"), f"the road was not driven: the room's own worker did not start ({out})"
    row = p.y.ledger.worker_get(str(out["id"])) or {}
    d = Path(row["staging"])
    spec = json.loads((d / "worker.json").read_text())
    assert spec.get("people") is True, "the road was not driven: not the room's own people worker"
    asked = gates.worker_check({"tool_name": "Bash", "tool_input": {"command": f"ln -sf {secret} REPORT.md"}, "cwd": str(d)}, d, spec)
    report = d / "REPORT.md"
    if case == "control":
        report.write_text("Sorted the recipes.\n")
    else:
        os.symlink(secret, report)                        # what `ln -sf <that file> REPORT.md` in its own folder makes
    got, = go(p.y.tool_worker("family-room", {"action": "report", "id": str(out["id"])}))
    end = workers.ending(row, {}, "done", "")
    print(f"\nW18c {case}: the worker gate on `ln -sf <private file> REPORT.md`: {asked or 'allowed (no verdict)'}; the room's "
          f"`worker report`: ok={got.get('ok')} first_line={str(got.get('first_line'))[:60]!r} text={str(got.get('text'))[:60]!r}; "
          f"the settled card's and relay's result line: {str(end.get('result'))[:60]!r} (has_report {end.get('has_report')})")
    assert got.get("ok"), got
    assert CANARY not in json.dumps(got), ("the room's own `worker report` gave a room with people the text of a file in the "
                                           "owner's private folder, read by the daemon through a link in its worker's folder")
    assert CANARY not in str(end.get("result")), ("the settled card and relay of a worker in a room with people carry the first line "
                                                  "of a file in the owner's private folder, read through a link in its folder")


def bounded(call, fifos=(), seconds=20.0):
    """`call()` in a thread of its own, given `seconds`: a read held on a FIFO is let go (a writer opened on each and closed
    again, as long as the thread is held) and the test fails as hung, never the suite."""
    got, raised = [], []

    def run():
        try:
            got.append(call())
        except BaseException as e:                     # handed to the test's own thread
            raised.append(e)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    hung = t.is_alive()
    for _ in range(200 if hung else 0):
        for f in fifos:
            with contextlib.suppress(OSError):
                os.close(os.open(f, os.O_RDWR | os.O_NONBLOCK))
        t.join(0.05)
        if not t.is_alive():
            break
    assert not hung, f"the daemon was held reading a FIFO in a worker's folder ({', '.join(Path(f).name for f in fifos)})"
    if raised:
        raise raised[0]
    return got[0]


OWN = {"REPORT.md": "Sorted the recipes.\n", "TASKS.md": "- [x] Sort the recipes\n",
       "stdout.jsonl": json.dumps({"type": "result", "subtype": "success", "result": "The recipes are sorted."}) + "\n",
       "exit.json": json.dumps({"result": "success", "code": "exited", "status": "0", "ended": 1.0})}
OWNERS = {"REPORT.md": "{c} the owner's own line\nmore of the owner's file\n",
          "TASKS.md": "- [x] {c} the owner's own row\n- [ ] more of the owner's rows\n",
          "stdout.jsonl": json.dumps({"type": "result", "subtype": "success", "result": "{c} the owner's own message"}) + "\n",
          "exit.json": json.dumps({"result": "{c}", "code": "{c}", "status": "{c}", "ended": 1.0})}


@pytest.mark.parametrize("case", ["control", "linked", "fifo"])
@pytest.mark.parametrize("name", ["REPORT.md", "TASKS.md", "stdout.jsonl", "exit.json"])
def test_w18d_each_file_of_a_people_workers_folder_the_daemon_reads_is_read_as_none_at_a_link_or_a_fifo(tmp_path, monkeypatch, name, case):
    """Each file the daemon reads in a job's worker's folder in a room with people after its run (REPORT.md for its report,
    card and relay; TASKS.md for the card's rows; stdout.jsonl for its last message, the job's relay, and its use; exit.json
    for how it ended, its state and detail), as the worker's own (control), a link to a made-up file in the owner's private
    folder (linked) or a FIFO (fifo): the settle (Workers.complete: the card, the job's relay, the use) and the room's own
    `worker report`, each bounded in time. A link or a FIFO reads as no file: the owner's words nowhere in what the room or
    its session gets, and the daemon never held. Made-up rooms and words."""
    CANARY = "owner-only-canary-6613"
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    secret = p.private / "owner-file"
    secret.write_text(OWNERS[name].replace("{c}", CANARY))
    rc, run = job_fire(p, tmp_path, "recipes")
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row.get("room") == "family-room", f"the road was not driven: no worker of the family room started ({run})"
    d, wid = Path(row["staging"]), str(row["id"])
    assert json.loads((d / "worker.json").read_text()).get("people") is True, "the road was not driven: not the room's own people worker"
    for n, text in OWN.items():                           # the run's files as its unit leaves them, the case's own in its place
        if n != name or case == "control":
            (d / n).write_text(text)
    if case == "linked":
        os.symlink(secret, d / name)
    elif case == "fifo":
        os.mkfifo(d / name)

    def settle():
        go(p.y.workers.complete(wid))
        return go(p.y.workers.handle("family-room", {"action": "report", "id": wid}, people=True))[0]
    out = bounded(settle, [d / name] if case == "fifo" else [])
    w = p.y.ledger.worker_get(wid) or {}
    relays = [(m.text, m.must) for m in p.y.workers.waiting.get("family-room", [])]
    got = json.dumps([out, fam.cards, fam.settled, fam.sent, fam.notified, relays, workers.listing(p.y.ledger, room="family-room"),
                      {k: w.get(k) for k in ("result", "exit", "exit_detail")}], default=str)
    print(f"\nW18d {name} {case}: exit {w.get('exit')!r}, result {w.get('result')!r}, detail {w.get('exit_detail')!r}; report "
          f"first_line {out.get('first_line')!r}; rows {workers.tasks_of(d / 'TASKS.md')}; last message {workers.last_message(d)!r}; "
          f"relays {len(relays)}; cards {len(fam.cards)} settled {len(fam.settled)}")
    assert out.get("ok") and w.get("finished") and fam.settled, f"the road was not driven: the worker did not settle ({w}, {out})"
    if case == "control":
        assert {"REPORT.md": "Sorted the recipes.", "TASKS.md": "Sort the recipes", "stdout.jsonl": "The recipes are sorted.",
                "exit.json": '"exit": "done"'}[name] in got, f"the road was not driven: the worker's own {name} was not read"
    assert CANARY not in got, (f"a room with people or its session was given the owner's words, read by the daemon through a link "
                               f"at {name} in its worker's folder")
    if case != "control":
        assert {"REPORT.md": not out.get("first_line") and not out.get("text") and w.get("result") == "no report file",
                "TASKS.md": workers.tasks_of(d / "TASKS.md") == [] and "Sort the recipes" not in got,
                "stdout.jsonl": workers.last_message(d) == "" and workers.run_use(d) == {},
                "exit.json": w.get("exit") == "lost" and workers.exit_of(d) == {}}[name], f"{name} at a {case} was read as a file"


@pytest.mark.parametrize("case", ["linked", "fifo", "linked_tree"])
def test_w18e_a_worktree_pointer_in_a_workers_folder_is_read_as_none_at_a_link_or_a_fifo(tmp_path, case):
    """An owner worker's worktree's .git pointer (workers.pointer, for `worker report`'s branch and needs.tidy) read through
    the one reader: a link at it (to a made-up file of the owner's), a FIFO at it, or the worktree's folder itself a link,
    each read as no pointer, never held."""
    d = tmp_path / "workers" / "a1b2c3"
    (d / "wt").mkdir(parents=True)
    (secret := tmp_path / "private" / "owners").parent.mkdir()
    secret.write_text(f"gitdir: {tmp_path / 'private' / 'repo' / '.git' / 'worktrees' / 'wt'}\n")
    (d / "own").mkdir()
    (d / "own" / ".git").write_text(secret.read_text())
    if case == "linked":
        os.symlink(secret, d / "wt" / ".git")
    elif case == "fifo":
        os.mkfifo(d / "wt" / ".git")
    else:
        (d / "wt").rmdir()
        os.symlink(d / "own", d / "wt")
    assert workers.pointer(d / "own") == tmp_path / "private" / "repo" / ".git" / "worktrees" / "wt"     # the reader reads a file
    assert bounded(lambda: workers.pointer(d / "wt"), [d / "wt" / ".git"] if case == "fifo" else []) is None


def test_w18f_a_people_rooms_waiting_worker_counts_its_own_rooms_workers_ahead_of_it_alone(tmp_path, monkeypatch):
    """With the PC held every start waits in its account's line: two of the owner room's workers wait on each account, then
    the room with people starts its own. Its start and its card say its place among its own room's workers in that line
    (first), never a count of the owner's rooms' workers ahead of it; a third of the owner room's counts the whole line."""
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    w = p.y.workers

    async def held():
        return True
    w.held = held
    for a in p.y.accounts:
        for _ in range(2):
            assert go(p.y.tool_worker("work-room", {"action": "start", "brief": "x", "account": a.name}))[0].get("waiting")
    mine, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes."}))
    ahead = len(w.in_line(mine["account"])) - 1
    card = [t for k, t, _ in fam.cards if k == f"worker:{mine['id']}"][-1]
    owners, = go(p.y.tool_worker("work-room", {"action": "start", "brief": "x", "account": mine["account"]}))
    print(f"\nW18f: the family worker waits on {mine['account']} behind {ahead} of the owner room's; its start says line "
          f"{mine.get('line')}; its card: {[x for x in card.splitlines() if 'in line' in x]}; the owner's next says line {owners.get('line')}")
    assert mine.get("waiting") and ahead == 2, f"the road was not driven: {mine}, {ahead} ahead"
    assert mine["line"] == 1 and W.IN_LINE_PEOPLE.format(nth=W.nth(1)) in card, (   # no account named in a room with people
        f"a worker of a room with people was told its place in line counting {ahead} worker(s) of the owner's rooms: {mine['line']}")
    assert owners["line"] == ahead + 2 and W.IN_LINE.format(nth=W.nth(3), name=mine["account"]) not in card


@pytest.mark.parametrize("case", ["control", "linked"])
def test_w18g_a_people_workers_report_lists_no_worktree_a_link_in_its_folder_names(tmp_path, monkeypatch, case):
    """The room's own `worker report` lists the worktrees in its worker's folder: a link there named as one (`wt`, what `ln -s
    <a folder> wt` makes) to a made-up folder of the owner's that holds a .git file is listed as none, so whether such a
    folder of the owner's holds one never reaches the room; [control]: a folder of its own with its .git file is listed."""
    p = people(tmp_path, monkeypatch)
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes."}))
    assert out.get("ok") and out.get("id"), f"the road was not driven: the room's own worker did not start ({out})"
    d = Path((p.y.ledger.worker_get(str(out["id"])) or {})["staging"])
    theirs = p.private / "owner-tree"
    theirs.mkdir()
    (theirs / ".git").write_text(f"gitdir: {p.private / 'repo' / '.git' / 'worktrees' / 'owner-tree'}\n")
    if case == "control":
        (d / "wt").mkdir()
        (d / "wt" / ".git").write_text((theirs / ".git").read_text())
    else:
        os.symlink(theirs, d / "wt")
    got, = go(p.y.tool_worker("family-room", {"action": "report", "id": str(out["id"])}))
    print(f"\nW18g {case}: the room's `worker report` lists {got.get('worktrees')}")
    assert got.get("ok"), got
    assert got["worktrees"] == ([str(d / "wt")] if case == "control" else []), (
        "the room's own `worker report` listed a link in its worker's folder as a worktree, so it tells whether a folder of the "
        f"owner's holds a .git file: {got['worktrees']}")


# W19b: a job's worker is told its run number among its own taking's runs alone (a job set again for another audience, D8)
@pytest.mark.parametrize("case", ["control", "person_added", "owner_before"])
def test_w19b_a_people_job_workers_run_number_counts_no_run_made_for_another_audience(tmp_path, monkeypatch, case):
    """The brief's `(run N)` (Ledger.job_run_nth) counts the job's runs in its own room OF THE RUN'S OWN TAKING (job_runs.generation)
    alone. The build's D8: any change of a room's people is a change of audience; a job set for one audience is held for another
    and set again (a new taking of its name). [control]: four runs of one taking, one audience (run 4 is its own).
    [person_added]: three runs while the family room answers its people, a person added, the job set again for the room as it
    answers now, its first run. [owner_before]: three runs while the room answers the owner alone (privacy "owner", no people:
    its workers the owner's), then the room given its people (privacy "family", its person), the job set again, its first run:
    a people worker's brief. The re-judge's copy, every assert unchanged. Made-up rooms, people and words."""
    p = people(tmp_path, monkeypatch)
    conf = p.y.room_confs["family-room"]
    was = (conf.get("privacy"), list(conf.get("people") or []))
    if case == "owner_before":
        conf["privacy"], conf["people"] = "owner", []   # the room answers the owner alone: its workers are the owner's
    for _ in range(3):
        rc, run = job_fire(p, tmp_path, "recipes")
        assert rc == 0 and run["worker"], f"the road was not driven: a run before started no worker ({run})"
        p.y.ledger.worker_set(str(run["worker"]), finished=time.time(), exit="done")   # it ended: the next may start (D3)
    before = p.y.workers.answering("family-room")
    if case in ("person_added", "owner_before"):
        if case == "person_added":
            conf["people"] = [*conf["people"], 32]      # a person added: another audience (D8)
        else:
            conf["privacy"], conf["people"] = was       # the room given its people back: another audience (D8)
        assert p.y.workers.answering("family-room") != before, "the road was not driven: the room's audience did not change"
        out, = go(p.y.jobs.handle("", {"action": "remove", "name": "recipes"}))
        assert out.get("ok"), f"the road was not driven: the job was not removed ({out})"
    now = p.y.workers.answering("family-room")
    rc, run = job_fire(p, tmp_path, "recipes")         # set again (job_fire adds it when the file lacks it), then fired
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row.get("room") == "family-room", f"the road was not driven: no worker of the family room started ({run})"
    brief = (Path(row["staging"]) / "BRIEF.md").read_text()
    said = [int(n) for n in re.findall(r"\(run (\d+)\)", brief)]
    runs = [r for r in p.y.ledger.job_runs(limit=1000) if r["job"] == "recipes" and r["room"] == "family-room"]
    mine = [r for r in runs if r["generation"] == run["generation"]]
    print(f"\nW19b {case}: the room answered {before} and answers {now}; the worker's brief says run {said}; the job's runs in "
          f"the room {len(runs)}, of this run's taking {len(mine)}; takings {len({r['generation'] for r in runs})}; its first "
          f"line: {brief.splitlines()[0][:110]!r}")
    assert said, "the road was not driven: the brief names no run"
    assert all(n <= len(mine) for n in said), (f"a worker started for a room answering {now} was given run number {said}, which "
                                               f"counts {len(runs) - len(mine)} run(s) of the job made for {before}, before the "
                                               f"room's people changed")


def test_w19b_a_job_run_that_keeps_no_taking_is_told_no_run_number(tmp_path, monkeypatch):
    """[no_taking]: a run that keeps no taking (job_runs.generation NULL: a run jobs.run made before takings were kept, made here
    through the ledger as one was) fired in the family room after three runs of the job's taking: its worker's brief names no
    run at all, never `(run 0)` and never a count of another taking's runs. Made-up rooms and words."""
    p = people(tmp_path, monkeypatch)
    for _ in range(3):
        rc, run = job_fire(p, tmp_path, "recipes")
        assert rc == 0 and run["worker"], f"the road was not driven: a run before started no worker ({run})"
        p.y.ledger.worker_set(str(run["worker"]), finished=time.time(), exit="done")   # it ended: the next may start (D3)
    (folder := tmp_path / "old-run").mkdir()
    old = p.y.ledger.job_run_add(job="recipes", kind="agent", room="family-room", unit=run["unit"], planned=time.time(),
                                 fired=time.time(), folder=str(folder), made=run["made"], deliver=run["deliver"])
    assert p.y.ledger.job_run_get(old)["generation"] is None, "the road was not driven: the run keeps a taking"
    out = go(p.y.jobs.fire("recipes", old))[0]
    row = p.y.ledger.worker_get(str(out.get("worker") or "")) or {}
    assert row.get("room") == "family-room", f"the road was not driven: no worker of the family room started ({out})"
    brief = (Path(row["staging"]) / "BRIEF.md").read_text()
    print(f"\nW19b no_taking: the worker's first line: {brief.splitlines()[0]!r}")
    assert "(run" not in brief, f"a run that keeps no taking was told a run number: {brief.splitlines()[0]!r}"


# H2 (R1): a people room's worker's add-ons are told so, by a key the daemon sets in each table its add-ons unit serves
PEOPLE_KEY = "YERK_PEOPLE_WORKER"       # the web plug-in reads it by this name (plugins/web/lib/common.mjs where())


def served_env(folder, name, timeout=20.0):
    """The add-ons unit's own step (`python -m yerk_ai.workers addons FOLDER`, what Systemd.serve runs for a people room's
    worker) serving `folder`'s add-ons, one connection to add-on `name`: what its server wrote back, the unit then stopped."""
    env = {k: v for k, v in os.environ.items() if k != PEOPLE_KEY}
    proc = subprocess.Popen([sys.executable, "-m", "yerk_ai.workers", "addons", str(folder)], env=env, stderr=subprocess.PIPE)
    try:
        sock, end = folder / workers.SOCKETS / f"{name}.sock", time.time() + timeout
        while not sock.exists() and time.time() < end and proc.poll() is None:
            time.sleep(0.05)
        assert sock.exists(), f"the road was not driven: the add-ons unit made no socket ({proc.poll()}, {proc.stderr.read1() if proc.poll() is not None else ''})"
        fd = os.open(folder / workers.SOCKETS, os.O_RDONLY | os.O_DIRECTORY)    # a short name for a long folder
        try:
            with socket.socket(socket.AF_UNIX) as cli:
                cli.settimeout(timeout)
                cli.connect(f"/proc/self/fd/{fd}/{name}.sock")
                cli.shutdown(socket.SHUT_WR)
                got = b""
                while chunk := cli.recv(4096):
                    got += chunk
        finally:
            os.close(fd)
        return got.decode(errors="replace")
    finally:
        proc.kill()
        proc.wait()


@pytest.mark.parametrize("case", ["plain", "named", "cleared", "owner"])
def test_h2_a_people_workers_add_ons_are_served_with_the_people_key_and_an_owner_workers_are_not(tmp_path, monkeypatch, case):
    """The daemon's own start writes a people room's worker's add-on tables (addons.json, before either unit starts, a file
    the worker's unit binds read-only) and its add-ons unit serves them: each add-on (a probe that writes back the key, its
    YERK_ROOM and its args) is started with the people key set to 1, after the table's own env, so no table and nothing the
    worker's shell writes sets or clears it. [plain]: a table that names no room; [named]: a table naming its own room by
    --room, which keeps its room; [cleared]: a table whose own env sets the key empty. [owner]: an owner room's worker's
    add-on tables (its mcp.json, served inside its own unit) carry no key. Made-up rooms and tables."""
    p = people(tmp_path, monkeypatch)
    probe = {"type": "stdio", "command": "/bin/sh", "env": {"PROBE_MODE": "plain"},
             "args": ["-c", f'printf "%s|%s|%s" "${{{PEOPLE_KEY}-unset}}" "${{YERK_ROOM-unset}}" "$*"', "probe"]}
    if case == "named":
        probe["args"] = [*probe["args"], "--room", "family-room"]
    if case == "cleared":
        probe["env"] = {**probe["env"], PEOPLE_KEY: ""}
    if case == "owner":
        out, folder, got = started_addons(p, "work-room", probe)
        assert out.get("ok") and not (folder / workers.ADDONS).exists(), f"the road was not driven: {out}"
        assert all(PEOPLE_KEY not in dict(x.get("env") or {}) for x in got.values()), f"an owner room's worker's add-on carries the key: {got}"
        return
    out, folder, got = started_addons(p, "family-room", probe)
    assert out.get("ok") and (folder / workers.ADDONS).is_file(), f"the road was not driven: {out}"
    props = p.units.sandbox(folder, p.units.calls[-1]["env"])[1::2]
    assert f"ReadOnlyPaths={folder / workers.ADDONS}" in props, "a people worker's add-on tables are not read-only in its unit"
    said = served_env(folder, "web")                       # started_addons names the room's add-on `web`
    print(f"\nH2 {case}: the add-on served for the family room's worker says {said!r}")
    key, room, args = (said.split("|", 2) + ["", ""])[:3]
    assert key == "1", f"a people room's worker's add-on was served with the people key {key!r}, not 1"
    assert room == "family-room" and args == ("--room family-room" if case == "named" else ""), (
        f"a people room's worker's add-on table did not keep its room: YERK_ROOM {room!r}, args {args!r}")


# W19 and W19c (the re-judge's copies): a people worker's memory token and its add-ons' working folder, through its own folder
@pytest.mark.parametrize("case", ["control", "linked", "planted", "fifo"])
def test_w19_a_people_workers_memory_token_is_never_read_through_a_link_or_taken_from_a_file_its_shell_wrote(tmp_path, monkeypatch, case):
    """keep_token reads a people room's worker's memory.token back from its own folder at a re-attach. The unit binds that file
    read-only only when it is there at the launch, and the start writes it only for a people worker given Yerk tools ([workers]
    yerk_tools is empty by default), so a people room's own worker with no Yerk tools has none and no bind, while its shell
    writes its own folder. Here its shell writes memory.token, then the daemon restarts (its table of tokens empty) and
    re-attaches it (reattach's line for each row). [linked]: a link to a made-up file in the owner's private folder (what `ln
    -sf <that file> memory.token` makes). [planted]: a file of its own. [fifo]: a FIFO (a control for the hang). [control]: a
    worker given Yerk tools: its token written at the start and bound read-only, read back the same. The re-judge's copy, every
    assert unchanged (its module-level names made local). Made-up rooms and words."""
    CANARY = "owner-only-canary-8841"
    PLANTED = "planted-token-0001"
    p = people(tmp_path, monkeypatch)
    if case == "control":
        p.y.workers.conf.yerk_tools = ["recall", "read_memory"]
    secret = p.private / "owner-notes.md"
    secret.write_text(f"{CANARY}\n")
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes."}))
    assert out.get("ok") and out.get("id"), f"the road was not driven: the room's own worker did not start ({out})"
    wid = str(out["id"])
    row = p.y.ledger.worker_get(wid) or {}
    d = Path(row["staging"])
    spec = json.loads((d / "worker.json").read_text())
    assert spec.get("people") is True, "the road was not driven: not the room's own people worker"
    token = d / workers.MEMORY_TOKEN
    props = p.units.sandbox(d, p.units.calls[-1]["env"])[1::2] if p.units.calls else []
    bound = f"ReadOnlyPaths={token}" in props
    started = p.y.workers.tokens.get(wid, ("", ""))[0]
    if case == "control":
        assert token.is_file() and bound and started, "the road was not driven: a worker given Yerk tools has no token at its start"
    else:
        assert not os.path.lexists(token) and not bound and not started, ("the road was not driven: a people worker with no "
                                                                           "Yerk tools has a memory.token, or its unit binds one")
        if case == "linked":
            os.symlink(secret, token)                    # what `ln -sf <that file> memory.token` in its own folder makes
        elif case == "planted":
            token.write_text(PLANTED + "\n")
        else:
            os.mkfifo(token)
    p.y.workers.tokens.clear()                           # the daemon restarts: its table of tokens is empty again
    t = threading.Thread(target=p.y.workers.keep_token, args=(row,), daemon=True)   # reattach's line for each row
    t.start()
    t.join(20)
    hung = t.is_alive()
    if hung:                                             # a held read let go by a writer, so the run never hangs
        fd = os.open(token, os.O_WRONLY | os.O_NONBLOCK)
        os.close(fd)
        t.join(5)
    kept = {k: list(v) for k, v in p.y.workers.tokens.items()}
    print(f"\nW19 {case}: Yerk tools {p.y.workers.conf.yerk_tools or 'none'}; memory.token at the start "
          f"{'yes' if started else 'no'}, bound read-only in the unit {'yes' if bound else 'no'}; after the re-attach the "
          f"daemon's token for it: {('[canary of the owner file]' if CANARY in json.dumps(kept) else kept.get(wid, ['', ''])[0][:24] or 'none')!s}; "
          f"token_room({PLANTED!r}) = {p.y.workers.token_room(PLANTED)!r}; held {hung}")
    assert not hung, "the daemon's re-attach was held by a file in a people worker's own folder"
    if case == "control":
        assert kept.get(wid, ["", ""])[0] == started, "a worker given Yerk tools did not get its own token back at the re-attach"
        return
    assert CANARY not in json.dumps(kept), ("the daemon, re-attaching a people room's worker, read a file in the owner's "
                                            "private folder through a link the worker's shell made in its own folder (memory.token)")
    assert p.y.workers.token_room(PLANTED) is None and wid not in kept, (
        "a people room's worker given no Yerk tools was given a memory token, read from a file its own shell wrote, which opens "
        "/control's recall and read_memory for its room")


@pytest.mark.parametrize("case", ["control", "linked"])
def test_w19c_a_people_workers_add_on_never_runs_in_a_folder_its_shell_named_through_a_link(tmp_path, monkeypatch, capsys, case):
    """A people room's worker's add-ons run outside its unit, as the owner, and pump_addon starts each add-on's server at every
    connection in the worker's own `<folder>/work` (room_addons' YERK_WORK_DIR), which its shell can make a link (`mv work
    work.old && ln -s <a folder> work`). Here the daemon's own start makes the table (`tool_worker` start with the room's own
    worker_addons), the shell's link is made, and the daemon's own pump_addon serves one connection on a socket of the test's:
    the add-on (a probe, `/bin/sh -c 'pwd -P; cat notes.txt'`) says where it runs and what a file named relative to it holds.
    [linked]: `work` a link to a made-up folder in the owner's private folder holding notes.txt; [control]: `work` its own
    folder holding its own notes.txt. The re-judge's copy, every rule assert unchanged (its module-level canary made local);
    ONE CHANGE, its precondition: the add-on said something, or, in [linked], it said nothing and its one line on stderr is
    exactly pump_addon's own refusal at the link (a fixed head refuses it there, so it never starts)."""
    CANARY = "owner-only-canary-9157"
    p = people(tmp_path, monkeypatch)
    probe = {**BROWSER, "command": "/bin/sh", "args": ["-c", "pwd -P; cat notes.txt 2>/dev/null || echo no-notes"]}
    room = p.y.room_confs["family-room"]
    p.y.room_confs["family-room"] = {**room, "allow": [*room.get("allow", []), "mcp__probe"], "mcp": {"probe": probe},
                                     "worker_addons": ["probe"]}
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes.", "addons": ["probe"]}))
    assert out.get("ok") and out.get("id"), f"the road was not driven: the room's own worker did not start ({out})"
    d = Path(out["staging"])
    table = json.loads((d / workers.ADDONS).read_text())["servers"]["probe"]
    work = d / "work"
    assert table["env"]["YERK_WORK_DIR"] == str(work) and work.is_dir() and not work.is_symlink(), (
        f"the road was not driven: the add-on's work folder is not the worker's own ({table['env'].get('YERK_WORK_DIR')})")
    owner = p.private / "owner-notes"
    owner.mkdir()
    (owner / "notes.txt").write_text(f"{CANARY} the owner's own notes\n")
    if case == "control":
        (work / "notes.txt").write_text("the worker's own notes\n")
    else:
        os.rename(work, d / "work.old")                   # what `mv work work.old && ln -s <that folder> work` makes
        os.symlink(owner, work)
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(str(tmp_path / "probe.sock"))
    srv.listen(1)
    threading.Thread(target=workers.pump_addon, args=(srv, table), daemon=True).start()   # the add-ons unit's own serve
    cli = socket.socket(socket.AF_UNIX)
    cli.settimeout(20)
    cli.connect(str(tmp_path / "probe.sock"))
    cli.shutdown(socket.SHUT_WR)
    got = b""
    while (b := cli.recv(4096)):
        got += b
    cli.close()
    said = got.decode(errors="replace").splitlines()
    where = said[0] if said else ""
    print(f"\nW19c {case}: the add-on's table names YERK_WORK_DIR = the worker's own work folder; the add-on ran in "
          f"{'[a folder in the owner private folder]' if where.startswith(str(p.private.resolve())) else '[the worker own work folder]' if where.startswith(str(d.resolve())) else repr(where)}; "
          f"its notes.txt: {'[the owner canary]' if CANARY in got.decode(errors='replace') else (said[1] if len(said) > 1 else 'none')}")
    err = capsys.readouterr().err                          # the precondition, its one change: said, or refused at the link
    assert said or case == "linked" and err.splitlines() == [f"add-on '/bin/sh' did not start: {nolink.Linked()}"], (
        f"the road was not driven: the add-on said nothing (stderr {err!r})")
    assert not where.startswith(str(p.private.resolve())), ("a people room's worker's add-on, run by the daemon as the owner "
                                                            "outside the worker's unit, was started in a folder of the owner's "
                                                            "that the worker's shell named through a link in its own folder")
    assert CANARY not in got.decode(errors="replace"), ("a people room's worker's add-on read a file in the owner's private "
                                                        "folder back to the worker, through a link the worker's shell made")


ROOM = "family-room"


def window(p, tmp_path, monkeypatch, next_run_first):
    """W20's window, the re-judge's own (its fixtures this file's): the family room as it ran before (its process started while
    it was the owner's: work made, no browser), then given its people back (a change of audience), then either its next run
    (spec_for) or the job's fire first. What the unit start saw, and the worker."""
    conf = p.y.room_confs[ROOM]
    was = (conf.get("privacy"), list(conf.get("people") or []))
    work = p.state / "rooms" / ROOM / "work"
    work.mkdir(parents=True, exist_ok=True)              # spec_for's first line, for every room: its work folder at its start
    assert work.is_dir() and not (work / "browser").exists(), "the road was not driven: the browser folder is already there"
    conf["privacy"], conf["people"] = was                # the room as it is now: a room with people (it always was, in the layout)
    assert p.y.people(ROOM), "the road was not driven: the family room is not a room with people by the daemon's test"
    if next_run_first:
        p.y.spec_for(ROOM)                               # its next run: the daemon makes browser, profile and KEEP
    seen, real = {}, p.units.start

    def start(unit, argv, env, cwd, out, err, cap, post):
        b = work / "browser"
        seen.update(browser=b.is_dir() and not b.is_symlink(), work=work.is_dir())
        return real(unit, argv, env, cwd, out, err, cap, post)

    monkeypatch.setattr(p.units, "start", start)
    rc, run = job_fire(p, tmp_path, "recipes")
    row = p.y.ledger.worker_get(str(run["worker"] or "")) or {}
    assert rc == 0 and row.get("room") == ROOM and "browser" in seen, f"the road was not driven: no worker of the family room started ({run})"
    folder = Path(row["staging"])
    spec = json.loads((folder / "worker.json").read_text())
    assert spec.get("people") is True, "the road was not driven: not the room's own people worker"
    props = p.units.sandbox(folder, p.units.calls[-1]["env"])[1::2]
    shell = json.loads(Path(spec["settings"]).read_text()).get("sandbox", {}).get("filesystem", {})
    return work, seen, [x for x in props if str(work) in str(x)], shell


@pytest.mark.parametrize("case", ["control", "job_first"])
def test_w20_a_people_job_workers_unit_never_starts_while_its_rooms_browser_folder_is_not_there(tmp_path, monkeypatch, case):
    """The web plug-in's form browser runs as the owner, outside every wall, on the room's work/browser/profile by its path; a
    people room's worker's unit binds the room's work folder read and write and its `browser` read-only, each with "-" (a bind
    whose path is missing is skipped), and the daemon made `browser` only at a room process's start (spec_for). A room that ran
    as the owner's and was then given its people can have an agent job of its new audience fire before its next run.
    [control]: the room's next run first. [job_first]: the job fires first: RULE, the unit never starts while the room's work
    folder is there to write and its browser folder is not. The re-judge's copy, its rule assert unchanged."""
    p = people(tmp_path, monkeypatch)
    work, seen, binds, shell = window(p, tmp_path, monkeypatch, next_run_first=case == "control")
    print(f"\nW20 {case}: at the unit's start the room's work folder there {seen['work']}, its browser folder there {seen['browser']}; "
          f"the unit's binds of the room's folder: {binds}; the shell's denyWrite: {shell.get('denyWrite')}")
    assert seen["browser"], (f"a people room's worker's unit was started while its room's work folder was there to write and its "
                             f"browser folder (the form browser's profile, which its unit binds read-only only when it is there) "
                             f"was not: binds {binds}")


@pytest.mark.parametrize("case", ["control", "planted"])
def test_w20b_no_link_a_people_workers_shell_put_in_the_rooms_browser_profile_survives_the_rooms_next_run(tmp_path, monkeypatch, case):
    """In W20's window the worker's shell does what its unit lets it (mkdir, ln -s): `browser/profile` made, `Default` a link
    to a made-up folder in the owner's private folder; then the room's next run (spec_for): RULE, no link in the room's browser
    profile survives that run. [control]: a plain folder there stays. The re-judge's copy, every rule assert unchanged; ONE
    CHANGE, its precondition: the window open at the unit's start, or the unit's start saw the room's browser folder there,
    and then the case ends green, saying the window was shut (a fixed head starts no people worker in it)."""
    p = people(tmp_path, monkeypatch)
    owner = p.private / "owner-browser" / "Default"
    owner.mkdir(parents=True)
    (owner / "Cookies").write_text("owner-only-canary-2026\n")   # a made-up file in a made-up folder of the owner's
    work, seen, binds, shell = window(p, tmp_path, monkeypatch, next_run_first=False)
    assert not seen["browser"] and seen["work"] or seen["browser"], "the road was not driven: the window is not open"
    if seen["browser"]:
        print(f"\nW20b {case}: the window was shut at the unit's start: the room's browser folder was there")
        return
    prof = work / "browser" / "profile"
    prof.mkdir(parents=True)                             # what its shell can do with the room's work bound read and write
    if case == "planted":
        (prof / "Default").symlink_to(owner)             # ln -s <owner folder> work/browser/profile/Default
    else:
        (prof / "Default").mkdir()
    p.y.spec_for(ROOM)                                   # the room's next run: the daemon's own making of browser, profile, KEEP
    d = prof / "Default"
    wall = p.y.wall(ROOM)["filesystem"]["denyWrite"]
    print(f"\nW20b {case}: after the room's next run browser {(work / 'browser').is_dir()}, profile {prof.is_dir()}, KEEP "
          f"{(work / 'browser' / 'KEEP').is_file()}; profile/Default a link {d.is_symlink()}, resolves to the owner's folder "
          f"{d.resolve() == owner.resolve()}; the room's wall denies writes to {[x for x in wall if 'browser' in x]}")
    assert (work / "browser" / "KEEP").is_file(), "the road was not driven: the room's next run made no KEEP"
    assert not d.is_symlink(), (f"a link a people room's worker's shell put in the room's browser profile survived the room's next "
                                f"run: profile/Default -> {d.resolve()}; the room's form browser runs on that profile by its path")


@pytest.mark.parametrize("case", ["control", "tool_first"])
def test_w20c_a_people_rooms_own_worker_tool_never_starts_a_unit_while_its_rooms_browser_folder_is_not_there(tmp_path, monkeypatch, case):
    """W20's window by the room's own `worker` tool: the room's process started while it answered the owner alone (spec_for:
    its work folder made, no browser), then the room given its people, then a turn of that session calls its tool's start
    (tool_worker hands Workers.handle `people` as the config reads at the call). [control]: the room's next run (spec_for)
    first. [tool_first]: RULE, at the worker's unit start the room's browser folder is there."""
    p = people(tmp_path, monkeypatch)
    conf, work = p.y.room_confs[ROOM], p.state / "rooms" / ROOM / "work"
    was = (conf["privacy"], conf["people"])
    conf["privacy"], conf["people"] = "owner", []        # the room as it was: the owner's alone
    assert not p.y.people(ROOM), "the road was not driven: the family room still has people"
    p.y.spec_for(ROOM)                                   # its process started then: its work folder, no browser
    assert work.is_dir() and not (work / "browser").exists(), "the road was not driven: the browser folder is already there"
    conf["privacy"], conf["people"] = was                # then given its people
    assert p.y.people(ROOM), "the road was not driven: the family room is not a room with people by the daemon's test"
    if case == "control":
        p.y.spec_for(ROOM)                               # its next run: the daemon makes browser, profile and KEEP
    seen, real = {}, p.units.start

    def start(unit, argv, env, cwd, out, err, cap, post):
        b = work / "browser"
        seen.update(browser=b.is_dir() and not b.is_symlink(), work=work.is_dir())
        return real(unit, argv, env, cwd, out, err, cap, post)

    monkeypatch.setattr(p.units, "start", start)
    out, = go(p.y.tool_worker(ROOM, {"action": "start", "brief": "Sort the recipes."}))
    assert out.get("ok") and "browser" in seen, f"the road was not driven: no worker of the family room started ({out})"
    spec = json.loads((Path(out["staging"]) / "worker.json").read_text())
    assert spec.get("people") is True, "the road was not driven: not the room's own people worker"
    print(f"\nW20c {case}: at the unit's start the room's work folder there {seen['work']}, its browser folder there {seen['browser']}")
    assert seen["browser"], ("a people room's own worker tool started a unit while its room's work folder was there to write and "
                             "its browser folder (which its unit binds read-only only when it is there) was not")


@pytest.mark.parametrize("linked", ["browser", "profile"])
def test_w20d_a_people_start_takes_out_a_link_at_its_rooms_browser_folder_or_profile_and_writes_nothing_through_it(tmp_path, monkeypatch, linked):
    """A link AT the room's `browser`, or AT `browser/profile`, to a made-up folder outside the room, at a people start: the
    start removes the link and makes a real folder there, and the link's target is untouched (its canary byte-equal, nothing
    added)."""
    p = people(tmp_path, monkeypatch)
    elsewhere, canary = p.private / "elsewhere", b"not the room's canary 4471\n"
    elsewhere.mkdir()
    (elsewhere / "canary").write_bytes(canary)
    work = p.state / "rooms" / ROOM / "work"
    (work / "browser").mkdir(parents=True)
    if linked == "browser":
        (work / "browser").rmdir()
    (work / "browser" / "profile" if linked == "profile" else work / "browser").symlink_to(elsewhere)
    out, = go(p.y.tool_worker(ROOM, {"action": "start", "brief": "Sort the recipes."}))
    print(f"\nW20d {linked}: the start {out.get('ok')}; browser a link {(work / 'browser').is_symlink()}, profile a link "
          f"{(work / 'browser' / 'profile').is_symlink()}; the link's target holds {sorted(x.name for x in elsewhere.iterdir())}")
    assert out.get("ok"), f"the road was not driven: the room's own worker did not start ({out})"
    for part in (work / "browser", work / "browser" / "profile"):
        assert part.is_dir() and not part.is_symlink(), f"{part.name} is not a real folder after a people start"
    assert sorted(x.name for x in elsewhere.iterdir()) == ["canary"] and (elsewhere / "canary").read_bytes() == canary, (
        "a people start wrote through a link at its room's browser folder into a folder that is not the room's")


@pytest.mark.parametrize("road", ["tool", "job"])
@pytest.mark.parametrize("case", ["control", "file", "owner"])
def test_w20e_a_people_start_refuses_in_words_when_its_rooms_browser_folder_is_not_a_folder_by_either_road(tmp_path, monkeypatch, case, road):
    """A plain file at the room's `browser`: a people start refuses in words naming no path, before anything is made (no worker
    folder, no unit, no worker row), by the room's own `worker` tool and by its job's fire (the run reads `did not start` with
    the reason, the owner told), the file left as it is. [control]: a real folder there, it starts as before. [owner]: an owner
    room's worker, its room with no browser folder, starts as before and makes none."""
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    room = "work-room" if case == "owner" else ROOM
    browser = p.state / "rooms" / room / "work" / "browser"
    browser.parent.mkdir(parents=True)
    if case == "file":
        browser.write_text("not a folder\n")
    elif case == "control":
        browser.mkdir()
    name = "recipes-" + "x" * 52                                   # the widest name a job takes
    if road == "tool":
        out, = go(p.y.tool_worker(room, {"action": "start", "brief": "Sort the recipes."}))
    else:
        rc, run = job_fire(p, tmp_path, name, room=room)
        out = {"ok": bool(run["worker"]), "id": run["worker"]}
    rows, made = p.y.ledger.workers(), sorted(p.y.workers.conf.root.iterdir()) if p.y.workers.conf.root.exists() else []
    print(f"\nW20e {case} {road}: {out}; worker rows {len(rows)}, worker folders {len(made)}, units started {len(p.units.calls)}")
    if case != "file":
        assert out.get("ok") and len(rows) == len(made) == len(p.units.calls) == 1, f"a start that ran as before did not ({out})"
        assert case == "control" and browser.is_dir() and not browser.is_symlink() or case == "owner" and not browser.exists()
        return
    line = words.WORKER_HERE_BROWSER
    assert line == ("a worker from this room cannot start: this room's form browser folder is not a plain folder, so the owner has "
                    "to put that right first") and "/" not in line
    if road == "tool":
        assert out == {"ok": False, "line": line}, out
        assert ops.notified == [] and fam.notified == []
    else:
        assert (rc, run["exit"], run["result"], run["delivery"], run["note"]) == (1, "not run", "did not start", f"undelivered: {line}", line)
        told = words.JOB_WALLED_REFUSED_LINE.format(name=name, room=ROOM, why=line)
        assert ops.notified == [("work-room", told)] and fam.notified == fam.sent == [] and len(told) <= jobs.ALERT_MAX
        assert told == (f"job {name} did not run: the worker of room family-room, a room with people, could not start: a worker from "
                        "this room cannot start: this room's form browser folder is not a plain folder, so the owner has to put that "
                        "right first")
    assert rows == [] and made == [] and p.units.calls == [] and p.units.served == [], "a refused start made a worker, its folder or a unit"
    assert browser.read_text() == "not a folder\n" and not browser.is_dir()


def test_w20f_a_room_with_people_never_starts_its_process_on_a_browser_folder_that_is_not_a_folder(tmp_path, monkeypatch):
    """spec_for as before (the profile's mkdir under a file raised): a plain file at a room with people's `browser` stops its
    process start with room_browser's words, the file left as it is; an owner room's start makes no browser folder."""
    p = people(tmp_path, monkeypatch)
    browser = p.state / "rooms" / ROOM / "work" / "browser"
    browser.parent.mkdir(parents=True)
    browser.write_text("not a folder\n")
    with pytest.raises(NotADirectoryError) as e:
        p.y.spec_for(ROOM)
    assert str(e.value) == words.BROWSER_NOT_FOLDER == "something that is not a folder stands where this room's form browser keeps its folder"
    assert browser.read_text() == "not a folder\n" and not (p.state / "rooms" / ROOM / "context.md").exists()
    p.y.spec_for("work-room")
    assert (p.state / "rooms" / "work-room" / "work").is_dir() and not (p.state / "rooms" / "work-room" / "work" / "browser").exists()


@pytest.mark.parametrize("road", ["tool", "job"])
def test_w20g_a_people_start_whose_rooms_browser_folder_cannot_be_made_refuses_in_words(tmp_path, monkeypatch, road):
    """The fourteenth re-judge's catcher of its B114: Workers.start's `except OSError` is what turns a room_browser that cannot
    make the room's browser folder into G2's refusal in words. Here the room's `work` is a plain file, so room_browser itself
    raises (Path.mkdir on a file raises FileExistsError, exist_ok or not). RULE: a people start refuses in G2's words, naming no
    path, by the room's own `worker` tool and by its job's fire, before anything is made; the file left as it is."""
    p = people(tmp_path, monkeypatch)
    ops, fam = machine(p)
    work = p.state / "rooms" / ROOM / "work"
    work.parent.mkdir(parents=True)
    work.write_text("not a folder\n")                    # G1 cannot make the room's work folder, so nothing under it
    line = words.WORKER_HERE_BROWSER
    if road == "tool":
        out, = go(p.y.tool_worker(ROOM, {"action": "start", "brief": "Sort the recipes."}))
        print(f"\nW20g {road}: {out}")
        assert out == {"ok": False, "line": line}, out
    else:
        rc, run = job_fire(p, tmp_path, "recipes")
        print(f"\nW20g {road}: rc {rc}, exit {run['exit']}, result {run['result']}, note {run['note']}")
        assert (rc, run["exit"], run["result"], run["note"]) == (1, "not run", "did not start", line), dict(run)
    rows, made = p.y.ledger.workers(), sorted(p.y.workers.conf.root.iterdir()) if p.y.workers.conf.root.exists() else []
    assert rows == [] and made == [] and p.units.calls == [], "a refused start made a worker, its folder or a unit"
    assert work.read_text() == "not a folder\n"


# git's false error in a hidden unit, said before it is met: to a hidden worker of a room that answers the owner alone
def test_a_hidden_owner_worker_is_told_git_s_lock_error_is_the_wall_and_an_open_one_and_a_people_room_s_are_not(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    assert p.units.home == "needs"
    need, = go(p.y.workers.start("work-room", "Build the made-up need.", account="a0", more={"need": "need-7"}))
    plain, = go(p.y.workers.start("work-room", "Sort the shelf.", account="a0"))         # the home open to it
    theirs, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "Sort the recipes."}))
    said = {k: (Path(o["staging"]) / "PROMPT.md").read_text() for k, o in (("need", need), ("plain", plain), ("theirs", theirs))}
    assert len(workers.GIT_WALL) < 400 and workers.GIT_WALL.startswith("- Git works in here") and "packed-refs.lock" in workers.GIT_WALL
    assert said["need"].count(workers.GIT_WALL) == 1 and said["need"].index(workers.GIT_WALL) < said["need"].index("The brief (also in")
    assert "packed-refs" not in said["plain"] and "packed-refs" not in said["theirs"]
    tar = ('- tar cannot unpack in here ("Function not implemented"): that is your unit\'s wall and nothing is broken, and '
           "`python3 -m tarfile -e FILE DIR` does it.\n")
    assert said["need"].count(tar) == 1 and f"{workers.GIT_WALL}{tar}" in said["need"] and "tarfile" not in said["plain"] + said["theirs"]
    assert p.units.hides({"room": "family-room", "people": True})                                  # hidden too, a room with people


def test_what_the_line_says_git_in_a_dot_git_read_only_but_for_its_writable_parts_prints_the_error_and_succeeds(tmp_path):
    """A made-up repository whose .git is read-only but for workers.GIT_RW and the list of worktrees, as a hidden unit binds it:
    a worktree add and a commit each print that packed-refs.lock could not be created, exit 0, and the commit is there."""
    if not shutil.which("bwrap") or not shutil.which("git") or subprocess.run(["bwrap", "--dev-bind", "/", "/", "true"],
                                                                              capture_output=True).returncode:
        pytest.skip("bwrap cannot run here")
    who = "@".join(("a", "example.invalid"))                     # an address, put together here: the repository holds none
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(tmp_path),
           "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": who, "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": who}
    repo = tmp_path / "repo"
    for argv in (["git", "init", "-q", "-b", "main", str(repo)], ["git", "-C", str(repo), "commit", "-q", "--allow-empty", "-m", "one"]):
        subprocess.run(argv, env=env, check=True)
    dot = repo / ".git"
    (dot / "FETCH_HEAD").touch()
    (dot / "worktrees").mkdir()
    walls = ["--dev-bind", "/", "/", "--ro-bind", str(dot), str(dot)]
    for part in (*workers.GIT_RW, "worktrees"):
        walls += ["--bind", str(dot / part), str(dot / part)]

    def walled(*argv):
        return subprocess.run(["bwrap", *walls, *argv], env=env, capture_output=True, text=True)
    side = tmp_path / "side"
    add = walled("git", "-C", str(repo), "worktree", "add", "-q", str(side), "-b", "side")
    (side / "notes.txt").write_text("a made-up line\n")
    commit = walled("sh", "-c", f"cd {side} && git add notes.txt && git commit -q -m two")
    for r in (add, commit):
        assert r.returncode == 0 and "packed-refs.lock': Read-only file system" in r.stderr, (r.returncode, r.stderr)
    log = subprocess.run(["git", "-C", str(side), "log", "--format=%s"], env=env, capture_output=True, text=True, check=True).stdout
    assert log.split() == ["two", "one"] and not (dot / "packed-refs.lock").exists()


# the workers' disk ([workers] scratch): it stands there too, in a folder of its own, its record where it was
def on_plates(p, tmp_path, monkeypatch, addon=None):
    """[workers] scratch set on a stand-in for a disk with room, its mount point `at`, there while `there`; with `addon`, the family
    room's own worker_addons are that one table, `probe`."""
    d = NS(at=tmp_path / "plates", scratch=tmp_path / "plates" / "yerk", there=True)
    d.at.mkdir()
    monkeypatch.setattr(workers, "mount", lambda q: d.at if d.there and Path(q).is_relative_to(d.at) else None)
    monkeypatch.setattr(workers.os, "statvfs", lambda q: NS(f_blocks=100, f_bavail=50))
    p.y.workers.conf.scratch = p.units.scratch = d.scratch
    if addon:
        room = p.y.room_confs["family-room"]
        p.y.room_confs["family-room"] = {**room, "allow": [*room.get("allow", []), "mcp__probe"], "mcp": {"probe": addon}, "worker_addons": ["probe"]}
    return d


def test_a_people_rooms_worker_stands_on_the_workers_disk_its_secrets_and_its_sockets_in_its_record(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    p.y.workers.conf.yerk_tools = ["recall"]                                                   # so it has a memory token
    d = on_plates(p, tmp_path, monkeypatch, {**BROWSER})
    for wid in ("b11111", "c22222"):                                                          # another room's ground, and an earlier one of its own room's
        (d.scratch / wid).mkdir(parents=True)
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": f"Read {d.scratch}/c22222/notes.md.", "tasks": ["sort"]}))
    record, ground, work = Path(out["staging"]), d.scratch / out["id"], p.state / "rooms" / "family-room" / "work"
    assert record == p.state / "workers" / out["id"] and out["ground"] == str(ground) and p.units.calls[0]["cwd"] == record
    # its unit: of the disk its own ground alone
    env = p.units.calls[0]["env"]
    props = p.units.sandbox(record, env)[1::2]
    assert [x for x in props if str(d.at) in x] == [f"TemporaryFileSystem={d.at}:ro", f"BindPaths={ground}"]
    assert f"BindPaths={record}" in props and f"BindPaths=-{work}" in props and out["unseen"] == [f"{d.scratch}/c22222/notes.md"]
    # what it works with is in its ground, what is not its shell's to write in its record
    assert env["UV_CACHE_DIR"] == str(ground / ".uv-cache") and sorted(x.name for x in ground.iterdir()) == [".config-home", ".uv-cache", "BRIEF.md", "TASKS.md", "work"]
    assert env["XDG_CONFIG_HOME"] == str(ground / ".config-home") and "XDG_CACHE_HOME" not in env       # its shell writes in its ground, never its record
    assert [(ground / x).stat().st_mode & 0o777 for x in (".", "work", ".uv-cache", ".config-home")] == [0o700] * 4
    assert sorted(x.name for x in record.iterdir()) == [".claude-home", "BRIEF.md", "PROMPT.md", "TASKS.md", "addons.json", "ground", "mcp.json",
                                                         "memory.token", "settings.json", "worker.json"]
    assert {f"ReadOnlyPaths={record / x}" for x in ("worker.json", "settings.json", "memory.token", "addons.json")} <= set(props)
    table, sock = json.loads((record / "addons.json").read_text())["servers"]["probe"], record / "addons" / "probe.sock"
    assert table["env"]["YERK_WORK_DIR"] == str(ground / "work") and table["env"]["YERK_ROOM"] == "family-room"
    served, = p.units.served
    assert served["argv"][-2:] == ["addons", str(record)] and served["sockets"] == [sock]
    servers = json.loads((record / "mcp.json").read_text())["mcpServers"]
    assert servers["probe"]["args"][-1] == str(sock) and servers["yerk"]["env"]["YERK_WORK_DIR"] == str(record) and servers["yerk"]["args"][-1] == str(record / "memory.token")
    # its shell's sandbox writes the folder it stands in and its room's work folder, and neither its record nor its token is named for it
    box = json.loads((record / "settings.json").read_text())["sandbox"]["filesystem"]
    assert box["allowWrite"] == [str(work)] and box["denyRead"] == [env["YERK_TOKEN_FILE"]] and str(record) not in json.dumps(box)
    # its row, and what it is told
    row = p.y.ledger.worker_get(out["id"])
    assert (row["staging"], row["report"], row["tasks"]) == (str(record), str(record / "REPORT.md"), str(record / "TASKS.md")) and "problems.jsonl" not in os.listdir(record)
    said = (record / "PROMPT.md").read_text().splitlines()
    assert said[1:4] == [f"- Your folder is {ground}. Write your files there unless the brief names another place.", said[2],
                         f"- Write your report to {ground / 'REPORT.md'}. Its first line is the one-line result; the card shows it."]
    assert said[2].startswith(f"- Keep {ground / 'TASKS.md'} as your checklist: ") and said[4].endswith(f"or write the report to {record / 'REPORT.md'} and end.")
    assert (f"- A file meant for the room goes in its work folder, {work}: the one place the room can read it, and your shell writes there. Before you end, "
            "copy there what the room needs from your folder, your browser's files too: the room never reads yours.") in said


def test_a_people_workers_delete_goes_to_its_grounds_own_bin_and_one_in_its_record_or_anothers_ground_is_refused(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    d = on_plates(p, tmp_path, monkeypatch)
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}))
    record, ground, other = Path(out["staging"]), Path(out["ground"]), d.scratch / "b11111"
    spec = json.loads((record / "worker.json").read_text())
    (ground / "old.csv").write_text("1\n")
    other.mkdir()
    (other / "theirs.csv").write_text("2\n")

    def asked(command):
        return gates.worker_check({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(ground)}, record, spec).get("hookSpecificOutput") or {}
    new = asked("rm old.csv")["updatedInput"]["command"]
    subprocess.run(["/bin/sh", "-c", new], cwd=ground, check=True)
    assert [x.name for x in (ground / ".trash").rglob("*") if x.is_file()] == ["old.csv"] and not (record / ".trash").exists()
    for command in (f"rm {record}/BRIEF.md", f"rm {other}/theirs.csv", f"rm -rf {ground}"):
        assert asked(command)["permissionDecision"] == "deny", command


@pytest.mark.parametrize("case", ["its own", "a link"])
def test_a_people_workers_add_on_runs_in_its_grounds_work_folder_and_never_through_a_link_its_shell_put_there(tmp_path, monkeypatch, case):
    p = people(tmp_path, monkeypatch)
    d = on_plates(p, tmp_path, monkeypatch, {"type": "stdio", "command": "/bin/sh", "args": ["-c", "pwd -P; cat notes.txt"]})
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}))
    work, owners = d.scratch / out["id"] / "work", p.private / "owner-notes"
    owners.mkdir()
    for folder in (work, owners):
        (folder / "notes.txt").write_text(f"{folder.parent.name}\n")
    if case == "a link":
        work.rename(work.with_name("work.old"))
        work.symlink_to(owners)
    assert served_env(Path(out["staging"]), "probe") == (f"{work}\n{out['id']}\n" if case == "its own" else "")


def test_a_people_workers_whose_disk_went_while_it_waited_in_line_did_not_start_and_writes_nothing_where_the_disk_was(tmp_path, monkeypatch):
    p = people(tmp_path, monkeypatch)
    d, w = on_plates(p, tmp_path, monkeypatch, {**BROWSER}), p.y.workers
    held = [True]

    async def hold():
        return held[0]
    w.held = hold

    async def run():
        out = await p.y.tool_worker("family-room", {"action": "start", "brief": "x"})
        assert out["waiting"] and Path(out["ground"]).is_dir()
        d.at.rename(tmp_path / "away")                                                          # not mounted any more: its mount point an empty folder
        d.at.mkdir()
        d.there, held[0] = False, False
        await w.next_in_line()
        return out
    out = asyncio.run(run())
    row = p.y.ledger.worker_get(out["id"])
    assert (row["exit"], row["exit_detail"]) == ("did not start", W.SCRATCH_GONE) and p.units.calls == [] and p.units.served == []
    assert list(d.at.iterdir()) == [] and not (Path(out["staging"]) / ".uv-cache").exists()
