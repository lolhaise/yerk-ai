#!/usr/bin/env python3
"""A stand-in for Claude Code's `claude -p` in stream-json mode, for offline engine, room and health tests.

Each user line gets: a replay (with --replay-user-messages), one text delta, an assistant
message and a success result echoing the text. Variations:
- a line containing FAIL_RATE, or any line when CLAUDE_CONFIG_DIR is in FAKE_CLAUDE_FAIL_DIRS
  (comma separated; on --model FAKE_CLAUDE_FAIL_MODEL alone when that is set): an assistant message
  with error rate_limit and an error result, after a rejected rate_limit_event naming its reset
  (FAKE_CLAUDE_RESETS, epoch seconds) when that is set, as a weekly meter's rejection streams
- any line when CLAUDE_CONFIG_DIR is in FAKE_CLAUDE_AUTH_DIRS: error authentication_failed,
  "Not logged in" (a config folder with no login)
- a line containing EMPTY_ONCE: an empty result the first time (marker file FAKE_CLAUDE_MARK); EMPTY_TWICE: the
  first two times
- --resume with FAKE_CLAUDE_ORPHANS=1, the first time: before the first line's reply, the turn Claude Code 2.1.301
  ran of its own on the resume after a crash (seen live): two task_notification events for background
  commands the dead process orphaned, an init, and that turn's empty result, origin kind task-notification
- a line containing BACKGROUND: after its answer, while nothing is asked, a background command's notice turn
  (task_notification, init, a result with origin kind task-notification and text of its own)
- a line containing STALL: no word, every later line taken and never replayed, until stdin closes (a turn that goes
  silent with a message folded into it)
- a line containing FIXTURE:<name>: the events of fixtures/<name>.jsonl the first time (marker
  FAKE_CLAUDE_MARK.<name>), then the plain echo; {sid} in a fixture is the session id
- a line containing TOO_LONG_ONCE: "Prompt is too long" (invalid_request) until a /compact
- the line /compact, with or without words after it: a compact_boundary as 2.1.304 streams it (post_tokens FAKE_CLAUDE_POST, else 20000), then a
  compaction result; each one appends a line to FAKE_CLAUDE_MARK.compacted. FAKE_CLAUDE_COMPACT_SLOW=<a file>: it runs on until
  that file is there, 60 s at most (a test's end_compaction); FAKE_CLAUDE_COMPACT_FAIL=1: Claude Code's failed-compaction status and an error result, no boundary
- a control request (get_context_usage), its line appended to FAKE_CLAUDE_ASKS: FAKE_CLAUDE_CONTEXT=N answers
  fixtures/context_usage.json (a 2.1.321 answer, its id and picture cut) with totalTokens N, "recorded" as recorded,
  "silent" never, "exit" ends the process, "closed" closes its stdout and stays up until stdin closes (the moment between a process's
  last line and its end, held open); unset, the error 2.1.321 holds for a process that cannot count. An mcp_reconnect
  is answered as 2.1.321 answers one: success for a server its --mcp-config names, "Server not found: NAME" for any other;
  FAKE_CLAUDE_RECONNECT "fail" gives the error of a server that died at its new start, "silent" no answer
- a side_question control request (/btw), its line appended to FAKE_CLAUDE_ASKS too, answered as 2.1.354 answers one (probed
  2026-12-22): a success whose response is "side: " plus the question, synthetic false, in no transcript and no turn, while a
  SLOW or HOLD_OPEN turn runs as well as between turns. FAKE_CLAUDE_SIDE: "held" keeps each until a get_context_usage was
  answered, then answers it (an answer that comes after a later ask's); "silent" never; "limit" a synthetic success saying the
  account's usage limit was hit; "error" an error answer; "exit" ends the process
- a line containing CONTEXT:N (the last one in it): its assistant message's usage says the session holds N tokens, and so does the
  call's message_start ahead of it (a stream_event, parent_tool_use_id null, as 2.1.321 streams one); SUBAGENT:M adds, after it,
  a subagent's call (parent_tool_use_id set) whose usage says M, its message_start too (2.1.321 streams none of a subagent's)
- a line of the message's own starting GROW:N1,N2,... (a tail's "[time] owner: GROW:" never counts): before the answer, one tool call
  per size, each its message_start with that usage, then its assistant tool_use with it and the tool's result; with
  FAKE_CLAUDE_GROW_GATE set, each call waits after its message_start (up to 20 s) for a line of that file no call used yet
  (FAKE_CLAUDE_GROW_GATE.used counts them, across processes): a turn of several calls whose size grows, held at the test's pace
- a line of the message's own starting CALLS:<a file>: before the answer, the tool calls that file lists, as 2.1.354 ran them (probed 2026-12-28).
  Its JSON is a list of messages, each a list of calls: {"tool", "input"}, with "fails" the error its run ends with, and "unsaid" true for one whose
  event names no message. A message's calls are streamed first, an assistant event each, all with its one id (msg_0, msg_1, ... anew each
  turn); then they run one after another, the next asked about only once the one before it has ended: the PreToolUse hook that --settings names is
  asked, a refused call is not run and no hook comes after it, and any other has PostToolUse, or PostToolUseFailure, told of its end. A line of
  FAKE_CLAUDE_CALLED (a file) says what came of each: its tool, whether it ran and its result. With FAKE_CLAUDE_HEARD (a file) no call starts before
  its id is a line there, 20 s at most: the room has read its event by then, as it has seconds before a real one starts
- FAKE_CLAUDE_SIZES=<a folder>: each session's size is kept there by its id (a --fork-session's starts at its origin's, CONTEXT:N sets
  it, a /compact sets it to its post_tokens), so one message grows whatever session it runs on. A line of the message's own starting
  STEPS:N1,N2,... is a job of that many steps, each one tool call that grows the session by its figure (its message_start, its
  assistant tool_use, its result), then TELL:N, the answer's own call, which grows it by N (TELL:N alone is a turn with no tool). As a
  step's tool ends, each line waiting on stdin is taken in: replayed, and named in the answer ("did 1 2, left 3: and also ..."), as
  Claude Code takes a queued message between two tool calls. One that starts with FAKE_CLAUDE_HANDS_OVER ends the job after that
  step, what is left kept with the session (a fork takes it along); a line starting with FAKE_CLAUDE_GOES_ON goes on with it, NO_REPLY
  when nothing is left, and so does the first of the two when it comes as a message of its own. A step waits for the gate above when
  one is set; a step that ends at FAKE_CLAUDE_TOOL_AT tokens or more waits for a line, 5 s at most. FAKE_CLAUDE_DEAF=1: a step takes
  in nothing, so a line written into the turn is a message of its own after it, as one written into a turn's last call is on 2.1.354.
  FAKE_CLAUDE_LOOKS=N: with nothing left, going on is one tool call all the same (a look), which adds N, before its NO_REPLY.
  FAKE_CLAUDE_LINE=N: a step or an answer that would take the session to N tokens or more has it compacted first, inside the turn, as
  AUTO_COMPACT streams it, and goes on from FAKE_CLAUDE_POST
- a line containing AUTO_COMPACT: before its answer, Claude Code's own compaction inside the turn as 2.1.316 streams it:
  status compacting, the wait of FAKE_CLAUDE_COMPACT_SLOW, status null (compact_result success), a compact_boundary (trigger
  auto, post_tokens FAKE_CLAUDE_POST, else 20000)
- a line containing SLOW: waits up to 1.5 s for another line; if one comes, it is replayed and
  answered in the same result (a fold); a control request meanwhile is answered and the wait goes on. FAKE_CLAUDE_SLOW=<a file>:
  no clock ends the wait but that file, there once the test has done what it does while the turn runs (20 s at most)
- a line containing HOLD_OPEN: the turn stays open until another line comes, however late, and that line is replayed and
  answered in the same result (a fold on the line's arrival, never on a clock); a control request meanwhile is answered and
  the turn stays open
- a line containing HANG: no answer for 60 s (a turn only /stop ends)
- a line containing EXIT:N: replayed, then the process exits with code N, nothing more said (a Claude Code that ends
  mid-turn); KILL:NAME: replayed, then the process ends itself by the signal NAME (KILL:SIGKILL)
- a line containing CLOSE_STDOUT: replayed, then its stdout closed and the process up until stdin closes (a stream that
  ended while its process did not)
- a line containing MERGE: replayed, then up to 0.5 s for more lines (0.2 s more once one comes, unread), then answered
  as usual; every line then waiting on stdin is replayed as ONE user message, their texts joined with newlines (one
  replay event, one uuid), and answered once with "echo: " plus that text: the stream Claude Code 2.1.316 gave for the
  lines waiting when a turn ended (seen live once: three one-character messages in one replay)
- a line containing READ_ALONG: the answer is NO_REPLY on a line of its own (a room reading along, nothing to add)
- a line containing CHATTY: a stream event every 0.05 s, never quiet for long, until FAKE_CLAUDE_SLOW's file is there, 20 s at
  most, then the answer; an EMPTY_ONCE that comes back empty says nothing first
- a line containing KEEP_ALIVE: what 2.1.333 on streams while a turn says nothing else, {"type": "keep_alive"} every 0.2 s
  for FAKE_CLAUDE_KEEP_ALIVE seconds (default 3), a control request meanwhile answered, then the plain echo;
  FAKE_CLAUDE_KEEP_ALIVE_AS (a JSON object) is streamed in its place
- FAKE_CLAUDE_STDERR: its text, a line, on stderr as a stream-json or -p start begins, then the start goes on as usual (the line
  2.1.348 on writes once it put back a damaged .claude.json from its backup, or could not and runs on a backup)
- FAKE_CLAUDE_MCP (a JSON list of {"name", "status"}): each add-on's status as Claude Code 2.1.347 streams it, the init's
  `mcp_servers`, its init at each line's start before the replay (a /compact or /fast line's too) and none before the first
- --resume with FAKE_CLAUDE_MISSING=1: "No conversation found" on stderr, exit 1
- --resume when CLAUDE_CONFIG_DIR is in FAKE_CLAUDE_ELSEWHERE_DIRS: the stop Claude Code 2.1.341 and later makes on a -p resume
  of a session another account or API key began, on stderr, exit 1, whatever CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG says (a stop
  that comes anyway); its first words are the docs' own ("This session was started with"), the rest made up
- --model equal to FAKE_CLAUDE_BAD_MODEL: every line fails as model_not_found, "There's an issue
  with the selected model" (a model on the list that no account can run)
- FAKE_CLAUDE_WINDOWS="0.07,0.03": a rate_limit_event with those 5-hour and weekly utilizations;
  FAKE_CLAUDE_TOKEN_SHIFT=N moves the 5-hour reset N seconds when CLAUDE_CODE_OAUTH_TOKEN is set
  (a token that belongs to another account)
- `claude auth status`: JSON with authMethod (oauth_token when CLAUDE_CODE_OAUTH_TOKEN is set)
  and an email made from the config folder's name; exit 1 for an FAKE_CLAUDE_AUTH_DIRS folder
- `claude -p PROMPT` without --input-format: one answer, then exit (the health call)
- `claude -p /usage`: a result whose text is FAKE_CLAUDE_USAGE_DIR/<config folder's name>.txt, the meters as Claude
  Code prints them on the folder's own login; under CLAUDE_CODE_OAUTH_TOKEN, or with no such file, the session's cost
  instead (no meters), as the real one prints under a one-year token. FAKE_CLAUDE_USAGE_SLOW=S waits S seconds first
- /fast on, /fast off (a line, or `-p "/fast on"`): what 2.1.321 answers in -p (PROBES 2026-11-11; the accepted text from
  its binary): an init, a synthetic assistant message and a result with num_turns 0 and fast_mode_state; launched without
  "fastMode" in its --settings, "not available in the Agent SDK"; for a FAKE_CLAUDE_NO_CREDITS_DIRS folder, "requires usage
  credits". Every result carries the session's fast_mode_state. FAKE_CLAUDE_STDIN: each line's text is appended there.
- a line containing OUT_OF_CREDITS: the notice 2.1.321 streams once a turn while fast mode is out of usage credits
- FAKE_CLAUDE_NOTICE_MARK=1: every notification's text and the /fast answer start with "\u2237 ", the mark 2.1.337 puts
  ahead of most of its warnings, errors and notices (whether it reaches stream-json's text is not known)
- a line containing COOLDOWN, fast mode on: the session's fast_mode_state is cooldown from that result on
- /fast: FAKE_CLAUDE_FAST_SLOW=S waits S seconds before answering; `-p "/fast on"` makes the folder 2.1.321 made
  for its working folder under the config folder's projects/ (empty under --no-session-persistence), and with
  FAKE_CLAUDE_FAST_EXIT=N prints nothing and exits N
- --json-schema (a one-shot): stdin read whole and appended to FAKE_CLAUDE_STDIN, FAKE_CLAUDE_JSON_SLOW seconds of wait,
  then FAKE_CLAUDE_JSON printed as the whole answer; a FAKE_CLAUDE_FAIL_DIRS folder, or a CLAUDE_CODE_OAUTH_TOKEN in
  FAKE_CLAUDE_FAIL_TOKENS (the check's calls share one folder), gets a usage-limit error result; with
  --output-format stream-json (a photo shown), two stream lines first and that answer as the last line, none with
  FAKE_CLAUDE_STREAM_NO_RESULT, one more line after it with FAKE_CLAUDE_STREAM_AFTER
- FAKE_CLAUDE_TRANSCRIPT=<rows file>: the session's transcript is written where 2.1.321 writes it (projects/<its working
  folder's name>/<id>.jsonl under the config folder): each line taken as a user row, and at a /compact the rows file's lines
  ({sid} the session id, {now} the time as Claude Code stamps a row), as a copy's compaction leaves its boundary, its summary and
  the segment it kept (fixtures/copy-rows.jsonl)
Records argv, the config folder, the working folder and the environment's names (never values) to FAKE_CLAUDE_RECORD.
"""
import json
import os
import re
import select
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

