"""A group (cgroup v2) for each room's processes, apart from yerkd's own, so a room whose shell takes more memory than a room is given loses one of its
own commands, one that starts too many processes is refused the next, and nobody else loses anything.

- memory.high slows a process by its own group's line and by the line of every group above it, so the lines sit on the rooms' groups, none on the
  unit: with one for all, one room's commands reached it, the kernel slowed yerkd too, and systemd stopped a yerkd that missed its beat.
- A group holds processes or hands its controllers to the groups under it, never both, so units/yerkd.service hands its own over (Delegate=memory pids)
  and starts yerkd in one under it, DAEMON (DelegateSubgroup=, systemd 254). Groups makes room-<name> beside it and takes it away once empty.
- Whom a kill takes is the kernel's choice: the most memory, oom_score_adj counted in as thousandths of what the full group may hold. So three
  steps, 100 apart: yerkd at 100 (OOMScoreAdjust= in its unit), a room's Claude Code and its add-ons at 200 (JOIN), each shell command at 300
  (COMMAND). A Claude Code larger than every command by more than a step goes first all the same.
A yerkd with no such group over it (by hand, an older systemd, a container) starts its rooms in its own, and `yerk doctor` says so (handed)."""
from __future__ import annotations

import contextlib
import errno
import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("yerk.cgroups")
ROOT, OWN = Path("/sys/fs/cgroup"), Path("/proc/self/cgroup")     # cgroup v2's tree; the group this process is in
DAEMON, ROOM = "daemon", "room-"         # yerkd's own group (units/yerkd.service's DelegateSubgroup); a room's is ROOM and its name
SIZE, SUFFIXES = re.compile(r"(0|[1-9][0-9]*)([KMGT]?)"), ("", "K", "M", "G", "T")     # a size as systemd reads one, base 1024
# [rooms] in yerkd.toml: each key's file in a room's group, and its default, None for no line at all. tasks_max counts threads too: the rooms of a busy
# install hold some 300 processes together, a browser's tests a thousand threads, and a command that starts itself comes to it in under a second where
# its copies are small (runaway.py). A room open and idle holds
# about 0.5 GB with its add-ons, so only a heavy run meets one. No memory.high by default: past it a room is held at a crawl (11 MB in
# 17 s, measured), its tests fail on their own clocks, a gate's call runs out of time, and nothing tells it why; past memory.max it
# loses a command at once and is told (daemon.killed_told)
LIMITS: dict[str, tuple[str, str | None]] = {"memory_high": ("memory.high", None), "memory_max": ("memory.max", "4G"),
                                             "swap_max": ("memory.swap.max", "1G"), "tasks_max": ("pids.max", "1500")}
# what Claude Code runs ahead of each shell command of the room, in that command's own shell, sandboxed or not (CLAUDE_ENV_FILE; a hook
# and an add-on never): it raises that shell, and so all the command starts, to 300. One line, since each line of it moves the line
# numbers in the room's shell errors by one, and with no comment after it, since the command may follow on the same line
COMMAND = Path(__file__).with_name("command.sh")
# what a room's Claude Code is started through: this shell writes its own pid into the group, then becomes Claude Code under that
# pid, so nothing the room starts was ever outside. Popen's preexec_fn would run Python between the fork and the exec, where a lock
# another of yerkd's threads held stays held for good. A write refused never costs the turn: said on stderr, and it runs in yerkd's.
# On the way it raises itself to 200, over yerkd's 100 and under a command's 300; that refused is said nowhere
JOIN = ('{ echo $$ >"$0"; } 2>/dev/null || echo "yerk: not in the memory group of its room, in that of yerkd" >&2; '
        '{ read -r _yerk </proc/self/oom_score_adj && [ "$_yerk" -lt 200 ] && echo 200 >/proc/self/oom_score_adj; } 2>/dev/null; exec "$@"')


def size_of(value: Any) -> int | None:
    """A size in bytes: a whole number, or one with K, M, G or T after it (any case, base 1024); None for anything else."""
    text = str(value).strip().upper() if isinstance(value, (int, str)) and not isinstance(value, bool) else ""
    n = int(m[1]) * 1024 ** SUFFIXES.index(m[2]) if (m := SIZE.fullmatch(text)) else None
    return n if n is not None and n < 2 ** 63 else None


