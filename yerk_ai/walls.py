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
        t = c.resolve()
        if not c.is_symlink():
            out += around(c, own)
        elif not any(o.is_relative_to(t) or t.is_relative_to(o) for o in own):
            out.append(t)
    return out


def site_packages() -> list[Path]:
    """The owner's Python user site-packages (the libraries installed with pip --user, python-docx among them): a
    trusted room's shell reads them, re-opened (allowRead) inside its wall, which denies it the rest of the home (Yerkd.walled)."""
    home = Path.home()
    return sorted({p.resolve() for g in (".local/lib/python3*/site-packages", "Library/Python/3*/lib/python/site-packages")
                   for p in home.glob(g) if p.is_dir()})


def walled(name: str, room_confs: dict[str, dict[str, Any]], private: Path, state: Path, roots: Iterable[Path],
           read_dirs: dict[str, list[Path]], accounts: Iterable[Any], build: bool = True, scratch: Path | None = None) -> list[Path]:
    """What a trusted room's shell never reads or writes, at each process start: the owner's home around the room's own
    folders (each entry of it that holds none of them whole, so a key, a token, a backup or a history file no list names
    is walled too), and wherever they are, every entry of the private and state folders but the room's own (the other
    layers, the memory folder, rooms.toml, imports and backups; every other room's folder, the ledger, the logs, the
    index), the whole disk workers stand on (`scratch`, [workers] scratch: that folder alone while nothing is mounted there),
    every memory root, every other room's layer and `read` folders, projects/ under every account's config
    folder (each room's transcripts), and each folder of the home that holds a memory root, a layer or a `read` folder
    (a link, by its target). One of those inside the room's own folders stops the start with one line; with `build` False that
    alone is asked and nothing listed, a listing of a home with hundreds of folders taking seconds (Yerkd.room_checks)."""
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
    if not build:
        return []
    tops = sorted({(home / p.relative_to(home).parts[0]).resolve() for p in theirs if p.is_relative_to(home) and p != home})
    out: list[Path] = []
    for p in (q for root in (*known, *tops, home) for q in around(root, own)):
        if not any(p.is_relative_to(q) for q in out):
            out = [q for q in out if not q.is_relative_to(p)] + [p]
    return out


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
    """A trusted room's sandbox: the daemon's (WALL), its rooms.toml table adding denies and the network allowlist only
    (config.unwalled refused the rest). The walled folders are denied the shell for reads and writes, the room's outbox
    for writes (what went out stays as it went), and the owner's Python libraries re-opened to it read only. A room with
    people's work/browser/profile and its KEEP are denied writes too: the web plug-in's form browser runs on that profile
    by path, outside the wall, for its whole run, so a link the shell put there would turn it onto another folder (the
    plug-in's nolink). The sandbox pins each denied path in place (a mount point is never renamed), and browser/ above them
    is a write path of its own (allowWrite, set here, whatever the table says), which Claude Code binds as a mount of its own
    after the work folder's, so no shell of the room moves it aside or puts a link at its name, profile and KEEP pinned inside
    it as before. Claude Code 2.1.347 already pins it by itself, as a folder above the denied profile; this line makes the pin
    the wall's own. Whatever takes browser/ holds it from the room's own folder all the same (nolink), a people worker's unit
    still lays a tmpfs of its own at that name (workers.Systemd.back), which now covers the folder under every name, since it
    has no other, and the rest of it stays the shell's: a browser that sees
    that folder alone (a container's) puts a file on a form from there (need 164). A room with people's shell is denied
    every door a worker's unit shuts, there or not (Claude Code reads each named deny again at every command: a door that
    appears while the process runs is hidden from its next command), read from workers.DOORS as the wall is built (/run, the user's runtime
    folder, /mnt, /dev/shm, the cgroup tree, the journals' /var/log, /var/backups, /dev/vsock, /dev/fuse, /dev/dxg), and /var/tmp (VAR_TMP): one list,
    so a door shut to a people room's workers is shut to its shell, and a door added to DOORS later to both. /mnt whole,
    whatever is mounted there: WSLg mounts the whole disk again under it and Windows' drives sit there, where the sandbox,
    which hides each denied path where it is named, lays nothing; the journals hold every room's log lines, the cgroup tree's
    names are the services that run now. And /tmp, only when the wall is given the room's temp folder `tmp` lying inside its own
    folders (TMP says why): built without it, or with one outside them, it takes no /tmp, so no wall hides a bridge there.
    A door that holds the room's own folders (`kept`, owned) is denied around them, as the home is. The resolver's file is
    re-opened read only when it lives under one of those doors (workers.resolver), as a hidden worker's unit binds it back,
    but not under /tmp: what the wall denies there, and /tmp/claude, are credential denies, under which Claude Code re-opens
    nothing (the shell's names are resolved by its proxy, outside the sandbox). Denied reads alone: the sandbox mounts /
    read only but for the room's own folders."""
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
    fs["denyWrite"] = list(dict.fromkeys([*fs.get("denyWrite", []), *walled, outbox, *(str(browser / p) for p in ("profile", "KEEP") if people)]))
    if people:      # a mount of its own, so no shell of the room renames it: set, never merged with the table's
        fs["allowWrite"] = [str(browser)]
    fs["allowRead"] = [str(p) for p in [*site_packages(), *science.reads(state), *workers.resolver(doors=doors)]]   # the rooms' data-science Python too, DNS
    never = [q for q in dict.fromkeys([*shared, TMP.resolve() / "claude"]) if not any(q.is_relative_to(o) or o.is_relative_to(q) for o in kept)] if mine else []
    hidden = {"credentials": {"files": [{"path": str(q), "mode": "deny"} for q in never]}} if never else {}   # never bound back, /tmp/claude by name
    return {**own, **WALL, **hidden, "autoAllowBashIfSandboxed": own.get("autoAllowBashIfSandboxed", True), "filesystem": fs}


