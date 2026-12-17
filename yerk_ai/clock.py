"""The clock a worker sees: one line beside a tool's result, at most once a minute, saying how much of its cap has gone.

A worker and an agent job's run are told their cap once, in their prompt, and `claude -p` shows them the date and never the time,
so a run cannot tell minute 5 from minute 55. The hook every worker already has after a tool call (hidden.py, run as a program:
workers.gate_settings) loads this file by its path and puts the line beside the result it answers for: one process after a call,
never two. So this file is the standard library alone and imports nothing of the package; it starts nothing, reads and writes in
the worker's own folder only, and never waits: that hook has a limit, and one stopped at it would lose the cleaning too."""
from __future__ import annotations

import json
import os
import stat
import time

EVERY = 60.0          # seconds from one line to the next


def plain(folder: str | os.PathLike[str], name: str, flags: int = os.O_RDONLY) -> int:
    """A file of the worker's folder opened: its descriptor, never one a link names, and at once whatever is there. The worker's
    shell can leave a link or a FIFO at a name read here; either is an error, and so is all but a regular file. The clock's own
    two, `.started` and `.clock`, have one name each, so one that is a second name of another file (a hard link) is an error too."""
    fd = os.open(os.path.join(folder, name), flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    st = os.fstat(fd)
    if stat.S_ISREG(st.st_mode) and (st.st_nlink == 1 or name not in (".started", ".clock")):
        return fd
    os.close(fd)
    raise OSError(f"{name} is not a regular file of its own")


def worker_clock(folder: str | os.PathLike[str], now: float | None = None) -> str:
    """"[clock] 23 min of 60 (past the cap the run is stopped)": whole minutes since the run began, of its cap's; "" with no cap
    on file, inside a minute of the last line, and for anything here that does not read. The cap is worker.json's, in seconds;
    the run began at `.started`, which its run step writes as claude starts (workers.run), or with none when its PROMPT.md was
    written; `.clock`'s own time is the last line's."""
    now = time.time() if now is None else now
    try:
        with os.fdopen(plain(folder, "worker.json")) as f:
            cap = json.load(f).get("cap")
        if not cap:
            return ""
        try:
            with os.fdopen(plain(folder, ".started")) as f:
                began = float(f.read(64))
        except FileNotFoundError:
            began = os.lstat(os.path.join(folder, "PROMPT.md")).st_mtime
        gone = max(0, round(now - began)) // 60                        # `.started` is a whole second, so the difference is one too
        line = f"[clock] {gone} min of {max(1, round(cap / 60))} (past the cap the run is stopped)"
        fd = plain(folder, ".clock", os.O_WRONLY | os.O_CREAT)
        try:
            last = os.fstat(fd)
            if last.st_size and 0 <= now - last.st_mtime < EVERY:      # an empty one was made just now, by this call
                return ""
            os.write(fd, b"\n")
            os.utime(fd, (now, now))
        finally:
            os.close(fd)
        return line
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return ""
