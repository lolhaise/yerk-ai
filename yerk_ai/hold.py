"""The machine's hold ([needs] hold): a file the machine's own writer keeps fresh while the machine is in use, so the needs
pipeline (pipeline.py) and a need worker's test runs give way to it. Its first line is a whole number of seconds since the
epoch, the time its writer last wrote it; a second line, when there, is a few words of why, for a person.

- The one reader (`held`): held only when the file is there, its first line parses and that time is neither in the future
  nor older than [needs] hold_minutes. Missing, empty, unreadable, garbled, future-dated or stale holds nothing, and so does
  an empty path: a reader that cannot read holds nothing.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

MINUTES = 10.0                                           # [needs] hold_minutes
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