argv = sys.argv[1:]
rec = os.environ.get("FAKE_CLAUDE_RECORD")
cfg = os.environ.get("CLAUDE_CONFIG_DIR", "")
if rec:
    with open(rec, "a") as f:
        f.write(json.dumps({"argv": argv, "config_dir": cfg, "cwd": os.getcwd(), "env_keys": sorted(os.environ)}) + "\n")


def project_dir(cwd):
    """engine.project_dir's rule, as Claude Code names a working folder's transcripts folder."""
    units, h, tail = memoryview(str(cwd).encode("utf-16", "surrogatepass")[2:]).cast("H"), 0, ""
    for u in units:
        h = (h * 31 + u) % 2 ** 32
    name, h = "".join(chr(u) if chr(u).isascii() and chr(u).isalnum() else "-" for u in units), min(h, 2 ** 32 - h)
    while h or not tail:
        h, tail = h // 36, "0123456789abcdefghijklmnopqrstuvwxyz"[h % 36] + tail
    return name if len(name) <= 200 else f"{name[:200]}-{tail}"


def transcribed(text):
    """FAKE_CLAUDE_TRANSCRIPT: `text` appended to the session's transcript (a user line's own row, or a compaction's rows)."""
    if os.environ.get("FAKE_CLAUDE_TRANSCRIPT") and cfg:
        folder = Path(cfg) / "projects" / project_dir(os.getcwd())
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / f"{sid}.jsonl", "a") as f:
            f.write(text)


