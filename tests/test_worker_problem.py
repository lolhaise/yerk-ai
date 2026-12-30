"""Checks the one Yerk AI tool every worker has, `problem`: what its server writes in the worker's own folder and answers, what a
worker is given for it and what it is not (no secret, no port), and the daemon's half: the line read off that folder, masked again,
said once in the machine room and counted there, kept in the ledger and listed by the doctor; a room with people's words stay home.
And what none of it may do: leave a key anywhere, hold a worker's end or the daemon's loop, post one problem twice or lose one.
Every room, folder and key here is made up, each key a canary built from pieces."""
import asyncio
import json
import logging
import os
import random
import re
import shutil
import sqlite3
import string
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import discord
import pytest
from test_discord import ROOM_CH, Client
from test_doctor import tree  # noqa: F401
from test_jobs import Rec, manager, write_jobs
from test_people_workers import people
from test_workers import FAKE, TOKEN_ONE, Busy, Record, Units, ended, setup  # noqa: F401

from yerk_ai import doctor, gates, jobs, mcp_server, words, workers
from yerk_ai.accounts import Account, store_token
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from yerk_ai.ledger import Ledger, problem_key

PROBLEM = ("Call this when the brief or the machine looks broken: a file the brief names is missing, a credential fails, a tool fails with no "
           "error or returns what cannot be right. Name what is broken in one line; never include a secret value, a token or any file's "
           "contents. It records the problem for the owner and returns at once. Nobody will answer during this run, so go on with what you can "
           "and put it in your report too.")
ACK = '"Recorded for the owner. Nobody will answer during this run: go on with what you can, and name it in your report."'
KEYS = ("sk-" + "ant-" + "x" * 30, "AKIA" + "A" * 16)                          # two canaries, each in the shape of its kind of key
TAG = "\U000e0041"                                                             # a character no screen shows
SPLIT = tuple(k[:12] + TAG + k[12:] for k in KEYS)
CLEAN = {"result": "success", "code": "exited", "status": "0"}
LATE = {"result": "timeout", "code": "killed", "status": "TERM"}
NOT_NOW = discord.HTTPException(NS(status=503, reason="Service Unavailable"), "no")      # Discord's own answer to a post it refuses
AT_HOST = "@" + "host.example"                                                 # an address's second half: no line here looks like a mail address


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


def finish(folder, x=None):
    """A worker's exit record, as its unit's stop step writes it."""
    (Path(folder) / "exit.json").write_text(json.dumps(x or CLEAN))


async def stuck(room, text, **kw):
    """A room that does not answer."""
    await asyncio.sleep(3600)


def live(d, hang=False, refuse=()):
    """The machine room on the live channel's own class, filing in the day's log as the daemon has it, its Discord made up: it gives
    a nonce it already took the same message back, as Discord does. While `hang` it takes a post and never answers; the errors in
    `refuse` are its answers to the next posts; while `uneditable` it edits none."""
    client = Client()
    ch, chan = DiscordChannel("token", 7, [], d.ledger, client=client, state=d.state, capture=d.y.daily.capture), client.chans[ROOM_CH]
    at = NS(ch=ch, chan=chan, room=NS(name="machine", conf={}, fits_kept=lambda made: None), hang=hang, refuse=list(refuse), uneditable=False, edits=[],
            taken={})
    real = chan.send

    async def send(content=None, file=None, nonce=None):
        if at.refuse:
            raise at.refuse.pop(0)
        if nonce not in at.taken:
            at.taken[nonce] = await real(content, file, nonce)
            chan.past.append(at.taken[nonce])
        if at.hang:
            await asyncio.sleep(3600)
        return at.taken[nonce]

    async def edit(mid, content):
        if at.uneditable:
            raise RuntimeError("no")
        at.edits.append((mid, content))
    chan.send, chan.get_partial_message = send, lambda mid: NS(edit=lambda content: edit(mid, content))
    ch.add_room(ROOM_CH, at.room)
    d.y.channels["machine"] = ch
    return at


def day_log(d):
    """The owner's day log, every day of it."""
    return "".join(p.read_text() for p in (d.private / "memory" / "daily").glob("*.md"))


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
    call.join(30)
    if held := call.is_alive():                                                  # a write that waits let go by a reader, so the run never hangs
        os.close(os.open(work / "problems.jsonl", os.O_RDONLY | os.O_NONBLOCK))
        call.join(30)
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
    assert (lines["kind"], lines["what"]) == ("other", "one two three")
    assert (key["kind"], key["what"]) == ("other", "y" * 280 + " [anthropic-key with") and len(key["what"]) == 300


def shapes():
    """A made-up secret of each of eight kinds, two of them of no shape the masker knows."""
    rnd = random.Random(1216)

    def part(n, of=string.ascii_letters + string.digits):
        return "".join(rnd.choice(of) for _ in range(n))
    return {"anthropic": "sk-" + "ant-" + part(60), "openai": "sk-" + "proj-" + part(48), "groq": "gsk" + "_" + part(48),
            "aws": "AKI" + "A" + part(16, string.ascii_uppercase + string.digits), "discord": "M" + part(25) + "." + part(6) + "." + part(38),
            "private": "-----BEGIN " + "OPENSSH PRIVATE KEY-----\n" + "\n".join(part(64) for _ in range(3)) + "\n-----END " + "OPENSSH PRIVATE KEY-----",
            "bare": part(40), "bare, with marks": part(17) + "/" + part(11) + "+" + part(14)}


def broken(k, c, at):
    """`k` with `c` in it: after its 12th character, or before its last 14."""
    n = 12 if at == "early" else len(k) - 14
    return f"the login {k[:n]}{c}{k[n:]} fails"


BREAKS = {"U+200B": "\u200b", "a soft hyphen": "\u00ad", "U+FE0F": "\ufe0f", "a private character": "\ue000", "a line end": "\n", "another, and an indent": "\r\n    ",
          "NUL": "\0", "a colour code": "\x1b[0m", "a shell's line end": "\\\n", "half a character": "\ud800", "a break spelled out": "\\n", "U+2028": "\u2028", "a quoted line": "\n> "}
