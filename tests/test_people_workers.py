"""Checks a worker started from a room with people (privacy not the owner's, shell = "trusted"): it starts for its own room only,
within its limits, in a unit that hides the home but its own folder, its room's work folder and layer and Yerk's code (no .git);
its memory server reads its own room's lines under a token of its own; its shell runs inside the wall its room's does; and its
add-ons, its room's own worker_addons alone, are served from outside its unit. An owner room's worker is as it was."""
import asyncio
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_jobs import FakeSystemd, Rec
from test_trusted_room import TOOLS, layout
from test_workers import ROOT, Busy, Record

from yerk_ai import config, gates, jobs, mcp_server, words, workers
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
    assert binds == [f"BindPaths={folder}", f"BindReadOnlyPaths=-{token}", f"BindPaths=-{work}", f"BindReadOnlyPaths=-{work / 'browser'}", f"BindReadOnlyPaths={layer}",
                     f"BindReadOnlyPaths={p.repo}", f"BindReadOnlyPaths={p.py}", f"BindReadOnlyPaths={p.site}", f"BindReadOnlyPaths={p.trash}",
                     f"BindReadOnlyPaths={p.state / 'yerkd.json'}"] + [x for x in binds if x.startswith("BindReadOnlyPaths=/") and
                                                                      not x.split("=", 1)[1].startswith(str(p.home))]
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
               token, token.with_name("claude-a1.token"), p.py / "bin" / "python3", p.trash, Path("/usr/bin/git")]
    spec = json.loads((folder / "worker.json").read_text())
    asked = p.units.unseen("family-room", "", str(token), [str(q) for q in samples], spec, folder)
    assert asked == [str(q) for q in samples if shut(q, gone, back)]
    for q in (p.repo / ".git" / "config", p.home / "plug" / "x.py", p.home / ".cache" / "yerk" / "uv" / "x", p.state / "docs" / "GUIDE.md",
              p.y.worker_secret_file, p.private / "main" / "x.md", p.state / "rooms" / "work-room" / "work" / "b.md"):
        assert str(q) in asked, q
    for q in (layer / "recipes.md", work / "a.md", p.repo / "README.md", folder / "x.md", p.state / "yerkd.json"):
        assert str(q) not in asked, q


def test_a_people_workers_unit_sees_its_rooms_browser_folder_read_only_over_its_work_folder_and_an_owner_workers_none(tmp_path, monkeypatch):
    """The web plug-in's form browser holds work/browser/profile by its path for its whole run, so a people worker's unit binds
    that folder back read-only right after its room's work folder (systemd mounts the deeper path after its parent); an owner
    worker's unit binds no browser folder."""
    p = people(tmp_path, monkeypatch)
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": "x"}))
    folder, env, work = Path(out["staging"]), p.units.calls[0]["env"], p.state / "rooms" / "family-room" / "work"
    binds = [x for x in p.units.sandbox(folder, env)[1::2] if x.startswith(("BindPaths=", "BindReadOnlyPaths="))]
    at = binds.index(f"BindPaths=-{work}")
    assert binds[at + 1] == f"BindReadOnlyPaths=-{work / 'browser'}"
    assert [x for x in binds if "browser" in x] == [binds[at + 1]]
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
    assert f"BindPaths=-{work}" in props and f"BindReadOnlyPaths=-{work / 'browser'}" in props       # what the shell writes through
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
    assert bare["ok"] and "addons" not in bare and "addon_tools" not in spec and "mcp_config" not in spec and p.units.served == []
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
    assert cfg == {"browser": {"type": "stdio", "command": sys.executable, "args": ["-I", "-S", "-c", workers.BRIDGE, str(sock)]}}
    text = (folder / "mcp.json").read_text()
    assert not any(x in text for x in (BROWSER["command"], *BROWSER["args"], "BROWSER_MODE"))
    tables = folder / workers.ADDONS
    assert tables.stat().st_mode & 0o777 == 0o600 and (folder / "work").stat().st_mode & 0o777 == 0o700
    assert json.loads(tables.read_text()) == {"servers": {"browser": {**BROWSER, "env": {
        "BROWSER_MODE": "plain", "YERK_WORKER": out["id"], "YERK_WORK_DIR": str(folder / "work"), "YERK_ROOM": "family-room"}}}}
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
    assert got["web"]["env"] == {"WEB_MODE": "plain", "YERK_WORKER": out["id"], "YERK_WORK_DIR": str(folder / "work"), "YERK_ROOM": "family-room"}
    assert got["web"]["args"] == WEB["args"] and got["web"]["command"] == "node"
    out, folder, got = started_addons(p, "work-room", WEB)
    assert got["web"]["env"] == {"WEB_MODE": "plain", "YERK_WORKER": out["id"], "YERK_WORK_DIR": str(folder)}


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
    assert f"TemporaryFileSystem={p.home}:ro" in props and binds[binds.index(f"BindPaths=-{work}") + 1] == f"BindReadOnlyPaths=-{work / 'browser'}"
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