class Lines:
    """stdin by the line, what has come of it in a buffer `waits` looks into. Read through sys.stdin a line that landed in one read with the
    line ahead of it was hidden from select, so a turn that waits for another line (SLOW) was answered without it: on a busy machine a
    test's next message is there before this process has read its first."""
    come, over = b"", False

    def more(self):
        chunk = os.read(0, 1 << 16)
        self.come, self.over = self.come + chunk, not chunk

    def waits(self, seconds=0.0):
        """Whether a whole line is there, or comes within `seconds`."""
        end = time.monotonic() + seconds
        while b"\n" not in self.come and not self.over and select.select([0], [], [], max(end - time.monotonic(), 0))[0]:
            self.more()
        return b"\n" in self.come

    def readline(self):
        while b"\n" not in self.come and not self.over:
            self.more()
        line, end, self.come = self.come.partition(b"\n")
        return (line + end).decode()


stdin = Lines()


def listed(var):
    return cfg in [x for x in os.environ.get(var, "").split(",") if x]


no_login = listed("FAKE_CLAUDE_AUTH_DIRS")

if "--json-schema" in argv:            # a one-shot answering in one JSON object (the texting writer's shape), its prompt on stdin
    asked = sys.stdin.read()
    if os.environ.get("FAKE_CLAUDE_STDIN"):
        with open(os.environ["FAKE_CLAUDE_STDIN"], "a") as f:
            f.write(asked)
    time.sleep(float(os.environ.get("FAKE_CLAUDE_JSON_SLOW") or 0))
    if listed("FAKE_CLAUDE_FAIL_DIRS") or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") in os.environ.get("FAKE_CLAUDE_FAIL_TOKENS", "").split(","):
        got = json.dumps({"type": "result", "is_error": True, "result": "Claude AI usage limit reached, resets 5pm"})
    else:                              # FAKE_CLAUDE_JSON: the whole stdout, as a test builds it
        got = os.environ.get("FAKE_CLAUDE_JSON") or json.dumps({"type": "result", "is_error": False, "result": ""})
    if "--output-format" in argv and argv[argv.index("--output-format") + 1] == "stream-json":   # the stream form, a photo shown
        print(json.dumps({"type": "system", "subtype": "init", "tools": ["StructuredOutput"]}))
        print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "StructuredOutput"}]}}))
        got = "" if os.environ.get("FAKE_CLAUDE_STREAM_NO_RESULT") else got
        got += "\n" + json.dumps({"type": "system", "subtype": "after"}) if os.environ.get("FAKE_CLAUDE_STREAM_AFTER") else ""
    print(got)
    sys.exit(0)
