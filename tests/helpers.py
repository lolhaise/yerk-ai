"""What the tests alone do with the package: a text asked of a room's process and its turn waited for, a hand-off run to its
answer, a transcripts run's folder made. Each is written with the package's own steps, so a test drives what the daemon does."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from yerk_ai import handoff, watch, words
from yerk_ai.engine import RoomProcess, Turn


def ask(rp: RoomProcess, text: str, timeout: float = 600.0) -> Turn:
    """`text` sent to a room's process, its turn waited for and put in the ledger, as a room does."""
    rp.record(turn := rp.read_turn(rp.send(text), timeout))
    return turn


class Driven(RoomProcess):
    """A room's process a test asks itself and closes with a `with`."""

    def ask(self, text: str, timeout: float = 600.0) -> Turn:
        return ask(self, text, timeout)

    def __enter__(self) -> "Driven":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def timed_from(monkeypatch: Any, up: Callable[["subprocess.Popen[Any]"], bool]) -> None:
    """The time a program has (Popen.communicate's) runs from the moment `up` is so of it: its stand-in runs and has written what the test
    reads once it is killed. Off the start, a stand-in slow to come up was killed first (`up` has a minute, for one that never does)."""
    real = subprocess.Popen.communicate

    def communicate(self: Any, *a: Any, **k: Any) -> Any:
        end = time.monotonic() + 60
        while not up(self) and time.monotonic() < end:
            time.sleep(0.02)
        return real(self, *a, **k)
    monkeypatch.setattr(subprocess.Popen, "communicate", communicate)


def handed_from(monkeypatch: Any, up: Path) -> None:
    """timed_from for a hand-off's command, which a program of its own runs (handoff.RUN): its wait runs from the moment it has written `up`."""
    monkeypatch.setattr(handoff, "RUN", f"""import pathlib, subprocess, time
real, up = subprocess.Popen.communicate, pathlib.Path({str(up)!r})
def communicate(self, *a, **k):
    end = time.monotonic() + 60
    while not (up.is_file() and up.read_text()) and time.monotonic() < end:
        time.sleep(0.02)
    return real(self, *a, **k)
subprocess.Popen.communicate = communicate
{handoff.RUN}""")


def awaited_from(monkeypatch: Any, up: Callable[[], bool]) -> None:
    """timed_from for a wait on the loop: what `asyncio.timeout` gives runs from the moment `up` is so."""
    real = asyncio.timeout

    @contextlib.asynccontextmanager
    async def timeout(wait: float) -> AsyncIterator[Any]:
        async def clock(t: asyncio.Timeout) -> None:
            while not up():
                await asyncio.sleep(0.01)
            t.reschedule(asyncio.get_running_loop().time() + wait)
        async with real(60) as t:
            runs = asyncio.ensure_future(clock(t))
            try:
                yield t
            finally:
                runs.cancel()
    monkeypatch.setattr(asyncio, "timeout", timeout)


def line_of(caplog: Any, text: str, most: float = 30.0) -> str:
    """The first line of the log that holds `text`, waited for: a room's thread says it a moment after it let the room go."""
    end = time.monotonic() + most
    while not (got := next((m for m in caplog.messages if text in m), "")):
        assert time.monotonic() < end, f"no line with {text!r} in {most:g} s, the last ones: {caplog.messages[-3:]}"
        time.sleep(0.02)
    return got


def wrote(f: Path) -> str:
    """What a stand-in wrote in `f`, "" while there is nothing."""
    return f.read_text() if f.is_file() else ""


def whole(f: Path) -> list[Any]:
    """Each JSON line a stand-in wrote in `f`, in order. One it is still writing (a long one goes to the disk in pieces) is not there yet."""
    return [json.loads(x) for x in wrote(f).splitlines(keepends=True) if x.endswith("\n")]


def folder_for(root: Path, name: str) -> Path:
    """A transcripts run's folder, made as the daemon's tool makes it (watch.held)."""
    with watch.held(root, name):
        return root / name


def hand(cmd: list[str], text: str, folder: Path, wait: float = handoff.WAIT) -> dict[str, Any]:
    """`text` handed over and waited for: the unit's own steps (handoff.RUN) as a child of this process, read as the room's
    turn reads them, every file of it removed after."""
    mid = f"ask-run-{os.getpid()}-{time.time_ns()}"
    try:
        subprocess.run(handoff.begin(cmd, folder, mid, text, {}, wait), stdin=subprocess.DEVNULL, check=False)
        return handoff.read(folder, mid) or {"ok": False, "error": words.HAND_BROKE}
    finally:
        handoff.end(folder, mid)
