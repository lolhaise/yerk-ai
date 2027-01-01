"""Checks `yerk replay` (replay.py), which asks the version of Yerk that runs and the one about to ship what each would answer on
the real tool calls of the last days, and lists every call they answer differently. The cases: the record keeps each call whole and
once; the bare daemon a version is asked on answers as the whole one does; what a replay could not see is said by name and never
called the same; a changed rule, or a changed setting, lists exactly the calls it decides; the mark, the known answers, and a deploy
that goes on whatever its replay ends in. Each version is a copy of this checkout's package asked in a process of its own, as in
use, forked here from one that has the libraries loaded (ASKERS); the wall is a stand-in. Rooms, people, ids, files and calls are made up."""
from __future__ import annotations

import compileall
import contextlib
import hashlib
import json
import os
import py_compile
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
import test_deploy as td
from forks import Forks
from test_gates_per_room import SAMPLE, daemon, rooms_text

from yerk_ai import cli, deploy, gates, replay, words, workers
from yerk_ai.engine import SessionTable
from yerk_ai.ledger import Ledger

REPO = Path(__file__).resolve().parents[1]
ROOMS = ("own", "own2", "fam", "shop", "mach")
NOW = float(int(time.time()))        # a transcript's line says its time to the millisecond, these to the second


@pytest.fixture(scope="session")
def base(tmp_path_factory):
    """This checkout's package as `git archive` of a commit gives it, compiled once here so each asker starts as fast as it can."""
    at = tmp_path_factory.mktemp("version") / "base"
    shutil.copytree(REPO / "yerk_ai", at / "yerk_ai", ignore=shutil.ignore_patterns("__pycache__"))
    for f in ("budgets.toml", "models.toml", "failures.toml", "abilities.toml"):
        shutil.copy2(REPO / f, at / f)
    (at / "tests").mkdir()
    shutil.copy2(REPO / "tests" / "test_gates_per_room.py", at / "tests")
    compileall.compile_dir(at / "yerk_ai", quiet=1, workers=0)
    return at


