"""Runs a program in a process group of its own, so that at its time everything it started ends with it."""
from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import time
from typing import Any, Sequence

# yt-dlp's words for Node, the runtime an install has: it takes deno alone unasked, and with none YouTube leaves it the one
# player that needs none. It runs Node under Node's own permission model. A yt-dlp from before it took a runtime says OLD.
JS, OLD = ("--js-runtimes", "node"), "no such option: --js-runtimes"
REFUSED = re.compile(r"not a bot|HTTP Error 403", re.I)    # YouTube's bot check and its 403 on a video's data, in yt-dlp's words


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


def ytdlp(argv: list[str], timeout: float, lead: Sequence[str] = (), again: Sequence[float] = (), **how: Any) -> subprocess.CompletedProcess[Any]:
    """yt-dlp (`argv`, its name first) run as `run` runs a program, in text, under `lead` (nice's words), told it may answer a
    site's check with Node (JS); one too old to know those words (OLD) is run as it was before. `again`: the seconds before
    each further try of a run YouTube refused in a way that comes and goes (REFUSED), every try inside `timeout`."""
    end, js, waits = time.monotonic() + timeout, list(JS), list(again)
    while True:
        p = run([*lead, argv[0], *js, *argv[1:]], end - time.monotonic(), **how)
        if js and p.returncode == 2 and OLD in p.stderr:
            js = []
        elif waits and p.returncode and REFUSED.search(p.stderr) and end - time.monotonic() > waits[0]:
            time.sleep(waits.pop(0))                  # a refusal that stands past the last try is said in the site's words
        else:
            return p
