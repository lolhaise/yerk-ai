#!/usr/bin/env -S python3 -S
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
  step, what is left kept with the session (a fork takes it along); a line starting with FAKE_CLAUDE_GOES_ON goes on with it (reports
  that go along stand under it), NO_REPLY when nothing is left, and so does the first of the two when it comes as a message of its own.
  A step waits for the gate above when one is set; a step that ends at FAKE_CLAUDE_TOOL_AT tokens or more waits for a line, 5 s at most. FAKE_CLAUDE_DEAF=1: a step takes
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
import fake_claude_run  # noqa: F401  (all of it: a module of its own, so that it is compiled once a run and not at each of 2,200 starts)
