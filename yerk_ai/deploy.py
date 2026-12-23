"""`yerk deploy [REF]`: moves the running daemon onto a commit and proves it is up; when the proof fails, it
moves the daemon back to the commit it ran and proves that. REF must fast-forward from the running commit and
from the branch checked out in the daemon's tree, which moves to it by `merge --ff-only` at the restart (a rollback moves it
back with `reset --keep`; a detached tree stays detached); the fast tests run on a copy of it (copied), each add-on's, then the layer's
recall controls (each through the exact half, a miss once more with the meaning half; one missed deploys nothing), each
behind a hidden worker's wall in a unit of its own (workers.checked: the home hidden, the tree, the interpreter, the layer
and the state read-only, secrets/ gone but the denylist file, the doors shut; the network stays the deploy's own, the
network slice's, not built), a wall that cannot be built deploying nothing ([deploy] wall = false runs them plain, the card
says so; `--check` runs the step alone, touching nothing); then, when the code moved, the last days' real tool calls are asked
of both versions and the card says how many are answered differently (replay.said: a line, never a stop); then the restart
comes at once, whatever any room is in the middle of: a reply it cuts is taken up again at the next start (Room.shutdown,
discord.py _reopen) and no message is lost. It
waits for one thing, a full memory index rebuild (and for a yerkd that runs and gives no status, which may be rebuilding), and
gives up after cap_minutes, the checkout as it was found; a room's copy compacting off to the side is dropped and named on the
card. The proof: the unit active, the channel connected, /status answering under the install's secret with the
new commit and every room served before. A failed proof rolls back the same way. Each deploy and rollback is a
ledger row with the commits and the turns cut; the card goes to the machine room, else to the
terminal. `--unit` moves a systemd-run daemon onto units/yerkd.service under its own name, and a failed proof
puts the transient unit back. The unit is [deploy] unit, else the user service whose main process is the running
yerkd's pid (the card names it), else nothing is touched; yerk-index's unit, found from its pid, restarts after
it and the proof wants it on the commit too, but where nothing it runs on moved (memindex.runs_on: its modules, the names it
uses of words.py and config.py, the lock file, its settings) it is left running, since a start costs every room the meaning half
of its recall until the vectors are read, and the proof wants it alive on the commit it was on (stays). Each row is written before its restart. A fault, Ctrl-C, SIGTERM or
SIGHUP from the wait to the proof is never a traceback: once the daemon was stopped or moved it is a
failed proof and the rollback runs; before that, a refusal with the daemon as it was. With no --private and no
$YERK_PRIVATE the private and state folders are the daemon's own, from its unit's command line (the card says
so), else it refuses: the fast tests never read the example layer. Its design: DESIGN 11, L153, L203, L226."""
from __future__ import annotations

import ast
import contextlib
import filecmp
import functools
import io
import json
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import sysconfig
import tarfile
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Iterator

from . import addons, backup, jobs, memindex, replay, status, words, workers
from .config import EXAMPLE_PRIVATE, REPO, head, load_toml, rooms, write_private
from .ledger import MIGRATIONS, Ledger
from .workers import systemctl, unit_line

FAST = ["tests/test_scrub.py", "tests/test_budget.py", "tests/test_card.py", "tests/test_style.py"]
USER_UNITS = Path.home() / ".config" / "systemd" / "user"      # where `systemctl --user` finds a unit file of the user's
FAILED = re.compile(r"^/\S+:\d+: (?:AssertionError: )?(.+)$", re.M)     # pytest --tb=line: where a test failed, and why
CHECKS = "deploy-check"            # under the state folder: a copy of the target per deploy, its pid the name
KEPT = "deploy-ledger"             # under the state folder: the ledger as a deploy that changes its layout found it (keep)
Ask = Callable[[Path], "dict[str, Any] | None"]
Check = Callable[..., "subprocess.CompletedProcess[str]"]   # one check's run: workers.checked, or plain


def git(tree: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True, check=True).stdout.strip()


def ahead(tree: Path, old: str, new: str) -> bool:
    """`new` is `old` or a descendant of it."""
    return subprocess.run(["git", "-C", str(tree), "merge-base", "--is-ancestor", old, new]).returncode == 0


