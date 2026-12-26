"""What the tests alone do with the package: a text asked of a room's process and its turn waited for, a hand-off run to its
answer, a transcripts run's folder made. Each is written with the package's own steps, so a test drives what the daemon does."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from yerk_ai import handoff, watch, words
from yerk_ai.engine import RoomProcess, Turn


def ask(rp: RoomProcess, text: str, timeout: float = 600.0) -> Turn:
    """`text` sent to a room's process and its turn waited for."""
    return rp.read_turn(rp.send(text), timeout)


class Driven(RoomProcess):
    """A room's process a test asks itself and closes with a `with`."""

    def ask(self, text: str, timeout: float = 600.0) -> Turn:
        return ask(self, text, timeout)

    def __enter__(self) -> "Driven":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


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
