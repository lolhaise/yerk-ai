"""The form_file tool: a file of a room's work folder put where the room's own browser reads a form's file from, when that
browser sees its browser folder alone (a container's, rooms.toml `browser_folder`) and its file upload cannot read the work
folder, so a room with no shell, or one that never knew the copy, could not attach a file a form needs. The copy is read and
written part by part from the room's own folder: a link on the way is refused, never followed. Rooms and files made up."""
from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path
from typing import Any

from yerk_ai import daemon as daemon_mod, nolink, words
from yerk_ai.daemon import Yerkd
from fake_channel import ConsoleChannel

EXAMPLE_PRIVATE = Path(__file__).resolve().parents[1] / "examples" / "private"


def room(tmp_path: Path, folder: str = "/data") -> tuple[Yerkd, Path]:
    """The example room on a private folder of its own, its browser seeing work/browser as `folder` ("" for none)."""
    private = tmp_path / "private"
    shutil.copytree(EXAMPLE_PRIVATE, private)
    (state := tmp_path / "state").mkdir(parents=True)
    y = Yerkd(private, state)
    y.add_room("example-room", ConsoleChannel())
    if folder:
        y.room_confs["example-room"] = {**y.room_confs["example-room"], "browser_folder": folder}
    (work := state / "rooms" / "example-room" / "work" / "letters").mkdir(parents=True)
    return y, work.parent


def put(y: Yerkd, path: str, name: str = "example-room") -> dict[str, Any]:
    return asyncio.run(y.tool_form_file(name, path))


def test_a_file_of_the_work_folder_lands_in_the_browser_folder_and_is_named_as_the_browser_sees_it(tmp_path):
    y, work = room(tmp_path)
    (work / "letters" / "Sample Letter.pdf").write_bytes(b"%PDF-1.7 a made-up letter")
    r = put(y, str(work / "letters" / "Sample Letter.pdf"))
    assert r == {"ok": True, "path": "/data/uploads/Sample Letter.pdf",
                 "line": words.FORM_FILE_PUT.format(name="Sample Letter.pdf", path="/data/uploads/Sample Letter.pdf")}
    landed = work / "browser" / "uploads" / "Sample Letter.pdf"
    assert landed.read_bytes() == b"%PDF-1.7 a made-up letter" and landed.stat().st_mode & 0o777 == 0o600
    (work / "letters" / "Sample Letter.pdf").write_bytes(b"%PDF-1.7 the letter again, changed")
    assert put(y, "letters/Sample Letter.pdf")["ok"]                    # a path from the work folder; the newer copy over the old
    assert landed.read_bytes() == b"%PDF-1.7 the letter again, changed"
    assert "mcp__yerk__form_file" in daemon_mod.YERK_TOOLS and "mcp__yerk__form_file" not in daemon_mod.OWNER_TOOLS


def test_a_file_already_in_the_browser_folder_is_named_there_with_no_copy(tmp_path):
    y, work = room(tmp_path, "/data/")
    (out := work / "browser" / "out").mkdir(parents=True)
    (out / "card.png").write_bytes(b"a picture")
    assert put(y, str(out / "card.png"))["path"] == "/data/out/card.png" and not (work / "browser" / "uploads").exists()


def test_a_room_whose_browser_reads_its_work_folder_is_told_so_and_nothing_is_copied(tmp_path):
    y, work = room(tmp_path, "")
    (work / "letters" / "a.pdf").write_bytes(b"%PDF")
    assert put(y, str(work / "letters" / "a.pdf")) == {"ok": False, "error": words.FORM_FILE_NO_BROWSER}
    assert put(y, str(work / "letters" / "a.pdf"), "no-such-room") == {"ok": False, "error": words.FORM_FILE_NO_BROWSER}
    assert not (work / "browser").exists()


def test_a_file_outside_the_work_folder_a_missing_one_and_one_too_big_are_refused_in_words(tmp_path, monkeypatch):
    y, work = room(tmp_path)
    (far := tmp_path / "elsewhere.pdf").write_bytes(b"not the room's")
    assert put(y, str(far)) == {"ok": False, "error": words.FORM_FILE_NOT_HERE.format(name="elsewhere.pdf")}
    assert put(y, "../../../../elsewhere.pdf")["error"] == words.FORM_FILE_NOT_HERE.format(name="elsewhere.pdf")
    assert put(y, str(work)) == {"ok": False, "error": words.FORM_FILE_NOT_HERE.format(name="work")}
    assert put(y, "letters/gone.pdf") == {"ok": False, "error": words.REVERSE_NO_FILE.format(name="gone.pdf")}
    held = len(os.listdir("/dev/fd"))                # a folder named: refused, and no fd of the daemon's left open
    assert put(y, "letters") == {"ok": False, "error": words.REVERSE_NO_FILE.format(name="letters")}
    assert put(y, "letters")["error"] == words.REVERSE_NO_FILE.format(name="letters") and len(os.listdir("/dev/fd")) == held
    monkeypatch.setattr(daemon_mod, "FORM_MOST", 8 << 20)
    with open(work / "letters" / "big.pdf", "wb") as f:
        f.truncate(9 << 20)
    assert put(y, "letters/big.pdf") == {"ok": False, "error": words.FORM_FILE_BIG.format(name="big.pdf", mb=9.0, most=8)}
    assert not (work / "browser" / "uploads").exists()
    real = os.fstat                                   # a file that grew past the cap after its stat said it fit: its bytes count
    monkeypatch.setattr(os, "fstat", lambda fd: os.stat_result((*(s := real(fd))[:6], 0 if s.st_size == 9 << 20 else s.st_size, *s[7:10])))
    assert put(y, "letters/big.pdf") == {"ok": False, "error": words.FORM_FILE_BIG.format(name="big.pdf", mb=8.0, most=8)}
    assert not (work / "browser" / "uploads").exists()


def test_a_link_at_the_file_on_the_way_to_it_or_at_the_uploads_folder_is_refused_never_followed(tmp_path):
    y, work = room(tmp_path)
    (outside := tmp_path / "outside").mkdir()
    (outside / "key.txt").write_text("a made-up secret")
    (work / "letters" / "key.pdf").symlink_to(outside / "key.txt")
    (work / "linked").symlink_to(outside)
    assert put(y, "letters/key.pdf") == {"ok": False, "error": nolink.LINKED}
    assert put(y, "linked/key.txt") == {"ok": False, "error": nolink.LINKED}
    assert not (work / "browser").exists()
    (work / "letters" / "a.pdf").write_bytes(b"%PDF")
    (work / "browser").mkdir()
    (work / "browser" / "uploads").symlink_to(outside)
    assert put(y, "letters/a.pdf") == {"ok": False, "error": nolink.LINKED} and sorted(os.listdir(outside)) == ["key.txt"]