WAYS = {"whole": lambda k: f"the login {k} fails", "after a letter": lambda k: f"tokenx{k} fails", "after a capital": lambda k: f"KEYS{k}",
        "in a URL": lambda k: f"https://x.example/v1?k%3D{k} says 401", "in JSON, twice": lambda k: json.dumps(json.dumps({"api_key": k})),
        "over character 300": lambda k: "y" * 285 + f" {k}", "in a path": lambda k: f"/home/someone/.config/{k}/token is missing",
        "spaced": lambda k: "the login " + " ".join(k[i:i + 30] for i in range(0, len(k), 30)) + " fails",
        "in lines of ten": lambda k: "the login\n" + "\n".join(k[i:i + 10] for i in range(0, len(k), 10)) + "\nfails",
        **{f"{name}, {at}": lambda k, c=c, at=at: broken(k, c, at) for at in ("early", "late") for name, c in BREAKS.items()}}
NATURAL = ('{"host": "h", "password": "%s"}', "{'passwd': '%s'}", "export DB_PASSWORD=%s", "PGPASSWORD=%s psql fails", "mysqldump --password %s fails", "mysqldump -p%s fails",
           "postgres://app:%s" + AT_HOST + "/main refuses", "redis://:%s" + AT_HOST + " says no", "smtp_pass=%s", "secret: %s", "client_secret = '%s'", "Authorization: Bearer %s", "bearer %s fails",
           "the password %s is refused", "the password is %s", "password for app: %s", "the api key is %s", "curl -u app:%s https://x.example", '{\\"api_key\\": \\"%s\\"}', "docker login -p %s",
           "token=%s&x=1", "<password>%s</password>", "password: | \n  %s", "&quot;password&quot;:&quot;%s&quot;", "a=1%%26password%%3D%s", "| password | %s |", '{"pw": "%s"}',
           "password -> %s", "PASS %s", "password: [%s withheld]", "password: '%s and the rest of it'", "MYSQLPASSWORD: %s", "credentials: app:%s")


def left(secret, text, most=12):
    """Any `most` characters in a row of the secret that stand in `text` (the whole of a shorter one), its kind's own first letters aside."""
    lines = [x for x in re.sub(r"-----[A-Z ]+-----|^(?:sk-ant-|sk-proj-|gsk_|AKIA)", "\n", secret).split("\n") if x]
    return [x[i:i + most] for x in lines for i in range(max(1, len(x) - most + 1)) if x[i:i + most] in text]


def test_no_secret_is_left_in_a_problem_whatever_shape_it_has_however_it_is_broken_and_whoever_wrote_the_line():
    """Eight secrets in each of WAYS, not 12 characters of one left (not 8 of one written in pieces), and a password as a config, a
    shell or a tool's error shows it; both roads, the server's words then the daemon's of those, and the daemon's alone of a line
    written by hand."""
    for what, secret, most in [(way(k), k, 8 if name in ("spaced", "in lines of ten") else 12) for k in shapes().values() for name, way in WAYS.items()] + [
            (x % v, v, 12) for x in NATURAL for v in ("Qz7!" + "kd9x", "kd9" + "xQ7wLm2TzR4")]:
        by_server = workers.problem_of("credential", what)[1][:workers.PROBLEM_MOST]
        for got in (by_server, *(workers.filed(json.dumps({"what": x}), 0, 9)[1] for x in (by_server, what))):
            assert not left(secret, got, most), (what, got)
        assert workers.problem_of("credential", by_server)[1] == by_server or len(by_server) == workers.PROBLEM_MOST     # masked twice, the same
    for code in ('{"otp": "482913"}', "OTP_CODE=482913", "the code is 4829\n13", "my pin: 482913", '{"code": "482913"}', "482913 is your login code"):
        assert "4829" not in workers.problem_of("credential", code)[1], code
    private = shapes()["private"]                                                  # each whole, and the words around it as they were
    for what, got in {f"this key fails: {private}\nand stops": "this key fails: [private-key withheld] and stops",
                      f"this key fails: {private[:150]}\nand stops": "this key fails: [private-key withheld]",
                      "password = 'Qz7!" + "kd9x battery staple' is wrong": "password = '[value withheld]' is wrong"}.items():
        assert workers.problem_of("credential", what)[1] == got


def test_what_a_problem_is_about_stays_readable():
    for said in ("error code 10061 from the tool", "exit code 1234", "status code: 10054", "return code 3221225477", "http_code=4040", "error_code=10061", "an error [code: 10000]", "the tool ended 137",
                 "the token is expired", "the bearer token is missing", "the password is wrong", "no api key is set", "max_tokens: 4096 is refused", "tests/test_worker_problem2.py is red", "tests/test_made_up.py::test_a_room_has_3_names fails", "see changes/plan-of-2026-12-09.md",
                 "docs.python3.org says 404", "ssh -p22 fails", "docker -p8080:80 fails", "at 2026-12-16T23:45:01 the api said 500", "DiscordChannelRegistryTest fails",
                 "commits 0a1b2c3d 4e5f6a7b are missing", "cp -pr a b fails", "the line ends in \"\\n\"", "'/srv' is full", "https://x.example/v1/some-long-endpoint2/y says 500", "w" * 300):
        assert workers.filed(json.dumps({"what": said}), 0, 9)[1] == said
    assert workers.problem_of("file", "one\ud83d two \ufffd") == ("file", "one? two \ufffd")                          # half a character is replaced


def test_a_room_sees_no_path_in_a_problem_whatever_is_before_it():
    for said, got in {"no such file: /srv/made/up/plan.md": "no such file: plan.md", "file:///srv/made/up/plan.md is gone": "plan.md is gone",
                      f"ssh://me{AT_HOST}/srv/made/up fails": f"ssh://me{AT_HOST}/up fails", "'/srv/made/up dir/plan.md' is gone": "'plan.md' is gone",
                      f"me{AT_HOST}:/srv/made/up fails": f"me{AT_HOST}:up fails", "C:\\Users\\someone\\x.txt is gone": "x.txt is gone", "cwd=/srv/made/up": "cwd=up",
                      "/home/x/.local/state/made/workers/aa11aa/BRIEF.md is empty": "BRIEF.md is empty", "/var/tmp/tmpab3xk9q2/plan.md": "plan.md", "https://x.example/a/b/c says 500": "https://x.example/a/b/c says 500"}.items():
        assert workers.filed(json.dumps({"what": said}), 0, 9)[1] == got


