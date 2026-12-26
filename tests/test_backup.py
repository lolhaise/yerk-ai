"""Checks `yerk backup` and `yerk restore` (backup.py), which keep in one dated archive what one bad disk would take, and put it back. The cases, on a copy
of the example layer (examples/private, the fake private folder the tests use) with example values only: the archive restores into an empty folder byte for
byte with every mode kept, a secret's 0600 too; an archive with one byte changed or cut short is refused before anything is written, and without the manifest
check the changed one would restore (the mutation); the last N stay; the layer is restored over only with --force, after a backup of it, what it replaces
moved to the trash; never under a running yerkd unless --force; the card and the doctor say the newest's age. Example values only is decision 22."""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import sqlite3
import tarfile
import time
from pathlib import Path

import pytest

from yerk_ai import backup, cli, doctor, status, words
from yerk_ai.config import EXAMPLE_PRIVATE

SECRET = b"example value, not a key\n"


@pytest.fixture
def layer(tmp_path, monkeypatch):
    """A copy of the example layer with a secret and an attachments folder, a state with a ledger in WAL mode, a session
    binding and the index's files, and a units folder; yerkd.toml's [backup] names the folder and the units."""
    monkeypatch.setattr(backup, "UNITS", tmp_path / "no-units")      # never the box's own units
    priv, state, units = tmp_path / "private", tmp_path / "state", tmp_path / "units"
    shutil.copytree(EXAMPLE_PRIVATE, priv)
    (priv / "secrets").mkdir(mode=0o700)
    (priv / "secrets" / "example.key").write_bytes(SECRET)
    (priv / "secrets" / "example.key").chmod(0o600)
    (priv / "example-room-attachments").mkdir()
    (priv / "example-room-attachments" / "note.txt").write_text("an example attachment\n")
    (priv / "example-room-attachments" / "note.txt").chmod(0o660)     # a group-write bit: tarfile's own filter drops it, keep_mode keeps it
    (priv / "yerkd.toml").write_text(f'[backup]\npath = "{tmp_path / "backups"}"\nunits = "{units}"\nkeep = 2\n')
    (state / "memory").mkdir(parents=True)
    db = sqlite3.connect(state / "ledger.sqlite")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, text TEXT)")
    db.executemany("INSERT INTO messages (text) VALUES (?)", [(f"example message {i}",) for i in range(50)])
    db.commit()                                                       # left open: its rows sit in the -wal, as under yerkd
    (state / "sessions.json").write_text(json.dumps({"example-room": {"session_id": "s1"}}))
    (state / "memory" / "index.json").write_text(json.dumps({"port": 1, "at": 1.0}))
    (state / "memory" / "index.sqlite").write_bytes(b"")             # the vector store: out unless --with-index
    units.mkdir()
    (units / "yerkd.service").write_text("[Service]\nExecStart=yerkd\n")
    (units / "other.service").write_text("[Service]\nExecStart=not-ours\n")
    for p in (priv, state):
        p.chmod(0o700)
    yield priv, state, units
    db.close()


def tree(root: Path) -> dict[str, tuple[int, bytes | None]]:
    return {str(p.relative_to(root)): (p.stat().st_mode & 0o7777, p.read_bytes() if p.is_file() else None) for p in root.rglob("*")}


def one(priv: Path) -> Path:
    arch, = (priv.parent / "backups").glob("yerk-*.tar")
    return arch


def test_a_backup_restores_into_an_empty_folder_byte_for_byte_with_its_modes_and_a_secrets_0600(layer, tmp_path, capsys):
    priv, state, units = layer
    assert cli.main(["backup", "--private", str(priv), "--state", str(state)]) == 0
    out, arch = capsys.readouterr().out, one(priv)
    assert out.startswith(f"backup: {arch}, ") and out.count("\n") == 1
    assert arch.stat().st_mode & 0o777 == 0o600 and arch.parent.stat().st_mode & 0o777 == 0o700
    with tarfile.open(arch) as tar:
        names = tar.getnames()
        manifest = json.loads(tar.extractfile(backup.MANIFEST).read())
    assert names[-1] == backup.MANIFEST and "units/yerkd.service" in names and "units/other.service" not in names
    assert "state/memory/index.json" in names and "state/memory/index.sqlite" not in names and "state/ledger.sqlite" in names
    assert len(manifest["files"]) == len(names) - 1 and all(len(r["sha256"]) == 64 for r in manifest["files"] if "bytes" in r)
    assert cli.main(["restore", str(arch), "--to", str(tmp_path / "back"), "--private", str(priv), "--state", str(state)]) == 0
    steps = capsys.readouterr().out.splitlines()
    assert steps[0].startswith(f"verified: {arch.name}, ") and [x.split(":")[0] for x in steps[1:]] == [
        "restore private", "restore state", "restore units"]
    assert tree(tmp_path / "back" / "private") == tree(priv)              # every byte and every mode
    assert (tmp_path / "back" / "private" / "secrets" / "example.key").stat().st_mode & 0o777 == 0o600
    rows = sqlite3.connect(tmp_path / "back" / "state" / "ledger.sqlite").execute("SELECT count(*) FROM messages").fetchone()
    assert rows == (50,) and (tmp_path / "back" / "units" / "yerkd.service").read_text() == (units / "yerkd.service").read_text()
    assert cli.main(["backup", "--with-index", "--to", str(tmp_path / "ix"), "--private", str(priv), "--state", str(state)]) == 0
    with tarfile.open(next((tmp_path / "ix").glob("yerk-*.tar"))) as tar:
        assert "state/memory/index.sqlite" in tar.getnames()