def branch(tree: Path) -> str:
    """The branch checked out in `tree`; "" when it is detached."""
    return subprocess.run(["git", "-C", str(tree), "symbolic-ref", "-q", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()


def move(tree: Path, on: str, commit: str) -> None:
    """The checkout onto `commit`: the branch `on` forward by fast-forward and back with reset --keep (no
    change is ever lost; the merge lane's next `git pull --ff-only` still works), else detached."""
    if not on:
        git(tree, "checkout", "--quiet", "--detach", commit)
    elif ahead(tree, head(tree), commit):
        git(tree, "merge", "--quiet", "--ff-only", commit)
    else:
        git(tree, "reset", "--quiet", "--keep", commit)


def moved_back(tree: Path, on: str, failed: str) -> list[str]:
    """The card after a rollback: where the checkout is, and what the next pull brings back."""
    if not on:
        return [words.line(f"{words.PLAIN} {words.DETACHED.format(commit=head(tree)[:7])}")]
    out = [words.named(f"{words.PLAIN} {words.MOVED_BACK}", on, commit=head(tree)[:7])]
    up = subprocess.run(["git", "-C", str(tree), "rev-parse", "--abbrev-ref", "@{upstream}"], capture_output=True, text=True).stdout.strip()
    if up and (n := int(git(tree, "rev-list", "--count", f"HEAD..{up}"))):
        out.append(words.named(f"{words.PLAIN} {words.AHEAD}", up, n=n))
        if ahead(tree, failed, up):
            out.append(words.line(f"{words.PLAIN} {words.PULL_BRINGS.format(commit=failed[:7])}"))
    return out


def schema(tree: Path, target: str) -> int | None:
    """The ledger layout `target` would migrate to: the highest number in its yerk_ai/ledger.py's MIGRATIONS (`git show`
    in the daemon's tree, read by ast, never imported or run), a literal list of tuples each led by an integer. None when
    the file, the name or that shape is not there, or the list is changed after it is set (augmented, or a method of it)."""
    try:
        mod = ast.parse(git(tree, "show", f"{target}:yerk_ai/ledger.py"))
    except (subprocess.CalledProcessError, SyntaxError, ValueError):
        return None
    named = [s.value for s in mod.body if isinstance(s, (ast.Assign, ast.AnnAssign)) and any(
        isinstance(t, ast.Name) and t.id == "MIGRATIONS" for t in (s.targets if isinstance(s, ast.Assign) else [s.target]))]
    if any(isinstance(n, ast.AugAssign) and getattr(n.target, "id", "") == "MIGRATIONS" or isinstance(n, ast.Attribute)
           and getattr(n.value, "id", "") == "MIGRATIONS" for n in ast.walk(mod)) or not named or not isinstance(named[-1], ast.List):
        return None
    lead = [e.elts[0].value if isinstance(e, ast.Tuple) and e.elts and isinstance(e.elts[0], ast.Constant) else None
            for e in named[-1].elts]
    nums = [n for n in lead if isinstance(n, int) and not isinstance(n, bool)]
    return max(nums) if nums and len(nums) == len(lead) else None


def kept(state: Path) -> dict[str, Any] | None:
    """The ledger copy a deploy that changed its layout keeps (keep): before.json's facts, with `at` the copy itself;
    None when either file is not there or the facts do not read."""
    try:
        facts = dict(json.loads((state / KEPT / "before.json").read_text()))
        return facts if (state / KEPT / "before.sqlite").is_file() and isinstance(facts.get("marks"), dict) else None
    except (OSError, ValueError, TypeError):
        return None


def marks(db: Path) -> dict[str, int]:
    """Each table's highest rowid in the database file `db` (0 when empty), read as the file holds it (immutable)."""
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'")]
        return {t: int(con.execute(f'SELECT coalesce(max(rowid), 0) FROM "{t}"').fetchone()[0]) for t in names}
    finally:
        con.close()


def keep(ledger: Ledger, state: Path, facts: dict[str, Any]) -> dict[str, Any]:
    """The ledger copied before a deploy that changes its layout moves anything: SQLite's backup from the deploy's own
    connection into <state>/deploy-ledger/before.sqlite.part (0600, the folder 0700), SQLite's integrity check on it
    (backup.sound), only then renamed over the copy kept before; before.json beside it (written and renamed) with `facts`
    and each table's highest rowid in the copy. One generation: an older copy is replaced by the rename, never deleted first."""
    at = state / KEPT
    at.mkdir(mode=0o700, exist_ok=True)
    part = at / "before.sqlite.part"
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)                            # a part a killed deploy left keeps no wider mode
        os.close(fd)
        dst = sqlite3.connect(part)
        try:
            ledger.db.backup(dst)
        finally:
            dst.close()
        backup.sound(part, "ledger.sqlite")
        facts = {"at": time.time(), **facts, "marks": marks(part)}
    except BaseException:
        part.unlink(missing_ok=True)                    # a part, never the copy kept before
        raise
    (at / "before.json").unlink(missing_ok=True)       # the older copy's facts never stand beside the new copy
    os.replace(part, at / "before.sqlite")
    write_private(at / "before.json", json.dumps(facts))
    return facts


def stamp(at: float) -> str:
    """A kept copy's time as a card says it: its clock time when it was made today, else its day ("Nov 28")."""
    t = time.localtime(at)
    return time.strftime("%H:%M:%S", t) if t[:3] == time.localtime(time.time())[:3] else f"{time.strftime('%b', t)} {t.tm_mday}"


def since(state: Path, marks: dict[str, int]) -> tuple[int, str, int] | None:
    """The rows the live ledger holds since its copy, read-only: in each table of the copy's marks but deploys (the deploy's
    own), those above its mark; (rows, the table with most, its rows). None, unknown, when a table of the copy is gone, a
    table the copy lacks holds a row, a table ends below its mark (rebuilt or emptied since), or SQLite errs (no ledger in place too)."""
    try:
        con = sqlite3.connect((state / "ledger.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
        try:
            live = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'")}
            if set(marks) - live or any(con.execute(f'SELECT 1 FROM "{t}" LIMIT 1').fetchone() for t in live - set(marks)):
                return None
            if any(int(con.execute(f'SELECT coalesce(max(rowid), 0) FROM "{t}"').fetchone()[0]) < int(m) for t, m in marks.items()):
                return None                             # a table that ends below its mark: rebuilt or emptied, its rowids count nothing
            per = {t: int(con.execute(f'SELECT count(*) FROM "{t}" WHERE rowid > ?', (int(m),)).fetchone()[0])
                   for t, m in marks.items() if t != "deploys"}
        finally:
            con.close()
    except (sqlite3.Error, ValueError, TypeError):
        return None
    top = max(sorted(per), key=lambda t: per[t], default="")
    return sum(per.values()), top, per.get(top, 0)


def said(facts: dict[str, Any], n: tuple[int, str, int] | None) -> list[str]:
    """The card's count: the rows since the copy (or unknown), and the table with most when there are any."""
    W, at = words, stamp(float(facts["at"]))
    if n is None:
        return [W.line(f"{W.PLAIN} {W.LEDGER_UNCOUNTED.format(at=at)}")]
    return [W.line(f"{W.PLAIN} {(W.LEDGER_SINCE_1 if n[0] == 1 else W.LEDGER_SINCE).format(n=f'{n[0]:,}', at=at)}"),
            *([W.line(f"{W.PLAIN} {W.LEDGER_IN.format(table=n[1], n=f'{n[2]:,}')}")] if n[0] else [])]


def beside(src: Path, dst: Path) -> None:
    """`src` copied to `dst` (0600), flushed and synced before it returns: whole on the disk before anything moves."""
    fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "wb") as out, src.open("rb") as f:
        shutil.copyfileobj(f, out, 1 << 20)
        out.flush()
        os.fsync(out.fileno())


def set_aside(state: Path) -> Path:
    """The ledger in place, its -wal and its -shm, whichever are there, moved to <state>/trash/<day>/deploy-ledger-<time>/
    (0700; a folder of its own, so nothing set aside before is written over), the ledger first: never deleted."""
    now = time.localtime()
    to = state / "trash" / time.strftime("%Y-%m-%d", now) / time.strftime("deploy-ledger-%H%M%S", now)
    to = to.with_name(f"{to.name}-{os.getpid()}") if to.exists() else to
    for name in ("ledger.sqlite", "ledger.sqlite-wal", "ledger.sqlite-shm"):
        if os.path.lexists(state / name):
            (state / "trash").mkdir(mode=0o700, exist_ok=True)
            to.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.rename(state / name, to / name)
    return to


def logged(state: Path, row_id: int = 0, **cols: Any) -> list[str]:
    """A deploys row written to the ledger in place as it stands (set again, given its id), through a plain connection that runs
    no schema or migration: the code writing it may be newer than that ledger, and Ledger() would migrate it. A failed write
    is a stderr line and the card's NO_ROW line."""
    kind = str(cols.get("kind") or "deploy")
    try:
        con = sqlite3.connect((state / "ledger.sqlite").resolve().as_uri() + "?mode=rw", uri=True, timeout=5)
        try:
            with con:
                if row_id:
                    con.execute(f"UPDATE deploys SET {', '.join(f'{k} = ?' for k in cols)} WHERE id = ?", (*cols.values(), row_id))
                else:
                    cols = {"at": time.time(), **cols}
                    con.execute(f"INSERT INTO deploys ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", tuple(cols.values()))
        finally:
            con.close()
        return []
    except sqlite3.Error as e:
        warn(f"deploy: the {kind} row was not written: {type(e).__name__}")
        return [words.line(f"{words.NOT_DONE} {words.NO_ROW.format(kind=kind)}")]


def unit_text(template: str, argv: list[str], cwd: str, env: list[str]) -> str:
    """units/yerkd.service with a unit's own command, folder and environment, every value exactly as
    systemd's bus holds it: % doubled (a specifier otherwise), \\ and " escaped inside the quotes, and $
    doubled in the command (variables expand only there)."""
    text = re.sub(r"(?m)^Environment=.*\n", "", template)
    quoted = ["Environment=\"" + e.replace("\\", "\\\\").replace("\"", "\\\"").replace("%", "%%") + "\"\n" for e in env]
    return re.sub(r"(?m)^ExecStart=.*$", lambda _: "".join(quoted) + f"WorkingDirectory={cwd.replace('%', '%%')}\n"
                  + "ExecStart=" + unit_line(*argv), text)


YERKD = (b"yerk_ai.daemon", b"yerkd")                 # yerkd by a word of its command line: its module, its script


def unit_of(state: Path, proc: Path = Path("/proc"), main_pid: Callable[[str], str] | None = None, of: str = "yerkd.json",
            progs: tuple[bytes, ...] = YERKD) -> str:
    """The unit the running yerkd is, from its pid (yerkd.json; yerk-index's with `of` its index.json and `progs` its
    module): the first `.service` in its cgroup's path (/proc/<pid>/cgroup, the unified or name=systemd line) under this
    user's manager (user@<uid>.service, the one `systemctl --user` talks to), its last part or not, since yerkd sits in a
    group under its unit's (cgroups.DAEMON), without the suffix, and only when that
    unit's MainPID is the pid: a yerkd started inside another program's service (a tmux, a gateway) is in its
    cgroup, and a restart of that unit restarts the other program. "" when no yerkd runs on this state folder, the
    pid is another program's by now, or yerkd is not the main process of a user service."""
    try:
        pid = int(json.loads((state / of).read_text())["pid"])
        argv = (proc / str(pid) / "cmdline").read_bytes().split(b"\0")
        groups = (proc / str(pid) / "cgroup").read_text().splitlines()
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    if not any(a.rpartition(b"/")[2] in progs for a in argv):
        return ""                                       # a pid handed to another program since
    for g in groups:
        ctrl, _, path = g.partition(":")[2].partition(":")
        services = [p for p in path.split("/") if p.endswith(".service") and p != ".service"]
        if ctrl in ("", "name=systemd") and services:
            if (manager := f"user@{os.getuid()}.service") not in services[:-1]:
                return ""                               # the system manager's, or another user's
            unit = services[services.index(manager) + 1].removesuffix(".service")
            shown = (main_pid or (lambda u: Systemd(u).show("MainPID")))(unit)
            return unit if shown == str(pid) else ""    # yerkd is a child of the unit's own program
    return ""


def daemon_layer(state: Path, sd: Systemd | None, proc: Path, systemd: Callable[[str], Systemd]) -> tuple[Path, Path] | None:
    """The private and state folders the running yerkd serves: --private and --state on its unit's command line (`sd`,
    else the unit found from its pid; `--private=P` too, a relative one under the unit's folder), its state the folder
    it was found in when no --state is there. None with no unit, no command on the bus, or no --private in it."""
    name = "" if sd else unit_of(state, proc, lambda u: systemd(u).show("MainPID"))
    unit = sd or (systemd(name) if name else None)
    try:
        argv = unit.argv() if unit else []
    except (IndexError, ValueError, OSError, subprocess.SubprocessError):
        argv = []                                       # no ExecStart on the bus
    given: dict[str, str] = {}
    for i, a in enumerate(argv):                        # as argparse reads them: the last one wins
        k, eq, v = a.partition("=")
        if k in ("--private", "--state"):
            given[k] = v if eq else "".join(argv[i + 1:i + 2])
    if not (unit and given.get("--private")):
        return None
    at = Path(unit.show("WorkingDirectory") or ".")
    return at / Path(given["--private"]).expanduser(), at / Path(given["--state"]).expanduser() if given.get("--state") else state


def configured(private: Path) -> set[str]:
    """The rooms.toml rooms with a channel, a Discord one with its channel id (the rooms yerkd serves,
    daemon.run_discord): what the proof wants served when no /status answered before the deploy."""
    out = set()
    for name, conf in rooms(private).items():
        kind, _, cid = str(conf.get("channel") or "").partition(":")
        if kind and (kind != "discord" or cid.isdigit()):
            out.add(name)
    return out


def fault(e: BaseException) -> str:
    """'IndexError in argv': the exception's class and the innermost frame outside the standard
    library, never its message (a failed command's carries its command line and environment). A
    SIGTERM or SIGHUP is its name, at the frame it landed in ('SIGTERM in prove')."""
    std = sysconfig.get_paths()["stdlib"]
    at = [f.name for f in traceback.extract_tb(e.__traceback__) if not f.filename.startswith(std)]
    what = type(e).__name__
    if isinstance(e, KeyboardInterrupt) and at and at[-1] == interrupt.__name__:
        what, at = str(e), at[:-1]
    return words.FAULT.format(what=what, at=at[-1] if at else "?")


def interrupt(signum: int, _frame: Any) -> None:
    """SIGTERM or SIGHUP as Ctrl-C: a KeyboardInterrupt where the deploy is, so the way back runs."""
    raise KeyboardInterrupt(signal.Signals(signum).name)


@contextlib.contextmanager
def interruptible() -> Iterator[None]:
    """SIGTERM and SIGHUP raise KeyboardInterrupt inside (a stopped unit, a closed terminal), and the
    handlers before come back after; off the main thread they stay as they are."""
    before: dict[int, Any] = {}
    with contextlib.suppress(ValueError):               # signal.signal works on the main thread only
        for s in (signal.SIGTERM, signal.SIGHUP):
            before[s] = signal.signal(s, interrupt)
    try:
        yield
    finally:
        for n, h in before.items():
            signal.signal(n, signal.SIG_DFL if h is None else h)   # None: one set outside Python


def warn(text: str) -> None:
    """One line to stderr; a terminal closed under the deploy (SIGHUP) never stops it."""
    with contextlib.suppress(OSError):
        print(text, file=sys.stderr)


class Systemd:
    def __init__(self, unit: str):
        self.unit = unit

    def ctl(self, *args: str) -> subprocess.CompletedProcess[str]:
        return systemctl(*args, timeout=180)

    def restart(self) -> bool:
        return self.ctl("restart", self.unit).returncode == 0

    def stop(self) -> bool:
        return self.ctl("stop", self.unit).returncode == 0

    def start(self) -> bool:
        return self.ctl("start", self.unit).returncode == 0

    def active(self) -> bool:
        return self.ctl("is-active", self.unit).stdout.strip() == "active"

    def show(self, prop: str) -> str:
        return self.ctl("show", "-p", prop, "--value", self.unit).stdout.strip()

    def busctl(self, prop: str) -> str:
        """A Service property as systemd's bus prints it: each string quoted, exactly as held."""
        path = "/org/freedesktop/systemd1/unit/" + "".join(c if c.isalnum() else f"_{ord(c):02x}" for c in self.unit + ".service")
        return subprocess.run(["busctl", "--user", "get-property", "org.freedesktop.systemd1", path,
                               "org.freedesktop.systemd1.Service", prop], capture_output=True, text=True,
                              timeout=30).stdout

    def argv(self) -> list[str]:
        """The unit's command word by word, from systemd's bus (systemctl show drops the quoting)."""
        w = shlex.split(self.busctl("ExecStart"))         # a(sasbttttuii) 1 path n arg...
        return w[4:4 + int(w[3])]

    def env(self) -> list[str]:
        """The unit's environment from the bus (systemctl show escapes it, and % and $ came back changed)."""
        w = shlex.split(self.busctl("Environment"))       # as n "KEY=value"...
        return w[2:2 + int(w[1])] if len(w) > 1 else []

    def move(self, tree: Path, home: Path, was: dict[str, Any] | None = None) -> dict[str, Any]:
        """The transient unit's command, folder and environment into units/yerkd.service, written 0600
        under ~/.config/systemd/user with the unit's own name; the transient unit stopped, the file's
        started (Type=notify). Returns what `back` needs to put the transient unit back, filled in `was`
        as it goes (`file` once begun, `stopped` just before the stop), so a fault part way still says
        whether anything stopped and leaves `back` what it needs."""
        was = {} if was is None else was
        was.update(argv=self.argv(), cwd=self.show("WorkingDirectory"), env=self.env(), type=self.show("Type"),
                   watchdog=self.show("WatchdogUSec"))
        text = unit_text((tree / "units" / "yerkd.service").read_text(), was["argv"], was["cwd"], was["env"])
        path = home / f"{self.unit}.service"
        path.parent.mkdir(parents=True, exist_ok=True)
        was["file"] = str(path)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        was["stopped"] = True
        self.ctl("stop", self.unit)
        self.ctl("daemon-reload")
        self.ctl("start", self.unit)                    # Type=notify: back once READY=1, after the port listens
        return was

    def back(self, was: dict[str, Any]) -> bool:
        """The file unit out, the transient unit as it was (its Type and watchdog too); reset-failed
        first, since systemd-run refuses a name a failed stop left loaded."""
        self.ctl("stop", self.unit)
        Path(was["file"]).rename(was["file"] + ".failed")
        self.ctl("daemon-reload")
        self.ctl("reset-failed", self.unit)
        kept = [f"Type={was['type']}"] if was.get("type") else []
        kept += [f"WatchdogSec={was['watchdog']}"] if was.get("watchdog") not in (None, "", "0") else []
        cmd = ["systemd-run", "--user", f"--unit={self.unit}", "-p", "Restart=on-failure", "-p",
               f"WorkingDirectory={was['cwd']}", *[a for k in kept for a in ("-p", k)],
               *[f"--setenv={e}" for e in was["env"]], "--", *was["argv"]]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=180).returncode == 0


def quiet(state: Path, ask: Ask, blind_ok: bool = False, over: list[str] | None = None, turns: set[str] | None = None) -> tuple[bool, str]:
    """(a restart may go now, else why not). The one thing that holds it is a full memory index rebuild, which a restart would
    break off: no turn, message or copy does, since a turn it cuts is taken up again at the next start. A yerkd that runs and
    does not answer may be rebuilding (unknown) and holds it too, unless `blind_ok`: a rollback of a daemon whose proof failed
    goes ahead. When it may go, `over` gets a line for each room's copy (its compaction off to the side) the restart drops, and
    `turns` the rooms with a turn running or a message waiting. A row with no `copy` (an older yerkd's) has none."""
    s = ask(state) if status.alive(state) else {"rooms": []}
    if s is None:
        return blind_ok, words.line(f"{words.PLAIN} {words.NOT_ANSWERING_WHY}")
    if s.get("rebuilding"):                     # the daemon's own restart gate keeps this rule too
        return False, words.line(f"{words.PLAIN} {words.REBUILDING}")
    if over is not None:                        # its room makes another once it nears its line again
        over.extend(words.named(f"{words.NOT_DONE} {words.COPY_DROPPED}", r["room"], ago=words.span(r["copy"]))
                    for r in s["rooms"] if r.get("copy") is not None)
    if turns is not None:
        turns.update(r["room"] for r in s["rooms"] if r["busy"] or r["waiting"])
    return True, ""


def indexed(state: Path, what: str = "commit") -> str:
    """The commit the running yerk-index started on, or `what` else it said of itself then (`runs`: memindex.runs_on), in its
    index.json before the vectors load; "" when none runs."""
    try:
        d = json.loads((state / "memory" / "index.json").read_text())
        os.kill(int(d["pid"]), 0)
        return str(d.get(what) or "")
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def stays(state: Path, private: Path, tree: Path) -> str:
    """The commit of a yerk-index that may be left running: alive, and what it runs on is what a start from `tree` would run on now
    (memindex.runs_on, "" never the same); "" for one that needs a restart."""
    runs = memindex.runs_on(tree, private, state)
    return indexed(state) if runs and indexed(state, "runs") == runs else ""


def plain(argv: list[str], cwd: Path, tree: Path, private: Path, state: Path, timeout: float | None = None,
          reads: Any = ()) -> subprocess.CompletedProcess[str]:
    """[deploy] wall = false: a check as before the wall, a child of the deploy with its rights and its whole environment, a
    pytest run's with the layer and the tree on its path (the budget test reads the real rooms), the controls' as it is."""
    env = {**os.environ, "YERK_PRIVATE": str(private), "YERK_STATE": str(state), "PYTHONPATH": str(tree)} if argv[1:3] == ["-m", "pytest"] else None
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, env=env, timeout=timeout)


