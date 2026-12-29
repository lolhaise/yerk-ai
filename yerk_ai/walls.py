"""The rooms' walls, in one module of their own: what a trusted room's shell is walled from and its sandbox (wall, walled),
the folders around a room's own (around), the owner's Python libraries re-opened to it (site_packages), and a room with
people's form browser folder made before anything of the room's starts (room_browser). The daemon (Yerkd.wall, Yerkd.walled,
Yerkd.spec_for) and the workers (Workers.start, walled_shell) call these; nothing here reads the daemon's state but what it
is given. Moved whole out of daemon.py and workers.py (BUILD 46 C5e): what they say is unchanged."""
from __future__ import annotations

import contextlib
import logging
import os
import re
import shutil
import stat
from pathlib import Path
from typing import Any, Iterable

from . import context, nolink, science, words

log = logging.getLogger("yerk.workers")     # the browser setup's lines, as they were said from workers.py


# A shell room's sandbox when rooms.toml gives it no [rooms.NAME.sandbox] table: unsandboxed, a Read deny stops `cat` and
# the Read tool, but a script, grep or redirect read every secret (Claude Code 2.1.304, PR 66's cold read, 2026-10-21)
SANDBOX = {"enabled": True, "autoAllowBashIfSandboxed": True}
# A trusted room's (shell = "trusted"): no command retried outside it, no start without it (Claude Code would run unsandboxed)
WALL = {**SANDBOX, "allowUnsandboxedCommands": False, "failIfUnavailable": True}
# A room with people's shell is denied each of the worker units' DOORS, there or not, and this, the second folder PrivateTmp gives
# a unit of its own (wall). Left open: /var/lib (TeX keeps its formats there: pdflatex stops) and /var/cache (the fonts' cache: about
# half a second more for each command that uses a font). And /tmp, where every session's shell output (the owner rooms' among it), the daemon's work folders and
# other units' private folders stand, once the wall is given the room's own temp folder (room_tmp, its TMPDIR) inside its own
# folders: Claude Code keeps the room's temp root and its network bridge's socket there, which the shell sees read only
# (bridge_seen), so nothing of the room's is in /tmp. Claude Code binds its default write path /tmp/claude back, writable, inside
# a denied /tmp whenever something stands there, and never a path named in sandbox.credentials with mode deny: so what the wall
# denies of /tmp is named there too, and /tmp/claude by name (a folder made there later is in no list of entries).
VAR_TMP = Path("/var/tmp")
TMP = Path("/tmp")
# A room with people's temp folder (room_tmp) holds its Claude Code's network bridge sockets, and Linux binds a socket path of
# at most 108 bytes (sun_path, no NUL needed). Claude Code 2.1.321 makes one in every session, `claude-http-`, 16 hex and `.sock`
# (34 bytes past the folder with its slash), and `claude-socks-` (35) only when the settings name a SOCKS proxy port other than the
# HTTP one, which no Yerk setting does: measured, a folder of 74 bytes runs with the one and 75 fails; held to 73 for the second.
# Not 103: that is the cap of its messaging socket, cc-socks/<pid>.sock, made under XDG_RUNTIME_DIR, which yerkd's unit sets.
SOCKET_MAX = 108
TMP_MAX = SOCKET_MAX - len("/claude-socks-0123456789abcdef.sock")


def around(root: Path, own: list[Path]) -> list[Path]:
    """`root` whole when it holds none of `own`, else each of its entries the same way (a link by its target); nothing
    that is one of `own`, inside one or holding one (Claude Code's sandbox would deny the room its own work folder)."""
    if any(root.is_relative_to(o) for o in own):
        return []
    if not any(o.is_relative_to(root) for o in own):
        return [root]
    try:
        kids = sorted(root.iterdir())
    except OSError:
        return []
    out: list[Path] = []
    for c in kids:
        if c.is_symlink():                             # a link alone is resolved: a home or /var/tmp holds hundreds of entries that are none
            t = c.resolve()
            out += [] if any(o.is_relative_to(t) or t.is_relative_to(o) for o in own) else [t]
        else:
            out += around(c, own)
    return out


