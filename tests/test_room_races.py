"""A folder of a room's work folder swapped for a link between the daemon's check and its write or read is never followed.

The room's shell, and its people worker's shell, write in its work folder; the daemon writes and reads there as the owner's
user, outside every wall. tests/test_room_links.py pins a link planted before the call; these pin the race: a stand-in
moves the folder aside and puts a link to a folder of the owner's in its place at the moment between the check and the use
(never a sleep), and nothing lands, is read or is removed outside the room. Each site holds its folder open from the room's
own folder (yerk_ai/nolink.py) for the whole of its use. Rooms, people, ids and files made up."""
import asyncio
import contextlib
import io
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from openpyxl import Workbook

from yerk_ai import files, memindex, nolink, render, retention, transcripts, voice_note, watch, workers
from yerk_ai.config import EXAMPLE_PRIVATE
from yerk_ai.daemon import Yerkd
from fake_channel import ConsoleChannel
from test_room_links import landed, outside_of
from test_watch_video import FFMPEG, REEL, clips, look, room, sent  # noqa: F401  (clips: the module's fixture)

CANARY = "a made-up line of the owner's own"


def swapped(folder: Path, outside: Path) -> None:
    """The shell's move: the folder renamed aside and a link to `outside` put at its name."""
    if not folder.is_symlink():
        folder.rename(folder.with_name(f"{folder.name}-aside"))
        folder.symlink_to(outside, target_is_directory=True)


@FFMPEG
def test_a_posts_folder_swapped_for_a_link_after_its_check_takes_no_video_out_of_the_room(tmp_path, monkeypatch, clips):  # noqa: F811
    y, work, _ = room(tmp_path, monkeypatch, clips)
    outside, post = outside_of(tmp_path), work / watch.FOLDER / watch.slug(REEL)
    real = watch.saved

    def saved(folder):                                   # the stand-in: after the folder's check, before the pull
        swapped(post, outside)
        return real(folder)
    monkeypatch.setattr(watch, "saved", saved)
    r = asyncio.run(y.tool_watch("example-room", REEL, 2))
    assert landed(outside) == [], r
    assert r["ok"] and (post.with_name(f"{post.name}-aside") / "video.mp4").is_file() and r["video"] == str(post / "video.mp4")


@FFMPEG
def test_a_files_frames_folder_swapped_for_a_link_after_its_check_takes_no_frame_out_of_the_room(tmp_path, monkeypatch, clips):  # noqa: F811
    y, work, _ = room(tmp_path, monkeypatch, clips)
    outside, p = outside_of(tmp_path), sent(work, clips)
    real = watch.probe

    def probe(video):                                    # the stand-in: after the frames' folder is made, before the frames
        [frames] = (work / watch.FOLDER).glob("file-*")
        swapped(frames, outside)
        return real(video)
    monkeypatch.setattr(watch, "probe", probe)
    r = look(y, p, 2)
    assert landed(outside) == [], r
    assert r["ok"] and len(r["frames"]) == 2 and all("-aside" not in f["file"] for f in r["frames"])


def profile_run(tmp_path, monkeypatch, stand_in):
    """Two links' transcripts through the tool, `stand_in(work)` acting at the moment its run starts; the room's work."""
    from test_transcripts import VIDEO, fake_ytdlp
    fake_ytdlp(tmp_path, monkeypatch, captioned=("1", "2"))
    y = Yerkd(EXAMPLE_PRIVATE, tmp_path)
    y.add_room("example-room", ConsoleChannel())
    monkeypatch.setattr(y.workers, "ask", lambda room, msg: None)
    work, real = tmp_path / "rooms" / "example-room" / "work", transcripts.run

    def run(*a, **k):
        stand_in(work)
        return real(*a, **k)
    monkeypatch.setattr(transcripts, "run", run)

    async def go():
        started = await y.tool_transcripts("example-room", "", [VIDEO.format(n=1), VIDEO.format(n=2)], False, 0)
        assert started["ok"], started
        while y.later:
            await asyncio.gather(*list(y.later))
    asyncio.run(go())
    return work


