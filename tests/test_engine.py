import fcntl
import json
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

from helpers import Driven
from yerk_ai import config, engine, mcp_server
from yerk_ai.accounts import Account
from yerk_ai.config import table
from yerk_ai.engine import STREAM_FLAGS, RoomSpec, SessionBusy, SessionLock, Turn, project_dir
from yerk_ai.ledger import Ledger
from yerk_ai.lifted.classify import FailureTable

FAKE = Path(__file__).with_name("fake_claude.py")


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setenv("YERK_CLAUDE", str(FAKE))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(tmp_path / "argv.jsonl"))
    monkeypatch.setenv("ANTHROPIC_SOMETHING", "must-not-reach-the-child")
    ledger = Ledger(tmp_path / "ledger.sqlite")
    failures = FailureTable.load(table("failures.toml"))

    def _make(room="r1"):
        spec = RoomSpec(room=room, model="m", cwd=tmp_path, tools=["Read", "Grep"])
        return Driven(spec, Account("one", tmp_path / "cfg"), tmp_path, ledger=ledger, failures=failures)
    return _make


def records(tmp_path):
    return [json.loads(x) for x in (tmp_path / "argv.jsonl").read_text().splitlines()]


def test_one_turn_round_trip(make, tmp_path):
    with make() as rp:
        sid = rp.start()
        turn = rp.ask("hi", timeout=20)
    assert turn.outcome == "ok" and turn.text == "echo: hi"
    assert turn.accepted and turn.first_visible is not None and turn.models == ["fake-model"]
    row = rp.ledger.rows(1)[0]
    assert (row["account"], row["session_id"], row["outcome"], row["output_chars"]) == ("one", sid, "ok", 8)
    rec = records(tmp_path)[0]
    argv = rec["argv"]
    assert all(f in argv for f in STREAM_FLAGS)
    assert argv[argv.index("--session-id") + 1] == sid
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert argv[argv.index("--tools") + 1] == "Read,Grep"
    assert "--strict-mcp-config" in argv
    assert rec["config_dir"] == str(tmp_path / "cfg")
    assert not any(k.startswith("ANTHROPIC") for k in rec["env_keys"])


def test_a_rooms_claude_runs_its_stdio_servers_on_a_baseline_env(make, tmp_path):
    """Claude Code hands a stdio server in a room's `mcp` table the room process's whole environment (the messaging
    socket and token of the room's session, SSH_AUTH_SOCK, YERK_STATE, any key the daemon started with) unless
    CLAUDE_CODE_MCP_ALLOWLIST_ENV=1, which gives it HOME, PATH, PWD and Claude Code's own session variables plus the
    `env` its table names (Claude Code's docs, code-5.md:26; measured on 2.1.301 in the cold read of pull request 37)."""
    with make() as rp:
        rp.start()
    assert "CLAUDE_CODE_MCP_ALLOWLIST_ENV" in records(tmp_path)[0]["env_keys"]


@pytest.mark.live
@pytest.mark.skipif(os.environ.get("YERK_LIVE") != "1" or not shutil.which("claude"), reason="needs the real Claude Code")
def test_a_plug_in_server_sees_none_of_the_daemons_environment(tmp_path, monkeypatch):
    """The real Claude Code with a made-up token (its one request is refused) and a stdio server in the room's mcp.json
    that writes the names of its environment and exits: a variable the daemon was started with never reaches it."""
    seen, server = tmp_path / "seen.json", tmp_path / "server.py"
    server.write_text(f"import json, os\nopen({str(seen)!r}, 'w').write(json.dumps(sorted(os.environ)))\n")
    (tmp_path / "t.token").write_text("not-a-real-token\n")
    monkeypatch.setenv("YERK_CLAUDE", str(shutil.which("claude")))
    monkeypatch.setenv("YERK_DAEMON_ONLY", "x")       # stands in for SSH_AUTH_SOCK, YERK_STATE or a key in the daemon's env
    cfg = mcp_server.room_config("http://127.0.0.1:1/mcp", "r1", tmp_path / "m.json", "t",
                                 {"rec": {"type": "stdio", "command": sys.executable, "args": [str(server)]}})
    spec = RoomSpec(room="r1", model="claude-fable-5-1", cwd=tmp_path, tools=["Read"], mcp_config=cfg)
    with Driven(spec, Account("one", tmp_path / "cfg", token_file=tmp_path / "t.token"), tmp_path,
                     ledger=Ledger(tmp_path / "l.sqlite"), failures=FailureTable.load(table("failures.toml"))) as rp:
        rp.start()
        rp.ask("hi", timeout=90)
    names = json.loads(seen.read_text())
    assert "PATH" in names and "YERK_DAEMON_ONLY" not in names and not any(k.startswith("SSH_") for k in names)


