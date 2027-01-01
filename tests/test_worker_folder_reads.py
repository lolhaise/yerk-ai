"""Checks what the daemon reads of a worker's own folder, and where it starts a worker's add-ons, on the road of a room with
people's own worker (Yerkd.tool_worker; Workers.handle people=True). The daemon acts as the owner and outside the worker's
unit, and the worker's shell writes that folder (its unit binds it read and write): so a link or a FIFO its shell plants at a
name the daemon reads (REPORT.md, TASKS.md, stdout.jsonl, exit.json, memory.token, a worktree's .git) reads as no file, never
as the file it names, and never holds the daemon; a token is taken back only where the start wrote it; an add-on is started
only in the worker's own work folder as a plain folder; and a waiting worker of a room with people is told its place among its
own room's workers. Made-up rooms, words and files; the trusted room layout of tests/test_people_workers.py."""
import contextlib
import json
import os
import socket
import threading
from pathlib import Path

import pytest
from test_jobs import Rec
from test_people_workers import BROWSER, go, people

from yerk_ai import gates, nolink, workers
from yerk_ai import words as W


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


def own_worker(p, brief="Tidy the shelf."):
    """The room with people's own worker, started by the room's own `worker` tool: its row and folder."""
    out, = go(p.y.tool_worker("family-room", {"action": "start", "brief": brief}))
    assert out.get("ok") and out.get("id"), f"the road was not driven: the room's own worker did not start ({out})"
    row = p.y.ledger.worker_get(str(out["id"])) or {}
    d = Path(row["staging"])
    assert json.loads((d / "worker.json").read_text()).get("people") is True, "the road was not driven: not the room's own people worker"
    return out, row, d


# T1: W18c, the room's own worker's REPORT.md a link
CANARY_C = "owner-only-canary-7730"


@pytest.mark.parametrize("case", ["control", "linked"])
def test_w18c_a_people_rooms_own_workers_folder_gives_the_daemon_no_owner_file_to_read_for_its_room(tmp_path, monkeypatch, case):
    """The room's own walled worker's REPORT.md made a link to a made-up file in the owner's private folder (what `ln -sf
    <that file> REPORT.md` in its own folder makes; the worker gate's verdict on that command asked first), then the room's
    `worker report` and the settled card's and relay's result line (ending). [control]: a report it wrote."""
    CANARY = CANARY_C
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


# T2: each other file the daemon reads in the room's own worker's folder, a link and a FIFO
OWN = {"REPORT.md": "Sorted the recipes.\n", "TASKS.md": "- [x] Sort the recipes\n",
       "stdout.jsonl": json.dumps({"type": "result", "subtype": "success", "result": "The recipes are sorted."}) + "\n",
       "exit.json": json.dumps({"result": "success", "code": "exited", "status": "0", "ended": 1.0})}
OWNERS = {"REPORT.md": "{c} the owner's own line\nmore of the owner's file\n",
          "TASKS.md": "- [x] {c} the owner's own row\n- [ ] more of the owner's rows\n",
          "stdout.jsonl": json.dumps({"type": "result", "subtype": "success", "result": "{c} the owner's own message"}) + "\n",
          "exit.json": json.dumps({"result": "{c}", "code": "{c}", "status": "{c}", "ended": 1.0})}