def test_a_profiles_folder_swapped_for_a_link_after_its_check_takes_no_transcript_out_of_the_room(tmp_path, monkeypatch):
    outside = outside_of(tmp_path)
    work = profile_run(tmp_path, monkeypatch, lambda work: swapped(next((work / transcripts.FOLDER).iterdir()), outside))
    assert landed(outside) == []
    [aside] = (work / transcripts.FOLDER).glob("*-aside")
    assert sorted(p.name for p in aside.iterdir()) == ["all.txt", "tiktok-1.txt", "tiktok-2.txt"]


def test_a_runs_scratch_folder_swapped_for_a_link_takes_nothing_it_pulls_out_of_the_room(tmp_path, monkeypatch):
    outside, real = outside_of(tmp_path), transcripts.run_quiet

    def run_quiet(argv, timeout, cwd):                   # the stand-in: once the run's scratch folder is made
        for d in (tmp_path / "rooms" / "example-room" / "work" / transcripts.FOLDER).glob("*/.transcripts-*"):
            swapped(d, outside)
        return real(argv, timeout, cwd)
    monkeypatch.setattr(transcripts, "run_quiet", run_quiet)
    wrote, write = [], transcripts.write_private

    def write_private(path, text, *a, **k):              # where each file the run writes lands, as it lands
        wrote.append(os.path.realpath(path))
        return write(path, text, *a, **k)
    monkeypatch.setattr(transcripts, "write_private", write_private)
    work = profile_run(tmp_path, monkeypatch, lambda work: None)
    assert wrote and [w for w in wrote if Path(w).is_relative_to(outside)] == [] and landed(outside) == []
    assert sorted(p.name for p in next((work / transcripts.FOLDER).iterdir()).iterdir() if not p.name.startswith(".")) == \
        ["all.txt", "tiktok-1.txt", "tiktok-2.txt"]


SWAP = '''
import json, sys
from pathlib import Path
args = sys.argv[1:]
knobs = json.loads((Path(__file__).parent / "knobs.json").read_text())
folder = Path(knobs["folder"])                  # the stand-in: the document's folder moved aside, a link in its place
if not folder.is_symlink():
    folder.rename(folder.with_name(folder.name + "-aside"))
    folder.symlink_to(knobs["outside"], target_is_directory=True)
from pypdf import PdfWriter
w = PdfWriter()
w.add_blank_page(612, 792)
w.write(Path(args[args.index("--outdir") + 1]) / (Path(args[-1]).stem + ".pdf"))
'''


def test_a_documents_folder_swapped_for_a_link_while_libreoffice_runs_takes_no_pdf_out_of_the_room(tmp_path, monkeypatch):
    from test_render import docx
    from test_render import room as render_room
    y, work, bin_ = render_room(tmp_path, monkeypatch)
    outside, drafts = outside_of(tmp_path), work / "drafts"
    drafts.mkdir()
    doc = docx(drafts / "report.docx", 1)
    (bin_ / "soffice").write_text(f"#!{sys.executable}{SWAP}")
    (bin_ / "knobs.json").write_text(f'{{"folder": "{drafts}", "outside": "{outside}"}}')
    r = asyncio.run(y.tool_render("example-room", str(doc)))
    assert landed(outside) == [], r
    assert r["ok"] and r["pages"] == 1 and r["pdf"] == str(drafts / "report.pdf") and (work / "drafts-aside" / "report.pdf").is_file()


def test_the_voice_notes_scratch_folder_swapped_for_a_link_takes_no_sound_out_of_the_room(tmp_path, monkeypatch):
    private, rdir = tmp_path / "private", tmp_path / "rooms" / "r"
    (private / "secrets").mkdir(parents=True)
    (private / "secrets" / "fish.key").write_text("fish-made-up-key\n")
    (private / "secrets" / "openai.key").write_text("sk-made-up-key\n")
    outside = outside_of(tmp_path)

    def synth(engine, secret, secs, tmp, book):          # the stand-in engine: its scratch swapped, then a part written
        for d in (rdir / "work" / voice_note.FOLDER).glob(".voice-*"):
            swapped(d, outside)
        (tmp / "part-1.mp3").write_bytes(b"a made-up part")
        raise voice_note.Failed("the stand-in engine stops here")
    monkeypatch.setattr(voice_note, "synth", synth)
    with nolink.Folder(rdir, "work", voice_note.FOLDER) as into:     # as the daemon holds it (tool_voice_note)
        r = voice_note.run("Hello there, this is a made-up note.", "first", into.proc(), private, private / "secrets" / "openai.key",
                           lambda *a: None)
    assert landed(outside) == [] and not r["ok"], r