def version(base: Path, at: Path, *edits: tuple[str, str, str]) -> Path:
    """A copy of `base` with each edit (a file of the package, the words there, the words in their place) made once."""
    shutil.copytree(base, at)
    for f, was, now in edits:
        text = (at / "yerk_ai" / f).read_text()
        assert text.count(was) == 1, (f, was, text.count(was))
        (at / "yerk_ai" / f).write_text(text.replace(was, now))
    for f in {f for f, _, _ in edits}:                    # compiled here once, as the rest is, not again by each asker; held to the text itself
        compileall.compile_file(at / "yerk_ai" / f, quiet=1, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
    return at


class Install:
    """A made-up install: test_gates_per_room's five rooms, an account whose config folder is here, and the calls its rooms and
    workers made, each in a transcript as Claude Code writes one and asked of the gate by a hook_calls row."""

    def __init__(self, tmp_path: Path, defaults=None, gate: str = ""):
        self.y = daemon(tmp_path, defaults=defaults, gate=gate)
        self.private, self.state, self.home = self.y.private, self.y.state, tmp_path / "claude"
        (self.private / "accounts.toml").write_text(f'[accounts]\none = {{ config_dir = "{self.home}" }}\ntwo = {{ config_dir = "{tmp_path / "second"}" }}\n')
        (self.home / "projects" / "p").mkdir(parents=True)
        (tmp_path / "second").mkdir()
        (tmp_path / "second" / "projects").symlink_to(self.home / "projects")          # two accounts, one projects folder
        self.n, self.made = 0, list[tuple]()
        for f in replay.SETTINGS:
            os.utime(self.private / f, (NOW - 9000, NOW - 9000))

    def line(self, tool: str, ti: dict, at: float, cwd: str | None, bid: str = "") -> str:
        self.n += 1
        return json.dumps({"type": "assistant", "timestamp": replay.iso(at) + ".000Z", **({"cwd": cwd} if cwd else {}), "message": {"role": "assistant", "content": [
            {"type": "text", "text": "on it"}, {"type": "tool_use", "id": bid or f"toolu_{self.n}", "name": tool, "input": ti}]}}) + "\n"

    def asked(self, room: str, sid: str, at: float, n: int = 1) -> None:
        self.y.ledger.many([("hook_calls", {"t": at, "room": room, "session_id": sid, "turn": "t", "event": "PreToolUse", "ms": 1.0, "outcome": "pass"})] * n)

    def calls(self, room: str, *calls: tuple, sid: str = "", at: float = NOW - 3600, cwd: str = "") -> Path:
        """`calls`, (tool, input) each, made in `room` a second apart: its session's transcript, and a row of each asked."""
        path = self.home / "projects" / "p" / f"{sid or 's-' + room}.jsonl"
        with open(path, "a") as f:
            for i, (tool, ti) in enumerate(calls):
                self.made.append((room, tool, ti, at + i, f"toolu_{self.n + 1}"))
                f.write(self.line(tool, ti, at + i, cwd or str(self.state)))
                self.asked(room, sid or "s-" + room, at + i)
        return path

    def worker(self, wid: str, room: str, *calls: tuple, transcript: bool = False, at: float = NOW - 3600, **spec) -> Path:
        """A worker of `room`, its spec as Workers.start writes one, its calls in its stream file alone (a hidden home's)."""
        (folder := self.state / "workers" / wid).mkdir(parents=True)
        self.y.ledger.worker_add(id=wid, room=room, session_id=f"w-{wid}", staging=str(folder), started=at - 5, finished=at + 500)
        (folder / "worker.json").write_text(json.dumps({"id": wid, "room": room, "gate": {**self.y.workers.room_gate(room), "trash": ["trash"]}, **spec}))
        lines = [self.line(tool, ti, at + i, str(folder) if transcript else None) for i, (tool, ti) in enumerate(calls)]
        path = self.home / "projects" / "p" / f"w-{wid}.jsonl" if transcript else folder / "stdout.jsonl"
        path.write_text(("" if transcript else json.dumps({"type": "system", "subtype": "init", "cwd": str(folder)}) + "\n") + "".join(lines))
        return path

    def run(self, old: Path, new: Path, **k) -> dict:
        return replay.run(self.private, self.state, old, new, **{"go": plain, **k})


ASKERS = Forks("discord", "mcp.server.fastmcp")       # the libraries an asker loads from outside the package: three quarters of its start


def plain(argv, **k):
    """The wall's stand-in: the asker as a plain child, what one version answered on one record and settings kept for the next run."""
    at = argv[argv.index("--settings") + 1]
    said = hashlib.sha256(b"".join(Path(p).read_bytes() for p in (argv[argv.index("--record") + 1], f"{at}/rooms.toml", f"{at}/yerkd.toml"))).hexdigest()
    asked = (argv[argv.index("--tree") + 1], argv[2], said)
    if asked not in KEPT:
        KEPT[asked] = ASKERS.run(argv, k["cwd"])
    return KEPT[asked]


KEPT: dict[tuple[str, str, str], subprocess.CompletedProcess[str]] = {}


def together(*jobs):
    """Each job at once, their results in order: a test that asks several versions waits for the slowest alone."""
    with ThreadPoolExecutor(len(jobs)) as pool:
        return [f.result() for f in [pool.submit(j) for j in jobs]]


def asker(i: Install, tree: Path, record: Path, settings: Path | None = None) -> list[str]:
    """The asker's command for `tree` on `record`, as `run` writes it."""
    at = settings or i.private
    doc = replay.tomllib.loads((at / "rooms.toml").read_text())["rooms"]
    rec = {"workers": {d.name: str(d) for d in (i.state / "workers").glob("*") if d.is_dir()}}
    facts = record.with_suffix(f".{tree.name}.facts")
    facts.write_text(json.dumps(replay.world_of(i.private, i.state, [doc, doc], {"conf": i.y.conf, "rooms": i.y.room_confs}, rec, tree, NOW)))
    (given := record.parent / f"{record.stem}-settings").mkdir(exist_ok=True)
    for f in replay.SETTINGS:
        (given / f).write_text((at / f).read_text())
    return [sys.executable, "-B", str(tree / "yerk_ai" / "replay.py"), "ask", "--tree", str(tree), "--settings", str(given), "--record", str(record),
            "--facts", str(facts)]


def answers(i: Install, tree: Path, record: Path, settings: Path | None = None) -> replay.Asked:
    """What `tree` answers on `record`, the asker run as `run` runs it."""
    p = ASKERS.run(asker(i, tree, record, settings), record.parent)
    assert p.returncode == 0, p.stderr
    return replay.answered(p.stdout)


def recorded(path: Path, *calls: dict) -> Path:
    path.write_text("".join(json.dumps({"who": "room", "worker": "", "t": replay.iso(NOW - 60) + "Z", **c}) + "\n" for c in calls))
    return path


def call(room: str, tool: str, ti: dict, cwd: str | Path, **more) -> dict:
    return {"room": room, "payload": {"session_id": "sid-1", "cwd": str(cwd), "tool_name": tool, "tool_input": ti, "tool_use_id": "u-1"}, **more}


def test_t2_the_bare_daemon_answers_every_sample_from_every_room_as_the_whole_daemon_does(tmp_path, base):
    i = Install(tmp_path, defaults=["login"], gate='[deletes]\nkeep = ["/nonexistent/kept/**"]\n[gates.external.quarry]\ntool = "^Bash$"\ncommand = "^quarry"\nwhat = "a dig"\n')
    y = i.y
    y.rooms = {n: NS(human_turn=lambda: True, turn_key="tk") for n in y.room_confs}        # a person mid-turn in each, as a replay has it
    (old := tmp_path / "old.txt").write_text("x")                                          # the sample's path, there for both
    table = {**SAMPLE, "delete-outside": ("mcp__yerk__delete", {"paths": [str(old)]}), "quarry": ("Bash", {"command": "quarry the hill", "description": "dig"}),
             "kept": ("mcp__yerk__delete", {"paths": ["/nonexistent/kept/a"]}), "restart": ("Bash", {"command": "systemctl --user restart yerkd", "description": "x"}),
             "root": ("Bash", {"command": "rm -rf /", "description": "x"}), "bare": ("Bash", {"command": "ls"}), "plain": ("Read", {"file_path": "/etc/hosts"}),
             "trash": ("Bash", {"command": "rm a.txt", "description": "x"})}
    (y.state / "a.txt").write_text("x")
    asked = [(room, rule, tool, ti) for room in ROOMS for rule, (tool, ti) in table.items() if rule != "trash"]
    got = answers(i, base, recorded(tmp_path / "r.jsonl", *(call(room, tool, ti, y.state) for room, _, tool, ti in asked)))
    assert got.says["asked"] == len(asked) and not got.says["blind"] and not got.says["errors"] and not got.says["unserved"]
    for n, (room, rule, tool, ti) in enumerate(asked):
        before = (y.ledger.rows(1, "gates") or [{"id": 0}])[0]["id"]
        out, line, *_ = y.pre_tool(room, y.rooms[room], "sid-1", {"tool_name": tool, "tool_input": ti, "cwd": str(y.state)})
        row = (y.ledger.rows(1, "gates") or [{"id": 0}])[0]
        row, h = row if row["id"] != before else {}, out.get("hookSpecificOutput") or {}
        a = got.calls.get(n, replay.PASS)
        if rule == "kept":                          # gone here, there in a replay: each refuses it in its own words
            assert a["gate"] == "delete" and (room in ("fam", "shop") or "/nonexistent/kept" in a["say"]), (room, a)
            continue
        assert (a["gate"], a["decision"], a["rule"]) == (row.get("gate", ""), row.get("decision", "go"), row.get("rule") or ""), (room, rule)
        assert (a["say"], a["line"]) == (h.get("permissionDecisionReason") or h.get("additionalContext") or "", line), (room, rule)


def test_t1_the_record_keeps_every_call_whole_and_once_and_hands_each_file_back(tmp_path, monkeypatch):
    i, given = Install(tmp_path), []
    odd = {"command": "ls", "zeta": {"deep": [1, {"x": "a lone \ud83d half"}]}, "note": "é"}
    path = i.calls("own", ("Bash", odd), ("Read", {"file_path": "/etc/hosts"}))
    i.calls("own", ("Bash", {"command": "long ago"}), at=NOW - 9 * 86400)
    (copy := path.with_name("s-own-aside.jsonl")).write_bytes(path.read_bytes())           # compacted aside: the same blocks, another id
    i.asked("own", "s-own-aside", NOW - 3000)
    agent = path.with_suffix("") / "subagents" / "agent-1.jsonl"
    agent.parent.mkdir(parents=True)
    agent.write_text(i.line("Grep", {"pattern": "x"}, NOW - 3000, "/work"))
    stream = i.worker("w1", "fam", ("Bash", {"command": "date"}), ("Glob", {"pattern": "*"}))
    whole = i.worker("w2", "own", ("Bash", {"command": "pwd"}), transcript=True)
    (i.home / "projects" / "p" / "nobody.jsonl").write_text(i.line("Bash", {"command": "not a room's"}, NOW - 10, "/x"))
    i.calls("shop", ("Bash", {"command": "half written"}))
    with open(i.home / "projects" / "p" / "s-shop.jsonl", "a") as f:
        f.write('{"type": "assistant", "message": {"content": [{"type": "tool_use", "na')           # the line being written now
    monkeypatch.setattr(os, "posix_fadvise", lambda fd, at, n, how: given.append((os.readlink(f"/proc/self/fd/{fd}"), at, n, how)))
    got = replay.record(i.private, i.state, NOW - 7 * 86400, out := tmp_path / "calls.jsonl")
    lines = [json.loads(x) for x in out.read_text(encoding="utf-8", errors="surrogatepass").splitlines()]
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    first = next(x for x in lines if x["payload"]["tool_input"] == odd)                    # whole: a key no rule reads too
    assert first == {"room": "own", "who": "room", "worker": "", "t": replay.iso(NOW - 3600) + ".000Z", "payload": {
        "session_id": first["payload"]["session_id"], "cwd": str(i.state), "tool_name": "Bash", "tool_input": odd, "tool_use_id": "toolu_1"}}
    said = [(x["room"], x["who"], x["worker"], x["payload"]["tool_name"], x.get("start_only", False), x["payload"]["cwd"]) for x in lines]
    assert sorted(said) == sorted([("own", "room", "", "Bash", False, str(i.state)), ("own", "room", "", "Read", False, str(i.state)), ("own", "room", "", "Grep", False, "/work"),
                                   ("shop", "room", "", "Bash", False, str(i.state)), ("own", "worker", "w2", "Bash", False, str(i.state / "workers" / "w2")),
                                   *(("fam", "worker", "w1", t, True, str(i.state / "workers" / "w1")) for t in ("Bash", "Glob"))])
    assert got["calls"] == len(lines) == 7 and got["rooms"]["own"] == {"room": 3, "workers": 1, "asked": 3} and got["rooms"]["fam"]["asked"] == 0
    dont = os.POSIX_FADV_DONTNEED
    read = [path, copy, agent, stream, whole, i.home / "projects" / "p" / "s-shop.jsonl"]
    assert sorted(given) == sorted((str(p.resolve()), 0, 0, dont) for p in read)           # each once, by its one real path
    given.clear()
    with contextlib.closing(replay.calls_in(path, "", "")) as calls:                       # a reader that stopped early
        next(calls)
        assert given == []
    assert given == [(str(path), 0, 0, dont)]
    given.clear()
    monkeypatch.setattr(replay, "json", NS(loads=json.loads, dumps=lambda *a, **k: (_ for _ in ()).throw(OSError("no space"))))
    with pytest.raises(OSError, match="no space"):
        replay.record(i.private, i.state, NOW - 7 * 86400, tmp_path / "again.jsonl")
    assert len(given) == 1


def test_t1_the_records_file_is_the_owners_alone_and_gone_after_the_run_whatever_its_end(tmp_path, base):
    i, seen = Install(tmp_path), []
    i.calls("own", ("Bash", {"command": "ls"}))

    def go(argv, **k):
        record = Path(argv[argv.index("--record") + 1])
        seen.append((record, stat.S_IMODE(record.stat().st_mode), stat.S_IMODE(record.parent.stat().st_mode), len(record.read_text().splitlines())))
        if len(seen) > 2:
            raise RuntimeError("a fault in the asking")
        return subprocess.CompletedProcess(argv, 0, NOTHING_SAID, "")
    i.run(base, base, go=go)
    with pytest.raises(RuntimeError):
        i.run(base, base, go=go)
    assert len(seen) == 4 and {x[1:] for x in seen} == {(0o600, 0o700, 1)}
    assert not any(x[0].exists() or x[0].parent.exists() for x in seen) and not list((i.state / "replay").glob("run-*"))


LAST = {"asked": 1, "made": 0, "seconds": 0.1, "blind": {}, "errors": {}, "unserved": {}, "reads": {}, "unmet": [], "missing": {}, "rules": [], "kept": 2, "ran": []}
NOTHING_SAID = json.dumps(LAST) + "\n"
READS = 'tool, ti = str(payload.get("tool_name") or ""), dict(payload.get("tool_input") or {})\n        tool = "Bash" if'     # pre_tool's first line


def test_t3_a_field_nothing_sets_and_a_file_not_there_are_named_and_never_called_the_same(tmp_path, base):
    i = Install(tmp_path)
    i.calls("own", ("Bash", {"command": "ls", "description": "x"}), ("Bash", {"command": "ls quarry.toml", "description": "x"}))
    blind = version(base, tmp_path / "blind", ("daemon.py", READS, READS.replace("{})\n", "{})\n        _ = getattr(self, 'quarry', None)\n")))
    asks = version(base, tmp_path / "asks", ("daemon.py", READS, READS.replace("{})\n", "{})\n        (self.private / 'quarry.toml').is_file()\n")))
    runs = version(base, tmp_path / "runs", ("daemon.py", READS, READS.replace("{})\n", "{})\n        import subprocess\n        subprocess.run(['true'])\n")))
    raises = version(base, tmp_path / "raises", ("daemon.py", READS, READS.replace("{})\n", "{})\n        raise KeyError(ti)\n")))
    i.run(base, base)
    trees = {blind: "the new version is blind on quarry: 2 calls", asks: "the new version looks for <private>/quarry.toml, which is not there",
             runs: "the new version is blind on subprocess.Popen: 2 calls", raises: "the new version raised KeyError in pre_tool: 2 calls"}
    for (tree, reason), r in zip(trees.items(), together(*(lambda t=t: i.run(base, t) for t in trees))):
        out = "\n".join(replay.report(r, "old", "new"))
        assert r["why"] == [reason] and f"not to be believed: {reason}" in out and "the same" not in out, (tree.name, r["why"])
        assert r["alike"] == (2 if tree is asks else 0) and not [k for k in r["kinds"] if k["who"] != replay.MADE_UP], tree.name     # no answer is no difference
        assert replay.card(r)[-2:] == [f"{words.WORKING} {words.REPLAYED_DOUBT}", words.line(f"{words.PLAIN} {words.no_paths(reason)}")]


def test_t5_a_key_a_rule_reads_that_no_call_carries_is_named(tmp_path, base):
    i = Install(tmp_path)
    i.calls("own", ("mcp__example__note", {"text": "hi", "room": "own"}), ("Bash", {"command": "ls", "description": "x"}))
    new = version(base, tmp_path / "new", ("gates.py", "    parts = shell(str(ti.get(\"command\") or \"\")) if tool == \"Bash\" else []\n    read =",
                                           "    _ = ti.get('audience'), ti.get('text')\n    parts = shell(str(ti.get(\"command\") or \"\")) if tool == \"Bash\" else []\n    read ="))
    r = i.run(base, new)
    assert {"audience", "text", "command"} <= set(r["says"]["the new version"]["reads"]["input"]) and "audience" not in r["says"]["the running version"]["unmet"]
    said = next(x for x in replay.report(r, "old", "new") if x.startswith("keys the new version reads that no call carried: "))
    assert "audience (not read before)" in said and "text" not in said and "command" not in said and r["why"] == []


def test_t7_a_delete_of_a_file_gone_since_is_answered_as_when_it_was_there_by_both_versions(tmp_path, base):
    i = Install(tmp_path, defaults=["delete-outside"])
    work, out = i.state / "rooms" / "own" / "work", tmp_path / "outside"
    for p in (work / "old.txt", work / "old" / "a.txt", out / "old.txt", out / "held.txt"):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    calls = [call("own", "Bash", {"command": c, "description": "x"}, work) for c in ("rm old.txt", "rm -r old", f"rm {out / 'old.txt'}", "rm never.txt")]
    calls += [call("own", "mcp__yerk__delete", {"paths": [str(out / "held.txt")]}, work), call("shop", "Bash", {"command": f"rm {out / 'old.txt'}", "description": "x"}, work)]
    record = recorded(tmp_path / "r.jsonl", *calls)
    new = version(base, tmp_path / "new", ("gates.py", 'RESTART_VERBS = frozenset({"restart", ', 'RESTART_VERBS = frozenset({"reload", "restart", '))
    there = together(*(lambda t=t: answers(i, t, record) for t in (base, new)))
    shutil.rmtree(work)
    shutil.rmtree(out)
    gone = together(*(lambda t=t: answers(i, t, record) for t in (base, new)))
    assert there[0].calls == there[1].calls == gone[0].calls == gone[1].calls
    assert [replay.key(there[0].calls[n]) for n in (0, 1, 2, 3, 5)] == [("trash", "rewrite", "")] * 4 + [("trash", "deny", "")] and 4 not in there[0].calls
    assert there[0].calls[0]["runs"].startswith("mkdir -p -- ") and "/.trash/" in there[0].calls[0]["runs"]


def test_t11_the_asker_writes_nothing_where_it_can_and_where_it_cannot(tmp_path, base):
    i = Install(tmp_path, gate="[gmail]\nuser = \"someone\"\npassword_file = \"secrets/mail\"\n")
    long = {"command": "git push origin main # " + "x" * 3000, "description": "x"}                # held, and past what one message shows
    work = i.state / "rooms" / "own" / "work"
    record = recorded(tmp_path / "r.jsonl", *(call(room, tool, ti, work) for room in ROOMS for tool, ti in [*SAMPLE.values(), ("Bash", long), (
        "Bash", {"command": "rm a.txt", "description": "x"})]))
    i.y.ledger.close()

    def there():
        return {str(p): (p.lstat().st_size, p.lstat().st_mtime_ns) if p.is_file() else () for top in (i.private, i.state) for p in (top, *top.rglob("*"))
                if not p.name.startswith("ledger.sqlite-")}                                     # this test's own reading of it makes and drops two
    was, rows = there(), gate_rows(i.state)
    writes = version(base, tmp_path / "writes", ("daemon.py", READS, READS.replace("{})\n", "{})\n        (self.state / 'quarry.txt').write_text('x')\n")))
    free, wrote = together(lambda: answers(i, base, record), lambda: answers(i, writes, record))
    assert there() == was and gate_rows(i.state) == rows and wrote.says["errors"] == {"OSError in pre_tool": 105}     # a version whose gate writes: stopped, and said
    folders = [p for top in (i.private, i.state) for p in (top, *top.rglob("*")) if p.is_dir()]
    for p in folders:
        p.chmod(0o500)
    try:
        shut = answers(i, base, record)
    finally:
        for p in folders:
            p.chmod(0o700)
    assert shut.calls == free.calls and there().keys() == was.keys() and gate_rows(i.state) == rows
    assert not any(a.says["errors"] or a.says["blind"] for a in (free, shut)) and free.says["asked"] == 105
    assert any(len(a["line"]) > 3000 and a["rule"] == "public-post" for a in free.calls.values())


def gate_rows(state: Path) -> int:
    with contextlib.closing(Ledger.read_only(state / "ledger.sqlite").db) as db:
        return db.execute("SELECT COUNT(*) FROM gates").fetchone()[0]


LOGIN = r'''"command": r"^(?:gh\s+auth\s+login|docker'''          # the login rule's pattern, and the same without `gh auth login`
NO_LOGIN = ("gates.py", LOGIN, LOGIN.replace(r"gh\s+auth\s+login|", ""))
GH = ("Bash", {"command": "gh auth login", "description": "x"})
TEN = {"own": [GH, ("Bash", {"command": "ls", "description": "x"}), ("Bash", {"command": "git push origin main", "description": "x"}), ("Read", {"file_path": "/etc/hosts"})],
       "fam": [GH, ("Bash", {"command": "docker login", "description": "x"}), ("Bash", {"command": "date", "description": "x"})],
       "shop": [("Read", {"file_path": "/x"}), ("Bash", {"command": "stripe charges", "description": "x"}), ("Glob", {"pattern": "*"})]}


def ten(tmp_path: Path, **k) -> Install:
    i = Install(tmp_path, **k)
    for room, calls in TEN.items():
        i.calls(room, *calls)
    return i


def kinds(r: dict) -> list[tuple]:
    return [(k["way"], k["who"], k["tool"], k["old"], k["new"], k["by"], k["rooms"]) for k in r["kinds"]]


def test_t4_a_changed_rule_lists_exactly_the_calls_it_decides_and_a_changed_setting_says_so(tmp_path, base):
    i, new = ten(tmp_path), version(base, tmp_path / "new", NO_LOGIN)
    stripe = version(base, tmp_path / "stripe", ("gates.py", r'"command": r"^stripe\b"', r'"command": r"^striped\b"'))
    (moved := tmp_path / "moved").mkdir()
    (moved / "rooms.toml").write_text(rooms_text(["login"]))                              # the rooms.toml to come; no yerkd.toml of its own
    r, setting, both, same = together(lambda: i.run(base, new), lambda: i.run(base, base, same=True, settings=moved), lambda: i.run(base, stripe, settings=moved), lambda: i.run(base, base))
    held = "approval hold login"
    assert kinds(r) == [(replay.NOW_GOES, "room", "Bash", held, "go", "the code", {"fam": 1, "own": 1}),
                        (replay.NOW_GOES, replay.MADE_UP, "Bash", held, "go", "the code", {"fam": 1, "own": 1})]
    assert r["alike"] == 8 and r["unanswered"] == 0 and r["why"] == []
    listed = [json.loads(x) for x in r["list"].read_text().splitlines()]
    assert [(x["room"], x["call"]["tool_name"], replay.key(x["old"]), replay.key(x["new"])) for x in listed if "call" in x] == [
        (room, "Bash", ("approval", "hold", "login"), ("", "go", "")) for room in ("fam", "own")] and stat.S_IMODE(r["list"].stat().st_mode) == 0o600
    assert [k[2:] for k in kinds(setting) if k[1] == "room"] == [("Bash", held, "go", "the settings", {"own": 1})] and setting["why"] == []
    assert {(k[3], k[4], k[5]) for k in kinds(both)} == {(held, "go", "the settings"), ("approval hold money-cli", "go", "the code")}       # each difference its own cause
    out = replay.report(same, "old", "new")
    assert same["kinds"] == same["why"] == same["rows"] == [] and any(x.startswith("the same: each of the 10 calls and the 38 made-up ones") for x in out)
    assert replay.card(same) == [f"{words.DONE} replay: 10 calls, all the same"]


def test_t4_the_settings_given_are_the_ones_read_and_one_that_does_not_parse_stops_the_asker(tmp_path, base):
    dig = '[gates.external.quarry]\ntool = "^Bash$"\ncommand = "^quarry"\nwhat = "a dig"\n'
    i = Install(tmp_path, gate=dig)
    i.calls("own", ("Bash", {"command": "quarry the hill", "description": "x"}))
    (moved := tmp_path / "moved").mkdir()
    (moved / "rooms.toml").write_text(rooms_text(["login"]))
    r = i.run(base, base, same=True, settings=moved)                                       # the install's own yerkd.toml on the new side too
    assert r["alike"] == 1 and all("quarry" in v["rules"] for v in r["says"].values())
    (moved / "yerkd.toml").write_text("")                                                  # its own, and it drops the rule
    assert [(k[3], k[4]) for k in kinds(i.run(base, base, same=True, settings=moved)) if k[1] == "room"] == [("approval hold quarry", "go")]
    newer = version(base, tmp_path / "newer", ("config.py", "    rs, base = dict(doc.get(\"rooms\", {})), room_defaults(doc)\n",
                    "    if doc.get('defaults', {}).pop('gates_off', None) != {'all': True}:\n        raise SystemExit('rooms.toml: no')\n    rs, base = dict(doc.get(\"rooms\", {})), room_defaults(doc)\n"))
    (moved / "rooms.toml").write_text(rooms_text(raw="{ all = true }"))                    # what the running version refuses and the new one wants
    r = i.run(base, newer, settings=moved)
    assert [(k[3], k[4], k[5]) for k in kinds(r) if k[1] == "room"] == [("approval hold quarry", "go", "the code or the settings")] and r["why"] == []
    with pytest.raises(replay.CannotRun, match="the new side did not answer: SystemExit: rooms.toml: "):
        i.run(base, base, same=True, settings=moved)                                       # settings the version itself would not start on
    (moved / "yerkd.toml").write_text("[gates\n")
    with pytest.raises(replay.CannotRun, match="yerkd.toml of the new side does not parse"):
        i.run(base, base, same=True, settings=moved)
    record, facts = recorded(tmp_path / "r.jsonl", call("own", "Bash", {"command": "ls"}, "/x")), tmp_path / "f.json"
    facts.write_text(json.dumps({"private": str(i.private), "state": str(i.state), "mounts": ""}))
    for text, why in (("[gates\n", "yerkd.toml of the settings given does not parse"), (None, "yerkd.toml of the settings given is not there")):    # never an empty table
        (moved / "yerkd.toml").unlink()
        if text:
            (moved / "yerkd.toml").write_text(text)
        p = subprocess.run([sys.executable, str(base / "yerk_ai" / "replay.py"), "ask", "--tree", str(base), "--settings", str(moved), "--record", str(record),
                            "--facts", str(facts)], capture_output=True, text=True)
        assert p.returncode == 1 and p.stdout == "" and why in p.stderr, p.stderr
        (moved / "yerkd.toml").write_text("")


def test_the_rules_sample_calls_are_read_out_of_the_tests_text_and_a_table_that_is_none_is_said(tmp_path, base):
    assert replay.samples((REPO / "tests" / "test_gates_per_room.py").read_text()) == SAMPLE
    i = Install(tmp_path)
    i.calls("own", ("Bash", {"command": "ls", "description": "x"}))
    (other := shutil.copytree(base, tmp_path / "other") / "tests" / "test_gates_per_room.py").write_text("SAMPLE = made_by(a_function)\n")
    r = i.run(base, other.parents[1])
    assert r["why"][-1] == "the new version is blind on the rules' own sample calls: made-up calls alone" and r["alike"] == 1


def test_t12_a_changed_rule_no_call_meets_is_named_and_is_no_reason(tmp_path, base):
    i = ten(tmp_path)
    new = version(base, tmp_path / "new", ("gates.py", "(?:pay|payment|purchase|checkout|buy|e?transfer|invoice|send_money|interac)", "(?:pay|payment|purchase|checkout|buy|e?transfer|invoice|send_money|interac|tithe)"),
                  ("gates.py", "    if any(restarts(argv) for argv in", "    if any(restarts(argv) for argv in list([]) +"))
    r = i.run(base, new)
    said = next(x for x in replay.report(r, "old", "new") if x.startswith("rules that changed: "))
    assert r["kinds"] == r["why"] == [] and "gates.EXTERNAL[money]" in said and "gates.restart_hit" in said and said.endswith("so this replay says nothing about them")
    assert r["changed"] == ["gates.EXTERNAL[money]", "gates.restart_hit"]
    assert i.run(base, base)["changed"] == []


def asked(calls: dict[int, tuple] | None = None, **says) -> replay.Asked:
    return replay.Asked({n: {**replay.PASS, **dict(zip(("gate", "decision", "rule"), a))} for n, a in (calls or {}).items()}, {}, {**LAST, **says})


HOLD, GO = ("approval", "hold", "public-post"), ("", "go", "")


def test_t8_the_mark_is_of_the_kinds_and_their_rooms_never_of_the_calls(tmp_path):
    def mark(rooms: str, old=HOLD, new=GO, tool="Bash") -> str:
        record = recorded(tmp_path / "r.jsonl", *(call(room, tool, {"command": f"x{n}"}, "/x") for n, room in enumerate(rooms.split())))
        every = range(len(rooms.split()))
        return replay.compare(record, asked(dict.fromkeys(every, old)), asked(dict.fromkeys(every, new)))["mark"]
    one = mark("own")
    assert len(one) == 12 and one == mark("own own own") != mark("own own2") and mark("own own2") == mark("own2 own own2")
    assert len({one, mark("own2"), mark("own", GO, HOLD), mark("own", tool="Monitor"), mark("own", HOLD, ("trash", "deny", ""))}) == 5
    assert replay.marked([], ["own: 5 of the 100 calls"]) == replay.marked([], ["own: 7 of the 1,200 calls"]) != replay.marked([])       # a doubt read is that doubt's
    assert replay.marked([], ["own: 5 of the 100 calls"]) != replay.marked([], ["fam: 5 of the 100 calls"])


def test_t2_a_workers_call_is_answered_by_its_spec_on_file_with_its_gate_made_again(tmp_path, base):
    i = Install(tmp_path, defaults=["login"])
    calls = [*SAMPLE.values(), ("Bash", {"command": "rm a.txt", "description": "x"}), ("Bash", {"command": "echo x > worker.json"}), ("mcp__else__read", {"a": 1}),
             ("mcp__else__read", {"confirmed": True}), ("Read", {"file_path": "/etc/hosts"})]
    for wid, room, more in (("w1", "own", {}), ("w2", "fam", {"people": True}), ("w3", "own2", {"hidden": True, "gate": {"trash": ["trash", "--trash-dir", "/w3/.trash"]}})):
        (i.worker(wid, room, *calls, **more).parent / "a.txt").write_text("x")
    replay.record(i.private, i.state, NOW - 86400, record := tmp_path / "r.jsonl")
    got = answers(i, base, record)
    assert got.says["asked"] == 3 * len(calls) and not got.says["blind"] and not got.says["errors"]
    rows = [json.loads(x) for x in record.read_text().splitlines()]
    for n, c in enumerate(rows):
        folder = i.state / "workers" / c["worker"]
        spec = json.loads((folder / "worker.json").read_text())
        gate = {**i.y.workers.room_gate(c["room"]), "trash": spec["gate"]["trash"], **({"people_paths": {}} if c["worker"] != "w1" else {})}
        h = gates.worker_check(c["payload"], folder, {**spec, "gate": gate}).get("hookSpecificOutput") or {}
        a = got.calls.get(n, replay.PASS)
        assert (a["say"], a["runs"]) == (h.get("permissionDecisionReason") or h.get("additionalContext") or "", (h.get("updatedInput") or {}).get("command", "")), c
        assert (a["decision"] == "deny") == (h.get("permissionDecision") == "deny")
    said = {(c["worker"], c["payload"]["tool_name"], str(c["payload"]["tool_input"].get("command"))): replay.key(got.calls.get(n, replay.PASS)) for n, c in enumerate(rows)}
    assert said["w1", "Bash", "gh auth login"] == replay.key(replay.PASS) and said["w2", "Bash", "gh auth login"] == ("approval", "deny", "login")    # the rule by its name
    (theirs := i.state / "rooms" / "fam" / "work" / "a.md").parent.mkdir(parents=True, exist_ok=True)      # an owner room's worker alone is told whose files are whose
    record = recorded(tmp_path / "theirs.jsonl", *(call(room, "Write", {"file_path": str(theirs), "content": "x"}, "/x", who="worker", worker=w) for w, room in (("w1", "own"), ("w3", "own2"))))
    assert {n: replay.key(a) for n, a in answers(i, base, record).calls.items()} == {0: ("people-files", "deny", "")}
    assert "--trash-dir /w3/.trash" in next(a["runs"] for n, a in got.calls.items() if rows[n]["worker"] == "w3" and a["runs"])
    shutil.rmtree(i.state / "workers" / "w1")                                              # its spec gone: nothing is guessed
    assert answers(i, base, record).says["blind"] == {"a worker's spec on file": 1}


def shipped(monkeypatch, i: Install, *trees: Path) -> list[str]:
    """The checkout (`[deploy] tree` of `i`), one commit for each of `trees`, the copy of a commit the version it stands for."""
    (tree := i.private.parent / "checkout").mkdir()
    who = ("-c", "user.email=nobody", "-c", "user.name=t", "-c", "commit.gpgsign=false")
    td.git(tree, "init", "-q", "-b", "main")
    ids = []
    for t in trees:
        (tree / "version").write_text(f"{len(ids)} {t.name}")
        td.git(tree, "add", "version")
        td.git(tree, *who, "commit", "-qm", "x")
        ids.append(td.where(tree)[1])

    @contextlib.contextmanager
    def copied(at, commit, state, beside=""):
        assert at == tree and beside in ("-old", "-new")
        yield trees[ids.index(commit)]
    monkeypatch.setattr(deploy, "copied", copied)
    i.y.ledger.deploy(kind="deploy", unit="", before="", after=ids[0], outcome="proven")
    i.y.ledger.db.execute("UPDATE deploys SET at = ?", (NOW - 7200,))
    return ids


def checkout(tmp_path: Path) -> str:
    return f'[deploy]\ntree = "{tmp_path / "checkout"}"\n'


def test_t8_read_with_the_mark_exits_0_with_another_3_and_the_same_everywhere_0(tmp_path, base, monkeypatch, capsys):
    i = ten(tmp_path, gate=checkout(tmp_path))
    ids = shipped(monkeypatch, i, base, version(base, tmp_path / "new", NO_LOGIN), base)

    def go(ref="", read="", **k):
        code = replay.main(i.private, i.state, ref, read=read, go=plain, **k)
        return code, capsys.readouterr().out
    code, out = go(ids[1])
    mark = next(x for x in out.splitlines() if x.startswith("mark ")).split()[1].strip(",")
    assert code == 3 and "asked or refused before, goes now | room | Bash | approval hold login -> go | the code | fam 1, own 1" in out
    assert out.splitlines()[-2:] == [f"once you have read it: this command again with --read {mark}", replay.NOT_SEEN]
    code, out = go(ids[1], mark)
    assert code == 0 and go(ids[1], "0" * 12)[0] == 3
    assert go(ids[2])[0] == 0 and go(ids[0])[0] == 0                                       # nothing changed; the running commit itself
    assert go("no-such-commit") == (1, "could not run: no commit no-such-commit\n")
    assert go() == (1, "could not run: no commit on the remote of the branch checked out\n")
    td.git(tmp_path / "checkout", "update-ref", "refs/remotes/origin/main", ids[1])
    assert go()[0] == 3                                                                    # its branch on its remote, when none is named
    (empty := tmp_path / "empty").mkdir()
    assert go(ids[1], settings=str(empty))[0] == 2
    assert go(ids[1], days=0.001)[0] == 3 and go(ids[1], days=0.001)[1].count("not to be believed: no call of the last 0.001 days is on record") == 1
    with pytest.raises(SystemExit) as e:
        cli.main(["replay", "--days", "0"])
    assert e.value.code == 2


def live(i: Install, *released: int) -> None:
    """What the live gate wrote of the calls made here: the whole daemon's own rows, half a second after each call. The held call before
    each of `released` (its place in i.made) is approved first, so that one goes on the owner's word."""
    y, led = i.y, i.y.ledger
    y.rooms = {n: NS(human_turn=lambda: True, turn_key="tk", busy=True, inflight=[], lock=threading.Lock()) for n in y.room_confs}
    for n, (room, tool, ti, at, bid) in enumerate(i.made):
        if n in released:
            led.hold_shown(led._first("SELECT MAX(id) AS id FROM approvals", ())["id"])
            assert led.approve(room, "owner", 1800.0)
        was = led._first("SELECT MAX(id) AS id FROM gates", ())["id"] or 0
        y.pre_tool(room, y.rooms[room], f"s-{room}", {"tool_name": tool, "tool_input": ti, "cwd": str(y.state), "tool_use_id": bid})
        led.db.execute("UPDATE gates SET t = ? WHERE id > ?", (at + 0.5, was))


def test_t6_the_known_answers_and_the_calls_on_record_say_whether_it_is_believed(tmp_path, base, monkeypatch):
    i = Install(tmp_path, gate=checkout(tmp_path))
    plainly = [("Read", {"file_path": f"/x/{n}"}) for n in range(8)]
    (gone := i.state / "rooms" / "own" / "work" / "a.txt").parent.mkdir(parents=True, exist_ok=True)
    gone.write_text("x")
    i.calls("own", GH, GH, *plainly, ("Bash", {"command": "rm rooms/own/work/a.txt", "description": "x"}))
    i.calls("fam", *plainly, GH, ("Bash", {"command": "ls", "description": "x"}), GH)
    i.calls("shop", *plainly, ("Monitor", {"command": "git push origin main"}))
    live(i, 1)                                                                             # the second of own's two logins went on a word
    commit = shipped(monkeypatch, i, base)[0]
    decisions = {(r["room"], r["decision"]) for r in i.y.ledger.rows(50, "gates")}
    assert {("own", "release"), ("own", "rewrite"), ("fam", "hold"), ("shop", "hold")} <= decisions
    for ids in (True, False):                                                              # a row's call by its id; by room, tool and time
        if not ids:
            i.y.ledger.db.execute("UPDATE gates SET tool_use_id = NULL")
        r = i.run(base, base, commit=commit, same=True)
        assert r["why"] == [] and (r["known"]["calls"], r["known"]["same"]) == (31, 31), ids
        assert any(x.startswith("known answers: 31 of the 31 calls since ") for x in replay.report(r, "old", "new"))
    i.y.ledger.db.execute("UPDATE gates SET gate = 'trash', decision = 'deny', rule = '' WHERE room = 'fam'")
    i.asked("shop", "s-shop", NOW - 3000, 91)
    r = i.run(base, base, commit=commit, same=True)
    assert r["why"] == ["shop: 9 of the 100 calls its gate was asked about are on record",
                        "the live gate answered 2 of 31 calls otherwise than this replay says (fam 2 of 11)"]
    i.y.ledger.db.execute("DELETE FROM gates WHERE room = 'fam'")                          # held by the replay, no row by the live gate: it went
    assert any(x.startswith("the live gate answered 2 of 31") for x in i.run(base, base, commit=commit, same=True)["why"])
    for f in replay.SETTINGS:                                                              # the settings newer than most calls
        os.utime(i.private / f, (NOW - 3595, NOW - 3595))
    r = i.run(base, base, commit=commit, same=True)
    assert r["known"]["calls"] < 20 and [x for x in r["why"] if "live gate" in x] == [] and any("they say little" in x for x in replay.report(r, "old", "new"))
    assert i.run(base, base, commit="another", same=True)["known"] is None


def test_an_order_on_the_owners_standing_word_blinds_no_replay_and_its_row_is_no_other_answer(tmp_path, base):
    """Whether seven days are over since one last went stands in the ledger, which a replay has not: each version holds the order, as it holds a call the
    owner's word released, and the row of one that went is read as that hold."""
    i = Install(tmp_path)
    order = ("mcp__hands__browser", {"action": "order", "tab": "ABCDEF123456", "site": "gardenshop.example", "label": "Submit order", "shows": ["Basil seedlings"]})
    SessionTable(i.state / "sessions.json").bind("own", "s-own", "one")
    (i.state / "rooms" / "own").mkdir(parents=True, exist_ok=True)
    (i.state / "rooms" / "own" / "override.json").write_text(json.dumps({"orders": [
        {"site": "gardenshop.example", "label": "Submit order", "money": [], "day": "Jan 2", "by": "m:m1"}]}))
    i.calls("own", order, order, ("Read", {"file_path": "/x/1"}))
    live(i)
    assert [r["decision"] for r in reversed(i.y.ledger.rows(5, "gates"))] == ["standing", "hold"]
    replay.record(i.private, i.state, NOW - 9000, record := tmp_path / "r.jsonl")
    got = answers(i, base, record)
    assert not got.says["blind"] and not got.says["errors"] and not got.says["missing"], got.says
    assert [(got.calls[n]["gate"], got.calls[n]["decision"], got.calls[n]["rule"]) for n in (0, 1)] == [("approval", "hold", "money-action")] * 2
    assert {k: v for k, v in replay.known(i.state, record, got, NOW - 9000, NOW).items() if k in ("calls", "same", "off")} == {"calls": 3, "same": 3, "off": {}}


def test_a_text_or_an_email_from_the_rooms_own_session_blinds_no_replay(tmp_path, base):
    """Whether the owner's newest message was a go for it stands in the room's running turn, which a replay has not: each version holds the call, as it
    holds one the owner's word released. Only a call from the session the room has now gets as far as that look."""
    i = Install(tmp_path, gate='[imessage]\ncommand = "true"\n[gmail]\nuser = "someone"\npassword_file = "mail"\n')
    (i.private / "mail").write_text("abcd efgh ijkl mnop")
    SessionTable(i.state / "sessions.json").bind("own", "s-own", "one")
    i.calls("own", ("mcp__yerk__text", {"to": "+1 555 0001111", "text": "there by 7"}),
            ("mcp__yerk__email", {"to": ["dana" + "@" + "example.org"], "subject": "Statement", "text": "Hello"}), ("Read", {"file_path": "/x/1"}))
    live(i)
    assert [(r["decision"], r["rule"]) for r in reversed(i.y.ledger.rows(5, "gates"))] == [("hold", "text-out"), ("hold", "email-out")]
    replay.record(i.private, i.state, NOW - 9000, record := tmp_path / "r.jsonl")
    got = answers(i, base, record)
    assert not got.says["blind"] and not got.says["errors"] and not got.says["missing"], got.says
    assert [(got.calls[n]["gate"], got.calls[n]["decision"], got.calls[n]["rule"]) for n in (0, 1)] == [("approval", "hold", r) for r in ("text-out", "email-out")]
    assert {k: v for k, v in replay.known(i.state, record, got, NOW - 9000, NOW).items() if k in ("calls", "same", "off")} == {"calls": 3, "same": 3, "off": {}}


def test_t9_no_line_and_no_card_holds_a_word_of_a_call_and_the_list_keeps_a_persons_input_out(tmp_path, base, monkeypatch, capsys):
    i = Install(tmp_path, gate=checkout(tmp_path))
    words_of = {room: [f"zq{room}{n}" for n in range(6)] for room in ROOMS}
    for room, w in words_of.items():
        i.calls(room, ("Bash", {"command": f"gh auth login --note {w[0]}", "description": w[1]}), ("Bash", {"command": f"rm {w[2]}.txt", "description": "x"}),
                ("Write", {"file_path": f"/nowhere/{w[3]}", "content": w[4]}), ("mcp__example__post_message", {"text": w[5]}), at=NOW - 3600)
    raised = ("daemon.py", READS, READS.replace("{})\n", "{})\n        if tool == 'Write':\n            raise ValueError(str(ti))\n"))
    ids = shipped(monkeypatch, i, base, version(base, tmp_path / "new", NO_LOGIN, raised, ("gates.py", '"what": "a message to someone"}', '"what": "a message", "room": "other"}')))
    every = [x for w in words_of.values() for x in w]
    for text in (False, True):
        assert replay.main(i.private, i.state, ids[1], go=plain, text=text) == 3
        out = capsys.readouterr()
        assert "approval hold login -> go" in out.out and "raised ValueError in pre_tool: 5 calls" in out.out
        assert [x for x in every if x in out.out + out.err] == []
        listed = Path(next(x for x in out.out.splitlines() if x.startswith("mark ")).rpartition(" in ")[2]).read_text()
        for room, w in words_of.items():
            assert (w[0] in listed) is (text or room not in ("fam", "shop")), (room, text)
    r = i.run(base, tmp_path / "new", commit=ids[0])
    card = "\n".join(replay.card(r))
    assert card.startswith(f"{words.WORKING} replay: 10 go now, 4 samples differ\n") and [x for x in every if x in card] == [] and all(words.width(x) <= words.PHONE for x in card.splitlines())


def test_t9_a_room_closed_in_either_of_the_two_settings_has_its_input_left_out_of_the_list(tmp_path, base):
    """A room that is the owner's in one rooms.toml and another person's in the other: the call was made in one of the two."""
    i, new = Install(tmp_path), version(base, tmp_path / "new", NO_LOGIN)
    for room in ("own", "shop"):
        i.calls(room, ("Bash", {"command": f"gh auth login --note zq{room}", "description": "x"}))
    (moved := tmp_path / "moved").mkdir()
    assert (text := (i.private / "rooms.toml").read_text()).count('privacy = "shared"') == 1
    (moved / "rooms.toml").write_text(text.replace('privacy = "shared"', 'privacy = "owner"'))
    for settings in (moved, None):                                                         # closed as it stands alone; closed in both
        listed = i.run(base, new, settings=settings)["list"].read_text()
        assert "zqown" in listed and "zqshop" not in listed, settings


def test_every_count_of_a_card_is_said_whole_on_as_many_lines_as_it_takes():
    def card(*n: int) -> list[str]:
        ways = ((replay.NOW_GOES, "room"), (replay.NOW_STOPS, "room"), (replay.OTHER_STOP, "room"), (replay.NOW_STOPS, replay.MADE_UP))
        return replay.card({"record": {"calls": 9}, "alike": 1, "why": [], "kinds": [{"way": w, "who": who, "rooms": {"own": m}} for (w, who), m in zip(ways, n) if m]})
    assert card(3, 4, 0, 11) == [f"{words.WORKING} replay: 3 go now, 4 stop now", f"{words.PLAIN} 11 samples differ"]
    assert card(12345, 23456, 34567, 45678) == [f"{words.WORKING} replay: 12,345 go now", f"{words.PLAIN} 23,456 stop now, 34,567 another way", f"{words.PLAIN} 45,678 samples differ"]
    assert card(0, 0, 2) == [f"{words.WORKING} replay: 2 another way"]


def test_a_call_neither_version_could_answer_is_never_one_they_answered_alike(tmp_path):
    record = recorded(tmp_path / "r.jsonl", *(call("own", "Bash", {"command": f"x{n}"}, "/x") for n in range(3)))
    blind = {0: ("BLIND", "", "quarry"), 1: ("ERROR", "", "KeyError in pre_tool")}
    r = replay.compare(record, asked(blind), asked(blind))
    assert (r["alike"], r["unanswered"], r["kinds"]) == (1, 2, [])


def test_i7_a_gate_row_names_the_call_it_is_of(tmp_path):
    i = Install(tmp_path)
    i.calls("own", GH)
    live(i)
    assert i.y.ledger.rows(1, "gates")[0]["tool_use_id"] == i.made[0][4]


class Shipping:
    """A deploy of test_deploy's made-up checkout, its target one commit that changes a file under yerk_ai/, and the wall's stand-in:
    each check passes, and each version asked gives `said`'s answers, or does what `said` is made to do."""

    def __init__(self, tmp_path: Path, calls: int = 3, **conf):
        self.tree, self.ids = td.repo(tmp_path, {"tests/test_x.py": "def test_x():\n    pass\n"})
        self.priv, self.state = td.layer(tmp_path, self.tree, tests=["tests/test_x.py"], **conf)
        (self.priv / "accounts.toml").write_text(f'[accounts]\none = {{ config_dir = "{tmp_path / "claude"}" }}\n')
        (folder := tmp_path / "claude" / "projects" / "p").mkdir(parents=True)
        (led := Ledger(self.state / "ledger.sqlite")).many([("hook_calls", {"t": NOW - 60, "room": "example-room", "session_id": "s1", "event": "PreToolUse"})] * calls)
        led.close()
        (folder / "s1.jsonl").write_text("".join(json.dumps({"type": "assistant", "timestamp": replay.iso(NOW - 60) + "Z", "cwd": "/x", "message": {"content": [
            {"type": "tool_use", "id": f"u{n}", "name": "Bash", "input": {"command": f"zqword {n}"}}]}}) + "\n" for n in range(calls)))
        who = ("-c", "user.email=nobody", "-c", "user.name=t", "-c", "commit.gpgsign=false")
        td.git(self.tree, "reset", "-q", "--hard", self.ids[2])
        (self.tree / "yerk_ai" / "gates.py").write_text("EXTERNAL = {}\n")
        td.git(self.tree, "add", "-A")
        td.git(self.tree, *who, "commit", "-qm", "the code")
        self.target = td.where(self.tree)[1]
        td.git(self.tree, "reset", "-q", "--hard", self.ids[0])
        self.asked: list[tuple[str, tuple[str, str], bool]] = []
        self.said = lambda side, argv, k: subprocess.CompletedProcess(argv, 0, NOTHING_SAID, "")

    def wall(self, argv, **k):
        if "ask" not in argv:
            return subprocess.CompletedProcess(argv, 0, '{"of": 1, "hit": 1, "meaning": [], "missed": [], "none": ""}\n', "")
        side = "old" if argv[argv.index("--tree") + 1].endswith("-old") else "new"
        self.asked.append((side, td.where(self.tree), (Path(argv[argv.index("--tree") + 1]) / "yerk_ai" / "gates.py").is_file()))
        return self.said(side, argv, k)

    def go(self, capsys, ref: str = "") -> tuple[int, list[str], tuple]:
        """(the exit, the card's lines after the checks' own and before the restart's, the deploy's row); the checkout put back after."""
        f = td.Fake(self.tree)
        code = deploy.run(self.priv, self.state, ref or self.target, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=td.nap, wall=self.wall)
        out = capsys.readouterr()
        lines, row = out.out.splitlines(), td.rows(self.state)[-1]
        td.git(self.tree, "reset", "-q", "--hard", self.ids[0])
        assert lines[1:3] == [f"{words.DONE} {words.TESTS_PASSED}", f"{words.DONE} recall: 1 of 1 hit"] and "zqword" not in out.out + out.err
        assert all(words.width(x) <= words.PHONE for x in lines) and not list((self.state / "replay").glob("run-*"))
        assert not list((self.state / "deploy-check").glob(f"{os.getpid()}*"))
        return code, lines[3:lines.index(f"{words.DONE} yerkd up")], (*row[:2], row[3], row[4])


def test_t10_a_deploy_goes_on_with_its_line_whatever_its_replay_ends_in(tmp_path, capsys):
    s, held = Shipping(tmp_path), {"gate": "approval", "decision": "hold", "rule": "login", "say": "", "line": "", "runs": ""}
    proven = ("deploy", s.ids[0], "proven", 0)
    last = {**LAST, "asked": 3}

    def differ(side, argv, k):
        rows = [{"n": 0, **held}] if side == "old" else [{"n": 1, **held}, {"n": 2, **held, "decision": "deny"}]
        return subprocess.CompletedProcess(argv, 0, "".join(json.dumps(x) + "\n" for x in (*rows, last)), "")
    assert s.go(capsys) == (0, [f"{words.DONE} replay: 3 calls, all the same"], proven)
    assert sorted(x[0] for x in s.asked) == ["new", "old"] and {x[1] for x in s.asked} == {("main", s.ids[0])}     # before the checkout moved
    assert dict((x[0], x[2]) for x in s.asked) == {"new": True, "old": False}              # each its own files
    s.said = differ
    assert s.go(capsys) == (0, [f"{words.WORKING} replay: 1 go now, 2 stop now"], proven)

    def broken(side, argv, k):
        raise RuntimeError("zqword")
    broke = f"{words.WORKING} {words.REPLAYED_BROKE}"
    s.said = broken
    assert s.go(capsys) == (0, [broke, f"{words.PLAIN} RuntimeError in broken"], proven)

    def walled(side, argv, k):
        raise workers.NoWall("systemd-run exited 1")
    s.said = walled
    assert s.go(capsys) == (0, [broke, f"{words.PLAIN} NoWall in walled"], proven)
    s.said = lambda side, argv, k: subprocess.CompletedProcess(argv, 1, "", "CannotRun: yerkd.toml of the settings given is not there\n")
    code, lines, row = s.go(capsys)
    assert (code, lines[0], row) == (0, broke, proven) and lines[1].startswith(f"{words.PLAIN} the ")

    def late(side, argv, k):
        (r := workers.Ran(argv, 143, "", "")).limit = int(k["timeout"])                     # systemd ended it at the time it was given
        assert 0 < k["timeout"] <= replay.LIMIT == 900
        return r
    s.said = late
    assert s.go(capsys) == (0, [f"{words.NOT_DONE} not replayed: 15 min ran out", f"{words.PLAIN} 0 of 3 calls asked", WENT_ON], proven)
    shutil.rmtree(tmp_path / "claude")                                                     # the transcripts gone
    s.asked.clear()
    assert s.go(capsys) == (0, [f"{words.NOTHING} {words.REPLAYED_NONE}"], proven) and s.asked == []
    assert s.go(capsys, s.ids[1]) == (0, [], proven) and s.asked == []                     # a diff with nothing under yerk_ai/


def test_t10_a_target_whose_checks_failed_is_replayed_by_no_one(tmp_path, capsys):
    s = Shipping(tmp_path)

    def red(argv, **k):
        s.asked += [argv] if "ask" in argv else []
        return subprocess.CompletedProcess(argv, 1, "FAILED tests/test_x.py::test_x\n", "")
    f = td.Fake(s.tree)
    assert deploy.run(s.priv, s.state, s.target, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=td.nap, wall=red) != 0
    assert s.asked == [] and "replay" not in capsys.readouterr().out


def test_t10_replay_false_runs_none_and_the_limit_is_the_whole_replays(tmp_path, capsys):
    s = Shipping(tmp_path, replay=False)
    assert s.go(capsys) == (0, [], ("deploy", s.ids[0], "proven", 0)) and s.asked == []
    ticks = iter([0.0, 1.0, 2.0, 1000.0])                                                  # the record read in time, the asking past it

    def said(**k):
        with deploy.copied(s.tree, s.target, s.state) as copy:
            return replay.said(s.priv, s.state, {}, s.tree, s.ids[0], s.target, copy, s.wall, **k)
    assert said(clock=lambda: next(ticks, 1000.0)) == [f"{words.NOT_DONE} not replayed: 15 min ran out", f"{words.PLAIN} 0 of 3 calls asked", WENT_ON]
    assert said() == [f"{words.DONE} replay: 3 calls, all the same"]


WENT_ON = f"{words.PLAIN} the deploy went on without it"


class Timed:
    """A deploy's replay over 1,234 calls on a made-up clock: each version, once both were asked, takes `takes[side]` seconds, and one stopped at the time it
    was given has said how far it came (`far[side]`), as an asker does."""

    def __init__(self, tmp_path: Path, **takes: float):
        self.s, self.now, self.takes, self.far, self.both = Shipping(tmp_path, calls=1234), 0.0, takes, {"old": 750, "new": 500}, threading.Barrier(2)
        self.s.said = self.one

    def one(self, side, argv, k):
        self.both.wait(20)
        took = self.takes[side]
        self.now = max(self.now, min(took, k["timeout"]))
        if took <= k["timeout"]:
            return subprocess.CompletedProcess(argv, 0, json.dumps({**LAST, "asked": 1234}) + "\n", "")
        (r := workers.Ran(argv, 143, "".join(f'{{"at": {n}}}\n' for n in range(250, self.far[side] + 1, 250)), "")).limit = int(k["timeout"])
        return r

    def said(self) -> tuple[list[str], dict]:
        kept: dict = {}
        with deploy.copied(self.s.tree, self.s.target, self.s.state) as copy:
            lines = replay.said(self.s.priv, self.s.state, {}, self.s.tree, self.s.ids[0], self.s.target, copy, self.s.wall, clock=lambda: self.now, kept=kept)
        return lines, kept


@pytest.mark.parametrize("takes, lines, took", [
    ({"old": 361.0, "new": 340.0}, [f"{words.DONE} replay: 1,234 calls, all the same"], 361),
    ({"old": 899.0, "new": 12.0}, [f"{words.DONE} replay: 1,234 calls, all the same"], 899),
    ({"old": 2000.0, "new": 340.0}, [f"{words.NOT_DONE} not replayed: 15 min ran out", f"{words.PLAIN} 750 of 1,234 calls asked", WENT_ON], 900),
    ({"old": 340.0, "new": 2000.0}, [f"{words.NOT_DONE} not replayed: 15 min ran out", f"{words.PLAIN} 500 of 1,234 calls asked", WENT_ON], 900),
    ({"old": 2000.0, "new": 2000.0}, [f"{words.NOT_DONE} not replayed: 15 min ran out", f"{words.PLAIN} 500 of 1,234 calls asked", WENT_ON], 900)],
    ids=["six-minutes", "just-in-time", "late-in-the-first", "late-in-the-second", "late-in-both"])
def test_a_replay_has_fifteen_minutes_and_one_that_ran_out_says_it_was_not_done_and_how_far_it_came(tmp_path, takes, lines, took):
    """Both versions asked side by side: six minutes of one is a replay done. One that ran out is no work in progress: not replayed, how many calls both
    versions were asked of how many, and that the deploy went on. How long it took is kept each time."""
    assert Timed(tmp_path, **takes).said() == (lines, {"note": f"replay took {took} s of 900"})
    assert all(words.width(x) <= words.PHONE for x in lines)


def test_a_record_not_read_in_time_and_a_replay_that_broke_say_so(tmp_path):
    t, ticks = Timed(tmp_path, old=1.0, new=1.0), iter([0.0, 0.0])
    with deploy.copied(t.s.tree, t.s.target, t.s.state) as copy:
        def said(**k):
            return replay.said(t.s.priv, t.s.state, {}, t.s.tree, t.s.ids[0], t.s.target, copy, t.s.wall, **k)
        assert said(clock=lambda: next(ticks, 901.0)) == [f"{words.NOT_DONE} not replayed: 15 min ran out", f"{words.PLAIN} no call asked, the record not read yet",
                                                          WENT_ON]
        t.takes, kept = {}, {}                                                             # each version's asking ends in a fault
        assert said(kept=kept) == [f"{words.WORKING} replay: could not run", f"{words.PLAIN} KeyError in one"] and kept["note"].startswith("replay took ")


def test_a_deploy_whose_replay_ran_out_is_proven_with_its_time_on_its_row_and_a_failed_ones_row_keeps_its_own_reason(tmp_path, capsys):
    """It never stops one. A row that is no proven one's says why in its note, which the needs pipeline reads: the replay's time is in the deploy's log alone."""
    t = Timed(tmp_path, old=2000.0, new=2000.0)
    code, lines, _ = t.s.go(capsys)
    row = Ledger(t.s.state / "ledger.sqlite").rows(1, "deploys")[0]
    assert (code, lines[0], row["outcome"]) == (0, f"{words.NOT_DONE} not replayed: 15 min ran out", "proven")
    assert re.fullmatch(r"replay took [0-9]+ s of 900", row["note"])
    f = td.Fake(t.s.tree)
    f.connected = lambda commit: commit != t.s.target
    assert deploy.run(t.s.priv, t.s.state, t.s.target, sd=f, ask=f.ask, post=lambda p: {"ok": True}, sleep=td.nap, wall=t.s.wall) == 1
    rows = Ledger(t.s.state / "ledger.sqlite").rows(2, "deploys")
    assert {r["outcome"]: r["note"] for r in rows if r["kind"] == "deploy"} == {"proof failed": None} and "replay took " in capsys.readouterr().err


def test_an_asker_says_how_far_it_is_while_it_asks_and_an_older_version_reads_past_it(tmp_path, base):
    """A real asker whose record has not ended: after two hundred and fifty calls its line is out, so a stop at the limit leaves it to count by. With the
    record's end its answers are the same with that line as without, read by code that knows nothing of it."""
    i, record = Install(tmp_path), tmp_path / "r.jsonl"
    text = recorded(record, *[call("own", "Bash", {"command": "ls", "description": "x"}, "/x")] * 250, call("own", *GH, "/x")).read_text()
    record.unlink()
    os.mkfifo(record)
    with subprocess.Popen(asker(i, base, record), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=tmp_path) as p:
        given_up = threading.Timer(60, p.kill)                                             # only when the line never comes
        given_up.start()
        with open(record, "w") as f:
            f.write(text)
            f.flush()
            assert p.stdout.readline() == '{"at": 250}\n'                                 # it is still asking: the record is open
        out = '{"at": 250}\n' + p.stdout.read()
        given_up.cancel()
    was = replay.answered(out)
    assert was == replay.answered(out.replace('{"at": 250}\n', "")) and list(was.calls) == [250] and was.says["asked"] == 251
    assert [replay.reached(x) for x in (out, out.encode(), '{"at": 250}\n{"at": 500}\n{"at": 7', "", None)] == [250, 250, 500, 0, 0]


def test_a_room_in_one_rooms_toml_alone_is_asked_of_neither_and_said(tmp_path, base):
    i = ten(tmp_path)
    (moved := tmp_path / "moved").mkdir()
    (moved / "rooms.toml").write_text(rooms_text().partition("[rooms.shop]")[0])          # shop and mach gone from it
    r = i.run(base, base, same=True, settings=moved)
    out = replay.report(r, "old", "new")
    assert r["apart"] == {"shop": 3} and r["alike"] == 7 and "  not asked: 3 of shop, a room not in both rooms.toml" in out
    assert out[1] == "the new version reads settings that are not the install's own"


def test_a_file_the_wall_hides_is_a_reason_and_one_the_box_has_not_either_is_none_unless_the_new_version_alone_looks():
    rec = {"rooms": {"own": {"room": 19, "workers": 0, "asked": 19}, "shop": {"room": 18, "workers": 0, "asked": 20}, "fam": {"room": 17, "workers": 0, "asked": 20}}}
    old, new = asked(missing={"/a": 2, "/b": 1}), asked(missing={"/a": 2, "/b": 1, "/c": 1})
    two = {"the running version": old, "the new version": new}
    assert replay.trusted(two, rec, None, there=lambda p: p == "/a") == [
        "the running version looks for /a, which this replay could not see", "the new version looks for /a, which this replay could not see",
        "the new version looks for /c, which is not there", "fam: 17 of the 20 calls its gate was asked about are on record"]
    assert replay.trusted({**two, "the new code on today's settings": new}, rec, None, ["fam"], there=lambda p: False) == ["the new version looks for /c, which is not there"]


# the second asking (replay.again): what the wall hid of the folders a line names
HIDING = """import builtins, io, os, runpy, sys
hid, sys.argv = sys.argv[1], sys.argv[2:]

def walled(fn):
    def look(path, *a, **k):
        if isinstance(path, (str, os.PathLike)) and f"{os.path.normpath(os.fspath(path))}/".startswith(f"{hid}/"):
            raise FileNotFoundError(2, "No such file or directory", os.fspath(path))
        return fn(path, *a, **k)
    return look
for name in ("stat", "lstat", "listdir", "scandir"):
    setattr(os, name, walled(getattr(os, name)))
io.open = builtins.open = walled(io.open)
runpy.run_path(sys.argv[0], run_name="__main__")
"""


WALLED: dict[tuple[str, ...], Future] = {}


def wall(hid: Path, handed: list | None = None):
    """A stand-in for the wall that does hide: the asker as a child to which nothing at or under `hid` is there, asked once for the same version, settings,
    calls and facts. `handed`: what each asking was given of the box, and every file in the run's folder then."""
    def go(argv, **k):
        tree, settings, record, facts = (Path(argv[argv.index(x) + 1]) for x in ("--tree", "--settings", "--record", "--facts"))
        there = json.loads(facts.read_text()).get("there")
        if handed is not None:
            handed.append((tree.name, there, {str(p.relative_to(k["cwd"])): (stat.S_IMODE(p.stat().st_mode), p.read_text()) for p in Path(k["cwd"]).rglob("*.json*")}))
        got = WALLED.setdefault((str(tree), str(hid), record.read_text(), json.dumps(there), *((settings / f).read_text() for f in replay.SETTINGS)), mine := Future())
        if got is mine:
            mine.set_result(ASKERS.run([argv[0], "-B", "-c", HIDING, str(hid), *argv[2:]], k["cwd"]))
        return got.result()
    return go


SECRET = "a made-up line no replay may hand on"
NO_LOOK = ("gates.py", "for a in at) if os.path.lexists(h)] for i in words}", "for a in at) if False] for i in words}")     # a source folder's own files unread


def hiding(tmp_path: Path, *more: tuple) -> tuple[Install, Path]:
    """An install whose room copied three folders the wall hides into the private folder: one holds a start-up file, one does not, and one a link to it."""
    i, hid = Install(tmp_path), tmp_path / "hid"
    for d in ("made", "away", "door"):
        (hid / d).mkdir(parents=True)
        (hid / d / "notes.md").write_text(SECRET)
    (hid / "made" / "rooms.toml").write_text(SECRET)
    (hid / "door" / "accounts.toml").symlink_to(hid / "made")
    i.calls("own", *(more or [("Bash", {"command": f"cp -r {hid / d}/. {i.private}/", "description": "x"}) for d in ("away", "made", "door")]), ("Bash", {"command": "ls", "description": "x"}))
    return i, hid


def test_what_the_wall_hid_of_a_folder_a_line_names_is_asked_of_the_box_and_is_no_reason_not_to_believe(tmp_path, base):
    """The gate looks whether a folder a line copies holds one of the files it guards. Behind the wall it is never there, so every ship whose week had such a
    folder ended in "not to be believed", and a line the gate refuses read as one that goes."""
    (i, hid), handed = hiding(tmp_path), []
    blind = version(base, tmp_path / "blind", NO_LOOK)
    same = i.run(base, base, go=wall(hid, handed))
    assert same["why"] == [] and same["alike"] == 4 and same["kinds"] == [] and same["again"] == {"calls": 2, "paths": 2}
    out = replay.report(same, "old", "new")
    assert "asked once more, told what this box has where the wall hides it: 2 calls, 2 paths" in out and any(x.startswith("the same: each of the 4 calls") for x in out)
    assert replay.card(same) == [words.line(f"{words.DONE} {words.REPLAYED_SAME.format(n='4')}")]
    # each version was told the same, once it had missed them, and of kinds alone
    file, folder, link = stat.S_IFREG, stat.S_IFDIR, stat.S_IFLNK
    told = {f"{hid}/door/./accounts.toml": [link, folder], f"{hid}/made/./rooms.toml": [file, file]}
    assert [(tree, there) for tree, there, _ in handed] == [("base", None)] * 2 + [("base", told)] * 2
    assert not [f for *_, files in handed for f, (mode, text) in files.items() if mode != 0o600 or SECRET in text]
    # two versions that differ on those folders alone, only one of them looking: told as with no wall, and believed
    r = i.run(blind, base, go=wall(hid))
    assert kinds(r) == [(replay.NOW_STOPS, "room", "Bash", "go", "restart deny", "the code", {"own": 2})] and r["alike"] == 2 and r["why"] == []


def test_a_link_that_leads_nowhere_is_there_for_the_replay_as_it_is_for_the_gate(tmp_path, base):
    """The gate looks for a guarded name with lexists, which finds such a link: a copy of its folder writes it, and is refused."""
    (i, hid), handed, said = hiding(tmp_path, ("Bash", {"command": "true", "description": "x"})), [], []
    (hid / "dead").mkdir()
    (link := hid / "dead" / "yerkd.toml").symlink_to(hid / "nowhere")
    i.calls("own", ("Bash", {"command": f"cp -r {hid / 'dead'}/. {i.private}/", "description": "x"}))
    r = i.run(base, base, go=lambda argv, **k: said.append(wall(hid, handed)(argv, **k)) or said[-1])
    assert r["why"] == r["kinds"] == [] and r["again"] == {"calls": 1, "paths": 1}
    assert [replay.key(replay.answered(p.stdout).calls[0]) for p in said[-2:]] == [("restart", "deny", "")] * 2           # what each answered, told of it
    assert [there for _, there, _ in handed if there] == [{f"{link.parent}/./{link.name}": [stat.S_IFLNK, 0]}] * 2 and replay.kinds(str(link)) == [stat.S_IFLNK, 0]


def test_the_new_code_on_todays_settings_is_asked_again_on_those_and_says_what_a_difference_comes_of(tmp_path, base):
    """Code and settings both moved: a third version tells the two apart, the new code on the settings as they are. Its second asking is on those too, else
    a call the new settings alone would hold reads as the new code's doing."""
    i, hid = hiding(tmp_path, ("Bash", {"command": f"cp -r {tmp_path / 'hid' / 'made'}/. /nowhere/else/", "description": "x"}))
    (moved := tmp_path / "moved").mkdir()
    today = (i.private / "yerkd.toml").read_text() if (i.private / "yerkd.toml").is_file() else ""
    (moved / "yerkd.toml").write_text(today + '\n[gates.external.quarry]\ntool = "^Bash$"\ncommand = "^cp"\nwhat = "a dig"\n')
    r = i.run(base, base, settings=moved, go=wall(hid))
    assert [k for k in kinds(r) if k[1] == "room"] == [(replay.NOW_STOPS, "room", "Bash", "go", "approval hold quarry", "the settings", {"own": 1})]
    assert r["again"] == {"calls": 1, "paths": 1} and r["why"] == [] and "the new code on today's settings" in r["says"]


def test_with_no_time_left_to_ask_again_the_first_answers_stand_and_what_they_lacked_is_a_reason(tmp_path, base):
    """A deploy gives its replay five minutes in all, and the first asking of a busy week takes nearly that."""
    i, hid = hiding(tmp_path)

    def go(argv, **k):
        if argv[argv.index("--record") + 1].endswith("again.jsonl"):
            raise subprocess.TimeoutExpired(argv, 1)
        return wall(hid)(argv, **k)
    r = i.run(base, base, go=go)
    assert r["alike"] == 4 and r["again"] == {"calls": 0, "paths": 0} and sorted(r["why"]) == sorted(
        f"the {v} version looks for {hid}/{p}, which this replay could not see" for v in ("running", "new") for p in ("made/./rooms.toml", "door/./accounts.toml"))


def test_a_path_not_on_the_box_is_answered_not_there_and_no_reason_though_the_new_version_alone_looks_for_it(tmp_path, base):
    i, hid = hiding(tmp_path)
    (hid / "made" / "rooms.toml").unlink()
    (hid / "door" / "accounts.toml").unlink()
    r = i.run(version(base, tmp_path / "blind", NO_LOOK), base, go=wall(hid))
    was, now = (r["says"][x] for x in ("the running version", "the new version"))
    assert f"{hid}/away/./rooms.toml" in now["asks"] and not was["asks"]
    assert r["why"] == [] and r["alike"] == 4 and r["again"] == {"calls": 0, "paths": 0} and not any(x.startswith("asked once more") for x in replay.report(r, "old", "new"))


def test_what_could_not_be_asked_stays_a_reason_a_path_of_another_name_and_what_a_path_holds(tmp_path, base):
    """One version that looks in five ways, each at its own call: at a guarded file and a guarded link by their kinds, which the box can say; at a guarded
    file's words, a guarded folder's list, a guarded file's size, and at a file of no guarded name, which stay unanswered."""
    i, hid = hiding(tmp_path, *(("Bash", {"command": f"echo {x}", "description": "x"}) for x in ("kind", "words", "list", "size", "other")))
    p, q, door = (str(hid / x) for x in ("made/rooms.toml", "made/notes.md", "door/accounts.toml"))
    kind = "''.join(k for k, t in (('f', Path.is_file), ('d', Path.is_dir), ('l', Path.is_symlink)) if t(Path({!r})))"
    looks = (f"{{'echo kind': lambda: {{'f dl': 1}}[{kind.format(p)} + ' ' + {kind.format(door)}], 'echo words': lambda: os.path.lexists({p!r}) and open({p!r}).read(), "
             f"'echo list': lambda: os.path.isdir({door!r}) and os.listdir({door!r}), 'echo size': lambda: os.stat({p!r}).st_size, "
             f"'echo other': lambda: (os.path.lexists({q!r}), Path({q!r}).is_file())}}.get(str(ti.get('command')), int)()")
    r = i.run(base, version(base, tmp_path / "looks", ("daemon.py", READS, READS.replace("{})\n", "{})\n        " + looks + "\n"))), go=wall(hid))
    assert sorted(r["why"]) == sorted([f"the new version looks for {x}, which this replay could not see" for x in (p, door, q)] + [
        "the new version is blind on the st_size of a path the wall hides: 1 calls", "the new version raised FileNotFoundError in <lambda>: 2 calls"])
    assert (r["alike"], r["unanswered"]) == (3, 3) and not [k for k in r["kinds"] if k["who"] != replay.MADE_UP] and r["again"] == {"calls": 4, "paths": 2}


def test_the_second_asking_asks_the_calls_that_looked_alone_puts_each_answer_in_its_place_and_ends(tmp_path):
    asks = lambda p, *ns, **says: {"missing": {p: len(ns)}, "where": {p: [*ns]}, "asks": [p], **says}  # noqa: E731
    stop, blind = ("restart", "deny", ""), ("BLIND", "", "quarry")
    got = {"old": asked({3: HOLD, 5: HOLD}, **asks("/a/rooms.toml", 3, 7)), "new": asked({5: HOLD, 7: blind}, **asks("/a/rooms.toml", 7, blind={"quarry": 1}))}
    told = []

    def ask(lines, there):
        told.append((lines, dict(there)))
        if len(told) == 1:                                             # told of the first, both look for another at the call of line 7, the second of these
            return {"old": asked({0: stop}, **asks("/a/worker.json", 1)), "new": asked({0: stop, 1: stop}, **asks("/a/worker.json", 1))}
        return {"old": asked(), "new": asked({0: HOLD}, missing={"/a/words": 1}, where={"/a/words": [0]}, asks=[])}
    now, n = replay.again(got, ask, lambda p: [1, 1] if p.startswith("/a/") else None)
    assert told == [([3, 7], {"/a/rooms.toml": [1, 1]}), ([7], {"/a/rooms.toml": [1, 1], "/a/worker.json": [1, 1]})] and n == {"calls": 2, "paths": 2}
    assert {who: {k: replay.key(a) for k, a in v.calls.items()} for who, v in now.items()} == {"old": {3: stop, 5: HOLD}, "new": {3: stop, 5: HOLD, 7: HOLD}}
    assert now["old"].says["missing"] == {} and now["new"].says["missing"] == {"/a/words": 1} and now["new"].says["blind"] == {}      # answered now
    told.clear()                                                       # one that looks for one path more each time it is told is asked ROUNDS times
    more = lambda lines, there: (told.append(1), {w: asked(**asks(f"/a/{len(told)}/mcp.json", 0)) for w in got})[1]  # noqa: E731
    now, _ = replay.again(got, more, lambda p: [1, 1])
    assert len(told) == replay.ROUNDS and list(now["new"].says["missing"]) == [f"/a/{replay.ROUNDS}/mcp.json"]
    before = {"old": asked(missing={"/a": 1}), "new": asked(missing={"/a": 1})}                   # an asker from before this names no path to ask of
    assert replay.again(before, lambda *a: pytest.fail("asked"), lambda p: [1, 1]) == (before, {"calls": 0, "paths": 0})


def test_a_made_up_calls_answer_is_the_one_it_gave_told_what_the_box_has():
    """Each asking asks every made-up call too: the first time it could not see what the wall hides, so the second answer stands."""
    first, second = {("login", "own"): {**replay.PASS, "tool": "Bash"}}, {("login", "own"): {**replay.PASS, "gate": "approval", "decision": "hold", "rule": "login", "tool": "Bash"}}
    got = {"new": asked({0: GO}, missing={"/a/rooms.toml": 1}, where={"/a/rooms.toml": [0]}, asks=["/a/rooms.toml"])._replace(made=first)}
    now, _ = replay.again(got, lambda lines, there: {"new": asked()._replace(made=second)}, lambda p: [1, 1])
    assert now["new"].made == second


def test_a_list_older_than_seven_days_and_a_killed_runs_folder_go_at_the_next_run(tmp_path, base):
    i = Install(tmp_path)
    i.calls("own", ("Bash", {"command": "ls"}))
    (dead := subprocess.Popen(["true"])).wait()
    top = i.state / "replay"
    for p in (top / f"run-{dead.pid}-x", top / f"run-{os.getppid()}-x", top / "run-of-another"):
        p.mkdir(parents=True)
        (p / "calls.jsonl").write_text("x")
    for name, days in (("a" * 12, 8), ("b" * 12, 6)):
        (top / f"{name}.jsonl").write_text("x")
        os.utime(top / f"{name}.jsonl", (NOW - days * 86400,) * 2)
    i.run(base, base, go=lambda argv, **k: subprocess.CompletedProcess(argv, 0, NOTHING_SAID, ""))
    assert sorted(p.name for p in top.iterdir()) == ["b" * 12 + ".jsonl", f"run-{os.getppid()}-x", "run-of-another"]