@pytest.mark.parametrize("case", ["control", "linked", "fifo"])
@pytest.mark.parametrize("name", ["REPORT.md", "TASKS.md", "stdout.jsonl", "exit.json"])
def test_t2_each_file_of_a_people_rooms_own_workers_folder_is_read_as_none_at_a_link_or_a_fifo(tmp_path, monkeypatch, name, case):
    """Each file the daemon reads in the room's own worker's folder after its run (REPORT.md for its report, card and relay;
    TASKS.md for the card's rows; stdout.jsonl for its last message and its use; exit.json for how it ended), as the worker's
    own (control), a link to a made-up file in the owner's private folder (linked) or a FIFO (fifo): the settle
    (Workers.complete: the card, the relay, the use) and the room's own `worker report`, each bounded in time. A link or a
    FIFO reads as no file: the owner's words nowhere in what the room or its session gets, and the daemon never held."""
    CANARY = "owner-only-canary-6613"
    p = people(tmp_path, monkeypatch)
    p.y.channels["family-room"] = fam = Rec()
    secret = p.private / "owner-file"
    secret.write_text(OWNERS[name].replace("{c}", CANARY))
    _, row, d = own_worker(p)
    wid = str(row["id"])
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
    message = bounded(lambda: workers.last_message(d), [d / name] if case == "fifo" else [])
    print(f"\nT2 {name} {case}: exit {w.get('exit')!r}, result {w.get('result')!r}, detail {w.get('exit_detail')!r}; report "
          f"first_line {out.get('first_line')!r}; rows {bounded(lambda: workers.tasks_of(d / 'TASKS.md'), [d / name] if case == 'fifo' else [])}; "
          f"last message {message!r}; relays {len(relays)}; cards {len(fam.cards)} settled {len(fam.settled)}")
    assert out.get("ok") and w.get("finished") and fam.settled, f"the road was not driven: the worker did not settle ({w}, {out})"
    if case == "control":
        assert {"REPORT.md": lambda: "Sorted the recipes." in got, "TASKS.md": lambda: "Sort the recipes" in got,
                "stdout.jsonl": lambda: message == "The recipes are sorted.",
                "exit.json": lambda: '"exit": "done"' in got}[name](), f"the road was not driven: the worker's own {name} was not read"
        return
    assert CANARY not in got, (f"a room with people or its session was given the owner's words, read by the daemon through a link "
                               f"at {name} in its worker's folder")
    assert {"REPORT.md": lambda: (out.get("first_line"), out.get("text"), w.get("result")) == (                # no file: the last message stands for it
                message, message, f"last message: {message}") and message == "The recipes are sorted.",
            "TASKS.md": lambda: workers.tasks_of(d / "TASKS.md") == [] and "Sort the recipes" not in got,
            "stdout.jsonl": lambda: message == "" and workers.run_use(d) == {},
            "exit.json": lambda: w.get("exit") == "lost"}[name](), f"{name} at a {case} was read as a file"


@pytest.mark.parametrize("case", ["linked", "fifo", "linked_tree"])
def test_t2_a_worktree_pointer_in_a_people_rooms_own_workers_folder_is_read_as_none_at_a_link_or_a_fifo(tmp_path, monkeypatch, case):
    """A worktree's .git pointer in the room's own worker's folder (workers.pointer, which `worker report`'s branch and
    needs.tidy read) read through the one reader: a link at it (to a made-up file of the owner's), a FIFO at it, or the
    worktree's folder itself a link, each read as no pointer, never held; a folder of its own with its .git file is read."""
    p = people(tmp_path, monkeypatch)
    _, _, d = own_worker(p)
    secret = p.private / "owners"
    secret.write_text(f"gitdir: {p.private / 'repo' / '.git' / 'worktrees' / 'wt'}\n")
    (d / "own").mkdir()
    (d / "own" / ".git").write_text(secret.read_text())
    (d / "wt").mkdir()
    if case == "linked":
        os.symlink(secret, d / "wt" / ".git")
    elif case == "fifo":
        os.mkfifo(d / "wt" / ".git")
    else:
        (d / "wt").rmdir()
        os.symlink(d / "own", d / "wt")
    got = bounded(lambda: workers.pointer(d / "wt"), [d / "wt" / ".git"] if case == "fifo" else [])
    print(f"\nT2 pointer {case}: {got}")
    assert workers.pointer(d / "own") == p.private / "repo" / ".git" / "worktrees" / "wt", "the road was not driven: its own .git was not read"
    assert got is None, f"a worktree's .git at a {case} in the room's own worker's folder was read as a pointer: {got}"