def site_packages() -> list[Path]:
    """The owner's Python user site-packages (the libraries installed with pip --user, python-docx among them): a
    trusted room's shell reads them, re-opened (allowRead) inside its wall, which denies it the rest of the home (Yerkd.walled)."""
    home = Path.home()
    return sorted({p.resolve() for g in (".local/lib/python3*/site-packages", "Library/Python/3*/lib/python/site-packages")
                   for p in home.glob(g) if p.is_dir()})


def walled(name: str, room_confs: dict[str, dict[str, Any]], private: Path, state: Path, roots: Iterable[Path],
           read_dirs: dict[str, list[Path]], accounts: Iterable[Any], build: bool = True, scratch: Path | None = None) -> list[Path]:
    """What a trusted room's shell never reads or writes, at each process start: the owner's home around the room's own folders (so what no list names
    is walled too), every entry of the private and state folders but the room's own, the workers' disk (`scratch`), every memory root and every other
    room's layer, `read` folders and transcripts. One of those inside the room's own folders stops the start; `build` False asks that alone."""
    home, own = Path.home().resolve(), owned(name, room_confs, private, state)
    inbox = (state / "rooms" / name / "work" / "inbox").resolve()     # its own uploads, a memory root of its own
    mine = None if nolink.linked(state / "rooms" / name, "work", "inbox") else inbox     # through a link: none (nolink)
    theirs = [*(r for r in roots if r != mine), *(context.layer_dir(private, c) for m, c in room_confs.items() if m != name),
              *(p for m, ps in read_dirs.items() if m != name for p in ps)]
    from . import workers                              # late: workers imports this module
    known = [private.resolve(), state.resolve(), *theirs, *((state / "rooms" / m).resolve() for m in room_confs if m != name),
             *(a.config_dir.expanduser().resolve() / "projects" for a in accounts), *([workers.mount(scratch) or scratch] if scratch else [])]
    if (inside := next((p for p in known if any(p.is_relative_to(o) for o in own)), None)) is not None:
        raise SystemExit(f'room {name}: shell = "trusted" cannot wall {inside}: it is inside the room\'s own folders')
    if not build:  # a listing of a home with hundreds of folders takes seconds (Yerkd.room_checks)
        return []
    tops = sorted({(home / p.relative_to(home).parts[0]).resolve() for p in theirs if p.is_relative_to(home) and p != home})
    every = dict.fromkeys(q for root in (*known, *tops, home) for q in around(root, own))
    return [p for p in every if not any(a in every for a in p.parents)]     # each once, none that one of the others holds


def secrets_at(private: Path, state: Path, conf: dict[str, Any], names: Iterable[str], accounts: Iterable[Any]) -> tuple[list[Path], list[Path]]:
    """(folders, files) that hold the install's secrets, which no room reads or sends and no rehearsal opens: both secrets folders; the
    token files of each room of `names`, each account's token file and the secret files yerkd.toml (`conf`) names, wherever they are."""
    files = [state / "rooms" / n / f for n in names for f in ("hook-header", "mcp.json")]
    files += [a.token_file for a in accounts if a.token_file] + [private / v for t in conf.values() if isinstance(t, dict)
                                                                 for k, v in t.items() if k.endswith(("_file", "_key")) and isinstance(v, str)]
    return [(d / "secrets").resolve() for d in (private, state)], [f.expanduser().resolve() for f in files]


def owned(name: str, room_confs: dict[str, dict[str, Any]], private: Path, state: Path) -> list[Path]:
    """A room's own folders, which its wall never denies its shell (walled, wall): its layer and its folder in the state folder."""
    return [context.layer_dir(private, room_confs[name]), (state / "rooms" / name).resolve()]


