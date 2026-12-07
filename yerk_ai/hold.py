"""The machine's hold ([needs] hold): a file the machine's own writer keeps fresh while the machine is in use, so the needs
pipeline (pipeline.py) and a need worker's test runs give way to it. Its first line is a whole number of seconds since the
epoch, the time its writer last wrote it; a second line, when there, is a few words of why, for a person.

- The one reader (`held`): held only when the file is there, its first line parses and that time is neither in the future
  nor older than [needs] hold_minutes. Missing, empty, unreadable, garbled, future-dated or stale holds nothing, and so does
  an empty path: a reader that cannot read holds nothing.
- The waiter (`main`), the one command a need worker runs a test command through:
  `python -m yerk_ai.hold --file PATH --minutes M --wait W -- COMMAND...`. Not held, it runs COMMAND and exits with its
  status; held, it looks again every LOOK seconds up to W minutes ([needs] hold_wait_minutes) and, still held, prints one
  line and exits WAITED without running COMMAND. Started with PYTHONPATH the daemon's checkout for its own import, it hands
  COMMAND the caller's own PYTHONPATH back (CALLER, needs.waiter), so a test run through it imports the worker's tree.
- The path's own check (`usable`): one a unit's property, a shell or a bind could split, misread or widen holds nothing."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Iterable, Sequence

from . import words

MINUTES, WAIT_MINUTES, LOOK, WAITED = 10.0, 15.0, 30.0, 75   # [needs] hold_minutes, hold_wait_minutes; a look; EX_TEMPFAIL
WHOLE = re.compile(r"[0-9]{1,20}")            # a first line of more digits is no time: it holds nothing
BAD = re.compile(r"[\s'\"\\:,]")              # a unit property's separator, a shell's word end or quote: never in a hold's path
CALLER = "YERK_HOLD_PYTHONPATH"                  # the caller's own PYTHONPATH, handed back to COMMAND (needs.waiter)


def usable(path: str | Path, guarded: Iterable[str | Path] = (), hidden: Iterable[str | Path] = ()) -> str:
    """"" when [needs] hold's path may be read, shown to a need worker's unit and handed to a shell, else why not, in a few
    words for the machine room: it is absolute (no ~, nothing relative); it holds no whitespace, quote, backslash, colon or
    comma; and its folder is a folder of its own: not /, the home, one of `guarded` (the daemon's state and private folders)
    or one of `hidden` (the paths the daemon hides from every worker), holding none of them and inside no hidden one. The
    folder is read as written and as its links resolve. An empty path is "" too: no hold, nothing to refuse."""
    p = str(path or "")
    if not p.strip():
        return ""
    if not os.path.isabs(p):
        return "it is not an absolute path"
    if BAD.search(p):
        return "it holds a space, a quote, a backslash, a colon or a comma"
    hid = [x for h in hidden if str(h or "").strip() for x in (Path(os.path.normpath(h)), Path(os.path.realpath(h)))]
    marks = [x for g in (os.sep, Path.home(), *guarded) if str(g or "").strip()
             for x in (Path(os.path.normpath(g)), Path(os.path.realpath(g)))]
    folder = os.path.dirname(os.path.normpath(p))
    for f in (Path(folder), Path(os.path.realpath(folder))):
        if (g := next((g for g in (*marks, *hid) if g.is_relative_to(f)), None)) is not None:
            return f"its folder {f} is or holds {g}"
        if (h := next((h for h in hid if f.is_relative_to(h)), None)) is not None:
            return f"its folder {f} is inside {h}, which no worker sees"
    return ""


def minutes(value: object, default: float) -> float:
    """A [needs] minutes key as a number of minutes, its default when it is none, not a number or below zero."""
    try:
        m = float(value) if value not in (None, "") else default      # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return m if m >= 0 else default


def held(path: str | Path, within: float = MINUTES, now: float | None = None) -> bool:
    """The machine is held: `path` is a file whose first line is a whole number of seconds since the epoch neither after
    `now` nor more than `within` minutes before it. Anything else, an empty path too, is not held."""
    if not str(path or "").strip():
        return False
    try:                                         # the first line parsed inside: a reader that cannot read holds nothing
        first = (Path(path).read_text(encoding="utf-8").splitlines() or [""])[0].strip()
        if not WHOLE.fullmatch(first):
            return False
        age = (time.time() if now is None else now) - int(first)
    except (OSError, UnicodeDecodeError, ValueError, OverflowError):
        return False
    return 0 <= age <= within * 60


def main(argv: Sequence[str], sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time) -> int:
    """The waiter: COMMAND run and its status passed on when the machine is not held; held past --wait minutes, one line and
    WAITED, COMMAND never run."""
    ap = argparse.ArgumentParser(prog="python -m yerk_ai.hold", description="run a command once the machine is not held")
    ap.add_argument("--file", default="", help="the hold file ([needs] hold); empty: never held")
    ap.add_argument("--minutes", default=str(MINUTES), help="how old the file's time may be and still hold ([needs] hold_minutes)")
    ap.add_argument("--wait", default=str(WAIT_MINUTES), help="minutes to wait for the hold to end ([needs] hold_wait_minutes)")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="-- then the command")
    a = ap.parse_args(list(argv))
    cmd = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not cmd:
        ap.error("no command after --")
    within, wait = minutes(a.minutes, MINUTES), minutes(a.wait, WAIT_MINUTES)
    end = clock() + wait * 60
    while held(a.file, within, clock()):
        if (left := end - clock()) <= 0:
            print(words.HOLD_WAITED.format(span=words.span(wait * 60), code=WAITED), flush=True)
            return WAITED
        sleep(min(LOOK, left))
    env = dict(os.environ)
    if CALLER in env:                            # needs.waiter's: COMMAND gets the caller's own PYTHONPATH, never the daemon's
        env.pop("PYTHONPATH", None)
        if (mine := env.pop(CALLER)):
            env["PYTHONPATH"] = mine
    code = subprocess.run(cmd, env=env).returncode
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