if argv[:1] == ["setup-token"]:
    tok = "sk-" + "ant-oat01-" + "Fake" * 25                    # token-shaped (a real one is ~108 characters),
    cols = (os.get_terminal_size(sys.stdout.fileno()).columns if sys.stdout.isatty() else 0) or 80   # built so the
    line = " " + tok                                            # scrub never sees one; one space of indent
    wrapped = "\r\n".join(line[i:i + cols] for i in range(0, len(line), cols))   # as the real screen wraps
    sys.stdout.write("Open this link to sign in: https://example.test/oauth?x=1\r\n")
    sys.stdout.write("Your one-year token:\r\n" + wrapped[:20])
    sys.stdout.flush()
    sys.stdout.write(wrapped[20:] + "\r\nStore it safely.\r\n")
    sys.exit(0)
if argv[:2] == ["auth", "status"]:
    method = "oauth_token" if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") else ("none" if no_login else "claude.ai")
    user = Path(cfg).name.strip(".") or "default"
    print(json.dumps({"loggedIn": not no_login, "authMethod": method,
                      **({} if no_login else {"email": "@".join([user, "example.test"])})}))
    sys.exit(1 if no_login else 0)
if argv[argv.index("-p") + 1:argv.index("-p") + 2] == ["/usage"] if "-p" in argv else False:
    time.sleep(float(os.environ.get("FAKE_CLAUDE_USAGE_SLOW") or 0))
    usage = Path(os.environ.get("FAKE_CLAUDE_USAGE_DIR") or "/nonexistent") / f"{Path(cfg).name}.txt"
    text = usage.read_text() if usage.is_file() and not os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") else \
        "Total cost:            $0.0000\nTotal duration (API):  0s\n"
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "num_turns": 0, "total_cost_usd": 0,
                      "result": text}))
    sys.exit(0)
if os.environ.get("FAKE_CLAUDE_STDERR"):
    sys.stderr.write(os.environ["FAKE_CLAUDE_STDERR"] + "\n")
    sys.stderr.flush()
if "--resume" in argv and os.environ.get("FAKE_CLAUDE_MISSING") == "1":
    sys.stderr.write(f"No conversation found with session ID: {argv[argv.index('--resume') + 1]}\n")
    sys.exit(1)
if "--resume" in argv and listed("FAKE_CLAUDE_ELSEWHERE_DIRS"):
    sys.stderr.write("This session was started with a different account. Use --allow-account-switch to continue it here.\n")
    sys.exit(1)
one_shot = "--input-format" not in argv
sid = (argv[argv.index("--session-id") + 1] if "--session-id" in argv else
       argv[argv.index("--resume") + 1] if "--resume" in argv else str(uuid.uuid4()))
mark = os.environ.get("FAKE_CLAUDE_MARK", "")
model = argv[argv.index("--model") + 1] if "--model" in argv else ""
failing = listed("FAKE_CLAUDE_FAIL_DIRS") and model == os.environ.get("FAKE_CLAUDE_FAIL_MODEL", model)   # one model, when named
bad_model = bool(model) and model == os.environ.get("FAKE_CLAUDE_BAD_MODEL")


def launch_settings():
    v = argv[argv.index("--settings") + 1] if "--settings" in argv else ""
    try:
        return json.loads(v if v.lstrip().startswith("{") else Path(v).read_text()) if v else {}
    except (OSError, ValueError):
        return {}


fast = {"launch": launch_settings().get("fastMode") is True, "state": "off"}


def out(obj):
    if os.environ.get("FAKE_CLAUDE_NOTICE_MARK") == "1" and obj.get("subtype") == "notification" and "text" in obj:
        obj = {**obj, "text": "\u2237 " + obj["text"]}
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def replay(msg):
    if "--replay-user-messages" in argv:
        out({**msg, "isReplay": True, "session_id": sid, "uuid": str(uuid.uuid4())})


def result(text, error=False, model="fake-model"):
    out({"type": "result", "subtype": "success", "is_error": error, "result": text, "session_id": sid,
         "modelUsage": {} if error else {model: {}}, "fast_mode_state": fast["state"]})


held = []                                  # side questions FAKE_CLAUDE_SIDE=held keeps till a size was answered


def side(rid, question):
    """A side question as 2.1.354 answered it: its own control_response, nothing in the transcript, the turn untouched."""
    how, ok = os.environ.get("FAKE_CLAUDE_SIDE", ""), {"subtype": "success", "request_id": rid}
    if how == "exit":
        sys.exit(0)
    if how == "limit":
        said = "(API error: You've hit your session limit \u00b7 resets 3pm)"
        return out({"type": "control_response", "response": {**ok, "response": {"response": said, "synthetic": True}}})
    if how == "error":
        return out({"type": "control_response", "response": {"subtype": "error", "request_id": rid, "error": "Side question failed: fake"}})
    return out({"type": "control_response", "response": {**ok, "response": {"response": f"side: {question}", "synthetic": False}}})


def held_open(name, most, says=lambda: None):
    """What runs on until the test ends it: the file the variable `name` holds is there, or `most` seconds are over; `says` meanwhile."""
    end, told = time.monotonic() + most, os.environ.get(name)
    while told and not os.path.exists(told) and time.monotonic() < end:
        says()
        time.sleep(0.05)


def close_stdout():
    """The stream ends; the process stays until stdin closes."""
    os.close(1)
    while stdin.readline():
        pass
    os._exit(0)


