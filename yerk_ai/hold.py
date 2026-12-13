"""The machine's hold ([needs] hold): a file the machine's own writer keeps fresh while the machine is in use, so the needs
pipeline (pipeline.py) and a need worker's test runs give way to it. Its first line is a whole number of seconds since the
epoch, the time its writer last wrote it; a second line, when there, is a few words of why, for a person.

- The one reader (`held`): held only when the file is there, its first line parses and that time is neither in the future
  nor older than [needs] hold_minutes. Missing, empty, unreadable, garbled, future-dated or stale holds nothing, and so does
  an empty path: a reader that cannot read holds nothing.
- The waiter (`main`), the one command a need worker runs a test command through:
  `python -m yerk_ai.hold --file PATH --minutes M --wait W -- COMMAND...`. Not held, it runs COMMAND and exits with its
  status; held, it looks again every LOOK seconds up to W minutes ([needs] hold_wait_minutes) and, still held, prints one
  line and exits WAITED without running COMMAND. Started with PYTHONPATH the daemon's checkout for its own import, it hands
  COMMAND the caller's own PYTHONPATH back (CALLER, needs.waiter), so a test run through it imports the worker's tree.
- The test slots ([needs] test_slots K, `--slots DIR --of K`): before COMMAND, after the hold, one of K slot files in DIR
  held by flock (an open fd is enough, so a read-only bind serves) for as long as COMMAND runs; slot 0 only for a waiter
  started with `--kept` (the workers of the need landing now), so its checks never wait behind the road's. None free within
  --wait minutes: one line and WAITED, COMMAND never run. A DIR that is not there holds nothing (`take`).
- The path's own check (`usable`): one a unit's property, a shell or a bind could split, misread or widen holds nothing,
  and so does one the daemon would read somewhere else than its writer writes it (OWN_TMP) and one that is there and is
  not a regular file (the reader opens only such a file, never waiting on it). It alone decides whether the pipeline reads
  the file for its own starts.
- The folder's check (`alone`): a need worker's unit is shown the hold's whole folder, read-only, and its brief given the
  waiter, only while that folder holds nothing but the hold file and its writer's temporary files; a stray file there
  never ends a hold the file says is on. A pipeline's tick lists the folder once (`once`), so every use in it agrees."""
from __future__ import annotations

import argparse
import codecs
import contextlib
import contextvars
import fcntl
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Iterable, Iterator, Sequence

from . import words

MINUTES, WAIT_MINUTES, LOOK, WAITED = 10.0, 15.0, 30.0, 75   # [needs] hold_minutes, hold_wait_minutes; a look; EX_TEMPFAIL
SLOT_LOOK, SLOT, SLOTS = 5.0, "slot-{}", "needs-slots"   # a look for a free test slot; a slot file's name; their folder in the state folder
WHOLE = re.compile(r"[0-9]{1,20}")            # a first line of more digits is no time: it holds nothing
BAD = re.compile(r"[\s'\"\\:,]")              # a unit property's separator, a shell's word end or quote: never in a hold's path
CALLER = "YERK_HOLD_PYTHONPATH"                  # the caller's own PYTHONPATH, handed back to COMMAND (needs.waiter)
OWN_TMP = ("/tmp", "/var/tmp")                   # units/yerkd.service PrivateTmp=yes: the daemon's own, never the host's
NOT_FOUND, NOT_RUN = 127, 126                    # a command not found, found and not runnable: as a shell gives
NAMED, FIRST = 50, 256                           # a path a why names, in phone columns and characters (`named`); the bytes the reader reads
UTF16 = {codecs.BOM_UTF16_LE: "utf-16-le", codecs.BOM_UTF16_BE: "utf-16-be"}    # a file by its BOM, as Windows' Out-File writes


class Reading:
    """One listing of each hold's folder (`once`): the answers `alone` gave, while it is open."""

    def __init__(self) -> None:
        self.said: dict[str, str] = {}
        self.open = True


