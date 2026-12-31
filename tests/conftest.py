"""Shared setup pytest applies to every test, chiefly stand-ins so that no test reads or acts on the machine it runs on. Every test's
systemd has every timer it is asked about enabled: the doctor's timer check never reads the box's own (a test of that check gives its
own fake). Every test's box is on no tailnet: the page's default address is never the box's own tailnet one (a test of it gives its
own). Every test's box is no Windows PC: no page is placed on the owner's real screen by Windows' own PowerShell (a test of the placing
gives its own stand-in). Every test's meter reading finds no bwrap: the example layer's first account is Claude Code's default folder,
which on a box in use holds transcripts, and the box's own bwrap never runs over them (a test of the hiding gives its own stand-in).
Every test's ability finds each program its `programs` names, a stand-in in a folder made once: no state line reads which programs the
box has (a test of the lookup gives its own folder). No test starts the box's own sweep, which a worker's start does with the workers'
disk nearly full (a test of that start gives its own systemd). No test writes or removes a job's timer of whoever runs it (no_timers). No test
starts the real Claude Code: one that names none of its own gets a program that starts nothing, and is red for it (no_claude). Every
test's hand runs as the test's own child, never a unit of the box's
systemd (Hands below): it outlives the daemon object as a unit outlives yerkd, and any still running ends with the test. Every test's
yerkd was handed no memory group: none is made for a room in the box's own cgroup tree (tests/test_cgroups.py makes up a tree). No test
ends before the turns and the copies its rooms still run (rooms_over): what one says goes into no other test's output. No test leaves
a process of its rooms' engines behind (engines_over). Every test's sweep and doctor ask who holds a file open of a process list with
this run alone in it (a_process_list_of_its_own), so the suite is as green behind a unit's signal wall as outside it. No loop a test made
says, once the test is over, that a task of it was destroyed while pending (loops_over): that goes into no other test's log."""
import ast
import asyncio
import atexit
import contextlib
import functools
import gc
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import weakref
from pathlib import Path
from types import SimpleNamespace

import pytest

from yerk_ai import abilities, cgroups, deploy, doctor, engine, handoff, jobs, ledger, memindex, memory, retention, science, scope, usage, workers
from yerk_ai.channels import discord, page
from yerk_ai.config import REPO


# a worker's hidden home ([workers] home, 2026-11-24): the default state folder is there only as the empty read-only folder
# systemd makes for the unit's binds (0755), so a command run without --state cannot make it 0700 (config.state_dir); the
# tests that run one skip there, and nowhere else (an open unit's read-only state folder is 0700 already)
STATE_DEFAULT = Path(os.environ.get("XDG_STATE_HOME", "~/.local/state")).expanduser() / "yerk"
state_read_only = pytest.mark.skipif(not os.environ.get("YERK_STATE") and STATE_DEFAULT.is_dir() and bool(STATE_DEFAULT.stat().st_mode & 0o077)
                                     and not os.access(STATE_DEFAULT, os.W_OK),
                                     reason="the default state folder is read-only and not 0700 here (a worker's hidden home)")


@pytest.fixture(autouse=True)
def descriptors():
    """A test that leaves its ledgers to the garbage collector holds their files until it runs, and Python 3.14's runs late:
    2026-11-24 the suite peaked at 981 open files on main under the 1,024 a unit has (the box's CI, the pull request gate, a
    worker's own), and a few more tests anywhere failed whichever ones came next. Past half of that, it is run."""
    yield
    try:
        many = len(os.listdir("/proc/self/fd")) > 500
    except OSError:                                      # no /proc (not Linux): nothing to count, and the limit is a Linux unit's
        many = False
    if many:
        gc.collect()


LATE = "Task was destroyed but it is pending!"     # asyncio's words, as the collector takes a task nobody finished; an exception nobody read is an error's only trace, and is said


@contextlib.contextmanager
def loops_quiet():
    """Around a test: each event loop made inside, in any thread, and still there as this ends no longer says LATE; the rest it says as before,
    to the handler it had. Inside, nothing is changed: no loop is held, so one the collector takes there says what it says."""
    made, real = [], asyncio.BaseEventLoop.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        made.append(weakref.ref(self))
    asyncio.BaseEventLoop.__init__ = init
    try:
        yield
    finally:
        asyncio.BaseEventLoop.__init__ = real
        for loop in filter(None, [ref() for ref in made]):
            loop.set_exception_handler(functools.partial(not_late, loop.get_exception_handler()))


