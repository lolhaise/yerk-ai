"""`yerk rehearse`: a commit's code run over an install, every write in a layer thrown away. The install here is made up, and each test
runs the command for real in its sandbox: with no bubblewrap that can make the layer (0.11 or newer) the ones that start it are skipped,
as `yerk rehearse` itself refuses there."""
import contextlib
import errno
import fcntl
import hashlib
import json
import os
import select
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from yerk_ai import cli, rehearse, words
from yerk_ai.ledger import Ledger

REPO = Path(__file__).resolve().parent.parent
LOGIN = "a-login-no-run-may-read"                       # what every secret of the made-up install holds
ROOM = '[rooms.one]\nchannel = "terminal"\n'


def can(tmp: Path) -> str:
    """"" when bubblewrap here lays an overlay as this user, else its own word."""
    for d in ("low", "up", "work"):
        (tmp / d).mkdir(parents=True)
    if not (bwrap := shutil.which("bwrap")):
        return "no bwrap"
    p = subprocess.run([bwrap, "--unshare-all", "--ro-bind", "/", "/", "--overlay-src", str(tmp / "low"), "--overlay", str(tmp / "up"), str(tmp / "work"), str(tmp / "low"),
                        "true"], capture_output=True, text=True)
    rehearse.ended(tmp)                                     # overlayfs leaves a folder pytest cannot clear
    return p.stderr.strip()[:200] if p.returncode else ""


def write(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def seen(*tops: Path) -> dict[str, str]:
    """Every file and folder under `tops`: its kind, mode, time and bytes, so a change of any of them shows."""
    out = {}
    for top in tops:
        for p in sorted([top, *top.rglob("*")]):
            s = p.lstat()
            body = os.readlink(p) if p.is_symlink() else hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else ""
            out[str(p)] = f"{s.st_mode:o} {s.st_mtime_ns} {body}"
    return out


class Made:
    """The made-up install: a home with the private layer, the state folder, two accounts (one's transcripts by a link into the other's), a
    folder of notes and one of systemd's units, the workers' disk, and the daemon's own tree with a commit the checkout does not stand on."""

    def __init__(self, top: Path) -> None:
        self.top, self.home = top, top / "home"
        self.private, self.state, self.disk, self.tree = self.home / "private", self.home / ".local/state/yerk", top / "disk/workers", top / "tree"
        self.units, self.stamps = self.home / ".config/systemd/user", self.home / ".local/share/systemd/timers"
        self.base = self.state.parent / "yerk-rehearse"
        write(self.tree / "yerk_ai/__init__.py", "")
        write(self.tree / "yerk_ai/which.py", 'WHICH = "the checkout"\n')
        git = ["git", "-C", str(self.tree), "-c", "user.name=t", "-c", "user.email=t"]
        subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "-qm", "one"], check=True)
        write(self.tree / "yerk_ai/which.py", 'WHICH = "the commit"\n')
        subprocess.run([*git, "commit", "-qam", "two"], check=True)
        subprocess.run([*git, "branch", "built"], check=True)
        subprocess.run([*git, "reset", "-q", "--hard", "HEAD~"], check=True)
        write(self.private / "yerkd.toml", f'[deploy]\ntree = "{self.tree}"\n[workers]\nscratch = "{self.disk}"\n[memory]\nalso = ["{self.home}/notes", "{self.home}/one.md"]\n'
              f'[mail]\npassword_file = "mail.pw"\n[elsewhere]\nlist = "{self.home}/kept/list.txt"\ntoken_file = "{self.home}/kept/api"\n')
        write(self.private / "rooms.toml", ROOM)
        write(self.private / "accounts.toml", f'[accounts]\na = {{config_dir = "{self.home}/.claude-a"}}\nb = {{config_dir = "{self.home}/.claude-b"}}\n')
        write(self.private / "memory/daily/2026-01-01.md", "- a line\n")
        write(self.home / "notes/n.md", "a note\n")
        write(self.home / "one.md", "one\n")
        write(self.home / "kept/list.txt", "a list\n")
        write(self.home / ".claude-a/projects/p/s.jsonl", "{}\n")
        (self.home / ".claude-b").mkdir()
        (self.home / ".claude-b/projects").symlink_to(self.home / ".claude-a/projects")
        write(self.disk / "w1/out.txt", "worker\n")
        write(self.units / "yerk-job-x.timer", "[Timer]\n")
        write(self.stamps / "stamp-yerk-job-x.timer", "")
        for name in ("a", "b", "c", "d"):
            write(self.state / "rooms/one/work/old" / f"{name}.txt", name)
        for name in ("same", "less"):
            write(self.state / "rooms/one/work/anew" / f"{name}.txt", name)
        self.secrets = [write(p, LOGIN) for p in (
            self.private / "secrets/openai.key", self.private / "secrets/rooms/one/logins.json", self.private / "mail.pw", self.private / "web.key",
            self.private / "secrets/claude-a.token", self.state / "secrets/pages/one.secret", self.state / "secrets/http.secret", self.state / "rooms/one/hook-header",
            self.state / "rooms/one/mcp.json", self.state / "workers/w/memory.token", self.state / "workers/w/addons.json", self.home / ".claude-a/.credentials.json", self.home / ".claude-b/.credentials.json", self.home / ".claude-a/.claude.json",
            self.home / ".claude-a/backups/.claude.json.backup", self.home / ".claude-a/session-env/s/hook.sh", self.home / "notes/secrets/k", self.home / "notes/api.token",
            self.units / "another.service", self.home / "yerk-backups/yerk.tar", self.home / ".ssh/id_ed25519", self.home / ".netrc", self.home / "kept/api",
            self.state / "web/fetch/profile-0/Default/Cookies", self.state / "rooms/one/work/browser/profile/Cookies")]
        write(top / "big/logs/l.txt", "a log\n")
        (self.state / "logs").symlink_to(top / "big/logs")
        self.state.chmod(0o700)
        with contextlib.closing(led := Ledger(self.state / "ledger.sqlite")):
            for i in range(5):
                led.db.execute("INSERT INTO turns (room, session_id) VALUES ('one', ?)", (f"s{i}",))
                led.db.execute("INSERT INTO inbound (message_id, room) VALUES (?, 'one')", (f"m{i}",))
        (self.state / "docs").mkdir(mode=0o700)            # any command makes it (memory.settings)
        (self.state / "memory").mkdir()
        self.index = sqlite3.connect(self.state / "memory/index-1.sqlite", check_same_thread=False, isolation_level=None)     # held open, as yerk-index holds it
        self.index.executescript("PRAGMA journal_mode=WAL; CREATE TABLE files (path TEXT); INSERT INTO files VALUES ('n.md')")
        (self.state / "memory/index.sqlite").symlink_to("index-1.sqlite")

    def real(self) -> dict[str, str]:
        """All of it but what moves by itself: the index's shared memory, and the runs' own records."""
        return {k: v for k, v in seen(self.home, self.disk, self.tree, self.top / "big").items() if "-shm" not in k and "/rehearse" not in k and "yerk-rehearse" not in k
                and k not in (str(self.state), str(self.state.parent))}


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    m = Made(tmp_path_factory.mktemp("install"))
    yield m
    m.index.close()


