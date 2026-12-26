"""The delete tool: the daemon deletes paths outside a room's work folder when the owner orders it, which a room's own shell
never does for good (the trash gate refuses a plain `rm` out there, or moves it into the room's own trash where the room's
list drops the delete-outside rule, and Claude Code's sandbox mounts the rest read-only). The room names whole paths; the
delete-outside gate holds the call with each path shown as what it is, the owner's approval word releases that exact call
once, and the daemon deletes only a call that gate released. An owner room whose `gates_off` names delete-outside deletes
with no hold. For good, not to the trash: what the owner orders deleted out there is to free the disk, and a trash frees
nothing. Never touched, held or not (`why`): a path that is not whole, not there or not its own real path (a link or a `..`
on its way, so the path shown is the path deleted), the root, a top folder and the home folder, a mounted disk or a folder
holding one, what [deletes] keep names (kept; the home's .ssh and .gnupg on every install), and Yerk AI's own (its code, its state and private folders, the memory, its backups, an account's folder, the
files of a room with people) or a folder holding one. On the workers' disk ([workers] scratch) a worker's folder is Yerk AI's own too, with what
is in it and the folder they all stand in (ground); what else stands there, a room's own trial copies among it, goes as any other path.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
from pathlib import Path
from typing import Any

from . import words

TOOL = "mcp__yerk__delete"
KEEP = ("~/.ssh/**", "~/.gnupg/**")          # kept on every install, beside [deletes] keep


def mounts(table: Path = Path("/proc/self/mounts")) -> list[Path]:
    """Every mount point but the root (another disk, a Windows drive under /mnt, /proc), its octal escapes read."""
    with contextlib.suppress(OSError):
        rows = [r.split() for r in table.read_text().splitlines()]
        return [Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), r[1])) for r in rows if len(r) > 1 and r[1] != "/"]
    return []


def kept(conf: dict[str, Any]) -> list[tuple[Path, bool]]:
    """What no delete takes by the owner's own list (yerkd.toml [deletes] keep, then KEEP): each path, as written and as its links
    lead, and whether all that lies in it is kept too (`/**` after it; without, the path itself and any folder holding it). An
    entry that is no whole path stops the start, so a list that keeps nothing is never taken for one that does."""
    raw = conf.get("keep", [])
    if not isinstance(raw, list) or not all(isinstance(x, str) and Path(x.removesuffix("/**")).expanduser().is_absolute() for x in raw):
        raise SystemExit(f'yerkd.toml: [deletes] keep must be a list of whole paths, like keep = ["~/Documents/**"], not {raw!r}')
    out = [(Path(x.removesuffix("/**")).expanduser(), x.endswith("/**")) for x in (*raw, *KEEP)]
    return [(q, inside) for p, inside in out for q in dict.fromkeys((Path(os.path.normpath(p)), p.resolve()))]


def ground(p: Path, disk: Path | None) -> bool:
    """Is `p` a worker's on the workers' disk (`disk`, [workers] scratch; None: an install without one)? That is the folder workers
    stand in or one holding it, a top entry of it named as a worker's id is (retention.WID, as the sweep reads an orphan there) and
    what lies in one. No other name there is a worker's: a room's shell writes that disk too, and what its own trials left is the room's."""
    from .retention import WID          # late: retention reads workers, which reads this module (cuts)
    return disk is not None and (p == disk or p in disk.parents or disk in p.parents and bool(WID.fullmatch(p.relative_to(disk).parts[0])))


def why(raw: str, own: list[Path], home: Path, mounted: list[Path], keep: list[tuple[Path, bool]] | None = None, disk: Path | None = None) -> str:
    """Why `raw` is never deleted here, "" when it may be: once the owner says the word, or at once where the room's list drops
    the hold. A plain `rm` outside the work folder is asked the same before it moves anything (gates.check_shell). `disk`: the
    folder workers stand in on a disk of their own, where a worker's folder is Yerk AI's own and no other name is (ground)."""
    p = Path(raw)
    if not p.is_absolute() or p.name in (".", ".."):
        return words.DELETE_NOT_WHOLE.format(given=words.line(raw, 200))
    if (real := Path(os.path.realpath(p.parent)) / p.name) != p:
        return words.DELETE_NOT_REAL.format(path=p, real=real)
    if not os.path.lexists(p):
        return words.DELETE_NOT_THERE.format(path=p)
    if len(p.parts) <= 2 or p == home or p in home.parents:
        return words.DELETE_TOP.format(path=p)
    if any(m == p or p in m.parents for m in mounted):
        return words.DELETE_MOUNTED.format(path=p)
    if (k := next((k for k, inside in keep or [] if k == p or p in k.parents or inside and k in p.parents), None)) is not None:
        return words.DELETE_KEPT.format(path=p, kept=k)
    mine = {q for o in own for q in (o.expanduser().absolute(), o.expanduser().resolve())}
    return words.DELETE_OWN.format(path=p) if any(o == p or o in p.parents or p in o.parents for o in mine) or ground(p, disk) else ""


def on_disk(p: Path) -> int:
    """What `p` takes on disk, a folder's whole tree counted, never through a link."""
    try:
        n = p.lstat().st_blocks * 512
    except OSError:
        return 0
    if p.is_dir() and not p.is_symlink():
        for top, dirs, files in os.walk(p):
            for name in dirs + files:
                with contextlib.suppress(OSError):
                    n += os.lstat(os.path.join(top, name)).st_blocks * 512
    return n


def kind(p: Path) -> str:
    """A path as the owner reads it before the word: a link, a folder, or a file and its size on disk (a folder is never
    walked at the gate, which answers inside the hook's 10 s)."""
    if p.is_symlink():
        return words.DELETE_KIND["link"]
    return words.DELETE_KIND["folder"] if p.is_dir() else words.DELETE_KIND["file"].format(size=words.size(on_disk(p)))


def paths_of(ti: dict[str, Any]) -> list[str]:
    """A call's `paths` as the gate reads them, a lone path as a list of one."""
    v = ti.get("paths")
    return [str(x) for x in (v if isinstance(v, list) else [v] if v else [])]


def preview(ti: dict[str, Any]) -> str:
    """A held delete as the owner reads it before the word: each path whole and what it is, one a line."""
    return "\n".join(f"{p} ({kind(Path(p))})" for p in paths_of(ti))


def run(paths: list[str], own: list[Path], home: Path, keep: list[tuple[Path, bool]] | None = None, disk: Path | None = None) -> dict[str, Any]:
    """The delete, path by path, each checked again first (`disk`: why's): a link or a file unlinked, a folder removed whole (rmtree, which
    never follows a link inside it); what each took on disk counted before and after. {ok, deleted, freed, failed}."""
    deleted: list[str] = []
    failed: list[dict[str, str]] = []
    freed, mounted = 0, mounts()
    for raw in paths:
        if no := why(raw, own, home, mounted, keep, disk):
            failed.append({"path": raw, "why": no})
            continue
        p, errors = Path(raw), list[str]()
        before = on_disk(p)
        try:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p, onexc=lambda f, at, e: errors.append(f"{at}: {getattr(e, 'strerror', None) or e}"))
            else:
                p.unlink()
        except OSError as e:
            errors.append(f"{p}: {e.strerror or e}")
        freed += before - (on_disk(p) if os.path.lexists(p) else 0)
        if errors:
            failed.append({"path": raw, "why": words.DELETE_PARTLY.format(n=len(errors), first=errors[0])})
        else:
            deleted.append(raw)
    return {"ok": not failed, "deleted": deleted, "freed": words.size(freed), **({"failed": failed} if failed else {})}