def not_late(said, loop, context):
    if str(context.get("message", "")) != LATE:
        said(loop, context) if said else loop.default_exception_handler(context)


@pytest.fixture(autouse=True)
def loops_over():
    """A task a test leaves pending on a loop it stopped is said by asyncio, as an error in the log, when the garbage collector takes it, and
    Python 3.14's runs late: it turned the suite red three times in the last week of 2026, each time inside a test that reads its own log and
    left none. Ten tests leave such tasks (counted 2026-12-31: a side question out as its yerkd is killed, and nine of card edits asleep in the
    second between two edits), so it is held here and not in each. Said of a loop whose test is over, it is in whichever test runs then, so it
    is said in none (loops_quiet); a test still reads what its own loops say while it runs, and what else a loop says is said always."""
    with loops_quiet():
        yield


# what stands in place of Claude Code (no_claude): beside it, a line for each start, the test's name, or the folder of a child that was not told it
NO_CLAUDE = """#!/bin/sh
{ printf '%s\\n' "${PYTEST_CURRENT_TEST:-$PWD}" >> "${0%/*}/asked"; } 2> /dev/null
echo "a test reached for the real Claude Code: nothing was started (tests/conftest.py, no_claude)" >&2
exit 1
"""


@pytest.fixture(scope="session", autouse=True)
def no_claude():
    """No test starts the real Claude Code, whatever the shell the suite is run from holds: on 2026-12-26 twelve tests, run by hand outside the
    checks' wall, held whole sessions on the login of whoever ran them. A program that starts nothing stands in YERK_CLAUDE, and as `claude` first on
    the PATH for a child whose environment has no YERK_CLAUDE (a job's script). For the whole run, a module's own fixtures too, and never taken back:
    a thread that outlives the run finds it still, which it would not in pytest's own temp folder, gone at a green run's end. `asked` is its record;
    `shell`, what the two were."""
    d, shell = Path(tempfile.mkdtemp(prefix="no-claude-")), {k: os.environ.get(k) for k in ("YERK_CLAUDE", "PATH")}
    atexit.register(lambda mine: os.getpid() == mine and shutil.rmtree(d, ignore_errors=True), os.getpid())     # never as a forked child ends
    (d / "claude").write_text(NO_CLAUDE)
    (d / "claude").chmod(0o755)
    os.environ.update(YERK_CLAUDE=str(d / "claude"), PATH=f"{d}{os.pathsep}{shell['PATH'] or os.defpath}")
    return SimpleNamespace(asked=d / "asked", shell=shell)


@pytest.fixture(autouse=True)
def names_its_claude(no_claude, request, monkeypatch):
    """A test that reached no_claude's program is red by its name: a turn it thinks was answered was not. One names its own in YERK_CLAUDE, as
    fake_claude.py, which answers as Claude Code does. A test marked live, in a run that asks for those, gets what its shell holds."""
    if request.node.get_closest_marker("live") and os.environ.get("YERK_LIVE") == "1":
        for k, v in no_claude.shell.items():
            monkeypatch.delenv(k) if v is None else monkeypatch.setenv(k, v)
    yield
    if no_claude.asked.exists():
        asked = no_claude.asked.read_text().splitlines()
        no_claude.asked.unlink()
        pytest.fail(f"reached for the real Claude Code, which no test starts: {', '.join(dict.fromkeys(asked))}. Name a stand-in in YERK_CLAUDE "
                    "(tests/fake_claude.py answers as Claude Code does)", pytrace=False)


@pytest.fixture(autouse=True)
def engines_over(monkeypatch, names_its_claude):
    """Each Claude Code process (its stand-in) that a test's engines started ends with the test: a room keeps its own for the next message,
    and past the test nothing else ends it. Of a whole run 64 to 96 stood at a time, 1 GB. Killed and not closed, so nothing is
    written or let go of behind the test. rooms_over asks for this one, so that the turns are over first, and this
    one for names_its_claude, which reads what was started once nothing of the test runs any more."""
    mine, real = [], engine.RoomProcess._open

    def opened(self, *a, **k):
        mine.append(self)
        return real(self, *a, **k)
    monkeypatch.setattr(engine.RoomProcess, "_open", opened)
    yield
    for p in [rp.proc for rp in mine if rp.proc and rp.proc.poll() is None]:
        p.kill()
        p.wait()