def recall_check(tree: Path, private: Path, state: Path, go: Check = plain) -> dict[str, Any]:
    """The layer's recall controls on the code under test, run in the tree as the fast tests are (memory.controls, through
    `yerk recall-bench --controls`, which writes nothing) by `go`; a check that did not run or printed no result is
    {"broke": True}, and one with no wall to run behind raises workers.NoWall."""
    try:
        t = go([sys.executable, "-m", "yerk_ai.cli", "recall-bench", "--controls", "--private", str(private), "--state", str(state)],
               cwd=tree, tree=tree, private=private, state=state, timeout=180)
        return dict(json.loads(t.stdout.splitlines()[-1]))
    except workers.NoWall:
        raise
    except (OSError, ValueError, TypeError, IndexError, subprocess.SubprocessError):
        return {"broke": True}


def transcripts(private: Path, state: Path) -> list[Path]:
    """Each room's newest Claude Code transcript (context.transcript): the one thing of the home the fast tests read (the
    budget test, Claude Code's parts as the room last sent them; unread, each part counts at its line and nothing is
    measured), so what a walled check is given to read beside the tree, the layer and the state. Only a file that lies in an
    account's projects folder; a layer that cannot be read gives none."""
    from . import context
    from .accounts import load_accounts
    with contextlib.suppress(Exception):
        homes = [a.config_dir.resolve() / "projects" for a in load_accounts(private / "accounts.toml")]
        found = (context.transcript(private, state, r) for r in rooms(private))
        return sorted({t for t in found if t and any(t.resolve().is_relative_to(h) for h in homes)})
    return []