def control(line, msg):
    if asks := os.environ.get("FAKE_CLAUDE_ASKS"):
        with open(asks, "a") as f:
            f.write(line)
    if (msg.get("request") or {}).get("subtype") == "side_question":
        rid, question, how = msg.get("request_id"), msg["request"].get("question"), os.environ.get("FAKE_CLAUDE_SIDE", "")
        if how == "held":
            held.append((rid, question))
        elif how != "silent":
            side(rid, question)
        return
    if (msg.get("request") or {}).get("subtype") == "mcp_reconnect":
        name, how, rid = msg["request"].get("serverName"), os.environ.get("FAKE_CLAUDE_RECONNECT", ""), msg.get("request_id")
        named = json.loads(Path(argv[argv.index("--mcp-config") + 1]).read_text())["mcpServers"] if "--mcp-config" in argv else {}
        said = (f"Server not found: {name}" if name not in named else "Connection closed" if how == "fail" else "")
        if how != "silent":
            out({"type": "control_response", "response": {"subtype": "error", "request_id": rid, "error": said} if said
                 else {"subtype": "success", "request_id": rid}})
        return
    how = os.environ.get("FAKE_CLAUDE_CONTEXT", "")
    if how == "exit":
        sys.exit(0)
    if how == "closed":
        close_stdout()
    answer = {"type": "control_response", "response": {"subtype": "error", "request_id": msg.get("request_id"), "error":
              "get_context_usage is not supported in this context (onGetContextUsage callback not registered)"}}
    if how.isdigit() or how == "recorded":
        answer = json.loads((Path(__file__).parent / "fixtures" / "context_usage.json").read_text())
        answer["response"]["request_id"] = msg.get("request_id")
        answer["response"]["response"]["totalTokens"] = int(how) if how.isdigit() else answer["response"]["response"]["totalTokens"]
    if how != "silent":
        out(answer)
    while held:
        side(*held.pop(0))


def fast_command(text):
    """/fast as 2.1.321 answers it under -p: the state it reaches, said by a synthetic message, no model call."""
    time.sleep(float(os.environ.get("FAKE_CLAUDE_FAST_SLOW") or 0))
    arg = text.strip()[len("/fast"):].strip()
    if not fast["launch"]:
        said = "Fast mode unavailable: Fast mode is not available in the Agent SDK"
    elif arg == "off":
        fast["state"], said = "off", "Fast mode OFF (this session only)"
    elif listed("FAKE_CLAUDE_NO_CREDITS_DIRS"):
        said = "Fast mode unavailable: Fast mode requires usage credits · /usage-credits to turn them on"
    else:
        fast["state"], said = "on", "↯ Fast mode ON · $16/$80 per Mtok (this session only)"
    said = "\u2237 " + said if os.environ.get("FAKE_CLAUDE_NOTICE_MARK") == "1" else said
    out({"type": "system", "subtype": "init", "session_id": sid, "model": model, "tools": [], "fast_mode_state": fast["state"]})
    out({"type": "assistant", "message": {"model": "<synthetic>", "content": [{"type": "text", "text": said}]}, "session_id": sid})
    out({"type": "result", "subtype": "success", "is_error": False, "result": said, "num_turns": 0, "total_cost_usd": 0,
         "session_id": sid, "fast_mode_state": fast["state"]})


def first(name):
    """True the first time `name` is asked for in this test (a marker file next to FAKE_CLAUDE_MARK)."""
    m = f"{mark}.{name}" if mark else ""
    if m and not os.path.exists(m):
        open(m, "w").close()
        return True
    return False