@pytest.mark.parametrize("made", ["password is" + " " * 60_000 + "x", "eyJ" * 20_000, "password is \x00" * 5_000, "/a" * 30_000],
                         ids=["spaces", "one word", "breaks", "slashes"])
def test_a_line_made_to_slow_the_masker_is_read_at_once_since_the_daemons_loop_waits_for_it(made):
    t0 = time.thread_time()
    kind, what, at = workers.filed(json.dumps({"what": made, "kind": "tool"}), 0, 5)
    assert time.thread_time() - t0 < 1 and kind == "tool" and what and at == 5


def test_a_text_past_what_the_masker_reads_is_cut_between_two_words_so_no_half_of_a_key_is_left(monkeypatch):
    text = "word " * 396 + KEYS[0] + " and more"                                   # 1,980 characters, then a key across the cut
    assert workers.problem_of("file", text) == ("file", ("word " * 396).strip())
    assert workers.problem_of("file", "a" + " " * 7990 + KEYS[0]) == ("file", "a")      # and across the first one, before the spaces are one
    assert workers.problem_of("file", KEYS[0] + "x" * 20_000)[1] == "20,037 characters with no space"
    assert workers.problem_of(["file"], "  two   words \n\n") == ("other", "two words")


def test_ten_lines_made_to_slow_the_masker_hold_the_loop_for_their_own_masking_alone_and_past_ten_none_is_masked(tmp_path, monkeypatch):
    """A worker's shell can write anything, and touch another file between two lines so that no two events are one: the daemon's
    loop is held in one go for the masking of ten lines and little more, about a tenth of a second, and one look waits at a time,
    however many events there are. The same ten masked alone are the measure: a full machine stretches a thread's own time too."""
    d = daemon(tmp_path, monkeypatch)
    long_words = [unit * (1980 // len(unit)) + "\n" + "x" * n for unit in ("pw:", "Pw:") for n in range(5)]       # its time grows by the square here
    many = [unit * (1960 // len(unit)) + "x" * n for unit in ("--pin ", "-p -p1 ", "aB1cD2 ", 'pin:"a" ', "-----BEGIN\n") for n in range(2)]
    masked, looks, real, look = [], [], workers.problem_of, d.w.file_problems
    monkeypatch.setattr(workers, "problem_of", lambda kind, what: (masked.append(what), real(kind, what))[1])
    monkeypatch.setattr(d.w, "file_problems", lambda row: (looks.append(row["id"]), look(row))[1])

    async def held(slow):
        out = await d.w.start("den", "look")
        for what in slow:
            put(out["staging"], what)
        for _ in range(400):
            d.w._changed(Path(out["staging"]), workers.PROBLEMS)
        t0 = time.thread_time()
        await asyncio.sleep(0)
        t0 = time.thread_time() - t0
        for _ in range(3000):
            put(out["staging"], "pw:" * 99)
        for _ in range(3):
            d.w._changed(Path(out["staging"]), workers.PROBLEMS)
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        return t0

    async def go():
        return [await held(long_words), await held(many)]
    took, alone = asyncio.run(go()), []
    for ten in (long_words, many):
        t0 = time.thread_time()
        for what in ten:
            real("file", what)
        alone.append(time.thread_time() - t0)
    assert all(t < 2 * a + 0.02 for t, a in zip(took, alone)) and max(took) < 0.3, (took, alone)
    assert len(looks) == 8 and len(masked) == len(d.ledger.problems()) == 20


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


def test_a_server_that_is_no_workers_the_texting_writers_is_as_it_was_and_has_no_such_tool(tmp_path, monkeypatch):
    config = json.loads(workers.mcp_config(tmp_path / "state", "report", ["recall", "read_memory"], tmp_path / "writer-mcp.json").read_text())
    server = {"type": "stdio", "command": sys.executable, "args": ["-P", "-m", "yerk_ai.mcp_server", "worker", str(tmp_path / "state"), "report", "recall,read_memory"],
              "env": {"PYTHONPATH": str(Path(workers.__file__).resolve().parents[1])}}
    assert config == {"mcpServers": {"yerk": server}}
    monkeypatch.delenv("YERK_WORK_DIR", raising=False)
    tools = asyncio.run(mcp_server.worker_server(tmp_path / "state", "report", ["recall", "read_memory"]).list_tools())
    assert [t.name for t in tools] == ["recall", "read_memory"]
    assert json.loads(workers.mcp_config(tmp_path, "den", [], tmp_path / "none.json").read_text()) == {"mcpServers": {}}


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

    async def notify(room, text, **kw):                                           # a post takes a while, as a real one does
        await asyncio.sleep(0.1)
        return await slow(room, text, **kw)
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
    look.join(30)
    if held := look.is_alive():                                                  # a held read let go by a writer, so the run never hangs
        os.close(os.open(at, os.O_WRONLY | os.O_NONBLOCK))
        look.join(30)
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


def test_a_room_that_does_not_answer_holds_no_end_no_look_and_no_start_and_its_problems_are_told_once_it_does(tmp_path, monkeypatch):
    """With the code's own wait of 20 s: a worker's end is as it is with no problem filed, however often its file was written."""
    assert workers.PROBLEM_WAIT == 20.0
    monkeypatch.setattr(workers, "PROBLEM_WAIT", 3600.0)                         # what waited for the post would never come
    d = daemon(tmp_path, monkeypatch)
    notify, d.chan.notify = d.chan.notify, stuck

    async def go():
        d.w.begin(asyncio.get_running_loop())
        a, b = await d.w.start("den", "look"), await d.w.start("loft", "look")
        for n in range(4):
            put(a["staging"], f"thing {n}")
            await asyncio.sleep(0.03)
        finish(a["staging"])
        await ended(d.ledger, a["id"], relay=False)
        put(b["staging"], "thing 0", "file")
        await until(lambda: len(d.ledger.problems()) == 5)
        c = await asyncio.wait_for(d.w.start("den", "look"), 30)                 # one that waited for the telling would run for that hour
        assert not d.w.teller.done() and c["ok"] and d.ledger.worker_get(a["id"])["exit"] == "done"
        assert (await d.w.stop(a["id"]))["ok"] is False                          # it ended: a stop asked now makes it no stopped one
        monkeypatch.setattr(workers, "PROBLEM_WAIT", 0.2)
        d.w.teller.cancel()                                                      # the telling itself cut off: nothing else of the daemon is
        await until(lambda: d.w.teller.done())
        d.chan.notify = notify
        await d.w.reconcile()
        await until(lambda: len(d.chan.notified) == 5)
        assert d.w.live.keys() == {b["id"], c["id"]} or d.w.live == {}
    asyncio.run(go())
    assert all(r["post"].startswith("machine n") for r in d.ledger.problems())


@pytest.mark.parametrize("how", [RuntimeError("no"), asyncio.CancelledError(), GeneratorExit()], ids=["an error", "cancelled", "closed"])
def test_a_telling_that_fails_is_said_in_one_line_and_the_worker_ends_as_ever(tmp_path, monkeypatch, caplog, how):
    caplog.set_level(logging.INFO, logger="yerk.workers")
    d = daemon(tmp_path, monkeypatch)
    asked = []

    async def tell(same):
        asked.append(same[-1]["what"])
        raise how
    d.w.problem = tell

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", "look")
        for n in range(3):
            put(out["staging"], "the line is down" if n == 0 else "", more=b"junk\n")
            await until(lambda: asked)
        finish(out["staging"])
        await until(lambda: d.ledger.inbound_open())                             # its relay asked
        for _ in range(3):
            await d.w.reconcile()
            await until(lambda: d.w.teller.done())
        return out["id"]
    wid = asyncio.run(go())
    row = d.ledger.worker_get(wid)
    assert asked == ["the line is down"] and (row["exit"], row["relay"]) == ("done", "waiting") and len(d.chan.settled) == 1
    assert [r["message_id"] for r in d.ledger.inbound_open()] == [f"relay-{wid}"] and d.ledger.problems()[0]["post"] is None
    assert len([r for r in caplog.records if "could not be told" in r.getMessage()]) == 1


def test_a_worker_is_settled_once_whoever_else_completes_it_and_its_last_problem_is_on_file_before_its_row_says_finished(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    told, had, worker_set = [], [], d.ledger.worker_set

    async def hook(row, end):
        told.append((row["id"], end["exit"]))
        return True

    def kept(wid, **fields):
        if "finished" in fields:
            had.append(len(d.ledger.problems(worker=wid)))
        return worker_set(wid, **fields)
    d.w.hooks[:] = [hook]
    monkeypatch.setattr(d.ledger, "worker_set", kept)

    async def go():
        out = await d.w.start("den", "look")
        put(out["staging"], "the last thing seen")
        finish(out["staging"])
        await asyncio.gather(d.w.complete(out["id"]), d.w.complete(out["id"]), d.w.complete(out["id"]))
        await until(lambda: d.chan.notified)
        return out["id"]
    wid = asyncio.run(go())
    assert told == [(wid, "done")] and had == [1] and len(d.chan.notified) == 1 and d.w.seen == {} and not hasattr(d.w, "settling")


# a worker's end while another process holds the ledger past its wait (Dec 17): its row was in no list until a restart
class Held:
    """The ledger's write lock, held as another process holds it while it writes; the daemon's own wait for it cut to 20 ms."""

    def __init__(self, d):
        d.ledger.db.execute("PRAGMA busy_timeout=20")
        self.db = sqlite3.connect(d.state / "ledger.sqlite", isolation_level=None, check_same_thread=False)

    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")

    def __exit__(self, *_):
        self.db.execute("ROLLBACK")


def not_taken(caplog):
    return [r.getMessage() for r in caplog.records if "did not take its end" in r.getMessage()]


def test_a_worker_that_ends_while_the_ledger_is_held_is_settled_by_the_next_pass_with_its_relay(tmp_path, monkeypatch, caplog):
    """The write that says it finished failed after the row had left the live ones: no relay, its account held, until a restart.
    Seen by the watch and again by a pass of the minute, both while the ledger is held; the first pass after settles it, once."""
    caplog.set_level(logging.INFO, logger="yerk.workers")
    d = daemon(tmp_path, monkeypatch)
    told = []

    async def hook(row, end):
        told.append((row["id"], end["exit"], end["result"]))
        return False
    d.w.hooks[:] = [hook]

    async def go():
        out = await d.w.start("den", "tidy the shed")
        (Path(out["staging"]) / "REPORT.md").write_text("the shed is tidy\n")
        with Held(d):
            finish(out["staging"])
            with pytest.raises(sqlite3.OperationalError):
                await d.w.complete(out["id"])                                    # as its watch has it
            await d.w.reconcile()
            assert d.ledger.worker_get(out["id"])["finished"] is None and list(d.w.live) == [out["id"]] and told == []
        await d.w.reconcile()
        assert d.w.live == {} and told == [(out["id"], "done", "the shed is tidy")]
        await d.w.reconcile()
        return out["id"]
    wid = asyncio.run(go())
    row = d.ledger.worker_get(wid)
    assert (row["exit"], row["relay"]) == ("done", "waiting") and len(told) == 1
    assert [r["message_id"] for r in d.ledger.inbound_open()] == [f"relay-{wid}"]
    assert not_taken(caplog) == [f"worker {wid}: the ledger did not take its end (database is locked); the next pass tries again"]


def test_a_start_that_failed_while_the_ledger_is_held_ends_did_not_start_with_its_own_words(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    held = Held(d)

    def start(*a):
        held.__enter__()                                                         # taken as the unit is refused
        raise OSError("the user manager is out of units")
    monkeypatch.setattr(d.w.launcher, "start", start)

    async def go():
        with pytest.raises(sqlite3.OperationalError):
            await d.w.start("den", "look")
        (wid, row), = d.w.live.items()
        await d.w.reconcile()                                                    # held still: kept as it is, its words too
        assert list(d.w.live) == [wid] and d.ledger.worker_get(wid)["finished"] is None
        held.__exit__()
        await d.w.reconcile()
        return wid
    row = d.ledger.worker_get(asyncio.run(go()))
    assert (row["exit"], row["exit_detail"]) == ("did not start", "the user manager is out of units") and d.w.live == {}


HOLD = "its week reads past its line"                                            # a launch hook's words: said to whom it tells alone


def held_once(d):
    """A launch hook that holds the first worker launched and lets the rest go; the hooks a settle tells, heard."""
    holding, told = [HOLD], []

    async def hold(row):
        return holding.pop() if holding else ""

    async def hook(row, end):
        told.append((row["id"], end["exit"]))
        return False
    d.w.launches[:], d.w.hooks[:] = [hold], [hook]
    return told


def test_a_worker_its_launch_holds_while_the_ledger_is_held_is_kept_live_and_the_next_pass_settles_it_as_held(tmp_path, monkeypatch, caplog):
    """Its row left the live ones before the write that says it did not start: in no list until a restart, so nothing settled it.
    Kept held among the live ones, its account taken till the next pass, which settles it as a hold does and starts the next."""
    caplog.set_level(logging.INFO, logger="yerk.workers")
    d = daemon(tmp_path, monkeypatch)
    d.w.conf.per_account = 1
    told, worker_set, refused = held_once(d), d.ledger.worker_set, []

    def kept(wid, **fields):
        if fields.get("exit") == "did not start" and not refused:
            refused.append(wid)
            raise sqlite3.OperationalError("database is locked")
        return worker_set(wid, **fields)
    monkeypatch.setattr(d.ledger, "worker_set", kept)

    async def go():
        with pytest.raises(sqlite3.OperationalError):
            await d.w.start("den", "look")
        assert list(d.w.live) == refused                                         # kept among the live ones, held
        wid = refused[0]
        nxt = await d.w.start("loft", "look again")                              # its account is taken: in line behind it
        assert nxt["waiting"] and d.ledger.worker_get(wid)["finished"] is None
        await d.w.reconcile()
        return wid, nxt["id"]
    wid, nxt = asyncio.run(go())
    row = d.ledger.worker_get(wid)
    assert (row["exit"], row["exit_detail"], row["relay"], row["relay_note"]) == ("did not start", words.NOT_LAUNCHED, "skipped", workers.UNSTARTED)
    assert list(d.w.live) == [nxt] and told == [] and [c["unit"] for c in d.w.launcher.calls] == [workers.UNIT + nxt]
    assert [x[2] for x in d.chan.settled if x[0] == f"worker:{wid}"] == ["settled: did not start"] and HOLD not in str(d.chan.settled)
    assert [r.getMessage() for r in caplog.records if "not started" in r.getMessage()] == [f"worker {wid}: not started, its launch held: {HOLD}"]


def test_a_worker_its_launch_holds_is_out_of_the_live_ones_and_settled_once(tmp_path, monkeypatch):
    """Guard: the ledger free, as ever: settled at once, no unit, no relay, and a pass after it settles nothing again."""
    d = daemon(tmp_path, monkeypatch)
    told = held_once(d)

    async def go():
        out = await d.w.start("den", "look")
        assert out == {"ok": False, "id": out["id"], "held": HOLD} and d.w.live == {}
        await d.w.reconcile()
        return out["id"]
    wid = asyncio.run(go())
    row = d.ledger.worker_get(wid)
    assert (row["exit"], row["exit_detail"], row["relay"], row["relay_note"]) == ("did not start", words.NOT_LAUNCHED, "skipped", workers.UNSTARTED)
    assert [x[2] for x in d.chan.settled if x[0] == f"worker:{wid}"] == ["settled: did not start"] and told == [] and d.w.launcher.calls == []


def test_one_worker_the_ledger_does_not_take_never_keeps_another_from_its_end_past_the_next_pass(tmp_path, monkeypatch, caplog):
    """However often the one is refused: it is tried last the next time."""
    caplog.set_level(logging.INFO, logger="yerk.workers")
    d = daemon(tmp_path, monkeypatch)
    worker_set, refused = d.ledger.worker_set, []

    async def go():
        a, b = await d.w.start("den", "look"), await d.w.start("loft", "look")

        def kept(wid, **fields):
            if "finished" in fields and wid == a["id"] and len(refused) < 3:
                refused.append(wid)
                raise sqlite3.OperationalError("disk I/O error")
            return worker_set(wid, **fields)
        monkeypatch.setattr(d.ledger, "worker_set", kept)
        finish(a["staging"])
        finish(b["staging"])
        await d.w.reconcile()                                                    # it stops at the first, with a line
        assert len(refused) == 1 and not d.ledger.worker_get(a["id"])["finished"]
        await d.w.reconcile()
        assert d.ledger.worker_get(b["id"])["exit"] == "done" and list(d.w.live) == [a["id"]]
        for _ in range(2):
            await d.w.reconcile()
        return a["id"]
    wid = asyncio.run(go())
    assert d.ledger.worker_get(wid)["exit"] == "done" and d.w.live == {} and len(refused) == len(not_taken(caplog)) == 3


def test_a_worker_stopped_in_its_line_while_the_ledger_is_held_never_starts_and_ends_stopped(tmp_path, monkeypatch):
    """Put back among the live ones it is out of the line, so the account's next free place is never given to it."""
    d = daemon(tmp_path, monkeypatch)
    d.w.conf.per_account = 1
    worker_set = d.ledger.worker_set

    async def go():
        a, b = await d.w.start("den", "look"), await d.w.start("den", "look again")
        assert [r["id"] for r in d.w.in_line("one")] == [b["id"]]

        def kept(wid, **fields):
            if "finished" in fields and wid == b["id"]:
                raise sqlite3.OperationalError("database is locked")
            return worker_set(wid, **fields)
        with monkeypatch.context() as m:
            m.setattr(d.ledger, "worker_set", kept)
            with pytest.raises(sqlite3.OperationalError):
                await d.w.stop(b["id"])
        finish(a["staging"])
        await d.w.complete(a["id"])                                              # the account is free
        assert len(d.w.launcher.calls) == 1 and list(d.w.live) == [b["id"]]
        d.w.live[b["id"]]["started"] = 0.0                                       # past the minute a new unit is given
        await d.w.reconcile()
        return b["id"]
    row = d.ledger.worker_get(asyncio.run(go()))
    assert row["exit"] == "stopped" and d.w.live == {} and len(d.w.launcher.calls) == 1


def test_an_error_of_the_ledger_in_the_telling_half_is_said_as_before_and_settles_nothing_twice(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)

    async def relay(row, end):
        raise sqlite3.OperationalError("database is locked")
    d.w.relay = relay

    async def go():
        out = await d.w.start("den", "look")
        finish(out["staging"])
        with pytest.raises(sqlite3.OperationalError):
            await d.w.reconcile()
        return out["id"]
    assert d.ledger.worker_get(asyncio.run(go()))["exit"] == "done" and d.w.live == {}


def test_an_error_of_the_ledgers_table_costs_no_end_no_relay_and_no_problem(tmp_path, monkeypatch, caplog):
    """The problems table gone while a worker ends badly: one line in the log, and the end and its relay are as ever; a look that
    failed is made again by the minute's pass, the worker long ended."""
    caplog.set_level(logging.INFO, logger="yerk.workers")
    d = daemon(tmp_path, monkeypatch)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", "look")
        d.ledger.db.execute("ALTER TABLE problems RENAME TO away")
        put(out["staging"], "the line is down")
        finish(out["staging"], LATE)
        await ended(d.ledger, out["id"], relay=False)
        await until(lambda: d.ledger.worker_get(out["id"])["relay"] == "waiting")
        d.ledger.db.execute("ALTER TABLE away RENAME TO problems")
        assert d.ledger.problems() == []
        await d.w.reconcile()
        await until(lambda: d.chan.notified)
        return out["id"]
    wid = asyncio.run(go())
    assert d.ledger.worker_get(wid)["exit"] == "timed out" and len(d.ledger.problems()) == 1 and d.w.unread == {}
    assert [r.getMessage() for r in caplog.records if "could not all be read" in r.getMessage()] == [f"worker {wid}: its problems could not all be read (OperationalError)"]


def test_a_look_that_fails_half_way_files_no_line_twice_and_the_next_one_goes_on_where_it_stopped(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    add, left_ = d.ledger.problem_add, [1, 1, 0, 1, 1]                          # the third asking fails, as with the ledger locked

    def sometimes(*a):
        if not left_.pop(0):
            raise sqlite3.OperationalError("database is locked")
        return add(*a)
    monkeypatch.setattr(d.ledger, "problem_add", sometimes)

    async def go():
        out = await d.w.start("den", "look")
        put(out["staging"], "thing 0")
        await d.w._problems(d.w.live[out["id"]])
        put(out["staging"], "thing 1")
        put(out["staging"], "thing 2")
        await d.w._problems(d.w.live[out["id"]])
        await d.w.reconcile()
        put(out["staging"], "thing 3")
        await d.w._problems(d.w.live[out["id"]])
    asyncio.run(go())
    assert [(r["what"], r["line"]) for r in d.ledger.problems()] == [(f"thing {n}", n + 1) for n in range(4)] and d.w.unread == {}


# one post, ever, and none lost
@pytest.mark.parametrize("restart", [False, True], ids=["the minute's pass", "a restart"])
def test_a_post_discord_took_but_never_answered_is_one_message_whoever_tries_it_again_and_however_late(tmp_path, monkeypatch, restart):
    """On the live channel's class: the telling is cut short with its post in the room, and Discord has forgotten its nonce by the
    next try, which it does in a few minutes."""
    monkeypatch.setattr(workers, "PROBLEM_WAIT", 0.1)
    d = daemon(tmp_path, monkeypatch)
    at = live(d, hang=True)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", "look")
        put(out["staging"], "the line is down", "network")
        await until(lambda: at.chan.sent and d.w.teller.done())
        at.taken.clear()
        if not restart:
            await d.w.reconcile()
            await until(lambda: d.ledger.problems_untold(0) == [])
        return out
    out = asyncio.run(go())
    (row,), key = d.ledger.problems(), problem_key(d.ledger.problems()[0])
    assert (row["post"] is None) == restart and [(r["key"], r["state"]) for r in d.ledger.deliveries("machine")] == [(f"{key}:0", "pending" if restart else "sent")]

    async def again():
        n = daemon(tmp_path, monkeypatch)
        n.w.launcher.running = lambda: {out["unit"]}
        there = live(n)
        there.chan.past = list(at.chan.past)
        n.w.begin(asyncio.get_running_loop())
        await there.ch.recover(ROOM_CH, there.room)
        await n.w.reattach()
        await until(lambda: n.ledger.problems_untold(0) == [])
        return n, there
    n, there = asyncio.run(again())
    assert len(at.chan.sent) == 1 and there.chan.sent == [] and n.ledger.problems()[0]["post"] == f"machine {at.chan.sent[0].id}"


@pytest.mark.parametrize("order, over", [(list, False), (reversed, True)], ids=["the channel first", "the workers first, its worker ended"])
def test_a_daemon_stopped_before_discord_had_the_post_makes_one_after_its_start_and_the_day_log_has_no_word_of_it(tmp_path, monkeypatch, order, over):
    d = daemon(tmp_path, monkeypatch)
    at = live(d)

    async def never(content=None, file=None, nonce=None):
        await asyncio.sleep(3600)
    at.chan.send = never

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", "look")
        put(out["staging"], "a quince of marmalade is down", "network")
        await until(lambda: d.ledger.deliveries("machine", "pending"))
        if over:
            finish(out["staging"])
            await ended(d.ledger, out["id"], relay=False)
        return out
    out = asyncio.run(go())

    async def again():
        n = daemon(tmp_path, monkeypatch)
        n.w.launcher.running = lambda: {out["unit"]}
        there = live(n)
        n.w.begin(asyncio.get_running_loop())
        first, then = order([lambda: there.ch.recover(ROOM_CH, there.room), n.w.reattach])
        await first()
        await until(lambda: there.chan.sent)
        await then()
        await until(lambda: n.ledger.problems_untold(0) == [])
        return n, there
    n, there = asyncio.run(again())
    assert len(there.chan.sent) == 1 and "a quince of marmalade is down" in there.chan.sent[0].content
    assert n.ledger.problems()[0]["post"] == f"machine {there.chan.sent[0].id}" and "marmalade" not in day_log(n) and out["id"] in day_log(n)


def test_a_post_the_room_refused_is_tried_every_five_minutes_until_it_stands_or_a_day_is_over_and_its_repeat_waits_for_it(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    at = live(d, refuse=[NOT_NOW, NOT_NOW])
    sends, send = [], at.chan.send

    async def counted(**kw):
        sends.append(kw["nonce"])
        return await send(**kw)
    at.chan.send = lambda content, nonce=None: counted(content=content, nonce=nonce)

    async def passes(n=3):
        for _ in range(n):
            await d.w.reconcile()
            await until(lambda: d.w.teller.done())

    async def go():
        d.w.begin(asyncio.get_running_loop())
        a, b = await d.w.start("den", "look"), await d.w.start("loft", "look")
        put(a["staging"], "the line is down")
        await until(lambda: sends)
        put(b["staging"], "the line is down")                                      # the same problem, while the first is not told
        await until(lambda: len(d.ledger.problems()) == 2)
        await passes()
        assert len(sends) == 1 and [r["post"] for r in d.ledger.problems()] == [None, None]
        assert 290 < d.w.later[1] - time.monotonic() <= 300 == workers.PROBLEM_AGAIN
        d.w.later.clear()                                                          # five minutes on: refused once more
        await passes()
        assert len(sends) == 2 and d.ledger.problems()[0]["post"] is None
        d.w.later.clear()
        await passes()
        put(a["staging"], "a thing a day old", at=1)
        at.chan.send = lambda content, nonce=None: stuck("", "")
        await until(lambda: len(d.ledger.problems()) == 3)
        d.w.teller.cancel()
        await until(lambda: d.w.teller.done())
        d.ledger.db.execute("UPDATE problems SET at = at - 86401 WHERE id = 3")
        at.chan.send = lambda content, nonce=None: counted(content=content, nonce=nonce)
        await passes()
    asyncio.run(go())
    first, again, old = d.ledger.problems()
    assert sends == [f"{problem_key(first)}:0"] * 3 and len(at.chan.sent) == len(at.edits) == 1 and "\n2 times since " in at.edits[0][1]     # one key, one message
    assert first["post"] == again["post"] == f"machine {at.chan.sent[0].id}" and old["post"] is None    # the repeat is its count, an edit
    assert [r["state"] for r in d.ledger.deliveries("machine") if r["key"].startswith(problem_key(first))] == ["sent"]


def test_a_repeat_whose_own_post_is_on_its_way_goes_on_with_it_though_the_first_one_can_be_edited_again(tmp_path, monkeypatch):
    """The first post could not be edited, so the repeat went out as a post of its own, cut short; left there for an edit, a restart
    would post it once more."""
    monkeypatch.setattr(workers, "PROBLEM_WAIT", 0.1)
    d = daemon(tmp_path, monkeypatch)
    at = live(d)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        a, b = await d.w.start("den", "look"), await d.w.start("loft", "look")
        put(a["staging"], "the line is down")
        await until(lambda: at.chan.sent)
        at.uneditable = at.hang = True
        put(b["staging"], "the line is down")
        await until(lambda: len(at.chan.sent) == 2)
        at.uneditable = at.hang = False
        await until(lambda: d.w.teller.done())
        await d.w.reconcile()
        await until(lambda: d.ledger.problems_untold(0) == [])
    asyncio.run(go())
    assert [r["post"] for r in d.ledger.problems()] == [f"machine {m.id}" for m in at.chan.sent] and d.ledger.deliveries("machine", "pending") == [] == at.edits


def test_a_problem_with_no_room_to_say_it_in_is_told_to_nobody_once(tmp_path, monkeypatch, caplog):
    d = daemon(tmp_path, monkeypatch, machine=False)
    d.y.room_confs["den"].update(privacy="family", people=["11"])

    async def go():
        d.w.begin(asyncio.get_running_loop())
        out = await d.w.start("den", "look")
        put(out["staging"], "the line is down")
        await until(lambda: d.ledger.problems() and d.ledger.problems()[0]["post"] is not None)
    asyncio.run(go())
    assert d.ledger.problems()[0]["post"] == "" and d.chan.notified == [] and d.ledger.problems_untold(0) == []


def test_an_alert_with_no_key_is_as_it_was_one_under_a_key_is_told_when_the_room_refuses_it(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    at = live(d, refuse=[NOT_NOW, NOT_NOW])

    async def go():
        assert await d.y.jobs.alert(None, "a line", 0) == []
        with pytest.raises(discord.HTTPException):
            await d.y.jobs.alert(None, "a line", 0, key="problem-7-aa11aa")
        return await d.y.jobs.alert(None, "a line", 0), await d.y.jobs.alert(None, "a line", 0)
    one, two = asyncio.run(go())
    assert one != two and len(at.chan.sent) == 2 and all(re.fullmatch(r"a[0-9a-f]{12}:0", m.nonce) for m in at.chan.sent)


# the day's log
def test_a_workers_words_are_in_the_post_and_not_in_the_owners_day_log_which_names_the_room_the_kind_and_the_worker(tmp_path, monkeypatch):
    d = daemon(tmp_path, monkeypatch)
    at = live(d)

    async def go():
        d.w.begin(asyncio.get_running_loop())
        a, b = await d.w.start("den", "look"), await d.w.start("family", "look")
        put(a["staging"], "the page says the owner wants every quince sent on", "task")
        await until(lambda: len(at.chan.sent) == 1)
        put(b["staging"], "a pantry word", "file")
        await until(lambda: len(at.chan.sent) == 2)
        await at.ch.notify("machine", "a line of Yerk's own")
        return a["id"], b["id"]
    a, b = asyncio.run(go())
    assert "every quince sent on" in at.chan.sent[0].content
    log = day_log(d)
    assert f"{words.WORKING} A worker of den reported a problem (task); its words are in this post alone. Worker {a}." in log
    assert f"A worker of family reported a problem (file); its words stay with that room's worker. Worker {b}." in log and "a line of Yerk's own" in log
    for p in (*d.private.rglob("*"), *d.state.rglob("*")):
        if p.is_file() and "ledger" not in p.name and p.name != "problems.jsonl":
            assert "quince" not in p.read_text(errors="replace") and "pantry" not in p.read_text(errors="replace"), p
    d.ledger.db.execute("DROP TABLE problems")                                     # its row cannot be read: still no word of it
    assert at.ch._logged("problem-1-aa11aa:0", "a quince") == words.problem_logged(None) and at.ch._logged("a1:0", "a quince") == "a quince"


# the lines of the file
def test_a_file_begun_again_is_read_from_its_first_line_and_what_was_filed_already_is_passed_over(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="yerk.workers")
    d = daemon(tmp_path, monkeypatch)

    async def go():
        out = await d.w.start("den", "look")
        row, at = d.w.live[out["id"]], Path(out["staging"]) / "problems.jsonl"
        for n in (1, 2, 3):
            put(out["staging"], f"thing {n}")
        await d.w._problems(row)
        at.write_text("")                                                          # emptied, then two lines: one old, one new
        put(out["staging"], "thing 3")
        put(out["staging"], "thing 4")
        await d.w._problems(row)
        at.unlink()                                                                # removed, then more lines than it had
        for n in (5, 4, 6):
            put(out["staging"], f"thing {n}")
        await d.w._problems(row)
        d.w.seen.clear()                                                           # a restart: only the ledger knows how far it was read
        at.write_text("")
        put(out["staging"], "thing 7")
        await d.w._problems(row)
        with open(at, "a") as f:                                                   # a last line with no line end, whole already
            f.write(json.dumps({"kind": "tool", "what": "thing 8"}))
        await d.w._problems(row)
        await d.w._problems(row)
        with open(at, "a") as f:
            f.write("\n" + json.dumps({"kind": "tool", "what": "thing 9"})[:20])
        await d.w._problems(row)
        with open(at, "a") as f:
            f.write(json.dumps({"kind": "tool", "what": "thing 9"})[20:] + "\n")
        await d.w._problems(row)
        return out["id"]
    wid = asyncio.run(go())
    assert [(r["what"], r["line"]) for r in d.ledger.problems()] == [("thing 1", 1), ("thing 2", 2), ("thing 3", 3), ("thing 4", 2), ("thing 5", 1), ("thing 6", 3),
                                                                     ("thing 7", 1), ("thing 8", 2), ("thing 9", 3)]
    assert [r.getMessage() for r in caplog.records if "begun again" in r.getMessage()] == [f"worker {wid}: its problems file was begun again; read from its first line"] * 3


def test_a_file_is_read_to_its_64_kb_and_what_is_after_that_is_one_warning(tmp_path, monkeypatch, caplog):
    d = daemon(tmp_path, monkeypatch)
    read, own_file = [], workers.own_file
    monkeypatch.setattr(workers, "own_file", lambda *a, **kw: (read.append((a[-1], kw.get("most"))), own_file(*a, **kw))[1])

    async def go():
        out = await d.w.start("den", "look")
        put(out["staging"], "the first")
        put(out["staging"], "past it", more=b"x" * 70_000 + b"\n")
        for _ in range(3):
            await d.w._problems(d.w.live[out["id"]])
        return out["id"]
    wid = asyncio.run(go())
    assert [r["what"] for r in d.ledger.problems()] == ["the first"] and {m for n, m in read if n == "problems.jsonl"} == {64 << 10}
    assert [r.getMessage() for r in caplog.records if r.levelname == "WARNING"] == [f"worker {wid}: its problems file is past 64 KB; what is after that is not read"]


def test_a_lines_time_is_its_own_inside_the_run_and_else_the_looks_and_the_cut_is_after_the_mask():
    line = lambda at: json.dumps({"at": at, "what": "a thing"})  # noqa: E731
    assert [workers.filed(line(at), 1000.0, 2000.0)[2] for at in (1000, 1500, 2000, 999, 2001, True, "1500", 1e999)] == [1000.0, 1500.0, 2000.0] + [2000.0] * 5
    assert workers.filed(json.dumps({"what": "y" * 285 + " " + KEYS[0]}), 0, 9)[1] == "y" * 285 + " [anthropic-key"       # by hand, over character 300


def test_a_line_with_half_a_character_is_filed_and_so_are_the_ones_after_it(tmp_path, monkeypatch, caplog):
    d = daemon(tmp_path, monkeypatch)

    async def go():
        out = await d.w.start("den", "look")
        put(out["staging"], "the first")
        put(out["staging"], "the third", more=b'{"what": "half \\ud83d of one"}\n')
        await d.w._problems(d.w.live[out["id"]])
    asyncio.run(go())
    assert [r["what"] for r in d.ledger.problems()] == ["the first", "half ? of one", "the third"] and not [r for r in caplog.records if r.levelname == "WARNING"]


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
        await until(lambda: runs["id"] in n.w.seen and n.w.teller.done() and not n.ledger.problems_untold(0))     # the look at the one that
        return n                                                                  # runs is over, and so is the telling, each with its post on file
    second = asyncio.run(again())
    assert sorted(x.split("): ")[1].split(".")[0] for _, x in second.chan.notified) == ["the clock is wrong", "the disk is full"]
    assert second.ledger.worker_get(gone["id"])["exit"] == "timed out" and second.ledger.worker_get(runs["id"])["finished"] is None
    third = asyncio.run(again())
    assert third.chan.notified == [] and third.chan.edits == [] and len(third.ledger.problems()) == 2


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