@contextlib.contextmanager
def index_held(state: Path) -> Iterator[None]:
    """The live memory index open read-only out here while the checks run: behind the wall the state folder is read-only, and a
    WAL file's reader there needs its -shm, which a reader out here makes; with none (an index its last writer closed) every
    control would miss. A hold that fails is no hold; the checks run as they would. And the pid yerk-index is alive under,
    seen from out here, in YERK_INDEX_SEEN meanwhile: a walled check's process list is its own, so the recall there would
    read a live index as gone (memory.meaning_state), the bench skipping and every control the meaning half finds missed."""
    from . import memindex, memory
    conn, was = None, os.environ.get(memory.INDEX_SEEN)
    with contextlib.suppress(Exception):
        if (db := memindex.live(state / "memory" / "index.sqlite")).is_file():
            conn = memindex.connect(db, readonly=True)
            conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        os.kill(pid := int(json.loads((state / "memory" / "index.json").read_text())["pid"]), 0)
        os.environ[memory.INDEX_SEEN] = str(pid)
    try:
        yield
    finally:
        os.environ.pop(memory.INDEX_SEEN, None)
        if was is not None:
            os.environ[memory.INDEX_SEEN] = was
        if conn is not None:
            conn.close()


class NoCopy(Exception):
    """The target's copy could not be made (git, the disk): its fault, in fault()'s form."""


def live(pid: int) -> bool:
    """A process runs under `pid` (another user's too)."""
    try:
        os.kill(pid, 0) if pid > 0 else None
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return pid > 0


def swept(state: Path) -> None:
    """Each folder under <state>/deploy-check/ named for the pid of no live process (a deploy killed outright left it, or a replay
    its two: copied's `beside`) removed; a live deploy's is kept."""
    with contextlib.suppress(OSError):
        for d in [d for d in (state / CHECKS).iterdir() if (pid := d.name.partition("-")[0]).isdigit() and not live(int(pid))]:
            shutil.rmtree(d, ignore_errors=True)


@contextlib.contextmanager
def copied(tree: Path, commit: str, state: Path, beside: str = "") -> Iterator[Path]:
    """The checks' tree: `commit`'s tracked files, `git archive` of it from the daemon's tree read into a fresh
    <state>/deploy-check/<pid>/ (0700) through tarfile's data filter. No clone and no worktree: nothing is added to the daemon's
    repository, and the copy holds no .git nor a file the checkout has and the commit does not. Removed when the body ends,
    on a Ctrl-C, SIGTERM or SIGHUP there too (interruptible); one that cannot be made raises NoCopy. `beside`: after the pid in
    its name, a copy at the same time as another of this process (replay.py's "-old" and "-new")."""
    at = state / CHECKS / f"{os.getpid()}{beside}"
    try:
        with interruptible():
            try:
                at.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                shutil.rmtree(at, ignore_errors=True)       # a dead deploy's, its pid come round again
                at.mkdir(mode=0o700)
                tar = subprocess.run(["git", "-C", str(tree), "archive", "--format=tar", commit], capture_output=True, check=True).stdout
                with tarfile.open(fileobj=io.BytesIO(tar)) as t:
                    t.extractall(at, filter="data")
            except Exception as e:
                raise NoCopy(fault(e)) from e
            yield at
    finally:
        shutil.rmtree(at, ignore_errors=True)


