"""A link a shell of the room planted in its work folder is never followed by what the owner's user writes there.

The room's work folder is written by the room's own trusted shell and by its people worker's shell; the daemon writes in it
as the owner's user, outside every wall. Every folder it makes or writes there is opened part by part from the room's own
folder with O_NOFOLLOW (yerk_ai/nolink.py), so a link at any part is refused, never followed and never removed. Rooms,
people, ids and files made up."""
import asyncio
import logging
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_discord import Attachment

from fake_channel import Guarded
from yerk_ai import files, memory, nolink, pictures, taste, voice_note, words
from yerk_ai.accounts import Account, Cooldowns
from yerk_ai.channels.discord import DiscordChannel
from yerk_ai.config import table
from yerk_ai.engine import RoomSpec
from yerk_ai.ledger import Ledger
from yerk_ai.lifted.classify import FailureTable
from yerk_ai.room import Room


class Chan(Guarded):
    def open_card(self, *a, **k):
        pass

    def taken(self, room, message_id):
        pass

    def waiting(self, room, message_id):
        pass

    def unwait(self, room, message_id):
        pass

    def progress(self, *a, **k):
        pass

    def reply(self, *a, **k):
        return ["m1"]

    def notice(self, *a, **k):
        return ["n1"]

    def silent(self, *a, **k):
        return ["c1"]


def outside_of(tmp_path):
    """A folder of the owner's user outside the room: what a link points at."""
    (out := tmp_path / "not-the-rooms").mkdir()
    return out


def landed(outside):
    return sorted(str(p.relative_to(outside)) for p in outside.rglob("*") if p.is_file())


def staged(tmp_path, plant, mid=4411, data=b"a person's own file"):
    """One attachment staged through the adapter's own code after `plant(work)` put its link; (files, the ledger's rows,
    the notices said)."""
    ledger = Ledger(tmp_path / "ledger.sqlite")
    room = Room("r", {"privacy": "family", "people": [11]}, lambda: RoomSpec(room="r", model="m", cwd=tmp_path, tools=["Read"]),
                [Account("one", tmp_path / "cfg")], Chan(), tmp_path, ledger, FailureTable.load(table("failures.toml")),
                Cooldowns(tmp_path / "cooldowns.json"))
    (work := tmp_path / "rooms" / "r" / "work").mkdir(parents=True, exist_ok=True)
    plant(work)
    said = []

    async def post(*a, **k):
        said.append(a)
    me = SimpleNamespace(ledger=ledger, daemon=None, _post=post)
    files = asyncio.run(DiscordChannel.stage(me, room, SimpleNamespace(id=mid, attachments=[Attachment("notes.txt", data)])))
    rows = ledger._select("SELECT * FROM attachments WHERE message_id = ? ORDER BY id", (str(mid),))
    return files, [(r["name"], r["state"]) for r in rows], said


def missing_and_told(files, rows, said):
    assert [f["ok"] for f in files] == [False] and "path" not in files[0]
    assert rows == [("notes.txt", "missing")]
    assert said == [("r", f"{words.NOT_DONE} {words.NOT_FETCHED.format(name='notes.txt')}", "notice", ["4411"])]


def test_w7_a_link_planted_at_the_rooms_inbox_never_takes_a_persons_file_out_of_the_rooms_folder(tmp_path):
    """T1, the judge's W7: `ln -s <a folder> inbox` in the room's work folder; the next message's file is not saved."""
    outside = outside_of(tmp_path)
    files, rows, said = staged(tmp_path, lambda work: (work / "inbox").symlink_to(outside))
    assert not landed(outside), f"a person's file landed outside the room's folder: {landed(outside)}"
    missing_and_told(files, rows, said)
    assert (tmp_path / "rooms" / "r" / "work" / "inbox").is_symlink()          # refused, never removed


def test_a_link_at_the_messages_own_folder_is_refused_too(tmp_path):
    """T2: the link one part deeper, at inbox/<message id>."""
    outside = outside_of(tmp_path)

    def plant(work):
        (work / "inbox").mkdir()
        (work / "inbox" / "4411").symlink_to(outside)
    files, rows, said = staged(tmp_path, plant)
    assert not landed(outside)
    missing_and_told(files, rows, said)


def test_a_link_at_the_files_own_name_leaves_its_target_as_it_was(tmp_path):
    """T3: a real inbox/<message id>, the link at the file's own name: the file it points at unchanged."""
    outside = outside_of(tmp_path)
    (target := outside / "kept.txt").write_bytes(b"the owner's own, longer than the person's file")

    def plant(work):
        (work / "inbox" / "4411").mkdir(parents=True)
        (work / "inbox" / "4411" / "notes.txt").symlink_to(target)
    files, rows, said = staged(tmp_path, plant)
    assert target.read_bytes() == b"the owner's own, longer than the person's file"
    missing_and_told(files, rows, said)
    assert (tmp_path / "rooms" / "r" / "work" / "inbox" / "4411" / "notes.txt").is_symlink()