def bridge_seen(sandbox: dict[str, Any], tmp: str) -> dict[str, Any]:
    """A room's shell sandbox with its temp folder `tmp` (room_tmp) re-opened read only: filesystem.allowRead, after what
    stands there, once. A room whose privacy is not owner runs under blockReadsOutsideWorkingDirectories, and under it Claude
    Code hides the home from the shell and binds back its own temp root, <tmp>/claude-<uid>, but not the network bridge's
    socket beside it, so a shell handed TMPDIR there reaches no host its allowlist allows ("Proxy CONNECT aborted"). Read only:
    the shell writes nothing beside its bridge. A new table: the room's conf, whose rooms.toml sandbox it may be, never changes."""
    fs = dict(sandbox.get("filesystem") or {})
    return {**sandbox, "filesystem": {**fs, "allowRead": [*(p for p in fs.get("allowRead", []) if p != tmp), tmp]}}


def room_browser(work: Path) -> str:
    """A room with people's work folder `work`, its form browser's folder `browser` in it, that folder's `profile` and the
    nightly sweep's KEEP (retention.KEEP), made before any process of the room's or of a worker of its starts (Yerkd.spec_for,
    Workers.start): the web plug-in's form browser runs on the profile by its path, outside every wall, so the room's wall's
    denies land on folders that are there (a people worker's unit lays a tmpfs over `browser`, made there if missing). A
    link AT `browser` or AT `profile` is removed first, never followed; a missing folder is made
    0700; KEEP is written private when it is missing or a link. A plain file at either name is left as it is (the plug-in
    refuses one at the profile's in words) and said, never raised: "" when `browser` is a real folder after, else what is there.
    Each made and written through its folder held open from the room's own folder (`work`'s, which no shell of the room writes;
    nolink), so a folder swapped for a link after its check makes and writes nothing through it: Linked (an OSError) at a link
    met on the way."""
    with nolink.Folder(work.parent, work.name) as w:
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
    """A room with people's temp folder, `tmp` in its own folder `room` (<state>/rooms/<name>, which no shell of the room writes),
    made before its wall and its settings (Yerkd.spec_for) through that folder held open (nolink): a link at the name taken out,
    never followed, a missing folder made 0700 (made). Whether a real folder stands there after: Claude Code makes its temp
    root and its network bridge's sockets in it from outside the sandbox, so never through a link, and never in work/."""
    with nolink.Folder(room.parent, room.name) as r:
        return stat.S_ISDIR(made(r, "tmp"))


def tmp_name_max(state: Path) -> int:
    """The longest room name whose <state>/rooms/<name>/tmp stays within TMP_MAX bytes, counted from the state folder's resolved
    path (the one Claude Code binds): 62 less its bytes, so zero for a state folder of 62 bytes and below zero past it. No side
    effect: the length line of a room's start and Yerkd.new_room read it."""
    return TMP_MAX - len(os.fsencode(state.resolve())) - len("/rooms//tmp")


COPY_SETTINGS = re.compile(r"settings-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.json")   # a copy's own (a uuid4)


def tmp_emptied(state: Path, name: str = "") -> None:
    """Every `tmp` under <state>/rooms emptied, an owner room's too if one stands there (Yerkd.spec_for makes and hands the folder
    to a room with people alone, room_tmp): its entries removed through the folder held open with no link followed (a link
    unlinked, a folder by shutil.rmtree, which never follows one), a link at `tmp` itself unlinked, a room's folder that is a link
    passed by. `name`: that room's alone, one made while yerkd runs, before its first process (Yerkd.serve_new). All of them by
    daemon.main alone, right after claim: one daemon holds the state folder, and no room's process is alive
    because every room's Claude Code is a child in yerkd's own unit, whose stop ends them all (KillMode=mixed), and the daemon is
    only ever started by that unit; a daemon started by hand on the same state folder leaves its rooms' processes alive when it
    dies. Never at a process start (a compaction copy runs beside the live process on the same spec) and never in the nightly
    sweep. With them, each room's compaction copies' settings files (settings-<session id>.json, engine.RoomProcess: removed as
    the copy closes, left for good by a daemon killed while one ran), never the room's own settings.json, nor a link's target."""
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
            with nolink.Folder(state / "rooms", n, "tmp", make=False) as t:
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