def step(tree: Path, private: Path, state: Path, conf: dict[str, Any], go: Check | None = None,
         check: Callable[[Path, Path, Path], dict[str, Any]] | None = None) -> tuple[str, list[str]]:
    """The deploy's checks on `tree` (a deploy's copy of the target, --check's checkout as it stands): the core's fast tests ([deploy] tests, else FAST) in the tree, each
    installed add-on's in its folder, then the recall controls, each behind the wall (workers.checked) unless [deploy] wall =
    false (plain, and the card says so) or `go` stands in, the live index held open meanwhile (index_held) and the tests
    given each room's newest transcript to read (transcripts). Behind the wall itself, a check whose folder or test path it
    would hide (workers.unseen) never starts: outcome "path hidden", the card naming its kind and the path's last part at
    most; one systemd ended at its time limit (workers.Ran's limit) is said so with the limit in place of "failed", one the
    memory ceiling ended (its word, oom-kill) with the ceiling, one a signal ended (its code, 128 plus the signal's number:
    signalled) with the signal's number and name, each still the outcome "tests failed". A failure's reason is its first FAILED
    line; a plain failure with none gives its stderr's last line (it could not import), paths cut to their last names. Returns
    the outcome a failure ledgers ("" when all held) and the card's lines; no wall to run behind runs nothing more."""
    W, walled = words, conf.get("wall", True) is not False
    behind = walled and go is None          # the wall itself, not a stand-in: a path it would hide is refused before a check starts
    go = go or (workers.checked if walled else plain)
    off, reads = [] if walled else [W.line(f"{W.PLAIN} {W.WALL_OFF}")], transcripts(private, state)
    with index_held(state):
        try:
            for name, paths, cwd in [("", list(conf.get("tests", FAST)), tree), *addons.tests(state)]:   # each add-on's too
                if behind and (lost := workers.unseen(cwd, paths, tree, private, state, reads)):
                    what = W.named(f"{W.PLAIN} {W.HIDDEN_FOLDER if lost == cwd else W.HIDDEN_ADDON}", name, path=lost.name) if name \
                        else W.line(f"{W.PLAIN} " + W.HIDDEN_TESTS.format(path=lost.name))      # the path's last part, never the path
                    return "path hidden", [what, W.line(f"{W.PLAIN} {W.HIDDEN}")]
                if (t := go([sys.executable, "-m", "pytest", "-q", "-x", "--tb=line", *paths], cwd=cwd, tree=tree,
                            private=private, state=state, reads=reads)).returncode:
                    why = [W.line(f"{W.PLAIN} {W.no_paths(x)}") for x in FAILED.findall(t.stdout)[:1]]   # the first failure, in its words
                    if n := getattr(t, "limit", 0):                 # systemd ended it at its time limit (workers.Ran): said so
                        said = W.OF_ADDON_STOPPED, W.TESTS_STOPPED, W.TIME_LIMIT.format(n=n)
                    elif getattr(t, "word", "") == "oom-kill":       # the memory ceiling (workers.Ran's word, systemd's own)
                        said = W.OF_ADDON_MEMORY, W.TESTS_MEMORY, W.MEMORY_LIMIT.format(size=workers.MEMORY_MAX)
                    elif sig := signalled(t.returncode):            # the init's 128 plus the number of the signal that ended it
                        said = W.OF_ADDON_SIGNAL, W.TESTS_SIGNAL, W.SIGNAL_NAMED.format(n=int(sig), name=sig.name)
                    else:               # a plain failure with no failing test's line: its stderr's last line is the reason (an import failed)
                        why = why or [W.line(f"{W.PLAIN} {W.no_paths(x)}") for x in (t.stderr or "").strip().splitlines()[-1:]]
                        return "tests failed", [W.line(f"{W.PLAIN} {W.OF_ADDON.format(name=name) if name else W.TESTS_FAILED}"), *why, *off]
                    stop = W.named(f"{W.PLAIN} {said[0]}", name) if name else W.line(f"{W.PLAIN} {said[1]}")
                    return "tests failed", [stop, W.line(f"{W.PLAIN} {said[2]}"), *why, *off]
            held, rec = recalled((check or functools.partial(recall_check, go=go))(tree, private, state))   # the layer the daemon serves
        except workers.NoWall as e:
            return "no wall", [W.line(f"{W.PLAIN} {W.NO_WALL}"), W.line(f"{W.PLAIN} {W.no_paths(str(e))}")]
    return "" if held else "recall failed", [W.line(f"{W.DONE} {W.TESTS_PASSED}"), *off, *rec]


def signalled(code: int) -> signal.Signals | None:
    """The signal a check's code says ended its command (the init's own: 128 plus the signal's number), None for a code
    that is not 128 plus a real signal's number."""
    try:
        return signal.Signals(code - 128) if code > 128 else None
    except ValueError:
        return None


def check_step(private: Path, state: Path, *, sd: Systemd | None = None, systemd: Callable[[str], Systemd] = Systemd,
               proc: Path = Path("/proc"), wall: Check | None = None, check: Callable[[Path, Path, Path], dict[str, Any]] | None = None) -> int:
    """`yerk deploy --check`: the step alone, as a deploy runs it (step), on the daemon's tree and layer as a deploy finds them,
    the checkout as it stands: nothing moved, waited for or restarted, no ledger row, no card to the machine room; the step's
    card lines printed. 0 when all held, 1 when not (the example layer refused, as a deploy refuses it)."""
    taken = daemon_layer(state, sd, proc, systemd) if private.resolve() == EXAMPLE_PRIVATE.resolve() else None
    private, state = taken or (private, state)
    if private.resolve() == EXAMPLE_PRIVATE.resolve():
        print(words.line(f"{words.PLAIN} {words.NO_LAYER}"))
        return 1
    conf = dict(load_toml(private / "yerkd.toml").get("deploy", {})) if (private / "yerkd.toml").is_file() else {}
    name = str(conf.get("unit") or "") or ("" if sd else unit_of(state, proc, lambda u: systemd(u).show("MainPID")))
    unit = sd or (systemd(name) if name else None)
    outcome, lines = step(Path(conf.get("tree") or (unit.show("WorkingDirectory") if unit else "") or REPO), private, state, conf, wall, check)
    print("\n".join(lines))
    return 1 if outcome else 0


def recalled(r: dict[str, Any]) -> tuple[bool, list[str]]:
    """(held, the card's lines): every control hit, how many only through the meaning half; else the ones missed."""
    W = words
    if r.get("broke") or r.get("none"):
        return not r.get("broke"), [W.line(f"{W.PLAIN} {W.RECALL_BROKE if r.get('broke') else W.RECALL_NONE.format(why=r['none'])}")]
    said = W.RECALL.format(n=r["hit"], of=r["of"]) + (W.RECALL_BY.format(m=len(r["meaning"])) if r["meaning"] else "")
    missed = [W.named(f"{W.PLAIN} {W.MISSED}", ", ".join(r["missed"]))] if r["missed"] else []
    return not missed, [W.line(f"{W.PLAIN if missed else W.DONE} {said}"), *missed]


def prove(state: Path, sd: Systemd, ask: Ask, served: set[str], want: str, wait: float,
          sleep: Callable[[float], None], unit_file: str = "", index: str = "") -> tuple[bool, list[str]]:
    """Checked until all hold or `wait` seconds pass; a line per check, its colour first. After the move
    onto `unit_file`, the unit runs from that file as Type=notify (a transient one left loaded fails). With
    `index`, the running line wants yerk-index alive on that commit too: the new one, or its own when it was left running."""
    end = time.monotonic() + wait
    while True:
        s = ask(state) if status.alive(state) else None
        got = {r["room"] for r in (s or {}).get("rooms", [])}
        checks = [(sd.active(), words.PROOF_UP), (bool(s and s.get("connected")), words.PROOF_CONNECTED),
                  (s is not None, words.PROOF_STATUS), (bool(s and s.get("commit") == want) and (not index or indexed(state) == index),
                                                        words.PROOF_COMMIT.format(commit=want[:7])),
                  (served <= got, words.PROOF_ROOMS.format(n=len(served & got), of=len(served)))]
        if unit_file:
            checks.append((sd.show("FragmentPath") == unit_file and sd.show("Type") == "notify", words.PROOF_FILE))
        if (ok := all(c for c, _ in checks)) or time.monotonic() >= end:
            return ok, [words.line(f"{words.DONE if c else words.NOT_DONE} {say}") for c, say in checks]
        sleep(2.0)