def test_the_plain_road_stages_the_file_in_the_rooms_inbox(tmp_path):
    """T6's own guard: no link, the file lands where it always did."""
    files, rows, said = staged(tmp_path, lambda work: None)
    dest = tmp_path / "rooms" / "r" / "work" / "inbox" / "4411" / "notes.txt"
    assert dest.read_bytes() == b"a person's own file" and not said
    assert files[0]["ok"] and files[0]["path"] == str(dest) and rows == [("notes.txt", "staged")]


# T4: each other folder the daemon writes in a room's work folder, a link in its place. Main's own tests of each site (the
# zoom's, the voice note's, the page's, the watch's and the transcripts') stay as they were: the plain road unchanged.

def daemon_room(tmp_path):
    """The example room of a daemon of its own, a picture sent to it in its inbox: (daemon, the work folder, the picture)."""
    from test_zoom import made, room
    y, inbox = room(tmp_path)
    return y, inbox.parents[1], made(inbox / "form.png", "64x48")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_t4_a_link_at_the_zoom_folder_takes_no_zoom_out_of_the_room(tmp_path):
    from test_zoom import zoom
    y, work, p = daemon_room(tmp_path)
    outside = outside_of(tmp_path)
    (work / pictures.ZOOM).symlink_to(outside)
    r = zoom(y, p, 0, 0, 0.5, 0.5)
    assert r["ok"] is False and r["error"] == nolink.LINKED and not landed(outside)
    (work / pictures.ZOOM).unlink()
    r = zoom(y, p, 0, 0, 0.5, 0.5)                                         # the plain road: as before
    assert r["ok"] and r["file"] == str(work / pictures.ZOOM / "1001" / "form.zoom-1.png") and Path(r["file"]).is_file()


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_t4_a_link_put_at_the_zooms_own_name_meanwhile_is_never_written_through(tmp_path, monkeypatch):
    """The shell's link at the zoom's fresh name, put between the listing and the cut: the file it points at unchanged."""
    from test_zoom import zoom
    y, work, p = daemon_room(tmp_path)
    (kept := outside_of(tmp_path) / "kept.png").write_bytes(b"the owner's own")
    cut = pictures.ffmpeg

    def racing(exe, src, fit, out):
        (work / pictures.ZOOM / "1001" / "form.zoom-1.png").symlink_to(kept)
        return cut(exe, src, fit, out)
    monkeypatch.setattr(pictures, "ffmpeg", racing)
    assert zoom(y, p, 0, 0, 0.5, 0.5) == {"ok": False, "error": nolink.LINKED}
    assert kept.read_bytes() == b"the owner's own" and (work / pictures.ZOOM / "1001" / "form.zoom-1.png").is_symlink()


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_t4_a_link_at_the_voice_folder_takes_no_note_out_of_the_room(tmp_path, monkeypatch):
    y, work, _ = daemon_room(tmp_path)
    outside = outside_of(tmp_path)

    def run(script, name, folder, *a, **_):                   # the engines stood in: the note written where it is told to
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "note.ogg").write_bytes(b"a made-up note")
        return {"ok": True, "file": str(folder / "note.ogg"), "engine": "e/1", "duration_s": 1.0, "usd": 0.0}
    monkeypatch.setattr(voice_note, "run", run)
    (work / voice_note.FOLDER).symlink_to(outside)
    r = asyncio.run(y.tool_voice_note("example-room", "hello there"))
    assert r == {"ok": False, "error": nolink.LINKED} and not landed(outside)
    (work / voice_note.FOLDER).unlink()
    r = asyncio.run(y.tool_voice_note("example-room", "hello there"))
    assert r["ok"] and r["file"] == str(work / voice_note.FOLDER / "note.ogg") and Path(r["file"]).read_bytes() == b"a made-up note"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_t4_a_link_at_the_inbox_files_no_seen_text_outside_the_room(tmp_path):
    y, work, p = daemon_room(tmp_path)
    outside = outside_of(tmp_path)
    shutil.move(work / "inbox", outside / "was")
    (work / "inbox").symlink_to(outside / "was")
    r = asyncio.run(y.tool_seen("example-room", str(work / "inbox" / "1001" / "form.png"), "a made-up line", "a test card"))
    assert r == {"ok": False, "error": words.SEEN_NOT_HERE.format(name="form.png")}
    assert landed(outside) == ["was/1001/form.png"]
    (work / "inbox").unlink()
    shutil.move(outside / "was", work / "inbox")
    r = asyncio.run(y.tool_seen("example-room", str(work / "inbox" / "1001" / "form.png"), "a made-up line", "a test card"))
    assert r["ok"] and (work / "inbox" / "1001" / "form.seen.txt").is_file()


