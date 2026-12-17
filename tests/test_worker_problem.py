"""Checks the one Yerk AI tool every worker has, `problem`: what its server writes in the worker's own folder and answers, what a
worker is given for it and what it is not (no secret, no port), and the daemon's half: the line read off that folder, masked again,
said once in the machine room and counted there, kept in the ledger and listed by the doctor; a room with people's words stay home.
Every room, folder and key here is made up, each key a canary built from pieces."""
import asyncio
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_doctor import tree  # noqa: F401
from test_jobs import Rec, manager, write_jobs
from test_people_workers import people
from test_workers import FAKE, TOKEN_ONE, Busy, Record, Units, ended, setup  # noqa: F401

from yerk_ai import doctor, gates, jobs, mcp_server, words, workers
from yerk_ai.accounts import Account, store_token
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.ledger import Ledger

PROBLEM = ("Call this when the brief or the machine looks broken: a file the brief names is missing, a credential fails, a tool fails with no "
           "error or returns what cannot be right. Name what is broken in one line; never include a secret value, a token or any file's "
           "contents. It records the problem for the owner and returns at once. Nobody will answer during this run, so go on with what you can "
           "and put it in your report too.")
ACK = '"Recorded for the owner. Nobody will answer during this run: go on with what you can, and name it in your report."'
KEYS = ("sk-" + "ant-" + "x" * 30, "AKIA" + "A" * 16)                          # two canaries, each in the shape of its kind of key
TAG = "\U000e0041"                                                             # a character no screen shows
SPLIT = tuple(k[:12] + TAG + k[12:] for k in KEYS)


class Posts(Rec):
    """Every room's channel: the notices as they went, each with its id, and the edits; a post in `gone` cannot be edited."""

    def __init__(self):
        super().__init__()
        self.edits, self.gone = [], set()

    async def edit_post(self, room, message_id, text):
        if message_id in self.gone:
            raise RuntimeError("no such message")
        self.edits.append((room, message_id, text))


def daemon(tmp_path, monkeypatch, machine=True, launcher=None):
    """A daemon on a copy of the example layer whose rooms are `den` and `loft` (the owner's), `family` (people) and, with
    `machine`, `machine`, every one on one recording channel; its workers on two made-up accounts and `launcher`."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    private, state = tmp_path / "private", tmp_path / "state"
    if not private.exists():
        shutil.copytree(EXAMPLE_PRIVATE, private)
        state.mkdir()
    y = Yerkd(private, state)
    y.accounts[:] = [Account("one", tmp_path / "cfg1", 1, tmp_path / "keys" / "claude-one.token")]
    store_token(y.accounts[0], TOKEN_ONE)
    confs = {"den": {"model": "m"}, "loft": {"model": "m"}, "family": {"model": "m", "privacy": "family", "people": ["11"], "tools": ["Read"]},
             **({"machine": {"role": "machine", "model": "m"}} if machine else {})}
    y.room_confs.clear()
    y.room_confs.update(confs)
    chan = Posts()
    y.rooms.clear()
    y.rooms.update({n: Busy() for n in confs})
    y.channels.clear()
    y.channels.update(dict.fromkeys(confs, chan))
    y.workers.conf.per_account = 20
    y.workers.launcher = launcher or Record(state)
    return NS(y=y, w=y.workers, chan=chan, ledger=y.ledger, state=state, private=private)


def put(folder, what, kind="tool", at=None, more=b""):
    """A line in a worker's problems.jsonl as its server writes one (or its shell: anything goes), `more` raw lines before it."""
    with open(Path(folder) / "problems.jsonl", "ab") as f:
        f.write(more + (json.dumps({"at": int(time.time()) if at is None else at, "kind": kind, "what": what}) + "\n").encode())


async def until(ready, timeout=10.0):
    end = time.monotonic() + timeout
    while not ready():
        assert time.monotonic() < end, "it did not come in time"
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.1)                                                     # and nothing more after it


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


