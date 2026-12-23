"""A memory group (cgroup v2) for each room's processes, apart from yerkd's own, so a room whose shell takes more memory than a
room is given slows itself or loses a process of its own, and nobody else.

Two rules of the kernel make the shape. memory.high slows a process by its own group's line and by the line of every group above
it, so the lines sit on the rooms' groups, with none on the unit. And a group holds processes or hands its controllers to the
groups under it, never both, so yerkd cannot sit in the unit's own: units/yerkd.service hands that group over (Delegate=memory)
and starts yerkd in one under it, DAEMON (DelegateSubgroup=, systemd 254). Beside it Groups makes room-<name> as a room's Claude
Code starts and takes it away once no process of the room is left in it. On 2026-12-22 yerkd and its rooms still shared one group
under one MemoryHigh: one room's browser tests took it there, the kernel slowed all of it, yerkd's event loop too, and with no
beat for 30 s systemd stopped yerkd and cut every turn that ran.

A yerkd with no such group over it (started by hand, an older systemd, a container) starts its rooms as it did, in its own group,
and `yerk doctor` says so (handed)."""
from __future__ import annotations

import contextlib
import errno
import logging
import os
import re
import shutil
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger("yerk.cgroups")
ROOT, OWN = Path("/sys/fs/cgroup"), Path("/proc/self/cgroup")     # cgroup v2's tree; the group this process is in
DAEMON, ROOM = "daemon", "room-"         # yerkd's own group (units/yerkd.service's DelegateSubgroup); a room's is ROOM and its name
SIZE, SUFFIXES = re.compile(r"(0|[1-9][0-9]*)([KMGT]?)"), ("", "K", "M", "G", "T")     # a size as systemd reads one, base 1024
# [rooms] in yerkd.toml: each key's file in a room's group, and its default. A room open and idle holds about 0.5 GB with its
# add-ons, so only a heavy run meets one
LIMITS = {"memory_high": ("memory.high", "3G"), "memory_max": ("memory.max", "4G"), "swap_max": ("memory.swap.max", "1G")}
# what a room's Claude Code is started through: this shell writes its own pid into the group, then becomes Claude Code under that
# pid, so nothing the room starts was ever outside. Popen's preexec_fn would run Python between the fork and the exec, where a lock
# another of yerkd's threads held stays held for good. A write refused never costs the turn: said on stderr, and it runs in yerkd's
JOIN = '{ echo $$ >"$0"; } 2>/dev/null || echo "yerk: not in the memory group of its room, in that of yerkd" >&2; exec "$@"'


def size_of(value: Any) -> int | None:
    """A size in bytes: a whole number, or one with K, M, G or T after it (any case, base 1024); None for anything else."""
    text = str(value).strip().upper() if isinstance(value, (int, str)) and not isinstance(value, bool) else ""
    n = int(m[1]) * 1024 ** SUFFIXES.index(m[2]) if (m := SIZE.fullmatch(text)) else None
    return n if n is not None and n < 2 ** 63 else None


def limits(conf: dict[str, Any]) -> dict[str, int]:
    """[rooms]'s three sizes, in bytes, by the kernel's file each is written to. One that is no size is said in the log and the
    default used; swap_max alone may be 0, no swap at all: a 0 in either other would stop every room at its start."""
    out: dict[str, int] = {}
    for key, (name, usual) in LIMITS.items():
        if (n := size_of(value := conf.get(key, usual))) is None or n == 0 and key != "swap_max":
            log.warning("rooms: %s %r is not a size; a room gets %s", key, value, usual)
            n = size_of(usual)
        out[name] = int(n or 0)
    return out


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


def into(group: Path, argv: list[str], path: str | None) -> list[str]:
    """`argv` started in `group` (JOIN). Its program is looked for first, on the PATH it will have (`path`): a missing one is the
    start's own error, as Popen gives it, never a process that starts and ends with code 127."""
    if shutil.which(argv[0], path=path) is None:
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), argv[0])
    return ["/bin/sh", "-c", JOIN, str(group / "cgroup.procs"), *argv]


class Groups:
    """The rooms' groups of one yerkd, readied as it starts: `unit`, the group they are made in, None where it was handed none.
    Every step is under one lock, so a room's last process leaving never takes the group from under its next one, made and about
    to join. A room has one group however many processes it has (its live one, a copy compacting), so its lines hold them all."""

    def __init__(self, conf: dict[str, Any]):
        self.limits, self.unit = limits(conf), unit_group(OWN)
        self.lock = threading.Lock()
        self.inside: dict[str, set[object]] = {}   # room -> its processes from right before their start until they ended (leave)
        self.told: dict[str, int] = {}             # room -> how many of the kills its group counts were told already (killed)
        self.owed: dict[str, int] = {}             # room -> the kills of a group that is gone, not told yet
        if self.unit is not None:
            try:
                (self.unit / "cgroup.subtree_control").write_text("+memory")     # the groups under it get memory lines of their own
            except OSError as e:
                log.warning("rooms: no memory groups of their own, the unit's could not be readied: %s", e)
                self.unit = None

    def enter(self, room: str, who: object) -> Path | None:
        """The room's group, its three lines written as it is made, for `who`, a process of the room's about to start; None where
        there is none to make it in or the kernel refuses it: that process starts as it did, in yerkd's own group. One that stands is
        taken as it is: writing a line below what a group holds makes the writer take that memory back first, here with every other
        room waiting on the lock."""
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

    def killed(self, room: str) -> int:
        """How many of the room's processes the kernel killed for memory since this was last asked: each is told once."""
        with self.lock:
            now, before = self._kills(room), self.told.get(room, 0)
            self.told[room] = now
            return self.owed.pop(room, 0) + max(now - before, 0)

    def _away(self, room: str) -> None:
        """Under the lock: the room's group removed when no process of it starts or runs, its kills not told yet kept (owed). The
        kernel refuses while any process is left in it, so nothing of the room's is ever ended here."""
        if self.unit is None or self.inside.get(room):
            return
        n = self._kills(room)
        with contextlib.suppress(OSError):
            (self.unit / f"{ROOM}{room}").rmdir()
            self.owed[room] = self.owed.get(room, 0) + max(n - self.told.pop(room, 0), 0)

    def _kills(self, room: str) -> int:
        """The processes of the room's group the kernel killed for memory since it was made, by any line over them (oom_kill in its
        memory.events); 0 with no group."""
        with contextlib.suppress(OSError, ValueError, IndexError):
            if self.unit is not None:
                said = (self.unit / f"{ROOM}{room}" / "memory.events").read_text().split()       # "low 0 high 0 ... oom_kill 1 ..."
                return int(said[said.index("oom_kill") + 1])
        return 0