def timers(tree: Path, home: Path, ctl: Callable[..., subprocess.CompletedProcess[str]] = systemctl) -> list[str]:
    """Each timer in the tree's units/ that systemd does not know (`is-enabled`: not-found) copied with its service into
    `home` as shipped (0600; a service file already there is kept), one daemon-reload, then `enable --now`: a card line
    each. Its comment once said to copy it by hand, and yerk-curate.timer never was (2026-10-24). One the owner installed
    and turned off stays off; the doctor names it."""
    names = sorted(p.name for p in (tree / "units").glob("*.timer"))
    new = [t for t, s in zip(names, ctl("is-enabled", *names).stdout.split() if names else []) if s == "not-found"]
    try:
        for f in (tree / "units" / x for t in new for x in (t, t.removesuffix(".timer") + ".service")):
            if f.is_file() and not (home / f.name).exists():
                home.mkdir(parents=True, exist_ok=True)
                write_private(home / f.name, f.read_bytes())
    except OSError as e:
        return [words.line(f"{words.NOT_DONE} timers not installed: {type(e).__name__}")]
    if new:
        ctl("daemon-reload")
    return [words.line(f"{words.NOT_DONE} {t} not enabled" if ctl("enable", "--now", t).returncode else f"{words.DONE} {t} installed, on")
            for t in new]


def cut(ledger: Ledger, opened: set[str], until: float) -> int:
    """The turns a restart cut: the rooms (each runs one at a time) with a person's message taken and not answered, open once
    it returned at `until` and received before then, and not one of `opened`, left open in a room with no turn running when
    the restart came (a row a crash or a dropped room left open long before is not this deploy's)."""
    return len({r["room"] for r in ledger.inbound_open() if r["sender"] != "yerk" and str(r["message_id"]) not in opened and r["received"] < until})


