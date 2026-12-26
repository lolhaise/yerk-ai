"""Runs a program in a process group of its own, so that at its time everything it started ends with it."""
from __future__ import annotations

import contextlib
import os
import signal
import subprocess
from typing import Any


def run(argv: list[str], timeout: float, **how: Any) -> subprocess.CompletedProcess[Any]:
    """`argv` run to its end, `how` in Popen's own words. Past `timeout` its whole group is killed and TimeoutExpired raised:
    subprocess.run would end the program alone, never a helper it started (yt-dlp's ffmpeg, LibreOffice's soffice.bin)."""
    with subprocess.Popen(argv, **{"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "start_new_session": True, **how}) as p:
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(OSError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            raise
    return subprocess.CompletedProcess(argv, p.returncode, out, err)
