"""An owner room's ask handed to the other assistant on this box when the room watches no channel where it answers (need
194): `send` posts to Yerk's own rooms, an add-on's Discord tool reads only and `ask` posted only where the room watches,
so such a room had no way to reach it. The box's own command takes it: yerkd.toml [watch] hand, else `hand` in an
assistant.json beside an owner room's add-on's server (the hands plug-in's), read only where page.addon_file trusts a
file. The ask goes in a 0600 file of its own whose path is the command's last word, never on a command line; the command
runs for WAIT at most in a transient unit of its own, yerk-hand-<mid>, as a worker does, so a restart of yerkd never ends it, and
what it prints is that assistant's answer, written by the unit to <mid>.answer (0600) and cut at MOST when it is read; a unit that
ends with none written is seen within LOOK (Yerkd.handed)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import words
from .channels import page

FILE = "assistant.json"      # beside an add-on's server script: {"hand": ["program", "word", ...]}
WAIT = 900.0                 # seconds the command runs at most: a step takes the assistant a while
MOST = 4000                  # characters of its answer the room's turn carries
UNIT = "yerk-hand-"          # a hand's transient unit, yerk-hand-<mid>
OUT = "handed to "           # an ask row's note while its answer is out (daemon.hand_busy: its room's slot)
EVERY = 1.0                  # seconds between two looks for a hand's answer file
LOOK = 15.0                  # seconds between two looks at whether its unit still runs (a systemctl read each)
# the unit's own process (python -I -S -c RUN answer wait cmd... note): the command run with the note's path its last word, its
# input empty, in a session of its own whose whole group is killed when the wait runs out; how it ended and what it printed
# written to the answer file, 0600, whole or not at all
RUN = """import json, os, signal, subprocess, sys
out, wait, cmd = sys.argv[1], float(sys.argv[2]), sys.argv[3:]
try:
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
                         start_new_session=True)
    try:
        o, e = p.communicate(timeout=wait)
        end = {"code": p.returncode, "out": o, "err": e[-4000:]}
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        p.communicate()
        end = {"late": True}
except OSError:
    end = {"missing": os.path.basename(cmd[0])}
fd = os.open(out + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    json.dump(end, f)
os.replace(out + ".part", out)
"""


def command(said: Any, servers: Any, state: Path | None = None) -> list[str]:
    """The hand command, a list of words: [watch] hand when yerkd.toml names one (`said`), else the first assistant.json
    beside an owner room's add-on's server (`servers`) that names one; [] when neither does or the one named is no list of
    words (an empty word, a NUL in one, a first word that is an option)."""
    got = said if said is not None else page.addon_file(servers, state, FILE).get("hand")
    if isinstance(got, list) and got and all(isinstance(w, str) and w and "\0" not in w for w in got) and not got[0].startswith("-"):
        return list(got)
    return []


def files(folder: Path, mid: str) -> tuple[Path, Path, Path]:
    """A hand's files in `folder` (state/asks): its note, the command's last word; its answer, the unit's; what yerkd keeps of
    the ask (who, at, its words, who it was made for, when it started, the line its room was told)."""
    return folder / f"{mid}.md", folder / f"{mid}.answer", folder / f"{mid}.json"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(text)


def begin(cmd: list[str], folder: Path, mid: str, note: str, kept: dict[str, Any], wait: float = WAIT) -> list[str]:
    """The ask kept (`kept`) and its note written, each 0600 in `folder` (Yerk's state, never a room's work folder); the argv of
    the unit's own process (RUN)."""
    path, answer, keep = files(folder, mid)
    write(keep, json.dumps(kept))
    write(path, note)
    return [sys.executable, "-I", "-S", "-c", RUN, str(answer), str(wait), *cmd, str(path)]


def kept(folder: Path, mid: str) -> dict[str, Any]:
    try:
        got = json.loads(files(folder, mid)[2].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def read(folder: Path, mid: str) -> dict[str, Any] | None:
    """What the hand's unit wrote, as its room is told it: {"ok": True, "answer"} with what it printed, else {"ok": False, "error"}
    in words, "late" set when the wait ran out; None while there is no answer file."""
    try:
        end = json.loads(files(folder, mid)[1].read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"ok": False, "error": words.HAND_BROKE}
    if end.get("late"):
        return {"ok": False, "late": True, "error": ""}
    if end.get("missing"):
        return {"ok": False, "error": words.HAND_NO_PROGRAM.format(name=end["missing"])}
    if end.get("code"):
        last = next((x.strip() for x in reversed(str(end.get("err") or "").splitlines()) if x.strip()), "")
        return {"ok": False, "error": words.line(words.no_paths(last), 160) or words.HAND_BROKE}
    answer = str(end.get("out") or "").strip()
    return {"ok": True, "answer": answer if len(answer) <= MOST else answer[:MOST - 3] + "..."}


def end(folder: Path, mid: str) -> None:
    for f in files(folder, mid):
        with contextlib.suppress(OSError):
            f.unlink()


def run(cmd: list[str], text: str, folder: Path, wait: float = WAIT) -> dict[str, Any]:
    """`text` handed over and waited for here: the unit's own steps (RUN) as a child of this process, read as the room's turn
    reads them, every file of it removed after; the check's road to what a hand gives (read)."""
    mid = f"ask-run-{os.getpid()}-{time.time_ns()}"
    try:
        subprocess.run(begin(cmd, folder, mid, text, {}, wait), stdin=subprocess.DEVNULL, check=False)
        return read(folder, mid) or {"ok": False, "error": words.HAND_BROKE}
    finally:
        end(folder, mid)


class Units:
    """systemd-run --user for a hand's unit, which outlives yerkd (a worker's road), and the yerk-hand-* units running (None:
    unreadable); both run as the loop's own subprocesses, no thread of its default executor, so a stop never waits on a hand."""

    async def start(self, unit: str, argv: list[str], cap: float) -> str:
        env = [f"--setenv={k}={os.environ[k]}" for k in ("PATH", "YERK_PRIVATE", "YERK_STATE") if k in os.environ]
        p = await asyncio.create_subprocess_exec(
            "systemd-run", "--user", "--unit", unit, "--collect", "--quiet", "--description", f"Yerk AI hand {unit.removeprefix(UNIT)}",
            "-p", f"RuntimeMaxSec={max(1, int(cap))}", "-p", "KillMode=control-group", "-p", "TimeoutStopSec=10",
            "-p", "NoNewPrivileges=yes", "-p", "PrivateTmp=yes", *env, "--", *argv,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        _, err = await p.communicate()
        return f"systemd-run exited {p.returncode}: {err.decode(errors='replace').strip()[:200]}" if p.returncode else ""

    async def running(self) -> set[str] | None:
        try:
            p = await asyncio.create_subprocess_exec("systemctl", "--user", "list-units", f"{UNIT}*", "--all", "--plain", "--no-legend",
                                                     "--no-pager", stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                                     stderr=subprocess.DEVNULL)
            out, _ = await p.communicate()
        except OSError:
            return None
        if p.returncode:
            return None
        rows = [x.split() for x in out.decode(errors="replace").splitlines() if x.strip()]
        return {r[0].removesuffix(".service") for r in rows if len(r) > 2 and r[2] not in ("inactive", "failed")}