def limits(conf: dict[str, Any]) -> dict[str, int]:
    """[rooms]'s sizes, in bytes, and its count of processes, by the kernel's file each is written to; memory_high's is there only where an install sets
    it. One that is none is said in the log and the default used; swap_max alone may be 0, no swap at all: a 0 in any other would stop every room
    at its start."""
    out: dict[str, int] = {}
    for key, (name, usual) in LIMITS.items():
        if (value := conf.get(key, usual)) is None:
            continue
        if (n := size_of(value)) is None or n == 0 and key != "swap_max":
            log.warning("rooms: %s %r is not a %s; a room gets %s", key, value, "count" if key == "tasks_max" else "size", usual or "none")
            n = size_of(usual)
        if n is not None:
            out[name] = n
    return out


def count(file: Path | str, key: str) -> int:
    """`key`'s number in one of a group's events files ("low 0 high 0 ... oom_kill 1 ..."); 0 where the file or the key is not there."""
    with contextlib.suppress(OSError, ValueError, IndexError), open(file) as f:
        return int((said := f.read().split())[said.index(key) + 1])
    return 0


def unit_group(own: Path) -> Path | None:
    """The group a yerkd may make its rooms' groups in, read off its own (`own`, its /proc/<pid>/cgroup): the unit's, right above
    DAEMON. None for any other start."""
    with contextlib.suppress(OSError, StopIteration):
        here = ROOT / next(x[3:] for x in own.read_text().splitlines() if x.startswith("0::")).lstrip("/")
        if here.name == DAEMON and here.parent.suffix == ".service":
            return here.parent
    return None


def handed(own: Path) -> bool:
    """Whether the yerkd whose /proc/<pid>/cgroup is `own` gives its rooms groups of their own: `yerk doctor`'s look from outside."""
    with contextlib.suppress(OSError):
        return (unit := unit_group(own)) is not None and "memory" in (unit / "cgroup.subtree_control").read_text().split()
    return False


def into(group: Path, argv: list[str], env: dict[str, str]) -> tuple[list[str], dict[str, str]]:
    """`argv` and `env` of a Claude Code as it is started in `group` (JOIN), each of its shell commands to run COMMAND first. Its
    program is looked for before that, on the PATH it will have (`env`'s): a missing one is the start's own error, as Popen gives it,
    never a process that starts and ends with code 127."""
    if shutil.which(argv[0], path=env.get("PATH")) is None:
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), argv[0])
    return ["/bin/sh", "-c", JOIN, str(group / "cgroup.procs"), *argv], {**env, "CLAUDE_ENV_FILE": str(COMMAND)}