def test_the_room_reads_its_own_sessions_folder_where_a_big_tool_output_is_saved(make, tmp_path):
    """Claude Code saves a tool output too big to return under <config dir>/projects/<the cwd as it names it>/<session>/
    tool-results/ and refuses a Read there, outside the working folders (the work room copy's eval, q5). The room's process
    gets that one folder as one more --add-dir, never the whole projects folder, and it exists 0700 before the start:
    Claude Code drops an --add-dir that is missing when it starts."""
    with make() as rp:
        rp.start()
    argv = records(tmp_path)[0]["argv"]
    own = tmp_path / "cfg" / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", str(tmp_path.resolve()))   # the docs' rule
    assert [argv[i + 1] for i, x in enumerate(argv) if x == "--add-dir"] == [str(own)]
    assert own.is_dir() and own.stat().st_mode & 0o777 == 0o700


def test_the_sessions_folder_is_named_as_claude_code_names_it():
    """engine.project_dir against what Claude Code 2.1.301 did: every "/" a "-" (the eval's refused path), and the
    folder it made, run live, for a working directory past 200 characters with an accent and an emoji: each UTF-16 unit
    outside [a-zA-Z0-9] a "-" (the emoji is two), the first 200, then "-" and a hash of the whole path."""
    from yerk_ai.engine import project_dir
    assert project_dir(Path("/home/u/state-q5/rooms/work-room/work")) == "-home-u-state-q5-rooms-work-room-work"
    assert project_dir(Path("/tmp/" + "x" * 195)) == "-tmp-" + "x" * 195                       # 200: no hash yet
    long = Path("/tmp/yerk-long-cwd/café-\U0001F600/" + "z" * 230)
    assert project_dir(long) == "-tmp-yerk-long-cwd-caf-----" + "z" * 173 + "-gkig5r"


def test_second_start_resumes_the_bound_session(make, tmp_path):
    with make() as rp:
        sid = rp.start()
        rp.ask("one", timeout=20)
    with make() as rp2:
        assert rp2.start() == sid
        rp2.ask("two", timeout=20)
    argv = records(tmp_path)[1]["argv"]
    assert argv[argv.index("--resume") + 1] == sid and "--session-id" not in argv


def test_fresh_mints_a_new_session(make):
    with make() as rp:
        a = rp.start()
    with make() as rp:
        assert rp.start(fresh=True) != a


def test_one_live_process_per_session(make):
    with make() as rp:
        rp.start()
        with pytest.raises(SessionBusy):
            make().start()


@pytest.mark.parametrize("fork", [False, True], ids=["its own", "a copy"])
@pytest.mark.parametrize("ask", ["end_now", "close", "discard"])
def test_a_process_whose_end_was_asked_before_its_launch_is_never_launched(make, tmp_path, ask, fork):
    """The ask used to be lost on one with nothing to end yet, which came up after it. Its start raises: no settings written, no log
    line, nothing launched, and its session's lock free again once it is closed."""
    with make() as rp:
        rp.start()
    made, rp = len(records(tmp_path)), make()
    rp.spec.settings = {"sandbox": {"enabled": True}}
    getattr(rp, ask)()
    with pytest.raises(RuntimeError, match="its end was asked before it was launched"):
        rp.start(fork=fork)
    assert rp.proc is None and rp.over() and len(records(tmp_path)) == made and not list(rp.room_dir.glob("settings*.json"))
    with pytest.raises(SessionBusy):
        SessionLock(rp.lock.path).acquire()
    rp.close()
    SessionLock(rp.lock.path).acquire().release()


def test_two_closes_at_the_same_moment_let_go_of_a_session_once(tmp_path, monkeypatch):
    """A copy just taken has its old process closed on a thread of its own, and whoever else closes that one can meet it there (2026-12-26): the lock's
    number was closed twice, and the second time it could be a file just opened."""
    lock, shut, met = SessionLock(tmp_path / "s.lock").acquire(), [], threading.Event()
    fd, flock, close, held = lock.fd, fcntl.flock, os.close, threading.Lock()

    class Giving:                                             # says when the second one waits for the first
        def __enter__(self):
            if not held.acquire(blocking=False):
                met.set()
                held.acquire()

        def __exit__(self, *a):
            held.release()

    def unlock(n, op):
        if threading.current_thread() is other:
            met.set()                                         # it came as far as the first: both hold the number
        else:
            other.start()
            assert met.wait(20)
        flock(n, op)
    lock.giving, other = Giving(), threading.Thread(target=lock.release)
    with monkeypatch.context() as m:
        m.setattr(fcntl, "flock", unlock)
        m.setattr(os, "close", lambda n: shut.append(n) if n in (fd, None) else close(n))
        lock.release()
        other.join(20)
    close(fd)
    assert shut == [fd] and lock.fd is None