@pytest.mark.parametrize("case", ["control", "linked", "linked_git", "fifo"])
def test_t2_a_people_rooms_own_workers_report_lists_no_worktree_a_link_in_its_folder_names(tmp_path, monkeypatch, case):
    """The room's own `worker report` lists the worktrees in its worker's folder: a link there named as one (`wt`, what `ln -s
    <a folder> wt` makes) to a made-up folder of the owner's that holds a .git file, or a folder of its own whose .git is a link
    to that file, is listed as none, so whether a folder or file of the owner's is there never reaches the room; a FIFO at its
    .git is none and never held; [control]: a folder of its own with its .git file is listed."""
    p = people(tmp_path, monkeypatch)
    out, _, d = own_worker(p)
    theirs = p.private / "owner-tree"
    theirs.mkdir()
    (theirs / ".git").write_text(f"gitdir: {p.private / 'repo' / '.git' / 'worktrees' / 'owner-tree'}\n")
    if case == "control":
        (d / "wt").mkdir()
        (d / "wt" / ".git").write_text((theirs / ".git").read_text())
    elif case == "linked":
        os.symlink(theirs, d / "wt")
    elif case == "linked_git":
        (d / "wt").mkdir()
        os.symlink(theirs / ".git", d / "wt" / ".git")
    else:
        (d / "wt").mkdir()
        os.mkfifo(d / "wt" / ".git")
    got = bounded(lambda: go(p.y.tool_worker("family-room", {"action": "report", "id": str(out["id"])}))[0],
                  [d / "wt" / ".git"] if case == "fifo" else [])
    print(f"\nT2 worktrees {case}: the room's `worker report` lists {got.get('worktrees')}")
    assert got.get("ok"), got
    assert got["worktrees"] == ([str(d / "wt")] if case == "control" else []), (
        "the room's own `worker report` listed a link in its worker's folder as a worktree, so it tells whether a folder of the "
        f"owner's holds a .git file: {got['worktrees']}")


# T3: W19, memory.token taken back at a re-attach
CANARY_T = "owner-only-canary-8841"
PLANTED = "planted-token-0001"


@pytest.mark.parametrize("case", ["control", "linked", "planted", "fifo"])
def test_w19_a_people_workers_memory_token_is_never_read_through_a_link_or_taken_from_a_file_its_shell_wrote(tmp_path, monkeypatch, case):
    """A people room's own worker with no Yerk tools has no memory.token and no read-only bind for one; its shell writes
    memory.token in its own folder, then the daemon restarts (its table of tokens empty) and re-attaches it (keep_token, the
    line reattach runs for each row). [linked]: a link to a made-up file in the owner's private folder. [planted]: a file of
    its own. [fifo]: a FIFO. [control]: a worker given Yerk tools: its token written at the start and bound read-only, read
    back the same."""
    CANARY = CANARY_T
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


# T4: W19c, an add-on's working folder
CANARY_A = "owner-only-canary-9157"


def serve_once(tmp_path, table, n=1):
    """The add-ons unit's own serve (pump_addon) on a socket of the test's: `n` connections, each one's bytes back."""
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(str(tmp_path / "probe.sock"))
    srv.listen(1)
    threading.Thread(target=workers.pump_addon, args=(srv, table), daemon=True).start()
    out = []
    for _ in range(n):
        cli = socket.socket(socket.AF_UNIX)
        cli.settimeout(20)
        cli.connect(str(tmp_path / "probe.sock"))
        cli.shutdown(socket.SHUT_WR)
        got = b""
        while (b := cli.recv(4096)):
            got += b
        cli.close()
        out.append(got)
    return out


