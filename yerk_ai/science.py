"""The data-science Python every room's shell runs: numpy, pandas, SciPy, scikit-learn and matplotlib at the versions
science.txt pins, in one environment under the state folder that yerkd builds with uv after its start, since a room's
sandbox reaches no package index and the daemon does. It is a venv over the python3 the rooms find, its own libraries kept
(--system-site-packages), put first on each shell room's PATH (Yerkd.spec_for), so `python3` there imports them; a trusted
room's wall re-opens it read only. Built in a folder of its own and moved into place whole, so a room never imports a
half-built one, with copies and not links into uv's cache, which the wall hides; its stamp names the pins and the
interpreter it was built over, as that python says it is (said), and a change of either builds it again."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Callable

PINS = Path(__file__).with_name("science.txt")
DIR, STAMP = "science", "yerk-science.json"
UV = "uv"           # looked up on the daemon's PATH; the tests point it at nothing, so no test downloads a wheel
HOMES = (".local/bin", ".cargo/bin")     # then where uv's own installer puts it, which a unit's PATH may not name
WAIT = 900          # seconds one step may take: the install fetches about 100 MB of wheels
SAY = "import os, sys; print(os.path.realpath(sys.executable)); print(sys.version.split()[0])"
Run = Callable[..., "subprocess.CompletedProcess[str]"]


def folder(state: Path) -> Path:
    return state / DIR


def wanted(python: str) -> dict[str, str]:
    return {"pins": hashlib.sha256(PINS.read_bytes()).hexdigest(), "python": python}


def said(python: str, run: Run) -> str:
    """What `python` says it is: its own file, every link followed (a distro's python3 is a link an upgrade moves to the next
    python, which never reads this one's lib/), then its version (one replaced where it was); "" when it cannot say."""
    try:
        r = run([python, "-I", "-c", SAY], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return "" if r.returncode else (r.stdout or "").strip()


def ready(state: Path, python: str) -> bool:
    try:
        return bool(json.loads((folder(state) / STAMP).read_text()) == wanted(python))
    except (OSError, ValueError):
        return False


def reads(state: Path) -> list[Path]:
    """What a trusted room's wall re-opens read only: the environment once it is there (a missing path fails the sandbox)."""
    return [folder(state).resolve()] if (folder(state) / STAMP).is_file() else []


def path_for(state: Path, path: str) -> str:
    """`path`, a PATH, with the environment's bin first and once."""
    first = str(folder(state) / "bin")
    return ":".join([first, *(p for p in path.split(":") if p and p != first)])


def build(state: Path, run: Run | None = None) -> tuple[bool, str]:
    """(ok, why): the environment built over the file python3 reaches unless its stamp is the pins' and that python's already,
    uv's own last line when a step failed. No uv or no python3 on the daemon's PATH, or one that cannot say what it is, is
    (False, "") with nothing tried: `yerk abilities` names uv."""
    uv, python = shutil.which(UV) or shutil.which(UV, path=":".join(str(Path.home() / h) for h in HOMES)), shutil.which("python3")
    if not uv or not python or not (python := said(python, run or subprocess.run)):
        return False, ""
    if ready(state, python):
        return True, ""
    new, old = state / f"{DIR}.new", state / f"{DIR}.old"
    shutil.rmtree(new, ignore_errors=True)
    for argv in ([uv, "venv", "--quiet", "--relocatable", "--system-site-packages", "--python", python.splitlines()[0], str(new)],
                 [uv, "pip", "install", "--quiet", "--link-mode", "copy", "--python", str(new / "bin" / "python"), "-r", str(PINS)]):
        try:
            r = (run or subprocess.run)(argv, capture_output=True, text=True, timeout=WAIT)
        except (OSError, subprocess.SubprocessError) as e:
            r = subprocess.CompletedProcess(argv, 1, "", str(e))
        if r.returncode:
            shutil.rmtree(new, ignore_errors=True)
            return False, ([x for x in (r.stderr or "").strip().splitlines() if x.strip()] or ["uv said nothing"])[-1]
    (new / STAMP).write_text(json.dumps(wanted(python)))
    shutil.rmtree(old, ignore_errors=True)
    if folder(state).exists():
        folder(state).rename(old)
    new.rename(folder(state))
    shutil.rmtree(old, ignore_errors=True)
    return True, ""