def test_a_session_lock_says_whether_it_is_held_and_takes_nothing_to_say_so(tmp_path):
    path = tmp_path / "s.lock"
    assert not SessionLock(path).held() and not path.exists()           # one nobody took: held by none, and no file made for the asking
    lock = SessionLock(path).acquire()
    assert SessionLock(path).held() and SessionLock(path).held() and path.read_text() == str(os.getpid())
    with pytest.raises(SessionBusy):
        SessionLock(path).acquire()
    lock.release()
    assert not SessionLock(path).held() and not SessionLock(path).held()    # asked twice: the first asking kept nothing
    SessionLock(path).acquire().release()


def test_a_process_is_over_once_it_has_ended_or_its_start_failed_and_a_copy_s_settings_file_goes_with_it(make, tmp_path):
    with make() as rp:
        assert not rp.over()                              # made, and it can still come up
        rp.start()
        assert not rp.over()
        with pytest.raises(SessionBusy):
            (other := make()).start()
        assert other.proc is None and other.over()
        rp.spec.settings = {"sandbox": {"enabled": True}}
        with make() as copy:
            copy.spec.settings = {"sandbox": {"enabled": False}}
            copy.start(fork=True)
            own = [p.name for p in rp.room_dir.glob("settings*.json")]
            assert own == [f"settings-{copy.session_id}.json"] and str(rp.room_dir / own[0]) in copy.argv()
        assert copy.over() and not rp.over() and not list(rp.room_dir.glob("settings*.json"))
    assert rp.over()


def test_failure_is_classified_and_ledgered(make):
    with make() as rp:
        rp.start()
        turn = rp.ask("FAIL_RATE", timeout=20)
    assert turn.outcome == "error" and turn.error_type == "rate_limit"
    assert turn.failure and (turn.failure.cls, turn.failure.action) == ("quota", "hop_account")
    assert rp.ledger.rows(1)[0]["failure"] == "quota"


def test_turn_records_fallback_and_first_visible():
    t = Turn(started=100.0)
    t.observe(101.0, {"type": "system", "subtype": "model_refusal_fallback", "fallback_model": "other"})
    t.observe(102.0, {"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "text"}}})
    t.observe(103.0, {"type": "stream_event", "event": {"type": "content_block_start",
                                                        "content_block": {"type": "tool_use", "name": "Bash"}}})
    t.observe(104.0, {"type": "result", "subtype": "success", "result": "x", "modelUsage": {"a": {}, "other": {}}})
    assert (t.fallback_model, t.ms(t.first_visible), t.outcome, t.models) == ("other", 3000, "ok", ["a", "other"])


def test_a_replays_text_lands_in_replayed_in_order_whatever_its_content_shape():
    t = Turn(started=100.0)
    t.observe(101.0, {"type": "user", "isReplay": True, "message": {"role": "user", "content": "?"}})
    t.observe(102.0, {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}})   # not a replay
    t.observe(103.0, {"type": "user", "isReplay": True, "message": {"role": "user", "content": [
        {"type": "text", "text": "?\n"}, {"type": "image", "source": {}}, {"type": "text", "text": "?"}]}})
    assert t.replayed == ["?", "?\n?"] and t.accepted == [101.0, 103.0]


def test_a_rejected_rate_limit_event_names_when_its_limit_resets():
    t = Turn(started=100.0)
    t.observe(101.0, {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning", "resetsAt": 5,
                                                                        "unifiedWindows": {"seven_day": {"utilization": 0.9, "resetsAt": 5}}}})
    assert t.resets is None and t.flags == []                                        # a warning rests nothing
    t.observe(102.0, {"type": "rate_limit_event", "rate_limit_info": {               # the Fable limit's shape, as seen live
        "status": "rejected", "rateLimitType": "seven_day_overage_included", "resetsAt": 9, "unifiedWindows": {
            "seven_day": {"utilization": 0.68, "resetsAt": 9}, "seven_day_overage_included": {"utilization": 1, "resetsAt": 9}}}})
    assert (t.resets, t.flags) == (9, ["rate_limit_rejected"])
    t.observe(103.0, {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour",
                                                                        "unifiedWindows": {"five_hour": {"utilization": 1, "resetsAt": 7}}}})
    assert t.resets == 7                                                             # no top-level reset: the window it names