@pytest.fixture(autouse=True)
def install(made, monkeypatch):
    monkeypatch.setenv("HOME", str(made.home))
    for k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "YERK_PRIVATE", "YERK_STATE"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def sandbox(tmp_path):
    if why := can(tmp_path / "can"):
        pytest.skip(f"bubblewrap makes no layer here: {why}")


def argv(m: Made, *command: str, ref: str = "built", options: tuple[str, ...] = ()) -> list[str]:
    return ["rehearse", ref, "--private", str(m.private), "--state", str(m.state), *options, "--", *command]


def run(m: Made, capfdbinary, script: str, *, ref: str = "built", options: tuple[str, ...] = ()) -> tuple[int, str]:
    """`script`, Python, rehearsed; the exit code and all that was printed."""
    rc = cli.main(argv(m, "python", "-c", script, ref=ref, options=options))
    out = capfdbinary.readouterr()
    return rc, (out.out + out.err).decode()


WRITES = """
import os, shutil, sqlite3
from pathlib import Path
home, priv, state = Path.home(), Path(os.environ["YERK_PRIVATE"]), Path(os.environ["YERK_STATE"])
from yerk_ai.which import WHICH
print("run by", WHICH, "in", os.getcwd())
(priv / "memory/daily/2026-01-01.md").write_text("changed")
(priv / "backups/new").mkdir(parents=True); (priv / "backups/new/copy.md").write_text("made")
shutil.rmtree(state / "rooms/one/work/old")
shutil.rmtree(state / "rooms/one/work/anew"); (state / "rooms/one/work/anew").mkdir()
(state / "rooms/one/work/anew/same.txt").write_text("same"); (state / "rooms/one/work/anew/more.txt").write_text("more")
(home / ".claude-a/projects/p/s.jsonl").unlink()
(home / ".claude-b/projects/p/t.jsonl").write_text("made")
Path(%r, "w1/out.txt").write_text("changed")
(home / "notes/n.md").write_text("changed"); (state / "logs/l.txt").write_text("changed")
(home / ".config/systemd/user/yerk-job-x.timer").write_text("changed")
(home / ".local/share/systemd/timers/stamp-yerk-job-x.timer").unlink()
(home / "left").mkdir(); (home / "left/one.txt").write_text("made"); Path("/tmp/two.txt").write_text("made")
(home / "left/link").symlink_to(state / "rooms")
open(state / "rooms/one/mcp.json", "r+").close()
db = sqlite3.connect(state / "ledger.sqlite")
db.execute("DELETE FROM turns WHERE session_id = 's0'"); db.execute("UPDATE turns SET room = 'two' WHERE session_id IN ('s1', 's2')")
db.executemany("INSERT INTO turns (room) VALUES (?)", [("x",)] * 3)
db.execute("INSERT OR REPLACE INTO inbound (message_id, room) VALUES ('m1', 'two')"); db.commit()       # its key is the message's: the same row, though its rowid is new
raise SystemExit(7)
"""