def corrupt(arch: Path, dest: Path) -> Path:
    """A copy of `arch` with one byte changed inside the secret's bytes: the tar itself still reads."""
    data = bytearray(arch.read_bytes())
    at = data.index(SECRET)
    data[at] ^= 1
    dest.write_bytes(bytes(data))
    return dest


def refused(arch: Path, priv: Path, state: Path, to: Path, capsys) -> bool:
    code = cli.main(["restore", str(arch), "--to", str(to), "--private", str(priv), "--state", str(state)])
    err = capsys.readouterr().err
    return code == 1 and err.startswith("refused: ") and not to.exists()


def test_an_archive_changed_in_one_byte_or_cut_short_is_refused_and_nothing_is_written(layer, tmp_path, capsys):
    priv, state, _ = layer
    assert backup.main(priv, state) == 0
    arch = one(priv)
    assert refused(corrupt(arch, tmp_path / "bad.tar"), priv, state, tmp_path / "to1", capsys)
    data = arch.read_bytes()
    (tmp_path / "half.tar").write_bytes(data[:len(data) // 2])
    (tmp_path / "head.tar").write_bytes(data[:data.index(b"MANIFEST.json")])       # cut before the manifest: no manifest
    for cut in ("half.tar", "head.tar"):
        assert refused(tmp_path / cut, priv, state, tmp_path / "to2", capsys)
    assert cli.main(["restore", str(arch), "--to", str(tmp_path / "to3"), "--dry-run", "--private", str(priv), "--state", str(state)]) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("would restore units: 1 files") and not (tmp_path / "to3").exists()


def test_without_the_manifest_check_the_changed_archive_would_restore(layer, tmp_path, capsys, monkeypatch):
    """The mutation: the check skipped, the same archive goes in with its changed byte. The refusal above is that check."""
    priv, state, _ = layer
    assert backup.main(priv, state) == 0
    monkeypatch.setattr(backup, "differs", lambda listed, seen: [])
    assert not refused(corrupt(one(priv), tmp_path / "bad.tar"), priv, state, tmp_path / "to", capsys)
    assert (tmp_path / "to" / "private" / "secrets" / "example.key").read_bytes() != SECRET


def test_the_last_n_stay_and_a_run_the_same_second_takes_the_next(layer, tmp_path):
    priv, state, units = layer
    folder, keep, _ = backup.settings(priv, state)
    for t in (1.0e9, 1.0e9, 1.0e9 + 3600):
        backup.make(priv, state, folder, units, now=t)
    assert sorted(p.name for p in folder.iterdir())[:2] == ["yerk-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(t)) + ".tar"
                                                             for t in (1.0e9, 1.0e9 + 1)]
    assert len(backup.prune(folder, keep)) == 1 and len(list(folder.iterdir())) == keep == 2


def test_the_layer_is_restored_over_only_with_force_after_its_own_backup_and_never_under_yerkd_unless_forced(layer, tmp_path, capsys):
    priv, state, units = layer
    assert backup.main(priv, state) == 0
    arch, was = one(priv), tree(priv)
    (priv / "persona.md").write_text("changed after the backup\n")
    args = ["restore", str(arch), "--private", str(priv), "--state", str(state)]
    assert cli.main(args) == 1 and "holds files" in capsys.readouterr().err
    held = os.open(state / "yerkd.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)                     # as daemon.claim holds it
    try:
        assert backup.running(state) and cli.main(["restore", str(arch), "--to", str(tmp_path / "empty"), "--private", str(priv),
                                                   "--state", str(state)]) == 0
        assert cli.main(args + ["--force"]) == 0
    finally:
        os.close(held)
    out = capsys.readouterr().out
    assert "yerkd runs on" in out and "back up first: " in out and tree(priv) == was
    aside, = (state / "trash").glob("*/restore-*")
    assert (aside / "private" / "persona.md").read_text() == "changed after the backup\n" and (aside / "state" / "ledger.sqlite").exists()
    assert len(list((tmp_path / "backups").glob("yerk-*.tar"))) == 2      # the archive and the backup taken before the restore
    assert sqlite3.connect(state / "ledger.sqlite").execute("SELECT count(*) FROM messages").fetchone() == (50,)


def test_a_layer_whose_state_is_gone_restores_with_force_and_a_new_disk_without_its_units_written_over(layer, tmp_path, capsys,
                                                                                                        monkeypatch):
    """What a dead disk leaves: the state gone under a layer still there (--force), then both gone with the units the README
    copies still in place (no --force needed, nothing holds files: each unit moved aside, never written over)."""
    priv, state, units = layer
    assert backup.main(priv, state) == 0
    arch, was = one(priv), tree(priv)
    args = ["restore", str(arch), "--private", str(priv), "--state", str(state)]
    shutil.rmtree(state)
    assert cli.main(args + ["--force"]) == 0 and tree(priv) == was
    aside, = (state / "trash").glob("*/restore-*")
    assert (aside / "private" / "persona.md").is_file() and (aside / "units" / "yerkd.service").is_file()
    shutil.rmtree(priv)
    shutil.rmtree(state)
    monkeypatch.setattr(backup, "UNITS", units)                          # no yerkd.toml yet: the units' default folder
    (units / "yerkd.service").write_text("[Service]\nExecStart=a newer yerkd\n")
    capsys.readouterr()
    assert cli.main(args) == 0 and tree(priv) == was and "back up first" not in capsys.readouterr().out
    aside, = (state / "trash").glob("*/restore-*")
    assert (aside / "units" / "yerkd.service").read_text() == "[Service]\nExecStart=a newer yerkd\n"
    assert (units / "yerkd.service").read_text() == "[Service]\nExecStart=yerkd\n"
    assert sqlite3.connect(state / "ledger.sqlite").execute("SELECT count(*) FROM messages").fetchone() == (50,)


def test_the_card_and_the_doctor_say_the_newest_backups_age(layer, tmp_path):
    priv, state, _ = layer
    conf = (priv / "yerkd.toml").read_text()
    assert backup.newest(priv, state) is None
    assert [x for x in doctor.run(priv, state, dry=True) if x.startswith(f"{words.NOT_DONE} backup: ")] == [f"{words.NOT_DONE} backup: none in backups; `yerk backup` makes "
                                                                                         "one, yerk-backup.timer each night"]
    assert backup.main(priv, state) == 0
    b = backup.newest(priv, state)
    assert b is not None and b["bytes"] == one(priv).stat().st_size
    s = {"at": b["at"] + 7200, "running": False, "rooms": [], "units": [], "accounts": [], "workers": [], "jobs": [], "stalls": [],
         "backup": b}
    assert f"{words.PLAIN} backup: 2 h 0 min ago, {words.size(int(b['bytes']))}" in status.card(s)
    assert f"{words.NOT_DONE} {words.NO_BACKUP}" in status.card({**s, "backup": None})
    assert not [x for x in doctor.run(priv, state, dry=True) if x.startswith(f"{words.NOT_DONE} backup: ")]
    os.utime(one(priv), (b["at"] - 37 * 3600, b["at"] - 37 * 3600))
    assert [x for x in doctor.run(priv, state, dry=True) if x.startswith(f"{words.NOT_DONE} backup: ")] == [
        f"{words.NOT_DONE} backup: the newest, {one(priv).name}, is 37 h old, past 36 h; is yerk-backup.timer on?"]
    assert status.document(priv, state, s, _ledger(tmp_path))["backup_age"] >= 37 * 3600
    (priv / "yerkd.toml").write_text(conf.replace("[backup]\n", "[other]\n"))       # no [backup] table, no archive: not a finding
    one(priv).unlink()
    assert not [x for x in doctor.run(priv, state, dry=True) if x.startswith(f"{words.NOT_DONE} backup: ")]


def _ledger(tmp_path: Path):
    from yerk_ai.ledger import Ledger
    return Ledger(tmp_path / "doc.sqlite")


def olds(priv: Path, n: int) -> list[str]:
    """`n` older archives in the backup folder, by name before any run of today: what a failed run must not prune."""
    folder = priv.parent / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    for i in range(n):
        (folder / f"yerk-20200101-{i:06d}.tar").write_bytes(b"an older archive\n")
    return sorted(p.name for p in folder.iterdir())


def fd_path(fd: int) -> Path:
    return Path(os.readlink(f"/proc/self/fd/{fd}"))


def test_a_new_archive_is_read_back_off_the_disk_before_it_takes_its_name_and_only_then_an_older_one_goes(layer, monkeypatch,
                                                                                                      capsys):
    """The write synced, its pages dropped from the cache, then the .part opened again and read whole; the rename after."""
    priv, state, _ = layer
    before, seen, real = olds(priv, 3), [], (os.fsync, os.posix_fadvise, backup.verify)
    monkeypatch.setattr(os, "fsync", lambda fd: (seen.append(("fsync", fd_path(fd).name)), real[0](fd))[1])
    monkeypatch.setattr(os, "posix_fadvise", lambda fd, off, n, how: (seen.append(("drop", fd_path(fd).name, off, n, how)),
                                                                       real[1](fd, off, n, how))[1])
    monkeypatch.setattr(backup, "verify", lambda tar, name: (seen.append(("read", Path(tar.name).name, name, sorted(
        p.name for p in (priv.parent / "backups").glob("yerk-*.tar")))), real[2](tar, name))[1])
    assert backup.main(priv, state) == 0
    out, arch = capsys.readouterr().out, max((priv.parent / "backups").glob("yerk-*.tar"))
    part = f".{arch.name}.part"
    assert seen == [("fsync", part), ("drop", part, 0, 0, os.POSIX_FADV_DONTNEED), ("read", part, arch.name, before)]
    head, _, tail = out.partition(", read back in ")
    assert head.startswith(f"backup: {arch}, ") and head.split(", ")[-1].endswith(" s") and tail.endswith(
        " s; the last 2 kept, 2 older removed\n") and float(tail.split(" s;")[0]) >= 0
    assert sorted(p.name for p in arch.parent.iterdir()) == [before[-1], arch.name]      # no .part, no .db left
    with tarfile.open(arch) as tar:
        assert backup.verify(tar, arch.name)["files"]


def changed(how: str, folder: Path, got: list[str]):
    """A stand-in for the cache drop that changes the .part on the disk as it is called: one byte of the secret flipped,
    the file cut to half or to nothing. What the read-back reads after it is what the disk holds."""
    def drop(fd: int, off: int, n: int, advice: int) -> None:
        part = fd_path(fd)
        got.append(part.name)
        data = part.read_bytes()
        if how == "byte":
            os.pwrite(fd, bytes([data[data.index(SECRET)] ^ 1]), data.index(SECRET))
        else:
            os.ftruncate(fd, len(data) // 2 if how == "half" else 0)
    return drop


@pytest.mark.parametrize("how, why", [
    ("byte", "{name} does not match its manifest at private/secrets/example.key (1 member(s))"),
    ("half", "{name} has no manifest, so it is partial"),
    ("empty", "{name} does not open as an archive (ReadError)")])
def test_an_archive_changed_on_the_disk_before_its_read_back_is_removed_and_no_older_one_goes(layer, monkeypatch, capsys, how, why):
    priv, state, _ = layer
    before, got = olds(priv, 9), []
    monkeypatch.setattr(os, "posix_fadvise", changed(how, priv.parent / "backups", got))
    assert backup.main(priv, state) == 1
    out, err = capsys.readouterr()
    name = got[0].removeprefix(".").removesuffix(".part")
    assert out == "" and err == backup.READ_BACK.format(why=why.format(name=name)) + "\n"
    assert err.startswith("backup failed, the new archive did not read back (yerk-") and err.endswith(
        "); it was removed and no older archive was deleted\n")
    assert sorted(p.name for p in (priv.parent / "backups").iterdir()) == before          # nine before, nine after, nothing else


def test_a_why_that_held_a_path_is_said_with_its_last_name_only(layer, monkeypatch, capsys):
    priv, state, _ = layer
    def digest(f):
        raise OSError(5, "Input/output error", str(priv.parent / "deep" / "under" / "example.key"))
    monkeypatch.setattr(backup, "digest", digest)
    assert backup.main(priv, state) == 1
    err = capsys.readouterr().err
    assert str(priv.parent) not in err and err.endswith(
        " is partial or damaged (OSError: [Errno 5] Input/output error: 'example.key')); it was removed and no older archive was deleted\n")


@pytest.mark.parametrize("missing", [True, False])
def test_the_cache_drop_missing_or_refused_still_reads_back_and_ends_ok(layer, monkeypatch, capsys, missing):
    priv, state, _ = layer
    read = []
    if missing:
        monkeypatch.delattr(os, "posix_fadvise")
    else:
        monkeypatch.setattr(os, "posix_fadvise", lambda *a: (_ for _ in ()).throw(OSError(22, "Invalid argument")))
    monkeypatch.setattr(backup, "verify", lambda tar, name, real=backup.verify: (read.append(name), real(tar, name))[1])
    assert backup.main(priv, state) == 0 and read == [one(priv).name] and ", read back in " in capsys.readouterr().out


def damaged(path: Path, how: str) -> None:
    """A real SQLite file, 400 rows over a dozen pages and an index on their text, one page's bytes changed: the backup API
    copies the page as it is and the integrity check finds it. One byte of two rows' text: the index no longer agrees (an
    answer of two rows that say so, not ok); page 3's type byte: an error while it checks."""
    for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
        p.unlink(missing_ok=True)
    db = sqlite3.connect(path)
    db.execute("PRAGMA secure_delete=ON")                              # freed space zeroed: a row's text is found once, where it lives
    db.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, text TEXT)")
    db.executemany("INSERT INTO messages (text) VALUES (?)", [(f"example message {i}" * 5,) for i in range(400)])
    db.execute("CREATE INDEX by_text ON messages (text)")             # after the rows: the table's pages come first
    db.commit()
    db.close()
    data = bytearray(path.read_bytes())
    for at in [data.index(f"example message {i}example".encode()) for i in (7, 9)] if how == "text" else [2 * 4096]:
        data[at] ^= 1 if how == "text" else 0xff
    path.write_bytes(bytes(data))


@pytest.mark.parametrize("how, why", [("text", "row 8 missing from index by_text, 1 more"),
                                      ("type", "DatabaseError: database disk image is malformed")])
def test_a_ledger_whose_copy_does_not_pass_the_integrity_check_writes_nothing_and_prunes_nothing(layer, capsys, how, why):
    priv, state, _ = layer
    before = olds(priv, 9)
    damaged(state / "ledger.sqlite", how)
    was = (state / "ledger.sqlite").read_bytes()
    assert backup.main(priv, state) == 1
    err = capsys.readouterr().err
    assert err == backup.LEDGER_BAD.format(name="ledger.sqlite", why=why) + "\n" == ("backup failed, the copy of ledger.sqlite did not "
                                                                                 f"pass SQLite's integrity check ({why}); nothing was written and no older archive was deleted\n")
    assert sorted(p.name for p in (priv.parent / "backups").iterdir()) == before and (state / "ledger.sqlite").read_bytes() == was


def test_the_check_reads_each_databases_copy_never_the_live_file_and_the_index_only_with_its_flag(layer, tmp_path, monkeypatch, capsys):
    priv, state, _ = layer
    checked = []
    monkeypatch.setattr(backup, "sound", lambda db, name, real=backup.sound: (checked.append((db.parent, db.name, name)), real(db, name))[1])
    assert backup.main(priv, state) == 0
    assert backup.main(priv, state, to=str(tmp_path / "ix"), index=True) == 0
    first, second = one(priv).name, next((tmp_path / "ix").glob("yerk-*.tar")).name
    assert checked == [(priv.parent / "backups", f".{first}.db", "ledger.sqlite"), (tmp_path / "ix", f".{second}.db", "ledger.sqlite"),
                       (tmp_path / "ix", f".{second}.db", "index.sqlite")]
    damaged(state / "memory" / "index.sqlite", "text")                    # the vector store is out unless --with-index
    capsys.readouterr()
    assert backup.main(priv, state, to=str(tmp_path / "plain")) == 0
    assert backup.main(priv, state, to=str(tmp_path / "ix2"), index=True) == 1
    assert capsys.readouterr().err.startswith("backup failed, the copy of index.sqlite did not pass") and not list((tmp_path / "ix2").iterdir())


def test_the_runs_line_says_the_read_back_at_its_edges():
    """One file and thousands (the separators), a read-back under a tenth of a second, none and one older removed."""
    at = Path("backups") / "yerk-20201128-041000.tar"
    assert backup.LINE.format(path=at, n=1, size=0, seconds=0.04, read_back=0.0, keep=7, gone=0) == (
        "backup: backups/yerk-20201128-041000.tar, 1 files, 0 bytes, 0.0 s, read back in 0.0 s; the last 7 kept, 0 older removed")
    assert backup.LINE.format(path=at, n=5457, size=1_801_234_567, seconds=5.31, read_back=2.06, keep=7, gone=1) == (
        "backup: backups/yerk-20201128-041000.tar, 5,457 files, 1,801,234,567 bytes, 5.3 s, read back in 2.1 s; the last 7 kept, "
        "1 older removed")
    assert backup.READ_BACK.format(why="x") == "backup failed, the new archive did not read back (x); it was removed and no older archive was deleted"


def ran(state: Path) -> dict:
    got = json.loads((state / "backup.json").read_text())
    assert (state / "backup.json").stat().st_mode & 0o777 == 0o600 and not list(state.glob(".backup.json.*"))
    assert set(got) == {"at", "ok", "archive", "files", "bytes", "seconds", "read_back", "why"} and abs(got["at"] - time.time()) < 60
    return got


def test_every_run_ok_or_failed_leaves_backup_json_whole_0600_and_with_no_path_in_its_why(layer, monkeypatch, capsys, tmp_path):
    priv, state, _ = layer
    assert backup.last(state) is None and backup.main(priv, state) == 0
    line, got = capsys.readouterr().out, ran(state)
    assert got["ok"] is True and got["why"] == "" and got["archive"] == one(priv).name and got == backup.last(state)
    assert f", {got['files']:,} files, {got['bytes']:,} bytes, {got['seconds']:.1f} s, read back in {got['read_back']:.1f} s;" in line
    names = []
    monkeypatch.setattr(os, "posix_fadvise", changed("byte", priv.parent / "backups", names))
    assert backup.main(priv, state) == 1
    got, name = ran(state), names[0].removeprefix(".").removesuffix(".part")
    assert (got["ok"], got["archive"], got["files"], got["bytes"], got["read_back"]) == (False, "", 0, 0, 0.0)
    assert got["why"] == f"the new archive did not read back ({name} does not match its manifest at private/secrets/example.key (1 member(s)))"
    monkeypatch.undo()
    (tmp_path / "a-file").write_text("not a folder\n")
    assert backup.main(priv, state, to=str(tmp_path / "a-file" / "backups")) == 1
    capsys.readouterr()
    assert ran(state)["why"] == "NotADirectoryError: [Errno 20] Not a directory: 'backups'"         # the path said by its last name
    state.chmod(0o500)                                                   # a state folder that takes nothing: the run's own exit
    try:
        assert backup.main(priv, state, to=str(tmp_path / "a-file" / "backups")) == 1
        assert backup.main(priv, state, to=str(tmp_path / "fine")) == 0 and ran(state)["ok"] is False
    finally:
        state.chmod(0o700)
    assert capsys.readouterr().out.startswith(f"backup: {next((tmp_path / 'fine').glob('yerk-*.tar'))}, ")
    damaged(state / "ledger.sqlite", "type")
    assert backup.main(priv, state) == 1 and ran(state)["why"] == ("the copy of ledger.sqlite did not pass SQLite's integrity check "
                                                                   "(DatabaseError: database disk image is malformed)")


def failed_at(state: Path, ago: float, why: str = "the new archive did not read back (an example reason)") -> None:
    backup.record(state, False, why)
    got = json.loads((state / "backup.json").read_text())
    (state / "backup.json").write_text(json.dumps({**got, "at": time.time() - ago}))


def finding(priv: Path, state: Path) -> list[str]:
    return [x for x in doctor.run(priv, state, dry=True) if x.startswith(f"{words.NOT_DONE} backup: ")]


def test_a_failed_last_run_is_the_doctors_red_finding_and_the_cards_red_line_whatever_the_newest_archives_age(layer, tmp_path,
                                                                                                           monkeypatch, capsys):
    priv, state, _ = layer
    assert backup.main(priv, state) == 0
    arch, hour = one(priv), time.time() - 3600
    os.utime(arch, (hour, hour))
    assert finding(priv, state) == []                                    # the last run ok, the newest an hour old: nothing
    failed_at(state, 1800)                                               # half an hour after the newest archive was made
    assert finding(priv, state) == [f"{words.NOT_DONE} backup: the last run failed 30 min ago (the new archive did not read back "
                                    "(an example reason)); the newest archive is 60 min old. `yerk backup` runs it again"]
    os.utime(arch, (hour - 36 * 3600, hour - 36 * 3600))                 # and past 36 h: the one finding, the failed run's
    assert finding(priv, state) == [f"{words.NOT_DONE} backup: the last run failed 30 min ago (the new archive did not read back "
                                    "(an example reason)); the newest archive is 37 h 0 min old. `yerk backup` runs it again"]
    arch.unlink()
    failed_at(state, 600, "NotADirectoryError: [Errno 20] Not a directory: '/home/someone/backups'")
    assert finding(priv, state) == [f"{words.NOT_DONE} backup: the last run failed 10 min ago (NotADirectoryError: [Errno 20] Not a "
                                    "directory: 'backups'); there is no archive. `yerk backup` runs it again"]
    run, now = backup.last(state), time.time()
    s = {"at": now, "running": False, "rooms": [], "units": [], "accounts": [], "workers": [], "jobs": [], "stalls": [],
         "backup": {"at": now - 3600, "bytes": 1000, "name": arch.name}, "backup_last": run}
    assert f"{words.NOT_DONE} backup: failed 9 min ago" in status.card({**s, "backup_last": {**run, "at": now - 540}})
    assert f"{words.NOT_DONE} backup: failed 10 min ago" in status.card(s)                # whole on a phone at every age: the
    assert f"{words.NOT_DONE} backup: failed 10 min ago" in status.room_card(s, "example-room")     # card cuts a line at 40
    assert f"{words.NOT_DONE} backup: failed 999 h 59 min ago" in status.card({**s, "backup": None, "backup_last": {**run, "at": now - 59999 * 60}})
    assert f"{words.PLAIN} backup: 60 min ago, {words.size(1000)}" in status.card({**s, "backup_last": {**run, "ok": True}})
    assert f"{words.PLAIN} backup: 60 min ago, {words.size(1000)}" in status.card({**s, "backup_last": None})
    assert not [x for x in status.room_card({**s, "backup_last": {**run, "ok": True}}, "example-room") if "backup" in x]
    assert status.document(priv, state, s, _ledger(tmp_path))["backup_last"] == run
    monkeypatch.setenv("YERK_CLAUDE", os.path.join(os.path.dirname(__file__), "fake_claude.py"))
    capsys.readouterr()
    assert cli.main(["status", "--json", "--private", str(priv), "--state", str(state)]) == 0
    assert json.loads(capsys.readouterr().out)["backup_last"] == run
    assert cli.main(["status", "--private", str(priv), "--state", str(state)]) == 0
    assert f"{words.NOT_DONE} backup: failed 10 min ago" in capsys.readouterr().out.splitlines()


def test_an_install_with_no_backup_json_reads_as_before_with_the_36_hour_rule_alone(layer, tmp_path):
    priv, state, _ = layer
    assert backup.main(priv, state) == 0
    (state / "backup.json").unlink()                                     # a run of the build before this one
    assert backup.last(state) is None and finding(priv, state) == []
    os.utime(one(priv), (time.time() - 37 * 3600, time.time() - 37 * 3600))
    assert finding(priv, state) == [f"{words.NOT_DONE} backup: the newest, {one(priv).name}, is 37 h old, past 36 h; is yerk-backup.timer on?"]
    (state / "backup.json").write_text("{not json")                     # one that does not read: as if none
    assert backup.last(state) is None and len(finding(priv, state)) == 1
    s = {"at": time.time(), "running": False, "rooms": [], "units": [], "accounts": [], "workers": [], "jobs": [], "stalls": [],
         "backup": backup.newest(priv, state)}
    assert f"{words.NOT_DONE} backup: 37 h 0 min ago" in "\n".join(status.card(s))
    assert status.document(priv, state, s, _ledger(tmp_path))["backup_last"] is None


def test_a_restore_whose_backup_first_does_not_read_back_stops_there_with_nothing_moved(layer, monkeypatch, capsys):
    """Unsound is a Refused: restore --force over the layer backs it up first, and a backup that does not read back ends
    the restore with its own line before anything is moved aside or written."""
    priv, state, _ = layer
    assert backup.main(priv, state) == 0
    arch, names = one(priv), []
    (priv / "persona.md").write_text("changed after the backup\n")
    monkeypatch.setattr(os, "posix_fadvise", changed("byte", priv.parent / "backups", names))
    capsys.readouterr()
    assert cli.main(["restore", str(arch), "--force", "--private", str(priv), "--state", str(state)]) == 1
    err, name = capsys.readouterr().err, names[0].removeprefix(".").removesuffix(".part")
    assert err == backup.READ_BACK.format(why=f"{name} does not match its manifest at private/secrets/example.key (1 member(s))") + "\n"
    assert (priv / "persona.md").read_text() == "changed after the backup\n" and not (state / "trash").exists()
    assert [p.name for p in (priv.parent / "backups").iterdir()] == [arch.name]


def test_a_failed_run_older_than_an_archive_made_since_is_no_longer_said(layer):
    """backup.json says a run failed and an archive newer than that run is in the folder (a good run that could not write
    the state file, a restore's backup first, a run by the build before): the last run did not fail, so the doctor and the
    card read as after a good run, the 36 hour rule too. An archive older than the failed run, or as old, changes nothing."""
    priv, state, _ = layer
    assert backup.main(priv, state) == 0
    arch, now = one(priv), time.time()
    card = {"at": now, "running": False, "rooms": [], "units": [], "accounts": [], "workers": [], "jobs": [], "stalls": []}

    def seen() -> tuple[list[str], list[str]]:
        s = {**card, "backup": backup.newest(priv, state), "backup_last": backup.last(state)}
        return finding(priv, state), [x for x in status.card(s) if "backup" in x]

    failed_at(state, 7200)
    os.utime(arch, (now - 3600, now - 3600))                             # made an hour after the run that failed
    assert seen() == ([], [f"{words.PLAIN} backup: 60 min ago, {words.size(arch.stat().st_size)}"])
    os.utime(arch, (now - 7260, now - 7260))                             # made a minute before it: the failed run is the last
    found, lines = seen()
    assert lines == [f"{words.NOT_DONE} backup: failed 2 h 0 min ago"] and len(found) == 1 and "the last run failed 2 h 0 min ago" in found[0]
    (state / "backup.json").write_text(json.dumps({**backup.last(state), "at": arch.stat().st_mtime}))
    found, lines = seen()                                                # the same moment: not newer, still said
    assert lines == [f"{words.NOT_DONE} backup: failed 2 h 1 min ago"] and len(found) == 1
    failed_at(state, 38 * 3600)
    os.utime(arch, (now - 37 * 3600, now - 37 * 3600))                   # newer than the failed run and past 36 h: the old finding
    assert seen() == ([f"{words.NOT_DONE} backup: the newest, {arch.name}, is 37 h old, past 36 h; is yerk-backup.timer on?"],
                      [f"{words.NOT_DONE} backup: 37 h 0 min ago, {words.size(arch.stat().st_size)}"])


def test_a_read_back_that_dies_of_anything_but_a_refusal_names_no_archive_and_deletes_none(layer, monkeypatch):
    """Only a read that ends well gives the archive its name: an error that is no refusal goes up as it is, the .part
    removed, nothing under a yerk- name, no older archive deleted."""
    priv, state, _ = layer
    before = olds(priv, 9)

    def verify(tar, name):
        raise RuntimeError("not a refusal")
    monkeypatch.setattr(backup, "verify", verify)
    with pytest.raises(RuntimeError):
        backup.main(priv, state)
    assert sorted(p.name for p in (priv.parent / "backups").iterdir()) == before


def test_an_archive_that_lacks_a_file_its_manifest_lists_or_holds_one_it_does_not_list_is_refused(tmp_path):
    """Both ways, and the read-back stands on it: a member the manifest lists and the archive does not hold, and one the
    archive holds that the manifest does not list. The same two files listed and held read whole."""
    import hashlib
    import io
    name = "yerk-20260101-000000.tar"

    def archive(held: list[str], listed: list[str]) -> Path:
        with tarfile.open(tmp_path / name, "w") as tar:
            for path in held:
                t = tarfile.TarInfo(path)
                t.size, t.mode = 2, 0o600
                tar.addfile(t, io.BytesIO(b"x\n"))
            body = json.dumps({"version": 1, "made": 0, "files": [
                {"path": x, "mode": 0o600, "bytes": 2, "sha256": hashlib.sha256(b"x\n").hexdigest()} for x in listed]}).encode()
            t = tarfile.TarInfo(backup.MANIFEST)
            t.size, t.mode = len(body), 0o600
            tar.addfile(t, io.BytesIO(body))
        return tmp_path / name

    both = ["private/a", "private/b"]
    for held, listed in ((both[:1], both), (both, both[:1])):
        with tarfile.open(archive(held, listed), "r:") as tar, pytest.raises(backup.Refused) as e:
            backup.verify(tar, name)
        assert str(e.value) == f"refused: {name} does not match its manifest at private/b (1 member(s)); nothing was restored"
    with tarfile.open(archive(both, both), "r:") as tar:
        assert [r["path"] for r in backup.verify(tar, name)["files"]] == both


def test_an_integrity_answer_is_sound_only_as_the_one_row_ok(tmp_path, monkeypatch):
    """`ok` and nothing after it: an answer whose first row is ok with more rows behind it is not a sound database."""
    class Con:
        def execute(self, sql):
            return iter([("ok",), ("row 3 missing from index by_text",)])

        def close(self):
            pass
    monkeypatch.setattr(backup.sqlite3, "connect", lambda *a, **k: Con())
    with pytest.raises(backup.Unsound):
        backup.sound(tmp_path / "copy.db", "ledger.sqlite")


def test_a_run_whose_prune_raises_never_says_ok(layer, monkeypatch):
    """backup.json says ok only once the older archives went: a prune that raises ends the run before that is written."""
    priv, state, _ = layer

    def prune(folder, keep):
        raise PermissionError(13, "Permission denied", "yerk-20200101-000000.tar")
    monkeypatch.setattr(backup, "prune", prune)
    with pytest.raises(PermissionError):
        backup.main(priv, state)
    assert backup.last(state) is None


def test_backup_json_is_0600_from_the_moment_it_is_made(layer, monkeypatch):
    """Made 0600 as it is opened, never made wide and tightened after: its mode read the moment it is made, with no umask to
    hide behind."""
    priv, state, _ = layer
    modes, real = [], os.open

    def opened(path, *a, **k):
        fd = real(path, *a, **k)
        if Path(path).name.startswith(".backup.json."):
            modes.append(os.fstat(fd).st_mode & 0o777)
        return fd
    monkeypatch.setattr(os, "open", opened)
    old = os.umask(0)
    try:
        assert backup.main(priv, state) == 0
    finally:
        os.umask(old)
    assert modes == [0o600]


def test_a_backup_json_that_holds_a_path_in_its_why_is_said_by_the_doctor_with_none(layer):
    """The doctor cleans what it reads too: a backup.json written by another hand, a path in its why, is said by its last name."""
    priv, state, _ = layer
    (state / "backup.json").write_text(json.dumps({"at": time.time() - 600, "ok": False,
                                                   "why": "OSError: [Errno 5] Input/output error: '/home/someone/private/secrets/example.key'"}))
    (found,) = finding(priv, state)
    assert "/home/someone" not in found and "(OSError: [Errno 5] Input/output error: 'example.key')" in found


def test_the_36_hour_finding_stands_after_a_good_run_too(layer):
    """backup.json saying ok silences nothing: a newest archive past 36 h is the doctor's finding and the card's red line
    whatever the last run said (a timer that stopped after a good night)."""
    priv, state, _ = layer
    assert backup.main(priv, state) == 0 and backup.last(state)["ok"] is True
    arch, old = one(priv), time.time() - 37 * 3600
    os.utime(arch, (old, old))
    s = {"at": time.time(), "running": False, "rooms": [], "units": [], "accounts": [], "workers": [], "jobs": [], "stalls": [],
         "backup": backup.newest(priv, state), "backup_last": backup.last(state)}
    assert finding(priv, state) == [f"{words.NOT_DONE} backup: the newest, {arch.name}, is 37 h old, past 36 h; is yerk-backup.timer on?"]
    assert f"{words.NOT_DONE} backup: 37 h 0 min ago, {words.size(arch.stat().st_size)}" in status.card(s)


def test_a_backup_json_with_no_time_in_it_is_no_run(layer):
    """A file that reads as JSON and is not a run (no time, or not an object) is as if there were none."""
    priv, state, _ = layer
    assert backup.main(priv, state) == 0
    for body in ({"ok": False, "why": "an example"}, {"at": "yesterday", "ok": False}, [1, 2]):
        (state / "backup.json").write_text(json.dumps(body))
        assert backup.last(state) is None and finding(priv, state) == []
