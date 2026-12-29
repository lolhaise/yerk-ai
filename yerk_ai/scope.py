"""A unit signals only its own: a worker, a job's script and a room's Claude Code are each started behind WALL, and from then on no
process of theirs can signal one they did not start, whatever sends it (the shell's kill, pkill, killall, a program's own call) and
wherever the number came from (typed, a variable, another command's answer): the kernel answers "Operation not permitted".

- The wall is the kernel's own (Landlock's signal scope, Linux 6.12): the process that asks for it and all it ever starts may signal
  each other and nobody else, for good; a signal to them from outside (yerkd's stop, systemd's) arrives as before. No path, socket or
  network rule is in it. The kernel takes it only from a process that gains no rights by a setuid program after, so sudo is refused.
- It also keeps them from tracing a process outside, or reading its environment and open files; a process list still names them all.
- A room's wall is its Claude Code's, each start a new one: what its shell left running under an earlier start is outside it, and
  `stop` (`yerk stop PID`) ends one of those, in the room's own group alone, by the user's systemd (Yerkd.refused_told says so).
- A signal that only asks whether a process is there is refused the same way: `runs` reads that answer by whose process it is.
- A kernel without it starts the command with no wall, and `walled` says so (`yerk doctor`)."""
from __future__ import annotations

import os
import subprocess
import sys
import time

TYPE_CHECKING = False               # mypy reads it as true; a job's light run imports this module, and typing's own import is a fifth of one
if TYPE_CHECKING:
    from typing import Sequence

# run -I -S by the interpreter Yerk runs on, the standard library alone: it becomes the command, under the same process number, with
# the environment it was given (read before this interpreter set LC_CTYPE for a C locale), the working folder, the open files and
# the signals at their defaults. landlock_create_ruleset (444) with only `scoped` set to the signal scope (2), no_new_privs
# (prctl 38), landlock_restrict_self (446): numbers every architecture shares. `--probe` in place of a command: 0 where the wall
# stands, 1 where the kernel has none. A command that cannot start: 127 and one line on stderr
WALL = """import os, signal, sys
def wall():
    import ctypes, struct
    c = ctypes.CDLL(None, use_errno=True)
    c.syscall.restype = ctypes.c_long
    attr = struct.pack("QQQ", 0, 0, 2)
    fd = c.syscall(ctypes.c_long(444), attr, ctypes.c_size_t(len(attr)), ctypes.c_uint(0))
    if fd < 0:
        return False
    try:
        return c.prctl(38, ctypes.c_ulong(1), ctypes.c_ulong(0), ctypes.c_ulong(0), ctypes.c_ulong(0)) == 0 \\
            and c.syscall(ctypes.c_long(446), ctypes.c_int(fd), ctypes.c_uint(0)) == 0
    finally:
        os.close(fd)
try:
    with open("/proc/self/environ", "rb") as f:
        env = dict(x.split(b"=", 1) for x in f.read().split(b"\\0") if b"=" in x)
except OSError:
    env = dict(os.environb)
try:
    up = wall()
except Exception:
    up = False
if sys.argv[1:] == ["--probe"]:
    os._exit(0 if up else 1)
try:
    for s in (signal.SIGPIPE, signal.SIGXFSZ):
        signal.signal(s, signal.SIG_DFL)
    os.execvpe(sys.argv[1], sys.argv[1:], env)
except BaseException as e:
    os.write(2, ("yerk wall: cannot start %r: %s\\n" % (sys.argv[1:2], e)).encode(errors="replace"))
os._exit(127)
"""


PROC, ROOM = "/proc", "room-"       # a room's own group under yerkd's unit is ROOM and its name (cgroups.ROOM)
LOOK = 5.0                          # seconds stop looks for what it signalled to be gone


def behind(argv: Sequence[str]) -> list[str]:
    """`argv` as it starts behind the wall: WALL by this interpreter, which then becomes it."""
    return [sys.executable, "-I", "-S", "-c", WALL, *argv]


def walled() -> bool:
    """Whether this kernel builds the wall, asked of a process that tries it and ends."""
    try:
        return subprocess.run(behind(["--probe"]), stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def runs(pid: int) -> bool:
    """A process of this user's runs under `pid`: asked with signal 0. A refusal is a yes where the process is this user's (one outside this
    one's wall), by the owner of /proc/PID; another user's is none of Yerk's, its number handed on since."""
    try:
        os.kill(pid, 0) if pid > 0 else None
    except PermissionError:
        try:
            return os.stat(f"{PROC}/{pid}").st_uid == os.geteuid()
        except OSError:
            return False
    except (OSError, OverflowError):
        return False
    return pid > 0


def refuses(pid: int) -> bool:
    """Whether this process's own wall keeps it from `pid`, one of this user's: between those nothing else refuses signal 0."""
    try:
        os.kill(pid, 0)
    except OSError as e:
        return isinstance(e, PermissionError)
    return False


def group(pid: int | str = "self") -> str:
    """The group (cgroup v2) process `pid` is in, this process's own by default; "" where it cannot be read."""
    try:
        with open(f"{PROC}/{pid}/cgroup") as f:
            return next((x[3:].strip() for x in f if x.startswith("0::")), "")
    except OSError:
        return ""


def roomed(own: str) -> bool:
    """Whether group `own` is a room's own: there alone `stop` has the user's systemd send what a start's wall refuses."""
    return own.rpartition("/")[2].startswith(ROOM)


def born(pid: int) -> str:
    """When process `pid` started, as the kernel counts it: under one number another start is another process. "" for none and for one that has ended."""
    try:
        with open(f"{PROC}/{pid}/stat") as f:
            x = f.read().rpartition(")")[2].split()
        return "" if x[0] in "ZX" else x[19]
    except (OSError, IndexError):
        return ""


def send(pid: int, sig: str) -> str:
    """`sig` to process `pid` only where it is in the caller's own group, sent from here or, where this start's wall refuses it in a
    room's group, by the user's systemd in a unit of a moment. "sent", "gone", "other" (not in this group: nothing sent) or "failed"."""
    import signal
    own, its = group(), group(pid)
    if not its:
        return "gone"
    if not own or its != own:
        return "other"
    try:
        os.kill(pid, getattr(signal, f"SIG{sig}"))
        return "sent"
    except ProcessLookupError:
        return "gone"
    except PermissionError:
        if not roomed(own):
            return "failed"
    try:
        p = subprocess.run(["systemd-run", "--user", "--wait", "--collect", "--quiet", "kill", f"-{sig}", str(pid)],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return "failed"
    return "sent" if p.returncode == 0 else "failed"


def stop(pids: Sequence[int], sig: str = "TERM") -> list[str]:
    """`yerk stop`: `sig` to each of `pids` (send), then a look at them for LOOK seconds at most, all at once. For each what send said, "sent"
    told apart by what is seen: "stopped", it is gone, or "asked", it still runs."""
    was = [born(pid) for pid in pids]
    said, end = [send(pid, sig) if at else "gone" for pid, at in zip(pids, was)], time.monotonic() + LOOK

    def left() -> list[bool]:
        return [how == "sent" and born(pid) == at for pid, at, how in zip(pids, was, said)]
    while any(left()) and time.monotonic() < end:
        time.sleep(0.05)
    return ["asked" if on else "stopped" if how == "sent" else how for on, how in zip(left(), said)]