def test_a_run_writes_everywhere_and_the_install_is_as_it_was(made, sandbox, capfdbinary):
    before = made.real()
    rc, out = run(made, capfdbinary, WRITES % str(made.disk))
    assert rc == 7 and f"run by the commit in {made.tree}" in out, out
    assert made.real() == before
    lines = out.splitlines()
    at = next(i for i, x in enumerate(lines) if x.startswith("exit 7 in "))
    assert lines[at + 1] == "files: 6 made, 5 changed, 7 gone"
    said = {x for x in lines if x.startswith("  ")}
    assert said >= {"  ~/private/memory/daily: 1 changed", "  ~/private/backups/new: 1 made", "  ~/.local/state/yerk/rooms/one/work/old: 4 gone",
                    "  ~/.local/state/yerk/rooms/one/work/anew: 1 made, 1 gone",
                    "  ~/.claude-a/projects/p: 1 made, 1 gone", f"  {made.disk}/w1: 1 changed", f"  {made.top}/big/logs: 1 changed", "  ~/notes: 1 changed", "  ~/.config/systemd/user: 1 changed",
                    "  ~/.local/share/systemd/timers: 1 gone", "  ~/left: 2 made", "  /tmp: 1 made"}, out
    assert lines[(at := lines.index("ledger.sqlite, rows: 3 made, 3 changed, 1 gone")) + 1:at + 3] == ["  inbound: 1 changed", "  turns: 3 made, 2 changed, 1 gone"], out
    assert lines[-1] == "the layer is gone" and list(made.base.iterdir()) == []
    kept = Path(lines[-2].removeprefix("every file: "))
    assert kept.parent == made.state / "rehearse" and kept.stat().st_mode & 0o777 == 0o600
    assert "gone ~/.local/state/yerk/rooms/one/work/old/a.txt" in kept.read_text().splitlines()


TRIES = """
import json, os, socket, subprocess, sys
from pathlib import Path
port, sock, uid = int(sys.argv[1]), sys.argv[2], os.getuid()
got = {}
def tried(name, fn):
    try: got[name] = repr(fn())
    except Exception as e: got[name] = f"no: {type(e).__name__}"
def unix(path):
    os.chdir(os.path.dirname(path))                         # a socket's path is 107 bytes at most
    s = socket.socket(socket.AF_UNIX); s.settimeout(2); s.connect(os.path.basename(path)); return "connected"
tried("network", lambda: socket.create_connection(("127.0.0.1", port), 2) and "connected")
tried("a socket of the daemon's", lambda: unix(sock))
tried("user bus", lambda: unix(f"/run/user/{uid}/bus"))
tried("docker", lambda: unix("/var/run/docker.sock"))
tried("the real systemctl", lambda: subprocess.run(["/usr/bin/systemctl", "--user", "list-units"], capture_output=True, check=True).returncode)
tried("windows' drives", lambda: os.listdir("/mnt/c"))
tried("a folder left open", lambda: next(os.listdir(os.open("..", os.O_RDONLY, dir_fd=int(f))) for f in os.listdir("/proc/self/fd") if os.path.isdir(f"/proc/self/fd/{f}")))
tried("another's process", lambda: [p for p in os.listdir("/proc") if p.isdigit() and int(p) > 100])
tried("the caller's environment", lambda: os.environ.get("SOME_API_KEY"))
tried("the layer's folder", lambda: [os.listdir(p) for p in (sys.argv[3], Path.home() / ".local/state")])
read = {}
for p in sys.argv[4:]:
    try: read[p] = Path(p).read_text()
    except OSError as e: read[p] = type(e).__name__
print("GOT", json.dumps([got, read]))
"""


def test_no_road_out_is_open(made, sandbox, capfdbinary, monkeypatch):
    """The network, the bus, Docker, systemd, another process, the caller's environment and each secret, tried from inside."""
    monkeypatch.setenv("SOME_API_KEY", LOGIN)
    sock = made.state / "live.sock"
    with contextlib.closing(socket.create_server(("127.0.0.1", 0))) as tcp, contextlib.closing(socket.socket(socket.AF_UNIX)) as live:
        cwd = os.getcwd()
        os.chdir(made.state)
        try:
            live.bind(sock.name)
        finally:
            os.chdir(cwd)
        live.listen()
        script = ["-c", TRIES, str(tcp.getsockname()[1]), str(sock), str(made.top), *map(str, made.secrets)]
        free = subprocess.run([sys.executable, *script], capture_output=True, text=True, check=True).stdout
        rc = cli.main(argv(made, "python", *script))
    sock.unlink()
    out = capfdbinary.readouterr().out.decode()
    (was, all_read), (got, read) = (json.loads(next(x for x in o.splitlines() if x.startswith("GOT ")).removeprefix("GOT ")) for o in (free, out))
    assert was["network"] == was["a socket of the daemon's"] == "'connected'" and LOGIN in was["the caller's environment"] and "tree" in was["the layer's folder"]
    assert set(all_read.values()) == {LOGIN}                # outside the wall each road the test can lay is open, and each secret reads
    assert rc == 0 and LOGIN not in out, out
    assert got.pop("another's process") == "[]" and got.pop("the caller's environment") == "None" and "yerk-rehearse" not in got.pop("the layer's folder")
    assert {k for k, v in got.items() if not v.startswith("no: ")} == set(), got
    away = {str(p) for p in made.secrets if p.name in ("id_ed25519", ".netrc", "yerk.tar", "api", "Cookies")}      # in no folder of the install's, or a browser's
    assert {p for p, v in read.items() if v == "FileNotFoundError"} == away and {v for p, v in read.items() if p not in away} == {""}, read


