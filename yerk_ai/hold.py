"""The machine's hold ([needs] hold): a file the machine's own writer keeps fresh while the machine is in use, so the needs
pipeline (pipeline.py) and a need worker's test runs give way to it. Its first line is a whole number of seconds since the
epoch, the time its writer last wrote it; a second line, when there, is a few words of why, for a person.

- The one reader (`held`): held only when the file is there, its first line parses and that time is neither in the future
  nor older than [needs] hold_minutes. Missing, empty, unreadable, garbled, future-dated or stale holds nothing, and so does
  an empty path: a reader that cannot read holds nothing.
- The waiter (`main`), the one command a need worker runs a test command through:
  `python -m yerk_ai.hold --file PATH --minutes M --wait W -- COMMAND...`. Not held, it runs COMMAND and exits with its
  status; held, it looks again every LOOK seconds up to W minutes ([needs] hold_wait_minutes) and, still held, prints one
  line and exits WAITED without running COMMAND."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Sequence

from . import words

MINUTES, WAIT_MINUTES, LOOK, WAITED = 10.0, 15.0, 30.0, 75   # [needs] hold_minutes, hold_wait_minutes; a look; EX_TEMPFAIL
WHOLE = re.compile(r"[0-9]+")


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
    try:
        first = (Path(path).read_text(encoding="utf-8").splitlines() or [""])[0].strip()
    except (OSError, UnicodeDecodeError, ValueError):
        return False
    if not WHOLE.fullmatch(first):
        return False
    age = (time.time() if now is None else now) - int(first)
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
    code = subprocess.run(cmd).returncode
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