ROOMS_OVER = 30                                          # seconds a room's turn may run on past its test


@pytest.fixture(autouse=True)
def rooms_over(monkeypatch, engines_over):
    """A turn, a copy or a side question a test's room still runs as the test ends is waited for (ROOMS_OVER) before the test's patches
    are taken off, and one that runs on past that is the test's own failure, by its name. Each goes on in a thread of its own, and what it
    says would stand in the output of whichever test comes next. `monkeypatch` is asked for so that this ends first, the stand-in for
    Claude Code still in place, and `engines_over`, which asks for `names_its_claude`, so that a turn that starts late is still
    read as this test's."""
    before = set(threading.enumerate())
    yield
    end = time.monotonic() + ROOMS_OVER
    mine = [t for t in threading.enumerate() if t not in before and t.name.startswith(("room-", "compact-", "precompact-", "side-"))]
    for t in mine:
        t.join(max(end - time.monotonic(), 0))
    assert not (left := sorted(t.name for t in mine if t.is_alive())), f"left running by the test: {', '.join(left)}"


@pytest.fixture
def end_turn(tmp_path, monkeypatch):
    """A turn whose line says SLOW or CHATTY stays open in the stand-in for Claude Code until the test calls this (FAKE_CLAUDE_SLOW): what is
    done while the turn runs has all the time it takes, and nobody waits out a clock. Every such turn after that ends at once."""
    f = tmp_path / "turn-ends"
    monkeypatch.setenv("FAKE_CLAUDE_SLOW", str(f))
    yield f.touch
    f.touch()                                            # a failed test's turn ends too, before rooms_over waits for it


@pytest.fixture
def end_compaction(tmp_path, monkeypatch):
    """The same of a compaction, the room's own or a copy's (FAKE_CLAUDE_COMPACT_SLOW): it runs on until the test calls this."""
    f = tmp_path / "compaction-ends"
    monkeypatch.setenv("FAKE_CLAUDE_COMPACT_SLOW", str(f))
    yield f.touch
    f.touch()


@pytest.fixture(scope="session", autouse=True)
def ledgers_ready_made(tmp_path_factory):
    """A test's new ledger is a copy of one that Ledger made first, once for each shape a test gives it (SCHEMA, ADDED, INDEXES, MIGRATIONS), and is then
    opened by the same code as any ledger that is there. Making one is fifty columns added one by one and two waits for the disk: 4,600 tests
    of a whole run made theirs, an eighth of all their time. `migrated` says what the making ran, as it does of a ledger made on the spot, and
    its log is one begun already, as such a ledger's is: the first row of a log that is new waits for the disk once more."""
    top, real, made = tmp_path_factory.mktemp("ledgers"), ledger.Ledger.__init__, {}

    def blank():
        if (shape := repr((ledger.SCHEMA, ledger.ADDED, ledger.INDEXES, ledger.MIGRATIONS))) not in made:
            real(first := ledger.Ledger.__new__(ledger.Ledger), at := top / f"{len(made)}.sqlite")
            first.checkpoint()
            first.db.execute(f"PRAGMA user_version = {first.version()}")
            made[shape] = at.read_bytes(), Path(f"{at}-wal").read_bytes(), first.migrated
            first.close()
        return made[shape]

    def init(self, path):
        if os.path.lexists(path):
            return real(self, path)
        body, log, ran = blank()
        new = f"{path}.{os.getpid()}-{threading.get_ident()}"
        with contextlib.suppress(OSError):               # a folder that is not there or takes no file: Ledger's own words for it, below
            for at, what in ((f"{path}-wal", log), (new, body)):
                with open(os.open(at, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644), "wb") as f:   # the mode SQLite makes one with
                    f.write(what)
            try:
                os.link(new, path)                       # there whole or not at all, for a thread that opens the same one now
            finally:
                os.unlink(new)
        real(self, path)
        self.migrated = self.migrated or list(ran)
    blank()                                              # the code's own shape, before a test has put anything in its place
    ledger.Ledger.__init__ = init
    yield real
    ledger.Ledger.__init__ = real