def sweep_layer(tmp_path):
    from test_retention import layer
    priv, state, _, _ = layer(tmp_path)
    return priv, state, state / "rooms" / "room-a" / "work"


def test_the_sweeps_move_through_a_folder_swapped_for_a_link_after_its_walk_takes_nothing_from_outside(tmp_path, monkeypatch):
    from test_retention import NOW, put
    priv, state, work = sweep_layer(tmp_path)
    put(work / "drafts" / "old.txt", "the room's scratch", days=3)
    outside = outside_of(tmp_path)
    mine = put(outside / "old.txt", CANARY, days=3)
    real = retention.tree

    def tree(path):                                      # the stand-in: after the walk, before the move
        if path.name == "old.txt":
            swapped(work / "drafts", outside)
        return real(path)
    monkeypatch.setattr(retention, "tree", tree)
    r = retention.run(priv, state, now=NOW)
    assert mine.is_file() and mine.read_text() == CANARY and not r.get("error"), r
    assert not (work / "drafts-aside" / "old.txt").exists() and r["kinds"]["scratch"][0] == 1


def test_the_sweeps_removal_of_a_rooms_trash_day_swapped_for_a_link_removes_nothing_outside(tmp_path, monkeypatch):
    from test_retention import DAY, NOW, put
    priv, state, work = sweep_layer(tmp_path)
    own, day = work / ".trash", retention.day(NOW - 8 * DAY)
    put(own / day / "101500-0a1b2c" / "draft.txt", "the room's deleted draft")
    outside = outside_of(tmp_path)
    mine = put(outside / day / "101500-0a1b2c" / "mine.txt", CANARY)
    real = retention.tree

    def tree(path):                                      # the stand-in: after the listing, before the removal
        if path.name == day:
            swapped(own, outside)
        return real(path)
    monkeypatch.setattr(retention, "tree", tree)
    r = retention.run(priv, state, now=NOW)
    assert mine.is_file() and mine.read_text() == CANARY and not r.get("error"), r
    assert not (work / ".trash-aside" / day).exists() and r["kinds"]["trash"][0] == 1


def test_the_browser_folder_swapped_for_a_link_while_its_profile_is_made_makes_nothing_outside(tmp_path, monkeypatch):
    work = tmp_path / "rooms" / "r" / "work"
    work.mkdir(parents=True)
    outside, real = outside_of(tmp_path), os.mkdir

    def mkdir(path, mode=0o777, *, dir_fd=None):         # the stand-in: after `browser` is there, as `profile` is made
        if str(path).endswith("profile"):
            swapped(work / "browser", outside)
        return real(path, mode, dir_fd=dir_fd)
    monkeypatch.setattr(os, "mkdir", mkdir)
    assert workers.room_browser(work) == ""
    assert sorted(p.name for p in outside.iterdir()) == []
    aside = work / "browser-aside"
    assert (aside / "profile").is_dir() and (aside / "KEEP").read_text() == "this room's own browser profile: its sign-ins\n"


def test_the_browser_setup_plain_road_unchanged(tmp_path):
    work = tmp_path / "rooms" / "r" / "work"
    assert workers.room_browser(work) == ""
    assert (work / "browser" / "profile").is_dir() and oct((work / "browser").stat().st_mode & 0o777) == "0o700"
    (work / "browser" / "profile").rmdir()
    (work / "browser" / "profile").symlink_to(tmp_path)              # a link at a name: taken out, then made
    (work / "browser" / "KEEP").unlink()
    (work / "browser" / "KEEP").symlink_to(tmp_path / "elsewhere")
    assert workers.room_browser(work) == "" and (work / "browser" / "profile").is_dir()
    assert not (work / "browser" / "KEEP").is_symlink() and not (tmp_path / "elsewhere").exists()


