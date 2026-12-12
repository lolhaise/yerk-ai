"""What the owner's user makes or writes in a folder a shell of a room can write (its work folder; a trusted room's layer).

The daemon, its hooks and jobs run as the owner's user outside every wall, so a link a shell planted in the room's work
folder would turn their writes onto a folder of the shell's choosing. Every folder they write in there is opened here from
the room's own folder (<state>/rooms/<room>, which no shell of the room writes) one part at a time, each at the fd of the
one above with O_NOFOLLOW|O_DIRECTORY, a missing part made at that fd: a link (or a file) at any part is refused by
construction, never by a check made before the use, and every call after the open acts in the folder that was opened,
wherever its name points later. A file is made in it O_CREAT|O_EXCL|O_NOFOLLOW, or written through a temp of its own
renamed through the fd (a link at the final name replaced, never followed). A link is refused (Linked, an OSError), never
followed and never removed. The web plug-in's lib/nolink.mjs, in Python's own dir_fd calls."""
from __future__ import annotations

import contextlib
import errno
import io
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path
from typing import Any, Iterator

LINKED = "a folder on the way, or the file's own name, is a link or not a plain folder, so nothing was written there"
NO_PROC = "this machine names no open folder by its fd (/proc), so nothing was written there"
UNREAD = "the file's own name is a link or not a plain file, so nothing was read"
DIR = os.O_RDONLY | os.O_DIRECTORY
_COUNT = 0


class Linked(OSError):
    """A link met on the way: refused, never followed and never removed. Its words name no path."""
    def __init__(self, why: str = LINKED) -> None:
        super().__init__(errno.ELOOP, why)


class Into(io.BufferedWriter):
    """A new file open for writing, as discord's Attachment.save takes one; `write_bytes` writes as a path's does, so a
    stand-in that saves to a path (the tests' own) writes here as well."""
    def write_bytes(self, data: bytes) -> int:
        return self.write(data)


def plain(name: str) -> str:
    """One part of a path: never empty, ".", ".." or one holding a "/"."""
    if not name or name in (".", "..") or "/" in name or "\0" in name:
        raise OSError(errno.EINVAL, "a name must be one plain part of a path")
    return name


def _folder(name: str, at: int) -> int:
    try:
        return os.open(name, DIR | os.O_NOFOLLOW, dir_fd=at)
    except OSError as e:               # O_NOFOLLOW|O_DIRECTORY on a link: ENOTDIR here, ELOOP on others; a file: ENOTDIR
        if e.errno in (errno.ENOTDIR, errno.ELOOP):
            raise Linked() from None
        raise


def pinned(root: Path, *parts: str, make: bool = True, mode: int = 0o777) -> int:
    """`root`/`parts` open, the caller closing it: `root` (the room's own folder, made with `make`) by its path, then each
    part through the fd of the one above with O_NOFOLLOW, a missing one made there with `make` (`mode`, as mkdir's own,
    under the umask). Linked at a link."""
    if make:
        root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root, DIR)
    try:
        for part in map(plain, parts):
            try:
                below = _folder(part, fd)
            except FileNotFoundError:
                if not make:
                    raise
                with contextlib.suppress(FileExistsError):
                    os.mkdir(part, mode, dir_fd=fd)
                below = _folder(part, fd)
            os.close(fd)
            fd = below
    except BaseException:
        os.close(fd)
        raise
    return fd