def run(private: Path, state: Path, ref: str = "", tests: bool = True, unit_file: bool = False, *,
        sd: Systemd | None = None, ask: Ask = status.ask, post: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        sleep: Callable[[float], None] = time.sleep, home: Path = USER_UNITS,
        systemd: Callable[[str], Systemd] = Systemd, proc: Path = Path("/proc"),
        check: Callable[[Path, Path, Path], dict[str, Any]] | None = None,
        ctl: Callable[..., subprocess.CompletedProcess[str]] = systemctl, wall: Check | None = None) -> int:
    """0 deployed and proven, and then each timer in units/ not installed yet installed and on (timers); 1 rolled back or
    not deployed (the card says which and why); 2 the rollback failed or never ran, so the daemon may run a commit no proof
    passed (the morning diff says it again); 130 stopped by Ctrl-C, SIGTERM or SIGHUP, and rolled back or nothing stopped. The
    checks run on a copy of the target (copied) and the checkout moves onto it at the restart (onto), so the old daemon runs
    over new files only from that move to its exit, which comes next: a turn running then is cut and taken up again."""
    taken = daemon_layer(state, sd, proc, systemd) if private.resolve() == EXAMPLE_PRIVATE.resolve() else None
    private, state = taken or (private, state)        # no --private, no $YERK_PRIVATE: the layer the daemon serves
    conf = dict(load_toml(private / "yerkd.toml").get("deploy", {})) if (private / "yerkd.toml").is_file() else {}
    W, ledger = words, Ledger(state / "ledger.sqlite")
    named = str(conf.get("unit") or "")
    found = "" if named or sd else unit_of(state, proc, lambda u: systemd(u).show("MainPID"))
    ix = unit_of(state, proc, lambda u: systemd(u).show("MainPID"), "memory/index.json", (b"yerk_ai.memindex",))
    was = ask(state) if status.alive(state) else None
    if (example := private.resolve() == EXAMPLE_PRIVATE.resolve()) or not (sd or named or found):   # refused before anything is touched
        reason = W.line(f"{W.PLAIN} {W.NO_LAYER if example else W.NO_UNIT}")
        ledger.deploy(kind="deploy", unit="", before=str((was or {}).get("commit") or ""), after="", outcome="refused", cut=0, note=reason)
        return say(private, state, [W.line(f"{W.NOT_DONE} {W.NOT_DEPLOYED}"), reason], post)
    sd = sd or systemd(named or found)
    swept(state)                                        # a copy a deploy killed outright left
    tree = Path(conf.get("tree") or sd.show("WorkingDirectory") or REPO)
    cap, wait = float(conf.get("cap_minutes", 60)) * 60, float(conf.get("proof_seconds", 60))
    before = str((was or {}).get("commit") or head(tree))
    served = {r["room"] for r in was.get("rooms", [])} if was else configured(private)
    card: list[str] = []
    moved: dict[str, Any] = {}
    unit = [W.line(f"{W.PLAIN} {W.THE_DAEMONS}")] if taken else []
    unit += [W.named(f"{W.PLAIN} {W.UNIT_FOUND}", found)] if found else []
    row: dict[str, int] = {}                            # kind: its row, once settle wrote it before the restart
    stopped: list[BaseException] = []                   # a Ctrl-C, SIGTERM or SIGHUP caught on the way

    def tell(lines: list[str], code: int = 1) -> int:
        return say(private, state, [*lines[:1], *unit, *lines[1:]], post, code)

    def ledgered(kind: str, **cols: Any) -> list[str]:
        """The row written, or set again once settle wrote it; a failed write is a stderr line and a card
        line, never a traceback that skips the rollback or the card."""
        try:
            row[kind] = ledger.deploy(row.get(kind, 0), kind=kind, unit=sd.unit, **cols)
            return []
        except Exception as e:
            warn(f"deploy: the {kind} row was not written: {fault(e)}")
            return [W.line(f"{W.NOT_DONE} {W.NO_ROW.format(kind=kind)}")]

    def no(outcome: str, *why: str, after: str = "") -> int:
        lost = ledgered("deploy", before=before, after=after, outcome=outcome, cut=0, note="; ".join(why))
        return tell([W.line(f"{W.NOT_DONE} {W.NOT_DEPLOYED}"), *why, *lost], 130 if stopped else 1)

    def settle(kind: str, want: str, came_from: str, restart: Callable[[], Any],
               first: Callable[[], list[str]] | None = None) -> tuple[bool, list[str], str]:
        """Wait out a memory index rebuild (or the cap), then the restart and the proof: (proven, why it never restarted,
        the outcome). The row is written before the restart (outcome "begun", so even a SIGKILL leaves
        one the morning diff names; a deploy whose row cannot be written never restarts) and set again
        after the proof. A fault, Ctrl-C, SIGTERM or SIGHUP from the wait to the proof is never a
        traceback: once the daemon may be stopped or moved (a restart begun, the move past its stop) it
        is the outcome "fault", its line where the checks go, and the way back runs; before that, a
        reason and nothing stopped. `first`, a deploy's (onto: the checkout looked at again, then moved onto the target), runs
        after the row and before the restart: a reason it returns is the outcome "refused", and a fault in it stops nothing.
        The cut is counted only once the restart returned."""
        end = time.monotonic() + cap
        n, ok, outcome, begun, counted = 0, False, "", False, False
        lines: list[str] = []
        lost: list[str] = []
        over: list[str] = []                            # a room's copy in flight, the restart went over it
        turns: set[str] = set()                         # the rooms in a turn when it came: their open messages are its to cut
        index = ""                                      # the commit the proof wants yerk-index on, when there is one
        try:
            with interruptible():
                while not (q := quiet(state, ask, blind_ok=kind == "rollback", over=over, turns=turns))[0]:
                    if time.monotonic() >= end:
                        return False, [W.line(f"{W.PLAIN} {W.WAITED.format(span=W.span(cap))}"), q[1]], "gave up"
                    sleep(5.0)
                opened = {str(r["message_id"]) for r in ledger.inbound_open() if r["room"] not in turns}   # not this restart's
                if kind == "deploy":                    # no row, no restart
                    row[kind] = ledger.deploy(kind=kind, unit=sd.unit, before=came_from, after=want, outcome="begun")
                else:                                   # a rollback runs with or without its row
                    lost = ledgered(kind, before=came_from, after=want, outcome="begun")
                if first and (refused := first()):
                    return False, refused, "refused"
                begun = True
                restart()
                if ix and not (index := stays(state, private, tree)):   # yerk-index next, on the same code (it ran an older
                    index = want                        # mentions.py for 4 h, 2026-10-20), unless nothing it runs on moved
                    systemd(ix).restart()
                n, counted = cut(ledger, opened, time.time()), True
                ok, lines = prove(state, sd, ask, served, want, wait, sleep, moved.get("file", "") if kind == "deploy" else "", index)
        except BaseException as e:                      # KeyboardInterrupt too: the way back runs, then exit 130
            if not isinstance(e, Exception):
                stopped.append(e)
            if not begun or kind == "deploy" and unit_file and not moved.get("stopped"):   # nothing stopped
                if kind == "deploy":
                    if moved.get("file"):
                        with contextlib.suppress(OSError):
                            os.rename(moved["file"], moved["file"] + ".failed")
                    moved.clear()
                return False, [W.line(f"{W.PLAIN} {fault(e)}"), W.line(f"{W.PLAIN} {W.NOTHING_STOPPED}")], "fault"
            lines, outcome = [W.line(f"{W.NOT_DONE} {fault(e)}")], "fault"
        said = (W.CUT.format(n=n) if n else W.NO_CUT) if counted else W.NOT_COUNTED    # a cut reply is picked up: never a fault
        card.extend(lines + [f"{W.PLAIN if counted else W.NOT_DONE} {said}"] + over)   # whole: past a phone's line it wraps there
        outcome = outcome or ("proven" if ok else "proof failed")
        card.extend(lost + ledgered(kind, before=came_from, after=want, outcome=outcome, cut=n if counted else None,
                                    proof="; ".join(lines)))
        return ok, [], outcome

    try:
        target = git(tree, "rev-parse", f"{ref or 'HEAD'}^{{commit}}")
    except subprocess.CalledProcessError:
        return no("refused", W.line(f"{W.PLAIN} {W.NO_REF.format(ref=ref)}"))
    if git(tree, "status", "--porcelain", "--untracked-files=no"):
        return no("refused", W.line(f"{W.PLAIN} {W.DIRTY}"), after=target)
    on, found = branch(tree), head(tree)              # the checkout as found: it moves at the restart, while it still is
    if not ahead(tree, before, target):
        return no("refused", W.line(f"{W.PLAIN} {W.NO_FF.format(ref=target[:7], commit=before[:7])}"), after=target)
    if on and not ahead(tree, found, target):
        return no("refused", W.named(f"{W.PLAIN} {W.NOT_AHEAD}", on, ref=target[:7]), after=target)
    to, v = schema(tree, target), ledger.version()  # the layout the target migrates the ledger to, and the ledger's own
    if to is not None and to < v:                     # the new daemon would refuse the ledger at its start
        return no("refused", W.line(f"{W.PLAIN} {W.LEDGER_OLDER.format(v=v, n=to)}"), after=target)
    raises = to is None or to > v                     # the new daemon migrates the ledger at its start: a copy is kept first
    outcome, tested = "", [W.line(f"{W.PLAIN} {W.TESTS_SKIPPED}")]
    if tests:                                         # on a copy of the target, never in the daemon's checkout
        try:
            with copied(tree, target, state) as copy:
                outcome, tested = step(copy, private, state, conf, wall, check)
                if not outcome:                       # the last days' real calls asked of both versions: a line, never a stop
                    tested += replay.said(private, state, conf, tree, before, target, copy, wall)
        except NoCopy as e:
            return no("no copy", W.line(f"{W.PLAIN} {W.NO_COPY.format(commit=target[:7])}"), W.line(f"{W.PLAIN} {e}"), after=target)
    if outcome:                                       # the fast tests, each add-on's and the live controls, behind the wall
        return no(outcome, *tested, after=target)
    where = [] if on else [W.line(f"{W.PLAIN} {W.DETACHED.format(commit=target[:7])}")]
    shifted: list[str] = []                           # the checkout's move begun: a way out that stopped nothing puts it back
    made: list[dict[str, Any]] = []                   # the ledger's copy this deploy kept (keep)

    def onto() -> list[str]:
        """The restart's first half: the checkout looked at again (on the branch and commit found, no tracked file changed),
        else the reason nothing moves or restarts; on a deploy that raises the ledger's layout, the ledger's copy kept (keep),
        else the reason; then moved onto the target, so the unit reads its file there."""
        if (branch(tree), head(tree)) != (on, found):
            return [W.line(f"{W.PLAIN} {W.TREE_MOVED}")]
        if git(tree, "status", "--porcelain", "--untracked-files=no"):
            return [W.line(f"{W.PLAIN} {W.DIRTY}")]
        if raises:                                    # before the move: a copy not made or not sound moves nothing
            try:
                made.append(keep(ledger, state, {"version": v, "to": to, "target": target, "before": before, "on": on, "unit": sd.unit}))
            except Exception as e:
                return [W.line(f"{W.PLAIN} {W.NO_LEDGER_COPY}"), W.line(f"{W.PLAIN} {fault(e)}")]
            unit.append(W.line(f"{W.PLAIN} " + (W.LEDGER_COPY.format(old=v, new=to) if to is not None else W.LEDGER_COPY_UNREAD)))
        shifted.append(target)
        move(tree, on, target)
        return []
    ok, why, outcome = settle("deploy", target, before, (lambda: sd.move(tree, home, moved)) if unit_file else sd.restart, onto)
    if why:                                           # nothing was stopped: a checkout the restart moved goes back
        if shifted and (branch(tree), head(tree)) != (on, found):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                move(tree, on, found)
        return no(outcome, *why, *tested, after=target)
    if ok:                                            # the proven commit's timers: one units/ has and the box does not, on
        if not made:                                  # a copy an earlier deploy kept: a later build runs proven, it goes
            shutil.rmtree(state / KEPT, ignore_errors=True)
        return tell([W.line(f"{W.DONE} {W.DEPLOYED.format(commit=target[:7])}"), *tested, *card, *where, *timers(tree, home, ctl)], 0)
    first = [W.line(f"{W.NOT_DONE} {(W.BROKE_OFF if outcome == 'fault' else W.FAILED_PROOF).format(commit=target[:7])}"), *tested, *card]
    card.clear()
    risen = True                                      # a number that cannot be read: nothing is restarted onto it
    with contextlib.suppress(sqlite3.Error):
        risen = ledger.version() > MIGRATIONS[-1][0]
    if risen:                                         # the old build would refuse the ledger at each start, every five seconds
        facts = kept(state) if made else None         # this deploy's own copy, never one an earlier deploy kept
        if facts and (n := since(state, facts["marks"])) is not None and not n[0]:   # nothing since the copy: the way back
            mine: dict[str, Any] = {}
            with contextlib.suppress(sqlite3.Error):   # a deploys table the migration changed: the way back runs all the same
                mine = ledger._first("SELECT outcome, cut, proof FROM deploys WHERE id = ?", (row.get("deploy", 0),)) or {}
            ledger.close()
            try:
                home_ok, lines = way_back(state, tree, sd, facts, ask, served, wait, sleep, n,
                                      (lambda: sd.back(moved)) if moved.get("stopped") else None, ix, systemd)
            except BaseException as e:                # the unit stays stopped: `yerk deploy --ledger-back` finishes it
                return tell([*first, W.line(f"{W.NOT_DONE} {W.ROLLBACK_NEVER.format(commit=before[:7])}"),
                             W.line(f"{W.NOT_DONE} {fault(e)}"), W.line(f"{W.PLAIN} {W.LEDGER_HOW}")], 2)
            lost = logged(state, row["deploy"], **mine) if mine else []   # the copy holds the deploy's row as begun
            return tell([*first, *lines, *lost], (130 if stopped else 1) if home_ok else 2)
        n = since(state, facts["marks"]) if facts else None
        lost = ledgered("rollback", before=target, after=before, outcome="ledger kept", cut=0,
                        note=counted(n) if facts else "no copy kept")
        ways = [*said(facts, n), W.line(f"{W.PLAIN} {W.LEDGER_HOW}")] if facts else [W.line(f"{W.PLAIN} {W.NO_KEPT}")]
        return tell([*first, W.line(f"{W.NOT_DONE} {W.ROLLBACK_NEVER.format(commit=before[:7])}"),
                     W.line(f"{W.PLAIN} {W.LEDGER_AHEAD}"), *ways, *lost, *where], 2)

    def restart_before() -> bool:
        move(tree, on, before)                        # the checkout moves back only when the restart comes
        return sd.back(moved) if moved.get("stopped") else sd.restart()
    back, why, how = settle("rollback", before, target, restart_before)
    if why:                                           # held to the cap, or a fault first: the daemon and the checkout stay on the target
        lost = ledgered("rollback", before=target, after=before, outcome=how, cut=0, note="; ".join(why))
        return tell([*first, W.line(f"{W.NOT_DONE} {W.ROLLBACK_NEVER.format(commit=before[:7])}"), *why, *lost, *where], 2)
    return tell([*first, W.line(f"{W.DONE if back else W.NOT_DONE} "
                                f"{(W.ROLLED_BACK if back else W.ROLLBACK_FAILED).format(commit=before[:7])}"),
                 *card, *moved_back(tree, on, target)], (130 if stopped else 1) if back else 2)


