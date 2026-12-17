"""The characters a screen does not show and a model still reads, taken out of text that came from outside.

Two kinds: Unicode TAG characters (U+E0000 to U+E007F), which spell out ASCII invisibly, and the bidirectional controls
(U+202A to U+202E, U+2066 to U+2069), which make a line read one way on screen and another way to the model. A
subdivision flag (U+1F3F4, tag characters U+E0020 to U+E007E, then U+E007F, as an emoji flag like Scotland's is
spelled) is kept whole; ZWJ and ZWNJ (U+200D, U+200C), which emoji sequences and several scripts need, and everything
else are kept. The web and hands plug-ins hold the same rule in JavaScript (plugins/web/lib/hidden.mjs).

The doors it stands at, every one a text from outside passes on its way to a model:
- every tool's answer to a room: the daemon's PostToolUse hook answers with `answer` (daemon.Yerkd._hook), whatever tool,
  built-in or add-on; a worker's and an agent job's: this file run as their PostToolUse hook (workers.gate_settings, `main`),
  their one process after a call, so it also puts their clock's line beside the result (clock.py, `clock`);
- a message: room.Inbound cleans its text as it is made, Room.revise an edit's, Room._write all it writes to the process,
  engine.RoomProcess.send once more as the last door; memory.DailyLog.capture a day-log line's text, who and file names;
- a live text: the bridge's every line (texting/bridge.py), so its texts, names and threads;
- what Yerk adds to a message by itself and hands back after a compaction (hooks.py), the nightly curator's prompt (curate.ask)
  and the texting writer's pack (texting/writer.py): a file kept by hand in the memory folder passed none of these;
- the import (sources.py) and Yerk's own tools (mcp_server.json_out), whose errors too (mcp_server.Tools);
- an error, which no hook can rewrite: the web add-on's (plugins/web/server.mjs, lib/pwhand.mjs) and Yerk's own tools'.
A text with nothing to take out is handed on as the very same object.
"""

from __future__ import annotations

import json
import re
import sys
from typing import Any

HIDDEN = "[\U000e0000-\U000e007f\u202a-\u202e\u2066-\u2069]"
FLAG = "\U0001f3f4[\U000e0020-\U000e007e]+\U000e007f"
ANY, RX = re.compile(HIDDEN), re.compile(f"({FLAG})|{HIDDEN}")


def out(text: str) -> str:
    """`text` without its hidden characters; the very same string when it has none to remove (at once when it is ASCII)."""
    if text.isascii() or not ANY.search(text):
        return text
    kept = RX.sub(lambda m: m.group(1) or "", text)
    return text if kept == text else kept


def deep(value: Any) -> Any:
    """`value` with `out` on every string in it, through nested dicts (their keys too), lists and tuples; the very same
    object wherever nothing in it changed."""
    if isinstance(value, str):
        return out(value)
    if isinstance(value, dict):
        pairs = [(deep(k), deep(v)) for k, v in value.items()]
        return value if all(k is a and v is b for (k, v), (a, b) in zip(pairs, value.items())) else dict(pairs)
    if isinstance(value, (list, tuple)):
        items = [deep(v) for v in value]
        if all(x is y for x, y in zip(items, value)):
            return value
        return tuple(items) if isinstance(value, tuple) else items
    return value


def answer(payload: Any) -> dict[str, Any]:
    """A PostToolUse hook's answer to `payload`: when the tool's result (`tool_response`, a list of content items, a string
    or a built-in's dict) has something to take out, the same shape without it, deep, as `updatedToolOutput`, which Claude
    Code hands the model in its place; {} for one with nothing to take out and for any other event (a PostToolUseFailure's
    words no hook can replace), so the result goes on exactly as it came."""
    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PostToolUse" or "tool_response" not in payload:
        return {}
    got = payload["tool_response"]
    kept = deep(got)
    return {} if kept is got else {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": kept}}


def clock(folder: str) -> str:
    """The line of the clock for the worker whose folder this is (clock.worker_clock), "" when there is none to say and for any
    error of the clock's, a clock.py that does not load too: the cleaning never depends on it. The file is loaded by its path,
    beside this one: under `-I` a program's own folder is not on the path, and the package's is never put there, since
    several of its modules are named by common words."""
    try:
        from importlib.util import module_from_spec, spec_from_file_location
        from pathlib import Path
        spec = spec_from_file_location("yerk_clock", Path(__file__).with_name("clock.py"))
        mod = module_from_spec(spec)                     # type: ignore[arg-type]
        spec.loader.exec_module(mod)                     # type: ignore[union-attr]
        return str(mod.worker_clock(folder))
    except Exception:
        return ""


def main() -> int:
    """As a program, a worker's and an agent job's PostToolUse hook (workers.gate_settings, run `-I -S`: the standard library
    alone), its one argument the worker's folder: one JSON object on stdin, `answer` of it printed when there is one, and
    beside the result, at most once a minute, the clock's line as `additionalContext`, in the same one object; with no folder
    or no line, `answer` alone. Input it cannot read prints nothing, and it exits 0 whatever came: the tool has run, and a
    hook that fails tells the model nothing more than one that passes."""
    try:
        said = answer(payload := json.loads(sys.stdin.buffer.read()))
    except Exception:
        return 0
    if sys.argv[1:] and isinstance(payload, dict) and payload.get("hook_event_name") == "PostToolUse" and (line := clock(sys.argv[1])):
        said = {"hookSpecificOutput": {"hookEventName": "PostToolUse", **said.get("hookSpecificOutput", {}), "additionalContext": line}}
    if said:
        sys.stdout.write(json.dumps(said) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