class Groups:
    """The rooms' groups of one yerkd, readied as it starts: `unit`, the group they are made in, None where it was handed none.
    Every step is under one lock, so a room's last process leaving never takes the group from under its next one, made and about
    to join. A room has one group however many processes it has (its live one, a copy compacting), so its lines hold them all."""

    def __init__(self, conf: dict[str, Any]):
        self.limits, self.unit = limits(conf), unit_group(OWN)
        self.lock = threading.Lock()
        self.inside: dict[str, set[object]] = {}   # room -> its processes from right before their start until they ended (leave)
        self.told: dict[str, tuple[int, ...]] = {}      # room -> the counts of its group (_counts) as they were last asked (killed)
        self.owed: dict[str, tuple[int, ...]] = {}      # room -> what a group that is gone had counted since, not told yet
        if self.unit is not None:
            try:
                (self.unit / "cgroup.subtree_control").write_text("+memory")     # the groups under it get memory lines of their own
            except OSError as e:
                log.warning("rooms: no memory groups of their own, the unit's could not be readied: %s", e)
                self.unit = None
            else:
                try:                                       # a write of its own: refused, each room keeps its memory lines
                    (self.unit / "cgroup.subtree_control").write_text("+pids")
                except OSError as e:
                    log.warning("rooms: no cap on how many processes one may have, the unit's group could not be readied for it: %s", e)
                    del self.limits["pids.max"]

    def enter(self, room: str, who: object) -> Path | None:
        """The room's group, its lines written as it is made, for `who`, a process of the room's about to start; None where there is none to
        make it in or the kernel refuses it: that process starts in yerkd's own group. One that stands is taken as it is: writing a line below
        what a group holds makes the writer take that memory back first, with every other room waiting on the lock."""
        if self.unit is None:
            return None
        at = self.unit / f"{ROOM}{room}"
        with self.lock:
            try:
                if not at.is_dir():
                    at.mkdir()
                    for name, n in self.limits.items():
                        (at / name).write_text(str(n))
            except OSError as e:
                log.warning("room %s: no memory group of its own, it starts in yerkd's: %s", room, e)
                with contextlib.suppress(OSError):          # never left half made, without its lines, for the room's next process
                    at.rmdir()
                return None
            self.inside.setdefault(room, set()).add(who)
        return at

    def leave(self, room: str, who: object) -> None:
        """`who` has ended, or never started: the room's group goes with its last process. Asked again for the same one, it only
        tries the group again."""
        with self.lock:
            self.inside.get(room, set()).discard(who)
            self._away(room)

    def sweep(self) -> None:
        """Yerkd's minute (Yerkd.reap): each group whose room has no process up is tried again, since one that outlived its Claude
        Code (an add-on still ending, a server the room's shell left running) had kept it."""
        for at in sorted(self.unit.glob(f"{ROOM}*")) if self.unit is not None else []:
            with self.lock:
                self._away(at.name.removeprefix(ROOM))

    def killed(self, room: str) -> tuple[int, bool, int]:
        """Since this was last asked, each told once: how many of the room's processes the kernel killed for memory, whether its own line was met (with
        `oom` as it was they fell to a line over it, the unit's over all rooms), and how many starts its cap refused."""
        with self.lock:
            kills, ooms, refused = self._since(room, now := self._counts(room))
            self.told[room] = now
            self.owed.pop(room, None)
            return kills, ooms > 0, refused

    def together(self) -> int | None:
        """What all rooms and yerkd may hold together, in bytes: the unit's own memory.max (its MemoryMax); None where it has none."""
        with contextlib.suppress(OSError, ValueError):
            return int((self.unit / "memory.max").read_text()) if self.unit is not None else None
        return None

    def end(self, room: str, wait: float = 5.0) -> bool:
        """Every process still in the room's group ended now, and the group gone with them: what its shell left running would write
        on in a folder whose person is erased (Yerkd.ended, its Claude Code over already). True once none is left there; with no group
        of its own there is nothing to ask."""
        at = self.unit / f"{ROOM}{room}" if self.unit is not None else None
        if at is None or not at.is_dir():
            return True
        with contextlib.suppress(OSError):
            (at / "cgroup.kill").write_text("1")
        end = time.monotonic() + wait
        with contextlib.suppress(FileNotFoundError):              # gone with its last process (leave, sweep)
            while (at / "cgroup.procs").read_text().split():
                if time.monotonic() > end:
                    return False
                time.sleep(0.02)
        self.leave(room, None)
        return True

    def _away(self, room: str) -> None:
        """Under the lock: the room's group removed when no process of it starts or runs, its kills not told yet kept (owed). The
        kernel refuses while any process is left in it, so nothing of the room's is ever ended here."""
        if self.unit is None or self.inside.get(room):
            return
        since = self._since(room, self._counts(room))
        with contextlib.suppress(OSError):
            (self.unit / f"{ROOM}{room}").rmdir()
            self.owed[room] = since
            self.told.pop(room, None)

    def _since(self, room: str, now: tuple[int, ...]) -> tuple[int, ...]:
        """What the room's counts `now` hold since they were last asked, those of a group that is gone with them."""
        told, owed = self.told.get(room, (0, 0, 0)), self.owed.get(room, (0, 0, 0))
        return tuple(o + max(n - t, 0) for o, n, t in zip(owed, now, told))

    def _counts(self, room: str) -> tuple[int, ...]:
        """Of the room's events files since its group was made: the processes of it the kernel killed for memory, by any line over them; how often its
        own line was met with no way out (seen 2026-12-23: a kill by the unit's line leaves `oom` as it was); the starts its cap refused. Zeros with no group."""
        if self.unit is None:
            return 0, 0, 0
        at = f"{self.unit}/{ROOM}{room}"
        return count(f"{at}/memory.events", "oom_kill"), count(f"{at}/memory.events", "oom"), count(f"{at}/pids.events", "max")