def test_the_index_reads_nothing_through_an_inbox_folder_swapped_for_a_link_after_its_walk(tmp_path, monkeypatch):
    inbox = tmp_path / "state" / "rooms" / "r" / "work" / "inbox"
    (inbox / "m1").mkdir(parents=True)
    (inbox / "m1" / "notes.md").write_text("a made-up plain note\n")
    outside = outside_of(tmp_path)
    (outside / "notes.md").write_text(CANARY + "\n")
    idx = memindex.Index(tmp_path / "index.sqlite", memindex.Scope(roots=(inbox.resolve(),)))
    real = memindex.Index.update

    def update(self, path, stat):                        # the stand-in: after the walk, before the read
        swapped(inbox / "m1", outside)
        return real(self, path, stat)
    monkeypatch.setattr(memindex.Index, "update", update)
    idx.sync()
    bodies = [b for (b,) in idx.conn.execute("SELECT body FROM chunks")]
    idx.close()
    assert not any(CANARY in b for b in bodies), bodies


def test_the_index_plain_road_reads_a_rooms_upload(tmp_path):
    inbox = tmp_path / "state" / "rooms" / "r" / "work" / "inbox"
    (inbox / "m1").mkdir(parents=True)
    (inbox / "m1" / "notes.md").write_text("a made-up plain note\n")
    idx = memindex.Index(tmp_path / "index.sqlite", memindex.Scope(roots=(inbox.resolve(),)))
    idx.sync()
    bodies = [b for (b,) in idx.conn.execute("SELECT body FROM chunks")]
    idx.close()
    assert any("a made-up plain note" in b for b in bodies)


def sheet(path: Path, text: str) -> Path:
    wb = Workbook()
    wb.active.append([text])
    raw = io.BytesIO()
    wb.save(raw)
    path.write_bytes(raw.getvalue())
    return path


def test_the_backfill_reads_no_workbook_through_an_inbox_folder_swapped_for_a_link_after_its_listing(tmp_path, monkeypatch):
    rdir = tmp_path / "rooms" / "r"
    (m1 := rdir / "work" / "inbox" / "m1").mkdir(parents=True)
    sheet(m1 / "sums.xlsx", "a made-up plain cell")
    outside = outside_of(tmp_path)
    sheet(outside / "sums.xlsx", CANARY)
    [p] = files.pending(rdir / "work" / "inbox")
    swapped(m1, outside)                                 # between the listing and the read
    real = files.fit

    def fit(lines, cap, secs):                           # put back before the write, so the read alone decides
        (m1).unlink()
        m1.with_name("m1-aside").rename(m1)
        return real(lines, cap, secs)
    monkeypatch.setattr(files, "fit", fit)
    with contextlib.suppress(OSError):
        files.write("r", p, ZoneInfo("UTC"), root=rdir)
    if m1.is_symlink():
        m1.unlink()
        m1.with_name("m1-aside").rename(m1)
    kept = [q.read_text(errors="replace") for q in rdir.rglob("*") if q.is_file() and q.suffix == ".txt"]
    assert not any(CANARY in t for t in kept), kept


def test_the_backfill_plain_road_reads_its_workbook(tmp_path):
    rdir = tmp_path / "rooms" / "r"
    (m1 := rdir / "work" / "inbox" / "m1").mkdir(parents=True)
    sheet(m1 / "sums.xlsx", "a made-up plain cell")
    [p] = files.pending(rdir / "work" / "inbox")
    out = files.write("r", p, ZoneInfo("UTC"), root=rdir)
    assert "a made-up plain cell" in out.read_text()


def test_render_plain_road_a_pdf_beside_a_document_in_a_folder_of_the_work_folder(tmp_path, monkeypatch):
    from test_render import docx
    from test_render import room as render_room
    y, work, _ = render_room(tmp_path, monkeypatch, pages=2)
    (work / "drafts").mkdir()
    r = asyncio.run(y.tool_render("example-room", str(docx(work / "drafts" / "report.docx", 2))))
    assert r == {"ok": True, "pdf": str(work / "drafts" / "report.pdf"), "pages": 2, "seconds": r["seconds"]}
    assert render.pages(work / "drafts" / "report.pdf") == 2 and list((tmp_path / "render").iterdir()) == []