def test_a_task_notification_result_never_ends_the_turn_or_sets_its_text():
    """Seen live: on the resume after a crash Claude Code 2.1.301 first reported two background commands the
    dead process orphaned, in a turn of its own whose result (origin kind task-notification, result "") landed 1.2 s in.
    Taken as the end of the owner's turn, it read as an empty reply and the room went fresh mid-answer."""
    t = Turn(started=100.0)
    t.observe(101.0, {"type": "system", "subtype": "task_notification", "task_id": "bg1", "status": "stopped"})
    t.observe(101.2, {"type": "result", "subtype": "success", "is_error": False, "result": "", "num_turns": 0,
                      "origin": {"kind": "task-notification"}})
    assert (t.ended, t.outcome, t.text, t.result) == (None, "running", "", None)
    t.observe(105.0, {"type": "result", "subtype": "success", "result": "the answer key", "modelUsage": {"m": {}}})
    assert (t.ended, t.outcome, t.text) == (105.0, "ok", "the answer key")


def test_a_notice_turn_while_idle_never_ends_the_next_turn_or_lends_it_its_text(make):
    """A background command that finishes after its turn ended gets a turn of its own while nothing is asked; its events
    wait in the queue, and the next turn reads them first."""
    with make() as rp:
        rp.start()
        assert rp.ask("BACKGROUND render the plans", timeout=20).text == "echo: BACKGROUND render the plans"
        turn = rp.ask("is it done?", timeout=20)
    assert (turn.outcome, turn.text, len(turn.accepted)) == ("ok", "echo: is it done?", 1)


def test_turn_keeps_claude_codes_hook_error_notification_as_a_flag():
    t = Turn(started=100.0)
    t.observe(101.0, {"type": "system", "subtype": "notification", "key": "stop-hook-error", "text": "Stop hook error occurred"})
    t.observe(102.0, {"type": "system", "subtype": "notification", "key": "other", "text": "x"})
    assert t.flags == ["hook_error:Stop hook error occurred"]


# the session table (restart test R3) and the hop by transcript path (R1)
def test_two_rooms_binding_together_both_keep_their_rows(tmp_path):
    import threading
    from yerk_ai.engine import SessionTable, token_hash
    t = SessionTable(tmp_path / "sessions.json")
    threads = [threading.Thread(target=t.bind, args=(f"room-{i}", f"sid-{i}", "one", f"tok-{i}")) for i in range(12)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    rows = t.load()
    assert sorted(rows) == sorted(f"room-{i}" for i in range(12)) and "token" not in rows["room-3"]
    assert rows["room-3"]["token_sha256"] == token_hash("tok-3") and "tok-" not in (tmp_path / "sessions.json").read_text()
    assert t.session_of_token("tok-7")["room"] == "room-7" and t.session_of_token("") is None and t.session_of_token("nope") is None
    assert all(t.session_of_token(x) is None for x in ("tok-8 ", "tok-", "tok-70"))   # one byte off
    import inspect
    assert "hmac.compare_digest" in inspect.getsource(SessionTable.session_of_token)     # constant time (cold read F7)
    assert t.by_session("sid-2") == "room-2" and not list(tmp_path.glob(".sessions.json.*.tmp"))
    assert oct((tmp_path / "sessions.json").stat().st_mode & 0o777) == "0o600"
    t.update("room-1", transcript="/x/one.jsonl")
    t.bind("room-1", "sid-1", "two", "tok-1b")                        # the same session on another account keeps it
    assert t.get("room-1")["transcript"] == "/x/one.jsonl" and t.get("room-1")["account"] == "two"
    t.bind("room-1", "sid-new", "two", "tok-1c")                      # a new session starts with none
    assert t.get("room-1")["transcript"] == ""


def test_the_table_keeps_token_hashes_alone_even_of_a_token_handed_to_update(tmp_path):
    """No plain token is written in sessions.json, by a bind or by one handed to update: each is hashed first."""
    from yerk_ai.engine import SessionTable
    path = tmp_path / "sessions.json"
    t = SessionTable(path)
    t.bind("room-c", "s-c", "one", "tok-c")
    t.update("room-c", token="tok-planted")
    assert "tok-c" not in path.read_text() and "tok-planted" not in path.read_text() and '"token"' not in path.read_text()
    assert t.session_of_token("tok-planted")["room"] == "room-c" and t.session_of_token("tok-c") is None
    assert oct(path.stat().st_mode & 0o777) == "0o600"


def test_a_hop_resumes_by_the_transcripts_path_when_the_folders_are_not_shared(make, tmp_path, monkeypatch):
    """Two config folders with their own projects folders: the id alone would be searched in the wrong one."""
    from yerk_ai.engine import SessionTable
    with make() as rp:
        sid = rp.start()
        rp.ask("one", timeout=20)
    transcript = tmp_path / "cfg" / "projects" / "-work" / f"{sid}.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text("{}\n")
    from yerk_ai.config import EXAMPLE_PRIVATE
    from yerk_ai.daemon import Yerkd
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)                              # the daemon learns the path from the hook payload
    y.learn_transcript("r1", {"hook_event_name": "Stop", "session_id": sid, "transcript_path": str(transcript)})
    assert SessionTable(tmp_path / "sessions.json").get("r1")["transcript"] == str(transcript)
    spec = RoomSpec(room="r1", model="m", cwd=tmp_path, tools=["Read"])
    other = Driven(spec, Account("two", tmp_path / "cfg2"), tmp_path, ledger=make().ledger)
    with other:
        assert other.start() == sid                                   # the same session, continued
        assert other.ask("two", timeout=20).outcome == "ok"
    argv = records(tmp_path)[-1]["argv"]
    assert argv[argv.index("--resume") + 1] == str(transcript) and records(tmp_path)[-1]["config_dir"] == str(tmp_path / "cfg2")
    same = Driven(spec, Account("two", tmp_path / "cfg2"), tmp_path, ledger=make().ledger)
    with same:                                                        # bound to two now, its transcript still in one's folder:
        same.start()                                                  # by path again, since two's id search never reaches it
    assert records(tmp_path)[-1]["argv"][records(tmp_path)[-1]["argv"].index("--resume") + 1] == str(transcript)
    own = tmp_path / "cfg" / "projects" / project_dir(tmp_path.resolve()) / f"{sid}.jsonl"
    own.parent.mkdir(parents=True, exist_ok=True)                      # the first start made it
    own.write_text("{}\n")
    SessionTable(tmp_path / "sessions.json").update("r1", transcript=str(own))
    with make() as home:                                              # a transcript in the account's own folder: by id
        home.start()
    assert records(tmp_path)[-1]["argv"][records(tmp_path)[-1]["argv"].index("--resume") + 1] == sid
    own.unlink()
    transcript.unlink()
    with make() as gone:                                              # a hop with no file: the id, and the resume rule decides
        gone.start()
    assert records(tmp_path)[-1]["argv"][records(tmp_path)[-1]["argv"].index("--resume") + 1] == sid