READING: contextvars.ContextVar[Reading | None] = contextvars.ContextVar("yerk_hold_reading", default=None)


@contextlib.contextmanager
def once() -> Iterator[None]:
    """Each hold's folder listed once inside (a pipeline's tick, a need worker's start): `alone` lists it the first time it
    is asked and hands every later ask the same answer, so the hold's lines, a start's waiter and its unit's bind never
    read two listings that disagree. Inside another, the outer one's; closed at its end, so a task begun inside never
    keeps a stale answer."""
    if (outer := READING.get()) is not None and outer.open:
        yield
        return
    mine = Reading()
    token = READING.set(mine)
    try:
        yield
    finally:
        mine.open = False
        READING.reset(token)


def named(path: str | Path) -> str:
    """A path as a why names it: NAMED phone columns (words.line) and NAMED characters, so a name of zero-column characters
    (combining marks, as a Mac's names come, backticks, VS16) never runs the why, and the room's line, past its cap."""
    cut = words.line(str(path), NAMED)
    return cut if len(cut) <= NAMED else cut[:NAMED - 3] + "..."


def usable(path: str | Path, guarded: Iterable[str | Path] = (), hidden: Iterable[str | Path] = ()) -> str:
    """"" when [needs] hold's path may be read and handed to a shell, else why not, in a few words for the machine room,
    each path in them cut as `named` cuts so the line that says it keeps its why whole: it is absolute (no ~, nothing
    relative); it holds no whitespace, quote, backslash, colon or comma; its folder is not /, the home, one of `guarded`
    (the daemon's state and private folders) or one of `hidden` (the paths the daemon hides from every worker), holds none
    of them and is inside none of `guarded` or `hidden`; it is not under OWN_TMP (the daemon's unit has a /tmp and
    /var/tmp of its own, while the writer and the workers' binds use the host's); and the path is a regular file when it
    is there. The folder is read as written and as its links resolve, at each use. What else the folder holds is
    `alone`'s, never this: a stray file there never ends a hold. An empty path is "" too: no hold, nothing to refuse.
    Never a raise."""
    p = str(path or "")
    if not p.strip():
        return ""
    if not os.path.isabs(p):
        return "it is not an absolute path"
    if BAD.search(p):
        return "it holds a space, a quote, a backslash, a colon or a comma"

    def both(x: str | Path) -> tuple[Path, Path]:
        return Path(os.path.normpath(x)), Path(os.path.realpath(x))

    top = [(x, n) for g, n in ((os.sep, "the root"), (Path.home(), "the home")) for x in both(g)]
    own = [x for g in guarded if str(g or "").strip() for x in both(g)]
    hid = [x for h in hidden if str(h or "").strip() for x in both(h)]
    folder = os.path.dirname(os.path.normpath(p))
    for f in both(folder):
        cut = named(f)
        if (n := next((n for g, n in top if g == f), "")) or (n := "one of the daemon's own" * (f in own)) or (n := "one no worker sees" * (f in hid)):
            return f"its folder {cut} is {n}"
        if (n := next((n for g, n in top if g.is_relative_to(f)), "")) or (n := "one of the daemon's own" * any(g.is_relative_to(f) for g in own)):
            return f"its folder {cut} holds {n}"
        if (h := next((h for h in hid if h.is_relative_to(f)), None)) is not None:
            return f"its folder {cut} holds {named(h.relative_to(f))}, which no worker sees"
        if any(f.is_relative_to(g) for g in own):
            return f"its folder {cut} is inside one of the daemon's own"
        if any(f.is_relative_to(h) for h in hid):
            return f"its folder {cut} is inside one no worker sees"
        if (t := next((t for x in OWN_TMP for t in both(x) if f.is_relative_to(t)), None)) is not None:
            return f"its folder {cut} is in {t}, and the daemon has a {t} of its own (PrivateTmp)"
    try:
        if not stat.S_ISREG(os.stat(p).st_mode):
            return "it is there and is not a regular file"
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        return "it is there and cannot be read as a file"
    return ""


