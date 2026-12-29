"""A unit signals only its own: a worker, a job's script and a room's Claude Code are each started behind WALL, and from then on no
process of theirs can signal one they did not start, whatever sends it (the shell's kill, pkill, killall, a program's own call) and
wherever the number came from (typed, a variable, another command's answer): the kernel answers "Operation not permitted".

- The wall is the kernel's own (Landlock's signal scope, Linux 6.12): the process that asks for it and all it ever starts may signal
  each other and nobody else, for good; a signal to them from outside (yerkd's stop, systemd's) arrives as before. No path, socket or
  network rule is in it. The kernel takes it only from a process that gains no rights by a setuid program after, so sudo is refused.
- It also keeps them from tracing a process outside, or reading its environment and open files; a process list still names them all.
- A room's wall is its Claude Code's, each start a new one: what its shell left running under an earlier start is outside it.
- A signal that only asks whether a process is there is refused the same way: `runs` reads that answer as "it is there".
- A kernel without it starts the command with no wall, and `walled` says so (`yerk doctor`)."""
from __future__ import annotations

import os
import subprocess
import sys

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
    """A process runs under `pid`: asked with signal 0, where a refusal is a yes (another user's process, or one outside this one's wall)."""
    try:
        os.kill(pid, 0) if pid > 0 else None
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return pid > 0