def answer(text):
    if bad_model:
        said = f"There's an issue with the selected model ({model}). It may not exist or you may not have access to it."
        out({"type": "assistant", "error": "model_not_found", "message": {"content": [{"type": "text", "text": said}]}})
        return result(said, error=True)
    if failing or "FAIL_RATE" in text:
        if resets := os.environ.get("FAKE_CLAUDE_RESETS"):      # the stream's shape for a weekly meter's rejection (seen live)
            out({"type": "rate_limit_event", "session_id": sid, "uuid": str(uuid.uuid4()), "rate_limit_info": {
                "status": "rejected", "rateLimitType": "seven_day_overage_included", "resetsAt": int(resets), "unifiedWindows": {
                    "seven_day": {"utilization": 0.7, "resetsAt": int(resets)},
                    "seven_day_overage_included": {"utilization": 1, "resetsAt": int(resets)}}}})
        out({"type": "assistant", "error": "rate_limit", "message": {"content": [{"type": "text", "text": "limit"}]}})
        return result("You've hit your session limit", error=True)
    if no_login:
        out({"type": "assistant", "error": "authentication_failed",
             "message": {"content": [{"type": "text", "text": "Not logged in · Please run /login"}]}})
        return result("Not logged in · Please run /login", error=True)
    if text.split()[:1] == ["/compact"]:
        if mark:
            with open(f"{mark}.compacted", "a") as f:
                f.write("compact\n")
        held_open("FAKE_CLAUDE_COMPACT_SLOW", 60)
        if os.environ.get("FAKE_CLAUDE_COMPACT_FAIL"):
            out({"type": "system", "subtype": "status", "status": None, "compact_result": "failed", "compact_error": "fake", "session_id": sid})
            return result("Error during compaction: fake", error=True)
        if os.environ.get("FAKE_CLAUDE_TRANSCRIPT"):
            transcribed(Path(os.environ["FAKE_CLAUDE_TRANSCRIPT"]).read_text().replace("{sid}", sid).replace(
                "{now}", time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now := time.time())) + f".{int(now * 1000) % 1000:03d}Z"))
        size(int(os.environ.get("FAKE_CLAUDE_POST") or 20000))
        out({"type": "system", "subtype": "compact_boundary", "session_id": sid, "uuid": str(uuid.uuid4()),
             "compact_metadata": {"trigger": "manual", "post_tokens": int(os.environ.get("FAKE_CLAUDE_POST") or 20000)}})
        return result("")                 # 2.1.304 answers /compact with no text (the live ledger's rows 513, 514)
    if "TOO_LONG_ONCE" in text and mark and not os.path.exists(f"{mark}.compacted"):
        out({"type": "assistant", "error": "invalid_request",
             "message": {"content": [{"type": "text", "text": "Prompt is too long"}]}})
        return result("Prompt is too long", error=True)
    if "FIXTURE:" in text:
        name = text.split("FIXTURE:")[1].split()[0]
        if first(name):
            path = Path(__file__).with_name("fixtures") / f"{name}.jsonl"
            for line in path.read_text().splitlines():
                if line.strip():
                    out(json.loads(line.replace("{sid}", sid)))
            return None
    if "EMPTY_ONCE" in text and mark and not os.path.exists(mark):
        open(mark, "w").close()
        return result("")
    if "EMPTY_TWICE" in text and (first("empty-1") or first("empty-2")):
        return result("")
    if windows := os.environ.get("FAKE_CLAUDE_WINDOWS"):
        five, week = (float(x) for x in windows.split(","))
        shift = int(os.environ.get("FAKE_CLAUDE_TOKEN_SHIFT", "0")) if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") else 0
        out({"type": "rate_limit_event", "session_id": sid, "uuid": str(uuid.uuid4()), "rate_limit_info": {
            "status": "allowed", "rateLimitType": "five_hour", "unifiedWindows": {
                "five_hour": {"utilization": five, "resetsAt": 2000000000 + shift},
                "seven_day": {"utilization": week, "resetsAt": 2000300000}}}})
    if "COOLDOWN" in text and fast["state"] == "on":   # fast mode on and rate limited: standard speed for a while
        fast["state"] = "cooldown"
    if "OUT_OF_CREDITS" in text:               # fast mode on, the account out of usage credits: once a turn (fast mode page)
        out({"type": "system", "subtype": "notification", "session_id": sid, "uuid": str(uuid.uuid4()),
             "text": "Fast mode disabled \u00b7 Out of usage credits"})
    if "HOOK_ERROR" in text:                   # what Claude Code 2.1.301 streams when a hook fails, non-blocking
        out({"type": "system", "subtype": "notification", "session_id": sid, "uuid": str(uuid.uuid4()),
             "key": "stop-hook-error", "text": "Stop hook error occurred \u00b7 ctrl+o to see"})
    if "AUTO_COMPACT" in text:                 # Claude Code's own, past its line: the events 2.1.316 streamed for one, 2026-11-05
        auto_compact()
    reply = "\nNO_REPLY\n" if "READ_ALONG" in text else "echo: " + text
    n = int(text.split("CONTEXT:")[-1].split()[0]) if "CONTEXT:" in text else 0     # the last: a copy's tail ahead names earlier ones
    if n:                                      # the call's size as it starts, ahead of every other event of it
        size(n)
        out(started({"input_tokens": 2, "cache_read_input_tokens": n - 2}))
    out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": reply}}})
    out({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}],
                                          **({"usage": {"input_tokens": 2, "cache_read_input_tokens": n - 2}} if n else {})}})
    if "SUBAGENT:" in text:
        sub = {"input_tokens": int(text.split("SUBAGENT:")[1].split()[0])}
        out(started(sub, parent="toolu_sub"))
        out({"type": "assistant", "parent_tool_use_id": "toolu_sub", "message": {"content": [], "usage": sub}})
    return result(reply)


def auto_compact():
    out({"type": "system", "subtype": "status", "status": "compacting", "session_id": sid, "uuid": str(uuid.uuid4())})
    held_open("FAKE_CLAUDE_COMPACT_SLOW", 60)
    out({"type": "system", "subtype": "status", "status": None, "compact_result": "success", "session_id": sid})
    out({"type": "system", "subtype": "compact_boundary", "session_id": sid, "uuid": str(uuid.uuid4()),
         "compact_metadata": {"trigger": "auto", "post_tokens": int(os.environ.get("FAKE_CLAUDE_POST") or 20000)}})


def started(usage, parent=None):
    """A call's message_start as 2.1.321 streams it: every stream_event carries parent_tool_use_id, null on the room's thread."""
    return {"type": "stream_event", "parent_tool_use_id": parent, "session_id": sid,
            "event": {"type": "message_start", "message": {"usage": usage}}}


def gated(gate, n):
    end = time.time() + 20
    while gate and time.time() < end:          # a line of the gate no call used yet: this call goes on
        used = Path(gate + ".used")
        if (len(Path(gate).read_text().splitlines()) if os.path.exists(gate) else 0) > (
                len(used.read_text().splitlines()) if used.exists() else 0):
            with open(used, "a") as f:
                f.write(f"{n}\n")
            break
        time.sleep(0.02)


