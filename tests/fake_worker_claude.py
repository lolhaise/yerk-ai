#!/usr/bin/env python3
"""A stand-in for a worker's `claude -p` (the prompt on stdin, stream-json out), for the worker tests.

The brief's FAKE line says what to do, e.g. `FAKE ticks=3 gap=0.2 sleep=0 report="All three done" exit=0`:
wait `sleep` seconds, and for the file `until` where one is named (60 s at most), tick the TASKS.md rows one by one `gap`
seconds apart, write REPORT.md (its first line `report`, then `pad` filler characters), print a result event (`result`, its last
message, a backslash and an n in it one line break) and exit with `exit`.
`clock=1` runs the PostToolUse hook its --settings name once, as Claude Code does after a tool call, and `problem="..."` files
that text through the `yerk` server its --mcp-config names, as a model's call does; what each answered is in the record.
It records its argv and its environment's names (never values) to fake-record.json in its folder.
Started in stream-json input mode (a room's process, for the relay turn), or as `claude -p /usage` (the meters' read),
it is fake_claude.py, so one YERK_CLAUDE serves a whole daemon (tests/verify_daemon.py).
"""
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

if "--input-format" in sys.argv or sys.argv[1:3] == ["-p", "/usage"]:
    here = Path(__file__).with_name("fake_claude.py")
    os.execv(sys.executable, [sys.executable, str(here), *sys.argv[1:]])

prompt = sys.stdin.read()
record = {"argv": sys.argv[1:], "env_keys": sorted(os.environ), "cwd": os.getcwd(), "prompt": prompt}
Path("fake-record.json").write_text(json.dumps(record))
m = re.search(r"^FAKE (.*)$", prompt, re.M)
opts = dict(x.split("=", 1) for x in shlex.split(m.group(1))) if m else {}
tasks = Path(re.search(r"Keep (\S+) as your checklist", prompt).group(1))
report = Path(re.search(r"Write your report to (\S+?)\. Its first line", prompt).group(1))
time.sleep(float(opts.get("sleep", 0)))
end = time.monotonic() + 60
while "until" in opts and not os.path.exists(opts["until"]) and time.monotonic() < end:
    time.sleep(0.02)
for _ in range(int(opts.get("ticks", 0))):
    time.sleep(float(opts.get("gap", 0)))
    lines = tasks.read_text().splitlines()
    i = next((n for n, x in enumerate(lines) if "- [ ]" in x), None)
    if i is None:
        break
    lines[i] = lines[i].replace("- [ ]", "- [x]", 1)
    tasks.write_text("\n".join(lines) + "\n")


def named(flag):
    """The JSON file this run's `flag` names."""
    return json.loads(Path(sys.argv[sys.argv.index(flag) + 1]).read_text())


def file_problem(what):
    """`what` filed through the run's own server: its command started as its table says, `problem` called; its answer's text."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from yerk_ai.setup import Client
    s = named("--mcp-config")["mcpServers"]["yerk"]
    c = Client(["env", *(f"{k}={v}" for k, v in s["env"].items()), s["command"], *s["args"]], Path.cwd())
    try:
        c.ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "fake", "version": "1"}})
        c.send({"method": "notifications/initialized"})
        return c.ask("tools/call", {"name": "problem", "arguments": {"what": what}})["content"][0]["text"]
    finally:
        c.close()


if opts.get("clock") == "1":
    hook = named("--settings")["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
    payload = json.dumps({"hook_event_name": "PostToolUse", "tool_name": "Bash"})
    record["clock"] = subprocess.run(hook, shell=True, input=payload, capture_output=True, text=True, timeout=30).stdout
if "problem" in opts:
    record["problem"] = file_problem(opts["problem"])
if {"clock", "problem"} & opts.keys():
    Path("fake-record.json").write_text(json.dumps(record))
if "report" in opts:
    report.write_text(f"# {opts['report']}\n\n" + "filler line of the report body\n" * (int(opts.get("pad", 0)) // 31)
                      + "LAST LINE OF THE REPORT\n")
print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                  "result": opts.get("result", "finished").replace("\\n", "\n")}), flush=True)      # `result`: the last message
sys.exit(int(opts.get("exit", 0)))