def wall(name: str, room_confs: dict[str, dict[str, Any]], state: Path, shut: list[Path], people: bool, kept: list[Path],
         tmp: Path | None = None) -> dict[str, Any]:
    """A trusted room's sandbox: the daemon's (WALL), its rooms.toml table adding denies and the network allowlist only. The walled folders are denied
    the shell for reads and writes, the room's outbox for writes; a room with people's shell is denied every door a worker's unit shuts (workers.DOORS,
    one list for both) and /tmp too, once it has a temp folder of its own (`tmp`); what it needs again is re-opened read only (allowRead)."""
    from . import workers                              # late: workers imports this module
    own = dict(room_confs[name].get("sandbox") or {})
    fs = {k: [str(x) for x in v] for k, v in dict(own.get("filesystem") or {}).items()}
    walled = [str(p) for p in shut]
    outbox = str((state / "rooms" / name / "outbox").resolve())
    browser = (state / "rooms" / name / "work").resolve() / "browser"     # its form browser's folder, spelled once: the write path and the denies in it
    mine = people and tmp is not None and any(tmp.is_relative_to(o) for o in kept)    # its bridge's folder, its own: never under the deny
    shared = around(TMP.resolve(), kept) if mine else []
    doors = [*(q for p in [*(d for d, _ in workers.DOORS), VAR_TMP] for q in around(p.resolve(), kept)), *shared] if people else []   # owner rooms: none
    fs["denyRead"] = list(dict.fromkeys([*fs.get("denyRead", []), *walled, *map(str, doors)]))
    # the web plug-in's form browser runs on that profile by its path, outside the wall: a link the shell put there would turn it onto another
    # folder
    fs["denyWrite"] = list(dict.fromkeys([*fs.get("denyWrite", []), *walled, outbox, *(str(browser / p) for p in ("profile", "KEEP") if people)]))
    if people:      # a mount of its own, so no shell of the room renames it: set, never merged with the table's
        fs["allowWrite"] = [str(browser)]
    fs["allowRead"] = [str(p) for p in [*site_packages(), *science.reads(state), *workers.resolver(doors=doors)]]   # the rooms' data-science Python too, DNS
    # credential denies: Claude Code re-opens nothing under one, never /tmp/claude, its own temp root
    never = [q for q in dict.fromkeys([*shared, TMP.resolve() / "claude"]) if not any(q.is_relative_to(o) or o.is_relative_to(q) for o in kept)] if mine else []
    hidden = {"credentials": {"files": [{"path": str(q), "mode": "deny"} for q in never]}} if never else {}   # never bound back, /tmp/claude by name
    return {**own, **WALL, **hidden, "autoAllowBashIfSandboxed": own.get("autoAllowBashIfSandboxed", True), "filesystem": fs}


def bridge_seen(sandbox: dict[str, Any], tmp: str) -> dict[str, Any]:
    """A room's shell sandbox with its temp folder `tmp` (room_tmp) re-opened read only. Under blockReadsOutsideWorkingDirectories
    Claude Code hides the home from the shell and binds back its own temp root, but not the network bridge's socket beside it, so
    a shell handed TMPDIR there reaches no host its allowlist allows. A new table: the room's conf never changes."""
    fs = dict(sandbox.get("filesystem") or {})
    return {**sandbox, "filesystem": {**fs, "allowRead": [*(p for p in fs.get("allowRead", []) if p != tmp), tmp]}}


def room_browser(work: Path) -> str:
    """A room with people's form browser's folder `browser` in its work folder, that folder's `profile` and the nightly sweep's KEEP,
    made before any process of the room's or of a worker of its starts, so the wall's denies land on folders that are there. "" when
    `browser` is a real folder after, else what is there: a plain file at either name is left as it is and said, never raised."""
    with nolink.Folder(work.parent, work.name) as w:  # each made through its folder held open: a link there is removed first, never followed
        if not stat.S_ISDIR(made(w, "browser")):
            log.warning("workers: %s is not a folder; left as it is", work / "browser")
            return words.BROWSER_NOT_FOLDER
    with nolink.Folder(work.parent, work.name, "browser", make=False) as b:
        if not stat.S_ISDIR(made(b, "profile")):        # a plain file at the profile's name stays: the plug-in refuses it in words
            log.warning("workers: %s is not a folder; left as it is", b.real / "profile")
        try:
            keep = os.stat("KEEP", dir_fd=b.fd, follow_symlinks=False).st_mode
        except FileNotFoundError:
            keep = 0
        if not keep or stat.S_ISLNK(keep):            # the nightly sweep's mark (retention.KEEP): a link at it replaced
            b.write("KEEP", "this room's own browser profile: its sign-ins\n")
    return ""