@pytest.fixture(autouse=True)
def inboxes_let_go():
    """The upload inboxes a test's installs put on record (memory.INBOXES) go with it. Whose a memory file is, is asked of each one there, and
    by the end of a run thousands stood there: one page's class took 50 ms."""
    table, before = memory.INBOXES, dict(memory.INBOXES)
    yield
    table.clear()
    table.update(before)


@pytest.fixture(scope="session", autouse=True)
def this_commit():
    """The commit this checkout is on, which every daemon asks git for as it starts, is asked once: no test moves it."""
    real, commit = deploy.head, deploy.head(REPO)
    deploy.head = lambda tree: commit if tree == REPO else real(tree)
    yield
    deploy.head = real


@pytest.fixture(scope="session", autouse=True)
def code_read_once():
    """What yerk-index runs on (memindex.runs_on) is told from the syntax of eleven modules of the package, near a second of work each time: the
    same text is parsed, walked and written out once a process. A module whose text a test changed is read as the new text it is."""
    real, once = (memindex.ast, memindex.uses), functools.lru_cache(maxsize=8192)
    memindex.ast = SimpleNamespace(**{**vars(ast), "parse": functools.lru_cache(maxsize=32)(ast.parse), "dump": once(ast.dump)})
    memindex.uses = once(memindex.uses)
    yield
    memindex.ast, memindex.uses = real


def pytest_configure():
    """No collector until the tests are collected: what that makes is kept, and it was walked again and again, an eighth of the time it took."""
    gc.disable()


def pytest_collection_finish():
    """What the imports and the collection made stays to the end of the run: the collector no longer walks it, which was most of what a pass took."""
    gc.enable()
    gc.collect()
    gc.freeze()


@pytest.fixture(autouse=True)
def timers_enabled(monkeypatch):
    monkeypatch.setattr(doctor, "systemctl", lambda *a, **k: subprocess.CompletedProcess(a, 0, "enabled\n" * (len(a) - 1), ""))