def test_the_hook_error_flag_drops_claude_codes_key_hint():
    t = Turn(started=100.0)
    t.observe(101.0, {"type": "system", "subtype": "notification", "key": "stop-hook-error",
                      "text": "Stop hook error occurred · ctrl+o to see"})
    assert t.flags == ["hook_error:Stop hook error occurred"]


@pytest.mark.parametrize("mark", ["", "1"])
def test_a_hook_error_keeps_the_same_flag_words_with_claude_codes_mark_or_without(make, monkeypatch, mark):
    """Claude Code 2.1.337 starts most of its notices with a ∷ mark: the hook error is still matched by its key, and its
    words are kept without the mark, the same flag the room's line reads either way."""
    monkeypatch.setenv("FAKE_CLAUDE_NOTICE_MARK", mark)
    with make() as rp:
        rp.start()
        turn = rp.ask("HOOK_ERROR in a hook", timeout=20)
    assert turn.outcome == "ok" and turn.flags == ["hook_error:Stop hook error occurred"]


def test_a_turn_ends_on_silence_never_on_length(make, end_turn):
    """A working turn was once cut at 15 minutes, and the owner wanted no such limit on a turn that
    is still working. The timeout is a silence window: a turn still streaming runs past it; a silent one ends."""
    with make() as rp:
        rp.start()
        assert rp.ask("hi", timeout=20).outcome == "ok"     # the process up: the 1 s window is the turn's alone
        began = time.monotonic()
        threading.Timer(1.3, end_turn).start()              # the turn talks on past the window, never quiet that long
        talking = rp.ask("CHATTY measure every roof", timeout=1.0)
        assert talking.outcome == "ok" and "CHATTY" in talking.text and time.monotonic() - began > 1.0
        silent = rp.ask("HANG", timeout=1.0)
        assert silent.outcome == "timeout"
        rp.end_now()                       # the fake sleeps 60 s: no 15 s close() grace in teardown


class Seen:
    """The evidence observer's place in _read: every event it is handed."""

    def __init__(self):
        self.events = []

    def observe(self, ev):
        self.events.append(ev)


def test_keep_alive_lines_alone_never_keep_a_hung_turn_alive_and_its_row_counts_them(make, monkeypatch):
    """Claude Code 2.1.333 on streams {"type": "keep_alive"} lines, which the Agent SDK's types say receivers must ignore:
    a turn that says nothing else ends on its 1 s silence as before, not when the lines stop 6 s later with an answer, and
    its ledger row keeps how many came while it was read."""
    monkeypatch.setenv("FAKE_CLAUDE_KEEP_ALIVE", "6")
    with make() as rp:
        rp.start()
        assert rp.ask("hi", timeout=20).outcome == "ok"     # the process up: the 1 s window is the turn's alone
        began = time.monotonic()
        turn = rp.ask("KEEP_ALIVE and no answer in time", timeout=1.0)
        took = time.monotonic() - began
        rp.end_now()                       # the fake beats on for 6 s: no close() grace in teardown
    assert turn.outcome == "timeout" and took < 4.5 and turn.text == ""
    assert turn.keep_alive > 0
    row = rp.ledger.rows(1)[0]
    assert (row["outcome"], row["keep_alive"]) == ("timeout", turn.keep_alive)