def say(private: Path, state: Path, lines: list[str], post: Callable[[dict[str, Any]], dict[str, Any]] | None, code: int = 1) -> int:
    """The card to the machine room through the running yerkd, and always to the terminal."""
    text = "\n".join(lines)
    with contextlib.suppress(OSError):                # a terminal closed under it: the machine room still gets it
        print(text)
    if (machine := [n for n, c in rooms(private).items() if c.get("role") == "machine"]):
        req = {"machine": {"room": machine[0], "text": text, "key": f"deploy-{int(time.time())}"}}
        try:
            out = (post or (lambda p: jobs.post_control(state, p, 60)))(req)
        except (OSError, ValueError) as e:
            out = {"ok": False, "error": type(e).__name__}
        if not out.get("ok"):
            warn(f"deploy: the card did not reach {machine[0]}: {out.get('error')}")
    return code


def way_back(state: Path, tree: Path, sd: Systemd, facts: dict[str, Any], ask: Ask, served: set[str], wait: float,
         sleep: Callable[[float], None], n: tuple[int, str, int] | None, start: Callable[[], Any] | None = None, ix: str = "",
         systemd: Callable[[str], Systemd] = Systemd) -> tuple[bool, list[str]]:
    """The way back to the kept copy, in an order no kill leaves without a whole ledger to put in place: the unit stopped (a
    restart loop ends with it); the copy copied beside the ledger as ledger.sqlite.back, synced, first; the newer ledger with
    its -wal and -shm set aside, never deleted; the .back renamed into place; the checkout onto the copy's `before` (its
    branch when it had one); only then the unit started (`start`, else sd's) and yerk-index, and the proof wanting `before`;
    the rollback row in the restored ledger. Each caller has closed its own connection first. A cut leaves the unit stopped,
    and the next run finishes it: with no ledger in place, a .back the same as the copy is renamed in (else copied again).
    Returns (proven, the card's lines)."""
    W, live, kept_copy = words, state / "ledger.sqlite", state / KEPT / "before.sqlite"
    spare = live.with_name("ledger.sqlite.back")
    if not sd.stop():
        raise OSError("the unit did not stop")
    if live.exists() or not (spare.is_file() and filecmp.cmp(spare, kept_copy, shallow=False)):
        beside(kept_copy, spare)
    set_aside(state)
    os.replace(spare, live)
    move(tree, str(facts.get("on") or ""), str(facts["before"]))
    (start or sd.start)()
    if ix:
        systemd(ix).restart()
    ok, proof = prove(state, sd, ask, served, str(facts["before"]), wait, sleep, index=str(facts["before"]) if ix else "")
    lost = logged(state, kind="rollback", unit=sd.unit, before=facts["target"], after=facts["before"], outcome="proven" if ok
                  else "proof failed", proof="; ".join(proof), note=f"ledger back to its copy; {counted(n)}")
    return ok, [W.line(f"{W.DONE if ok else W.NOT_DONE} {(W.ROLLED_BACK if ok else W.ROLLBACK_FAILED).format(commit=facts['before'][:7])}"),
                W.line(f"{W.PLAIN} {W.LEDGER_BACK.format(at=stamp(float(facts['at'])))}"), W.line(f"{W.PLAIN} {W.LEDGER_ASIDE}"),
                *([] if ok else proof), *lost, *moved_back(tree, str(facts.get("on") or ""), str(facts["target"]))]


def counted(n: tuple[int, str, int] | None) -> str:
    """A row's note on the rows since the copy."""
    return "rows since the copy unknown" if n is None else f"{n[0]} rows since the copy"


def ledger_back(private: Path, state: Path, dry: bool = False, force: bool = False, *, sd: Systemd | None = None,
                ask: Ask = status.ask, post: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
                sleep: Callable[[float], None] = time.sleep, systemd: Callable[[str], Systemd] = Systemd,
                proc: Path = Path("/proc")) -> int:
    """`yerk deploy --ledger-back`: the ledger copy a deploy that changed its layout kept, put back with the commit the daemon
    ran before it (way_back). Refused with no copy kept, and with the daemon's tree on neither the copy's target nor its before (a
    way back cut part way); it says the rows written since the copy first, and with any, or a count it cannot make, does
    nothing more without `force`. `dry` says what it would do and changes nothing. 0 dry, 1 back and proven or refused, 2
    its proof failed or it was cut (run it again: it finishes)."""
    W = words
    taken = daemon_layer(state, sd, proc, systemd) if private.resolve() == EXAMPLE_PRIVATE.resolve() else None
    private, state = taken or (private, state)
    if private.resolve() == EXAMPLE_PRIVATE.resolve():  # as a deploy: the proof wants the rooms the daemon serves
        return say(private, state, [W.line(f"{W.NOT_DONE} {W.NO_LAYER}")], post)
    if not (facts := kept(state)):
        return say(private, state, [W.line(f"{W.NOT_DONE} {W.NO_KEPT}")], post)
    conf = dict(load_toml(private / "yerkd.toml").get("deploy", {})) if (private / "yerkd.toml").is_file() else {}
    name = str(conf.get("unit") or "") or ("" if sd else unit_of(state, proc, lambda u: systemd(u).show("MainPID"))) or str(facts.get("unit") or "")
    sd = sd or systemd(name)
    tree = Path(conf.get("tree") or sd.show("WorkingDirectory") or REPO)
    if head(tree) not in (facts["target"], facts["before"]):
        return say(private, state, [W.line(f"{W.NOT_DONE} {W.TREE_MOVED}")], post)
    if git(tree, "status", "--porcelain", "--untracked-files=no"):   # refused before the stop: the move back would fail
        return say(private, state, [W.line(f"{W.NOT_DONE} {W.DIRTY}")], post)
    lines = said(facts, n := since(state, facts["marks"]))
    if (n is None or n[0]) and not force:
        return say(private, state, [*lines, W.line(f"{W.NOT_DONE} {W.NOT_FORCED}")], post)
    if dry:
        return say(private, state, [*lines, W.line(f"{W.PLAIN} {W.WOULD_BACK.format(at=stamp(float(facts['at'])))}")], post, 0)
    was = ask(state) if status.alive(state) else None
    served = {r["room"] for r in was.get("rooms", [])} if was else configured(private)
    ix = unit_of(state, proc, lambda u: systemd(u).show("MainPID"), "memory/index.json", (b"yerk_ai.memindex",))
    try:
        ok, out = way_back(state, tree, sd, facts, ask, served, float(conf.get("proof_seconds", 60)), sleep, n, ix=ix, systemd=systemd)
    except BaseException as e:                          # the unit stays stopped: run again, it finishes
        return say(private, state, [*lines, W.line(f"{W.NOT_DONE} {fault(e)}"), W.line(f"{W.PLAIN} {W.LEDGER_HOW}")], post, 2)
    return say(private, state, [*lines, *out], post, 1 if ok else 2)