class Folder:
    """root/parts held open (pinned) until closed: `real` the path it was opened by, `path` the same folder for this
    process and its children (/proc/<pid>/fd/<fd>) whatever `real` names later."""
    def __init__(self, root: Path, *parts: str, make: bool = True, mode: int = 0o777) -> None:
        self.root, self.real, self.fd = root, root.joinpath(*parts), pinned(root, *parts, make=make, mode=mode)
        self.path = Path(f"/proc/{os.getpid()}/fd/{self.fd}")

    def __enter__(self) -> Folder:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def proc(self) -> Path:
        """`path`, refused where /proc names no open folder (it is the only way a child process writes in this one)."""
        if not self.path.is_dir():
            raise Linked(NO_PROC)
        return self.path

    def kind(self, name: str) -> os.stat_result | None:
        """What is at `name` in the folder, never through a link: its lstat, None when nothing is; Linked at a link."""
        try:
            st = os.stat(plain(name), dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if stat.S_ISLNK(st.st_mode):
            raise Linked()
        return st

    def is_file(self, name: str) -> bool:
        """Whether a plain file is at `name` in the folder, its kind read through the fd and never through a link."""
        try:
            return stat.S_ISREG(os.stat(plain(name), dir_fd=self.fd, follow_symlinks=False).st_mode)
        except OSError:
            return False

    def create(self, name: str, mode: int = 0o600) -> Into:
        """A new file at `name`, O_CREAT|O_EXCL|O_NOFOLLOW: Linked when a link is there, FileExistsError for anything else."""
        try:
            fd = os.open(plain(name), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=self.fd)
        except FileExistsError:
            self.kind(name)
            raise
        return Into(io.FileIO(fd, "wb"))

    def temp(self, name: str) -> tuple[str, Into]:
        """A new file of this writer's own beside `name` (.NAME.<pid>.<n>.tmp), made as `create` makes one."""
        global _COUNT
        _COUNT += 1
        tmp = f".{plain(name)}.{os.getpid()}.{_COUNT}.tmp"
        return tmp, self.create(tmp)

    def settle(self, tmp: str, name: str) -> Path:
        """The temp renamed to `name` through the fd (a link there replaced, never followed); `real`/`name`."""
        os.replace(plain(tmp), plain(name), src_dir_fd=self.fd, dst_dir_fd=self.fd)
        return self.real / name

    def drop(self, tmp: str) -> None:
        with contextlib.suppress(OSError):
            os.unlink(plain(tmp), dir_fd=self.fd)

    def take(self, src: Folder, name: str) -> str:
        """`name` in `src` (an external tool's output in a scratch folder of the run's own) made new here: renamed through the
        two fds, so a link at `name` here is replaced, never followed, and nothing here is opened by its name by path."""
        os.rename(plain(name), plain(name), src_dir_fd=src.fd, dst_dir_fd=self.fd)
        return name

    def write(self, name: str, data: str | bytes) -> Path:
        """`data` written to `name` through a temp of its own, then renamed (write_private's way, in the held folder)."""
        tmp, f = self.temp(name)
        try:
            with f:
                f.write(data.encode() if isinstance(data, str) else data)
            return self.settle(tmp, name)
        except BaseException:
            self.drop(tmp)
            raise

    def open(self, name: str) -> io.BufferedReader:
        """The regular file at `name` open to read bytes: Linked at a link, OSError for anything but a file (O_NONBLOCK: a
        FIFO never holds the call)."""
        try:
            fd = os.open(plain(name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.fd)
        except OSError as e:
            raise Linked() if e.errno == errno.ELOOP else e from None
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise OSError(errno.EINVAL, "not a regular file, so nothing was read")
        raw = io.FileIO(fd, "rb")
        raw.name = name                                  # what it is called, for what is said of it (never the fd's number)
        return io.BufferedReader(raw)

    def read(self, name: str) -> str:
        """The text of the regular file at `name`, as `open` opens it."""
        with io.TextIOWrapper(self.open(name), encoding="utf-8", errors="replace") as f:
            return f.read()

    def append(self, name: str) -> io.TextIOWrapper:
        """`name` open to append text, made 0600 when missing: Linked at a link."""
        try:
            fd = os.open(plain(name), os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=self.fd)
        except OSError as e:
            if e.errno == errno.ELOOP:
                raise Linked() from None
            raise
        return open(fd, "a", encoding="utf-8")

    def named(self, value: Any) -> Any:
        """`value` (a tool's answer) with `path` given back as `real` in each of its strings, for the room to read."""
        if isinstance(value, str):
            return value.replace(str(self.path), str(self.real))
        if isinstance(value, dict):
            return {k: self.named(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return type(value)(self.named(v) for v in value)
        return value


@contextlib.contextmanager
def scratch(home: Path, prefix: str) -> Iterator[Folder]:
    """A folder of the run's own, made 0700 in `home` (the room's own folder, which no shell of the room writes, on the
    work folder's filesystem) and held, removed whole at the end: an external tool writes there by path, and each output
    is then made new in a held folder by `Folder.take`."""
    made = Path(tempfile.mkdtemp(prefix=prefix, dir=home))
    try:
        with Folder(made.parent, made.name, make=False) as t:
            yield t
    finally:
        shutil.rmtree(made, ignore_errors=True)


@contextlib.contextmanager
def given(at: Folder, name: str) -> Iterator[Path]:
    """The regular file `name` in the held folder `at` opened O_NOFOLLOW through its fd (Folder.open: Linked at a link), as
    the path a child reads it by, /proc/self/fd/<n>, the child passed that fd (fds): never the name by path."""
    with at.open(name) as f:
        yield Path(f"/proc/self/fd/{f.fileno()}")


@contextlib.contextmanager
def reading(path: Path) -> Iterator[Path]:
    """`path`, a regular file, opened O_NOFOLLOW (its folder a held one's /proc path: the held fd) as the path a child reads
    it by, /proc/self/fd/<n>, the child passed that fd (fds): Linked (UNREAD) at a link or anything but a file."""
    if fds(path):
        yield path
        return
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as e:
        raise Linked(UNREAD) if e.errno == errno.ELOOP else e from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Linked(UNREAD)
        yield Path(f"/proc/self/fd/{fd}")
    finally:
        os.close(fd)


def fds(path: Path | str) -> tuple[int, ...]:
    """The fd a child is passed (pass_fds) to read `path` when it is an open file's own (/proc/self/fd/<n>), else none."""
    m = re.fullmatch(r"/proc/self/fd/(\d+)", str(path))
    return (int(m[1]),) if m else ()


def held(where: Folder | Path) -> Folder:
    """`where` as a held folder: a Folder as it is, a path opened as its own root (a caller holding no room's folder)."""
    return where if isinstance(where, Folder) else Folder(Path(where))


def write(root: Path, path: Path, data: str | bytes) -> Path:
    """`data` written to `path`, a file below `root`, through its folder pinned from `root`."""
    with Folder(root, *path.parent.relative_to(root).parts) as d:
        return d.write(path.name, data)


def linked(root: Path, *parts: str) -> bool:
    """Whether a part of root/parts is a link or a file (Linked), so a reader takes no root through it; a part not there
    yet is neither."""
    try:
        os.close(pinned(root, *parts, make=False))
    except Linked:
        return True
    except OSError:
        return False
    return False