def alone(path: str | Path) -> str:
    """"" when [needs] hold's folder holds nothing but the hold file and its writer's temporary files (names that start
    with the file's name and a dot), or is not there yet (the bind's "-" skips it), else why, in a few words for the
    machine room, the folder cut as `named` cuts: only then is a need worker's unit shown the folder (Systemd.shown) and
    its brief given the waiter (needs.waiter). One that cannot be listed is not shown either. The pipeline's own hold never
    turns on this (`usable` alone). Inside `once`, each folder is listed once. An empty or relative path is "": `usable`
    refuses the second. Never a raise."""
    p = str(path or "")
    if not p.strip() or not os.path.isabs(p):
        return ""
    key, reading = os.path.normpath(p), READING.get()
    if reading is not None and reading.open and key in reading.said:
        return reading.said[key]
    folder, name = os.path.dirname(key), os.path.basename(key)
    try:
        why = (f"its folder {named(folder)} holds more than the hold file and its writer's temporary files"
               if [e for e in os.listdir(folder) if e != name and not e.startswith(name + ".")] else "")
    except FileNotFoundError:
        why = ""                                     # not there yet: nothing in it, and the bind's "-" skips it
    except (OSError, ValueError):
        why = f"its folder {named(folder)} cannot be listed"
    if reading is not None and reading.open:
        reading.said[key] = why
    return why


def minutes(value: object, default: float) -> float:
    """A [needs] minutes key as a number of minutes, its default when it is none, not a number or below zero."""
    try:
        m = float(value) if value not in (None, "") else default      # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return m if m >= 0 else default


def slots(value: object) -> int:
    """[needs] test_slots as a whole number of slots, 2 or more (slot 0 is the landing need's alone); 0, none, for anything else."""
    try:
        k = int(str(value)) if value not in (None, "", True, False) else 0
    except (TypeError, ValueError):
        return 0
    return k if k >= 2 else 0


def take(folder: str, k: int, kept: bool) -> int | None:
    """One of the `k` slot files in `folder` held by flock, its fd (the slot is held while it is open): slot 0 first and only
    for `kept`, else 1 to k-1; None while each it may take is held. A slot file not there is made where the folder may be
    written, else opened read-only, as a unit shown the folder read-only opens the daemon's."""
    for i in ([0] if kept else []) + list(range(1, k)):
        path = os.path.join(folder, SLOT.format(i))
        try:
            fd = os.open(path, os.O_RDONLY | os.O_CREAT | os.O_CLOEXEC, 0o600)
        except OSError:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
            except OSError:
                continue
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            continue
        return fd
    return None


def first(data: bytes) -> str:
    """The first line of the bytes the reader read, stripped, and nothing after it ever decoded, so a why of any encoding or
    length (cut mid-character at FIRST) never garbles the time: a UTF-16 file read by its BOM, else UTF-8 with its BOM
    dropped; the line ends at the first newline or carriage return. A first line that is not text raises."""
    if (enc := UTF16.get(data[:2])):
        units = [data[i:i + 2] for i in range(2, len(data) - 1, 2)]
        end = next((k for k, u in enumerate(units) if u in ("\n".encode(enc), "\r".encode(enc))), len(units))
        return b"".join(units[:end]).decode(enc).strip()
    return data.split(b"\n", 1)[0].split(b"\r", 1)[0].removeprefix(codecs.BOM_UTF8).decode("utf-8").strip()