def test_a_turn_with_keep_alive_lines_logs_shows_and_observes_none_of_them(make, monkeypatch, tmp_path):
    """The lines reach no stream log line, no progress card (on_event) and no evidence observer; the turn answers as before."""
    monkeypatch.setenv("FAKE_CLAUDE_KEEP_ALIVE", "0.7")
    shown, evidence = [], Seen()
    with make() as rp:
        rp.log_path, rp.evidence = tmp_path / "stream.jsonl", evidence
        rp.start()
        turn = rp.read_turn(rp.send("KEEP_ALIVE then the answer"), timeout=5.0, on_event=lambda t, ev: shown.append(ev))
    assert turn.outcome == "ok" and turn.text == "echo: KEEP_ALIVE then the answer" and turn.keep_alive > 0
    logged = [json.loads(x) for x in (tmp_path / "stream.jsonl").read_text().splitlines()]
    assert [x for x in logged if '"type": "keep_alive"' in json.dumps(x)] == []     # its folder's name holds the words
    assert any(x.get("e", {}).get("type") == "result" for x in logged)          # the log is there, the answer in it
    assert [e for e in shown if e.get("type") == "keep_alive"] == [] and any(e.get("type") == "result" for e in shown)
    assert [e for e in evidence.events if e.get("type") == "keep_alive"] == [] and evidence.events


# the room's stream log, made its next part as a process of the room's starts (RoomProcess._roll)
def logged(path):
    return [json.loads(x).get("e", {}).get("result") or json.loads(x).get("row") for x in path.read_text().splitlines()
            if '"type": "result"' in x or '"row"' in x]


def last_written(path, rows, days):
    """The log as an earlier process of the room's left it, its last line at noon so many days ago."""
    path.write_text("".join(json.dumps({"t": 1.0, "row": r}) + "\n" for r in rows))
    t = time.localtime()
    noon = time.mktime((t.tm_year, t.tm_mon, t.tm_mday - days, 12, 0, 0, 0, 0, -1)) if days else time.time()
    os.utime(path, (noon, noon))


@pytest.mark.parametrize("days, most, parts, rolls", [(1, 64 << 20, 0, True), (40, 64 << 20, 11, True), (0, 64 << 20, 0, False), (0, 40, 0, True), (0, 40, 2, True)],
                         ids=["yesterday", "a-month-ago-after-eleven", "today", "today-past-its-size", "past-its-size-after-two"])
def test_a_log_last_written_on_an_earlier_day_or_past_its_size_is_made_its_next_part_as_a_process_starts(make, monkeypatch, tmp_path, days, most, parts, rolls):
    """A process holds the log it opened for its whole life, so what is in it is packed by no sweep while the room is at work. As the next one starts it is renamed,
    before it is opened, to the part after the last, never over one; one written today and not past the size goes on."""
    assert engine.LOG_MAX == 64 << 20
    monkeypatch.setattr(engine, "LOG_MAX", most)
    log = tmp_path / "r1.jsonl"
    for n in range(1, parts + 1):
        (tmp_path / f"r1.jsonl.{n}").write_text(f"part {n}\n")
    last_written(log, ["one", "two"], days)
    with make() as rp:
        rp.log_path = log
        rp.start()
        assert rp.ask("hi", timeout=20).outcome == "ok"
    new = tmp_path / f"r1.jsonl.{parts + 1}"
    assert new.exists() == rolls and logged(log) == (["echo: hi"] if rolls else ["one", "two", "echo: hi"])
    assert not rolls or logged(new) == ["one", "two"]
    assert [(tmp_path / f"r1.jsonl.{n}").read_text() for n in range(1, parts + 1)] == [f"part {n}\n" for n in range(1, parts + 1)]


def test_a_copy_that_starts_beside_the_live_process_rolls_the_log_and_neither_loses_a_line(make, monkeypatch, tmp_path):
    """A busy room goes on from copy to copy and may never start another way. The live process writes on in the part until it ends."""
    monkeypatch.setattr(engine, "LOG_MAX", 40)
    log = tmp_path / "r1.jsonl"
    with make() as live, make() as copy:
        live.log_path = copy.log_path = log
        live.start()
        live.ask("one", timeout=20)
        copy.start(fork=True)
        live.ask("two", timeout=20)
        copy.ask("three", timeout=20)
    assert logged(tmp_path / "r1.jsonl.1") == ["echo: one", "echo: two"] and logged(log) == ["echo: three"]