@pytest.mark.parametrize("key", [*KEYS, *SPLIT], ids=["one", "another", "one split", "another split"])
def test_a_key_in_a_problems_words_is_withheld_by_the_server_and_again_by_the_daemon_whoever_wrote_the_line(tmp_path, monkeypatch, caplog, key):
    """Both ways in: through the tool, and written into problems.jsonl by hand, as a worker's shell can; and with a character no
    screen shows inside the key, which would break the shape the masker looks for."""
    caplog.set_level(logging.DEBUG)
    plain = key.replace(TAG, "")
    (tmp_path / "w").mkdir()
    assert said(served(monkeypatch, tmp_path / "w"), what=f"the login {key} fails") == ACK
    line, = (tmp_path / "w" / "problems.jsonl").read_text().splitlines()
    assert json.loads(line)["what"] in ("the login [anthropic-key withheld] fails", "the login [aws-key-id withheld] fails")
    d = daemon(tmp_path, monkeypatch)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", "look")
        put(out["staging"], f"the login {key} fails", "credential")
        await until(lambda: d.chan.notified)
    asyncio.run(go())
    (_, post), = d.chan.notified
    row, = d.ledger.problems()
    assert " withheld] fails" in post and " withheld] fails" in row["what"]
    for text in (post, json.dumps(row), line, *(r.getMessage() for r in caplog.records), caplog.text):
        assert plain not in text and key not in text and plain[12:] not in text and TAG not in text


def test_a_problems_words_are_one_line_cut_after_the_mask_and_its_kind_is_one_of_six(tmp_path, monkeypatch):
    srv = served(monkeypatch, tmp_path)
    said(srv, what="w" * 2000, kind="network")
    said(srv, what="one\ntwo\r\nthree\x1b[31m", kind="weird")
    said(srv, what="y" * 280 + " " + KEYS[0], kind="Credential")                 # cut first, half a key would be left
    long_, lines, key = filed(tmp_path)
    assert long_ == {"at": long_["at"], "kind": "network", "what": "w" * 300}
    assert (lines["kind"], lines["what"]) == ("other", "one two three [31m")
    assert (key["kind"], key["what"]) == ("other", "y" * 280 + " [anthropic-key with") and len(key["what"]) == 300


@pytest.mark.parametrize("made", ["password is" + " " * 60_000 + "x", "eyJ" * 20_000, "password is \x00" * 5_000, "/a" * 30_000],
                         ids=["spaces", "one word", "breaks", "slashes"])
def test_a_line_made_to_slow_the_masker_is_read_at_once_since_the_daemons_loop_waits_for_it(made):
    t0 = time.monotonic()
    kind, what, at = workers.filed(json.dumps({"what": made, "kind": "tool"}), 0, 5)
    assert time.monotonic() - t0 < 1 and kind == "tool" and what and at == 5


def test_a_text_past_what_the_masker_reads_is_cut_between_two_words_so_no_half_of_a_key_is_left(monkeypatch):
    text = "word " * 1597 + KEYS[0] + " and more"                                  # 7,985 characters, then a key across the cut
    assert workers.problem_of("file", text) == ("file", ("word " * 1597).strip())
    assert workers.problem_of("file", KEYS[0] + "x" * 20_000)[1] == "20,037 characters with no space"
    assert workers.problem_of(["file"], "  two   words \n\n") == ("other", "two words")