def held(path: str | Path, within: float = MINUTES, now: float | None = None) -> bool:
    """The machine is held: `path` is a regular file whose first line, in its first FIRST bytes (`first`: UTF-8, with or
    without a BOM, or UTF-16 by its BOM), is a whole number of seconds since the epoch neither after `now` nor more than
    `within` minutes before it. Anything else, an empty path too, is not held, and nothing but a regular file is read:
    opened without waiting, so a FIFO or a device answers at once."""
    if not str(path or "").strip():
        return False
    try:                                         # the first line parsed inside: a reader that cannot read holds nothing
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC)   # a FIFO's open never waits
        try:                                     # a FIFO, a device, a socket or a folder holds nothing: never read
            data = os.read(fd, FIRST) if stat.S_ISREG(os.fstat(fd).st_mode) else b""
        finally:
            os.close(fd)
        line = first(data)
        if not WHOLE.fullmatch(line):
            return False
        age = (time.time() if now is None else now) - int(line)
    except (OSError, UnicodeDecodeError, ValueError, OverflowError):
        return False
    return 0 <= age <= within * 60


def main(argv: Sequence[str], sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time) -> int:
    """The waiter: COMMAND run and its status passed on when the machine is not held; held past --wait minutes, one line and
    WAITED, COMMAND never run. A COMMAND that cannot be found or run is one line and a shell's status, never a raise: one
    that is there and cannot start, as a script whose #! line names an interpreter that is not, is 126, not 127."""
    ap = argparse.ArgumentParser(prog="python -m yerk_ai.hold", description="run a command once the machine is not held")
    ap.add_argument("--file", default="", help="the hold file ([needs] hold); empty: never held")
    ap.add_argument("--minutes", default=str(MINUTES), help="how old the file's time may be and still hold ([needs] hold_minutes)")
    ap.add_argument("--wait", default=str(WAIT_MINUTES), help="minutes to wait for the hold to end ([needs] hold_wait_minutes)")
    ap.add_argument("--slots", default="", help="the test slots' folder ([needs] test_slots); empty: no slot taken")
    ap.add_argument("--of", default="0", help="how many test slots there are ([needs] test_slots)")
    ap.add_argument("--kept", action="store_true", help="the landing need's worker: slot 0, kept for it, first")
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
    k = slots(a.of)
    slot: int | None = None
    while k and a.slots and os.path.isdir(a.slots) and (slot := take(a.slots, k, a.kept)) is None:
        if (left := end - clock()) <= 0:
            print(words.HOLD_NO_SLOT.format(span=words.span(wait * 60), code=WAITED), flush=True)
            return WAITED
        sleep(min(SLOT_LOOK, left))
    try:
        return run(cmd)
    finally:
        if slot is not None:
            os.close(slot)


def run(cmd: list[str]) -> int:
    """COMMAND run with the caller's own PYTHONPATH, its status as a shell gives it."""
    env = dict(os.environ)
    if CALLER in env:                            # needs.waiter's: COMMAND gets the caller's own PYTHONPATH, never the daemon's
        env.pop("PYTHONPATH", None)
        if (mine := env.pop(CALLER)):
            env["PYTHONPATH"] = mine
    try:                                         # as a shell says it: not found 127, found and not runnable 126
        code = subprocess.run(cmd, env=env).returncode
    except FileNotFoundError as e:               # the command, or the interpreter its #! line names: a shell tells them apart
        if not os.path.exists(shutil.which(cmd[0], path=env.get("PATH")) or "" if os.sep not in cmd[0] else cmd[0]):
            print(words.HOLD_NOT_FOUND.format(command=words.line(shlex.quote(cmd[0]), 200), code=NOT_FOUND), file=sys.stderr, flush=True)
            return NOT_FOUND
        why = f"bad interpreter: {e.strerror or 'No such file or directory'}"
        print(words.HOLD_NOT_RUN.format(command=words.line(shlex.quote(cmd[0]), 200), why=why, code=NOT_RUN), file=sys.stderr, flush=True)
        return NOT_RUN
    except (OSError, ValueError) as e:
        why = words.line(e.strerror or str(e) if isinstance(e, OSError) else str(e), 120)
        print(words.HOLD_NOT_RUN.format(command=words.line(shlex.quote(cmd[0]), 200), why=why, code=NOT_RUN), file=sys.stderr, flush=True)
        return NOT_RUN
    return code if code >= 0 else 128 - code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