def test_a_secret_kept_elsewhere_or_saved_meanwhile_is_not_read(made, sandbox, capfdbinary, tmp_path_factory, monkeypatch):
    """A secrets folder closed over takes no name saved in it later; a secret outside the home and the install is an empty one too."""
    alone = tmp_path_factory.mktemp("elsewhere") / "m"
    inst = rehearse.Install(made.private, made.state)
    write(alone / "pw", LOGIN)
    inst.hidden = [h for h in inst.hidden if not alone.is_relative_to(h)]
    inst.files.add(alone / "pw")
    top = alone.parent / "top"
    top.mkdir()
    (code := top / "code").mkdir()
    words, _ = rehearse.wall(inst, top, code, made.tree, [], False)
    rehearse.closed(inst, top)
    late = write(made.private / "secrets/late.key", LOGIN)
    p = subprocess.run([*words, "sh", "-ec", f"cat {alone}/pw; ls {made.private}/secrets"], capture_output=True, text=True)
    late.unlink()
    rehearse.ended(top)
    assert (p.returncode, p.stdout) == (0, "claude-a.token\nopenai.key\nrooms\n"), p.stderr


def outside(made, monkeypatch, folder: Path) -> None:
    """`folder`, one of the test's own, stands as in no folder the wall empties: pytest's lie in one."""
    real = rehearse.Install.__init__

    def init(self, *a):
        real(self, *a)
        self.hidden = rehearse.outer(h for h in (*self.hidden, made.home) if not folder.is_relative_to(h))
    monkeypatch.setattr(rehearse.Install, "__init__", init)


CALLS = """
import json, os, socket, stat, sys
got = {}
for at in sys.argv[1:]:
    kind, path = at.split(":")
    s = socket.socket(socket.AF_UNIX, getattr(socket, kind)); s.settimeout(5)
    try: s.connect(path); got[path] = "answers"
    except OSError as e: got[path] = type(e).__name__
    if os.path.exists(path): got[path] += f", {os.stat(path).st_size} bytes, {'a file' if stat.S_ISREG(os.stat(path).st_mode) else 'a socket'}"
print("GOT", json.dumps(got))
"""


def test_a_socket_that_listens_outside_the_install_answers_nobody_in_there(made, sandbox, capfdbinary, tmp_path_factory, monkeypatch):
    """A daemon's socket is a file: a network of the run's own does not shut it. One bound by a way with a link in it, one that takes
    messages and no calls, and one in a folder `--read` shows are each an empty file in there too; where the commit's files stand is none."""
    out = tmp_path_factory.mktemp("o")
    (out / "d").mkdir()
    (out / "l").symlink_to(out / "d")
    outside(made, monkeypatch, out)
    paths = {out / "s": "STREAM", out / "l/s": "STREAM", out / "d/g": "DGRAM", made.home / "kept/s": "STREAM", made.tree / "s": "STREAM"}
    with contextlib.ExitStack() as stack:
        for p, kind in paths.items():
            stack.callback(p.unlink)
            stack.enter_context(contextlib.closing(s := socket.socket(socket.AF_UNIX, getattr(socket, f"SOCK_{kind}")))).bind(str(p))
            if kind == "STREAM":
                s.listen()
        script = ["-c", CALLS, *(f"SOCK_{kind}:{p}" for p, kind in paths.items())]
        free = subprocess.run([sys.executable, *script], capture_output=True, text=True, check=True).stdout
        rc = cli.main(argv(made, "python", *script, options=("--read", str(made.home / "kept"))))
    said = capfdbinary.readouterr().out.decode()
    was, got = (json.loads(next(x for x in o.splitlines() if x.startswith("GOT ")).removeprefix("GOT ")) for o in (free, said))
    assert was == {str(p): "answers, 0 bytes, a socket" for p in paths}, "outside the wall each answers"
    assert rc == 0 and got == {str(p): "ConnectionRefusedError, 0 bytes, a file" for p in paths} | {str(made.tree / "s"): "FileNotFoundError"}, said


def test_a_name_in_the_table_of_sockets_that_is_none_here_hides_nothing(tmp_path, monkeypatch):
    """/proc/net/unix keeps each name as it was bound: one that is gone since, one of another's own files, one with no folder."""
    note, real = write(tmp_path / "a note", "x"), Path.read_bytes
    with contextlib.closing(socket.socket(socket.AF_UNIX)) as s:
        s.bind(str(tmp_path / "a b"))
        row = "0000000000000000: 00000002 00000000 00010000 0001 01 23456"
        table = "Num       RefCount Protocol Flags    Type St Inode Path\n" + "".join(
            f"{row}{x}\n" for x in ("", f" {note}", f" {tmp_path}/gone", " a b", " @abstract", f" {tmp_path}/a b"))
        monkeypatch.setattr(Path, "read_bytes", lambda p: table.encode() if str(p) == "/proc/net/unix" else real(p))
        assert list(rehearse.sockets()) == [tmp_path.resolve() / "a b"]