def test_t4_a_link_at_the_page_folder_keeps_nothing_outside_the_room(tmp_path):
    from test_page import hub
    outside = outside_of(tmp_path)
    (outside / "program.py").write_text("an owner's own file\n")
    (work := tmp_path / "rooms" / "r" / "work").mkdir(parents=True)
    (work / "page").symlink_to(outside)
    p, _ = hub(tmp_path)
    s = p.sheets["r"]
    assert s.code == ""                                                     # nothing read through the link
    with pytest.raises(OSError):
        s.keep()
    p._log(s, {"kind": "edit"})
    assert landed(outside) == ["program.py"] and (work / "page").is_symlink()


def test_t4_a_files_text_is_never_written_through_a_link_at_its_folder(tmp_path):
    from datetime import timezone
    outside = outside_of(tmp_path)
    (outside / "5").mkdir()
    (outside / "5" / "budget.pdf").write_bytes(b"not a pdf at all")
    (root := tmp_path / "rooms" / "r").mkdir(parents=True)
    (root / "work").mkdir()
    (root / "work" / "inbox").symlink_to(outside)
    with pytest.raises(nolink.Linked):
        files.write("r", root / "work" / "inbox" / "5" / "budget.pdf", timezone.utc, root=root)
    assert landed(outside) == ["5/budget.pdf"]


def test_t4_a_link_at_the_layers_taste_file_is_never_appended_to(tmp_path):
    outside = outside_of(tmp_path)
    (kept := outside / "kept.txt").write_text("an owner's own line\n")
    (layer := tmp_path / "layer").mkdir()
    (layer / taste.FILE).symlink_to(kept)
    from datetime import timezone
    with pytest.raises(nolink.Linked):
        taste.record(layer / taste.FILE, "r", "c", "too long", {"id": "m1", "sent": 0, "text": "a reply"}, timezone.utc)
    assert kept.read_text() == "an owner's own line\n" and (layer / taste.FILE).is_symlink()


def test_t5_a_link_at_the_inbox_gives_the_room_no_uploads_root(tmp_path, caplog):
    from test_zoom import EXAMPLE_PRIVATE
    shutil.copytree(EXAMPLE_PRIVATE, private := tmp_path / "private")
    outside = outside_of(tmp_path)
    (work := tmp_path / "state" / "rooms" / "example-room" / "work").mkdir(parents=True)
    (work / "inbox").symlink_to(outside)
    with caplog.at_level(logging.WARNING, logger="yerk.memory"):
        s = memory.settings(private, tmp_path / "state")
    assert outside.resolve() not in s.uploads and outside.resolve() not in memory.INBOXES
    said = [r.getMessage() for r in caplog.records if "inbox" in r.getMessage()]
    assert said == ["room example-room: a link on the way to its inbox, so it is no uploads root while one is there"]
    (work / "inbox").unlink()
    (work / "inbox").mkdir()
    assert (work / "inbox").resolve() in memory.settings(private, tmp_path / "state").uploads     # the plain road


def test_t4_the_owners_text_backfill_writes_nothing_through_a_link_at_the_inbox(tmp_path):
    from test_files import pdf_bytes, sent

    from yerk_ai import cli
    (priv := tmp_path / "private").mkdir()
    (priv / "rooms.toml").write_text('[rooms.own-room]\nchannel = "console:own"\n')
    state, outside = tmp_path / "state", outside_of(tmp_path)
    sent(state, "own-room", "m-1", "report.pdf", pdf_bytes(["a made-up line"]))
    shutil.move(state / "rooms" / "own-room" / "work" / "inbox", outside / "was")
    (state / "rooms" / "own-room" / "work" / "inbox").symlink_to(outside / "was")
    with pytest.raises(nolink.Linked):
        cli.main(["files", "backfill", "own-room", "--private", str(priv), "--state", str(state)])
    assert landed(outside) == ["was/m-1/report.pdf"]


def test_t5_a_link_at_a_trusted_rooms_inbox_never_unwalls_the_root_it_points_at(tmp_path, monkeypatch):
    """The wall leaves a trusted room's own inbox out of the memory roots it denies; a link there is no inbox of its own."""
    import json

    from test_trusted_room import covered, layout

    from yerk_ai.daemon import Yerkd
    home, private, state = layout(tmp_path, monkeypatch)
    (other := tmp_path / "another-root").mkdir()                            # a memory root of the owner's, outside the home
    (other / "a-day.md").write_text("- an owner line\n")
    (private / "yerkd.toml").write_text(f'[memory]\nroot = "memory"\nalso = {json.dumps([str(other)])}\n')
    (work := state / "rooms" / "family-room" / "work").mkdir(parents=True)
    (work / "inbox").symlink_to(other)
    assert covered(other.resolve(), [str(p) for p in Yerkd(private, state).walled("family-room")])