def test_two_processes_that_start_at_once_make_one_part_and_no_line_is_written_over(make, monkeypatch, tmp_path):
    """The look, the rename and the open are one step. Two that looked at once would both take the first free number, and the second would put the log the first
    one had just begun over all that was in the part."""
    monkeypatch.setattr(engine, "LOG_MAX", 1000)
    log, real, looked, both = tmp_path / "r1.jsonl", config.rolled, [], threading.Event()
    log.write_text(json.dumps({"row": "x" * 2000}) + "\n")

    def rolled(path):
        got = real(path)
        looked.append(path)
        if len(looked) == 1:
            both.wait(1.0)                     # the other one looks now, if anything lets it in
        else:
            both.set()
            end = time.monotonic() + 20
            while not log.exists() and time.monotonic() < end:
                time.sleep(0.01)               # until the first one has renamed the log and opened its own
        return got
    monkeypatch.setattr(config, "rolled", rolled)
    pair = [make(room=r) for r in ("r1", "r2")]
    for rp in pair:
        rp.log_path = log
    threads = [threading.Thread(target=rp.start) for rp in pair]
    try:
        [t.start() for t in threads]
        [t.join(30) for t in threads]
    finally:
        [rp.close() for rp in pair]
    assert logged(tmp_path / "r1.jsonl.1") == ["x" * 2000] and log.read_text().count('"argv"') == 2
    assert sorted(p.name for p in tmp_path.glob("r1.jsonl*")) == ["r1.jsonl", "r1.jsonl.1"]


def test_a_log_that_cannot_be_renamed_is_written_on(make, monkeypatch, tmp_path):
    def refused(path):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(engine, "roll", refused)
    last_written(tmp_path / "r1.jsonl", ["one"], 1)
    with make() as rp:
        rp.log_path = tmp_path / "r1.jsonl"
        rp.start()
        assert rp.ask("hi", timeout=20).outcome == "ok"
    assert logged(tmp_path / "r1.jsonl") == ["one", "echo: hi"]


@pytest.mark.parametrize("line", [{"type": "keep_alive_x"}, {"type": "system", "subtype": "keep_alive"}])
def test_a_line_of_any_other_type_still_restarts_the_silence_window(make, monkeypatch, tmp_path, line):
    """Guard: only the exact type is dropped. A type Yerk has never seen, or a system event with a keep_alive subtype, is an
    event as before: 2 s of them keep a turn with a 1 s window alive to its answer, and each is in the stream log."""
    monkeypatch.setenv("FAKE_CLAUDE_KEEP_ALIVE", "2")
    monkeypatch.setenv("FAKE_CLAUDE_KEEP_ALIVE_AS", json.dumps(line))
    with make() as rp:
        rp.log_path = tmp_path / "stream.jsonl"
        rp.start()
        assert rp.ask("hi", timeout=20).outcome == "ok"
        turn = rp.ask("KEEP_ALIVE as another line", timeout=1.0)
    assert turn.outcome == "ok" and turn.text == "echo: KEEP_ALIVE as another line"
    assert [x["e"] for x in map(json.loads, (tmp_path / "stream.jsonl").read_text().splitlines()) if x.get("e") == line]


def test_a_control_answer_still_comes_back_while_keep_alive_lines_stream(make, monkeypatch):
    """Guard: the size asked mid-turn, keep_alive lines streaming around its answer, is answered; the turn then ends as before."""
    monkeypatch.setenv("FAKE_CLAUDE_KEEP_ALIVE", "2")
    monkeypatch.setenv("FAKE_CLAUDE_CONTEXT", "123456")
    with make() as rp:
        rp.start()
        started = rp.send("KEEP_ALIVE while the size is asked")
        time.sleep(0.5)
        assert rp.size() == 123456
        turn = rp.read_turn(started, timeout=5.0)
    assert turn.outcome == "ok" and turn.text == "echo: KEEP_ALIVE while the size is asked"


