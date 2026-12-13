"""An owner room's ask handed to the other assistant on this box when the room watches no channel where it answers (need
194): `send` posts to Yerk's own rooms, an add-on's Discord tool reads only and `ask` posted only where the room watches,
so such a room had no way to reach it. The box's own command takes it: yerkd.toml [watch] hand, else `hand` in an
assistant.json beside an owner room's add-on's server (the hands plug-in's), read only where page.addon_file trusts a
file. The ask goes in a 0600 file of its own whose path is the command's last word, never on a command line; the command
runs off the loop for WAIT at most, and what it prints is that assistant's answer, cut at MOST."""
from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from . import words
from .channels import page

FILE = "assistant.json"      # beside an add-on's server script: {"hand": ["program", "word", ...]}
WAIT = 900.0                 # seconds the command runs at most: a step takes the assistant a while
MOST = 4000                  # characters of its answer the room's turn carries


def command(said: Any, servers: Any, state: Path | None = None) -> list[str]:
    """The hand command, a list of words: [watch] hand when yerkd.toml names one (`said`), else the first assistant.json
    beside an owner room's add-on's server (`servers`) that names one; [] when neither does or the one named is no list of
    words (an empty word, a NUL in one, a first word that is an option)."""
    got = said if said is not None else page.addon_file(servers, state, FILE).get("hand")
    if isinstance(got, list) and got and all(isinstance(w, str) and w and "\0" not in w for w in got) and not got[0].startswith("-"):
        return list(got)
    return []


def run(cmd: list[str], text: str, folder: Path, wait: float = WAIT) -> dict[str, Any]:
    """`text` handed over: written to a 0600 file in `folder` (Yerk's state, never a room's work folder), `cmd` run with its
    path last, its input empty, at most `wait` seconds in a session of its own, whose whole group is killed when the wait
    runs out, the file removed after. {"ok": True, "answer"} with what it printed, else {"ok": False, "error"} in words,
    "late" set when the wait ran out."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="ask-", suffix=".md", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        with subprocess.Popen([*cmd, name], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                              errors="replace", start_new_session=True) as p:
            try:
                out, err = p.communicate(timeout=wait)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(OSError):
                    os.killpg(p.pid, signal.SIGKILL)       # what it started too, never left running past the wait
                p.communicate()
                return {"ok": False, "late": True, "error": ""}
    except OSError:
        return {"ok": False, "error": words.HAND_NO_PROGRAM.format(name=Path(cmd[0]).name)}
    finally:
        with contextlib.suppress(OSError):
            os.unlink(name)
    if p.returncode:
        last = next((x.strip() for x in reversed(err.splitlines()) if x.strip()), "")
        return {"ok": False, "error": words.line(words.no_paths(last), 160) or words.HAND_BROKE}
    answer = out.strip()
    return {"ok": True, "answer": answer if len(answer) <= MOST else answer[:MOST - 3] + "..."}