def grow(text):
    """GROW:N1,N2,...: one tool call per size ahead of the answer, each held after its message_start while a gate says so."""
    sizes = [int(x) for x in [x for x in text.splitlines() if x.startswith("GROW:")][-1].split()[0][5:].split(",")]
    gate = os.environ.get("FAKE_CLAUDE_GROW_GATE", "")
    for i, n in enumerate(sizes):
        usage = {"input_tokens": 2, "cache_read_input_tokens": n - 2}
        out(started(usage))
        gated(gate, n)
        tid = f"toolu_grow{i}"
        out({"type": "assistant", "session_id": sid, "message": {"content": [
            {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": f"echo step {i}"}}], "usage": usage}})
        out({"type": "user", "session_id": sid, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": f"step {i}"}]}})


def hook(event, payload):
    """The command hooks --settings names for `event`, run as Claude Code runs them, the call's JSON on stdin: why the call is refused, "" when it is not."""
    for h in [h for entry in (launch_settings().get("hooks") or {}).get(event) or [] for h in entry["hooks"]]:
        said = json.dumps({"hook_event_name": event, "session_id": sid, "cwd": os.getcwd(), **payload})
        p = subprocess.run(["bash", "-c", h["command"]], input=said, capture_output=True, text=True, timeout=30)
        got = json.loads(p.stdout or "{}").get("hookSpecificOutput") or {}
        if p.returncode == 2 or got.get("permissionDecision") == "deny":
            return got.get("permissionDecisionReason") or p.stderr.strip()
    return ""


def calls(text):
    """CALLS:<file>: each message's calls streamed whole, then run one after another, each as the hooks say."""
    plan = json.loads(Path([x for x in text.splitlines() if x.startswith("CALLS:")][-1][len("CALLS:"):].strip()).read_text())
    heard, called = os.environ.get("FAKE_CLAUDE_HEARD"), os.environ.get("FAKE_CLAUDE_CALLED")
    for n, message in enumerate(plan):
        ids = [f"toolu_{uuid.uuid4().hex[:12]}" for _ in message]
        for tid, c in zip(ids, message):
            out({"type": "assistant", "session_id": sid, "message": {**({} if c.get("unsaid") else {"id": f"msg_{n}"}), "content": [
                {"type": "tool_use", "id": tid, "name": c["tool"], "input": c["input"]}]}})
        for tid, c in zip(ids, message):
            end = time.monotonic() + 20
            while heard and time.monotonic() < end and not (os.path.exists(heard) and tid in Path(heard).read_text().split()):
                time.sleep(0.005)
            call, error = {"tool_name": c["tool"], "tool_input": c["input"], "tool_use_id": tid}, c.get("fails", "")
            if not (no := hook("PreToolUse", call)):
                hook("PostToolUseFailure" if error else "PostToolUse", {**call, "duration_ms": 5, **({"error": error} if error else {"tool_response": "done"})})
            if called:
                with open(called, "a") as f:
                    f.write(json.dumps({"tool": c["tool"], "ran": not no, "said": no or error or "done"}) + "\n")
            out({"type": "user", "session_id": sid, "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": tid, "content": no or error or "done", **({"is_error": True} if no or error else {})}]}})


def kept(name, value=None):
    """FAKE_CLAUDE_SIZES: what the folder keeps of this session under `name`, a fork's its origin's until it has its own; set to `value`."""
    folder = os.environ.get("FAKE_CLAUDE_SIZES")
    if folder and value is not None:
        Path(folder).mkdir(parents=True, exist_ok=True)
        Path(folder, f"{sid}.{name}").write_text(json.dumps(value))
    origin = Path(argv[argv.index("--resume") + 1]).stem if "--resume" in argv else sid
    for who in (sid, origin) if folder else ():
        if (f := Path(folder, f"{who}.{name}")).is_file():
            return json.loads(f.read_text())
    return None


def size(n=None):
    return kept("size", n) or 0


def grown(n):
    """The session `n` larger, for the call about to start: compacted first where that would pass FAKE_CLAUDE_LINE."""
    if size() + n >= int(os.environ.get("FAKE_CLAUDE_LINE") or 1 << 60):
        auto_compact()
        size(int(os.environ.get("FAKE_CLAUDE_POST") or 20000))
    return size(size() + n)


def taken_in():
    """Each line waiting on stdin as a tool's run ends: replayed, its text back."""
    texts = []
    if os.environ.get("FAKE_CLAUDE_DEAF"):
        return texts
    while (stdin.waits() or stdin.come) and (x := stdin.readline()):     # one half come is waited for
        if (msg := json.loads(x)).get("type") == "control_request":
            control(x, msg)
            continue
        replay(msg)
        texts.append(msg["message"]["content"])
    return texts


def steps(text):
    """STEPS:N1,N2,... and TELL:N (the last line of the message's own that starts with one), or what a job handed over left."""
    over, on = (os.environ.get(x) or "\0" for x in ("FAKE_CLAUDE_HANDS_OVER", "FAKE_CLAUDE_GOES_ON"))
    own = [x for x in text.splitlines() if x.startswith(("STEPS:", "TELL:"))]
    if own:
        said = dict(x.split(":", 1) for x in own[-1].split() if x.startswith(("STEPS:", "TELL:")))
        todo, tell = [[i, int(x)] for i, x in enumerate(filter(None, said.get("STEPS", "").split(",")), 1)], int(said.get("TELL") or 0)
    elif text.split("\n\n")[-1].startswith((over, on)) and (left := kept("left")) and left[0]:
        todo, tell = left
    elif text.split("\n\n")[-1].startswith(on) and (look := os.environ.get("FAKE_CLAUDE_LOOKS")):
        todo, tell = [[0, int(look)]], None
    else:
        todo, tell = [], None
    if todo or not own:                      # another turn's own TELL between the two leaves what is left, as a session would
        kept("left", [])
    did, also, gate = [], [], os.environ.get("FAKE_CLAUDE_GROW_GATE", "")
    while todo:
        i, grows = todo.pop(0)
        usage = {"input_tokens": 2, "cache_read_input_tokens": grown(grows) - 2}
        out(started(usage))
        out({"type": "assistant", "session_id": sid, "message": {"content": [
            {"type": "tool_use", "id": f"toolu_step{i}", "name": "Bash", "input": {"command": f"echo step {i}"}}], "usage": usage}})
        if gate:
            gated(gate, size())
        elif size() >= int(os.environ.get("FAKE_CLAUDE_TOOL_AT") or 1 << 60):
            stdin.waits(5)
        out({"type": "user", "session_id": sid, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": f"toolu_step{i}", "content": f"step {i}"}]}})
        did.append(i)
        also += (more := taken_in())
        if any(x.startswith(over) for x in more):
            kept("left", [todo, tell])
            break
    n = grown((tell or 0) * (not todo))
    reply = "NO_REPLY" if tell is None else " ".join(["did", *map(str, did)]) + (
        f", left {' '.join(str(i) for i, _ in todo)}" if todo else "") + "".join(f": and also {x}" for x in also if not x.startswith(over))
    usage = {"input_tokens": 2, "cache_read_input_tokens": n - 2}
    out(started(usage))
    out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": reply}}})
    out({"type": "assistant", "message": {"content": [{"type": "text", "text": reply}], "usage": usage}})
    return result(reply)


def notice_turn(status, text, tasks=("bg1",)):
    """A turn Claude Code runs of its own for background commands' notices, as 2.1.301 streams it."""
    for task in tasks:
        out({"type": "system", "subtype": "task_notification", "task_id": task, "tool_use_id": "toolu_" + task,
             "status": status, "output_file": "", "summary": "Orphaned by a previous Claude Code process exit and reported "
             "in an aggregate summary." if status == "stopped" else "Background command finished.", "session_id": sid})
    out({"type": "system", "subtype": "init", "session_id": sid, "model": "fake", "tools": []})
    out({"type": "result", "subtype": "success", "is_error": False, "result": text, "num_turns": 0, "session_id": sid,
         "origin": {"kind": "task-notification"}, "modelUsage": {"fake-model": {}}})


if one_shot and argv[argv.index("-p") + 1].startswith("/fast"):
    if cfg:                                  # the real one names it after the working folder, every other character a dash
        (Path(cfg) / "projects" / "".join(c if c.isalnum() else "-" for c in os.getcwd())).mkdir(parents=True, exist_ok=True)
    if os.environ.get("FAKE_CLAUDE_FAST_EXIT"):
        sys.exit(int(os.environ["FAKE_CLAUDE_FAST_EXIT"]))
mcp = json.loads(os.environ.get("FAKE_CLAUDE_MCP") or "null")
if one_shot or mcp is None:
    out({"type": "system", "subtype": "init", "session_id": sid, "model": "fake", "tools": []})
if one_shot:
    asked = argv[argv.index("-p") + 1]
    fast_command(asked) if asked.startswith("/fast") else answer(asked)
    sys.exit(0)
while True:
    line = stdin.readline()
    if not line:
        break
    if not line.strip():
        continue
    msg = json.loads(line)
    if msg.get("type") == "control_request":
        control(line, msg)
        continue
    text = msg["message"]["content"]
    if mcp is not None:                        # 2.1.347: an init at each line's start, every add-on's status in it
        out({"type": "system", "subtype": "init", "session_id": sid, "model": "fake", "tools": [], "mcp_servers": mcp})
    if not text.split()[:1] == ["/compact"]:
        transcribed(json.dumps({"type": "user", "message": {"role": "user", "content": text}, "uuid": str(uuid.uuid4())}) + "\n")
    if os.environ.get("FAKE_CLAUDE_STDIN"):
        with open(os.environ["FAKE_CLAUDE_STDIN"], "a") as f:
            f.write(json.dumps(text) + "\n")
    if "--resume" in argv and os.environ.get("FAKE_CLAUDE_ORPHANS") == "1" and first("orphans"):
        notice_turn("stopped", "", tasks=("bg1", "bg2"))
    if "STALL" in text:
        while stdin.readline():                # a message folded in is taken and never replayed
            pass
        break
    replay(msg)
    if end := re.search(r"\b(EXIT|KILL):(\w+)", text):     # mid-turn, nothing said after its replay: ended with that code,
        if end[1] == "EXIT":                                # or by that signal sent to itself
            sys.exit(int(end[2]))
        os.kill(os.getpid(), signal.Signals[end[2]])
    if "CLOSE_STDOUT" in text:
        close_stdout()
    if text.strip().startswith("/fast"):
        fast_command(text)
        continue
    told = os.environ.get("FAKE_CLAUDE_SLOW")
    slow = time.monotonic() + (20 if told else 1.5)
    while "SLOW" in text and not (told and os.path.exists(told)):
        if not stdin.waits(0.02 if told else slow - time.monotonic()):
            if stdin.over or time.monotonic() >= slow:
                break
            continue
        if (extra := json.loads(more := stdin.readline())).get("type") == "control_request":     # a side question or a size, mid-turn
            control(more, extra)
            continue
        replay(extra)
        text = text + " + " + extra["message"]["content"]
        break
    while "HOLD_OPEN" in text and (more := stdin.readline()):       # blocks for the next line
        if (extra := json.loads(more)).get("type") == "control_request":
            control(more, extra)
            continue
        replay(extra)
        text = text + " + " + extra["message"]["content"]
        break
    if "HANG" in text:
        time.sleep(60)
    if "MERGE" in text and stdin.waits(0.5):
        time.sleep(0.2)                        # a line came: the rest of the burst lands too, still unread
    if "CHATTY" in text and not ("EMPTY_ONCE" in text and mark and not os.path.exists(mark)):     # keeps talking: a silence window must not cut it
        held_open("FAKE_CLAUDE_SLOW", 20, lambda: out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {
            "type": "text_delta", "text": "."}}}))
    if "KEEP_ALIVE" in text:
        end, beat = time.monotonic() + float(os.environ.get("FAKE_CLAUDE_KEEP_ALIVE") or 3), \
            json.loads(os.environ.get("FAKE_CLAUDE_KEEP_ALIVE_AS") or '{"type": "keep_alive"}')
        while time.monotonic() < end:
            out(beat)
            if stdin.waits(0.2) and (more := stdin.readline()):
                if (ask := json.loads(more)).get("type") == "control_request":   # the size asked while the beats come
                    control(more, ask)
    if any(x.startswith("GROW:") for x in text.splitlines()):
        grow(text)
    if any(x.startswith("CALLS:") for x in text.splitlines()):
        calls(text)
    if any(x.startswith(("STEPS:", "TELL:")) for x in text.splitlines()) or text.split("\n\n")[-1].startswith(tuple(
            os.environ.get(x) or "\0" for x in ("FAKE_CLAUDE_HANDS_OVER", "FAKE_CLAUDE_GOES_ON"))):
        steps(text)
        continue
    answer(text)
    if "BACKGROUND" in text:                   # the notice turn lands while the room asks nothing
        notice_turn("completed", "The render finished.")
    if "MERGE" in text:                        # the lines waiting on stdin when the turn ended
        lines = []
        while stdin.waits() and (x := stdin.readline()):
            lines += [json.loads(x)["message"]["content"]] if x.strip() else []
        if lines:
            replay({"type": "user", "message": {"role": "user", "content": "\n".join(lines)}})   # ONE replay, one uuid
            answer("\n".join(lines))