def test_a_resumed_session_keeps_the_start_file_it_began_with_and_a_fresh_one_takes_the_current_files(make, tmp_path):
    """Claude Fable 5.2's page (2026-11-09): "Make these changes in new conversations only." A resumed request sent with another
    system prompt can fail, so a resumed or copied session is given the text it began with, and a fresh one the current files."""
    rdir = tmp_path / "rooms" / "r1"
    rdir.mkdir(parents=True)
    ctx = rdir / "context.md"
    (rdir / "rules-seen.json").write_text(json.dumps({"start": {"rules": "- a: one"}}))
    ctx.write_text("rules: one\n")

    def started(sizes=None, **kw):
        with make() as rp:
            rp.spec.context_file, rp.spec.sizes = ctx, sizes
            return rp.start(**kw)
    sid = started({"rules": 11})
    kept = json.loads((rdir / "starts" / f"{sid}.json").read_text())
    assert kept == {"rules": "- a: one", "built": kept["built"], "sizes": {"rules": 11}} and isinstance(kept["built"], float)
    (rdir / "starts" / f"{sid}.json").write_text(json.dumps({**kept, "built": 1000.0}))      # as if built long ago
    ctx.write_text("rules: two\n")                       # the next process start's spec, built from changed files
    assert started({"rules": 10}) == sid and ctx.read_text() == "rules: one\n"
    argv = records(tmp_path)[1]["argv"]
    assert argv[argv.index("--resume") + 1] == sid and argv[argv.index("--append-system-prompt-file") + 1] == str(ctx)
    assert json.loads((rdir / "starts" / f"{sid}.json").read_text()) == {"rules": "- a: one", "built": 1000.0, "sizes": {"rules": 11}}
    ctx.write_text("rules: three\n")
    new = started({"rules": 13}, fresh=True)
    assert new != sid and ctx.read_text() == "rules: three\n" and (rdir / "starts" / f"{new}.md").read_text() == "rules: three\n"
    assert json.loads((rdir / "starts" / f"{new}.json").read_text())["sizes"] == {"rules": 13}
    (rdir / "starts" / f"{new}.json").write_text(json.dumps({**json.loads((rdir / "starts" / f"{new}.json").read_text()), "built": 2000.0}))
    ctx.write_text("rules: four\n")
    fork = started({"rules": 12}, fork=True)             # a compaction's copy of the bound session: its start, under its own id
    assert fork != new and (rdir / "starts" / f"{fork}.md").read_text() == "rules: three\n" == ctx.read_text()
    assert json.loads((rdir / "starts" / f"{fork}.json").read_text()) == {"rules": "- a: one", "built": 2000.0, "sizes": {"rules": 13}}


def test_a_kept_start_folder_holds_the_newest_starts_and_a_session_begun_before_it_keeps_the_current_files(tmp_path):
    from yerk_ai import engine
    (rdir := tmp_path / "r").mkdir()
    (ctx := rdir / "context.md").write_text("now\n")
    engine.kept_start(rdir, ctx, "old", began="old")    # resumed, nothing kept for it yet: the current files, kept from here
    assert (rdir / "starts" / "old.md").read_text() == "now\n" and ctx.read_text() == "now\n"
    os.utime(rdir / "starts" / "old.md", (1000, 1000))
    for i in range(engine.KEEP_STARTS):
        engine.kept_start(rdir, ctx, f"s{i}")
    assert len(list((rdir / "starts").glob("*.md"))) == engine.KEEP_STARTS     # pruned at each start, the newest kept
    assert not (rdir / "starts" / "old.md").exists() and (rdir / "starts" / f"s{engine.KEEP_STARTS - 1}.md").is_file()


def test_a_compactions_adopted_copy_hears_every_rule_change_since_the_start_it_kept(tmp_path):
    from yerk_ai import context
    rules, rdir = tmp_path / "rules.md", tmp_path / "rooms" / "r1"
    (rdir / "starts").mkdir(parents=True)
    rules.write_text("- a: one\n- b: two\n")
    path = rdir / "rules-seen.json"
    path.write_text(json.dumps({"session": "parent", "seen": {"mechanics": context.mechanics(), "rules": "- a: one\n- b: two"},
                                "start": {"mechanics": context.mechanics(), "rules": "- a: one\n- b: two"}}))
    (rdir / "starts" / "copy.json").write_text(json.dumps({"mechanics": context.mechanics(), "rules": "- a: one"}))
    said = context.news(path, "copy", tmp_path, {}, rules, 10_000, rdir / "work" / "changed.md")
    assert said == f"{context.NEWS}\nnew in rules.md: b: two"         # since the start it kept, though the parent had heard it


LEFT = []                                      # the room's process one test leaves running, for the next one to look at


def test_a_test_may_end_with_its_rooms_process_running_as_a_room_keeps_it_for_the_next_message(make):
    rp = make()
    rp.start()
    LEFT.append(rp)
    assert rp.alive()


def test_and_that_process_is_over_once_that_test_is():
    """conftest's engines_over ends it. Nothing else would: the room's end of its pipes stays open as long as anything holds the room."""
    if not LEFT:
        pytest.skip("looks at what the test before it left")
    assert LEFT.pop().proc.poll() == -9