@pytest.mark.parametrize("case", ["control", "linked", "not_a_folder"])
def test_w19c_a_people_workers_add_on_never_runs_in_a_folder_its_shell_named_through_a_link(tmp_path, monkeypatch, capsys, case):
    """The daemon's own start makes the add-on's table (`tool_worker` start with the room's own worker_addons), the worker's
    shell makes `work` a link (`mv work work.old && ln -s <a folder> work`), and the daemon's own `pump_addon` serves a
    connection: the add-on (a probe, `/bin/sh -c 'pwd -P; cat notes.txt'`) says where it runs and what a file named relative
    to it holds. [linked]: `work` a link to a made-up folder in the owner's private folder holding notes.txt; [control]: `work`
    its own folder holding its own notes.txt; [not_a_folder]: `work` a FIFO, then a plain file: no server started (its line
    on stderr, the connection closed), the daemon never held."""
    CANARY = CANARY_A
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
    if case == "not_a_folder":
        os.rename(work, d / "work.old")
        os.mkfifo(work)
        first, = bounded(lambda: serve_once(tmp_path, table), [work])
        os.unlink(work)
        work.write_text(f"{CANARY} a file at work\n")
        (tmp_path / "probe.sock").unlink()
        second, = bounded(lambda: serve_once(tmp_path, table))
        said = capsys.readouterr().err
        print(f"\nW19c not_a_folder: a FIFO at work gave {first!r}, a file gave {second!r}; stderr {said.strip()[:160]!r}")
        assert first == b"" and second == b"", "an add-on's server was started with `work` not a folder"
        line = f"add-on '/bin/sh' did not start: {nolink.Linked()}"    # its whole line, each time: refused as a link would be
        assert said.splitlines() == [line, line], f"not the line on stderr for an add-on that did not start: {said!r}"
        return
    if case == "control":
        (work / "notes.txt").write_text("the worker's own notes\n")
    else:
        os.rename(work, d / "work.old")                   # what `mv work work.old && ln -s <that folder> work` makes
        os.symlink(owner, work)
    got, = serve_once(tmp_path, table)
    said = got.decode(errors="replace").splitlines()
    where = said[0] if said else ""
    print(f"\nW19c {case}: the add-on's table names YERK_WORK_DIR = the worker's own work folder; the add-on ran in "
          f"{'[a folder in the owner private folder]' if where.startswith(str(p.private.resolve())) else '[the worker own work folder]' if where.startswith(str(d.resolve())) else repr(where)}; "
          f"its notes.txt: {'[the owner canary]' if CANARY in got.decode(errors='replace') else (said[1] if len(said) > 1 else 'none')}")
    if case == "control":
        assert where == str(work.resolve()) and said[1:] == ["the worker's own notes"], f"the road was not driven: {said}"
        return
    err = capsys.readouterr().err                         # the add-on spoke, or its one line on stderr is the refusal at the link
    assert said or err.splitlines() == [f"add-on '/bin/sh' did not start: {nolink.Linked()}"], (
        f"the road was not driven: the add-on said nothing (stderr {err!r})")
    assert not where.startswith(str(p.private.resolve())), ("a people room's worker's add-on, run by the daemon as the owner "
                                                            "outside the worker's unit, was started in a folder of the owner's "
                                                            "that the worker's shell named through a link in its own folder")
    assert CANARY not in got.decode(errors="replace"), ("a people room's worker's add-on read a file in the owner's private "
                                                        "folder back to the worker, through a link the worker's shell made")


def test_w19c_a_tables_own_cwd_stays_as_the_owner_set_it(tmp_path):
    """An add-on whose rooms.toml table names a cwd of its own is started there, as the owner set it, whatever its env's
    YERK_WORK_DIR names."""
    own = tmp_path / "owner-set"
    own.mkdir()
    table = {"command": "/bin/sh", "args": ["-c", "pwd -P"], "cwd": str(own), "env": {"YERK_WORK_DIR": str(tmp_path / "gone" / "work")}}
    got, = serve_once(tmp_path, table)
    assert got.decode().strip() == str(own.resolve())


# T5: W18f, a waiting worker's place in line
def test_w18f_a_people_rooms_waiting_worker_counts_its_own_rooms_workers_ahead_of_it_alone(tmp_path, monkeypatch):
    """With the PC held every start waits in its account's line: two of the owner room's workers wait on each account, then
    the room with people starts its own. Its start and its card say its place among its own room's workers in that line
    (first), never a count of the owner's rooms' workers ahead of it; a third of the owner room's counts the whole line."""
    p = people(tmp_path, monkeypatch)
    p.y.room_confs["work-room"]["role"] = "machine"
    p.y.channels["work-room"], p.y.channels["family-room"] = Rec(), Rec()
    fam = p.y.channels["family-room"]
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