def test_the_daemon_skips_a_line_that_is_no_problem_cuts_a_long_one_and_its_post_keeps_the_workers_id_whole(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    junk = b'not json\n[1, 2]\n{"kind": "file"}\n{"what": 7}\n{"what": "  "}\n\xff\xfe\n' + b"[" * 3000 + b"\n"

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", "look")
        put(out["staging"], "w" * 2000, "weird", more=junk)
        await until(lambda: d.chan.notified)
        return out["id"]
    wid = asyncio.run(go())
    row, = d.ledger.problems()
    assert (row["worker"], row["room"], row["kind"], row["what"], row["line"]) == (wid, "den", "other", "w" * 300, 8)
    (_, post), = d.chan.notified
    assert len(post) == jobs.ALERT_MAX and post.startswith(f"{words.WORKING} A worker of den reported a problem (other): wwww")
    assert post.endswith(f"www.... Worker {wid}; its report will say more.")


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


# T6: the daemon's post, and the count on it
def test_a_problem_is_one_post_in_the_machine_room_and_the_same_one_again_within_the_day_is_counted_on_it(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    what = "the brief names /srv/made-up/notes/plan.md, which is not there"

    async def go():
        d.w.begin(asyncio.get_running_loop())
        a, b, c = [await d.w.start(r, "look") for r in ("den", "loft", "den")]
        put(a["staging"], what, "file")
        await until(lambda: d.chan.notified)
        put(b["staging"], what, "file")
        await until(lambda: d.chan.edits)
        put(b["staging"], what, "tool")                                           # the same words of another kind: another problem
        await until(lambda: len(d.chan.notified) > 1)
        d.ledger.db.execute("UPDATE problems SET at = at - 86400 WHERE kind = 'file'")
        put(c["staging"], what, "file")                                           # a day later
        await until(lambda: len(d.chan.notified) > 2)
        return a["id"], b["id"], c["id"]
    a, b, c = asyncio.run(go())
    line = "{} A worker of {} reported a problem ({}): the brief names plan.md, which is not there. Worker {}; its report will say more."
    first = line.format(words.WORKING, "den", "file", a)
    assert d.chan.notified == [("machine", first), ("machine", line.format(words.WORKING, "loft", "tool", b)),
                               ("machine", line.format(words.WORKING, "den", "file", c))]
    (room, mid, text), = d.chan.edits
    assert (room, mid) == ("machine", "n1") and text.startswith(f"{first}\n2 times since ")
    assert re.fullmatch(r"2 times since (\w{3} \d+ )?\d\d:\d\d, last (\w{3} \d+ )?\d\d:\d\d", text.splitlines()[1])
    assert [(r["worker"], r["first"], r["post"]) for r in d.ledger.problems()] == [(a, 1, "machine n1"), (b, 1, "machine n1"), (b, 3, "machine n2"),
                                                                                   (c, 4, "machine n3")]


def test_two_events_for_one_line_are_one_post_two_lines_before_one_look_two_and_one_problem_of_two_workers_at_once_one_post_counted(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    slow = d.chan.notify

    async def notify(room, text):                                                 # a post takes a while, as a real one does
        await asyncio.sleep(0.1)
        return await slow(room, text)
    d.chan.notify = notify

    async def go():
        d.w.begin(asyncio.get_running_loop())
        a, b, c = [await d.w.start("den", "look") for _ in range(3)]
        put(a["staging"], "the proxy answers nothing", "network")
        d.w._changed(Path(a["staging"]), workers.PROBLEMS)                        # the watch's own event, and one more
        d.w._changed(Path(a["staging"]), workers.PROBLEMS)
        await until(lambda: d.chan.notified)
        assert len(d.chan.notified) == len(d.ledger.problems()) == 1 and d.chan.edits == []
        put(a["staging"], "the second thing")
        put(a["staging"], "the third thing")                                      # both before the loop reads: one event
        await until(lambda: len(d.chan.notified) == 3)
        put(b["staging"], "the same for both")
        put(c["staging"], "the same for both")
        await until(lambda: d.chan.edits)
    asyncio.run(go())
    assert [x[1].split("): ")[1].split(". Worker")[0] for x in d.chan.notified] == ["the proxy answers nothing", "the second thing", "the third thing",
                                                                                   "the same for both"]
    assert len(d.chan.edits) == 1 and d.chan.edits[0][1] == "n4"


def test_with_no_machine_room_an_owners_rooms_problem_is_posted_and_counted_in_that_room_and_one_whose_post_is_gone_posts_anew(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch, machine=False)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        a, b, c, e = [await d.w.start(r, "look") for r in ("den", "den", "loft", "den")]
        put(a["staging"], "the tool answers nothing")
        await until(lambda: d.chan.notified)
        put(b["staging"], "the tool answers nothing")
        await until(lambda: d.chan.edits)
        put(c["staging"], "the tool answers nothing")                             # another room's: counted on the one post there is
        await until(lambda: len(d.chan.edits) > 1)
        d.chan.gone.add("n1")
        put(e["staging"], "the tool answers nothing")
        await until(lambda: len(d.chan.notified) > 1)
    asyncio.run(go())
    assert [r for r, _ in d.chan.notified] == ["den", "den"] and [(r, m) for r, m, _ in d.chan.edits] == [("den", "n1"), ("den", "n1")]
    assert [x[2].splitlines()[1].split(" since")[0] for x in d.chan.edits] == ["2 times", "3 times"]
    assert [r["post"] for r in d.ledger.problems()] == ["den n1", "den n1", "den n1", "den n2"]


@pytest.mark.parametrize("left", ["a link", "a FIFO"])
def test_the_daemon_reads_no_problem_through_a_link_and_waits_on_no_fifo_the_workers_shell_left(tmp_path, monkeypatch, left):
    d, other = daemon(tmp_path, monkeypatch), tmp_path / "other.jsonl"
    other.write_text(json.dumps({"what": "a canary of another file's"}) + "\n")
    out = asyncio.run(d.w.start("den", "look"))
    at = Path(out["staging"]) / "problems.jsonl"
    at.symlink_to(other) if left == "a link" else os.mkfifo(at)
    look = threading.Thread(target=lambda: asyncio.run(d.w._problems(d.w.live[out["id"]])), daemon=True)
    look.start()
    look.join(5)
    if held := look.is_alive():                                                  # a held read let go by a writer, so the run never hangs
        os.close(os.open(at, os.O_WRONLY | os.O_NONBLOCK))
        look.join(5)
    assert not held and d.ledger.problems() == [] and d.chan.notified == []


def test_a_posts_words_end_in_one_full_stop_and_a_long_one_in_three(tmp_path):
    row = {"room": "den", "kind": "file", "worker": "aa11aa"}
    for what in ("plan.md is missing", "plan.md is missing."):
        assert words.problem({**row, "what": what}, 300) == (f"{words.WORKING} A worker of den reported a problem (file): plan.md is missing. "
                                                             "Worker aa11aa; its report will say more.")
    assert "(file): and so on... Worker" in words.problem({**row, "what": "and so on..."}, 300)
    wide = {**row, "kind": "credential", "room": "a-room-of-forty-characters-in-its-own-name"}
    line = words.problem({**wide, "what": "w" * 300}, 300)
    assert len(line) == 300 and line.endswith("ww.... Worker aa11aa; its report will say more.")
    assert words.problem({**wide, "what": ""}, 300) == (f"{words.WORKING} A worker of a-room-of-forty-characters-in-its-own-name reported a problem "
                                                       "(credential); its words stay with that room's worker. Worker aa11aa.")


def test_a_worker_files_ten_at_most_and_the_rest_are_one_warning(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="yerk.workers")
    d = daemon(tmp_path, monkeypatch)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", "look")
        for n in range(14):
            put(out["staging"], f"thing {n} is broken")
        await until(lambda: len(d.chan.notified) == 10)
        put(out["staging"], "thing 14 is broken")
        await asyncio.sleep(0.3)
        return out["id"]
    wid = asyncio.run(go())
    assert len(d.chan.notified) == len(d.ledger.problems(worker=wid)) == 10
    over = [r.getMessage() for r in caplog.records if r.levelname == "WARNING" and wid in r.getMessage()]
    assert over == [f"worker {wid}: more than 10 problems filed; the rest stay in its folder"]


def test_a_post_that_never_ends_holds_neither_the_next_worker_nor_this_ones_end_and_is_told_at_the_next_look(tmp_path, monkeypatch):
    monkeypatch.setattr(workers, "PROBLEM_WAIT", 0.3)
    d = daemon(tmp_path, monkeypatch)
    notify = d.chan.notify

    async def stuck(room, text):
        await asyncio.sleep(60)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out, t0 = await d.w.start("den", "look"), time.monotonic()
        d.chan.notify = stuck
        put(out["staging"], "the line is down", "network")
        await until(lambda: d.ledger.problems())
        await asyncio.sleep(0.4)
        assert d.ledger.problems()[0]["post"] is None
        d.chan.notify = notify
        (Path(out["staging"]) / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
        await ended(d.ledger, out["id"], relay=False)
        assert time.monotonic() - t0 < 8
    asyncio.run(go())
    assert len(d.chan.notified) == 1 and d.ledger.problems()[0]["post"] == "machine n1"


# T7: the ledger and the doctor
def test_the_ledger_keeps_a_row_a_line_counted_on_its_first_and_the_doctor_names_each_distinct_problem_once(tmp_path, monkeypatch):
    led, now = Ledger(tmp_path / "ledger.sqlite"), epoch_noon()
    assert doctor.worker_problems(tmp_path, now) == []
    a = led.problem_add("aa11aa", "den", "file", "plan.md is not there", 1, now - 7200)
    b = led.problem_add("bb22bb", "loft", "file", "plan.md is not there", 3, now - 3600)
    led.problem_told(a, "machine n1")
    led.problem_told(b, "machine n1")
    one, two = led.problems()
    assert (one["first"], two["first"], one["post"], two["post"]) == (one["id"], one["id"], "machine n1", "machine n1")
    assert (led.problem_last("aa11aa"), led.problem_last("bb22bb"), led.problem_last("cc33cc")) == (1, 3, 0)
    assert [r["id"] for r in led.problem_same(b)] == [a, b] and [r["id"] for r in led.problem_same(a)] == [a]
    assert [r["id"] for r in led.problems(worker="bb22bb")] == [b] == [r["id"] for r in led.problems(since=now - 3600)]
    assert doctor.worker_problems(tmp_path, now) == [
        f"{words.WORKING} a worker's problem (file): plan.md is not there; 2 times in the last 7 days, the last at 11:00; `yerk worker report bb22bb` says more"]
    for n in range(6):
        led.problem_add(f"dd44d{n}", "den", "tool", f"tool {n} answers nothing", 1, now - 60 * (n + 1))
    led.problem_add("ee55ee", "family", "tool", "", 1, now - 30)
    led.problem_add("ff66ff", "attic", "tool", "", 1, now - 20)                    # with no words: by room and kind
    led.problem_add("ee55ee", "family", "tool", "", 2, now - 10)
    led.problem_add("gg77gg", "den", "task", "a week ago", 1, now - 8 * 86400)
    got = doctor.worker_problems(tmp_path, now)
    assert got[0] == (f"{words.WORKING} a problem of family's worker (tool), its words with that worker; 2 times in the last 7 days, the last at 11:59; "
                      "`yerk worker report ee55ee` says more")
    assert "attic" in got[1] and "1 time in" in got[1] and len(got) == 6
    assert got[5] == f"{words.WORKING} and 4 more problems from workers in the last 7 days"
    led.close()


def epoch_noon():
    """Today at noon by the box's clock, so a line's time of day reads the same whatever hour the test runs at."""
    return time.mktime((*time.localtime()[:3], 12, 0, 0, 0, 0, -1))


def test_the_doctor_lists_a_workers_problem_beside_its_jobs_and_a_ledger_with_no_such_table_is_none_and_no_error(tree):  # noqa: F811
    private, state, *_ = tree
    led = Ledger(state / "ledger.sqlite")
    led.problem_add("aa11aa", "den", "credential", "the mail login fails", 1, time.time() - 60)
    led.close()
    line, = [x for x in doctor.run(private, state, dry=True) if "problem" in x]
    assert line.startswith(f"{words.WORKING} a worker's problem (credential): the mail login fails; 1 time in the last 7 days, the last at ")
    with sqlite3.connect(state / "ledger.sqlite") as db:
        db.execute("DROP TABLE problems")
    db.close()
    assert doctor.worker_problems(state, time.time()) == [] and doctor.worker_problems(state / "nowhere", time.time()) == []


# T8: a room with people
@pytest.mark.parametrize("machine", [True, False])
def test_a_room_with_peoples_worker_keeps_its_words_in_its_own_folder_and_its_post_goes_to_an_owners_room_or_nowhere(tmp_path, monkeypatch, caplog, machine):
    caplog.set_level(logging.DEBUG)
    canary = "the canary pantry list is empty"
    d = daemon(tmp_path, monkeypatch, machine=machine)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        a, b, own = await d.w.start("family", "look"), await d.w.start("family", "look"), await d.w.start("den", "look")
        for out in (a, b):                                                        # counted by room and kind, whatever the words
            put(out["staging"], f"{canary} {out['id']}", "task")
            await until(lambda: d.ledger.problems(worker=out["id"]))
        put(own["staging"], "an owner's own", "task")
        await until(lambda: any("an owner's own" in x for _, x in d.chan.notified))
        return a, b, own
    a, b, own = asyncio.run(go())
    line = f"{words.WORKING} A worker of family reported a problem (task); its words stay with that room's worker. Worker {a['id']}."
    rows = d.ledger.problems(worker=a["id"]) + d.ledger.problems(worker=b["id"])
    assert [(r["room"], r["kind"], r["what"]) for r in rows] == [("family", "task", "")] * 2 and rows[1]["first"] == rows[0]["id"]
    if machine:
        assert [x for x in d.chan.notified if own["id"] not in x[1]] == [("machine", line)]
        (room, _, text), = d.chan.edits
        assert room == "machine" and text.startswith(f"{line}\n2 times since ")
    else:
        assert [r for r, _ in d.chan.notified] == ["den"] and d.chan.edits == [] and rows[0]["post"] == ""      # its own room hears nothing
        assert line in caplog.text
    for text in (*(x for _, x in d.chan.notified), *(x[2] for x in d.chan.edits), caplog.text, json.dumps(rows), *doctor.worker_problems(d.state, time.time())):
        assert "canary" not in text and "pantry" not in text
    assert canary in (Path(a["staging"]) / "problems.jsonl").read_text()


@pytest.mark.parametrize("who", ["people", "others", "nobody"])
def test_a_worker_started_for_others_or_for_nobody_on_file_keeps_its_words_whatever_its_room_is_now(tmp_path, monkeypatch, who):
    d = daemon(tmp_path, monkeypatch)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", "look")
        p = Path(out["staging"]) / "worker.json"
        spec = json.loads(p.read_text())
        spec.update({"people": {"people": True}, "others": {"audience": "0123456789abcdef"}, "nobody": {"audience": ""}}[who])
        p.write_text(json.dumps(spec))
        put(out["staging"], "a canary of words")
        await until(lambda: d.chan.notified)
    asyncio.run(go())
    assert "canary" not in d.chan.notified[0][1] and "stay with that room's worker" in d.chan.notified[0][1] and d.ledger.problems()[0]["what"] == ""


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


# T9: the end
def test_a_line_written_while_the_daemon_was_down_is_told_once_at_the_re_attach_whether_the_worker_ended_or_runs(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    units = NS(calls=[], running=lambda: {gone["unit"], runs["unit"]})

    async def go():
        return await d.w.start("den", "look"), await d.w.start("loft", "look")
    gone, runs = asyncio.run(go())                                                # no watch, and then no daemon
    put(gone["staging"], "the disk is full", "other")
    (Path(gone["staging"]) / "exit.json").write_text(json.dumps({"result": "timeout", "code": "killed", "status": "TERM"}))
    put(runs["staging"], "the clock is wrong", "other")

    async def again():
        n = daemon(tmp_path, monkeypatch)
        n.w.launcher.running = units.running
        n.w.begin(asyncio.get_running_loop())
        await n.w.reattach()
        await asyncio.sleep(0.4)
        return n
    second = asyncio.run(again())
    assert sorted(x.split("): ")[1].split(".")[0] for _, x in second.chan.notified) == ["the clock is wrong", "the disk is full"]
    assert second.ledger.worker_get(gone["id"])["exit"] == "timed out" and second.ledger.worker_get(runs["id"])["finished"] is None
    third = asyncio.run(again())
    assert third.chan.notified == [] and third.chan.edits == [] and len(third.ledger.problems()) == 2


def test_the_wait_on_a_last_post_settles_a_worker_once_whoever_else_completes_it_meanwhile(tmp_path, monkeypatch):
    """complete() waits on the last problem's post before its row says finished, so the minute's pass can find the same worker
    still open: the second asking does nothing, and the worker has one end and one telling."""
    d = daemon(tmp_path, monkeypatch)
    told, notify = [], d.chan.notify

    async def notify_late(room, text):
        await asyncio.sleep(0.2)
        return await notify(room, text)

    async def hook(row, end):
        told.append((row["id"], end["exit"]))
        return True
    d.chan.notify = notify_late
    d.w.hooks[:] = [hook]

    async def go():
        out = await d.w.start("den", "look")
        put(out["staging"], "the last thing seen")
        (Path(out["staging"]) / "exit.json").write_text(json.dumps({"result": "success", "code": "exited", "status": "0"}))
        await asyncio.gather(d.w.complete(out["id"]), d.w.complete(out["id"]), d.w.complete(out["id"]))
        return out["id"]
    wid = asyncio.run(go())
    assert told == [(wid, "done")] and len(d.chan.notified) == 1 and d.w.reading == {} and d.w.settling == set()


# T9b: the count of a miss
def test_a_worker_that_ends_badly_with_no_problem_filed_is_one_log_line_and_one_that_filed_or_ended_clean_is_none(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="yerk.workers")
    d = daemon(tmp_path, monkeypatch)
    late, oom, clean, dead = ({"result": "timeout", "code": "killed", "status": "TERM"}, {"result": "oom-kill", "code": "exited", "status": "143"},
                              {"result": "success", "code": "exited", "status": "0"}, {"result": "exit-code", "code": "exited", "status": "3"})

    async def end(room, x, problem="", **kw):
        out = await d.w.start(room, "a brief of canary words", **kw)
        if problem:
            put(out["staging"], problem)
        if x:
            (Path(out["staging"]) / "exit.json").write_text(json.dumps(x))
        await d.w.complete(out["id"], lost=not x)
        return out["id"]

    async def go():
        ids = {"late": await end("den", late), "oom": await end("den", oom, job="tidy"), "lost": await end("family", None),
               "built": await end("den", dead, more={"need": {"day": "2026-12-09", "n": 1}}),
               "read": await end("den", dead, more={"need": {"day": "2026-12-09", "n": 1, "role": "read"}})}
        await end("den", late, problem="the brief's folder is gone")
        await end("den", clean)
        stopped = await d.w.start("den", "a brief of canary words")
        await d.w.stop(stopped["id"])
        await d.w.complete(stopped["id"])
        return ids
    ids = asyncio.run(go())
    said = [r.getMessage() for r in caplog.records if "no problem filed" in r.getMessage()]
    assert said == [f"worker {ids['late']} (room): ended timed out, no problem filed", f"worker {ids['oom']} (job): ended stopped for memory, no problem filed",
                    f"worker {ids['lost']} (room): ended lost, no problem filed", f"worker {ids['built']} (builder): ended died, no problem filed",
                    f"worker {ids['read']} (cold read): ended died, no problem filed"]
    assert "canary" not in caplog.text


# T14: the whole way, through the stand-in's claude
def test_a_worker_files_a_problem_through_its_own_server_and_the_daemon_posts_it_once_and_counts_the_next(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch, launcher=Units())

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = []
        for _ in range(2):
            out.append(await d.w.start("den", 'FAKE problem="a test problem" report="Filed one"'))
            await ended(d.ledger, out[-1]["id"], relay=False)
        return out
    a, b = asyncio.run(go())
    for out in (a, b):
        assert json.loads((Path(out["staging"]) / "fake-record.json").read_text())["problem"] == ACK
    assert d.chan.notified == [("machine", f"{words.WORKING} A worker of den reported a problem (other): a test problem. Worker {a['id']}; its report "
                                           "will say more.")]
    (room, mid, text), = d.chan.edits
    assert (room, mid) == ("machine", "n1") and "\n2 times since " in text
    assert [r["what"] for r in d.ledger.problems()] == ["a test problem"] * 2


# T15 (a guard): a script job runs no model
def test_a_script_jobs_run_starts_no_worker_and_is_given_no_server_and_no_tool(setup, tmp_path):  # noqa: F811
    s = setup
    j, w, sd, priv, state = manager(setup, tmp_path, {"r": Busy()}, {"r": Rec()})
    s.ledger.__init__(state / "ledger.sqlite")                                   # the runner opens the ledger there
    j.ledger = w.ledger = s.ledger
    write_jobs(priv / "jobs.toml", '[jobs.envy]\nkind = "script"\nschedule = "*:00"\ntz = "UTC"\nroom = "r"\ndeliver = "silent"\ncommand = "env | sort"\n')
    assert jobs.run("envy", priv, state, units=sd, handoff=lambda payload: asyncio.run(j.handle("", payload["job"]))) == 0
    run, = s.ledger.job_runs()
    names = sorted(p.name for p in Path(run["folder"]).iterdir())
    assert "stdout" in names and not {"mcp.json", "settings.json", "problems.jsonl", "worker.json"} & set(names)
    assert "YERK_WORK_DIR" not in (Path(run["folder"]) / "stdout").read_text()
    assert s.ledger.workers() == [] and s.units.calls == [] and s.ledger.problems() == []