def room_tmp(room: Path) -> bool:
    """A room with people's temp folder, `tmp` in its own folder `room` (which no shell of the room writes), made before its wall
    and its settings: a link at the name taken out, never followed. Whether a real folder stands there after: Claude Code makes
    its temp root and its network bridge's sockets in it from outside the sandbox, so never through a link, and never in work/."""
    with nolink.Folder(room.parent, room.name) as r:
        return stat.S_ISDIR(made(r, "tmp"))


def tmp_name_max(state: Path) -> int:
    """The longest room name whose <state>/rooms/<name>/tmp stays within TMP_MAX bytes, counted from the state folder's resolved
    path (the one Claude Code binds): 62 less its bytes, so zero for a state folder of 62 bytes and below zero past it. No side
    effect: the length line of a room's start and Yerkd.new_room read it."""
    return TMP_MAX - len(os.fsencode(state.resolve())) - len("/rooms//tmp")


COPY_SETTINGS = re.compile(r"settings-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.json")   # a copy's own (a uuid4)


def tmp_emptied(state: Path, name: str = "") -> None:
    """Every `tmp` under <state>/rooms emptied, and each room's compaction copies' settings files, left for good by a daemon killed while one
    ran: by daemon.main alone, right after claim, when no room's process is alive (each is a child in yerkd's own unit). `name`: that room's
    alone, before its first process. Never at a process start, since a compaction copy runs beside the live process."""
    try:
        names = sorted(e.name for e in os.scandir(state / "rooms") if e.is_dir(follow_symlinks=False) and name in ("", e.name))
    except OSError:
        return
    for n in names:
        try:
            with nolink.Folder(state / "rooms", n, make=False) as r:
                with os.scandir(r.fd) as entries:              # the room's folder, held open: a link of that name is unlinked, never followed
                    copies = [e.name for e in entries if COPY_SETTINGS.fullmatch(e.name)]
                for e in copies:
                    with contextlib.suppress(OSError):            # gone meanwhile, or no file: its temp folder is emptied all the same
                        os.unlink(e, dir_fd=r.fd)
                if stat.S_ISLNK(os.stat("tmp", dir_fd=r.fd, follow_symlinks=False).st_mode):
                    os.unlink("tmp", dir_fd=r.fd)
                    continue
            with nolink.Folder(state / "rooms", n, "tmp", make=False) as t:  # removed through the folder held open, no link followed
                for e in os.listdir(t.fd):
                    if stat.S_ISDIR(os.stat(e, dir_fd=t.fd, follow_symlinks=False).st_mode):
                        shutil.rmtree(e, dir_fd=t.fd)
                    else:
                        os.unlink(e, dir_fd=t.fd)
        except FileNotFoundError:
            continue
        except OSError as e:
            log.warning("rooms: %s's temp folder was not emptied: %s", n, e)


def made(at: nolink.Folder, name: str) -> int:
    """`name` in the folder held: a link there taken out, never followed; made 0700 when missing; the mode of what is there."""
    with contextlib.suppress(FileNotFoundError):
        if stat.S_ISLNK(os.stat(name, dir_fd=at.fd, follow_symlinks=False).st_mode):
            os.unlink(name, dir_fd=at.fd)
    with contextlib.suppress(FileExistsError):
        os.mkdir(name, 0o700, dir_fd=at.fd)
    return os.stat(name, dir_fd=at.fd, follow_symlinks=False).st_mode