@pytest.fixture(autouse=True)
def no_sweep(monkeypatch):
    real = workers.systemctl
    monkeypatch.setattr(workers, "systemctl", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", "") if "yerk-retention.service" in a else real(*a, **k))


@pytest.fixture(autouse=True)
def no_timers(monkeypatch):
    """A test that forgets its stand-in for jobs.Systemd fails and changes nothing: one put the timers of a made-up jobs file in the place of the
    137 of whoever ran it (2026-12-26). Nor are theirs counted beside a test's empty jobs file (jobs.unfit): it finds none of them."""
    own, real, run, ours = jobs.Systemd().folder, jobs.systemctl, subprocess.run, jobs.Systemd.ours
    monkeypatch.setattr(jobs.Systemd, "ours", lambda self: ours(self) if self.folder != own else [])

    def kept(name):
        fn = getattr(jobs.Systemd, name)
        return lambda self, unit, *a: fn(self, unit, *a) if self.folder != own else pytest.fail(f"a test would {name} {unit}, a timer of this machine")
    for name in ("write", "remove"):
        monkeypatch.setattr(jobs.Systemd, name, kept(name))
    monkeypatch.setattr(jobs, "systemctl", lambda *a, **k: real(*a, **k) if a[0].startswith(("is-", "list-", "show")) or subprocess.run is not run else pytest.fail(
        f"a test would ask this machine for systemctl --user {' '.join(a)}"))


@pytest.fixture(autouse=True)
def a_kernel_with_the_wall(monkeypatch):
    """Yerk's own look at this kernel's signal wall (scope.walled: the doctor's line, an open worker's, a room's note) answers yes in
    every test, so each reads the same on a machine whose kernel has none; test_scope.py asks the kernel itself."""
    monkeypatch.setattr(scope, "walled", lambda: True)


@pytest.fixture(scope="session")
def this_run(tmp_path_factory):
    """A process list with this run's own process alone in it, each entry the kernel's own."""
    at = tmp_path_factory.mktemp("proc")
    for name in ("self", str(os.getpid())):
        (at / name).symlink_to(f"/proc/{name}")
    return at


@pytest.fixture(autouse=True)
def a_process_list_of_its_own(monkeypatch, this_run):
    """Who holds a file open (retention.held, which the sweep and the doctor's mend ask) is asked of `this_run` where a test gives no list, never of
    the machine's: what else runs here is no part of a test, and from behind a unit's wall, where an open worker runs its gate, it is refused."""
    real = retention.held
    monkeypatch.setattr(retention, "held", lambda proc=retention.PROC: real(this_run if proc == Path("/proc") else proc))


@pytest.fixture(autouse=True)
def no_groups(monkeypatch):
    monkeypatch.setattr(cgroups, "OWN", Path("/nonexistent/cgroup"))


@pytest.fixture(autouse=True)
def no_tailnet(monkeypatch):
    monkeypatch.setattr(page, "tailnet", lambda: "")


@pytest.fixture(autouse=True)
def no_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(page, "wsl", lambda: False)
    monkeypatch.setattr(page, "POWERSHELL", str(tmp_path / "no-powershell"))


@pytest.fixture(autouse=True)
def no_bwrap(monkeypatch, tmp_path):
    monkeypatch.setattr(usage, "BWRAP", str(tmp_path / "no-bwrap"))


@pytest.fixture(autouse=True)
def no_openclaw_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENCLAW_CONFIG_PATH", str(tmp_path / "no-openclaw.json"))   # no test reads the box's own OpenClaw setup


@pytest.fixture(autouse=True)
def answered_at_once(monkeypatch):
    """A slash command or a tap is answered in one piece in every test, however little of a processor the test gets: one that runs past QUICK, a
    second on the wall, is deferred first and its answer comes as another. A test of that sets a QUICK of its own."""
    monkeypatch.setattr(discord, "QUICK", 60.0)


@pytest.fixture(autouse=True)
def no_uv(monkeypatch, tmp_path):
    monkeypatch.setattr(science, "UV", str(tmp_path / "no-uv"))     # no test builds the rooms' Python from the network


@pytest.fixture(scope="session")
def programs_here(tmp_path_factory):
    """A folder with a stand-in executable for each program an entry's `programs` names (abilities.absent)."""
    d = tmp_path_factory.mktemp("programs")
    for name in {p for ab in abilities.manifest().values() for x in ab.get("programs", []) for p in str(x).split("|")}:
        (d / name).write_text("#!/bin/sh\nexit 0\n")
        (d / name).chmod(0o755)
    return d


@pytest.fixture(autouse=True)
def every_program(monkeypatch, programs_here):
    monkeypatch.setattr(abilities, "daemon_path", lambda state: str(programs_here))


class Hands:
    """handoff.Units in a test: a hand's unit is the test's own child in a session of its own, kept by its unit's name (`procs`) on
    the class, so a second daemon object on the same state finds it running as the next start finds a unit."""
    procs: dict[str, subprocess.Popen] = {}

    async def start(self, unit, argv, cap):
        Hands.procs[unit] = subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True)
        return ""

    async def running(self):
        return {u for u, p in Hands.procs.items() if p.poll() is None}

    @staticmethod
    def kill(p):
        """A unit's end as systemd's: its process and the command it started (a session of its own), each group killed. Its process first: with
        the command gone before it, it had time on a busy machine to write that one's end as an answer."""
        kids = []
        for d in Path("/proc").iterdir():
            with contextlib.suppress(OSError, ValueError, IndexError):
                if d.name.isdigit() and int((d / "stat").read_text().rsplit(")", 1)[1].split()[1]) == p.pid:
                    kids.append(int(d.name))
        for pid in [p.pid, *kids]:
            with contextlib.suppress(OSError):
                os.killpg(pid, signal.SIGKILL)
        with contextlib.suppress(Exception):
            p.wait(5)


@pytest.fixture(autouse=True)
def no_units(monkeypatch):
    monkeypatch.setattr(handoff.Units, "start", Hands.start)
    monkeypatch.setattr(handoff.Units, "running", Hands.running)
    monkeypatch.setattr(handoff.Units, "procs", Hands.procs, raising=False)
    monkeypatch.setattr(handoff.Units, "kill", Hands.kill, raising=False)
    yield
    for p in Hands.procs.values():
        Hands.kill(p)
    Hands.procs.clear()