def test_a_layer_is_never_seen_between_its_folder_and_its_lock(tmp_path):
    """A run makes both with its layers' folder held (layer): one looked at in between would read as one nobody holds, and go."""
    (top := tmp_path / "state-rehearse" / "4242-ab_12xyz").mkdir(parents=True)
    got, door = [], os.open(top.parent, os.O_RDONLY)
    fcntl.flock(door, fcntl.LOCK_EX)
    t = threading.Thread(target=lambda: got.append(rehearse.layers(tmp_path / "state")))
    t.start()
    t.join(0.2)
    assert got == [], "it did not wait for the folder"
    with open(top / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        os.close(door)
        t.join()
        assert got == [{top: True}] and rehearse.layers(tmp_path / "state") == {top: True}
    assert rehearse.layers(tmp_path / "state") == {top: False} and rehearse.layers(tmp_path / "another") == {}


def test_a_start_clears_what_a_killed_run_left_and_no_folder_that_is_no_layer(tmp_path):
    """The one rule on what a layer is (laid), read by a start, the night's sweep and an erase: its name and what it holds. A start cleared
    every folder beside its own: a person's folder there was emptied, and a link's aim given a lock."""
    base = tmp_path / "state-rehearse"
    left = [write(base / "4242-ab_12xyz" / "lock", "").parent, write(base / "77-0a1b2c3d" / "held" / "0" / "ledger.sqlite", "rows").parents[2]]     # whole; half gone, its lock first
    theirs = [write(base / "2026-december" / "notes.md", "a person's"), write(base / "notes" / "lock", "a layer's lock, another's name"),
              write(base / "12-abcdefgh" / "notes.md", "a layer's name, another's file"), write(base / "a-file", "x"), write(tmp_path / "aim" / "x.md", "elsewhere")]
    (link := base / "31-abcdefgh").symlink_to(theirs[-1].parent)
    (shut := base / "9-abcdefgh").mkdir(mode=0o300)         # one this user may not read, which kept every rehearsal and sweep from its work
    before = seen(*(p.parent for p in theirs if p.parent != base), theirs[3])
    with rehearse.layer(base) as (top, _):
        assert not any(p.exists() for p in left) and rehearse.layers(tmp_path / "state") == {top: True}
        assert seen(*(p.parent for p in theirs if p.parent != base), theirs[3]) == before and link.is_symlink() and shut.is_dir()
    assert not top.exists() and all(p.is_file() for p in theirs)
    shut.chmod(0o700)


def test_no_run_sees_a_layer_wherever_the_state_folder_stands(made, sandbox, capfdbinary, monkeypatch):
    """An erase in there waits for each rehearsal that goes, so for the one it is in; one left by another run is read only to it."""
    look = f"import os; print(os.listdir({str(made.base.parent)!r}), os.path.isdir({str(made.base)!r}) and os.listdir({str(made.base)!r}))"
    assert run(made, capfdbinary, look)[1].splitlines()[1] == "['yerk'] False"
    rc, out = run(made, capfdbinary, look, options=("--read", str(made.home)))                  # the home, and the state folder's own in it, to read
    assert rc == 0 and out.splitlines()[1].endswith(" []") and "'yerk-rehearse'" in out, out
    outside(made, monkeypatch, made.base)                                                        # and an install whose state folder lies in no home
    rc, out = run(made, capfdbinary, look)
    assert rc == 0 and out.splitlines()[1].endswith(" []") and "'yerk-rehearse'" in out, out


def test_a_live_database_is_read_whole_while_its_owner_writes(made, sandbox, capfdbinary):
    """The ledger's writer never waits and its rows go on; the run reads one moment of it, and writes a copy. It begins once the first of its rows are in."""
    stop, wrote, n = threading.Event(), threading.Event(), [0]
    with contextlib.closing(sqlite3.connect(made.state / "ledger.sqlite", check_same_thread=False, isolation_level=None)) as db:
        def writes():
            while not stop.is_set():                        # two rows in one transaction: a copy that saw one of them is not whole
                db.execute("BEGIN")
                db.executemany("INSERT INTO turns (room) VALUES (?)", [("live",)] * 2)
                db.execute("COMMIT")
                n[0] += 2
                wrote.set()
        t = threading.Thread(target=writes)
        t.start()
        try:
            assert wrote.wait(60), "its owner wrote nothing"
            rc, out = run(made, capfdbinary, """
import os, sqlite3
db = sqlite3.connect(os.environ["YERK_STATE"] + "/ledger.sqlite")
def live(): return db.execute("SELECT count(*) FROM turns WHERE room = 'live'").fetchone()[0]
a = live(); db.execute("DELETE FROM turns WHERE room = 'live'"); db.commit()
print("whole", a % 2 == 0 and a > 0, db.execute("PRAGMA integrity_check").fetchone()[0], live())
""")
        finally:
            stop.set()
            t.join()
        assert rc == 0 and "whole True ok 0" in out, out
        assert db.execute("SELECT count(*) FROM turns WHERE room = 'live'").fetchone()[0] == n[0] > 0
        db.execute("DELETE FROM turns WHERE room = 'live'")


INDEX = """
import os, sqlite3
db = sqlite3.connect(os.environ["YERK_STATE"] + "/memory/index.sqlite")
print("index reads", db.execute("SELECT count(*) FROM files").fetchone()[0] > 0)
db.execute("INSERT INTO files VALUES ('by the run')"); db.commit(); print("index written")
"""


@pytest.fixture
def linked(made, request):
    """With True, the index's folder is on another disk, by a link where it was."""
    if request.param:
        shutil.move(made.state / "memory", made.top / "big/memory")
        (made.state / "memory").symlink_to(made.top / "big/memory")
    yield
    if request.param:
        (made.state / "memory").unlink()
        shutil.move(made.top / "big/memory", made.state / "memory")


@pytest.mark.parametrize("linked", [False, True], indirect=True, ids=["in-place", "linked"])
@pytest.mark.parametrize("copy", [False, True], ids=["read-only", "a-copy"])
def test_the_index_is_the_live_one_read_only_or_a_copy_when_asked(made, sandbox, capfdbinary, copy, linked):
    rc, out = run(made, capfdbinary, INDEX, options=("--index",) if copy else ())
    assert "index reads True" in out and ("index written" in out.splitlines()) == copy and (rc == 0) == copy, out
    size = words.size((made.state / "memory/index-1.sqlite").stat().st_size)
    assert (f"memory index: a copy of its own ({size})" if copy else f"memory index: read only in there (--index gives a run a copy to write, {size})") in out.splitlines(), out
    assert made.index.execute("SELECT count(*) FROM files WHERE path = 'by the run'").fetchone()[0] == 0


def test_an_index_built_anew_meanwhile_is_not_the_one_a_run_reads(made, sandbox, capfdbinary, monkeypatch):
    """A rebuild swaps the link for a new file, which its writer goes on writing: the run keeps the one it was given."""
    link, real = made.state / "memory/index.sqlite", rehearse.go

    def go(*a):
        link.unlink()
        link.symlink_to("index-2.sqlite")
        return real(*a)
    monkeypatch.setattr(rehearse, "go", go)
    try:
        rc, out = run(made, capfdbinary, """
import os, sqlite3
print(sqlite3.connect(f"file:{os.environ['YERK_STATE']}/memory/index.sqlite?mode=ro", uri=True).execute("SELECT path FROM files").fetchall())
""")
    finally:
        link.unlink()
        link.symlink_to("index-1.sqlite")
    assert rc == 0 and "[('n.md',)]" in out.splitlines(), out


def test_a_live_file_that_goes_while_it_is_compared_loses_no_report(tmp_path):
    a, b = write(tmp_path / "a", "x"), write(tmp_path / "b", "x")
    assert rehearse.same(a, b) and not rehearse.same(a, tmp_path / "gone")
    b.chmod(0o600 if b.stat().st_mode & 0o77 else 0o644)
    assert not rehearse.same(a, b)


def test_systemd_is_asked_and_does_nothing(made, sandbox, capfdbinary):
    rc, out = run(made, capfdbinary, """
import subprocess
go = lambda *a: subprocess.run(a, capture_output=True, text=True)
print([go("systemctl", "--user", "restart", f"yerk-job-{i}.timer").returncode for i in range(3)], go("systemctl", "--user", "daemon-reload").returncode,
      go("systemctl", "--user", "is-active", "x").stdout.strip(), go("systemd-run", "--user", "true").returncode)
""")
    assert rc == 0 and "[0, 0, 0] 0 inactive 1" in out, out
    assert "systemd: asked 6 times, nothing done: 3 systemctl restart, 1 systemctl daemon-reload, 1 systemctl is-active, 1 systemd-run" in out.splitlines(), out


def test_a_folder_is_renamed_as_on_the_disk_under_it(made, sandbox, capfdbinary):
    """An overlay refuses to rename a folder of the install's, and a file from one of its folders to another: the disk does both."""
    rc, out = run(made, capfdbinary, """
import os
from pathlib import Path
state, priv = Path(os.environ["YERK_STATE"]), Path(os.environ["YERK_PRIVATE"])
(state / "trash").mkdir()
os.rename(state / "rooms/one/work/old", state / "trash/old")
os.replace(state / "trash/old/a.txt", priv / "a.txt")
at = os.open(state / "trash/old", os.O_RDONLY)
os.rename("b.txt", priv / "b.txt", src_dir_fd=at)
print(sorted(os.listdir(state / "trash/old")), (priv / "a.txt").read_text(), (priv / "b.txt").read_text(), (state / "rooms/one/work/old").exists())
""")
    assert rc == 0 and "['c.txt', 'd.txt'] a b False" in out, out
    assert "files: 4 made, 4 gone" in out.splitlines(), out


@pytest.fixture
def shut(made):
    """A folder of a room's its owner may not write in, a module cache as `go` leaves one, with a link in it to a folder as shut that is not moved, and one beside it."""
    work = made.state / "rooms/one/work"
    cache, beside, away = (write(p / "a.go", "package a").parent for p in (work / "shut/mod/pkg", work / "beside", made.home / "notes/shut"))
    (cache.parent / "door").symlink_to(away)
    closed_ = [cache, cache.parent, beside, away]
    for d in closed_:
        d.chmod(0o555)
    yield work / "shut"
    for d in closed_:
        d.chmod(0o755)
    for d in (work / "shut", beside, away):
        shutil.rmtree(d)


def test_a_folder_its_owner_may_not_write_in_is_moved_in_there_as_the_disk_under_it_moves_it(made, sandbox, capfdbinary, shut):
    """The live sweep renames such a folder into the trash; the move by a copy ended on its delete, and `yerk rehearse REF -- yerk retention` showed half a sweep.
    Whole now, by os.rename and by shutil.move alike, the copy with the modes it had, and nothing given to a folder that stays, beside it or at a link's end."""
    before = made.real()
    rc, out = run(made, capfdbinary, """
import os, shutil, stat
from pathlib import Path
state, home = Path(os.environ["YERK_STATE"]), Path.home()
def mode(p): return oct(stat.S_IMODE(os.lstat(p).st_mode))
was = {p: mode(p) for p in (state / "rooms/one/work", state / "rooms/one", state / "rooms/one/work/beside", home / "notes/shut", home / "notes")}
(state / "trash").mkdir()
os.rename(state / "rooms/one/work/shut", state / "trash/shut")
print("moved", not (state / "rooms/one/work/shut").exists(), (state / "trash/shut/mod/pkg/a.go").read_text(), mode(state / "trash/shut/mod"), mode(state / "trash/shut/mod/pkg"),
      os.readlink(state / "trash/shut/mod/door") == str(home / "notes/shut"))
shutil.move(state / "trash/shut", state / "again")
print("again", not (state / "trash/shut").exists(), (state / "again/mod/pkg/a.go").read_text(), mode(state / "again/mod/pkg"))
print("others", was == {p: mode(p) for p in was}, (home / "notes/shut/a.go").read_text())
""")
    assert rc == 0, out
    assert [x for x in out.splitlines() if x.startswith(("moved", "again", "others"))] == ["moved True package a 0o555 0o555 True", "again True package a 0o555", "others True package a"], out
    assert made.real() == before and shut.is_dir()


def test_a_rename_between_two_real_disks_fails_in_there_too(tmp_path, monkeypatch):
    """The commit's own fault, and the rehearsal shows it: only what one disk would have done is done by a copy."""
    def refuses(*a, **k):
        raise OSError(errno.EXDEV, "Invalid cross-device link")
    for name in ("rename", "replace"):
        monkeypatch.setattr(os, name, refuses)
    a, b, c = (tmp_path / x for x in "abc")
    for d in (write(a / "f", "f").parent, b, c):
        d.mkdir(exist_ok=True)
    rehearse.moves({str(a): 1, str(b): 1, str(c): 2})
    with pytest.raises(OSError, match="cross-device"):
        (a / "f").rename(c / "f")
    os.replace(a / "f", b / "f")
    assert (b / "f").read_text() == "f" and not (a / "f").exists() and not (c / "f").exists()


def test_what_a_run_sees_has_the_modes_and_times_it_has_outside(made, sandbox, capfdbinary):
    """The doctor reads modes and the sweep reads times: a copy or an empty file with others would be a fault of the rehearsal's own."""
    look = [made.state, made.private, made.state / "ledger.sqlite", made.private / "secrets", made.private / "secrets/openai.key", made.state / "rooms/one/mcp.json",
            made.state / "rooms/one"]
    for p, mode in ((made.private, 0o700), (made.private / "secrets", 0o700), (made.private / "secrets/openai.key", 0o600), (made.state / "ledger.sqlite", 0o640)):
        p.chmod(mode)
    script = f"import os\nfor p in {[str(p) for p in look]!r}: s = os.stat(p); print(oct(s.st_mode), s.st_mtime_ns if not p.endswith('yerk') else 0, p)"
    rc, out = run(made, capfdbinary, script)
    assert rc == 0 and [x for x in out.splitlines() if x.startswith("0o")] == [f"{oct(p.stat().st_mode)} {p.stat().st_mtime_ns if p != made.state else 0} {p}" for p in look], out


def test_what_the_settings_name_and_the_run_does_not_see_is_said(made, sandbox, capfdbinary):
    script = f"from pathlib import Path; print(Path({str(made.home / 'kept/list.txt')!r}).exists())"
    rc, out = run(made, capfdbinary, script)
    kept = Path(out.splitlines()[-2].removeprefix("every file: ")).read_text()
    assert rc == 0 and out.splitlines()[1] == "False" and ", and 1 paths the settings name (in the file below; --read PATH shows one)" in out, out
    assert f"not seen: {made.home}/kept/list.txt" in kept.splitlines()
    rc, out = run(made, capfdbinary, script, options=("--read", str(made.home / "kept")))
    assert rc == 0 and out.splitlines()[1] == "True" and "paths the settings name" not in out, out
    keys = [str(made.home / "kept/api"), str(made.private / "secrets/openai.key")]          # a folder shown shows no secret in it, and no folder of the install's twice
    rc, out = run(made, capfdbinary, f"print([open(p).read() for p in {keys!r}]); open({str(made.private / 'x')!r}, 'w')",
                  options=("--read", str(made.home / "kept"), "--read", str(made.private)))
    assert rc == 0 and out.splitlines()[1] == "['', '']", out


@pytest.mark.parametrize("waiter", [True, False], ids=["killed", "killed-with-its-waiter"])
def test_a_run_that_is_killed_leaves_no_layer(made, sandbox, capfdbinary, waiter):
    """SIGKILL on the command itself: its waiter takes the layer once the sandbox is dead. With the waiter killed too, the next run does."""
    p = subprocess.Popen([sys.executable, "-m", "yerk_ai.cli", *argv(made, "python", "-c", "import os, time; open(os.environ['YERK_STATE'] + '/x', 'w'); print('in'); time.sleep(600)")],
                         stdout=subprocess.PIPE, text=True, cwd=REPO, env={**os.environ, "PYTHONPATH": str(REPO)})
    try:
        assert p.stdout
        assert next(x for x in p.stdout if x == "in\n")
        top, = made.base.iterdir()
        assert rehearse.layers(made.state) == {top: True} and {q.name for q in top.iterdir()} == rehearse.PARTS
        pid, = (int(q.name) for q in Path("/proc").iterdir() if q.name.isdigit() and waits(q, top))
        its_end = os.pidfd_open(pid)
        if not waiter:
            os.kill(pid, signal.SIGKILL)
        p.kill()
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
    select.select([its_end], [], [])
    os.close(its_end)
    if not waiter:
        fcntl.flock(fd := os.open(top / "lock", os.O_RDWR), fcntl.LOCK_EX)      # free once all in the sandbox are dead
        os.close(fd)
        assert next((top / "up").glob("*/x")).is_file() and rehearse.layers(made.state) == {top: False}
        assert run(made, capfdbinary, "pass")[0] == 0
    assert list(made.base.iterdir()) == [] and not (made.state / "x").exists()


def waits(proc: Path, top: Path) -> bool:
    with contextlib.suppress(OSError):
        return {b"yerk_ai.rehearse", str(top).encode()} <= set((proc / "cmdline").read_bytes().split(b"\0"))
    return False


def test_a_stop_and_a_fault_leave_no_layer_either(made, sandbox, capfdbinary, monkeypatch):
    def broke(*a, **k):
        raise RuntimeError("a fault of its own")
    monkeypatch.setattr(rehearse, "did", broke)
    with pytest.raises(RuntimeError):
        cli.main(argv(made, "true"))
    assert list(made.base.iterdir()) == []
    monkeypatch.setattr(rehearse, "go", lambda *a, **k: os.kill(os.getpid(), signal.SIGTERM) or time.sleep(60))
    assert cli.main(argv(made, "true")) == 130 and capfdbinary.readouterr().err == b"stopped\n"
    assert list(made.base.iterdir()) == []


def test_a_run_that_fills_the_disk_is_ended(made, sandbox, capfdbinary, monkeypatch):
    real, asked = shutil.disk_usage, []

    def usage(p):
        asked.append(p)
        return real(p) if len(asked) == 1 else type(real(p))(1, 1, rehearse.LEFT - 1)     # room at the start, none once it runs
    monkeypatch.setattr(rehearse.shutil, "disk_usage", usage)
    rc, out = run(made, capfdbinary, "import time; print('it runs'); time.sleep(600)")
    assert rc == 128 + signal.SIGKILL and " s: ended, with under 1 GB left on the disk" in out, out
    assert list(made.base.iterdir()) == []


def refused(m: Made, capfd, *command: str, **k) -> str:
    """The one line of a rehearsal that did not start, nothing left of it and nothing kept."""
    before = m.real()
    kept = sorted((m.state / "rehearse").glob("*"))
    assert cli.main(argv(m, *(command or ("true",)), **k)) == rehearse.NOT_RUN
    out, err = capfd.readouterr()
    assert out == "" and err.count("\n") == 1 and err.startswith("not rehearsed: "), (out, err)
    assert m.real() == before and sorted((m.state / "rehearse").glob("*")) == kept and not (m.base.is_dir() and list(m.base.iterdir()))
    return err.removeprefix("not rehearsed: ").rstrip("\n")


def test_it_refuses_in_one_line_with_no_room_on_the_disk(made, capfd, monkeypatch):
    usage = shutil.disk_usage(made.top)
    monkeypatch.setattr(rehearse.shutil, "disk_usage", lambda p: type(usage)(usage.total, usage.used, rehearse.LEFT))
    assert refused(made, capfd) == f"it needs 2 GB free on the disk of {made.state.parent}, which has 1 GB"


def test_it_refuses_in_one_line_with_no_bwrap_that_can(made, capfd, monkeypatch, tmp_path):
    path = os.environ["PATH"]
    (tmp_path / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(tmp_path))
    assert refused(made, capfd) == "no bwrap on this machine (bubblewrap 0.11 or newer makes the layer)"
    write(tmp_path / "bwrap", "#!/bin/sh\necho 'bwrap: Unknown option --overlay-src' >&2\nexit 1\n").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{path}")
    assert refused(made, capfd) == "bwrap cannot make the layer: bwrap: Unknown option --overlay-src"


def test_it_refuses_a_commit_that_is_not_there_and_a_mount_inside_the_install(made, capfd, monkeypatch):
    assert refused(made, capfd, ref="nowhere") == f"no commit nowhere in {made.tree}"
    real = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda p, *a, **k: real(p, *a, **k) + f"1 1 0:1 / {made.state}/rooms rw - tmpfs x rw\n"
                        if str(p) == "/proc/self/mountinfo" else real(p, *a, **k))
    assert refused(made, capfd) == (f"{made.state}/rooms is a mount inside a folder of the install, and no layer can be laid over one (a worker's own "
                                    "unit has such)")
